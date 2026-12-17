"""图像分析模块测试：直方图、影调 / 色彩 / 质量统计与分析提供器接口。"""

from __future__ import annotations

import json
import math
import unittest

import cv2
import numpy as np

from ai_photography import ImageData
from ai_photography.analysis import (
    AnalysisError,
    AnalysisProvider,
    Histogram,
    ImageAnalysis,
    ImageAnalyzer,
    analyze_image,
    channel_histogram,
    luminance_histogram,
    luminance_values,
    rgb_histograms,
)
from ai_photography.tests._helpers import gradient_pixels, make_image


def _solid(red: float, green: float, blue: float, height: int = 8, width: int = 8) -> ImageData:
    pixels = np.empty((height, width, 3), dtype=np.float32)
    pixels[:, :] = (red, green, blue)
    return ImageData(pixels=pixels)


class _StubProvider:
    def __init__(self, name: str = "stub", result=None, error: Exception | None = None) -> None:
        self.name = name
        self.result = {"score": 0.5} if result is None else result
        self.error = error
        self.calls: list[tuple[int, int]] = []

    def analyze(self, image: ImageData):
        self.calls.append((image.width, image.height))
        if self.error is not None:
            raise self.error
        return self.result


class HistogramTests(unittest.TestCase):
    def test_luminance_histogram_counts_and_frequencies(self) -> None:
        pixels = np.zeros((10, 10, 3), dtype=np.float32)
        pixels[:5] = 0.0  # 50 个黑像素
        pixels[5:] = 1.0  # 50 个白像素
        image = ImageData(pixels=pixels)

        histogram = luminance_histogram(image, bins=16)

        self.assertEqual(histogram.channel, "luminance")
        self.assertEqual(histogram.bins, 16)
        self.assertEqual(histogram.total, 100)
        self.assertEqual(histogram.counts[0], 50)
        self.assertEqual(histogram.counts[-1], 50)
        self.assertEqual(sum(histogram.counts), 100)
        self.assertAlmostEqual(histogram.mean, 0.5, places=6)
        self.assertAlmostEqual(sum(histogram.frequencies()), 1.0, places=6)
        self.assertEqual(histogram.counts[0] / histogram.total, 0.5)
        payload = histogram.to_dict()
        self.assertEqual(payload["counts"][0], 50)
        self.assertEqual(len(payload["counts"]), 16)

    def test_luminance_formula(self) -> None:
        pixels = np.zeros((2, 2, 3), dtype=np.float32)
        pixels[:, :] = (1.0, 0.5, 0.25)
        expected = 0.2126 * 1.0 + 0.7152 * 0.5 + 0.0722 * 0.25
        values = luminance_values(pixels)
        self.assertEqual(values.shape, (2, 2))
        np.testing.assert_allclose(values, np.full((2, 2), expected, dtype=np.float32), atol=1e-6)

    def test_rgb_channel_histograms(self) -> None:
        pixels = np.zeros((4, 4, 3), dtype=np.float32)
        pixels[:, :, 0] = 1.0  # 红色全满
        pixels[:, :, 1] = 0.5
        pixels[:, :, 2] = 0.0
        histograms = rgb_histograms(ImageData(pixels=pixels), bins=32)
        self.assertEqual(list(histograms.keys()), ["red", "green", "blue"])
        self.assertEqual(histograms["red"].counts[-1], 16)
        self.assertEqual(histograms["green"].counts[16], 16)
        self.assertEqual(histograms["blue"].counts[0], 16)
        self.assertAlmostEqual(histograms["red"].mean, 1.0, places=6)
        self.assertAlmostEqual(histograms["green"].mean, 0.5, places=6)

        red = channel_histogram(pixels, "red", bins=8)
        green = channel_histogram(pixels, 1, bins=8)
        blue = channel_histogram(pixels, 2, bins=8)
        self.assertEqual(red.channel, "red")
        self.assertEqual(green.channel, "green")
        self.assertEqual(blue.channel, "blue")
        self.assertEqual(red.counts[-1], 16)
        self.assertEqual(green.counts[4], 16)

    def test_histogram_accepts_float_arrays_and_clips_display_range(self) -> None:
        pixels = np.array([[[-0.5, 2.0, 0.5]]], dtype=np.float32)
        histogram = luminance_histogram(pixels, bins=8)
        self.assertEqual(histogram.total, 1)
        self.assertEqual(sum(histogram.counts), 1)
        self.assertGreater(histogram.mean, 0.7)
        self.assertLess(histogram.mean, 1.0)

    def test_invalid_histogram_inputs(self) -> None:
        image = _solid(0.5, 0.5, 0.5)
        for bins in (1, 1025, 0, -4, 2.5, True, "8"):
            with self.subTest(bins=bins):
                with self.assertRaises(ValueError):
                    luminance_histogram(image, bins=bins)  # type: ignore[arg-type]
        for channel in ("alpha", "luma", 3, -1, None):
            with self.subTest(channel=channel):
                with self.assertRaises(ValueError):
                    channel_histogram(image, channel)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            luminance_histogram(np.zeros((2, 2), dtype=np.float32))
        with self.assertRaises(ValueError):
            luminance_histogram(np.full((2, 2, 3), np.nan, dtype=np.float32))
        with self.assertRaises(ValueError):
            luminance_histogram(np.zeros((0, 2, 3), dtype=np.float32))

    def test_histogram_dataclass_validation(self) -> None:
        with self.assertRaises(ValueError):
            Histogram(channel="x", bins=2, counts=(1,), total=1, mean=0.5)
        with self.assertRaises(ValueError):
            Histogram(channel="x", bins=2, counts=(-1, 2), total=1, mean=0.5)
        with self.assertRaises(ValueError):
            Histogram(channel="x", bins=2, counts=(1, 1), total=3, mean=0.5)
        with self.assertRaises(ValueError):
            Histogram(channel="x", bins=2, counts=(0, 0), total=0, mean=0.5)


class ImageAnalyzerTests(unittest.TestCase):
    def test_basic_stats_and_report_serialization(self) -> None:
        image = make_image()
        report = analyze_image(image)

        self.assertIsInstance(report, ImageAnalysis)
        self.assertEqual(report.basic.width, 16)
        self.assertEqual(report.basic.height, 12)
        self.assertAlmostEqual(report.basic.megapixels, 192 / 1_000_000, places=10)
        self.assertAlmostEqual(report.basic.aspect_ratio, 16 / 12, places=6)
        self.assertFalse(report.basic.has_alpha)
        self.assertIsNone(report.basic.source_format)

        payload = report.to_dict()
        self.assertEqual(
            set(payload.keys()),
            {"basic", "tone", "color", "quality", "histograms", "providers"},
        )
        self.assertEqual(payload["providers"], [])
        self.assertEqual(payload["histograms"]["bins"], 256)
        self.assertEqual(payload["histograms"]["luminance"]["total"], 192)
        self.assertEqual(sum(payload["histograms"]["red"]["counts"]), 192)
        self.assertEqual(len(payload["histograms"]["blue"]["counts"]), 256)
        # 可严格 JSON 序列化（不允许 NaN/Infinity），且可往返
        serialized = report.to_json(indent=None)
        restored = json.loads(serialized)
        self.assertEqual(restored["tone"], payload["tone"])
        self.assertNotIn("NaN", serialized)

    def test_include_histograms_flag_and_alpha_metadata(self) -> None:
        pixels = gradient_pixels()
        alpha = np.ones((pixels.shape[0], pixels.shape[1]), dtype=np.float32)
        image = ImageData(
            pixels=pixels,
            alpha=alpha,
            source_format="png",
            source_dtype="uint16",
        )
        analyzer = ImageAnalyzer(histogram_bins=16)
        report = analyzer.analyze(image, include_histograms=False)
        self.assertIsNone(report.histograms)
        self.assertTrue(report.basic.has_alpha)
        self.assertEqual(report.basic.source_format, "png")
        self.assertEqual(report.basic.source_dtype, "uint16")

        with_histograms = analyzer.analyze(image, include_histograms=True)
        self.assertIsNotNone(with_histograms.histograms)
        assert with_histograms.histograms is not None
        self.assertEqual(with_histograms.histograms.luminance.bins, 16)
        self.assertEqual(len(with_histograms.histograms.luminance.counts), 16)
        self.assertEqual(with_histograms.histograms.red.channel, "red")

    def test_solid_mid_gray_statistics(self) -> None:
        report = analyze_image(_solid(0.5, 0.5, 0.5))
        self.assertAlmostEqual(report.tone.mean_luminance, 0.5, places=6)
        self.assertAlmostEqual(report.tone.median_luminance, 0.5, places=6)
        self.assertAlmostEqual(report.tone.std_luminance, 0.0, places=6)
        self.assertAlmostEqual(report.tone.dynamic_range, 0.0, places=6)
        self.assertEqual(report.tone.shadows_fraction, 0.0)
        self.assertEqual(report.tone.midtones_fraction, 1.0)
        self.assertEqual(report.tone.highlights_fraction, 0.0)
        self.assertEqual(report.tone.dark_clipped_fraction, 0.0)
        self.assertEqual(report.tone.bright_clipped_fraction, 0.0)
        self.assertEqual(report.tone.tonal_entropy_bits, 0.0)
        self.assertAlmostEqual(report.color.warm_cool_balance, 0.0, places=6)
        self.assertAlmostEqual(report.color.mean_saturation, 0.0, places=6)
        self.assertEqual(report.color.neutral_fraction, 1.0)
        self.assertIsNone(report.color.dominant_hue_degrees)
        self.assertEqual(report.quality.sharpness_laplacian_variance, 0.0)
        self.assertEqual(report.quality.noise_sigma_estimate, 0.0)

    def test_black_and_white_clipping_statistics(self) -> None:
        black = analyze_image(_solid(0.0, 0.0, 0.0))
        self.assertEqual(black.tone.mean_luminance, 0.0)
        self.assertEqual(black.tone.shadows_fraction, 1.0)
        self.assertEqual(black.tone.dark_clipped_fraction, 1.0)
        self.assertEqual(black.tone.bright_clipped_fraction, 0.0)
        self.assertEqual(black.tone.tonal_entropy_bits, 0.0)

        white = analyze_image(_solid(1.0, 1.0, 1.0))
        self.assertEqual(white.tone.mean_luminance, 1.0)
        self.assertEqual(white.tone.highlights_fraction, 1.0)
        self.assertEqual(white.tone.bright_clipped_fraction, 1.0)
        self.assertEqual(white.tone.dark_clipped_fraction, 0.0)
        self.assertEqual(white.tone.tonal_entropy_bits, 0.0)

    def test_tone_distribution_on_gradient(self) -> None:
        report = analyze_image(make_image())
        tone = report.tone
        self.assertTrue(0.0 <= tone.mean_luminance <= 1.0)
        self.assertLessEqual(tone.luminance_p01, tone.luminance_p05)
        self.assertLessEqual(tone.luminance_p05, tone.median_luminance)
        self.assertLessEqual(tone.median_luminance, tone.luminance_p95)
        self.assertLessEqual(tone.luminance_p95, tone.luminance_p99)
        self.assertAlmostEqual(tone.dynamic_range, tone.luminance_p99 - tone.luminance_p01, places=6)
        self.assertAlmostEqual(
            tone.shadows_fraction + tone.midtones_fraction + tone.highlights_fraction,
            1.0,
            places=6,
        )
        self.assertGreaterEqual(tone.shadows_fraction, 0.0)
        self.assertGreaterEqual(tone.highlights_fraction, 0.0)
        self.assertEqual(tone.dark_clipped_fraction, 1 / 192)
        self.assertEqual(tone.bright_clipped_fraction, 1 / 192)
        self.assertGreater(tone.tonal_entropy_bits, 0.0)
        self.assertLessEqual(tone.tonal_entropy_bits, 8.0)

    def test_color_statistics_for_red_and_blue_images(self) -> None:
        red = analyze_image(_solid(1.0, 0.0, 0.0))
        self.assertEqual(red.color.mean_red, 1.0)
        self.assertEqual(red.color.mean_green, 0.0)
        self.assertEqual(red.color.mean_blue, 0.0)
        self.assertAlmostEqual(red.color.mean_saturation, 1.0, places=5)
        self.assertEqual(red.color.warm_cool_balance, 1.0)
        self.assertEqual(red.color.neutral_fraction, 0.0)
        self.assertAlmostEqual(red.color.dominant_hue_degrees, 5.0, places=6)  # 区间 [0°, 10°) 中心

        blue = analyze_image(_solid(0.0, 0.0, 1.0))
        self.assertAlmostEqual(blue.color.warm_cool_balance, -1.0, places=6)
        self.assertAlmostEqual(blue.color.dominant_hue_degrees, 245.0, places=6)

        # 红蓝各半：冷暖平衡相互抵消，饱和度仍为 1
        split = np.zeros((8, 8, 3), dtype=np.float32)
        split[:, :4] = (1.0, 0.0, 0.0)
        split[:, 4:] = (0.0, 0.0, 1.0)
        report = analyze_image(ImageData(pixels=split))
        self.assertAlmostEqual(report.color.warm_cool_balance, 0.0, places=6)
        self.assertAlmostEqual(report.color.mean_saturation, 1.0, places=5)
        self.assertAlmostEqual(report.color.mean_red, 0.5, places=6)
        self.assertAlmostEqual(report.color.mean_blue, 0.5, places=6)

    def test_custom_histogram_bins_and_entropy_bound(self) -> None:
        report = analyze_image(make_image(), histogram_bins=8)
        assert report.histograms is not None
        self.assertEqual(report.histograms.bins, 8)
        self.assertEqual(len(report.histograms.luminance.counts), 8)
        self.assertLessEqual(report.tone.tonal_entropy_bits, math.log2(8))
        with self.assertRaises(ValueError):
            ImageAnalyzer(histogram_bins=1)
        with self.assertRaises(ValueError):
            ImageAnalyzer(histogram_bins=True)  # type: ignore[arg-type]

    def test_quality_sharpness_and_noise_are_heuristic_but_discriminative(self) -> None:
        checker = np.zeros((64, 64, 3), dtype=np.float32)
        checker[::8, :] = 1.0
        checker[:, ::8] = 1.0
        # 使用块状棋盘格
        blocks = ((np.indices((64, 64)).sum(axis=0) // 8) % 2).astype(np.float32)
        checker = np.repeat(blocks[:, :, np.newaxis], 3, axis=2)
        smooth = np.repeat(cv2.GaussianBlur(blocks, (0, 0), 4.0)[:, :, np.newaxis], 3, axis=2)

        checker_report = analyze_image(ImageData(pixels=np.clip(checker, 0, 1)))
        smooth_report = analyze_image(ImageData(pixels=np.clip(smooth, 0, 1)))
        self.assertGreater(
            checker_report.quality.sharpness_laplacian_variance,
            smooth_report.quality.sharpness_laplacian_variance * 5,
        )

        rng = np.random.default_rng(42)
        flat = np.full((64, 64, 3), 0.5, dtype=np.float32)
        noisy = np.clip(flat + rng.normal(0.0, 0.05, flat.shape), 0.0, 1.0).astype(np.float32)
        flat_report = analyze_image(ImageData(pixels=flat))
        noisy_report = analyze_image(ImageData(pixels=noisy.astype(np.float32)))
        self.assertEqual(flat_report.quality.noise_sigma_estimate, 0.0)
        self.assertGreater(noisy_report.quality.noise_sigma_estimate, 0.01)
        self.assertGreater(noisy_report.quality.noise_sigma_estimate, flat_report.quality.noise_sigma_estimate)

    def test_tiny_images_and_invalid_inputs(self) -> None:
        for size in ((1, 1), (2, 2)):
            image = ImageData(pixels=np.full((size[0], size[1], 3), 0.4, dtype=np.float32))
            report = analyze_image(image)
            self.assertEqual(report.quality.sharpness_laplacian_variance, 0.0)
            self.assertEqual(report.quality.noise_sigma_estimate, 0.0)
            self.assertAlmostEqual(report.tone.mean_luminance, 0.4, places=6)

        with self.assertRaises(TypeError):
            analyze_image("not an image")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            ImageAnalyzer().analyze(np.zeros((4, 4, 3), dtype=np.float32))  # type: ignore[arg-type]

    def test_provider_results_are_included_and_optional(self) -> None:
        image = make_image()
        first = _StubProvider("aesthetic-stub", {"score": 0.72, "scene": "test", "nested": [1, 2]})
        second = _StubProvider("second", {"note": "中文"})
        self.assertIsInstance(first, AnalysisProvider)
        analyzer = ImageAnalyzer([first, second])

        report = analyzer.analyze(image)

        self.assertEqual(first.calls, [(image.width, image.height)])
        self.assertEqual(second.calls, [(image.width, image.height)])
        self.assertEqual([result.provider for result in report.provider_results], ["aesthetic-stub", "second"])
        payload = report.to_dict()
        self.assertEqual(
            payload["providers"],
            [
                {"provider": "aesthetic-stub", "data": {"score": 0.72, "scene": "test", "nested": [1, 2]}},
                {"provider": "second", "data": {"note": "中文"}},
            ],
        )
        # 返回结果应是 JSON 往返后的规范化数据，且 to_dict() 返回副本
        report.to_dict()["providers"][0]["data"]["score"] = 0.0
        self.assertEqual(report.to_dict()["providers"][0]["data"]["score"], 0.72)
        self.assertIn("中文", report.to_json())

        skipped = analyzer.analyze(image, include_providers=False)
        self.assertEqual(skipped.provider_results, ())
        self.assertEqual(len(first.calls), 1)

        no_providers = ImageAnalyzer().analyze(image)
        self.assertEqual(no_providers.provider_results, ())

    def test_provider_failures_are_reported_as_analysis_errors(self) -> None:
        image = make_image()

        class MissingName:
            def analyze(self, image):
                return {}

        class NoAnalyze:
            name = "no-analyze"

        class BadAnalyze:
            name = "bad-analyze"
            analyze = 42

        with self.assertRaises(AnalysisError):
            ImageAnalyzer([MissingName()]).analyze(image)  # type: ignore[list-item]
        with self.assertRaises(AnalysisError):
            ImageAnalyzer([NoAnalyze()]).analyze(image)  # type: ignore[list-item]
        with self.assertRaises(AnalysisError):
            ImageAnalyzer([BadAnalyze()]).analyze(image)  # type: ignore[list-item]

        with self.assertRaisesRegex(AnalysisError, "boom"):
            ImageAnalyzer([_StubProvider("exploding", error=RuntimeError("boom"))]).analyze(image)
        with self.assertRaisesRegex(AnalysisError, "映射"):
            ImageAnalyzer([_StubProvider("list-result", result=[1, 2, 3])]).analyze(image)
        with self.assertRaisesRegex(AnalysisError, "JSON"):
            ImageAnalyzer([_StubProvider("not-json", result={"bad": object()})]).analyze(image)
        with self.assertRaisesRegex(AnalysisError, "JSON"):
            ImageAnalyzer([_StubProvider("nan", result={"score": float("nan")})]).analyze(image)


if __name__ == "__main__":
    unittest.main()
