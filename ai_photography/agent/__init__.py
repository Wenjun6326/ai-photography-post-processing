"""AI Agent 工具调用接口（不接入 LLM、不做审美学习）。

这一层让未来的 LLM / Agent 以受控方式调用本项目的非生成式后期能力：

* :class:`AgentToolbox`：绑定 Editor（可选 ProjectManager / TrainingDataset），
  暴露 ``openai_tools()``（OpenAI-compatible 工具清单）、``execute...`` 与
  ``handle_tool_calls()``；
* :class:`ToolRegistry` / :class:`ToolSpec` / :class:`ToolCall` / :class:`ToolResult`：
  工具定义、JSON Schema 参数校验、结构化结果与错误；
* :func:`parse_tool_calls`：解析 OpenAI / DeepSeek 兼容的 tool_calls 载荷；
* :func:`operation_catalog` / :func:`build_adjustment` / :func:`build_mask_spec`：
  调整参数与蒙版 JSON 描述。

当前不包含：LLM 客户端、对话循环、自动工具选择、审美学习或任何训练代码。
"""

from .catalog import (
    MASK_SPEC_SCHEMA,
    OperationSpec,
    build_adjustment,
    build_mask_spec,
    mask_kinds_catalog,
    operation_catalog,
)
from .errors import (
    AgentError,
    ToolCallError,
    ToolConfirmationRequiredError,
    ToolDefinitionError,
    ToolError,
    ToolErrorInfo,
    ToolExecutionError,
    ToolNotFoundError,
    ToolValidationError,
)
from .registry import (
    ToolCall,
    ToolRegistry,
    ToolResult,
    ToolSpec,
    parse_tool_calls,
)
from .toolbox import AgentToolbox
from .validation import validate_instance, validate_schema_definition

__all__ = [
    "AgentError",
    "AgentToolbox",
    "MASK_SPEC_SCHEMA",
    "OperationSpec",
    "ToolCall",
    "ToolCallError",
    "ToolConfirmationRequiredError",
    "ToolDefinitionError",
    "ToolError",
    "ToolErrorInfo",
    "ToolExecutionError",
    "ToolNotFoundError",
    "ToolRegistry",
    "ToolResult",
    "ToolSpec",
    "ToolValidationError",
    "build_adjustment",
    "build_mask_spec",
    "mask_kinds_catalog",
    "operation_catalog",
    "parse_tool_calls",
    "validate_instance",
    "validate_schema_definition",
]
