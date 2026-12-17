"""操作历史：基于不可变节点快照的撤销 / 重做。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Iterable

from .pipeline import AdjustmentNode


@dataclass(frozen=True)
class HistoryEntry:
    """历史时间线上的一个状态。

    Attributes:
        action: 产生该状态的操作说明；初始状态为 "原始状态"。
        timestamp: 记录时间（UTC）。
        nodes: 该时刻完整的调整节点快照。
    """

    action: str
    timestamp: datetime
    nodes: tuple[AdjustmentNode, ...]

    def __post_init__(self) -> None:
        if not isinstance(self.action, str) or not self.action.strip():
            raise ValueError("历史操作说明必须是非空字符串。")
        if not isinstance(self.timestamp, datetime):
            raise TypeError("历史记录时间必须是 datetime。")
        if not isinstance(self.nodes, tuple):
            raise TypeError("历史节点快照必须是 tuple。")
        if any(not isinstance(node, AdjustmentNode) for node in self.nodes):
            raise TypeError("历史记录只能包含 AdjustmentNode。")


class History:
    """不可变状态快照的时间线。

    设计取舍：每次编辑保存完整的节点元组，而不是保存可变的命令对象再做反向
    计算。调整参数和节点都很小，快照方式更简单可靠，也能自然支持修改参数、
    切换启用状态和重排节点；撤销 / 重做只是移动时间线指针，不会修改原图。

    在撤销后记录新操作会丢弃当前的 "重做" 分支，这是标准的历史行为。
    """

    def __init__(
        self,
        initial_nodes: Iterable[AdjustmentNode] = (),
        *,
        initial_action: str = "原始状态",
    ) -> None:
        nodes = tuple(initial_nodes)
        if any(not isinstance(node, AdjustmentNode) for node in nodes):
            raise TypeError("历史记录只能包含 AdjustmentNode。")
        self._entries: list[HistoryEntry] = [
            HistoryEntry(
                action=initial_action,
                timestamp=datetime.now(timezone.utc),
                nodes=nodes,
            )
        ]
        self._index = 0

    @classmethod
    def from_entries(cls, entries: Sequence[HistoryEntry], index: int) -> "History":
        """从已有快照时间线恢复历史（供工程加载使用）。

        Args:
            entries: 至少包含一个 :class:`HistoryEntry` 的序列。
            index: 当前状态在时间线中的位置（0 起始）。

        Returns:
            恢复后的 :class:`History`；快照、时间戳与当前索引原样保留。

        Raises:
            TypeError: entries 不是序列或包含非 HistoryEntry 元素。
            ValueError: entries 为空或 index 越界。
        """
        if isinstance(entries, (str, bytes)) or not isinstance(entries, Sequence):
            raise TypeError("历史条目必须是 HistoryEntry 序列。")
        entry_tuple = tuple(entries)
        if not entry_tuple:
            raise ValueError("恢复历史时至少需要一个历史条目。")
        if any(not isinstance(entry, HistoryEntry) for entry in entry_tuple):
            raise TypeError("历史条目只能包含 HistoryEntry。")
        if isinstance(index, bool) or not isinstance(index, int):
            raise TypeError("历史索引必须是整数。")
        if not 0 <= index < len(entry_tuple):
            raise ValueError(f"历史索引 {index} 超出范围 0..{len(entry_tuple) - 1}。")
        history = cls.__new__(cls)
        history._entries = list(entry_tuple)
        history._index = index
        return history

    @property
    def entries(self) -> tuple[HistoryEntry, ...]:
        """完整时间线（只读元组），包括当前失效的重做分支。"""
        return tuple(self._entries)

    @property
    def index(self) -> int:
        """当前状态在时间线中的位置。"""
        return self._index

    @property
    def current(self) -> HistoryEntry:
        """当前状态。"""
        return self._entries[self._index]

    @property
    def can_undo(self) -> bool:
        """是否可以撤销。"""
        return self._index > 0

    @property
    def can_redo(self) -> bool:
        """是否可以重做。"""
        return self._index + 1 < len(self._entries)

    @property
    def undo_action(self) -> str | None:
        """下一次撤销会撤销的操作说明；不可撤销时为 None。"""
        return self.current.action if self.can_undo else None

    @property
    def redo_action(self) -> str | None:
        """下一次重做会重做的操作说明；不可重做时为 None。"""
        if not self.can_redo:
            return None
        return self._entries[self._index + 1].action

    def record(self, action: str, nodes: Iterable[AdjustmentNode]) -> HistoryEntry:
        """记录一次新操作并丢弃当前位置之后的重做分支。

        Args:
            action: 非空的操作说明。
            nodes: 操作完成后的完整节点快照。

        Returns:
            新写入的历史条目。

        Raises:
            ValueError: 操作说明为空。
            TypeError: 节点类型不正确。
        """
        if not isinstance(action, str) or not action.strip():
            raise ValueError("历史操作说明必须是非空字符串。")
        node_tuple = tuple(nodes)
        if any(not isinstance(node, AdjustmentNode) for node in node_tuple):
            raise TypeError("历史记录只能包含 AdjustmentNode。")
        del self._entries[self._index + 1 :]
        entry = HistoryEntry(
            action=action,
            timestamp=datetime.now(timezone.utc),
            nodes=node_tuple,
        )
        self._entries.append(entry)
        self._index = len(self._entries) - 1
        return entry

    def undo(self) -> tuple[AdjustmentNode, ...] | None:
        """回退一个状态并返回其节点快照；无可撤销内容时返回 None。"""
        if not self.can_undo:
            return None
        self._index -= 1
        return self.current.nodes

    def redo(self) -> tuple[AdjustmentNode, ...] | None:
        """前进一个状态并返回其节点快照；无可重做内容时返回 None。"""
        if not self.can_redo:
            return None
        self._index += 1
        return self.current.nodes
