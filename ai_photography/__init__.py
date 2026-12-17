"""AI Photography Post-Processing — 真实照片，真实后期。

当前版本（第二阶段）提供真实可用的基础能力：

* 图片读取、格式转换、导出与原始图片保护；
* 曝光、对比度、高光与阴影、白平衡（色温/色调）、饱和度、RGB/通道曲线、HSL；
* 手动 / 几何蒙版（矩形、线性渐变、径向渐变、多边形、画笔）与局部调整；
* 非破坏性处理流水线、撤销 / 重做历史；
* 自动主体识别的预留接口（当前不内置任何识别模型）。

尚未实现：基础图像分析、氛围与光照效果、完整内容守卫、SQLite 工程管理、
AI Agent 工具层、审美学习。详见 README。
"""

from .adjustments import (
    Adjustment,
    AdjustmentError,
    ContrastAdjustment,
    CurvesAdjustment,
    ExposureAdjustment,
    HighlightsShadowsAdjustment,
    HSLAdjustment,
    SaturationAdjustment,
    UnknownAdjustmentError,
    WhiteBalanceAdjustment,
    adjustment_from_dict,
    available_adjustments,
    register_adjustment,
)
from .core import (
    AdjustmentNode,
    Editor,
    EditorError,
    History,
    HistoryEntry,
    ImageData,
    ImageIOError,
    ImageLoadError,
    ImageSaveError,
    NodeNotFoundError,
    Pipeline,
    PipelineError,
    SourceOverwriteError,
    UnsupportedImageFormatError,
    linear_to_srgb,
    load_image,
    save_image,
    srgb_to_linear,
)
from .masks import (
    BrushStroke,
    Mask,
    MaskDimensionError,
    MaskError,
    MaskIOError,
    MaskManager,
    MaskProvider,
    MaskSubject,
)

__version__ = "0.2.0"

__all__ = [
    "Adjustment",
    "AdjustmentError",
    "AdjustmentNode",
    "BrushStroke",
    "ContrastAdjustment",
    "CurvesAdjustment",
    "Editor",
    "EditorError",
    "ExposureAdjustment",
    "HighlightsShadowsAdjustment",
    "History",
    "HistoryEntry",
    "HSLAdjustment",
    "ImageData",
    "ImageIOError",
    "ImageLoadError",
    "ImageSaveError",
    "Mask",
    "MaskDimensionError",
    "MaskError",
    "MaskIOError",
    "MaskManager",
    "MaskProvider",
    "MaskSubject",
    "NodeNotFoundError",
    "Pipeline",
    "PipelineError",
    "SaturationAdjustment",
    "SourceOverwriteError",
    "UnknownAdjustmentError",
    "UnsupportedImageFormatError",
    "WhiteBalanceAdjustment",
    "__version__",
    "adjustment_from_dict",
    "available_adjustments",
    "linear_to_srgb",
    "load_image",
    "register_adjustment",
    "save_image",
    "srgb_to_linear",
]
