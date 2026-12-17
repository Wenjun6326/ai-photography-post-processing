"""非生成式氛围效果：空气透视与薄雾。

这两个效果都使用传统图像处理概念：

* 空气透视：用画面垂直位置作为粗糙的"远近"代理，把远处（画面上方与地平线附近）
  的像素向雾霾色混合并降低饱和度。它**不是**深度估计，只是没有深度图时的基础
  近似；未来接入深度模型后，可用深度权重蒙版实现更精确的版本。
* 薄雾：用确定性的低分辨率程序噪声 + 垂直高斯带生成雾气权重，再混入雾色。
  噪声由固定种子决定，可复现，不包含任何生成式模型，也不会增加物体或纹理内容。

两种效果都可以通过节点蒙版限制在局部区域（例如仅给山谷加雾），不会重绘原始照片。
"""

from __future__ import annotations

import numbers
from dataclasses import dataclass
from functools import lru_cache

import cv2
import numpy as np

from ..adjustments.base import (
    AdjustmentError,
    prepare_pixels,
    register_adjustment,
    validate_parameter,
)
from .base import VisualEffect, smoothstep01, validate_rgb_color

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
_AERIAL_MAX_MIX = 0.60
_AERIAL_DESATURATION = 0.35
_MIST_MAX_OPACITY = 0.65
_MIST_BAND_SIGMA = 0.22


@register_adjustment
@dataclass(frozen=True)
class AerialPerspectiveEffect(VisualEffect):
    """空气透视（基础版）。

    使用垂直位置作为景深代理：``horizon`` 及其上方权重为 1，向下到画面底部
    平滑衰减为 0。权重越高，饱和度最多降低 35%、并向 ``haze_color`` 混合最多
    60% × ``amount``。该近似不识别实际物体远近，不能替代深度估计。

    Attributes:
        amount: 效果强度，范围 [0, 1]，0 表示不变。
        horizon: 地平线所在的归一化纵向位置（0 顶部，1 底部），默认 0.55。
        haze_color: 雾霾颜色（sRGB 编码值，各通道 [0,1]），默认偏冷的浅蓝灰。
    """

    amount: float = 0.0
    horizon: float = 0.55
    haze_color: tuple[float, float, float] = (0.72, 0.80, 0.90)

    type_name = "aerial_perspective"
    display_name = "空气透视"
    effect_family = "atmosphere"

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "amount",
            validate_parameter("amount", self.amount, minimum=0.0, maximum=1.0),
        )
        object.__setattr__(
            self,
            "horizon",
            validate_parameter("horizon", self.horizon, minimum=0.0, maximum=1.0),
        )
        object.__setattr__(self, "haze_color", validate_rgb_color("haze_color", self.haze_color))

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """按纵向景深代理降低饱和度并向雾霾色混合；底部近景保持原值。"""
        array = prepare_pixels(pixels)
        if self.amount == 0.0:
            return array.copy()

        height = array.shape[0]
        vertical = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
        span = max(1.0 - self.horizon, 1e-6)
        fade = np.clip((vertical - np.float32(self.horizon)) / np.float32(span), 0.0, 1.0)
        depth = (1.0 - smoothstep01(fade))[:, :, None]  # (H, 1, 1)

        strength = np.float32(self.amount) * depth
        desaturation = np.float32(_AERIAL_DESATURATION) * strength
        luminance = (array @ _LUMA_WEIGHTS)[:, :, None]
        toned = luminance + (array - luminance) * (np.float32(1.0) - desaturation)

        mix = np.float32(_AERIAL_MAX_MIX) * strength
        haze_color = np.asarray(self.haze_color, dtype=np.float32)
        adjusted = toned * (np.float32(1.0) - mix) + haze_color * mix
        return np.maximum(adjusted, np.float32(0.0)).astype(np.float32, copy=False)


@lru_cache(maxsize=16)
def _mist_noise_sources(coarse_width: int, seed: int) -> tuple[np.ndarray, np.ndarray]:
    """生成两层低分辨率随机噪声（按宽度比例与种子缓存，结果只读）。"""
    rng = np.random.default_rng(seed)
    low = rng.random((24, coarse_width), dtype=np.float32)
    high = rng.random((48, coarse_width * 2), dtype=np.float32)
    low.setflags(write=False)
    high.setflags(write=False)
    return low, high


def _normalize01(values: np.ndarray) -> np.ndarray:
    minimum = float(values.min())
    maximum = float(values.max())
    span = maximum - minimum
    if span <= 1e-7:
        return np.zeros_like(values, dtype=np.float32)
    return ((values - np.float32(minimum)) / np.float32(span)).astype(np.float32, copy=False)


@register_adjustment
@dataclass(frozen=True)
class MistEffect(VisualEffect):
    """薄雾 / 层雾（基础版，程序化噪声）。

    雾气透明度由三部分相乘：``intensity``、以 ``height`` 为中心的垂直高斯带，
    以及确定性的双尺度程序噪声（由 ``seed`` 决定）。最大不透明度为 65%，再向
    ``color`` 混合。它产生的是覆盖在原始像素上的柔和雾层，不会生成新物体，
    也不会改变原始结构；固定种子与尺寸时每次渲染结果完全一致。

    Attributes:
        intensity: 效果强度，范围 [0, 1]，0 表示不变。
        height: 雾气最浓处的归一化纵向位置（0 顶部，1 底部），默认 0.55。
        seed: 程序噪声种子（非负整数），默认 0，用于可复现渲染。
        color: 雾气颜色（sRGB 编码值各通道 [0,1]），默认偏冷浅灰。
    """

    intensity: float = 0.0
    height: float = 0.55
    seed: int = 0
    color: tuple[float, float, float] = (0.82, 0.86, 0.90)

    type_name = "mist"
    display_name = "薄雾"
    effect_family = "atmosphere"
    MAX_SEED = 2**32 - 1

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "intensity",
            validate_parameter("intensity", self.intensity, minimum=0.0, maximum=1.0),
        )
        object.__setattr__(
            self,
            "height",
            validate_parameter("height", self.height, minimum=0.0, maximum=1.0),
        )
        if isinstance(self.seed, bool) or not isinstance(self.seed, numbers.Integral):
            raise AdjustmentError(f"seed 必须是整数，实际得到 {self.seed!r}。")
        seed = int(self.seed)
        if not 0 <= seed <= self.MAX_SEED:
            raise AdjustmentError(f"seed 必须在 0 到 {self.MAX_SEED} 之间，实际得到 {seed}。")
        object.__setattr__(self, "seed", seed)
        object.__setattr__(self, "color", validate_rgb_color("color", self.color))

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """用程序噪声与垂直带调制雾气不透明度，并向雾色混合。"""
        array = prepare_pixels(pixels)
        if self.intensity == 0.0:
            return array.copy()

        height, width = array.shape[:2]
        coarse_width = int(np.clip(round(24.0 * width / max(height, 1)), 8, 64))
        low_source, high_source = _mist_noise_sources(coarse_width, self.seed)
        low = cv2.resize(low_source, (width, height), interpolation=cv2.INTER_CUBIC)
        high = cv2.resize(high_source, (width, height), interpolation=cv2.INTER_CUBIC)
        noise = _normalize01(
            np.float32(0.65) * _normalize01(low) + np.float32(0.35) * _normalize01(high)
        )

        vertical = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
        band = np.exp(
            -0.5 * ((vertical - np.float32(self.height)) / np.float32(_MIST_BAND_SIGMA)) ** 2
        ).astype(np.float32)
        density = band * (np.float32(0.30) + np.float32(0.70) * noise)
        opacity = np.clip(
            np.float32(self.intensity * _MIST_MAX_OPACITY) * density, 0.0, 1.0
        )[:, :, None]

        mist_color = np.asarray(self.color, dtype=np.float32)
        adjusted = array * (np.float32(1.0) - opacity) + mist_color * opacity
        return np.maximum(adjusted, np.float32(0.0)).astype(np.float32, copy=False)
