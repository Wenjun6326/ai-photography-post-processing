"""测试用的小型确定性图像与文件辅助函数。"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from ai_photography import ImageData


def gradient_pixels(height: int = 12, width: int = 16) -> np.ndarray:
    """生成带明暗和色彩变化的确定性 RGB float32 图像（[0, 1]）。"""
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]
    red = 0.10 + 0.75 * x + 0.10 * y
    green = 0.08 + 0.70 * y + 0.15 * (1.0 - x)
    blue = 0.12 + 0.75 * (1.0 - y) + 0.10 * x
    pixels = np.stack([red, green, blue], axis=-1).astype(np.float32)
    pixels = np.clip(pixels, 0.0, 1.0)
    # 固定几个边界像素，覆盖黑、白、纯色等情形
    pixels[0, 0] = (0.0, 0.0, 0.0)
    pixels[0, -1] = (1.0, 1.0, 1.0)
    pixels[-1, 0] = (0.9, 0.1, 0.1)
    pixels[-1, -1] = (0.1, 0.8, 0.95)
    return pixels


def rgb_to_bgr_uint8(pixels: np.ndarray) -> np.ndarray:
    """把 RGB float32 [0,1] 图像量化并转为 OpenCV BGR uint8。"""
    rgb8 = np.rint(np.clip(pixels, 0.0, 1.0) * 255.0).astype(np.uint8)
    return np.ascontiguousarray(rgb8[:, :, ::-1])


def write_image(path: Path, bgr_encoded: np.ndarray, *, extension: str | None = None) -> None:
    """把 OpenCV BGR/灰度数组编码写入指定路径（支持非 ASCII 路径）。"""
    suffix = (extension or path.suffix).lower()
    if suffix == ".jpeg":
        suffix = ".jpg"
    success, buffer = cv2.imencode(suffix, bgr_encoded)
    if not success:
        raise RuntimeError(f"测试辅助函数无法编码 {suffix}")
    path.parent.mkdir(parents=True, exist_ok=True)
    buffer.tofile(path)


def make_image(
    pixels: np.ndarray | None = None,
    *,
    alpha: np.ndarray | None = None,
) -> ImageData:
    """创建测试用 ImageData。"""
    if pixels is None:
        pixels = gradient_pixels()
    return ImageData(pixels=pixels, alpha=alpha)
