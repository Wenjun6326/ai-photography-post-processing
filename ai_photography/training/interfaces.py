"""面向未来训练模型的编辑建议接口（预留，当前没有内置模型实现）。

未来如果训练"看照片给出后期参数建议"的模型，可以让模型实现
:class:`AdjustmentRecommender`：输入只读图像与可选的基础分析，输出若干
:class:`AdjustmentProposal`（只包含非生成式的 Adjustment / 蒙版与置信度、理由）。

模型只输出"调用哪些编辑工具、用什么参数"，不直接生成或修改像素；最终仍由
Editor / Pipeline 执行、由内容保护策略审查。当前阶段只定义协议与数据结构，
不包含任何推荐模型、训练循环或自动应用逻辑。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from ..adjustments.base import Adjustment, AdjustmentError, validate_parameter
from ..masks.base import Mask

if TYPE_CHECKING:
    from ..analysis.image_analyzer import ImageAnalysis
    from ..core.image import ImageData


@dataclass(frozen=True)
class AdjustmentProposal:
    """一条模型 / 规则给出的非生成式编辑建议。

    Attributes:
        adjustment: 建议的调整或效果对象（不可变）；最终仍由 Editor 执行。
        mask: 可选局部蒙版；必须与目标图像等尺寸。
        confidence: 置信度，范围 [0,1]。
        reason: 可选的人类可读理由。
    """

    adjustment: Adjustment
    mask: Mask | None = None
    confidence: float = 1.0
    reason: str = ""

    def __post_init__(self) -> None:
        if not isinstance(self.adjustment, Adjustment):
            raise AdjustmentError("AdjustmentProposal.adjustment 必须是 Adjustment 实例。")
        if self.mask is not None and not isinstance(self.mask, Mask):
            raise AdjustmentError("AdjustmentProposal.mask 必须是 Mask 或 None。")
        object.__setattr__(
            self,
            "confidence",
            validate_parameter("confidence", self.confidence, minimum=0.0, maximum=1.0),
        )
        if not isinstance(self.reason, str):
            raise AdjustmentError("AdjustmentProposal.reason 必须是字符串。")


@runtime_checkable
class AdjustmentRecommender(Protocol):
    """未来可训练的参数建议模型接口（预留，当前没有内置实现）。"""

    name: str

    def recommend(
        self,
        image: "ImageData",
        analysis: "ImageAnalysis | None" = None,
    ) -> Sequence[AdjustmentProposal]:
        """针对只读图像给出非生成式编辑建议（不直接修改图像）。"""
        ...
