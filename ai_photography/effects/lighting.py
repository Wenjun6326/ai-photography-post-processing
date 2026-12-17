"""非生成式光照效果：柔光辉光（可局部化）与黄金时刻基础版。

所有效果只对已有像素做传统色调映射和基于高斯模糊的辉光叠加：

* 不会生成新的物体或纹理，也不会替换天空或改变结构；
* 辉光来自图像本身的亮部（亮部阈值 + 高斯扩散），可通过节点蒙版限制在局部；
* 黄金时刻是白平衡、暖色阴影提升、轻微饱和度与暖色辉光的可解释组合，不是
  物理光照模拟或生成式"夕阳滤镜"。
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
from ..core.colorspace import linear_to_srgb, srgb_to_linear
from .base import VisualEffect, smoothstep01

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

_SOFT_GLOW_GAIN = 0.60
_SOFT_GLOW_MIN_RADIUS = 0.001
_SOFT_GLOW_MAX_RADIUS = 0.25

_GOLDEN_WARM_STRENGTH = 0.20
_GOLDEN_GREEN_STRENGTH = 0.03
_GOLDEN_BLUE_STRENGTH = -0.22
_GOLDEN_SHADOW_LIFT = 0.055
_GOLDEN_SHADOW_TINT = np.array([1.0, 0.72, 0.45], dtype=np.float32)
_GOLDEN_SATURATION = 0.06
_GOLDEN_GLOW_THRESHOLD = 0.65
_GOLDEN_GLOW_RADIUS = 0.03
_GOLDEN_GLOW_GAIN = 0.25
_GOLDEN_GLOW_TINT = np.array([1.0, 0.82, 0.58], dtype=np.float32)


def _gaussian_blur_optimized(image: np.ndarray, sigma: float) -> np.ndarray:
    """大半径高斯模糊的降采样近似。

    辉光本身就是低频信号，因此当 ``sigma`` 较大时先按面积插值缩小、在低分辨率
    上做高斯模糊，再线性插值放回原尺寸。这能显著降低 CPU 与内存开销，同时保持
    柔和的光晕外观。半径较小时直接调用 OpenCV 的可分离高斯模糊。
    """
    height, width = image.shape[:2]
    if sigma <= 1.5 or min(height, width) < 16:
        return cv2.GaussianBlur(
            image, (0, 0), sigmaX=sigma, sigmaY=sigma, borderType=cv2.BORDER_REFLECT
        ).astype(np.float32, copy=False)

    factor = max(1, int(round(sigma / 2.0)))
    factor = min(factor, max(1, min(height, width) // 8))
    if factor <= 1:
        return cv2.GaussianBlur(
            image, (0, 0), sigmaX=sigma, sigmaY=sigma, borderType=cv2.BORDER_REFLECT
        ).astype(np.float32, copy=False)

    small_width = max(1, width // factor)
    small_height = max(1, height // factor)
    reduced = cv2.resize(image, (small_width, small_height), interpolation=cv2.INTER_AREA)
    reduced = cv2.GaussianBlur(
        reduced,
        (0, 0),
        sigmaX=sigma / factor,
        sigmaY=sigma / factor,
        borderType=cv2.BORDER_REFLECT,
    )
    restored = cv2.resize(reduced, (width, height), interpolation=cv2.INTER_LINEAR)
    return restored.astype(np.float32, copy=False)


def _bright_pass_glow(array: np.ndarray, threshold: float, sigma_px: float) -> np.ndarray:
    """从亮部提取辉光源并做高斯扩散。

    亮度权重在 ``threshold`` 处为 0，平滑过渡到 1；原始像素乘以该权重后模糊，
    因此辉光保留了亮部原有的颜色。大于 1.0 的高光余量同样参与提取。
    """
    luminance = array @ _LUMA_WEIGHTS
    denominator = max(1.0 - threshold, 1e-3)
    highlight_weight = smoothstep01(
        np.clip((luminance - np.float32(threshold)) / np.float32(denominator), 0.0, 1.0)
    )
    bright_pass = array * highlight_weight[:, :, np.newaxis]
    return _gaussian_blur_optimized(bright_pass, sigma_px)


@register_adjustment
@dataclass(frozen=True)
class SoftGlowEffect(VisualEffect):
    """柔光辉光（亮部提取 + 高斯扩散）。

    从高于 ``threshold`` 的亮部提取光源，做高斯扩散后以加性方式叠加回图像：
    ``out = pixels + strength * 0.60 * glow``。因为辉光来自原始亮部，不会产生
    新的物体；配合节点蒙版即可实现"局部辉光"。

    Attributes:
        strength: 辉光强度，范围 [0, 1]，0 表示不变。
        threshold: 亮部阈值，范围 [0, 1]；越高只有越亮的部分参与辉光，默认 0.60。
        radius: 高斯扩散半径，作为较短图像边长的比例（sigma），范围
            [0.001, 0.25]，默认 0.03（800px 短边约 24px）。
    """

    strength: float = 0.0
    threshold: float = 0.60
    radius: float = 0.03

    type_name = "soft_glow"
    display_name = "柔光辉光"
    effect_family = "light"

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "strength",
            validate_parameter("strength", self.strength, minimum=0.0, maximum=1.0),
        )
        object.__setattr__(
            self,
            "threshold",
            validate_parameter("threshold", self.threshold, minimum=0.0, maximum=1.0),
        )
        object.__setattr__(
            self,
            "radius",
            validate_parameter(
                "radius",
                self.radius,
                minimum=_SOFT_GLOW_MIN_RADIUS,
                maximum=_SOFT_GLOW_MAX_RADIUS,
            ),
        )

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """提取亮部并叠加扩散辉光；输出保持非负，可超过 1.0 直到流水线最终裁剪。"""
        array = prepare_pixels(pixels)
        if self.strength == 0.0:
            return array.copy()

        height, width = array.shape[:2]
        sigma_px = max(0.5, float(self.radius) * float(min(height, width)))
        glow = _bright_pass_glow(array, float(self.threshold), sigma_px)
        adjusted = array + np.float32(self.strength * _SOFT_GLOW_GAIN) * glow
        return np.maximum(adjusted, np.float32(0.0)).astype(np.float32, copy=False)


@register_adjustment
@dataclass(frozen=True)
class GoldenHourEffect(VisualEffect):
    """黄金时刻氛围（基础版）。

    对已有像素依次执行可解释的传统变换（没有生成或替换内容）：

    1. 线性光暖色白平衡（红升、蓝降，按 Rec.709 亮度归一化）；
    2. 在阴影区域加入少量暖色提升；
    3. 轻微提高饱和度；
    4. 对高光叠加暖色柔光辉光（亮部提取 + 高斯扩散）。

    这是一组固定强度的"氛围预设"式组合，适合基础体验；更精细的暖调可用
    白平衡、高光阴影、曲线与柔光辉光单独组合控制。

    Attributes:
        strength: 整体强度，范围 [0, 1]，0 表示不变。
    """

    strength: float = 0.0

    type_name = "golden_hour"
    display_name = "黄金时刻"
    effect_family = "light"

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "strength",
            validate_parameter("strength", self.strength, minimum=0.0, maximum=1.0),
        )

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """组合暖色平衡、暖阴影、轻微增饱和与暖色高光扩散。"""
        array = prepare_pixels(pixels)
        if self.strength == 0.0:
            return array.copy()

        strength = float(self.strength)

        # 1) 线性光暖色白平衡（按亮度权重归一化，整体亮度近似不变）
        red_gain = 1.0 + _GOLDEN_WARM_STRENGTH * strength
        green_gain = 1.0 + _GOLDEN_GREEN_STRENGTH * strength
        blue_gain = 1.0 + _GOLDEN_BLUE_STRENGTH * strength
        normalization = (
            float(_LUMA_WEIGHTS[0]) * red_gain
            + float(_LUMA_WEIGHTS[1]) * green_gain
            + float(_LUMA_WEIGHTS[2]) * blue_gain
        )
        gains = np.array([red_gain, green_gain, blue_gain], dtype=np.float32) / np.float32(
            normalization
        )
        adjusted = linear_to_srgb(srgb_to_linear(array) * gains)

        # 2) 暖色阴影提升（亮度 0 -> 0.5 平滑衰减到 0）
        luminance = adjusted @ _LUMA_WEIGHTS
        shadow_weight = smoothstep01(np.clip(1.0 - luminance / np.float32(0.5), 0.0, 1.0))
        adjusted = adjusted + (
            np.float32(strength * _GOLDEN_SHADOW_LIFT) * shadow_weight[:, :, np.newaxis]
        ) * _GOLDEN_SHADOW_TINT

        # 3) 轻微提高饱和度
        luminance = (adjusted @ _LUMA_WEIGHTS)[:, :, np.newaxis]
        adjusted = luminance + (adjusted - luminance) * np.float32(
            1.0 + _GOLDEN_SATURATION * strength
        )

        # 4) 暖色高光辉光
        height, width = adjusted.shape[:2]
        sigma_px = max(0.5, _GOLDEN_GLOW_RADIUS * float(min(height, width)))
        glow = _bright_pass_glow(adjusted, _GOLDEN_GLOW_THRESHOLD, sigma_px)
        adjusted = adjusted + (
            np.float32(strength * _GOLDEN_GLOW_GAIN) * glow
        ) * _GOLDEN_GLOW_TINT

        return np.maximum(adjusted, np.float32(0.0)).astype(np.float32, copy=False)
