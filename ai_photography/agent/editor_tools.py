"""绑定到 Editor / ImageAnalyzer 的 Agent 工具：分析、编辑、历史、导出。

每个工具都是对 :class:`~ai_photography.core.editor.Editor` 公开 API 的薄封装：
参数先经 JSON Schema 校验，再转成核心层调用；内容守卫与历史 / 审计仍由 Editor
统一执行。这里不直接改像素，也不包含任何 LLM 调用或生成式逻辑。
"""

from __future__ import annotations

import hashlib
from pathlib import Path
from typing import Any

from ..adjustments import ALLOWED_BW_PRESETS
from ..adjustments.base import AdjustmentError
from ..analysis.image_analyzer import ImageAnalyzer
from ..auto import AutoMaskPlanner, apply_auto_plan as apply_editor_auto_plan
from ..core.editor import Editor
from ..core.pipeline import AdjustmentNode
from ..looks import (
    PREFERENCE_FIELDS,
    PREFERENCE_LIMIT,
    StylePreference,
    apply_look as apply_editor_look,
    get_look as get_look_preset,
    list_looks as list_look_presets,
    look_names,
)
from ..masks.base import Mask, MaskError
from ..masks.directory import DirectoryMaskProvider
from ..substyles import (
    DEFAULT_MAX_SIDE,
    SubstyleError,
    analyze_style_profile as compute_style_profile,
    apply_substyle as apply_editor_substyle,
    check_substyle as run_check_substyle,
    load_calibration,
    substyle_names,
)
from .catalog import (
    MASK_SPEC_SCHEMA,
    build_adjustment,
    build_mask_spec,
    mask_kinds_catalog,
    operation_catalog,
)
from .errors import ToolValidationError
from .registry import ToolRegistry

_EMPTY_PARAMETERS: dict[str, Any] = {
    "type": "object",
    "properties": {},
    "additionalProperties": False,
}
_NODE_ID_SCHEMA: dict[str, Any] = {
    "type": "string",
    "minLength": 1,
    "description": "节点 id（来自 get_editor_state 或 add_adjustment 的返回结果）",
}
_NODE_ID_ARGUMENTS: dict[str, Any] = {
    "type": "object",
    "properties": {"node_id": _NODE_ID_SCHEMA},
    "required": ["node_id"],
    "additionalProperties": False,
}


def _node_summary(node: AdjustmentNode) -> dict[str, Any]:
    serialized = node.adjustment.to_dict()
    return {
        "id": node.id,
        "type": serialized["type"],
        "display_name": node.adjustment.display_name,
        "category": node.adjustment.category,
        "effect_family": node.adjustment.effect_family,
        "params": serialized["params"],
        "enabled": node.enabled,
        "mask": node.mask.summary() if node.mask is not None else None,
    }


def _find_node(editor: Editor, node_id: str) -> AdjustmentNode:
    for node in editor.nodes:
        if node.id == node_id:
            return node
    available = [node.id for node in editor.nodes]
    raise ToolValidationError(
        f"未找到节点 {node_id!r}；当前节点 id：{available!r}。"
        "请调用 get_editor_state 获取最新节点列表。"
    )


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def register_editor_tools(
    registry: ToolRegistry, editor: Editor, analyzer: ImageAnalyzer
) -> None:
    """把分析 / 编辑 / 历史 / 导出工具注册进 ``registry``（绑定到 editor）。"""

    # ------------------------------------------------------------------
    # 只读：状态 / 历史 / 审计 / 操作目录 / 分析
    # ------------------------------------------------------------------
    def get_editor_state() -> dict[str, Any]:
        return editor.describe()

    registry.register_tool(
        "get_editor_state",
        "读取当前编辑器状态：原图信息、节点顺序与参数、蒙版摘要、启用状态、历史位置、"
        "撤销/重做可用性、内容策略名与审计条数。只读；在修改前后了解状态时调用。",
        _EMPTY_PARAMETERS,
        get_editor_state,
        read_only=True,
        category="analysis",
    )

    def get_history(limit: int = 10, include_nodes: bool = True) -> dict[str, Any]:
        entries = editor.history_entries
        current_index = editor.history_index
        window_start = 0
        if limit < len(entries):
            window_start = max(0, min(current_index - limit // 2, len(entries) - limit))
        window_end = min(len(entries), window_start + limit)
        selected: list[dict[str, Any]] = []
        for index in range(window_start, window_end):
            entry = entries[index]
            selected.append(
                {
                    "index": index,
                    "action": entry.action,
                    "timestamp": entry.timestamp.isoformat(),
                    "is_current": index == current_index,
                    "nodes": (
                        [_node_summary(node) for node in entry.nodes]
                        if include_nodes
                        else None
                    ),
                }
            )
        return {
            "history_index": current_index,
            "history_length": len(entries),
            "can_undo": editor.can_undo,
            "can_redo": editor.can_redo,
            "undo_action": editor.undo_action,
            "redo_action": editor.redo_action,
            "window_start": window_start,
            "window_end": window_end,
            "truncated": window_start > 0 or window_end < len(entries),
            "entries": selected,
        }

    registry.register_tool(
        "get_history",
        "读取编辑历史窗口（含当前状态附近的撤销/重做分支）。limit 控制返回的最近状态数量；"
        "include_nodes=False 可只看动作说明。只读。",
        {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 50,
                    "default": 10,
                    "description": "返回的历史状态数量，默认 10",
                },
                "include_nodes": {
                    "type": "boolean",
                    "default": True,
                    "description": "是否包含每个状态的节点快照，默认 true",
                },
            },
            "additionalProperties": False,
        },
        get_history,
        read_only=True,
        category="analysis",
    )

    def get_audit_log(limit: int = 20, only_denied: bool = False) -> dict[str, Any]:
        all_entries = list(editor.audit_entries)
        filtered = [entry for entry in all_entries if (not entry.allowed) or not only_denied]
        selected = filtered[-limit:]
        return {
            "audit_total": len(all_entries),
            "matching_total": len(filtered),
            "returned": len(selected),
            "truncated": len(filtered) > limit,
            "entries": [entry.to_dict() for entry in selected],
        }

    registry.register_tool(
        "get_audit_log",
        "读取只追加的编辑审计日志（最近 limit 条）；only_denied=True 只看被内容守卫拒绝的尝试。"
        "每条包含动作、操作类型/类别、参数、作用区域、允许状态与原因。只读。",
        {
            "type": "object",
            "properties": {
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 200,
                    "default": 20,
                    "description": "返回最近多少条，默认 20",
                },
                "only_denied": {
                    "type": "boolean",
                    "default": False,
                    "description": "是否只返回 allowed=False 的记录，默认 false",
                },
            },
            "additionalProperties": False,
        },
        get_audit_log,
        read_only=True,
        category="analysis",
    )

    def list_operations() -> dict[str, Any]:
        return {
            "operations": [spec.to_dict() for spec in operation_catalog()],
            "mask_kinds": mask_kinds_catalog(),
        }

    registry.register_tool(
        "list_operations",
        "列出全部可用的非生成式编辑操作（调整与效果）及其参数 JSON Schema、范围、默认值，"
        "并列出 add_adjustment / set_mask 可用的蒙版 kind 与字段。只读；准备编辑前先调用以确认参数。",
        _EMPTY_PARAMETERS,
        list_operations,
        read_only=True,
        category="analysis",
    )

    def list_looks() -> dict[str, Any]:
        return {
            "looks": [preset.to_dict() for preset in list_look_presets()],
            "preference": {
                "fields": list(PREFERENCE_FIELDS),
                "min": -PREFERENCE_LIMIT,
                "max": PREFERENCE_LIMIT,
                "description": (
                    "用户偏好增量：在预设力度缩放后的参数上做加法并裁剪到合法范围。"
                    "第七阶段起 saturation 驱动 OKLab 自然饱和度（低 / 中彩度多提、高彩度与暖色受保护），"
                    "contrast 驱动胶片柔调的中段柔和对比；例如 saturation=0.2 更鲜活、"
                    "contrast=0.15 更有层次（不会压死黑位）。负值表示更克制。"
                ),
            },
            "strength": {"min": 0.0, "max": 1.5, "default": 1.0},
        }

    registry.register_tool(
        "list_looks",
        "列出全部风格预设（自然 / 鲜明 / 浓郁 / 暖阳 / 电影 / 通透 / 戏剧 / 胶片柔调）的说明、基础参数，"
        "以及用户偏好（自然饱和度 / 柔和对对比 / 暖度 / 光晕 / 植被 / 阳光）的范围与力度范围。只读；"
        "准备套用风格前先调用。",
        _EMPTY_PARAMETERS,
        list_looks,
        read_only=True,
        category="analysis",
    )

    def analyze_image(
        target: str = "current",
        include_histograms: bool = False,
        include_providers: bool = True,
    ) -> dict[str, Any]:
        image = editor.original if target == "original" else editor.render()
        report = analyzer.analyze(
            image,
            include_histograms=include_histograms,
            include_providers=include_providers,
        )
        return {"target": target, "analysis": report.to_dict()}

    registry.register_tool(
        "analyze_image",
        "对原图或当前渲染结果做基础分析（影调/曝光分布、色彩、锐度、噪声等传统启发式指标；"
        "不是审美评分）。用于决定下一步调整并检查效果；include_histograms=True 会返回直方图计数。只读。",
        {
            "type": "object",
            "properties": {
                "target": {
                    "type": "string",
                    "enum": ["original", "current"],
                    "default": "current",
                    "description": "分析原图 original 或当前编辑渲染结果 current，默认 current",
                },
                "include_histograms": {
                    "type": "boolean",
                    "default": False,
                    "description": "是否包含亮度/RGB 直方图计数，默认 false",
                },
                "include_providers": {
                    "type": "boolean",
                    "default": True,
                    "description": "是否调用已注入的 AnalysisProvider，默认 true",
                },
            },
            "additionalProperties": False,
        },
        analyze_image,
        read_only=True,
        category="analysis",
    )

    # ------------------------------------------------------------------
    # 编辑：节点 / 蒙版 / 历史操作
    # ------------------------------------------------------------------
    def add_adjustment(
        type: str,
        params: dict[str, Any] | None = None,
        mask: dict[str, Any] | None = None,
        enabled: bool = True,
    ) -> dict[str, Any]:
        adjustment = build_adjustment(type, params)
        built_mask: Mask | None = None
        if mask is not None:
            built_mask = build_mask_spec(
                mask, width=editor.original.width, height=editor.original.height
            )
        node_id = editor.add_adjustment(adjustment, mask=built_mask)
        if not enabled:
            editor.set_enabled(node_id, False)
        return {
            "node_id": node_id,
            "adjustment": adjustment.to_dict(),
            "display_name": adjustment.display_name,
            "enabled": enabled,
            "mask": built_mask.summary() if built_mask is not None else None,
            "history_index": editor.history_index,
            "history_length": len(editor.history_entries),
            "audit_length": len(editor.audit_entries),
            "can_undo": editor.can_undo,
        }

    registry.register_tool(
        "add_adjustment",
        "向编辑流水线末尾添加一个调整或效果节点（非破坏性、可撤销）。type 与 params 必须在 "
        "list_operations 返回的目录内；params 可省略字段使用默认值。可选 mask 用 JSON 描述局部区域；"
        "enabled=False 时添加后立即停用。内容守卫会拒绝结构性/生成式或不符合当前策略的操作。"
        "返回新节点 id 与当前历史/审计位置。",
        {
            "type": "object",
            "properties": {
                "type": {
                    "type": "string",
                    "minLength": 1,
                    "description": "操作类型名（如 exposure、hsl、mist、soft_glow、golden_hour）；见 list_operations",
                },
                "params": {
                    "type": "object",
                    "description": "操作参数对象（见该操作的 params_schema）；省略字段使用默认值",
                    "additionalProperties": True,
                },
                "mask": MASK_SPEC_SCHEMA,
                "enabled": {
                    "type": "boolean",
                    "default": True,
                    "description": "节点添加后是否启用，默认 true",
                },
            },
            "required": ["type"],
            "additionalProperties": False,
        },
        add_adjustment,
        read_only=False,
        category="editing",
    )

    def apply_look_tool(
        look: str,
        strength: float = 1.0,
        preference: dict[str, Any] | None = None,
        replace_existing_style: bool = True,
    ) -> dict[str, Any]:
        try:
            chosen = get_look_preset(look)
            built_preference = (
                StylePreference.from_dict(preference) if preference is not None else None
            )
            node_ids = apply_editor_look(
                editor,
                chosen,
                strength=strength,
                preference=built_preference,
                replace_existing_style=replace_existing_style,
            )
        except AdjustmentError as exc:
            raise ToolValidationError(f"风格预设参数无效：{exc}") from exc
        nodes_by_id = {node.id: node for node in editor.nodes}
        operations = []
        for node_id in node_ids:
            node = nodes_by_id[node_id]
            operations.append(
                {
                    "node_id": node_id,
                    "type": node.adjustment.type_name,
                    "display_name": node.adjustment.display_name,
                    "params": node.adjustment.to_dict()["params"],
                    "enabled": node.enabled,
                }
            )
        return {
            "look": chosen.name,
            "display_name": chosen.display_name,
            "strength": strength,
            "preference": (
                built_preference if built_preference is not None else StylePreference()
            ).to_dict(),
            "node_ids": list(node_ids),
            "operations": operations,
            "history_index": editor.history_index,
            "history_length": len(editor.history_entries),
            "audit_length": len(editor.audit_entries),
            "can_undo": editor.can_undo,
        }

    registry.register_tool(
        "apply_look",
        "套用风格预设（自然 / 鲜明 / 浓郁 / 暖阳 / 电影 / 通透 / 戏剧 / 胶片柔调）到编辑器，展开为若干普通节点；"
        "第七阶段起预设以胶片柔调 + OKLab 自然饱和度为基础，避免死黑、硬截断与油腻高光；"
        "strength 控制整体力度 [0, 1.5]（0 不添加，1 标准，>1 更大胆）；preference 可选，在预设基础上"
        "追加个人偏好（saturation / contrast / warmth / glow / foliage / sunlight，各 [-0.5, 0.5]），"
        "例如 saturation=0.2 提升自然饱和度、contrast=0.15 增加柔和层次。所有节点仍受内容守卫约束、可撤销、写入审计；"
        "若策略拒绝其中任一操作，会在修改前整体失败且不留下部分节点。",
        {
            "type": "object",
            "properties": {
                "look": {
                    "type": "string",
                    "enum": list(look_names()),
                    "description": "风格预设名称；先用 list_looks 查看说明",
                },
                "strength": {
                    "type": "number",
                    "minimum": 0.0,
                    "maximum": 1.5,
                    "default": 1.0,
                    "description": "整体力度：0 不添加，1 标准，1.5 最大胆，默认 1.0",
                },
                "preference": {
                    "type": "object",
                    "description": "可选个人偏好增量；未提供的字段按 0 处理",
                    "properties": {
                        name: {
                            "type": "number",
                            "minimum": -PREFERENCE_LIMIT,
                            "maximum": PREFERENCE_LIMIT,
                            "default": 0.0,
                        }
                        for name in PREFERENCE_FIELDS
                    },
                    "additionalProperties": False,
                },
                "replace_existing_style": {
                    "type": "boolean",
                    "default": True,
                    "description": "是否先替换已有的 style:* 风格基底节点（默认 true），避免重复堆叠",
                },
            },
            "required": ["look"],
            "additionalProperties": False,
        },
        apply_look_tool,
        read_only=False,
        category="editing",
    )

    def update_adjustment(node_id: str, params: dict[str, Any]) -> dict[str, Any]:
        node = _find_node(editor, node_id)
        old_adjustment = node.adjustment
        old_params = old_adjustment.to_dict()["params"]
        adjustment = build_adjustment(
            old_adjustment.type_name, params, base_params=old_params
        )
        editor.set_adjustment(node_id, adjustment)
        return {
            "node_id": node_id,
            "adjustment": adjustment.to_dict(),
            "changed": adjustment != old_adjustment,
            "enabled": node.enabled,
            "mask": node.mask.summary() if node.mask is not None else None,
            "history_index": editor.history_index,
            "audit_length": len(editor.audit_entries),
        }

    registry.register_tool(
        "update_adjustment",
        "修改已有节点的部分参数：未提供的字段保留当前值（不是重置为默认值），然后替换节点参数。"
        "仅支持同类型调整；类型不可更改。参数见 list_operations；被内容守卫拒绝或非法时返回错误。",
        {
            "type": "object",
            "properties": {
                "node_id": _NODE_ID_SCHEMA,
                "params": {
                    "type": "object",
                    "description": "要修改的参数（部分更新；字段见该操作的 params_schema）",
                    "additionalProperties": True,
                },
            },
            "required": ["node_id", "params"],
            "additionalProperties": False,
        },
        update_adjustment,
        read_only=False,
        category="editing",
    )

    def set_enabled(node_id: str, enabled: bool) -> dict[str, Any]:
        node = _find_node(editor, node_id)
        changed = node.enabled != enabled
        editor.set_enabled(node_id, enabled)
        return {
            "node_id": node_id,
            "enabled": enabled,
            "changed": changed,
            "history_index": editor.history_index,
            "audit_length": len(editor.audit_entries),
        }

    registry.register_tool(
        "set_enabled",
        "启用或停用指定节点。停用保留参数与蒙版但不参与渲染，可随时重新启用；可撤销。",
        {
            "type": "object",
            "properties": {
                "node_id": _NODE_ID_SCHEMA,
                "enabled": {"type": "boolean", "description": "true 启用，false 停用"},
            },
            "required": ["node_id", "enabled"],
            "additionalProperties": False,
        },
        set_enabled,
        read_only=False,
        category="editing",
    )

    def remove_adjustment(node_id: str) -> dict[str, Any]:
        node = _find_node(editor, node_id)
        removed = _node_summary(node)
        editor.remove_adjustment(node_id)
        return {
            "node_id": node_id,
            "removed": removed,
            "remaining_nodes": [item.id for item in editor.nodes],
            "history_index": editor.history_index,
            "can_undo": editor.can_undo,
            "audit_length": len(editor.audit_entries),
        }

    registry.register_tool(
        "remove_adjustment",
        "删除指定节点（可撤销）。返回被删除节点的完整信息与剩余节点 id 列表。",
        _NODE_ID_ARGUMENTS,
        remove_adjustment,
        read_only=False,
        category="editing",
    )

    def move_adjustment(node_id: str, new_index: int) -> dict[str, Any]:
        node = _find_node(editor, node_id)
        count = len(editor.nodes)
        if new_index >= count:
            raise ToolValidationError(
                f"new_index 必须在 0 到 {count - 1} 之间，实际为 {new_index}。"
            )
        old_index = next(index for index, item in enumerate(editor.nodes) if item.id == node_id)
        changed = old_index != new_index
        editor.move_adjustment(node_id, new_index)
        return {
            "node_id": node_id,
            "old_index": old_index,
            "new_index": new_index,
            "order": [item.id for item in editor.nodes],
            "changed": changed,
            "history_index": editor.history_index,
            "audit_length": len(editor.audit_entries),
        }

    registry.register_tool(
        "move_adjustment",
        "移动节点到新的 0 起始位置以改变应用顺序（例如调整与效果的叠加顺序）；可撤销。",
        {
            "type": "object",
            "properties": {
                "node_id": _NODE_ID_SCHEMA,
                "new_index": {
                    "type": "integer",
                    "minimum": 0,
                    "description": "目标位置（0 起始，必须小于当前节点数量）",
                },
            },
            "required": ["node_id", "new_index"],
            "additionalProperties": False,
        },
        move_adjustment,
        read_only=False,
        category="editing",
    )

    def set_mask(node_id: str, mask: dict[str, Any]) -> dict[str, Any]:
        node = _find_node(editor, node_id)
        built_mask = build_mask_spec(
            mask, width=editor.original.width, height=editor.original.height
        )
        changed = node.mask != built_mask
        editor.set_mask(node_id, built_mask)
        return {
            "node_id": node_id,
            "mask": built_mask.summary(),
            "changed": changed,
            "history_index": editor.history_index,
            "audit_length": len(editor.audit_entries),
        }

    registry.register_tool(
        "set_mask",
        "为节点设置或替换局部蒙版（可撤销）；蒙版只限制作用范围，不携带图像内容。"
        "mask 用 JSON 描述（kind 与字段见 list_operations 的 mask_kinds）；尺寸自动使用原图尺寸。",
        {
            "type": "object",
            "properties": {"node_id": _NODE_ID_SCHEMA, "mask": MASK_SPEC_SCHEMA},
            "required": ["node_id", "mask"],
            "additionalProperties": False,
        },
        set_mask,
        read_only=False,
        category="editing",
    )

    def clear_mask(node_id: str) -> dict[str, Any]:
        node = _find_node(editor, node_id)
        changed = node.mask is not None
        editor.clear_mask(node_id)
        return {
            "node_id": node_id,
            "changed": changed,
            "history_index": editor.history_index,
            "audit_length": len(editor.audit_entries),
        }

    registry.register_tool(
        "clear_mask",
        "移除指定节点的局部蒙版，使其恢复为作用于整张图像（可撤销）。",
        _NODE_ID_ARGUMENTS,
        clear_mask,
        read_only=False,
        category="editing",
    )

    def reset_editor() -> dict[str, Any]:
        count = len(editor.nodes)
        changed = count > 0
        editor.reset()
        return {
            "changed": changed,
            "removed_nodes": count,
            "history_index": editor.history_index,
            "nodes": [],
            "audit_length": len(editor.audit_entries),
        }

    registry.register_tool(
        "reset_editor",
        "移除全部调整 / 效果节点，恢复原始图片外观（可撤销）；审计记录不会回退。",
        _EMPTY_PARAMETERS,
        reset_editor,
        read_only=False,
        category="editing",
    )

    def undo() -> dict[str, Any]:
        action = editor.undo_action
        changed = editor.undo()
        return {
            "changed": changed,
            "undone": action if changed else None,
            "history_index": editor.history_index,
            "can_undo": editor.can_undo,
            "can_redo": editor.can_redo,
            "node_ids": [node.id for node in editor.nodes],
            "audit_length": len(editor.audit_entries),
        }

    registry.register_tool(
        "undo",
        "撤销上一步编辑（历史指针后退，不删除审计）。返回是否成功、被撤销的动作与当前历史位置；"
        "无可撤销内容时 changed=False。",
        _EMPTY_PARAMETERS,
        undo,
        read_only=False,
        category="history",
    )

    def redo() -> dict[str, Any]:
        action = editor.redo_action
        changed = editor.redo()
        return {
            "changed": changed,
            "redone": action if changed else None,
            "history_index": editor.history_index,
            "can_undo": editor.can_undo,
            "can_redo": editor.can_redo,
            "node_ids": [node.id for node in editor.nodes],
            "audit_length": len(editor.audit_entries),
        }

    registry.register_tool(
        "redo",
        "重做下一步编辑（历史指针前进）。返回是否成功、被重做的动作与当前历史位置；"
        "无可重做内容时 changed=False。",
        _EMPTY_PARAMETERS,
        redo,
        read_only=False,
        category="history",
    )

    def _build_provider(provider_dir: str | None) -> DirectoryMaskProvider | None:
        if provider_dir is None:
            return None
        try:
            return DirectoryMaskProvider(provider_dir)
        except MaskError as exc:
            raise ToolValidationError(f"外部蒙版目录无效：{exc}") from exc

    def preview_auto_plan(
        strength: float = 1.0,
        monochrome: bool | None = None,
        bw_filter: str = "neutral",
        provider_dir: str | None = None,
        fallback_to_heuristic: bool = True,
    ) -> dict[str, Any]:
        provider = _build_provider(provider_dir)
        try:
            planner = AutoMaskPlanner(
                provider=provider, fallback_to_heuristic=fallback_to_heuristic
            )
            plan = planner.plan(
                editor.original,
                strength=strength,
                monochrome=monochrome,
                bw_filter=bw_filter,
            )
        except (AdjustmentError, MaskError, ValueError) as exc:
            raise ToolValidationError(f"自动蒙版规划参数无效：{exc}") from exc
        return {"plan": plan.to_dict()}

    registry.register_tool(
        "preview_auto_plan",
        "只读预览针对原图的自动蒙版与局部调整计划（不修改编辑器）；可指定黑白覆盖、滤镜或外部蒙版目录。",
        {
            "type": "object",
            "properties": {
                "strength": {
                    "type": "number",
                    "minimum": 0.0,
                    "maximum": 1.5,
                    "default": 1.0,
                    "description": "整体力度 [0, 1.5]，默认 1.0",
                },
                "monochrome": {
                    "type": "boolean",
                    "description": "可选：true 强制黑白方案，false 强制彩色方案；省略按原图自动判定",
                },
                "bw_filter": {
                    "type": "string",
                    "enum": list(ALLOWED_BW_PRESETS),
                    "default": "neutral",
                    "description": "黑白通道混合滤镜预设，默认 neutral",
                },
                "provider_dir": {
                    "type": "string",
                    "minLength": 1,
                    "description": "可选外部模型或手工蒙版目录路径",
                },
                "fallback_to_heuristic": {
                    "type": "boolean",
                    "default": True,
                    "description": "外部提供器缺失类别时是否回退到启发式，默认 true",
                },
            },
            "additionalProperties": False,
        },
        preview_auto_plan,
        read_only=True,
        category="analysis",
    )

    def apply_auto_plan_tool(
        strength: float = 1.0,
        monochrome: bool | None = None,
        bw_filter: str = "neutral",
        provider_dir: str | None = None,
        fallback_to_heuristic: bool = True,
        replace_existing_style: bool = True,
    ) -> dict[str, Any]:
        provider = _build_provider(provider_dir)
        try:
            planner = AutoMaskPlanner(
                provider=provider, fallback_to_heuristic=fallback_to_heuristic
            )
            plan = planner.plan(
                editor.original,
                strength=strength,
                monochrome=monochrome,
                bw_filter=bw_filter,
            )
        except (AdjustmentError, MaskError, ValueError) as exc:
            raise ToolValidationError(f"自动蒙版规划参数无效：{exc}") from exc
        node_ids = apply_editor_auto_plan(
            editor, plan, replace_existing_style=replace_existing_style
        )
        return {
            "plan": plan.to_dict(),
            "node_ids": list(node_ids),
            "history_index": editor.history_index,
            "history_length": len(editor.history_entries),
            "audit_length": len(editor.audit_entries),
            "can_undo": editor.can_undo,
        }

    registry.register_tool(
        "apply_auto_plan",
        "自动检测区域蒙版并将局部后期计划应用到编辑器（先经过内容守卫原子预检，默认替换旧 style:* 基底节点）。",
        {
            "type": "object",
            "properties": {
                "strength": {
                    "type": "number",
                    "minimum": 0.0,
                    "maximum": 1.5,
                    "default": 1.0,
                    "description": "整体力度 [0, 1.5]，默认 1.0",
                },
                "monochrome": {
                    "type": "boolean",
                    "description": "可选：true 强制黑白方案，false 强制彩色方案；省略自动判定",
                },
                "bw_filter": {
                    "type": "string",
                    "enum": list(ALLOWED_BW_PRESETS),
                    "default": "neutral",
                    "description": "黑白通道混合滤镜预设，默认 neutral",
                },
                "provider_dir": {
                    "type": "string",
                    "minLength": 1,
                    "description": "可选外部模型或手工蒙版目录路径",
                },
                "fallback_to_heuristic": {
                    "type": "boolean",
                    "default": True,
                    "description": "外部提供器缺失类别时是否回退到启发式，默认 true",
                },
                "replace_existing_style": {
                    "type": "boolean",
                    "default": True,
                    "description": "是否先替换已有的 style:* 风格基底节点（默认 true）",
                },
            },
            "additionalProperties": False,
        },
        apply_auto_plan_tool,
        read_only=False,
        category="editing",
    )

    def analyze_style_profile_tool(
        target: str = "current",
        mask: dict[str, Any] | None = None,
        max_side: int = DEFAULT_MAX_SIDE,
    ) -> dict[str, Any]:
        image = editor.original if target == "original" else editor.render()
        built_mask = (
            build_mask_spec(mask, width=image.width, height=image.height)
            if mask is not None
            else None
        )
        try:
            profile = compute_style_profile(image, built_mask, max_side=max_side)
        except SubstyleError as exc:
            raise ToolValidationError(f"风格度量参数无效：{exc}") from exc
        return {"target": target, "profile": profile.to_dict()}

    registry.register_tool(
        "analyze_style_profile",
        "只读计算原图或当前渲染结果的 52 项风格度量（影调、抗压缩块清晰度分配、OKLab 冷暖面积与色相复杂度）。",
        {
            "type": "object",
            "properties": {
                "target": {
                    "type": "string",
                    "enum": ["original", "current"],
                    "default": "current",
                    "description": "分析原图 original 或当前渲染结果 current，默认 current",
                },
                "mask": MASK_SPEC_SCHEMA,
                "max_side": {
                    "type": "integer",
                    "minimum": 64,
                    "maximum": 8192,
                    "default": DEFAULT_MAX_SIDE,
                    "description": "分析长边上限（64-8192），默认 1024",
                },
            },
            "additionalProperties": False,
        },
        analyze_style_profile_tool,
        read_only=True,
        category="analysis",
    )

    def check_substyle_tool(
        substyle_id: str,
        calibration_path: str,
        target: str = "current",
        mask: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        image = editor.original if target == "original" else editor.render()
        built_mask = (
            build_mask_spec(mask, width=image.width, height=image.height)
            if mask is not None
            else None
        )
        try:
            calibration = load_calibration(calibration_path)
            result = run_check_substyle(substyle_id, calibration, image, built_mask)
        except SubstyleError as exc:
            raise ToolValidationError(f"子风格检查失败：{exc}") from exc
        return {"target": target, "check": result.to_dict()}

    registry.register_tool(
        "check_substyle",
        "只读使用本地校准 JSON 检查原图或当前成片与指定子风格的匹配度（输出场景准入与后期可调双层评估及连续偏离度得分）。",
        {
            "type": "object",
            "properties": {
                "substyle_id": {
                    "type": "string",
                    "enum": list(substyle_names()),
                    "description": "目标子风格 ID",
                },
                "calibration_path": {
                    "type": "string",
                    "minLength": 1,
                    "description": "本地子风格校准 JSON 文件路径",
                },
                "target": {
                    "type": "string",
                    "enum": ["original", "current"],
                    "default": "current",
                    "description": "检查原图 original 或当前渲染结果 current，默认 current",
                },
                "mask": MASK_SPEC_SCHEMA,
            },
            "required": ["substyle_id", "calibration_path"],
            "additionalProperties": False,
        },
        check_substyle_tool,
        read_only=True,
        category="analysis",
    )

    def apply_substyle_tool(
        substyle_id: str,
        strength: float = 1.0,
        monochrome: bool | None = None,
        bw_filter: str | None = None,
        defined_region_mask: dict[str, Any] | None = None,
        provider_dir: str | None = None,
        fallback_to_heuristic: bool = True,
        replace_existing_style: bool = True,
    ) -> dict[str, Any]:
        provider = _build_provider(provider_dir)
        built_mask = (
            build_mask_spec(
                defined_region_mask,
                width=editor.original.width,
                height=editor.original.height,
            )
            if defined_region_mask is not None
            else None
        )
        try:
            plan, node_ids = apply_editor_substyle(
                editor,
                substyle_id,
                strength=strength,
                provider=provider,
                defined_region_mask=built_mask,
                monochrome=monochrome,
                bw_filter=bw_filter,
                fallback_to_heuristic=fallback_to_heuristic,
                replace_existing_style=replace_existing_style,
            )
        except (AdjustmentError, MaskError, SubstyleError, ValueError) as exc:
            raise ToolValidationError(f"应用子风格参数无效：{exc}") from exc
        return {
            "plan": plan.to_dict(),
            "node_ids": list(node_ids),
            "history_index": editor.history_index,
            "history_length": len(editor.history_entries),
            "audit_length": len(editor.audit_entries),
            "can_undo": editor.can_undo,
        }

    registry.register_tool(
        "apply_substyle",
        "按指定子风格 ID 驱动自动蒙版并应用非生成式配方到编辑器（默认先替换旧 style:* 基底节点，防重复堆叠并保留手工节点）。",
        {
            "type": "object",
            "properties": {
                "substyle_id": {
                    "type": "string",
                    "enum": list(substyle_names()),
                    "description": "子风格 ID",
                },
                "strength": {
                    "type": "number",
                    "minimum": 0.0,
                    "maximum": 1.5,
                    "default": 1.0,
                    "description": "整体力度 [0, 1.5]，默认 1.0",
                },
                "monochrome": {
                    "type": "boolean",
                    "description": "可选：强制黑白或彩色输出；省略使用子风格默认策略",
                },
                "bw_filter": {
                    "type": "string",
                    "enum": list(ALLOWED_BW_PRESETS),
                    "description": "可选黑白通道混合滤镜预设",
                },
                "defined_region_mask": MASK_SPEC_SCHEMA,
                "provider_dir": {
                    "type": "string",
                    "minLength": 1,
                    "description": "可选外部模型或手工蒙版目录路径",
                },
                "fallback_to_heuristic": {
                    "type": "boolean",
                    "default": True,
                    "description": "外部提供器缺失类别时是否回退启发式，默认 true",
                },
                "replace_existing_style": {
                    "type": "boolean",
                    "default": True,
                    "description": "是否先替换已有的 style:* 风格基底节点（默认 true）",
                },
            },
            "required": ["substyle_id"],
            "additionalProperties": False,
        },
        apply_substyle_tool,
        read_only=False,
        category="editing",
    )

    # ------------------------------------------------------------------
    # 导出（写文件，需显式确认）
    # ------------------------------------------------------------------
    def export_image(output_path: str, quality: int = 95, bit_depth: int = 8) -> dict[str, Any]:
        written = editor.export(output_path, quality=quality, bit_depth=bit_depth)
        absolute = Path(written).resolve()
        return {
            "output_path": str(absolute),
            "width": editor.original.width,
            "height": editor.original.height,
            "quality": quality,
            "bit_depth": bit_depth,
            "sha256": _sha256_file(absolute),
            "history_index": editor.history_index,
        }

    registry.register_tool(
        "export_image",
        "把当前编辑渲染结果导出为新成片文件（格式由后缀决定；不能覆盖原图；PNG/TIFF 可选 bit_depth=16 无损导出）。"
        "有外部写文件副作用，必须由宿主显式 confirmed=True 才执行；返回绝对路径、尺寸、质量、位深与 SHA-256。",
        {
            "type": "object",
            "properties": {
                "output_path": {
                    "type": "string",
                    "minLength": 1,
                    "description": "输出文件路径，后缀决定格式（jpg/png/webp/tif/bmp 等）",
                },
                "quality": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 100,
                    "default": 95,
                    "description": "JPEG / WebP 质量 1-100，默认 95",
                },
                "bit_depth": {
                    "type": "integer",
                    "enum": [8, 16],
                    "default": 8,
                    "description": "导出位深：8（默认）或 16（仅限 PNG/TIF/TIFF 无损格式）",
                },
            },
            "required": ["output_path"],
            "additionalProperties": False,
        },
        export_image,
        read_only=False,
        requires_confirmation=True,
        category="export",
    )


__all__ = ["register_editor_tools"]
