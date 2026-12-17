"""图像数据容器与图像读写。

对外暴露的 :class:`ImageData` 始终是只读的浮点 sRGB 图像：

* ``pixels``：形状为 ``(H, W, 3)`` 的 float32 RGB 数组，数值范围 ``[0, 1]``；
* ``alpha``：可选，形状为 ``(H, W)`` 的 float32 数组，范围 ``[0, 1]``。

内部调整流水线可以暂时使用超出 ``[0, 1]`` 的工作缓冲区（保留高光余量），
但 :class:`ImageData` 只保存最终可显示的结果，避免把未裁剪的中间值泄漏给调用方。
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

import cv2
import numpy as np

# 读取支持的后缀（小写，含点）
_READ_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"})

# 输出格式：后缀 -> OpenCV 编码扩展名
_ENCODE_SUFFIXES: dict[str, str] = {
    ".jpg": ".jpg",
    ".jpeg": ".jpg",
    ".png": ".png",
    ".tif": ".tif",
    ".tiff": ".tiff",
    ".bmp": ".bmp",
    ".webp": ".webp",
}

# 支持透明通道的输出格式
_ALPHA_ENCODE_SUFFIXES = frozenset({".png", ".tif", ".tiff", ".webp"})

_BIT_DEPTH_SCALE: dict[type[np.generic], tuple[str, float]] = {
    np.dtype(np.uint8).type: ("uint8", 255.0),
    np.dtype(np.uint16).type: ("uint16", 65535.0),
}


class ImageIOError(Exception):
    """图像读写相关错误的基类。"""


class ImageLoadError(ImageIOError):
    """图像读取或解码失败。"""


class ImageSaveError(ImageIOError):
    """图像编码或写入失败。"""


class UnsupportedImageFormatError(ImageIOError):
    """图像格式不在当前支持范围内。"""


class SourceOverwriteError(ImageSaveError):
    """试图把结果写回原始图片路径，违反非破坏性原则。"""


@dataclass(frozen=True, eq=False)
class ImageData:
    """不可变的浮点 sRGB 图像。

    Attributes:
        pixels: ``(H, W, 3)`` 的 float32 RGB 数组，范围 ``[0, 1]``，只读。
        alpha: 可选的 ``(H, W)`` float32 透明通道，范围 ``[0, 1]``，只读。
        source_path: 原始图片的绝对路径（如果该图像来自文件）；用于阻止覆盖原图。
        source_format: 原始文件格式（例如 ``"jpg"``、``"png"``）。
        source_dtype: 原始文件的通道位深描述（``"uint8"`` 或 ``"uint16"``）。

    构造时会复制传入数组并设置只读标志，因此调用方之后修改自己的数组不会
    影响图像对象，也无法通过公开属性改写图像内容。
    """

    pixels: np.ndarray
    alpha: np.ndarray | None = None
    source_path: str | None = None
    source_format: str | None = None
    source_dtype: str | None = None

    def __post_init__(self) -> None:
        pixels = np.array(self.pixels, dtype=np.float32, copy=True, order="C")
        if pixels.ndim != 3 or pixels.shape[2] != 3:
            raise ValueError(
                "pixels 必须是形状为 (H, W, 3) 的 RGB 数组，"
                f"当前形状为 {pixels.shape!r}。"
            )
        if pixels.shape[0] == 0 or pixels.shape[1] == 0:
            raise ValueError("图像宽高必须大于 0。")
        if not np.isfinite(pixels).all():
            raise ValueError("pixels 包含 NaN 或无穷大值。")
        if float(pixels.min()) < -1e-6 or float(pixels.max()) > 1.0 + 1e-6:
            raise ValueError(
                "pixels 的数值必须在 [0, 1] 范围内；"
                "内部高光余量只能存在于流水线工作缓冲区，最终结果须先裁剪。"
            )
        pixels = np.clip(pixels, 0.0, 1.0)
        pixels.setflags(write=False)
        object.__setattr__(self, "pixels", pixels)

        if self.alpha is not None:
            alpha = np.array(self.alpha, dtype=np.float32, copy=True, order="C")
            if alpha.shape != pixels.shape[:2]:
                raise ValueError(
                    "alpha 的形状必须与图像宽高一致："
                    f"期望 {(pixels.shape[0], pixels.shape[1])!r}，实际 {alpha.shape!r}。"
                )
            if not np.isfinite(alpha).all():
                raise ValueError("alpha 包含 NaN 或无穷大值。")
            if float(alpha.min()) < -1e-6 or float(alpha.max()) > 1.0 + 1e-6:
                raise ValueError("alpha 的数值必须在 [0, 1] 范围内。")
            alpha = np.clip(alpha, 0.0, 1.0)
            alpha.setflags(write=False)
            object.__setattr__(self, "alpha", alpha)

        for field_name in ("source_path", "source_format", "source_dtype"):
            value = getattr(self, field_name)
            if value is not None and not isinstance(value, str):
                raise TypeError(f"{field_name} 必须是 str 或 None。")

    @property
    def width(self) -> int:
        """图像宽度（像素）。"""
        return int(self.pixels.shape[1])

    @property
    def height(self) -> int:
        """图像高度（像素）。"""
        return int(self.pixels.shape[0])

    @property
    def has_alpha(self) -> bool:
        """是否包含透明通道。"""
        return self.alpha is not None

    def summary(self) -> dict[str, Any]:
        """返回用于日志和 CLI 展示的图像摘要（不含像素数据）。"""
        return {
            "width": self.width,
            "height": self.height,
            "channels": 3,
            "has_alpha": self.has_alpha,
            "source_path": self.source_path,
            "source_format": self.source_format,
            "source_dtype": self.source_dtype,
        }


def _paths_refer_to_same_file(first: Path, second: Path) -> bool:
    """判断两个路径是否指向同一文件（兼容 Windows 大小写与硬链接）。"""
    try:
        if first.exists() and second.exists():
            return os.path.samefile(first, second)
    except OSError:
        pass
    try:
        left = os.path.normcase(str(first.resolve(strict=False)))
        right = os.path.normcase(str(second.resolve(strict=False)))
    except OSError:
        return False
    return left == right


def _ensure_not_overwriting_source(image: ImageData, target: Path) -> None:
    """阻止将图像写回其原始文件。"""
    if image.source_path is None:
        return
    source = Path(image.source_path)
    if _paths_refer_to_same_file(source, target):
        raise SourceOverwriteError(
            "非破坏性保护：导出路径不能与原始图片相同。"
            f"原图：{source}；目标：{target}。请选择新的输出文件名。"
        )


def load_image(path: str | os.PathLike[str]) -> ImageData:
    """读取本地图片并转换为只读的浮点 sRGB 图像。

    支持 8 位 / 16 位的 JPG、PNG、TIFF、BMP、WebP。灰度图会扩展为三通道 RGB；
    BGRA 等带透明通道的图片会分离 alpha 并随图像一起保存。透明通道不参与
    颜色调整，导出时原样写回（仅限支持透明通道的格式）。

    Args:
        path: 输入图片路径，支持非 ASCII 路径。

    Returns:
        只读的 :class:`ImageData`。

    Raises:
        ImageLoadError: 文件不存在、为空、无法解码或数据类型不受支持。
        UnsupportedImageFormatError: 后缀不在支持范围内。
    """
    source = Path(path)
    suffix = source.suffix.lower()
    if suffix not in _READ_SUFFIXES:
        raise UnsupportedImageFormatError(
            f"不支持的图片格式 {suffix or '<无后缀>'}。"
            f"当前支持：{', '.join(sorted(_READ_SUFFIXES))}。"
        )
    if not source.exists():
        raise ImageLoadError(f"图片文件不存在：{source}")
    if not source.is_file():
        raise ImageLoadError(f"路径不是普通文件：{source}")

    try:
        encoded = np.fromfile(source, dtype=np.uint8)
    except OSError as exc:
        raise ImageLoadError(f"无法读取图片文件：{source}（{exc}）") from exc
    if encoded.size == 0:
        raise ImageLoadError(f"图片文件为空：{source}")

    decoded = cv2.imdecode(encoded, cv2.IMREAD_UNCHANGED)
    if decoded is None:
        raise ImageLoadError(f"OpenCV 无法解码图片，文件可能已损坏：{source}")

    if decoded.dtype.type not in _BIT_DEPTH_SCALE:
        raise ImageLoadError(
            f"暂不支持 {decoded.dtype} 位深的图片；当前仅支持 uint8 与 uint16。"
        )
    dtype_name, scale = _BIT_DEPTH_SCALE[decoded.dtype.type]

    if decoded.ndim == 2:
        decoded = decoded[:, :, np.newaxis]
    if decoded.ndim != 3 or decoded.shape[2] not in (1, 2, 3, 4):
        raise ImageLoadError(f"不支持的图像通道布局：{decoded.shape!r}")

    normalized = decoded.astype(np.float32) / scale
    channel_count = normalized.shape[2]
    alpha: np.ndarray | None = None

    if channel_count == 1:
        bgr = np.repeat(normalized, 3, axis=2)
    elif channel_count == 2:
        # 灰度 + alpha
        bgr = np.repeat(normalized[:, :, :1], 3, axis=2)
        alpha = normalized[:, :, 1]
    elif channel_count == 3:
        bgr = normalized
    else:
        bgr = normalized[:, :, :3]
        alpha = normalized[:, :, 3]

    rgb = cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)
    return ImageData(
        pixels=rgb,
        alpha=alpha,
        source_path=str(source.resolve()),
        source_format=suffix.lstrip("."),
        source_dtype=dtype_name,
    )


def save_image(
    image: ImageData,
    path: str | os.PathLike[str],
    *,
    quality: int = 95,
) -> Path:
    """把图像导出为新的文件（8 位输出）。

    输出格式由目标路径的后缀决定，因此修改后缀即可实现格式转换。写入采用
    "临时文件 + 原子替换" 的方式，尽量避免中断时留下半个文件。

    Args:
        image: 要导出的图像。
        path: 目标文件路径；父目录不存在时会自动创建。
        quality: JPEG / WebP 质量，范围 1-100，默认 95。PNG 等无损格式忽略该参数。

    Returns:
        实际写入的目标路径。

    Raises:
        TypeError: ``image`` 不是 :class:`ImageData`。
        ValueError: ``quality`` 超出范围或不是整数。
        UnsupportedImageFormatError: 目标后缀不受支持。
        SourceOverwriteError: 目标路径与图像的原始文件相同。
        ImageSaveError: 透明通道无法写入目标格式，或编码、写入失败。
    """
    if not isinstance(image, ImageData):
        raise TypeError("image 必须是 ImageData。")
    if isinstance(quality, bool) or not isinstance(quality, int):
        raise ValueError("quality 必须是 1-100 之间的整数。")
    if not 1 <= quality <= 100:
        raise ValueError("quality 必须在 1-100 之间。")

    target = Path(path)
    suffix = target.suffix.lower()
    encode_extension = _ENCODE_SUFFIXES.get(suffix)
    if encode_extension is None:
        raise UnsupportedImageFormatError(
            f"不支持的导出格式 {suffix or '<无后缀>'}。"
            f"当前支持：{', '.join(sorted(_ENCODE_SUFFIXES))}。"
        )
    if target.exists() and target.is_dir():
        raise ImageSaveError(f"导出路径是一个目录，无法写入：{target}")
    if image.alpha is not None and suffix not in _ALPHA_ENCODE_SUFFIXES:
        raise ImageSaveError(
            f"目标格式 {suffix} 不支持透明通道；请改用 PNG、TIFF 或 WebP，"
            "或先在后续版本中使用背景合成功能。"
        )
    _ensure_not_overwriting_source(image, target)

    rgb8 = np.rint(np.clip(image.pixels, 0.0, 1.0) * 255.0).astype(np.uint8)
    encoded_channels = rgb8[:, :, ::-1]  # RGB -> BGR
    if image.alpha is not None:
        alpha8 = np.rint(np.clip(image.alpha, 0.0, 1.0) * 255.0).astype(np.uint8)
        encoded_channels = np.dstack((encoded_channels, alpha8))
    encoded_channels = np.ascontiguousarray(encoded_channels)

    params: list[int] = []
    if encode_extension == ".jpg":
        params = [cv2.IMWRITE_JPEG_QUALITY, quality]
    elif encode_extension == ".webp":
        params = [cv2.IMWRITE_WEBP_QUALITY, quality]

    try:
        success, buffer = cv2.imencode(encode_extension, encoded_channels, params)
    except cv2.error as exc:
        raise ImageSaveError(f"OpenCV 编码失败：{exc}") from exc
    if not success:
        raise ImageSaveError(f"无法把图像编码为 {suffix} 格式。")

    payload = buffer.tobytes()
    temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
    try:
        target.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_bytes(payload)
        os.replace(temporary, target)
    except OSError as exc:
        raise ImageSaveError(f"写入图片失败：{target}（{exc}）") from exc
    finally:
        if temporary.exists():
            try:
                temporary.unlink()
            except OSError:
                pass

    return target
