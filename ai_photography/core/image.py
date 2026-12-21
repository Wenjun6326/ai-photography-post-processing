"""图像数据容器与图像读写。

对外暴露的 :class:`ImageData` 始终是只读的浮点 sRGB 图像：

* ``pixels``：形状为 ``(H, W, 3)`` 的 float32 RGB 数组，数值范围 ``[0, 1]``；
* ``alpha``：可选，形状为 ``(H, W)`` 的 float32 数组，范围 ``[0, 1]``。

内部调整流水线可以暂时使用超出 ``[0, 1]`` 的工作缓冲区（保留高光余量），
但 :class:`ImageData` 只保存最终可显示的结果，避免把未裁剪的中间值泄漏给调用方。

第十阶段增强：

* ``load_image`` 支持内嵌 ICC Profile（Display P3 / Adobe RGB → sRGB）自动转换，
  避免广色域照片直接当作 sRGB 数值处理时偏色；
* ``load_image`` 支持通过 ``rawpy`` 读取常见相机 RAW 格式（``.dng``、``.arw``、
  ``.cr2``、``.cr3``、``.nef``、``.raf``、``.orf``、``.rw2``），以 16 位 sRGB 精度
  解码为 float32 ``ImageData``；
* ``save_image`` 支持 ``bit_depth=8``（默认）或 ``bit_depth=16``（仅限 PNG / TIFF
  无损导出，消除深暗部渐变 8 位色带）。
"""

from __future__ import annotations

import io
import os
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

import cv2
import numpy as np

from .colorspace import linear_to_srgb, srgb_to_linear

# 标准光栅图像后缀（小写，含点）
_RASTER_READ_SUFFIXES = frozenset(
    {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"}
)

# 相机 RAW 格式后缀（小写，含点）
RAW_READ_SUFFIXES = frozenset(
    {".dng", ".arw", ".cr2", ".cr3", ".nef", ".raf", ".orf", ".rw2"}
)

# 读取支持的全部后缀
_READ_SUFFIXES = _RASTER_READ_SUFFIXES | RAW_READ_SUFFIXES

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

# 支持 16 位无损导出的输出格式
_SIXTEEN_BIT_ENCODE_SUFFIXES = frozenset({".png", ".tif", ".tiff"})

_BIT_DEPTH_SCALE: dict[type[np.generic], tuple[str, float]] = {
    np.dtype(np.uint8).type: ("uint8", 255.0),
    np.dtype(np.uint16).type: ("uint16", 65535.0),
}

# Display P3 (D65) 线性 RGB -> sRGB (D65) 线性 RGB 转换矩阵
_DISPLAY_P3_LINEAR_TO_SRGB_LINEAR = np.array(
    [
        [1.22494018, -0.22494018, 0.0],
        [-0.04205695, 1.04205695, 0.0],
        [-0.01963755, -0.07863605, 1.09827360],
    ],
    dtype=np.float32,
)

# Adobe RGB (1998, D65) 线性 RGB -> sRGB (D65) 线性 RGB 转换矩阵
_ADOBE_RGB_LINEAR_TO_SRGB_LINEAR = np.array(
    [
        [1.39828324, -0.39828324, 0.0],
        [0.0, 1.0, 0.0],
        [0.0, -0.04292885, 1.04292885],
    ],
    dtype=np.float32,
)
_ADOBE_RGB_GAMMA = np.float32(563.0 / 256.0)  # 2.19921875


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
        source_format: 原始文件格式（例如 ``"jpg"``、``"png"``、``"dng"``）。
        source_dtype: 原始文件的通道位深描述（``"uint8"`` 或 ``"uint16"``）。
        color_space: 原始色彩空间标识（默认 ``"srgb"``；若从广色域转换则为
            ``"display_p3->srgb"``、``"adobe_rgb->srgb"`` 或 ``"icc->srgb"``）。

    构造时会复制传入数组并设置只读标志，因此调用方之后修改自己的数组不会
    影响图像对象，也无法通过公开属性改写图像内容。
    """

    pixels: np.ndarray
    alpha: np.ndarray | None = None
    source_path: str | None = None
    source_format: str | None = None
    source_dtype: str | None = None
    color_space: str = "srgb"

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
        if not isinstance(self.color_space, str) or not self.color_space.strip():
            raise TypeError("color_space 必须是非空字符串。")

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


def _detect_icc_profile_kind(icc_bytes: bytes) -> str:
    """从 ICC Profile 原始字节识别常见色彩空间类型。"""
    if not icc_bytes:
        return "srgb"
    lowered = icc_bytes.lower()
    # ASCII 与 UTF-16BE 形式的常见描述名匹配
    for token in (b"display p3", b"dci-p3", b"p3 d65", b"apple wide color"):
        if token in lowered or token.decode("ascii").encode("utf-16-be").lower() in lowered:
            return "display_p3"
    for token in (b"adobe rgb", b"adobergb"):
        if token in lowered or token.decode("ascii").encode("utf-16-be").lower() in lowered:
            return "adobe_rgb"
    for token in (b"srgb", b"iec61966-2.1", b"iec 61966-2-1"):
        if token in lowered or token.decode("ascii").encode("utf-16-be").lower() in lowered:
            return "srgb"
    return "custom_icc"


def _extract_icc_profile_bytes(encoded: np.ndarray) -> bytes | None:
    """尝试从编码图像字节流提取内嵌 ICC Profile（优先使用 Pillow，无 Pillow 时解析常见标记）。"""
    raw_bytes = encoded.tobytes()
    try:
        from PIL import Image

        with Image.open(io.BytesIO(raw_bytes)) as pil_img:
            icc = pil_img.info.get("icc_profile")
            if isinstance(icc, (bytes, bytearray)) and len(icc) > 0:
                return bytes(icc)
    except Exception:
        pass

    # 轻量后备：在文件字节中扫描 ICC_PROFILE 签名（acsp）
    acsp_index = raw_bytes.find(b"acsp")
    if acsp_index >= 36:
        profile_start = acsp_index - 36
        if profile_start + 128 <= len(raw_bytes):
            size = int.from_bytes(raw_bytes[profile_start : profile_start + 4], "big")
            if 128 <= size <= len(raw_bytes) - profile_start:
                return raw_bytes[profile_start : profile_start + size]
    return None


def _convert_embedded_icc_to_srgb(
    rgb: np.ndarray,
    icc_bytes: bytes | None,
) -> tuple[np.ndarray, str]:
    """将带有内嵌 ICC Profile（Display P3 / Adobe RGB / 通用 ICC）的浮点 RGB 转换到 sRGB。"""
    if not icc_bytes:
        return rgb, "srgb"

    kind = _detect_icc_profile_kind(icc_bytes)
    if kind == "srgb":
        return rgb, "srgb"

    shape = rgb.shape
    flat = np.clip(rgb, 0.0, 1.0).reshape(-1, 3).astype(np.float32, copy=False)

    if kind == "display_p3":
        # Display P3 采用与 sRGB 相同的传递函数，仅原色矩阵不同
        linear_p3 = srgb_to_linear(flat)
        linear_srgb = np.clip(linear_p3 @ _DISPLAY_P3_LINEAR_TO_SRGB_LINEAR.T, 0.0, 1.0)
        converted = np.clip(linear_to_srgb(linear_srgb), 0.0, 1.0).reshape(shape)
        return converted.astype(np.float32, copy=False), "display_p3->srgb"

    if kind == "adobe_rgb":
        # Adobe RGB (1998) 采用 gamma 2.19921875 传递函数
        linear_adobe = np.power(np.maximum(flat, 0.0), _ADOBE_RGB_GAMMA)
        linear_srgb = np.clip(linear_adobe @ _ADOBE_RGB_LINEAR_TO_SRGB_LINEAR.T, 0.0, 1.0)
        converted = np.clip(linear_to_srgb(linear_srgb), 0.0, 1.0).reshape(shape)
        return converted.astype(np.float32, copy=False), "adobe_rgb->srgb"

    # 其他自定义 ICC Profile：若 Pillow ImageCms 可用则精确转换至 sRGB
    try:
        from PIL import Image, ImageCms

        src_profile = ImageCms.ImageCmsProfile(io.BytesIO(icc_bytes))
        dst_profile = ImageCms.createProfile("sRGB")
        uint8_rgb = np.rint(np.clip(rgb, 0.0, 1.0) * 255.0).astype(np.uint8)
        pil_image = Image.fromarray(uint8_rgb, mode="RGB")
        converted_pil = ImageCms.profileToProfile(
            pil_image, src_profile, dst_profile, outputMode="RGB"
        )
        converted_arr = np.asarray(converted_pil, dtype=np.float32) / 255.0
        return np.clip(converted_arr, 0.0, 1.0), "icc->srgb"
    except Exception:
        return rgb, "srgb"


def _load_raw_image(source: Path, suffix: str) -> ImageData:
    """使用 rawpy 读取相机 RAW 文件并输出 16 位精度转化的 sRGB ImageData。"""
    try:
        import rawpy
    except ImportError as exc:
        raise ImageLoadError(
            f"读取相机 RAW 文件 {source} 需要安装 rawpy（pip install rawpy）。"
        ) from exc

    try:
        raw_bytes = source.read_bytes()
    except OSError as exc:
        raise ImageLoadError(f"无法读取 RAW 图片文件：{source}（{exc}）") from exc
    if not raw_bytes:
        raise ImageLoadError(f"RAW 图片文件为空：{source}")

    try:
        with rawpy.imread(io.BytesIO(raw_bytes)) as raw:
            rgb16 = raw.postprocess(
                use_camera_wb=True,
                no_auto_bright=True,
                output_bps=16,
                output_color=rawpy.ColorSpace.sRGB,
            )
    except Exception as exc:
        raise ImageLoadError(
            f"rawpy 无法解码相机 RAW 文件，文件可能已损坏或不受支持：{source}（{exc}）"
        ) from exc

    if rgb16 is None or rgb16.ndim != 3 or rgb16.shape[2] < 3:
        raise ImageLoadError(f"RAW 解码输出通道布局无效：{ getattr(rgb16, 'shape', None)!r}")

    pixels = np.clip(rgb16[:, :, :3].astype(np.float32) / 65535.0, 0.0, 1.0)
    return ImageData(
        pixels=pixels,
        alpha=None,
        source_path=str(source.resolve()),
        source_format=suffix.lstrip("."),
        source_dtype="uint16",
        color_space="srgb",
    )


def load_image(path: str | os.PathLike[str]) -> ImageData:
    """读取本地图片并转换为只读的浮点 sRGB 图像。

    支持：
    * 8 位 / 16 位的 JPG、PNG、TIFF、BMP、WebP；
    * 常见相机 RAW 格式（``.dng``、``.arw``、``.cr2``、``.cr3``、``.nef``、
      ``.raf``、``.orf``、``.rw2``，通过 ``rawpy`` 以 16 位 sRGB 解码）；
    * 自动检测内嵌 ICC Profile（Display P3 / Adobe RGB → sRGB）并转换到 sRGB。

    灰度图会扩展为三通道 RGB；BGRA 等带透明通道的图片会分离 alpha 并随图像
    一起保存。透明通道不参与颜色调整，导出时原样写回（仅限支持透明通道的格式）。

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

    if suffix in RAW_READ_SUFFIXES:
        return _load_raw_image(source, suffix)

    try:
        encoded = np.fromfile(source, dtype=np.uint8)
    except OSError as exc:
        raise ImageLoadError(f"无法读取图片文件：{source}（{exc}）") from exc
    if encoded.size == 0:
        raise ImageLoadError(f"图片文件为空：{source}")

    return decode_image(encoded, suffix, source=source)


def decode_image(encoded: np.ndarray, suffix: str, *, source: Path | None = None) -> ImageData:
    """复用文件解码、ICC 转换及透明通道处理；浏览器传入的字节没有本地路径。"""
    decoded = cv2.imdecode(encoded, cv2.IMREAD_UNCHANGED)
    if decoded is None:
        raise ImageLoadError(f"OpenCV 无法解码图片，文件可能已损坏：{source or '所选照片'}")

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
    icc_bytes = _extract_icc_profile_bytes(encoded)
    rgb, color_space = _convert_embedded_icc_to_srgb(rgb, icc_bytes)
    return ImageData(
        pixels=rgb,
        alpha=alpha,
        source_path=str(source.resolve()) if source is not None else None,
        source_format=suffix.lstrip("."),
        source_dtype=dtype_name,
        color_space=color_space,
    )


def save_image(
    image: ImageData,
    path: str | os.PathLike[str],
    *,
    quality: int = 95,
    bit_depth: int = 8,
) -> Path:
    """把图像导出为新的文件（支持 8 位或 16 位无损导出）。

    输出格式由目标路径的后缀决定，因此修改后缀即可实现格式转换。写入采用
    "临时文件 + 原子替换" 的方式，尽量避免中断时留下半个文件。

    Args:
        image: 要导出的图像。
        path: 目标文件路径；父目录不存在时会自动创建。
        quality: JPEG / WebP 质量，范围 1-100，默认 95。PNG 等无损格式忽略该参数。
        bit_depth: 导出位深，支持 ``8``（默认）或 ``16``（仅限 ``.png``、``.tif``、
            ``.tiff`` 无损格式，用于消除深暗部渐变的 8 位色带）。

    Returns:
        实际写入的目标路径。

    Raises:
        TypeError: ``image`` 不是 :class:`ImageData`。
        ValueError: ``quality`` 或 ``bit_depth`` 非法。
        UnsupportedImageFormatError: 目标后缀不受支持。
        SourceOverwriteError: 目标路径与图像的原始文件相同。
        ImageSaveError: 透明通道或 16 位位深无法写入目标格式，或编码、写入失败。
    """
    if not isinstance(image, ImageData):
        raise TypeError("image 必须是 ImageData。")
    if isinstance(quality, bool) or not isinstance(quality, int):
        raise ValueError("quality 必须是 1-100 之间的整数。")
    if not 1 <= quality <= 100:
        raise ValueError("quality 必须在 1-100 之间。")
    if isinstance(bit_depth, bool) or not isinstance(bit_depth, int) or bit_depth not in (8, 16):
        raise ValueError("bit_depth 必须是 8 或 16。")

    target = Path(path)
    suffix = target.suffix.lower()
    encode_extension = _ENCODE_SUFFIXES.get(suffix)
    if encode_extension is None:
        raise UnsupportedImageFormatError(
            f"不支持的导出格式 {suffix or '<无后缀>'}。"
            f"当前支持：{', '.join(sorted(_ENCODE_SUFFIXES))}。"
        )
    if bit_depth == 16 and suffix not in _SIXTEEN_BIT_ENCODE_SUFFIXES:
        raise ImageSaveError(
            f"目标格式 {suffix} 不支持 16 位导出；16 位无损导出仅支持 PNG、TIF、TIFF。"
        )
    if target.exists() and target.is_dir():
        raise ImageSaveError(f"导出路径是一个目录，无法写入：{target}")
    if image.alpha is not None and suffix not in _ALPHA_ENCODE_SUFFIXES:
        raise ImageSaveError(
            f"目标格式 {suffix} 不支持透明通道；请改用 PNG、TIFF 或 WebP，"
            "或先在后续版本中使用背景合成功能。"
        )
    _ensure_not_overwriting_source(image, target)

    if bit_depth == 16:
        rgb16 = np.rint(np.clip(image.pixels, 0.0, 1.0) * 65535.0).astype(np.uint16)
        encoded_channels: np.ndarray = rgb16[:, :, ::-1]  # RGB -> BGR
        if image.alpha is not None:
            alpha16 = np.rint(np.clip(image.alpha, 0.0, 1.0) * 65535.0).astype(np.uint16)
            encoded_channels = np.dstack((encoded_channels, alpha16))
    else:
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
