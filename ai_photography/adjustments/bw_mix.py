"""黑白通道混合器（Black & White Channel Mixer）：将彩色或黑白图像转换为灰阶黑白。

为什么需要专门的黑白通道混合器（而不是简单的 ``SaturationAdjustment(-1.0)``）：

* 直接去饱和只按固定 Rec.709 亮度权重混合，蓝天与白云、暖色受光皮肤与阴影往往
  变成相近的灰，丢失街头与建筑摄影的明暗造型；
* 经典黑白摄影使用有色光学滤镜（红滤镜、橙滤镜、黄滤镜、绿滤镜）控制不同色相
  转化为灰阶时的明度：例如红 / 橙滤镜压暗蓝天与冷阴影、提亮暖色受光面与砖墙，
  让几何硬边和云层层次自然分离；
* 本操作是纯逐像素、非生成式的色相通道加权明度映射：
  - 中性灰像素（R=G=B）在任意通道权重与滤镜预设下保持原始亮度不变；
  - 有色像素按 HLS 色相在红 / 黄 / 绿 / 青 / 蓝 / 洋红 6 个通道上的平滑余弦钟形
    权重调节明度，并保留 >1.0 的高光余量；
  - 可选极轻微的银盐冷暖色调 ``tint_warmth``（默认 0.0 为纯正中性灰，彩度严格为 0）。
"""

from __future__ import annotations

from dataclasses import dataclass

import cv2
import numpy as np

from ..core.oklab import oklab_to_rgb, rgb_to_oklab
from .base import (
    Adjustment,
    AdjustmentError,
    prepare_pixels,
    register_adjustment,
    validate_parameter,
)

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

# 6 个色彩通道在 HLS 色相环上的中心角度（度）
_CHANNEL_CENTERS: tuple[tuple[str, float], ...] = (
    ("red", 0.0),
    ("yellow", 60.0),
    ("green", 120.0),
    ("cyan", 180.0),
    ("blue", 240.0),
    ("magenta", 300.0),
)

# 经典黑白光学滤镜预设：每个预设给出 (red, yellow, green, cyan, blue, magenta) 基础权重增量
BW_FILTER_PRESETS: dict[str, dict[str, float]] = {
    "neutral": {
        "red": 0.0,
        "yellow": 0.0,
        "green": 0.0,
        "cyan": 0.0,
        "blue": 0.0,
        "magenta": 0.0,
    },
    "red_filter": {
        "red": 0.42,
        "yellow": 0.28,
        "green": -0.22,
        "cyan": -0.38,
        "blue": -0.52,
        "magenta": 0.10,
    },
    "orange_filter": {
        "red": 0.30,
        "yellow": 0.25,
        "green": -0.12,
        "cyan": -0.25,
        "blue": -0.38,
        "magenta": 0.05,
    },
    "yellow_filter": {
        "red": 0.16,
        "yellow": 0.22,
        "green": -0.04,
        "cyan": -0.14,
        "blue": -0.24,
        "magenta": 0.02,
    },
    "green_filter": {
        "red": -0.20,
        "yellow": 0.18,
        "green": 0.36,
        "cyan": 0.10,
        "blue": -0.22,
        "magenta": -0.18,
    },
}
ALLOWED_BW_PRESETS: tuple[str, ...] = tuple(BW_FILTER_PRESETS)

_CHANNEL_MODULATION_GAIN = 0.55
_TINT_MAX_CHROMA = 0.035
_WARM_TINT_HUE_RAD = float(np.radians(70.0))   # 暖银盐 / 硒棕微调色相
_COOL_TINT_HUE_RAD = float(np.radians(235.0))  # 冷铂金 / 蓝黑微调色相


def _smoothstep01(values: np.ndarray) -> np.ndarray:
    t = np.clip(values, 0.0, 1.0)
    return (t * t * (3.0 - 2.0 * t)).astype(np.float32, copy=False)


@register_adjustment
@dataclass(frozen=True)
class BlackAndWhiteMixAdjustment(Adjustment):
    """黑白通道混合器：按 6 色相通道权重与光学滤镜预设将图像转为黑白。

    计算原理：

    1. 基础灰阶亮度采用 Rec.709 亮度 ``Y = 0.2126 R + 0.7152 G + 0.0722 B``；
       因此当输入本身为中性灰（R=G=B）时，无论通道权重如何设置，输出亮度保持恒等；
    2. 对有色像素，根据色相在红 (0°)、黄 (60°)、绿 (120°)、青 (180°)、蓝 (240°)、
       洋红 (300°) 六个扇区上的平滑余弦权重与像素彩度，叠加 ``preset`` 预设权重与
       各通道显式微调量，对灰阶亮度做平滑增益调制；
    3. ``tint_warmth`` 默认为 0.0（输出 R=G=B 的纯正中性黑白，OKLab 彩度为 0）；
       非零时在中段灰阶注入极克制的银盐暖调（>0）或冷调（<0），同时保护纯黑与纯白。

    Attributes:
        preset: 光学滤镜预设：``"neutral"``（默认）、``"red_filter"``、
            ``"orange_filter"``、``"yellow_filter"`` 或 ``"green_filter"``。
        red: 红色通道明度权重增量，范围 ``[-1, 1]``，默认 0。
        yellow: 黄色通道明度权重增量，范围 ``[-1, 1]``，默认 0。
        green: 绿色通道明度权重增量，范围 ``[-1, 1]``，默认 0。
        cyan: 青色通道明度权重增量，范围 ``[-1, 1]``，默认 0。
        blue: 蓝色通道明度权重增量，范围 ``[-1, 1]``，默认 0。
        magenta: 洋红通道明度权重增量，范围 ``[-1, 1]``，默认 0。
        tint_warmth: 银盐色调冷暖微偏，范围 ``[-0.3, 0.3]``，默认 0.0（纯中性灰）。
    """

    preset: str = "neutral"
    red: float = 0.0
    yellow: float = 0.0
    green: float = 0.0
    cyan: float = 0.0
    blue: float = 0.0
    magenta: float = 0.0
    tint_warmth: float = 0.0

    type_name = "bw_mix"
    display_name = "黑白通道混合"
    effect_family = "color"
    ALLOWED_PRESETS = ALLOWED_BW_PRESETS

    def __post_init__(self) -> None:
        if not isinstance(self.preset, str):
            raise AdjustmentError("preset 必须是字符串。")
        normalized_preset = self.preset.strip().lower()
        if normalized_preset not in BW_FILTER_PRESETS:
            raise AdjustmentError(
                f"不支持的黑白滤镜 preset {self.preset!r}；"
                f"可用预设：{', '.join(ALLOWED_BW_PRESETS)}。"
            )
        object.__setattr__(self, "preset", normalized_preset)

        for channel_name in ("red", "yellow", "green", "cyan", "blue", "magenta"):
            object.__setattr__(
                self,
                channel_name,
                validate_parameter(
                    channel_name, getattr(self, channel_name), minimum=-1.0, maximum=1.0
                ),
            )
        object.__setattr__(
            self,
            "tint_warmth",
            validate_parameter("tint_warmth", self.tint_warmth, minimum=-0.3, maximum=0.3),
        )

    def effective_weights(self) -> dict[str, float]:
        """返回叠加滤镜预设与手动微调并裁剪到 [-1, 1] 后的 6 通道有效权重。"""
        base = BW_FILTER_PRESETS[self.preset]
        result: dict[str, float] = {}
        for channel_name, _ in _CHANNEL_CENTERS:
            combined = base[channel_name] + float(getattr(self, channel_name))
            result[channel_name] = max(-1.0, min(1.0, combined))
        return result

    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """将输入图像按 6 色相通道权重转换为黑白（并保留 >1.0 的高光余量）。"""
        array = prepare_pixels(pixels)
        base_luma = array @ _LUMA_WEIGHTS
        weights = self.effective_weights()

        if any(abs(val) > 1e-6 for val in weights.values()):
            base_rgb = np.minimum(array, np.float32(1.0))
            hls = cv2.cvtColor(np.ascontiguousarray(base_rgb), cv2.COLOR_RGB2HLS)
            hue = hls[:, :, 0]
            saturation = hls[:, :, 2]
            # 彩度门限：中性灰像素不触发色相通道偏移，保证 R=G=B 像素亮度恒等
            chroma_span = np.max(base_rgb, axis=-1) - np.min(base_rgb, axis=-1)
            chroma_gate = _smoothstep01(chroma_span / np.float32(0.18)) * (
                np.float32(0.35) + np.float32(0.65) * saturation
            )

            channel_response = np.zeros_like(base_luma, dtype=np.float32)
            for channel_name, center_deg in _CHANNEL_CENTERS:
                weight_value = weights[channel_name]
                if abs(weight_value) <= 1e-6:
                    continue
                dist = np.abs(hue - np.float32(center_deg))
                dist = np.minimum(dist, np.float32(360.0) - dist)
                # 60° 扇区内的升余弦分片基函数，相邻两通道权重之和恒为 1
                basis = np.where(
                    dist < np.float32(60.0),
                    np.float32(0.5)
                    * (np.float32(1.0) + np.cos(np.radians(dist * np.float32(3.0)))),
                    np.float32(0.0),
                ).astype(np.float32, copy=False)
                channel_response = channel_response + np.float32(weight_value) * basis

            delta = np.clip(
                channel_response * chroma_gate * np.float32(_CHANNEL_MODULATION_GAIN),
                np.float32(-0.75),
                np.float32(0.85),
            )
            positive = np.maximum(delta, np.float32(0.0))
            negative = np.minimum(delta, np.float32(0.0))
            # 正向权重平滑向亮部拉升（保留 >1.0 高光余量），负向权重按比例压暗（如红滤镜压蓝天）
            headroom = np.maximum(base_luma - np.float32(1.0), np.float32(0.0))
            clamped_luma = np.minimum(base_luma, np.float32(1.0))
            lifted = clamped_luma + (np.float32(1.0) - clamped_luma * np.float32(0.65)) * positive
            darkened = lifted * (np.float32(1.0) + negative)
            mono_luma = np.maximum(darkened + headroom, np.float32(0.0))
        else:
            mono_luma = np.maximum(base_luma, np.float32(0.0))

        if abs(self.tint_warmth) <= 1e-7:
            return np.repeat(mono_luma[:, :, np.newaxis], 3, axis=-1).astype(
                np.float32, copy=False
            )

        # 可选银盐微暖 / 微冷色调：在 OKLab 中仅对中间调注入极低彩度，纯黑与纯白保持中性
        shape = array.shape
        headroom_rgb = np.maximum(mono_luma - np.float32(1.0), np.float32(0.0))
        clamped_mono = np.clip(mono_luma, np.float32(0.0), np.float32(1.0))
        neutral_rgb = np.repeat(clamped_mono[:, :, np.newaxis], 3, axis=-1)
        lab = rgb_to_oklab(neutral_rgb.reshape(-1, 3))
        l_chan = lab[:, 0]
        # 4 * L * (1 - L) 在中灰处为 1，纯黑 / 纯白处为 0
        midtone_envelope = np.clip(
            np.float32(4.0) * l_chan * (np.float32(1.0) - l_chan),
            np.float32(0.0),
            np.float32(1.0),
        )
        hue_rad = _WARM_TINT_HUE_RAD if self.tint_warmth > 0.0 else _COOL_TINT_HUE_RAD
        chroma_amount = (
            np.float32(abs(self.tint_warmth) / 0.3 * _TINT_MAX_CHROMA) * midtone_envelope
        )
        lab[:, 1] = chroma_amount * np.float32(np.cos(hue_rad))
        lab[:, 2] = chroma_amount * np.float32(np.sin(hue_rad))
        tinted = oklab_to_rgb(lab).reshape(shape)
        return np.maximum(
            tinted + headroom_rgb[:, :, np.newaxis], np.float32(0.0)
        ).astype(np.float32, copy=False)


__all__ = [
    "ALLOWED_BW_PRESETS",
    "BW_FILTER_PRESETS",
    "BlackAndWhiteMixAdjustment",
]
