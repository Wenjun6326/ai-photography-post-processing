"""第十阶段测试：冷暖分离（SplitToneEffect）——OKLab 阴影 / 高光色彩分级原语。

测试范围（合成图 + OKLab 度量；这是单元 / 算法验证，不是真实照片审美验证）：

* 契约：``VisualEffect`` / 注册表 / 元数据 / 默认值 / 冻结 dataclass / 内容守卫 / 序列化；
* 恒等：``strength=0`` 或两种 ``tint`` 都为 0 时精确恒等，且不修改输入；
* 方向：默认冷阴影（220°）+ 暖高光（45°）、反向暖阴影 + 冷高光、色相由 ``hue`` 决定；
* 权重：两种 ``tint`` 各自独立、``strength`` / ``tint`` 单调缩放、``balance`` 移动分界、
  中间调少染；
* 亮度：OKLab ``L`` 保持；纯黑 / 纯白 / 近黑 / 近白保护；高光余量保留；逐像素无邻域；
* 稳健性：极端参数有界、无整像素裁切、通道边界化有限；
* 参数校验（范围 / 类型 / NaN / Inf / bool / 输入）；Editor 集成与蒙版局部化。
"""

from __future__ import annotations

import json
import unittest
from dataclasses import FrozenInstanceError

import numpy as np

from ai_photography import Editor, MaskManager, rgb_to_oklab
from ai_photography.adjustments.base import (
    AdjustmentError,
    adjustment_from_dict,
    available_effects,
    is_registered_operation,
)
from ai_photography.effects.base import VisualEffect
from ai_photography.effects.split_tone import SplitToneEffect
from ai_photography.protection.content_guard import ContentGuard
from ai_photography.tests._helpers import make_image

# ---------------------------------------------------------------------------
# 合成图与 OKLab 度量辅助
# ---------------------------------------------------------------------------


def _oklab(pixels: np.ndarray) -> np.ndarray:
    """把任意形状的 RGB 数组摊平成 (N, 3) 的 OKLab。"""
    return rgb_to_oklab(np.asarray(pixels, dtype=np.float32).reshape(-1, 3))


def _lightness(pixels: np.ndarray) -> np.ndarray:
    """逐像素 OKLab 感知亮度 L（摊平后返回 (N,)）。"""
    return _oklab(pixels)[:, 0]


def _chroma(pixels: np.ndarray) -> np.ndarray:
    """逐像素 OKLab 彩度 C = hypot(a, b)（摊平后返回 (N,)）。"""
    lab = _oklab(pixels)
    return np.hypot(lab[:, 1], lab[:, 2])


def _hue_degrees(pixels: np.ndarray) -> np.ndarray:
    """逐像素 OKLab 色相角（度，[0, 360)）。"""
    lab = _oklab(pixels)
    return np.degrees(np.arctan2(lab[:, 2], lab[:, 1])) % 360.0


def _pixel_hue(pixel: np.ndarray) -> float:
    """单个像素的 OKLab 色相角（度）。"""
    return float(_hue_degrees(pixel)[0])


def _pixel_chroma(pixel: np.ndarray) -> float:
    """单个像素的 OKLab 彩度。"""
    return float(_chroma(pixel)[0])


def _hue_distance(hue: float, target: float) -> float:
    """两个色相角之间的环形距离（度，[0, 180]）。"""
    difference = abs(hue - target) % 360.0
    return min(difference, 360.0 - difference)


def _gray_ramp(steps: int = 256) -> np.ndarray:
    """从纯黑到纯白的中性灰阶（steps × 1 × 3）。"""
    values = np.linspace(0.0, 1.0, steps, dtype=np.float32)
    return np.repeat(values[:, None, None], 3, axis=2)


def _gray(value: float) -> np.ndarray:
    """单个中灰 / 灰度像素，形状 (1, 1, 3)。"""
    return np.full((1, 1, 3), value, dtype=np.float32)


def _gray_colors(*values: float) -> np.ndarray:
    """一行多个中性灰像素，形状 (1, N, 3)。"""
    return np.array([[[value, value, value] for value in values]], dtype=np.float32)


def _mild_scene(height: int = 32, width: int = 48) -> np.ndarray:
    """低彩度、中间调为主的平滑合成场景（通道约 0.21–0.80，无纯黑纯白）。"""
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]
    base = 0.25 + 0.50 * y
    red = base + 0.05 * x
    green = base + 0.03 * (1.0 - x)
    blue = base - 0.04 * x + 0.02 * y
    return np.clip(np.stack([red, green, blue], axis=-1), 0.0, 1.0).astype(np.float32)


def _color_scene(height: int = 48, width: int = 64) -> np.ndarray:
    """带较丰富色相 / 明暗变化的平滑合成场景（通道约 0.10–0.96）。"""
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]
    red = 0.10 + 0.72 * y + 0.14 * x
    green = 0.12 + 0.62 * y + 0.18 * (1.0 - x)
    blue = 0.14 + 0.55 * (1.0 - y) + 0.22 * x
    return np.clip(np.stack([red, green, blue], axis=-1), 0.0, 1.0).astype(np.float32)


class SplitToneContractTests(unittest.TestCase):
    """接口契约：元数据、默认值、恒等、校验与序列化。"""

    def test_metadata_defaults_registration_guard_and_frozen(self) -> None:
        effect = SplitToneEffect()
        self.assertEqual(effect.strength, 0.0)
        self.assertEqual(effect.shadow_hue, 220.0)
        self.assertEqual(effect.shadow_tint, 0.35)
        self.assertEqual(effect.highlight_hue, 45.0)
        self.assertEqual(effect.highlight_tint, 0.35)
        self.assertEqual(effect.balance, 0.0)

        self.assertIsInstance(effect, VisualEffect)
        self.assertEqual(effect.category, "effect")
        self.assertEqual(effect.effect_family, "color")
        self.assertEqual(effect.type_name, "split_tone")
        self.assertEqual(effect.display_name, "冷暖分离")

        # 注册表与内容守卫：已登记的 effect + color 默认允许，不是结构 / 生成式操作
        self.assertIn("split_tone", available_effects())
        self.assertTrue(is_registered_operation(effect))
        self.assertTrue(ContentGuard().evaluate(effect).allowed)
        self.assertFalse(bool(getattr(effect, "generative", False)))
        self.assertFalse(bool(getattr(effect, "modifies_structure", False)))

        # 冻结 dataclass：不可原地修改参数；相同参数可哈希且相等
        with self.assertRaises(FrozenInstanceError):
            setattr(effect, "strength", 1.0)
        first = SplitToneEffect(strength=0.8, shadow_hue=210.0, balance=0.2)
        second = SplitToneEffect(strength=0.8, shadow_hue=210.0, balance=0.2)
        self.assertEqual(first, second)
        self.assertEqual(hash(first), hash(second))
        self.assertNotEqual(first, SplitToneEffect(strength=0.8, shadow_hue=210.0, balance=0.1))

    def test_identity_when_strength_or_both_tints_are_zero(self) -> None:
        pixels = _color_scene(8, 10)
        snapshot = pixels.copy()
        cases = (
            SplitToneEffect(),
            SplitToneEffect(strength=0.0),
            SplitToneEffect(
                strength=0.0,
                shadow_hue=200.0,
                shadow_tint=0.8,
                highlight_hue=30.0,
                highlight_tint=0.8,
                balance=0.7,
            ),
            SplitToneEffect(strength=1.0, shadow_tint=0.0, highlight_tint=0.0),
            SplitToneEffect(
                strength=0.8,
                shadow_tint=0.0,
                highlight_tint=0.0,
                shadow_hue=120.0,
                highlight_hue=300.0,
                balance=-1.0,
            ),
        )
        for effect in cases:
            with self.subTest(effect=effect):
                result = effect.apply(pixels)
                self.assertIsNot(result, pixels)
                self.assertEqual(result.dtype, np.float32)
                np.testing.assert_array_equal(result, pixels)
                self.assertTrue(np.array_equal(pixels, snapshot))

    def test_parameter_validation_and_invalid_inputs(self) -> None:
        # 边界值与整数输入应被接受并归一化为 float
        valid = (
            SplitToneEffect(
                strength=0.0,
                shadow_hue=0.0,
                shadow_tint=0.0,
                highlight_hue=0.0,
                highlight_tint=0.0,
                balance=-1.0,
            ),
            SplitToneEffect(
                strength=1.0,
                shadow_hue=360.0,
                shadow_tint=1.0,
                highlight_hue=360.0,
                highlight_tint=1.0,
                balance=1.0,
            ),
            SplitToneEffect(
                strength=1,
                shadow_hue=220,
                shadow_tint=0,
                highlight_hue=45,
                highlight_tint=1,
                balance=0,
            ),
        )
        for effect in valid:
            for name in (
                "strength",
                "shadow_hue",
                "shadow_tint",
                "highlight_hue",
                "highlight_tint",
                "balance",
            ):
                self.assertIsInstance(getattr(effect, name), float)

        invalid_overrides = (
            {"strength": -0.01},
            {"strength": 1.01},
            {"shadow_hue": -0.1},
            {"shadow_hue": 360.1},
            {"shadow_tint": -0.01},
            {"shadow_tint": 1.01},
            {"highlight_hue": -0.1},
            {"highlight_hue": 360.1},
            {"highlight_tint": -0.01},
            {"highlight_tint": 1.01},
            {"balance": -1.01},
            {"balance": 1.01},
            {"strength": True},
            {"shadow_tint": False},
            {"balance": True},
            {"strength": "0.5"},
            {"shadow_hue": None},
            {"highlight_tint": [0.5]},
            {"strength": float("nan")},
            {"shadow_hue": float("inf")},
            {"balance": float("-inf")},
        )
        for overrides in invalid_overrides:
            with self.subTest(overrides=overrides):
                with self.assertRaises(AdjustmentError):
                    SplitToneEffect(**overrides)  # type: ignore[arg-type]

        # from_params / 反序列化路径同样抛出 AdjustmentError（不泄漏 TypeError）
        for params in (
            {"strength": 1.5},
            {"shadow_tint": -0.2},
            {"balance": 2.0},
            {"strength": "high"},
            {"unknown_field": 1.0},
        ):
            with self.subTest(params=params):
                with self.assertRaises(AdjustmentError):
                    SplitToneEffect.from_params(params)
        with self.assertRaises(AdjustmentError):
            SplitToneEffect.from_params(["strength", 1.0])  # type: ignore[arg-type]

        # apply 的输入校验（形状 / 空图 / 负值 / 非有限值）
        effect = SplitToneEffect(strength=1.0)
        invalid_inputs = (
            np.zeros((4, 4), dtype=np.float32),
            np.zeros((4, 4, 4), dtype=np.float32),
            np.zeros((0, 0, 3), dtype=np.float32),
            np.full((1, 1, 3), np.nan, dtype=np.float32),
            np.full((1, 1, 3), np.inf, dtype=np.float32),
            np.full((1, 1, 3), -0.05, dtype=np.float32),
        )
        for bad in invalid_inputs:
            with self.subTest(shape=bad.shape):
                with self.assertRaises(AdjustmentError):
                    effect.apply(bad)

    def test_serialization_round_trip(self) -> None:
        effect = SplitToneEffect(
            strength=0.85,
            shadow_hue=205.0,
            shadow_tint=0.6,
            highlight_hue=38.0,
            highlight_tint=0.5,
            balance=-0.25,
        )
        payload = json.loads(json.dumps(effect.to_dict()))
        self.assertEqual(payload["type"], "split_tone")
        self.assertEqual(
            set(payload["params"]),
            {
                "strength",
                "shadow_hue",
                "shadow_tint",
                "highlight_hue",
                "highlight_tint",
                "balance",
            },
        )
        self.assertTrue(all(isinstance(value, float) for value in payload["params"].values()))

        restored = adjustment_from_dict(payload)
        self.assertIs(type(restored), SplitToneEffect)
        self.assertEqual(restored, effect)
        self.assertEqual(restored.to_dict(), effect.to_dict())
        self.assertTrue(is_registered_operation(restored))
        self.assertTrue(ContentGuard().evaluate(restored).allowed)
        self.assertEqual(SplitToneEffect.from_params(payload["params"]), effect)

        # 往返后像素结果一致（可复现、不依赖对象身份）
        pixels = _color_scene(6, 8)
        np.testing.assert_array_equal(restored.apply(pixels), effect.apply(pixels))

        # 默认参数也能往返
        default_restored = adjustment_from_dict(
            json.loads(json.dumps(SplitToneEffect().to_dict()))
        )
        self.assertEqual(default_restored, SplitToneEffect())


class SplitToneDirectionTests(unittest.TestCase):
    """冷暖方向、色相 / tint 独立性与 balance 分界。"""

    def test_default_cool_shadows_and_warm_highlights(self) -> None:
        patches = _gray_colors(0.18, 0.50, 0.82)
        out = SplitToneEffect(strength=1.0).apply(patches)
        shadow, mid, highlight = out[0, 0], out[0, 1], out[0, 2]

        # 阴影：冷色（OKLab 色相约 220°，蓝 > 红）
        self.assertGreater(_pixel_chroma(shadow), 0.03)
        self.assertLessEqual(_hue_distance(_pixel_hue(shadow), 220.0), 2.0)
        self.assertLess(float(shadow[0] - shadow[2]), -0.08)
        self.assertGreater(float(shadow[2]), float(shadow[0]))

        # 高光：暖色（OKLab 色相约 45°，红 > 蓝）
        self.assertGreater(_pixel_chroma(highlight), 0.03)
        self.assertLessEqual(_hue_distance(_pixel_hue(highlight), 45.0), 2.0)
        self.assertGreater(float(highlight[0] - highlight[2]), 0.10)
        self.assertGreater(float(highlight[0]), float(highlight[2]))

        # 中间调几乎保持中性
        self.assertLess(_pixel_chroma(mid), 0.005)

        # 默认 tint=0.35 时强度克制：叠加色度不超过 0.05
        self.assertLess(_pixel_chroma(shadow), 0.05)
        self.assertLess(_pixel_chroma(highlight), 0.05)

    def test_reverse_direction_warm_shadows_and_cool_highlights(self) -> None:
        patches = _gray_colors(0.18, 0.50, 0.82)
        reverse = SplitToneEffect(
            strength=1.0,
            shadow_hue=30.0,
            highlight_hue=220.0,
            shadow_tint=0.6,
            highlight_tint=0.6,
        )
        out = reverse.apply(patches)
        shadow, mid, highlight = out[0, 0], out[0, 1], out[0, 2]

        # 阴影：暖色（约 30°，红 > 蓝）；高光：冷色（约 220°，蓝 > 红）
        self.assertLessEqual(_hue_distance(_pixel_hue(shadow), 30.0), 2.0)
        self.assertLessEqual(_hue_distance(_pixel_hue(highlight), 220.0), 2.0)
        self.assertGreater(float(shadow[0] - shadow[2]), 0.10)
        self.assertLess(float(highlight[0] - highlight[2]), -0.15)
        self.assertLess(_pixel_chroma(mid), 0.005)

        # 与默认方向（冷阴影 / 暖高光）的符号正好相反
        default_out = SplitToneEffect(
            strength=1.0, shadow_tint=0.6, highlight_tint=0.6
        ).apply(patches)
        self.assertLess(float(default_out[0, 0, 0] - default_out[0, 0, 2]), -0.10)
        self.assertGreater(float(default_out[0, 2, 0] - default_out[0, 2, 2]), 0.15)
        self.assertGreater(float(shadow[0] - shadow[2]), 0.10)
        self.assertLess(float(highlight[0] - highlight[2]), -0.15)

    def test_hue_angles_drive_tint_direction(self) -> None:
        patches = _gray_colors(0.18, 0.82)
        custom = SplitToneEffect(
            strength=1.0,
            shadow_hue=120.0,
            shadow_tint=0.5,
            highlight_hue=300.0,
            highlight_tint=0.5,
        ).apply(patches)
        self.assertLessEqual(_hue_distance(_pixel_hue(custom[0, 0]), 120.0), 2.0)
        self.assertLessEqual(_hue_distance(_pixel_hue(custom[0, 1]), 300.0), 2.0)
        self.assertGreater(_pixel_chroma(custom[0, 0]), 0.03)
        self.assertGreater(_pixel_chroma(custom[0, 1]), 0.03)

        # 0° 与 360° 等价（同一方向）
        zero = SplitToneEffect(
            strength=1.0,
            shadow_hue=0.0,
            shadow_tint=0.5,
            highlight_hue=360.0,
            highlight_tint=0.5,
        ).apply(patches)
        full_turn = SplitToneEffect(
            strength=1.0,
            shadow_hue=360.0,
            shadow_tint=0.5,
            highlight_hue=0.0,
            highlight_tint=0.5,
        ).apply(patches)
        np.testing.assert_allclose(zero, full_turn, atol=1e-5)
        self.assertLessEqual(_hue_distance(_pixel_hue(zero[0, 0]), 0.0), 2.0)

    def test_shadow_and_highlight_tints_are_independent(self) -> None:
        patches = _gray_colors(0.18, 0.50, 0.82)
        original = patches.copy()

        shadow_only = SplitToneEffect(
            strength=1.0, shadow_tint=0.6, highlight_tint=0.0
        ).apply(patches)
        self.assertGreater(_pixel_chroma(shadow_only[0, 0]), 0.03)
        self.assertLess(_pixel_chroma(shadow_only[0, 2]), 1e-4)
        np.testing.assert_allclose(shadow_only[0, 2], original[0, 2], atol=1e-5)
        self.assertLess(_pixel_chroma(shadow_only[0, 1]), 0.002)

        highlight_only = SplitToneEffect(
            strength=1.0, shadow_tint=0.0, highlight_tint=0.6
        ).apply(patches)
        self.assertGreater(_pixel_chroma(highlight_only[0, 2]), 0.03)
        self.assertLess(_pixel_chroma(highlight_only[0, 0]), 1e-4)
        np.testing.assert_allclose(highlight_only[0, 0], original[0, 0], atol=1e-5)
        self.assertLess(_pixel_chroma(highlight_only[0, 1]), 0.002)

        # 只给高光染色时，阴影仍保持阴影色相定义的方向（无染色）；反之亦然
        self.assertLess(_pixel_chroma(shadow_only[0, 0]), 0.06)
        self.assertLess(float(shadow_only[0, 0, 0] - shadow_only[0, 0, 2]), 0.0)

    def test_strength_and_tint_scale_monotonically(self) -> None:
        patches = _gray_colors(0.18, 0.82)

        def chromas(effect: SplitToneEffect) -> tuple[float, float]:
            out = effect.apply(patches)
            return _pixel_chroma(out[0, 0]), _pixel_chroma(out[0, 1])

        strengths = [0.25, 0.5, 0.75, 1.0]
        sequence = [chromas(SplitToneEffect(strength=s)) for s in strengths]
        for index in range(1, len(sequence)):
            for channel in (0, 1):
                self.assertGreater(sequence[index][channel], sequence[index - 1][channel])
        self.assertLess(sequence[0][0], sequence[-1][0])
        self.assertLess(sequence[0][1], sequence[-1][1])

        tints = [0.2, 0.5, 0.8]
        tint_sequence = [
            chromas(SplitToneEffect(strength=1.0, shadow_tint=t, highlight_tint=t))
            for t in tints
        ]
        for index in range(1, len(tint_sequence)):
            for channel in (0, 1):
                self.assertGreater(tint_sequence[index][channel], tint_sequence[index - 1][channel])

        # tint=0 时对应范围无量；strength=0 时全图恒等（不经过 OKLab 往返）
        zero_out = SplitToneEffect(strength=0.0).apply(patches)
        np.testing.assert_array_equal(zero_out, patches)
        self.assertLess(_pixel_chroma(zero_out[0, 0]), 1e-5)
        self.assertLess(_pixel_chroma(zero_out[0, 1]), 1e-5)

    def test_balance_moves_shadow_highlight_boundary(self) -> None:
        patches = _gray_colors(0.50, 0.30, 0.70)
        base = {"strength": 1.0, "shadow_tint": 0.7, "highlight_tint": 0.7}
        out_minus = SplitToneEffect(**base, balance=-1.0).apply(patches)
        out_zero = SplitToneEffect(**base, balance=0.0).apply(patches)
        out_plus = SplitToneEffect(**base, balance=1.0).apply(patches)

        # 中灰 0.50：负 balance → 被当作阴影染冷色；默认几乎中性；正 balance → 被当作高光染暖色
        mid_minus, mid_zero, mid_plus = out_minus[0, 0], out_zero[0, 0], out_plus[0, 0]
        self.assertGreater(_pixel_chroma(mid_minus), 0.02)
        self.assertLessEqual(_hue_distance(_pixel_hue(mid_minus), 220.0), 3.0)
        self.assertLess(_pixel_chroma(mid_zero), 0.003)
        self.assertGreater(_pixel_chroma(mid_plus), 0.03)
        self.assertLessEqual(_hue_distance(_pixel_hue(mid_plus), 45.0), 3.0)

        # 暗部 0.30：负 balance 更偏阴影（冷、更强），正 balance 更弱（分界下移）
        dark_minus, dark_zero, dark_plus = out_minus[0, 1], out_zero[0, 1], out_plus[0, 1]
        self.assertGreater(_pixel_chroma(dark_minus), _pixel_chroma(dark_zero))
        self.assertGreater(_pixel_chroma(dark_zero), _pixel_chroma(dark_plus))
        self.assertLessEqual(_hue_distance(_pixel_hue(dark_minus), 220.0), 3.0)

        # 亮部 0.70：正 balance 更偏高光（暖、更强），负 balance 更弱（分界上移）
        bright_minus, bright_zero, bright_plus = out_minus[0, 2], out_zero[0, 2], out_plus[0, 2]
        self.assertGreater(_pixel_chroma(bright_plus), _pixel_chroma(bright_zero))
        self.assertGreater(_pixel_chroma(bright_zero), _pixel_chroma(bright_minus))
        self.assertLessEqual(_hue_distance(_pixel_hue(bright_plus), 45.0), 3.0)

        # 中灰处正 balance 单调增强高光染色
        monotonic = [
            _pixel_chroma(SplitToneEffect(**base, balance=b).apply(_gray(0.50)))
            for b in (0.0, 0.25, 0.5, 0.75, 1.0)
        ]
        self.assertEqual(monotonic, sorted(monotonic))
        self.assertGreater(monotonic[-1], monotonic[0] * 10.0)


class SplitToneToneAndNeutralTests(unittest.TestCase):
    """亮度保持、中性 / 极端亮度保护、逐像素与高光余量。"""

    def test_preserves_oklab_lightness(self) -> None:
        gray = _gray_ramp()
        gray_lightness = _lightness(gray)
        for effect in (
            SplitToneEffect(strength=1.0),
            SplitToneEffect(
                strength=1.0,
                shadow_tint=0.8,
                highlight_tint=0.8,
                balance=0.7,
            ),
            SplitToneEffect(
                strength=1.0,
                shadow_hue=30.0,
                highlight_hue=220.0,
                shadow_tint=0.8,
                highlight_tint=0.8,
                balance=-0.7,
            ),
        ):
            with self.subTest(effect=effect):
                out = effect.apply(gray)
                difference = np.abs(_lightness(out) - gray_lightness)
                self.assertLess(float(difference.max()), 0.005)
                self.assertLess(float(difference.mean()), 0.001)

        scene = _color_scene()
        scene_lightness = _lightness(scene)
        cases = (
            (SplitToneEffect(strength=1.0), 0.005),
            (SplitToneEffect(strength=1.0, shadow_tint=0.7, highlight_tint=0.7), 0.006),
            (
                SplitToneEffect(
                    strength=1.0, shadow_tint=1.0, highlight_tint=1.0, balance=1.0
                ),
                0.02,
            ),
            (
                SplitToneEffect(
                    strength=1.0, shadow_tint=1.0, highlight_tint=1.0, balance=-1.0
                ),
                0.02,
            ),
        )
        for effect, max_tolerance in cases:
            with self.subTest(effect=effect):
                out = effect.apply(scene)
                out_lightness = _lightness(out)
                difference = np.abs(out_lightness - scene_lightness)
                self.assertLess(float(difference.max()), max_tolerance)
                self.assertLess(float(difference.mean()), 0.003)
                # 整体平均亮度不发生系统性漂移（既不整体压暗也不整体提亮）
                self.assertLess(abs(float(out_lightness.mean() - scene_lightness.mean())), 0.002)

    def test_protects_pure_black_and_white(self) -> None:
        effects = (
            SplitToneEffect(strength=1.0, shadow_tint=1.0, highlight_tint=1.0),
            SplitToneEffect(
                strength=1.0,
                shadow_tint=1.0,
                highlight_tint=1.0,
                balance=1.0,
            ),
            SplitToneEffect(
                strength=1.0,
                shadow_tint=1.0,
                highlight_tint=1.0,
                balance=-1.0,
            ),
            SplitToneEffect(
                strength=1.0,
                shadow_hue=30.0,
                highlight_hue=220.0,
                shadow_tint=1.0,
                highlight_tint=1.0,
            ),
            SplitToneEffect(
                strength=1.0,
                shadow_hue=120.0,
                highlight_hue=300.0,
                shadow_tint=1.0,
                highlight_tint=1.0,
            ),
        )
        for effect in effects:
            with self.subTest(effect=effect):
                black = effect.apply(_gray(0.0))
                white = effect.apply(_gray(1.0))
                np.testing.assert_allclose(black, 0.0, atol=1e-6)
                np.testing.assert_allclose(white, 1.0, atol=1e-6)

        # 与其它像素混合时，纯黑 / 纯白像素仍保持不被染色；邻近的阴影 / 高光仍被染色
        corners = np.array(
            [[[0.0, 0.0, 0.0], [1.0, 1.0, 1.0]], [[0.18, 0.18, 0.18], [0.85, 0.85, 0.85]]],
            dtype=np.float32,
        )
        out = SplitToneEffect(strength=1.0, shadow_tint=1.0, highlight_tint=1.0).apply(corners)
        np.testing.assert_allclose(out[0, 0], [0.0, 0.0, 0.0], atol=1e-6)
        np.testing.assert_allclose(out[0, 1], [1.0, 1.0, 1.0], atol=1e-6)
        self.assertGreater(_pixel_chroma(out[1, 0]), 0.03)
        self.assertGreater(_pixel_chroma(out[1, 1]), 0.03)

    def test_near_black_and_near_white_are_gradually_protected(self) -> None:
        effect = SplitToneEffect(strength=1.0)  # 默认 tint=0.35，strength=1.0

        # 近黑：从纯黑向上，染色量单调增加；越靠近纯黑保护越强
        dark_levels = (0.0, 0.01, 0.02, 0.03, 0.05, 0.08, 0.10, 0.15)
        dark_out = effect.apply(_gray_colors(*dark_levels))
        dark_chromas = [_pixel_chroma(dark_out[0, index]) for index in range(len(dark_levels))]
        self.assertLess(dark_chromas[0], 1e-7)
        for index in range(1, len(dark_chromas) - 1):
            self.assertLess(dark_chromas[index], dark_chromas[index + 1])
        self.assertLess(dark_chromas[0], 0.01)
        self.assertLess(dark_chromas[2], 0.45 * dark_chromas[-1])  # sRGB 0.02 vs 0.15
        self.assertLess(dark_chromas[4], 0.70 * dark_chromas[-1])  # sRGB 0.05 vs 0.15
        self.assertLess(dark_chromas[1], 0.35 * dark_chromas[-1])  # sRGB 0.01 vs 0.15

        # 近白：高光染色在 sRGB≈0.85 附近达到峰值，向纯白单调衰减并被保护
        bright_levels = (0.82, 0.85, 0.90, 0.95, 0.98, 0.99, 1.0)
        bright_out = effect.apply(_gray_colors(*bright_levels))
        bright_chromas = [
            _pixel_chroma(bright_out[0, index]) for index in range(len(bright_levels))
        ]
        self.assertLess(bright_chromas[0], bright_chromas[1])
        for index in range(1, len(bright_chromas) - 1):
            self.assertGreater(bright_chromas[index], bright_chromas[index + 1])
        self.assertLess(bright_chromas[-1], 1e-7)
        peak = bright_chromas[1]
        self.assertLess(bright_chromas[4], 0.10 * peak)  # sRGB 0.98 vs 0.85
        self.assertLess(bright_chromas[3], 0.35 * peak)  # sRGB 0.95 vs 0.85
        self.assertLess(bright_chromas[2], 0.80 * peak)  # sRGB 0.90 vs 0.85

    def test_midtones_stay_mostly_neutral(self) -> None:
        effect = SplitToneEffect(strength=1.0)
        ramp = _gray_ramp()
        chroma = _chroma(effect.apply(ramp))

        # 中灰附近（sRGB 0.45–0.55）仅带极少量色度
        for value in (0.45, 0.50, 0.55):
            index = int(round(value * 255))
            self.assertLess(float(chroma[index]), 0.006, msg=f"sRGB {value}")

        # 中间调带（sRGB 0.42–0.58）最大染色远小于阴影 / 高光峰值
        mid_slice = slice(int(round(0.42 * 255)), int(round(0.58 * 255)) + 1)
        shadow_slice = slice(int(round(0.12 * 255)), int(round(0.20 * 255)) + 1)
        highlight_slice = slice(int(round(0.80 * 255)), int(round(0.90 * 255)) + 1)
        self.assertLess(float(chroma[mid_slice].max()), 0.01)
        self.assertGreater(float(chroma[shadow_slice].mean()), 0.03)
        self.assertGreater(float(chroma[highlight_slice].mean()), 0.03)
        self.assertLess(float(chroma[mid_slice].mean()), 0.003)

        # 中灰染色量不到阴影 / 高光峰值的 5%
        mid_chroma = _pixel_chroma(effect.apply(_gray(0.50)))
        shadow_chroma = _pixel_chroma(effect.apply(_gray(0.18)))
        highlight_chroma = _pixel_chroma(effect.apply(_gray(0.85)))
        self.assertLess(mid_chroma, 0.05 * shadow_chroma)
        self.assertLess(mid_chroma, 0.05 * highlight_chroma)

    def test_pointwise_deterministic_and_structure_preserving(self) -> None:
        effect = SplitToneEffect(
            strength=1.0,
            shadow_tint=0.7,
            highlight_tint=0.7,
            balance=0.2,
        )
        scene = _color_scene(12, 16)
        snapshot = scene.copy()

        first = effect.apply(scene)
        second = effect.apply(scene)
        # 确定性：同一输入重复运行逐位一致
        self.assertTrue(np.array_equal(first, second))
        # 不原地修改输入
        self.assertTrue(np.array_equal(scene, snapshot))
        self.assertIsNot(first, scene)
        self.assertEqual(first.shape, scene.shape)
        self.assertEqual(first.dtype, np.float32)
        self.assertTrue(np.isfinite(first).all())

        # 逐像素：单像素输出与整图对应像素一致，邻域不影响结果（无光晕 / 无空间混合）
        for y, x in ((0, 0), (6, 8), (11, 15)):
            single = effect.apply(scene[y : y + 1, x : x + 1])
            np.testing.assert_allclose(single[0, 0], first[y, x], atol=1e-5)

        isolated = np.full((5, 5, 3), 0.6, dtype=np.float32)
        isolated[2, 2] = (0.85, 0.85, 0.85)
        surrounded = np.full((5, 5, 3), 0.2, dtype=np.float32)
        surrounded[2, 2] = (0.85, 0.85, 0.85)
        np.testing.assert_allclose(
            effect.apply(isolated)[2, 2],
            effect.apply(surrounded)[2, 2],
            atol=1e-6,
        )

    def test_preserves_extended_highlight_headroom(self) -> None:
        effect = SplitToneEffect(strength=1.0, shadow_tint=0.6, highlight_tint=0.6)
        pixels = np.array(
            [
                [
                    [1.2, 0.6, 0.3],  # 带余量的暖扩展高光
                    [1.5, 1.5, 1.5],  # 超白中性高光
                    [1.0, 0.85, 0.7],  # 普通高光
                    [1.1, 1.1, 1.1],  # 轻微超白中性
                    [1.0, 0.8, 0.6],
                ]
            ],
            dtype=np.float32,
        )
        out = effect.apply(pixels)
        self.assertTrue(np.isfinite(out).all())
        self.assertGreaterEqual(float(out.min()), 0.0)
        self.assertGreater(float(out.max()), 1.0)

        # 超白中性高光不染色（高光保护），余量原样保留
        np.testing.assert_allclose(out[0, 1], [1.5, 1.5, 1.5], atol=1e-5)
        np.testing.assert_allclose(out[0, 3], [1.1, 1.1, 1.1], atol=1e-5)
        # 带色扩展高光：>1 的余量原样加回，不因内部 [0,1] 处理丢失
        clipped_base = np.minimum(pixels, 1.0)
        out_base = effect.apply(clipped_base)
        excess = np.maximum(pixels - 1.0, 0.0)
        np.testing.assert_allclose(out - out_base, excess, atol=1e-5)
        self.assertGreater(float(out[0, 0, 0]), 1.15)

        # 普通（未触顶）高光仍按暖色方向染色：R-B 增大
        in_range_highlight = np.array([[[0.85, 0.82, 0.78]]], dtype=np.float32)
        warmed = effect.apply(in_range_highlight)
        self.assertGreater(
            float(warmed[0, 0, 0] - warmed[0, 0, 2]),
            float(in_range_highlight[0, 0, 0] - in_range_highlight[0, 0, 2]),
        )

        # 与之对照：纯 [0,1] 输入输出严格留在 [0,1]
        in_range = _color_scene(6, 8)
        in_range_out = effect.apply(in_range)
        self.assertGreaterEqual(float(in_range_out.min()), 0.0)
        self.assertLessEqual(float(in_range_out.max()), 1.0)


class SplitToneRobustnessTests(unittest.TestCase):
    """极端参数、裁切边界与 Editor / 蒙版集成。"""

    def test_default_strength_does_not_clip_neutral_or_mild_scenes(self) -> None:
        gray = _gray_ramp()
        neutral_out = SplitToneEffect(strength=1.0).apply(gray)
        # 除纯黑 (0) 与纯白 (1) 两个端点外，中性灰阶没有任何通道撞到 0 / 1
        interior = neutral_out[1:-1]
        self.assertGreater(float(interior.min()), 0.001)
        self.assertLess(float(interior.max()), 0.999)
        np.testing.assert_allclose(neutral_out[0, 0], [0.0, 0.0, 0.0], atol=1e-6)
        np.testing.assert_allclose(neutral_out[-1, 0], [1.0, 1.0, 1.0], atol=1e-6)

        # 低彩度中间调场景：默认强度在任意 balance 下都不出现通道边界化
        mild = _mild_scene()
        for balance in (-1.0, -0.5, 0.0, 0.5, 1.0):
            with self.subTest(balance=balance):
                out = SplitToneEffect(strength=1.0, balance=balance).apply(mild)
                self.assertTrue(np.isfinite(out).all())
                self.assertGreater(float(out.min()), 0.001)
                self.assertLess(float(out.max()), 0.999)

        # 默认参数下，灰阶整体色度峰值保持在克制的范围内（约 0.042）
        peak_chroma = float(_chroma(neutral_out).max())
        self.assertGreater(peak_chroma, 0.03)
        self.assertLess(peak_chroma, 0.05)

    def test_extreme_parameters_are_bounded_without_gross_clipping(self) -> None:
        configs = (
            {"strength": 1.0, "shadow_tint": 1.0, "highlight_tint": 1.0},
            {
                "strength": 1.0,
                "shadow_tint": 1.0,
                "highlight_tint": 1.0,
                "balance": 1.0,
            },
            {
                "strength": 1.0,
                "shadow_tint": 1.0,
                "highlight_tint": 1.0,
                "balance": -1.0,
            },
            {
                "strength": 1.0,
                "shadow_hue": 0.0,
                "highlight_hue": 360.0,
                "shadow_tint": 1.0,
                "highlight_tint": 1.0,
            },
            {
                "strength": 1.0,
                "shadow_hue": 30.0,
                "highlight_hue": 220.0,
                "shadow_tint": 1.0,
                "highlight_tint": 1.0,
                "balance": 0.5,
            },
            {
                "strength": 1.0,
                "shadow_hue": 120.0,
                "highlight_hue": 300.0,
                "shadow_tint": 1.0,
                "highlight_tint": 1.0,
                "balance": -0.5,
            },
        )
        mild = _mild_scene()
        color = _color_scene()
        gray = _gray_ramp()

        for overrides in configs:
            effect = SplitToneEffect(**overrides)
            with self.subTest(config=overrides):
                for image in (mild, color, gray):
                    out = effect.apply(image)
                    self.assertEqual(out.shape, image.shape)
                    self.assertEqual(out.dtype, np.float32)
                    self.assertTrue(np.isfinite(out).all())
                    self.assertGreaterEqual(float(out.min()), 0.0)
                    self.assertLessEqual(float(out.max()), 1.0)

                    # 不爆炸：OKLab L 漂移有界（色域压缩 + 高光余量处理不会推爆亮度）
                    lightness_shift = np.abs(_lightness(out) - _lightness(image))
                    self.assertLess(float(lightness_shift.max()), 0.02)

                    # 色度增量有界：每像素最多叠加约 strength × tint × 0.12 的色度
                    chroma_gain = _chroma(out) - _chroma(image)
                    self.assertLessEqual(float(chroma_gain.max()), 0.13)

                # 无整像素被压成纯黑 / 纯白：合成输入本身不含纯黑纯白
                for image in (mild, color):
                    out = effect.apply(image)
                    self.assertEqual(int((out <= 0.001).all(axis=-1).sum()), 0)
                    self.assertEqual(int((out >= 0.999).all(axis=-1).sum()), 0)

                # 灰阶输入：只有原本的纯黑 / 纯白端点可能落在 0 / 1，不会新增整像素裁切
                gray_out = effect.apply(gray)
                self.assertEqual(int((gray_out <= 0.001).all(axis=-1).sum()), 1)
                self.assertEqual(int((gray_out >= 0.999).all(axis=-1).sum()), 1)

                # 通道触及边界来自 oklab_to_rgb 的柔和色域压缩（单通道收缩），
                # 在低彩度场景上比例有限；极端 tint=1 下也不会让整幅画面大面积撞边。
                mild_out = effect.apply(mild)
                mild_boundary = ((mild_out <= 0.001) | (mild_out >= 0.999)).any(axis=-1)
                self.assertLess(float(mild_boundary.mean()), 0.30)
                color_out = effect.apply(color)
                color_boundary = ((color_out <= 0.001) | (color_out >= 0.999)).any(axis=-1)
                self.assertLess(float(color_boundary.mean()), 0.40)

    def test_editor_integration_history_and_mask_localization(self) -> None:
        pixels = _color_scene(16, 20)
        original = pixels.copy()
        editor = Editor(make_image(pixels))
        effect = SplitToneEffect(strength=1.0, shadow_tint=0.6, highlight_tint=0.6)

        node_id = editor.add_adjustment(effect)
        self.assertEqual(len(editor.nodes), 1)
        self.assertEqual(editor.nodes[0].adjustment, effect)
        self.assertIsNone(editor.nodes[0].mask)
        # 原图只读、不被修改
        np.testing.assert_array_equal(editor.original.pixels, original)

        rendered = editor.render().pixels
        self.assertTrue(np.isfinite(rendered).all())
        self.assertEqual(rendered.dtype, np.float32)
        np.testing.assert_allclose(
            rendered, np.clip(effect.apply(original), 0.0, 1.0), atol=1e-6
        )
        self.assertGreater(float(_chroma(rendered).mean()), float(_chroma(original).mean()))

        # 撤销 / 重做：非破坏性，可恢复原图与效果结果
        self.assertTrue(editor.can_undo)
        self.assertTrue(editor.undo())
        np.testing.assert_allclose(editor.render().pixels, original, atol=1e-6)
        self.assertTrue(editor.can_redo)
        self.assertTrue(editor.redo())
        np.testing.assert_allclose(editor.render().pixels, rendered, atol=1e-6)

        # 节点蒙版：只对左半部分染色，右半部分保持原图（支持局部化）
        mask = MaskManager.create_rectangular(
            20, 16, 0, 0, 10, 16, feather=0.0, name="left_half"
        )
        editor.set_mask(node_id, mask)
        self.assertIsNotNone(editor.nodes[0].mask)
        masked = editor.render().pixels
        self.assertTrue(np.isfinite(masked).all())
        np.testing.assert_allclose(masked[:, 12:, :], original[:, 12:, :], atol=1e-6)
        self.assertFalse(np.allclose(masked[:, :8, :], original[:, :8, :]))
        self.assertGreater(
            float(_chroma(masked[:, :8, :]).mean()),
            float(_chroma(original[:, :8, :]).mean()),
        )


if __name__ == "__main__":
    unittest.main()
