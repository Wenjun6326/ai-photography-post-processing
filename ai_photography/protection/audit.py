"""只追加（append-only）的编辑审计日志。

审计日志记录编辑器的每一次状态变更尝试，包括被内容守卫拒绝的操作，字段涵盖：

* 操作动作（添加 / 修改参数 / 启停 / 设置蒙版 / 删除 / 移动 / 重置 / 撤销 / 重做）；
* 编辑类型、显示名、操作类别（adjustment / effect）与效果类别（tone / color /
  atmosphere / light）；
* 参数（JSON 结构）与作用区域（整图、蒙版摘要、历史控制或全部节点）；
* 是否被允许、生效的策略名与原因说明。

审计日志不是可撤销的历史状态：撤销只回退画面，不会删除某个操作曾经发生的
记录。日志本身不保存像素，也不包含原图内容。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any


def _normalize_json_mapping(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise TypeError(f"{name} 必须是映射对象。")
    try:
        normalized = json.loads(
            json.dumps(dict(value), ensure_ascii=False, allow_nan=False)
        )
    except (TypeError, ValueError) as exc:
        raise ValueError(f"{name} 必须可严格 JSON 序列化：{exc}") from exc
    if not isinstance(normalized, dict):
        raise ValueError(f"{name} 必须是 JSON 对象。")
    return normalized


@dataclass(frozen=True)
class AuditEntry:
    """审计日志中的一条不可变记录。

    Attributes:
        sequence: 当前编辑器内从 1 开始递增的序号（恢复工程时保留原序号）。
        timestamp: 记录时间（UTC）。
        action: 动作标识，例如 ``"add_adjustment"``、``"set_mask"``、``"undo"``。
        allowed: 该操作是否被内容守卫允许。
        policy: 生效的内容策略名。
        node_id: 相关节点 id；重置 / 撤销 / 重做等动作可为 None。
        operation_type: 调整 / 效果注册类型名，如 ``"exposure"``、``"mist"``。
        display_name: 面向用户的名称，如 "曝光"。
        category: ``"adjustment"`` 或 ``"effect"``。
        effect_family: ``"tone"`` / ``"color"`` / ``"atmosphere"`` / ``"light"``。
        params: 调整 / 效果参数（JSON 对象）；无具体操作时为 None。
        region: 作用区域摘要，例如 ``{"scope": "full_image", "mask": None}`` 或
            ``{"scope": "mask", "mask": {"name": ..., "width": ..., "height": ..., "coverage": ...}}``。
        detail: 人类可读的说明或拒绝原因。
    """

    sequence: int
    timestamp: datetime
    action: str
    allowed: bool
    policy: str
    node_id: str | None = None
    operation_type: str | None = None
    display_name: str | None = None
    category: str | None = None
    effect_family: str | None = None
    params: dict[str, Any] | None = None
    region: dict[str, Any] = field(default_factory=lambda: {"scope": "full_image", "mask": None})
    detail: str = ""

    def __post_init__(self) -> None:
        if isinstance(self.sequence, bool) or not isinstance(self.sequence, int) or self.sequence < 1:
            raise ValueError("AuditEntry.sequence 必须是 >= 1 的整数。")
        if not isinstance(self.timestamp, datetime):
            raise TypeError("AuditEntry.timestamp 必须是 datetime。")
        if not isinstance(self.action, str) or not self.action.strip():
            raise ValueError("AuditEntry.action 必须是非空字符串。")
        if not isinstance(self.allowed, bool):
            raise TypeError("AuditEntry.allowed 必须是 bool。")
        if not isinstance(self.policy, str) or not self.policy.strip():
            raise ValueError("AuditEntry.policy 必须是非空字符串。")
        for field_name in ("node_id", "operation_type", "display_name", "category", "effect_family"):
            value = getattr(self, field_name)
            if value is not None and not isinstance(value, str):
                raise TypeError(f"AuditEntry.{field_name} 必须是字符串或 None。")
        if self.params is not None:
            object.__setattr__(self, "params", _normalize_json_mapping(self.params, "AuditEntry.params"))
        object.__setattr__(self, "region", _normalize_json_mapping(self.region, "AuditEntry.region"))
        if not isinstance(self.detail, str):
            raise TypeError("AuditEntry.detail 必须是字符串。")

    def to_dict(self) -> dict[str, Any]:
        """序列化为 JSON 字典（参数 / 区域返回副本）。"""
        return {
            "sequence": self.sequence,
            "timestamp": self.timestamp.isoformat(),
            "action": self.action,
            "allowed": self.allowed,
            "policy": self.policy,
            "node_id": self.node_id,
            "operation_type": self.operation_type,
            "display_name": self.display_name,
            "category": self.category,
            "effect_family": self.effect_family,
            "params": None if self.params is None else json.loads(json.dumps(self.params, ensure_ascii=False)),
            "region": json.loads(json.dumps(self.region, ensure_ascii=False)),
            "detail": self.detail,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "AuditEntry":
        """从 :meth:`to_dict` 产生的字典恢复记录。

        Raises:
            TypeError: 不是映射或字段类型错误。
            ValueError: 缺少字段、时间格式或参数不合法。
        """
        if not isinstance(data, Mapping):
            raise TypeError("审计记录必须是映射对象。")
        required = ("sequence", "timestamp", "action", "allowed", "policy")
        for key in required:
            if key not in data:
                raise ValueError(f"审计记录缺少必需字段 {key!r}。")
        raw_timestamp = data["timestamp"]
        if not isinstance(raw_timestamp, str):
            raise ValueError("审计记录 timestamp 必须是 ISO 字符串。")
        try:
            timestamp = datetime.fromisoformat(raw_timestamp)
        except ValueError as exc:
            raise ValueError(f"审计记录 timestamp 不是合法 ISO 时间：{raw_timestamp!r}。") from exc
        region = data.get("region", {"scope": "full_image", "mask": None})
        if not isinstance(region, Mapping):
            raise ValueError("审计记录 region 必须是映射对象。")
        return cls(
            sequence=data["sequence"],
            timestamp=timestamp,
            action=data["action"],
            allowed=data["allowed"],
            policy=data["policy"],
            node_id=data.get("node_id"),
            operation_type=data.get("operation_type"),
            display_name=data.get("display_name"),
            category=data.get("category"),
            effect_family=data.get("effect_family"),
            params=data.get("params"),
            region=dict(region),
            detail=data.get("detail", ""),
        )


class AuditLog:
    """编辑器持有的不可变审计记录序列（通过 :meth:`record` 追加）。"""

    def __init__(self, entries: Sequence[AuditEntry] = ()) -> None:
        if isinstance(entries, (str, bytes)) or not isinstance(entries, Sequence):
            raise TypeError("AuditLog 条目必须是 AuditEntry 序列。")
        entry_tuple = tuple(entries)
        if any(not isinstance(entry, AuditEntry) for entry in entry_tuple):
            raise TypeError("AuditLog 只能包含 AuditEntry。")
        sequences = [entry.sequence for entry in entry_tuple]
        if any(later <= earlier for earlier, later in zip(sequences, sequences[1:])):
            raise ValueError("AuditLog 的 sequence 必须严格递增。")
        self._entries: list[AuditEntry] = list(entry_tuple)
        self._next_sequence = sequences[-1] + 1 if sequences else 1

    @property
    def entries(self) -> tuple[AuditEntry, ...]:
        """只读审计记录元组（按发生顺序）。"""
        return tuple(self._entries)

    def __len__(self) -> int:
        return len(self._entries)

    def record(
        self,
        *,
        action: str,
        allowed: bool,
        policy: str,
        region: Mapping[str, Any] | None = None,
        detail: str = "",
        node_id: str | None = None,
        operation_type: str | None = None,
        display_name: str | None = None,
        category: str | None = None,
        effect_family: str | None = None,
        params: Mapping[str, Any] | None = None,
    ) -> AuditEntry:
        """追加一条审计记录并返回它；序号与 UTC 时间自动生成。"""
        entry = AuditEntry(
            sequence=self._next_sequence,
            timestamp=datetime.now(timezone.utc),
            action=action,
            allowed=allowed,
            policy=policy,
            node_id=node_id,
            operation_type=operation_type,
            display_name=display_name,
            category=category,
            effect_family=effect_family,
            params=None if params is None else dict(params),
            region={"scope": "full_image", "mask": None} if region is None else dict(region),
            detail=detail,
        )
        self._entries.append(entry)
        self._next_sequence += 1
        return entry

    def to_dicts(self) -> list[dict[str, Any]]:
        """序列化为 JSON 字典列表。"""
        return [entry.to_dict() for entry in self._entries]

    @classmethod
    def from_dicts(cls, payloads: Sequence[Mapping[str, Any]]) -> "AuditLog":
        """从 JSON 字典列表恢复审计日志（保留原序号）。"""
        if isinstance(payloads, (str, bytes)) or not isinstance(payloads, Sequence):
            raise TypeError("审计记录列表必须是映射序列。")
        return cls(tuple(AuditEntry.from_dict(payload) for payload in payloads))
