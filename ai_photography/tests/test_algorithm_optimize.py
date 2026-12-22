"""自动调色自适应、16-bit 分析量化与热点路径精度。"""

from __future__ import annotations

import unittest

import numpy as np

from ai_photography import (
    AutoMaskPlanner,
    Editor,
    FilmicToneEffect,
    VibranceAdjustment,
    apply_auto_plan,
    rgb_to_oklab,
    oklab_to_rgb,
)
from ai_photography.auto.adapt import analyze_auto_tone
from ai_photography.core.oklab import compress_linear_rgb_to_srgb_gamut
from ai_photography.tests._helpers import make_image
from ai_photography.tests.test_auto_masks_stage8 import (
    color_landscape_pixels,
    monochrome_arch_pixels,
)

_LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


def already_good_pixels(height: int = 140, width: int = 180) -> np.ndarray:
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    y = yy / (height - 1)
    x = xx / (width - 1)
    pixels = np.stack(
        [
            0.16 + 0.52 * x,
            0.20 + 0.44 * y,
            0.18 + 0.34 * (1.0 - x) + 0.12 * y,
        ],
        axis=-1,
    ).astype(np.float32)
    return np.clip(pixels, 0.10, 0.88)


def _render_plan(image) -> np.ndarray:
    editor = Editor(image)
    apply_auto_plan(editor, AutoMaskPlanner().plan(image))
    return editor.render().pixels


class AutoToneAdaptTests(unittest.TestCase):
    def test_problem_photos_keep_full_repair_gains(self) -> None:
        color = analyze_auto_tone(make_image(color_landscape_pixels()))
        mono = analyze_auto_tone(make_image(monochrome_arch_pixels()))
        self.assertFalse(color.already_good)
        self.assertFalse(mono.already_good)
        self.assertEqual(color.base_gain, 1.0)
        self.assertEqual(color.shadow_gain, 1.0)
        self.assertEqual(mono.shadow_gain, 1.0)
        self.assertGreater(mono.dark_fraction, 0.05)

    def test_already_good_photo_reduces_processing(self) -> None:
        image = make_image(already_good_pixels())
        stats = analyze_auto_tone(image)
        self.assertTrue(stats.already_good)
        self.assertLess(stats.base_gain, 0.40)
        self.assertEqual(stats.glow_gain, 0.0)
        plan = AutoMaskPlanner().plan(image)
        self.assertIsNotNone(plan.adapt)
        self.assertTrue(plan.adapt.already_good)
        self.assertTrue(any("降低处理力度" in reason for reason in plan.skipped))
        self.assertNotIn("soft_glow", [step.operation.type_name for step in plan.steps])
        filmic = next(step for step in plan.steps if step.operation.type_name == "filmic_tone")
        self.assertLess(float(filmic.operation.strength), 0.40)
        after = _render_plan(image)
        mean_abs = float(np.mean(np.abs(after - image.pixels)))
        self.assertLess(mean_abs, 0.015)
        self.assertEqual(plan.to_dict()["adapt"]["already_good"], True)

    def test_crushed_landscape_still_opens_shadows(self) -> None:
        pixels = color_landscape_pixels()
        image = make_image(pixels)
        after = _render_plan(image)
        before_p05 = float(np.percentile(pixels @ _LUMA, 5))
        after_p05 = float(np.percentile(after @ _LUMA, 5))
        self.assertGreater(after_p05, before_p05 + 0.03)
        self.assertLess(float(((after @ _LUMA) < 0.02).mean()), 0.01)

    def test_analysis_validation_and_quantized_determinism(self) -> None:
        image = make_image(already_good_pixels())
        first = analyze_auto_tone(image)
        second = analyze_auto_tone(image)
        self.assertEqual(first, second)
        with self.assertRaises(TypeError):
            analyze_auto_tone("not-image")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            analyze_auto_tone(image, max_side=8)
        with self.assertRaises(TypeError):
            analyze_auto_tone(image, max_side=True)  # type: ignore[arg-type]


class HotPathAccuracyTests(unittest.TestCase):
    def test_oklab_round_trip_and_gamut_bounds(self) -> None:
        samples = np.array(
            [
                [0.20, 0.55, 0.20],
                [0.75, 0.45, 0.12],
                [0.18, 0.42, 0.85],
                [1.20, 0.60, 0.20],
            ],
            dtype=np.float32,
        )
        restored = oklab_to_rgb(rgb_to_oklab(samples[:3]))
        self.assertTrue(np.allclose(restored, samples[:3], atol=2e-3))
        linear = np.array([[1.4, 0.25, 0.15], [0.95, 0.15, -0.18]], dtype=np.float32)
        compressed = compress_linear_rgb_to_srgb_gamut(linear)
        self.assertGreaterEqual(float(compressed.min()), 0.0)
        self.assertLessEqual(float(compressed.max()), 1.0)

    def test_filmic_and_vibrance_remain_stable_on_gradient(self) -> None:
        pixels = already_good_pixels()
        filmic = FilmicToneEffect(strength=0.8, black_lift=0.018, shadow_lift=0.22)
        vibrance = VibranceAdjustment(amount=0.12, warm_protection=0.65)
        filmic_out = filmic.apply(pixels)
        vibrance_out = vibrance.apply(pixels)
        self.assertTrue(np.isfinite(filmic_out).all())
        self.assertTrue(np.isfinite(vibrance_out).all())
        self.assertGreaterEqual(float(filmic_out.min()), 0.0)
        self.assertGreaterEqual(float(vibrance_out.min()), 0.0)
        self.assertGreater(float((filmic_out @ _LUMA)[0, 0]), float((pixels @ _LUMA)[0, 0]))


if __name__ == "__main__":
    unittest.main()
