"""冷暖分离（Split Tone）：在 OKLab 中为阴影与高光分别加入色度的非生成式色彩分级。

设计动机（来自摄影 / 电影调色实践）：

* 冷暖分离（split toning）是传统暗房与数字调色里的常用色彩分级手法：给阴影
  加冷色、给高光加暖色（或反过来），用"暗部冷、亮部暖"的色彩对比营造氛围，
  同时保持画面的明暗结构；
* 直接在 RGB 里染色容易改变感知亮度、让暗部变脏或让高光先撞上色域边界；
  OKLab / OKLCh 能把感知亮度 ``L`` 与色度 ``(a, b)`` 分开，因此可以在尽量保持
  ``L`` 不变的前提下只叠加色度向量，方向由色相角决定；
* 近黑 / 近白像素的色域容量很小，强染色容易造成色偏或撞到通道边界；纯黑 /
  纯白更不应被染成彩色，因此按亮度做平滑保护；中间调尽量少染，避免整张画面
  被统一罩上一层颜色。

算法（逐像素、无空间运算）：

1. 把输入 sRGB 编码 RGB 转换为 OKLab；输入可含大于 1 的高光余量，先暂存余量，
   最后原样加回，保留高光余量；
2. 依据 OKLab 感知亮度 ``L`` 计算两个平滑权重：阴影权重在低亮度处为 1，向分界
   点平滑衰减到 0；高光权重在分界点处为 0，向高亮度平滑升到 1。分界点
   ``pivot = 0.58 - 0.16 * balance``：``balance > 0`` 时下移，让更多中间调进入
   高光染色（偏暖高光）；``balance < 0`` 时上移，让更多中间调进入阴影染色
   （偏冷阴影），与常见分色调工具的 Balance 语义一致；
3. 近黑保护：阴影权重乘以 ``smoothstep(L / 0.28)``，纯黑权重为 0；近白保护：
   高光权重乘以 ``1 - smoothstep((L - 0.88) / 0.12)``，纯白权重为 0；
4. 色度叠加：``Δa = δ · w · cos(h)``、``Δb = δ · w · sin(h)``（h 为色相角弧度），
   其中 ``δ = strength · tint · MAX_TINT``（``MAX_TINT = 0.12``），``L`` 保持不变；
5. 用 ``oklab_to_rgb`` 转回 sRGB（自带线性 RGB 柔和色域压缩：超出色域时保持线性
   亮度与色相方向、只收缩彩度，不会逐通道硬裁剪）；加回步骤 1 暂存的高光余量。

参数意义：``strength=0`` 或两种 ``tint`` 都为 0 时恒等；默认色相
``shadow_hue=220``（冷蓝）、``highlight_hue=45``（暖橙黄），典型强度
``strength=1.0``、两个 ``tint≈0.35–0.6`` 得到从克制到明显的冷暖分离；
``balance`` 可在 ``[-1, 1]`` 内移动阴影 / 高光的分界。

本效果只改变已有像素的色度，不生成光源、窗光、霓虹或任何新内容，不改变物体
结构、纹理与位置；逐像素运算没有邻域混合、光晕或空间位移。需要只对天空 / 人物 /
背景等区域染色时，通过流水线的节点蒙版做局部混合。
"""

from __future__ import annotations

import math
from dataclasses import dataclass

import numpy as np

from ..adjustments.base import (
    prepare_pixels,
    register_adjustment,
    validate_parameter,
)
from ..core.oklab import oklab_to_rgb, rgb_to_oklab
from .base import VisualEffect, smoothstep01

# 单个 tint 满值（strength=1、tint=1）时最多叠加的 OKLab 色度模长。
# 12% 左右的色度在 OKLab 中属于"克制到明显"的染色范围：tint=0.35 时约 0.042，
# 在暗部 / 高光上可见但不至于把中性灰推成荧光色。
_MAX_TINT = 0.12

# OKLab 亮度分界（默认值，约等于 sRGB 中灰稍暗处）：分界处两种染色权重都为 0，
# 让中间调尽量保持中性。balance=±1 时分界在 [0.42, 0.74] 内移动。
_PIVOT = 0.58
_BALANCE_SPAN = 0.16

# 阴影从分界向下经过 _SHADOW_FADE 宽度平滑升到满权重；高光从分界向上经过
# _HIGHLIGHT_FADE 宽度平滑升到满权重。
_SHADOW_FADE = 0.34
_HIGHLIGHT_FADE = 0.32

# 近黑 / 近白保护：纯黑处阴影权重为 0，到 L≈0.28 才完全放开；高光从 L≈0.88
# 开始向纯白衰减，纯白处权重为 0。这样纯黑 / 纯白不被染色，近黑 / 近白只在
# 色域允许的范围内轻微带色。
_BLACK_GUARD = 0.28
_WHITE_GUARD_START = 0.88


def _split_tone_weights(
    lightness: np.ndarray, balance: float
) -> tuple[np.ndarray, np.ndarray]:
    """按 OKLab 亮度计算阴影 / 高光染色权重（含近黑 / 近白保护）。

    Args:
        lightness: 形状为 ``(N,)`` 的 OKLab 感知亮度数组（0 为黑，约 1 为白）。
        balance: 阴影 / 高光分界偏移，范围 ``[-1, 1]``；正值让分界下移、更多
            中间调进入高光染色，负值让分界上移、更多中间调进入阴影染色。

    Returns:
        ``(shadow_weight, highlight_weight)`` 两个与 ``lightness`` 同形状的
        float32 数组，取值均在 ``[0, 1]``；中间调分界附近两者都接近 0，
        纯黑处阴影权重为 0，纯白处高光权重为 0。
    """
    pivot = np.float32(_PIVOT - _BALANCE_SPAN * balance)

    # 阴影带：[pivot - _SHADOW_FADE, pivot] 上从 1 平滑降到 0。
    shadow_span = np.float32(_SHADOW_FADE)
    shadow_position = np.clip(
        (lightness - (pivot - shadow_span)) / shadow_span,
        np.float32(0.0),
        np.float32(1.0),
    )
    shadow_band = np.float32(1.0) - smoothstep01(shadow_position)

    # 高光带：[pivot, pivot + _HIGHLIGHT_FADE] 上从 0 平滑升到 1。
    highlight_span = np.float32(_HIGHLIGHT_FADE)
    highlight_position = np.clip(
        (lightness - pivot) / highlight_span,
        np.float32(0.0),
        np.float32(1.0),
    )
    highlight_band = smoothstep01(highlight_position)

    # 近黑保护：纯黑权重为 0，亮度升到 _BLACK_GUARD 以上完全放开。
    black_position = np.clip(
        lightness / np.float32(_BLACK_GUARD),
        np.float32(0.0),
        np.float32(1.0),
    )
    black_guard = smoothstep01(black_position)

    # 近白保护：亮度升到 _WHITE_GUARD_START 以上开始衰减，纯白权重为 0。
    white_span = np.float32(1.0 - _WHITE_GUARD_START)
    white_position = np.clip(
        (lightness - np.float32(_WHITE_GUARD_START)) / white_span,
        np.float32(0.0),
        np.float32(1.0),
    )
    white_guard = np.float32(1.0) - smoothstep01(white_position)

    shadow_weight = (shadow_band * black_guard).astype(np.float32, copy=False)
    highlight_weight = (highlight_band * white_guard).astype(np.float32, copy=False)
    return shadow_weight, highlight_weight


@register_adjustment
@dataclass(frozen=True)
class SplitToneEffect(VisualEffect):
    """冷暖分离：给阴影与高光分别叠加冷 / 暖（可自定义）色度，保持感知亮度。

    在 OKLab 中按亮度平滑分配权重，只向 ``(a, b)`` 叠加色度向量，方向由色相角
    决定；OKLab 亮度 ``L`` 保持不变，超出 sRGB 色域时由 ``oklab_to_rgb`` 做柔和
    压缩。中间调分界附近权重接近 0，纯黑 / 纯白有额外保护；逐像素运算，不生成
    光源或内容，不改变结构。

    Attributes:
        strength: 整体强度，范围 ``[0, 1]``，默认 0（恒等）。典型 0.6–1.0。
        shadow_hue: 阴影染色色相角（OKLab 色相，度），范围 ``[0, 360]``，
            默认 220（冷蓝）。0 / 360 等价（偏红）；30 为暖橙；120 为绿。
        shadow_tint: 阴影染色强度，范围 ``[0, 1]``，默认 0.35。实际叠加色度
            幅值约为 ``strength * shadow_tint * 0.12``；0 表示不给阴影染色。
        highlight_hue: 高光染色色相角（OKLab 色相，度），范围 ``[0, 360]``，
            默认 45（暖橙黄）；反向配色可设为 220（冷高光）。
        highlight_tint: 高光染色强度，范围 ``[0, 1]``，默认 0.35；0 表示不给
            高光染色。
        balance: 阴影 / 高光权重分界，范围 ``[-1, 1]``，默认 0。正值让分界向
            阴影方向移动（更多中间调被高光染色，偏暖高光）；负值让分界向高光
            方向移动（更多中间调被阴影染色，偏冷阴影）。
    """

    strength: float = 0.0
    shadow_hue: float = 220.0
    shadow_tint: float = 0.35
    highlight_hue: float = 45.0
    highlight_tint: float = 0.35
    balance: float = 0.0

    type_name = "split_tone"
    display_name = "冷暖分离"
    effect_family = "color"

    def __post_init__(self) -> None:
        for name, minimum, maximum in (
            ("strength", 0.0, 1.0),
            ("shadow_hue", 0.0, 360.0),
            ("shadow_tint", 0.0, 1.0),
            ("highlight_hue", 0.0, 360.0),
            ("highlight_tint", 0.0, 1.0),
            ("balance", -1.0, 1.0),
        ):
            object.__setattr__(
                self,
                name,
                validate_parameter(name, getattr(self, name), minimum=minimum, maximum=maximum),
            )

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """按亮度权重给阴影 / 高光叠加色度，保持 OKLab 亮度与高光余量。

        Args:
            pixels: ``(H, W, 3)`` sRGB 编码 float32 RGB 数组；数值不小于 0，
                允许大于 1 的高光余量。不会被原地修改。

        Returns:
            与输入同形状的非负 float32 RGB 数组；输入在 ``[0, 1]`` 内时输出也在
            ``[0, 1]`` 内，输入带大于 1 的余量时余量原样保留。只有 ``strength=0``
            或两种 ``tint`` 都为 0 时返回精确副本（恒等）。

        Raises:
            AdjustmentError: 输入不是合法的 ``(H, W, 3)`` 非负有限数组。
        """
        array = prepare_pixels(pixels)
        if self.strength == 0.0 or (self.shadow_tint == 0.0 and self.highlight_tint == 0.0):
            return array.copy()

        shape = array.shape
        # 保留 >1 的高光余量：OKLab 往返只处理 [0, 1] 的基底，最后把余量加回。
        excess = np.maximum(array - np.float32(1.0), np.float32(0.0))
        base = np.minimum(array, np.float32(1.0))

        # 摊平为 (N, 3) 做 OKLab 往返，与 VibranceAdjustment 的做法一致。
        lab = rgb_to_oklab(base.reshape(-1, 3))
        lightness = lab[:, 0]
        a_channel = lab[:, 1]
        b_channel = lab[:, 2]

        shadow_weight, highlight_weight = _split_tone_weights(lightness, self.balance)

        shadow_amount = np.float32(self.strength * self.shadow_tint * _MAX_TINT)
        highlight_amount = np.float32(self.strength * self.highlight_tint * _MAX_TINT)
        shadow_angle = math.radians(self.shadow_hue)
        highlight_angle = math.radians(self.highlight_hue)

        # 只改 (a, b)，保持 L 不变；色相角决定色度向量方向。
        adjusted_a = (
            a_channel
            + shadow_amount * shadow_weight * np.float32(math.cos(shadow_angle))
            + highlight_amount * highlight_weight * np.float32(math.cos(highlight_angle))
        )
        adjusted_b = (
            b_channel
            + shadow_amount * shadow_weight * np.float32(math.sin(shadow_angle))
            + highlight_amount * highlight_weight * np.float32(math.sin(highlight_angle))
        )

        adjusted = oklab_to_rgb(
            np.stack([lightness, adjusted_a, adjusted_b], axis=-1)
        ).reshape(shape)
        result = adjusted + excess
        return np.maximum(result, np.float32(0.0)).astype(np.float32, copy=False)
