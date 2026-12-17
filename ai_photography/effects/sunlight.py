"""程序化阳光 / 光晕效果（非生成式光照）。

本效果不绘制太阳圆盘、云层或任何新物体，而是在指定方位叠加可解释的暖色
光照：一个柔和的核心亮区 + 大范围光晕 + 可选的角度光束。它通过 screen
混合方式提亮已有像素（保留高光余量），因此适合"太阳不亮时让画面更有阳光感"，
但不会凭空插入一个太阳实体或改变场景结构。

典型用法：

* 全局：`SunlightEffect(strength=0.35, center_x=0.75, center_y=0.22)`；
* 局部：作为节点携带蒙版，仅让天空或画面一角接受阳光；
* 可与其他效果 / 预设叠加；固定参数与坐标，结果完全可复现。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..adjustments.base import (
    prepare_pixels,
    register_adjustment,
    validate_parameter,
)
from .base import VisualEffect

_SUNLIGHT_GAIN = 1.30


@register_adjustment
@dataclass(frozen=True)
class SunlightEffect(VisualEffect):
    """程序化阳光 / 光晕（核心亮区 + 柔和光晕 + 可选光束）。

    光照以 screen 方式叠加：``out = pixels + light * (1 - min(pixels, 1))``，
    并保留原图大于 1.0 的高光余量。它只是给已有画面增加光照，不是物理渲染，
    也不会添加/替换任何图像内容。

    Attributes:
        strength: 整体强度，范围 [0, 1]；0 表示不变。建议日常 0.15-0.45，
            大胆风格可用 0.5-0.9。
        center_x: 光源中心的归一化横向位置，范围 [0, 1]（0 左，1 右），默认 0.72。
        center_y: 光源中心的归一化纵向位置，范围 [0, 1]（0 上，1 下），默认 0.22。
        radius: 光晕扩散半径，作为较短图像边长的比例，范围 [0.05, 1.5]，
            默认 0.42（800px 短边约 336px）。
        warmth: 光色暖度，范围 [0, 1]；0 偏中性白，1 偏金橙，默认 0.65。
        rays: 光束强度，范围 [0, 1]；0 为纯光晕，默认 0.15（轻微光束）。
    """

    strength: float = 0.0
    center_x: float = 0.72
    center_y: float = 0.22
    radius: float = 0.42
    warmth: float = 0.65
    rays: float = 0.15

    type_name = "sunlight"
    display_name = "阳光光晕"
    effect_family = "light"

    def __post_init__(self) -> None:
        for name, minimum, maximum in (
            ("strength", 0.0, 1.0),
            ("center_x", 0.0, 1.0),
            ("center_y", 0.0, 1.0),
            ("radius", 0.05, 1.5),
            ("warmth", 0.0, 1.0),
            ("rays", 0.0, 1.0),
        ):
            object.__setattr__(
                self,
                name,
                validate_parameter(name, getattr(self, name), minimum=minimum, maximum=maximum),
            )

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """在指定方位叠加程序化阳光；只提亮已有像素，不添加纹理或实体。"""
        array = prepare_pixels(pixels)
        if self.strength == 0.0:
            return array.copy()

        height, width = array.shape[:2]
        short_side = float(min(height, width))
        xs = (np.arange(width, dtype=np.float32) - np.float32(self.center_x * (width - 1))) / np.float32(
            short_side
        )
        ys = (np.arange(height, dtype=np.float32) - np.float32(self.center_y * (height - 1))) / np.float32(
            short_side
        )
        dx = xs[np.newaxis, :]
        dy = ys[:, np.newaxis]
        distance = np.sqrt(dx * dx + dy * dy) / np.float32(self.radius)

        halo = np.exp(-((distance * np.float32(1.8)) ** 2))
        core = np.exp(-((distance * np.float32(5.0)) ** 2))
        field = halo * (np.float32(0.35) + np.float32(0.65) * core)

        if self.rays > 0.0:
            # 确定性角度光束：不使用随机数，固定参数下结果可复现。
            angle = np.arctan2(dy, dx)
            ray_pattern = np.float32(0.5) + np.float32(0.5) * (
                np.float32(0.65) * np.cos(angle * np.float32(9.0) + np.float32(0.7))
                + np.float32(0.35) * np.cos(angle * np.float32(17.0) - np.float32(1.1))
            )
            ray_envelope = np.exp(-((distance * np.float32(1.0)) ** 2))
            field = field + np.float32(self.rays * 0.38) * ray_envelope * ray_pattern

        warmth = np.float32(self.warmth)
        light_color = np.array(
            [
                1.0,
                0.95 - 0.23 * float(warmth),
                0.88 - 0.50 * float(warmth),
            ],
            dtype=np.float32,
        )
        light = np.clip(
            field[:, :, np.newaxis]
            * light_color[np.newaxis, np.newaxis, :]
            * np.float32(self.strength * _SUNLIGHT_GAIN),
            0.0,
            1.0,
        )
        base = np.minimum(array, np.float32(1.0))
        result = array + light * (np.float32(1.0) - base)
        return np.maximum(result, np.float32(0.0)).astype(np.float32, copy=False)
