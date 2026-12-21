"""浏览器选图：先限制文件和图像尺寸，再交给现有解码器；不落盘。"""

import struct

import cv2
import numpy as np

from ..core.image import ImageData, decode_image
from .errors import StudioError


MAX_UPLOAD = 32 * 1024 * 1024


def _header(data: bytes) -> tuple[str, int, int]:
    if data.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR") and len(data) >= 24:
        width, height = struct.unpack_from(">II", data, 16)
        return ".png", width, height
    if data.startswith(b"\xff\xd8"):
        pos = 2
        while pos + 4 <= len(data) and data[pos] == 0xFF:
            marker = data[pos + 1]
            if marker == 0xFF:
                pos += 1
                continue
            length = struct.unpack_from(">H", data, pos + 2)[0]
            if length < 2 or pos + 2 + length > len(data) or marker in (0xDA, 0xD9):
                break
            if marker in (0xC0, 0xC1, 0xC2) and length >= 8:
                height, width = struct.unpack_from(">HH", data, pos + 5)
                return ".jpg", width, height
            pos += 2 + length
    raise StudioError("请选一张完整的 JPG 或 PNG 照片。", status=400)


def read_upload(data: bytes) -> ImageData:
    """只接收单张常规 JPEG / PNG；拒绝过大、损坏或头部与解码尺寸不符的图片。"""
    if len(data) > MAX_UPLOAD:
        raise StudioError("照片不能超过 32 MiB。", status=413)
    suffix, width, height = _header(data)
    if min(width, height) < 1 or max(width, height) > 16384 or width * height > 26_000_000:
        raise StudioError("请选择 2600 万像素内、长边不超过 16384 像素的照片。", status=413)
    try:
        image = decode_image(np.frombuffer(data, dtype=np.uint8), suffix)
    except cv2.error as exc:
        raise StudioError("无法解码这张照片。", status=400) from exc
    if (image.width, image.height) != (width, height):
        raise StudioError("无法确认照片尺寸。", status=400)
    return image
