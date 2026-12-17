"""AI 工具调用层的异常与结构化错误信息。"""

from __future__ import annotations

from dataclasses import dataclass


class AgentError(Exception):
    """AI 工具调用层错误基类。"""

    code = "agent_error"

    def __init__(self, message: str, *, code: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        if code is not None:
            self.code = code


class ToolError(AgentError):
    """工具定义 / 调用相关错误基类。"""

    code = "tool_error"


class ToolDefinitionError(ToolError):
    """工具定义不合法（注册阶段的编程错误）。"""

    code = "invalid_tool_definition"


class ToolNotFoundError(ToolError):
    """调用了未注册的工具。"""

    code = "tool_not_found"


class ToolValidationError(ToolError):
    """工具参数或结构化描述不合法。"""

    code = "invalid_arguments"


class ToolCallError(ToolError):
    """LLM 返回的工具调用载荷不合法（名称 / 参数不是合法 JSON 对象等）。"""

    code = "invalid_tool_call"


class ToolConfirmationRequiredError(ToolError):
    """工具需要宿主 / 用户显式确认后才能执行。"""

    code = "confirmation_required"


class ToolExecutionError(ToolError):
    """工具执行失败。"""

    code = "execution_error"


@dataclass(frozen=True)
class ToolErrorInfo:
    """可 JSON 序列化的结构化错误，供工具结果返回给 Agent / LLM。"""

    code: str
    type: str
    message: str

    def to_dict(self) -> dict[str, str]:
        return {"code": self.code, "type": self.type, "message": self.message}
