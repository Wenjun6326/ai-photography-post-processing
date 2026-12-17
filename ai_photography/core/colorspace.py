"""颜色空间与传递函数工具。

当前阶段统一使用：

* sRGB 编码的 RGB 浮点数组（float32），通道顺序为 RGB；
* 允许工作缓冲区临时出现大于 1.0 的值，用于保留高光余量；最终渲染结果再裁剪到 [0, 1]；
* 曝光等需要物理线性光的调整，通过 ``srgb_to_linear`` / ``linear_to_srgb`` 转换。

这些函数不是完整的色彩管理系统（不做 ICC 管理），只提供当前调整所需的 sRGB
传递函数。后续加入 Display P3、ACES 或 ICC 配置文件时，可在本模块扩展，而不必
改动调整操作的调用方式。
"""

from __future__ import annotations

import numpy as np

# IEC 61966-2-1 sRGB 传递函数常量
_SRGB_DECODE_THRESHOLD = 0.04045
_SRGB_ENCODE_THRESHOLD = 0.0031308


def srgb_to_linear(rgb: np.ndarray) -> np.ndarray:
    """把 sRGB 编码值转换为线性光值。

    Args:
        rgb: 任意形状的非负浮点数组（通常为 float32 的 HxWx3 图像）。

    Returns:
        与输入同形状的 float32 数组。大于 1.0 的扩展 sRGB 值（高光余量）也会
        通过连续公式转换，不会被截断；负值会被当作 0 处理。
    """
    values = np.asarray(rgb, dtype=np.float32)
    values = np.maximum(values, 0.0)
    lower = values / 12.92
    upper = np.power((values + 0.055) / 1.055, 2.4)
    return np.where(values <= _SRGB_DECODE_THRESHOLD, lower, upper).astype(
        np.float32, copy=False
    )


def linear_to_srgb(linear: np.ndarray) -> np.ndarray:
    """把线性光值编码为 sRGB。

    Args:
        linear: 任意形状的非负浮点数组。

    Returns:
        与输入同形状的 float32 数组。大于 1.0 的线性值使用扩展 sRGB 传递函数，
        不在此处裁剪；负值会被当作 0 处理。
    """
    values = np.maximum(np.asarray(linear, dtype=np.float32), 0.0)
    lower = values * 12.92
    upper = 1.055 * np.power(values, 1.0 / 2.4) - 0.055
    return np.where(values <= _SRGB_ENCODE_THRESHOLD, lower, upper).astype(
        np.float32, copy=False
    )
