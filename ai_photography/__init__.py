"""AI Photography Post-Processing — 真实照片，真实后期。

第一阶段（MVP）只提供真实可用的基础能力：

* 图片读取、格式转换和导出；
* 曝光、对比度、饱和度三个非生成式基础调整；
* 非破坏性处理流水线、撤销 / 重做历史和原始图片保护。

蒙版、图像分析、氛围光照效果、AI Agent 工具、内容守卫和 SQLite 工程管理尚未
实现，不会以空壳 API 的形式出现在公开导出中。详见 README 的路线图与扩展点。
"""

from .adjustments import (
    Adjustment,
    AdjustmentError,
    ContrastAdjustment,
    ExposureAdjustment,
    SaturationAdjustment,
    UnknownAdjustmentError,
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

__version__ = "0.1.0"

__all__ = [
    "Adjustment",
    "AdjustmentError",
    "AdjustmentNode",
    "ContrastAdjustment",
    "Editor",
    "EditorError",
    "ExposureAdjustment",
    "History",
    "HistoryEntry",
    "ImageData",
    "ImageIOError",
    "ImageLoadError",
    "ImageSaveError",
    "NodeNotFoundError",
    "Pipeline",
    "PipelineError",
    "SaturationAdjustment",
    "SourceOverwriteError",
    "UnknownAdjustmentError",
    "UnsupportedImageFormatError",
    "__version__",
    "adjustment_from_dict",
    "available_adjustments",
    "linear_to_srgb",
    "load_image",
    "register_adjustment",
    "save_image",
    "srgb_to_linear",
]
