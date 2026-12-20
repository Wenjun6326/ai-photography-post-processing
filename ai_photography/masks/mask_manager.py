"""蒙版创建、加载、保存与自动识别接口适配。

当前阶段提供的是**手动 / 几何蒙版**：矩形、线性渐变、径向渐变、多边形和画笔
笔触。它们完全由传统几何与高斯羽化生成，不依赖任何模型。自动主体识别只预留
了 :class:`~ai_photography.masks.providers.MaskProvider` 接口，尚未内置实现。

蒙版真正"应用"到调整的步骤发生在 :class:`~ai_photography.core.pipeline.Pipeline`
中：每个像素按蒙版权重混合调整前与调整后的值。蒙版不参与图像内容生成。
"""

from __future__ import annotations

import math
import numbers
import os
from dataclasses import dataclass
from pathlib import Path
from typing import TYPE_CHECKING, Iterable, Sequence
from uuid import uuid4

import cv2
import numpy as np

from .base import Mask, MaskDimensionError, MaskError, MaskIOError
from .providers import MaskProvider, MaskSubject

if TYPE_CHECKING:
    from ..core.image import ImageData

_MASK_ENCODE_SUFFIXES: dict[str, str] = {
    ".png": ".png",
    ".tif": ".tif",
    ".tiff": ".tiff",
}
_MASK_READ_SUFFIXES = frozenset(
    {".png", ".tif", ".tiff", ".bmp", ".jpg", ".jpeg", ".webp"}
)


def _require_positive_int(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, numbers.Integral):
        raise MaskError(f"{name} 必须是正整数，实际得到 {value!r}。")
    result = int(value)
    if result <= 0:
        raise MaskError(f"{name} 必须大于 0，实际得到 {result}。")
    return result


def _require_int(name: str, value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, numbers.Integral):
        raise MaskError(f"{name} 必须是整数，实际得到 {value!r}。")
    return int(value)


def _require_finite(name: str, value: object) -> float:
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise MaskError(f"{name} 必须是数值，实际得到 {value!r}。")
    result = float(value)
    if not math.isfinite(result):
        raise MaskError(f"{name} 必须是有限数值，实际得到 {value!r}。")
    return result


def _require_point(name: str, point: object) -> tuple[float, float]:
    if isinstance(point, (str, bytes)):
        raise MaskError(f"{name} 必须是 (x, y) 坐标。")
    try:
        x_raw, y_raw = point  # type: ignore[misc]
    except (TypeError, ValueError) as exc:
        raise MaskError(f"{name} 必须是 (x, y) 坐标，实际得到 {point!r}。") from exc
    return _require_finite(f"{name}.x", x_raw), _require_finite(f"{name}.y", y_raw)


def _require_feather(feather: object) -> float:
    sigma = _require_finite("feather", feather)
    if sigma < 0.0:
        raise MaskError(f"feather 不能为负数，实际得到 {sigma}。")
    return sigma


def _smoothstep(values: np.ndarray) -> np.ndarray:
    t = np.clip(values, 0.0, 1.0)
    return (t * t * (3.0 - 2.0 * t)).astype(np.float32, copy=False)


def _feather_mask(weights: np.ndarray, feather: float) -> np.ndarray:
    if feather <= 0.0:
        return np.clip(weights, 0.0, 1.0).astype(np.float32, copy=False)
    blurred = cv2.GaussianBlur(
        weights.astype(np.float32, copy=False),
        (0, 0),
        sigmaX=float(feather),
        sigmaY=float(feather),
        borderType=cv2.BORDER_REPLICATE,
    )
    return np.clip(blurred, 0.0, 1.0).astype(np.float32, copy=False)


def _coordinate_grid(width: int, height: int) -> tuple[np.ndarray, np.ndarray]:
    ys, xs = np.mgrid[0:height, 0:width]
    return xs.astype(np.float32), ys.astype(np.float32)


def _require_bool(name: str, value: object) -> bool:
    if not isinstance(value, bool):
        raise MaskError(f"{name} 必须是 bool，实际得到 {value!r}。")
    return value


def _require_normalized_value(name: str, value: object) -> float:
    result = _require_finite(name, value)
    if not 0.0 <= result <= 1.0:
        raise MaskError(f"{name} 必须在 [0, 1] 范围内，实际得到 {result}。")
    return result


def _normalized_point(name: str, point: object) -> tuple[float, float]:
    x, y = _require_point(name, point)
    return (
        _require_normalized_value(f"{name}.x", x),
        _require_normalized_value(f"{name}.y", y),
    )


def _normalized_coordinate(value: float, size: int) -> float:
    return min(float(size - 1), value * float(size))


def _normalized_index(value: float, size: int) -> int:
    bounded = min(float(size - 1), max(0.0, value * float(size)))
    return int(math.floor(bounded + 0.5))


def _normalized_extent(value: float, size: int) -> float:
    return min(float(size), max(0.0, value * float(size)))


@dataclass(frozen=True)
class BrushStroke:
    """画笔蒙版中的一条笔触。

    Attributes:
        points: 画笔中心经过的 ``(x, y)`` 像素坐标序列（至少一个点）。
        radius: 画笔半径（像素，> 0）。
    """

    points: tuple[tuple[float, float], ...]
    radius: float = 24.0

    def __post_init__(self) -> None:
        if isinstance(self.points, (str, bytes)):
            raise MaskError("画笔 points 必须是坐标序列。")
        try:
            raw_points = list(self.points)
        except TypeError as exc:
            raise MaskError("画笔 points 必须是坐标序列。") from exc
        if not raw_points:
            raise MaskError("画笔至少需要一个坐标点。")
        points = tuple(
            _require_point(f"points[{index}]", point)
            for index, point in enumerate(raw_points)
        )
        radius = _require_finite("radius", self.radius)
        if radius <= 0.0:
            raise MaskError(f"画笔 radius 必须大于 0，实际得到 {radius}。")
        object.__setattr__(self, "points", points)
        object.__setattr__(self, "radius", radius)


class MaskManager:
    """蒙版创建、加载、保存和外部识别器适配工具。

    所有方法均为静态方法，不需要实例状态；可以直接通过类调用，也可以创建实例后
    调用。蒙版创建方法返回不可变 :class:`Mask`；应用蒙版请使用
    ``Editor.add_adjustment(..., mask=mask)``、``Editor.set_mask(node_id, mask)``
    或渲染流水线。

    目前**没有**内置自动主体识别 / 语义分割提供器。``from_provider`` 只负责调用
    调用方传入的 :class:`MaskProvider` 并校验其输出。
    """

    # ------------------------------------------------------------------
    # 手动 / 几何蒙版
    # ------------------------------------------------------------------
    @staticmethod
    def create_rectangular(
        width: int,
        height: int,
        left: int | float,
        top: int | float,
        right: int | float,
        bottom: int | float,
        *,
        feather: float = 0.0,
        name: str = "",
        normalized: bool = False,
    ) -> Mask:
        """创建矩形蒙版。

        ``normalized=False`` 时坐标使用像素单位，区域为 ``[left, right) × [top, bottom)``；
        ``normalized=True`` 时坐标使用 ``[0, 1]`` 相对比例。``feather`` 为高斯羽化
        标准差（像素）。

        Returns:
            矩形内权重为 1、外部为 0 的蒙版；羽化后边缘平滑过渡。

        Raises:
            MaskError: 宽高、坐标、羽化参数非法或矩形越界。
        """
        canvas_width = _require_positive_int("width", width)
        canvas_height = _require_positive_int("height", height)
        is_normalized = _require_bool("normalized", normalized)
        if is_normalized:
            norm_left = _require_normalized_value("left", left)
            norm_top = _require_normalized_value("top", top)
            norm_right = _require_normalized_value("right", right)
            norm_bottom = _require_normalized_value("bottom", bottom)
            if not norm_left < norm_right:
                raise MaskError(
                    f"归一化矩形必须满足 0 <= left < right <= 1，实际为 [{norm_left}, {norm_right}]。"
                )
            if not norm_top < norm_bottom:
                raise MaskError(
                    f"归一化矩形必须满足 0 <= top < bottom <= 1，实际为 [{norm_top}, {norm_bottom}]。"
                )
            x0 = _normalized_index(norm_left, canvas_width)
            y0 = _normalized_index(norm_top, canvas_height)
            x1 = min(
                canvas_width,
                int(math.floor(norm_right * canvas_width + 0.5)),
            )
            y1 = min(
                canvas_height,
                int(math.floor(norm_bottom * canvas_height + 0.5)),
            )
            if not max(1, x0) <= x1:
                raise MaskError("归一化矩形在目标分辨率下宽度不足一个像素。")
            if not max(1, y0) <= y1:
                raise MaskError("归一化矩形在目标分辨率下高度不足一个像素。")
            x0 = min(x0, canvas_width - 1)
            y0 = min(y0, canvas_height - 1)
        else:
            x0 = _require_int("left", left)
            y0 = _require_int("top", top)
            x1 = _require_int("right", right)
            y1 = _require_int("bottom", bottom)
        if not (0 <= x0 < x1 <= canvas_width):
            raise MaskError(
                f"矩形水平范围必须满足 0 <= left < right <= width，实际为 [{x0}, {x1})，宽度 {canvas_width}。"
            )
        if not (0 <= y0 < y1 <= canvas_height):
            raise MaskError(
                f"矩形垂直范围必须满足 0 <= top < bottom <= height，实际为 [{y0}, {y1})，高度 {canvas_height}。"
            )
        sigma = _require_feather(feather)
        weights = np.zeros((canvas_height, canvas_width), dtype=np.float32)
        weights[y0:y1, x0:x1] = 1.0
        return Mask(weights=_feather_mask(weights, sigma), name=name)

    @staticmethod
    def create_linear_gradient(
        width: int,
        height: int,
        start: tuple[float, float],
        end: tuple[float, float],
        *,
        name: str = "",
        normalized: bool = False,
    ) -> Mask:
        """创建线性渐变蒙版。

        权重在 ``start`` 处为 0，沿 ``start -> end`` 方向线性增加到 ``end`` 处的 1；
        投影超出线段两端的像素分别保持 0 和 1。常用于"从天空顶部渐变到地平线"。
        ``normalized=True`` 时坐标为 ``[0, 1]`` 相对比例。

        Args:
            width: 图像宽度（像素，正整数）。
            height: 图像高度（像素，正整数）。
            start: 权重为 0 的起点坐标 ``(x, y)``（像素或归一化比例）。
            end: 权重为 1 的终点坐标 ``(x, y)``（像素或归一化比例），不能与 ``start`` 重合。
            name: 蒙版名称。
            normalized: 是否使用 ``[0, 1]`` 相对坐标。

        Raises:
            MaskError: 宽高、坐标或羽化参数非法。
        """
        canvas_width = _require_positive_int("width", width)
        canvas_height = _require_positive_int("height", height)
        is_normalized = _require_bool("normalized", normalized)
        if is_normalized:
            norm_start = _normalized_point("start", start)
            norm_end = _normalized_point("end", end)
            start_point = (
                _normalized_coordinate(norm_start[0], canvas_width),
                _normalized_coordinate(norm_start[1], canvas_height),
            )
            end_point = (
                _normalized_coordinate(norm_end[0], canvas_width),
                _normalized_coordinate(norm_end[1], canvas_height),
            )
        else:
            start_point = _require_point("start", start)
            end_point = _require_point("end", end)
        dx = end_point[0] - start_point[0]
        dy = end_point[1] - start_point[1]
        length_squared = dx * dx + dy * dy
        if length_squared <= 1e-12:
            raise MaskError("线性渐变的 start 与 end 不能是同一个点。")
        xs, ys = _coordinate_grid(canvas_width, canvas_height)
        projection = (
            (xs - np.float32(start_point[0])) * np.float32(dx)
            + (ys - np.float32(start_point[1])) * np.float32(dy)
        ) / np.float32(length_squared)
        weights = np.clip(projection, 0.0, 1.0).astype(np.float32, copy=False)
        return Mask(weights=weights, name=name)

    @staticmethod
    def create_radial_gradient(
        width: int,
        height: int,
        center: tuple[float, float],
        radius: float,
        *,
        name: str = "",
        normalized: bool = False,
    ) -> Mask:
        """创建径向渐变蒙版。

        中心权重为 1，随距离平滑下降，到 ``radius`` 处降为 0，之外保持 0。
        ``normalized=True`` 时中心使用 ``[0, 1]`` 相对坐标，半径按短边比例。
        """
        canvas_width = _require_positive_int("width", width)
        canvas_height = _require_positive_int("height", height)
        is_normalized = _require_bool("normalized", normalized)
        if is_normalized:
            norm_center = _normalized_point("center", center)
            center_point = (
                _normalized_coordinate(norm_center[0], canvas_width),
                _normalized_coordinate(norm_center[1], canvas_height),
            )
            norm_radius = _require_finite("radius", radius)
            if norm_radius <= 0.0:
                raise MaskError(f"radius 必须大于 0，实际得到 {norm_radius}。")
            circle_radius = norm_radius * float(min(canvas_width, canvas_height))
        else:
            center_point = _require_point("center", center)
            circle_radius = _require_finite("radius", radius)
            if circle_radius <= 0.0:
                raise MaskError(f"radius 必须大于 0，实际得到 {circle_radius}。")
        xs, ys = _coordinate_grid(canvas_width, canvas_height)
        distance = np.sqrt(
            (xs - np.float32(center_point[0])) ** 2
            + (ys - np.float32(center_point[1])) ** 2
        )
        weights = (1.0 - _smoothstep(distance / np.float32(circle_radius))).astype(
            np.float32, copy=False
        )
        return Mask(weights=weights, name=name)

    @staticmethod
    def create_polygon(
        width: int,
        height: int,
        points: Sequence[tuple[float, float]],
        *,
        feather: float = 0.0,
        name: str = "",
        normalized: bool = False,
    ) -> Mask:
        """创建多边形蒙版。

        Args:
            width / height: 图像尺寸（像素）。
            points: 多边形顶点序列 ``[(x, y), ...]``，至少 3 个点；``normalized=False``
                时坐标需位于画布像素范围内，``normalized=True`` 时为 ``[0, 1]`` 相对比例。
            feather: 高斯羽化标准差（像素，>= 0）。
            name: 蒙版名称。
            normalized: 是否使用 ``[0, 1]`` 相对坐标。

        Raises:
            MaskError: 宽高、顶点数量、坐标或羽化参数非法。
        """
        canvas_width = _require_positive_int("width", width)
        canvas_height = _require_positive_int("height", height)
        is_normalized = _require_bool("normalized", normalized)
        sigma = _require_feather(feather)
        if isinstance(points, (str, bytes)):
            raise MaskError("多边形 points 必须是顶点序列。")
        try:
            raw_points = list(points)
        except TypeError as exc:
            raise MaskError("多边形 points 必须是顶点序列。") from exc
        if len(raw_points) < 3:
            raise MaskError("多边形至少需要 3 个顶点。")
        resolved_points: list[tuple[float, float]] = []
        for index, point in enumerate(raw_points):
            if is_normalized:
                nx, ny = _normalized_point(f"points[{index}]", point)
                x = _normalized_extent(nx, canvas_width)
                y = _normalized_extent(ny, canvas_height)
            else:
                x, y = _require_point(f"points[{index}]", point)
                if not (0.0 <= x <= canvas_width and 0.0 <= y <= canvas_height):
                    raise MaskError(
                        f"多边形顶点 points[{index}]={{{x}, {y}}} 超出图像范围 "
                        f"0 <= x <= {canvas_width}, 0 <= y <= {canvas_height}。"
                    )
            resolved_points.append((x, y))
        vertices = np.rint(np.asarray(resolved_points, dtype=np.float64)).astype(np.int32)
        canvas = np.zeros((canvas_height, canvas_width), dtype=np.uint8)
        cv2.fillPoly(canvas, [vertices.reshape((-1, 1, 2))], 255, lineType=cv2.LINE_AA)
        weights = canvas.astype(np.float32) / 255.0
        return Mask(weights=_feather_mask(weights, sigma), name=name)

    @staticmethod
    def create_brush(
        width: int,
        height: int,
        strokes: BrushStroke | Iterable[BrushStroke],
        *,
        feather: float = 0.0,
        name: str = "",
        normalized: bool = False,
    ) -> Mask:
        """创建画笔蒙版。

        每条 :class:`BrushStroke` 由若干中心点和半径定义，沿折线绘制圆头笔触，
        多条笔触取并集（逐像素最大值）。``feather`` 对最终并集整体做高斯羽化。
        ``normalized=True`` 时笔触中心使用 ``[0, 1]`` 相对坐标，半径按短边比例。

        Args:
            width / height: 图像尺寸（像素）。
            strokes: 一条 :class:`BrushStroke` 或其可迭代集合。
            feather: 高斯羽化标准差（像素，>= 0）。
            name: 蒙版名称。
            normalized: 是否使用 ``[0, 1]`` 相对坐标与短边比例半径。

        Raises:
            MaskError: 参数、笔触列表或坐标非法。
        """
        canvas_width = _require_positive_int("width", width)
        canvas_height = _require_positive_int("height", height)
        is_normalized = _require_bool("normalized", normalized)
        sigma = _require_feather(feather)
        if isinstance(strokes, BrushStroke):
            stroke_list = (strokes,)
        else:
            if isinstance(strokes, (str, bytes)):
                raise MaskError("strokes 必须是 BrushStroke 或 BrushStroke 的可迭代集合。")
            try:
                stroke_list = tuple(strokes)
            except TypeError as exc:
                raise MaskError(
                    "strokes 必须是 BrushStroke 或 BrushStroke 的可迭代集合。"
                ) from exc
            if any(not isinstance(stroke, BrushStroke) for stroke in stroke_list):
                raise MaskError("strokes 中的每个元素都必须是 BrushStroke。")
        if not stroke_list:
            raise MaskError("至少需要一条 BrushStroke。")

        canvas = np.zeros((canvas_height, canvas_width), dtype=np.uint8)
        for stroke in stroke_list:
            pixels = []
            for index, (x, y) in enumerate(stroke.points):
                if is_normalized:
                    nx, ny = _normalized_point(f"points[{index}]", (x, y))
                    px = _normalized_index(nx, canvas_width)
                    py = _normalized_index(ny, canvas_height)
                else:
                    px = int(round(x))
                    py = int(round(y))
                    if not (0 <= px < canvas_width and 0 <= py < canvas_height):
                        raise MaskError(
                            f"画笔中心点 points[{index}]=({x}, {y}) 超出图像范围 "
                            f"0 <= x < {canvas_width}, 0 <= y < {canvas_height}。"
                        )
                pixels.append((px, py))
            if is_normalized:
                scaled_radius = stroke.radius * float(min(canvas_width, canvas_height))
            else:
                scaled_radius = stroke.radius
            radius_px = max(1, int(round(scaled_radius)))
            thickness = max(1, int(round(scaled_radius * 2.0)))
            layer = np.zeros((canvas_height, canvas_width), dtype=np.uint8)
            if len(pixels) == 1:
                cv2.circle(layer, pixels[0], radius_px, 255, -1, lineType=cv2.LINE_AA)
            else:
                for start, end in zip(pixels[:-1], pixels[1:]):
                    cv2.line(layer, start, end, 255, thickness, lineType=cv2.LINE_AA)
                for point in pixels:
                    cv2.circle(layer, point, radius_px, 255, -1, lineType=cv2.LINE_AA)
            canvas = np.maximum(canvas, layer)

        weights = canvas.astype(np.float32) / 255.0
        return Mask(weights=_feather_mask(weights, sigma), name=name)

    @staticmethod
    def resize(mask: Mask, width: int, height: int) -> Mask:
        """把已有位图蒙版重采样到指定分辨率。

        用于在 1024px 预览代理与全尺寸原图之间平滑转换蒙版；缩小使用面积插值，
        放大使用双线性插值，权重保持 ``[0, 1]`` 和只读。

        Raises:
            TypeError: ``mask`` 不是 :class:`Mask`。
            MaskError: 目标宽高不是正整数。
        """
        if not isinstance(mask, Mask):
            raise TypeError("mask 必须是 Mask。")
        target_width = _require_positive_int("width", width)
        target_height = _require_positive_int("height", height)
        if mask.width == target_width and mask.height == target_height:
            return Mask(weights=mask.weights, name=mask.name)
        weights = np.asarray(mask.weights, dtype=np.float32)
        shrinking = target_width * target_height <= mask.width * mask.height
        interpolation = cv2.INTER_AREA if shrinking else cv2.INTER_LINEAR
        resized = cv2.resize(
            weights,
            (target_width, target_height),
            interpolation=interpolation,
        )
        resized = np.clip(resized, 0.0, 1.0).astype(np.float32, copy=False)
        return Mask(weights=resized, name=mask.name)

    # ------------------------------------------------------------------
    # 预留：自动主体识别接口适配
    # ------------------------------------------------------------------
    @staticmethod
    def from_provider(
        image: "ImageData",
        provider: MaskProvider,
        subject: MaskSubject,
        *,
        name: str = "",
    ) -> Mask:
        """调用 :class:`MaskProvider` 生成蒙版并校验结果。

        第八阶段提供两个内置提供器：启发式
        :class:`~ai_photography.masks.heuristic.HeuristicMaskProvider`（无模型）与
        :class:`~ai_photography.masks.directory.DirectoryMaskProvider`（读取外部
        模型 / 手工蒙版）；也可传入自行实现 ``predict`` 的分割模型。提供器只能
        生成权重，不能修改原始图像内容。

        Raises:
            TypeError: 输入图像、提供器或主体类型不正确。
            MaskError: 提供器返回的不是 :class:`Mask`。
            MaskDimensionError: 返回的蒙版与图像尺寸不一致。
        """
        from ..core.image import ImageData

        if not isinstance(image, ImageData):
            raise TypeError("image 必须是 ImageData。")
        if not isinstance(subject, MaskSubject):
            raise TypeError("subject 必须是 MaskSubject。")
        if not callable(getattr(provider, "predict", None)):
            raise TypeError("provider 必须实现 predict(image, subject) 方法。")
        generated = provider.predict(image, subject)
        if not isinstance(generated, Mask):
            raise MaskError(
                f"MaskProvider.predict 必须返回 Mask，实际返回 {type(generated).__name__}。"
            )
        if generated.width != image.width or generated.height != image.height:
            raise MaskDimensionError(
                "MaskProvider 返回的蒙版尺寸与图像不一致："
                f"蒙版 {generated.width}x{generated.height}，图像 {image.width}x{image.height}。"
            )
        if name and generated.name != name:
            return Mask(weights=generated.weights, name=name)
        return generated

    # ------------------------------------------------------------------
    # 保存与加载（16 位灰度 PNG / TIFF）
    # ------------------------------------------------------------------
    @staticmethod
    def save(mask: Mask, path: str | os.PathLike[str]) -> Path:
        """把蒙版保存为 16 位无损灰度图（PNG / TIFF）。

        精度为 1/65535；其他格式（尤其是 JPEG）不支持作为蒙版输出，以免有损压缩
        破坏权重。写入采用临时文件 + 原子替换。

        Raises:
            TypeError: ``mask`` 不是 :class:`Mask`。
            MaskIOError: 后缀不受支持或写入失败。
        """
        if not isinstance(mask, Mask):
            raise TypeError("mask 必须是 Mask。")
        target = Path(path)
        suffix = target.suffix.lower()
        encode_extension = _MASK_ENCODE_SUFFIXES.get(suffix)
        if encode_extension is None:
            raise MaskIOError(
                f"不支持的蒙版保存格式 {suffix or '<无后缀>'}。"
                f"当前支持：{', '.join(sorted(_MASK_ENCODE_SUFFIXES))}。"
            )
        if target.exists() and target.is_dir():
            raise MaskIOError(f"蒙版保存路径是一个目录：{target}")
        data16 = np.rint(np.clip(mask.weights, 0.0, 1.0) * 65535.0).astype(np.uint16)
        try:
            success, buffer = cv2.imencode(encode_extension, data16)
        except cv2.error as exc:
            raise MaskIOError(f"OpenCV 无法编码蒙版：{exc}") from exc
        if not success:
            raise MaskIOError(f"无法把蒙版编码为 {suffix} 格式。")

        temporary = target.with_name(f".{target.name}.{uuid4().hex}.tmp")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_bytes(buffer.tobytes())
            os.replace(temporary, target)
        except OSError as exc:
            raise MaskIOError(f"写入蒙版失败：{target}（{exc}）") from exc
        finally:
            if temporary.exists():
                try:
                    temporary.unlink()
                except OSError:
                    pass
        return target

    @staticmethod
    def load(path: str | os.PathLike[str]) -> Mask:
        """从图像文件加载蒙版。

        支持 8 位 / 16 位 PNG、TIFF、BMP、JPEG、WebP。灰度图直接作为权重；带颜色
        的图片按亮度转换为权重（忽略 alpha 通道）。蒙版名称默认为文件名主干。

        Raises:
            MaskIOError: 文件不存在、格式不支持、无法解码或位深不受支持。
        """
        source = Path(path)
        suffix = source.suffix.lower()
        if suffix not in _MASK_READ_SUFFIXES:
            raise MaskIOError(
                f"不支持的蒙版读取格式 {suffix or '<无后缀>'}。"
                f"当前支持：{', '.join(sorted(_MASK_READ_SUFFIXES))}。"
            )
        if not source.exists():
            raise MaskIOError(f"蒙版文件不存在：{source}")
        if not source.is_file():
            raise MaskIOError(f"蒙版路径不是普通文件：{source}")
        try:
            encoded = np.fromfile(source, dtype=np.uint8)
        except OSError as exc:
            raise MaskIOError(f"无法读取蒙版文件：{source}（{exc}）") from exc
        if encoded.size == 0:
            raise MaskIOError(f"蒙版文件为空：{source}")
        decoded = cv2.imdecode(encoded, cv2.IMREAD_UNCHANGED)
        if decoded is None:
            raise MaskIOError(f"无法解码蒙版图片，文件可能已损坏：{source}")

        if decoded.dtype.type == np.uint8:
            scale = 255.0
        elif decoded.dtype.type == np.uint16:
            scale = 65535.0
        else:
            raise MaskIOError(
                f"暂不支持 {decoded.dtype} 位深的蒙版文件；请使用 8 位或 16 位图像。"
            )

        if decoded.ndim == 2:
            gray = decoded
        elif decoded.ndim == 3:
            channels = decoded.shape[2]
            if channels == 1:
                gray = decoded[:, :, 0]
            elif channels == 2:
                gray = decoded[:, :, 0]  # 灰度 + alpha：忽略 alpha
            elif channels == 3:
                gray = cv2.cvtColor(decoded, cv2.COLOR_BGR2GRAY)
            elif channels == 4:
                gray = cv2.cvtColor(decoded[:, :, :3], cv2.COLOR_BGR2GRAY)
            else:
                raise MaskIOError(f"不支持的蒙版通道数：{channels}。")
        else:
            raise MaskIOError(f"不支持的蒙版图像维度：{decoded.shape!r}。")

        weights = gray.astype(np.float32) / np.float32(scale)
        return Mask(weights=weights, name=source.stem)
