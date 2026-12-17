"""SQLite 工程数据库：只保存结构化信息（元数据、历史快照、审计、导出记录）。

图片、蒙版等像素内容由 :class:`~ai_photography.storage.project_manager.ProjectManager`
存放到工程工作目录（``projects/<project_id>/``），数据库只保存相对路径与摘要。
"""

from __future__ import annotations

import sqlite3
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

from .base import ProjectDataError, ProjectNotFoundError, StorageError

SCHEMA_VERSION = 1

_SCHEMA_SQL = """
CREATE TABLE IF NOT EXISTS projects (
    id TEXT PRIMARY KEY,
    name TEXT NOT NULL,
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    app_version TEXT NOT NULL,
    source_relative_path TEXT NOT NULL,
    source_sha256 TEXT NOT NULL,
    source_pixel_sha256 TEXT NOT NULL,
    source_width INTEGER NOT NULL,
    source_height INTEGER NOT NULL,
    source_format TEXT NOT NULL,
    source_dtype TEXT,
    current_history_index INTEGER NOT NULL,
    audit_json TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS history_entries (
    project_id TEXT NOT NULL,
    position INTEGER NOT NULL,
    action TEXT NOT NULL,
    timestamp TEXT NOT NULL,
    nodes_json TEXT NOT NULL,
    PRIMARY KEY (project_id, position),
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE TABLE IF NOT EXISTS exports (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id TEXT NOT NULL,
    output_path TEXT NOT NULL,
    sha256 TEXT NOT NULL,
    width INTEGER NOT NULL,
    height INTEGER NOT NULL,
    quality INTEGER NOT NULL,
    exported_at TEXT NOT NULL,
    FOREIGN KEY (project_id) REFERENCES projects(id) ON DELETE CASCADE
);

CREATE INDEX IF NOT EXISTS idx_history_project ON history_entries(project_id, position);
CREATE INDEX IF NOT EXISTS idx_exports_project ON exports(project_id, id);
"""

_PROJECT_COLUMNS = (
    "id",
    "name",
    "created_at",
    "updated_at",
    "app_version",
    "source_relative_path",
    "source_sha256",
    "source_pixel_sha256",
    "source_width",
    "source_height",
    "source_format",
    "source_dtype",
    "current_history_index",
    "audit_json",
)

_PROJECT_SELECT = """
SELECT
    p.*,
    (SELECT COUNT(*) FROM history_entries h WHERE h.project_id = p.id) AS history_length,
    (SELECT COUNT(*) FROM exports e WHERE e.project_id = p.id) AS export_count
FROM projects p
"""

_HISTORY_COLUMNS = ("action", "timestamp", "nodes_json")


class ProjectDatabase:
    """本地 SQLite 工程数据库。

    该类只负责 SQL 与事务边界；路径解析、像素文件校验与内容守卫由
    ``ProjectManager`` 处理。数据库使用 ``PRAGMA user_version`` 标记结构版本。
    """

    def __init__(self, path: str | Path) -> None:
        self._path = Path(path)
        if self._path.exists() and self._path.is_dir():
            raise StorageError(f"工程数据库路径是目录而不是文件：{self._path}")
        self._connection: sqlite3.Connection | None = None
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True)
            self._connection = sqlite3.connect(str(self._path))
            self._connection.row_factory = sqlite3.Row
            self._connection.execute("PRAGMA foreign_keys = ON")
            self._initialize_schema()
        except StorageError:
            self._close_quietly()
            raise
        except (sqlite3.Error, OSError) as exc:
            self._close_quietly()
            raise StorageError(f"无法打开工程数据库：{self._path}（{exc}）") from exc

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    @property
    def path(self) -> Path:
        """数据库文件路径。"""
        return self._path

    def close(self) -> None:
        """关闭数据库连接（可重复调用）；关闭后不能再执行查询。"""
        connection = self._connection
        self._connection = None
        if connection is not None:
            connection.close()

    def __enter__(self) -> "ProjectDatabase":
        return self

    def __exit__(self, exc_type, exc, traceback) -> None:
        self.close()

    def _close_quietly(self) -> None:
        try:
            self.close()
        except sqlite3.Error:
            pass

    def _require_connection(self) -> sqlite3.Connection:
        if self._connection is None:
            raise StorageError("工程数据库连接已关闭。")
        return self._connection

    def _initialize_schema(self) -> None:
        connection = self._require_connection()
        version = int(connection.execute("PRAGMA user_version").fetchone()[0])
        if version > SCHEMA_VERSION:
            raise StorageError(
                f"工程数据库结构版本 {version} 高于当前支持的 {SCHEMA_VERSION}；"
                "请使用更新版本的 ai_photography。"
            )
        if version == 0:
            connection.executescript(_SCHEMA_SQL)
            connection.execute(f"PRAGMA user_version = {SCHEMA_VERSION}")
            connection.commit()
        elif version != SCHEMA_VERSION:
            raise StorageError(
                f"不支持的工程数据库结构版本 {version}；当前支持 {SCHEMA_VERSION}。"
            )

    # ------------------------------------------------------------------
    # 工程
    # ------------------------------------------------------------------
    def create_project(
        self,
        project: Mapping[str, Any],
        history_entries: Sequence[Mapping[str, Any]],
    ) -> None:
        """在同一事务中插入工程元数据与全部历史条目。

        Raises:
            ProjectDataError: 字段缺失 / 工程 id 冲突。
            StorageError: 数据库操作失败。
        """
        connection = self._require_connection()
        try:
            values = tuple(project[column] for column in _PROJECT_COLUMNS)
            placeholders = ", ".join("?" for _ in _PROJECT_COLUMNS)
            columns = ", ".join(_PROJECT_COLUMNS)
            with connection:
                connection.execute(
                    f"INSERT INTO projects ({columns}) VALUES ({placeholders})", values
                )
                self._insert_history(connection, project["id"], history_entries)
        except (KeyError, TypeError) as exc:
            raise ProjectDataError(f"工程记录字段不完整：{exc}") from exc
        except sqlite3.IntegrityError as exc:
            raise ProjectDataError(f"工程 id {project.get('id')!r} 已存在或字段冲突：{exc}") from exc
        except sqlite3.Error as exc:
            raise StorageError(f"写入工程数据库失败：{exc}") from exc

    def replace_project_state(
        self,
        project_id: str,
        *,
        updated_at: str,
        app_version: str,
        current_history_index: int,
        audit_json: str,
        history_entries: Sequence[Mapping[str, Any]],
    ) -> bool:
        """在同一事务中更新工程状态并替换全部历史条目。

        Returns:
            工程存在时返回 True；不存在返回 False。
        """
        connection = self._require_connection()
        try:
            with connection:
                cursor = connection.execute(
                    "UPDATE projects SET updated_at = ?, app_version = ?, "
                    "current_history_index = ?, audit_json = ? WHERE id = ?",
                    (updated_at, app_version, current_history_index, audit_json, project_id),
                )
                if cursor.rowcount == 0:
                    return False
                connection.execute(
                    "DELETE FROM history_entries WHERE project_id = ?", (project_id,)
                )
                self._insert_history(connection, project_id, history_entries)
            return True
        except (KeyError, TypeError) as exc:
            raise ProjectDataError(f"历史记录字段不完整：{exc}") from exc
        except sqlite3.Error as exc:
            raise StorageError(f"更新工程数据库失败：{exc}") from exc

    def get_project(self, project_id: str) -> dict[str, Any] | None:
        """读取单个工程（包含 history_length / export_count 计数）。"""
        connection = self._require_connection()
        try:
            row = connection.execute(
                _PROJECT_SELECT + " WHERE p.id = ?", (project_id,)
            ).fetchone()
        except sqlite3.Error as exc:
            raise StorageError(f"读取工程数据库失败：{exc}") from exc
        return None if row is None else dict(row)

    def list_projects(self) -> list[dict[str, Any]]:
        """列出全部工程（最近更新在前）。"""
        connection = self._require_connection()
        try:
            rows = connection.execute(
                _PROJECT_SELECT + " ORDER BY p.updated_at DESC, p.created_at DESC, p.id ASC"
            ).fetchall()
        except sqlite3.Error as exc:
            raise StorageError(f"读取工程列表失败：{exc}") from exc
        return [dict(row) for row in rows]

    def get_history(self, project_id: str) -> list[dict[str, Any]]:
        """按位置顺序读取工程的历史快照条目。"""
        connection = self._require_connection()
        try:
            rows = connection.execute(
                "SELECT position, action, timestamp, nodes_json FROM history_entries "
                "WHERE project_id = ? ORDER BY position ASC",
                (project_id,),
            ).fetchall()
        except sqlite3.Error as exc:
            raise StorageError(f"读取工程历史失败：{exc}") from exc
        return [dict(row) for row in rows]

    def delete_project(self, project_id: str) -> bool:
        """删除工程及其历史 / 导出记录（依赖外键级联）；不存在时返回 False。"""
        connection = self._require_connection()
        try:
            with connection:
                cursor = connection.execute("DELETE FROM projects WHERE id = ?", (project_id,))
            return cursor.rowcount > 0
        except sqlite3.Error as exc:
            raise StorageError(f"删除工程失败：{exc}") from exc

    # ------------------------------------------------------------------
    # 导出记录
    # ------------------------------------------------------------------
    def add_export(
        self,
        project_id: str,
        *,
        output_path: str,
        sha256: str,
        width: int,
        height: int,
        quality: int,
        exported_at: str,
    ) -> int:
        """插入一条导出记录并返回自增 id。"""
        connection = self._require_connection()
        try:
            with connection:
                cursor = connection.execute(
                    "INSERT INTO exports "
                    "(project_id, output_path, sha256, width, height, quality, exported_at) "
                    "VALUES (?, ?, ?, ?, ?, ?, ?)",
                    (project_id, output_path, sha256, width, height, quality, exported_at),
                )
            return int(cursor.lastrowid)
        except sqlite3.IntegrityError as exc:
            raise ProjectNotFoundError(f"工程 {project_id!r} 不存在：{exc}") from exc
        except sqlite3.Error as exc:
            raise StorageError(f"写入导出记录失败：{exc}") from exc

    def list_exports(self, project_id: str) -> list[dict[str, Any]]:
        """按导出顺序列出工程的导出记录。"""
        connection = self._require_connection()
        try:
            rows = connection.execute(
                "SELECT id, project_id, output_path, sha256, width, height, quality, exported_at "
                "FROM exports WHERE project_id = ? ORDER BY id ASC",
                (project_id,),
            ).fetchall()
        except sqlite3.Error as exc:
            raise StorageError(f"读取导出记录失败：{exc}") from exc
        return [dict(row) for row in rows]

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------
    @staticmethod
    def _insert_history(
        connection: sqlite3.Connection,
        project_id: str,
        history_entries: Sequence[Mapping[str, Any]],
    ) -> None:
        rows = []
        for position, entry in enumerate(history_entries):
            rows.append(
                (
                    project_id,
                    position,
                    entry["action"],
                    entry["timestamp"],
                    entry["nodes_json"],
                )
            )
        if rows:
            connection.executemany(
                "INSERT INTO history_entries (project_id, position, action, timestamp, nodes_json) "
                "VALUES (?, ?, ?, ?, ?)",
                rows,
            )
