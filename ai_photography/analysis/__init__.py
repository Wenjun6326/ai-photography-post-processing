"""基础图像分析：直方图、影调 / 色彩 / 质量统计，以及可插拔分析模型接口。"""

from .histogram import (
    Histogram,
    channel_histogram,
    luminance_histogram,
    luminance_values,
    rgb_histograms,
)
from .image_analyzer import (
    AnalysisError,
    BasicStats,
    ColorStats,
    Histograms,
    ImageAnalysis,
    ImageAnalyzer,
    ProviderResult,
    QualityStats,
    ToneStats,
    analyze_image,
)
from .providers import AnalysisProvider

__all__ = [
    "AnalysisError",
    "AnalysisProvider",
    "BasicStats",
    "ColorStats",
    "Histogram",
    "Histograms",
    "ImageAnalysis",
    "ImageAnalyzer",
    "ProviderResult",
    "QualityStats",
    "ToneStats",
    "analyze_image",
    "channel_histogram",
    "luminance_histogram",
    "luminance_values",
    "rgb_histograms",
]
