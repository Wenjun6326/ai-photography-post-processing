"""蒙版系统：不可变权重蒙版、手动/几何蒙版管理，以及自动识别的预留接口。"""

from .base import Mask, MaskDimensionError, MaskError, MaskIOError
from .mask_manager import BrushStroke, MaskManager
from .providers import MaskProvider, MaskSubject

__all__ = [
    "BrushStroke",
    "Mask",
    "MaskDimensionError",
    "MaskError",
    "MaskIOError",
    "MaskManager",
    "MaskProvider",
    "MaskSubject",
]
