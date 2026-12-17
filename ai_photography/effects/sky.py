"""天空色调效果（非生成式局部色彩 / 氛围）。

请在节点上携带**天空蒙版**使用（手动线性渐变、多边形，或未来训练好的
``MaskProvider`` 天空分割模型）。效果只对已有像素做可解释的色彩变换：
压深天空明度、把蓝 / 青色推向更深的蓝并提升其饱和度、在地平线附近加入
暖色大气辉光；不替换云层、不生成新云、不改变场景结构。若不带蒙版，效果会
作用于整张图像（相当于整体冷调压暗），请谨慎使用。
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

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
_TARGET_BLUE_HUE = 225.0
_BLUE_HUE_CENTER = 215.0
_BLUE_HUE_INNER = 35.0
_BLUE_HUE_OUTER = 90.0
_CHROMA_LOW = 0.03
_CHROMA_HIGH = 0.18


def _blue_selection_weight(hue: np.ndarray, saturation: np.ndarray) -> np.ndarray:
    """天空蓝 / 青色（及偏青蓝）像素的平滑权重。"""
    distance = np.abs(hue - np.float32(_BLUE_HUE_CENTER))
    distance = np.minimum(distance, np.float32(360.0) - distance)
    band_position = np.clip(
        (distance - np.float32(_BLUE_HUE_INNER))
        / np.float32(_BLUE_HUE_OUTER - _BLUE_HUE_INNER),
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
class SkyToneEffect(VisualEffect):
    """天空色调：压深、深蓝化与地平线暖光（建议配合天空蒙版使用）。

    对已有像素执行：
    1. 按 ``deepen`` 用非线性明度压缩压深天空（保留云层明暗结构）；
    2. 对蓝 / 青色像素向深蓝方向微移色相并提升饱和度（``blue_depth``）；
    3. 在 ``horizon`` 归一化纵向位置附近叠加暖色大气辉光（``horizon_warmth``）。

    Attributes:
        strength: 整体强度，范围 [0, 1]，0 表示不变。
        deepen: 压深程度，范围 [0, 1]，默认 0.55。
        blue_depth: 深蓝化 / 增饱和程度，范围 [0, 1]，默认 0.55。
        horizon_warmth: 地平线暖光强度，范围 [0, 1]，默认 0.35。
        horizon: 地平线归一化纵向位置（0 顶部，1 底部），范围 [0, 1]，默认 0.58。
    """

    strength: float = 0.0
    deepen: float = 0.55
    blue_depth: float = 0.55
    horizon_warmth: float = 0.35
    horizon: float = 0.58

    type_name = "sky_tone"
    display_name = "天空色调"
    effect_family = "color"

    def __post_init__(self) -> None:
        for name, minimum, maximum in (
            ("strength", 0.0, 1.0),
            ("deepen", 0.0, 1.0),
            ("blue_depth", 0.0, 1.0),
            ("horizon_warmth", 0.0, 1.0),
            ("horizon", 0.0, 1.0),
        ):
            object.__setattr__(
                self,
                name,
                validate_parameter(name, getattr(self, name), minimum=minimum, maximum=maximum),
            )

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """压深天空、增强深蓝并在设定高度加入暖色地平线辉光。"""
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
        blue_weight = _blue_selection_weight(hue, saturation)

        # 1) 压深：幂函数降低中高亮度，保留 0 与云层结构。
        gamma = np.float32(1.0 + 0.80 * self.deepen * strength)
        lightness = np.power(
            np.clip(lightness, np.float32(0.0), np.float32(1.0)), gamma
        )

        # 2) 深蓝化：把蓝 / 青色向深蓝方向微移，并提升天空饱和度。
        if self.blue_depth > 0.0:
            delta = np.mod(
                np.float32(_TARGET_BLUE_HUE) - hue + np.float32(180.0), np.float32(360.0)
            ) - np.float32(180.0)
            hue = np.mod(
                hue
                + delta
                * np.float32(0.55 * self.blue_depth * strength)
                * blue_weight,
                np.float32(360.0),
            )
            saturation = np.clip(
                saturation
                * (
                    np.float32(1.0)
                    + (np.float32(0.35) + np.float32(0.45) * blue_weight)
                    * np.float32(self.blue_depth * strength)
                ),
                np.float32(0.0),
                np.float32(1.0),
            )

        adjusted = cv2.cvtColor(
            np.ascontiguousarray(np.stack([hue, lightness, saturation], axis=-1)),
            cv2.COLOR_HLS2RGB,
        )

        # 3) 地平线暖光：按纵向高斯带叠加暖色大气光。
        if self.horizon_warmth > 0.0:
            ys = np.linspace(
                0.0, 1.0, adjusted.shape[0], dtype=np.float32
            )[:, np.newaxis]
            band = np.exp(-(((ys - np.float32(self.horizon)) / np.float32(0.18)) ** 2))
            luminance = adjusted @ _LUMA_WEIGHTS
            glow = (
                np.float32(strength * self.horizon_warmth)
                * band
                * (np.float32(0.18) + np.float32(0.35) * luminance)
            )
            warm_color = np.array([1.0, 0.62, 0.32], dtype=np.float32)
            adjusted = adjusted + glow[:, :, np.newaxis] * warm_color[np.newaxis, np.newaxis, :]

        result = adjusted + excess
        return np.maximum(result, np.float32(0.0)).astype(np.float32, copy=False)
