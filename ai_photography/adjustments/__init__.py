"""已实现的非破坏性调整操作。

当前阶段包含曝光、对比度和饱和度。导入本包即完成调整类型注册。
"""

from .base import (
    Adjustment,
    AdjustmentError,
    UnknownAdjustmentError,
    adjustment_from_dict,
    available_adjustments,
    register_adjustment,
)
from .color import SaturationAdjustment
from .exposure import ContrastAdjustment, ExposureAdjustment

__all__ = [
    "Adjustment",
    "AdjustmentError",
    "ContrastAdjustment",
    "ExposureAdjustment",
    "SaturationAdjustment",
    "UnknownAdjustmentError",
    "adjustment_from_dict",
    "available_adjustments",
    "register_adjustment",
]
