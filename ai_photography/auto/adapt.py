"""根据照片影调 / 色彩状态自适应自动调色力度。

分析在缩小后的 16-bit 量化代理上进行，只读取像素、不改图。已经曝光正常、
暗部打开、高光未裁切、彩度适中的照片会降低全局与局部力度，避免过度处理；
死黑、欠曝、高光裁切或寡淡的照片保持或提高修复力度。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from ..core.image import ImageData
from ..core.oklab import rgb_to_oklab

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
_ANALYSIS_MAX_SIDE = 256
_QUANT_LEVELS = 65535.0


@dataclass(frozen=True)
class AutoToneStats:
    """自动调色使用的照片状态摘要（16-bit 量化代理）。"""

    p05: float
    p50: float
    p95: float
    mean: float
    dark_fraction: float
    clip_fraction: float
    mean_chroma: float
    contrast: float
    already_good: bool
    base_gain: float
    vibrance_gain: float
    glow_gain: float
    shadow_gain: float
    highlight_gain: float
    sky_gain: float
    foliage_gain: float

    def to_dict(self) -> dict[str, Any]:
        """转换为 JSON 友好字典。"""
        return {
            "p05": round(self.p05, 6),
            "p50": round(self.p50, 6),
            "p95": round(self.p95, 6),
            "mean": round(self.mean, 6),
            "dark_fraction": round(self.dark_fraction, 6),
            "clip_fraction": round(self.clip_fraction, 6),
            "mean_chroma": round(self.mean_chroma, 6),
            "contrast": round(self.contrast, 6),
            "already_good": self.already_good,
            "base_gain": round(self.base_gain, 6),
            "vibrance_gain": round(self.vibrance_gain, 6),
            "glow_gain": round(self.glow_gain, 6),
            "shadow_gain": round(self.shadow_gain, 6),
            "highlight_gain": round(self.highlight_gain, 6),
            "sky_gain": round(self.sky_gain, 6),
            "foliage_gain": round(self.foliage_gain, 6),
        }


def _sample_quantized_pixels(pixels: np.ndarray, max_side: int) -> np.ndarray:
    height, width = pixels.shape[:2]
    scale = min(1.0, float(max_side) / float(max(height, width)))
    new_width = max(1, int(round(width * scale)))
    new_height = max(1, int(round(height * scale)))
    if (new_width, new_height) == (width, height):
        sampled = np.asarray(pixels, dtype=np.float32)
    else:
        sampled = cv2.resize(
            np.asarray(pixels, dtype=np.float32),
            (new_width, new_height),
            interpolation=cv2.INTER_AREA,
        ).astype(np.float32, copy=False)
    encoded = np.clip(sampled, 0.0, 1.0)
    quantized = np.rint(encoded * _QUANT_LEVELS).astype(np.uint16)
    restored = quantized.astype(np.float32) / np.float32(_QUANT_LEVELS)
    return np.where(sampled > 1.0, sampled, restored).astype(np.float32, copy=False)


def analyze_auto_tone(
    image: ImageData,
    *,
    max_side: int = _ANALYSIS_MAX_SIDE,
) -> AutoToneStats:
    """从只读图像估计自动调色所需的影调 / 色彩状态与力度增益。

    Args:
        image: 只读输入图像。
        max_side: 分析代理长边上限，默认 256。

    Returns:
        :class:`AutoToneStats`；``already_good`` 为真时各项增益明显低于 1。

    Raises:
        TypeError: ``image`` 不是 ImageData，或 ``max_side`` 类型非法。
        ValueError: ``max_side`` 小于 16。
    """
    if not isinstance(image, ImageData):
        raise TypeError("image 必须是 ImageData。")
    if isinstance(max_side, bool) or not isinstance(max_side, int):
        raise TypeError("max_side 必须是 int。")
    if max_side < 16:
        raise ValueError("max_side 必须 >= 16。")

    sampled = _sample_quantized_pixels(image.pixels, max_side)
    luma = sampled @ _LUMA_WEIGHTS
    p05 = float(np.percentile(luma, 5))
    p50 = float(np.percentile(luma, 50))
    p95 = float(np.percentile(luma, 95))
    mean = float(luma.mean())
    dark_fraction = float((luma < 0.02).mean())
    clip_fraction = float((np.max(sampled, axis=-1) >= 0.995).mean())
    contrast = float(p95 - p05)
    lab = rgb_to_oklab(np.minimum(sampled, np.float32(1.0)))
    mean_chroma = float(np.hypot(lab[:, :, 1], lab[:, :, 2]).mean())

    already_good = (
        p05 >= 0.08
        and p95 <= 0.90
        and dark_fraction < 0.005
        and clip_fraction < 0.002
        and 0.32 <= mean <= 0.58
        and 0.045 <= mean_chroma <= 0.14
        and 0.28 <= contrast <= 0.62
    )
    if already_good:
        base_gain = 0.28
        vibrance_gain = 0.28
        glow_gain = 0.0
        shadow_gain = 0.30
        highlight_gain = 0.30
        sky_gain = 0.35
        foliage_gain = 0.28
    else:
        base_gain = 1.0
        vibrance_gain = 1.0
        glow_gain = 1.0
        shadow_gain = 1.0
        highlight_gain = 1.0
        sky_gain = 1.0
        foliage_gain = 1.0

    return AutoToneStats(
        p05=p05,
        p50=p50,
        p95=p95,
        mean=mean,
        dark_fraction=dark_fraction,
        clip_fraction=clip_fraction,
        mean_chroma=mean_chroma,
        contrast=contrast,
        already_good=already_good,
        base_gain=float(base_gain),
        vibrance_gain=float(vibrance_gain),
        glow_gain=float(glow_gain),
        shadow_gain=float(shadow_gain),
        highlight_gain=float(highlight_gain),
        sky_gain=float(sky_gain),
        foliage_gain=float(foliage_gain),
    )


__all__ = ["AutoToneStats", "analyze_auto_tone"]
