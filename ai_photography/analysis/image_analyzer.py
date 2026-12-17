"""不依赖大型模型的基础图像分析器。

内置能力全部是传统、可解释的 CPU 统计：

* 影调：亮度均值 / 中位数 / 标准差、百分位、阴影 / 中间调 / 高光占比、通道裁切占比、
  动态范围（P99-P01）与亮度直方图熵；
* 色彩：RGB 均值、平均饱和度与标准差、冷暖平衡、中性色占比、主色相；
* 基础质量：Laplacian 方差（锐度）、高频残差的 MAD 噪声估计；
* 直方图：亮度与 R / G / B 通道直方图。

这些都是事实统计或启发式指标，不等于审美判断，也不代表曝光一定"正确"。
未来训练好的模型可通过 :class:`~ai_photography.analysis.providers.AnalysisProvider`
注入，结果合并到报告的 ``providers`` 字段；当前阶段不内置任何模型。
"""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping
from dataclasses import asdict, dataclass
from typing import Any, Sequence

import cv2
import numpy as np

from ..core.image import ImageData
from .histogram import (
    Histogram,
    _as_display_pixels,
    _histogram_from_values,
    _validate_bins,
)
from .providers import AnalysisProvider

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
_SHADOW_THRESHOLD = 0.25
_HIGHLIGHT_THRESHOLD = 0.75
_NEUTRAL_SATURATION_THRESHOLD = 0.10
_HUE_HISTOGRAM_BINS = 36
_MAD_TO_SIGMA = 0.6744897501960817


class AnalysisError(Exception):
    """分析过程或分析提供器执行失败。"""


@dataclass(frozen=True)
class BasicStats:
    """图像基础信息。"""

    width: int
    height: int
    megapixels: float
    aspect_ratio: float
    has_alpha: bool
    source_format: str | None
    source_dtype: str | None


@dataclass(frozen=True)
class ToneStats:
    """曝光 / 影调分布统计。

    阴影 / 中间调 / 高光按感知亮度阈值 0.25 / 0.75 划分。``dark_clipped_fraction``
    表示任一通道为 0 的像素占比，``bright_clipped_fraction`` 表示任一通道为 1 的
    像素占比（即逐通道裁切，而不是仅看亮度）。
    """

    mean_luminance: float
    median_luminance: float
    std_luminance: float
    luminance_p01: float
    luminance_p05: float
    luminance_p95: float
    luminance_p99: float
    shadows_fraction: float
    midtones_fraction: float
    highlights_fraction: float
    dark_clipped_fraction: float
    bright_clipped_fraction: float
    dynamic_range: float
    tonal_entropy_bits: float


@dataclass(frozen=True)
class ColorStats:
    """RGB、饱和度、冷暖与色相统计。

    ``warm_cool_balance = (mean_red - mean_blue) / (mean_red + mean_blue)``，范围
    [-1, 1]，正值偏暖、负值偏冷。``dominant_hue_degrees`` 是饱和度 >= 0.10 的
    像素按饱和度加权后、在 36 个 10° 色相区间内的峰值区间中心；图像没有足够
    彩色的像素时为 None。
    """

    mean_red: float
    mean_green: float
    mean_blue: float
    mean_saturation: float
    saturation_std: float
    warm_cool_balance: float
    neutral_fraction: float
    dominant_hue_degrees: float | None


@dataclass(frozen=True)
class QualityStats:
    """基础无参考质量指标（启发式，不是审美评分）。

    * ``sharpness_laplacian_variance``：亮度图 Laplacian 响应方差，越大表示边缘越强；
      该指标与图像分辨率、内容有关，不宜跨尺寸直接比较；
    * ``noise_sigma_estimate``：亮度图减去高斯低通后的残差中位绝对偏差换算出的
      噪声 sigma 估计（单位与 [0,1] 亮度一致），对边缘相对稳健。
    """

    sharpness_laplacian_variance: float
    noise_sigma_estimate: float


@dataclass(frozen=True)
class Histograms:
    """亮度与 RGB 通道直方图集合。"""

    luminance: Histogram
    red: Histogram
    green: Histogram
    blue: Histogram

    @property
    def bins(self) -> int:
        """直方图分箱数（四个通道一致）。"""
        return self.luminance.bins

    def to_dict(self) -> dict[str, Any]:
        return {
            "bins": self.bins,
            "luminance": self.luminance.to_dict(),
            "red": self.red.to_dict(),
            "green": self.green.to_dict(),
            "blue": self.blue.to_dict(),
        }


@dataclass(frozen=True)
class ProviderResult:
    """外部分析提供器的结果。"""

    provider: str
    data: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {"provider": self.provider, "data": copy.deepcopy(self.data)}


@dataclass(frozen=True)
class ImageAnalysis:
    """完整的图像分析报告（不可变、可 JSON 序列化）。"""

    basic: BasicStats
    tone: ToneStats
    color: ColorStats
    quality: QualityStats
    histograms: Histograms | None = None
    provider_results: tuple[ProviderResult, ...] = ()

    def to_dict(self) -> dict[str, Any]:
        """转换为可 JSON 序列化的字典（直方图 counts 转为列表）。"""
        return {
            "basic": asdict(self.basic),
            "tone": asdict(self.tone),
            "color": asdict(self.color),
            "quality": asdict(self.quality),
            "histograms": self.histograms.to_dict() if self.histograms is not None else None,
            "providers": [result.to_dict() for result in self.provider_results],
        }

    def to_json(self, *, indent: int | None = 2) -> str:
        """转换为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, allow_nan=False, indent=indent)


class ImageAnalyzer:
    """基础图像分析器，可选注入外部分析提供器。

    Args:
        providers: 实现了 ``analyze(image) -> Mapping`` 且具有 ``name`` 属性的对象；
            当前不内置任何提供器。提供器结果只在 ``analyze(..., include_providers=True)``
            时执行并记录。
        histogram_bins: 直方图分箱数（2-1024，默认 256），也用于亮度熵计算。
    """

    def __init__(
        self,
        providers: Sequence[AnalysisProvider] = (),
        *,
        histogram_bins: int = 256,
    ) -> None:
        self._providers = tuple(providers)
        self._bins = _validate_bins(histogram_bins)

    @property
    def providers(self) -> tuple[AnalysisProvider, ...]:
        """已配置的分析提供器（只读元组）。"""
        return self._providers

    @property
    def histogram_bins(self) -> int:
        """直方图分箱数。"""
        return self._bins

    def analyze(
        self,
        image: ImageData,
        *,
        include_histograms: bool = True,
        include_providers: bool = True,
    ) -> ImageAnalysis:
        """分析一张只读图像，返回 :class:`ImageAnalysis`。

        Args:
            image: 只读输入图像。
            include_histograms: 是否在报告中返回 RGB 通道直方图（亮度直方图总是
                内部计算用于熵；为 False 时报告中的 ``histograms`` 为 None）。
            include_providers: 是否执行已配置的外部提供器。

        Raises:
            TypeError: ``image`` 不是 :class:`ImageData`。
            AnalysisError: 提供器缺失必要属性、执行失败、返回非映射或不可 JSON
                序列化的结果。
        """
        if not isinstance(image, ImageData):
            raise TypeError("ImageAnalyzer.analyze 的输入必须是 ImageData。")

        pixels = _as_display_pixels(image)
        height, width = pixels.shape[:2]

        basic = BasicStats(
            width=image.width,
            height=image.height,
            megapixels=float((image.width * image.height) / 1_000_000.0),
            aspect_ratio=float(image.width / image.height),
            has_alpha=image.has_alpha,
            source_format=image.source_format,
            source_dtype=image.source_dtype,
        )

        luma = np.clip(pixels @ _LUMA_WEIGHTS, 0.0, 1.0).astype(np.float32, copy=False)
        p01, p05, p50, p95, p99 = (
            float(value) for value in np.percentile(luma, [1.0, 5.0, 50.0, 95.0, 99.0])
        )
        shadows = luma < np.float32(_SHADOW_THRESHOLD)
        highlights = luma >= np.float32(_HIGHLIGHT_THRESHOLD)
        shadows_fraction = float(shadows.mean())
        highlights_fraction = float(highlights.mean())
        midtones_fraction = float(1.0 - shadows_fraction - highlights_fraction)

        luminance_hist = _histogram_from_values(luma, "luminance", self._bins)
        counts = np.asarray(luminance_hist.counts, dtype=np.float64)
        probabilities = counts[counts > 0] / float(luminance_hist.total)
        tonal_entropy_bits = float(max(0.0, -np.sum(probabilities * np.log2(probabilities))))

        pixel_count = float(height * width)
        red_channel = pixels[:, :, 0]
        green_channel = pixels[:, :, 1]
        blue_channel = pixels[:, :, 2]
        dark_clipped_fraction = float(
            np.count_nonzero(
                (red_channel <= 0.0) | (green_channel <= 0.0) | (blue_channel <= 0.0)
            )
            / pixel_count
        )
        bright_clipped_fraction = float(
            np.count_nonzero(
                (red_channel >= 1.0) | (green_channel >= 1.0) | (blue_channel >= 1.0)
            )
            / pixel_count
        )

        tone = ToneStats(
            mean_luminance=float(luma.mean()),
            median_luminance=p50,
            std_luminance=float(luma.std()),
            luminance_p01=p01,
            luminance_p05=p05,
            luminance_p95=p95,
            luminance_p99=p99,
            shadows_fraction=shadows_fraction,
            midtones_fraction=midtones_fraction,
            highlights_fraction=highlights_fraction,
            dark_clipped_fraction=dark_clipped_fraction,
            bright_clipped_fraction=bright_clipped_fraction,
            dynamic_range=float(p99 - p01),
            tonal_entropy_bits=tonal_entropy_bits,
        )

        mean_red = float(pixels[:, :, 0].mean())
        mean_green = float(pixels[:, :, 1].mean())
        mean_blue = float(pixels[:, :, 2].mean())
        channel_sum = mean_red + mean_blue
        warm_cool_balance = (
            float((mean_red - mean_blue) / channel_sum) if channel_sum > 1e-7 else 0.0
        )

        hsv = cv2.cvtColor(np.ascontiguousarray(pixels), cv2.COLOR_RGB2HSV)
        saturation = hsv[:, :, 1]
        mean_saturation = float(saturation.mean())
        saturation_std = float(saturation.std())
        neutral_fraction = float((saturation < np.float32(_NEUTRAL_SATURATION_THRESHOLD)).mean())
        colored = saturation >= np.float32(_NEUTRAL_SATURATION_THRESHOLD)
        dominant_hue: float | None = None
        if bool(colored.any()):
            hues = hsv[:, :, 0][colored]
            hue_weights = saturation[colored].astype(np.float64)
            hue_index = (hues * np.float32(_HUE_HISTOGRAM_BINS / 360.0)).astype(np.int32)
            np.clip(hue_index, 0, _HUE_HISTOGRAM_BINS - 1, out=hue_index)
            hue_hist = np.bincount(
                hue_index, weights=hue_weights, minlength=_HUE_HISTOGRAM_BINS
            )
            peak = int(np.argmax(hue_hist))
            dominant_hue = float((peak + 0.5) * (360.0 / _HUE_HISTOGRAM_BINS))

        color = ColorStats(
            mean_red=mean_red,
            mean_green=mean_green,
            mean_blue=mean_blue,
            mean_saturation=mean_saturation,
            saturation_std=saturation_std,
            warm_cool_balance=warm_cool_balance,
            neutral_fraction=neutral_fraction,
            dominant_hue_degrees=dominant_hue,
        )

        if min(height, width) >= 3:
            luma_contiguous = np.ascontiguousarray(luma)
            laplacian = cv2.Laplacian(
                luma_contiguous, cv2.CV_32F, ksize=3, borderType=cv2.BORDER_REFLECT
            )
            residual = luma_contiguous - cv2.GaussianBlur(
                luma_contiguous, (0, 0), sigmaX=1.0, sigmaY=1.0, borderType=cv2.BORDER_REFLECT
            )
            sharpness = float(laplacian.var())
            noise_sigma = float(np.median(np.abs(residual)) / _MAD_TO_SIGMA)
        else:
            sharpness = 0.0
            noise_sigma = 0.0

        quality = QualityStats(
            sharpness_laplacian_variance=sharpness,
            noise_sigma_estimate=noise_sigma,
        )

        histograms: Histograms | None = None
        if include_histograms:
            histograms = Histograms(
                luminance=luminance_hist,
                red=_histogram_from_values(pixels[:, :, 0], "red", self._bins),
                green=_histogram_from_values(pixels[:, :, 1], "green", self._bins),
                blue=_histogram_from_values(pixels[:, :, 2], "blue", self._bins),
            )

        provider_results: tuple[ProviderResult, ...] = ()
        if include_providers and self._providers:
            results: list[ProviderResult] = []
            for provider in self._providers:
                name = getattr(provider, "name", None)
                analyze_method = getattr(provider, "analyze", None)
                if not isinstance(name, str) or not name.strip():
                    raise AnalysisError("AnalysisProvider 必须具有非空字符串 name 属性。")
                if not callable(analyze_method):
                    raise AnalysisError(f"AnalysisProvider {name!r} 缺少可调用的 analyze(image) 方法。")
                try:
                    raw_result = analyze_method(image)
                except Exception as exc:
                    raise AnalysisError(f"分析提供器 {name!r} 执行失败：{exc}") from exc
                if not isinstance(raw_result, Mapping):
                    raise AnalysisError(
                        f"分析提供器 {name!r} 必须返回映射类型，实际返回 {type(raw_result).__name__}。"
                    )
                try:
                    normalized = json.loads(
                        json.dumps(dict(raw_result), ensure_ascii=False, allow_nan=False)
                    )
                except (TypeError, ValueError) as exc:
                    raise AnalysisError(
                        f"分析提供器 {name!r} 的结果必须可 JSON 序列化且不包含 NaN / 无穷大：{exc}"
                    ) from exc
                if not isinstance(normalized, dict):
                    raise AnalysisError(f"分析提供器 {name!r} 的结果必须序列化为 JSON 对象。")
                results.append(ProviderResult(provider=name, data=normalized))
            provider_results = tuple(results)

        return ImageAnalysis(
            basic=basic,
            tone=tone,
            color=color,
            quality=quality,
            histograms=histograms,
            provider_results=provider_results,
        )


def analyze_image(
    image: ImageData,
    *,
    include_histograms: bool = True,
    include_providers: bool = True,
    providers: Sequence[AnalysisProvider] = (),
    histogram_bins: int = 256,
) -> ImageAnalysis:
    """便捷函数：用默认分析器（可带提供器）分析一张图像。"""
    analyzer = ImageAnalyzer(providers, histogram_bins=histogram_bins)
    return analyzer.analyze(
        image,
        include_histograms=include_histograms,
        include_providers=include_providers,
    )
