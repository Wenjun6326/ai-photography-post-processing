"""曲线调整：RGB 主曲线与单独的 R / G / B 通道曲线。

实现使用单调三次 Hermite 插值（PCHIP 斜率策略），避免普通高阶多项式在控制点
之间产生不自然的过冲。曲线定义在 sRGB 编码值 [0, 1] 上；对大于 1 的高光余量，
按"端点输出值 + 超出 1 的部分"的方式延伸，避免在这一步直接裁掉高光信息。

性能：每条曲线按控制点缓存为 16385 点查找表，应用时用向量化索引查表（常规曲线
误差约 1e-4 量级，远小于 8 位导出量化步长），避免对每个像素做三次插值。

说明：曲线是传统色调映射工具，不改变物体结构或纹理。
"""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any

import numpy as np

from .base import (
    Adjustment,
    AdjustmentError,
    prepare_pixels,
    register_adjustment,
    validate_parameter,
)

CurvePoints = tuple[tuple[float, float], ...]

_IDENTITY_CURVE: CurvePoints = ((0.0, 0.0), (1.0, 1.0))
_CURVE_GRID = np.linspace(0.0, 1.0, 16385, dtype=np.float32)
_CURVE_GRID.setflags(write=False)


def _normalize_curve_points(name: str, points: Any) -> CurvePoints:
    """校验并规范化控制点：坐标在 [0,1]、x 严格递增，缺失的端点自动补全。"""
    if points is None:
        return _IDENTITY_CURVE
    if isinstance(points, (str, bytes)):
        raise AdjustmentError(f"{name} 必须是 (x, y) 控制点序列。")
    try:
        raw_points = list(points)
    except TypeError as exc:
        raise AdjustmentError(f"{name} 必须是 (x, y) 控制点序列。") from exc
    if not raw_points:
        raise AdjustmentError(f"{name} 至少需要一个控制点。")

    normalized: list[tuple[float, float]] = []
    for index, point in enumerate(raw_points):
        if isinstance(point, (str, bytes)):
            raise AdjustmentError(f"{name}[{index}] 必须是 (x, y) 控制点。")
        try:
            x_raw, y_raw = point
        except (TypeError, ValueError) as exc:
            raise AdjustmentError(
                f"{name}[{index}] 必须是 (x, y) 控制点，实际得到 {point!r}。"
            ) from exc
        x = validate_parameter(f"{name}[{index}].x", x_raw, minimum=0.0, maximum=1.0)
        y = validate_parameter(f"{name}[{index}].y", y_raw, minimum=0.0, maximum=1.0)
        normalized.append((x, y))

    normalized.sort(key=lambda item: item[0])
    for previous, current in zip(normalized[:-1], normalized[1:]):
        if current[0] <= previous[0]:
            raise AdjustmentError(
                f"{name} 的控制点 x 坐标必须严格递增；发现重复 x={current[0]}。"
            )

    # 常见曲线工具默认保留两个端点；缺失时用恒等端点补全，使曲线在 [0, 1] 上
    # 始终有定义，且不会意外改变未指定区域。
    if normalized[0][0] > 0.0:
        normalized.insert(0, (0.0, 0.0))
    if normalized[-1][0] < 1.0:
        normalized.append((1.0, 1.0))
    return tuple(normalized)


def _pchip_slopes(x: np.ndarray, y: np.ndarray) -> np.ndarray:
    """计算保形分段三次 Hermite 插值在各节点处的斜率。"""
    count = len(x)
    intervals = np.diff(x)
    secants = np.diff(y) / intervals
    if count == 2:
        return np.array([secants[0], secants[0]], dtype=np.float64)

    slopes = np.zeros(count, dtype=np.float64)
    for index in range(1, count - 1):
        left = secants[index - 1]
        right = secants[index]
        if left * right <= 0.0:
            slopes[index] = 0.0
        else:
            weight_left = 2.0 * intervals[index] + intervals[index - 1]
            weight_right = intervals[index] + 2.0 * intervals[index - 1]
            slopes[index] = (weight_left + weight_right) / (
                weight_left / left + weight_right / right
            )

    def edge_slope(h0: float, h1: float, d0: float, d1: float) -> float:
        slope = ((2.0 * h0 + h1) * d0 - h0 * d1) / (h0 + h1)
        if slope == 0.0 or np.sign(slope) != np.sign(d0):
            return 0.0
        if np.sign(d0) != np.sign(d1) and abs(slope) > 3.0 * abs(d0):
            return float(3.0 * d0)
        return float(slope)

    slopes[0] = edge_slope(intervals[0], intervals[1], secants[0], secants[1])
    slopes[-1] = edge_slope(intervals[-1], intervals[-2], secants[-1], secants[-2])
    return slopes


@lru_cache(maxsize=64)
def _curve_table(points: CurvePoints) -> np.ndarray:
    """把曲线采样为 16385 点查找表（只读、按控制点缓存）。"""
    x = np.array([point[0] for point in points], dtype=np.float64)
    y = np.array([point[1] for point in points], dtype=np.float64)
    intervals = np.diff(x)
    secants = np.diff(y) / intervals
    slopes = _pchip_slopes(x, y)

    grid = _CURVE_GRID.astype(np.float64)
    interval_index = np.clip(np.searchsorted(x, grid, side="right") - 1, 0, len(x) - 2)
    h = intervals[interval_index]
    t = (grid - x[interval_index]) / h
    t2 = t * t
    t3 = t2 * t
    h00 = 2.0 * t3 - 3.0 * t2 + 1.0
    h10 = t3 - 2.0 * t2 + t
    h01 = -2.0 * t3 + 3.0 * t2
    h11 = t3 - t2
    values = (
        h00 * y[interval_index]
        + h10 * h * slopes[interval_index]
        + h01 * y[interval_index + 1]
        + h11 * h * slopes[interval_index + 1]
    )
    table = np.clip(values, 0.0, 1.0).astype(np.float32)
    table.setflags(write=False)
    return table


def _apply_curve(values: np.ndarray, table: np.ndarray) -> np.ndarray:
    """对数组应用曲线查找表；超过 1.0 的高光余量按端点输出整体平移保留。

    使用最近网格点的向量化查表，而不是 ``numpy.interp`` 的通用插值循环。表有
    16385 个网格点，常规曲线上由此产生的误差在 1e-4 量级，对 8 位输出（量化步长
    约 0.0039）基本不可见；对大于 1.0 的部分仍保持精确平移。
    """
    array = np.asarray(values, dtype=np.float32)
    flat = array.reshape(-1)
    table_size = table.shape[0]
    index = np.rint(flat * np.float32(table_size - 1)).astype(np.int32)
    np.clip(index, 0, table_size - 1, out=index)
    result = table[index]
    high = flat > 1.0
    if np.any(high):
        # 例如端点输出为 0.9 时，x=1.2 -> 0.9 + 0.2 = 1.1：保留超出 1 的余量。
        result[high] = table[-1] + (flat[high] - np.float32(1.0))
    return result.reshape(array.shape)


@register_adjustment
@dataclass(frozen=True)
class CurvesAdjustment(Adjustment):
    """RGB 曲线调整。

    支持一条 RGB 主曲线和三条独立通道曲线。应用顺序为：先分别应用 R / G / B
    通道曲线，再应用 RGB 主曲线。所有曲线都以 sRGB 编码值作为输入和输出。

    控制点格式为 ``((x, y), ...)``，x、y 均在 [0, 1]，x 严格递增。若未提供
    x=0 或 x=1 的端点，会自动补上恒等端点 (0, 0) 与 (1, 1)。插值采用保形 PCHIP
    三次插值，既平滑又不会在控制点之间产生额外过冲。

    对大于 1.0 的高光余量：``输出 = 曲线(1.0) + (输入 - 1.0)``，保留余量直至
    流水线最终裁剪。

    Attributes:
        master: RGB 主曲线控制点；默认恒等。
        red: 红通道曲线；默认恒等。
        green: 绿通道曲线；默认恒等。
        blue: 蓝通道曲线；默认恒等。
    """

    master: CurvePoints = _IDENTITY_CURVE
    red: CurvePoints = _IDENTITY_CURVE
    green: CurvePoints = _IDENTITY_CURVE
    blue: CurvePoints = _IDENTITY_CURVE

    type_name = "curves"
    display_name = "曲线"
    effect_family = "tone"

    def __post_init__(self) -> None:
        for field_name in ("master", "red", "green", "blue"):
            normalized = _normalize_curve_points(field_name, getattr(self, field_name))
            object.__setattr__(self, field_name, normalized)

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """先应用 R/G/B 通道曲线，再应用主曲线；负值不会产生（输出非负）。"""
        array = prepare_pixels(pixels)
        channel_curves = (
            (0, self.red),
            (1, self.green),
            (2, self.blue),
        )
        active_channels = [
            (index, curve)
            for index, curve in channel_curves
            if curve != _IDENTITY_CURVE
        ]
        master_active = self.master != _IDENTITY_CURVE
        if not master_active and not active_channels:
            return array.copy()

        work = array.copy()
        for channel_index, curve in active_channels:
            work[:, :, channel_index] = _apply_curve(
                work[:, :, channel_index], _curve_table(curve)
            )
        if master_active:
            work = _apply_curve(work, _curve_table(self.master))
        return work.astype(np.float32, copy=False)
