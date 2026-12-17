"""蒙版局部渲染与编辑器蒙版生命周期测试。"""

from __future__ import annotations

import unittest

import numpy as np

from ai_photography import (
    AdjustmentNode,
    ContrastAdjustment,
    Editor,
    EditorError,
    ExposureAdjustment,
    Mask,
    MaskDimensionError,
    MaskManager,
    NodeNotFoundError,
    Pipeline,
    PipelineError,
    SaturationAdjustment,
)
from ai_photography.tests._helpers import make_image


class MaskedPipelineTests(unittest.TestCase):
    def setUp(self) -> None:
        self.original = make_image()
        self.width, self.height = self.original.width, self.original.height

    def test_mask_limits_adjustment_to_selected_region(self) -> None:
        left = MaskManager.create_rectangular(
            self.width, self.height, 0, 0, self.width // 2, self.height, name="left"
        )
        node = AdjustmentNode("exp", ExposureAdjustment(1.0), mask=left)
        result = Pipeline([node]).render(self.original)

        expected_left = np.clip(
            ExposureAdjustment(1.0).apply(self.original.pixels[:, : self.width // 2]),
            0.0,
            1.0,
        )
        np.testing.assert_allclose(result.pixels[:, : self.width // 2], expected_left, atol=1e-6)
        np.testing.assert_array_equal(result.pixels[:, self.width // 2 :], self.original.pixels[:, self.width // 2 :])
        self.assertFalse(result.pixels.flags.writeable)
        self.assertFalse(self.original.pixels.flags.writeable)

    def test_fractional_mask_weights_blend_original_and_adjusted(self) -> None:
        weights = np.full((self.height, self.width), 0.25, dtype=np.float32)
        mask = Mask(weights=weights, name="quarter")
        result = Pipeline(
            [AdjustmentNode("exp", ExposureAdjustment(1.0), mask=mask)]
        ).render(self.original)
        # 流水线与无蒙版调整一样先保留高光余量，完成混合后再统一裁剪到 [0, 1]
        adjusted = ExposureAdjustment(1.0).apply(self.original.pixels)
        expected = np.clip(self.original.pixels * 0.75 + adjusted * 0.25, 0.0, 1.0)
        np.testing.assert_allclose(result.pixels, expected, atol=1e-6)

    def test_zero_mask_is_noop_and_full_mask_matches_global_adjustment(self) -> None:
        zeros = Mask(weights=np.zeros((self.height, self.width), dtype=np.float32))
        ones = Mask(weights=np.ones((self.height, self.width), dtype=np.float32))
        adjustment = ContrastAdjustment(0.4)

        masked_zero = Pipeline(
            [AdjustmentNode("zero", adjustment, mask=zeros)]
        ).render(self.original)
        masked_full = Pipeline(
            [AdjustmentNode("full", adjustment, mask=ones)]
        ).render(self.original)
        global_result = Pipeline([AdjustmentNode("global", adjustment)]).render(self.original)

        np.testing.assert_array_equal(masked_zero.pixels, self.original.pixels)
        np.testing.assert_allclose(masked_full.pixels, global_result.pixels, atol=1e-6)

    def test_disabled_masked_node_is_skipped(self) -> None:
        left = MaskManager.create_rectangular(self.width, self.height, 0, 0, 4, self.height)
        result = Pipeline(
            [AdjustmentNode("exp", ExposureAdjustment(1.0), enabled=False, mask=left)]
        ).render(self.original)
        np.testing.assert_array_equal(result.pixels, self.original.pixels)

    def test_multiple_masked_nodes_compose_in_order(self) -> None:
        left = MaskManager.create_rectangular(self.width, self.height, 0, 0, 8, self.height)
        right = MaskManager.create_rectangular(self.width, self.height, 8, 0, self.width, self.height)
        pipeline = Pipeline(
            [
                AdjustmentNode("exp-left", ExposureAdjustment(0.6), mask=left),
                AdjustmentNode("sat-right", SaturationAdjustment(-1.0), mask=right),
            ]
        )
        result = pipeline.render(self.original)
        left_expected = np.clip(
            ExposureAdjustment(0.6).apply(self.original.pixels[:, :8]), 0.0, 1.0
        )
        right_expected = np.clip(
            SaturationAdjustment(-1.0).apply(self.original.pixels[:, 8:]), 0.0, 1.0
        )
        np.testing.assert_allclose(result.pixels[:, :8], left_expected, atol=1e-6)
        np.testing.assert_allclose(result.pixels[:, 8:], right_expected, atol=1e-6)

    def test_dimension_mismatch_and_invalid_mask_type_are_rejected(self) -> None:
        small = Mask(weights=np.ones((4, 4), dtype=np.float32))
        with self.assertRaisesRegex(PipelineError, "蒙版尺寸"):
            Pipeline(
                [AdjustmentNode("bad-mask", ExposureAdjustment(0.5), mask=small)]
            ).render(self.original)
        with self.assertRaises(TypeError):
            AdjustmentNode("bad", ExposureAdjustment(0.5), mask="not a mask")  # type: ignore[arg-type]

    def test_masked_run_preserves_alpha_and_metadata(self) -> None:
        alpha = np.linspace(0.0, 1.0, self.width * self.height, dtype=np.float32).reshape(
            self.height, self.width
        )
        image = make_image(alpha=alpha)
        left = MaskManager.create_rectangular(self.width, self.height, 0, 0, self.width // 2, self.height)
        result = Pipeline(
            [AdjustmentNode("exp", ExposureAdjustment(0.5), mask=left)]
        ).render(image)
        assert result.alpha is not None
        np.testing.assert_array_equal(result.alpha, image.alpha)
        self.assertFalse(result.alpha.flags.writeable)


class EditorMaskTests(unittest.TestCase):
    def setUp(self) -> None:
        self.original = make_image()
        self.editor = Editor(self.original)
        self.width, self.height = self.original.width, self.original.height
        self.left = MaskManager.create_rectangular(
            self.width, self.height, 0, 0, 8, self.height, name="左侧"
        )
        self.right = MaskManager.create_rectangular(
            self.width, self.height, 8, 0, self.width, self.height, name="右侧"
        )

    def test_add_adjustment_with_mask_applies_locally_and_records_history(self) -> None:
        node_id = self.editor.add_adjustment(ExposureAdjustment(0.8), mask=self.left)

        node = self.editor.nodes[0]
        self.assertEqual(node.id, node_id)
        self.assertEqual(node.mask, self.left)
        self.assertEqual(self.editor.history_entries[-1].action, f"添加 曝光 [{node_id}]（蒙版：左侧）")
        rendered = self.editor.render()
        self.assertFalse(np.allclose(rendered.pixels[:, :8], self.original.pixels[:, :8]))
        np.testing.assert_array_equal(rendered.pixels[:, 8:], self.original.pixels[:, 8:])
        self.assertFalse(np.allclose(rendered.pixels, Pipeline([AdjustmentNode("x", ExposureAdjustment(0.8))]).render(self.original).pixels))

    def test_add_adjustment_without_mask_behavior_is_unchanged(self) -> None:
        node_id = self.editor.add_adjustment(ExposureAdjustment(0.4))
        self.assertIsNone(self.editor.nodes[0].mask)
        self.assertEqual(self.editor.history_entries[-1].action, f"添加 曝光 [{node_id}]")
        rendered = self.editor.render()
        self.assertFalse(np.allclose(rendered.pixels[:, 8:], self.original.pixels[:, 8:]))

    def test_add_adjustment_mask_validation(self) -> None:
        wrong_size = Mask(weights=np.ones((3, 3), dtype=np.float32))
        with self.assertRaises(MaskDimensionError):
            self.editor.add_adjustment(ExposureAdjustment(0.5), mask=wrong_size)
        with self.assertRaises(TypeError):
            self.editor.add_adjustment(ExposureAdjustment(0.5), mask="left")  # type: ignore[arg-type]
        self.assertEqual(self.editor.nodes, ())
        self.assertEqual(len(self.editor.history_entries), 1)

    def test_set_mask_and_clear_mask_are_undoable(self) -> None:
        node_id = self.editor.add_adjustment(ExposureAdjustment(0.8))
        global_render = self.editor.render()

        self.editor.set_mask(node_id, self.left)
        self.assertEqual(self.editor.nodes[0].mask, self.left)
        self.assertEqual(
            self.editor.history_entries[-1].action, f"为 曝光 [{node_id}] 设置蒙版「左侧」"
        )
        self.assertEqual(len(self.editor.history_entries), 3)
        local_render = self.editor.render()
        self.assertFalse(np.allclose(local_render.pixels, global_render.pixels))
        np.testing.assert_array_equal(local_render.pixels[:, 8:], self.original.pixels[:, 8:])

        history_length = len(self.editor.history_entries)
        self.editor.set_mask(node_id, self.left)  # 相同蒙版：无操作
        self.assertEqual(len(self.editor.history_entries), history_length)

        self.editor.set_mask(node_id, self.right)
        self.assertEqual(self.editor.nodes[0].mask, self.right)
        self.assertEqual(
            self.editor.history_entries[-1].action, f"更新 曝光 [{node_id}] 的蒙版「左侧」为「右侧」"
        )
        right_render = self.editor.render()
        np.testing.assert_array_equal(right_render.pixels[:, :8], self.original.pixels[:, :8])
        self.assertFalse(np.allclose(right_render.pixels[:, 8:], self.original.pixels[:, 8:]))

        self.editor.clear_mask(node_id)
        self.assertIsNone(self.editor.nodes[0].mask)
        self.assertEqual(self.editor.history_entries[-1].action, f"移除 曝光 [{node_id}] 的蒙版")
        np.testing.assert_allclose(self.editor.render().pixels, global_render.pixels, atol=1e-7)

        history_length = len(self.editor.history_entries)
        self.editor.clear_mask(node_id)  # 没有蒙版：无操作
        self.assertEqual(len(self.editor.history_entries), history_length)

        self.assertTrue(self.editor.undo())
        self.assertEqual(self.editor.nodes[0].mask, self.right)
        self.assertTrue(self.editor.undo())
        self.assertEqual(self.editor.nodes[0].mask, self.left)
        self.assertTrue(self.editor.redo())
        self.assertEqual(self.editor.nodes[0].mask, self.right)
        self.assertTrue(self.editor.redo())
        self.assertIsNone(self.editor.nodes[0].mask)

    def test_mask_preserved_when_modifying_enabling_and_reordering(self) -> None:
        exposure_id = self.editor.add_adjustment(ExposureAdjustment(0.4), mask=self.left)
        saturation_id = self.editor.add_adjustment(SaturationAdjustment(0.3), mask=self.right)

        self.editor.set_adjustment(exposure_id, ExposureAdjustment(0.9))
        self.assertEqual(self.editor.nodes[0].mask, self.left)
        self.assertEqual(self.editor.nodes[1].mask, self.right)

        self.editor.set_enabled(saturation_id, False)
        self.assertEqual(self.editor.nodes[1].mask, self.right)
        self.assertFalse(self.editor.nodes[1].enabled)
        self.editor.set_enabled(saturation_id, True)
        render_before_move = self.editor.render()

        self.editor.move_adjustment(saturation_id, 0)
        self.assertEqual(self.editor.nodes[0].id, saturation_id)
        self.assertEqual(self.editor.nodes[0].mask, self.right)
        self.assertEqual(self.editor.nodes[1].mask, self.left)

        # 还原顺序后渲染结果应与移动前一致
        self.editor.move_adjustment(exposure_id, 0)
        rendered = self.editor.render()
        np.testing.assert_allclose(rendered.pixels, render_before_move.pixels, atol=1e-7)
        self.assertEqual(self.editor.nodes[0].id, exposure_id)
        self.assertEqual(self.editor.nodes[1].id, saturation_id)

    def test_mask_errors_do_not_change_history(self) -> None:
        node_id = self.editor.add_adjustment(ExposureAdjustment(0.4))
        history_length = len(self.editor.history_entries)
        wrong_size = Mask(weights=np.ones((2, 2), dtype=np.float32))

        with self.assertRaises(MaskDimensionError):
            self.editor.set_mask(node_id, wrong_size)
        with self.assertRaises(TypeError):
            self.editor.set_mask(node_id, "left")  # type: ignore[arg-type]
        with self.assertRaises(NodeNotFoundError):
            self.editor.set_mask("missing", self.left)
        with self.assertRaises(NodeNotFoundError):
            self.editor.clear_mask("missing")
        with self.assertRaises(MaskDimensionError):
            self.editor.add_adjustment(ExposureAdjustment(0.2), mask=wrong_size)
        with self.assertRaises(TypeError):
            self.editor.add_adjustment(ExposureAdjustment(0.2), mask="left")  # type: ignore[arg-type]
        self.assertIsNone(self.editor.nodes[0].mask)
        self.assertEqual(len(self.editor.history_entries), history_length)

    def test_reset_and_undo_restore_nodes_with_masks(self) -> None:
        ids = [
            self.editor.add_adjustment(ExposureAdjustment(0.4), mask=self.left),
            self.editor.add_adjustment(SaturationAdjustment(0.2), mask=self.right),
        ]
        self.editor.reset()
        self.assertEqual(self.editor.nodes, ())
        np.testing.assert_array_equal(self.editor.render().pixels, self.original.pixels)

        self.assertTrue(self.editor.undo())
        self.assertEqual([node.id for node in self.editor.nodes], ids)
        self.assertEqual(self.editor.nodes[0].mask, self.left)
        self.assertEqual(self.editor.nodes[1].mask, self.right)

    def test_describe_includes_mask_summary(self) -> None:
        node_id = self.editor.add_adjustment(ExposureAdjustment(0.4), mask=self.left)
        description = self.editor.describe()
        self.assertEqual(
            description["nodes"][0]["mask"],
            {
                "name": "左侧",
                "width": self.width,
                "height": self.height,
                "coverage": 0.5,
            },
        )
        self.assertEqual(description["nodes"][0]["id"], node_id)

    def test_removed_masked_node_returns_with_mask_on_undo(self) -> None:
        node_id = self.editor.add_adjustment(ExposureAdjustment(0.4), mask=self.left)
        removed = self.editor.remove_adjustment(node_id)
        self.assertEqual(removed.mask, self.left)
        self.assertEqual(self.editor.nodes, ())
        self.assertTrue(self.editor.undo())
        self.assertEqual(self.editor.nodes[0].mask, self.left)

    def test_change_adjustment_type_still_rejected_for_masked_node(self) -> None:
        node_id = self.editor.add_adjustment(ExposureAdjustment(0.4), mask=self.left)
        with self.assertRaises(EditorError):
            self.editor.set_adjustment(node_id, SaturationAdjustment(0.2))
        self.assertEqual(self.editor.nodes[0].mask, self.left)


if __name__ == "__main__":
    unittest.main()
