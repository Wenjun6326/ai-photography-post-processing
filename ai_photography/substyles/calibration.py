"""在本地参考图上校准子风格约束，并用校准结果检查候选成片。

**这不是训练，也不是审美判断。** 它只做三件事：

1. 用 :class:`~ai_photography.substyles.profile.StyleProfileAnalyzer` 测量一组
   本地参考图的风格度量；
2. 对每个 ``key_metrics`` 计算描述统计（最小 / 最大 / 均值 / 标准差 / 四分位），
   把观测包络保存为 ``substyle-calibration/1`` JSON；
3. 对候选成片计算同样的度量，检查它是否落在参考包络内，并明确区分“通过 /
   未通过 / 无法判断 / 部分评估”。

为什么这样做：

* 用户指出这些账号是“视觉参考库”而不是“参数标签源”；所以不应把摄影师名字或
  预设参数直接写成约束，而应先从同一子风格的参考作品中观察哪些操作逻辑稳定出现；
* 参考图必须由用户自行收集到本地目录（个人研究 / 训练准备用）；本项目**不抓取
  Instagram、不下载 / 转载作品**，也不把图片或文件名写进校准文件；
* 统计包络只是观测范围，不是“艺术标准”；样本量小、场景单一、参考图来源混杂时
  约束不稳定，报告会给出警告；是否把某个度量纳入训练约束，仍由用户决定。

约束检查的判定：

* 数值度量：``minimum <= 观测值 <= maximum``（带 1e-9 浮点容差）为 pass；
* 布尔度量（如 ``color.monochrome``）：与参考集一致的 ``required_value`` 相同为
  pass；参考集本身不一致时 ``required_value`` 为 None，结果记为 unknown；
* 缺少蒙版 / 无法计算的度量记为 unknown；未在参考集里校准的关键度量也记为
  unknown；因此“部分评估”不会被伪装成通过。

默认分析长边为 1024；校准和检查必须使用相同 ``max_side``（``check_substyle``
会强制匹配校准文件的设置），否则清晰度代理值不可比。
"""

from __future__ import annotations

import json
import math
import os
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import numpy as np

from ..core.image import ImageData, load_image
from ..masks.base import Mask
from ..masks.mask_manager import MaskManager
from .catalog import METRIC_ROLES, SubstyleSpec, get_substyle
from .errors import CalibrationError, SubstyleError
from .profile import (
    DEFAULT_MAX_SIDE,
    METRIC_INFO,
    MIN_MAX_SIDE,
    MAX_MAX_SIDE,
    StyleProfile,
    StyleProfileAnalyzer,
)

CALIBRATION_SCHEMA_VERSION = "substyle-calibration/1.1"
SUPPORTED_CALIBRATION_SCHEMA_VERSIONS: tuple[str, ...] = (
    "substyle-calibration/1",
    CALIBRATION_SCHEMA_VERSION,
)
SOFT_STATUSES: tuple[str, ...] = ("core_iqr", "soft_band", "outside", "unknown")
IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"})
MASK_SUFFIXES: tuple[str, ...] = (".png", ".tif", ".tiff")
_TOLERANCE = 1e-9
_DEVIATION_SCALE_FLOOR = 1e-3


def _current_version() -> str:
    try:
        from .. import __version__

        return str(__version__)
    except Exception:  # pragma: no cover - 仅在异常打包环境下触发
        return "unknown"


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _require_nonempty_str(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise CalibrationError(f"{name} 必须是非空字符串。")
    return value


def _require_positive_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise CalibrationError(f"{name} 必须是正整数，实际得到 {value!r}。")
    return value


def _require_nonnegative_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise CalibrationError(f"{name} 必须是非负整数，实际得到 {value!r}。")
    return value


def _require_finite_float(value: Any, name: str) -> float:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        raise CalibrationError(f"{name} 必须是数值，实际得到 {value!r}。")
    result = float(value)
    if not math.isfinite(result):
        raise CalibrationError(f"{name} 必须是有限数值，实际得到 {value!r}。")
    return result


def _require_optional_float(value: Any, name: str) -> float | None:
    if value is None:
        return None
    return _require_finite_float(value, name)


def _require_bool(value: Any, name: str) -> bool:
    if not isinstance(value, bool):
        raise CalibrationError(f"{name} 必须是 bool，实际得到 {value!r}。")
    return value


@dataclass(frozen=True)
class MetricCalibration:
    """单个度量的校准结果（观测统计 + 用于检查的约束）。

    Attributes:
        metric: 展平度量名（如 ``tone.luminance_p05``）。
        kind: ``"numeric"`` 或 ``"bool"``（必须与 ``METRIC_INFO`` 一致）。
        count: 参考集中该度量有数值的样本数。
        missing_count: 参考集中该度量为 None 的样本数（例如缺少蒙版）。
        minimum / maximum: 观测包络，也是检查时的界限（数值度量）。
        mean / std / p25 / median / p75: 描述统计（总体标准差 ddof=0，可选）。
        required_value: 布尔度量的参考值；参考集不一致时为 None。
        true_fraction: 布尔度量中为 True 的样本占比；数值度量时为 None。
    """

    metric: str
    kind: str
    count: int
    missing_count: int
    minimum: float | None = None
    maximum: float | None = None
    mean: float | None = None
    std: float | None = None
    p10: float | None = None
    p25: float | None = None
    median: float | None = None
    p75: float | None = None
    p90: float | None = None
    required_value: bool | None = None
    true_fraction: float | None = None

    def __post_init__(self) -> None:
        info = METRIC_INFO.get(self.metric)
        if info is None:
            raise CalibrationError(f"未知的风格度量 {self.metric!r}。")
        if self.kind not in ("numeric", "bool"):
            raise CalibrationError(f"kind 必须是 'numeric' 或 'bool'，实际得到 {self.kind!r}。")
        if self.kind != info.kind:
            raise CalibrationError(
                f"度量 {self.metric!r} 的 kind 应为 {info.kind!r}，实际得到 {self.kind!r}。"
            )
        count = _require_positive_int(self.count, "MetricCalibration.count")
        _require_nonnegative_int(self.missing_count, "MetricCalibration.missing_count")
        object.__setattr__(self, "count", count)
        if self.kind == "numeric":
            if self.minimum is None or self.maximum is None:
                raise CalibrationError("数值度量的校准必须包含 minimum 与 maximum。")
            minimum = _require_finite_float(self.minimum, f"{self.metric}.minimum")
            maximum = _require_finite_float(self.maximum, f"{self.metric}.maximum")
            if minimum > maximum:
                raise CalibrationError(
                    f"{self.metric!r} 的 minimum ({minimum}) 不能大于 maximum ({maximum})。"
                )
            object.__setattr__(self, "minimum", minimum)
            object.__setattr__(self, "maximum", maximum)
            for name in ("mean", "std", "p10", "p25", "median", "p75", "p90"):
                value = getattr(self, name)
                if value is not None:
                    object.__setattr__(
                        self, name, _require_optional_float(value, f"{self.metric}.{name}")
                    )
            if self.std is not None and self.std < 0.0:
                raise CalibrationError(f"{self.metric!r} 的 std 不能为负数。")
            if self.required_value is not None or self.true_fraction is not None:
                raise CalibrationError("数值度量不能包含 required_value / true_fraction。")
        else:
            if any(
                getattr(self, name) is not None
                for name in ("minimum", "maximum", "mean", "std", "p10", "p25", "median", "p75", "p90")
            ):
                raise CalibrationError("布尔度量不能包含数值统计字段。")
            if self.required_value is not None:
                object.__setattr__(
                    self,
                    "required_value",
                    _require_bool(self.required_value, f"{self.metric}.required_value"),
                )
            if self.true_fraction is not None:
                fraction = _require_finite_float(self.true_fraction, f"{self.metric}.true_fraction")
                if not 0.0 <= fraction <= 1.0:
                    raise CalibrationError(
                        f"{self.metric!r} 的 true_fraction 必须在 [0,1] 范围内。"
                    )
                object.__setattr__(self, "true_fraction", fraction)

    def to_dict(self) -> dict[str, Any]:
        """转换为可严格 JSON 序列化的字典。"""
        if self.kind == "numeric":
            return {
                "metric": self.metric,
                "kind": self.kind,
                "count": self.count,
                "missing_count": self.missing_count,
                "minimum": self.minimum,
                "maximum": self.maximum,
                "mean": self.mean,
                "std": self.std,
                "p10": self.p10,
                "p25": self.p25,
                "median": self.median,
                "p75": self.p75,
                "p90": self.p90,
            }
        return {
            "metric": self.metric,
            "kind": self.kind,
            "count": self.count,
            "missing_count": self.missing_count,
            "required_value": self.required_value,
            "true_fraction": self.true_fraction,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "MetricCalibration":
        """从字典恢复并校验一个度量校准结果。"""
        if not isinstance(data, Mapping):
            raise CalibrationError("metrics 中的每一项必须是对象。")
        metric = _require_nonempty_str(data.get("metric"), "MetricCalibration.metric")
        info = METRIC_INFO.get(metric)
        if info is None:
            raise CalibrationError(f"未知的风格度量 {metric!r}。")
        kind = _require_nonempty_str(data.get("kind"), f"{metric}.kind")
        if kind != info.kind:
            raise CalibrationError(f"{metric!r} 的 kind 应为 {info.kind!r}，实际得到 {kind!r}。")
        count = data.get("count")
        missing_count = data.get("missing_count", 0)
        if kind == "numeric":
            return cls(
                metric=metric,
                kind=kind,
                count=count,
                missing_count=missing_count,
                minimum=data.get("minimum"),
                maximum=data.get("maximum"),
                mean=data.get("mean"),
                std=data.get("std"),
                p10=data.get("p10"),
                p25=data.get("p25"),
                median=data.get("median"),
                p75=data.get("p75"),
                p90=data.get("p90"),
            )
        return cls(
            metric=metric,
            kind=kind,
            count=count,
            missing_count=missing_count,
            required_value=data.get("required_value"),
            true_fraction=data.get("true_fraction"),
        )


@dataclass(frozen=True)
class SubstyleCalibration:
    """一个子风格在本地参考集上的校准结果。

    Attributes:
        substyle_id: 子风格 ID。
        created_at: UTC ISO 时间戳。
        source_count: 参与校准的参考图数量。
        source_note: 用户提供的来源 / 分组备注（不含文件路径）。
        analyzer_max_side: 校准时的分析长边上限（检查时必须一致）。
        metrics: 已校准的度量（仅包含 ``key_metrics`` 中有观测值的项）。
        warnings: 样本量、缺失蒙版、布尔不一致等提醒。
        app_version: 生成校准文件的版本。
        schema_version: 校准文件格式版本。
    """

    substyle_id: str
    created_at: str
    source_count: int
    source_note: str
    analyzer_max_side: int
    metrics: Mapping[str, MetricCalibration]
    warnings: tuple[str, ...] = ()
    app_version: str = ""
    schema_version: str = CALIBRATION_SCHEMA_VERSION

    def __post_init__(self) -> None:
        spec = get_substyle(self.substyle_id)
        if self.schema_version not in SUPPORTED_CALIBRATION_SCHEMA_VERSIONS:
            raise CalibrationError(
                f"不支持的校准文件 schema_version {self.schema_version!r}；"
                f"当前支持 {SUPPORTED_CALIBRATION_SCHEMA_VERSIONS!r}。"
            )
        _require_nonempty_str(self.created_at, "SubstyleCalibration.created_at")
        _require_positive_int(self.source_count, "SubstyleCalibration.source_count")
        if not isinstance(self.source_note, str):
            raise CalibrationError("SubstyleCalibration.source_note 必须是字符串。")
        if (
            isinstance(self.analyzer_max_side, bool)
            or not isinstance(self.analyzer_max_side, int)
            or not MIN_MAX_SIDE <= self.analyzer_max_side <= MAX_MAX_SIDE
        ):
            raise CalibrationError(
                f"analyzer_max_side 必须是 {MIN_MAX_SIDE}–{MAX_MAX_SIDE} 的整数。"
            )
        if not isinstance(self.metrics, Mapping) or not self.metrics:
            raise CalibrationError("SubstyleCalibration.metrics 必须是非空映射。")
        normalized: dict[str, MetricCalibration] = {}
        allowed = set(spec.key_metrics)
        for key, item in self.metrics.items():
            if not isinstance(key, str) or key not in allowed:
                raise CalibrationError(
                    f"度量 {key!r} 不是子风格 {spec.id!r} 的 key_metrics 之一。"
                )
            if not isinstance(item, MetricCalibration):
                raise CalibrationError(f"度量 {key!r} 的校准项必须是 MetricCalibration。")
            if item.metric != key:
                raise CalibrationError(f"度量键 {key!r} 与 MetricCalibration.metric 不一致。")
            normalized[key] = item
        object.__setattr__(self, "metrics", normalized)
        if not isinstance(self.warnings, tuple) or any(
            not isinstance(item, str) for item in self.warnings
        ):
            raise CalibrationError("SubstyleCalibration.warnings 必须是字符串 tuple。")
        if not isinstance(self.app_version, str):
            raise CalibrationError("SubstyleCalibration.app_version 必须是字符串。")

    @property
    def spec(self) -> SubstyleSpec:
        """对应的子风格定义。"""
        return get_substyle(self.substyle_id)

    @property
    def expected_metrics(self) -> tuple[str, ...]:
        """子风格定义的全部关键度量（按定义顺序）。"""
        return self.spec.key_metrics

    @property
    def calibrated_metrics(self) -> tuple[str, ...]:
        """实际得到校准的度量（按子风格 key_metrics 顺序）。"""
        return tuple(metric for metric in self.expected_metrics if metric in self.metrics)

    @property
    def missing_metrics(self) -> tuple[str, ...]:
        """参考集中未能校准的关键度量（按子风格 key_metrics 顺序）。"""
        return tuple(metric for metric in self.expected_metrics if metric not in self.metrics)

    @property
    def coverage_status(self) -> str:
        """``complete``（全部关键度量已校准）或 ``partial``（有缺失）。"""
        return "complete" if not self.missing_metrics else "partial"

    def to_dict(self) -> dict[str, Any]:
        """转换为可严格 JSON 序列化的字典（不含图片路径 / 像素）。"""
        return {
            "schema_version": self.schema_version,
            "substyle_id": self.substyle_id,
            "display_name": self.spec.display_name,
            "created_at": self.created_at,
            "app_version": self.app_version,
            "source_count": self.source_count,
            "source_note": self.source_note,
            "analyzer": {"max_side": self.analyzer_max_side},
            "coverage": {
                "status": self.coverage_status,
                "expected_metrics": list(self.expected_metrics),
                "calibrated_metrics": list(self.calibrated_metrics),
                "missing_metrics": list(self.missing_metrics),
            },
            "metrics": {
                metric: self.metrics[metric].to_dict()
                for metric in self.calibrated_metrics
            },
            "warnings": list(self.warnings),
        }

    def to_json(self, *, indent: int | None = 2) -> str:
        """转换为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, allow_nan=False, indent=indent)

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "SubstyleCalibration":
        """从字典恢复并严格校验校准结果。"""
        if not isinstance(data, Mapping):
            raise CalibrationError("校准文件根节点必须是 JSON 对象。")
        schema_version = _require_nonempty_str(
            data.get("schema_version"), "SubstyleCalibration.schema_version"
        )
        if schema_version not in SUPPORTED_CALIBRATION_SCHEMA_VERSIONS:
            raise CalibrationError(
                f"不支持的校准文件 schema_version {schema_version!r}；"
                f"当前支持 {SUPPORTED_CALIBRATION_SCHEMA_VERSIONS!r}。"
            )
        substyle_id = _require_nonempty_str(data.get("substyle_id"), "SubstyleCalibration.substyle_id")
        try:
            get_substyle(substyle_id)  # 校验存在
        except SubstyleError as exc:
            raise CalibrationError(f"校准文件引用了未知的子风格 {substyle_id!r}。") from exc
        created_at = _require_nonempty_str(data.get("created_at"), "SubstyleCalibration.created_at")
        source_count = data.get("source_count")
        source_note = data.get("source_note", "")
        if not isinstance(source_note, str):
            raise CalibrationError("source_note 必须是字符串。")
        analyzer = data.get("analyzer")
        if not isinstance(analyzer, Mapping) or "max_side" not in analyzer:
            raise CalibrationError("校准文件缺少 analyzer.max_side。")
        raw_metrics = data.get("metrics")
        if not isinstance(raw_metrics, Mapping) or not raw_metrics:
            raise CalibrationError("校准文件缺少非空的 metrics 对象。")
        parsed_metrics: dict[str, MetricCalibration] = {}
        for key, item in raw_metrics.items():
            if not isinstance(item, Mapping):
                raise CalibrationError(f"metrics[{key!r}] 必须是对象。")
            parsed = MetricCalibration.from_dict(item)
            if parsed.metric != key:
                raise CalibrationError(f"metrics 的键 {key!r} 与 metric 字段不一致。")
            parsed_metrics[key] = parsed
        warnings = data.get("warnings", [])
        if not isinstance(warnings, Sequence) or isinstance(warnings, (str, bytes)):
            raise CalibrationError("warnings 必须是字符串数组。")
        app_version = data.get("app_version", "")
        if not isinstance(app_version, str):
            raise CalibrationError("app_version 必须是字符串。")
        return cls(
            substyle_id=substyle_id,
            created_at=created_at,
            source_count=source_count,
            source_note=source_note,
            analyzer_max_side=analyzer.get("max_side"),
            metrics=parsed_metrics,
            warnings=tuple(warnings),
            app_version=app_version,
            schema_version=schema_version,
        )

    def save(self, path: str | os.PathLike[str]) -> Path:
        """把校准结果以原子写入方式保存为 JSON 文件。

        Raises:
            CalibrationError: 路径是目录或写入失败。
        """
        target = Path(path)
        if target.exists() and target.is_dir():
            raise CalibrationError(f"校准文件路径是一个目录：{target}")
        payload = self.to_json() + "\n"
        temporary = target.with_name(f".{target.name}.{os.getpid()}.tmp")
        try:
            target.parent.mkdir(parents=True, exist_ok=True)
            temporary.write_text(payload, encoding="utf-8")
            os.replace(temporary, target)
        except OSError as exc:
            raise CalibrationError(f"写入校准文件失败：{target}（{exc}）") from exc
        finally:
            if temporary.exists():
                try:
                    temporary.unlink()
                except OSError:
                    pass
        return target

    @classmethod
    def load(cls, path: str | os.PathLike[str]) -> "SubstyleCalibration":
        """从 JSON 文件加载校准结果。

        Raises:
            CalibrationError: 文件不存在、无法读取、不是合法 JSON 或结构不合法。
        """
        source = Path(path)
        if not source.exists():
            raise CalibrationError(f"校准文件不存在：{source}")
        if not source.is_file():
            raise CalibrationError(f"校准路径不是普通文件：{source}")
        try:
            text = source.read_text(encoding="utf-8")
        except OSError as exc:
            raise CalibrationError(f"读取校准文件失败：{source}（{exc}）") from exc
        try:
            payload = json.loads(text)
        except json.JSONDecodeError as exc:
            raise CalibrationError(f"校准文件不是合法 JSON：{source}（{exc}）") from exc
        return cls.from_dict(payload)

    def describe_lines(self) -> list[str]:
        """生成适合 CLI 文本输出的校准摘要。"""
        lines = [
            f"子风格：{self.substyle_id}（{self.spec.display_name}）",
            f"参考样本：{self.source_count} 张；分析长边上限：{self.analyzer_max_side}px；"
            f"覆盖率：{self.coverage_status}",
            f"创建时间：{self.created_at}；版本：{self.app_version}",
        ]
        if self.source_note:
            lines.append(f"来源备注：{self.source_note}")
        lines.append("度量观测包络：")
        for metric in self.calibrated_metrics:
            item = self.metrics[metric]
            info = METRIC_INFO[metric]
            if item.kind == "numeric":
                median = f"{item.median:.6g}" if item.median is not None else "n/a"
                mean = f"{item.mean:.6g}" if item.mean is not None else "n/a"
                lines.append(
                    f"  {metric}（{info.description}）：[{item.minimum:.6g}, {item.maximum:.6g}]"
                    f"；中位数 {median}；均值 {mean}；n={item.count}"
                    + (f"，缺失 {item.missing_count}" if item.missing_count else "")
                )
            else:
                required = "不一致（未形成约束）" if item.required_value is None else str(item.required_value)
                fraction = (
                    f"{item.true_fraction:.3f}" if item.true_fraction is not None else "n/a"
                )
                lines.append(
                    f"  {metric}（{info.description}）：参考值 {required}"
                    f"；True 占比 {fraction}；n={item.count}"
                    + (f"，缺失 {item.missing_count}" if item.missing_count else "")
                )
        if self.missing_metrics:
            lines.append(f"未校准的关键度量：{', '.join(self.missing_metrics)}")
        if self.warnings:
            lines.append("提醒：")
            lines.extend(f"  - {warning}" for warning in self.warnings)
        lines.append(
            "说明：以上是参考集的描述统计 / 观测包络，不是审美标准，也不代表“像某位摄影师”；"
            "是否纳入训练约束由使用者决定。"
        )
        return lines


@dataclass(frozen=True)
class ConstraintResult:
    """单个度量的检查结果（含所属层级、分位数软区间与连续偏离度得分）。"""

    metric: str
    kind: str
    observed: float | bool | None
    status: str
    minimum: float | None = None
    maximum: float | None = None
    required_value: bool | None = None
    reason: str = ""
    role: str = "adjustable"
    p10: float | None = None
    p25: float | None = None
    p75: float | None = None
    p90: float | None = None
    soft_status: str = "unknown"
    deviation_score: float | None = None

    def __post_init__(self) -> None:
        if self.metric not in METRIC_INFO:
            raise CalibrationError(f"未知的风格度量 {self.metric!r}。")
        if self.status not in ("pass", "fail", "unknown"):
            raise CalibrationError(f"ConstraintResult.status 不合法：{self.status!r}。")
        if self.kind not in ("numeric", "bool"):
            raise CalibrationError(f"ConstraintResult.kind 不合法：{self.kind!r}。")
        if self.role not in METRIC_ROLES:
            raise CalibrationError(f"ConstraintResult.role 不合法：{self.role!r}。")
        if self.soft_status not in SOFT_STATUSES:
            raise CalibrationError(f"ConstraintResult.soft_status 不合法：{self.soft_status!r}。")
        if self.deviation_score is not None:
            score = _require_finite_float(self.deviation_score, "ConstraintResult.deviation_score")
            if score < 0.0:
                raise CalibrationError("ConstraintResult.deviation_score 不能为负数。")
            object.__setattr__(self, "deviation_score", score)

    def to_dict(self) -> dict[str, Any]:
        """转换为可严格 JSON 序列化的字典。"""
        return {
            "metric": self.metric,
            "role": self.role,
            "kind": self.kind,
            "observed": self.observed,
            "status": self.status,
            "soft_status": self.soft_status,
            "deviation_score": self.deviation_score,
            "minimum": self.minimum,
            "maximum": self.maximum,
            "p10": self.p10,
            "p25": self.p25,
            "p75": self.p75,
            "p90": self.p90,
            "required_value": self.required_value,
            "reason": self.reason,
        }


@dataclass(frozen=True)
class TierSummary:
    """单层级指标（场景准入或后期可调目标）的聚合评估结果。"""

    role: str
    status: str
    passed_count: int
    failed_count: int
    unknown_count: int
    total_count: int
    core_iqr_count: int
    soft_band_count: int
    outside_count: int
    mean_deviation_score: float | None

    def to_dict(self) -> dict[str, Any]:
        """转换为可严格 JSON 序列化的字典。"""
        return {
            "role": self.role,
            "status": self.status,
            "counts": {
                "pass": self.passed_count,
                "fail": self.failed_count,
                "unknown": self.unknown_count,
                "total": self.total_count,
            },
            "soft_counts": {
                "core_iqr": self.core_iqr_count,
                "soft_band": self.soft_band_count,
                "outside": self.outside_count,
                "unknown": self.unknown_count,
            },
            "mean_deviation_score": self.mean_deviation_score,
        }


def _aggregate_status(passed: int, failed: int, unknown: int) -> str:
    if failed > 0:
        return "fail"
    if unknown == 0 and passed > 0:
        return "pass"
    if passed == 0:
        return "unknown"
    return "partial"


def _summarize_tier(role: str, results: Sequence[ConstraintResult]) -> TierSummary:
    subset = [item for item in results if item.role == role]
    passed = sum(1 for item in subset if item.status == "pass")
    failed = sum(1 for item in subset if item.status == "fail")
    unknown = sum(1 for item in subset if item.status == "unknown")
    core_iqr = sum(1 for item in subset if item.soft_status == "core_iqr")
    soft_band = sum(1 for item in subset if item.soft_status == "soft_band")
    outside = sum(1 for item in subset if item.soft_status == "outside")
    scores = [item.deviation_score for item in subset if item.deviation_score is not None]
    mean_score = float(sum(scores) / len(scores)) if scores else None
    return TierSummary(
        role=role,
        status=_aggregate_status(passed, failed, unknown),
        passed_count=passed,
        failed_count=failed,
        unknown_count=unknown,
        total_count=len(subset),
        core_iqr_count=core_iqr,
        soft_band_count=soft_band,
        outside_count=outside,
        mean_deviation_score=mean_score,
    )


@dataclass(frozen=True)
class SubstyleCheck:
    """候选成片相对于一个已校准子风格的检查结果（含双层评估与连续偏离度得分）。"""

    substyle_id: str
    status: str
    results: tuple[ConstraintResult, ...]
    profile: StyleProfile
    calibration_created_at: str
    calibration_source_count: int
    calibration_coverage: str
    scene_admission: TierSummary | None = None
    adjustable_targets: TierSummary | None = None
    deviation_score: float | None = None

    def __post_init__(self) -> None:
        get_substyle(self.substyle_id)
        if self.status not in ("pass", "fail", "partial", "unknown"):
            raise CalibrationError(f"SubstyleCheck.status 不合法：{self.status!r}。")
        if not isinstance(self.profile, StyleProfile):
            raise CalibrationError("SubstyleCheck.profile 必须是 StyleProfile。")
        if not isinstance(self.results, tuple) or any(
            not isinstance(item, ConstraintResult) for item in self.results
        ):
            raise CalibrationError("SubstyleCheck.results 必须是 ConstraintResult tuple。")
        if self.scene_admission is None:
            object.__setattr__(
                self, "scene_admission", _summarize_tier("scene_admission", self.results)
            )
        if self.adjustable_targets is None:
            object.__setattr__(
                self, "adjustable_targets", _summarize_tier("adjustable", self.results)
            )
        if self.deviation_score is None:
            scores = [
                item.deviation_score for item in self.results if item.deviation_score is not None
            ]
            object.__setattr__(
                self,
                "deviation_score",
                float(sum(scores) / len(scores)) if scores else None,
            )

    @property
    def passed_count(self) -> int:
        """通过项数。"""
        return sum(1 for item in self.results if item.status == "pass")

    @property
    def failed_count(self) -> int:
        """失败项数。"""
        return sum(1 for item in self.results if item.status == "fail")

    @property
    def unknown_count(self) -> int:
        """未知 / 无法判断项数。"""
        return sum(1 for item in self.results if item.status == "unknown")

    def to_dict(self) -> dict[str, Any]:
        """转换为可严格 JSON 序列化的字典。"""
        assert self.scene_admission is not None
        assert self.adjustable_targets is not None
        return {
            "substyle_id": self.substyle_id,
            "display_name": get_substyle(self.substyle_id).display_name,
            "status": self.status,
            "deviation_score": self.deviation_score,
            "counts": {
                "pass": self.passed_count,
                "fail": self.failed_count,
                "unknown": self.unknown_count,
                "total": len(self.results),
            },
            "tiers": {
                "scene_admission": self.scene_admission.to_dict(),
                "adjustable_targets": self.adjustable_targets.to_dict(),
            },
            "calibration": {
                "created_at": self.calibration_created_at,
                "source_count": self.calibration_source_count,
                "coverage": self.calibration_coverage,
            },
            "results": [item.to_dict() for item in self.results],
            "profile": self.profile.to_dict(),
        }

    def to_json(self, *, indent: int | None = 2) -> str:
        """转换为 JSON 字符串。"""
        return json.dumps(self.to_dict(), ensure_ascii=False, allow_nan=False, indent=indent)

    def describe_lines(self) -> list[str]:
        """生成适合 CLI 文本输出的检查结果。"""
        assert self.scene_admission is not None
        assert self.adjustable_targets is not None
        labels = {
            "pass": "通过（全部关键度量落在参考观测包络内）",
            "fail": "未通过（至少一项超出参考观测包络）",
            "partial": "部分评估（存在未校准或无法计算的度量）",
            "unknown": "无法判断（没有可评估的约束）",
        }
        deviation_text = (
            f"{self.deviation_score:.3f}" if self.deviation_score is not None else "n/a"
        )
        scene_dev = (
            f"{self.scene_admission.mean_deviation_score:.3f}"
            if self.scene_admission.mean_deviation_score is not None
            else "n/a"
        )
        adj_dev = (
            f"{self.adjustable_targets.mean_deviation_score:.3f}"
            if self.adjustable_targets.mean_deviation_score is not None
            else "n/a"
        )
        lines = [
            f"子风格：{self.substyle_id}（{get_substyle(self.substyle_id).display_name}）",
            f"结果：{self.status} — {labels[self.status]}；连续偏离度 {deviation_text}",
            f"统计：通过 {self.passed_count} / 未通过 {self.failed_count} / "
            f"未知 {self.unknown_count}（共 {len(self.results)} 项）",
            f"分层评估：场景准入 {self.scene_admission.status}（偏离度 {scene_dev}，"
            f"{self.scene_admission.passed_count}/{self.scene_admission.total_count}）；"
            f"后期可调 {self.adjustable_targets.status}（偏离度 {adj_dev}，"
            f"{self.adjustable_targets.passed_count}/{self.adjustable_targets.total_count}）",
            f"校准来源：{self.calibration_source_count} 张参考图；覆盖率 {self.calibration_coverage}；"
            f"创建于 {self.calibration_created_at}",
        ]
        for item in self.results:
            info = METRIC_INFO[item.metric]
            symbol = {"pass": "✓", "fail": "✗", "unknown": "?"}[item.status]
            role_tag = "准入" if item.role == "scene_admission" else "可调"
            dev_tag = (
                f"；偏离 {item.deviation_score:.3f} [{item.soft_status}]"
                if item.deviation_score is not None
                else ""
            )
            if item.kind == "bool":
                comparison = (
                    f"参考值 {item.required_value}"
                    if item.required_value is not None
                    else "参考集不一致，未形成约束"
                )
                lines.append(
                    f"  {symbol} [{role_tag}] {info.description}（{item.metric}）：观测 {item.observed}；"
                    f"{comparison}{dev_tag}" + (f"；{item.reason}" if item.reason else "")
                )
            else:
                if item.observed is None:
                    lines.append(
                        f"  {symbol} [{role_tag}] {info.description}（{item.metric}）：无法计算"
                        + (f"；{item.reason}" if item.reason else "")
                    )
                else:
                    bounds = (
                        f"[{item.minimum:.6g}, {item.maximum:.6g}]"
                        if item.minimum is not None and item.maximum is not None
                        else "（未校准）"
                    )
                    lines.append(
                        f"  {symbol} [{role_tag}] {info.description}（{item.metric}）："
                        f"观测 {float(item.observed):.6g}；参考范围 {bounds}{dev_tag}"
                        + (f"；{item.reason}" if item.reason else "")
                    )
        lines.append(
            "说明：检查只比较可测代理量，不等于审美判断，也不能证明“像某位摄影师”；"
            "参考样本量小或场景单一时，包络可能不稳定。"
        )
        return lines


def collect_image_paths(directory: str | os.PathLike[str]) -> tuple[Path, ...]:
    """收集目录下的参考图（按文件名排序；不递归）。

    Raises:
        CalibrationError: 目录不存在 / 不是目录 / 没有支持的图片。
    """
    root = Path(directory)
    if not root.exists():
        raise CalibrationError(f"参考图目录不存在：{root}")
    if not root.is_dir():
        raise CalibrationError(f"参考图路径不是目录：{root}")
    paths = sorted(
        (path for path in root.iterdir() if path.is_file() and path.suffix.lower() in IMAGE_SUFFIXES),
        key=lambda path: path.name,
    )
    if not paths:
        raise CalibrationError(
            f"参考图目录中没有支持的图片：{root}（支持 {', '.join(sorted(IMAGE_SUFFIXES))}）"
        )
    return tuple(paths)


def resolve_mask_paths(
    image_paths: Sequence[Path],
    mask_dir: str | os.PathLike[str] | None,
) -> tuple[Path | None, ...]:
    """按同名主干为每张参考图寻找蒙版（``mask_dir/<stem>.png|.tif|.tiff``）。

    Args:
        image_paths: 参考图路径序列。
        mask_dir: 蒙版目录；None 表示不提供蒙版。

    Raises:
        CalibrationError: ``mask_dir`` 不存在 / 不是目录。
    """
    if mask_dir is None:
        return tuple(None for _ in image_paths)
    root = Path(mask_dir)
    if not root.exists():
        raise CalibrationError(f"蒙版目录不存在：{root}")
    if not root.is_dir():
        raise CalibrationError(f"蒙版路径不是目录：{root}")
    resolved: list[Path | None] = []
    for image_path in image_paths:
        found: Path | None = None
        for suffix in MASK_SUFFIXES:
            candidate = root / f"{image_path.stem}{suffix}"
            if candidate.is_file():
                found = candidate
                break
        resolved.append(found)
    return tuple(resolved)


def _coerce_image(value: ImageData | str | os.PathLike[str], context: str) -> ImageData:
    if isinstance(value, ImageData):
        return value
    if isinstance(value, (str, os.PathLike)):
        try:
            return load_image(value)
        except Exception as exc:
            raise CalibrationError(f"{context}读取失败：{value}（{exc}）") from exc
    raise TypeError(f"{context}必须是 ImageData 或图片路径，实际得到 {type(value).__name__}。")


def _coerce_mask(
    value: Mask | str | os.PathLike[str] | None,
    context: str,
) -> Mask | None:
    if value is None:
        return None
    if isinstance(value, Mask):
        return value
    if isinstance(value, (str, os.PathLike)):
        try:
            return MaskManager.load(value)
        except Exception as exc:
            raise CalibrationError(f"{context}读取失败：{value}（{exc}）") from exc
    raise TypeError(f"{context}必须是 Mask、蒙版路径或 None，实际得到 {type(value).__name__}。")


def _numeric_stats(values: Sequence[float]) -> dict[str, float]:
    array = np.asarray(values, dtype=np.float64)
    p10, p25, median, p75, p90 = (
        float(val) for val in np.percentile(array, [10.0, 25.0, 50.0, 75.0, 90.0])
    )
    return {
        "minimum": float(array.min()),
        "maximum": float(array.max()),
        "mean": float(array.mean()),
        "std": float(array.std(ddof=0)),
        "p10": p10,
        "p25": p25,
        "median": median,
        "p75": p75,
        "p90": p90,
    }


def calibrate_substyle(
    substyle_id: str,
    images: Sequence[ImageData | str | os.PathLike[str]],
    *,
    masks: Sequence[Mask | str | os.PathLike[str] | None] | None = None,
    max_side: int = DEFAULT_MAX_SIDE,
    source_note: str = "",
) -> SubstyleCalibration:
    """在本地参考图集上校准一个子风格的关键度量。

    Args:
        substyle_id: 子风格 ID。
        images: 参考图（``ImageData`` 或本地图片路径）；至少 1 张。
        masks: 与 ``images`` 等长的“应更清晰区域”蒙版（``Mask`` / 路径 / None）；
            缺失时相关 mask_* 度量不会校准，并产生警告。
        max_side: 分析长边上限（64–8192，默认 1024）；与后续检查必须一致。
        source_note: 来源 / 分组备注（不要写敏感路径）。

    Returns:
        校准结果；只包含参考集的描述统计与观测包络，不训练模型。

    Raises:
        SubstyleError: 子风格未知。
        TypeError: 输入类型不合法。
        CalibrationError: 参考集为空、加载失败、蒙版尺寸错误、没有可校准度量等。
    """
    spec = get_substyle(substyle_id)
    if isinstance(images, (str, bytes)) or not isinstance(images, Sequence):
        raise TypeError("images 必须是参考图序列（ImageData 或路径）。")
    image_list = list(images)
    if not image_list:
        raise CalibrationError("参考图集不能为空；至少需要 1 张本地参考图。")
    if masks is not None:
        if isinstance(masks, (str, bytes)) or not isinstance(masks, Sequence):
            raise TypeError("masks 必须是蒙版序列或 None。")
        mask_list = list(masks)
        if len(mask_list) != len(image_list):
            raise CalibrationError(
                f"masks 长度（{len(mask_list)}）必须与 images 长度（{len(image_list)}）一致。"
            )
    else:
        mask_list = [None] * len(image_list)
    if not isinstance(source_note, str):
        raise TypeError("source_note 必须是字符串。")
    analyzer = StyleProfileAnalyzer(max_side=max_side)

    values: dict[str, list[Any]] = {metric: [] for metric in spec.key_metrics}
    missing_counts: dict[str, int] = {metric: 0 for metric in spec.key_metrics}
    for index, (raw_image, raw_mask) in enumerate(zip(image_list, mask_list), start=1):
        image = _coerce_image(raw_image, f"第 {index} 张参考图")
        mask = _coerce_mask(raw_mask, f"第 {index} 张参考图的蒙版")
        try:
            profile = analyzer.analyze(image, mask)
        except Exception as exc:
            raise CalibrationError(
                f"第 {index} 张参考图的风格度量计算失败：{exc}"
            ) from exc
        metrics = profile.to_metrics()
        for metric in spec.key_metrics:
            value = metrics[metric]
            if value is None:
                missing_counts[metric] += 1
                continue
            kind = METRIC_INFO[metric].kind
            if kind == "bool":
                if not isinstance(value, bool):
                    raise CalibrationError(
                        f"第 {index} 张参考图的 {metric!r} 应为布尔值，实际为 {value!r}。"
                    )
                values[metric].append(value)
            else:
                if isinstance(value, bool) or not isinstance(value, (int, float)):
                    raise CalibrationError(
                        f"第 {index} 张参考图的 {metric!r} 应为数值，实际为 {value!r}。"
                    )
                number = float(value)
                if not math.isfinite(number):
                    raise CalibrationError(
                        f"第 {index} 张参考图的 {metric!r} 不是有限数值：{value!r}。"
                    )
                values[metric].append(number)

    calibrated: dict[str, MetricCalibration] = {}
    warnings: list[str] = []
    for metric in spec.key_metrics:
        info = METRIC_INFO[metric]
        observed = values[metric]
        missing_count = missing_counts[metric]
        if not observed:
            continue
        if info.kind == "bool":
            count = len(observed)
            true_count = sum(1 for item in observed if bool(item))
            true_fraction = true_count / count
            required_value: bool | None
            if true_count == count:
                required_value = True
            elif true_count == 0:
                required_value = False
            else:
                required_value = None
                warnings.append(
                    f"{metric} 在参考集中不一致（True 占比 {true_fraction:.2f}，n={count}）；"
                    "该布尔度量未形成约束，检查时会记为 unknown。"
                )
            calibrated[metric] = MetricCalibration(
                metric=metric,
                kind="bool",
                count=count,
                missing_count=missing_count,
                required_value=required_value,
                true_fraction=true_fraction,
            )
        else:
            stats = _numeric_stats(observed)
            calibrated[metric] = MetricCalibration(
                metric=metric,
                kind="numeric",
                count=len(observed),
                missing_count=missing_count,
                **stats,
            )

    if not calibrated:
        raise CalibrationError(
            f"子风格 {spec.id!r} 没有可校准的关键度量；请检查参考图与蒙版。"
        )

    if len(image_list) < 8:
        warnings.append(
            f"参考样本仅 {len(image_list)} 张；观测包络不稳定，建议每个子风格收集 8–20 张"
            "不同场景的本地参考图后再决定训练约束。"
        )
    if spec.required_masks and any(
        missing_counts[metric] > 0 for metric in spec.key_metrics
    ):
        warnings.append(
            f"子风格 {spec.id!r} 需要蒙版角色 {spec.required_masks!r}；有参考图缺少蒙版或"
            "对应度量，mask_* 指标可能未校准。请用 --mask-dir / masks 提供“应更清晰区域”蒙版。"
        )
    for metric in spec.key_metrics:
        item = calibrated.get(metric)
        if item is None:
            warnings.append(f"关键度量 {metric} 没有可用观测（可能全部缺少蒙版或无法计算），未校准。")
        elif item.missing_count > 0:
            warnings.append(
                f"关键度量 {metric} 有 {item.missing_count} 张参考图缺失（如缺少蒙版）；"
                f"包络只基于其余 {item.count} 张。"
            )

    calibration = SubstyleCalibration(
        substyle_id=spec.id,
        created_at=_utc_now(),
        source_count=len(image_list),
        source_note=source_note,
        analyzer_max_side=analyzer.max_side,
        metrics=calibrated,
        warnings=tuple(dict.fromkeys(warnings)),
        app_version=_current_version(),
    )
    return calibration


def calibrate_substyle_directory(
    substyle_id: str,
    image_directory: str | os.PathLike[str],
    *,
    mask_directory: str | os.PathLike[str] | None = None,
    max_side: int = DEFAULT_MAX_SIDE,
    source_note: str = "",
) -> SubstyleCalibration:
    """从本地参考图目录校准子风格。

    蒙版按同名主干解析：``mask_directory/<图片 stem>.png``（或 .tif / .tiff）。
    参考图与蒙版只读入内存，不写回、不上传、不记录路径到校准文件。
    """
    image_paths = collect_image_paths(image_directory)
    mask_paths = resolve_mask_paths(image_paths, mask_directory)
    return calibrate_substyle(
        substyle_id,
        image_paths,
        masks=mask_paths,
        max_side=max_side,
        source_note=source_note,
    )


def _evaluate_numeric_soft(
    item: MetricCalibration, number: float
) -> tuple[str, float]:
    assert item.minimum is not None and item.maximum is not None
    core_low = item.p25 if item.p25 is not None else item.minimum
    core_high = item.p75 if item.p75 is not None else item.maximum
    soft_low = item.p10 if item.p10 is not None else item.minimum
    soft_high = item.p90 if item.p90 is not None else item.maximum
    if core_low - _TOLERANCE <= number <= core_high + _TOLERANCE:
        return "core_iqr", 0.0
    distance = (core_low - number) if number < core_low else (number - core_high)
    iqr = max(0.0, core_high - core_low)
    soft_span = max(0.0, soft_high - soft_low)
    env_span = max(0.0, item.maximum - item.minimum)
    scale = max(iqr, soft_span * 0.5, env_span * 0.25, _DEVIATION_SCALE_FLOOR)
    deviation = float(max(0.0, distance) / scale)
    if soft_low - _TOLERANCE <= number <= soft_high + _TOLERANCE:
        return "soft_band", deviation
    return "outside", deviation


def _evaluate_constraint(
    item: MetricCalibration,
    observed: float | bool | None,
    *,
    role: str,
) -> ConstraintResult:
    if observed is None:
        return ConstraintResult(
            metric=item.metric,
            kind=item.kind,
            observed=None,
            status="unknown",
            minimum=item.minimum,
            maximum=item.maximum,
            p10=item.p10,
            p25=item.p25,
            p75=item.p75,
            p90=item.p90,
            required_value=item.required_value,
            reason="当前图像缺少该度量所需输入（例如蒙版）",
            role=role,
            soft_status="unknown",
            deviation_score=None,
        )
    if item.kind == "bool":
        required = item.required_value
        if required is None:
            return ConstraintResult(
                metric=item.metric,
                kind=item.kind,
                observed=bool(observed),
                status="unknown",
                required_value=None,
                reason="参考集中该布尔度量不一致，未形成约束",
                role=role,
                soft_status="unknown",
                deviation_score=None,
            )
        if not isinstance(observed, bool):
            return ConstraintResult(
                metric=item.metric,
                kind=item.kind,
                observed=observed,
                status="unknown",
                required_value=required,
                reason="观测值不是布尔值",
                role=role,
                soft_status="unknown",
                deviation_score=None,
            )
        passed = observed is required
        return ConstraintResult(
            metric=item.metric,
            kind=item.kind,
            observed=observed,
            status="pass" if passed else "fail",
            required_value=required,
            reason="" if passed else f"与参考值 {required} 不一致",
            role=role,
            soft_status="core_iqr" if passed else "outside",
            deviation_score=0.0 if passed else 1.0,
        )
    if not isinstance(observed, (int, float)) or isinstance(observed, bool):
        return ConstraintResult(
            metric=item.metric,
            kind=item.kind,
            observed=observed,
            status="unknown",
            minimum=item.minimum,
            maximum=item.maximum,
            p10=item.p10,
            p25=item.p25,
            p75=item.p75,
            p90=item.p90,
            reason="观测值不是数值",
            role=role,
            soft_status="unknown",
            deviation_score=None,
        )
    number = float(observed)
    assert item.minimum is not None and item.maximum is not None
    minimum = item.minimum
    maximum = item.maximum
    soft_status, deviation_score = _evaluate_numeric_soft(item, number)
    if number < minimum - _TOLERANCE:
        return ConstraintResult(
            metric=item.metric,
            kind=item.kind,
            observed=number,
            status="fail",
            minimum=minimum,
            maximum=maximum,
            p10=item.p10,
            p25=item.p25,
            p75=item.p75,
            p90=item.p90,
            reason=f"低于参考最小值 {minimum:.6g}",
            role=role,
            soft_status=soft_status,
            deviation_score=deviation_score,
        )
    if number > maximum + _TOLERANCE:
        return ConstraintResult(
            metric=item.metric,
            kind=item.kind,
            observed=number,
            status="fail",
            minimum=minimum,
            maximum=maximum,
            p10=item.p10,
            p25=item.p25,
            p75=item.p75,
            p90=item.p90,
            reason=f"高于参考最大值 {maximum:.6g}",
            role=role,
            soft_status=soft_status,
            deviation_score=deviation_score,
        )
    return ConstraintResult(
        metric=item.metric,
        kind=item.kind,
        observed=number,
        status="pass",
        minimum=minimum,
        maximum=maximum,
        p10=item.p10,
        p25=item.p25,
        p75=item.p75,
        p90=item.p90,
        role=role,
        soft_status=soft_status,
        deviation_score=deviation_score,
    )


def check_substyle(
    substyle_id: str,
    calibration: SubstyleCalibration,
    image: ImageData | str | os.PathLike[str],
    mask: Mask | str | os.PathLike[str] | None = None,
    *,
    analyzer: StyleProfileAnalyzer | None = None,
) -> SubstyleCheck:
    """检查一张候选成片是否落在子风格参考集的观测包络内。

    Args:
        substyle_id: 子风格 ID（必须与校准文件一致）。
        calibration: 已加载的校准结果。
        image: 候选成片（``ImageData`` 或路径）。
        mask: 可选的“应更清晰区域”蒙版；用于 clarity.mask_* 指标。
        analyzer: 可选分析器；若提供，``max_side`` 必须与校准一致。

    Returns:
        检查结果；``status`` 为 ``pass`` / ``fail`` / ``partial`` / ``unknown``。

    Raises:
        TypeError: 输入类型不合法。
        CalibrationError: 校准与子风格不匹配、分析器尺度不一致、加载或度量失败。
    """
    spec = get_substyle(substyle_id)
    if not isinstance(calibration, SubstyleCalibration):
        raise TypeError("calibration 必须是 SubstyleCalibration。")
    if calibration.substyle_id != spec.id:
        raise CalibrationError(
            f"校准文件属于子风格 {calibration.substyle_id!r}，与检查的 {spec.id!r} 不一致。"
        )
    if analyzer is not None:
        if not isinstance(analyzer, StyleProfileAnalyzer):
            raise TypeError("analyzer 必须是 StyleProfileAnalyzer 或 None。")
        if analyzer.max_side != calibration.analyzer_max_side:
            raise CalibrationError(
                f"分析器 max_side={analyzer.max_side} 与校准文件的 "
                f"{calibration.analyzer_max_side} 不一致；请使用相同分析尺度。"
            )
        active_analyzer = analyzer
    else:
        active_analyzer = StyleProfileAnalyzer(max_side=calibration.analyzer_max_side)

    loaded_image = _coerce_image(image, "候选成片")
    loaded_mask = _coerce_mask(mask, "候选成片蒙版")
    try:
        profile = active_analyzer.analyze(loaded_image, loaded_mask)
    except Exception as exc:
        raise CalibrationError(f"候选成片的风格度量计算失败：{exc}") from exc
    metrics = profile.to_metrics()
    results: list[ConstraintResult] = []
    for metric in spec.key_metrics:
        info = METRIC_INFO[metric]
        role = spec.metric_role(metric)
        observed = metrics[metric]
        calibrated_item = calibration.metrics.get(metric)
        if calibrated_item is None:
            results.append(
                ConstraintResult(
                    metric=metric,
                    kind=info.kind,
                    observed=observed,
                    status="unknown",
                    reason="该度量未在参考集中校准（参考集缺少蒙版或该度量不可用）",
                    role=role,
                    soft_status="unknown",
                    deviation_score=None,
                )
            )
            continue
        results.append(_evaluate_constraint(calibrated_item, observed, role=role))

    failed = sum(1 for item in results if item.status == "fail")
    unknown = sum(1 for item in results if item.status == "unknown")
    passed = sum(1 for item in results if item.status == "pass")
    status = _aggregate_status(passed, failed, unknown)
    return SubstyleCheck(
        substyle_id=spec.id,
        status=status,
        results=tuple(results),
        profile=profile,
        calibration_created_at=calibration.created_at,
        calibration_source_count=calibration.source_count,
        calibration_coverage=calibration.coverage_status,
    )


def load_calibration(path: str | os.PathLike[str]) -> SubstyleCalibration:
    """便捷函数：从 JSON 文件加载校准结果。"""
    return SubstyleCalibration.load(path)


def save_calibration(calibration: SubstyleCalibration, path: str | os.PathLike[str]) -> Path:
    """便捷函数：保存校准结果。"""
    if not isinstance(calibration, SubstyleCalibration):
        raise TypeError("calibration 必须是 SubstyleCalibration。")
    return calibration.save(path)


__all__ = [
    "CALIBRATION_SCHEMA_VERSION",
    "IMAGE_SUFFIXES",
    "MASK_SUFFIXES",
    "SOFT_STATUSES",
    "SUPPORTED_CALIBRATION_SCHEMA_VERSIONS",
    "ConstraintResult",
    "MetricCalibration",
    "SubstyleCalibration",
    "SubstyleCheck",
    "TierSummary",
    "calibrate_substyle",
    "calibrate_substyle_directory",
    "check_substyle",
    "collect_image_paths",
    "load_calibration",
    "resolve_mask_paths",
    "save_calibration",
]
