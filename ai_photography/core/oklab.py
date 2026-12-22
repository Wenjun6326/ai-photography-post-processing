"""OKLab / OKLCh 感知颜色空间工具（用于自然饱和度与后续感知调色）。

为什么用 OKLab：

* 人眼对亮度和彩度的感知并不是线性的，直接在 RGB / HLS 中统一放大饱和度容易让
  原本已经很艳的颜色"过火"、让暗部变油腻，也容易改变感知亮度；
* OKLab 由 Björn Ottosson 设计，能较好地预测感知亮度、彩度和色相，适合做
  "提高彩度但保持感知亮度与色相"的调整；
* 本模块只提供 sRGB ↔ OKLab 的数值转换和线性 RGB 的柔和色域压缩，不依赖外部库
  （参考实现来自 Ottosson 的公开文章，矩阵已内置）。

坐标系：

* ``L``：感知亮度（0 黑，约 1 白，输入超出 sRGB 时可能略大于 1）；
* ``a``：绿—红轴；``b``：蓝—黄轴；
* 极坐标：``C = sqrt(a^2 + b^2)``（彩度），``h = atan2(b, a)``（色相角）。

当前只做数值转换，不做 ICC 色彩管理；输入是 sRGB 编码值，输出也为 sRGB。
"""

from __future__ import annotations

import cv2
import numpy as np

from .colorspace import linear_to_srgb, srgb_to_linear

# Rec.709 / sRGB 亮度权重（线性光）
_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

# 线性 sRGB -> LMS（Ottosson 参考实现中的常量）
_LINEAR_RGB_TO_LMS = np.array(
    [
        [0.4122214708, 0.5363325363, 0.0514459929],
        [0.2119034982, 0.6806995451, 0.1073969566],
        [0.0883024619, 0.2817188376, 0.6299787005],
    ],
    dtype=np.float32,
)
_LMS_TO_LINEAR_RGB = np.linalg.inv(_LINEAR_RGB_TO_LMS).astype(np.float32)

# LMS'（立方根后）-> OKLab
_LMS_TO_LAB = np.array(
    [
        [0.2104542553, 0.7936177850, -0.0040720468],
        [1.9779984951, -2.4285922050, 0.4505937099],
        [0.0259040371, 0.7827717662, -0.8086757660],
    ],
    dtype=np.float32,
)
_LAB_TO_LMS = np.linalg.inv(_LMS_TO_LAB).astype(np.float32)


def _channel_bounds(flat: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    red = flat[:, 0]
    green = flat[:, 1]
    blue = flat[:, 2]
    return np.maximum(np.maximum(red, green), blue), np.minimum(np.minimum(red, green), blue)


def _apply_color_matrix(values: np.ndarray, matrix: np.ndarray) -> np.ndarray:
    array = np.asarray(values, dtype=np.float32)
    if array.ndim >= 2 and array.shape[-1] == 3 and array.ndim != 2:
        return cv2.transform(array, matrix)
    flat = array.reshape(-1, 3)
    transformed = cv2.transform(flat.reshape(-1, 1, 3), matrix)
    return transformed.reshape(array.shape)


def rgb_to_oklab(rgb: np.ndarray) -> np.ndarray:
    """把 sRGB 编码的 RGB 数组转换为 OKLab。

    Args:
        rgb: 形状为 ``(..., 3)`` 的非负 sRGB 编码值；允许大于 1.0 的扩展高光。

    Returns:
        同前导形状、最后一维为 ``(L, a, b)`` 的 float32 数组。
    """
    values = np.asarray(rgb, dtype=np.float32)
    shape = values.shape
    linear = srgb_to_linear(values)
    lms = _apply_color_matrix(linear, _LINEAR_RGB_TO_LMS)
    lab = _apply_color_matrix(np.cbrt(lms), _LMS_TO_LAB)
    return np.ascontiguousarray(lab.reshape(shape), dtype=np.float32)


def oklab_to_linear_rgb(lab: np.ndarray) -> np.ndarray:
    """把 OKLab 转换回线性 RGB（不做色域裁剪，可能超出 [0,1]）。

    Args:
        lab: 形状为 ``(..., 3)`` 的 OKLab 数组。

    Returns:
        线性 RGB float32 数组；负值 / 大于 1 的值表示超出 sRGB 色域。
    """
    values = np.asarray(lab, dtype=np.float32)
    shape = values.shape
    lms_root = _apply_color_matrix(values, _LAB_TO_LMS)
    linear = _apply_color_matrix(lms_root * lms_root * lms_root, _LMS_TO_LINEAR_RGB)
    return np.ascontiguousarray(linear.reshape(shape), dtype=np.float32)


def compress_linear_rgb_to_srgb_gamut(linear_rgb: np.ndarray) -> np.ndarray:
    """把线性 RGB 柔和压回 sRGB 色域（保持亮度与色相，必要时降低彩度）。

    与直接逐通道裁剪不同，这里在超出色域时只把彩度向当前像素的线性亮度方向
    收缩，因此不会因为某个通道先撞墙而突然改变色相；没有超出色域时原样返回。

    Args:
        linear_rgb: 形状为 ``(..., 3)`` 的线性 RGB 数组。

    Returns:
        裁剪到 ``[0, 1]`` 的线性 RGB float32 数组。
    """
    values = np.asarray(linear_rgb, dtype=np.float32)
    shape = values.shape
    flat = values.reshape(-1, 3)
    luminance = flat @ _LUMA_WEIGHTS
    maximum, minimum = _channel_bounds(flat)

    # 分别计算把最高通道压到 <=1、把最低通道抬到 >=0 所需的彩度缩放系数；
    # 取较小值即可同时满足上下界（亮度保持不变）。
    high_scale = np.where(
        (maximum > 1.0) & (maximum > luminance),
        (1.0 - luminance) / np.maximum(maximum - luminance, 1e-6),
        1.0,
    )
    low_scale = np.where(
        (minimum < 0.0) & (minimum < luminance),
        luminance / np.maximum(luminance - minimum, 1e-6),
        1.0,
    )
    scale = np.clip(np.minimum(high_scale, low_scale), 0.0, 1.0)
    luma = luminance[:, np.newaxis]
    compressed = np.clip(luma + (flat - luma) * scale[:, np.newaxis], 0.0, 1.0)
    return compressed.reshape(shape).astype(np.float32, copy=False)


def oklab_to_rgb(lab: np.ndarray, *, clip_max: bool = True) -> np.ndarray:
    """把 OKLab 转换为 sRGB 编码 RGB；超出 sRGB 色域时柔和压缩而非硬裁剪。

    Args:
        lab: 形状为 ``(..., 3)`` 的 OKLab 数组。
        clip_max: 是否将输出上限裁剪到 1.0；默认 True（保证 sRGB 显示范围），
            为 False 时仅保证下界 >= 0.0，保留大于 1.0 的扩展高光余量。

    Returns:
        sRGB float32 数组（默认 ``[0, 1]``）。
    """
    linear = oklab_to_linear_rgb(lab)
    if clip_max:
        linear = compress_linear_rgb_to_srgb_gamut(linear)
        return np.clip(linear_to_srgb(linear), 0.0, 1.0).astype(np.float32, copy=False)
    shape = linear.shape
    flat = linear.reshape(-1, 3)
    luminance = np.maximum(flat @ _LUMA_WEIGHTS, 0.0)
    _, minimum = _channel_bounds(flat)
    low_scale = np.where(
        (minimum < 0.0) & (minimum < luminance),
        luminance / np.maximum(luminance - minimum, 1e-6),
        1.0,
    )
    scale = np.clip(low_scale, 0.0, 1.0)
    luma = luminance[:, np.newaxis]
    non_negative = np.maximum(luma + (flat - luma) * scale[:, np.newaxis], 0.0)
    return np.maximum(linear_to_srgb(non_negative.reshape(shape)), 0.0).astype(
        np.float32, copy=False
    )


def oklch_to_oklab(lightness: np.ndarray, chroma: np.ndarray, hue_radians: np.ndarray) -> np.ndarray:
    """把 OKLCh 极坐标转换为 OKLab（``h`` 使用弧度）。"""
    l_values = np.asarray(lightness, dtype=np.float32)
    c_values = np.maximum(np.asarray(chroma, dtype=np.float32), 0.0)
    h_values = np.asarray(hue_radians, dtype=np.float32)
    return np.stack(
        [l_values, c_values * np.cos(h_values), c_values * np.sin(h_values)], axis=-1
    ).astype(np.float32, copy=False)


__all__ = [
    "compress_linear_rgb_to_srgb_gamut",
    "oklab_to_linear_rgb",
    "oklab_to_rgb",
    "oklch_to_oklab",
    "rgb_to_oklab",
]
