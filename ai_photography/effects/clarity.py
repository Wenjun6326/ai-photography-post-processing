"""清晰度分配 / 保边局部微对比效果（Clarity Effect，仅正向增强）。

设计动机（第九阶段 ``clarity_asymmetry`` 与第十阶段非生成式原语）：

* Dario Bonetto《Urban Dissociation》等参考的核心操作逻辑是“清晰度不对称分配”：
  将可读的边缘与微对比有选择地分配给承载情绪的动机（反射、屏幕、受光边缘或主体），
  周围区域保持原样；
* **严格仅正向（``0.0 <= amount <= 1.0``）**：只提升目标区域的局部中频微对比，
  不允许负向 clarity（局部模糊 / 假景深柔化），从根源上消除与内容守卫“禁止假景深”
  原则的边界歧义；
* **抗光晕（Halo-resistant）**：普通高斯反锐化掩模（Unsharp Mask）在高反差边缘
  （如亮建筑与暗天空交界）会产生明显的白边 / 黑边光晕，与低分辨率蒙版叠加时更会
  出现双重光晕。本实现采用：
  1. 双边保边滤波（Bilateral Filter）提取基础层，并在大阶跃边缘处用非线性软限制
     （soft-knee S-curve ``tanh`` 衰减）抑制强边缘过冲，只放大中低幅度的局部微对比；
  2. **暗部抑噪门限（``shadow_protection``）**：按平滑基础亮度抑制极暗区域（夜景阴影、
     高 ISO 暗部）的清晰度增益，防止把暗部彩噪和 JPEG 块放大成脏斑；
  3. **高光余量保护**：在 sRGB 底座 ``[0, 1]`` 上提取微对比并按亮度比例/加性软限制
     回写，完整保留 ``>1.0`` 的超白高光余量。

性能说明（Stage 12 热点优化，算法、半径、强度与输出保持不变）：

* 通道级 ``maximum`` 代替 ``array.max(axis=-1)``（避免跨步归约，快约一个数量级）；
* 回写公式等价改写为 ``array * (a + blend*ratio) + delta * a``（``a = 1 - blend``），
  减少 3 通道整数组的临时数组与运算次数；
* tanh 软膝、暗部 / 高光门限、smoothstep 使用原地运算复用缓冲区；
* 只对 ``luminance <= 1e-4`` 的极暗像素去掉 ``np.where`` 分支（此时 ``blend ≈ 0``，
  差异 < 1e-6，已在极值 / 暗部图上验证）。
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
from .base import VisualEffect

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

_MIN_RADIUS = 0.002
_MAX_RADIUS = 0.15
_CLARITY_GAIN = 0.85
# 边缘差值软膝阈值：微对比（|d| <= 0.08）线性放大，强阶跃边缘（|d| >> 0.12）自动饱和防白边
_DETAIL_KNEE = 0.10


def _smoothstep01_inplace(values: np.ndarray) -> np.ndarray:
    """裁剪到 [0,1] 后做三次平滑阶跃；原地复用数组，结果与 ``smoothstep01`` 逐位一致。"""
    t = np.clip(values, np.float32(0.0), np.float32(1.0))
    squared = np.multiply(t, t)
    t *= np.float32(-2.0)
    t += np.float32(3.0)
    np.multiply(t, squared, out=t)
    return t


def _edge_preserving_base(luma: np.ndarray, sigma_px: float) -> np.ndarray:
    """用保边双边滤波提取平滑基础层（大半径时先温和降采样以保证 CPU 交互速度）。"""
    height, width = luma.shape
    contiguous = np.ascontiguousarray(luma, dtype=np.float32)
    sigma_color = 0.12  # 保边光度标准差：保留强边界（跳跃 > 0.25），平滑中频微纹理

    if sigma_px <= 4.0 or min(height, width) < 32:
        return cv2.bilateralFilter(
            contiguous,
            d=0,
            sigmaColor=sigma_color,
            sigmaSpace=max(1.0, sigma_px),
            borderType=cv2.BORDER_REFLECT,
        ).astype(np.float32, copy=False)

    factor = min(max(1, int(round(sigma_px / 3.0))), max(1, min(height, width) // 16))
    if factor <= 1:
        return cv2.bilateralFilter(
            contiguous,
            d=0,
            sigmaColor=sigma_color,
            sigmaSpace=max(1.0, sigma_px),
            borderType=cv2.BORDER_REFLECT,
        ).astype(np.float32, copy=False)

    small_w = max(1, width // factor)
    small_h = max(1, height // factor)
    small = cv2.resize(contiguous, (small_w, small_h), interpolation=cv2.INTER_AREA)
    filtered_small = cv2.bilateralFilter(
        small,
        d=0,
        sigmaColor=sigma_color,
        sigmaSpace=max(1.0, sigma_px / factor),
        borderType=cv2.BORDER_REFLECT,
    )
    return cv2.resize(
        filtered_small, (width, height), interpolation=cv2.INTER_LINEAR
    ).astype(np.float32, copy=False)


@register_adjustment
@dataclass(frozen=True)
class ClarityEffect(VisualEffect):
    """保边局部微对比增强（仅正向，配合蒙版可做清晰度不对称分配）。

    Attributes:
        amount: 清晰度增强强度，严格限制在 ``[0, 1]``（0 表示不变；拒绝负数，
            不提供局部模糊 / 假景深）。
        radius: 局部对比空间半径，作为图像较短边长的比例，范围 ``[0.002, 0.15]``，
            默认 ``0.015``（在 1000px 短边上约 15px 中频邻域）。
        shadow_protection: 暗部抑噪保护强度，范围 ``[0, 1]``，默认 ``0.60``；
            越高则深暗部（亮度 < 0.18）的微对比放大越克制，防止夜景 / 高 ISO
            暗部噪点被放大成脏斑。
    """

    amount: float = 0.0
    radius: float = 0.015
    shadow_protection: float = 0.60

    type_name = "clarity"
    display_name = "清晰度（局部微对比）"
    effect_family = "tone"

    def __post_init__(self) -> None:
        object.__setattr__(
            self,
            "amount",
            validate_parameter("amount", self.amount, minimum=0.0, maximum=1.0),
        )
        object.__setattr__(
            self,
            "radius",
            validate_parameter(
                "radius", self.radius, minimum=_MIN_RADIUS, maximum=_MAX_RADIUS
            ),
        )
        object.__setattr__(
            self,
            "shadow_protection",
            validate_parameter(
                "shadow_protection", self.shadow_protection, minimum=0.0, maximum=1.0
            ),
        )

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """提取保边中频细节并增强局部微对比；抑制暗部噪点与强边缘白边光晕。"""
        array = prepare_pixels(pixels)
        if self.amount == 0.0:
            return array.copy()

        height, width = array.shape[:2]
        short_side = float(min(height, width))
        sigma_px = max(1.0, float(self.radius) * short_side)

        # 分离 >1.0 的扩展高光余量，在 [0, 1] 显示亮度底座上提取中频微对比
        luminance = array @ _LUMA_WEIGHTS
        base_luma = np.clip(luminance, np.float32(0.0), np.float32(1.0))
        base_layer = _edge_preserving_base(base_luma, sigma_px)

        # 软膝抑制：细中频纹理全量通过，剧烈阶跃边界通过 tanh 限幅防止白边/黑边光晕
        knee = np.float32(_DETAIL_KNEE)
        detail = base_luma - base_layer
        detail /= knee
        np.tanh(detail, out=detail)
        detail *= knee

        # 暗部抑噪门限 + 超亮部防硬截断门限（基于平滑 base_layer 计算，空间连续无颗粒伪影）
        shadow_protection = np.float32(self.shadow_protection)
        shadow_gate = _smoothstep01_inplace(base_layer / np.float32(0.20))
        shadow_gate *= shadow_protection
        shadow_gate += np.float32(1.0) - shadow_protection
        highlight_gate = _smoothstep01_inplace(
            (base_layer - np.float32(0.82)) / np.float32(0.18)
        )
        highlight_gate *= np.float32(0.65)
        highlight_gate *= np.float32(-1.0)
        highlight_gate += np.float32(1.0)

        # delta_luma = gain * halo_safe_detail * shadow_gate * highlight_gate（保持原运算顺序）
        detail *= np.float32(self.amount * _CLARITY_GAIN)
        detail *= shadow_gate
        detail *= highlight_gate

        target_luma = np.maximum(luminance + detail, np.float32(0.0))

        # 混合加性与乘性回写（与原始公式等价：array * (a + blend*ratio) + delta * a，
        # 其中 a = 1 - blend、blend = smoothstep(luminance/0.06)）。
        # 极暗处 blend ≈ 0，ratio 使用 max(luminance, 1e-4) 保护除零；去掉了仅在
        # luminance <= 1e-4 时生效的 np.where 分支（此时贡献 < 1e-6）。
        ratio = target_luma / np.maximum(luminance, np.float32(1e-4))
        blend = _smoothstep01_inplace(luminance / np.float32(0.06))
        additive_weight = np.float32(1.0) - blend
        factor = blend * ratio
        factor += additive_weight
        result = array * factor[:, :, np.newaxis]
        result += detail[:, :, np.newaxis] * additive_weight[:, :, np.newaxis]

        # 对原本 <=1.0 的像素，限制微对比不把单通道推爆到 >1.0（产生白边）；
        # 对原本 >1.0 的超白高光像素，保留其原始上限。
        channel_ceiling = np.maximum(
            np.maximum(array[:, :, 0], array[:, :, 1]), array[:, :, 2]
        )
        np.maximum(channel_ceiling, np.float32(1.0), out=channel_ceiling)
        np.clip(
            result,
            np.float32(0.0),
            channel_ceiling[:, :, np.newaxis],
            out=result,
        )
        return result


__all__ = ["ClarityEffect"]
