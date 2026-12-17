"""可插拔分析提供器接口（为未来本地模型预留）。

当前阶段的内置分析全部是传统、可解释的 CPU 统计指标，**没有内置任何模型**。
未来计划训练的模型——例如审美评分、场景 / 光照分类、曝光建议、主体质量评估——
可以实现 :class:`AnalysisProvider` 接口，通过 ``ImageAnalyzer(providers=[...])``
注入，结果会合并到分析报告的 ``providers`` 字段中。

约定：

* 提供器只做分析，返回可 JSON 序列化的映射；不得修改输入图像，不得生成或重绘像素；
* 提供器名称必须是非空字符串，用于在报告中区分结果；
* 模型权重、训练代码和训练流程不在当前阶段内；详见 README 的训练预留说明。
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Mapping, Protocol, runtime_checkable

if TYPE_CHECKING:
    from ..core.image import ImageData


@runtime_checkable
class AnalysisProvider(Protocol):
    """分析模型 / 规则模块的统一接口（预留，当前没有内置实现）。"""

    name: str

    def analyze(self, image: "ImageData") -> Mapping[str, Any]:
        """分析只读图像并返回可 JSON 序列化的结果。

        Args:
            image: 只读输入图像。

        Returns:
            可 JSON 序列化的映射（例如 ``{"aesthetic_score": 0.78, "scene": "landscape"}``）。

        Raises:
            Exception: 提供器执行失败时由分析器包装为 ``AnalysisError``。
        """
        ...
