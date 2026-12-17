"""蒙版数据结构与蒙版相关异常。

蒙版是一张与图像等宽高的单通道权重图：

* 形状 ``(H, W)``，float32，只读；
* 数值范围 ``[0, 1]``：``0`` 表示该像素完全不应用调整，``1`` 表示完全应用；
* 中间值用于羽化和渐变过渡；
* 蒙版只限制调整的作用范围，不携带也不重绘任何图像内容。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np


class MaskError(Exception):
    """蒙版相关错误的基类。"""


class MaskDimensionError(MaskError, ValueError):
    """蒙版尺寸与目标图像不一致。"""


class MaskIOError(MaskError):
    """蒙版文件读取或保存失败。"""


@dataclass(frozen=True, eq=False)
class Mask:
    """不可变的单通道蒙版权重图。

    Attributes:
        weights: 形状 ``(H, W)`` 的 float32 数组，数值范围 ``[0, 1]``。
        name: 可选的人类可读名称（例如 "天空渐变"），用于描述与历史记录。

    构造时会复制传入数组并设置只读标志；之后无法通过公开属性改写蒙版内容。
    """

    weights: np.ndarray
    name: str = ""

    def __post_init__(self) -> None:
        weights = np.array(self.weights, dtype=np.float32, copy=True, order="C")
        if weights.ndim != 2:
            raise ValueError(
                f"蒙版权重必须是二维数组 (H, W)，当前形状为 {weights.shape!r}。"
            )
        if weights.shape[0] == 0 or weights.shape[1] == 0:
            raise ValueError("蒙版宽高必须大于 0。")
        if not np.isfinite(weights).all():
            raise ValueError("蒙版权重包含 NaN 或无穷大值。")
        if float(weights.min()) < -1e-6 or float(weights.max()) > 1.0 + 1e-6:
            raise ValueError("蒙版权重必须在 [0, 1] 范围内。")
        weights = np.clip(weights, 0.0, 1.0)
        weights.setflags(write=False)
        object.__setattr__(self, "weights", weights)
        if not isinstance(self.name, str):
            raise TypeError("蒙版 name 必须是字符串。")

    @property
    def width(self) -> int:
        """蒙版宽度（像素）。"""
        return int(self.weights.shape[1])

    @property
    def height(self) -> int:
        """蒙版高度（像素）。"""
        return int(self.weights.shape[0])

    def summary(self) -> dict[str, Any]:
        """返回不含像素数据的蒙版摘要，供日志、历史描述和后续工程保存使用。"""
        return {
            "name": self.name,
            "width": self.width,
            "height": self.height,
            "coverage": float(self.weights.mean()),
        }

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Mask):
            return NotImplemented
        if self is other:
            return True
        return (
            self.name == other.name
            and self.width == other.width
            and self.height == other.height
            and bool(np.array_equal(self.weights, other.weights))
        )
