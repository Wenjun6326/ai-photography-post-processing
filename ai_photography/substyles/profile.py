"""子风格参考用的可解释风格度量（只读分析，不修改图像、不做审美判断）。

第九阶段不直接把摄影师名字变成参数标签，也不训练模型；它先提供一组可复现的
度量，用来回答用户提出的三类操作逻辑问题：

1. **暗部过渡策略**：暗部有多深、是否死黑、暗部内部是否留有余地、高光如何回收；
2. **清晰度分配方式**：细节 / 微对比是集中在某些明度带或区域，还是均匀铺开；
3. **冷暖面积比例**：暖色与冷色各占多少面积、分别出现在高光还是阴影里。

再加上色彩复杂度、色相多样性、单色判定等指标，形成 :class:`StyleProfile`。
这些指标是**代理量（proxies）**，不是审美评分，也不能单独证明“像某位摄影师”。
真正的子风格约束应在本地参考集上校准（见 ``calibration.py``），并人工检查样本
是否来自不同场景、是否稳定出现；不要用参考集的最小 / 最大值直接宣称是艺术标准。

实现约定：

* 分析前把图像长边缩到 ``max_side``（默认 1024，不放大），以便不同尺寸的参考图 /
  成片在相近尺度上比较清晰度；原始宽高仍会记录；
* 亮度使用显示空间 sRGB 的 Rec.709 亮度权重，与 ``ImageAnalysis`` / 蒙版启发式
  的亮度口径一致；色度 / 色相使用 OKLab；
* 清晰度用亮度高通残差（细尺度 sigma=1.2、粗尺度 sigma=6.0）作为“局部细节能量”
  的代理；它不是人眼清晰度模型，也不测量“主体是否锐”本身；
* 暖色 = OKLab 色相 330°–360° 或 0°–110° 且彩度 >= 0.03；冷色 = 170°–290°；
  其余有色像素记为 other，低彩度记为 neutral。阈值是工程近似，不是严格色彩学分类；
* 支持可选的“应更清晰区域”蒙版（例如主体 / 屏幕 / 反射 / 光斑），输出蒙版内外的
  细节能量比 :attr:`ClarityProfile.mask_detail_ratio`；没有蒙版时相关字段为 None；
* 本模块只读 :class:`ImageData` 与 :class:`Mask`；不读写原图文件、不生成内容、
  不调用网络或模型。
"""

from __future__ import annotations

import json
import math
from dataclasses import dataclass
from typing import Any

import cv2
import numpy as np

from ..core.image import ImageData
from ..core.oklab import rgb_to_oklab
from ..masks.base import Mask
from ..masks.heuristic import is_monochrome_pixels
from .errors import StyleProfileError

DEFAULT_MAX_SIDE = 1024
MIN_MAX_SIDE = 64
MAX_MAX_SIDE = 8192

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
_SHADOW_LUMA = 0.25
_HIGHLIGHT_LUMA = 0.75
_DEEP_SHADOW_LUMA = 0.02
_DETAIL_PRE_SIGMA = 1.1
_DETAIL_MID_SIGMA = 2.8
_DETAIL_COARSE_SIGMA = 6.0
_COLORED_CHROMA = 0.03
_WARM_HUE_RANGES: tuple[tuple[float, float], ...] = ((330.0, 360.0), (0.0, 110.0))
_COOL_HUE_RANGE: tuple[float, float] = (170.0, 290.0)
_HUE_BINS = 24
_EPSILON = 1e-6


@dataclass(frozen=True)
class ToneProfile:
    """影调与暗部过渡统计（亮度为 sRGB 编码值的 Rec.709 亮度）。"""

    mean_luminance: float
    median_luminance: float
    std_luminance: float
    luminance_p01: float
    luminance_p05: float
    luminance_p25: float
    luminance_p75: float
    luminance_p95: float
    luminance_p99: float
    shadow_fraction: float
    midtone_fraction: float
    highlight_fraction: float
    deep_shadow_fraction: float
    clipped_dark_fraction: float
    clipped_bright_fraction: float
    dynamic_range: float
    shadow_span: float
    highlight_span: float
    tonal_entropy_bits: float

    def to_dict(self) -> dict[str, float]:
        """转换为 JSON 友好的字典。"""
        return {
            "mean_luminance": self.mean_luminance,
            "median_luminance": self.median_luminance,
            "std_luminance": self.std_luminance,
            "luminance_p01": self.luminance_p01,
            "luminance_p05": self.luminance_p05,
            "luminance_p25": self.luminance_p25,
            "luminance_p75": self.luminance_p75,
            "luminance_p95": self.luminance_p95,
            "luminance_p99": self.luminance_p99,
            "shadow_fraction": self.shadow_fraction,
            "midtone_fraction": self.midtone_fraction,
            "highlight_fraction": self.highlight_fraction,
            "deep_shadow_fraction": self.deep_shadow_fraction,
            "clipped_dark_fraction": self.clipped_dark_fraction,
            "clipped_bright_fraction": self.clipped_bright_fraction,
            "dynamic_range": self.dynamic_range,
            "shadow_span": self.shadow_span,
            "highlight_span": self.highlight_span,
            "tonal_entropy_bits": self.tonal_entropy_bits,
        }


@dataclass(frozen=True)
class ClarityProfile:
    """细节 / 微对比的分配统计（清晰度代理，不是人眼清晰度模型）。

    Attributes:
        detail_energy_fine: 细尺度局部细节能量均值（亮度高通残差，sigma=1.2）。
        detail_energy_coarse: 粗尺度局部对比均值（sigma=6.0），反映较大明暗块。
        detail_energy_shadow: 暗部（亮度 < 0.25）内的平均细尺度细节能量。
        detail_energy_midtone: 中间调内的平均细尺度细节能量。
        detail_energy_highlight: 高光（亮度 >= 0.75）内的平均细尺度细节能量。
        detail_share_shadow: 全图细尺度细节能量落在暗部的比例。
        detail_share_midtone: 落在中间调的比例。
        detail_share_highlight: 落在高光的比例。
        center_detail_energy: 画面中央 50% 区域的细尺度细节能量。
        periphery_detail_energy: 外围区域的细尺度细节能量。
        center_periphery_detail_ratio: 中央 / 外围细节能量比（无外围时为 1.0）。
        mask_coverage: 提供的蒙版平均权重；未提供蒙版时为 None。
        mask_detail_energy: 蒙版内加权平均细节能量；无蒙版 / 蒙版全 0 时为 None。
        nonmask_detail_energy: 蒙版外加权平均细节能量；无蒙版 / 蒙版全 1 时为 None。
        mask_detail_ratio: 蒙版内 / 蒙版外细节能量比；任一侧不可用时为 None。
    """

    detail_energy_fine: float
    detail_energy_coarse: float
    detail_energy_shadow: float
    detail_energy_midtone: float
    detail_energy_highlight: float
    detail_share_shadow: float
    detail_share_midtone: float
    detail_share_highlight: float
    center_detail_energy: float
    periphery_detail_energy: float
    center_periphery_detail_ratio: float
    mask_coverage: float | None = None
    mask_detail_energy: float | None = None
    nonmask_detail_energy: float | None = None
    mask_detail_ratio: float | None = None

    @property
    def masked_in_out_ratio(self) -> float | None:
        return self.mask_detail_ratio

    def to_dict(self) -> dict[str, Any]:
        """转换为 JSON 友好的字典。"""
        return {
            "detail_energy_fine": self.detail_energy_fine,
            "detail_energy_coarse": self.detail_energy_coarse,
            "detail_energy_shadow": self.detail_energy_shadow,
            "detail_energy_midtone": self.detail_energy_midtone,
            "detail_energy_highlight": self.detail_energy_highlight,
            "detail_share_shadow": self.detail_share_shadow,
            "detail_share_midtone": self.detail_share_midtone,
            "detail_share_highlight": self.detail_share_highlight,
            "center_detail_energy": self.center_detail_energy,
            "periphery_detail_energy": self.periphery_detail_energy,
            "center_periphery_detail_ratio": self.center_periphery_detail_ratio,
            "mask_coverage": self.mask_coverage,
            "mask_detail_energy": self.mask_detail_energy,
            "nonmask_detail_energy": self.nonmask_detail_energy,
            "mask_detail_ratio": self.mask_detail_ratio,
        }


@dataclass(frozen=True)
class ColorProfile:
    """OKLab 色彩、冷暖面积与色相复杂度统计。

    ``warm_area_fraction + cool_area_fraction + neutral_area_fraction +
    other_hue_area_fraction`` 约为 1。暖色 / 冷色按 OKLab 色相区间分类，且只对
    彩度 >= 0.03 的像素计数；绿色 / 紫红等落在区间外的记为 other。

    Attributes:
        mean_chroma: OKLab 彩度均值。
        chroma_std: OKLab 彩度标准差。
        chroma_p95: OKLab 彩度 P95。
        colored_fraction: 彩度 >= 0.03 的像素占比。
        monochrome: 是否黑白 / 近黑白（与启发式蒙版同一判定口径）。
        warm_area_fraction: 暖色像素占全图面积比例。
        cool_area_fraction: 冷色像素占全图面积比例。
        neutral_area_fraction: 低彩度（中性）像素占全图面积比例。
        other_hue_area_fraction: 有色但落在暖 / 冷区间之外的像素占比。
        warm_cool_area_ratio: 暖色面积 / 冷色面积；冷色面积为 0 时为 None。
        warm_cool_balance: (暖 - 冷) / (暖 + 冷)，范围 [-1, 1]；均无时为 0。
        warm_highlight_fraction: 高光像素中属于暖色的比例（分母为所有高光）。
        cool_highlight_fraction: 高光像素中属于冷色的比例。
        warm_shadow_fraction: 暗部像素中属于暖色的比例（分母为所有暗部）。
        cool_shadow_fraction: 暗部像素中属于冷色的比例。
        hue_entropy_bits: 有色像素在 24 个色相桶上的香农熵（bits）。
        hue_entropy_normalized: 色相熵 / log2(24)，范围 [0, 1]。
        dominant_hue_degrees: 有色像素最多的 15° 色相桶中心；没有有色像素时为 None。
    """

    mean_chroma: float
    chroma_std: float
    chroma_p95: float
    colored_fraction: float
    monochrome: bool
    warm_area_fraction: float
    cool_area_fraction: float
    neutral_area_fraction: float
    other_hue_area_fraction: float
    warm_cool_area_ratio: float | None
    warm_cool_balance: float
    warm_highlight_fraction: float
    cool_highlight_fraction: float
    warm_shadow_fraction: float
    cool_shadow_fraction: float
    hue_entropy_bits: float
    hue_entropy_normalized: float
    dominant_hue_degrees: float | None

    def to_dict(self) -> dict[str, Any]:
        """转换为 JSON 友好的字典。"""
        return {
            "mean_chroma": self.mean_chroma,
            "chroma_std": self.chroma_std,
            "chroma_p95": self.chroma_p95,
            "colored_fraction": self.colored_fraction,
            "monochrome": self.monochrome,
            "warm_area_fraction": self.warm_area_fraction,
            "cool_area_fraction": self.cool_area_fraction,
            "neutral_area_fraction": self.neutral_area_fraction,
            "other_hue_area_fraction": self.other_hue_area_fraction,
            "warm_cool_area_ratio": self.warm_cool_area_ratio,
            "warm_cool_balance": self.warm_cool_balance,
            "warm_highlight_fraction": self.warm_highlight_fraction,
            "cool_highlight_fraction": self.cool_highlight_fraction,
            "warm_shadow_fraction": self.warm_shadow_fraction,
            "cool_shadow_fraction": self.cool_shadow_fraction,
            "hue_entropy_bits": self.hue_entropy_bits,
            "hue_entropy_normalized": self.hue_entropy_normalized,
            "dominant_hue_degrees": self.dominant_hue_degrees,
        }


@dataclass(frozen=True)
class MetricInfo:
    """一个风格度量的元数据（名称、类型、中文说明）。"""

    name: str
    kind: str
    description: str


@dataclass(frozen=True)
class StyleProfile:
    """一张图的完整风格度量（不可变、可严格 JSON 序列化）。"""

    source_width: int
    source_height: int
    analyzed_width: int
    analyzed_height: int
    tone: ToneProfile
    clarity: ClarityProfile
    color: ColorProfile

    def to_dict(self) -> dict[str, Any]:
        """转换为可严格 JSON 序列化的字典。"""
        return {
            "source_width": self.source_width,
            "source_height": self.source_height,
            "analyzed_width": self.analyzed_width,
            "analyzed_height": self.analyzed_height,
            "tone": self.tone.to_dict(),
            "clarity": self.clarity.to_dict(),
            "color": self.color.to_dict(),
        }

    def to_json(self, *, indent: int | None = 2) -> str:
        """转换为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, allow_nan=False, indent=indent)

    def to_metrics(self) -> dict[str, float | bool | None]:
        """展平为 ``"tone.*"`` / ``"clarity.*"`` / ``"color.*"`` 度量表。

        键名与 :data:`METRIC_INFO` 一致；可选字段（如缺少蒙版时的 mask_*）为 None。
        """
        metrics: dict[str, float | bool | None] = {}
        for group, group_dict in (
            ("tone", self.tone.to_dict()),
            ("clarity", self.clarity.to_dict()),
            ("color", self.color.to_dict()),
        ):
            for key, value in group_dict.items():
                metrics[f"{group}.{key}"] = value
        return metrics

    def metric(self, name: str) -> float | bool | None:
        """按展平名称读取一个度量。

        Raises:
            StyleProfileError: 名称未知。
        """
        if name not in METRIC_INFO:
            raise StyleProfileError(f"未知的风格度量 {name!r}。")
        return self.to_metrics()[name]


# 所有度量必须在这里有一项（kind 用于校准 / 约束检查；description 用于文本报告）。
_METRIC_DEFINITIONS: tuple[tuple[str, str, str], ...] = (
    ("tone.mean_luminance", "numeric", "平均亮度"),
    ("tone.median_luminance", "numeric", "亮度中位数"),
    ("tone.std_luminance", "numeric", "亮度标准差"),
    ("tone.luminance_p01", "numeric", "亮度 P01（黑位参考）"),
    ("tone.luminance_p05", "numeric", "亮度 P05（暗部开口）"),
    ("tone.luminance_p25", "numeric", "亮度 P25（暗部下界）"),
    ("tone.luminance_p75", "numeric", "亮度 P75（亮部下界）"),
    ("tone.luminance_p95", "numeric", "亮度 P95（高光位置）"),
    ("tone.luminance_p99", "numeric", "亮度 P99（高光余量）"),
    ("tone.shadow_fraction", "numeric", "暗部（亮度 < 0.25）面积比例"),
    ("tone.midtone_fraction", "numeric", "中间调（0.25–0.75）面积比例"),
    ("tone.highlight_fraction", "numeric", "高光（亮度 >= 0.75）面积比例"),
    ("tone.deep_shadow_fraction", "numeric", "死黑（亮度 < 0.02）面积比例"),
    ("tone.clipped_dark_fraction", "numeric", "任一通道为 0 的裁切比例"),
    ("tone.clipped_bright_fraction", "numeric", "任一通道为 1 的裁切比例"),
    ("tone.dynamic_range", "numeric", "动态范围 P99 - P01"),
    ("tone.shadow_span", "numeric", "暗部跨度 P25 - P05（暗部内部层次）"),
    ("tone.highlight_span", "numeric", "高光跨度 P95 - P75（亮部内部层次）"),
    ("tone.tonal_entropy_bits", "numeric", "亮度直方图熵（bits）"),
    ("clarity.detail_energy_fine", "numeric", "细尺度局部细节能量均值"),
    ("clarity.detail_energy_coarse", "numeric", "粗尺度局部对比均值"),
    ("clarity.detail_energy_shadow", "numeric", "暗部内细尺度细节能量"),
    ("clarity.detail_energy_midtone", "numeric", "中间调内细尺度细节能量"),
    ("clarity.detail_energy_highlight", "numeric", "高光内细尺度细节能量"),
    ("clarity.detail_share_shadow", "numeric", "细尺度细节能量落在暗部的比例"),
    ("clarity.detail_share_midtone", "numeric", "细尺度细节能量落在中间调的比例"),
    ("clarity.detail_share_highlight", "numeric", "细尺度细节能量落在高光的比例"),
    ("clarity.center_detail_energy", "numeric", "中央 50% 区域的细尺度细节能量"),
    ("clarity.periphery_detail_energy", "numeric", "外围区域的细尺度细节能量"),
    ("clarity.center_periphery_detail_ratio", "numeric", "中央 / 外围细节能量比"),
    ("clarity.mask_coverage", "numeric", "提供的“应更清晰区域”蒙版平均权重（无蒙版时为空）"),
    ("clarity.mask_detail_energy", "numeric", "蒙版内加权细节能量（无蒙版时为空）"),
    ("clarity.nonmask_detail_energy", "numeric", "蒙版外加权细节能量（无蒙版时为空）"),
    ("clarity.mask_detail_ratio", "numeric", "蒙版内 / 蒙版外细节能量比（无蒙版时为空）"),
    ("color.mean_chroma", "numeric", "OKLab 平均彩度"),
    ("color.chroma_std", "numeric", "OKLab 彩度标准差"),
    ("color.chroma_p95", "numeric", "OKLab 彩度 P95"),
    ("color.colored_fraction", "numeric", "彩度 >= 0.03 的像素占比"),
    ("color.monochrome", "bool", "是否黑白 / 近黑白"),
    ("color.warm_area_fraction", "numeric", "暖色面积占全图比例"),
    ("color.cool_area_fraction", "numeric", "冷色面积占全图比例"),
    ("color.neutral_area_fraction", "numeric", "低彩度中性面积比例"),
    ("color.other_hue_area_fraction", "numeric", "其他色相面积比例（非暖 / 冷 / 中性）"),
    ("color.warm_cool_area_ratio", "numeric", "暖色 / 冷色面积比（无冷色时为空）"),
    ("color.warm_cool_balance", "numeric", "冷暖面积平衡 (暖 - 冷) / (暖 + 冷)"),
    ("color.warm_highlight_fraction", "numeric", "高光中暖色比例"),
    ("color.cool_highlight_fraction", "numeric", "高光中冷色比例"),
    ("color.warm_shadow_fraction", "numeric", "暗部中暖色比例"),
    ("color.cool_shadow_fraction", "numeric", "暗部中冷色比例"),
    ("color.hue_entropy_bits", "numeric", "色相熵（bits，24 桶）"),
    ("color.hue_entropy_normalized", "numeric", "归一化色相熵 [0, 1]"),
    ("color.dominant_hue_degrees", "numeric", "主色相桶中心（度；无彩色时为空）"),
)
METRIC_INFO: dict[str, MetricInfo] = {
    name: MetricInfo(name=name, kind=kind, description=description)
    for name, kind, description in _METRIC_DEFINITIONS
}


def _require_image(image: object) -> ImageData:
    if not isinstance(image, ImageData):
        raise TypeError("style profile 的输入必须是 ImageData。")
    return image


def _resize_analyzed(
    pixels: np.ndarray, source_width: int, source_height: int, max_side: int
) -> tuple[np.ndarray, int, int]:
    """把显示像素缩小到长边不超过 ``max_side``（不放大）。"""
    longest = max(source_width, source_height)
    if longest <= max_side:
        return pixels, source_width, source_height
    scale = float(max_side) / float(longest)
    new_width = max(1, int(round(source_width * scale)))
    new_height = max(1, int(round(source_height * scale)))
    resized = cv2.resize(
        pixels,
        (new_width, new_height),
        interpolation=cv2.INTER_AREA,
    ).astype(np.float32, copy=False)
    resized = np.clip(resized, 0.0, 1.0)
    return np.ascontiguousarray(resized), new_width, new_height


def _resize_mask(mask: Mask, width: int, height: int) -> np.ndarray:
    weights = np.asarray(mask.weights, dtype=np.float32)
    if weights.shape == (height, width):
        return weights
    resized = cv2.resize(weights, (width, height), interpolation=cv2.INTER_AREA)
    return np.clip(resized, 0.0, 1.0).astype(np.float32, copy=False)


def _band_energy(detail: np.ndarray, band: np.ndarray) -> float:
    if not bool(band.any()):
        return 0.0
    return float(detail[band].mean())


def _band_share(detail: np.ndarray, band: np.ndarray, total: float) -> float:
    if total <= _EPSILON:
        return 0.0
    return float(detail[band].sum() / total)


def _detail_profile(
    luma: np.ndarray,
    *,
    mask_weights: np.ndarray | None,
) -> ClarityProfile:
    height, width = luma.shape
    contiguous = np.ascontiguousarray(luma, dtype=np.float32)
    pre_blur = cv2.GaussianBlur(
        contiguous,
        (0, 0),
        sigmaX=_DETAIL_PRE_SIGMA,
        sigmaY=_DETAIL_PRE_SIGMA,
        borderType=cv2.BORDER_REFLECT,
    )
    mid_blur = cv2.GaussianBlur(
        contiguous,
        (0, 0),
        sigmaX=_DETAIL_MID_SIGMA,
        sigmaY=_DETAIL_MID_SIGMA,
        borderType=cv2.BORDER_REFLECT,
    )
    coarse_blur = cv2.GaussianBlur(
        contiguous,
        (0, 0),
        sigmaX=_DETAIL_COARSE_SIGMA,
        sigmaY=_DETAIL_COARSE_SIGMA,
        borderType=cv2.BORDER_REFLECT,
    )
    fine_detail = np.abs(pre_blur - mid_blur).astype(np.float32, copy=False)
    coarse_detail = np.abs(pre_blur - coarse_blur).astype(np.float32, copy=False)

    shadow = luma < np.float32(_SHADOW_LUMA)
    highlight = luma >= np.float32(_HIGHLIGHT_LUMA)
    midtone = ~(shadow | highlight)
    total_fine = float(fine_detail.sum())

    # 中央 50% 区域与外围；对很小图像确保中央区域非空。
    y0, y1 = height // 4, height - height // 4
    x0, x1 = width // 4, width - width // 4
    if y1 <= y0:
        y0, y1 = 0, height
    if x1 <= x0:
        x0, x1 = 0, width
    center = np.zeros((height, width), dtype=bool)
    center[y0:y1, x0:x1] = True
    periphery = ~center
    center_energy = float(fine_detail[center].mean())
    periphery_energy = float(fine_detail[periphery].mean()) if bool(periphery.any()) else 0.0
    if center_energy <= _EPSILON and periphery_energy <= _EPSILON:
        center_ratio = 1.0
    elif bool(periphery.any()):
        center_ratio = center_energy / (periphery_energy + _EPSILON)
    else:
        center_ratio = 1.0

    mask_coverage: float | None = None
    mask_energy: float | None = None
    nonmask_energy: float | None = None
    mask_ratio: float | None = None
    if mask_weights is not None:
        mask_weights = np.clip(mask_weights, 0.0, 1.0).astype(np.float32, copy=False)
        mask_coverage = float(mask_weights.mean())
        mask_sum = float(mask_weights.sum())
        nonmask_weights = 1.0 - mask_weights
        nonmask_sum = float(nonmask_weights.sum())
        if mask_sum > _EPSILON:
            mask_energy = float((fine_detail * mask_weights).sum() / mask_sum)
        if nonmask_sum > _EPSILON:
            nonmask_energy = float((fine_detail * nonmask_weights).sum() / nonmask_sum)
        if mask_energy is not None and nonmask_energy is not None:
            if mask_energy <= _EPSILON and nonmask_energy <= _EPSILON:
                mask_ratio = 1.0
            else:
                mask_ratio = mask_energy / (nonmask_energy + _EPSILON)

    return ClarityProfile(
        detail_energy_fine=float(fine_detail.mean()),
        detail_energy_coarse=float(coarse_detail.mean()),
        detail_energy_shadow=_band_energy(fine_detail, shadow),
        detail_energy_midtone=_band_energy(fine_detail, midtone),
        detail_energy_highlight=_band_energy(fine_detail, highlight),
        detail_share_shadow=_band_share(fine_detail, shadow, total_fine),
        detail_share_midtone=_band_share(fine_detail, midtone, total_fine),
        detail_share_highlight=_band_share(fine_detail, highlight, total_fine),
        center_detail_energy=center_energy,
        periphery_detail_energy=periphery_energy,
        center_periphery_detail_ratio=float(center_ratio),
        mask_coverage=mask_coverage,
        mask_detail_energy=mask_energy,
        nonmask_detail_energy=nonmask_energy,
        mask_detail_ratio=mask_ratio,
    )


def _tone_profile(luma: np.ndarray, display_pixels: np.ndarray) -> ToneProfile:
    p01, p05, p25, p50, p75, p95, p99 = (
        float(value) for value in np.percentile(luma, [1.0, 5.0, 25.0, 50.0, 75.0, 95.0, 99.0])
    )
    shadow = luma < np.float32(_SHADOW_LUMA)
    highlight = luma >= np.float32(_HIGHLIGHT_LUMA)
    shadow_fraction = float(shadow.mean())
    highlight_fraction = float(highlight.mean())
    midtone_fraction = float(1.0 - shadow_fraction - highlight_fraction)
    deep_shadow_fraction = float((luma < np.float32(_DEEP_SHADOW_LUMA)).mean())

    clipped_dark_fraction = float(
        (
            (display_pixels[:, :, 0] <= 0.0)
            | (display_pixels[:, :, 1] <= 0.0)
            | (display_pixels[:, :, 2] <= 0.0)
        ).mean()
    )
    clipped_bright_fraction = float(
        (
            (display_pixels[:, :, 0] >= 1.0)
            | (display_pixels[:, :, 1] >= 1.0)
            | (display_pixels[:, :, 2] >= 1.0)
        ).mean()
    )

    hist, _ = np.histogram(luma, bins=256, range=(0.0, 1.0))
    counts = hist.astype(np.float64)
    total = float(counts.sum())
    if total > 0:
        probabilities = counts[counts > 0] / total
        entropy = float(max(0.0, -np.sum(probabilities * np.log2(probabilities))))
    else:  # pragma: no cover - ImageData 不会为空
        entropy = 0.0

    return ToneProfile(
        mean_luminance=float(luma.mean()),
        median_luminance=p50,
        std_luminance=float(luma.std()),
        luminance_p01=p01,
        luminance_p05=p05,
        luminance_p25=p25,
        luminance_p75=p75,
        luminance_p95=p95,
        luminance_p99=p99,
        shadow_fraction=shadow_fraction,
        midtone_fraction=midtone_fraction,
        highlight_fraction=highlight_fraction,
        deep_shadow_fraction=deep_shadow_fraction,
        clipped_dark_fraction=clipped_dark_fraction,
        clipped_bright_fraction=clipped_bright_fraction,
        dynamic_range=float(p99 - p01),
        shadow_span=float(p25 - p05),
        highlight_span=float(p95 - p75),
        tonal_entropy_bits=entropy,
    )


def _color_profile(
    display_pixels: np.ndarray,
    luma: np.ndarray,
) -> ColorProfile:
    lab = rgb_to_oklab(display_pixels)
    chroma = np.hypot(lab[:, :, 1], lab[:, :, 2]).astype(np.float32, copy=False)
    colored = chroma >= np.float32(_COLORED_CHROMA)
    neutral = ~colored
    hue = (
        np.degrees(
            np.arctan2(lab[:, :, 2].astype(np.float64), lab[:, :, 1].astype(np.float64))
        )
        + 360.0
    ) % 360.0

    warm = np.zeros_like(colored)
    for low, high in _WARM_HUE_RANGES:
        warm |= (hue >= low) & (hue < high)
    warm &= colored
    cool_low, cool_high = _COOL_HUE_RANGE
    cool = colored & (hue >= cool_low) & (hue < cool_high)
    other = colored & ~warm & ~cool

    warm_area = float(warm.mean())
    cool_area = float(cool.mean())
    neutral_area = float(neutral.mean())
    other_area = float(other.mean())

    ratio: float | None
    if cool_area > 0.0:
        ratio = warm_area / cool_area
    else:
        ratio = None
    if warm_area + cool_area > 0.0:
        balance = (warm_area - cool_area) / (warm_area + cool_area)
    else:
        balance = 0.0

    shadow = luma < np.float32(_SHADOW_LUMA)
    highlight = luma >= np.float32(_HIGHLIGHT_LUMA)
    shadow_count = int(shadow.sum())
    highlight_count = int(highlight.sum())
    warm_highlight = float((warm & highlight).sum() / highlight_count) if highlight_count else 0.0
    cool_highlight = float((cool & highlight).sum() / highlight_count) if highlight_count else 0.0
    warm_shadow = float((warm & shadow).sum() / shadow_count) if shadow_count else 0.0
    cool_shadow = float((cool & shadow).sum() / shadow_count) if shadow_count else 0.0

    colored_hues = hue[colored]
    if colored_hues.size:
        bins = np.linspace(0.0, 360.0, _HUE_BINS + 1)
        hue_counts, _ = np.histogram(colored_hues, bins=bins)
        hue_total = float(hue_counts.sum())
        probabilities = hue_counts[hue_counts > 0] / hue_total
        hue_entropy = float(max(0.0, -np.sum(probabilities * np.log2(probabilities))))
        dominant_hue = float((int(np.argmax(hue_counts)) + 0.5) * (360.0 / _HUE_BINS))
    else:
        hue_entropy = 0.0
        dominant_hue = None
    normalized_entropy = float(hue_entropy / math.log2(_HUE_BINS))

    return ColorProfile(
        mean_chroma=float(chroma.mean()),
        chroma_std=float(chroma.std()),
        chroma_p95=float(np.percentile(chroma, 95.0)),
        colored_fraction=float(colored.mean()),
        monochrome=bool(is_monochrome_pixels(display_pixels)),
        warm_area_fraction=warm_area,
        cool_area_fraction=cool_area,
        neutral_area_fraction=neutral_area,
        other_hue_area_fraction=other_area,
        warm_cool_area_ratio=ratio,
        warm_cool_balance=balance,
        warm_highlight_fraction=warm_highlight,
        cool_highlight_fraction=cool_highlight,
        warm_shadow_fraction=warm_shadow,
        cool_shadow_fraction=cool_shadow,
        hue_entropy_bits=hue_entropy,
        hue_entropy_normalized=normalized_entropy,
        dominant_hue_degrees=dominant_hue,
    )


class StyleProfileAnalyzer:
    """可复现的风格度量分析器（只读、CPU、无模型）。

    Args:
        max_side: 分析时长边的上限（64–8192，默认 1024）；只缩小、不放大。
            参考集与候选成片应使用相同 ``max_side`` 以保证可比性。

    Raises:
        StyleProfileError: ``max_side`` 不是合法整数范围。
    """

    def __init__(self, max_side: int = DEFAULT_MAX_SIDE) -> None:
        if (
            isinstance(max_side, bool)
            or not isinstance(max_side, int)
            or not MIN_MAX_SIDE <= max_side <= MAX_MAX_SIDE
        ):
            raise StyleProfileError(
                f"max_side 必须是 {MIN_MAX_SIDE}–{MAX_MAX_SIDE} 的整数，实际得到 {max_side!r}。"
            )
        self._max_side = max_side

    @property
    def max_side(self) -> int:
        """分析长边上限。"""
        return self._max_side

    def analyze(self, image: ImageData, mask: Mask | None = None) -> StyleProfile:
        """计算一张图的风格度量。

        Args:
            image: 只读输入图像。
            mask: 可选的“应更清晰区域”蒙版（与图像等宽高）；仅用于 clarity 的
                mask_* 指标，不影响其他指标。

        Raises:
            TypeError: ``image`` 不是 :class:`ImageData`，或 ``mask`` 不是
                :class:`Mask` / None。
            StyleProfileError: 蒙版尺寸与图像不一致。
        """
        image = _require_image(image)
        if mask is not None and not isinstance(mask, Mask):
            raise TypeError("mask 必须是 Mask 或 None。")
        if mask is not None and (mask.width != image.width or mask.height != image.height):
            raise StyleProfileError(
                "蒙版尺寸必须与图像一致："
                f"图像 {image.width}x{image.height}，蒙版 {mask.width}x{mask.height}。"
            )

        pixels = np.clip(image.pixels, 0.0, 1.0).astype(np.float32, copy=False)
        analyzed_pixels, analyzed_width, analyzed_height = _resize_analyzed(
            pixels, image.width, image.height, self._max_side
        )
        mask_weights = None
        if mask is not None:
            mask_weights = _resize_mask(mask, analyzed_width, analyzed_height)

        luma = np.clip(
            analyzed_pixels @ _LUMA_WEIGHTS,
            0.0,
            1.0,
        ).astype(np.float32, copy=False)
        tone = _tone_profile(luma, analyzed_pixels)
        clarity = _detail_profile(luma, mask_weights=mask_weights)
        color = _color_profile(analyzed_pixels, luma)

        return StyleProfile(
            source_width=image.width,
            source_height=image.height,
            analyzed_width=analyzed_width,
            analyzed_height=analyzed_height,
            tone=tone,
            clarity=clarity,
            color=color,
        )


def analyze_style_profile(
    image: ImageData,
    mask: Mask | None = None,
    *,
    max_side: int = DEFAULT_MAX_SIDE,
) -> StyleProfile:
    """便捷函数：用默认分析器计算风格度量。"""
    return StyleProfileAnalyzer(max_side=max_side).analyze(image, mask)


def metric_info(name: str) -> MetricInfo:
    """按名称返回一个度量说明。

    Raises:
        StyleProfileError: 名称未知。
    """
    info = METRIC_INFO.get(name)
    if info is None:
        raise StyleProfileError(f"未知的风格度量 {name!r}。")
    return info


def metric_names() -> tuple[str, ...]:
    """全部度量名称（按定义顺序）。"""
    return tuple(METRIC_INFO)


__all__ = [
    "ClarityProfile",
    "ColorProfile",
    "DEFAULT_MAX_SIDE",
    "METRIC_INFO",
    "MetricInfo",
    "StyleProfile",
    "StyleProfileAnalyzer",
    "ToneProfile",
    "analyze_style_profile",
    "metric_info",
    "metric_names",
]
