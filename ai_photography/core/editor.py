"""非破坏性照片编辑器：第一阶段的稳定 Python API。"""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any
from uuid import uuid4

from ..adjustments.base import Adjustment
from .history import History, HistoryEntry
from .image import ImageData, save_image
from .pipeline import AdjustmentNode, Pipeline


class EditorError(Exception):
    """编辑器操作错误。"""


class NodeNotFoundError(EditorError, LookupError):
    """按 id 找不到调整节点。"""


class Editor:
    """管理一张照片的非破坏性编辑会话。

    原始 :class:`ImageData` 由编辑器只读持有；所有编辑都表现为调整节点和参数
    的变化，保存在不可变的历史快照中。``render()`` / ``export()`` 每次都从原图
    重新计算，因此：

    * 撤销、重做、关闭单个效果和修改参数都是可逆的；
    * ``reset()`` 可恢复原始外观（本身也可撤销）；
    * 原始图片文件永远不会被写入，导出路径不能与原图相同。

    示例::

        editor = Editor(load_image("input.jpg"))
        editor.add_adjustment(ExposureAdjustment(exposure_ev=0.35))
        editor.add_adjustment(ContrastAdjustment(amount=0.12))
        editor.add_adjustment(SaturationAdjustment(amount=0.18))
        editor.export("output.jpg", quality=95)
    """

    def __init__(self, image: ImageData) -> None:
        if not isinstance(image, ImageData):
            raise TypeError("Editor 需要一个 ImageData 实例。")
        self._original = image
        self._history = History()

    # ------------------------------------------------------------------
    # 只读状态
    # ------------------------------------------------------------------
    @property
    def original(self) -> ImageData:
        """原始只读图像。"""
        return self._original

    @property
    def nodes(self) -> tuple[AdjustmentNode, ...]:
        """当前调整节点（只读元组，顺序即渲染顺序）。"""
        return self._history.current.nodes

    @property
    def history_entries(self) -> tuple[HistoryEntry, ...]:
        """历史时间线（只读元组）。"""
        return self._history.entries

    @property
    def history_index(self) -> int:
        """当前状态在历史时间线中的索引。"""
        return self._history.index

    @property
    def can_undo(self) -> bool:
        """是否可以撤销。"""
        return self._history.can_undo

    @property
    def can_redo(self) -> bool:
        """是否可以重做。"""
        return self._history.can_redo

    @property
    def undo_action(self) -> str | None:
        """下一次撤销将撤销的操作说明。"""
        return self._history.undo_action

    @property
    def redo_action(self) -> str | None:
        """下一次重做将重做的操作说明。"""
        return self._history.redo_action

    # ------------------------------------------------------------------
    # 编辑操作（全部记录历史）
    # ------------------------------------------------------------------
    def add_adjustment(self, adjustment: Adjustment) -> str:
        """向流水线末尾添加一个调整节点。

        Args:
            adjustment: 已实现并校验参数的调整对象。

        Returns:
            新节点的 id，后续可用它修改参数、启停或删除节点。

        Raises:
            TypeError: 不是 Adjustment 实例。
            ValueError: 调整参数无效。
        """
        if not isinstance(adjustment, Adjustment):
            raise TypeError("adjustment 必须是 Adjustment 实例。")
        adjustment.validate()
        node_id = self._new_node_id()
        node = AdjustmentNode(id=node_id, adjustment=adjustment, enabled=True)
        self._history.record(
            f"添加 {adjustment.display_name or adjustment.type_name} [{node_id}]",
            (*self.nodes, node),
        )
        return node_id

    def set_adjustment(self, node_id: str, adjustment: Adjustment) -> None:
        """替换某个节点为同类型、新参数的调整。

        这用于 "把曝光从 +0.3 改成 +0.5" 这类参数修改。若需更换调整类型，请删除
        旧节点后重新添加。传入完全相同的参数不会产生新的历史记录。

        Raises:
            NodeNotFoundError: 节点不存在。
            TypeError: 不是 Adjustment 实例。
            EditorError: 新调整与旧节点类型不同。
            ValueError: 调整参数无效。
        """
        if not isinstance(adjustment, Adjustment):
            raise TypeError("adjustment 必须是 Adjustment 实例。")
        adjustment.validate()
        index, node = self._find_node(node_id)
        if type(adjustment) is not type(node.adjustment):
            raise EditorError(
                "set_adjustment 只能修改同一类调整的参数；"
                "如需更换调整类型，请删除节点后重新添加。"
            )
        if adjustment == node.adjustment:
            return
        updated = AdjustmentNode(id=node.id, adjustment=adjustment, enabled=node.enabled)
        nodes = list(self.nodes)
        nodes[index] = updated
        self._history.record(
            f"修改 {adjustment.display_name or adjustment.type_name} 参数 [{node_id}]",
            nodes,
        )

    def set_enabled(self, node_id: str, enabled: bool) -> None:
        """启用或停用节点；停用后参数保留但不参与渲染。"""
        if not isinstance(enabled, bool):
            raise TypeError("enabled 必须是 bool。")
        index, node = self._find_node(node_id)
        if node.enabled == enabled:
            return
        nodes = list(self.nodes)
        nodes[index] = AdjustmentNode(id=node.id, adjustment=node.adjustment, enabled=enabled)
        display = node.adjustment.display_name or node.adjustment.type_name
        self._history.record(f"{'启用' if enabled else '停用'} {display} [{node_id}]", nodes)

    def remove_adjustment(self, node_id: str) -> AdjustmentNode:
        """删除节点并返回被删除的节点。"""
        index, node = self._find_node(node_id)
        nodes = list(self.nodes)
        del nodes[index]
        display = node.adjustment.display_name or node.adjustment.type_name
        self._history.record(f"删除 {display} [{node_id}]", nodes)
        return node

    def move_adjustment(self, node_id: str, new_index: int) -> None:
        """把节点移动到新的 0 起始位置，以改变调整的应用顺序。"""
        if isinstance(new_index, bool) or not isinstance(new_index, int):
            raise TypeError("new_index 必须是整数。")
        count = len(self.nodes)
        if not 0 <= new_index < count:
            raise EditorError(f"new_index 必须在 0 到 {count - 1} 之间，实际为 {new_index}。")
        index, node = self._find_node(node_id)
        if index == new_index:
            return
        nodes = list(self.nodes)
        del nodes[index]
        nodes.insert(new_index, node)
        display = node.adjustment.display_name or node.adjustment.type_name
        self._history.record(f"移动 {display} [{node_id}] 到第 {new_index + 1} 位", nodes)

    def reset(self) -> None:
        """移除全部调整，恢复原始图片外观；该操作本身可撤销。"""
        if not self.nodes:
            return
        self._history.record("恢复原始图片", ())

    def undo(self) -> bool:
        """撤销上一步编辑；成功返回 True，无可撤销操作返回 False。"""
        return self._history.undo() is not None

    def redo(self) -> bool:
        """重做下一步编辑；成功返回 True，无可重做操作返回 False。"""
        return self._history.redo() is not None

    # ------------------------------------------------------------------
    # 渲染与导出
    # ------------------------------------------------------------------
    def render(self) -> ImageData:
        """从原图重新渲染当前节点，返回新的只读图像。"""
        return Pipeline(self.nodes).render(self._original)

    def export(self, path: str | os.PathLike[str], *, quality: int = 95) -> Path:
        """渲染当前效果并导出为新文件。

        导出路径不能与原图相同；允许覆盖此前生成的导出文件。

        Args:
            path: 目标文件路径，后缀决定格式。
            quality: JPEG / WebP 质量（1-100）。

        Returns:
            实际写入的目标路径。

        Raises:
            SourceOverwriteError: 目标路径与原图相同。
            UnsupportedImageFormatError: 导出格式不受支持。
            ImageSaveError: 写入或编码失败。
        """
        rendered = self.render()
        return save_image(rendered, path, quality=quality)

    def describe(self) -> dict[str, Any]:
        """返回当前编辑状态的摘要，便于 CLI、日志或后续 AI 工具读取。"""
        return {
            "source": self._original.summary(),
            "nodes": [
                {
                    "id": node.id,
                    "type": node.adjustment.type_name,
                    "display_name": node.adjustment.display_name,
                    "params": node.adjustment.to_dict()["params"],
                    "enabled": node.enabled,
                }
                for node in self.nodes
            ],
            "history_index": self.history_index,
            "history_length": len(self.history_entries),
            "can_undo": self.can_undo,
            "can_redo": self.can_redo,
        }

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------
    def _new_node_id(self) -> str:
        existing = {node.id for node in self.nodes}
        while True:
            candidate = f"adj-{uuid4().hex[:8]}"
            if candidate not in existing:
                return candidate

    def _find_node(self, node_id: str) -> tuple[int, AdjustmentNode]:
        for index, node in enumerate(self.nodes):
            if node.id == node_id:
                return index, node
        raise NodeNotFoundError(f"未找到调整节点：{node_id!r}。")


__all__ = [
    "Editor",
    "EditorError",
    "NodeNotFoundError",
]
