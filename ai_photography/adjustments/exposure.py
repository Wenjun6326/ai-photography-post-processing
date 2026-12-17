"""明暗调整：曝光、对比度、高光与阴影。"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..core.colorspace import linear_to_srgb, srgb_to_linear
from .base import (
    Adjustment,
    prepare_pixels,
    register_adjustment,
    validate_parameter,
)

# Rec.709 亮度权重，用于高光 / 阴影的平滑亮度分区。
_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

# 高光与阴影强度（参数归一化到 [-1, 1] 时）
_HIGHLIGHT_STRENGTH = 0.45
_SHADOW_STRENGTH = 0.22
_HIGHLIGHT_START = 0.55
_SHADOW_END = 0.50


def _smoothstep(values: np.ndarray) -> np.ndarray:
    """三次平滑阶跃，输入应已裁剪到 [0, 1]。"""
    return (values * values * (3.0 - 2.0 * values)).astype(np.float32, copy=False)


@register_adjustment
@dataclass(frozen=True)
class ExposureAdjustment(Adjustment):
    """曝光调整，以 EV（档）为单位在线性光空间缩放。

    ``exposure_ev = +1.0`` 使线性光强度翻倍，``-1.0`` 减半。在线性光空间计算
    比直接在 sRGB 编码值上加减更接近真实曝光变化。调整结果保留高光余量
    （可能大于 1.0），由流水线在最终输出时统一裁剪。

    Attributes:
        exposure_ev: 曝光补偿，范围 [-10, 10]，0 表示不变。
    """

    exposure_ev: float = 0.0

    type_name = "exposure"
    display_name = "曝光"
    effect_family = "tone"
    MIN_EV = -10.0
    MAX_EV = 10.0

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "exposure_ev",
            validate_parameter(
                "exposure_ev", self.exposure_ev, minimum=self.MIN_EV, maximum=self.MAX_EV
            ),
        )

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """在线性光空间乘以 ``2 ** exposure_ev``，再编码回扩展 sRGB。"""
        array = prepare_pixels(pixels)
        if self.exposure_ev == 0.0:
            return array.copy()
        linear = srgb_to_linear(array)
        adjusted = linear * np.float32(2.0**self.exposure_ev)
        return linear_to_srgb(adjusted)


@register_adjustment
@dataclass(frozen=True)
class ContrastAdjustment(Adjustment):
    """对比度调整，以 sRGB 中灰 0.5 为支点缩放编码值。

    对比度系数为 ``1 + amount``：

    * ``amount = 0``：不变；
    * ``amount > 0``：远离中灰的像素被拉开，对比度增强；
    * ``amount = -1``：所有像素变为中灰 0.5。

    对比度是全局色调调整，它改变像素的明暗分布，但不改变物体的形状、位置
    或纹理，属于允许的后期操作。

    Attributes:
        amount: 对比度增量，范围 [-1, 1]，0 表示不变。
    """

    amount: float = 0.0

    type_name = "contrast"
    display_name = "对比度"
    effect_family = "tone"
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
        """围绕 0.5 缩放 sRGB 编码值，负值截断为 0，保留高光余量。"""
        array = prepare_pixels(pixels)
        if self.amount == 0.0:
            return array.copy()
        factor = np.float32(1.0 + self.amount)
        adjusted = (array - np.float32(0.5)) * factor + np.float32(0.5)
        return np.maximum(adjusted, np.float32(0.0)).astype(np.float32, copy=False)


@register_adjustment
@dataclass(frozen=True)
class HighlightsShadowsAdjustment(Adjustment):
    """高光与阴影调整：按平滑亮度权重分别作用于亮部与暗部。

    * ``highlights < 0`` 压暗 / 找回高光，``highlights > 0`` 提亮高光；
    * ``shadows > 0`` 提亮阴影，``shadows < 0`` 压暗阴影。

    高光权重从亮度 0.55 平滑增加到 1.0，阴影权重在亮度 0 处最大并平滑衰减到
    0.5。高光通过乘性系数调整，因此可作用于曝光后仍大于 1.0 的高光余量；
    阴影通过加性补偿提亮或压暗。该操作是传统色调映射，不改变物体结构或纹理。

    Attributes:
        highlights: 高光增量，范围 [-1, 1]，0 表示不变。
        shadows: 阴影增量，范围 [-1, 1]，0 表示不变。
    """

    highlights: float = 0.0
    shadows: float = 0.0

    type_name = "highlights_shadows"
    display_name = "高光与阴影"
    effect_family = "tone"
    MIN_VALUE = -1.0
    MAX_VALUE = 1.0

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "highlights",
            validate_parameter(
                "highlights", self.highlights, minimum=self.MIN_VALUE, maximum=self.MAX_VALUE
            ),
        )
        object.__setattr__(
            self,
            "shadows",
            validate_parameter("shadows", self.shadows, minimum=self.MIN_VALUE, maximum=self.MAX_VALUE),
        )

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """按亮度分区调整高光（乘性）与阴影（加性），负值截断为 0。"""
        array = prepare_pixels(pixels)
        if self.highlights == 0.0 and self.shadows == 0.0:
            return array.copy()

        luma = array @ _LUMA_WEIGHTS
        highlight_weight = _smoothstep(
            np.clip((luma - np.float32(_HIGHLIGHT_START)) / np.float32(1.0 - _HIGHLIGHT_START), 0.0, 1.0)
        )
        shadow_weight = _smoothstep(
            np.clip(1.0 - luma / np.float32(_SHADOW_END), 0.0, 1.0)
        )

        adjusted = array
        if self.highlights != 0.0:
            factor = (
                1.0
                + np.float32(self.highlights * _HIGHLIGHT_STRENGTH) * highlight_weight
            )
            adjusted = adjusted * factor[:, :, np.newaxis]
        if self.shadows != 0.0:
            offset = np.float32(self.shadows * _SHADOW_STRENGTH) * shadow_weight
            adjusted = adjusted + offset[:, :, np.newaxis]

        return np.maximum(adjusted, np.float32(0.0)).astype(np.float32, copy=False)
