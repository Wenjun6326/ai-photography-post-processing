"""曝光、对比度、饱和度与调整注册表测试。"""

from __future__ import annotations

import unittest
from dataclasses import FrozenInstanceError

import numpy as np

from ai_photography import (
    Adjustment,
    AdjustmentError,
    ContrastAdjustment,
    ExposureAdjustment,
    SaturationAdjustment,
    UnknownAdjustmentError,
    adjustment_from_dict,
    available_adjustments,
)
from ai_photography.core.colorspace import linear_to_srgb, srgb_to_linear
from ai_photography.tests._helpers import gradient_pixels


class AdjustmentContractTests(unittest.TestCase):
    def test_registry_contains_only_implemented_adjustments(self) -> None:
        self.assertEqual(
            available_adjustments(),
            (
                "aerial_perspective",
                "bw_mix",
                "clarity",
                "contrast",
                "curves",
                "exposure",
                "filmic_tone",
                "foliage",
                "golden_hour",
                "highlights_shadows",
                "hsl",
                "mist",
                "saturation",
                "sky_tone",
                "soft_glow",
                "split_tone",
                "sunlight",
                "vibrance",
                "white_balance",
            ),
        )
        self.assertEqual(ExposureAdjustment.type_name, "exposure")
        self.assertEqual(ContrastAdjustment.type_name, "contrast")
        self.assertEqual(SaturationAdjustment.type_name, "saturation")
        self.assertEqual(ExposureAdjustment(0.0).effect_family, "tone")
        self.assertEqual(ContrastAdjustment(0.0).effect_family, "tone")
        self.assertEqual(SaturationAdjustment(0.0).effect_family, "color")

    def test_adjustment_base_is_abstract(self) -> None:
        with self.assertRaises(TypeError):
            Adjustment()  # type: ignore[abstract]

    def test_adjustment_objects_are_immutable(self) -> None:
        adjustment = ExposureAdjustment(0.5)
        with self.assertRaises(FrozenInstanceError):
            adjustment.exposure_ev = 1.0  # type: ignore[misc]

    def test_parameter_validation(self) -> None:
        valid_exposure = (-10, -0.5, 0, 0.5, 10)
        for value in valid_exposure:
            with self.subTest(valid_exposure=value):
                self.assertIsInstance(ExposureAdjustment(value).exposure_ev, float)

        invalid_exposure = (-10.1, 10.1, float("nan"), float("inf"), True, "0.5", None)
        for value in invalid_exposure:
            with self.subTest(invalid_exposure=value):
                with self.assertRaises(AdjustmentError):
                    ExposureAdjustment(value)  # type: ignore[arg-type]

        for adjustment_cls in (ContrastAdjustment, SaturationAdjustment):
            for value in (-1, 0, 1):
                with self.subTest(cls=adjustment_cls.__name__, valid=value):
                    self.assertIsInstance(adjustment_cls(value).amount, float)
            for value in (-1.01, 1.01, float("nan"), float("inf"), True, "0.2", None):
                with self.subTest(cls=adjustment_cls.__name__, invalid=value):
                    with self.assertRaises(AdjustmentError):
                        adjustment_cls(value)  # type: ignore[arg-type]

    def test_serialization_round_trip(self) -> None:
        cases = [
            (ExposureAdjustment(0.35), {"type": "exposure", "params": {"exposure_ev": 0.35}}),
            (ContrastAdjustment(-0.2), {"type": "contrast", "params": {"amount": -0.2}}),
            (SaturationAdjustment(0.4), {"type": "saturation", "params": {"amount": 0.4}}),
        ]
        for original, expected_dict in cases:
            with self.subTest(type_name=original.type_name):
                serialized = original.to_dict()
                self.assertEqual(serialized, expected_dict)
                restored = adjustment_from_dict(serialized)
                self.assertEqual(restored, original)
                self.assertIsInstance(restored, type(original))

        with self.assertRaises(UnknownAdjustmentError):
            adjustment_from_dict({"type": "generative_repaint", "params": {}})
        with self.assertRaises(AdjustmentError):
            adjustment_from_dict({"type": "exposure"})  # type: ignore[arg-type]
        with self.assertRaises(AdjustmentError):
            adjustment_from_dict({"params": {"amount": 0.1}})
        with self.assertRaises(AdjustmentError):
            adjustment_from_dict({"type": "exposure", "params": {"exposure_ev": 99}})
        with self.assertRaises(AdjustmentError):
            adjustment_from_dict({"type": "exposure", "params": {"unknown": 1}})
        with self.assertRaises(AdjustmentError):
            adjustment_from_dict("exposure")  # type: ignore[arg-type]

    def test_apply_rejects_invalid_working_buffers(self) -> None:
        adjustment = ExposureAdjustment(0.5)
        bad_buffers = [
            np.zeros((4, 4), dtype=np.float32),
            np.zeros((4, 4, 4), dtype=np.float32),
            np.zeros((0, 4, 3), dtype=np.float32),
            np.full((4, 4, 3), np.nan, dtype=np.float32),
            np.full((4, 4, 3), -0.01, dtype=np.float32),
        ]
        for buffer in bad_buffers:
            with self.subTest(shape=buffer.shape):
                with self.assertRaises(AdjustmentError):
                    adjustment.apply(buffer)

    def test_neutral_adjustments_are_exact_identity_copies(self) -> None:
        working = gradient_pixels()
        working[0, 0] = (0.0, 0.0, 0.0)
        working[0, 1] = (1.25, 0.5, 2.0)  # 允许扩展高光值
        working.setflags(write=False)
        for adjustment in (
            ExposureAdjustment(0.0),
            ContrastAdjustment(0.0),
            SaturationAdjustment(0.0),
        ):
            with self.subTest(type_name=adjustment.type_name):
                result = adjustment.apply(working)
                np.testing.assert_array_equal(result, working)
                self.assertIsNot(result, working)
                self.assertEqual(result.dtype, np.float32)

    def test_adjustments_do_not_mutate_read_only_input(self) -> None:
        working = gradient_pixels()
        original = working.copy()
        working.setflags(write=False)
        for adjustment in (
            ExposureAdjustment(0.7),
            ContrastAdjustment(0.3),
            SaturationAdjustment(0.4),
        ):
            with self.subTest(type_name=adjustment.type_name):
                result = adjustment.apply(working)
                self.assertEqual(result.shape, working.shape)
                self.assertEqual(result.dtype, np.float32)
                self.assertTrue(np.isfinite(result).all())
                self.assertGreaterEqual(float(result.min()), 0.0)
                np.testing.assert_array_equal(working, original)


class ExposureAdjustmentTests(unittest.TestCase):
    def test_exposure_is_computed_in_linear_light(self) -> None:
        pixels = gradient_pixels()
        plus_one = ExposureAdjustment(1.0).apply(pixels)
        expected_plus = linear_to_srgb(srgb_to_linear(pixels) * np.float32(2.0))
        np.testing.assert_allclose(plus_one, expected_plus, rtol=1e-6, atol=1e-6)

        minus_one = ExposureAdjustment(-1.0).apply(pixels)
        expected_minus = linear_to_srgb(srgb_to_linear(pixels) * np.float32(0.5))
        np.testing.assert_allclose(minus_one, expected_minus, rtol=1e-6, atol=1e-6)

        # 中灰 0.5 在 +1 EV 后应显著变亮
        mid_gray = np.full((1, 1, 3), 0.5, dtype=np.float32)
        lifted = ExposureAdjustment(1.0).apply(mid_gray)
        self.assertAlmostEqual(
            float(lifted[0, 0, 0]), float(linear_to_srgb(np.float32(2.0 * 0.214041))), places=5
        )

    def test_positive_exposure_brightens_and_preserves_highlight_headroom(self) -> None:
        pixels = gradient_pixels()
        result = ExposureAdjustment(2.0).apply(pixels)
        self.assertGreater(float(result.mean()), float(pixels.mean()))
        # apply 阶段不裁剪，白像素在线性光翻倍后超过 1.0，由流水线最终裁剪
        self.assertGreater(float(result.max()), 1.0)

    def test_exposure_round_trip(self) -> None:
        pixels = gradient_pixels()
        lifted = ExposureAdjustment(3.0).apply(pixels)
        restored = ExposureAdjustment(-3.0).apply(lifted)
        np.testing.assert_allclose(restored, pixels, rtol=1e-5, atol=1e-5)


class ContrastAdjustmentTests(unittest.TestCase):
    def test_contrast_scales_around_mid_gray(self) -> None:
        pixels = np.array([[[0.25, 0.5, 0.75]]], dtype=np.float32)

        increased = ContrastAdjustment(1.0).apply(pixels)
        np.testing.assert_allclose(increased, [[[0.0, 0.5, 1.0]]], atol=1e-6)

        decreased = ContrastAdjustment(-0.5).apply(pixels)
        np.testing.assert_allclose(decreased, [[[0.375, 0.5, 0.625]]], atol=1e-6)

        flattened = ContrastAdjustment(-1.0).apply(pixels)
        np.testing.assert_allclose(flattened, np.full_like(pixels, 0.5), atol=1e-6)

    def test_negative_clipped_but_highlight_headroom_kept(self) -> None:
        dark = np.array([[[0.1, 0.1, 0.1]]], dtype=np.float32)
        dark_out = ContrastAdjustment(1.0).apply(dark)
        np.testing.assert_allclose(dark_out, np.zeros_like(dark), atol=1e-6)

        bright = np.array([[[1.0, 1.0, 1.0]]], dtype=np.float32)
        bright_out = ContrastAdjustment(0.25).apply(bright)
        np.testing.assert_allclose(bright_out, np.full_like(bright, 1.125), atol=1e-6)

    def test_positive_contrast_increases_spread(self) -> None:
        pixels = gradient_pixels()
        result = ContrastAdjustment(0.5).apply(pixels)
        source_clipped = np.clip(pixels, 0.0, 1.0)
        self.assertGreater(float(np.std(result)), float(np.std(source_clipped)))


class SaturationAdjustmentTests(unittest.TestCase):
    LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

    def test_saturation_formula_and_grayscale(self) -> None:
        pixel = np.array([[[0.2, 0.5, 0.8]]], dtype=np.float32)
        luma = float((pixel[0, 0] * self.LUMA).sum())

        desaturated = SaturationAdjustment(-1.0).apply(pixel)
        np.testing.assert_allclose(desaturated, np.full_like(pixel, luma), atol=1e-6)

        boosted = SaturationAdjustment(0.5).apply(pixel)
        expected = luma + (pixel - luma) * 1.5
        np.testing.assert_allclose(boosted, expected, atol=1e-6)

    def test_positive_saturation_increases_color_spread(self) -> None:
        pixels = gradient_pixels()
        result = SaturationAdjustment(0.5).apply(pixels)
        spread_before = float(np.mean(np.ptp(pixels, axis=2)))
        spread_after = float(np.mean(np.ptp(np.clip(result, 0.0, 1.0), axis=2)))
        self.assertGreater(spread_after, spread_before)

    def test_extreme_saturation_clamps_negative_channels(self) -> None:
        pixel = np.array([[[0.95, 0.05, 0.05]]], dtype=np.float32)
        result = SaturationAdjustment(1.0).apply(pixel)
        self.assertGreaterEqual(float(result.min()), 0.0)
        self.assertGreater(float(result.max()), 0.95)


if __name__ == "__main__":
    unittest.main()
