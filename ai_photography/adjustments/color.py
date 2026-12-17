"""色彩调整：饱和度与白平衡（色温 / 色调）。

白平衡在线性光空间对 RGB 通道做增益调整，是传统非生成式色彩操作；不改变物体
结构、形状或纹理。HSL 位于 ``hsl.py``，曲线位于 ``curves.py``。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..core.colorspace import linear_to_srgb, srgb_to_linear
from .base import Adjustment, prepare_pixels, register_adjustment, validate_parameter

# Rec.709 亮度权重，用于在 sRGB 编码空间计算饱和度，以及白平衡增益归一化。
_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

# 白平衡通道增益强度（参数归一化到 [-1, 1] 时）
_WB_TEMPERATURE_STRENGTH = 0.25
_WB_TINT_STRENGTH = 0.20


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


@register_adjustment
@dataclass(frozen=True)
class WhiteBalanceAdjustment(Adjustment):
    """白平衡调整：同时控制色温与色调。

    在线性光空间为 RGB 通道乘上增益，并按 Rec.709 亮度权重归一化，避免明显改变
    整体明暗：

    * ``temperature > 0`` 画面偏暖（增加红、减少蓝）；``temperature < 0`` 偏冷；
    * ``tint > 0`` 画面偏洋红（增加红 / 蓝、减少绿）；``tint < 0`` 偏绿。

    这是近似、可解释的通道增益白平衡，不解析 RAW 拍摄时的真实色温元数据，
    也不做 ICC 色彩管理。

    Attributes:
        temperature: 色温偏移，范围 [-1, 1]，0 表示不变。
        tint: 色调（绿—洋红）偏移，范围 [-1, 1]，0 表示不变。
    """

    temperature: float = 0.0
    tint: float = 0.0

    type_name = "white_balance"
    display_name = "白平衡"
    effect_family = "color"
    MIN_VALUE = -1.0
    MAX_VALUE = 1.0

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "temperature",
            validate_parameter(
                "temperature", self.temperature, minimum=self.MIN_VALUE, maximum=self.MAX_VALUE
            ),
        )
        object.__setattr__(
            self,
            "tint",
            validate_parameter("tint", self.tint, minimum=self.MIN_VALUE, maximum=self.MAX_VALUE),
        )

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """在线性光空间应用归一化后的 RGB 通道增益。"""
        array = prepare_pixels(pixels)
        if self.temperature == 0.0 and self.tint == 0.0:
            return array.copy()

        temperature = self.temperature
        tint = self.tint
        red = (1.0 + _WB_TEMPERATURE_STRENGTH * temperature) * (1.0 + 0.10 * tint)
        green = 1.0 - _WB_TINT_STRENGTH * tint
        blue = (1.0 - _WB_TEMPERATURE_STRENGTH * temperature) * (1.0 + 0.10 * tint)

        # 按 Rec.709 亮度权重归一化，保持整体亮度近似不变。
        luminance = (
            float(_LUMA_WEIGHTS[0]) * red
            + float(_LUMA_WEIGHTS[1]) * green
            + float(_LUMA_WEIGHTS[2]) * blue
        )
        gains = np.array([red, green, blue], dtype=np.float32) / np.float32(luminance)

        linear = srgb_to_linear(array) * gains
        return linear_to_srgb(linear)
