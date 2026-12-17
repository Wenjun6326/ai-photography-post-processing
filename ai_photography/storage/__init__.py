"""工程持久化：SQLite 工程数据库 + 工程目录（原图副本、蒙版文件、导出记录）。

当前提供 :class:`ProjectManager`；不包含多用户权限、云同步或并发写入协调。
"""

from .base import ProjectDataError, ProjectNotFoundError, StorageError
from .project_manager import ExportRecord, ProjectInfo, ProjectManager

__all__ = [
    "ExportRecord",
    "ProjectDataError",
    "ProjectInfo",
    "ProjectManager",
    "ProjectNotFoundError",
    "StorageError",
]
