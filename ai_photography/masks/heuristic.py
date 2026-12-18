"""无模型的启发式蒙版（经典 CV，不依赖训练权重）。

这些蒙版用于"根据照片自主使用蒙版"的第一条路径：在没有分割模型时，用颜色、
亮度、纵向位置与连通域等可解释规则估计几个区域，供自动局部规划使用：

* ``SKY``：上层蓝 / 青 / 明亮低饱和天空候选（从画面顶部连通的区域 + 纵向渐隐）；
* ``PLANT``：黄绿 / 绿色 + 饱和度 / 亮度门限的植被候选（与 FoliageEffect 同色相带）；
* ``FOREGROUND``：**亮度暗部 / 前景候选**（自适应阈值 + 柔和权重），用于局部托举
  前景暗部；这不是语义分割，黑白照片也能用；
* ``BUILDING`` / ``PERSON`` / ``BACKGROUND`` / ``SUBJECT``：启发式不支持，抛出
  :class:`MaskError`；语义建筑 / 人物请通过 ``MaskProvider``（训练模型或外部蒙版）
  或 ``DirectoryMaskProvider`` 提供。

重要边界：

* 启发式只生成**蒙版权重**，不修改原图，不生成 / 替换内容；
* 黑白图像不做颜色启发式（天空 / 植被返回全零蒙版），此时自动规划改用亮度前景；
* 结果不保证语义正确：亮色建筑可能被当作天空、绿色墙面可能被当作植被；自动规划
  会用覆盖率阈值过滤过小 / 过大的区域，并支持人工关闭 / 替换为模型蒙版；
* 不用任何模型权重、不联网、不安装额外依赖（仅 NumPy + OpenCV）。

想接入训练好的分割模型时，实现 :class:`~ai_photography.masks.providers.MaskProvider`
并交给 ``AutoMaskPlanner(provider=...)`` 即可；返回值只作为蒙版权重进入 Editor，
不会改写原图。
"""

from __future__ import annotations

import cv2
import numpy as np

from ..core.image import ImageData
from ..core.oklab import rgb_to_oklab
from .base import Mask, MaskError
from .providers import MaskSubject

_LUMA_WEIGHTS = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)

# 单色判定：OKLab 平均彩度低于该值视为黑白 / 近黑白
_MONOCHROME_CHROMA = 0.022

# 天空启发式：蓝 / 青 / 明亮低饱和的顶部连通区域
_SKY_BLUE_HUE_LOW = 195.0
_SKY_BLUE_HUE_HIGH = 325.0
_SKY_BLUE_MIN_SAT = 0.28
_SKY_BLUE_MIN_LIGHT = 0.18
_SKY_BRIGHT_MIN_LIGHT = 0.38
_SKY_BRIGHT_MAX_SAT = 0.38
_SKY_TOP_HARD_LIMIT = 0.50
# 保守的纵向渐隐：只把画面上部的天空当作可靠区域，避免把远处的亮山脊 / 亮建筑
# 误当天空。它是启发式的局限，语义模型可通过 MaskProvider 提供更准确的天空蒙版。
_SKY_HORIZON_START = 0.28
_SKY_HORIZON_SPAN = 0.12
_SKY_MIN_TOP_AREA_FRACTION = 0.01

# 植被启发式：与 FoliageEffect 相同的黄绿 / 绿色带
_PLANT_HUE_CENTER = 100.0
_PLANT_HUE_INNER = 35.0
_PLANT_HUE_OUTER = 70.0
_PLANT_MIN_SAT = 0.06
_PLANT_SAT_SPAN = 0.12
_PLANT_MIN_LIGHT = 0.03
_PLANT_LIGHT_SPAN = 0.10
_PLANT_CORE_THRESHOLD = 0.25
_PLANT_MIN_COMPONENT_FRACTION = 0.002

# 前景 / 暗部启发式
_FOREGROUND_PERCENTILE = 35.0
_FOREGROUND_MIN_THRESHOLD = 0.05
_FOREGROUND_MAX_THRESHOLD = 0.28
_FOREGROUND_THRESHOLD_GAIN = 1.22
_FOREGROUND_FEATHER = 0.85


def _smoothstep01(values: np.ndarray) -> np.ndarray:
    clipped = np.clip(values, 0.0, 1.0)
    return (clipped * clipped * (3.0 - 2.0 * clipped)).astype(np.float32, copy=False)


def _prepare_mask_scale(
    pixels: np.ndarray, max_side: int
) -> tuple[np.ndarray, int, int]:
    """把图像缩小到长边不超过 ``max_side``，用于快速生成蒙版。"""
    height, width = pixels.shape[:2]
    scale = min(1.0, float(max_side) / float(max(height, width)))
    new_width = max(1, int(round(width * scale)))
    new_height = max(1, int(round(height * scale)))
    if (new_width, new_height) == (width, height):
        return pixels, width, height
    resized = cv2.resize(
        pixels, (new_width, new_height), interpolation=cv2.INTER_AREA
    ).astype(np.float32, copy=False)
    return resized, width, height


def _upsample_weights(weights: np.ndarray, width: int, height: int) -> np.ndarray:
    """把低分辨率权重放大回原图尺寸并裁剪到 [0, 1]。"""
    if weights.shape[1] == width and weights.shape[0] == height:
        result = weights
    else:
        result = cv2.resize(
            weights.astype(np.float32, copy=False),
            (width, height),
            interpolation=cv2.INTER_LINEAR,
        )
    return np.ascontiguousarray(np.clip(result, 0.0, 1.0), dtype=np.float32)


def _even_kernel(value: float, *, minimum: int = 3) -> int:
    size = max(minimum, int(round(value)))
    return size if size % 2 == 1 else size + 1


def is_monochrome_pixels(pixels: np.ndarray) -> bool:
    """判断像素是否为黑白 / 近黑白（按 OKLab 平均彩度，抽样计算）。"""
    array = np.asarray(pixels, dtype=np.float32)
    if array.ndim != 3 or array.shape[2] != 3:
        raise ValueError("pixels 必须是 (H, W, 3) 的 sRGB 数组。")
    height, width = array.shape[:2]
    stride = max(1, int(round(max(height, width) / 256.0)))
    sample = np.ascontiguousarray(array[::stride, ::stride])
    if sample.size == 0:
        return True
    lab = rgb_to_oklab(np.minimum(sample, np.float32(1.0)))
    chroma = np.hypot(lab[:, :, 1], lab[:, :, 2])
    return bool(float(chroma.mean()) < _MONOCHROME_CHROMA)


def is_monochrome_image(image: ImageData) -> bool:
    """判断 :class:`ImageData` 是否为黑白 / 近黑白。"""
    if not isinstance(image, ImageData):
        raise TypeError("image 必须是 ImageData。")
    return is_monochrome_pixels(image.pixels)


def _sky_weights(pixels: np.ndarray, max_side: int) -> np.ndarray:
    """顶部连通的蓝 / 青 / 明亮低饱和天空候选（返回原图尺寸权重）。"""
    small, width, height = _prepare_mask_scale(pixels, max_side)
    small_height, small_width = small.shape[:2]
    hls = cv2.cvtColor(
        np.ascontiguousarray(small, dtype=np.float32), cv2.COLOR_RGB2HLS
    )
    hue = hls[:, :, 0]
    lightness = hls[:, :, 1]
    saturation = hls[:, :, 2]
    vertical = np.linspace(0.0, 1.0, small_height, dtype=np.float32)[:, np.newaxis]

    blue = (
        (hue >= _SKY_BLUE_HUE_LOW)
        & (hue <= _SKY_BLUE_HUE_HIGH)
        & (saturation >= _SKY_BLUE_MIN_SAT)
        & (lightness >= _SKY_BLUE_MIN_LIGHT)
        & (vertical < _SKY_TOP_HARD_LIMIT)
    )
    bright = (
        (lightness >= _SKY_BRIGHT_MIN_LIGHT)
        & (saturation <= _SKY_BRIGHT_MAX_SAT)
        & (vertical < 0.52)
    )
    clue = blue | bright
    vertical_fade = np.float32(1.0) - _smoothstep01(
        (vertical - _SKY_HORIZON_START) / _SKY_HORIZON_SPAN
    )
    clue = clue & (vertical_fade > 0.05)

    min_dim = min(small_height, small_width)
    close_kernel = _even_kernel(min_dim * 0.018, minimum=3)
    open_kernel = _even_kernel(min_dim * 0.010, minimum=3)
    dilate_kernel = _even_kernel(min_dim * 0.030, minimum=3)
    blur_sigma = max(1.0, min_dim * 0.012)

    mask = (clue.astype(np.uint8)) * 255
    mask = cv2.morphologyEx(
        mask, cv2.MORPH_CLOSE, np.ones((close_kernel, close_kernel), np.uint8)
    )
    mask = cv2.morphologyEx(
        mask, cv2.MORPH_OPEN, np.ones((open_kernel, open_kernel), np.uint8)
    )
    components, labels, stats, _ = cv2.connectedComponentsWithStats(
        (mask > 0).astype(np.uint8), connectivity=8
    )
    keep = np.zeros((small_height, small_width), dtype=np.uint8)
    for index in range(1, components):
        area = int(stats[index, cv2.CC_STAT_AREA])
        top = int(stats[index, cv2.CC_STAT_TOP])
        if top <= 2 and area >= _SKY_MIN_TOP_AREA_FRACTION * small_height * small_width:
            keep[labels == index] = 255

    seed = keep > 0
    dilated = (
        cv2.dilate(keep, np.ones((dilate_kernel, dilate_kernel), np.uint8)) > 0
    )
    soft = (seed | (dilated & clue)).astype(np.float32)
    soft = cv2.GaussianBlur(soft, (0, 0), blur_sigma) * vertical_fade
    return _upsample_weights(soft, width, height)


def _plant_weights(pixels: np.ndarray, max_side: int) -> np.ndarray:
    """黄绿 / 绿色植被候选（色相带 + 饱和度 / 亮度门限 + 连通域清理）。"""
    small, width, height = _prepare_mask_scale(pixels, max_side)
    small_height, small_width = small.shape[:2]
    hls = cv2.cvtColor(
        np.ascontiguousarray(small, dtype=np.float32), cv2.COLOR_RGB2HLS
    )
    hue = hls[:, :, 0]
    lightness = hls[:, :, 1]
    saturation = hls[:, :, 2]

    distance = np.abs(hue - np.float32(_PLANT_HUE_CENTER))
    distance = np.minimum(distance, np.float32(360.0) - distance)
    band = np.float32(1.0) - _smoothstep01(
        (distance - np.float32(_PLANT_HUE_INNER))
        / np.float32(_PLANT_HUE_OUTER - _PLANT_HUE_INNER)
    )
    chroma_gate = _smoothstep01(
        (saturation - np.float32(_PLANT_MIN_SAT)) / np.float32(_PLANT_SAT_SPAN)
    )
    light_gate = _smoothstep01(
        (lightness - np.float32(_PLANT_MIN_LIGHT)) / np.float32(_PLANT_LIGHT_SPAN)
    )
    weight = (band * chroma_gate * light_gate).astype(np.float32, copy=False)

    min_dim = min(small_height, small_width)
    close_kernel = _even_kernel(min_dim * 0.018, minimum=3)
    open_kernel = _even_kernel(min_dim * 0.010, minimum=3)
    blur_sigma = max(1.0, min_dim * 0.012)

    core = ((weight > _PLANT_CORE_THRESHOLD).astype(np.uint8)) * 255
    core = cv2.morphologyEx(
        core, cv2.MORPH_OPEN, np.ones((open_kernel, open_kernel), np.uint8)
    )
    core = cv2.morphologyEx(
        core, cv2.MORPH_CLOSE, np.ones((close_kernel, close_kernel), np.uint8)
    )
    components, labels, stats, _ = cv2.connectedComponentsWithStats(
        (core > 0).astype(np.uint8), connectivity=8
    )
    keep = np.zeros((small_height, small_width), dtype=np.float32)
    min_area = max(
        4.0, _PLANT_MIN_COMPONENT_FRACTION * small_height * small_width
    )
    for index in range(1, components):
        if float(stats[index, cv2.CC_STAT_AREA]) >= min_area:
            keep[labels == index] = 1.0
    soft = cv2.GaussianBlur(keep * weight, (0, 0), blur_sigma)
    return _upsample_weights(soft, width, height)


def _foreground_weights(pixels: np.ndarray, max_side: int) -> np.ndarray:
    """暗部 / 前景候选：按亮度低分位自适应阈值生成柔和权重（不依赖颜色）。"""
    small, width, height = _prepare_mask_scale(pixels, max_side)
    small_height, small_width = small.shape[:2]
    luminance = small @ _LUMA_WEIGHTS
    threshold = float(
        np.clip(
            np.percentile(luminance, _FOREGROUND_PERCENTILE),
            _FOREGROUND_MIN_THRESHOLD,
            _FOREGROUND_MAX_THRESHOLD,
        )
    )
    weight = _smoothstep01(
        (np.float32(threshold * _FOREGROUND_THRESHOLD_GAIN) - luminance)
        / np.float32(threshold * _FOREGROUND_FEATHER)
    )
    blur_sigma = max(1.0, min(small_height, small_width) * 0.012)
    soft = cv2.GaussianBlur(weight.astype(np.float32, copy=False), (0, 0), blur_sigma)
    return _upsample_weights(soft, width, height)


class HeuristicMaskProvider:
    """经典 CV 启发式蒙版提供器（无模型，支持 SKY / PLANT / FOREGROUND）。

    它实现 :class:`~ai_photography.masks.providers.MaskProvider` 协议，可直接通过
    ``MaskManager.from_provider(image, HeuristicMaskProvider(), MaskSubject.SKY)`` 使用；
    ``AutoMaskPlanner`` 在未提供模型时默认使用它。

    Attributes:
        max_side: 生成蒙版时使用的图像长边上限；越大越精细、越慢，默认 720。
        name: 提供器名称（用于自动规划记录来源），固定为 ``"heuristic"``。

    Raises:
        ValueError: ``max_side`` 不是 64–2048 的整数。
    """

    name = "heuristic"

    def __init__(self, *, max_side: int = 720) -> None:
        if not isinstance(max_side, int) or isinstance(max_side, bool):
            raise ValueError("max_side 必须是整数。")
        if max_side < 64 or max_side > 2048:
            raise ValueError("max_side 必须在 64–2048 之间。")
        self.max_side = max_side

    def predict(self, image: ImageData, subject: MaskSubject) -> Mask:
        """按主体类别生成启发式蒙版；不修改图像，不生成内容。

        Args:
            image: 只读输入图像。
            subject: 请求的主体类别；支持 ``SKY``、``PLANT``、``FOREGROUND``。

        Returns:
            与图像等宽高的 :class:`Mask`。天空 / 植被在黑白图像上返回全零蒙版，
            由调用方按覆盖率跳过。

        Raises:
            TypeError: 输入类型错误。
            MaskError: 主体类别不受启发式支持（如 BUILDING / PERSON）。
        """
        if not isinstance(image, ImageData):
            raise TypeError("image 必须是 ImageData。")
        if not isinstance(subject, MaskSubject):
            raise TypeError("subject 必须是 MaskSubject。")

        pixels = image.pixels
        height, width = pixels.shape[:2]
        if subject is MaskSubject.SKY:
            if is_monochrome_pixels(pixels):
                weights = np.zeros((height, width), dtype=np.float32)
            else:
                weights = _sky_weights(pixels, self.max_side)
            return Mask(weights, name="heuristic_sky")
        if subject is MaskSubject.PLANT:
            if is_monochrome_pixels(pixels):
                weights = np.zeros((height, width), dtype=np.float32)
            else:
                weights = _plant_weights(pixels, self.max_side)
            return Mask(weights, name="heuristic_plant")
        if subject is MaskSubject.FOREGROUND:
            weights = _foreground_weights(pixels, self.max_side)
            return Mask(weights, name="heuristic_foreground")
        raise MaskError(
            f"启发式蒙版不支持主体 {subject.name}；建筑 / 人物 / 背景等语义蒙版请接入"
            " MaskProvider（本地训练模型或 DirectoryMaskProvider 外部蒙版）。"
        )


__all__ = [
    "HeuristicMaskProvider",
    "is_monochrome_image",
    "is_monochrome_pixels",
]
