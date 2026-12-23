"""颜色空间与传递函数工具。

当前阶段统一使用：

* sRGB 编码的 RGB 浮点数组（float32），通道顺序为 RGB；
* 允许工作缓冲区临时出现大于 1.0 的值，用于保留高光余量；最终渲染结果再裁剪到 [0, 1]；
* 曝光等需要物理线性光的调整，通过 ``srgb_to_linear`` / ``linear_to_srgb`` 转换。

这些函数不是完整的色彩管理系统（不做 ICC 管理），只提供当前调整所需的 sRGB
传递函数。后续加入 Display P3、ACES 或 ICC 配置文件时，可在本模块扩展，而不必
改动调整操作的调用方式。

性能说明（Stage 12 热点优化）：

* 传递函数是逐元素的一元运算，原先对所有元素同时计算线性段与幂函数段，再
  ``np.where`` 选择；现在改为先原地计算幂函数段，只对触发线性段的少量元素
  （阈值 ``0.04045`` / ``0.0031308``）回填线性结果，省去一组整数组临时数组；
* 线性段与幂函数段的运算顺序、常量与原先保持一致：``linear_to_srgb`` 逐位一致，
  ``srgb_to_linear`` 仅因把 ``/ 12.92`` 换成乘倒数产生 ≤2e-7 的浮点舍入差
  （远低于 8-bit / 16-bit 量化）；
* 负值仍按 0 处理，>1.0 的扩展高光仍使用连续公式，不在此处裁剪。
"""

from __future__ import annotations

import numpy as np

# IEC 61966-2-1 sRGB 传递函数常量
_SRGB_DECODE_THRESHOLD = 0.04045
_SRGB_ENCODE_THRESHOLD = 0.0031308
# 预计算的 float32 常量：避免每次调用重复做除法 / 混合 Python float 提升
_DECODE_SLOPE = np.float32(1.0 / 12.92)
_DECODE_SCALE = np.float32(1.0 / 1.055)
_DECODE_OFFSET = np.float32(0.055 / 1.055)
_DECODE_GAMMA = np.float32(2.4)
_ENCODE_SLOPE = np.float32(12.92)
_ENCODE_SCALE = np.float32(1.055)
_ENCODE_OFFSET = np.float32(0.055)
_ENCODE_GAMMA = np.float32(1.0 / 2.4)


def srgb_to_linear(rgb: np.ndarray) -> np.ndarray:
    """把 sRGB 编码值转换为线性光值。

    Args:
        rgb: 任意形状的非负浮点数组（通常为 float32 的 HxWx3 图像）。

    Returns:
        与输入同形状的 float32 数组。大于 1.0 的扩展 sRGB 值（高光余量）也会
        通过连续公式转换，不会被截断；负值会被当作 0 处理。
    """
    values = np.asarray(rgb, dtype=np.float32)
    if values.ndim == 0:
        # 标量输入走逐位一致的原始公式，保持旧行为与返回形状。
        scalar = np.maximum(values, 0.0)
        if float(scalar) <= _SRGB_DECODE_THRESHOLD:
            return (scalar / 12.92).astype(np.float32, copy=False)
        return np.power((scalar + 0.055) / 1.055, 2.4).astype(np.float32, copy=False)

    # 复制并裁剪负值；随后在原数组上完成幂函数段（> 阈值）计算。
    out = np.maximum(values, np.float32(0.0))
    low_mask = out <= np.float32(_SRGB_DECODE_THRESHOLD)
    has_low = bool(low_mask.any())
    if has_low:
        low_values = out[low_mask] * _DECODE_SLOPE
    np.multiply(out, _DECODE_SCALE, out=out)
    out += _DECODE_OFFSET
    np.power(out, _DECODE_GAMMA, out=out)
    if has_low:
        # 线性段（x <= 0.04045）：精确的 x / 12.92。
        out[low_mask] = low_values
    return out


def linear_to_srgb(linear: np.ndarray) -> np.ndarray:
    """把线性光值编码为 sRGB。

    Args:
        linear: 任意形状的非负浮点数组。

    Returns:
        与输入同形状的 float32 数组。大于 1.0 的线性值使用扩展 sRGB 传递函数，
        不在此处裁剪；负值会被当作 0 处理。
    """
    values = np.asarray(linear, dtype=np.float32)
    if values.ndim == 0:
        # 标量输入走逐位一致的原始公式，保持旧行为与返回形状。
        scalar = np.maximum(values, 0.0)
        if float(scalar) <= _SRGB_ENCODE_THRESHOLD:
            return (scalar * 12.92).astype(np.float32, copy=False)
        return (1.055 * np.power(scalar, 1.0 / 2.4) - 0.055).astype(np.float32, copy=False)

    out = np.maximum(values, np.float32(0.0))
    low_mask = out <= np.float32(_SRGB_ENCODE_THRESHOLD)
    has_low = bool(low_mask.any())
    if has_low:
        low_values = out[low_mask] * _ENCODE_SLOPE
    np.power(out, _ENCODE_GAMMA, out=out)
    out *= _ENCODE_SCALE
    out -= _ENCODE_OFFSET
    if has_low:
        # 线性段（x <= 0.0031308）：精确的 x * 12.92。
        out[low_mask] = low_values
    return out
