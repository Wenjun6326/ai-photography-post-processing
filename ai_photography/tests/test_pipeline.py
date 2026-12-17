"""处理流水线测试。"""

from __future__ import annotations

import unittest

import numpy as np

from ai_photography import (
    Adjustment,
    AdjustmentNode,
    ContrastAdjustment,
    ExposureAdjustment,
    ImageData,
    Pipeline,
    PipelineError,
    SaturationAdjustment,
)
from ai_photography.tests._helpers import gradient_pixels, make_image


class _BrokenAdjustment(Adjustment):
    """测试用故障节点：返回非法数据，不会被注册。"""

    type_name = "broken-test"
    display_name = "故障节点"
    effect_family = "test"

    def __init__(self, mode: str) -> None:
        self.mode = mode

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        if self.mode == "shape":
            return pixels[:-1]
        if self.mode == "negative":
            return pixels - np.float32(1.0)
        if self.mode == "nan":
            return pixels * np.float32(np.nan)
        if self.mode == "none":
            return None  # type: ignore[return-value]
        if self.mode == "inplace":
            pixels[0, 0, 0] = 0.0  # 只读原图缓冲区上会抛 ValueError
            return pixels
        raise RuntimeError("unexpected mode")


class PipelineTests(unittest.TestCase):
    def test_empty_pipeline_returns_new_read_only_copy(self) -> None:
        original = make_image()
        result = Pipeline().render(original)
        self.assertIsInstance(result, ImageData)
        self.assertIsNot(result, original)
        self.assertIsNot(result.pixels, original.pixels)
        np.testing.assert_array_equal(result.pixels, original.pixels)
        self.assertFalse(result.pixels.flags.writeable)

    def test_nodes_run_in_order_and_disabled_nodes_are_skipped(self) -> None:
        original = make_image()
        exposure_node = AdjustmentNode("exp", ExposureAdjustment(0.4))
        contrast_node = AdjustmentNode("con", ContrastAdjustment(0.3))
        saturation_node = AdjustmentNode("sat", SaturationAdjustment(0.2), enabled=False)
        pipeline = Pipeline([exposure_node, contrast_node, saturation_node])

        self.assertEqual(pipeline.nodes, (exposure_node, contrast_node, saturation_node))
        self.assertIsInstance(pipeline.nodes, tuple)

        result = pipeline.render(original)
        expected = ContrastAdjustment(0.3).apply(ExposureAdjustment(0.4).apply(original.pixels))
        expected = np.clip(expected, 0.0, 1.0)
        np.testing.assert_allclose(result.pixels, expected, rtol=1e-6, atol=1e-6)
        # 停用的节点不应生效
        self.assertFalse(np.allclose(result.pixels, SaturationAdjustment(0.2).apply(expected)))

    def test_order_of_adjustments_changes_result(self) -> None:
        original = make_image()
        exposure_then_contrast = Pipeline(
            [
                AdjustmentNode("exp", ExposureAdjustment(0.6)),
                AdjustmentNode("con", ContrastAdjustment(0.5)),
            ]
        ).render(original)
        contrast_then_exposure = Pipeline(
            [
                AdjustmentNode("con", ContrastAdjustment(0.5)),
                AdjustmentNode("exp", ExposureAdjustment(0.6)),
            ]
        ).render(original)
        difference = float(np.max(np.abs(exposure_then_contrast.pixels - contrast_then_exposure.pixels)))
        self.assertGreater(difference, 1e-3)

    def test_all_nodes_disabled_equals_original(self) -> None:
        original = make_image()
        pipeline = Pipeline(
            [
                AdjustmentNode("exp", ExposureAdjustment(1.5), enabled=False),
                AdjustmentNode("sat", SaturationAdjustment(0.8), enabled=False),
            ]
        )
        result = pipeline.render(original)
        np.testing.assert_array_equal(result.pixels, original.pixels)

    def test_final_output_is_clipped_and_original_is_untouched(self) -> None:
        original = make_image()
        before = original.pixels.copy()
        self.assertFalse(original.pixels.flags.writeable)

        result = Pipeline(
            [
                AdjustmentNode("exp", ExposureAdjustment(5.0)),
                AdjustmentNode("con", ContrastAdjustment(1.0)),
                AdjustmentNode("sat", SaturationAdjustment(1.0)),
            ]
        ).render(original)

        self.assertGreaterEqual(float(result.pixels.min()), 0.0)
        self.assertLessEqual(float(result.pixels.max()), 1.0)
        self.assertGreater(float(result.pixels.mean()), float(before.mean()))
        np.testing.assert_array_equal(original.pixels, before)
        self.assertFalse(original.pixels.flags.writeable)
        self.assertFalse(result.pixels.flags.writeable)

    def test_alpha_and_source_metadata_are_preserved(self) -> None:
        original = ImageData(
            pixels=gradient_pixels(),
            alpha=np.linspace(0.0, 1.0, 12 * 16, dtype=np.float32).reshape(12, 16),
            source_path="C:/photos/source.png",
            source_format="png",
            source_dtype="uint16",
        )
        result = Pipeline([AdjustmentNode("exp", ExposureAdjustment(0.5))]).render(original)

        assert original.alpha is not None and result.alpha is not None
        np.testing.assert_array_equal(result.alpha, original.alpha)
        self.assertFalse(result.alpha.flags.writeable)
        self.assertEqual(result.source_path, "C:/photos/source.png")
        self.assertEqual(result.source_format, "png")
        self.assertEqual(result.source_dtype, "uint16")
        self.assertEqual(result.width, original.width)
        self.assertEqual(result.height, original.height)

    def test_pipeline_passes_read_only_working_buffer(self) -> None:
        original = make_image()
        pipeline = Pipeline([AdjustmentNode("inplace", _BrokenAdjustment("inplace"))])
        with self.assertRaisesRegex(PipelineError, "inplace"):
            pipeline.render(original)
        np.testing.assert_array_equal(original.pixels, gradient_pixels())

    def test_adjustment_failures_are_wrapped_with_node_context(self) -> None:
        original = make_image()
        for mode in ("shape", "negative", "nan", "none"):
            with self.subTest(mode=mode):
                node = AdjustmentNode(f"bad-{mode}", _BrokenAdjustment(mode))
                pipeline = Pipeline([node])
                with self.assertRaisesRegex(PipelineError, f"bad-{mode}"):
                    pipeline.render(original)

    def test_disabled_broken_node_is_not_executed(self) -> None:
        original = make_image()
        pipeline = Pipeline(
            [AdjustmentNode("bad-disabled", _BrokenAdjustment("none"), enabled=False)]
        )
        result = pipeline.render(original)
        np.testing.assert_array_equal(result.pixels, original.pixels)

    def test_pipeline_validates_inputs(self) -> None:
        with self.assertRaises(TypeError):
            Pipeline(["not a node"])  # type: ignore[list-item]
        with self.assertRaises(TypeError):
            Pipeline().render("not an image")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            AdjustmentNode("", ExposureAdjustment(0.1))
        with self.assertRaises(ValueError):
            AdjustmentNode("   ", ExposureAdjustment(0.1))
        with self.assertRaises(TypeError):
            AdjustmentNode("id", "not an adjustment")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            AdjustmentNode("id", ExposureAdjustment(0.1), enabled=1)  # type: ignore[arg-type]


if __name__ == "__main__":
    unittest.main()
