"""已实现的非破坏性调整操作。

当前包含：曝光、对比度、高光与阴影、白平衡（色温/色调）、饱和度、自然饱和度
（OKLab 感知彩度 / 记忆色保护）、RGB/通道曲线、HSL。导入本包即完成调整类型注册。
"""

from .base import (
    Adjustment,
    AdjustmentError,
    UnknownAdjustmentError,
    adjustment_from_dict,
    available_adjustments,
    available_effects,
    is_registered_operation,
    register_adjustment,
    registered_adjustment_class,
)
from .color import SaturationAdjustment, WhiteBalanceAdjustment
from .curves import CurvesAdjustment
from .exposure import (
    ContrastAdjustment,
    ExposureAdjustment,
    HighlightsShadowsAdjustment,
)
from .hsl import HSLAdjustment
from .vibrance import VibranceAdjustment

__all__ = [
    "Adjustment",
    "AdjustmentError",
    "ContrastAdjustment",
    "CurvesAdjustment",
    "ExposureAdjustment",
    "HighlightsShadowsAdjustment",
    "HSLAdjustment",
    "SaturationAdjustment",
    "UnknownAdjustmentError",
    "VibranceAdjustment",
    "WhiteBalanceAdjustment",
    "adjustment_from_dict",
    "available_adjustments",
    "available_effects",
    "is_registered_operation",
    "register_adjustment",
    "registered_adjustment_class",
]
