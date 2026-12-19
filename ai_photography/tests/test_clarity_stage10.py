"""第十阶段测试：ClarityEffect（清晰度 / 局部微对比）。

按 ``build/team/stage10_spec.md`` §A 覆盖：

* 元数据 / 注册 / 守卫 / 不可变 / 参数校验 / 序列化往返；
* ``strength=0`` 恒等、确定性、不修改输入（含非连续视图）；
* 局部细节能量上升、平均亮度漂移小、半径控制空间尺度；
* 色相 / 彩度关系保持、灰度保持中性、超色域柔和压缩、高光余量保留；
* 阶跃边缘过冲 / 下冲有界（halo）、暗部 / 高光不爆炸、不新增裁切；
* 蒙版 / 流水线 / 编辑器集成（仅蒙版区域变化、撤销重做、审计）。

全部使用合成图（正弦纹理、阶跃边缘、纯色块、合成场景），不依赖真实照片，
也不依赖根包导出：直接 ``from ai_photography.effects.clarity import ClarityEffect``。
"""

from __future__ import annotations

import json
import unittest
from dataclasses import FrozenInstanceError

import cv2
import numpy as np

from ai_photography.adjustments.base import (
    AdjustmentError,
    adjustment_from_dict,
    available_adjustments,
    available_effects,
    is_registered_operation,
)
from ai_photography.core.editor import Editor
from ai_photography.core.image import ImageData
from ai_photography.core.oklab import rgb_to_oklab
from ai_photography.core.pipeline import AdjustmentNode, Pipeline
from ai_photography.effects.base import VisualEffect
from ai_photography.effects.clarity import ClarityEffect
from ai_photography.masks.mask_manager import MaskManager
from ai_photography.protection.content_guard import ContentGuard

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
# 规格允许的 tanh 软限幅约 0.08–0.12；测试断言边缘过冲 / 下冲不超过该量级。
_MAX_BOUNDED_LUMA_STEP = 0.105


def _luma(pixels: np.ndarray) -> np.ndarray:
    """按 Rec.709 sRGB 亮度权重计算二维亮度。"""
    return pixels @ _LUMA_WEIGHTS


def _highpass_energy(luminance: np.ndarray, sigma: float = 1.5) -> float:
    """亮度高通残差的标准差，用作局部细节能量代理。"""
    residual = luminance - cv2.GaussianBlur(
        luminance,
        (0, 0),
        sigmaX=sigma,
        sigmaY=sigma,
        borderType=cv2.BORDER_REFLECT,
    )
    return float(np.std(residual))


def _gray_texture(height: int = 160, width: int = 200) -> np.ndarray:
    """合成中调灰度纹理（多频正弦叠加，均值约 0.5，不含真实照片内容）。"""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    luminance = (
        0.5
        + 0.06 * np.sin(2.0 * np.pi * xx / 16.0) * np.cos(2.0 * np.pi * yy / 22.0)
        + 0.03 * np.sin(2.0 * np.pi * yy / 9.0 + 0.7)
    )
    return np.repeat(luminance[:, :, None], 3, axis=2).astype(np.float32)


def _colored_texture(
    base: tuple[float, float, float], height: int = 160, width: int = 200
) -> np.ndarray:
    """以给定基色乘以亮度调制得到的合成彩色纹理（保持基色的通道比例）。"""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    modulation = (
        1.0
        + 0.18 * np.sin(2.0 * np.pi * xx / 20.0 + 0.4) * np.cos(2.0 * np.pi * yy / 28.0)
        + 0.10 * np.sin(2.0 * np.pi * yy / 13.0 + 1.1)
        + 0.05 * np.sin(2.0 * np.pi * (xx + yy) / 9.0)
    )
    pixels = np.asarray(base, dtype=np.float32)[None, None, :] * modulation[..., None]
    return np.clip(pixels, 0.0, 1.0).astype(np.float32)


def _step_edge(low: float, high: float, size: int = 128) -> np.ndarray:
    """左半为 ``low``、右半为 ``high`` 的竖直阶跃边缘合成图。"""
    pixels = np.full((size, size, 3), low, dtype=np.float32)
    pixels[:, size // 2 :] = high
    return pixels


def _synthetic_scene(height: int = 180, width: int = 260) -> np.ndarray:
    """合成"风景"：渐变天空、带纹理地面和带纹理的中调区块（非真实照片）。"""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    scene = (0.62 + 0.18 * (1.0 - yy / float(height)))[..., None] * np.array(
        [0.75, 0.85, 1.0], dtype=np.float32
    )
    ground = yy > 110.0
    ground_texture = 0.85 + 0.30 * np.sin(2.0 * np.pi * xx / 23.0)
    scene[ground] = np.array([0.36, 0.42, 0.28], dtype=np.float32) * ground_texture[ground][
        :, None
    ]
    patch = 0.55 + 0.10 * (
        np.sin(2.0 * np.pi * xx[40:100, 50:150] / 13.0)
        * np.cos(2.0 * np.pi * yy[40:100, 50:150] / 17.0)
    )
    scene[40:100, 50:150] = patch[:, :, None] * np.array([0.9, 0.8, 0.7], dtype=np.float32)
    return np.clip(scene, 0.0, 1.0).astype(np.float32)


class ClarityContractTests(unittest.TestCase):
    """元数据、恒等、确定性、参数校验与序列化。"""

    def test_metadata_registration_guard_and_frozen(self) -> None:
        effect = ClarityEffect()
        self.assertEqual(effect.strength, 0.0)
        self.assertEqual(effect.radius, 0.02)
        self.assertEqual(effect.type_name, "clarity")
        self.assertEqual(effect.display_name, "清晰度 / 局部微对比")
        self.assertEqual(effect.category, "effect")
        self.assertEqual(effect.effect_family, "tone")
        self.assertIsInstance(effect, VisualEffect)
        self.assertTrue(is_registered_operation(effect))
        self.assertIn("clarity", available_effects())
        self.assertIn("clarity", available_adjustments())
        self.assertTrue(ContentGuard().evaluate(effect).allowed)

        with self.assertRaises(FrozenInstanceError):
            effect.strength = 0.5  # type: ignore[misc]
        same = ClarityEffect(strength=0.4, radius=0.03)
        self.assertEqual(same, ClarityEffect(strength=0.4, radius=0.03))
        self.assertEqual(hash(same), hash(ClarityEffect(strength=0.4, radius=0.03)))
        self.assertNotEqual(same, ClarityEffect(strength=0.4, radius=0.04))

    def test_zero_strength_is_identity_and_returns_copy(self) -> None:
        pixels = _gray_texture()
        before = pixels.copy()
        identity = ClarityEffect(strength=0.0, radius=0.08).apply(pixels)
        self.assertTrue(np.array_equal(identity, pixels))
        self.assertIsNot(identity, pixels)
        self.assertEqual(identity.dtype, np.float32)
        self.assertTrue(np.array_equal(pixels, before))
        self.assertTrue(np.array_equal(ClarityEffect().apply(pixels), pixels))

    def test_determinism_non_mutation_and_non_contiguous_input(self) -> None:
        effect = ClarityEffect(strength=0.7, radius=0.02)
        pixels = _gray_texture()
        before = pixels.copy()

        first = effect.apply(pixels)
        second = effect.apply(pixels)
        third = ClarityEffect(strength=0.7, radius=0.02).apply(pixels)
        self.assertTrue(np.array_equal(first, second))
        self.assertTrue(np.array_equal(first, third))
        self.assertTrue(np.array_equal(pixels, before))
        self.assertIsNot(first, pixels)
        self.assertEqual(first.dtype, np.float32)
        self.assertEqual(first.shape, pixels.shape)
        self.assertTrue(np.isfinite(first).all())
        self.assertGreaterEqual(float(first.min()), 0.0)
        self.assertLessEqual(float(first.max()), 1.0)
        self.assertFalse(np.allclose(first, pixels), msg="非零强度应确实改变纹理局部对比")

        # 非连续 / 反向步长视图：不修改输入，结果与连续副本一致
        view = pixels[:, ::-1]
        view_before = view.copy()
        view_result = effect.apply(view)
        self.assertTrue(np.array_equal(view, view_before))
        self.assertTrue(np.array_equal(pixels, before))
        expected = effect.apply(np.ascontiguousarray(view))
        self.assertTrue(np.allclose(view_result, expected, atol=1e-6))

    def test_parameter_validation(self) -> None:
        invalid = [
            {"strength": -0.001},
            {"strength": 1.001},
            {"strength": float("nan")},
            {"strength": float("inf")},
            {"strength": float("-inf")},
            {"strength": True},
            {"strength": "0.5"},
            {"strength": None},
            {"radius": 0.0029},
            {"radius": 0.0801},
            {"radius": 0.0},
            {"radius": float("nan")},
            {"radius": float("inf")},
            {"radius": True},
            {"radius": "0.02"},
            {"radius": None},
        ]
        for kwargs in invalid:
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(AdjustmentError):
                    ClarityEffect(**kwargs)  # type: ignore[arg-type]

        # 边界值合法；int 会转换为 float
        low = ClarityEffect(strength=0.0, radius=0.003)
        high = ClarityEffect(strength=1.0, radius=0.08)
        integer = ClarityEffect(strength=1, radius=0.02)  # type: ignore[arg-type]
        self.assertEqual((low.strength, low.radius), (0.0, 0.003))
        self.assertEqual((high.strength, high.radius), (1.0, 0.08))
        self.assertEqual((integer.strength, integer.radius), (1.0, 0.02))
        self.assertIsInstance(integer.strength, float)

        # from_params 的结构 / 未知键 / 类型错误统一抛 AdjustmentError
        with self.assertRaises(AdjustmentError):
            ClarityEffect.from_params({"strength": 0.3, "unknown": 1})
        with self.assertRaises(AdjustmentError):
            ClarityEffect.from_params({"strength": "0.3"})
        with self.assertRaises(AdjustmentError):
            ClarityEffect.from_params([("strength", 0.3)])  # type: ignore[arg-type]

    def test_apply_rejects_invalid_pixels(self) -> None:
        effect = ClarityEffect(strength=0.5)
        bad_inputs = [
            np.zeros((8, 8), dtype=np.float32),
            np.zeros((8, 8, 4), dtype=np.float32),
            np.zeros((8, 8, 1), dtype=np.float32),
            np.zeros((2, 2, 2, 3), dtype=np.float32),
            np.zeros((0, 0, 3), dtype=np.float32),
            np.full((8, 8, 3), np.nan, dtype=np.float32),
            np.full((8, 8, 3), np.inf, dtype=np.float32),
            np.full((8, 8, 3), -0.01, dtype=np.float32),
        ]
        for pixels in bad_inputs:
            with self.subTest(shape=pixels.shape, finite=bool(np.isfinite(pixels).all())):
                with self.assertRaises(AdjustmentError):
                    effect.apply(pixels)
        # strength=0 也先校验输入，不静默接受非法缓冲区
        with self.assertRaises(AdjustmentError):
            ClarityEffect(strength=0.0).apply(np.full((8, 8, 3), np.nan, dtype=np.float32))

    def test_serialization_round_trip(self) -> None:
        effect = ClarityEffect(strength=0.45, radius=0.035)
        payload = effect.to_dict()
        self.assertEqual(payload["type"], "clarity")
        self.assertEqual(set(payload["params"]), {"strength", "radius"})
        self.assertEqual(payload["params"], {"strength": 0.45, "radius": 0.035})

        restored = adjustment_from_dict(json.loads(json.dumps(payload)))
        self.assertIsInstance(restored, ClarityEffect)
        self.assertEqual(restored, effect)
        pixels = _gray_texture(96, 128)
        self.assertTrue(np.array_equal(restored.apply(pixels), effect.apply(pixels)))

        self.assertEqual(ClarityEffect.from_params({}), ClarityEffect())
        self.assertEqual(ClarityEffect.from_params({"strength": 0.3}), ClarityEffect(strength=0.3))
        with self.assertRaises(AdjustmentError):
            adjustment_from_dict({"type": "clarity", "params": {"radius": 0.5}})
        with self.assertRaises(AdjustmentError):
            adjustment_from_dict({"params": {}})
        with self.assertRaises(AdjustmentError):
            adjustment_from_dict({"type": "clarity"})


class ClarityLocalContrastTests(unittest.TestCase):
    """局部细节能量、平均亮度漂移与半径尺度控制。"""

    def test_uniform_and_flat_colors_are_unchanged(self) -> None:
        effect = ClarityEffect(strength=0.9, radius=0.02)
        for color in ((0.5, 0.5, 0.5), (0.62, 0.40, 0.26), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0)):
            with self.subTest(color=color):
                pixels = np.full((96, 96, 3), color, dtype=np.float32)
                out = effect.apply(pixels)
                self.assertTrue(np.allclose(out, pixels, atol=1e-6))

    def test_local_detail_energy_increases_with_small_mean_luma_drift(self) -> None:
        pixels = _gray_texture()
        before = pixels.copy()
        base_luma = _luma(pixels)
        base_energy = _highpass_energy(base_luma)

        effect = ClarityEffect(strength=0.8, radius=0.02)
        out = effect.apply(pixels)
        out_luma = _luma(out)
        out_energy = _highpass_energy(out_luma)

        self.assertTrue(np.array_equal(pixels, before), msg="不能修改输入")
        self.assertGreater(out_energy, base_energy * 1.35, msg="局部细节能量应明显上升")
        self.assertLess(abs(float(out_luma.mean() - base_luma.mean())), 0.002, msg="平均亮度漂移应小")
        self.assertTrue(np.isfinite(out).all())
        self.assertGreaterEqual(float(out.min()), 0.0)
        self.assertLessEqual(float(out.max()), 1.0)

        # 强度应单调放大局部变化；弱强度仍能提升细节
        weak = ClarityEffect(strength=0.3, radius=0.02).apply(pixels)
        weak_energy = _highpass_energy(_luma(weak))
        self.assertGreater(weak_energy, base_energy * 1.1)
        self.assertLess(weak_energy, out_energy)
        self.assertGreater(
            float(np.abs(out - pixels).mean()), float(np.abs(weak - pixels).mean()) * 1.5
        )

    def test_radius_controls_spatial_scale(self) -> None:
        yy, xx = np.mgrid[0:240, 0:240].astype(np.float32)

        def grating(period: float) -> np.ndarray:
            luminance = (0.5 + 0.08 * np.sin(2.0 * np.pi * xx / period)).astype(np.float32)
            return np.repeat(luminance[:, :, None], 3, axis=2)

        def gain(pixels: np.ndarray, radius: float) -> float:
            before = _luma(pixels)[:, 60:180]
            after = _luma(ClarityEffect(strength=1.0, radius=radius).apply(pixels))[:, 60:180]
            base_amp = float(before.max() - before.min()) / 2.0
            out_amp = float(after.max() - after.min()) / 2.0
            return out_amp / base_amp

        coarse = grating(48.0)  # 粗尺度（大周期）结构
        fine = grating(10.0)  # 细纹理

        coarse_small, coarse_default, coarse_large = (
            gain(coarse, 0.01),
            gain(coarse, 0.02),
            gain(coarse, 0.08),
        )
        fine_small, fine_large = gain(fine, 0.01), gain(fine, 0.08)

        # 半径越大，越能增强粗尺度结构；小半径对细纹理已经有效
        self.assertLess(coarse_small, 1.25)
        self.assertGreater(coarse_default, coarse_small + 0.05)
        self.assertGreater(coarse_large, coarse_default + 0.2)
        self.assertGreater(fine_small, 1.25)
        self.assertGreater(fine_large, 1.4)

    def test_synthetic_scene_detail_boost_without_dead_black_or_white(self) -> None:
        scene = _synthetic_scene()
        base_luma = _luma(scene)
        base_energy = _highpass_energy(base_luma)
        out = ClarityEffect(strength=0.7, radius=0.02).apply(scene)
        out_luma = _luma(out)
        self.assertTrue(np.isfinite(out).all())
        self.assertGreaterEqual(float(out.min()), 0.0)
        self.assertLessEqual(float(out.max()), 1.0)
        self.assertGreater(_highpass_energy(out_luma), base_energy * 1.3)
        self.assertLess(abs(float(out_luma.mean() - base_luma.mean())), 0.002)
        self.assertEqual(int((out_luma < 0.01).sum()), 0, msg="不应引入新的死黑")
        self.assertEqual(int((out_luma > 0.99).sum()), 0, msg="不应引入新的死白")
        self.assertGreater(float(out.min()), 0.05)
        self.assertLess(float(out.max()), 0.95)


class ClarityHueChromaTests(unittest.TestCase):
    """色相 / 彩度关系、灰度中性、超色域与高光余量。"""

    def test_hue_and_chroma_relationship_preserved(self) -> None:
        for base in (
            (0.62, 0.40, 0.26),  # 暖色
            (0.26, 0.50, 0.62),  # 冷色
            (0.30, 0.55, 0.28),  # 绿色
            (0.55, 0.32, 0.58),  # 紫色
        ):
            with self.subTest(base=base):
                pixels = _colored_texture(base)
                out = ClarityEffect(strength=0.8, radius=0.02).apply(pixels)
                self.assertTrue(np.isfinite(out).all())
                self.assertGreaterEqual(float(out.min()), 0.0)
                self.assertLessEqual(float(out.max()), 1.0)

                before_lab = rgb_to_oklab(pixels)
                after_lab = rgb_to_oklab(out)
                # 效果确实改变局部亮度（测试不空洞）
                self.assertGreater(
                    float(np.abs(after_lab[..., 0] - before_lab[..., 0]).mean()), 0.005
                )

                # 色相：OKLab 色相角基本不变（仅受 sRGB 编码下等比缩放的非线性轻微影响）
                hue_before = np.degrees(np.arctan2(before_lab[..., 2], before_lab[..., 1])) % 360.0
                hue_after = np.degrees(np.arctan2(after_lab[..., 2], after_lab[..., 1])) % 360.0
                hue_delta = np.abs(hue_after - hue_before)
                hue_delta = np.minimum(hue_delta, 360.0 - hue_delta)
                self.assertLess(float(hue_delta.mean()), 0.5)
                self.assertLess(float(np.percentile(hue_delta, 95)), 1.5)
                self.assertLess(float(hue_delta.max()), 3.0)

                # 彩度 / 亮度关系：C/L 的相对变化接近 1（彩度随亮度按比例变化）
                chroma_before = np.hypot(before_lab[..., 1], before_lab[..., 2])
                chroma_after = np.hypot(after_lab[..., 1], after_lab[..., 2])
                relative = (chroma_after / np.maximum(chroma_before, 1e-8)) / (
                    after_lab[..., 0] / np.maximum(before_lab[..., 0], 1e-8)
                )
                self.assertGreater(float(relative.mean()), 0.97)
                self.assertLess(float(relative.mean()), 1.03)
                self.assertGreater(float(np.percentile(relative, 5)), 0.95)
                self.assertLess(float(np.percentile(relative, 95)), 1.05)

                # RGB 通道比例保持（等比映射的直接结果）
                rg_before = pixels[..., 0] / np.maximum(pixels[..., 1], 1e-6)
                rg_after = out[..., 0] / np.maximum(out[..., 1], 1e-6)
                gb_before = pixels[..., 1] / np.maximum(pixels[..., 2], 1e-6)
                gb_after = out[..., 1] / np.maximum(out[..., 2], 1e-6)
                self.assertLess(float(np.abs(rg_after - rg_before).max()), 1e-3)
                self.assertLess(float(np.abs(gb_after - gb_before).max()), 1e-3)

    def test_grayscale_stays_neutral_while_texture_is_boosted(self) -> None:
        pixels = _gray_texture()
        out = ClarityEffect(strength=0.9, radius=0.02).apply(pixels)
        self.assertLess(float(np.ptp(out, axis=-1).max()), 1e-5, msg="灰阶不应被染色")
        self.assertGreater(_highpass_energy(_luma(out)), _highpass_energy(_luma(pixels)) * 1.3)
        self.assertLess(abs(float(_luma(out).mean() - _luma(pixels).mean())), 0.002)

    def test_saturated_highlights_keep_hue_and_stay_in_gamut(self) -> None:
        yy, xx = np.mgrid[0:160, 0:200].astype(np.float32)
        modulation = (
            1.0
            + 0.16 * np.sin(2.0 * np.pi * xx / 20.0 + 0.4) * np.cos(2.0 * np.pi * yy / 28.0)
            + 0.08 * np.sin(2.0 * np.pi * yy / 13.0 + 1.1)
        )
        base = np.array([0.85, 0.62, 0.25], dtype=np.float32)  # 接近色域边界的亮暖色
        pixels = np.clip(base[None, None, :] * modulation[..., None], 0.0, 1.0).astype(np.float32)

        out = ClarityEffect(strength=0.9, radius=0.02).apply(pixels)
        self.assertTrue(np.isfinite(out).all())
        self.assertGreaterEqual(float(out.min()), 0.0)
        self.assertLessEqual(float(out.max()), 1.0, msg="柔和色域压缩后不得越界")
        # 色域压缩确实被触发（部分像素到达通道上界），但亮度不裁切
        self.assertGreater(int((out.max(axis=-1) >= 0.999).sum()), 0)
        out_luma = _luma(out)
        self.assertLess(float(out_luma.max()), 0.999)
        self.assertLess(abs(float(out_luma.mean() - _luma(pixels).mean())), 0.005)

        lab_before = rgb_to_oklab(pixels)
        lab_after = rgb_to_oklab(out)
        hue_before = np.degrees(np.arctan2(lab_before[..., 2], lab_before[..., 1])) % 360.0
        hue_after = np.degrees(np.arctan2(lab_after[..., 2], lab_after[..., 1])) % 360.0
        hue_delta = np.abs(hue_after - hue_before)
        hue_delta = np.minimum(hue_delta, 360.0 - hue_delta)
        self.assertLess(float(hue_delta.mean()), 1.0)
        self.assertLess(float(np.percentile(hue_delta, 95)), 3.0)

    def test_extended_highlight_headroom_is_preserved(self) -> None:
        pixels = np.full((64, 64, 3), 1.25, dtype=np.float32)
        pixels[16:48, 16:48] = (1.30, 0.90, 0.55)  # 亮度约 0.96，仍在 [0,1] 目标内处理
        out = ClarityEffect(strength=1.0, radius=0.02).apply(pixels)
        self.assertTrue(np.isfinite(out).all())
        self.assertGreaterEqual(float(out.min()), 0.0)
        headroom = _luma(pixels) > 1.0
        self.assertTrue(bool(headroom.any()))
        # 亮度 > 1 的高光余量像素保持原样，等待流水线最终裁剪
        self.assertTrue(np.allclose(out[headroom], pixels[headroom], atol=1e-6))
        # 亮度 <= 1 但已有 >1 通道的扩展高光余量同样保留余量、不被高侧色域压缩
        # 漂白（否则 strength→0+ 会在此处产生与强度无关的跳变）。
        inner = out[16:48, 16:48]
        self.assertGreater(float(inner[..., 0].min()), 1.2)
        self.assertLess(float(inner[..., 2].max()), 0.60)
        self.assertLessEqual(float(inner.max()), 1.31)
        self.assertTrue(np.allclose(out[:, :8], 1.25, atol=1e-6))


class ClarityHaloAndToneProtectionTests(unittest.TestCase):
    """阶跃边缘 halo 有界、暗部 / 高光保护与不新增裁切。"""

    def test_step_edge_overshoot_and_undershoot_bounded(self) -> None:
        effect = ClarityEffect(strength=1.0, radius=0.02)
        for low, high in (
            (0.20, 0.80),
            (0.25, 0.75),
            (0.10, 0.90),
            (0.05, 0.95),
            (0.50, 0.95),
            (0.80, 0.98),
            (0.50, 1.00),
            (0.00, 0.50),
            (0.00, 1.00),
        ):
            with self.subTest(low=low, high=high):
                pixels = _step_edge(low, high)
                mid = pixels.shape[1] // 2
                out = effect.apply(pixels)
                luminance = _luma(out)
                self.assertTrue(np.isfinite(out).all())
                self.assertGreaterEqual(float(out.min()), 0.0)
                self.assertLessEqual(float(out.max()), 1.0)
                self.assertGreaterEqual(float(luminance.min()), -1e-6)
                self.assertLessEqual(float(luminance.max()), 1.0 + 1e-6)

                overshoot = float(luminance[:, mid:].max()) - high
                undershoot = low - float(luminance[:, :mid].min())
                self.assertGreaterEqual(overshoot, -1e-4)
                self.assertGreaterEqual(undershoot, -1e-4)
                self.assertLessEqual(overshoot, _MAX_BOUNDED_LUMA_STEP)
                self.assertLessEqual(undershoot, _MAX_BOUNDED_LUMA_STEP)

                if low == 0.0:
                    # 纯黑一侧保持 0：不产生抬黑 / 灰边
                    self.assertLessEqual(float(out[:, :mid].max()), 1e-7)
                if high == 1.0:
                    # 纯白一侧保持 1：不产生白边 / 过曝
                    self.assertGreaterEqual(float(out[:, mid:].min()), 1.0 - 1e-6)

        # 中调阶跃应确实增强边缘（不是恒等），且过冲 / 下冲受软限幅约束
        pixels = _step_edge(0.25, 0.75)
        mid = pixels.shape[1] // 2
        luminance = _luma(effect.apply(pixels))
        self.assertGreater(float(luminance[:, mid:].max()) - 0.75, 0.05)
        self.assertGreater(0.25 - float(luminance[:, :mid].min()), 0.05)
        # 光晕只限边缘附近：远离边缘处恢复原亮度
        self.assertLess(float(np.abs(luminance[:, :20] - 0.25).max()), 1e-3)
        self.assertLess(float(np.abs(luminance[:, 108:] - 0.75).max()), 1e-3)
        # 纯黑白阶跃：两端都在保护区内，保持恒等（没有可用的亮度余量）
        self.assertTrue(np.array_equal(effect.apply(_step_edge(0.0, 1.0)), _step_edge(0.0, 1.0)))

    def test_step_edge_halo_bounded_across_radii(self) -> None:
        pixels = _step_edge(0.25, 0.75)
        mid = pixels.shape[1] // 2
        for radius in (0.003, 0.02, 0.08):
            with self.subTest(radius=radius):
                out = ClarityEffect(strength=1.0, radius=radius).apply(pixels)
                luminance = _luma(out)
                overshoot = float(luminance[:, mid:].max()) - 0.75
                undershoot = 0.25 - float(luminance[:, :mid].min())
                self.assertGreaterEqual(overshoot, 0.0)
                self.assertGreaterEqual(undershoot, 0.0)
                self.assertLessEqual(overshoot, _MAX_BOUNDED_LUMA_STEP)
                self.assertLessEqual(undershoot, _MAX_BOUNDED_LUMA_STEP)
                self.assertGreaterEqual(float(out.min()), 0.0)
                self.assertLessEqual(float(out.max()), 1.0)

    def test_dark_regions_do_not_explode_or_crush(self) -> None:
        # 极暗噪点：不应被比值放大或抬成灰雾
        rng = np.random.default_rng(3)
        noisy_dark = np.clip(0.02 + rng.normal(0.0, 0.008, (128, 128, 3)), 0.0, None).astype(
            np.float32
        )
        dark_noise_out = ClarityEffect(strength=1.0, radius=0.02).apply(noisy_dark)
        luma_before = _luma(noisy_dark)
        luma_after = _luma(dark_noise_out)
        self.assertTrue(np.isfinite(dark_noise_out).all())
        self.assertGreaterEqual(float(dark_noise_out.min()), 0.0)
        self.assertLess(float(dark_noise_out.max()), 0.12)
        self.assertLess(float(luma_after.std()), float(luma_before.std()) * 1.4)
        self.assertLess(abs(float(luma_after.mean() - luma_before.mean())), 0.002)

        # 暗部纹理：仍可获得温和的局部对比提升，但整体受保护、不发散
        yy, xx = np.mgrid[0:128, 0:160].astype(np.float32)
        dark = (
            0.06
            + 0.025 * np.sin(2.0 * np.pi * xx / 14.0) * np.cos(2.0 * np.pi * yy / 19.0)
            + 0.012 * np.sin(2.0 * np.pi * yy / 8.0)
        ).astype(np.float32)
        dark_pixels = np.repeat(dark[:, :, None], 3, axis=2)
        dark_out = ClarityEffect(strength=1.0, radius=0.02).apply(dark_pixels)
        energy_ratio = _highpass_energy(_luma(dark_out)) / _highpass_energy(_luma(dark_pixels))
        self.assertGreater(energy_ratio, 1.05)
        self.assertLess(energy_ratio, 1.6)
        self.assertLess(abs(float(_luma(dark_out).mean() - _luma(dark_pixels).mean())), 0.005)
        self.assertGreaterEqual(float(dark_out.min()), 0.0)
        self.assertLess(float(dark_out.max()), 0.2)

        # 黑侧邻接亮区时仍保持黑（不抬灰），只允许极小的有界下冲
        out = ClarityEffect(strength=1.0, radius=0.02).apply(_step_edge(0.0, 0.5))
        mid = out.shape[1] // 2
        self.assertLessEqual(float(out[:, :mid].max()), 1e-7)
        self.assertLessEqual(float(_luma(out)[:, mid:].max()) - 0.5, _MAX_BOUNDED_LUMA_STEP)

    def test_highlights_do_not_clip_or_blow_out(self) -> None:
        # 近白纹理：高光保护使效果减弱，不产生裁切 / 白边
        yy, xx = np.mgrid[0:128, 0:160].astype(np.float32)
        bright = (
            0.96
            + 0.018 * np.sin(2.0 * np.pi * xx / 14.0) * np.cos(2.0 * np.pi * yy / 19.0)
            + 0.008 * np.sin(2.0 * np.pi * yy / 8.0)
        ).astype(np.float32)
        bright_pixels = np.repeat(bright[:, :, None], 3, axis=2)
        bright_out = ClarityEffect(strength=1.0, radius=0.02).apply(bright_pixels)
        self.assertTrue(np.isfinite(bright_out).all())
        self.assertGreaterEqual(float(bright_out.min()), 0.0)
        self.assertLessEqual(float(bright_out.max()), 1.0)
        self.assertLess(float(bright_out.max()), 0.995)
        self.assertLess(float(bright_out.min()), 0.94)
        self.assertEqual(int((_luma(bright_out) >= 0.9999).sum()), 0)
        self.assertLess(abs(float(_luma(bright_out).mean() - _luma(bright_pixels).mean())), 0.005)
        energy_ratio = _highpass_energy(_luma(bright_out)) / _highpass_energy(_luma(bright_pixels))
        self.assertGreater(energy_ratio, 1.05)
        self.assertLess(energy_ratio, 1.6)

        effect = ClarityEffect(strength=1.0, radius=0.02)
        # 纯白保持纯白、不越界
        white = np.ones((48, 48, 3), dtype=np.float32)
        self.assertTrue(np.array_equal(effect.apply(white), white))

        # 中灰 -> 高光阶跃：亮侧过冲受高光保护明显收窄，且不发生裁切
        pixels = _step_edge(0.50, 0.95)
        mid = pixels.shape[1] // 2
        out = effect.apply(pixels)
        luminance = _luma(out)
        self.assertLessEqual(float(luminance[:, mid:].max()), 0.995)
        self.assertGreaterEqual(float(luminance[:, mid:].max()) - 0.95, 0.0)
        self.assertLessEqual(float(luminance[:, mid:].max()) - 0.95, 0.05)
        self.assertLessEqual(0.50 - float(luminance[:, :mid].min()), _MAX_BOUNDED_LUMA_STEP)

        # 中灰 -> 纯白：白色一侧完全不变，没有白边
        out_white = effect.apply(_step_edge(0.50, 1.00))
        mid = out_white.shape[1] // 2
        self.assertGreaterEqual(float(out_white[:, mid:].min()), 1.0 - 1e-6)
        self.assertTrue(np.allclose(out_white[:, mid:], 1.0, atol=1e-6))
        self.assertLessEqual(float(_luma(out_white).max()), 1.0 + 1e-6)

    def test_midtone_noise_gain_is_bounded(self) -> None:
        # 中调平坦噪点：局部对比会同步放大细噪点，但增益应受强度与软限幅约束（约 1+strength 倍），
        # 不应出现噪点爆炸、平均亮度漂移或越界。
        rng = np.random.default_rng(17)
        noise_luma = np.clip(0.5 + rng.normal(0.0, 0.02, (160, 200)), 0.0, 1.0).astype(np.float32)
        noisy = np.repeat(noise_luma[:, :, None], 3, axis=2)
        before = _luma(noisy)

        weak = ClarityEffect(strength=0.5, radius=0.02).apply(noisy)
        strong = ClarityEffect(strength=1.0, radius=0.02).apply(noisy)
        for label, out in (("weak", weak), ("strong", strong)):
            with self.subTest(strength=label):
                self.assertTrue(np.isfinite(out).all())
                self.assertGreaterEqual(float(out.min()), 0.0)
                self.assertLessEqual(float(out.max()), 1.0)
                self.assertLess(abs(float(_luma(out).mean() - before.mean())), 0.002)
                self.assertLessEqual(float(np.abs(_luma(out) - before).max()), 0.1)
                self.assertLessEqual(float(out.max()), 0.75)
                self.assertGreaterEqual(float(out.min()), 0.25)
        self.assertLess(float(_luma(weak).std()), float(before.std()) * 1.6)
        self.assertLess(float(_luma(strong).std()), float(before.std()) * 2.05)
        self.assertGreater(float(_luma(strong).std()), float(_luma(weak).std()))

    def test_mixed_high_contrast_input_stays_bounded(self) -> None:
        # 黑 / 中灰 / 白三竖条：纯黑纯白保持不变，中灰获得局部对比，不新增裁切
        stripes = np.zeros((128, 192, 3), dtype=np.float32)
        stripes[:, 64:128] = 0.5
        stripes[:, 128:192] = 1.0
        out = ClarityEffect(strength=1.0, radius=0.02).apply(stripes)
        self.assertTrue(np.isfinite(out).all())
        self.assertGreaterEqual(float(out.min()), 0.0)
        self.assertLessEqual(float(out.max()), 1.0)
        self.assertLessEqual(float(out[:, :64].max()), 1e-7, msg="纯黑条不应被抬亮")
        self.assertGreaterEqual(float(out[:, 128:].min()), 1.0 - 1e-6, msg="纯白条不应被压暗")
        self.assertFalse(np.allclose(out[:, 64:128], stripes[:, 64:128]))
        luma_before = _luma(stripes)
        luma_after = _luma(out)
        self.assertLessEqual(
            int((luma_after >= 0.999).sum()), int((luma_before >= 0.999).sum())
        )
        self.assertLessEqual(
            int((luma_after <= 0.001).sum()), int((luma_before <= 0.001).sum())
        )

        # 高对比随机噪声：不产生 NaN / 越界 / 新增亮度裁切
        rng = np.random.default_rng(42)
        random_pixels = rng.random((256, 256, 3), dtype=np.float32)
        random_out = ClarityEffect(strength=1.0, radius=0.02).apply(random_pixels)
        self.assertTrue(np.isfinite(random_out).all())
        self.assertGreaterEqual(float(random_out.min()), 0.0)
        self.assertLessEqual(float(random_out.max()), 1.0)
        before_luma = _luma(random_pixels)
        after_luma = _luma(random_out)
        self.assertEqual(int((before_luma >= 0.999).sum()), 0)
        self.assertEqual(int((after_luma >= 0.999).sum()), 0)
        self.assertEqual(int((before_luma <= 0.001).sum()), 0)
        self.assertEqual(int((after_luma <= 0.001).sum()), 0)
        self.assertFalse(np.allclose(random_out, random_pixels))


class ClarityIntegrationTests(unittest.TestCase):
    """注册后的流水线 / 蒙版 / 编辑器集成（非生成式、仅作用于蒙版区域）。"""

    def test_pipeline_and_editor_mask_integration(self) -> None:
        height, width = 64, 64
        yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
        texture = (
            0.5
            + 0.12 * np.sin(2.0 * np.pi * xx / 10.0) * np.cos(2.0 * np.pi * yy / 14.0)
            + 0.05 * np.sin(2.0 * np.pi * yy / 6.0)
        ).astype(np.float32)
        pixels = np.repeat(texture[:, :, None], 3, axis=2).astype(np.float32)
        image = ImageData(pixels=pixels)
        effect = ClarityEffect(strength=0.8, radius=0.02)

        # 直接流水线渲染与 apply 一致（最终裁剪后）
        rendered = Pipeline([AdjustmentNode("clarity", effect)]).render(image)
        self.assertTrue(np.allclose(rendered.pixels, effect.apply(pixels), atol=1e-6))

        # 带蒙版：仅蒙版区域变化；守卫 / 审计 / 历史 / 撤销重做照常生效
        editor = Editor(image)
        mask = MaskManager.create_rectangular(
            width, height, 0, 0, width // 2, height, name="左半"
        )
        editor.add_adjustment(effect, mask=mask)
        self.assertEqual([node.adjustment.type_name for node in editor.nodes], ["clarity"])
        self.assertIsInstance(editor.nodes[0].adjustment, ClarityEffect)
        self.assertEqual(len(editor.audit_entries), 1)

        masked = editor.render().pixels
        self.assertTrue(np.array_equal(masked[:, width // 2 :], pixels[:, width // 2 :]))
        self.assertFalse(np.allclose(masked[:, : width // 2], pixels[:, : width // 2]))
        self.assertTrue(np.isfinite(masked).all())
        self.assertGreaterEqual(float(masked.min()), 0.0)
        self.assertLessEqual(float(masked.max()), 1.0)

        self.assertTrue(editor.undo())
        self.assertEqual(editor.nodes, ())
        self.assertTrue(editor.redo())
        self.assertEqual(editor.nodes[0].mask, mask)
        self.assertTrue(np.array_equal(editor.render().pixels, masked))


if __name__ == "__main__":
    unittest.main()
