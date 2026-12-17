"""第二阶段新增调整的测试：白平衡、高光与阴影、曲线、HSL。"""

from __future__ import annotations

import json
import unittest

import numpy as np

from ai_photography import (
    AdjustmentError,
    CurvesAdjustment,
    HighlightsShadowsAdjustment,
    HSLAdjustment,
    WhiteBalanceAdjustment,
    adjustment_from_dict,
    available_adjustments,
)
from ai_photography.core.colorspace import srgb_to_linear
from ai_photography.tests._helpers import gradient_pixels


def _gray(values: list[float]) -> np.ndarray:
    """把一维灰度列表变成 (1, N, 3) 的三通道测试数组。"""
    array = np.array(values, dtype=np.float32).reshape(1, len(values), 1)
    return np.repeat(array, 3, axis=2)


class Stage2SerializationTests(unittest.TestCase):
    def test_new_adjustments_are_registered_and_json_round_trip(self) -> None:
        for type_name in ("white_balance", "highlights_shadows", "curves", "hsl"):
            self.assertIn(type_name, available_adjustments())

        adjustments = [
            WhiteBalanceAdjustment(temperature=0.3, tint=-0.2),
            HighlightsShadowsAdjustment(highlights=-0.4, shadows=0.25),
            CurvesAdjustment(
                master=((0.0, 0.0), (0.25, 0.2), (0.75, 0.82), (1.0, 1.0)),
                red=((0.0, 0.0), (0.5, 0.45), (1.0, 0.95)),
                blue=((0.0, 0.05), (1.0, 1.0)),
            ),
            HSLAdjustment(hue_shift=-20.0, saturation=0.15, lightness=-0.1, color_range="blue"),
        ]
        for original in adjustments:
            with self.subTest(type_name=original.type_name):
                payload = json.loads(json.dumps(original.to_dict()))
                restored = adjustment_from_dict(payload)
                self.assertIsInstance(restored, type(original))
                self.assertEqual(restored, original)

        hsl = HSLAdjustment(color_range="  Blue ")
        self.assertEqual(hsl.color_range, "blue")
        restored_hsl = adjustment_from_dict(json.loads(json.dumps(hsl.to_dict())))
        self.assertEqual(restored_hsl, hsl)

        curves_from_lists = CurvesAdjustment(master=[(0, 0), (0.5, 0.6), (1, 1)])
        self.assertEqual(
            curves_from_lists.master, ((0.0, 0.0), (0.5, 0.6), (1.0, 1.0))
        )
        round_trip = adjustment_from_dict(json.loads(json.dumps(curves_from_lists.to_dict())))
        self.assertEqual(round_trip, curves_from_lists)


class WhiteBalanceAdjustmentTests(unittest.TestCase):
    def test_neutral_is_identity_copy(self) -> None:
        pixels = gradient_pixels()
        pixels[0, 2] = (1.2, 0.5, 0.8)
        pixels.setflags(write=False)
        result = WhiteBalanceAdjustment().apply(pixels)
        np.testing.assert_array_equal(result, pixels)
        self.assertIsNot(result, pixels)

    def test_temperature_warms_or_cools_the_image(self) -> None:
        gray = np.full((4, 4, 3), 0.5, dtype=np.float32)
        warm = WhiteBalanceAdjustment(temperature=0.8).apply(gray)
        cool = WhiteBalanceAdjustment(temperature=-0.8).apply(gray)

        self.assertGreater(float(warm[..., 0].mean()), float(warm[..., 2].mean()))
        self.assertGreater(float(warm[..., 0].mean()), 0.5)
        self.assertLess(float(warm[..., 2].mean()), 0.5)

        self.assertLess(float(cool[..., 0].mean()), float(cool[..., 2].mean()))
        self.assertLess(float(cool[..., 0].mean()), 0.5)
        self.assertGreater(float(cool[..., 2].mean()), 0.5)

    def test_tint_moves_between_magenta_and_green(self) -> None:
        gray = np.full((4, 4, 3), 0.5, dtype=np.float32)
        magenta = WhiteBalanceAdjustment(tint=0.8).apply(gray)
        green = WhiteBalanceAdjustment(tint=-0.8).apply(gray)

        # 洋红方向压低绿通道，绿色方向抬高绿通道
        self.assertLess(float(magenta[..., 1].mean()), float(green[..., 1].mean()))
        self.assertLess(float(magenta[..., 1].mean()), 0.5)
        self.assertGreater(float(green[..., 1].mean()), 0.5)
        # 洋红方向：红、蓝高于绿；绿色方向：绿高于红、蓝
        self.assertGreater(float(magenta[..., 0].mean()), float(magenta[..., 1].mean()))
        self.assertLess(float(green[..., 0].mean()), float(green[..., 1].mean()))

    def test_gain_normalization_preserves_linear_luminance(self) -> None:
        gray = np.full((6, 6, 3), 0.5, dtype=np.float32)
        adjusted = WhiteBalanceAdjustment(temperature=0.6, tint=0.4).apply(gray)
        weights = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
        before = float((srgb_to_linear(gray[0, 0]) * weights).sum())
        after = float((srgb_to_linear(adjusted[0, 0]) * weights).sum())
        self.assertAlmostEqual(before, after, places=5)

    def test_parameter_validation(self) -> None:
        for kwargs in (
            {"temperature": 1.01},
            {"temperature": -1.01},
            {"tint": 1.01},
            {"tint": -1.01},
            {"temperature": float("nan")},
            {"tint": float("inf")},
            {"temperature": True},
            {"tint": "0.2"},
        ):
            with self.subTest(**kwargs):
                with self.assertRaises(AdjustmentError):
                    WhiteBalanceAdjustment(**kwargs)  # type: ignore[arg-type]


class HighlightsShadowsAdjustmentTests(unittest.TestCase):
    def test_neutral_is_identity_copy(self) -> None:
        pixels = gradient_pixels()
        pixels.setflags(write=False)
        result = HighlightsShadowsAdjustment().apply(pixels)
        np.testing.assert_array_equal(result, pixels)
        self.assertIsNot(result, pixels)

    def test_highlights_affect_bright_tones_selectively(self) -> None:
        pixels = _gray([0.2, 0.8, 1.0])
        recovered = HighlightsShadowsAdjustment(highlights=-1.0).apply(pixels)
        boosted = HighlightsShadowsAdjustment(highlights=1.0).apply(pixels)

        np.testing.assert_allclose(recovered[0, 0], pixels[0, 0], atol=1e-6)
        self.assertLess(float(recovered[0, 1, 0]), 0.8)
        self.assertLess(float(recovered[0, 2, 0]), 1.0)

        np.testing.assert_allclose(boosted[0, 0], pixels[0, 0], atol=1e-6)
        self.assertGreater(float(boosted[0, 1, 0]), 0.8)
        self.assertGreater(float(boosted[0, 2, 0]), 1.0)

    def test_shadows_affect_dark_tones_selectively(self) -> None:
        pixels = _gray([0.05, 0.3, 0.8])
        lifted = HighlightsShadowsAdjustment(shadows=1.0).apply(pixels)
        deepened = HighlightsShadowsAdjustment(shadows=-1.0).apply(pixels)

        self.assertGreater(float(lifted[0, 0, 0]), 0.05)
        self.assertGreater(float(lifted[0, 1, 0]), 0.3)
        np.testing.assert_allclose(lifted[0, 2], pixels[0, 2], atol=1e-6)

        self.assertLess(float(deepened[0, 0, 0]), 0.05)
        self.assertLess(float(deepened[0, 1, 0]), 0.3)
        np.testing.assert_allclose(deepened[0, 2], pixels[0, 2], atol=1e-6)

    def test_extended_highlights_and_combined_adjustment(self) -> None:
        pixels = _gray([0.1, 1.5])
        highlights_only = HighlightsShadowsAdjustment(highlights=-1.0).apply(pixels)
        self.assertLess(float(highlights_only[0, 1, 0]), 1.5)
        self.assertGreater(float(highlights_only[0, 1, 0]), 0.5)

        combined = HighlightsShadowsAdjustment(highlights=-0.5, shadows=0.5).apply(pixels)
        self.assertGreater(float(combined[0, 0, 0]), 0.1)
        self.assertLess(float(combined[0, 1, 0]), 1.5)

    def test_parameter_validation(self) -> None:
        for kwargs in (
            {"highlights": -1.01},
            {"highlights": 1.01},
            {"shadows": -1.01},
            {"shadows": 1.01},
            {"highlights": float("nan")},
            {"shadows": True},
            {"highlights": "0.2"},
        ):
            with self.subTest(**kwargs):
                with self.assertRaises(AdjustmentError):
                    HighlightsShadowsAdjustment(**kwargs)  # type: ignore[arg-type]


class CurvesAdjustmentTests(unittest.TestCase):
    def test_default_curves_are_neutral_identity(self) -> None:
        pixels = np.full((2, 3, 3), 0.4, dtype=np.float32)
        pixels[0, 0] = (1.3, 0.2, 0.7)  # 高光余量应原样保留
        pixels.setflags(write=False)
        adjustment = CurvesAdjustment()
        self.assertEqual(
            adjustment.master, ((0.0, 0.0), (1.0, 1.0))
        )
        result = adjustment.apply(pixels)
        np.testing.assert_array_equal(result, pixels)
        self.assertIsNot(result, pixels)

    def test_master_curve_passes_through_control_points_and_differs_between_tones(self) -> None:
        adjustment = CurvesAdjustment(master=((0.0, 0.0), (0.5, 0.6), (1.0, 1.0)))
        pixels = _gray([0.0, 0.25, 0.5, 0.75, 1.0])
        result = adjustment.apply(pixels)

        np.testing.assert_allclose(result[0, 0], 0.0, atol=1e-5)
        self.assertAlmostEqual(float(result[0, 2, 0]), 0.6, places=3)
        np.testing.assert_allclose(result[0, 4], 1.0, atol=1e-5)
        self.assertGreater(float(result[0, 1, 0]), 0.25)
        self.assertGreater(float(result[0, 3, 0]), 0.75)
        # 三通道同步变化
        np.testing.assert_allclose(result[0, 2, 0], result[0, 2, 1], atol=1e-6)

    def test_s_curve_increases_contrast(self) -> None:
        pixels = _gray([0.15, 0.35, 0.5, 0.65, 0.85])
        adjustment = CurvesAdjustment(
            master=((0.0, 0.0), (0.25, 0.18), (0.5, 0.5), (0.75, 0.82), (1.0, 1.0))
        )
        result = adjustment.apply(pixels)
        self.assertLess(float(result[0, 0, 0]), 0.15)
        self.assertLess(float(result[0, 1, 0]), 0.35)
        self.assertAlmostEqual(float(result[0, 2, 0]), 0.5, places=3)
        self.assertGreater(float(result[0, 3, 0]), 0.65)
        self.assertGreater(float(result[0, 4, 0]), 0.85)

    def test_channel_curves_and_master_order(self) -> None:
        pixel = np.full((1, 1, 3), 0.5, dtype=np.float32)

        red_only = CurvesAdjustment(red=((0.0, 0.0), (0.5, 0.25), (1.0, 0.9)))
        result = red_only.apply(pixel)
        self.assertAlmostEqual(float(result[0, 0, 0]), 0.25, places=3)
        np.testing.assert_allclose(result[0, 0, 1:], pixel[0, 0, 1:], atol=1e-6)

        composed = CurvesAdjustment(
            master=((0.0, 0.0), (0.25, 0.75), (0.5, 0.5), (1.0, 1.0)),
            red=((0.0, 0.0), (0.5, 0.25), (1.0, 0.9)),
        )
        result = composed.apply(pixel)
        # 红通道先变为 0.25，再被主曲线映射到 0.75；绿 / 蓝在主曲线 0.5 处保持 0.5
        self.assertAlmostEqual(float(result[0, 0, 0]), 0.75, places=3)
        np.testing.assert_allclose(result[0, 0, 1:], 0.5, atol=1e-3)

    def test_missing_endpoints_are_completed_and_points_sorted(self) -> None:
        adjustment = CurvesAdjustment(master=[(0.75, 0.8), (0.25, 0.3), (0.5, 0.5)])
        self.assertEqual(
            adjustment.master,
            ((0.0, 0.0), (0.25, 0.3), (0.5, 0.5), (0.75, 0.8), (1.0, 1.0)),
        )
        single = CurvesAdjustment(master=((0.5, 0.7),))
        self.assertEqual(
            single.master, ((0.0, 0.0), (0.5, 0.7), (1.0, 1.0))
        )
        only_one_endpoint = CurvesAdjustment(red=((0.0, 0.1),))
        self.assertEqual(only_one_endpoint.red, ((0.0, 0.1), (1.0, 1.0)))

    def test_extended_highlight_headroom_is_preserved_for_curves(self) -> None:
        adjustment = CurvesAdjustment(master=((0.0, 0.0), (0.5, 0.5), (1.0, 0.9)))
        pixels = _gray([1.0, 1.4])
        result = adjustment.apply(pixels)
        self.assertAlmostEqual(float(result[0, 0, 0]), 0.9, places=3)
        # 曲线(1.0) + (输入 - 1.0) = 0.9 + 0.4 = 1.3
        self.assertAlmostEqual(float(result[0, 1, 0]), 1.3, places=3)

    def test_curve_validation(self) -> None:
        invalid_cases = [
            [],
            ((0.2, 0.3), (0.2, 0.4)),
            ((-0.1, 0.2), (1.0, 1.0)),
            ((0.0, 0.0), (1.1, 1.0)),
            ((0.0, 0.0), (0.5, 1.1)),
            ((0.0, 0.0), (0.5, float("nan"))),
            ((0.0, 0.0), (True, 0.5)),
            ((0.0, 0.0), (0.5, "0.6")),
            ((0.0, 0.0, 0.5),),
            ("bad",),
            "not points",
        ]
        for points in invalid_cases:
            with self.subTest(points=points):
                with self.assertRaises(AdjustmentError):
                    CurvesAdjustment(master=points)  # type: ignore[arg-type]
        with self.assertRaises(AdjustmentError):
            CurvesAdjustment(red=((0.5, 0.5), (0.5, 0.6)))

    def test_channel_curve_with_extended_values_keeps_headroom(self) -> None:
        adjustment = CurvesAdjustment(red=((0.0, 0.0), (1.0, 0.5)))
        pixels = _gray([2.0])
        result = adjustment.apply(pixels)
        # 红通道：曲线(1.0) + (2.0 - 1.0) = 0.5 + 1.0 = 1.5；其他通道不变
        self.assertAlmostEqual(float(result[0, 0, 0]), 1.5, places=3)
        np.testing.assert_allclose(result[0, 0, 1:], 2.0, atol=1e-6)


class HSLAdjustmentTests(unittest.TestCase):
    @staticmethod
    def _pixel(red: float, green: float, blue: float) -> np.ndarray:
        return np.array([[[red, green, blue]]], dtype=np.float32)

    def test_neutral_is_identity_copy(self) -> None:
        pixels = gradient_pixels()
        pixels[0, 2] = (1.4, 0.4, 0.9)
        pixels.setflags(write=False)
        result = HSLAdjustment().apply(pixels)
        np.testing.assert_array_equal(result, pixels)
        self.assertIsNot(result, pixels)

    def test_global_hue_rotation(self) -> None:
        red = self._pixel(1.0, 0.0, 0.0)
        np.testing.assert_allclose(
            HSLAdjustment(hue_shift=120.0).apply(red), self._pixel(0.0, 1.0, 0.0), atol=1e-5
        )
        np.testing.assert_allclose(
            HSLAdjustment(hue_shift=-120.0).apply(red), self._pixel(0.0, 0.0, 1.0), atol=1e-5
        )
        green = self._pixel(0.0, 1.0, 0.0)
        np.testing.assert_allclose(
            HSLAdjustment(hue_shift=120.0).apply(green), self._pixel(0.0, 0.0, 1.0), atol=1e-5
        )

    def test_global_saturation(self) -> None:
        pixel = self._pixel(0.2, 0.5, 0.8)
        np.testing.assert_allclose(
            HSLAdjustment(saturation=-1.0).apply(pixel), self._pixel(0.5, 0.5, 0.5), atol=1e-5
        )
        boosted = HSLAdjustment(saturation=0.5).apply(pixel)
        spread_before = float(np.ptp(pixel))
        spread_after = float(np.ptp(boosted))
        self.assertGreater(spread_after, spread_before)

    def test_global_lightness(self) -> None:
        gray = self._pixel(0.5, 0.5, 0.5)
        np.testing.assert_allclose(
            HSLAdjustment(lightness=0.2).apply(gray), self._pixel(0.6, 0.6, 0.6), atol=1e-5
        )
        np.testing.assert_allclose(
            HSLAdjustment(lightness=-0.5).apply(gray), self._pixel(0.25, 0.25, 0.25), atol=1e-5
        )
        np.testing.assert_allclose(
            HSLAdjustment(lightness=1.0).apply(self._pixel(0.2, 0.6, 0.3)),
            self._pixel(1.0, 1.0, 1.0),
            atol=1e-5,
        )
        np.testing.assert_allclose(
            HSLAdjustment(lightness=-1.0).apply(self._pixel(0.2, 0.6, 0.3)),
            self._pixel(0.0, 0.0, 0.0),
            atol=1e-5,
        )

    def test_color_range_only_affects_matching_hues(self) -> None:
        blue = self._pixel(0.0, 0.0, 1.0)
        red = self._pixel(1.0, 0.0, 0.0)
        gray = self._pixel(0.4, 0.4, 0.4)
        adjustment = HSLAdjustment(saturation=-1.0, color_range="blue")

        np.testing.assert_allclose(adjustment.apply(blue), self._pixel(0.5, 0.5, 0.5), atol=1e-5)
        np.testing.assert_allclose(adjustment.apply(red), red, atol=1e-6)
        np.testing.assert_allclose(adjustment.apply(gray), gray, atol=1e-6)

        # 定向调亮度不应影响中性灰
        lighten_blue = HSLAdjustment(lightness=0.3, color_range="blue")
        np.testing.assert_allclose(lighten_blue.apply(gray), gray, atol=1e-6)
        lifted_blue = lighten_blue.apply(blue)
        self.assertGreater(float(lifted_blue.mean()), 0.5)

    def test_extended_highlight_headroom_survives_hsl(self) -> None:
        pixel = self._pixel(1.5, 0.5, 0.5)
        result = HSLAdjustment(saturation=-1.0).apply(pixel)
        np.testing.assert_allclose(result, self._pixel(1.25, 0.75, 0.75), atol=1e-5)
        self.assertGreater(float(result.max()), 1.0)

    def test_parameter_validation(self) -> None:
        invalid_kwargs = [
            {"hue_shift": 181.0},
            {"hue_shift": -181.0},
            {"hue_shift": float("nan")},
            {"saturation": 1.1},
            {"saturation": -1.1},
            {"lightness": 1.1},
            {"lightness": -1.1},
            {"lightness": True},
            {"color_range": "teal"},
            {"color_range": ""},
            {"color_range": 3},
        ]
        for kwargs in invalid_kwargs:
            with self.subTest(**kwargs):
                with self.assertRaises(AdjustmentError):
                    HSLAdjustment(**kwargs)  # type: ignore[arg-type]

        self.assertEqual(HSLAdjustment(color_range="  MaGeNtA ").color_range, "magenta")
        self.assertEqual(HSLAdjustment(color_range="ALL").color_range, "all")


if __name__ == "__main__":
    unittest.main()
