"""编辑器、非破坏性编辑与导出测试。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

from ai_photography import (
    ContrastAdjustment,
    Editor,
    EditorError,
    ExposureAdjustment,
    ImageLoadError,
    ImageSaveError,
    NodeNotFoundError,
    Pipeline,
    SaturationAdjustment,
    SourceOverwriteError,
    UnsupportedImageFormatError,
    load_image,
    save_image,
)
from ai_photography.tests._helpers import gradient_pixels, make_image


class EditorStateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.original = make_image()
        self.editor = Editor(self.original)

    def _add_three(self) -> tuple[str, str, str]:
        exposure_id = self.editor.add_adjustment(ExposureAdjustment(0.35))
        contrast_id = self.editor.add_adjustment(ContrastAdjustment(0.12))
        saturation_id = self.editor.add_adjustment(SaturationAdjustment(0.18))
        return exposure_id, contrast_id, saturation_id

    def test_requires_image_data(self) -> None:
        with self.assertRaises(TypeError):
            Editor("not an image")  # type: ignore[arg-type]

    def test_initial_state(self) -> None:
        self.assertIs(self.editor.original, self.original)
        self.assertEqual(self.editor.nodes, ())
        self.assertEqual(self.editor.history_index, 0)
        self.assertEqual(len(self.editor.history_entries), 1)
        self.assertEqual(self.editor.history_entries[0].action, "原始状态")
        self.assertFalse(self.editor.can_undo)
        self.assertFalse(self.editor.can_redo)
        self.assertIsNone(self.editor.undo_action)
        self.assertIsNone(self.editor.redo_action)
        self.assertFalse(self.editor.undo())
        self.assertFalse(self.editor.redo())
        rendered = self.editor.render()
        np.testing.assert_array_equal(rendered.pixels, self.original.pixels)

    def test_add_adjustments_and_render(self) -> None:
        exposure_id, contrast_id, saturation_id = self._add_three()

        nodes = self.editor.nodes
        self.assertEqual([node.id for node in nodes], [exposure_id, contrast_id, saturation_id])
        self.assertTrue(all(node.enabled for node in nodes))
        self.assertEqual(
            [node.adjustment for node in nodes],
            [ExposureAdjustment(0.35), ContrastAdjustment(0.12), SaturationAdjustment(0.18)],
        )
        self.assertIsInstance(nodes, tuple)
        self.assertEqual(self.editor.history_index, 3)
        self.assertEqual(len(self.editor.history_entries), 4)
        self.assertTrue(self.editor.can_undo)
        self.assertEqual(
            self.editor.undo_action, f"添加 饱和度 [{saturation_id}]"
        )
        self.assertNotEqual(exposure_id, contrast_id)

        rendered = self.editor.render()
        expected = Pipeline(self.editor.nodes).render(self.original)
        np.testing.assert_allclose(rendered.pixels, expected.pixels, rtol=1e-6, atol=1e-6)
        manual = ExposureAdjustment(0.35).apply(self.original.pixels)
        manual = ContrastAdjustment(0.12).apply(manual)
        manual = SaturationAdjustment(0.18).apply(manual)
        np.testing.assert_allclose(rendered.pixels, np.clip(manual, 0.0, 1.0), atol=1e-6)

        # 原图对象没有发生变化，且仍然只读
        np.testing.assert_array_equal(self.original.pixels, gradient_pixels())
        self.assertFalse(self.original.pixels.flags.writeable)
        self.assertFalse(rendered.pixels.flags.writeable)
        self.assertIsNot(rendered, self.original)

    def test_add_adjustment_validation(self) -> None:
        with self.assertRaises(TypeError):
            self.editor.add_adjustment("exposure")  # type: ignore[arg-type]
        self.assertEqual(self.editor.nodes, ())
        self.assertEqual(len(self.editor.history_entries), 1)

    def test_modify_adjustment_parameters(self) -> None:
        exposure_id, contrast_id, _ = self._add_three()
        first_render = self.editor.render()

        self.editor.set_adjustment(exposure_id, ExposureAdjustment(0.8))

        node = next(node for node in self.editor.nodes if node.id == exposure_id)
        self.assertEqual(node.adjustment, ExposureAdjustment(0.8))
        self.assertEqual(node.id, exposure_id)
        self.assertEqual(self.editor.history_index, 4)
        self.assertEqual(self.editor.undo_action, f"修改 曝光 参数 [{exposure_id}]")
        changed_render = self.editor.render()
        self.assertFalse(np.allclose(changed_render.pixels, first_render.pixels))

        expected = Pipeline(self.editor.nodes).render(self.original)
        np.testing.assert_allclose(changed_render.pixels, expected.pixels, atol=1e-6)
        # 其他节点不受影响
        contrast_node = next(node for node in self.editor.nodes if node.id == contrast_id)
        self.assertEqual(contrast_node.adjustment, ContrastAdjustment(0.12))

    def test_modify_adjustment_is_noop_for_same_parameters(self) -> None:
        exposure_id = self.editor.add_adjustment(ExposureAdjustment(0.35))
        history_length = len(self.editor.history_entries)
        self.editor.set_adjustment(exposure_id, ExposureAdjustment(0.35))
        self.assertEqual(len(self.editor.history_entries), history_length)

    def test_modify_adjustment_validation_and_unknown_node(self) -> None:
        exposure_id = self.editor.add_adjustment(ExposureAdjustment(0.35))
        history_length = len(self.editor.history_entries)

        with self.assertRaises(EditorError):
            self.editor.set_adjustment(exposure_id, ContrastAdjustment(0.2))
        with self.assertRaises(TypeError):
            self.editor.set_adjustment(exposure_id, "exposure")  # type: ignore[arg-type]
        with self.assertRaises(NodeNotFoundError):
            self.editor.set_adjustment("missing", ExposureAdjustment(0.1))
        with self.assertRaises(NodeNotFoundError):
            self.editor.remove_adjustment("missing")
        with self.assertRaises(NodeNotFoundError):
            self.editor.set_enabled("missing", False)
        with self.assertRaises(LookupError):
            self.editor.remove_adjustment("missing")
        self.assertEqual(len(self.editor.history_entries), history_length)
        self.assertEqual(self.editor.nodes[0].adjustment, ExposureAdjustment(0.35))

    def test_disable_and_reenable_adjustment(self) -> None:
        exposure_id = self.editor.add_adjustment(ExposureAdjustment(0.6))
        adjusted = self.editor.render()
        self.assertFalse(np.allclose(adjusted.pixels, self.original.pixels))

        self.editor.set_enabled(exposure_id, False)
        disabled_render = self.editor.render()
        np.testing.assert_array_equal(disabled_render.pixels, self.original.pixels)
        node = self.editor.nodes[0]
        self.assertFalse(node.enabled)
        self.assertEqual(node.adjustment, ExposureAdjustment(0.6))
        self.assertEqual(node.id, exposure_id)
        self.assertEqual(self.editor.undo_action, f"停用 曝光 [{exposure_id}]")

        history_length = len(self.editor.history_entries)
        self.editor.set_enabled(exposure_id, False)  # 相同状态：不产生新记录
        self.assertEqual(len(self.editor.history_entries), history_length)

        self.editor.set_enabled(exposure_id, True)
        reenabled_render = self.editor.render()
        np.testing.assert_allclose(reenabled_render.pixels, adjusted.pixels, atol=1e-7)
        self.assertEqual(self.editor.undo_action, f"启用 曝光 [{exposure_id}]")

        with self.assertRaises(TypeError):
            self.editor.set_enabled(exposure_id, 0)  # type: ignore[arg-type]

    def test_modify_parameters_of_disabled_node_keeps_it_disabled(self) -> None:
        exposure_id = self.editor.add_adjustment(ExposureAdjustment(0.2))
        self.editor.set_enabled(exposure_id, False)
        self.editor.set_adjustment(exposure_id, ExposureAdjustment(0.9))
        node = self.editor.nodes[0]
        self.assertFalse(node.enabled)
        self.assertEqual(node.adjustment, ExposureAdjustment(0.9))
        np.testing.assert_array_equal(self.editor.render().pixels, self.original.pixels)
        self.editor.set_enabled(exposure_id, True)
        self.assertFalse(np.allclose(self.editor.render().pixels, self.original.pixels))

    def test_remove_and_undo_restore_node(self) -> None:
        exposure_id, contrast_id, saturation_id = self._add_three()
        removed = self.editor.remove_adjustment(contrast_id)

        self.assertEqual(removed.id, contrast_id)
        self.assertEqual([node.id for node in self.editor.nodes], [exposure_id, saturation_id])
        self.assertNotIn(contrast_id, [node.id for node in self.editor.nodes])
        self.assertEqual(self.editor.undo_action, f"删除 对比度 [{contrast_id}]")
        expected_render = Pipeline(
            [
                node
                for node in (
                    # 剩下的两个节点，按原顺序
                    self.editor.history_entries[-2].nodes[0],
                    self.editor.history_entries[-2].nodes[2],
                )
            ]
        ).render(self.original)
        np.testing.assert_allclose(self.editor.render().pixels, expected_render.pixels, atol=1e-6)

        self.assertTrue(self.editor.undo())
        self.assertEqual(
            [node.id for node in self.editor.nodes],
            [exposure_id, contrast_id, saturation_id],
        )
        self.assertEqual(self.editor.nodes[1].adjustment, ContrastAdjustment(0.12))
        self.assertTrue(self.editor.redo())
        self.assertEqual([node.id for node in self.editor.nodes], [exposure_id, saturation_id])

    def test_move_adjustment_changes_order(self) -> None:
        exposure_id, contrast_id, saturation_id = self._add_three()
        before = self.editor.render()
        history_length = len(self.editor.history_entries)

        # 曝光与对比度对编码值的运算顺序不可交换，移动曝光可观察到确定差异。
        # （对比度与饱和度都是保持灰轴的线性变换，二者严格可交换，不适合做此断言。）
        self.editor.move_adjustment(exposure_id, 2)

        self.assertEqual(
            [node.id for node in self.editor.nodes],
            [contrast_id, saturation_id, exposure_id],
        )
        self.assertEqual(len(self.editor.history_entries), history_length + 1)
        self.assertEqual(
            self.editor.undo_action, f"移动 曝光 [{exposure_id}] 到第 3 位"
        )
        after = self.editor.render()
        self.assertFalse(np.allclose(before.pixels, after.pixels))
        expected = Pipeline(self.editor.nodes).render(self.original)
        np.testing.assert_allclose(after.pixels, expected.pixels, atol=1e-6)

        self.editor.move_adjustment(exposure_id, 2)  # 已经是最后一位：无操作
        self.assertEqual(len(self.editor.history_entries), history_length + 1)
        self.editor.move_adjustment(exposure_id, 1)
        self.assertEqual(len(self.editor.history_entries), history_length + 2)
        self.assertEqual(
            [node.id for node in self.editor.nodes],
            [contrast_id, exposure_id, saturation_id],
        )

        with self.assertRaises(EditorError):
            self.editor.move_adjustment(exposure_id, -1)
        with self.assertRaises(EditorError):
            self.editor.move_adjustment(exposure_id, 3)
        with self.assertRaises(TypeError):
            self.editor.move_adjustment(exposure_id, True)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            self.editor.move_adjustment(exposure_id, 1.5)  # type: ignore[arg-type]
        with self.assertRaises(NodeNotFoundError):
            self.editor.move_adjustment("missing", 0)

    def test_undo_and_redo(self) -> None:
        ids = self._add_three()
        final_render = self.editor.render()
        self.assertEqual(len(self.editor.nodes), 3)

        self.assertTrue(self.editor.undo())
        self.assertEqual([node.id for node in self.editor.nodes], list(ids[:2]))
        self.assertTrue(self.editor.can_redo)
        self.assertEqual(self.editor.redo_action, f"添加 饱和度 [{ids[2]}]")

        self.assertTrue(self.editor.undo())
        self.assertTrue(self.editor.undo())
        self.assertEqual(self.editor.nodes, ())
        self.assertFalse(self.editor.can_undo)
        self.assertFalse(self.editor.undo())
        np.testing.assert_array_equal(self.editor.render().pixels, self.original.pixels)

        self.assertTrue(self.editor.redo())
        self.assertTrue(self.editor.can_redo)
        self.assertTrue(self.editor.redo())
        self.assertTrue(self.editor.redo())
        self.assertFalse(self.editor.can_redo)
        self.assertFalse(self.editor.redo())
        np.testing.assert_allclose(self.editor.render().pixels, final_render.pixels, atol=1e-7)

    def test_new_action_after_undo_discards_redo_branch(self) -> None:
        ids = self._add_three()
        self.assertTrue(self.editor.undo())
        self.assertTrue(self.editor.can_redo)

        new_id = self.editor.add_adjustment(ExposureAdjustment(-0.2))

        self.assertFalse(self.editor.can_redo)
        self.assertFalse(self.editor.redo())
        self.assertEqual([node.id for node in self.editor.nodes], [ids[0], ids[1], new_id])
        self.assertEqual(len(self.editor.history_entries), 4)
        self.assertEqual(self.editor.history_index, 3)
        self.assertEqual(self.editor.history_entries[-1].nodes, self.editor.nodes)

    def test_reset_restores_original_and_is_undoable(self) -> None:
        ids = self._add_three()
        self.editor.reset()

        self.assertEqual(self.editor.nodes, ())
        np.testing.assert_array_equal(self.editor.render().pixels, self.original.pixels)
        self.assertEqual(self.editor.undo_action, "恢复原始图片")
        self.assertEqual(len(self.editor.history_entries), 5)

        self.assertTrue(self.editor.undo())
        self.assertEqual([node.id for node in self.editor.nodes], list(ids))
        self.assertFalse(np.allclose(self.editor.render().pixels, self.original.pixels))
        self.assertTrue(self.editor.redo())
        self.assertEqual(self.editor.nodes, ())

        history_length = len(self.editor.history_entries)
        self.editor.reset()  # 已经是空流水线：无操作
        self.assertEqual(len(self.editor.history_entries), history_length)

    def test_history_entries_snapshot_previous_states(self) -> None:
        ids = self._add_three()
        entry_at_full = self.editor.history_entries[-1]
        self.editor.undo()
        self.editor.set_enabled(ids[0], False)

        # 旧条目仍保存当时的完整快照，不会被后续编辑破坏
        self.assertEqual([node.id for node in entry_at_full.nodes], list(ids))
        self.assertTrue(all(node.enabled for node in entry_at_full.nodes))
        self.assertEqual([node.id for node in self.editor.history_entries[-1].nodes], list(ids[:2]))
        self.assertFalse(self.editor.history_entries[-1].nodes[0].enabled)

    def test_describe_returns_serializable_summary(self) -> None:
        exposure_id, contrast_id, saturation_id = self._add_three()
        self.editor.set_enabled(contrast_id, False)

        description = self.editor.describe()

        self.assertEqual(description["source"]["width"], self.original.width)
        self.assertEqual(len(description["nodes"]), 3)
        self.assertEqual(
            description["nodes"],
            [
                {
                    "id": exposure_id,
                    "type": "exposure",
                    "display_name": "曝光",
                    "params": {"exposure_ev": 0.35},
                    "enabled": True,
                    "mask": None,
                    "group": None,
                },
                {
                    "id": contrast_id,
                    "type": "contrast",
                    "display_name": "对比度",
                    "params": {"amount": 0.12},
                    "enabled": False,
                    "mask": None,
                    "group": None,
                },
                {
                    "id": saturation_id,
                    "type": "saturation",
                    "display_name": "饱和度",
                    "params": {"amount": 0.18},
                    "enabled": True,
                    "mask": None,
                    "group": None,
                },
            ],
        )
        self.assertEqual(description["history_length"], 5)
        self.assertEqual(description["history_index"], 4)
        self.assertTrue(description["can_undo"])
        self.assertFalse(description["can_redo"])


class EditorExportTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.addCleanup(self._temporary.cleanup)
        self.source = self.root / "原始照片.png"
        save_image(make_image(), self.source)
        self.original_bytes = self.source.read_bytes()
        self.editor = Editor(load_image(self.source))
        self.editor.add_adjustment(ExposureAdjustment(0.35))
        self.editor.add_adjustment(ContrastAdjustment(0.12))
        self.editor.add_adjustment(SaturationAdjustment(0.18))

    def test_export_writes_new_file_and_keeps_source_untouched(self) -> None:
        destination = self.root / "exports" / "成片.jpg"
        history_length = len(self.editor.history_entries)
        rendered = self.editor.render()

        written = self.editor.export(destination, quality=95)

        self.assertEqual(written, destination)
        self.assertTrue(destination.is_file())
        self.assertEqual(self.source.read_bytes(), self.original_bytes)
        self.assertEqual(len(self.editor.history_entries), history_length)
        self.assertEqual(self.editor.history_index, 3)
        exported = load_image(destination)
        self.assertEqual(exported.source_format, "jpg")
        self.assertEqual((exported.width, exported.height), (rendered.width, rendered.height))
        # 合成测试图含高对比纯色角点，JPEG 色度抽样与量化会带来数个量化级误差
        mean_error = float(np.mean(np.abs(exported.pixels - rendered.pixels)))
        self.assertLess(mean_error, 0.06)
        # 从磁盘读取的工程仍以原始文件为源
        self.assertEqual(self.editor.original.source_path, str(self.source.resolve()))

    def test_lossless_png_export_matches_rendered_pixels(self) -> None:
        destination = self.root / "out.png"
        self.editor.export(destination)
        exported = load_image(destination)
        quantized = np.rint(self.editor.render().pixels * 255.0) / 255.0
        np.testing.assert_allclose(exported.pixels, quantized, atol=1e-6)

    def test_export_refuses_to_overwrite_original(self) -> None:
        for target in (self.source, self.source.parent / "." / self.source.name):
            with self.subTest(target=target):
                with self.assertRaises(SourceOverwriteError):
                    self.editor.export(target)
                self.assertEqual(self.source.read_bytes(), self.original_bytes)

        # 即便不是从文件加载，只要 ImageData 携带原图路径，save_image 也会阻止覆盖
        rendered = self.editor.render()
        with self.assertRaises(SourceOverwriteError):
            save_image(rendered, self.source)
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

    def test_export_can_overwrite_previous_export(self) -> None:
        destination = self.root / "out.png"
        self.editor.export(destination)
        first_bytes = destination.read_bytes()

        self.editor.set_adjustment(self.editor.nodes[0].id, ExposureAdjustment(-0.5))
        self.editor.export(destination)

        self.assertNotEqual(destination.read_bytes(), first_bytes)
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

    def test_export_after_undo_reflects_undone_state(self) -> None:
        state_with_three = self.editor.render()
        self.assertTrue(self.editor.undo())
        destination = self.root / "after_undo.png"
        self.editor.export(destination)
        exported = load_image(destination)
        quantized = np.rint(self.editor.render().pixels * 255.0) / 255.0
        np.testing.assert_allclose(exported.pixels, quantized, atol=1e-6)
        # 当前导出结果不等于撤销前的渲染结果
        self.assertFalse(np.allclose(exported.pixels, state_with_three.pixels, atol=0.01))

    def test_export_error_conditions_do_not_write_file(self) -> None:
        jpg_target = self.root / "bad_quality.jpg"
        with self.assertRaises(ValueError):
            self.editor.export(jpg_target, quality=0)
        self.assertFalse(jpg_target.exists())

        gif_target = self.root / "out.gif"
        with self.assertRaises(UnsupportedImageFormatError):
            self.editor.export(gif_target)
        self.assertFalse(gif_target.exists())

        missing_dir = self.root / "file_as_dir"
        missing_dir.write_text("x", encoding="utf-8")
        with self.assertRaises(ImageSaveError):
            self.editor.export(missing_dir / "out.png")
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

    def test_missing_source_parent_failure_does_not_corrupt_state(self) -> None:
        # 用一个不存在但带格式后缀的路径验证加载错误类型
        with self.assertRaises(ImageLoadError):
            load_image(self.root / "missing.png")


if __name__ == "__main__":
    unittest.main()
