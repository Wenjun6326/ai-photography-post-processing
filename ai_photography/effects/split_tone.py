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
from .base import VisualEffect, smoothstep01

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

# 最大注入的 OKLab 色度偏移量（0.075 在 OKLab 中足以产生明显的青橙/冷暖电影感，同时不过火）
_MAX_TINT_CHROMA = 0.075
# 彩度保护参考阈值：OKLab C >= 0.14 已属于明显饱和色块
_CHROMA_PROTECT_REF = 0.14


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
        excess = np.maximum(array - np.float32(1.0), np.float32(0.0))
        base = np.minimum(array, np.float32(1.0))

        flat_base = base.reshape(-1, 3)
        luma = np.clip(flat_base @ _LUMA_WEIGHTS, np.float32(0.0), np.float32(1.0))
        lab = rgb_to_oklab(flat_base)
        lightness = lab[:, 0]
        a_chan = lab[:, 1]
        b_chan = lab[:, 2]
        chroma = np.hypot(a_chan, b_chan)

        # 分界中心随 balance ∈ [-1, 1] 在 [0.22, 0.78] 间移动：
        # balance > 0 降低分界点，使高光染色覆盖更多中间调；balance < 0 使阴影染色覆盖更多。
        pivot = np.float32(0.50 - 0.28 * self.balance)
        shadow_end = np.clip(pivot + np.float32(0.15), np.float32(0.10), np.float32(0.95))
        highlight_start = np.clip(pivot - np.float32(0.15), np.float32(0.05), np.float32(0.90))

        # 阴影权重：在暗部高，向 shadow_end 平滑衰减为 0；同时在极黑（Y < 0.015）处轻收，避免纯黑死底泛色雾
        shadow_zone = np.float32(1.0) - smoothstep01(
            np.clip(luma / np.maximum(shadow_end, np.float32(1e-4)), 0.0, 1.0)
        )
        toe_guard = np.float32(0.25) + np.float32(0.75) * smoothstep01(
            np.clip(luma / np.float32(0.04), 0.0, 1.0)
        )
        shadow_weight = shadow_zone * toe_guard * np.float32(self.shadow_strength)

        # 高光权重：从 highlight_start 平滑升至 1；在接近纯白 1.0 处柔和收敛，保留高光洁净感
        highlight_zone = smoothstep01(
            np.clip(
                (luma - highlight_start) / np.maximum(np.float32(1.0) - highlight_start, np.float32(1e-4)),
                0.0,
                1.0,
            )
        )
        shoulder_guard = np.float32(1.0) - np.float32(0.45) * smoothstep01(
            np.clip((luma - np.float32(0.92)) / np.float32(0.08), 0.0, 1.0)
        )
        highlight_weight = highlight_zone * shoulder_guard * np.float32(self.highlight_strength)

        # 高彩度保护：原有彩度越高，越少叠加异色偏移
        chroma_ratio = smoothstep01(
            np.clip(chroma / np.float32(_CHROMA_PROTECT_REF), 0.0, 1.0)
        )
        protection_gate = np.float32(1.0) - np.float32(self.chroma_protection * 0.88) * chroma_ratio

        sh_rad = np.float32(np.radians(self.shadow_hue_deg))
        hi_rad = np.float32(np.radians(self.highlight_hue_deg))
        max_c = np.float32(_MAX_TINT_CHROMA)

        delta_a = (
            shadow_weight * np.cos(sh_rad) + highlight_weight * np.cos(hi_rad)
        ) * max_c * protection_gate
        delta_b = (
            shadow_weight * np.sin(sh_rad) + highlight_weight * np.sin(hi_rad)
        ) * max_c * protection_gate

        new_lab = np.stack([lightness, a_chan + delta_a, b_chan + delta_b], axis=-1)
        adjusted = oklab_to_rgb(new_lab).reshape(shape)
        return np.maximum(adjusted + excess, np.float32(0.0)).astype(
            np.float32, copy=False
        )


__all__ = ["SplitToneEffect"]
