"""蒙版系统：权重蒙版、手动 / 几何蒙版、启发式蒙版与外部模型蒙版接入。"""

from __future__ import annotations

import importlib
from typing import Any

_EXPORTS: dict[str, str] = {
    "BrushStroke": ".mask_manager",
    "DirectoryMaskProvider": ".directory",
    "HeuristicMaskProvider": ".heuristic",
    "Mask": ".base",
    "MaskDimensionError": ".base",
    "MaskError": ".base",
    "MaskIOError": ".base",
    "MaskManager": ".mask_manager",
    "MaskProvider": ".providers",
    "MaskSubject": ".providers",
    "is_monochrome_image": ".heuristic",
    "is_monochrome_pixels": ".heuristic",
}

_SUBMODULES: tuple[str, ...] = ("base", "directory", "heuristic", "mask_manager", "providers")

__all__ = sorted(_EXPORTS)


def __getattr__(name: str) -> Any:
    module_name = _EXPORTS.get(name)
    if module_name is not None:
        value = getattr(importlib.import_module(module_name, __name__), name)
        globals()[name] = value
        return value
    if name in _SUBMODULES:
        try:
            module = importlib.import_module(f".{name}", __name__)
        except ImportError as exc:
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from exc
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_EXPORTS) | set(_SUBMODULES))
