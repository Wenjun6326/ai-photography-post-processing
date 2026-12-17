"""Agent 工具集：把编辑、分析、历史、导出、工程与训练记录工具绑定到一个编辑器。

典型用法（不包含任何 LLM 调用）::

    toolbox = AgentToolbox(Editor(photo), project_manager=manager, dataset=dataset)
    tools = toolbox.openai_tools()            # 传给 OpenAI / DeepSeek 兼容客户端

    # 假设这是 LLM 响应里的 tool_calls（未来接入真实 LLM 时得到）
    llm_tool_calls = [
        {"id": "call_1", "type": "function",
         "function": {"name": "add_adjustment",
                      "arguments": "{\\"type\\": \\"exposure\\", \\"params\\": {\\"exposure_ev\\": 0.3}}"}},
    ]
    calls = parse_tool_calls(llm_tool_calls)
    results = toolbox.execute_calls(calls)
    tool_messages = [result.to_openai_tool_message() for result in results]

需要宿主 / 用户确认的操作（导出、删除工程）必须通过 ``confirmed=True`` 执行；否则返回
``confirmation_required`` 错误结果，不会写文件或删数据。

``AgentToolbox`` 本身不调用 LLM、不选择工具、不做审美学习；它只提供“模型选好工具后”
的可靠执行、校验、错误结构化、确认门控与结果回填能力。

工具集绑定到构造时的 ``editor`` 与 ``project_manager``：若通过
``ProjectManager.load_editor`` 加载了另一个工程，请用新的 Editor 创建一个新的
``AgentToolbox``；当前工具箱不会自动切换编辑器。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from typing import Any

from ..analysis.image_analyzer import ImageAnalyzer
from ..core.editor import Editor
from ..storage.project_manager import ProjectManager
from ..training.dataset import TrainingDataset
from .editor_tools import register_editor_tools
from .project_tools import register_project_tools, register_training_tools
from .registry import (
    ToolCall,
    ToolRegistry,
    ToolResult,
    parse_tool_calls,
)


class AgentToolbox:
    """绑定到一个 :class:`~ai_photography.core.editor.Editor` 的工具调用会话。

    Args:
        editor: 工具操作的目标编辑器（编辑 / 撤销 / 导出都作用于它）。
        analyzer: 可选 :class:`ImageAnalyzer`；默认使用内置分析器（可注入带
            ``AnalysisProvider`` 的分析器，让 ``analyze_image`` 同时返回模型输出）。
        project_manager: 可选 :class:`ProjectManager`；提供时注册工程工具。
        dataset: 可选 :class:`TrainingDataset`；提供时注册 ``record_training_sample``
            （只记录数据，不训练模型）。
    """

    def __init__(
        self,
        editor: Editor,
        *,
        analyzer: ImageAnalyzer | None = None,
        project_manager: ProjectManager | None = None,
        dataset: TrainingDataset | None = None,
    ) -> None:
        if not isinstance(editor, Editor):
            raise TypeError("AgentToolbox 需要 Editor。")
        if analyzer is not None and not isinstance(analyzer, ImageAnalyzer):
            raise TypeError("analyzer 必须是 ImageAnalyzer 或 None。")
        if project_manager is not None and not isinstance(project_manager, ProjectManager):
            raise TypeError("project_manager 必须是 ProjectManager 或 None。")
        if dataset is not None and not isinstance(dataset, TrainingDataset):
            raise TypeError("dataset 必须是 TrainingDataset 或 None。")
        self._editor = editor
        self._analyzer = analyzer if analyzer is not None else ImageAnalyzer()
        self._project_manager = project_manager
        self._dataset = dataset
        self._registry = ToolRegistry()
        register_editor_tools(self._registry, editor, self._analyzer)
        if project_manager is not None:
            register_project_tools(self._registry, editor, project_manager)
        if dataset is not None:
            register_training_tools(self._registry, editor, dataset)

    # ------------------------------------------------------------------
    # 只读属性
    # ------------------------------------------------------------------
    @property
    def editor(self) -> Editor:
        """工具操作的目标编辑器。"""
        return self._editor

    @property
    def analyzer(self) -> ImageAnalyzer:
        """``analyze_image`` 使用的分析器。"""
        return self._analyzer

    @property
    def registry(self) -> ToolRegistry:
        """底层 :class:`ToolRegistry`（可用于注册自定义工具）。"""
        return self._registry

    @property
    def project_manager(self) -> ProjectManager | None:
        """已配置的工程管理器；未配置时为 None。"""
        return self._project_manager

    @property
    def dataset(self) -> TrainingDataset | None:
        """已配置的训练数据集记录器；未配置时为 None。"""
        return self._dataset

    def tool_names(self) -> tuple[str, ...]:
        """当前可用工具名（按注册顺序）。"""
        return self._registry.names()

    def tool_schemas(self) -> list[dict[str, Any]]:
        """提供商中立的工具描述（含 read_only / requires_confirmation / category）。"""
        return self._registry.schemas()

    def openai_tools(self) -> list[dict[str, Any]]:
        """OpenAI / DeepSeek 兼容的 ``tools`` 数组，可直接传给函数调用 API。"""
        return self._registry.openai_tools()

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
        """按工具名 + 参数映射执行；校验 / 守卫 / 执行错误以失败结果返回。"""
        return self._registry.execute(
            name, arguments, confirmed=confirmed, call_id=call_id
        )

    def execute_call(self, call: ToolCall, *, confirmed: bool = False) -> ToolResult:
        """执行一个已解析的 :class:`ToolCall`。"""
        return self._registry.execute_call(call, confirmed=confirmed)

    def execute_calls(
        self, calls: Sequence[ToolCall], *, confirmed: bool = False
    ) -> tuple[ToolResult, ...]:
        """按顺序执行多个 :class:`ToolCall`；单个失败不会中止其余调用。"""
        return self._registry.execute_many(calls, confirmed=confirmed)

    def handle_tool_calls(
        self, payload: Any, *, confirmed: bool = False
    ) -> tuple[ToolResult, ...]:
        """解析 LLM 返回的 ``tool_calls`` 载荷并执行（不调用 LLM）。

        Args:
            payload: OpenAI / DeepSeek 的 ``tool_calls`` 列表、含 ``tool_calls`` 的
                消息字典、单个调用字典或空列表。
            confirmed: 是否已获得宿主 / 用户对所有需要确认工具的授权。

        Returns:
            与调用顺序对应的结果元组；工具级错误在结果中，不抛异常。

        Raises:
            ToolCallError: 工具调用载荷结构损坏、参数不是 JSON 对象或调用 id 重复。
        """
        calls = parse_tool_calls(payload)
        return self._registry.execute_many(calls, confirmed=confirmed)


__all__ = ["AgentToolbox"]
