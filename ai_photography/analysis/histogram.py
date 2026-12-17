"""亮度与 RGB 通道直方图。

直方图统计对象都是不可变、可 JSON 序列化的普通数据容器（不保存 NumPy 数组），
方便直接写入分析报告、日志和未来的训练样本。所有直方图都在显示裁剪后的
[0, 1] sRGB 编码值上统计，固定使用均匀分箱。

亮度使用 Rec.709 权重：``Y = 0.2126 R + 0.7152 G + 0.0722 B``（在 sRGB 编码值上
计算，作为感知亮度代理）。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

import numpy as np

from ..core.image import ImageData

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)
_CHANNEL_INDEX = {"red": 0, "green": 1, "blue": 2, 0: 0, 1: 1, 2: 2}


def _validate_bins(bins: int) -> int:
    if isinstance(bins, bool) or not isinstance(bins, int):
        raise ValueError(f"histogram bins 必须是整数，实际得到 {bins!r}。")
    if not 2 <= bins <= 1024:
        raise ValueError(f"histogram bins 必须在 2-1024 之间，实际得到 {bins}。")
    return bins


def _as_display_pixels(image: ImageData | np.ndarray) -> np.ndarray:
    """把输入规范为裁剪到 [0,1] 的 float32 RGB 数组。"""
    if isinstance(image, ImageData):
        pixels = image.pixels
    else:
        array = np.asarray(image, dtype=np.float32)
        if array.ndim != 3 or array.shape[2] != 3:
            raise ValueError(
                f"图像数组必须是 (H, W, 3) 的 RGB 数组，实际形状为 {array.shape!r}。"
            )
        if array.size == 0 or not np.isfinite(array).all():
            raise ValueError("图像数组不能为空，且不能包含 NaN 或无穷大值。")
        pixels = array
    return np.clip(pixels, 0.0, 1.0).astype(np.float32, copy=False)


@dataclass(frozen=True)
class Histogram:
    """单个通道的直方图统计。

    Attributes:
        channel: 通道名称，如 ``"luminance"``、``"red"``、``"green"``、``"blue"``。
        bins: 分箱数量；均匀分布在 [0, 1] 上。
        counts: 每个分箱的像素数（整数元组）。
        total: 参与统计的像素总数。
        mean: 该通道裁剪后像素值的平均值。
    """

    channel: str
    bins: int
    counts: tuple[int, ...]
    total: int
    mean: float

    def __post_init__(self) -> None:
        _validate_bins(self.bins)
        if len(self.counts) != self.bins:
            raise ValueError(
                f"counts 长度必须等于 bins：期望 {self.bins}，实际 {len(self.counts)}。"
            )
        if any(isinstance(count, bool) or not isinstance(count, int) for count in self.counts):
            raise ValueError("counts 必须是整数元组。")
        if any(count < 0 for count in self.counts):
            raise ValueError("counts 不能包含负数。")
        if sum(self.counts) != self.total:
            raise ValueError("counts 之和必须等于 total。")
        if self.total <= 0:
            raise ValueError("total 必须大于 0。")

    def frequencies(self) -> tuple[float, ...]:
        """返回每个分箱的像素占比（总和为 1）。"""
        total = float(self.total)
        return tuple(float(count) / total for count in self.counts)

    def to_dict(self) -> dict[str, Any]:
        """转换为可 JSON 序列化的字典。"""
        return {
            "channel": self.channel,
            "bins": self.bins,
            "counts": list(self.counts),
            "total": self.total,
            "mean": self.mean,
        }


def _histogram_from_values(values: np.ndarray, channel: str, bins: int) -> Histogram:
    """用整数分箱 + ``bincount`` 统计直方图（比通用 ``np.histogram`` 更快）。"""
    flattened = np.asarray(values, dtype=np.float32).reshape(-1)
    flattened = np.clip(flattened, 0.0, 1.0)
    # 落在 [0,1] 的最后一个端点 1.0 归入最后一个分箱；其余按 floor(x * bins) 分箱。
    bin_index = (flattened * np.float32(bins)).astype(np.int32)
    np.clip(bin_index, 0, bins - 1, out=bin_index)
    counts = np.bincount(bin_index, minlength=bins)
    count_tuple = tuple(int(count) for count in counts.tolist())
    return Histogram(
        channel=channel,
        bins=bins,
        counts=count_tuple,
        total=int(flattened.size),
        mean=float(flattened.mean()),
    )


def luminance_values(image: ImageData | np.ndarray) -> np.ndarray:
    """返回裁剪后的感知亮度数组（2D float32，范围 [0,1]）。"""
    pixels = _as_display_pixels(image)
    luma = pixels @ _LUMA_WEIGHTS
    return np.clip(luma, 0.0, 1.0).astype(np.float32, copy=False)


def luminance_histogram(image: ImageData | np.ndarray, bins: int = 256) -> Histogram:
    """计算亮度直方图。

    Args:
        image: :class:`ImageData` 或 ``(H, W, 3)`` RGB 浮点数组。
        bins: 分箱数量，范围 2-1024，默认 256。

    Returns:
        :class:`Histogram`（channel 为 ``"luminance"``）。
    """
    checked_bins = _validate_bins(bins)
    return _histogram_from_values(luminance_values(image), "luminance", checked_bins)


def channel_histogram(
    image: ImageData | np.ndarray,
    channel: str | int,
    bins: int = 256,
) -> Histogram:
    """计算单个 RGB 通道的直方图。

    Args:
        image: :class:`ImageData` 或 ``(H, W, 3)`` RGB 浮点数组。
        channel: ``"red"`` / ``"green"`` / ``"blue"``，或对应索引 0 / 1 / 2。
        bins: 分箱数量，范围 2-1024，默认 256。

    Raises:
        ValueError: 通道名、bins 或图像数组无效。
    """
    checked_bins = _validate_bins(bins)
    if channel not in _CHANNEL_INDEX:
        raise ValueError(
            f"不支持的通道 {channel!r}；可用值：'red'、'green'、'blue' 或 0、1、2。"
        )
    index = _CHANNEL_INDEX[channel]
    name = ("red", "green", "blue")[index]
    pixels = _as_display_pixels(image)
    return _histogram_from_values(pixels[:, :, index], name, checked_bins)


def rgb_histograms(image: ImageData | np.ndarray, bins: int = 256) -> dict[str, Histogram]:
    """一次计算 R、G、B 三个通道的直方图，返回按 red/green/blue 排列的字典。"""
    checked_bins = _validate_bins(bins)
    pixels = _as_display_pixels(image)
    return {
        name: _histogram_from_values(pixels[:, :, index], name, checked_bins)
        for index, name in enumerate(("red", "green", "blue"))
    }
