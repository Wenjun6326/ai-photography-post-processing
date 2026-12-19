"""调色台渲染引擎：请求参数校验、Editor 构建、预览 / 导出编码与风格度量。

本模块只做纯计算与参数校验，不处理 HTTP / 会话 / 临时文件（由 ``server.py`` 负责）。
所有像素修改都通过公开的 :class:`~ai_photography.core.editor.Editor` 完成：

* 自动蒙版方案：``AutoMaskPlanner().plan(image)`` + ``apply_auto_plan(editor, plan)``；
* 预设方案：``apply_look(editor, look, strength=..., preference=...)``；
* 全局清晰度：``Editor.add_adjustment(ClarityEffect(...))``；
* 全局冷暖分离：``Editor.add_adjustment(SplitToneEffect(...))``。

因此内容守卫、审计、历史与导出保护照常生效；用户原图只读，渲染始终从
``ImageData`` 重新开始。这里不训练、不生成内容、不联网、不写原图。

节点顺序固定为：base（自动方案 **或** 预设）→ 清晰度（若启用）→ 冷暖分离
（若启用）。``/api/render`` 从原图缩到预览尺寸（长边 ≤ ``preview_max_side``，
默认 1200，不放大）后渲染，``result_profile`` 基于该预览结果计算；``/api/export``
才按完整分辨率渲染并通过 ``Editor.export`` 输出，再由 ``server.py`` 返回二进制
并删除临时文件。自动蒙版计划在完整原图上规划一次（由 server 缓存于会话），
预览使用同一计划的缩小蒙版、导出使用完整蒙版，因此节点顺序 / 数量 / 自动方案
摘要保持一致。
"""

from __future__ import annotations

import base64
import dataclasses
import json
import math
import numbers
import posixpath
import re
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from uuid import uuid4

import cv2
import numpy as np

from ..adjustments.base import Adjustment, AdjustmentError
from ..auto import (
    AutoEditPlan,
    AutoMaskPlanner,
    AutoMaskRegion,
    AutoPlanStep,
    apply_auto_plan,
)
from ..core.editor import Editor
from ..core.image import ImageData, ImageSaveError, SourceOverwriteError
from ..looks import (
    PREFERENCE_FIELDS,
    PREFERENCE_LIMIT,
    STRENGTH_MAX,
    STRENGTH_MIN,
    StylePreference,
    apply_look,
    get_look,
    list_looks,
)
from ..masks import Mask
from ..protection.content_guard import ContentPolicyError
from ..substyles import (
    ACCOUNT_TYPE_LABELS,
    StyleProfileAnalyzer,
    list_references,
    list_substyles,
)
from .image_probe import ImageProbeError, probe_image_dimensions

# ---------------------------------------------------------------------------
# 公开策略常量（server.py 与 /api/meta 共用，保持一处定义）
# ---------------------------------------------------------------------------

#: 上传图片上限（64 MiB）。
MAX_UPLOAD_BYTES = 64 * 1024 * 1024
#: JSON 请求体上限（1 MiB）。
MAX_JSON_BYTES = 1024 * 1024
#: 解码前 / 解码后允许的图片像素数与单边上限（防止解压炸弹拖垮普通 CPU）。
MAX_IMAGE_PIXELS = 64_000_000
MAX_IMAGE_SIDE = 16_384
#: 预览长边上限与 JPEG 质量。
PREVIEW_MAX_SIDE = 1200
PREVIEW_QUALITY = 86
#: 导出 JPEG 的默认 / 允许质量范围。
EXPORT_JPEG_QUALITY = 95
EXPORT_JPEG_QUALITY_MIN = 80
EXPORT_JPEG_QUALITY_MAX = 100
#: 同时保留的会话数量上限；超出时自动清理最旧会话。
MAX_SESSIONS = 32
#: 会话临时目录中上传原图的总字节预算（超出时从最旧会话开始清理）。
MAX_TEMP_BYTES = 256 * 1024 * 1024
#: 全局同时进行中的重渲染 / 导出请求上限（超出返回 429 busy，不排队）。
MAX_CONCURRENT_RENDERS = 2
#: 预览长边可配置范围（通过 ``create_studio_server(preview_max_side=...)``）。
PREVIEW_MAX_SIDE_MIN = 64
PREVIEW_MAX_SIDE_MAX = 8192

#: /api/render 允许的顶层字段（未知字段 → 400）。
RENDER_FIELD_NAMES: frozenset[str] = frozenset(
    {
        "session_id",
        "look",
        "strength",
        "preference",
        "auto_mask",
        "clarity",
        "split_tone",
        "include_profile",
    }
)
#: /api/export 在渲染字段外额外允许的顶层字段。
EXPORT_FIELD_NAMES: frozenset[str] = frozenset({"format", "quality"})

#: 上传支持的后缀（小写，含点）。
ALLOWED_UPLOAD_SUFFIXES: tuple[str, ...] = (
    ".jpg",
    ".jpeg",
    ".png",
    ".webp",
    ".bmp",
    ".tif",
    ".tiff",
)
#: 省略 ``X-Filename`` 时使用的默认文件名（默认按 JPG 处理）。
DEFAULT_UPLOAD_NAME = "photo.jpg"

#: 清晰度原语允许的请求参数范围（与 ``ClarityEffect`` 字段一致）。
CLARITY_RANGES: dict[str, tuple[float, float]] = {
    "strength": (0.0, 1.0),
    "radius": (0.003, 0.08),
}
#: 冷暖分离原语允许的请求参数范围（与 ``SplitToneEffect`` 字段一致）。
SPLIT_TONE_RANGES: dict[str, tuple[float, float]] = {
    "strength": (0.0, 1.0),
    "shadow_hue": (0.0, 360.0),
    "shadow_tint": (0.0, 1.0),
    "highlight_hue": (0.0, 360.0),
    "highlight_tint": (0.0, 1.0),
    "balance": (-1.0, 1.0),
}

#: 导出支持的格式（小写）。
EXPORT_FORMATS: tuple[str, ...] = ("jpeg", "png")

#: 会话 ID 形如 ``uuid4().hex``（32 位小写十六进制）。
_SESSION_ID_PATTERN = re.compile(r"^[0-9a-f]{32}$")
#: 导出文件名允许的 ASCII 安全字符。
_SAFE_STEM_CHARS = re.compile(r"[^A-Za-z0-9._-]")
#: 导出主名长度上限。
_MAX_STEM_LENGTH = 64
#: 上传显示文件名长度上限。
_MAX_DISPLAY_NAME_LENGTH = 160


class ApiError(Exception):
    """可安全映射为 HTTP JSON 错误响应的请求 / 业务错误。

    Attributes:
        status: HTTP 状态码（4xx / 5xx）。
        code: 稳定的机器可读错误码（例如 ``invalid_parameters``）。
        message: 面向用户的可读中文说明；不得包含服务器路径或 traceback。
        headers: 可选附加响应头（例如 405 的 ``Allow``）。
    """

    def __init__(
        self,
        status: int,
        code: str,
        message: str,
        *,
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status = int(status)
        self.code = str(code)
        self.message = str(message)
        self.headers = dict(headers or {})


@dataclass(frozen=True)
class RenderConfig:
    """校验后的渲染 / 导出配置（由 ``parse_render_config`` 构造）。

    Attributes:
        session_id: 会话 ID。
        look: 生效的预设名（省略 / ``null`` 时为 ``natural``；自动蒙版模式下仅用于
            判断是否提示“预设被忽略”，不会应用）。
        look_supplied: 请求是否显式提供了非 ``null`` 的 ``look``。
        strength: 预设力度 [0, 1.5]。
        preference: 6 维用户偏好。
        auto_mask: 是否使用自动蒙版方案（忽略 look / strength / preference）。
        clarity_effect: 已构造的 ``ClarityEffect`` 或 None（全局节点）。
        split_tone_effect: 已构造的 ``SplitToneEffect`` 或 None（全局节点）。
        include_profile: 是否在渲染响应中返回 ``result_profile``。
    """

    session_id: str
    look: str
    look_supplied: bool
    strength: float
    preference: StylePreference
    auto_mask: bool
    clarity_effect: Adjustment | None
    split_tone_effect: Adjustment | None
    include_profile: bool


@dataclass(frozen=True)
class ExportConfig:
    """校验后的导出配置：渲染配置 + 输出格式与 JPEG 质量。"""

    render: RenderConfig
    format: str
    quality: int


@dataclass(frozen=True)
class ExportResult:
    """编码完成的成片二进制与下载元数据。"""

    data: bytes
    content_type: str
    filename: str


# ---------------------------------------------------------------------------
# 原语可用性（ClarityEffect / SplitToneEffect 由 Stage 10 其他模块提供）
# ---------------------------------------------------------------------------


def _validated_effect_class(candidate: Any) -> type[Adjustment] | None:
    """确认候选类是已登记的 ``Adjustment`` 子类，否则返回 None。"""
    if isinstance(candidate, type) and issubclass(candidate, Adjustment):
        return candidate
    return None


def _import_effect(module_name: str, class_name: str) -> type[Adjustment] | None:
    """从根包导出或效果子模块导入原语类；暂不存在时返回 None（不缓存）。"""
    import ai_photography

    root_candidate = getattr(ai_photography, class_name, None)
    cls = _validated_effect_class(root_candidate)
    if cls is not None:
        return cls
    try:
        module = __import__(f"ai_photography.effects.{module_name}", fromlist=[class_name])
    except ImportError:
        return None
    return _validated_effect_class(getattr(module, class_name, None))


def load_clarity_effect() -> type[Adjustment] | None:
    """返回 ``ClarityEffect`` 类；模块 / 根导出尚未就绪时返回 None。"""
    return _import_effect("clarity", "ClarityEffect")


def load_split_tone_effect() -> type[Adjustment] | None:
    """返回 ``SplitToneEffect`` 类；模块 / 根导出尚未就绪时返回 None。"""
    return _import_effect("split_tone", "SplitToneEffect")


def clarity_available() -> bool:
    """清晰度原语是否可用（用于 ``/api/meta`` 的 ``features``）。"""
    return load_clarity_effect() is not None


def split_tone_available() -> bool:
    """冷暖分离原语是否可用（用于 ``/api/meta`` 的 ``features``）。"""
    return load_split_tone_effect() is not None


# ---------------------------------------------------------------------------
# 通用辅助
# ---------------------------------------------------------------------------


def _short(value: Any, limit: int = 160) -> str:
    """把任意文本压成单行短串，避免把超长 / 控制字符带进错误信息。"""
    text = " ".join(str(value).split())
    if len(text) > limit:
        text = text[: limit - 1] + "…"
    return text


def _json_safe(value: Any) -> Any:
    """递归转换为严格 JSON 安全值：非有限浮点 → None，ndarray → None。

    蒙版数组等 numpy 数组永远不进入 JSON（返回 None），保证节点参数摘要不会
    意外携带大数组或原始蒙版。
    """
    if value is None or isinstance(value, (bool, str)):
        return value
    if isinstance(value, np.bool_):
        return bool(value)
    if isinstance(value, (int, np.integer)):
        return int(value)
    if isinstance(value, (float, np.floating)):
        number = float(value)
        return number if math.isfinite(number) else None
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    # numpy 数组（例如蒙版）、字节、对象一律不序列化。
    return None


def _number(value: Any, name: str, minimum: float, maximum: float) -> float:
    """校验有限数值参数并限制在 [minimum, maximum]。"""
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise ApiError(
            400,
            "invalid_parameters",
            f"参数 {name} 必须是 {minimum}–{maximum} 之间的数值。",
        )
    number = float(value)
    if not math.isfinite(number):
        raise ApiError(
            400,
            "invalid_parameters",
            f"参数 {name} 必须是有限数值。",
        )
    if number < minimum or number > maximum:
        raise ApiError(
            400,
            "invalid_parameters",
            f"参数 {name} 必须在 {minimum} 到 {maximum} 之间。",
        )
    return number


# ---------------------------------------------------------------------------
# 上传文件名 / 会话 ID / 导出文件名
# ---------------------------------------------------------------------------


def resolve_upload_filename(header: str | None) -> tuple[str, str]:
    """解析 ``X-Filename``：只取 basename，校验扩展名；不用于服务器路径。

    Args:
        header: 请求头 ``X-Filename`` 的原始值（URL 编码）；可为 None / 空。

    Returns:
        ``(display_name, suffix)``：用于展示 / JSON 的安全文件名，以及小写扩展名
        （含点，例如 ``".jpg"``）。显示名不含路径与控制字符。

    Raises:
        ApiError: 文件名无效（400 ``invalid_filename``）或扩展名不支持
            （400 ``unsupported_format``）。
    """
    if header is None or not str(header).strip():
        return DEFAULT_UPLOAD_NAME, ".jpg"
    try:
        decoded = urllib.parse.unquote(str(header), encoding="utf-8", errors="replace")
    except Exception as exc:  # pragma: no cover - unquote 对 str 基本不抛错
        raise ApiError(400, "invalid_filename", "X-Filename 无法解码。") from exc

    # 只取 basename：同时处理 / 与 \，绝不把用户文件名当作服务器路径。
    basename = decoded.replace("\\", "/").split("/")[-1]
    # 去掉控制字符并裁剪首尾空白；保留其它 Unicode 字符用于展示。
    cleaned = "".join(ch for ch in basename if ch >= " " and ch != "\x7f").strip()
    if not cleaned:
        raise ApiError(400, "invalid_filename", "X-Filename 为空或无效。")
    _stem, suffix = posixpath.splitext(cleaned)
    suffix_lower = suffix.lower()
    if suffix_lower not in ALLOWED_UPLOAD_SUFFIXES:
        raise ApiError(
            400,
            "unsupported_format",
            "仅支持 JPG / JPEG / PNG / WebP / BMP / TIFF 图片，且文件名需带扩展名。",
        )
    display_name = cleaned[:_MAX_DISPLAY_NAME_LENGTH]
    return display_name, suffix_lower


def is_valid_session_id(session_id: Any) -> bool:
    """判断是否为调色台生成的会话 ID 形态（32 位小写十六进制）。"""
    return isinstance(session_id, str) and _SESSION_ID_PATTERN.fullmatch(session_id) is not None


def check_upload_dimensions(
    data: bytes,
    *,
    max_pixels: int = MAX_IMAGE_PIXELS,
    max_side: int = MAX_IMAGE_SIDE,
) -> tuple[int, int]:
    """在解码前从文件头检查上传图片尺寸 / 像素数是否在限制内。

    Args:
        data: 上传的原始图片字节。
        max_pixels: 允许的最大像素数（默认 :data:`MAX_IMAGE_PIXELS`）。
        max_side: 允许的最大单边长度（默认 :data:`MAX_IMAGE_SIDE`）。

    Returns:
        ``(width, height)``（来自文件头）。

    Raises:
        ApiError: 无法识别 / 头部损坏 → 400 ``invalid_image``；超过像素或边长
            上限 → 413 ``image_too_large``（不进入 OpenCV 完整解码）。
    """
    try:
        width, height = probe_image_dimensions(data)
    except ImageProbeError as exc:
        raise ApiError(
            400,
            "invalid_image",
            "无法读取图片，请确认文件是有效的 JPG / PNG / WebP / BMP / TIFF 图片。",
        ) from exc
    if (
        width * height > max_pixels
        or width > max_side
        or height > max_side
    ):
        raise ApiError(
            413,
            "image_too_large",
            f"图片分辨率过高（上限 {max_pixels} 像素 / 单边 {max_side} 像素；"
            f"文件头声明 {width}×{height}），请缩小后再上传。",
        )
    return width, height


def safe_export_stem(filename: str) -> str:
    """把原文件名 stem 规整为导出文件名安全主名（仅 ASCII 安全字符）。

    只保留 ``[A-Za-z0-9._-]``；去掉首尾的点；为空则回退到 ``photo``。结果不会
    包含引号、分号、CR/LF 或路径分隔符，可直接放进 ``Content-Disposition``。
    """
    if not isinstance(filename, str):
        return "photo"
    basename = filename.replace("\\", "/").split("/")[-1]
    stem, _suffix = posixpath.splitext(basename)
    safe = _SAFE_STEM_CHARS.sub("", stem)
    safe = safe.strip(".")
    safe = safe[:_MAX_STEM_LENGTH].strip(".")
    return safe or "photo"


# ---------------------------------------------------------------------------
# JSON 请求体与配置校验
# ---------------------------------------------------------------------------


def _reject_json_constant(value: str) -> Any:
    """拒绝 NaN / Infinity 等非标准 JSON 常量。"""
    raise ValueError(f"unsupported JSON constant: {value}")


def _reject_duplicate_keys(pairs: list[tuple[str, Any]]) -> dict[str, Any]:
    """构造 JSON 对象时拒绝重复键，避免请求字段歧义。"""
    result: dict[str, Any] = {}
    for key, value in pairs:
        if key in result:
            raise ValueError(f"duplicate JSON key: {key}")
        result[key] = value
    return result


def decode_json_object(raw: bytes) -> dict[str, Any]:
    """把 JSON 请求体解码为对象；空请求体等价于 ``{}``。

    Args:
        raw: 请求体字节（UTF-8）。

    Returns:
        解析后的字典。

    Raises:
        ApiError: 非 UTF-8、非法 JSON、非标准常量或顶层不是对象（400）。
    """
    if not raw:
        return {}
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        raise ApiError(400, "invalid_json", "请求体必须是 UTF-8 编码的 JSON。") from exc
    if not text.strip():
        return {}
    try:
        data = json.loads(
            text,
            parse_constant=_reject_json_constant,
            object_pairs_hook=_reject_duplicate_keys,
        )
    except (ValueError, RecursionError) as exc:
        raise ApiError(400, "invalid_json", "请求体不是有效的 JSON。") from exc
    if not isinstance(data, dict):
        raise ApiError(400, "invalid_request", "请求体必须是 JSON 对象。")
    return data


def _parse_preference(raw: Any) -> StylePreference:
    """校验 6 维偏好对象；未知键 / 超界 / 非数值 → 400。"""
    if raw is None:
        return StylePreference()
    if not isinstance(raw, dict):
        raise ApiError(400, "invalid_parameters", "preference 必须是对象或 null。")
    unknown = [str(key) for key in raw if key not in PREFERENCE_FIELDS]
    if unknown:
        shown = "、".join(_short(key, 24) for key in sorted(unknown)[:5])
        raise ApiError(400, "invalid_parameters", f"preference 包含未知字段：{shown}。")
    values: dict[str, float] = {}
    for name in PREFERENCE_FIELDS:
        values[name] = _number(
            raw.get(name, 0.0),
            f"preference.{name}",
            -PREFERENCE_LIMIT,
            PREFERENCE_LIMIT,
        )
    try:
        return StylePreference(**values)
    except AdjustmentError as exc:
        raise ApiError(
            400, "invalid_parameters", f"preference 参数无效：{_short(str(exc))}"
        ) from exc


def _parse_effect_spec(
    name: str,
    raw: Any,
    *,
    loader: Any,
    ranges: dict[str, tuple[float, float]],
    label: str,
) -> Adjustment | None:
    """校验并构造全局原语（``clarity`` / ``split_tone``）；``null`` 表示不启用。

    Args:
        name: 请求字段名（``"clarity"`` / ``"split_tone"``）。
        raw: 请求中的原始值；None 表示不启用。
        loader: 返回原语类的可调用对象（可能返回 None）。
        ranges: 允许的字段及闭区间范围。
        label: 错误信息中使用的中文原语名称。

    Returns:
        已构造并校验的调整 / 效果对象，或 None。

    Raises:
        ApiError: 字段未知 / 非对象 / 数值越界（400）；原语暂不可用或接口
            不一致（503）。
    """
    if raw is None:
        return None
    if not isinstance(raw, dict):
        raise ApiError(400, "invalid_parameters", f"{name} 必须是对象或 null。")
    unknown = [str(key) for key in raw if key not in ranges]
    if unknown:
        shown = "、".join(_short(key, 24) for key in sorted(unknown)[:5])
        raise ApiError(400, "invalid_parameters", f"{name} 包含不支持的字段：{shown}。")
    cls = loader()
    if cls is None:
        raise ApiError(
            503,
            "effect_unavailable",
            f"{label}当前不可用，无法应用 {name}；请更新到包含该原语的版本。",
        )
    try:
        fields = dataclasses.fields(cls)
    except TypeError as exc:  # pragma: no cover - 非 dataclass 原语属于接口漂移
        raise ApiError(503, "effect_unavailable", f"{label}接口异常，无法应用 {name}。") from exc
    field_names = {item.name for item in fields}
    missing = [key for key in raw if key not in field_names]
    if missing:
        shown = "、".join(_short(key, 24) for key in sorted(missing)[:5])
        raise ApiError(
            503,
            "effect_unavailable",
            f"{label}与调色台接口不一致（缺少字段：{shown}），无法应用 {name}。",
        )
    defaults: dict[str, Any] = {}
    for item in fields:
        if item.default is not dataclasses.MISSING:
            defaults[item.name] = item.default
        elif item.default_factory is not dataclasses.MISSING:  # type: ignore[misc]
            defaults[item.name] = item.default_factory()  # type: ignore[misc]
    values: dict[str, float] = {}
    for key, (minimum, maximum) in ranges.items():
        if key in raw:
            values[key] = _number(raw[key], f"{name}.{key}", minimum, maximum)
    kwargs = {**defaults, **values}
    try:
        return cls(**kwargs)
    except AdjustmentError as exc:
        raise ApiError(
            400, "invalid_parameters", f"{name} 参数无效：{_short(str(exc))}"
        ) from exc
    except (TypeError, ValueError) as exc:
        raise ApiError(400, "invalid_parameters", f"{name} 参数无效。") from exc


def parse_render_config(
    payload: Any,
    *,
    allowed_extra_fields: tuple[str, ...] = (),
) -> RenderConfig:
    """校验 ``/api/render`` 与 ``/api/export`` 共用的配置字段。

    与契约一致：``look`` 省略或为 ``null`` 时默认 ``natural``；``strength`` 默认
    1.0、范围 [0, 1.5]；``preference`` 缺省为全 0、未知键 / 超界 → 400；
    ``auto_mask`` / ``include_profile`` 默认 False / True；``clarity`` /
    ``split_tone`` 为 ``null`` 或参数对象；对象存在即添加节点（即使参数恒等）。
    ``/api/render`` 拒绝未知顶层字段；``/api/export`` 通过
    ``allowed_extra_fields`` 额外允许 ``format`` / ``quality``。已知字段严格校验。

    Args:
        payload: 已解析的 JSON 对象。
        allowed_extra_fields: 除渲染字段外额外允许的顶层字段名。

    Returns:
        :class:`RenderConfig`（其中原语已构造并校验）。

    Raises:
        ApiError: 任意字段非法（400 / 503）。
    """
    if not isinstance(payload, dict):
        raise ApiError(400, "invalid_request", "请求体必须是 JSON 对象。")
    allowed_fields = RENDER_FIELD_NAMES | frozenset(allowed_extra_fields)
    unknown_fields = [str(key) for key in payload if key not in allowed_fields]
    if unknown_fields:
        shown = "、".join(_short(key, 24) for key in sorted(unknown_fields)[:5])
        raise ApiError(
            400, "invalid_parameters", f"请求包含不支持的字段：{shown}。"
        )

    session_id = payload.get("session_id")
    if not isinstance(session_id, str) or not session_id.strip():
        raise ApiError(400, "invalid_request", "缺少有效的 session_id。")
    session_id = session_id.strip()
    if len(session_id) > 128:
        raise ApiError(400, "invalid_request", "session_id 过长。")

    # look：省略或 null → 默认 natural；显式非法名称 → 400（即使 auto_mask=true）。
    raw_look = payload.get("look")
    look_supplied = raw_look is not None
    if raw_look is None:
        look = "natural"
    else:
        if not isinstance(raw_look, str):
            raise ApiError(400, "invalid_parameters", "look 必须是预设名称或 null。")
        try:
            preset = get_look(raw_look)
        except AdjustmentError as exc:
            raise ApiError(
                400, "invalid_parameters", f"未知的风格预设：{_short(str(exc))}"
            ) from exc
        look = preset.name

    strength = _number(payload.get("strength", 1.0), "strength", STRENGTH_MIN, STRENGTH_MAX)
    preference = _parse_preference(payload.get("preference"))

    auto_mask = payload.get("auto_mask", False)
    if not isinstance(auto_mask, bool):
        raise ApiError(400, "invalid_parameters", "auto_mask 必须是布尔值。")
    include_profile = payload.get("include_profile", True)
    if not isinstance(include_profile, bool):
        raise ApiError(400, "invalid_parameters", "include_profile 必须是布尔值。")

    clarity_effect = _parse_effect_spec(
        "clarity",
        payload.get("clarity"),
        loader=load_clarity_effect,
        ranges=CLARITY_RANGES,
        label="清晰度原语（ClarityEffect）",
    )
    split_tone_effect = _parse_effect_spec(
        "split_tone",
        payload.get("split_tone"),
        loader=load_split_tone_effect,
        ranges=SPLIT_TONE_RANGES,
        label="冷暖分离原语（SplitToneEffect）",
    )

    return RenderConfig(
        session_id=session_id,
        look=look,
        look_supplied=look_supplied,
        strength=strength,
        preference=preference,
        auto_mask=auto_mask,
        clarity_effect=clarity_effect,
        split_tone_effect=split_tone_effect,
        include_profile=include_profile,
    )


def parse_export_config(payload: Any) -> ExportConfig:
    """校验 ``/api/export`` 配置：渲染配置 + ``format`` / ``quality``。

    ``format`` 默认 ``jpeg``（只接受 ``jpeg`` / ``png``，忽略大小写）；
    ``quality`` 默认 95，必须是 80–100 的整数（仅 JPEG 生效，但始终校验）。

    Raises:
        ApiError: 任意字段非法（400 / 503）。
    """
    if not isinstance(payload, dict):
        raise ApiError(400, "invalid_request", "请求体必须是 JSON 对象。")
    render_config = parse_render_config(
        payload, allowed_extra_fields=tuple(EXPORT_FIELD_NAMES)
    )

    raw_format = payload.get("format", "jpeg")
    if not isinstance(raw_format, str):
        raise ApiError(400, "invalid_parameters", "format 必须是 jpeg 或 png。")
    export_format = raw_format.strip().lower()
    if export_format not in EXPORT_FORMATS:
        raise ApiError(400, "invalid_parameters", "format 仅支持 jpeg 或 png。")

    raw_quality = payload.get("quality", EXPORT_JPEG_QUALITY)
    if (
        isinstance(raw_quality, bool)
        or not isinstance(raw_quality, int)
        or not EXPORT_JPEG_QUALITY_MIN <= raw_quality <= EXPORT_JPEG_QUALITY_MAX
    ):
        raise ApiError(
            400,
            "invalid_parameters",
            f"quality 必须是 {EXPORT_JPEG_QUALITY_MIN}–{EXPORT_JPEG_QUALITY_MAX} 的整数。",
        )
    return ExportConfig(render=render_config, format=export_format, quality=int(raw_quality))


# ---------------------------------------------------------------------------
# 渲染 / 导出
# ---------------------------------------------------------------------------


def _check_cancel(should_cancel: Any) -> None:
    """若客户端已断开（``should_cancel()`` 为 True）则中止后续重操作。"""
    if should_cancel is not None and should_cancel():
        raise ConnectionAbortedError("客户端已断开连接。")


def _downscale_image(image: ImageData, max_side: int) -> ImageData:
    """把图像长边缩到 ≤ ``max_side``（不放大）；返回只读预览用 ``ImageData``。"""
    if isinstance(max_side, bool) or not isinstance(max_side, int) or max_side <= 0:
        raise ValueError("max_side 必须是正整数。")
    longest = max(image.width, image.height)
    if longest <= max_side:
        return image
    scale = float(max_side) / float(longest)
    new_width = max(1, min(max_side, int(round(image.width * scale))))
    new_height = max(1, min(max_side, int(round(image.height * scale))))
    pixels = cv2.resize(
        np.clip(image.pixels, 0.0, 1.0), (new_width, new_height), interpolation=cv2.INTER_AREA
    )
    alpha = None
    if image.alpha is not None:
        alpha = cv2.resize(
            image.alpha, (new_width, new_height), interpolation=cv2.INTER_AREA
        )
    return ImageData(
        pixels=pixels,
        alpha=alpha,
        source_path=None,
        source_format=image.source_format,
        source_dtype=image.source_dtype,
    )


def _resize_mask(mask: Mask, width: int, height: int) -> Mask:
    """把自动方案蒙版缩放到预览尺寸（保持 [0, 1] 权重）。"""
    if mask.width == width and mask.height == height:
        return mask
    shrinking = width <= mask.width and height <= mask.height
    interpolation = cv2.INTER_AREA if shrinking else cv2.INTER_LINEAR
    weights = cv2.resize(
        mask.weights, (int(width), int(height)), interpolation=interpolation
    )
    return Mask(weights=weights, name=mask.name)


def scale_auto_plan(plan: AutoEditPlan, width: int, height: int) -> AutoEditPlan:
    """生成同一自动方案在另一分辨率上的等价计划（蒙版按面积缩放）。

    操作节点、顺序、原因、跳过列表与来源元数据保持不变；只缩放蒙版并改写
    ``width`` / ``height``，供预览从完整原图计划派生缩小蒙版；导出直接使用完整
    原图计划。这样预览与导出的节点顺序 / 数量 / 自动方案摘要完全一致。

    Args:
        plan: 在完整原图上由 ``AutoMaskPlanner().plan(image)`` 生成的计划。
        width: 目标宽度（预览宽）。
        height: 目标高度（预览高）。

    Returns:
        目标尺寸的新 :class:`AutoEditPlan`；尺寸相同时直接返回原计划。
    """
    if not isinstance(plan, AutoEditPlan):
        raise TypeError("plan 必须是 AutoEditPlan。")
    if isinstance(width, bool) or isinstance(height, bool) or width <= 0 or height <= 0:
        raise ValueError("目标宽高必须是正整数。")
    if plan.width == width and plan.height == height:
        return plan
    regions = tuple(
        AutoMaskRegion(
            key=region.key,
            display_name=region.display_name,
            subject=region.subject,
            mask=_resize_mask(region.mask, width, height),
            coverage=region.coverage,
            method=region.method,
            note=region.note,
        )
        for region in plan.regions
    )
    steps = tuple(
        AutoPlanStep(
            key=step.key,
            display_name=step.display_name,
            operation=step.operation,
            mask=_resize_mask(step.mask, width, height) if step.mask is not None else None,
            reason=step.reason,
        )
        for step in plan.steps
    )
    return AutoEditPlan(
        width=int(width),
        height=int(height),
        monochrome=plan.monochrome,
        provider_name=plan.provider_name,
        base=plan.base,
        regions=regions,
        steps=steps,
        skipped=plan.skipped,
    )


def _build_editor(
    image: ImageData,
    config: RenderConfig,
    *,
    auto_plan: AutoEditPlan | None = None,
    summary_plan: AutoEditPlan | None = None,
) -> tuple[Editor, dict[str, Any] | None, list[str]]:
    """按固定顺序把配置应用到新的 Editor，返回 ``(editor, auto_plan摘要, warnings)``。

    所有编辑都走 ``Editor`` / ``apply_look`` / ``apply_auto_plan``；先应用 base
    （自动方案或预设），再添加清晰的全局 ``ClarityEffect`` 与 ``SplitToneEffect``。
    ``auto_plan`` 可传入已缓存 / 已缩放的自动方案；``summary_plan`` 用于生成
    ``auto_plan`` 摘要（预览时传完整原图计划，保证与导出摘要一致）。
    """
    editor = Editor(image)
    warnings: list[str] = []
    auto_summary: dict[str, Any] | None = None

    try:
        if config.auto_mask:
            plan = auto_plan if auto_plan is not None else AutoMaskPlanner().plan(image)
            apply_auto_plan(editor, plan)
            summary_source = summary_plan if summary_plan is not None else plan
            auto_summary = {
                "applied": True,
                "lines": list(summary_source.describe_lines()),
                "node_count": summary_source.node_count,
                "skipped_count": len(summary_source.skipped),
                "base": summary_source.base,
                "monochrome": bool(summary_source.monochrome),
                "provider": summary_source.provider_name,
            }
            ignored: list[str] = []
            if config.look_supplied and config.look != "natural":
                ignored.append("预设")
            if config.strength != 1.0:
                ignored.append("力度")
            if any(abs(value) > 1e-12 for value in config.preference.to_dict().values()):
                ignored.append("偏好")
            if ignored:
                warnings.append(
                    f"已启用自动蒙版方案：忽略{'、'.join(ignored)}，"
                    "使用自动检测的局部方案（与 apply_auto_plan 行为一致）。"
                )
            if summary_source.skipped:
                warnings.append(
                    f"自动方案有 {len(summary_source.skipped)} 项跳过 / 未检测到；"
                    "未接入分割模型时建筑等语义区域不会自动处理（详见方案摘要）。"
                )
            if summary_source.monochrome and config.split_tone_effect is not None:
                warnings.append(
                    "自动方案判定为黑白图像；已显式启用冷暖分离，会给黑白图像加入冷暖色调"
                    "（非阻塞提示）；如需保持中性黑白请关闭冷暖分离。"
                )
        else:
            apply_look(
                editor,
                config.look,
                strength=config.strength,
                preference=config.preference,
            )

        if config.clarity_effect is not None:
            editor.add_adjustment(config.clarity_effect)
        if config.split_tone_effect is not None:
            editor.add_adjustment(config.split_tone_effect)
    except ContentPolicyError as exc:
        raise ApiError(
            403,
            "content_policy_blocked",
            "内容守卫拒绝了本次编辑，未应用任何更改：" + _short(str(exc)),
        ) from exc
    except AdjustmentError as exc:
        raise ApiError(
            400, "invalid_parameters", "编辑参数无效：" + _short(str(exc))
        ) from exc
    return editor, auto_summary, warnings


def summarize_nodes(editor: Editor) -> list[dict[str, Any]]:
    """生成 JSON 安全的节点摘要（index / type / display_name / enabled / has_mask / params）。

    只暴露可解释参数与是否存在蒙版（``has_mask``），绝不包含蒙版数组。
    """
    summaries: list[dict[str, Any]] = []
    for index, node in enumerate(editor.nodes):
        adjustment = node.adjustment
        type_name = adjustment.type_name or type(adjustment).__name__
        display_name = adjustment.display_name or type_name
        try:
            raw_params = adjustment.to_dict().get("params")
            params = _json_safe(raw_params)
        except Exception:  # pragma: no cover - 自定义操作序列化失败时仍返回摘要
            params = None
        if not isinstance(params, dict):
            params = {}
        summaries.append(
            {
                "index": index,
                "type": type_name,
                "display_name": display_name,
                "enabled": bool(node.enabled),
                "has_mask": node.mask is not None,
                "params": params,
            }
        )
    return summaries


def encode_preview(
    image: ImageData,
    *,
    max_side: int = PREVIEW_MAX_SIDE,
    quality: int = PREVIEW_QUALITY,
) -> tuple[str, int, int]:
    """把图像编码为长边不超过 ``max_side`` 的 JPEG data URL（不放大）。

    Args:
        image: 只读图像（使用 RGB 通道；透明通道不参与预览，JPEG 不支持透明）。
        max_side: 长边上限，默认 1200。
        quality: JPEG 质量，默认 86。

    Returns:
        ``(data_url, preview_width, preview_height)``；``data_url`` 形如
        ``data:image/jpeg;base64,...``。

    Raises:
        RuntimeError: OpenCV 编码失败（由上层映射为 500）。
    """
    if not isinstance(image, ImageData):
        raise TypeError("image 必须是 ImageData。")
    pixels = np.clip(image.pixels, 0.0, 1.0)
    height, width = int(pixels.shape[0]), int(pixels.shape[1])
    longest = max(width, height)
    if longest > max_side:
        scale = float(max_side) / float(longest)
        new_width = max(1, min(max_side, int(round(width * scale))))
        new_height = max(1, min(max_side, int(round(height * scale))))
        resized = cv2.resize(
            pixels, (new_width, new_height), interpolation=cv2.INTER_AREA
        )
    else:
        new_width, new_height = width, height
        resized = pixels
    rgb8 = np.rint(resized * 255.0).astype(np.uint8)
    bgr8 = np.ascontiguousarray(rgb8[:, :, ::-1])
    try:
        success, buffer = cv2.imencode(
            ".jpg", bgr8, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)]
        )
    except cv2.error as exc:
        raise RuntimeError("预览 JPEG 编码失败。") from exc
    if not success:
        raise RuntimeError("预览 JPEG 编码失败。")
    encoded = base64.b64encode(buffer.tobytes()).decode("ascii")
    return f"data:image/jpeg;base64,{encoded}", new_width, new_height


def compute_profile(image: ImageData) -> dict[str, Any]:
    """计算 ``StyleProfile.to_metrics()`` 全量 flat 度量（52 项，严格 JSON 安全）。

    使用默认分析器（长边缩到 1024 再分析）；源图与结果图使用同一分析器与口径。
    """
    if not isinstance(image, ImageData):
        raise TypeError("image 必须是 ImageData。")
    profile = StyleProfileAnalyzer().analyze(image)
    metrics = _json_safe(profile.to_metrics())
    if not isinstance(metrics, dict):  # pragma: no cover - 防御性
        raise RuntimeError("风格度量序列化失败。")
    return metrics


def render_session(
    image: ImageData,
    source_profile: dict[str, Any] | None,
    config: RenderConfig,
    *,
    auto_plan: AutoEditPlan | None = None,
    preview_max_side: int = PREVIEW_MAX_SIDE,
    should_cancel: Any = None,
) -> dict[str, Any]:
    """渲染一个会话配置并返回 ``/api/render`` 响应载荷（不含 ``ok``）。

    预览语义：从完整原图缩小到长边 ≤ ``preview_max_side``（默认 1200，不放大）
    后执行同一套节点；自动蒙版计划只在完整原图上规划一次（由调用方缓存 / 传入
    ``auto_plan``），预览复用其缩小蒙版；``result_profile`` 基于预览结果计算
    （``result_profile_scope="preview"``）。``width`` / ``height`` 仍为完整原图
    尺寸；``preview_width`` / ``preview_height`` 是实际预览尺寸。导出见
    :func:`export_session`，按完整分辨率渲染。

    Args:
        image: 会话完整原图（只读）。
        source_profile: 上传时缓存的源图度量；None 时重新计算。
        config: 校验后的配置。
        auto_plan: 可选：在完整原图上缓存的自动方案；启用 auto_mask 且未提供时
            在完整原图上规划一次。
        preview_max_side: 预览长边上限（默认 :data:`PREVIEW_MAX_SIDE`）。
        should_cancel: 可选无参可调用对象；返回 True 时在重操作之间尽快中止
            （抛 ``ConnectionAbortedError``，供 HTTP 层处理断开的客户端）。

    Returns:
        含 preview / 尺寸 / nodes / auto_plan / source_profile / result_profile /
        warnings 的字典。

    Raises:
        ApiError: 内容守卫拒绝（403）或参数错误（400）。
    """
    if not isinstance(image, ImageData):
        raise TypeError("image 必须是 ImageData。")
    if not isinstance(config, RenderConfig):
        raise TypeError("config 必须是 RenderConfig。")
    if (
        isinstance(preview_max_side, bool)
        or not isinstance(preview_max_side, int)
        or preview_max_side <= 0
    ):
        raise ValueError("preview_max_side 必须是正整数。")
    _check_cancel(should_cancel)
    plan_full: AutoEditPlan | None = None
    if config.auto_mask:
        plan_full = auto_plan if auto_plan is not None else AutoMaskPlanner().plan(image)
    preview_image = _downscale_image(image, preview_max_side)
    plan_preview: AutoEditPlan | None = None
    if plan_full is not None:
        plan_preview = scale_auto_plan(
            plan_full, preview_image.width, preview_image.height
        )
    editor, auto_summary, warnings = _build_editor(
        preview_image,
        config,
        auto_plan=plan_preview,
        summary_plan=plan_full,
    )
    if image.has_alpha:
        warnings.append(
            "原图包含透明通道：预览与 JPEG 导出不显示透明；如需保留透明请导出 PNG。"
        )
    _check_cancel(should_cancel)
    rendered = editor.render()
    _check_cancel(should_cancel)
    preview, preview_width, preview_height = encode_preview(
        rendered, max_side=preview_max_side
    )
    _check_cancel(should_cancel)
    cached_source = (
        _json_safe(source_profile) if source_profile is not None else compute_profile(image)
    )
    if not isinstance(cached_source, dict):  # pragma: no cover - 防御性
        cached_source = compute_profile(image)
    payload: dict[str, Any] = {
        "preview": preview,
        "preview_width": preview_width,
        "preview_height": preview_height,
        "width": image.width,
        "height": image.height,
        "result_profile_scope": "preview",
        "nodes": summarize_nodes(editor),
        "auto_plan": auto_summary,
        "source_profile": cached_source,
        "warnings": warnings,
    }
    if config.include_profile:
        _check_cancel(should_cancel)
        payload["result_profile"] = compute_profile(rendered)
    return payload


def export_session(
    image: ImageData,
    filename: str,
    config: ExportConfig,
    directory: Path,
    *,
    auto_plan: AutoEditPlan | None = None,
    should_cancel: Any = None,
) -> ExportResult:
    """按配置渲染并导出完整分辨率成片（JPEG / PNG），返回二进制与下载元数据。

    导出通过 ``Editor.export`` 写入 ``directory`` 下的一次性临时文件，读取后立即
    删除；绝不写回原图。JPEG 不支持透明通道，带 alpha 的原图导出 JPEG 时返回
    400，提示改用 PNG。

    Args:
        image: 会话原图（只读）。
        filename: 会话展示文件名（用于生成安全下载主名）。
        config: 校验后的导出配置。
        directory: 允许写入临时导出文件的目录（会话临时目录）。

    Returns:
        :class:`ExportResult`。

    Raises:
        ApiError: 参数 / 透明通道错误（400）、守卫拒绝（403）或导出失败（500）。
    """
    if not isinstance(image, ImageData):
        raise TypeError("image 必须是 ImageData。")
    if not isinstance(config, ExportConfig):
        raise TypeError("config 必须是 ExportConfig。")
    if config.format == "jpeg" and image.has_alpha:
        raise ApiError(
            400,
            "alpha_not_supported",
            "原图包含透明通道，JPEG 不支持透明；请改用 PNG 导出以保留透明通道。",
        )
    _check_cancel(should_cancel)
    editor, _auto_summary, _warnings = _build_editor(
        image, config.render, auto_plan=auto_plan
    )
    _check_cancel(should_cancel)
    extension = ".jpg" if config.format == "jpeg" else ".png"
    content_type = "image/jpeg" if config.format == "jpeg" else "image/png"
    download_name = f"studio_{safe_export_stem(filename)}_edited{extension}"
    target = Path(directory) / f"export_{uuid4().hex}{extension}"
    try:
        editor.export(target, quality=config.quality)
        data = target.read_bytes()
    except (SourceOverwriteError, ImageSaveError, OSError) as exc:
        raise ApiError(500, "export_failed", "导出成片失败，请稍后重试。") from exc
    finally:
        try:
            target.unlink()
        except OSError:
            pass
    return ExportResult(data=data, content_type=content_type, filename=download_name)


# ---------------------------------------------------------------------------
# /api/meta
# ---------------------------------------------------------------------------


def _substyle_meta(spec: Any) -> dict[str, Any]:
    """把 ``SubstyleSpec`` 转为调色台展示用的安全元数据（不含执行配方）。"""
    if spec.implementation_status == "constraints_only":
        note = (
            "仅有参考与度量约束（constraints_only），当前没有执行配方 / 预设；"
            "参考作品不入库，不按摄影师名字做预设。"
        )
        if spec.required_masks:
            note += f" 需要蒙版角色：{', '.join(spec.required_masks)}。"
    else:
        note = "已声明执行配方（recipe_available）；本调色台不提供子风格执行。"
    return {
        "id": spec.id,
        "display_name": spec.display_name,
        "summary": spec.summary,
        "reference_ids": list(spec.reference_ids),
        "implementation_status": spec.implementation_status,
        "required_masks": list(spec.required_masks),
        "key_metrics": list(spec.key_metrics),
        "note": note,
        "calibration_note": spec.calibration_note,
        "notes": spec.notes,
    }


def _reference_meta(entry: Any) -> dict[str, Any]:
    """把 ``ReferenceEntry`` 转为安全子集（id / person / 账号类型 / focus；不含 URL）。"""
    return {
        "id": entry.id,
        "person": entry.person,
        "display_name": entry.display_name,
        "account_type": entry.account_type,
        "account_type_label": ACCOUNT_TYPE_LABELS[entry.account_type],
        "focus": entry.focus,
    }


def build_meta(
    *,
    preview_max_side: int = PREVIEW_MAX_SIDE,
    max_sessions: int = MAX_SESSIONS,
    max_temp_bytes: int = MAX_TEMP_BYTES,
    max_concurrent_renders: int = MAX_CONCURRENT_RENDERS,
) -> dict[str, Any]:
    """构建 ``/api/meta`` 响应载荷（不含 ``ok``）。

    ``version`` 动态读取 ``ai_photography.__version__``；``features`` 反映当前
    可用的原语；``limits`` 与引擎 / 服务器配置保持一致；``notes`` 明确声明仅本机、
    非生成式、临时目录、自动蒙版启发式无模型、子风格 constraints_only（无配方 /
    无校准 / 无 mono / 无 Agent），以及预览 / 导出口径。
    """
    import ai_photography

    version = getattr(ai_photography, "__version__", "0.0.0")
    looks = [
        {
            "name": preset.name,
            "display_name": preset.display_name,
            "description": preset.description,
        }
        for preset in list_looks()
    ]
    substyles = [_substyle_meta(spec) for spec in list_substyles()]
    references = [_reference_meta(entry) for entry in list_references()]
    return {
        "name": "AI Photography Studio",
        "version": str(version),
        "looks": looks,
        "preference_fields": list(PREFERENCE_FIELDS),
        "preference_limit": float(PREFERENCE_LIMIT),
        "strength_range": [float(STRENGTH_MIN), float(STRENGTH_MAX)],
        "substyles": substyles,
        "references": references,
        "features": {
            "auto_mask": True,
            "auto_mask_provider": "heuristic",
            "clarity": clarity_available(),
            "split_tone": split_tone_available(),
            "substyle_profile": True,
            "export_formats": list(EXPORT_FORMATS),
        },
        "limits": {
            "max_upload_bytes": MAX_UPLOAD_BYTES,
            "max_json_bytes": MAX_JSON_BYTES,
            "max_image_pixels": MAX_IMAGE_PIXELS,
            "max_image_side": MAX_IMAGE_SIDE,
            "max_sessions": int(max_sessions),
            "max_temp_bytes": int(max_temp_bytes),
            "max_concurrent_renders": int(max_concurrent_renders),
            "preview_max_side": int(preview_max_side),
            "preview_quality": PREVIEW_QUALITY,
            "export_jpeg_quality": EXPORT_JPEG_QUALITY,
        },
        "notes": [
            "仅本机 loopback 运行：非生成式、非破坏性；不联网、不上传外网、不训练、"
            "不调用 LLM、不写回原图。",
            "用户上传照片只写入系统临时目录的随机会话目录；删除会话或关闭服务时清理，"
            "不写入仓库 / build / 参考库。",
            "自动蒙版方案基于内置启发式（天空 / 植被 / 前景暗部），没有内置语义分割"
            "模型；建筑 / 人物等语义区域不会自动处理，可能被跳过并在方案摘要 / warnings "
            "中说明。",
            "参考库是视觉参考，不是预设/参数标签；当前子风格均为 constraints_only。",
            "所有子风格均为 constraints_only：仅参考与度量约束，无执行配方、无参考集校准、"
            "无 mono 预设、无 Agent 自动工具；参考库只提供文字元数据。",
            "清晰度（ClarityEffect）是传统像素局部微对比：不做超分、不恢复失焦 / 运动模糊、"
            "不生成原本不存在的细节；冷暖分离（SplitToneEffect）只对已有像素做冷暖色彩分级："
            "不生成光源 / 窗光 / 霓虹 / 夜景、不新增亮部、不改变结构。",
            f"页面预览从原图缩到长边 ≤ {int(preview_max_side)} px（不放大）后渲染，"
            "result_profile 基于该预览结果计算；只有导出按完整分辨率渲染（CPU 上 12MP "
            "导出可能需要数十秒）。",
        ],
    }


__all__ = [
    "ALLOWED_UPLOAD_SUFFIXES",
    "ApiError",
    "CLARITY_RANGES",
    "EXPORT_FIELD_NAMES",
    "DEFAULT_UPLOAD_NAME",
    "EXPORT_FORMATS",
    "EXPORT_JPEG_QUALITY",
    "EXPORT_JPEG_QUALITY_MAX",
    "EXPORT_JPEG_QUALITY_MIN",
    "ExportConfig",
    "ExportResult",
    "MAX_IMAGE_PIXELS",
    "MAX_IMAGE_SIDE",
    "MAX_JSON_BYTES",
    "MAX_CONCURRENT_RENDERS",
    "MAX_SESSIONS",
    "MAX_TEMP_BYTES",
    "MAX_UPLOAD_BYTES",
    "PREVIEW_MAX_SIDE",
    "PREVIEW_MAX_SIDE_MAX",
    "PREVIEW_MAX_SIDE_MIN",
    "PREVIEW_QUALITY",
    "RENDER_FIELD_NAMES",
    "RenderConfig",
    "SPLIT_TONE_RANGES",
    "build_meta",
    "check_upload_dimensions",
    "clarity_available",
    "compute_profile",
    "decode_json_object",
    "encode_preview",
    "export_session",
    "is_valid_session_id",
    "load_clarity_effect",
    "load_split_tone_effect",
    "parse_export_config",
    "parse_render_config",
    "render_session",
    "resolve_upload_filename",
    "safe_export_stem",
    "scale_auto_plan",
    "split_tone_available",
    "summarize_nodes",
]
