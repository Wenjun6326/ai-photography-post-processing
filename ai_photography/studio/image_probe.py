"""上传图片文件头尺寸探测（解码前）。

调色台只接受 JPG / JPEG / PNG / WebP / BMP / TIFF。为避免“解压炸弹”（很小的
文件声明巨大宽高，OpenCV 解码时耗尽内存 / CPU），必须在完整解码前从文件头读取
宽高并检查像素数与边长上限。本模块只做只读字节解析，不调用 OpenCV、不分配
图像缓冲区、不写文件。

支持的容器 / 编码：

* **PNG**：``IHDR`` 块前 8 字节到宽高；
* **JPEG**：扫描段标记，读取第一个 SOF（``SOF0``–``SOF15``，排除 DHT / JPG /
  DAC）里的宽高；
* **WebP**：``RIFF`` + ``WEBP``；支持 ``VP8X``（扩展画布宽高）、``VP8 ``（有损
  关键帧）、``VP8L``（无损）；
* **BMP**：``BM``，支持 ``BITMAPCOREHEADER``（12 字节）与 ``BITMAPINFOHEADER``
  及更新的 40+ 字节 DIB 头；
* **TIFF**：经典 ``II`` / ``MM`` 字节序、magic 42，读取第一张 IFD 的
  ``ImageWidth`` / ``ImageLength``（SHORT / LONG）。

无法识别或头部损坏时抛 :class:`ImageProbeError`；调用方应返回 400，而不是继续
把未知内容交给解码器。
"""

from __future__ import annotations

import struct


class ImageProbeError(ValueError):
    """无法从文件头解析出受支持格式的图片尺寸。"""


#: JPEG SOF 标记集合（排除 DHT=0xC4 / JPG=0xC8 / DAC=0xCC）。
_JPEG_SOF_MARKERS = frozenset(
    {0xC0, 0xC1, 0xC2, 0xC3, 0xC5, 0xC6, 0xC7, 0xC9, 0xCA, 0xCB, 0xCD, 0xCE, 0xCF}
)


def _positive_size(width: int, height: int) -> tuple[int, int]:
    """校验宽高为正整数并返回 ``(width, height)``。"""
    if width <= 0 or height <= 0:
        raise ImageProbeError("图片文件头声明的宽高无效。")
    return int(width), int(height)


def _png_size(data: bytes) -> tuple[int, int]:
    """从 PNG 签名与首个 IHDR 块读取宽高。"""
    if len(data) < 24 or data[:8] != b"\x89PNG\r\n\x1a\n":
        raise ImageProbeError("PNG 签名无效。")
    if data[8:16] != b"\x00\x00\x00\rIHDR":
        raise ImageProbeError("PNG 缺少有效 IHDR 块。")
    width, height = struct.unpack(">II", data[16:24])
    return _positive_size(width, height)


def _jpeg_size(data: bytes) -> tuple[int, int]:
    """扫描 JPEG 段标记，从第一个 SOF 段读取宽高。"""
    length_total = len(data)
    if length_total < 4 or data[:2] != b"\xff\xd8":
        raise ImageProbeError("JPEG 签名无效。")
    index = 2
    while index + 1 < length_total:
        if data[index] != 0xFF:
            index += 1
            continue
        while index < length_total and data[index] == 0xFF:
            index += 1
        if index >= length_total:
            break
        marker = data[index]
        index += 1
        if marker == 0x01 or 0xD0 <= marker <= 0xD8:
            continue
        if marker in (0xD9, 0xDA):
            break
        if index + 2 > length_total:
            break
        segment_length = int.from_bytes(data[index : index + 2], "big")
        if segment_length < 2:
            raise ImageProbeError("JPEG 段长度无效。")
        if marker in _JPEG_SOF_MARKERS:
            payload = index + 2
            if segment_length < 7 or payload + 5 > length_total:
                raise ImageProbeError("JPEG SOF 段不完整。")
            height = int.from_bytes(data[payload + 1 : payload + 3], "big")
            width = int.from_bytes(data[payload + 3 : payload + 5], "big")
            return _positive_size(width, height)
        next_index = index + segment_length
        if next_index <= index:
            raise ImageProbeError("JPEG 段长度异常。")
        index = next_index
    raise ImageProbeError("JPEG 文件头中未找到 SOF 尺寸信息。")


def _webp_size(data: bytes) -> tuple[int, int]:
    """从 WebP 的 VP8X / VP8 / VP8L 块读取宽高。"""
    if len(data) < 30 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ImageProbeError("WebP 文件头无效。")
    chunk = data[12:16]
    if chunk == b"VP8X":
        width = 1 + int.from_bytes(data[24:27], "little")
        height = 1 + int.from_bytes(data[27:30], "little")
        return _positive_size(width, height)
    if chunk == b"VP8 ":
        if data[23:26] != b"\x9d\x01\x2a":
            raise ImageProbeError("WebP VP8 帧头无效。")
        width = int.from_bytes(data[26:28], "little") & 0x3FFF
        height = int.from_bytes(data[28:30], "little") & 0x3FFF
        return _positive_size(width, height)
    if chunk == b"VP8L":
        if len(data) < 25 or data[20] != 0x2F:
            raise ImageProbeError("WebP VP8L 签名无效。")
        bits = int.from_bytes(data[21:25], "little")
        width = (bits & 0x3FFF) + 1
        height = ((bits >> 14) & 0x3FFF) + 1
        return _positive_size(width, height)
    raise ImageProbeError("未知的 WebP 编码块。")


def _bmp_size(data: bytes) -> tuple[int, int]:
    """从 BMP DIB 头读取宽高（支持 12 字节与 40+ 字节头）。"""
    if len(data) < 26 or data[:2] != b"BM":
        raise ImageProbeError("BMP 签名无效。")
    dib_size = int.from_bytes(data[14:18], "little")
    if dib_size == 12:
        width, height = struct.unpack("<hh", data[18:22])
    elif dib_size >= 40:
        width, height = struct.unpack("<ii", data[18:26])
    else:
        raise ImageProbeError("不支持的 BMP DIB 头。")
    return _positive_size(abs(int(width)), abs(int(height)))


def _tiff_size(data: bytes) -> tuple[int, int]:
    """从经典 TIFF 第一张 IFD 读取 ImageWidth / ImageLength。"""
    if len(data) < 8:
        raise ImageProbeError("TIFF 文件头过短。")
    order = data[:2]
    if order == b"II":
        endian = "<"
    elif order == b"MM":
        endian = ">"
    else:
        raise ImageProbeError("TIFF 字节序标记无效。")
    magic = struct.unpack(endian + "H", data[2:4])[0]
    if magic != 42:
        raise ImageProbeError("TIFF magic 无效或不是经典 TIFF。")
    ifd_offset = struct.unpack(endian + "I", data[4:8])[0]
    if ifd_offset + 2 > len(data):
        raise ImageProbeError("TIFF IFD 偏移超出文件范围。")
    entry_count = struct.unpack(endian + "H", data[ifd_offset : ifd_offset + 2])[0]
    position = ifd_offset + 2
    tags: dict[int, int] = {}
    for _ in range(entry_count):
        if position + 12 > len(data):
            break
        tag, value_type, count = struct.unpack(
            endian + "HHI", data[position : position + 8]
        )
        if tag in (256, 257) and count >= 1:
            raw = data[position + 8 : position + 12]
            if value_type == 3:  # SHORT（内联在前 2 字节）
                tags[tag] = struct.unpack(endian + "H", raw[:2])[0]
            elif value_type == 4:  # LONG（内联 4 字节）
                tags[tag] = struct.unpack(endian + "I", raw)[0]
        position += 12
    if 256 not in tags or 257 not in tags:
        raise ImageProbeError("TIFF 缺少 ImageWidth / ImageLength。")
    return _positive_size(tags[256], tags[257])


def probe_image_dimensions(data: bytes) -> tuple[int, int]:
    """从图片文件头探测 ``(width, height)``，不解码像素。

    Args:
        data: 上传的原始图片字节（可被截断到只含文件头，但至少覆盖格式头）。

    Returns:
        ``(width, height)`` 正整数元组。

    Raises:
        TypeError: ``data`` 不是 bytes / bytearray / memoryview。
        ImageProbeError: 不是受支持格式、文件头损坏或无法确定尺寸。
    """
    if not isinstance(data, (bytes, bytearray, memoryview)):
        raise TypeError("data 必须是字节串。")
    raw = bytes(data)
    if not raw:
        raise ImageProbeError("图片内容为空。")

    if raw.startswith(b"\x89PNG\r\n\x1a\n"):
        return _png_size(raw)
    if raw.startswith(b"\xff\xd8"):
        return _jpeg_size(raw)
    if raw[:4] == b"RIFF" and len(raw) >= 12 and raw[8:12] == b"WEBP":
        return _webp_size(raw)
    if raw.startswith(b"BM"):
        return _bmp_size(raw)
    if raw[:2] in (b"II", b"MM"):
        return _tiff_size(raw)
    raise ImageProbeError("无法识别的图片文件头。")


__all__ = ["ImageProbeError", "probe_image_dimensions"]
