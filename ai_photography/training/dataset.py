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
from collections.abc import Iterator, Mapping
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from uuid import uuid4

from ..analysis.image_analyzer import ImageAnalysis, ImageAnalyzer
from ..core.editor import Editor
from ..core.image import ImageData, save_image
from ..masks.base import Mask
from ..masks.mask_manager import MaskManager
from .schema import (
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
    ) -> TrainingSample:
        """把编辑器当前状态保存为一个训练样本并追加到 JSONL 索引。

        Args:
            editor: 已完成编辑的 :class:`~ai_photography.core.editor.Editor`；原始
                照片与节点 / 蒙版都从中读取，不会被修改。
            feedback: 可选用户 / 专家反馈（1-5 星评分、标签、备注）。
            analysis: 可选分析结果；可以传 :class:`ImageAnalysis` 或可 JSON 序列化
                的映射。为 None 时使用数据集配置的分析器分析**原图**。
            split: ``"unspecified"``（默认）、``"train"``、``"validation"`` 或 ``"test"``。
            sample_id: 可选样本 id（字母数字开头，允许字母、数字、``.``、``_``、``-``，
                长度 1-64）；省略时自动生成。重复 id 会被拒绝。

        Returns:
            写入的 :class:`TrainingSample`。

        Raises:
            TypeError: ``editor`` / ``feedback`` / ``analysis`` 类型不正确。
            TrainingDataError: 参数或样本数据不合法、id 冲突、文件写入失败。
        """
        if not isinstance(editor, Editor):
            raise TypeError("editor 必须是 Editor。")
        if feedback is not None and not isinstance(feedback, Feedback):
            raise TypeError("feedback 必须是 Feedback 或 None。")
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

        # 预先序列化节点，避免在写出图片 / 蒙版之后才发现调整不可序列化。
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
        save_image(rendered, result_path)
        result_ref = ArtifactRef(
            path=result_relative,
            sha256=_sha256_file(result_path),
            width=rendered.width,
            height=rendered.height,
            format="png",
        )

        source_ref = self._write_source(editor.original, sample_id)
        nodes, masks = self._write_nodes_and_masks(editor, sample_id, serialized_nodes)

        try:
            from .. import __version__
        except Exception:  # pragma: no cover - 仅在异常打包环境下触发
            __version__ = "unknown"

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
                    mask_asset = MaskAsset(
                        path=relative,
                        sha256=_sha256_file(absolute),
                        name=node.mask.name,
                        width=node.mask.width,
                        height=node.mask.height,
                        coverage=float(node.mask.weights.mean()),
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
