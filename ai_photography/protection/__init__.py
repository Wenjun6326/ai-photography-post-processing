"""内容保护层：非生成式编辑权限守卫与只追加审计日志。

当前实现 :class:`ContentGuard` 与 :class:`AuditLog`；尚未实现像素级结构变化检测、
授权区域数据库或审计数据库（它们属于后续阶段，当前没有占位实现）。
"""

from .audit import AuditEntry, AuditLog
from .content_guard import (
    DEFAULT_ALLOWED_CATEGORIES,
    DEFAULT_ALLOWED_EFFECT_FAMILIES,
    ContentGuard,
    ContentPolicyError,
    GuardDecision,
)

__all__ = [
    "AuditEntry",
    "AuditLog",
    "ContentGuard",
    "ContentPolicyError",
    "DEFAULT_ALLOWED_CATEGORIES",
    "DEFAULT_ALLOWED_EFFECT_FAMILIES",
    "GuardDecision",
]
