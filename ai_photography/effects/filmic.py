"""胶片柔调（Filmic Tone）：有抬黑、阴影托举、高光肩部和柔和中段对比的影调映射。

设计动机（来自摄影 / 电影调色与视觉感知研究）：

* 胶片特性曲线不是硬截断，而是由趾部（toe）、线性段、肩部（shoulder）组成；
  肩部让高光柔和滚降，趾部 / 黑位抬升让暗部保留"空气感"，避免死黑；
* Ansel Adams 的分区系统强调纹理范围（Zone II–VIII）与高光 / 阴影细节；
  自然感研究也把阴影细节、记忆色（肤色 / 草地 / 天空）、色彩丰富度与锐度
  视为关键因素；
* 局部 tone mapping 容易在高反差边缘产生光晕（halo）；本效果只做**逐像素**
  亮度曲线与色度压缩，不引入空间模糊，因此不会产生锐化 / 光晕伪影。

算法（在 sRGB 编码亮度上，逐像素）：

1. 高光肩部：在 ``pivot=0.75`` 以上用 ``pivot + (x-pivot)/(1+k(x-pivot))`` 柔和压缩；
2. 中段对比：``t + contrast * t(1-t)(t-0.5)`` 的柔和 S 形，端点保持不变；
3. 阴影托举：亮度幂次 ``t ** (1 - 0.42 * shadow_lift * strength)``；
4. 黑位抬升：``floor + (1-floor) * t``，其中 ``floor = black_lift * strength``；
5. 保持色相 / 彩度比例地把亮度映射回 RGB；高光区按 ``highlight_desaturation``
   逐渐降彩度，避免高光"油腻"、荧光色以及通道率先溢出；
6. 超 sRGB 色域时把彩度向当前亮度柔和收缩，而不是逐通道硬裁剪。

参数意义：strength=0 为恒等；典型柔调 strength≈0.8–1.1、black_lift≈0.018–0.03、
shadow_lift≈0.20–0.32、highlight_rolloff≈0.42–0.55、contrast≈0.1–0.35。
高光柔化、抬黑不是"加灰"：纯黑会落在黑位（如 0.018），纯白会落在约 0.92–0.95
的柔和白，保留层次与空气感。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..adjustments.base import (
    prepare_pixels,
    register_adjustment,
    validate_parameter,
)
from .base import VisualEffect, smoothstep01

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

_HIGHLIGHT_PIVOT = 0.75
_ROLLOFF_GAIN = 3.5
_SHADOW_GAIN = 0.42
_DESAT_START = 0.68
_DESAT_SPAN = 0.32


@register_adjustment
@dataclass(frozen=True)
class FilmicToneEffect(VisualEffect):
    """胶片柔调：抬黑位、托阴影、柔和高光肩部、中段温和对比与高光降彩度。

    Attributes:
        strength: 整体强度，范围 ``[0, 1]``，0 表示不变。
        black_lift: 输出黑位抬升，范围 ``[0, 0.15]``，默认 0.018；0 时仍会应用曲线，
            但黑位不额外抬升。建议 0.012–0.04，避免死黑的同时不显得"发灰"。
        shadow_lift: 阴影 / 暗部托举，范围 ``[0, 1]``，默认 0.25；越大暗部越通透，
            但过大会显得平。典型 0.15–0.35。
        highlight_rolloff: 高光肩部压缩，范围 ``[0, 1]``，默认 0.50；越大高光越柔和、
            越早进入肩部。典型 0.35–0.65。
        contrast: 中段柔和对比，范围 ``[-0.8, 0.8]``，默认 0.15；正值略增层次，
            负值更柔；端点与黑位 / 高光肩部受保护，不会造成死黑或硬截断。
        highlight_desaturation: 高光降彩度，范围 ``[0, 1]``，默认 0.20；越高高光越接近
            柔和的白，减少荧光 / 油腻感；典型 0.15–0.30。
    """

    strength: float = 0.0
    black_lift: float = 0.018
    shadow_lift: float = 0.25
    highlight_rolloff: float = 0.50
    contrast: float = 0.15
    highlight_desaturation: float = 0.20

    type_name = "filmic_tone"
    display_name = "胶片柔调"
    effect_family = "tone"

    def __post_init__(self) -> None:
        for name, minimum, maximum in (
            ("strength", 0.0, 1.0),
            ("black_lift", 0.0, 0.15),
            ("shadow_lift", 0.0, 1.0),
            ("highlight_rolloff", 0.0, 1.0),
            ("contrast", -0.8, 0.8),
            ("highlight_desaturation", 0.0, 1.0),
        ):
            object.__setattr__(
                self,
                name,
                validate_parameter(name, getattr(self, name), minimum=minimum, maximum=maximum),
            )

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """逐像素胶片柔调：柔和肩部 + 抬黑托阴影 + 柔和中段对比 + 高光降彩度。"""
        array = prepare_pixels(pixels)
        if self.strength == 0.0:
            return array.copy()

        strength = float(self.strength)
        luminance = array @ _LUMA_WEIGHTS

        # 1) 高光肩部（仅对 [0, 1] 底座应用肩部压缩；>1.0 的超白高光余量按斜率平滑保留，
        #    避免在此处硬截断到 1.0，使后续局部高光回收节点仍能找回超白细节）
        base_luma = np.minimum(luminance, np.float32(1.0))
        super_white = np.maximum(luminance - np.float32(1.0), np.float32(0.0))
        rolloff = np.float32(_ROLLOFF_GAIN * self.highlight_rolloff * strength)
        above = np.maximum(base_luma - np.float32(_HIGHLIGHT_PIVOT), np.float32(0.0))
        mapped = np.where(
            base_luma > np.float32(_HIGHLIGHT_PIVOT),
            np.float32(_HIGHLIGHT_PIVOT)
            + above / (np.float32(1.0) + rolloff * above),
            base_luma,
        )
        mapped = np.clip(mapped, np.float32(0.0), np.float32(1.0))

        # 2) 中段柔和 S 曲线（端点保持，不推黑 / 推白）
        contrast = np.float32(self.contrast * strength)
        if contrast != 0.0:
            mapped = np.clip(
                mapped
                + contrast * mapped * (np.float32(1.0) - mapped) * (mapped - np.float32(0.5)),
                np.float32(0.0),
                np.float32(1.0),
            )

        # 3) 阴影托举（gamma < 1 抬暗部；0 仍映射到 0，随后由黑位抬升）
        gamma = np.float32(1.0 - _SHADOW_GAIN * self.shadow_lift * strength)
        mapped = np.power(mapped, gamma).astype(np.float32, copy=False)

        # 4) 黑位抬升：纯黑不再落到 0；>1.0 的超白高光余量平滑延续在肩部端点之上
        floor = np.float32(self.black_lift * strength)
        headroom_gain = np.float32(1.0) / (np.float32(1.0) + np.float32(0.35) * rolloff)
        mapped_luminance = (
            floor + (np.float32(1.0) - floor) * mapped + super_white * headroom_gain
        )

        # 5) 保持色相 / 彩度比例映射回 RGB；纯黑区域输出抬升后的中性黑位
        ratio = np.where(
            luminance > np.float32(1e-6),
            mapped_luminance / np.maximum(luminance, np.float32(1e-6)),
            np.float32(0.0),
        )
        result = array * ratio[:, :, np.newaxis]
        result = np.where(
            (luminance <= np.float32(1e-6))[:, :, np.newaxis],
            mapped_luminance[:, :, np.newaxis],
            result,
        )

        # 6) 高光渐进降彩度：让高光柔和落向白，而不是先撞单通道上限
        desaturation = np.float32(self.highlight_desaturation * strength)
        if desaturation > 0.0:
            highlight_weight = smoothstep01(
                np.clip(
                    (mapped_luminance - np.float32(_DESAT_START)) / np.float32(_DESAT_SPAN),
                    np.float32(0.0),
                    np.float32(1.0),
                )
            )
            chroma_scale = np.float32(1.0) - desaturation * highlight_weight
            luma = mapped_luminance[:, :, np.newaxis]
            result = luma + (result - luma) * chroma_scale[:, :, np.newaxis]

        # 7) 色域柔和压缩（对 <=1.0 的常规亮度保持 [0, 1] 色域；对 >1.0 的超白高光保留其余量上限）
        ceiling = np.maximum(np.float32(1.0), mapped_luminance)
        maximum = np.maximum(np.maximum(result[:, :, 0], result[:, :, 1]), result[:, :, 2])
        minimum = np.minimum(np.minimum(result[:, :, 0], result[:, :, 1]), result[:, :, 2])
        high_scale = np.where(
            (maximum > ceiling) & (maximum > mapped_luminance),
            (ceiling - mapped_luminance) / np.maximum(maximum - mapped_luminance, 1e-6),
            1.0,
        )
        low_scale = np.where(
            (minimum < 0.0) & (minimum < mapped_luminance),
            mapped_luminance / np.maximum(mapped_luminance - minimum, 1e-6),
            1.0,
        )
        gamut_scale = np.clip(np.minimum(high_scale, low_scale), 0.0, 1.0)
        luma = mapped_luminance[:, :, np.newaxis]
        result = luma + (result - luma) * gamut_scale[:, :, np.newaxis]
        return np.clip(result, 0.0, ceiling[:, :, np.newaxis]).astype(np.float32, copy=False)
