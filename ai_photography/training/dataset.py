"""训练数据集记录器：把一次完整编辑保存为可复现的训练样本。

目录结构::

    <dataset_root>/
        samples.jsonl                 # 每行一个 TrainingSample JSON
        originals/<sample_id>.<ext>   # 原始图片（存在源文件时原样复制，否则保存为 PNG）
        results/<sample_id>.png       # 当前编辑渲染的成片（无损 PNG）
        masks/<sample_id>__00.png     # 本次编辑用到的蒙版（16 位灰度 PNG，同内容去重）

当前阶段**只记录数据，不训练模型**。未来训练脚本可以读取 ``samples.jsonl`` 与
这些文件，用节点参数、蒙版、评分 / 标签等作为监督信号。数据集记录器不调用任何
生成式模型，也不会修改原始照片。
"""

from __future__ import annotations

import hashlib
import json
import os
import re
from collections.abc import Iterator, Mapping, Sequence
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

import numpy as np

from ..analysis.image_analyzer import ImageAnalysis, ImageAnalyzer
from ..core.editor import Editor
from ..core.image import ImageData, save_image
from ..masks.base import Mask
from ..masks.mask_manager import MaskManager
from ..substyles.profile import StyleProfile, analyze_style_profile
from .schema import (
    MASK_SUBJECT_ROLES,
    SCHEMA_VERSION,
    SPLITS,
    ArtifactRef,
    Feedback,
    MaskAsset,
    TrainingDataError,
    TrainingNode,
    TrainingSample,
)

_SAMPLE_ID_PATTERN = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$")
# 与 load_image 支持的原始格式一致的复制白名单；其他来源回退为无损 PNG。
_COPYABLE_SOURCE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".tif", ".tiff", ".bmp", ".webp"})


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _mask_content_digest(mask: Mask) -> str:
    digest = hashlib.sha256()
    digest.update(f"{mask.width}x{mask.height}:".encode("ascii"))
    digest.update(mask.weights.tobytes())
    return digest.hexdigest()


def _write_bytes_atomic(path: Path, payload: bytes) -> None:
    temporary = path.with_name(f".{path.name}.{uuid4().hex}.tmp")
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary.write_bytes(payload)
        os.replace(temporary, path)
    except OSError as exc:
        raise TrainingDataError(f"写入数据集文件失败：{path}（{exc}）") from exc
    finally:
        if temporary.exists():
            try:
                temporary.unlink()
            except OSError:
                pass


def _infer_mask_metadata(mask_name: str) -> tuple[str | None, str | None]:
    normalized = mask_name.strip().lower()
    if normalized.startswith("auto_"):
        candidate = normalized[5:]
        role = candidate if candidate in MASK_SUBJECT_ROLES else "custom"
        return role, "heuristic"
    if normalized.startswith("external_"):
        candidate = normalized[9:]
        role = candidate if candidate in MASK_SUBJECT_ROLES else "custom"
        return role, "model"
    if normalized in MASK_SUBJECT_ROLES:
        return normalized, None
    return None, None


def _source_pixel_signature(image: ImageData) -> bytes:
    quantized = np.rint(np.clip(image.pixels, 0.0, 1.0) * 255.0).astype(np.uint8)
    digest = hashlib.sha256()
    digest.update(f"{image.width}x{image.height}:".encode("ascii"))
    digest.update(quantized.tobytes())
    return digest.digest()


def _normalize_style_profile_payload(
    style_profile: StyleProfile | Mapping[str, Any] | None,
    rendered: ImageData,
    include_style_profile: bool,
) -> dict[str, Any] | None:
    if style_profile is None:
        if include_style_profile:
            return analyze_style_profile(rendered).to_dict()
        return None
    if isinstance(style_profile, StyleProfile):
        return style_profile.to_dict()
    if isinstance(style_profile, Mapping):
        try:
            normalized = json.loads(
                json.dumps(dict(style_profile), ensure_ascii=False, allow_nan=False)
            )
        except (TypeError, ValueError) as exc:
            raise TrainingDataError(
                f"style_profile 必须可 JSON 序列化且不包含 NaN / 无穷大：{exc}"
            ) from exc
        if not isinstance(normalized, dict):
            raise TrainingDataError("style_profile 必须序列化为 JSON 对象。")
        return normalized
    raise TypeError("style_profile 必须是 StyleProfile、映射或 None。")


class TrainingDataset:
    """本地 JSONL 训练数据集记录器（当前阶段不做训练）。

    Args:
        root: 数据集根目录；不存在时自动创建。
        analyzer: 写入样本时默认使用的分析器（可注入带 ``AnalysisProvider`` 的
            ``ImageAnalyzer`` 以记录未来模型的输出）；默认使用内置基础分析器。
    """

    SAMPLES_FILENAME = "samples.jsonl"

    def __init__(self, root: str | os.PathLike[str], *, analyzer: ImageAnalyzer | None = None) -> None:
        self._root = Path(root)
        if self._root.exists() and not self._root.is_dir():
            raise TrainingDataError(f"数据集根路径不是目录：{self._root}")
        try:
            self._root.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            raise TrainingDataError(f"无法创建数据集目录：{self._root}（{exc}）") from exc
        self._samples_path = self._root / self.SAMPLES_FILENAME
        if analyzer is not None and not isinstance(analyzer, ImageAnalyzer):
            raise TypeError("analyzer 必须是 ImageAnalyzer 或 None。")
        self._analyzer = analyzer if analyzer is not None else ImageAnalyzer()
        self._existing_ids: set[str] = set()
        if self._samples_path.exists():
            self._existing_ids = {sample.sample_id for sample in self.iter_samples()}

    @property
    def root(self) -> Path:
        """数据集根目录。"""
        return self._root

    @property
    def samples_path(self) -> Path:
        """JSONL 索引文件路径。"""
        return self._samples_path

    def iter_samples(self) -> Iterator[TrainingSample]:
        """逐行读取并校验 ``samples.jsonl``；文件不存在时产生空迭代。"""
        if not self._samples_path.exists():
            return
        try:
            handle = self._samples_path.open("r", encoding="utf-8")
        except OSError as exc:
            raise TrainingDataError(f"无法读取训练索引：{self._samples_path}（{exc}）") from exc
        with handle:
            for line_number, line in enumerate(handle, start=1):
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    payload = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    raise TrainingDataError(
                        f"{self._samples_path} 第 {line_number} 行不是合法 JSON：{exc}"
                    ) from exc
                try:
                    yield TrainingSample.from_dict(payload)
                except TrainingDataError as exc:
                    raise TrainingDataError(
                        f"{self._samples_path} 第 {line_number} 行训练样本无效：{exc}"
                    ) from exc

    def add_sample(
        self,
        editor: Editor,
        *,
        feedback: Feedback | None = None,
        analysis: ImageAnalysis | Mapping[str, Any] | None = None,
        split: str = "unspecified",
        sample_id: str | None = None,
        substyle_id: str | None = None,
        style_profile: StyleProfile | Mapping[str, Any] | None = None,
        include_style_profile: bool = False,
        comparison_group_id: str | None = None,
        candidate_rank: int | None = None,
        mask_metadata: Mapping[str, tuple[str | None, str | None]] | None = None,
    ) -> TrainingSample:
        """把编辑器当前状态保存为一个训练样本并追加到 JSONL 索引。"""
        if not isinstance(editor, Editor):
            raise TypeError("editor 必须是 Editor。")
        if feedback is not None and not isinstance(feedback, Feedback):
            raise TypeError("feedback 必须是 Feedback 或 None。")
        if not isinstance(include_style_profile, bool):
            raise TypeError("include_style_profile 必须是 bool。")
        if split not in SPLITS:
            raise TrainingDataError(f"split 必须是 {SPLITS!r} 之一，实际得到 {split!r}。")

        if sample_id is None:
            while True:
                candidate = uuid4().hex[:16]
                if candidate not in self._existing_ids:
                    sample_id = candidate
                    break
        else:
            if not isinstance(sample_id, str) or not _SAMPLE_ID_PATTERN.fullmatch(sample_id):
                raise TrainingDataError(
                    "sample_id 必须匹配 [A-Za-z0-9][A-Za-z0-9._-]{0,63}（用于安全地生成文件名）。"
                )
            if sample_id in self._existing_ids:
                raise TrainingDataError(f"sample_id {sample_id!r} 已存在于该数据集中。")

        sample_feedback = feedback if feedback is not None else Feedback()
        if analysis is None:
            analysis_payload: dict[str, Any] = self._analyzer.analyze(editor.original).to_dict()
        elif isinstance(analysis, ImageAnalysis):
            analysis_payload = analysis.to_dict()
        elif isinstance(analysis, Mapping):
            try:
                normalized = json.loads(
                    json.dumps(dict(analysis), ensure_ascii=False, allow_nan=False)
                )
            except (TypeError, ValueError) as exc:
                raise TrainingDataError(
                    f"analysis 必须可 JSON 序列化且不包含 NaN / 无穷大：{exc}"
                ) from exc
            if not isinstance(normalized, dict):
                raise TrainingDataError("analysis 必须序列化为 JSON 对象。")
            analysis_payload = normalized
        else:
            raise TypeError("analysis 必须是 ImageAnalysis、映射或 None。")

        serialized_nodes: list[tuple[Any, dict[str, Any]]] = []
        for node in editor.nodes:
            try:
                serialized = node.adjustment.to_dict()
            except Exception as exc:
                raise TrainingDataError(
                    f"节点 {node.id} 的调整无法序列化：{exc}"
                ) from exc
            serialized_nodes.append((node, serialized))

        result_relative = f"results/{sample_id}.png"
        result_path = self._root / result_relative
        if result_path.exists():
            raise TrainingDataError(
                f"样本产物已存在（可能是未写入索引的遗留文件）：{result_path}。请更换 sample_id。"
            )
        rendered = editor.render()
        profile_payload = _normalize_style_profile_payload(
            style_profile, rendered, include_style_profile
        )
        save_image(rendered, result_path)
        result_ref = ArtifactRef(
            path=result_relative,
            sha256=_sha256_file(result_path),
            width=rendered.width,
            height=rendered.height,
            format="png",
        )

        source_ref = self._write_source(editor.original, sample_id)
        nodes, masks = self._write_nodes_and_masks(
            editor, sample_id, serialized_nodes, mask_metadata=mask_metadata
        )

        from .. import __version__

        sample = TrainingSample(
            sample_id=sample_id,
            created_at=datetime.now(timezone.utc).isoformat(timespec="seconds"),
            app_version=__version__,
            source=source_ref,
            result=result_ref,
            nodes=nodes,
            masks=masks,
            analysis=analysis_payload,
            feedback=sample_feedback,
            split=split,
            schema_version=SCHEMA_VERSION,
            substyle_id=substyle_id,
            style_profile=profile_payload,
            comparison_group_id=comparison_group_id,
            candidate_rank=candidate_rank,
        )

        line = json.dumps(sample.to_dict(), ensure_ascii=False, allow_nan=False)
        try:
            with self._samples_path.open("a", encoding="utf-8", newline="\n") as handle:
                handle.write(line + "\n")
                handle.flush()
                os.fsync(handle.fileno())
        except OSError as exc:
            raise TrainingDataError(
                f"无法追加训练索引 {self._samples_path}：{exc}"
            ) from exc
        self._existing_ids.add(sample_id)
        return sample

    def add_comparison_group(
        self,
        candidates: Sequence[Editor],
        *,
        ranks: Sequence[int] | None = None,
        feedbacks: Sequence[Feedback | None] | None = None,
        substyle_ids: Sequence[str | None] | None = None,
        substyle_id: str | None = None,
        split: str = "unspecified",
        comparison_group_id: str | None = None,
        include_style_profile: bool = True,
        mask_metadata: Mapping[str, tuple[str | None, str | None]] | None = None,
    ) -> tuple[TrainingSample, ...]:
        """将同一原图的多个候选编辑方案记录为一个成对 / 排序对比组（供审美排序模型训练）。"""
        if isinstance(candidates, (str, bytes)) or not isinstance(candidates, Sequence):
            raise TypeError("candidates 必须是 Editor 序列。")
        candidate_list = list(candidates)
        if len(candidate_list) < 2:
            raise TrainingDataError("成对对比组至少需要 2 个候选 Editor。")
        for editor in candidate_list:
            if not isinstance(editor, Editor):
                raise TypeError("candidates 中的每一项都必须是 Editor。")

        baseline_sig = _source_pixel_signature(candidate_list[0].original)
        for index, editor in enumerate(candidate_list[1:], start=2):
            if _source_pixel_signature(editor.original) != baseline_sig:
                raise TrainingDataError(
                    f"第 {index} 个候选方案的原图与首个候选方案不一致；"
                    "同一 comparison_group_id 只能包含同一张原始照片的不同候选方案。"
                )

        if ranks is None:
            resolved_ranks = list(range(1, len(candidate_list) + 1))
        else:
            resolved_ranks = list(ranks)
            if len(resolved_ranks) != len(candidate_list):
                raise TrainingDataError("ranks 长度必须与 candidates 一致。")

        if feedbacks is None:
            resolved_feedbacks: list[Feedback | None] = [None] * len(candidate_list)
        else:
            resolved_feedbacks = list(feedbacks)
            if len(resolved_feedbacks) != len(candidate_list):
                raise TrainingDataError("feedbacks 长度必须与 candidates 一致。")

        if substyle_ids is None:
            resolved_substyles: list[str | None] = [substyle_id] * len(candidate_list)
        else:
            resolved_substyles = list(substyle_ids)
            if len(resolved_substyles) != len(candidate_list):
                raise TrainingDataError("substyle_ids 长度必须与 candidates 一致。")

        group_id = (
            comparison_group_id
            if comparison_group_id is not None
            else f"cmp_{uuid4().hex[:12]}"
        )
        recorded: list[TrainingSample] = []
        for editor, rank, fb, item_substyle in zip(
            candidate_list, resolved_ranks, resolved_feedbacks, resolved_substyles
        ):
            recorded.append(
                self.add_sample(
                    editor,
                    feedback=fb,
                    split=split,
                    substyle_id=item_substyle,
                    include_style_profile=include_style_profile,
                    comparison_group_id=group_id,
                    candidate_rank=rank,
                    mask_metadata=mask_metadata,
                )
            )
        return tuple(recorded)

    # ------------------------------------------------------------------
    # 内部辅助
    # ------------------------------------------------------------------
    def _write_source(self, original: ImageData, sample_id: str) -> ArtifactRef:
        source_path = Path(original.source_path) if original.source_path else None
        if source_path is not None and source_path.is_file():
            suffix = source_path.suffix.lower()
            if suffix in _COPYABLE_SOURCE_SUFFIXES:
                try:
                    payload = source_path.read_bytes()
                except OSError as exc:
                    raise TrainingDataError(f"无法读取原始图片：{source_path}（{exc}）") from exc
                relative = f"originals/{sample_id}{suffix}"
                target = self._root / relative
                if target.exists():
                    raise TrainingDataError(
                        f"原始图片产物已存在（可能是未写入索引的遗留文件）：{target}。请更换 sample_id。"
                    )
                _write_bytes_atomic(target, payload)
                return ArtifactRef(
                    path=relative,
                    sha256=hashlib.sha256(payload).hexdigest(),
                    width=original.width,
                    height=original.height,
                    format=suffix.lstrip("."),
                )

        relative = f"originals/{sample_id}.png"
        target = self._root / relative
        if target.exists():
            raise TrainingDataError(
                f"原始图片产物已存在（可能是未写入索引的遗留文件）：{target}。请更换 sample_id。"
            )
        save_image(original, target)
        return ArtifactRef(
            path=relative,
            sha256=_sha256_file(target),
            width=original.width,
            height=original.height,
            format="png",
        )

    def _write_nodes_and_masks(
        self,
        editor: Editor,
        sample_id: str,
        serialized_nodes: list[tuple[Any, dict[str, Any]]],
        *,
        mask_metadata: Mapping[str, tuple[str | None, str | None]] | None = None,
    ) -> tuple[tuple[TrainingNode, ...], tuple[MaskAsset, ...]]:
        mask_by_digest: dict[str, str] = {}
        mask_assets: list[MaskAsset] = []
        nodes: list[TrainingNode] = []
        mask_index = 0
        for node, serialized in serialized_nodes:
            mask_relative: str | None = None
            if node.mask is not None:
                digest = _mask_content_digest(node.mask)
                if digest in mask_by_digest:
                    mask_relative = mask_by_digest[digest]
                else:
                    relative = f"masks/{sample_id}__{mask_index:02d}.png"
                    mask_index += 1
                    absolute = self._root / relative
                    if absolute.exists():
                        raise TrainingDataError(
                            f"蒙版产物已存在（可能是未写入索引的遗留文件）：{absolute}。请更换 sample_id。"
                        )
                    MaskManager.save(node.mask, absolute)
                    inferred_role, inferred_source = _infer_mask_metadata(node.mask.name)
                    explicit = None
                    if mask_metadata is not None:
                        explicit = mask_metadata.get(node.id) or mask_metadata.get(node.mask.name)
                    subject_role = explicit[0] if explicit is not None else inferred_role
                    source_type = explicit[1] if explicit is not None else inferred_source
                    mask_asset = MaskAsset(
                        path=relative,
                        sha256=_sha256_file(absolute),
                        name=node.mask.name,
                        width=node.mask.width,
                        height=node.mask.height,
                        coverage=float(node.mask.weights.mean()),
                        subject_role=subject_role,
                        source_type=source_type,
                    )
                    mask_assets.append(mask_asset)
                    mask_by_digest[digest] = relative
                    mask_relative = relative
            nodes.append(
                TrainingNode(
                    type=serialized["type"],
                    params=serialized["params"],
                    enabled=node.enabled,
                    mask=mask_relative,
                )
            )
        return tuple(nodes), tuple(mask_assets)
