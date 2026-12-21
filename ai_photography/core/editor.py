"""非破坏性照片编辑器：稳定的 Python 编辑 API。"""

from __future__ import annotations

import json
import os
from collections.abc import Sequence
from pathlib import Path
from typing import Any
from uuid import uuid4

from ..adjustments.base import Adjustment
from ..masks.base import Mask, MaskDimensionError
from ..protection.audit import AuditEntry, AuditLog
from ..protection.content_guard import ContentGuard, ContentPolicyError, GuardDecision
from .history import History, HistoryEntry
from .image import ImageData, save_image
from .pipeline import AdjustmentNode, Pipeline

_UNSET = object()


class EditorError(Exception):
    """编辑器操作错误。"""


class NodeNotFoundError(EditorError, LookupError):
    """按 id 找不到调整节点。"""


class Editor:
    """管理一张照片的非破坏性编辑会话。

    原始 :class:`ImageData` 由编辑器只读持有；所有编辑都表现为调整节点、参数和
    可选局部蒙版的变化，保存在不可变的历史快照中。``render()`` / ``export()``
    每次都从原图重新计算，因此：

    * 撤销、重做、关闭单个效果、修改参数、设置 / 移除蒙版都是可逆的；
    * ``reset()`` 可恢复原始外观（本身也可撤销）；
    * 原始图片文件永远不会被写入，导出路径不能与原图相同。

    蒙版是节点的一部分（保存在节点快照中，自动参与撤销 / 重做）；蒙版尺寸必须
    与原图一致。没有蒙版的节点作用于整张图像。

    内容保护：每次添加 / 修改 / 启停 / 设置蒙版 / 删除 / 移动 / 重置 / 撤销 /
    重做都会经过 :class:`~ai_photography.protection.ContentGuard` 并写入只追加
    :class:`~ai_photography.protection.AuditLog`。默认策略允许所有已登记的非生成式
    调整与效果，拒绝未登记、结构性及生成式重绘类操作；被拒操作不会改变节点或
    历史，但会留下 ``allowed=False`` 的审计记录并抛出 ``ContentPolicyError``。
    审计日志不会随撤销回退。

    示例::

        photo = load_image("input.jpg")
        editor = Editor(photo)
        editor.add_adjustment(ExposureAdjustment(exposure_ev=0.35))
        sky = MaskManager.create_linear_gradient(
            photo.width, photo.height, start=(0, 0), end=(0, int(photo.height * 0.55)),
            name="天空渐变",
        )
        editor.add_adjustment(HSLAdjustment(saturation=0.2, color_range="blue"), mask=sky)
        editor.export("output.jpg", quality=95)
        print(editor.audit_entries[-1].to_dict())
    """

    def __init__(self, image: ImageData, *, guard: ContentGuard | None = None) -> None:
        if not isinstance(image, ImageData):
            raise TypeError("Editor 需要一个 ImageData 实例。")
        if guard is not None and not isinstance(guard, ContentGuard):
            raise TypeError("guard 必须是 ContentGuard 或 None。")
        self._original = image
        self._history = History()
        self._guard = guard if guard is not None else ContentGuard()
        self._audit = AuditLog()

    @classmethod
    def restore(
        cls,
        image: ImageData,
        *,
        history_entries: Sequence[HistoryEntry],
        history_index: int,
        guard: ContentGuard | None = None,
        audit_entries: Sequence[AuditEntry] = (),
    ) -> "Editor":
        """从保存的历史快照与审计记录恢复一个编辑器（供工程加载使用）。

        恢复时会用当前 ``guard`` 重新检查所有历史状态中的节点；若工程包含被当前
        策略禁止的操作，抛 :class:`ContentPolicyError`，不会加载半成品状态。

        Args:
            image: 工程原始只读图像。
            history_entries: 完整历史时间线（包含当前失效的重做分支）。
            history_index: 当前状态在时间线中的位置。
            guard: 可选内容守卫；默认使用标准非生成式策略。
            audit_entries: 已保存的审计记录（保留原序号）。

        Returns:
            恢复后的 :class:`Editor`。

        Raises:
            TypeError: 参数类型不正确。
            ValueError: 历史为空、索引越界或审计序号不合法。
            ContentPolicyError: 历史节点不被当前内容策略允许。
        """
        editor = cls(image, guard=guard)
        entries = tuple(history_entries)
        history = History.from_entries(entries, history_index)
        for entry in entries:
            for node in entry.nodes:
                decision = editor._guard.evaluate(node.adjustment)
                if not decision.allowed:
                    raise ContentPolicyError(
                        f"工程历史包含被当前内容策略拒绝的操作：{decision.reason}",
                        decision=decision,
                    )
        editor._history = history
        editor._audit = AuditLog(tuple(audit_entries))
        return editor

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
    def guard(self) -> ContentGuard:
        """当前生效的内容守卫策略。"""
        return self._guard

    @property
    def audit_entries(self) -> tuple[AuditEntry, ...]:
        """只追加审计记录（只读元组，按发生顺序；包含被拒绝的尝试）。"""
        return self._audit.entries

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
    def add_adjustment(
        self,
        adjustment: Adjustment,
        *,
        mask: Mask | None = None,
        group: str | None = None,
    ) -> str:
        """向流水线末尾添加一个调整节点。

        Args:
            adjustment: 已实现并校验参数的调整对象。
            mask: 可选局部蒙版；提供后该节点的调整只作用于蒙版权重非零的区域。
                蒙版尺寸必须与原图一致。
            group: 可选逻辑分组标识（例如 ``"style:substyle:mono_quiet"``），用于在切换
                风格时替换同一分组基底节点而不误删手工调整节点。

        Returns:
            新节点的 id，后续可用它修改参数、启停、设置蒙版或删除节点。

        Raises:
            TypeError: adjustment 不是 Adjustment 实例，或 mask 不是 Mask / None。
            ValueError: 调整参数或 group 无效。
            MaskDimensionError: 蒙版尺寸与原图不一致。
            ContentPolicyError: 操作被内容守卫拒绝（例如未登记、结构性或生成式操作）。
        """
        if not isinstance(adjustment, Adjustment):
            raise TypeError("adjustment 必须是 Adjustment 实例。")
        adjustment.validate()
        if mask is not None:
            self._validate_mask(mask)
        if group is not None and (not isinstance(group, str) or not group.strip()):
            raise ValueError("group 必须是非空字符串或 None。")
        decision = self._authorize(adjustment, action="add_adjustment", mask=mask)
        node_id = self._new_node_id()
        node = AdjustmentNode(
            id=node_id, adjustment=adjustment, enabled=True, mask=mask, group=group
        )
        action = f"添加 {adjustment.display_name or adjustment.type_name} [{node_id}]"
        if mask is not None:
            action += f"（蒙版：{mask.name or '未命名'}）"
        self._history.record(action, (*self.nodes, node))
        self._audit_event(
            "add_adjustment",
            allowed=True,
            policy=decision.policy_name,
            node_id=node_id,
            adjustment=adjustment,
            mask=mask,
            detail=action,
        )
        return node_id

    def replace_style(
        self, adjustments: Sequence[Adjustment], *, group: str, mask: Mask | None = None
    ) -> bool:
        """一次撤销整个推荐方案，保留手工节点；按节点分别审计。

        Args:
            adjustments: 新的风格操作；空序列仅移除旧风格。
            group: 以 ``style:`` 开头的分组名。
            mask: 整组共用的保护蒙版。
        Returns:
            节点实际改变时为 True。
        Raises:
            ContentPolicyError: 预检不通过时不提交任何节点。
        """
        if not isinstance(group, str) or not group.startswith("style:"):
            raise ValueError("风格组名必须以 style: 开头。")
        if mask is not None:
            self._validate_mask(mask)
        removed = [n for n in self.nodes if (n.group or "").startswith("style:")]
        retained = [n for n in self.nodes if not (n.group or "").startswith("style:")]
        added = []
        for adjustment in adjustments:
            if not isinstance(adjustment, Adjustment):
                raise TypeError("风格操作必须为 Adjustment。")
            adjustment.validate()
            decision = self.guard.evaluate(adjustment)
            if not decision.allowed:
                raise ContentPolicyError(decision.reason, decision=decision)
            added.append(AdjustmentNode(f"adj-{uuid4().hex}", adjustment, group=group, mask=mask))
        if (
            tuple(retained + removed) == self.nodes
            and all(n.group == group and n.enabled and n.mask == mask for n in removed)
            and [n.adjustment for n in removed] == [n.adjustment for n in added]
        ):
            return False
        action = f"替换风格 [{group}]"
        self._history.record(action, retained + added)
        for verb, nodes in (("remove_adjustment", removed), ("add_adjustment", added)):
            for node in nodes:
                self._audit_event(
                    verb, allowed=True, node_id=node.id, adjustment=node.adjustment,
                    mask=node.mask, detail=action,
                )
        return True

    def remove_group_nodes(self, group_prefix: str) -> tuple[AdjustmentNode, ...]:
        """按分组前缀移除节点（可撤销并逐节点写审计），保留其他手工节点。"""
        if not isinstance(group_prefix, str) or not group_prefix.strip():
            raise ValueError("group_prefix 必须是非空字符串。")
        targets = [
            node.id
            for node in self.nodes
            if node.group is not None and node.group.startswith(group_prefix)
        ]
        removed: list[AdjustmentNode] = []
        for node_id in targets:
            removed.append(self.remove_adjustment(node_id))
        return tuple(removed)

    def set_adjustment(self, node_id: str, adjustment: Adjustment) -> None:
        """替换某个节点为同类型、新参数的调整。

        这用于 "把曝光从 +0.3 改成 +0.5" 这类参数修改。若需更换调整类型，请删除
        旧节点后重新添加。传入完全相同的参数不会产生新的历史记录。

        Raises:
            NodeNotFoundError: 节点不存在。
            TypeError: 不是 Adjustment 实例。
            EditorError: 新调整与旧节点类型不同。
            ValueError: 调整参数无效。
            ContentPolicyError: 新调整被内容守卫拒绝。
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
        decision = self._authorize(
            adjustment, action="set_adjustment", node_id=node_id, mask=node.mask
        )
        updated = AdjustmentNode(
            id=node.id,
            adjustment=adjustment,
            enabled=node.enabled,
            mask=node.mask,
            group=node.group,
        )
        nodes = list(self.nodes)
        nodes[index] = updated
        action = f"修改 {adjustment.display_name or adjustment.type_name} 参数 [{node_id}]"
        self._history.record(action, nodes)
        self._audit_event(
            "set_adjustment",
            allowed=True,
            policy=decision.policy_name,
            node_id=node_id,
            adjustment=adjustment,
            mask=node.mask,
            detail=action,
        )

    def set_enabled(self, node_id: str, enabled: bool) -> None:
        """启用或停用节点；停用后参数保留但不参与渲染。"""
        if not isinstance(enabled, bool):
            raise TypeError("enabled 必须是 bool。")
        index, node = self._find_node(node_id)
        if node.enabled == enabled:
            return
        nodes = list(self.nodes)
        nodes[index] = AdjustmentNode(
            id=node.id,
            adjustment=node.adjustment,
            enabled=enabled,
            mask=node.mask,
            group=node.group,
        )
        display = node.adjustment.display_name or node.adjustment.type_name
        action = f"{'启用' if enabled else '停用'} {display} [{node_id}]"
        self._history.record(action, nodes)
        self._audit_event(
            "set_enabled",
            allowed=True,
            node_id=node_id,
            adjustment=node.adjustment,
            mask=node.mask,
            detail=action,
        )

    def set_mask(self, node_id: str, mask: Mask) -> None:
        """为节点设置或替换局部蒙版。

        蒙版保存在节点快照中，因此设置蒙版可撤销 / 重做；修改节点参数或启停节点
        不会丢失蒙版。传入与当前完全相同的蒙版不会新增历史记录。

        Raises:
            NodeNotFoundError: 节点不存在。
            TypeError: mask 不是 Mask。
            MaskDimensionError: 蒙版尺寸与原图不一致。
        """
        if not isinstance(mask, Mask):
            raise TypeError("mask 必须是 Mask。")
        self._validate_mask(mask)
        index, node = self._find_node(node_id)
        if node.mask is not None and node.mask == mask:
            return
        nodes = list(self.nodes)
        nodes[index] = AdjustmentNode(
            id=node.id,
            adjustment=node.adjustment,
            enabled=node.enabled,
            mask=mask,
            group=node.group,
        )
        label = mask.name or "未命名"
        display = node.adjustment.display_name or node.adjustment.type_name
        if node.mask is None:
            action = f"为 {display} [{node_id}] 设置蒙版「{label}」"
        else:
            previous_label = node.mask.name or "未命名"
            action = f"更新 {display} [{node_id}] 的蒙版「{previous_label}」为「{label}」"
        self._history.record(action, nodes)
        self._audit_event(
            "set_mask",
            allowed=True,
            node_id=node_id,
            adjustment=node.adjustment,
            mask=mask,
            detail=action,
        )

    def clear_mask(self, node_id: str) -> None:
        """移除节点的局部蒙版，使调整重新作用于整张图像（可撤销）。

        Raises:
            NodeNotFoundError: 节点不存在。
        """
        index, node = self._find_node(node_id)
        if node.mask is None:
            return
        nodes = list(self.nodes)
        nodes[index] = AdjustmentNode(
            id=node.id,
            adjustment=node.adjustment,
            enabled=node.enabled,
            mask=None,
            group=node.group,
        )
        display = node.adjustment.display_name or node.adjustment.type_name
        action = f"移除 {display} [{node_id}] 的蒙版"
        self._history.record(action, nodes)
        self._audit_event(
            "clear_mask",
            allowed=True,
            node_id=node_id,
            adjustment=node.adjustment,
            mask=None,
            detail=action,
        )

    def remove_adjustment(self, node_id: str) -> AdjustmentNode:
        """删除节点并返回被删除的节点。"""
        index, node = self._find_node(node_id)
        nodes = list(self.nodes)
        del nodes[index]
        display = node.adjustment.display_name or node.adjustment.type_name
        action = f"删除 {display} [{node_id}]"
        self._history.record(action, nodes)
        self._audit_event(
            "remove_adjustment",
            allowed=True,
            node_id=node_id,
            adjustment=node.adjustment,
            mask=node.mask,
            detail=action,
        )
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
        action = f"移动 {display} [{node_id}] 到第 {new_index + 1} 位"
        self._history.record(action, nodes)
        self._audit_event(
            "move_adjustment",
            allowed=True,
            node_id=node_id,
            adjustment=node.adjustment,
            mask=node.mask,
            detail=action,
        )

    def reset(self) -> None:
        """移除全部调整，恢复原始图片外观；该操作本身可撤销。"""
        if not self.nodes:
            return
        count = len(self.nodes)
        self._history.record("恢复原始图片", ())
        self._audit_event(
            "reset",
            allowed=True,
            region={"scope": "full_image", "mask": None},
            detail=f"移除 {count} 个节点，恢复原始图片",
        )

    def undo(self) -> bool:
        """撤销上一步编辑；成功返回 True，无可撤销操作返回 False。"""
        action_to_undo = self.undo_action
        if self._history.undo() is None:
            return False
        self._audit_event(
            "undo",
            allowed=True,
            region={"scope": "history", "mask": None},
            detail=f"撤销：{action_to_undo}" if action_to_undo else "撤销",
        )
        return True

    def redo(self) -> bool:
        """重做下一步编辑；成功返回 True，无可重做操作返回 False。"""
        action_to_redo = self.redo_action
        if self._history.redo() is None:
            return False
        self._audit_event(
            "redo",
            allowed=True,
            region={"scope": "history", "mask": None},
            detail=f"重做：{action_to_redo}" if action_to_redo else "重做",
        )
        return True

    # ------------------------------------------------------------------
    # 渲染与导出
    # ------------------------------------------------------------------
    def render(self) -> ImageData:
        """从原图重新渲染当前节点，返回新的只读图像。"""
        return Pipeline(self.nodes).render(self._original)

    def export(
        self,
        path: str | os.PathLike[str],
        *,
        quality: int = 95,
        bit_depth: int = 8,
    ) -> Path:
        """渲染当前效果并导出为新文件。

        导出路径不能与原图相同；允许覆盖此前生成的导出文件。

        Args:
            path: 目标文件路径，后缀决定格式。
            quality: JPEG / WebP 质量（1-100）。
            bit_depth: 导出位深，支持 8（默认）或 16（仅限 PNG / TIFF 无损导出）。

        Returns:
            实际写入的目标路径。

        Raises:
            SourceOverwriteError: 目标路径与原图相同。
            UnsupportedImageFormatError: 导出格式不受支持。
            ImageSaveError: 写入或编码失败，或目标格式不支持 16 位导出。
        """
        rendered = self.render()
        return save_image(rendered, path, quality=quality, bit_depth=bit_depth)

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
                    "mask": node.mask.summary() if node.mask is not None else None,
                    "group": node.group,
                }
                for node in self.nodes
            ],
            "history_index": self.history_index,
            "history_length": len(self.history_entries),
            "can_undo": self.can_undo,
            "can_redo": self.can_redo,
            "policy": self._guard.name,
            "audit_length": len(self._audit),
        }

    # ------------------------------------------------------------------
    # 内部辅助：内容守卫与审计
    # ------------------------------------------------------------------
    def _authorize(
        self,
        adjustment: Adjustment,
        *,
        action: str,
        node_id: str | None = None,
        mask: Mask | None | object = _UNSET,
    ) -> GuardDecision:
        """检查操作是否被允许；被拒绝时写审计并抛出 ContentPolicyError。"""
        decision = self._guard.evaluate(adjustment)
        if not decision.allowed:
            self._audit_event(
                action,
                allowed=False,
                policy=decision.policy_name,
                node_id=node_id,
                adjustment=adjustment,
                mask=mask,
                detail=decision.reason,
            )
            raise ContentPolicyError(decision.reason, decision=decision)
        return decision

    def _audit_event(
        self,
        action: str,
        *,
        allowed: bool,
        policy: str | None = None,
        node_id: str | None = None,
        adjustment: Adjustment | None = None,
        mask: Mask | None | object = _UNSET,
        region: dict[str, Any] | None = None,
        detail: str = "",
    ) -> AuditEntry:
        """把一次编辑动作记录到只追加审计日志。"""
        operation_type: str | None = None
        display_name: str | None = None
        category: str | None = None
        effect_family: str | None = None
        params: dict[str, Any] | None = None
        if adjustment is not None:
            raw_type = getattr(adjustment, "type_name", "") or type(adjustment).__name__
            operation_type = raw_type if isinstance(raw_type, str) else str(raw_type)
            raw_display = getattr(adjustment, "display_name", "") or operation_type
            display_name = raw_display if isinstance(raw_display, str) else str(raw_display)
            raw_category = getattr(adjustment, "category", None)
            category = raw_category if isinstance(raw_category, str) else None
            raw_family = getattr(adjustment, "effect_family", None)
            effect_family = raw_family if isinstance(raw_family, str) else None
            try:
                candidate = adjustment.to_dict().get("params")
                # 提前验证参数可严格 JSON 序列化；异常的自定义操作回退为 None。
                json.loads(json.dumps(candidate, ensure_ascii=False, allow_nan=False))
                params = candidate if isinstance(candidate, dict) else None
            except Exception:
                params = None
        region_payload = (
            region
            if region is not None
            else self._guard.describe_region(None if mask is _UNSET else mask)
        )
        return self._audit.record(
            action=action,
            allowed=allowed,
            policy=policy or self._guard.name,
            region=region_payload,
            detail=detail,
            node_id=node_id,
            operation_type=operation_type,
            display_name=display_name,
            category=category,
            effect_family=effect_family,
            params=params,
        )

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------
    def _new_node_id(self) -> str:
        existing = {node.id for node in self.nodes}
        while True:
            candidate = f"adj-{uuid4().hex[:8]}"
            if candidate not in existing:
                return candidate

    def _validate_mask(self, mask: Mask) -> None:
        if not isinstance(mask, Mask):
            raise TypeError("mask 必须是 Mask。")
        if mask.width != self._original.width or mask.height != self._original.height:
            raise MaskDimensionError(
                f"蒙版尺寸必须与原图一致：蒙版 {mask.width}x{mask.height}，"
                f"原图 {self._original.width}x{self._original.height}。"
            )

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
