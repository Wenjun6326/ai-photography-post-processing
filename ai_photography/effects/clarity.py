"""清晰度 / 局部微对比（Clarity）：大半径亮度局部对比，带软限幅与影调保护。

设计动机（摄影后期与视觉感知）：

* "清晰度（clarity）"不是锐化高频边缘，而是增强中 / 大尺度的局部明暗对比，
  让纹理、层次和体积感更清楚；典型做法是亮度上的差分高斯（diff of Gaussians）
  或大半径 unsharp mask；
* 直接做 unsharp mask 很容易在强边缘产生白边 / 黑边（halo）：亮侧被推得过亮、
  暗侧被压得过暗，甚至造成通道裁切与暗部噪点放大；
* 因此本效果在 sRGB 编码亮度上计算大半径低通与细节，再对细节做 ``tanh`` 软限幅，
  并在深阴影 / 高光附近平滑减弱，最后按亮度比例映射回 RGB（近黑用中性加法），
  对超色域彩度做柔和压缩。整个流程只改变已有像素的明暗分配，不生成、不重绘、
  不增删任何内容，也不做多尺度堆叠 / 局部 tone mapping / 背景虚化 / 生成式超分。

算法（设 ``Y = 0.2126 R + 0.7152 G + 0.0722 B`` 为 sRGB 编码亮度）：

1. 大半径低通：``Y_low = GaussianBlur(Y, sigma=radius * min(H, W))``；
   半径较大时对低通做降采样近似（低通本身是低频信号），与直接高斯模糊的
   输出差异远小于视觉阈值，但能把普通 CPU 上的大图耗时从数秒降到可接受范围；
2. 局部细节：``D = Y - Y_low``；
3. 软限幅：``D_lim = limit * tanh(D / limit)``，其中 ``limit = 0.10``；
   这样任何像素的亮度改变量都有界，强边缘不会无界过冲 / 下冲；
4. 影调保护：``w = smoothstep(Y / 0.20) * (1 - smoothstep((Y - 0.88) / 0.12))``；
   深阴影（``Y`` 接近 0）与高光（``Y`` 接近 1）附近平滑减弱，避免死黑 / 黑边、
   暗部噪点爆炸、高光裁切 / 白边以及纯黑纯白被染色。由于 ``limit=0.10`` 与
   ``0.88`` 的高光起点，``[0, 1]`` 输入的目标亮度不会超过 1.0；
5. 目标亮度：``Y_new = Y + strength * w * D_lim``（裁到非负）；
6. 映射回 RGB：中高亮度按比例 ``RGB * (Y_new / Y)`` 缩放，保持 RGB 通道比例
   （因此保持色相 / 彩度关系）；近黑（``Y`` 低于约 0.02–0.08）平滑过渡到
   "三通道加同一亮度增量"的中性加法，避免比值放大暗部彩噪；
7. 色域保护：对 ``Y_new <= 1`` 且输入仍在 ``[0, 1]`` 色域内的像素，若某通道
   超出 ``[0, 1]``，则保持目标亮度与色相、把彩度向目标亮度柔和收缩（与胶片
   柔调相同的色域压缩思路）；输入本身已经带有 ``> 1`` 通道的扩展高光余量
   （例如上游风格预设 / 光照叠加产生，``Y`` 可以仍 ``<= 1``）不做高侧压缩，
   而是按亮度比例保留余量直到流水线最终裁剪。否则对这类像素在任意微小强度下
   都会触发与强度无关的压缩，把低通道"漂白"，破坏 ``strength -> 0+`` 连续性。

参数意义：``strength=0`` 为恒等；典型清晰度强度约 0.25–0.7（100% 为强局部对比），
``radius`` 为短边比例，默认 0.02（1000px 短边约 20px 高斯 sigma）；小半径偏细
纹理 / 局部层次，大半径偏大尺度体积感与画面层次。效果只做传统、可解释的
像素运算，不是锐化替代品，也不是生成式超分或内容重绘。
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from ..adjustments.base import (
    prepare_pixels,
    register_adjustment,
    validate_parameter,
)
from .base import VisualEffect, smoothstep01

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

_MIN_RADIUS = 0.003
_MAX_RADIUS = 0.08
_DEFAULT_RADIUS = 0.02

# 软限幅：任何像素由清晰度带来的亮度改变量不超过该值（tanh 饱和）。
_DETAIL_LIMIT = 0.10
# 影调保护：深阴影从 0 平滑过渡到全效；高光从 0.88 平滑过渡到全保护。
_SHADOW_FADE = 0.20
_HIGHLIGHT_START = 0.88
_HIGHLIGHT_SPAN = 1.0 - _HIGHLIGHT_START
# 近黑使用中性加法的过渡区间；高于该区间按比例缩放 RGB。
_RATIO_START = 0.02
_RATIO_END = 0.08
_RATIO_SPAN = _RATIO_END - _RATIO_START

# 低通加速阈值：sigma 中等及以下或图像较小时直接调用 OpenCV 可分离高斯模糊（精确），
# 只有大图 / 大半径（sigma > 24px，例如 12MP 默认半径约 60px）才用降采样近似。
_GAUSSIAN_DIRECT_MAX_SIGMA = 24.0
_GAUSSIAN_MIN_IMAGE_SIDE = 32
_GAUSSIAN_DOWNSAMPLE_TARGET_SIGMA = 2.0
_GAUSSIAN_MIN_REDUCED_SIDE = 8

_EPS = 1e-6


def _direct_gaussian_blur(luma: np.ndarray, sigma: float) -> np.ndarray:
    """直接调用 OpenCV 可分离高斯模糊（反射边界），返回 float32。"""
    return cv2.GaussianBlur(
        luma,
        (0, 0),
        sigmaX=sigma,
        sigmaY=sigma,
        borderType=cv2.BORDER_REFLECT,
    ).astype(np.float32, copy=False)


def _gaussian_lowpass(luma: np.ndarray, sigma: float) -> np.ndarray:
    """对单通道亮度做高斯低通，供差分高斯细节计算使用。

    当 ``sigma`` 较大时，低通信号本身非常平滑：先按面积插值降采样，在低分辨率
    上做高斯模糊，再双线性插值回原尺寸。这是对同一个大半径高斯低通的数值近似
    （不是多尺度堆叠），可显著降低普通 CPU 上的大图开销。

    Args:
        luma: 形如 ``(H, W)`` 的 float32 亮度图。
        sigma: 高斯标准差（像素），必须为正。

    Returns:
        与 ``luma`` 同形状的 float32 低通结果。
    """
    height, width = luma.shape
    if sigma <= _GAUSSIAN_DIRECT_MAX_SIGMA or min(height, width) < _GAUSSIAN_MIN_IMAGE_SIDE:
        return _direct_gaussian_blur(luma, sigma)

    factor = max(1, int(round(sigma / _GAUSSIAN_DOWNSAMPLE_TARGET_SIGMA)))
    factor = min(factor, max(1, min(height, width) // _GAUSSIAN_MIN_REDUCED_SIDE))
    if factor <= 1:
        return _direct_gaussian_blur(luma, sigma)

    small_width = max(1, width // factor)
    small_height = max(1, height // factor)
    reduced = cv2.resize(luma, (small_width, small_height), interpolation=cv2.INTER_AREA)
    reduced = cv2.GaussianBlur(
        reduced,
        (0, 0),
        sigmaX=sigma / factor,
        sigmaY=sigma / factor,
        borderType=cv2.BORDER_REFLECT,
    )
    restored = cv2.resize(reduced, (width, height), interpolation=cv2.INTER_LINEAR)
    return restored.astype(np.float32, copy=False)


@register_adjustment
@dataclass(frozen=True)
class ClarityEffect(VisualEffect):
    """清晰度 / 局部微对比：大半径亮度局部对比，带软限幅与影调 / 色域保护。

    算法见模块文档：在 sRGB 亮度上计算 ``Y - GaussianBlur(Y, sigma)``，对细节做
    ``tanh`` 软限幅，在深阴影与高光附近平滑减弱，按亮度比例映射回 RGB（近黑改用
    中性加法），并对超色域彩度做柔和压缩。效果只改变已有像素的局部明暗分配，
    不生成 / 替换 / 增删内容，也不做背景虚化或生成式超分。

    可通过节点蒙版限制作用区域（由 :class:`~ai_photography.core.pipeline.Pipeline`
    统一混合）；蒙版不在本效果内部读取。

    Attributes:
        strength: 局部微对比强度，范围 ``[0, 1]``，默认 0.0（恒等）。典型 0.25–0.7；
            1.0 为强局部对比，单像素亮度改变量仍被软限幅在约 0.10 以内。
        radius: 局部对比高斯半径，作为较短图像边长的比例，范围
            ``[0.003, 0.08]``，默认 0.02（1000px 短边约 20px sigma）。小半径偏
            细纹理 / 局部层次，大半径偏大尺度体积感；半径越大，受影响的尺度越粗。
    """

    strength: float = 0.0
    radius: float = _DEFAULT_RADIUS

    type_name = "clarity"
    display_name = "清晰度 / 局部微对比"
    effect_family = "tone"

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "strength",
            validate_parameter("strength", self.strength, minimum=0.0, maximum=1.0),
        )
        object.__setattr__(
            self,
            "radius",
            validate_parameter(
                "radius",
                self.radius,
                minimum=_MIN_RADIUS,
                maximum=_MAX_RADIUS,
            ),
        )

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """在 sRGB 亮度上增强大半径局部对比，并映射回 RGB。

        Args:
            pixels: 形如 ``(H, W, 3)`` 的 sRGB 编码 float32 工作缓冲区；数值非负，
                可大于 1.0 以保留高光余量。不会原地修改该数组。

        Returns:
            与输入同形状的非负 float32 RGB 数组。对 ``[0, 1]`` 输入，输出落在
            ``[0, 1]`` 内；输入已含 ``> 1`` 通道的扩展高光余量像素（例如上游
            预设 / 光照叠加产生，亮度可以仍 ``<= 1``）保留高光余量并按亮度
            比例缩放，不做高侧色域压缩，等待流水线最终裁剪。

        Raises:
            AdjustmentError: 输入形状 / 通道数不正确、为空、包含负值或非有限值。
        """
        array = prepare_pixels(pixels)
        if self.strength == 0.0:
            return array.copy()

        height, width = array.shape[:2]
        # 逐通道取连续二维数组：后续所有运算都在 2D 平面内完成，避免对 (H, W, 3)
        # 做慢速的尾轴归约与三维广播（12MP 下可提速约 3 倍，数值结果一致）。
        red = np.ascontiguousarray(array[..., 0])
        green = np.ascontiguousarray(array[..., 1])
        blue = np.ascontiguousarray(array[..., 2])

        luma = _LUMA_WEIGHTS[0] * red + _LUMA_WEIGHTS[1] * green + _LUMA_WEIGHTS[2] * blue

        # 1) 大半径亮度低通与细节（diff of Gaussians）
        sigma_px = max(float(self.radius) * float(min(height, width)), 1e-3)
        low = _gaussian_lowpass(luma, sigma_px)
        detail = luma - low

        # 2) 软限幅：把任意强度的边缘细节压到 limit 以内，避免无界过冲 / 下冲
        limit = np.float32(_DETAIL_LIMIT)
        limited_detail = limit * np.tanh(detail / limit)

        # 3) 影调保护：深阴影与高光附近平滑减弱（纯黑 / 纯白保持稳定）
        shadow_weight = smoothstep01(
            np.clip(
                luma / np.float32(_SHADOW_FADE),
                np.float32(0.0),
                np.float32(1.0),
            )
        )
        highlight_weight = np.float32(1.0) - smoothstep01(
            np.clip(
                (luma - np.float32(_HIGHLIGHT_START)) / np.float32(_HIGHLIGHT_SPAN),
                np.float32(0.0),
                np.float32(1.0),
            )
        )

        # 4) 目标亮度（保持非负）
        target = luma + np.float32(self.strength) * (shadow_weight * highlight_weight) * limited_detail
        target = np.maximum(target, np.float32(0.0))

        # 5) 映射回 RGB：中高亮度按 Y_new / Y 等比缩放（保持通道比例 / 色相关系），
        #    近黑平滑过渡到三通道中性加法（避免比值放大暗部彩噪）。
        delta = target - luma
        ratio_blend = smoothstep01(
            np.clip(
                (luma - np.float32(_RATIO_START)) / np.float32(_RATIO_SPAN),
                np.float32(0.0),
                np.float32(1.0),
            )
        )
        ratio = target / np.maximum(luma, np.float32(_EPS))
        red_neutral = red + delta
        green_neutral = green + delta
        blue_neutral = blue + delta
        red_scaled = red * ratio
        green_scaled = green * ratio
        blue_scaled = blue * ratio
        red_out = red_neutral + (red_scaled - red_neutral) * ratio_blend
        green_out = green_neutral + (green_scaled - green_neutral) * ratio_blend
        blue_out = blue_neutral + (blue_scaled - blue_neutral) * ratio_blend

        # 6) 色域保护：对目标亮度 <= 1 且输入在 [0, 1] 色域内的像素，若通道越界
        #    则保持亮度 / 色相把彩度向目标亮度柔和收缩。输入本身已有 >1 通道的
        #    扩展高光余量（上游预设 / 光照留下，Y 可能仍 <=1）不做高侧压缩：否则
        #    strength 任意小都会触发与强度无关的压缩、漂白低通道，破坏连续性；
        #    保留余量并让它随亮度比例缩放，最终由流水线统一裁剪。
        one = np.float32(1.0)
        input_maximum = np.maximum(np.maximum(red, green), blue)
        preserves_headroom = input_maximum > one
        maximum = np.maximum(np.maximum(red_out, green_out), blue_out)
        minimum = np.minimum(np.minimum(red_out, green_out), blue_out)
        compress = target <= np.float32(1.0)
        high_scale = np.where(
            (maximum > one) & compress & ~preserves_headroom,
            (one - target) / np.maximum(maximum - target, np.float32(_EPS)),
            one,
        )
        low_scale = np.where(
            (minimum < np.float32(0.0)) & compress,
            target / np.maximum(target - minimum, np.float32(_EPS)),
            one,
        )
        gamut_scale = np.clip(
            np.minimum(high_scale, low_scale),
            np.float32(0.0),
            np.float32(1.0),
        )
        red_out = np.maximum(target + (red_out - target) * gamut_scale, np.float32(0.0))
        green_out = np.maximum(target + (green_out - target) * gamut_scale, np.float32(0.0))
        blue_out = np.maximum(target + (blue_out - target) * gamut_scale, np.float32(0.0))

        return np.stack((red_out, green_out, blue_out), axis=-1).astype(np.float32, copy=False)
