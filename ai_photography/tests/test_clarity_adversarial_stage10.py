"""第十阶段对抗 / 回归测试：ClarityEffect 扩展高光连续性、B6 噪声/近似/halo 验收。

针对 ``HANDOFF.md`` §1 第 1 步与 ``principles-design-review.md`` B6：

* 复现并锁定缺陷：先经 ``golden`` 预设产生 ``> 1`` 扩展高光余量（``Y`` 仍可 ``<= 1``），
  再应用 ``ClarityEffect(strength)``；输出必须随 ``strength -> 0+`` 连续趋近输入，
  不能出现与强度无关的色域压缩"漂白"；同时验证 ``strength=0`` 恒等、普通图行为保持、
  极小强度没有被直接当作 0 跳过；
* B6：中高亮度纹理 + 高斯噪声的 std 增益上界；大 sigma 降采样低通相对
  直接全分辨率高斯的误差上界；阶跃边缘 halo / 远场恢复跨半径断言。

全部使用自包含合成图（不读取用户照片 / 仓库示例图），仅依赖 numpy / cv2。
"""

from __future__ import annotations

import unittest
from unittest import mock

import cv2
import numpy as np

import ai_photography.effects.clarity as clarity_module
from ai_photography.core.editor import Editor
from ai_photography.core.image import ImageData
from ai_photography.effects.clarity import (
    ClarityEffect,
    _direct_gaussian_blur,
    _gaussian_lowpass,
)
from ai_photography.looks import apply_look

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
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


def _bright_headroom_scene(height: int = 128, width: int = 160) -> np.ndarray:
    """带高亮暖色区域与中调纹理的合成图；经 ``golden`` 后会产生 >1 扩展高光余量。"""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    base = np.array([0.95, 0.78, 0.52], dtype=np.float32)
    modulation = (
        0.88
        + 0.12 * np.sin(2.0 * np.pi * xx / 23.0) * np.cos(2.0 * np.pi * yy / 27.0)
        + 0.06 * np.sin(2.0 * np.pi * yy / 11.0)
    )
    scene = base[None, None, :] * modulation[..., None]
    center_y, center_x = height * 0.35, width * 0.4
    radius_sq = ((yy - center_y) / (height * 0.25)) ** 2 + (
        (xx - center_x) / (width * 0.22)
    ) ** 2
    spot = np.exp(-radius_sq * 2.0)[..., None]
    scene = scene * (1.0 - 0.4 * spot) + np.array([1.0, 0.95, 0.75], dtype=np.float32) * (
        0.4 * spot
    )
    half = height // 2
    lower_mod = 0.8 + 0.15 * np.sin(2.0 * np.pi * xx[half:] / 17.0)
    scene[half:] = (
        np.array([0.35, 0.32, 0.25], dtype=np.float32) * lower_mod[..., None]
    )
    return np.clip(scene, 0.0, 1.0).astype(np.float32)


def _normal_color_texture(height: int = 160, width: int = 200) -> np.ndarray:
    """[0,1] 内的普通彩色合成纹理（无扩展高光余量）。"""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    base = np.array([0.62, 0.48, 0.34], dtype=np.float32)
    modulation = (
        1.0
        + 0.18 * np.sin(2.0 * np.pi * xx / 20.0 + 0.4) * np.cos(2.0 * np.pi * yy / 28.0)
        + 0.10 * np.sin(2.0 * np.pi * yy / 13.0 + 1.1)
        + 0.05 * np.sin(2.0 * np.pi * (xx + yy) / 9.0)
    )
    return np.clip(base[None, None, :] * modulation[..., None], 0.0, 1.0).astype(
        np.float32
    )


def _extended_highlight_texture(height: int = 96, width: int = 128) -> np.ndarray:
    """亮度 <=1 但红通道 >1 的合成扩展高光纹理（模拟上游预设留下的余量）。"""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    modulation = (
        1.0
        + 0.06 * np.sin(2.0 * np.pi * xx / 17.0 + 0.3)
        + 0.04 * np.cos(2.0 * np.pi * yy / 21.0)
    )
    red = 1.15 * modulation
    green = 0.60 * modulation
    blue = 0.32 * modulation
    return np.stack((red, green, blue), axis=-1).astype(np.float32)


def _step_edge(low: float, high: float, size: int) -> np.ndarray:
    """左半 ``low``、右半 ``high`` 的竖直阶跃边缘合成图。"""
    pixels = np.full((size, size, 3), low, dtype=np.float32)
    pixels[:, size // 2 :] = high
    return pixels


class ClarityContinuityRegressionTests(unittest.TestCase):
    """扩展高光余量与 strength→0+ 连续性回归。"""

    def test_golden_look_headroom_then_clarity_is_continuous(self) -> None:
        pixels = _bright_headroom_scene()
        image = ImageData(pixels=pixels)

        editor = Editor(image)
        apply_look(editor, "golden")
        golden_baseline = editor.render().pixels

        # 中间工作缓冲区（Pipeline 最终裁剪之前）确实带有 >1 扩展高光余量，
        # 且这些余量像素的亮度可能仍 <= 1——正是原缺陷的触发条件。
        working = pixels.copy()
        golden_node_count = len(editor.nodes)
        for node in editor.nodes:
            working = node.adjustment.apply(working)
        input_luma = _luma(working)
        channel_headroom = working.max(axis=-1) > 1.0
        self.assertTrue(bool(channel_headroom.any()), "golden 后应产生 >1 通道余量")
        self.assertTrue(
            bool((channel_headroom & (input_luma <= 1.0)).any()),
            "存在亮度 <=1 但通道 >1 的扩展高光（原缺陷触发区）",
        )
        self.assertGreater(golden_node_count, 0)

        clarity_node = editor.add_adjustment(ClarityEffect(strength=0.0, radius=0.02))
        strength_diffs: list[float] = []
        for strength in (0.0, 1e-6, 1e-4, 0.01, 0.3):
            with self.subTest(strength=strength):
                raw = ClarityEffect(strength=strength, radius=0.02).apply(working)
                self.assertTrue(np.isfinite(raw).all())
                self.assertGreaterEqual(float(raw.min()), 0.0)
                raw_diff = np.abs(raw - working)
                raw_max = float(raw_diff.max())
                # 连续性：与输入的差异随 strength 线性趋近 0（不是被截断为 0）。
                self.assertLessEqual(raw_max, 0.3 * strength + 2e-7)
                if strength == 0.0:
                    self.assertTrue(np.array_equal(raw, working))
                else:
                    self.assertGreater(raw_max, 0.0, msg="极小强度也不能被当成 0 跳过")
                # 原缺陷在极小强度下会让大量像素 B 通道跳变 >0.05、最大约 0.19；
                # 修复后极小强度下 B 通道改变量与输入差同阶。
                blue_delta = np.abs(raw[..., 2] - working[..., 2])
                self.assertLessEqual(float(blue_delta.max()), 0.3 * strength + 2e-7)
                if strength <= 1e-4:
                    self.assertEqual(int((blue_delta > 0.05).sum()), 0)
                # 扩展高光像素保留 >1 余量（不被压缩进 [0,1] 漂白）。
                if strength == 0.3:
                    headroom_out = raw[channel_headroom]
                    kept = float((headroom_out.max(axis=-1) > 1.0).mean())
                    self.assertGreater(
                        kept,
                        0.99,
                        msg=f"绝大多数扩展高光余量应保留到流水线最终裁剪，实际 {kept:.4f}",
                    )
                    self.assertLess(float(blue_delta.max()), 0.05)

                # Editor + Pipeline 全链路：golden + clarity vs 仅 golden。
                editor.set_adjustment(
                    clarity_node, ClarityEffect(strength=strength, radius=0.02)
                )
                out = editor.render().pixels
                self.assertTrue(np.isfinite(out).all())
                self.assertGreaterEqual(float(out.min()), 0.0)
                self.assertLessEqual(float(out.max()), 1.0)
                diff = np.abs(out - golden_baseline)
                max_diff = float(diff.max())
                self.assertLessEqual(max_diff, 0.3 * strength + 2e-7)
                if strength == 0.0:
                    self.assertTrue(np.array_equal(out, golden_baseline))
                else:
                    self.assertGreater(max_diff, 0.0)
                blue_shift = np.abs(out[..., 2] - golden_baseline[..., 2])
                if strength <= 1e-4:
                    self.assertEqual(int((blue_shift > 0.05).sum()), 0)
                strength_diffs.append(max_diff)

        # 强度增大时输出差异单调增加（没有在微小强度处提前跳变）。
        for earlier, later in zip(strength_diffs, strength_diffs[1:]):
            self.assertGreaterEqual(later, earlier - 1e-7)

    def test_extended_highlight_direct_effect_preserves_headroom(self) -> None:
        pixels = _extended_highlight_texture()
        luma = _luma(pixels)
        self.assertTrue(bool((pixels.max(axis=-1) > 1.0).all()))
        self.assertLessEqual(float(luma.max()), 1.0)

        for strength in (0.0, 1e-6, 1e-4, 0.01, 0.3):
            with self.subTest(strength=strength):
                out = ClarityEffect(strength=strength, radius=0.02).apply(pixels)
                self.assertTrue(np.isfinite(out).all())
                self.assertGreaterEqual(float(out.min()), 0.0)
                if strength == 0.0:
                    self.assertTrue(np.array_equal(out, pixels))
                    continue
                change = np.abs(out - pixels)
                self.assertLessEqual(float(change.max()), 0.3 * strength + 2e-7)
                if strength >= 1e-4:
                    self.assertGreater(float(change.max()), 0.0)
                # 比例映射在亮度 >0.2 时保持 RGB 通道比例（未触发高侧色域压缩）。
                ratio_rg_before = pixels[..., 0] / pixels[..., 1]
                ratio_rg_after = out[..., 0] / out[..., 1]
                self.assertLess(
                    float(np.abs(ratio_rg_after - ratio_rg_before).max()), 1e-4
                )
                ratio_rb_before = pixels[..., 0] / pixels[..., 2]
                ratio_rb_after = out[..., 0] / out[..., 2]
                self.assertLess(
                    float(np.abs(ratio_rb_after - ratio_rb_before).max()), 1e-4
                )
        strong = ClarityEffect(strength=0.3, radius=0.02).apply(pixels)
        self.assertTrue(bool((strong.max(axis=-1) > 1.0).all()))
        self.assertLess(float(np.abs(strong - pixels).max()), 0.05)

    def test_normal_in_gamut_image_behavior_and_tiny_strengths(self) -> None:
        pixels = _normal_color_texture()
        self.assertLessEqual(float(pixels.max()), 1.0)
        base_luma = _luma(pixels)
        base_energy = _highpass_energy(base_luma)

        strengths = (0.0, 1e-6, 1e-4, 0.01, 0.3)
        diffs: list[float] = []
        for strength in strengths:
            with self.subTest(strength=strength):
                out = ClarityEffect(strength=strength, radius=0.02).apply(pixels)
                self.assertTrue(np.isfinite(out).all())
                self.assertGreaterEqual(float(out.min()), 0.0)
                self.assertLessEqual(float(out.max()), 1.0)
                if strength == 0.0:
                    self.assertTrue(np.array_equal(out, pixels))
                else:
                    max_diff = float(np.abs(out - pixels).max())
                    self.assertGreater(max_diff, 0.0)
                    self.assertLessEqual(max_diff, 2.0 * strength + 2e-7)
                diffs.append(float(np.abs(out - pixels).max()))
        for earlier, later in zip(diffs, diffs[1:]):
            self.assertGreaterEqual(later, earlier - 1e-7)

        strong = ClarityEffect(strength=0.8, radius=0.02).apply(pixels)
        out_luma = _luma(strong)
        self.assertGreater(_highpass_energy(out_luma), base_energy * 1.3)
        self.assertLess(abs(float(out_luma.mean() - base_luma.mean())), 0.002)
        self.assertGreaterEqual(float(strong.min()), 0.0)
        self.assertLessEqual(float(strong.max()), 1.0)


class ClarityAcceptanceB6Tests(unittest.TestCase):
    """B6 验收：噪声增益上界、降采样低通误差界、跨半径 halo 断言。"""

    def test_noise_std_gain_upper_bound(self) -> None:
        rng = np.random.default_rng(2026)
        cases = (
            (0.50, 0.020, "midtone"),
            (0.72, 0.020, "mid_high"),
            (0.82, 0.015, "high"),
        )
        for mean, noise_std, label in cases:
            luminance = np.clip(
                mean + rng.normal(0.0, noise_std, (160, 200)), 0.0, 1.0
            ).astype(np.float32)
            noisy = np.repeat(luminance[:, :, None], 3, axis=2)
            before = _luma(noisy)
            base_std = float(before.std())
            self.assertGreater(base_std, 0.0)
            for strength in (0.5, 1.0):
                with self.subTest(case=label, strength=strength):
                    out = ClarityEffect(strength=strength, radius=0.02).apply(noisy)
                    self.assertTrue(np.isfinite(out).all())
                    self.assertGreaterEqual(float(out.min()), 0.0)
                    self.assertLessEqual(float(out.max()), 1.0)
                    after = _luma(out)
                    gain = float(after.std()) / base_std
                    self.assertLessEqual(
                        gain,
                        1.0 + 1.1 * strength,
                        msg=f"噪声 std 增益上界被突破：{label} s={strength} gain={gain:.3f}",
                    )
                    self.assertLess(abs(float(after.mean() - before.mean())), 0.002)
                    self.assertLessEqual(
                        float(np.abs(after - before).max()), 0.1 * strength + 1e-5
                    )

        # 合成纹理 + 高斯噪声：中高亮度纹理不出现噪音爆炸
        yy, xx = np.mgrid[0:160, 0:200].astype(np.float32)
        texture = (
            0.58
            + 0.04 * np.sin(2.0 * np.pi * xx / 19.0) * np.cos(2.0 * np.pi * yy / 27.0)
            + 0.02 * np.sin(2.0 * np.pi * yy / 9.0)
        ).astype(np.float32)
        noisy_texture = np.repeat(
            np.clip(texture + rng.normal(0.0, 0.02, texture.shape), 0.0, 1.0)[
                :, :, None
            ],
            3,
            axis=2,
        )
        before_texture = _luma(noisy_texture)
        out_texture = ClarityEffect(strength=1.0, radius=0.02).apply(noisy_texture)
        gain_texture = float(_luma(out_texture).std()) / float(before_texture.std())
        self.assertLessEqual(gain_texture, 2.1)
        self.assertLess(abs(float(_luma(out_texture).mean() - before_texture.mean())), 0.002)

    def test_downsampled_lowpass_error_bounded_against_direct_gaussian(self) -> None:
        height, width = 192, 256
        yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
        texture = (
            0.5
            + 0.20 * np.sin(2.0 * np.pi * xx / 23.0) * np.cos(2.0 * np.pi * yy / 31.0)
            + 0.10 * np.sin(2.0 * np.pi * yy / 11.0)
        ).astype(np.float32)
        step = np.zeros((height, width), dtype=np.float32)
        step[:, width // 2 :] = 1.0
        random_luma = np.random.default_rng(11).random(
            (height, width), dtype=np.float32
        )
        self.assertGreaterEqual(clarity_module._GAUSSIAN_DIRECT_MAX_SIGMA, 24.0)
        for sigma in (26.0, 30.0, 40.0):
            self.assertGreater(sigma, clarity_module._GAUSSIAN_DIRECT_MAX_SIGMA)
            for label, luma in (
                ("texture", texture),
                ("step", step),
                ("random", random_luma),
            ):
                with self.subTest(sigma=sigma, case=label):
                    approx = _gaussian_lowpass(luma, sigma)
                    direct = _direct_gaussian_blur(luma, sigma)
                    self.assertEqual(approx.shape, luma.shape)
                    self.assertEqual(approx.dtype, np.float32)
                    self.assertTrue(np.isfinite(approx).all())
                    error = np.abs(approx - direct)
                    # 实测该尺寸 / sigma 范围最大误差约 0.02；断言 <=0.04。
                    self.assertLessEqual(float(error.max()), 0.04)
                    self.assertLessEqual(float(error.mean()), 0.015)
                    # 确认测试确实走了降采样近似路径（与直接高斯存在差异）。
                    if label != "random":
                        self.assertGreater(float(error.max()), 1e-5)

        # 全效果层面：320x400、radius=0.08（sigma=25.6 > 24，走近似路径）
        height, width = 320, 400
        yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
        textured_luma = (
            0.5
            + 0.20 * np.sin(2.0 * np.pi * xx / 23.0) * np.cos(2.0 * np.pi * yy / 31.0)
            + 0.10 * np.sin(2.0 * np.pi * yy / 11.0)
        ).astype(np.float32)
        textured = np.repeat(textured_luma[:, :, None], 3, axis=2)
        step_full = np.full((height, width, 3), 0.25, dtype=np.float32)
        step_full[:, width // 2 :] = 0.75
        for label, pixels in (("texture", textured), ("step", step_full)):
            with self.subTest(effect_case=label):
                with mock.patch.object(
                    clarity_module,
                    "_gaussian_lowpass",
                    side_effect=lambda luma, sigma: _direct_gaussian_blur(luma, sigma),
                ):
                    direct_out = ClarityEffect(strength=1.0, radius=0.08).apply(pixels)
                approx_out = ClarityEffect(strength=1.0, radius=0.08).apply(pixels)
                diff = np.abs(approx_out - direct_out)
                self.assertLessEqual(float(diff.max()), 0.01)
                self.assertLessEqual(float(diff.mean()), 0.002)

    def test_halo_bounded_and_localized_across_radii(self) -> None:
        size = 512
        low, high = 0.25, 0.75
        pixels = _step_edge(low, high, size)
        mid = size // 2
        for radius in (0.003, 0.02, 0.05, 0.08):
            with self.subTest(radius=radius):
                sigma = radius * size
                out = ClarityEffect(strength=1.0, radius=radius).apply(pixels)
                self.assertTrue(np.isfinite(out).all())
                self.assertGreaterEqual(float(out.min()), 0.0)
                self.assertLessEqual(float(out.max()), 1.0)
                luminance = _luma(out)
                self.assertGreaterEqual(float(luminance.min()), -1e-6)
                self.assertLessEqual(float(luminance.max()), 1.0 + 1e-6)

                overshoot = float(luminance[:, mid:].max()) - high
                undershoot = low - float(luminance[:, :mid].min())
                self.assertGreater(overshoot, 0.0)
                self.assertGreater(undershoot, 0.0)
                self.assertLessEqual(overshoot, _MAX_BOUNDED_LUMA_STEP)
                self.assertLessEqual(undershoot, _MAX_BOUNDED_LUMA_STEP)

                # 光晕只限边缘附近：>=5 sigma 之外恢复平坦亮度。
                guard = int(np.ceil(5.0 * sigma))
                if guard < mid:
                    self.assertLess(
                        float(np.abs(luminance[:, : mid - guard] - low).max()), 1e-3
                    )
                    self.assertLess(
                        float(np.abs(luminance[:, mid + guard :] - high).max()), 1e-3
                    )
                # 光晕空间范围随 radius 有界（实测约 2.6–3.0 sigma）。
                left_dev = np.abs(luminance[:, :mid] - low).max(axis=0)
                right_dev = np.abs(luminance[:, mid:] - high).max(axis=0)
                left_indices = np.flatnonzero(left_dev > 1e-3)
                right_indices = np.flatnonzero(right_dev > 1e-3)
                if left_indices.size:
                    extent_left = mid - int(left_indices.min())
                    self.assertLessEqual(extent_left, 4.5 * sigma + 2.0)
                if right_indices.size:
                    extent_right = int(right_indices.max()) + 1
                    self.assertLessEqual(extent_right, 4.5 * sigma + 2.0)

        # 高反差阶跃在不同半径下同样有界（含大半径降采样近似路径）。
        high_contrast = _step_edge(0.10, 0.90, size)
        for radius in (0.003, 0.02, 0.08):
            with self.subTest(high_contrast_radius=radius):
                luminance = _luma(
                    ClarityEffect(strength=1.0, radius=radius).apply(high_contrast)
                )
                overshoot = float(luminance[:, mid:].max()) - 0.90
                undershoot = 0.10 - float(luminance[:, :mid].min())
                self.assertGreaterEqual(overshoot, -1e-4)
                self.assertGreaterEqual(undershoot, -1e-4)
                self.assertLessEqual(overshoot, _MAX_BOUNDED_LUMA_STEP)
                self.assertLessEqual(undershoot, _MAX_BOUNDED_LUMA_STEP)


if __name__ == "__main__":
    unittest.main()
