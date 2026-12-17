"""自然饱和度（Vibrance）：在 OKLab 感知空间中按彩度与记忆色保护的调色。

为什么不用普通饱和度：

* 普通饱和度对全图所有颜色一视同仁地乘同一个系数，原本已经很艳的橙色 / 红色
  会最先溢出，产生"油腻"、塑料感；低彩度颜色又提不起来；
* 自然饱和度（Lightroom / Camera Raw 等工具的通用思路）**优先提升低 / 中彩度
  颜色**，对已经高彩度的颜色克制；
* 同时保护暖色 / 肤色附近的记忆色（约 55° 色相带），避免人像肤色、橙色花木
  被推成不自然的荧光色；
* 调整在 OKLab 中进行：保持感知亮度与色相，只改变彩度；超出 sRGB 色域时向
  亮度方向柔和收缩彩度，而不是逐通道硬裁剪。

这些是"人类视觉 / 自然感"的工程先验，不是审美评分模型；审美学习仍由使用者
自行训练。参考：Ottosson 的 OKLab 文章；Lightroom 类工具的 vibrance 思路；
Choi / Luo / Pointer 的 image naturalness 研究（记忆色、阴影细节、色彩丰富度
需要平衡）。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..core.oklab import oklab_to_rgb, rgb_to_oklab
from .base import (
    Adjustment,
    prepare_pixels,
    register_adjustment,
    validate_parameter,
)

# 感知彩度饱和起点：到该值附近后，继续增彩度的收益下降
_CHROMA_FOCUS = 0.20
_CHROMA_PROTECT = 0.70
_BOOST_GAIN = 0.60

# 暖色 / 肤色记忆色：OKLab 色相约 55°（橙—肤色），高斯保护带宽
_WARM_HUE_DEGREES = 55.0
_WARM_HUE_SIGMA = 32.0


def _smoothstep01(values: np.ndarray) -> np.ndarray:
    values = np.clip(values, 0.0, 1.0)
    return (values * values * (3.0 - 2.0 * values)).astype(np.float32, copy=False)


@register_adjustment
@dataclass(frozen=True)
class VibranceAdjustment(Adjustment):
    """自然饱和度：优先提升中低彩度，保护暖色记忆色，保持亮度与色相。

    Attributes:
        amount: 自然饱和度增量，范围 ``[-1, 1]``，默认 0。正值提升（低彩度提得多、
            高彩度提得少），负值降低；0 表示不变。
        warm_protection: 暖色 / 肤色记忆色保护强度，范围 ``[0, 1]``，默认 0.65。
            1 时暖色几乎不受影响；0 时与普通颜色同等处理。橙红 / 肤色区域会被
            部分保护，避免"油腻"和不自然的荧光橙。
    """

    amount: float = 0.0
    warm_protection: float = 0.65

    type_name = "vibrance"
    display_name = "自然饱和度"
    effect_family = "color"

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "amount",
            validate_parameter("amount", self.amount, minimum=-1.0, maximum=1.0),
        )
        object.__setattr__(
            self,
            "warm_protection",
            validate_parameter(
                "warm_protection", self.warm_protection, minimum=0.0, maximum=1.0
            ),
        )

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """在 OKLab 中调整彩度；保持 L / 色相，暖色保护，色域柔和压缩。"""
        array = prepare_pixels(pixels)
        if self.amount == 0.0:
            return array.copy()

        shape = array.shape
        excess = np.maximum(array - np.float32(1.0), np.float32(0.0))
        base = np.minimum(array, np.float32(1.0))
        # 摊平为 (N, 3)：OKLab 往返和逐像素运算都更快，也便于保持形状。
        lab = rgb_to_oklab(base.reshape(-1, 3))
        lightness = lab[:, 0]
        a_channel = lab[:, 1]
        b_channel = lab[:, 2]
        chroma = np.sqrt(a_channel * a_channel + b_channel * b_channel)
        hue = np.degrees(np.arctan2(b_channel, a_channel)) % np.float32(360.0)

        # 已高彩度的颜色少提，低彩度颜色多提：避免"高饱和过火"。
        saturation_weight = np.float32(1.0) - np.float32(_CHROMA_PROTECT) * _smoothstep01(
            chroma / np.float32(_CHROMA_FOCUS)
        )

        # 暖色 / 肤色保护（环形色相距离）。
        hue_distance = np.abs(hue - np.float32(_WARM_HUE_DEGREES))
        hue_distance = np.minimum(hue_distance, np.float32(360.0) - hue_distance)
        warm_weight = np.float32(1.0) - np.float32(self.warm_protection) * np.exp(
            -((hue_distance / np.float32(_WARM_HUE_SIGMA)) ** 2)
        )

        factor = np.float32(1.0) + np.float32(self.amount * _BOOST_GAIN) * (
            saturation_weight * warm_weight
        )
        target_chroma = np.maximum(chroma * factor, np.float32(0.0))
        chroma_scale = np.where(
            chroma > 1e-6, target_chroma / np.maximum(chroma, 1e-6), np.float32(1.0)
        )

        adjusted = oklab_to_rgb(
            np.stack(
                [lightness, a_channel * chroma_scale, b_channel * chroma_scale], axis=-1
            )
        ).reshape(shape)
        result = adjusted + excess
        return np.maximum(result, np.float32(0.0)).astype(np.float32, copy=False)
