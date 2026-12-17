"""第四阶段工程存储测试：SQLite 工程数据库、工程目录、完整历史 / 审计 / 导出与训练桥接。"""

from __future__ import annotations

import hashlib
import sqlite3
import tempfile
import unittest
from pathlib import Path

import numpy as np

from ai_photography import (
    ContentGuard,
    ContentPolicyError,
    ContrastAdjustment,
    Editor,
    ExportRecord,
    ExposureAdjustment,
    Feedback,
    GoldenHourEffect,
    HSLAdjustment,
    ImageData,
    MaskManager,
    MistEffect,
    ProjectDataError,
    ProjectInfo,
    ProjectManager,
    ProjectNotFoundError,
    SaturationAdjustment,
    SourceOverwriteError,
    StorageError,
    TrainingDataset,
    __version__,
    load_image,
    save_image,
)
from ai_photography.adjustments.base import Adjustment
from ai_photography.tests._helpers import gradient_pixels, make_image


class _DeniedRepaint(Adjustment):
    """测试用未注册生成式操作；用于验证被拒操作审计可以随工程持久化。"""

    type_name = "test_denied_repaint"
    display_name = "测试重绘"
    effect_family = "generative"

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        return np.array(pixels, dtype=np.float32, copy=True)


class ProjectManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.addCleanup(self._temporary.cleanup)
        self.source = self.root / "input.png"
        save_image(make_image(), self.source)
        self.original_bytes = self.source.read_bytes()
        self.store = self.root / "store"
        self.manager = ProjectManager(self.store)
        self.addCleanup(self.manager.close)

    # ------------------------------------------------------------------
    # 辅助
    # ------------------------------------------------------------------
    def _make_editor(self, *, with_redo: bool = False) -> Editor:
        editor = Editor(load_image(self.source))
        exposure_id = editor.add_adjustment(ExposureAdjustment(0.3))
        left = MaskManager.create_rectangular(16, 12, 0, 0, 8, 12, name="左侧")
        editor.add_adjustment(
            HSLAdjustment(saturation=0.2, color_range="blue"), mask=left
        )
        editor.add_adjustment(GoldenHourEffect(0.2))
        if with_redo:
            editor.set_adjustment(exposure_id, ExposureAdjustment(0.5))
            editor.undo()
        return editor

    def _assert_editors_equivalent(
        self, loaded: Editor, expected: Editor, *, render_atol: float = 1e-3
    ) -> None:
        self.assertEqual(loaded.history_index, expected.history_index)
        self.assertEqual(len(loaded.history_entries), len(expected.history_entries))
        for loaded_entry, expected_entry in zip(loaded.history_entries, expected.history_entries):
            self.assertEqual(loaded_entry.action, expected_entry.action)
            self.assertEqual(loaded_entry.timestamp, expected_entry.timestamp)
            self.assertEqual(len(loaded_entry.nodes), len(expected_entry.nodes))
            for loaded_node, expected_node in zip(loaded_entry.nodes, expected_entry.nodes):
                self.assertEqual(loaded_node.id, expected_node.id)
                self.assertEqual(loaded_node.adjustment, expected_node.adjustment)
                self.assertEqual(loaded_node.enabled, expected_node.enabled)
                if expected_node.mask is None:
                    self.assertIsNone(loaded_node.mask)
                else:
                    self.assertIsNotNone(loaded_node.mask)
                    assert loaded_node.mask is not None
                    self.assertEqual(loaded_node.mask.name, expected_node.mask.name)
                    self.assertEqual(
                        (loaded_node.mask.width, loaded_node.mask.height),
                        (expected_node.mask.width, expected_node.mask.height),
                    )
                    np.testing.assert_allclose(
                        loaded_node.mask.weights, expected_node.mask.weights, atol=1e-4
                    )
        self.assertEqual(
            [entry.to_dict() for entry in loaded.audit_entries],
            [entry.to_dict() for entry in expected.audit_entries],
        )
        np.testing.assert_allclose(
            loaded.render().pixels, expected.render().pixels, atol=render_atol
        )

    def _mask_files(self, workspace: Path) -> list[Path]:
        masks_dir = workspace / "masks"
        if not masks_dir.is_dir():
            return []
        return sorted(masks_dir.glob("*.png"))

    # ------------------------------------------------------------------
    # 创建 / 加载
    # ------------------------------------------------------------------
    def test_create_project_and_load_roundtrip_preserves_full_state(self) -> None:
        editor = self._make_editor(with_redo=True)
        self.assertTrue(editor.can_redo)
        expected_mask = editor.nodes[1].mask
        assert expected_mask is not None

        info = self.manager.create_project("  我的工程  ", editor)

        self.assertIsInstance(info, ProjectInfo)
        self.assertRegex(info.id, r"^prj_[0-9a-f]{16}$")
        self.assertEqual(info.name, "我的工程")
        self.assertEqual(info.app_version, __version__)
        self.assertEqual(info.path, (self.manager.projects_dir / info.id).resolve())
        self.assertEqual(info.source_path, info.path / "original.png")
        self.assertEqual(info.source_sha256, hashlib.sha256(self.original_bytes).hexdigest())
        self.assertEqual((info.source_width, info.source_height), (16, 12))
        self.assertEqual((info.source_format, info.source_dtype), ("png", "uint8"))
        self.assertEqual(info.history_index, editor.history_index)
        self.assertEqual(info.history_length, len(editor.history_entries))
        self.assertEqual(info.export_count, 0)
        self.assertEqual(self.source.read_bytes(), self.original_bytes)
        self.assertEqual(info.source_path.read_bytes(), self.original_bytes)

        # 工程目录：原图副本 + 内容寻址蒙版
        self.assertTrue(self.manager.database_path.is_file())
        mask_files = self._mask_files(info.path)
        self.assertEqual(len(mask_files), 1)
        self.assertRegex(mask_files[0].stem, r"^[0-9a-f]{64}$")
        self.assertEqual(
            sorted(p.relative_to(info.path).as_posix() for p in info.path.rglob("*") if p.is_file()),
            ["masks/" + mask_files[0].name, "original.png"],
        )

        # SQLite：结构化表与版本
        connection = sqlite3.connect(self.manager.database_path)
        try:
            tables = {
                row[0]
                for row in connection.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            self.assertTrue({"projects", "history_entries", "exports"} <= tables)
            self.assertEqual(connection.execute("PRAGMA user_version").fetchone()[0], 1)
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM projects").fetchone()[0], 1)
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM history_entries").fetchone()[0],
                len(editor.history_entries),
            )
            project_row = connection.execute(
                "SELECT name, source_pixel_sha256, audit_json FROM projects"
            ).fetchone()
            self.assertEqual(project_row[0], "我的工程")
            self.assertRegex(project_row[1], r"^[0-9a-f]{64}$")
            self.assertTrue(project_row[2].startswith("["))
        finally:
            connection.close()

        loaded = self.manager.load_editor(info.id)
        self.assertEqual(loaded.original.width, 16)
        self.assertEqual(loaded.original.height, 12)
        self.assertEqual(loaded.original.source_path, str(info.source_path))
        np.testing.assert_array_equal(loaded.original.pixels, editor.original.pixels)
        self._assert_editors_equivalent(loaded, editor)
        self.assertTrue(loaded.can_undo)
        self.assertTrue(loaded.can_redo)
        self.assertEqual(loaded.guard.name, "non-generative-photo-editing")

        # 恢复后可以继续重做分支并保存：历史位置与节点都保留
        self.assertTrue(loaded.redo())
        self.assertEqual(loaded.nodes[0].adjustment, ExposureAdjustment(0.5))
        saved = self.manager.save_editor(info.id, loaded)
        self.assertEqual(saved.history_index, editor.history_index + 1)
        reloaded = self.manager.load_editor(info.id)
        self.assertEqual(reloaded.history_index, saved.history_index)
        self.assertEqual(reloaded.nodes[0].adjustment, ExposureAdjustment(0.5))
        self.assertFalse(reloaded.can_redo)

    def test_audit_log_and_continued_editing_survive_reload(self) -> None:
        editor = self._make_editor()
        with self.assertRaises(ContentPolicyError):
            editor.add_adjustment(_DeniedRepaint())
        self.assertTrue(any(not entry.allowed for entry in editor.audit_entries))

        info = self.manager.create_project("审计工程", editor)
        loaded = self.manager.load_editor(info.id)
        self._assert_editors_equivalent(loaded, editor)
        denied_entries = [entry for entry in loaded.audit_entries if not entry.allowed]
        self.assertEqual(len(denied_entries), 1)
        self.assertEqual(denied_entries[0].operation_type, "test_denied_repaint")
        self.assertFalse(denied_entries[0].allowed)

        loaded.add_adjustment(MistEffect(0.2, seed=3))
        loaded.set_enabled(loaded.nodes[0].id, False)
        loaded.undo()
        self.manager.save_editor(info.id, loaded)
        again = self.manager.load_editor(info.id)
        self._assert_editors_equivalent(again, loaded)
        actions = [entry.action for entry in again.audit_entries]
        self.assertEqual(actions[-3:], ["add_adjustment", "set_enabled", "undo"])
        self.assertEqual([entry.sequence for entry in again.audit_entries], list(range(1, len(actions) + 1)))
        self.assertTrue(again.audit_entries[-1].allowed)

        # 重新打开工程后继续编辑，审计序号继续递增
        before_count = len(again.audit_entries)
        again.add_adjustment(ContrastAdjustment(0.1))
        self.assertEqual(again.audit_entries[-1].sequence, before_count + 1)

    def test_in_memory_source_and_jpeg_source_copy(self) -> None:
        memory_editor = Editor(make_image())
        memory_editor.add_adjustment(ExposureAdjustment(0.2))
        memory_info = self.manager.create_project("内存原图", memory_editor)
        self.assertEqual(memory_info.source_path.name, "original.png")
        self.assertEqual((memory_info.source_format, memory_info.source_dtype), ("png", "uint8"))
        loaded_memory = self.manager.load_editor(memory_info.id)
        np.testing.assert_allclose(
            loaded_memory.original.pixels, memory_editor.original.pixels, atol=1 / 255 + 1e-6
        )
        self.assertEqual(
            [node.adjustment.type_name for node in loaded_memory.nodes], ["exposure"]
        )

        jpeg_source = self.root / "source.jpg"
        save_image(ImageData(pixels=gradient_pixels(48, 64)), jpeg_source, quality=92)
        jpeg_bytes = jpeg_source.read_bytes()
        jpeg_editor = Editor(load_image(jpeg_source))
        jpeg_editor.add_adjustment(ContrastAdjustment(0.1))
        jpeg_info = self.manager.create_project("JPEG 原图", jpeg_editor)
        self.assertEqual(jpeg_info.source_path.name, "original.jpg")
        self.assertEqual(jpeg_info.source_format, "jpg")
        self.assertEqual(jpeg_info.source_path.read_bytes(), jpeg_bytes)
        self.assertEqual(jpeg_source.read_bytes(), jpeg_bytes)
        loaded_jpeg = self.manager.load_editor(jpeg_info.id)
        self.assertEqual((loaded_jpeg.original.width, loaded_jpeg.original.height), (64, 48))
        np.testing.assert_allclose(
            loaded_jpeg.render().pixels, jpeg_editor.render().pixels, atol=1e-6
        )

    # ------------------------------------------------------------------
    # 保存 / 蒙版清理
    # ------------------------------------------------------------------
    def test_save_updates_history_and_cleans_unreferenced_masks(self) -> None:
        editor = self._make_editor()
        info = self.manager.create_project("清理蒙版", editor)
        self.assertEqual(len(self._mask_files(info.path)), 1)
        old_mask_files = set(self._mask_files(info.path))

        # 撤销回只含曝光的状态；此时重做分支仍引用蒙版
        self.assertTrue(editor.undo())
        self.assertTrue(editor.undo())
        self.assertEqual([node.adjustment.type_name for node in editor.nodes], ["exposure"])
        self.assertTrue(editor.can_redo)

        # 在撤销点做新编辑：丢弃引用蒙版的重做分支；新历史不再引用蒙版
        editor.add_adjustment(MistEffect(0.2, seed=1))
        self.assertFalse(editor.can_redo)
        saved = self.manager.save_editor(info.id, editor)

        self.assertEqual(saved.history_length, 3)
        self.assertEqual(saved.history_index, 2)
        self.assertEqual(self._mask_files(saved.path), [])
        for old_mask in old_mask_files:
            self.assertFalse(old_mask.exists())

        loaded = self.manager.load_editor(info.id)
        self.assertEqual(
            [node.adjustment.type_name for node in loaded.nodes], ["exposure", "mist"]
        )
        self._assert_editors_equivalent(loaded, editor)
        actions = [entry.action for entry in loaded.history_entries]
        self.assertEqual(actions[0], "原始状态")
        self.assertIn("曝光", actions[1])
        self.assertIn("薄雾", actions[2])
        self.assertFalse(
            any(node.mask is not None for entry in loaded.history_entries for node in entry.nodes)
        )

    # ------------------------------------------------------------------
    # 导出
    # ------------------------------------------------------------------
    def test_export_project_records_exports_and_saves_state(self) -> None:
        editor = self._make_editor()
        info = self.manager.create_project("导出工程", editor)
        initial_history_length = info.history_length
        editor.add_adjustment(MistEffect(0.2, seed=2))

        out_one = self.root / "out_one.jpg"
        record = self.manager.export_project(info.id, editor, out_one, quality=90)

        self.assertIsInstance(record, ExportRecord)
        self.assertEqual(record.project_id, info.id)
        self.assertEqual(record.output_path, str(out_one.resolve()))
        self.assertTrue(out_one.is_file())
        self.assertEqual(record.sha256, hashlib.sha256(out_one.read_bytes()).hexdigest())
        self.assertEqual((record.width, record.height), (16, 12))
        self.assertEqual(record.quality, 90)
        self.assertRegex(record.exported_at, r"^\d{4}-\d{2}-\d{2}T")
        self.assertEqual(self.manager.list_exports(info.id), (record,))
        updated = self.manager.get_project(info.id)
        self.assertEqual(updated.export_count, 1)
        self.assertEqual(updated.history_length, initial_history_length + 1)
        self.assertEqual(updated.history_index, editor.history_index)

        out_two = self.root / "out_two.webp"
        second = self.manager.export_project(info.id, editor, out_two, quality=80)
        self.assertGreater(second.id, record.id)
        self.assertEqual(second.output_path, str(out_two.resolve()))
        self.assertEqual(
            [item.id for item in self.manager.list_exports(info.id)], [record.id, second.id]
        )
        self.assertEqual(self.manager.get_project(info.id).export_count, 2)

        # 目标为原始源文件时禁止覆盖，且不新增导出记录
        with self.assertRaises(SourceOverwriteError):
            self.manager.export_project(info.id, editor, self.source)
        self.assertEqual(self.source.read_bytes(), self.original_bytes)
        self.assertEqual(len(self.manager.list_exports(info.id)), 2)

        # save_state=False：只导出并记录，不更新工程历史
        editor.add_adjustment(ContrastAdjustment(0.1))
        before_history_length = self.manager.get_project(info.id).history_length
        out_three = self.root / "out_three.png"
        third = self.manager.export_project(
            info.id, editor, out_three, quality=85, save_state=False
        )
        self.assertEqual(self.manager.get_project(info.id).history_length, before_history_length)
        self.assertEqual(self.manager.get_project(info.id).export_count, 3)
        self.assertTrue(out_three.is_file())
        self.assertEqual(len(self.manager.list_exports(info.id)), 3)
        self.assertEqual(third.project_id, info.id)

    def test_export_project_rejects_different_source_editor(self) -> None:
        editor = self._make_editor()
        info = self.manager.create_project("源一致性", editor)
        other_editor = Editor(ImageData(pixels=gradient_pixels(16, 12)))
        other_editor.add_adjustment(ExposureAdjustment(0.1))
        with self.assertRaises(ProjectDataError):
            self.manager.export_project(info.id, other_editor, self.root / "wrong.jpg")
        self.assertFalse((self.root / "wrong.jpg").exists())
        self.assertEqual(self.manager.get_project(info.id).export_count, 0)

    # ------------------------------------------------------------------
    # 训练桥接
    # ------------------------------------------------------------------
    def test_export_training_sample_bridge(self) -> None:
        editor = self._make_editor()
        info = self.manager.create_project("训练桥接", editor)
        dataset_root = self.root / "training_export"
        dataset = TrainingDataset(dataset_root)

        sample = self.manager.export_training_sample(
            info.id,
            dataset,
            feedback=Feedback(rating=5, tags=("warm", "sky"), notes="工程导出"),
            split="train",
            sample_id="project-sample-001",
        )

        self.assertEqual(sample.sample_id, "project-sample-001")
        self.assertEqual(sample.split, "train")
        self.assertEqual(sample.feedback, Feedback(rating=5, tags=("warm", "sky"), notes="工程导出"))
        self.assertEqual(
            [node.type for node in sample.nodes],
            ["exposure", "hsl", "golden_hour"],
        )
        self.assertEqual(len(sample.masks), 1)
        self.assertTrue((dataset_root / sample.source.path).is_file())
        self.assertEqual((dataset_root / sample.source.path).read_bytes(), self.original_bytes)
        self.assertTrue((dataset_root / sample.result.path).is_file())
        self.assertTrue((dataset_root / sample.masks[0].path).is_file())
        self.assertEqual(len(list(dataset.iter_samples())), 1)
        self.assertEqual(self.manager.get_project(info.id).export_count, 0)
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

    # ------------------------------------------------------------------
    # 完整性校验
    # ------------------------------------------------------------------
    def test_original_and_mask_tampering_detected(self) -> None:
        editor = self._make_editor()
        info = self.manager.create_project("完整性", editor)

        original_path = info.source_path
        original_path.write_bytes(self.original_bytes + b"tampered")
        with self.assertRaisesRegex(ProjectDataError, "原始图片"):
            self.manager.load_editor(info.id)
        original_path.write_bytes(self.original_bytes)
        self.manager.load_editor(info.id)  # 恢复正常

        mask_path = self._mask_files(info.path)[0]
        tampered_mask = MaskManager.create_rectangular(16, 12, 8, 0, 16, 12, name="篡改")
        MaskManager.save(tampered_mask, mask_path)
        with self.assertRaisesRegex(ProjectDataError, "蒙版"):
            self.manager.load_editor(info.id)

    def test_history_audit_and_index_tampering_detected(self) -> None:
        editor = self._make_editor(with_redo=True)
        first = self.manager.create_project("审计篡改", editor)
        second = self.manager.create_project("历史篡改", editor)
        third = self.manager.create_project("索引篡改", editor)

        connection = sqlite3.connect(self.manager.database_path)
        try:
            with connection:
                connection.execute(
                    "UPDATE projects SET audit_json = ? WHERE id = ?", ("{not json", first.id)
                )
                connection.execute(
                    "UPDATE history_entries SET nodes_json = ? "
                    "WHERE project_id = ? AND position = 0",
                    ("not-json", second.id),
                )
                connection.execute(
                    "UPDATE projects SET current_history_index = 99 WHERE id = ?", (third.id,)
                )
        finally:
            connection.close()

        with self.assertRaisesRegex(ProjectDataError, "审计"):
            self.manager.load_editor(first.id)
        with self.assertRaisesRegex(ProjectDataError, "历史|JSON"):
            self.manager.load_editor(second.id)
        with self.assertRaises(ProjectDataError):
            self.manager.load_editor(third.id)

    # ------------------------------------------------------------------
    # 守卫 / 错误 / 生命周期
    # ------------------------------------------------------------------
    def test_project_guard_rejects_disallowed_history(self) -> None:
        tone_only_guard = ContentGuard(allowed_effect_families=("tone",))
        restricted_store = self.root / "restricted_store"
        with ProjectManager(restricted_store, guard=tone_only_guard) as restricted:
            editor = self._make_editor()
            with self.assertRaises(ContentPolicyError):
                restricted.create_project("拒绝", editor)
            self.assertEqual(restricted.list_projects(), ())
            self.assertEqual(list((restricted_store / "projects").iterdir()), [])

            tone_editor = Editor(load_image(self.source))
            tone_editor.add_adjustment(ExposureAdjustment(0.2))
            info = restricted.create_project("仅允许 tone", tone_editor)
            self.assertEqual(
                [node.adjustment.type_name for node in restricted.load_editor(info.id).nodes],
                ["exposure"],
            )

            color_editor = Editor(load_image(self.source))
            color_editor.add_adjustment(ExposureAdjustment(0.2))
            color_editor.add_adjustment(SaturationAdjustment(0.2))
            with self.assertRaises(ContentPolicyError):
                restricted.save_editor(info.id, color_editor)
            self.assertEqual(restricted.get_project(info.id).history_length, 2)

        with ProjectManager(restricted_store, guard=ContentGuard()) as permissive:
            color_info = permissive.create_project("后续加入颜色", color_editor)
        with ProjectManager(restricted_store, guard=tone_only_guard) as restricted:
            with self.assertRaises(ContentPolicyError):
                restricted.load_editor(color_info.id)

    def test_missing_projects_and_argument_validation(self) -> None:
        for action in (
            lambda: self.manager.get_project("prj_0000000000000000"),
            lambda: self.manager.load_editor("prj_0000000000000000"),
            lambda: self.manager.save_editor("prj_0000000000000000", self._make_editor()),
            lambda: self.manager.delete_project("prj_0000000000000000"),
            lambda: self.manager.list_exports("prj_0000000000000000"),
            lambda: self.manager.export_project(
                "prj_0000000000000000", self._make_editor(), self.root / "x.jpg"
            ),
        ):
            with self.assertRaises(ProjectNotFoundError):
                action()
        with self.assertRaises(ProjectNotFoundError):
            self.manager.get_project("../evil")
        with self.assertRaises(ProjectNotFoundError):
            self.manager.get_project("")

        editor = self._make_editor()
        with self.assertRaises(ValueError):
            self.manager.create_project("   ", editor)
        with self.assertRaises(TypeError):
            self.manager.create_project("x", "not editor")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            self.manager.save_editor("x", "not editor")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            self.manager.export_project("x", "not editor", self.root / "x.jpg")  # type: ignore[arg-type]
        info = self.manager.create_project("参数", editor)
        with self.assertRaises(TypeError):
            self.manager.export_training_sample(
                info.id, "not dataset"  # type: ignore[arg-type]
            )
        with self.assertRaises(ProjectDataError):
            other = Editor(ImageData(pixels=gradient_pixels(16, 12)))
            other.add_adjustment(ExposureAdjustment(0.1))
            self.manager.save_editor(info.id, other)

    def test_delete_project_deletes_records_and_workspace(self) -> None:
        editor = self._make_editor()
        keep = self.manager.create_project("保留文件", editor)
        remove = self.manager.create_project("删除文件", editor)
        self.manager.export_project(remove.id, editor, self.root / "remove_out.jpg")

        connection = sqlite3.connect(self.manager.database_path)
        try:
            export_before = connection.execute(
                "SELECT COUNT(*) FROM exports WHERE project_id = ?", (remove.id,)
            ).fetchone()[0]
        finally:
            connection.close()
        self.assertEqual(export_before, 1)

        self.manager.delete_project(keep.id, delete_files=False)
        self.assertTrue(keep.path.exists())
        with self.assertRaises(ProjectNotFoundError):
            self.manager.get_project(keep.id)
        self.assertTrue((self.manager.projects_dir / keep.id).is_dir())

        self.manager.delete_project(remove.id)
        self.assertFalse(remove.path.exists())
        # 成片文件位于用户指定位置，不随工程记录删除
        self.assertTrue((self.root / "remove_out.jpg").is_file())
        self.assertEqual([project.id for project in self.manager.list_projects()], [])
        connection = sqlite3.connect(self.manager.database_path)
        try:
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM projects").fetchone()[0], 0)
            self.assertEqual(
                connection.execute("SELECT COUNT(*) FROM history_entries").fetchone()[0], 0
            )
            self.assertEqual(connection.execute("SELECT COUNT(*) FROM exports").fetchone()[0], 0)
        finally:
            connection.close()

    def test_manager_construction_and_closed_database(self) -> None:
        file_root = self.root / "not_a_directory"
        file_root.write_text("x", encoding="utf-8")
        with self.assertRaises(StorageError):
            ProjectManager(file_root)
        with self.assertRaises(TypeError):
            ProjectManager(self.root / "bad_guard", guard="guard")  # type: ignore[arg-type]

        manager = ProjectManager(self.root / "closed_store")
        manager.close()
        manager.close()  # 幂等
        with self.assertRaises(StorageError):
            manager.list_projects()

        too_new = self.root / "too_new"
        too_new.mkdir()
        connection = sqlite3.connect(too_new / "projects.db")
        connection.execute("PRAGMA user_version = 99")
        connection.commit()
        connection.close()
        with self.assertRaisesRegex(StorageError, "版本"):
            ProjectManager(too_new)


if __name__ == "__main__":
    unittest.main()
