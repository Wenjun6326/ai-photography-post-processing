"""蒙版系统：权重蒙版、手动 / 几何蒙版、启发式蒙版与外部模型蒙版接入。"""

from .base import Mask, MaskDimensionError, MaskError, MaskIOError
from .directory import DirectoryMaskProvider
from .heuristic import (
    HeuristicMaskProvider,
    is_monochrome_image,
    is_monochrome_pixels,
)
from .mask_manager import BrushStroke, MaskManager
from .providers import MaskProvider, MaskSubject

__all__ = [
    "BrushStroke",
    "DirectoryMaskProvider",
    "HeuristicMaskProvider",
    "Mask",
    "MaskDimensionError",
    "MaskError",
    "MaskIOError",
    "MaskManager",
    "MaskProvider",
    "MaskSubject",
    "is_monochrome_image",
    "is_monochrome_pixels",
]
