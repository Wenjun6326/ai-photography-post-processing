"""冷暖分离 / 色彩分级效果（Split-Tone Effect，OKLab 感知空间 + 高彩度保护）。

设计动机（第九阶段 ``night_cold_warm`` / ``night_cyan_orange`` / ``complex_color_layers``）：

* Todd Hido（夜景暖窗 vs 冷暗外部）与 Lasse Erkola（雨夜青蓝阴影 vs 橙黄暖光）的
  核心色彩逻辑是**明度分区的冷暖分离**：阴影偏冷青/蓝、高光偏暖琥珀/橙，而不是
  把整张图统一加暖或加蓝；
* 传统 RGB / HLS 分离色调直接往所有暗部像素叠加青蓝色偏，遇到 Alex Webb
  （``complex_color_layers``）那种“深阴影里原本就有浓烈红 / 黄 / 绿纯色块”的画面时，
  会把原本干净的暗部高彩颜色染浑（muddy shadows）；
* 因此本效果在 **OKLab 感知颜色空间** 的 ``(a, b)`` 色度平面上进行，并内置兩项保护：
  1. **高彩度保护（``chroma_protection``）**：按像素当前 OKLab 彩度 ``C`` 平滑衰减
     染色权重——低彩度/中性灰的阴影和高光获得完整的冷暖倾向注入，而原本已经高饱和的
     色块受到保护，不会被异色染色搞脏；
  2. **深黑底与超白顶点脱色门限（Toe/Shoulder Roll-off）**：极暗纯黑（``Y -> 0``）
     和极亮纯白自动衰减染色彩度，防止纯黑死底泛蓝雾、纯白高光泛黄。

性能说明（Stage 12 热点优化，算法与输出保持不变）：

* 输入全在 ``[0, 1]`` 时不再复制 ``excess`` / ``base`` 两份临时数组，也不在末尾做
  多余的 ``np.maximum(..., 0)``（OKLab 往返输出已保证非负）；
* 色度偏移直接写回 ``rgb_to_oklab`` 返回的新数组，省去 ``np.stack`` 拷贝；
* 权重计算的平滑阶跃用原地运算复用缓冲区（与 ``smoothstep01`` 逐位一致）；
* 色域压缩交由 ``oklab_to_rgb`` 的快速路径（全在色域内时跳过）。
"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..adjustments.base import (
    prepare_pixels,
    register_adjustment,
    validate_parameter,
)
from ..core.oklab import oklab_to_rgb, rgb_to_oklab
from .base import VisualEffect

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

# 最大注入的 OKLab 色度偏移量（0.075 在 OKLab 中足以产生明显的青橙/冷暖电影感，同时不过火）
_MAX_TINT_CHROMA = 0.075
# 彩度保护参考阈值：OKLab C >= 0.14 已属于明显饱和色块
_CHROMA_PROTECT_REF = 0.14


def _smoothstep01_inplace(values: np.ndarray) -> np.ndarray:
    """裁剪到 [0,1] 后做三次平滑阶跃；原地复用数组，结果与 ``smoothstep01`` 逐位一致。"""
    t = np.clip(values, np.float32(0.0), np.float32(1.0))
    squared = np.multiply(t, t)
    t *= np.float32(-2.0)
    t += np.float32(3.0)
    np.multiply(t, squared, out=t)
    return t


@register_adjustment
@dataclass(frozen=True)
class SplitToneEffect(VisualEffect):
    """OKLab 冷暖分离 / 阴影高光色彩分级效果（含高彩度保护）。

    Attributes:
        shadow_hue_deg: 阴影染色色相角（OKLab 度，``[0, 360]``），默认 ``225.0``（冷青蓝）。
        shadow_strength: 阴影染色强度，范围 ``[0, 1]``，默认 ``0.0``。
        highlight_hue_deg: 高光染色色相角（OKLab 度，``[0, 360]``），默认 ``55.0``（暖琥珀橙）。
        highlight_strength: 高光染色强度，范围 ``[0, 1]``，默认 ``0.0``。
        balance: 阴影与高光分界平衡，范围 ``[-1, 1]``，默认 ``0.0``（分界在亮度 0.5；
            正值让高光色调向下延伸，负值让阴影色调向上延伸）。
        chroma_protection: 固有高彩度保护强度，范围 ``[0, 1]``，默认 ``0.70``；
            越高则原本饱和度很高的色块越不会被异色染色污染（仅对中性/低彩区域注入色调）。
    """

    shadow_hue_deg: float = 225.0
    shadow_strength: float = 0.0
    highlight_hue_deg: float = 55.0
    highlight_strength: float = 0.0
    balance: float = 0.0
    chroma_protection: float = 0.70

    type_name = "split_tone"
    display_name = "冷暖分离（色彩分级）"
    effect_family = "color"

    def __post_init__(self) -> None:
        for name, minimum, maximum in (
            ("shadow_hue_deg", 0.0, 360.0),
            ("shadow_strength", 0.0, 1.0),
            ("highlight_hue_deg", 0.0, 360.0),
            ("highlight_strength", 0.0, 1.0),
            ("balance", -1.0, 1.0),
            ("chroma_protection", 0.0, 1.0),
        ):
            object.__setattr__(
                self,
                name,
                validate_parameter(
                    name, getattr(self, name), minimum=minimum, maximum=maximum
                ),
            )

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """在 OKLab (a, b) 平面按亮度分区注入阴影与高光色调，并保护已有高彩度像素。"""
        array = prepare_pixels(pixels)
        if self.shadow_strength == 0.0 and self.highlight_strength == 0.0:
            return array.copy()

        shape = array.shape
        # 只有存在 >1.0 的高光余量时才需要拆分 excess/base；常规 [0,1] 输入直接用原数组。
        if float(array.max()) <= 1.0:
            flat_base = array.reshape(-1, 3)
            excess = None
        else:
            excess = np.maximum(array - np.float32(1.0), np.float32(0.0)).reshape(-1, 3)
            flat_base = np.minimum(array, np.float32(1.0)).reshape(-1, 3)

        luma = np.clip(flat_base @ _LUMA_WEIGHTS, np.float32(0.0), np.float32(1.0))
        lab = rgb_to_oklab(flat_base)
        a_chan = lab[:, 1]
        b_chan = lab[:, 2]
        chroma = np.hypot(a_chan, b_chan)

        # 分界中心随 balance ∈ [-1, 1] 在 [0.22, 0.78] 间移动：
        # balance > 0 降低分界点，使高光染色覆盖更多中间调；balance < 0 使阴影染色覆盖更多。
        pivot = np.float32(0.50 - 0.28 * self.balance)
        shadow_end = np.clip(pivot + np.float32(0.15), np.float32(0.10), np.float32(0.95))
        highlight_start = np.clip(pivot - np.float32(0.15), np.float32(0.05), np.float32(0.90))

        # 阴影权重：在暗部高，向 shadow_end 平滑衰减为 0；同时在极黑（Y < 0.015）处轻收，避免纯黑死底泛色雾
        shadow_zone = _smoothstep01_inplace(
            luma / np.maximum(shadow_end, np.float32(1e-4))
        )
        shadow_zone *= np.float32(-1.0)
        shadow_zone += np.float32(1.0)
        toe_guard = _smoothstep01_inplace(luma / np.float32(0.04))
        toe_guard *= np.float32(0.75)
        toe_guard += np.float32(0.25)
        shadow_weight = shadow_zone * toe_guard
        shadow_weight *= np.float32(self.shadow_strength)

        # 高光权重：从 highlight_start 平滑升至 1；在接近纯白 1.0 处柔和收敛，保留高光洁净感
        highlight_span = np.maximum(
            np.float32(1.0) - highlight_start, np.float32(1e-4)
        )
        highlight_zone = _smoothstep01_inplace(
            (luma - highlight_start) / highlight_span
        )
        shoulder_guard = _smoothstep01_inplace(
            (luma - np.float32(0.92)) / np.float32(0.08)
        )
        shoulder_guard *= np.float32(0.45)
        shoulder_guard *= np.float32(-1.0)
        shoulder_guard += np.float32(1.0)
        highlight_weight = highlight_zone * shoulder_guard
        highlight_weight *= np.float32(self.highlight_strength)

        # 高彩度保护：原有彩度越高，越少叠加异色偏移
        chroma_ratio = _smoothstep01_inplace(
            chroma / np.float32(_CHROMA_PROTECT_REF)
        )
        protection_gate = chroma_ratio * np.float32(self.chroma_protection * 0.88)
        protection_gate *= np.float32(-1.0)
        protection_gate += np.float32(1.0)

        sh_rad = np.float32(np.radians(self.shadow_hue_deg))
        hi_rad = np.float32(np.radians(self.highlight_hue_deg))
        max_c = np.float32(_MAX_TINT_CHROMA)

        delta_a = shadow_weight * np.float32(np.cos(sh_rad)) + highlight_weight * np.float32(
            np.cos(hi_rad)
        )
        delta_a *= max_c
        delta_a *= protection_gate
        delta_b = shadow_weight * np.float32(np.sin(sh_rad)) + highlight_weight * np.float32(
            np.sin(hi_rad)
        )
        delta_b *= max_c
        delta_b *= protection_gate

        # 直接写回 rgb_to_oklab 返回的新数组（L 不变，a/b 叠加冷暖偏移），省去 stack 拷贝。
        lab[:, 1] = a_chan + delta_a
        lab[:, 2] = b_chan + delta_b
        adjusted = oklab_to_rgb(lab).reshape(shape)
        if excess is None:
            return adjusted
        # adjusted ∈ [0,1]、excess ≥ 0，结果已非负，无需再裁剪下界。
        return (adjusted + excess.reshape(shape)).astype(np.float32, copy=False)


__all__ = ["SplitToneEffect"]
