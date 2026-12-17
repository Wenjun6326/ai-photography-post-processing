"""工程存储层异常。"""

from __future__ import annotations


class StorageError(Exception):
    """工程存储 / 数据库相关错误的基类。"""


class ProjectNotFoundError(StorageError, LookupError):
    """工程 id 不存在（或已删除）。"""


class ProjectDataError(StorageError):
    """工程数据、原始图片、历史 / 蒙版或数据库内容不合法 / 校验失败。"""
