"""植被增强效果（非生成式选择性色彩）。

面向"树不好看就让它绿一点、有生机一点"的需求：只对已有像素中的黄绿 / 绿色
植被区域做可解释的 HLS 调整，把偏黄、偏褐的绿色向更饱满的绿色牵引、提高
饱和度并按需压深；红色、橙色、蓝色、灰色等非植被色彩基本不受影响。它不改变
叶片形状、纹理，也不新增或替换植物。
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from ..adjustments.base import (
    prepare_pixels,
    register_adjustment,
    validate_parameter,
)
from .base import VisualEffect, smoothstep01

_FOLIAGE_HUE_CENTER = 100.0
_FOLIAGE_HUE_INNER = 35.0
_FOLIAGE_HUE_OUTER = 70.0
_FOLIAGE_TARGET_HUE = 120.0
_CHROMA_LOW = 0.025
_CHROMA_HIGH = 0.15


def _foliage_weight(hue: np.ndarray, saturation: np.ndarray) -> np.ndarray:
    """黄绿 / 绿色植被的平滑权重；低饱和中性色与红、橙、蓝等颜色被排除。"""
    distance = np.abs(hue - np.float32(_FOLIAGE_HUE_CENTER))
    distance = np.minimum(distance, np.float32(360.0) - distance)
    band_position = np.clip(
        (distance - np.float32(_FOLIAGE_HUE_INNER))
        / np.float32(_FOLIAGE_HUE_OUTER - _FOLIAGE_HUE_INNER),
        np.float32(0.0),
        np.float32(1.0),
    )
    band = np.float32(1.0) - smoothstep01(band_position)
    chroma = smoothstep01(
        np.clip(
            (saturation - np.float32(_CHROMA_LOW))
            / np.float32(_CHROMA_HIGH - _CHROMA_LOW),
            np.float32(0.0),
            np.float32(1.0),
        )
    )
    return (band * chroma).astype(np.float32, copy=False)


@register_adjustment
@dataclass(frozen=True)
class FoliageEffect(VisualEffect):
    """植被增强：黄绿 / 绿色向饱满绿牵引，可增饱和、可压深。

    Attributes:
        strength: 整体强度，范围 [0, 1]，0 表示不变。
        lushness: 鲜绿程度，范围 [0, 1]；提高饱和度并把黄绿 / 褐绿向绿色牵引，
            默认 0.65。
        deepen: 压深程度，范围 [0, 1]；让植被更有层次，默认 0.35。
    """

    strength: float = 0.0
    lushness: float = 0.65
    deepen: float = 0.35

    type_name = "foliage"
    display_name = "植被增强"
    effect_family = "color"

    def __post_init__(self) -> None:
        for name, minimum, maximum in (
            ("strength", 0.0, 1.0),
            ("lushness", 0.0, 1.0),
            ("deepen", 0.0, 1.0),
        ):
            object.__setattr__(
                self,
                name,
                validate_parameter(name, getattr(self, name), minimum=minimum, maximum=maximum),
            )

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """只对黄绿 / 绿色区域做增饱和、向绿牵引与可选压深。"""
        array = prepare_pixels(pixels)
        if self.strength == 0.0:
            return array.copy()

        strength = float(self.strength)
        excess = np.maximum(array - np.float32(1.0), np.float32(0.0))
        base = np.minimum(array, np.float32(1.0))

        hls = cv2.cvtColor(np.ascontiguousarray(base), cv2.COLOR_RGB2HLS)
        hue = hls[:, :, 0]
        lightness = hls[:, :, 1]
        saturation = hls[:, :, 2]
        weight = _foliage_weight(hue, saturation)
        amount = np.float32(strength) * weight

        if self.lushness > 0.0:
            delta = np.mod(
                np.float32(_FOLIAGE_TARGET_HUE) - hue + np.float32(180.0), np.float32(360.0)
            ) - np.float32(180.0)
            hue = np.mod(
                hue + delta * np.float32(0.55 * self.lushness) * amount, np.float32(360.0)
            )
            saturation = np.clip(
                saturation
                * (np.float32(1.0) + np.float32(0.65 * self.lushness) * amount),
                np.float32(0.0),
                np.float32(1.0),
            )

        if self.deepen > 0.0:
            lightness = lightness * (
                np.float32(1.0) - np.float32(0.30 * self.deepen) * amount
            )

        adjusted = cv2.cvtColor(
            np.ascontiguousarray(np.stack([hue, lightness, saturation], axis=-1)),
            cv2.COLOR_HLS2RGB,
        )
        result = adjusted + excess
        return np.maximum(result, np.float32(0.0)).astype(np.float32, copy=False)
