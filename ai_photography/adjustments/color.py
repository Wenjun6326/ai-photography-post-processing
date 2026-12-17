"""色彩调整：饱和度。

白平衡、色温、色调、HSL、曲线等操作计划在后续阶段加入，当前不提供占位实现。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .base import Adjustment, prepare_pixels, register_adjustment, validate_parameter

# Rec.709 亮度权重，用于在 sRGB 编码空间计算饱和度。
_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


@register_adjustment
@dataclass(frozen=True)
class SaturationAdjustment(Adjustment):
    """饱和度调整。

    按 ``luma + (rgb - luma) * (1 + amount)`` 调整颜色偏离亮度的程度：

    * ``amount = 0``：不变；
    * ``amount > 0``：颜色更浓；
    * ``amount = -1``：完全去色（灰度）。

    亮度按 sRGB 编码值的 Rec.709 加权和计算，这是传统非生成式色彩调整，
    不改变物体结构。

    Attributes:
        amount: 饱和度增量，范围 [-1, 1]，0 表示不变。
    """

    amount: float = 0.0

    type_name = "saturation"
    display_name = "饱和度"
    effect_family = "color"
    MIN_AMOUNT = -1.0
    MAX_AMOUNT = 1.0

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "amount",
            validate_parameter(
                "amount", self.amount, minimum=self.MIN_AMOUNT, maximum=self.MAX_AMOUNT
            ),
        )

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """围绕每个像素的亮度缩放 RGB 偏差；负值截断为 0，保留高光余量。"""
        array = prepare_pixels(pixels)
        if self.amount == 0.0:
            return array.copy()
        luma = (array @ _LUMA_WEIGHTS)[:, :, np.newaxis]
        factor = np.float32(1.0 + self.amount)
        adjusted = luma + (array - luma) * factor
        return np.maximum(adjusted, np.float32(0.0)).astype(np.float32, copy=False)
