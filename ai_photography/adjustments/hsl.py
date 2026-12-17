"""HSL 调整：色相、饱和度、明度，可选择全部颜色或指定颜色范围。

颜色范围采用基于色相环的平滑权重：中心附近完全生效，远离中心逐渐衰减到 0；
接近中性灰的颜色（饱和度很低）不参与定向颜色调整，避免"调整蓝色却改变了灰色"
的情况。该操作是传统色彩空间变换，不改变物体结构或纹理。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from .base import (
    Adjustment,
    AdjustmentError,
    prepare_pixels,
    register_adjustment,
    validate_parameter,
)

# 各颜色范围在 HSL 色相环上的中心角度（度）
_COLOR_RANGE_CENTERS: dict[str, float] = {
    "red": 0.0,
    "orange": 30.0,
    "yellow": 60.0,
    "green": 120.0,
    "aqua": 180.0,
    "blue": 240.0,
    "purple": 280.0,
    "magenta": 320.0,
}
_ALLOWED_COLOR_RANGES = ("all", *_COLOR_RANGE_CENTERS.keys())

_RANGE_INNER_DEGREES = 15.0
_RANGE_OUTER_DEGREES = 45.0
_CHROMA_LOW = 0.02
_CHROMA_HIGH = 0.12


def _smoothstep(values: np.ndarray) -> np.ndarray:
    t = np.clip(values, 0.0, 1.0)
    return (t * t * (3.0 - 2.0 * t)).astype(np.float32, copy=False)


def _rgb_to_hsl(rgb: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """把 [0,1] 的 RGB 数组转换为 HSL（H 单位为度，S/L 在 [0,1]）。"""
    red = rgb[..., 0]
    green = rgb[..., 1]
    blue = rgb[..., 2]
    max_channel = np.max(rgb, axis=-1)
    min_channel = np.min(rgb, axis=-1)
    delta = max_channel - min_channel

    lightness = ((max_channel + min_channel) * np.float32(0.5)).astype(np.float32)
    denominator = np.float32(1.0) - np.abs(2.0 * lightness - np.float32(1.0))
    saturation = np.zeros_like(lightness, dtype=np.float32)
    np.divide(
        delta,
        denominator,
        out=saturation,
        where=denominator > np.float32(1e-7),
    )

    hue = np.zeros_like(lightness, dtype=np.float32)
    chromatic = delta > np.float32(1e-7)
    red_max = chromatic & (max_channel == red)
    green_max = chromatic & ~red_max & (max_channel == green)
    blue_max = chromatic & ~red_max & ~green_max
    safe_delta = np.where(chromatic, delta, np.float32(1.0))

    hue[red_max] = ((green[red_max] - blue[red_max]) / safe_delta[red_max]) % np.float32(6.0)
    hue[green_max] = (
        (blue[green_max] - red[green_max]) / safe_delta[green_max] + np.float32(2.0)
    )
    hue[blue_max] = (
        (red[blue_max] - green[blue_max]) / safe_delta[blue_max] + np.float32(4.0)
    )
    hue = ((hue * np.float32(60.0)) % np.float32(360.0)).astype(np.float32)
    return hue, saturation, lightness


def _hsl_to_rgb(hue: np.ndarray, saturation: np.ndarray, lightness: np.ndarray) -> np.ndarray:
    """把 HSL 数组转换回 float32 RGB，数值范围 [0,1]。"""
    hue = np.mod(hue, np.float32(360.0))
    sector = hue / np.float32(60.0)
    chroma = (
        (np.float32(1.0) - np.abs(2.0 * lightness - np.float32(1.0))) * saturation
    ).astype(np.float32)
    second = chroma * (
        np.float32(1.0) - np.abs(np.mod(sector, np.float32(2.0)) - np.float32(1.0))
    )
    zeros = np.zeros_like(chroma, dtype=np.float32)
    offset = lightness - chroma * np.float32(0.5)

    conditions = [
        sector < 1.0,
        sector < 2.0,
        sector < 3.0,
        sector < 4.0,
        sector < 5.0,
        sector < 6.0,
    ]
    red = np.select(conditions, [chroma, second, zeros, zeros, second, chroma], default=zeros)
    green = np.select(conditions, [second, chroma, chroma, second, zeros, zeros], default=zeros)
    blue = np.select(conditions, [zeros, zeros, second, chroma, chroma, second], default=zeros)
    return (np.stack([red + offset, green + offset, blue + offset], axis=-1)).astype(
        np.float32, copy=False
    )


def _selection_weight(hue: np.ndarray, saturation: np.ndarray, color_range: str) -> np.ndarray:
    """计算 HSL 调整在像素上的权重（[0,1]）。"""
    if color_range == "all":
        return np.ones_like(hue, dtype=np.float32)
    center = np.float32(_COLOR_RANGE_CENTERS[color_range])
    distance = np.abs(hue - center)
    distance = np.minimum(distance, np.float32(360.0) - distance)
    band = np.float32(1.0) - _smoothstep(
        (distance - np.float32(_RANGE_INNER_DEGREES))
        / np.float32(_RANGE_OUTER_DEGREES - _RANGE_INNER_DEGREES)
    )
    chroma_confidence = _smoothstep(
        (saturation - np.float32(_CHROMA_LOW))
        / np.float32(_CHROMA_HIGH - _CHROMA_LOW)
    )
    return (band * chroma_confidence).astype(np.float32, copy=False)


@register_adjustment
@dataclass(frozen=True)
class HSLAdjustment(Adjustment):
    """HSL（色相 / 饱和度 / 明度）调整。

    * ``hue_shift``：旋转色相，范围 [-180, 180] 度（R→Y→G→C→B→M 方向为正）；
    * ``saturation``：在原有饱和度上按 ``1 + saturation`` 缩放并限制在 [0, 1]，
      范围 [-1, 1]，-1 为完全去色；
    * ``lightness``：正值向白色提亮（``L + (1-L) * lightness``），负值向黑色压暗
      （``L * (1 + lightness)``），范围 [-1, 1]；
    * ``color_range``：``"all"`` 应用全部像素，或指定红 / 橙 / 黄 / 绿 / 青 /
      蓝 / 紫 / 洋红等色相范围。定向调整在中心 ±15° 内完全生效，到 ±45° 平滑
      衰减为 0，并忽略低饱和度中性色。

    对大于 1.0 的工作缓冲区：先在裁剪到 [0,1] 的颜色上进行 HSL 变换，再把超出 1
    的部分原样加回，尽量保留高光余量。

    Attributes:
        hue_shift: 色相旋转角度（度），默认 0。
        saturation: 饱和度增量，范围 [-1, 1]，默认 0。
        lightness: 明度增量，范围 [-1, 1]，默认 0。
        color_range: 颜色范围，默认 ``"all"``。
    """

    hue_shift: float = 0.0
    saturation: float = 0.0
    lightness: float = 0.0
    color_range: str = "all"

    type_name = "hsl"
    display_name = "HSL"
    effect_family = "color"
    ALLOWED_COLOR_RANGES = _ALLOWED_COLOR_RANGES

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "hue_shift",
            validate_parameter("hue_shift", self.hue_shift, minimum=-180.0, maximum=180.0),
        )
        object.__setattr__(
            self,
            "saturation",
            validate_parameter("saturation", self.saturation, minimum=-1.0, maximum=1.0),
        )
        object.__setattr__(
            self,
            "lightness",
            validate_parameter("lightness", self.lightness, minimum=-1.0, maximum=1.0),
        )
        if not isinstance(self.color_range, str):
            raise AdjustmentError("color_range 必须是字符串。")
        normalized = self.color_range.strip().lower()
        if normalized not in _ALLOWED_COLOR_RANGES:
            raise AdjustmentError(
                f"不支持的 color_range {self.color_range!r}；"
                f"可用范围：{', '.join(_ALLOWED_COLOR_RANGES)}。"
            )
        object.__setattr__(self, "color_range", normalized)

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """在 HSL 空间调整色相 / 饱和度 / 明度，然后加回高光余量。"""
        array = prepare_pixels(pixels)
        if self.hue_shift == 0.0 and self.saturation == 0.0 and self.lightness == 0.0:
            return array.copy()

        excess = np.maximum(array - np.float32(1.0), np.float32(0.0))
        base = np.minimum(array, np.float32(1.0))
        hue, saturation, lightness = _rgb_to_hsl(base)
        weight = _selection_weight(hue, saturation, self.color_range)

        if self.hue_shift != 0.0:
            hue = np.mod(hue + np.float32(self.hue_shift) * weight, np.float32(360.0))
        if self.saturation != 0.0:
            saturation = np.clip(
                saturation * (np.float32(1.0) + np.float32(self.saturation) * weight),
                np.float32(0.0),
                np.float32(1.0),
            )
        if self.lightness != 0.0:
            amount = np.float32(self.lightness) * weight
            positive = np.maximum(amount, np.float32(0.0))
            negative = np.minimum(amount, np.float32(0.0))
            lightness = lightness + (np.float32(1.0) - lightness) * positive + lightness * negative

        adjusted = _hsl_to_rgb(hue, saturation, lightness)
        result = adjusted + excess
        return np.maximum(result, np.float32(0.0)).astype(np.float32, copy=False)
