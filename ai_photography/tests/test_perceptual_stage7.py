"""第七阶段测试：感知友好的柔和写实算法（OKLab、胶片柔调、自然饱和度与预设）。

这些测试对应 user feedback："不够柔和、太多死黑、画面过于油腻"：
* 胶片柔调应抬黑位、托阴影、柔化高光、避免硬截断，并且逐像素无光晕；
* 自然饱和度应低彩度多提、高彩度克制、保护暖色记忆色，并尽量保持亮度 / 色相；
* 新预设不应出现死黑，且不再使用旧的硬对比 / 负阴影 / 普通饱和度配方。
"""

from __future__ import annotations

import json
import unittest

import numpy as np

from ai_photography import (
    AdjustmentError,
    AgentToolbox,
    ContentGuard,
    Editor,
    FilmicToneEffect,
    LookPreset,
    VibranceAdjustment,
    adjustment_from_dict,
    apply_look,
    build_look_adjustments,
    compress_linear_rgb_to_srgb_gamut,
    look_names,
    oklab_to_linear_rgb,
    oklab_to_rgb,
    oklch_to_oklab,
    rgb_to_oklab,
)
from ai_photography.tests._helpers import make_image

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


def _luminance(pixel: np.ndarray) -> float:
    return float(np.dot(np.asarray(pixel, dtype=np.float32), _LUMA_WEIGHTS))


def _ok_chroma(pixel: np.ndarray) -> float:
    lab = rgb_to_oklab(np.asarray(pixel, dtype=np.float32))
    return float(np.hypot(lab[..., 1], lab[..., 2]))


def _ok_lightness(pixel: np.ndarray) -> float:
    lab = rgb_to_oklab(np.asarray(pixel, dtype=np.float32))
    return float(lab[..., 0])


def _ok_hue_degrees(pixel: np.ndarray) -> float:
    lab = rgb_to_oklab(np.asarray(pixel, dtype=np.float32))
    return float(np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) % 360.0)


class OKLabTests(unittest.TestCase):
    def test_srgb_oklab_round_trip_and_neutral_axis(self) -> None:
        samples = np.array(
            [
                [0.20, 0.55, 0.20],
                [0.75, 0.45, 0.12],
                [0.18, 0.42, 0.85],
                [0.50, 0.50, 0.50],
                [0.95, 0.90, 0.82],
                [0.03, 0.03, 0.03],
            ],
            dtype=np.float32,
        )
        lab = rgb_to_oklab(samples)
        restored = oklab_to_rgb(lab)
        self.assertTrue(np.allclose(restored, samples, atol=2e-3))
        for gray in (0.0, 0.2, 0.5, 0.8, 1.0):
            neutral_lab = rgb_to_oklab(np.array([gray, gray, gray], dtype=np.float32))
            self.assertLess(abs(float(neutral_lab[1])), 2e-4)
            self.assertLess(abs(float(neutral_lab[2])), 2e-4)
        black_lab = rgb_to_oklab(np.zeros(3, dtype=np.float32))
        white_lab = rgb_to_oklab(np.ones(3, dtype=np.float32))
        self.assertAlmostEqual(float(black_lab[0]), 0.0, places=5)
        self.assertAlmostEqual(float(white_lab[0]), 1.0, places=3)

    def test_oklch_to_oklab_and_gamut_compression(self) -> None:
        lab = oklch_to_oklab(
            np.array([0.6], dtype=np.float32),
            np.array([0.1], dtype=np.float32),
            np.array([np.pi / 2], dtype=np.float32),
        )
        self.assertAlmostEqual(float(lab[0, 0]), 0.6, places=5)
        self.assertAlmostEqual(float(lab[0, 1]), 0.0, places=5)
        self.assertAlmostEqual(float(lab[0, 2]), 0.1, places=5)

        # 线性 RGB 超出色域时，柔和压缩应保持亮度且落入 [0,1]
        out_of_gamut = np.array(
            [[[1.4, 0.25, 0.15], [0.95, 0.15, -0.18]]], dtype=np.float32
        )
        before_luma = out_of_gamut @ _LUMA_WEIGHTS
        compressed = compress_linear_rgb_to_srgb_gamut(out_of_gamut)
        self.assertGreaterEqual(float(compressed.min()), 0.0)
        self.assertLessEqual(float(compressed.max()), 1.0)
        after_luma = compressed @ _LUMA_WEIGHTS
        self.assertTrue(np.allclose(after_luma, before_luma, atol=1e-4))

        # RGB -> OKLab 对扩展高光也可逆（进入 OKLab 前按 sRGB 扩展函数处理）
        extended = np.array([[1.2, 0.6, 0.2]], dtype=np.float32)
        self.assertTrue(np.isfinite(rgb_to_oklab(extended)).all())
        linear_back = oklab_to_linear_rgb(rgb_to_oklab(extended))
        self.assertTrue(np.isfinite(linear_back).all())


class FilmicToneTests(unittest.TestCase):
    def test_identity_validation_determinism_and_serialization(self) -> None:
        pixels = np.array(
            [[[0.0, 0.0, 0.0], [0.05, 0.06, 0.07], [0.5, 0.4, 0.3], [1.0, 0.9, 0.8]]],
            dtype=np.float32,
        )
        identity = FilmicToneEffect(strength=0.0).apply(pixels)
        self.assertTrue(np.allclose(identity, pixels))
        self.assertIsNot(identity, pixels)
        self.assertTrue(np.allclose(pixels[0, 1], [0.05, 0.06, 0.07]))

        effect = FilmicToneEffect(
            strength=0.75,
            black_lift=0.02,
            shadow_lift=0.35,
            highlight_rolloff=0.6,
            contrast=0.2,
            highlight_desaturation=0.25,
        )
        first = effect.apply(pixels)
        self.assertEqual(first.dtype, np.float32)
        self.assertTrue(np.isfinite(first).all())
        self.assertGreaterEqual(float(first.min()), 0.0)
        self.assertLessEqual(float(first.max()), 1.0)
        self.assertTrue(np.allclose(first, effect.apply(pixels)))
        self.assertTrue(np.allclose(apply_effect_on_single_pixel(effect, pixels[0, 1]), effect.apply(pixels)[0, 1]))
        self.assertTrue(np.allclose(pixels[0, 1], [0.05, 0.06, 0.07]))
        self.assertEqual(adjustment_from_dict(json.loads(json.dumps(effect.to_dict()))), effect)
        self.assertTrue(ContentGuard().evaluate(effect).allowed)
        self.assertEqual(effect.category, "effect")
        self.assertEqual(effect.effect_family, "tone")

        for overrides in (
            {"strength": -0.1},
            {"strength": 1.1},
            {"black_lift": -0.01},
            {"black_lift": 0.16},
            {"shadow_lift": -0.1},
            {"shadow_lift": 1.1},
            {"highlight_rolloff": 1.1},
            {"contrast": 0.81},
            {"highlight_desaturation": 1.1},
            {"contrast": True},
        ):
            with self.subTest(overrides=overrides):
                with self.assertRaises(AdjustmentError):
                    FilmicToneEffect(**overrides)  # type: ignore[arg-type]

    def test_lifts_blacks_opens_shadows_rolls_highlights_and_keeps_monotonic(self) -> None:
        black = np.zeros((1, 1, 3), dtype=np.float32)
        floor = FilmicToneEffect(strength=0.7, black_lift=0.03, shadow_lift=0.0, highlight_rolloff=0.0, contrast=0.0).apply(black)
        self.assertAlmostEqual(float(floor[0, 0, 0]), 0.021, places=4)
        no_floor = FilmicToneEffect(strength=0.7, black_lift=0.0, shadow_lift=0.0, highlight_rolloff=0.0, contrast=0.0).apply(black)
        self.assertAlmostEqual(float(no_floor[0, 0, 0]), 0.0, places=6)

        shadow = np.full((1, 1, 3), 0.05, dtype=np.float32)
        low_lift = FilmicToneEffect(strength=1.0, black_lift=0.0, shadow_lift=0.0, highlight_rolloff=0.0, contrast=0.0).apply(shadow)
        high_lift = FilmicToneEffect(strength=1.0, black_lift=0.0, shadow_lift=0.7, highlight_rolloff=0.0, contrast=0.0).apply(shadow)
        self.assertGreater(float(high_lift[0, 0, 0]), float(low_lift[0, 0, 0]))
        self.assertAlmostEqual(float(low_lift[0, 0, 0]), float(shadow[0, 0, 0]), places=5)
        self.assertGreater(float(high_lift[0, 0, 0]), float(shadow[0, 0, 0]))

        white = np.ones((1, 1, 3), dtype=np.float32)
        no_roll = FilmicToneEffect(strength=1.0, black_lift=0.0, shadow_lift=0.0, highlight_rolloff=0.0, contrast=0.0).apply(white)
        rolled = FilmicToneEffect(strength=1.0, black_lift=0.0, shadow_lift=0.0, highlight_rolloff=0.7, contrast=0.0).apply(white)
        self.assertAlmostEqual(float(no_roll[0, 0, 0]), 1.0, places=4)
        self.assertLess(float(rolled[0, 0, 0]), 0.97)
        self.assertGreater(float(rolled[0, 0, 0]), 0.85)

        ramp = np.linspace(0.0, 1.0, 128, dtype=np.float32)[:, None, None] * np.ones((1, 1, 3), dtype=np.float32)
        mapped = FilmicToneEffect(
            strength=1.0,
            black_lift=0.02,
            shadow_lift=0.25,
            highlight_rolloff=0.5,
            contrast=0.2,
        ).apply(ramp)
        differences = np.diff(mapped[:, 0, 0])
        self.assertTrue((differences >= -1e-6).all(), msg="影调曲线应保持单调，不应反转明暗顺序")
        self.assertGreaterEqual(float(mapped.min()), 0.019)
        self.assertGreater(float(mapped[32, 0, 0]), float(ramp[32, 0, 0]))  # 阴影区被托举
        self.assertLess(float(mapped[-1, 0, 0]), 1.0)  # 高光肩部压缩

    def test_contrast_highlight_desaturation_and_pointwise_no_halo(self) -> None:
        low = np.full((1, 1, 3), 0.25, dtype=np.float32)
        high = np.full((1, 1, 3), 0.75, dtype=np.float32)
        soft = FilmicToneEffect(strength=1.0, black_lift=0.0, shadow_lift=0.0, highlight_rolloff=0.0, contrast=0.0)
        firm = FilmicToneEffect(strength=1.0, black_lift=0.0, shadow_lift=0.0, highlight_rolloff=0.0, contrast=0.5)
        self.assertGreater(float(firm.apply(high)[0, 0, 0]) - float(firm.apply(low)[0, 0, 0]), float(soft.apply(high)[0, 0, 0]) - float(soft.apply(low)[0, 0, 0]))

        bright_warm = np.array([[[1.0, 0.85, 0.5]]], dtype=np.float32)
        no_desat = FilmicToneEffect(strength=1.0, black_lift=0.0, shadow_lift=0.0, highlight_rolloff=0.8, highlight_desaturation=0.0).apply(bright_warm)
        desat = FilmicToneEffect(strength=1.0, black_lift=0.0, shadow_lift=0.0, highlight_rolloff=0.8, highlight_desaturation=0.8).apply(bright_warm)
        self.assertLess(_ok_chroma(desat[0, 0]), _ok_chroma(no_desat[0, 0]))

        # 逐像素运算：邻域变化不影响中心像素，因此不会产生局部 tone mapping 的光晕
        effect = FilmicToneEffect(strength=1.0, black_lift=0.02, shadow_lift=0.3, highlight_rolloff=0.6, contrast=0.3, highlight_desaturation=0.3)
        isolated = np.full((5, 5, 3), 0.15, dtype=np.float32)
        isolated[2, 2] = (0.85, 0.55, 0.25)
        surrounded = np.full((5, 5, 3), 0.92, dtype=np.float32)
        surrounded[2, 2] = (0.85, 0.55, 0.25)
        self.assertTrue(np.allclose(effect.apply(isolated)[2, 2], effect.apply(surrounded)[2, 2]))


def apply_effect_on_single_pixel(effect: FilmicToneEffect, pixel: np.ndarray) -> np.ndarray:
    return effect.apply(np.asarray(pixel, dtype=np.float32).reshape(1, 1, 3))[0, 0]


class VibranceTests(unittest.TestCase):
    def test_identity_validation_gamut_and_serialization(self) -> None:
        pixels = np.array([[[0.5, 0.5, 0.5], [0.2, 0.6, 0.2]]], dtype=np.float32)
        identity = VibranceAdjustment(amount=0.0).apply(pixels)
        self.assertTrue(np.allclose(identity, pixels))
        self.assertIsNot(identity, pixels)

        effect = VibranceAdjustment(amount=0.6, warm_protection=0.7)
        first = effect.apply(pixels)
        self.assertTrue(np.allclose(first, effect.apply(pixels)))
        self.assertTrue(np.isfinite(first).all())
        self.assertGreaterEqual(float(first.min()), 0.0)
        self.assertLessEqual(float(first.max()), 1.0)
        self.assertTrue(np.allclose(pixels[0, 0], [0.5, 0.5, 0.5]))
        self.assertEqual(adjustment_from_dict(json.loads(json.dumps(effect.to_dict()))), effect)
        self.assertTrue(ContentGuard().evaluate(effect).allowed)
        self.assertEqual(effect.type_name, "vibrance")
        self.assertEqual(effect.effect_family, "color")

        for overrides in (
            {"amount": -1.1},
            {"amount": 1.1},
            {"warm_protection": -0.1},
            {"warm_protection": 1.1},
            {"amount": True},
        ):
            with self.subTest(overrides=overrides):
                with self.assertRaises(AdjustmentError):
                    VibranceAdjustment(**overrides)  # type: ignore[arg-type]

    def test_boosts_muted_more_than_saturated_and_protects_warm_colors(self) -> None:
        muted = np.array([[[0.42, 0.52, 0.40]]], dtype=np.float32)
        saturated = np.array([[[0.20, 0.65, 0.20]]], dtype=np.float32)
        effect = VibranceAdjustment(amount=0.8, warm_protection=0.8)
        muted_ratio = _ok_chroma(effect.apply(muted)[0, 0]) / _ok_chroma(muted[0, 0])
        saturated_ratio = _ok_chroma(effect.apply(saturated)[0, 0]) / _ok_chroma(saturated[0, 0])
        self.assertGreater(muted_ratio, saturated_ratio)
        self.assertGreater(muted_ratio, 1.1)

        warm = np.array([[[0.62, 0.52, 0.44]]], dtype=np.float32)
        green = np.array([[[0.45, 0.62, 0.42]]], dtype=np.float32)
        warm_ratio = _ok_chroma(effect.apply(warm)[0, 0]) / _ok_chroma(warm[0, 0])
        green_ratio = _ok_chroma(effect.apply(green)[0, 0]) / _ok_chroma(green[0, 0])
        self.assertLess(warm_ratio, green_ratio)
        self.assertGreater(warm_ratio, 1.0)

        no_protection = VibranceAdjustment(amount=0.8, warm_protection=0.0)
        self.assertGreater(
            _ok_chroma(no_protection.apply(warm)[0, 0]),
            _ok_chroma(effect.apply(warm)[0, 0]),
        )

    def test_preserves_lightness_hue_and_reduces_for_negative_amount(self) -> None:
        pixel = np.array([[[0.30, 0.55, 0.35]]], dtype=np.float32)
        effect = VibranceAdjustment(amount=0.5, warm_protection=0.6)
        adjusted = effect.apply(pixel)
        self.assertAlmostEqual(_ok_lightness(adjusted[0, 0]), _ok_lightness(pixel[0, 0]), delta=0.01)
        hue_delta = abs(_ok_hue_degrees(adjusted[0, 0]) - _ok_hue_degrees(pixel[0, 0]))
        self.assertLess(min(hue_delta, 360.0 - hue_delta), 2.0)
        self.assertGreater(_ok_chroma(adjusted[0, 0]), _ok_chroma(pixel[0, 0]))

        negative = VibranceAdjustment(amount=-0.6, warm_protection=0.6).apply(pixel)
        self.assertLess(_ok_chroma(negative[0, 0]), _ok_chroma(pixel[0, 0]))
        self.assertTrue(np.allclose(effect.apply(np.array([[[0.5, 0.5, 0.5]]], dtype=np.float32)), np.array([[[0.5, 0.5, 0.5]]], dtype=np.float32), atol=1e-4))


class SoftPresetTests(unittest.TestCase):
    def test_all_presets_use_filmic_and_vibrance_without_dead_black(self) -> None:
        self.assertEqual(len(look_names()), 9)
        self.assertIn("filmic", look_names())
        self.assertIn("mono", look_names())
        for name in look_names():
            with self.subTest(preset=name):
                editor = Editor(make_image())
                ids = apply_look(editor, name)
                self.assertGreater(len(ids), 0)
                types = [node.adjustment.type_name for node in editor.nodes]
                self.assertIn("filmic_tone", types)
                if name == "mono":
                    self.assertIn("bw_mix", types)
                    self.assertNotIn("vibrance", types)
                else:
                    self.assertIn("vibrance", types)
                self.assertNotIn("contrast", types)
                self.assertNotIn("highlights_shadows", types)
                self.assertNotIn("saturation", types)

                pixels = editor.render().pixels
                self.assertTrue(np.isfinite(pixels).all())
                self.assertGreaterEqual(float(pixels.min()), 0.0)
                self.assertLessEqual(float(pixels.max()), 1.0)
                # 不应出现全黑像素 / 极暗死黑（旧版硬对比 + 负阴影的典型问题）
                self.assertEqual(int((pixels.max(axis=-1) < 0.005).sum()), 0)
                luminance = pixels @ _LUMA_WEIGHTS
                self.assertEqual(int((luminance < 0.01).sum()), 0)
                # 预设的 filmic 黑位 > 0（"胶片柔调" 明确抬黑位）
                filmic = next(
                    node.adjustment
                    for node in editor.nodes
                    if node.adjustment.type_name == "filmic_tone"
                )
                self.assertGreater(float(filmic.black_lift), 0.0)
                self.assertGreater(float(filmic.shadow_lift), 0.0)
                self.assertGreater(float(filmic.highlight_rolloff), 0.0)
                if name != "mono":
                    self.assertGreater(float(filmic.highlight_desaturation), 0.0)

    def test_filmic_preset_is_softer_and_lifts_blacks_more_than_dramatic(self) -> None:
        filmic = {op.type_name: op.to_dict()["params"] for op in build_look_adjustments("filmic")}
        dramatic = {op.type_name: op.to_dict()["params"] for op in build_look_adjustments("dramatic")}
        self.assertGreater(filmic["filmic_tone"]["black_lift"], dramatic["filmic_tone"]["black_lift"])
        self.assertGreater(filmic["filmic_tone"]["shadow_lift"], dramatic["filmic_tone"]["shadow_lift"])
        self.assertLess(filmic["filmic_tone"]["contrast"], dramatic["filmic_tone"]["contrast"])
        self.assertLess(filmic["vibrance"]["amount"], dramatic["vibrance"]["amount"])

        # 自定义预设 / 临时配方也仍然支持，且所有底层操作被登记
        custom = LookPreset(
            name="custom_test",
            display_name="自定义",
            description="测试用",
            filmic_strength=0.8,
            filmic_contrast=0.2,
            vibrance=0.3,
        )
        operations = build_look_adjustments(custom)
        self.assertEqual([op.type_name for op in operations], ["filmic_tone", "vibrance"])
        for operation in operations:
            self.assertTrue(ContentGuard().evaluate(operation).allowed)


class AgentPerceptualToolTests(unittest.TestCase):
    def test_agent_can_add_filmic_tone_and_vibrance(self) -> None:
        editor = Editor(make_image())
        toolbox = AgentToolbox(editor)
        listed = toolbox.execute("list_operations")
        self.assertTrue(listed.ok)
        types = {item["type"] for item in listed.result["operations"]}
        self.assertIn("filmic_tone", types)
        self.assertIn("vibrance", types)
        self.assertEqual(len(types), 19)

        filmic = toolbox.execute(
            "add_adjustment",
            {
                "type": "filmic_tone",
                "params": {
                    "strength": 0.8,
                    "black_lift": 0.02,
                    "shadow_lift": 0.25,
                    "highlight_rolloff": 0.5,
                    "contrast": 0.15,
                    "highlight_desaturation": 0.2,
                },
            },
        )
        self.assertTrue(filmic.ok)
        vibrance = toolbox.execute(
            "add_adjustment", {"type": "vibrance", "params": {"amount": 0.35, "warm_protection": 0.7}}
        )
        self.assertTrue(vibrance.ok)
        self.assertEqual([node.adjustment.type_name for node in editor.nodes], ["filmic_tone", "vibrance"])
        self.assertEqual(len(editor.audit_entries), 2)
        rendered = editor.render().pixels
        self.assertEqual(int((rendered.max(axis=-1) < 0.005).sum()), 0)

        self.assertEqual(
            toolbox.execute("add_adjustment", {"type": "filmic_tone", "params": {"black_lift": 0.2}}).error.code,
            "invalid_arguments",
        )
        self.assertEqual(
            toolbox.execute("add_adjustment", {"type": "vibrance", "params": {"amount": 2}}).error.code,
            "invalid_arguments",
        )


if __name__ == "__main__":
    unittest.main()
