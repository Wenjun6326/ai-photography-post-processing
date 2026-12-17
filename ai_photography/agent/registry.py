"""AI 工具调用的协议层：工具定义、注册表、调用解析与结构化结果。

这一层不绑定任何 LLM 提供商，也不发起网络请求；它提供：

* :class:`ToolSpec`：名称、描述、JSON Schema 参数、只读 / 需确认标记与处理函数；
* :class:`ToolCall` / :func:`parse_tool_calls`：解析 OpenAI / DeepSeek 兼容的
  ``tool_calls`` 载荷（``{"id","type":"function","function":{"name","arguments"}}``）
  或简化形式 ``{"name","arguments"}``；
* :class:`ToolRegistry`：注册、导出工具清单（中性 schema 与 OpenAI-compatible
  ``tools`` 数组）、校验参数、执行并返回 :class:`ToolResult`；
* :class:`ToolResult`：JSON 安全的结果 / 结构化错误，并可直接转换为 OpenAI
  兼容的 ``role="tool"`` 消息，供未来的 LLM 循环追加回对话。

安全与错误语义：

* 参数先按 JSON Schema 子集校验；校验失败、未知工具、需要确认但未确认、内容守卫
  拒绝、处理函数异常都以 ``ToolResult(ok=False, error=...)`` 结构化返回，不把异常
  直接抛给 LLM 循环（宿主可以据此让模型自我修正或向用户展示）。
* 参数 / 结果必须可严格 JSON 序列化（不允许 NaN / 无穷大）；不可序列化的结果
  视为工具执行错误。
* ``requires_confirmation=True`` 的工具（导出、删除工程等有外部副作用的操作）只有
  在宿主显式传入 ``confirmed=True`` 时才执行，避免模型自行决定写文件 / 删数据。
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from typing import Any

from ..protection.content_guard import ContentPolicyError
from .errors import (
    ToolCallError,
    ToolConfirmationRequiredError,
    ToolDefinitionError,
    ToolError,
    ToolErrorInfo,
    ToolExecutionError,
    ToolNotFoundError,
    ToolValidationError,
)
from .validation import validate_instance, validate_schema_definition

_TOOL_NAME_PATTERN = re.compile(r"^[a-z][a-z0-9_]{1,63}$")


def _normalize_json_mapping(value: Any, name: str, error_cls: type[Exception]) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise error_cls(f"{name} 必须是 JSON 对象。")
    try:
        normalized = json.loads(json.dumps(dict(value), ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError) as exc:
        raise error_cls(f"{name} 必须可严格 JSON 序列化：{exc}") from exc
    if not isinstance(normalized, dict):
        raise error_cls(f"{name} 序列化后必须是 JSON 对象。")
    return normalized


@dataclass(frozen=True)
class ToolSpec:
    """一个可被 Agent / LLM 调用的工具定义。

    Attributes:
        name: 工具名（小写字母开头，允许小写字母、数字、下划线，长度 2-64）。
        description: 给模型看的用途说明；应说明何时使用、约束与副作用。
        parameters: 顶层为 object 的 JSON Schema（受 ``validation`` 模块支持的子集）。
        handler: 以校验后的关键字参数调用的处理函数。
        read_only: 是否只读（不改变编辑器 / 文件 / 数据库 / 数据集）。
        requires_confirmation: 是否必须由宿主显式 ``confirmed=True`` 才能执行。
        category: 工具分类：analysis / editing / history / export / project / training 等。
    """

    name: str
    description: str
    parameters: dict[str, Any]
    handler: Callable[..., Any]
    read_only: bool = True
    requires_confirmation: bool = False
    category: str = "general"

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not _TOOL_NAME_PATTERN.fullmatch(self.name):
            raise ToolDefinitionError(
                "工具名必须匹配 ^[a-z][a-z0-9_]{1,63}$（小写字母开头，字母/数字/下划线，长度 2-64）。"
            )
        if not isinstance(self.description, str) or not self.description.strip():
            raise ToolDefinitionError(f"工具 {self.name!r} 必须提供非空描述。")
        if not isinstance(self.category, str) or not self.category.strip():
            raise ToolDefinitionError(f"工具 {self.name!r} 必须提供非空 category。")
        for flag_name in ("read_only", "requires_confirmation"):
            if not isinstance(getattr(self, flag_name), bool):
                raise ToolDefinitionError(f"工具 {self.name!r} 的 {flag_name} 必须是 bool。")
        if self.read_only and self.requires_confirmation:
            raise ToolDefinitionError(f"工具 {self.name!r} 是只读工具，不应要求确认。")
        if not callable(self.handler):
            raise ToolDefinitionError(f"工具 {self.name!r} 的 handler 必须可调用。")
        parameters = _normalize_json_mapping(
            self.parameters, f"工具 {self.name!r} 的 parameters", ToolDefinitionError
        )
        if parameters.get("type") != "object":
            raise ToolDefinitionError(f"工具 {self.name!r} 的 parameters 顶层 type 必须是 object。")
        try:
            validate_schema_definition(parameters, path=f"工具 {self.name!r} parameters")
        except ToolDefinitionError:
            raise
        object.__setattr__(self, "parameters", parameters)

    def to_schema(self) -> dict[str, Any]:
        """导出提供商中立的工具描述（含只读 / 确认 / 分类元数据）。"""
        return {
            "name": self.name,
            "description": self.description,
            "parameters": copy.deepcopy(self.parameters),
            "read_only": self.read_only,
            "requires_confirmation": self.requires_confirmation,
            "category": self.category,
        }

    def to_openai_tool(self) -> dict[str, Any]:
        """导出 OpenAI / DeepSeek 兼容的 ``tools`` 数组元素。"""
        return {
            "type": "function",
            "function": {
                "name": self.name,
                "description": self.description,
                "parameters": copy.deepcopy(self.parameters),
            },
        }


@dataclass(frozen=True)
class ToolCall:
    """一次工具调用请求。

    Attributes:
        name: 工具名。
        arguments: JSON 对象形式的参数（构造时做严格 JSON 规范化，元组 -> 列表）。
        id: 可选调用 id；OpenAI / DeepSeek tool_calls 使用它把 ``role="tool"`` 消息关联回来。
    """

    name: str
    arguments: dict[str, Any] = field(default_factory=dict)
    id: str | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.name, str) or not self.name.strip():
            raise ToolCallError("工具调用缺少非空 name。")
        if self.id is not None and (not isinstance(self.id, str) or not self.id.strip()):
            raise ToolCallError("工具调用 id 必须是非空字符串或 None。")
        if not isinstance(self.arguments, Mapping):
            raise ToolCallError(f"工具 {self.name!r} 的 arguments 必须是 JSON 对象。")
        normalized = _normalize_json_mapping(
            self.arguments, f"工具 {self.name!r} 的 arguments", ToolCallError
        )
        object.__setattr__(self, "arguments", normalized)

    def to_dict(self) -> dict[str, Any]:
        """导出简化调用格式（id / name / arguments）。"""
        return {
            "id": self.id,
            "name": self.name,
            "arguments": copy.deepcopy(self.arguments),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ToolCall":
        """解析 OpenAI / DeepSeek tool_call 或简化调用字典。

        OpenAI / DeepSeek 形式::

            {"id": "call_1", "type": "function",
             "function": {"name": "get_editor_state", "arguments": "{}"}}

        简化形式::

            {"name": "get_editor_state", "arguments": {}}

        ``function.arguments`` 可以是 JSON 字符串（标准）或直接是对象。

        Raises:
            ToolCallError: 结构不合法、arguments 不是合法 JSON 对象或缺少 name。
        """
        if not isinstance(data, Mapping):
            raise ToolCallError("工具调用必须是映射对象。")
        raw_id = data.get("id")
        if raw_id is not None and (not isinstance(raw_id, str) or not raw_id.strip()):
            raise ToolCallError("工具调用 id 必须是非空字符串或 None。")
        if "function" in data:
            call_type = data.get("type", "function")
            if call_type != "function":
                raise ToolCallError(f"不支持的工具调用 type：{call_type!r}（仅支持 'function'）。")
            function = data["function"]
            if not isinstance(function, Mapping):
                raise ToolCallError("工具调用的 function 字段必须是对象。")
            name = function.get("name")
            raw_arguments = function.get("arguments", {})
            context = "工具调用 function"
        elif "name" in data:
            name = data.get("name")
            raw_arguments = data.get("arguments", {})
            context = "工具调用"
        else:
            raise ToolCallError("工具调用缺少 name（或 function.name）。")
        if not isinstance(name, str) or not name.strip():
            raise ToolCallError("工具调用缺少非空 name。")
        arguments = _parse_arguments(raw_arguments, context=f"{context} {name!r}")
        return cls(name=name, arguments=arguments, id=raw_id)


def _parse_arguments(raw: Any, *, context: str) -> dict[str, Any]:
    if raw is None:
        return {}
    if isinstance(raw, str):
        if not raw.strip():
            return {}
        try:
            decoded = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise ToolCallError(f"{context} 的 arguments 不是合法 JSON：{exc}") from exc
        if not isinstance(decoded, Mapping):
            raise ToolCallError(f"{context} 的 arguments 必须是 JSON 对象。")
        return dict(decoded)
    if isinstance(raw, Mapping):
        return dict(raw)
    raise ToolCallError(f"{context} 的 arguments 必须是 JSON 对象或 JSON 字符串。")


def parse_tool_calls(payload: Any) -> tuple[ToolCall, ...]:
    """解析 LLM 返回的工具调用载荷。

    支持：

    * OpenAI / DeepSeek 风格的 ``tool_calls`` 列表；
    * 含 ``tool_calls`` 字段的聊天消息字典（如 ``{"role":"assistant","tool_calls":[...]}``）；
    * 单个工具调用字典（OpenAI 或简化形式）；
    * 空列表（返回空元组）。

    返回的调用在注册表中按出现顺序执行；重复的非空 ``id`` 会被拒绝。

    Raises:
        ToolCallError: 载荷结构不合法、arguments 不是 JSON 对象或 id 重复。
    """
    raw_list: Any
    if isinstance(payload, Mapping):
        if "tool_calls" in payload:
            raw_list = payload["tool_calls"]
            if raw_list is None:
                raise ToolCallError("tool_calls 不能为 None；没有工具调用时请传空列表。")
        elif "name" in payload or "function" in payload:
            return (ToolCall.from_dict(payload),)
        else:
            raise ToolCallError("工具调用载荷需要 tool_calls 列表或单个 name / function 调用对象。")
    elif isinstance(payload, (str, bytes)):
        raise ToolCallError("工具调用载荷必须是列表或对象，而不是字符串。")
    elif isinstance(payload, Sequence):
        raw_list = payload
    else:
        raise ToolCallError("工具调用载荷必须是列表或对象。")

    if isinstance(raw_list, (str, bytes)) or not isinstance(raw_list, Sequence):
        raise ToolCallError("tool_calls 必须是工具调用对象的列表。")
    calls: list[ToolCall] = []
    seen_ids: set[str] = set()
    for index, raw_call in enumerate(raw_list):
        if not isinstance(raw_call, Mapping):
            raise ToolCallError(f"tool_calls[{index}] 必须是对象。")
        call = ToolCall.from_dict(raw_call)
        if call.id is not None:
            if call.id in seen_ids:
                raise ToolCallError(f"工具调用 id 重复：{call.id!r}。")
            seen_ids.add(call.id)
        calls.append(call)
    return tuple(calls)


@dataclass(frozen=True)
class ToolResult:
    """一次工具执行的结构化结果（成功结果或结构化错误）。"""

    call_id: str | None
    tool: str
    ok: bool
    result: Any = None
    error: ToolErrorInfo | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.ok, bool):
            raise TypeError("ToolResult.ok 必须是 bool。")
        if self.ok and self.error is not None:
            raise ValueError("成功的 ToolResult 不能携带 error。")
        if not self.ok and self.error is None:
            raise ValueError("失败的 ToolResult 必须携带 error。")

    def to_dict(self) -> dict[str, Any]:
        """转换为 JSON 友好的字典。"""
        return {
            "call_id": self.call_id,
            "tool": self.tool,
            "ok": self.ok,
            "result": self.result,
            "error": None if self.error is None else self.error.to_dict(),
        }

    def to_content(self) -> str:
        """生成写入工具消息 content 的严格 JSON 字符串。"""
        payload = {
            "tool": self.tool,
            "ok": self.ok,
            "result": self.result,
            "error": None if self.error is None else self.error.to_dict(),
        }
        return json.dumps(payload, ensure_ascii=False, allow_nan=False)

    def to_openai_tool_message(self, *, call_id: str | None = None) -> dict[str, Any]:
        """转换为 OpenAI / DeepSeek 兼容的 ``role="tool"`` 消息。

        Args:
            call_id: 可覆盖调用 id；默认使用 ``self.call_id``。两者都缺失时使用空字符串，
                宿主应始终为 LLM 调用提供 id 以正确关联工具结果。
        """
        resolved_id = call_id if call_id is not None else (self.call_id or "")
        return {"role": "tool", "tool_call_id": resolved_id, "content": self.to_content()}


class ToolRegistry:
    """工具注册表：登记工具、导出 schema、校验参数并执行调用。

    同一注册表实例不是为并发写设计的；通常每个 Agent 会话 / 编辑器创建一个。
    调用错误以 :class:`ToolResult` 返回，不会让 LLM 循环因单个坏调用崩溃。
    """

    def __init__(self) -> None:
        self._specs: dict[str, ToolSpec] = {}

    # ------------------------------------------------------------------
    # 注册与描述
    # ------------------------------------------------------------------
    def register(self, spec: ToolSpec) -> ToolSpec:
        """登记一个 :class:`ToolSpec`；名称重复或类型错误时抛 ToolDefinitionError / TypeError。"""
        if not isinstance(spec, ToolSpec):
            raise TypeError("register 只接受 ToolSpec。")
        if spec.name in self._specs:
            raise ToolDefinitionError(f"工具名 {spec.name!r} 已注册，不能重复。")
        self._specs[spec.name] = spec
        return spec

    def register_tool(
        self,
        name: str,
        description: str,
        parameters: Mapping[str, Any],
        handler: Callable[..., Any],
        *,
        read_only: bool = True,
        requires_confirmation: bool = False,
        category: str = "general",
    ) -> ToolSpec:
        """便捷登记接口；参数含义同 :class:`ToolSpec`。"""
        return self.register(
            ToolSpec(
                name=name,
                description=description,
                parameters=dict(parameters),
                handler=handler,
                read_only=read_only,
                requires_confirmation=requires_confirmation,
                category=category,
            )
        )

    def get(self, name: str) -> ToolSpec:
        """按名称获取工具；不存在时抛 :class:`ToolNotFoundError`。"""
        spec = self._specs.get(name)
        if spec is None:
            raise ToolNotFoundError(
                f"未注册的工具 {name!r}；可用工具：{', '.join(self.names()) or '<无>'}。"
            )
        return spec

    def names(self) -> tuple[str, ...]:
        """按注册顺序返回工具名。"""
        return tuple(self._specs)

    def __contains__(self, name: object) -> bool:
        return name in self._specs

    @property
    def specs(self) -> tuple[ToolSpec, ...]:
        """全部 :class:`ToolSpec`（按注册顺序）。"""
        return tuple(self._specs.values())

    def schemas(self) -> list[dict[str, Any]]:
        """提供商中立的工具描述列表（含只读 / 确认 / 分类元数据）。"""
        return [spec.to_schema() for spec in self._specs.values()]

    def openai_tools(self) -> list[dict[str, Any]]:
        """OpenAI / DeepSeek 兼容的 ``tools`` 数组。"""
        return [spec.to_openai_tool() for spec in self._specs.values()]

    # ------------------------------------------------------------------
    # 执行
    # ------------------------------------------------------------------
    def execute(
        self,
        name: str,
        arguments: Mapping[str, Any] | None = None,
        *,
        confirmed: bool = False,
        call_id: str | None = None,
    ) -> ToolResult:
        """按名称 + 参数字典执行工具，返回结构化结果。

        Raises:
            TypeError: name 不是字符串、arguments 不是映射、confirmed 不是 bool。
        """
        if not isinstance(name, str):
            raise TypeError("工具名必须是字符串。")
        if arguments is None:
            arguments = {}
        if not isinstance(arguments, Mapping):
            raise TypeError("arguments 必须是映射对象或 None。")
        if not isinstance(confirmed, bool):
            raise TypeError("confirmed 必须是 bool。")
        if call_id is not None and (not isinstance(call_id, str) or not call_id.strip()):
            raise TypeError("call_id 必须是非空字符串或 None。")
        try:
            call = ToolCall(name=name, arguments=dict(arguments), id=call_id)
        except ToolCallError as exc:
            return self._failure(
                tool=name,
                call_id=call_id,
                error=ToolErrorInfo(code=exc.code, type=type(exc).__name__, message=str(exc)),
            )
        return self.execute_call(call, confirmed=confirmed)

    def execute_call(self, call: ToolCall, *, confirmed: bool = False) -> ToolResult:
        """执行一个 :class:`ToolCall`；校验 / 权限 / 异常都会变成失败结果。"""
        if not isinstance(call, ToolCall):
            raise TypeError("execute_call 只接受 ToolCall。")
        if not isinstance(confirmed, bool):
            raise TypeError("confirmed 必须是 bool。")
        spec = self._specs.get(call.name)
        if spec is None:
            return self._failure(
                tool=call.name,
                call_id=call.id,
                error=ToolErrorInfo(
                    code=ToolNotFoundError.code,
                    type="ToolNotFoundError",
                    message=(
                        f"未注册的工具 {call.name!r}；"
                        f"可用工具：{', '.join(self.names()) or '<无>'}。"
                    ),
                ),
            )

        arguments = self._prepare_arguments(call.arguments, spec.parameters)
        try:
            validate_instance(arguments, spec.parameters, path="arguments")
        except ToolValidationError as exc:
            return self._failure(
                tool=call.name,
                call_id=call.id,
                error=ToolErrorInfo(code=exc.code, type=type(exc).__name__, message=str(exc)),
            )

        if spec.requires_confirmation and not confirmed:
            message = (
                f"工具 {call.name!r} 会写入 / 删除外部文件或工程数据，需要宿主或用户显式确认"
                "（confirmed=True）后才能执行。"
            )
            return self._failure(
                tool=call.name,
                call_id=call.id,
                error=ToolErrorInfo(
                    code=ToolConfirmationRequiredError.code,
                    type="ToolConfirmationRequiredError",
                    message=message,
                ),
            )

        try:
            raw_result = spec.handler(**arguments)
        except ToolError as exc:
            return self._failure(
                tool=call.name,
                call_id=call.id,
                error=ToolErrorInfo(code=exc.code, type=type(exc).__name__, message=str(exc)),
            )
        except ContentPolicyError as exc:
            return self._failure(
                tool=call.name,
                call_id=call.id,
                error=ToolErrorInfo(
                    code="content_policy_denied",
                    type="ContentPolicyError",
                    message=str(exc),
                ),
            )
        except Exception as exc:  # 工具执行应把异常转成结构化错误，供 Agent 修正 / 报告
            return self._failure(
                tool=call.name,
                call_id=call.id,
                error=ToolErrorInfo(
                    code=ToolExecutionError.code,
                    type=type(exc).__name__,
                    message=str(exc) or type(exc).__name__,
                ),
            )

        try:
            normalized_result = json.loads(
                json.dumps(raw_result, ensure_ascii=False, allow_nan=False)
            )
        except (TypeError, ValueError) as exc:
            return self._failure(
                tool=call.name,
                call_id=call.id,
                error=ToolErrorInfo(
                    code=ToolExecutionError.code,
                    type="ToolExecutionError",
                    message=f"工具 {call.name!r} 的返回值必须可严格 JSON 序列化：{exc}",
                ),
            )
        return ToolResult(
            call_id=call.id, tool=call.name, ok=True, result=normalized_result, error=None
        )

    def execute_many(
        self, calls: Sequence[ToolCall], *, confirmed: bool = False
    ) -> tuple[ToolResult, ...]:
        """按顺序执行多个 :class:`ToolCall`（不因单个失败而中止）。"""
        if isinstance(calls, (str, bytes)) or not isinstance(calls, Sequence):
            raise TypeError("calls 必须是 ToolCall 序列。")
        if not isinstance(confirmed, bool):
            raise TypeError("confirmed 必须是 bool。")
        results: list[ToolResult] = []
        for call in calls:
            if not isinstance(call, ToolCall):
                raise TypeError("execute_many 只接受 ToolCall 序列。")
            results.append(self.execute_call(call, confirmed=confirmed))
        return tuple(results)

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------
    @staticmethod
    def _failure(*, tool: str, call_id: str | None, error: ToolErrorInfo) -> ToolResult:
        return ToolResult(call_id=call_id, tool=tool, ok=False, result=None, error=error)

    @staticmethod
    def _prepare_arguments(
        arguments: Mapping[str, Any], schema: Mapping[str, Any]
    ) -> dict[str, Any]:
        """可选字段的顶层 null 视为省略；必填字段与嵌套 null 仍由 schema 校验拒绝。"""
        prepared = dict(arguments)
        properties = schema.get("properties", {})
        required = set(schema.get("required", []))
        for key, value in arguments.items():
            if value is None and key in properties and key not in required:
                prepared.pop(key, None)
        return prepared


__all__ = [
    "ToolCall",
    "ToolRegistry",
    "ToolResult",
    "ToolSpec",
    "parse_tool_calls",
]
