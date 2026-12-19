"""未来模型训练所需的统一数据格式（当前只做数据记录，不做训练）。

一条 :class:`TrainingSample` 记录一次完整、可复现的照片后期编辑以及可选的人工
反馈，包括：

* 原始图片文件引用（相对路径 + SHA-256 + 尺寸 + 格式）；
* 成片图片文件引用；
* 按顺序排列的完整编辑节点（调整类型、参数、启停状态、是否使用蒙版）；
* 每个被使用蒙版的 16 位 PNG 文件引用与元数据；
* 对原图的分析快照（JSON 对象，可包含 ``AnalysisProvider`` 的模型输出）；
* 用户反馈：1-5 星评分、标签、文字备注；
* 数据集划分标记：``unspecified`` / ``train`` / ``validation`` / ``test``。

设计目标是让未来的训练脚本能直接读取原图、成片、编辑参数（监督信号）、蒙版
（分割监督）和反馈（审美 / 偏好监督），同时不绑定具体模型框架。真正写入数据集
由 :class:`ai_photography.training.dataset.TrainingDataset` 负责。
"""

from __future__ import annotations

import copy
import json
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any

SCHEMA_VERSION = "1.1"
SUPPORTED_SCHEMA_VERSIONS: tuple[str, ...] = ("1.0", SCHEMA_VERSION)
SPLITS: tuple[str, ...] = ("unspecified", "train", "validation", "test")
MASK_SUBJECT_ROLES: tuple[str, ...] = (
    "sky",
    "plant",
    "building",
    "foreground",
    "person",
    "defined_region",
    "background",
    "subject",
    "custom",
)
MASK_SOURCE_TYPES: tuple[str, ...] = ("human", "model", "heuristic")

_SAMPLE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
_SHA256_PATTERN = re.compile(r"^[0-9a-f]{64}$")


class TrainingDataError(ValueError):
    """训练样本数据结构不合法或数据集读写失败。"""


def _require_mapping(value: Any, context: str) -> Mapping[str, Any]:
    if not isinstance(value, Mapping):
        raise TrainingDataError(f"{context} 必须是映射对象，实际得到 {type(value).__name__}。")
    return value


def _require_sequence(value: Any, context: str) -> Sequence[Any]:
    if isinstance(value, (str, bytes)) or not isinstance(value, Sequence):
        raise TrainingDataError(f"{context} 必须是序列，实际得到 {type(value).__name__}。")
    return value


def _required(data: Mapping[str, Any], key: str, context: str) -> Any:
    if key not in data:
        raise TrainingDataError(f"{context} 缺少必需字段 {key!r}。")
    return data[key]


def _require_nonempty_str(value: Any, name: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise TrainingDataError(f"{name} 必须是非空字符串。")
    return value


def _require_positive_int(value: Any, name: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value <= 0:
        raise TrainingDataError(f"{name} 必须是正整数，实际得到 {value!r}。")
    return value


def _validate_sha256(value: Any, name: str) -> str:
    if not isinstance(value, str) or not _SHA256_PATTERN.fullmatch(value):
        raise TrainingDataError(f"{name} 必须是 64 位小写十六进制 SHA-256 字符串。")
    return value


def _validate_relative_path(value: Any, name: str) -> str:
    path = _require_nonempty_str(value, name)
    if "\\" in path:
        raise TrainingDataError(f"{name} 必须使用 '/' 分隔的相对路径，实际得到 {path!r}。")
    posix = PurePosixPath(path)
    if posix.is_absolute() or ".." in posix.parts:
        raise TrainingDataError(f"{name} 必须是数据集内的相对路径，不能是绝对路径或包含 '..'：{path!r}。")
    return path


def _normalize_json_object(value: Any, name: str) -> dict[str, Any]:
    """校验为可严格 JSON 序列化的对象，并返回深拷贝的普通 Python 结构。"""
    if not isinstance(value, Mapping):
        raise TrainingDataError(f"{name} 必须是映射对象（JSON object）。")
    try:
        normalized = json.loads(
            json.dumps(dict(value), ensure_ascii=False, allow_nan=False)
        )
    except (TypeError, ValueError) as exc:
        raise TrainingDataError(
            f"{name} 必须可 JSON 序列化且不包含 NaN / 无穷大：{exc}"
        ) from exc
    if not isinstance(normalized, dict):
        raise TrainingDataError(f"{name} 序列化后必须是 JSON 对象。")
    return normalized


@dataclass(frozen=True)
class ArtifactRef:
    """数据集内某个图像文件的引用（路径相对于数据集根目录）。"""

    path: str
    sha256: str
    width: int
    height: int
    format: str

    def __post_init__(self) -> None:
        _validate_relative_path(self.path, "ArtifactRef.path")
        _validate_sha256(self.sha256, "ArtifactRef.sha256")
        _require_positive_int(self.width, "ArtifactRef.width")
        _require_positive_int(self.height, "ArtifactRef.height")
        _require_nonempty_str(self.format, "ArtifactRef.format")

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "sha256": self.sha256,
            "width": self.width,
            "height": self.height,
            "format": self.format,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "ArtifactRef":
        context = "ArtifactRef"
        mapping = _require_mapping(data, context)
        return cls(
            path=_required(mapping, "path", context),
            sha256=_required(mapping, "sha256", context),
            width=_required(mapping, "width", context),
            height=_required(mapping, "height", context),
            format=_required(mapping, "format", context),
        )


@dataclass(frozen=True)
class MaskAsset:
    """数据集内某个蒙版文件（16 位灰度 PNG）的引用与元数据。"""

    path: str
    sha256: str
    name: str
    width: int
    height: int
    coverage: float
    subject_role: str | None = None
    source_type: str | None = None

    def __post_init__(self) -> None:
        _validate_relative_path(self.path, "MaskAsset.path")
        _validate_sha256(self.sha256, "MaskAsset.sha256")
        if not isinstance(self.name, str):
            raise TrainingDataError("MaskAsset.name 必须是字符串。")
        _require_positive_int(self.width, "MaskAsset.width")
        _require_positive_int(self.height, "MaskAsset.height")
        if isinstance(self.coverage, bool) or not isinstance(self.coverage, (int, float)):
            raise TrainingDataError("MaskAsset.coverage 必须是 [0,1] 之间的数值。")
        coverage = float(self.coverage)
        if not 0.0 <= coverage <= 1.0:
            raise TrainingDataError("MaskAsset.coverage 必须在 [0,1] 范围内。")
        object.__setattr__(self, "coverage", coverage)
        if self.subject_role is not None and self.subject_role not in MASK_SUBJECT_ROLES:
            raise TrainingDataError(
                f"MaskAsset.subject_role 必须是 {MASK_SUBJECT_ROLES!r} 之一或 None，"
                f"实际得到 {self.subject_role!r}。"
            )
        if self.source_type is not None and self.source_type not in MASK_SOURCE_TYPES:
            raise TrainingDataError(
                f"MaskAsset.source_type 必须是 {MASK_SOURCE_TYPES!r} 之一或 None，"
                f"实际得到 {self.source_type!r}。"
            )

    def to_dict(self) -> dict[str, Any]:
        return {
            "path": self.path,
            "sha256": self.sha256,
            "name": self.name,
            "width": self.width,
            "height": self.height,
            "coverage": self.coverage,
            "subject_role": self.subject_role,
            "source_type": self.source_type,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "MaskAsset":
        context = "MaskAsset"
        mapping = _require_mapping(data, context)
        return cls(
            path=_required(mapping, "path", context),
            sha256=_required(mapping, "sha256", context),
            name=_required(mapping, "name", context),
            width=_required(mapping, "width", context),
            height=_required(mapping, "height", context),
            coverage=_required(mapping, "coverage", context),
            subject_role=mapping.get("subject_role"),
            source_type=mapping.get("source_type"),
        )


@dataclass(frozen=True)
class TrainingNode:
    """一个编辑节点（调整或效果的监督信号）。"""

    type: str
    params: dict[str, Any] = field(default_factory=dict)
    enabled: bool = True
    mask: str | None = None

    def __post_init__(self) -> None:
        _require_nonempty_str(self.type, "TrainingNode.type")
        if not isinstance(self.enabled, bool):
            raise TrainingDataError("TrainingNode.enabled 必须是 bool。")
        if self.mask is not None:
            _validate_relative_path(self.mask, "TrainingNode.mask")
        object.__setattr__(self, "params", _normalize_json_object(self.params, "TrainingNode.params"))

    def to_dict(self) -> dict[str, Any]:
        return {
            "adjustment": {"type": self.type, "params": copy.deepcopy(self.params)},
            "enabled": self.enabled,
            "mask": self.mask,
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "TrainingNode":
        context = "TrainingNode"
        mapping = _require_mapping(data, context)
        adjustment = _require_mapping(_required(mapping, "adjustment", context), "TrainingNode.adjustment")
        adjustment_type = _require_nonempty_str(
            _required(adjustment, "type", "TrainingNode.adjustment"), "TrainingNode.type"
        )
        params = _required(adjustment, "params", "TrainingNode.adjustment")
        if not isinstance(params, Mapping):
            raise TrainingDataError("TrainingNode.params 必须是映射对象。")
        return cls(
            type=adjustment_type,
            params=dict(params),
            enabled=mapping.get("enabled", True),
            mask=mapping.get("mask"),
        )


@dataclass(frozen=True)
class Feedback:
    """用户 / 专家反馈，可用于审美评分或偏好训练。"""

    rating: int | None = None
    tags: tuple[str, ...] = ()
    notes: str = ""

    def __post_init__(self) -> None:
        if self.rating is not None:
            if isinstance(self.rating, bool) or not isinstance(self.rating, int):
                raise TrainingDataError("Feedback.rating 必须是 1-5 的整数或 None。")
            if not 1 <= self.rating <= 5:
                raise TrainingDataError("Feedback.rating 必须在 1-5 之间。")
        if isinstance(self.tags, (str, bytes)):
            raise TrainingDataError("Feedback.tags 必须是字符串序列。")
        try:
            tags = tuple(self.tags)
        except TypeError as exc:
            raise TrainingDataError("Feedback.tags 必须是字符串序列。") from exc
        for tag in tags:
            if not isinstance(tag, str) or not tag.strip():
                raise TrainingDataError("Feedback.tags 中的每一项都必须是非空字符串。")
        object.__setattr__(self, "tags", tags)
        if not isinstance(self.notes, str):
            raise TrainingDataError("Feedback.notes 必须是字符串。")

    def to_dict(self) -> dict[str, Any]:
        return {"rating": self.rating, "tags": list(self.tags), "notes": self.notes}

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "Feedback":
        mapping = _require_mapping(data, "Feedback")
        tags = mapping.get("tags", [])
        if not isinstance(tags, Sequence) or isinstance(tags, (str, bytes)):
            raise TrainingDataError("Feedback.tags 必须是字符串序列。")
        return cls(
            rating=mapping.get("rating"),
            tags=tuple(tags),
            notes=mapping.get("notes", ""),
        )


@dataclass(frozen=True)
class TrainingSample:
    """统一训练样本记录（不可变）。

    记录本身不包含像素；原图、成片、蒙版以相对路径 + SHA-256 引用数据集内的
    文件。使用 ``TrainingDataset.add_sample`` 可以自动写出所有文件并生成该记录。
    """

    sample_id: str
    created_at: str
    app_version: str
    source: ArtifactRef
    result: ArtifactRef
    nodes: tuple[TrainingNode, ...]
    masks: tuple[MaskAsset, ...]
    analysis: dict[str, Any] | None
    feedback: Feedback
    split: str = "unspecified"
    schema_version: str = SCHEMA_VERSION
    substyle_id: str | None = None
    style_profile: dict[str, Any] | None = None
    comparison_group_id: str | None = None
    candidate_rank: int | None = None

    def __post_init__(self) -> None:
        if not isinstance(self.sample_id, str) or not _SAMPLE_ID_PATTERN.fullmatch(self.sample_id):
            raise TrainingDataError(
                "sample_id 必须匹配 [A-Za-z0-9][A-Za-z0-9._-]{0,63}（用于安全地生成文件名）。"
            )
        _require_nonempty_str(self.created_at, "TrainingSample.created_at")
        _require_nonempty_str(self.app_version, "TrainingSample.app_version")
        if self.schema_version not in SUPPORTED_SCHEMA_VERSIONS:
            raise TrainingDataError(
                f"不支持的训练样本 schema_version {self.schema_version!r}；"
                f"当前支持 {SUPPORTED_SCHEMA_VERSIONS!r}。"
            )
        if self.split not in SPLITS:
            raise TrainingDataError(f"split 必须是 {SPLITS!r} 之一，实际得到 {self.split!r}。")
        if not isinstance(self.source, ArtifactRef) or not isinstance(self.result, ArtifactRef):
            raise TrainingDataError("source 与 result 必须是 ArtifactRef。")
        if not isinstance(self.feedback, Feedback):
            raise TrainingDataError("feedback 必须是 Feedback。")

        if isinstance(self.nodes, (str, bytes)):
            raise TrainingDataError("nodes 必须是 TrainingNode 序列。")
        nodes = tuple(self.nodes)
        if any(not isinstance(node, TrainingNode) for node in nodes):
            raise TrainingDataError("nodes 中每个元素都必须是 TrainingNode。")
        object.__setattr__(self, "nodes", nodes)

        if isinstance(self.masks, (str, bytes)):
            raise TrainingDataError("masks 必须是 MaskAsset 序列。")
        masks = tuple(self.masks)
        if any(not isinstance(mask, MaskAsset) for mask in masks):
            raise TrainingDataError("masks 中每个元素都必须是 MaskAsset。")
        mask_paths = [mask.path for mask in masks]
        if len(set(mask_paths)) != len(mask_paths):
            raise TrainingDataError("masks 中存在重复的文件路径。")
        known_masks = set(mask_paths)
        for node in nodes:
            if node.mask is not None and node.mask not in known_masks:
                raise TrainingDataError(
                    f"节点引用了 masks 列表中不存在的蒙版文件：{node.mask!r}。"
                )
        object.__setattr__(self, "masks", masks)

        if self.analysis is not None:
            object.__setattr__(
                self, "analysis", _normalize_json_object(self.analysis, "TrainingSample.analysis")
            )
        if self.substyle_id is not None:
            _require_nonempty_str(self.substyle_id, "TrainingSample.substyle_id")
        if self.style_profile is not None:
            object.__setattr__(
                self,
                "style_profile",
                _normalize_json_object(self.style_profile, "TrainingSample.style_profile"),
            )
        if self.comparison_group_id is not None:
            if not isinstance(self.comparison_group_id, str) or not _SAMPLE_ID_PATTERN.fullmatch(
                self.comparison_group_id
            ):
                raise TrainingDataError(
                    "comparison_group_id 必须匹配 [A-Za-z0-9][A-Za-z0-9._-]{0,63}。"
                )
        if self.candidate_rank is not None:
            _require_positive_int(self.candidate_rank, "TrainingSample.candidate_rank")

    def to_dict(self) -> dict[str, Any]:
        """转换为可严格 JSON 序列化的字典。"""
        return {
            "schema_version": self.schema_version,
            "sample_id": self.sample_id,
            "created_at": self.created_at,
            "app_version": self.app_version,
            "split": self.split,
            "substyle_id": self.substyle_id,
            "comparison_group_id": self.comparison_group_id,
            "candidate_rank": self.candidate_rank,
            "source": self.source.to_dict(),
            "result": self.result.to_dict(),
            "analysis": copy.deepcopy(self.analysis),
            "style_profile": copy.deepcopy(self.style_profile),
            "masks": [mask.to_dict() for mask in self.masks],
            "nodes": [node.to_dict() for node in self.nodes],
            "feedback": self.feedback.to_dict(),
        }

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> "TrainingSample":
        """从 :meth:`to_dict` 产生的字典恢复训练样本（向后兼容 1.0 与 1.1）。"""
        context = "TrainingSample"
        mapping = _require_mapping(data, context)
        schema_version = _required(mapping, "schema_version", context)
        if schema_version not in SUPPORTED_SCHEMA_VERSIONS:
            raise TrainingDataError(
                f"不支持的训练样本 schema_version {schema_version!r}；"
                f"当前支持 {SUPPORTED_SCHEMA_VERSIONS!r}。"
            )
        raw_masks = _require_sequence(_required(mapping, "masks", context), "TrainingSample.masks")
        raw_nodes = _require_sequence(_required(mapping, "nodes", context), "TrainingSample.nodes")
        raw_analysis = mapping.get("analysis")
        analysis: dict[str, Any] | None = None
        if raw_analysis is not None:
            analysis = _normalize_json_object(raw_analysis, "TrainingSample.analysis")
        raw_profile = mapping.get("style_profile")
        style_profile: dict[str, Any] | None = None
        if raw_profile is not None:
            style_profile = _normalize_json_object(raw_profile, "TrainingSample.style_profile")
        return cls(
            sample_id=_required(mapping, "sample_id", context),
            created_at=_required(mapping, "created_at", context),
            app_version=_required(mapping, "app_version", context),
            source=ArtifactRef.from_dict(_required(mapping, "source", context)),
            result=ArtifactRef.from_dict(_required(mapping, "result", context)),
            nodes=tuple(TrainingNode.from_dict(item) for item in raw_nodes),
            masks=tuple(MaskAsset.from_dict(item) for item in raw_masks),
            analysis=analysis,
            feedback=Feedback.from_dict(_required(mapping, "feedback", context)),
            split=mapping.get("split", "unspecified"),
            schema_version=schema_version,
            substyle_id=mapping.get("substyle_id"),
            style_profile=style_profile,
            comparison_group_id=mapping.get("comparison_group_id"),
            candidate_rank=mapping.get("candidate_rank"),
        )
