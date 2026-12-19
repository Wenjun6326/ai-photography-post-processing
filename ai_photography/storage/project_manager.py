"""工程管理器：把编辑器状态、完整历史、蒙版与审计日志持久化到 SQLite + 工程目录。

目录布局::

    <root>/
        projects.db                    # SQLite：工程元数据、历史快照、审计、导出记录
        projects/<project_id>/
            original.<ext>             # 原始图片副本（只读来源；存在源文件时按原字节复制）
            masks/<digest>.png         # 本次工程用到的蒙版，16 位 PNG，按内容寻址去重

设计要点：

* **结构化信息在 SQLite**：项目名称、时间、原图摘要、历史节点、审计日志、导出记录；
* **像素 / 工程文件独立存储**：原图副本和蒙版 PNG 存在工程目录，数据库只存相对路径
  与 SHA-256；导出成片由用户指定路径，数据库记录其绝对路径与 SHA-256；
* **完整工程**：保存节点顺序、参数、启停、蒙版、全部撤销 / 重做历史以及只追加审计
  日志，加载后可继续撤销 / 重做与编辑；
* **完整性校验**：加载时校验原图文件 SHA-256、像素 SHA-256、尺寸、蒙版内容摘要与
  历史 / 审计结构；不匹配时抛 :class:`ProjectDataError`；
* **预留训练导出**：:meth:`ProjectManager.export_training_sample` 可以从工程加载编辑器
  并写入 :class:`~ai_photography.training.TrainingDataset`，训练本身不在本仓库实现。

当前不包含多用户权限、跨机同步、并发写入协调或授权区域数据库。
"""

from __future__ import annotations

import hashlib
import json
import re
import shutil
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import TYPE_CHECKING, Any
from uuid import uuid4

import numpy as np

from ..adjustments.base import AdjustmentError, adjustment_from_dict
from ..core.editor import Editor
from ..core.history import HistoryEntry
from ..core.image import ImageData, ImageIOError, load_image, save_image
from ..core.pipeline import AdjustmentNode
from ..masks.base import Mask, MaskError
from ..masks.mask_manager import MaskManager
from ..protection.audit import AuditEntry, AuditLog
from ..protection.content_guard import ContentGuard, ContentPolicyError
from ..training.dataset import TrainingDataset
from ..training.schema import Feedback, TrainingSample
from .base import ProjectDataError, ProjectNotFoundError, StorageError
from .database import ProjectDatabase

if TYPE_CHECKING:
    from ..analysis.image_analyzer import ImageAnalysis

_COPYABLE_SOURCE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"})
_PROJECT_ID_PATTERN = re.compile(r"^prj_[0-9a-f]{16}$")
_DIGEST_PATTERN = re.compile(r"^[0-9a-f]{64}$")


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _app_version() -> str:
    try:
        from .. import __version__
    except Exception:  # pragma: no cover - 仅在异常打包环境下触发
        return "unknown"
    return __version__


def _sha256_bytes(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _pixel_sha256(image: ImageData) -> str:
    """对 8 位量化后的原始像素（含 alpha）与尺寸做内容摘要，用于原图身份校验。

    使用 8 位量化（四舍五入 ``pixel * 255``）而不是 float32 原始字节：当原图没有
    可用源文件而保存为 8 位 PNG 时，内存中的浮点原图与重新加载的副本可能在量化
    误差上不同；量化摘要让两者保持一致。精确的文件完整性仍由 ``source_sha256``
    对原图文件字节做校验。
    """
    digest = hashlib.sha256()
    digest.update(f"{image.width}x{image.height}:rgb8:".encode("ascii"))
    quantized = np.rint(np.clip(image.pixels, 0.0, 1.0) * 255.0).astype(np.uint8)
    digest.update(quantized.tobytes())
    if image.alpha is not None:
        digest.update(b":alpha8:")
        quantized_alpha = np.rint(np.clip(image.alpha, 0.0, 1.0) * 255.0).astype(np.uint8)
        digest.update(quantized_alpha.tobytes())
    else:
        digest.update(b":noalpha")
    return digest.hexdigest()


def _mask_digest(mask: Mask) -> str:
    """蒙版内容摘要，基于与 16 位 PNG 存储一致的量化权重。

    蒙版以 16 位 PNG 保存（``round(weight * 65535)``）；加载后的 float32 权重虽
    与原始浮点蒙版有极小量化差异，但再次量化到 uint16 后完全一致，因此可用作
    工程内蒙版文件的内容寻址与损坏校验。
    """
    digest = hashlib.sha256()
    digest.update(f"{mask.width}x{mask.height}:u16:".encode("ascii"))
    quantized = np.rint(np.clip(mask.weights, 0.0, 1.0) * 65535.0).astype(np.uint16)
    digest.update(quantized.tobytes())
    return digest.hexdigest()


def _write_bytes_atomic(path: Path, payload: bytes) -> None:
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_bytes(payload)
        temporary.replace(path)
    finally:
        if temporary.exists():
            try:
                temporary.unlink()
            except OSError:
                pass


@dataclass(frozen=True)
class ProjectInfo:
    """工程摘要（从 SQLite 读取，不包含像素数据）。"""

    id: str
    name: str
    path: Path
    created_at: str
    updated_at: str
    app_version: str
    source_path: Path
    source_sha256: str
    source_width: int
    source_height: int
    source_format: str
    source_dtype: str | None
    history_index: int
    history_length: int
    export_count: int

    def to_dict(self) -> dict[str, Any]:
        """转换为 JSON 友好的字典（供工具调用 / 日志使用）。"""
        return {
            "id": self.id,
            "name": self.name,
            "path": str(self.path),
            "created_at": self.created_at,
            "updated_at": self.updated_at,
            "app_version": self.app_version,
            "source_path": str(self.source_path),
            "source_sha256": self.source_sha256,
            "source_width": self.source_width,
            "source_height": self.source_height,
            "source_format": self.source_format,
            "source_dtype": self.source_dtype,
            "history_index": self.history_index,
            "history_length": self.history_length,
            "export_count": self.export_count,
        }


@dataclass(frozen=True)
class ExportRecord:
    """一次成片导出记录（成片文件独立保存，数据库记录路径与摘要）。"""

    id: int
    project_id: str
    output_path: str
    sha256: str
    width: int
    height: int
    quality: int
    exported_at: str

    def to_dict(self) -> dict[str, Any]:
        """转换为 JSON 友好的字典（供工具调用 / 日志使用）。"""
        return {
            "id": self.id,
            "project_id": self.project_id,
            "output_path": self.output_path,
            "sha256": self.sha256,
            "width": self.width,
            "height": self.height,
            "quality": self.quality,
            "exported_at": self.exported_at,
        }


class ProjectManager:
    """SQLite 工程存储管理器。

    Args:
        root: 工程存储根目录；不存在时自动创建，结构为 ``projects.db`` +
            ``projects/<project_id>/``。
        guard: 可选的 :class:`ContentGuard`；用于创建 / 保存时校验历史节点、
            加载时重新校验工程内容。默认使用标准非生成式策略。

    一个管理器实例持有一个 SQLite 连接；使用完请调用 :meth:`close` 或使用
    ``with ProjectManager(...) as manager``。本类不是线程安全的。
    """

    def __init__(self, root: str | Path, *, guard: ContentGuard | None = None) -> None:
        if guard is not None and not isinstance(guard, ContentGuard):
            raise TypeError("guard 必须是 ContentGuard 或 None。")
        root_path = Path(root)
        try:
            if root_path.exists() and not root_path.is_dir():
                raise StorageError(f"工程存储根路径不是目录：{root_path}")
            root_path.mkdir(parents=True, exist_ok=True)
            self._root = root_path.resolve()
            self._projects_dir = self._root / "projects"
            self._projects_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise StorageError(f"无法创建工程存储目录：{root_path}（{exc}）") from exc
        self._guard = guard if guard is not None else ContentGuard()
        self._database = ProjectDatabase(self._root / "projects.db")

    # ------------------------------------------------------------------
    # 生命周期与属性
    # ------------------------------------------------------------------
    @property
    def root(self) -> Path:
        """工程存储根目录（绝对路径）。"""
        return self._root

    @property
    def projects_dir(self) -> Path:
        """工程工作目录父目录（``<root>/projects``）。"""
        return self._projects_dir

    @property
    def database_path(self) -> Path:
        """SQLite 数据库文件路径。"""
        return self._database.path

    @property
    def guard(self) -> ContentGuard:
        """当前生效的内容守卫。"""
        return self._guard

    def close(self) -> None:
        """关闭 SQLite 连接（可重复调用）。"""
        self._database.close()

    def __enter__(self) -> "ProjectManager":
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    # ------------------------------------------------------------------
    # 工程操作
    # ------------------------------------------------------------------
    def create_project(self, name: str, editor: Editor) -> ProjectInfo:
        """把编辑器当前状态、完整历史、蒙版、审计与原图保存为新工程。

        Args:
            name: 工程名称（去除首尾空白后不能为空）。
            editor: 待保存的 :class:`~ai_photography.core.editor.Editor`。
                原图会被复制 / 保存到工程目录；原图文件本身不会被修改。

        Returns:
            新建工程的 :class:`ProjectInfo`。

        Raises:
            TypeError: editor 类型不正确。
            ValueError: 工程名称为空。
            ContentPolicyError: 历史中包含被内容守卫拒绝的操作。
            ProjectDataError / StorageError: 写入或数据校验失败。
        """
        if not isinstance(name, str) or not name.strip():
            raise ValueError("工程名称必须是非空字符串。")
        if not isinstance(editor, Editor):
            raise TypeError("editor 必须是 Editor。")
        self._validate_editor_operations(editor)
        project_id = self._new_project_id()
        workspace = self._projects_dir / project_id
        try:
            workspace.mkdir(parents=False, exist_ok=False)
            source_relative, source_sha256, source_format, source_dtype = self._store_original(
                editor.original, workspace
            )
            history_payload, _used_digests = self._serialize_history(editor, workspace)
            now = _utc_now()
            project_row = {
                "id": project_id,
                "name": name.strip(),
                "created_at": now,
                "updated_at": now,
                "app_version": _app_version(),
                "source_relative_path": source_relative,
                "source_sha256": source_sha256,
                "source_pixel_sha256": _pixel_sha256(editor.original),
                "source_width": editor.original.width,
                "source_height": editor.original.height,
                "source_format": source_format,
                "source_dtype": source_dtype,
                "current_history_index": editor.history_index,
                "audit_json": self._serialize_audit(editor),
            }
            self._database.create_project(project_row, history_payload)
        except Exception:
            shutil.rmtree(workspace, ignore_errors=True)
            raise
        return self.get_project(project_id)

    def save_editor(self, project_id: str, editor: Editor) -> ProjectInfo:
        """保存编辑器当前状态与完整历史 / 审计 / 蒙版到已有工程。

        一个工程只能保存同一张原始照片的编辑；若编辑器原图像素与工程记录不一致，
        抛 :class:`ProjectDataError`。保存成功后，不再被任何历史状态引用的旧蒙版
        文件会被清理（尽力而为）。

        Raises:
            TypeError: editor 类型不正确。
            ProjectNotFoundError: 工程不存在。
            ProjectDataError: 原图不一致或数据无法序列化。
            ContentPolicyError: 历史中包含被当前策略拒绝的操作。
            StorageError: 数据库写入失败。
        """
        if not isinstance(editor, Editor):
            raise TypeError("editor 必须是 Editor。")
        row = self._require_project_row(project_id)
        workspace = self._workspace(row["id"])
        source_file = self._resolve_workspace_path(workspace, row["source_relative_path"])
        if not workspace.is_dir() or not source_file.is_file():
            raise ProjectDataError(f"工程目录或原始图片缺失：{workspace}")
        self._verify_editor_source(row, editor)
        self._validate_editor_operations(editor)
        history_payload, used_digests = self._serialize_history(editor, workspace)
        updated = self._database.replace_project_state(
            row["id"],
            updated_at=_utc_now(),
            app_version=_app_version(),
            current_history_index=editor.history_index,
            audit_json=self._serialize_audit(editor),
            history_entries=history_payload,
        )
        if not updated:
            raise ProjectNotFoundError(f"工程不存在：{project_id!r}。")
        self._cleanup_unused_masks(workspace, used_digests)
        return self.get_project(row["id"])

    def load_editor(self, project_id: str) -> Editor:
        """加载工程并恢复完整历史、当前撤销位置、蒙版、审计与内容策略。

        加载时会校验原图 SHA-256 / 像素摘要 / 尺寸、蒙版内容摘要与历史结构，并用
        当前守卫重新检查所有历史节点；校验失败不会返回半加载的编辑器。

        Raises:
            ProjectNotFoundError: 工程不存在。
            ProjectDataError: 文件缺失、摘要不匹配或数据损坏。
            ContentPolicyError: 历史节点被当前内容守卫拒绝。
            StorageError: 数据库读取失败。
        """
        row = self._require_project_row(project_id)
        workspace = self._workspace(row["id"])
        if not workspace.is_dir():
            raise ProjectDataError(f"工程目录不存在：{workspace}")
        source_absolute = self._resolve_workspace_path(workspace, row["source_relative_path"])
        if not source_absolute.is_file():
            raise ProjectDataError(f"工程原始图片缺失：{source_absolute}")
        try:
            if _sha256_file(source_absolute) != row["source_sha256"]:
                raise ProjectDataError("工程原始图片文件摘要与数据库记录不一致，可能已被修改。")
            image = load_image(source_absolute)
        except ImageIOError as exc:
            raise ProjectDataError(f"无法加载工程原始图片：{exc}") from exc
        except OSError as exc:
            raise ProjectDataError(f"无法读取工程原始图片：{exc}") from exc
        if (image.width, image.height) != (row["source_width"], row["source_height"]):
            raise ProjectDataError("工程原始图片尺寸与数据库记录不一致。")
        if _pixel_sha256(image) != row["source_pixel_sha256"]:
            raise ProjectDataError("工程原始图片像素内容与数据库记录不一致。")

        history_rows = self._database.get_history(row["id"])
        entries = self._deserialize_history(history_rows, workspace, image.width, image.height)
        audit_entries = self._deserialize_audit(row["audit_json"])
        try:
            return Editor.restore(
                image,
                history_entries=entries,
                history_index=int(row["current_history_index"]),
                guard=self._guard,
                audit_entries=audit_entries,
            )
        except ContentPolicyError:
            raise
        except (TypeError, ValueError) as exc:
            raise ProjectDataError(f"工程历史或审计数据不合法：{exc}") from exc

    def get_project(self, project_id: str) -> ProjectInfo:
        """读取工程摘要；不存在时抛 :class:`ProjectNotFoundError`。"""
        row = self._require_project_row(project_id)
        return self._project_info(row)

    def list_projects(self) -> tuple[ProjectInfo, ...]:
        """列出全部工程（最近更新在前）。"""
        return tuple(self._project_info(row) for row in self._database.list_projects())

    def delete_project(self, project_id: str, *, delete_files: bool = True) -> None:
        """删除工程记录；默认同时删除工程工作目录（原图副本与蒙版文件）。

        这是破坏性操作：删除后无法恢复工程记录。成片导出文件与训练数据集不受影响
        （导出记录会随工程级联删除，但成片文件保留在用户指定的位置）。

        Raises:
            ProjectNotFoundError: 工程不存在。
            StorageError: 文件删除失败。
        """
        row = self._require_project_row(project_id)
        workspace = self._workspace(row["id"])
        if not self._database.delete_project(row["id"]):
            raise ProjectNotFoundError(f"工程不存在：{project_id!r}。")
        if delete_files and workspace.exists():
            try:
                shutil.rmtree(workspace)
            except OSError as exc:
                raise StorageError(f"删除工程文件失败：{workspace}（{exc}）") from exc

    def export_project(
        self,
        project_id: str,
        editor: Editor,
        output_path: str | Path,
        *,
        quality: int = 95,
        save_state: bool = True,
    ) -> ExportRecord:
        """导出成片并在数据库中记录导出结果。

        默认先把当前编辑器状态保存进工程（``save_state=True``），再调用
        ``editor.export`` 写出成片，记录成片绝对路径、SHA-256、尺寸、质量与时间。
        若导出失败（例如目标路径就是原图），不会新增导出记录；工程状态可能已因
        ``save_state=True`` 而更新。

        Args:
            project_id: 工程 id。
            editor: 与工程同一原图的编辑器。
            output_path: 成片输出路径（不能是工程原图 / 原始源文件）。
            quality: JPEG / WebP 质量 1-100。
            save_state: 导出前是否保存当前工程状态，默认 True。

        Returns:
            写入的 :class:`ExportRecord`。

        Raises:
            TypeError: editor 类型不正确。
            ProjectNotFoundError: 工程不存在。
            ProjectDataError: 编辑器原图与工程不一致。
            ContentPolicyError / SourceOverwriteError / ImageSaveError / StorageError 等。
        """
        if not isinstance(editor, Editor):
            raise TypeError("editor 必须是 Editor。")
        row = self._require_project_row(project_id)
        self._verify_editor_source(row, editor)
        if save_state:
            self.save_editor(project_id, editor)
        written = editor.export(output_path, quality=quality)
        output_absolute = Path(written).resolve()
        try:
            file_sha256 = _sha256_file(output_absolute)
        except OSError as exc:
            raise StorageError(f"无法读取刚导出的成片以记录摘要：{output_absolute}（{exc}）") from exc
        exported_at = _utc_now()
        export_id = self._database.add_export(
            row["id"],
            output_path=str(output_absolute),
            sha256=file_sha256,
            width=editor.original.width,
            height=editor.original.height,
            quality=quality,
            exported_at=exported_at,
        )
        return ExportRecord(
            id=export_id,
            project_id=row["id"],
            output_path=str(output_absolute),
            sha256=file_sha256,
            width=editor.original.width,
            height=editor.original.height,
            quality=quality,
            exported_at=exported_at,
        )

    def list_exports(self, project_id: str) -> tuple[ExportRecord, ...]:
        """列出工程的导出记录（按导出顺序）。"""
        row = self._require_project_row(project_id)
        return tuple(
            ExportRecord(
                id=int(item["id"]),
                project_id=item["project_id"],
                output_path=item["output_path"],
                sha256=item["sha256"],
                width=int(item["width"]),
                height=int(item["height"]),
                quality=int(item["quality"]),
                exported_at=item["exported_at"],
            )
            for item in self._database.list_exports(row["id"])
        )

    def export_training_sample(
        self,
        project_id: str,
        dataset: TrainingDataset,
        *,
        feedback: Feedback | None = None,
        analysis: "ImageAnalysis | Mapping[str, Any] | None" = None,
        split: str = "unspecified",
        sample_id: str | None = None,
        substyle_id: str | None = None,
        style_profile: Mapping[str, Any] | Any = None,
        include_style_profile: bool = False,
        comparison_group_id: str | None = None,
        candidate_rank: int | None = None,
        mask_metadata: Mapping[str, tuple[str | None, str | None]] | None = None,
    ) -> TrainingSample:
        """将工程当前状态导出为一条训练数据样本（支持 Schema 1.1 字段，只记录数据，不训练模型）。"""
        if not isinstance(dataset, TrainingDataset):
            raise TypeError("dataset 必须是 TrainingDataset。")
        editor = self.load_editor(project_id)
        return dataset.add_sample(
            editor,
            feedback=feedback,
            analysis=analysis,
            split=split,
            sample_id=sample_id,
            substyle_id=substyle_id,
            style_profile=style_profile,
            include_style_profile=include_style_profile,
            comparison_group_id=comparison_group_id,
            candidate_rank=candidate_rank,
            mask_metadata=mask_metadata,
        )

    def export_comparison_group(
        self,
        project_ids: Sequence[str],
        dataset: TrainingDataset,
        *,
        ranks: Sequence[int] | None = None,
        feedbacks: Sequence[Feedback | None] | None = None,
        substyle_ids: Sequence[str | None] | None = None,
        substyle_id: str | None = None,
        split: str = "unspecified",
        comparison_group_id: str | None = None,
        include_style_profile: bool = True,
    ) -> tuple[TrainingSample, ...]:
        """将同一原图的多个工程导出为一个成对 / 排序对比组训练样本。"""
        if not isinstance(dataset, TrainingDataset):
            raise TypeError("dataset 必须是 TrainingDataset。")
        editors = [self.load_editor(project_id) for project_id in project_ids]
        return dataset.add_comparison_group(
            editors,
            ranks=ranks,
            feedbacks=feedbacks,
            substyle_ids=substyle_ids,
            substyle_id=substyle_id,
            split=split,
            comparison_group_id=comparison_group_id,
            include_style_profile=include_style_profile,
        )

    # ------------------------------------------------------------------
    # 内部辅助：行 / 路径
    # ------------------------------------------------------------------
    def _require_project_row(self, project_id: str) -> dict[str, Any]:
        if not isinstance(project_id, str) or not project_id:
            raise ProjectNotFoundError(f"工程不存在：{project_id!r}。")
        row = self._database.get_project(project_id)
        if row is None:
            raise ProjectNotFoundError(f"工程不存在：{project_id!r}。")
        return row

    def _workspace(self, project_id: str) -> Path:
        if not _PROJECT_ID_PATTERN.fullmatch(project_id):
            raise ProjectDataError(f"工程 id 不合法：{project_id!r}。")
        workspace = (self._projects_dir / project_id).resolve()
        if workspace.parent != self._projects_dir.resolve():
            raise ProjectDataError(f"工程目录越界：{project_id!r}。")
        return workspace

    def _resolve_workspace_path(self, workspace: Path, relative: str) -> Path:
        if not isinstance(relative, str) or not relative or "\\" in relative:
            raise ProjectDataError(f"工程内相对路径不合法：{relative!r}。")
        posix = PurePosixPath(relative)
        if posix.is_absolute() or ".." in posix.parts:
            raise ProjectDataError(f"工程内相对路径越界：{relative!r}。")
        root = workspace.resolve()
        candidate = (root / Path(*posix.parts)).resolve()
        if candidate != root and root not in candidate.parents:
            raise ProjectDataError(f"工程内相对路径越界：{relative!r}。")
        return candidate

    def _new_project_id(self) -> str:
        for _ in range(128):
            candidate = f"prj_{uuid4().hex[:16]}"
            if (
                not (self._projects_dir / candidate).exists()
                and self._database.get_project(candidate) is None
            ):
                return candidate
        raise StorageError("无法生成唯一工程 id。")

    def _project_info(self, row: Mapping[str, Any]) -> ProjectInfo:
        workspace = self._workspace(row["id"])
        source_path = self._resolve_workspace_path(workspace, row["source_relative_path"])
        return ProjectInfo(
            id=row["id"],
            name=row["name"],
            path=workspace,
            created_at=row["created_at"],
            updated_at=row["updated_at"],
            app_version=row["app_version"],
            source_path=source_path,
            source_sha256=row["source_sha256"],
            source_width=int(row["source_width"]),
            source_height=int(row["source_height"]),
            source_format=row["source_format"],
            source_dtype=row["source_dtype"],
            history_index=int(row["current_history_index"]),
            history_length=int(row["history_length"]),
            export_count=int(row["export_count"]),
        )

    def _verify_editor_source(self, row: Mapping[str, Any], editor: Editor) -> None:
        if not isinstance(editor, Editor):
            raise TypeError("editor 必须是 Editor。")
        if (
            editor.original.width != int(row["source_width"])
            or editor.original.height != int(row["source_height"])
            or _pixel_sha256(editor.original) != row["source_pixel_sha256"]
        ):
            raise ProjectDataError(
                "编辑器原始图像与工程记录不一致；一个工程只能保存同一张原始照片的编辑。"
            )

    # ------------------------------------------------------------------
    # 内部辅助：内容守卫 / 原图 / 序列化
    # ------------------------------------------------------------------
    def _validate_editor_operations(self, editor: Editor) -> None:
        for entry in editor.history_entries:
            for node in entry.nodes:
                decision = self._guard.evaluate(node.adjustment)
                if not decision.allowed:
                    raise ContentPolicyError(
                        f"工程历史包含被当前内容策略拒绝的操作：{decision.reason}",
                        decision=decision,
                    )

    def _serialize_audit(self, editor: Editor) -> str:
        try:
            payload = [entry.to_dict() for entry in editor.audit_entries]
            return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)
        except (TypeError, ValueError) as exc:
            raise ProjectDataError(f"审计日志无法序列化：{exc}") from exc

    def _deserialize_audit(self, payload: str) -> tuple[AuditEntry, ...]:
        try:
            raw = json.loads(payload)
            if not isinstance(raw, list):
                raise TypeError("审计日志必须是 JSON 数组。")
            return AuditLog.from_dicts(raw).entries
        except (TypeError, ValueError) as exc:
            raise ProjectDataError(f"工程审计日志损坏：{exc}") from exc

    def _store_original(
        self, original: ImageData, workspace: Path
    ) -> tuple[str, str, str, str | None]:
        """把原图复制 / 保存进工程目录，返回（相对路径, SHA-256, 格式, 位深）。"""
        source_path = Path(original.source_path) if original.source_path else None
        if source_path is not None and source_path.is_file():
            suffix = source_path.suffix.lower()
            if suffix in _COPYABLE_SOURCE_SUFFIXES:
                relative = f"original{suffix}"
                target = workspace / relative
                try:
                    payload = source_path.read_bytes()
                    _write_bytes_atomic(target, payload)
                    copied = load_image(target)
                    if _pixel_sha256(copied) == _pixel_sha256(original):
                        return (
                            relative,
                            _sha256_bytes(payload),
                            suffix.lstrip("."),
                            copied.source_dtype or original.source_dtype,
                        )
                except (OSError, ImageIOError):
                    pass
                try:
                    target.unlink()
                except OSError:
                    pass
        relative = "original.png"
        target = workspace / relative
        save_image(original, target)
        return relative, _sha256_file(target), "png", original.source_dtype or "uint8"

    def _serialize_history(
        self, editor: Editor, workspace: Path
    ) -> tuple[list[dict[str, Any]], set[str]]:
        masks_dir = workspace / "masks"
        used_digests: set[str] = set()
        payload: list[dict[str, Any]] = []
        for entry in editor.history_entries:
            nodes = self._serialize_nodes(entry.nodes, masks_dir, used_digests)
            try:
                nodes_json = json.dumps(
                    nodes, ensure_ascii=False, separators=(",", ":"), allow_nan=False
                )
            except (TypeError, ValueError) as exc:
                raise ProjectDataError(
                    f"历史动作 {entry.action!r} 的节点参数无法序列化：{exc}"
                ) from exc
            payload.append(
                {
                    "action": entry.action,
                    "timestamp": entry.timestamp.isoformat(),
                    "nodes_json": nodes_json,
                }
            )
        return payload, used_digests

    def _serialize_nodes(
        self,
        nodes: Sequence[AdjustmentNode],
        masks_dir: Path,
        used_digests: set[str],
    ) -> list[dict[str, Any]]:
        serialized: list[dict[str, Any]] = []
        for node in nodes:
            try:
                adjustment_payload = node.adjustment.to_dict()
            except Exception as exc:
                raise ProjectDataError(f"节点 {node.id} 的调整无法序列化：{exc}") from exc
            mask_payload: dict[str, str] | None = None
            if node.mask is not None:
                digest = _mask_digest(node.mask)
                mask_path = masks_dir / f"{digest}.png"
                if not mask_path.exists():
                    try:
                        masks_dir.mkdir(parents=True, exist_ok=True)
                        MaskManager.save(node.mask, mask_path)
                    except (MaskError, OSError) as exc:
                        raise ProjectDataError(
                            f"蒙版文件写入失败：{mask_path}（{exc}）"
                        ) from exc
                mask_payload = {"digest": digest, "name": node.mask.name}
                used_digests.add(digest)
            serialized.append(
                {
                    "id": node.id,
                    "enabled": node.enabled,
                    "adjustment": adjustment_payload,
                    "mask": mask_payload,
                    "group": node.group,
                }
            )
        return serialized

    def _deserialize_history(
        self,
        rows: Sequence[Mapping[str, Any]],
        workspace: Path,
        width: int,
        height: int,
    ) -> list[HistoryEntry]:
        if not rows:
            raise ProjectDataError("工程缺少历史记录。")
        entries: list[HistoryEntry] = []
        for expected_position, row in enumerate(rows):
            if int(row["position"]) != expected_position:
                raise ProjectDataError("工程历史位置不连续或顺序损坏。")
            action = row["action"]
            timestamp_text = row["timestamp"]
            if not isinstance(action, str) or not action.strip():
                raise ProjectDataError("工程历史动作说明不合法。")
            try:
                timestamp = datetime.fromisoformat(timestamp_text)
            except (TypeError, ValueError) as exc:
                raise ProjectDataError(f"工程历史时间不合法：{timestamp_text!r}。") from exc
            try:
                raw_nodes = json.loads(row["nodes_json"])
            except (TypeError, ValueError) as exc:
                raise ProjectDataError(f"工程历史节点 JSON 损坏：{exc}") from exc
            nodes = self._deserialize_nodes(raw_nodes, workspace / "masks", width, height)
            try:
                entries.append(HistoryEntry(action=action, timestamp=timestamp, nodes=nodes))
            except (TypeError, ValueError) as exc:
                raise ProjectDataError(f"工程历史条目损坏：{exc}") from exc
        return entries

    def _deserialize_nodes(
        self,
        raw_nodes: Any,
        masks_dir: Path,
        width: int,
        height: int,
    ) -> tuple[AdjustmentNode, ...]:
        if not isinstance(raw_nodes, list):
            raise ProjectDataError("工程历史节点必须是数组。")
        nodes: list[AdjustmentNode] = []
        seen_ids: set[str] = set()
        for raw_node in raw_nodes:
            if not isinstance(raw_node, Mapping):
                raise ProjectDataError("工程历史节点必须是对象。")
            node_id = raw_node.get("id")
            if not isinstance(node_id, str) or not node_id or node_id in seen_ids:
                raise ProjectDataError(f"工程节点 id 缺失或重复：{node_id!r}。")
            seen_ids.add(node_id)
            enabled = raw_node.get("enabled", True)
            if not isinstance(enabled, bool):
                raise ProjectDataError(f"节点 {node_id} 的 enabled 必须是 bool。")
            raw_adjustment = raw_node.get("adjustment")
            if not isinstance(raw_adjustment, Mapping):
                raise ProjectDataError(f"节点 {node_id} 缺少有效的 adjustment 对象。")
            try:
                adjustment = adjustment_from_dict(dict(raw_adjustment))
            except (AdjustmentError, TypeError, ValueError) as exc:
                raise ProjectDataError(f"节点 {node_id} 的调整无法恢复：{exc}") from exc
            mask: Mask | None = None
            raw_mask = raw_node.get("mask")
            if raw_mask is not None:
                if not isinstance(raw_mask, Mapping):
                    raise ProjectDataError(f"节点 {node_id} 的 mask 描述不合法。")
                digest = raw_mask.get("digest")
                mask_name = raw_mask.get("name", "")
                if not isinstance(digest, str) or not _DIGEST_PATTERN.fullmatch(digest):
                    raise ProjectDataError(f"节点 {node_id} 的蒙版摘要不合法。")
                if not isinstance(mask_name, str):
                    raise ProjectDataError(f"节点 {node_id} 的蒙版名称不合法。")
                mask_path = masks_dir / f"{digest}.png"
                if not mask_path.is_file():
                    raise ProjectDataError(f"节点 {node_id} 引用的蒙版文件缺失：{mask_path.name}")
                try:
                    loaded_mask = MaskManager.load(mask_path)
                    if loaded_mask.width != width or loaded_mask.height != height:
                        raise ProjectDataError(
                            f"节点 {node_id} 的蒙版尺寸与工程原图不一致。"
                        )
                    if _mask_digest(loaded_mask) != digest:
                        raise ProjectDataError(
                            f"节点 {node_id} 的蒙版内容摘要不匹配，文件可能已损坏。"
                        )
                    mask = Mask(weights=loaded_mask.weights, name=mask_name)
                except MaskError as exc:
                    raise ProjectDataError(f"节点 {node_id} 的蒙版无法加载：{exc}") from exc
            raw_group = raw_node.get("group")
            if raw_group is not None and (not isinstance(raw_group, str) or not raw_group.strip()):
                raise ProjectDataError(f"节点 {node_id} 的 group 必须是非空字符串或 None。")
            try:
                nodes.append(
                    AdjustmentNode(
                        id=node_id,
                        adjustment=adjustment,
                        enabled=enabled,
                        mask=mask,
                        group=raw_group,
                    )
                )
            except (TypeError, ValueError, MaskError) as exc:
                raise ProjectDataError(f"节点 {node_id} 无法恢复：{exc}") from exc
        return tuple(nodes)

    def _cleanup_unused_masks(self, workspace: Path, used_digests: set[str]) -> None:
        masks_dir = workspace / "masks"
        if not masks_dir.is_dir():
            return
        try:
            for mask_file in masks_dir.glob("*.png"):
                if mask_file.stem not in used_digests:
                    mask_file.unlink()
        except OSError:
            # 清理旧蒙版是尽力而为；失败不影响已保存的工程状态。
            pass


__all__ = [
    "ExportRecord",
    "ProjectInfo",
    "ProjectManager",
]
