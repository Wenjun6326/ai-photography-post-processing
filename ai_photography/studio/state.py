"""本地零构建 Web 调色台的状态与业务逻辑（可脱离 HTTP 直接测试）。

所有像素修改都通过 ``Editor`` 公开 API、``ContentGuard`` 与 ``AuditLog`` 完成；
拖动滑块的暂态预览由 :class:`~ai_photography.core.proxy.ProxyPreviewSession` 在
1024px 代理上渲染，不写历史与审计，松手 commit 时才正式写入一次。导出始终
调用全尺寸原图的 ``Editor.export`` 并禁止覆盖原图或写入输出目录之外。
"""

from __future__ import annotations

import base64
import hashlib
import os
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

import cv2
import numpy as np

from ..adjustments.base import Adjustment, AdjustmentError, adjustment_from_dict
from ..agent.catalog import build_adjustment, operation_catalog
from ..agent.errors import AgentError
from ..auto.planner import AutoMaskPlanner, apply_auto_plan
from ..core.editor import Editor, EditorError, NodeNotFoundError
from ..core.history import HistoryEntry
from ..core.pipeline import PipelineError
from ..core.image import (
    ImageData,
    ImageIOError,
    SourceOverwriteError,
    load_image,
)
from ..core.proxy import PREVIEW_MAX_EDGE, ProxyPreviewSession
from ..looks import StylePreference, apply_look
from ..looks.presets import get_look, list_looks
from ..masks.base import Mask, MaskError
from ..masks.mask_manager import BrushStroke, MaskManager
from ..protection.content_guard import ContentPolicyError
from ..storage.project_manager import ProjectManager
from ..substyles.applier import apply_substyle
from ..substyles.calibration import (
    SubstyleCalibration,
    SubstyleCheck,
    check_substyle,
    load_calibration,
)
from ..substyles.catalog import get_substyle, list_substyles
from ..substyles.errors import SubstyleError
from ..substyles.profile import StyleProfile, StyleProfileAnalyzer
from ..training.dataset import TrainingDataset
from ..training.schema import SPLITS, Feedback, TrainingDataError, TrainingSample
from .errors import StudioError
from .recommend import GROUP, protection_mask, recommend
from .requests import Taste, parse_request
from .upload import read_upload

_STYLE_RETURN_LIMIT = 4
_EXPORT_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".tif", ".tiff"})
_SIXTEEN_BIT_SUFFIXES = frozenset({".png", ".tif", ".tiff"})


def _utc_now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _encode_png_data_url(image: ImageData) -> str:
    rgb8 = np.rint(np.clip(image.pixels, 0.0, 1.0) * 255.0).astype(np.uint8)
    bgr = np.ascontiguousarray(rgb8[:, :, ::-1])
    success, buffer = cv2.imencode(".png", bgr)
    if not success:
        raise StudioError("无法编码预览图片。", status=500)
    payload = base64.b64encode(buffer.tobytes()).decode("ascii")
    return f"data:image/png;base64,{payload}"


def _encode_overlay_data_url(mask: Mask, width: int, height: int) -> str:
    resized = MaskManager.resize(mask, width, height)
    weights = np.clip(resized.weights, 0.0, 1.0)
    overlay = np.zeros((height, width, 4), dtype=np.uint8)
    overlay[:, :, 0] = 48
    overlay[:, :, 1] = 96
    overlay[:, :, 2] = 255
    overlay[:, :, 3] = np.rint(weights * 170.0).astype(np.uint8)
    success, buffer = cv2.imencode(".png", overlay)
    if not success:
        raise StudioError("无法编码蒙版叠图。", status=500)
    payload = base64.b64encode(buffer.tobytes()).decode("ascii")
    return f"data:image/png;base64,{payload}"


def _safe_same_file(first: Path, second: Path | None) -> bool:
    if second is None:
        return False
    try:
        if first.exists() and second.exists():
            return os.path.samefile(first, second)
    except OSError:
        pass
    try:
        return os.path.normcase(str(first.resolve(strict=False))) == os.path.normcase(
            str(second.resolve(strict=False))
        )
    except OSError:
        return False


def _is_within(target: Path, directory: Path) -> bool:
    try:
        resolved_target = target.resolve(strict=False)
        resolved_directory = directory.resolve(strict=False)
    except OSError:
        return False
    return resolved_target == resolved_directory or resolved_directory in resolved_target.parents


def _profile_summary(profile: StyleProfile) -> dict[str, Any]:
    metrics = profile.to_metrics()
    keys = (
        "tone.mean_luminance",
        "tone.luminance_p05",
        "tone.luminance_p25",
        "tone.luminance_p95",
        "tone.shadow_fraction",
        "tone.deep_shadow_fraction",
        "tone.highlight_fraction",
        "tone.shadow_span",
        "tone.highlight_span",
        "clarity.detail_energy_fine",
        "clarity.center_periphery_detail_ratio",
        "clarity.mask_detail_ratio",
        "color.mean_chroma",
        "color.monochrome",
        "color.warm_area_fraction",
        "color.cool_area_fraction",
        "color.warm_cool_balance",
    )
    return {key: metrics.get(key) for key in keys}


def _operation_schema_map() -> dict[str, dict[str, Any]]:
    return {
        spec.type_name: {
            "type_name": spec.type_name,
            "display_name": spec.display_name,
            "category": spec.category,
            "effect_family": spec.effect_family,
            "summary": spec.summary,
            "params_schema": spec.params_schema,
            "defaults": spec.defaults,
        }
        for spec in operation_catalog()
    }


@dataclass
class StudioCandidate:
    """同一原图的一个已保存候选方案（可评分、排名并导出成对训练样本）。"""

    candidate_id: str
    name: str
    substyle_id: str | None
    nodes: tuple[Any, ...]
    editor: Editor
    preview_data_url: str
    rating: int | None = None
    rank: int | None = None
    created_at: str = field(default_factory=_utc_now)

    def summary(self) -> dict[str, Any]:
        return {
            "candidate_id": self.candidate_id,
            "name": self.name,
            "substyle_id": self.substyle_id,
            "rating": self.rating,
            "rank": self.rank,
            "node_count": len(self.nodes),
            "preview": self.preview_data_url,
            "created_at": self.created_at,
        }


@dataclass(frozen=True)
class _OperationResult:
    plan: Any | None = None
    node_ids: tuple[str, ...] = ()


class StudioState:
    """Web 调色台的状态容器：图片 / 工程、编辑、蒙版、校准、候选与导出。"""

    def __init__(
        self,
        *,
        dataset_dir: str | os.PathLike[str] = "build/studio_training",
        store_dir: str | os.PathLike[str] = "build/studio_projects",
        export_dir: str | os.PathLike[str] | None = None,
        max_edge: int = PREVIEW_MAX_EDGE,
        initial_image: str | os.PathLike[str] | None = None,
        calibration_path: str | os.PathLike[str] | None = None,
    ) -> None:
        self.dataset_dir = Path(dataset_dir)
        self.store_dir = Path(store_dir)
        self.export_dir = (
            Path(export_dir)
            if export_dir is not None
            else Path("build") / "studio_exports"
        ).resolve()
        self._max_edge = max_edge
        self._editor: Editor | None = None
        self._session: ProxyPreviewSession | None = None
        self._original_preview_url: str | None = None
        self._defined_region_mask: Mask | None = None
        self._limits: frozenset[str] = frozenset()
        self._recommendations: dict[str, tuple[Taste, str]] = {}
        self._protection: dict[bool, Mask] = {}
        self._calibrations: dict[str, tuple[str, SubstyleCalibration]] = {}
        self._candidates: list[StudioCandidate] = []
        self._candidate_serial = 0
        self._project_manager: ProjectManager | None = None
        self._dataset: TrainingDataset | None = None
        self._operation_schemas: dict[str, dict[str, Any]] | None = None
        if initial_image is not None:
            self.load_image(initial_image)
        if calibration_path is not None:
            self.load_calibration(calibration_path)

    @property
    def loaded(self) -> bool:
        return self._editor is not None and self._session is not None

    @property
    def editor(self) -> Editor:
        self._require_loaded()
        assert self._editor is not None
        return self._editor

    @property
    def session(self) -> ProxyPreviewSession:
        self._require_loaded()
        assert self._session is not None
        return self._session

    @property
    def original(self) -> ImageData:
        return self.editor.original

    @property
    def defined_region_mask(self) -> Mask | None:
        return self._defined_region_mask

    def close(self) -> None:
        """关闭工程数据库连接（可重复调用）。"""
        if self._project_manager is not None:
            self._project_manager.close()
            self._project_manager = None

    @property
    def candidates(self) -> tuple[StudioCandidate, ...]:
        return tuple(self._candidates)

    def _require_loaded(self) -> None:
        if not self.loaded:
            raise StudioError("尚未加载照片或工程，请先调用 /api/load。", status=400)

    def _operation_schema(self, type_name: str) -> dict[str, Any] | None:
        if self._operation_schemas is None:
            self._operation_schemas = _operation_schema_map()
        return self._operation_schemas.get(type_name)

    def _load_editor(self, editor: Editor, *, clear_candidates: bool = True) -> None:
        self._editor = editor
        self._session = ProxyPreviewSession(editor, max_edge=self._max_edge)
        self._original_preview_url = None
        self._defined_region_mask = None
        self._limits = frozenset()
        self._recommendations.clear()
        self._protection.clear()
        if clear_candidates:
            self._candidates.clear()
            self._candidate_serial = 0

    def load_image(self, path: str | os.PathLike[str]) -> dict[str, Any]:
        if isinstance(path, (str, bytes)) and not str(path).strip():
            raise StudioError("图片路径不能为空。", status=400)
        try:
            image = load_image(path)
        except (ImageIOError, OSError, ValueError) as exc:
            raise StudioError(f"无法加载本地图片：{exc}", status=400) from exc
        self._load_editor(Editor(image))
        return self.snapshot()

    def load_project(self, project_id: str) -> dict[str, Any]:
        if not isinstance(project_id, str) or not project_id.strip():
            raise StudioError("project_id 必须是非空字符串。", status=400)
        manager = self._project_manager_instance()
        try:
            editor = manager.load_editor(project_id)
        except Exception as exc:
            raise StudioError(f"无法加载工程：{exc}", status=400) from exc
        self._load_editor(editor)
        return self.snapshot()

    def upload(self, data: bytes) -> dict[str, Any]:
        """只在解码成功后切换照片。"""
        self._load_editor(Editor(read_upload(data)))
        return self.snapshot()

    def _current_recommendation(self) -> tuple[Taste, str]:
        for node in self.editor.nodes:
            if node.group == GROUP and node.id in self._recommendations:
                return self._recommendations[node.id]
        return Taste(), ""

    def optimize(self, text: str = "") -> dict[str, Any]:
        """按本图偏好重新试调，每次正式修改只写一条历史。

        Args:
            text: 短句或空字符串。限制持续到恢复原图或换图。
        Returns:
            是否修改、原因与调色台快照。
        Raises:
            StudioError: 未加载图像或请求格式错误。
            ContentPolicyError: 内容守卫拒绝候选。
        """
        taste, _ = self._current_recommendation()
        request = parse_request(text, taste, self._limits)
        self._limits = request.limits
        changed = False
        message = request.pause
        if not request.pause:
            keep_dark = "保留暗部" in self._limits
            if keep_dark not in self._protection:
                self._protection[keep_dark] = protection_mask(self.original, keep_dark)
            mask = self._protection[keep_dark]
            plan = recommend(self.editor, request, mask)
            message = plan.message
            replacing_recommendation = any(node.group == GROUP for node in self.editor.nodes)
            if plan.operations or (plan.operations == () and replacing_recommendation):
                changed = self.editor.replace_style(plan.operations, group=GROUP, mask=mask)
                if changed:
                    if taste.color and request.taste.color == 0:
                        message = "颜色已回到默认建议。" + message
                    for node in self.editor.nodes:
                        if node.group == GROUP:
                            self._recommendations[node.id] = (request.taste, message)
                else:
                    message = "已是当前建议，画面没变。" + message
        return {
            "ok": True, "changed": changed, "clarify": request.clarify,
            "message": message, "state": self.snapshot(),
        }

    def list_projects(self) -> dict[str, Any]:
        manager = self._project_manager_instance()
        return {"ok": True, "projects": [info.to_dict() for info in manager.list_projects()]}

    def save_project(
        self,
        name: str | None = None,
        *,
        project_id: str | None = None,
    ) -> dict[str, Any]:
        self._require_loaded()
        manager = self._project_manager_instance()
        try:
            if project_id:
                info = manager.save_editor(project_id, self.editor)
            else:
                if not isinstance(name, str) or not name.strip():
                    raise StudioError("保存新工程需要非空名称。", status=400)
                info = manager.create_project(name, self.editor)
        except StudioError:
            raise
        except Exception as exc:
            raise StudioError(f"保存工程失败：{exc}", status=400) from exc
        return {"ok": True, "project": info.to_dict(), "state": self.snapshot()}

    def apply_style(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        self._require_loaded()
        editor = self.editor
        kind = payload.get("kind") or payload.get("style_kind")
        raw_type = payload.get("type")
        if kind is None and isinstance(raw_type, str) and raw_type in (
            "substyle",
            "apply_substyle",
            "look",
            "preset",
            "apply_look",
            "auto",
            "auto_plan",
            "apply_auto",
        ):
            kind = raw_type
        substyle_id = payload.get("substyle_id") or payload.get("substyle") or payload.get("id")
        look_name = payload.get("look") or payload.get("preset")
        replace_existing = payload.get("replace_existing_style", True)
        if not isinstance(replace_existing, bool):
            raise StudioError("replace_existing_style 必须是 bool。", status=400)
        strength = payload.get("strength", 1.0)
        result = _OperationResult()
        try:
            if kind in ("substyle", "apply_substyle") or (
                substyle_id is not None and kind not in ("look", "auto", "preset")
            ):
                if not isinstance(substyle_id, str) or not substyle_id.strip():
                    raise StudioError("substyle_id 必须是非空字符串。", status=400)
                monochrome = payload.get("monochrome")
                if monochrome is not None and not isinstance(monochrome, bool):
                    raise StudioError("monochrome 必须是 bool 或 None。", status=400)
                plan, node_ids = apply_substyle(
                    editor,
                    substyle_id,
                    strength=strength,
                    defined_region_mask=self._defined_region_mask,
                    monochrome=monochrome,
                    bw_filter=payload.get("bw_filter"),
                    fallback_to_heuristic=payload.get("fallback_to_heuristic", True),
                    max_side=payload.get("max_side", 720),
                    replace_existing_style=replace_existing,
                )
                result = _OperationResult(plan=plan.to_dict(), node_ids=node_ids)
            elif kind in ("look", "preset", "apply_look") or look_name is not None:
                if not isinstance(look_name, str) or not look_name.strip():
                    raise StudioError("look 必须是非空字符串。", status=400)
                preference = StylePreference.from_dict(payload.get("preference"))
                get_look(look_name)
                node_ids = apply_look(
                    editor,
                    look_name,
                    strength=strength,
                    preference=preference,
                    replace_existing_style=replace_existing,
                )
                result = _OperationResult(node_ids=node_ids)
            elif kind in ("auto", "auto_plan", "apply_auto") or payload.get("auto"):
                monochrome = payload.get("monochrome")
                if monochrome is not None and not isinstance(monochrome, bool):
                    raise StudioError("monochrome 必须是 bool 或 None。", status=400)
                planner = AutoMaskPlanner(
                    fallback_to_heuristic=payload.get("fallback_to_heuristic", True),
                    max_side=payload.get("max_side", 720),
                )
                plan = planner.plan(
                    editor.original,
                    strength=strength,
                    monochrome=monochrome,
                    bw_filter=payload.get("bw_filter", "neutral"),
                )
                node_ids = apply_auto_plan(
                    editor, plan, replace_existing_style=replace_existing
                )
                result = _OperationResult(plan=plan.to_dict(), node_ids=node_ids)
            else:
                raise StudioError(
                    "请指定 substyle_id、look 或 kind=auto 之一。", status=400
                )
        except StudioError:
            raise
        except ContentPolicyError as exc:
            raise StudioError(f"内容守卫拒绝该操作：{exc}", status=403) from exc
        except (AdjustmentError, SubstyleError, MaskError, ValueError, TypeError) as exc:
            raise StudioError(f"应用风格失败：{exc}", status=400) from exc
        response = {"ok": True, "node_ids": list(result.node_ids)}
        if result.plan is not None:
            response["plan"] = result.plan
        response["state"] = self.snapshot()
        return response

    def add_node(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        self._require_loaded()
        type_name = payload.get("type") or payload.get("type_name")
        params = payload.get("params")
        if params is not None and not isinstance(params, Mapping):
            raise StudioError("params 必须是对象。", status=400)
        try:
            adjustment = build_adjustment(type_name, params)
        except (AgentError, AdjustmentError, TypeError, ValueError) as exc:
            raise StudioError(f"无法构造调整节点：{exc}", status=400) from exc
        mask: Mask | None = None
        if payload.get("mask") is not None:
            raw_mask = payload.get("mask")
            if not isinstance(raw_mask, Mapping):
                raise StudioError("mask 必须是蒙版描述对象。", status=400)
            mask = self._mask_from_spec(raw_mask)
        try:
            node_id = self.editor.add_adjustment(
                adjustment, mask=mask, group=payload.get("group")
            )
        except ContentPolicyError as exc:
            raise StudioError(f"内容守卫拒绝该操作：{exc}", status=403) from exc
        except (MaskError, ValueError, TypeError) as exc:
            raise StudioError(f"添加节点失败：{exc}", status=400) from exc
        return {"ok": True, "node_id": node_id, "state": self.snapshot()}

    def _resolve_node_adjustment(
        self,
        node_id: str,
        payload: Mapping[str, Any],
    ) -> Adjustment:
        nodes = {node.id: node for node in self.editor.nodes}
        node = nodes.get(node_id)
        if node is None:
            raise StudioError(f"未找到调整节点：{node_id!r}。", status=404)
        raw_adjustment = payload.get("adjustment")
        if raw_adjustment is not None:
            if not isinstance(raw_adjustment, Mapping):
                raise StudioError("adjustment 必须是对象。", status=400)
            try:
                candidate = adjustment_from_dict(dict(raw_adjustment))
            except (AdjustmentError, TypeError, ValueError) as exc:
                raise StudioError(f"无法构造调整参数：{exc}", status=400) from exc
            if type(candidate) is not type(node.adjustment):
                raise StudioError("节点参数修改只能保持同一操作类型。", status=400)
            return candidate
        params = payload.get("params")
        if params is None:
            raise StudioError("缺少 params 或 adjustment 参数。", status=400)
        if not isinstance(params, Mapping):
            raise StudioError("params 必须是对象。", status=400)
        try:
            return build_adjustment(
                node.adjustment.type_name,
                params,
                base_params=node.adjustment.to_dict()["params"],
            )
        except (AgentError, AdjustmentError, TypeError, ValueError) as exc:
            raise StudioError(f"无法构造调整参数：{exc}", status=400) from exc

    def preview_node(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        self._require_loaded()
        node_id = payload.get("node_id")
        if node_id is not None:
            if not isinstance(node_id, str) or not node_id:
                raise StudioError("node_id 必须是非空字符串。", status=400)
            adjustment = self._resolve_node_adjustment(node_id, payload)
            try:
                preview_image = self.session.preview_adjustment(node_id, adjustment)
            except (PipelineError, NodeNotFoundError, KeyError) as exc:
                raise StudioError(f"预览渲染失败：{exc}", status=400) from exc
            response = self._preview_payload(preview_image, transient=True)
            response["node_id"] = node_id
            return response
        raw_adjustment = payload.get("adjustment")
        type_name = payload.get("type") or payload.get("type_name")
        params = payload.get("params")
        if raw_adjustment is None and type_name is None:
            preview_image = self.session.preview_nodes()
            return self._preview_payload(preview_image, transient=False)
        try:
            if raw_adjustment is not None:
                if not isinstance(raw_adjustment, Mapping):
                    raise StudioError("adjustment 必须是对象。", status=400)
                adjustment = adjustment_from_dict(dict(raw_adjustment))
            else:
                adjustment = build_adjustment(type_name, params)
        except StudioError:
            raise
        except (AgentError, AdjustmentError, TypeError, ValueError) as exc:
            raise StudioError(f"无法构造调整参数：{exc}", status=400) from exc
        try:
            preview_image = self.session.preview_adjustment(adjustment)
        except Exception as exc:
            raise StudioError(f"预览渲染失败：{exc}", status=400) from exc
        return self._preview_payload(preview_image, transient=True)

    def commit_node(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        self._require_loaded()
        node_id = payload.get("node_id")
        if node_id is not None:
            if not isinstance(node_id, str) or not node_id:
                raise StudioError("node_id 必须是非空字符串。", status=400)
            if payload.get("params") is None and payload.get("adjustment") is None:
                try:
                    committed = self.session.commit(node_id)
                except (EditorError, ValueError, TypeError) as exc:
                    raise StudioError(f"提交失败：{exc}", status=400) from exc
                return {"ok": True, "node_id": committed, "state": self.snapshot()}
            adjustment = self._resolve_node_adjustment(node_id, payload)
            try:
                committed = self.session.commit(node_id, adjustment)
            except ContentPolicyError as exc:
                raise StudioError(f"内容守卫拒绝该操作：{exc}", status=403) from exc
            except (EditorError, AdjustmentError, ValueError, TypeError) as exc:
                raise StudioError(f"提交失败：{exc}", status=400) from exc
            return {"ok": True, "node_id": committed, "state": self.snapshot()}
        if payload.get("params") is None and payload.get("adjustment") is None and payload.get("type") is None:
            try:
                committed = self.session.commit()
            except ContentPolicyError as exc:
                raise StudioError(f"内容守卫拒绝该操作：{exc}", status=403) from exc
            except (EditorError, AdjustmentError, ValueError, TypeError) as exc:
                raise StudioError(f"提交失败：{exc}", status=400) from exc
            return {"ok": True, "node_id": committed, "state": self.snapshot()}
        raw_adjustment = payload.get("adjustment")
        type_name = payload.get("type") or payload.get("type_name")
        try:
            if raw_adjustment is not None:
                if not isinstance(raw_adjustment, Mapping):
                    raise StudioError("adjustment 必须是对象。", status=400)
                adjustment = adjustment_from_dict(dict(raw_adjustment))
            elif type_name is not None:
                adjustment = build_adjustment(type_name, payload.get("params"))
            else:
                raise StudioError("缺少 type 或 adjustment。", status=400)
        except StudioError:
            raise
        except (AgentError, AdjustmentError, TypeError, ValueError) as exc:
            raise StudioError(f"无法构造调整参数：{exc}", status=400) from exc
        mask: Mask | None = None
        if payload.get("mask") is not None:
            raw_mask = payload.get("mask")
            if not isinstance(raw_mask, Mapping):
                raise StudioError("mask 必须是蒙版描述对象。", status=400)
            mask = self._mask_from_spec(raw_mask)
        try:
            committed = self.session.commit(adjustment)
            if mask is not None and committed is not None:
                self.editor.set_mask(committed, mask)
        except ContentPolicyError as exc:
            raise StudioError(f"内容守卫拒绝该操作：{exc}", status=403) from exc
        except (EditorError, AdjustmentError, MaskError, ValueError, TypeError) as exc:
            raise StudioError(f"提交失败：{exc}", status=400) from exc
        return {"ok": True, "node_id": committed, "state": self.snapshot()}

    def set_node_enabled(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        self._require_loaded()
        node_id = payload.get("node_id")
        enabled = payload.get("enabled")
        if not isinstance(node_id, str) or not node_id:
            raise StudioError("node_id 必须是非空字符串。", status=400)
        if not isinstance(enabled, bool):
            raise StudioError("enabled 必须是 bool。", status=400)
        try:
            self.editor.set_enabled(node_id, enabled)
        except NodeNotFoundError as exc:
            raise StudioError(str(exc), status=404) from exc
        except (EditorError, ValueError, TypeError) as exc:
            raise StudioError(str(exc), status=400) from exc
        return {"ok": True, "node_id": node_id, "enabled": enabled, "state": self.snapshot()}

    def delete_node(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        self._require_loaded()
        node_id = payload.get("node_id")
        if not isinstance(node_id, str) or not node_id:
            raise StudioError("node_id 必须是非空字符串。", status=400)
        try:
            removed = self.editor.remove_adjustment(node_id)
        except NodeNotFoundError as exc:
            raise StudioError(str(exc), status=404) from exc
        except (EditorError, ValueError, TypeError) as exc:
            raise StudioError(str(exc), status=400) from exc
        return {"ok": True, "removed": removed.id, "state": self.snapshot()}

    def undo(self) -> dict[str, Any]:
        self._require_loaded()
        changed = self.editor.undo()
        return {"ok": True, "changed": changed, "state": self.snapshot()}

    def redo(self) -> dict[str, Any]:
        self._require_loaded()
        changed = self.editor.redo()
        return {"ok": True, "changed": changed, "state": self.snapshot()}

    def reset(self) -> dict[str, Any]:
        self._require_loaded()
        self.editor.reset()
        self._limits = frozenset()
        return {"ok": True, "state": self.snapshot()}

    def _mask_from_spec(self, spec: Mapping[str, Any]) -> Mask:
        self._require_loaded()
        kind = str(spec.get("kind") or spec.get("shape") or "brush").strip().lower()
        normalized = spec.get("normalized", True)
        if not isinstance(normalized, bool):
            raise StudioError("normalized 必须是 bool。", status=400)
        width = self.original.width
        height = self.original.height
        feather = spec.get("feather", 0.0)
        name = spec.get("name") or f"studio_{kind}"
        if not isinstance(name, str) or not name.strip():
            raise StudioError("蒙版 name 必须是非空字符串。", status=400)
        try:
            if kind in ("brush", "paint"):
                raw_strokes = spec.get("strokes")
                if raw_strokes is None:
                    points = spec.get("points")
                    radius = spec.get("radius", 0.05)
                    if not isinstance(points, Sequence) or isinstance(points, (str, bytes)):
                        raise StudioError("画笔蒙版需要 points 列表。", status=400)
                    stroke = BrushStroke(points=[tuple(point) for point in points], radius=radius)
                    strokes: Sequence[BrushStroke] = (stroke,)
                else:
                    if not isinstance(raw_strokes, Sequence) or isinstance(raw_strokes, (str, bytes)):
                        raise StudioError("strokes 必须是笔触列表。", status=400)
                    strokes = tuple(
                        BrushStroke(
                            points=[tuple(point) for point in item.get("points", [])],
                            radius=item.get("radius", spec.get("radius", 0.05)),
                        )
                        for item in raw_strokes
                        if isinstance(item, Mapping)
                    )
                    if not strokes:
                        raise StudioError("strokes 不能为空。", status=400)
                return MaskManager.create_brush(
                    width,
                    height,
                    strokes,
                    feather=feather,
                    name=name,
                    normalized=normalized,
                )
            if kind in ("rect", "rectangle", "rectangular"):
                return MaskManager.create_rectangular(
                    width,
                    height,
                    spec.get("left"),
                    spec.get("top"),
                    spec.get("right"),
                    spec.get("bottom"),
                    feather=feather,
                    name=name,
                    normalized=normalized,
                )
            if kind in ("linear", "linear_gradient"):
                return MaskManager.create_linear_gradient(
                    width,
                    height,
                    spec.get("start"),
                    spec.get("end"),
                    name=name,
                    normalized=normalized,
                )
            if kind in ("radial", "radial_gradient"):
                return MaskManager.create_radial_gradient(
                    width,
                    height,
                    spec.get("center"),
                    spec.get("radius"),
                    name=name,
                    normalized=normalized,
                )
            if kind in ("polygon", "poly"):
                return MaskManager.create_polygon(
                    width,
                    height,
                    spec.get("points"),
                    feather=feather,
                    name=name,
                    normalized=normalized,
                )
        except MaskError as exc:
            raise StudioError(f"蒙版参数无效：{exc}", status=400) from exc
        raise StudioError(f"不支持的蒙版类型：{kind!r}。", status=400)

    def apply_mask(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        self._require_loaded()
        spec = payload.get("mask") if isinstance(payload.get("mask"), Mapping) else payload
        if not isinstance(spec, Mapping):
            raise StudioError("蒙版描述必须是对象。", status=400)
        mask = self._mask_from_spec(spec)
        target = str(payload.get("target") or ("node" if payload.get("node_id") else "defined_region")).strip().lower()
        if target in ("defined_region", "defined", "region"):
            self._defined_region_mask = mask
            return {
                "ok": True,
                "target": "defined_region",
                "mask": mask.summary(),
                "state": self.snapshot(),
            }
        node_id = payload.get("node_id")
        if not isinstance(node_id, str) or not node_id:
            raise StudioError("应用到节点需要 node_id。", status=400)
        try:
            self.editor.set_mask(node_id, mask)
        except NodeNotFoundError as exc:
            raise StudioError(str(exc), status=404) from exc
        except (EditorError, MaskError, ValueError, TypeError) as exc:
            raise StudioError(f"设置蒙版失败：{exc}", status=400) from exc
        return {
            "ok": True,
            "target": "node",
            "node_id": node_id,
            "mask": mask.summary(),
            "state": self.snapshot(),
        }

    def clear_mask(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        self._require_loaded()
        target = str(payload.get("target") or ("node" if payload.get("node_id") else "defined_region")).strip().lower()
        if target in ("defined_region", "defined", "region"):
            self._defined_region_mask = None
            return {"ok": True, "target": "defined_region", "state": self.snapshot()}
        node_id = payload.get("node_id")
        if not isinstance(node_id, str) or not node_id:
            raise StudioError("清除节点蒙版需要 node_id。", status=400)
        try:
            self.editor.clear_mask(node_id)
        except NodeNotFoundError as exc:
            raise StudioError(str(exc), status=404) from exc
        except (EditorError, ValueError, TypeError) as exc:
            raise StudioError(str(exc), status=400) from exc
        return {"ok": True, "target": "node", "node_id": node_id, "state": self.snapshot()}

    def mask_overlay(self, *, node_id: str | None = None, target: str | None = None) -> dict[str, Any]:
        self._require_loaded()
        mask: Mask | None = None
        resolved_target = target
        if node_id is not None:
            node = next((item for item in self.editor.nodes if item.id == node_id), None)
            if node is None:
                raise StudioError(f"未找到调整节点：{node_id!r}。", status=404)
            mask = node.mask
            resolved_target = "node"
        elif target in ("defined_region", "defined", "region") or target is None:
            mask = self._defined_region_mask
            resolved_target = "defined_region"
        if mask is None:
            return {"ok": True, "overlay": None, "target": resolved_target}
        preview_width = self.session.preview_width
        preview_height = self.session.preview_height
        return {
            "ok": True,
            "overlay": _encode_overlay_data_url(mask, preview_width, preview_height),
            "mask": mask.summary(),
            "target": resolved_target,
        }

    def load_calibration_file(self, path: str | os.PathLike[str]) -> dict[str, Any]:
        if not isinstance(path, (str, os.PathLike)) or not str(path).strip():
            raise StudioError("校准文件路径不能为空。", status=400)
        source = Path(path)
        try:
            calibration = load_calibration(source)
        except Exception as exc:
            raise StudioError(f"无法加载校准 JSON：{exc}", status=400) from exc
        self._calibrations[calibration.substyle_id] = (str(source), calibration)
        return {
            "ok": True,
            "substyle_id": calibration.substyle_id,
            "calibration": self._calibration_summary(source, calibration),
        }

    def _calibration_summary(
        self, source: Path | str, calibration: SubstyleCalibration
    ) -> dict[str, Any]:
        return {
            "substyle_id": calibration.substyle_id,
            "display_name": get_substyle(calibration.substyle_id).display_name,
            "path": str(source),
            "schema_version": calibration.schema_version,
            "created_at": calibration.created_at,
            "source_count": calibration.source_count,
            "coverage": calibration.coverage_status,
            "calibrated_metrics": list(calibration.calibrated_metrics),
            "missing_metrics": list(calibration.missing_metrics),
            "warnings": list(calibration.warnings),
        }

    def _current_substyle_id(self) -> str | None:
        if not self.loaded:
            return None
        for node in self.editor.nodes:
            if node.group and node.group.startswith("style:substyle:"):
                return node.group.split(":", 2)[2]
        return None

    def _mask_for_image(self, image: ImageData) -> Mask | None:
        if self._defined_region_mask is None:
            return None
        if (
            self._defined_region_mask.width == image.width
            and self._defined_region_mask.height == image.height
        ):
            return self._defined_region_mask
        return MaskManager.resize(self._defined_region_mask, image.width, image.height)

    def _analyze_image(self, image: ImageData) -> StyleProfile:
        analyzer = StyleProfileAnalyzer(max_side=PREVIEW_MAX_EDGE)
        return analyzer.analyze(image, self._mask_for_image(image))

    def _check_image(
        self,
        image: ImageData,
        substyle_id: str,
        calibration: SubstyleCalibration,
    ) -> SubstyleCheck:
        return check_substyle(
            substyle_id,
            calibration,
            image,
            self._mask_for_image(image),
        )

    def _check_response(
        self,
        check: SubstyleCheck,
        calibration: SubstyleCalibration,
        source_label: str,
    ) -> dict[str, Any]:
        payload = check.to_dict()
        payload["available"] = True
        payload["calibration_path"] = source_label
        payload["summary"] = _profile_summary(check.profile)
        return payload

    def profile(self, payload: Mapping[str, Any] | None = None) -> dict[str, Any]:
        self._require_loaded()
        payload = payload or {}
        image = self.session.preview_nodes()
        profile = self._analyze_image(image)
        return {
            "ok": True,
            "profile": profile.to_dict(),
            "summary": _profile_summary(profile),
        }

    def check(self, payload: Mapping[str, Any] | None = None) -> dict[str, Any]:
        self._require_loaded()
        payload = payload or {}
        calibration_path = payload.get("calibration_path")
        if calibration_path is not None:
            if not isinstance(calibration_path, str) or not calibration_path.strip():
                raise StudioError("calibration_path 必须是非空字符串。", status=400)
            self.load_calibration_file(calibration_path)
        requested = payload.get("substyle_id") or self._current_substyle_id()
        if requested is None:
            if len(self._calibrations) == 1:
                requested = next(iter(self._calibrations))
            else:
                raise StudioError("请指定 substyle_id 或先加载对应子风格的校准 JSON。", status=400)
        if not isinstance(requested, str) or requested not in self._calibrations:
            raise StudioError(
                f"尚未加载子风格 {requested!r} 的本地校准 JSON；请先调用 /api/calibration。",
                status=400,
            )
        source_label, calibration = self._calibrations[requested]
        image = self.session.preview_nodes()
        try:
            check = self._check_image(image, requested, calibration)
        except Exception as exc:
            raise StudioError(f"校准检查失败：{exc}", status=400) from exc
        response = {
            "ok": True,
            "substyle_id": requested,
            "check": self._check_response(check, calibration, source_label),
            "profile": check.profile.to_dict(),
            "summary": _profile_summary(check.profile),
        }
        return response

    def _preview_payload(self, image: ImageData, *, transient: bool) -> dict[str, Any]:
        profile = self._analyze_image(image)
        payload: dict[str, Any] = {
            "ok": True,
            "transient": transient,
            "preview": {
                "width": image.width,
                "height": image.height,
                "data_url": _encode_png_data_url(image),
            },
            "original": {
                "width": self.original.width,
                "height": self.original.height,
            },
            "profile": profile.to_dict(),
            "summary": _profile_summary(profile),
            "history_index": self.editor.history_index,
            "history_length": len(self.editor.history_entries),
            "audit_length": len(self.editor.audit_entries),
        }
        requested = self._current_substyle_id()
        if requested is None and len(self._calibrations) == 1:
            requested = next(iter(self._calibrations))
        if requested is not None and requested in self._calibrations:
            source_label, calibration = self._calibrations[requested]
            try:
                check = self._check_image(image, requested, calibration)
                payload["check"] = self._check_response(
                    check, calibration, source_label
                )
            except Exception:
                payload["check"] = None
        else:
            payload["check"] = None
        return payload

    def snapshot(self) -> dict[str, Any]:
        if not self.loaded:
            return {
                "ok": True,
                "loaded": False,
                "substyles": [spec.to_dict() for spec in list_substyles()],
                "looks": [preset.to_dict() for preset in list_looks()],
                "calibrations": {
                    key: self._calibration_summary(path, calibration)
                    for key, (path, calibration) in self._calibrations.items()
                },
                "candidates": [candidate.summary() for candidate in self._candidates],
            }
        editor = self.editor
        session = self.session
        preview_image = session.preview_nodes()
        profile = self._analyze_image(preview_image)
        if self._original_preview_url is None:
            self._original_preview_url = _encode_png_data_url(session.preview_original)
        calibration = None
        requested = self._current_substyle_id()
        if requested is not None and requested in self._calibrations:
            source_label, calibration_obj = self._calibrations[requested]
            try:
                check = self._check_image(preview_image, requested, calibration_obj)
                calibration = self._check_response(check, calibration_obj, source_label)
            except Exception:
                calibration = None
        nodes_payload: list[dict[str, Any]] = []
        for node in editor.nodes:
            schema = self._operation_schema(node.adjustment.type_name)
            nodes_payload.append(
                {
                    "id": node.id,
                    "type": node.adjustment.type_name,
                    "display_name": node.adjustment.display_name,
                    "effect_family": node.adjustment.effect_family,
                    "category": node.adjustment.category,
                    "enabled": node.enabled,
                    "params": node.adjustment.to_dict()["params"],
                    "group": node.group,
                    "mask": node.mask.summary() if node.mask is not None else None,
                    "edit_schema": schema["params_schema"] if schema is not None else None,
                    "defaults": schema["defaults"] if schema is not None else None,
                }
            )
        source_path = editor.original.source_path
        return {
            "ok": True,
            "loaded": True,
            "original": {
                "width": editor.original.width,
                "height": editor.original.height,
                "source_path": source_path,
                "source_name": Path(source_path).name if source_path else None,
                "source_format": editor.original.source_format,
                "source_dtype": editor.original.source_dtype,
                "color_space": editor.original.color_space,
            },
            "preview": {
                "width": session.preview_width,
                "height": session.preview_height,
                "max_edge": session.max_edge,
                "scale": session.scale,
                "original_data_url": self._original_preview_url,
                "data_url": _encode_png_data_url(preview_image),
            },
            "profile": profile.to_dict(),
            "summary": _profile_summary(profile),
            "check": calibration,
            "nodes": nodes_payload,
            "history": {
                "index": editor.history_index,
                "length": len(editor.history_entries),
                "can_undo": editor.can_undo,
                "can_redo": editor.can_redo,
                "undo_action": editor.undo_action,
                "redo_action": editor.redo_action,
                "entries": [
                    {"action": entry.action, "timestamp": entry.timestamp.isoformat()}
                    for entry in editor.history_entries
                ],
            },
            "audit_length": len(editor.audit_entries),
            "policy": editor.guard.name,
            "substyles": [spec.to_dict() for spec in list_substyles()],
            "looks": [preset.to_dict() for preset in list_looks()],
            "operations": list((self._operation_schemas or _operation_schema_map()).values()),
            "calibrations": {
                key: self._calibration_summary(path, item)
                for key, (path, item) in self._calibrations.items()
            },
            "defined_region_mask": (
                self._defined_region_mask.summary()
                if self._defined_region_mask is not None
                else None
            ),
            "current_substyle_id": self._current_substyle_id(),
            "recommendation": self._current_recommendation()[1],
            "limits": sorted(self._limits),
            "candidates": [candidate.summary() for candidate in self._candidates],
            "dataset_dir": str(self.dataset_dir),
            "store_dir": str(self.store_dir),
            "export_dir": str(self.export_dir),
        }

    def _project_manager_instance(self) -> ProjectManager:
        if self._project_manager is None:
            try:
                self._project_manager = ProjectManager(self.store_dir)
            except Exception as exc:
                raise StudioError(f"无法打开工程存储：{exc}", status=400) from exc
        return self._project_manager

    def _dataset_instance(self) -> TrainingDataset:
        if self._dataset is None:
            try:
                self._dataset = TrainingDataset(self.dataset_dir)
            except Exception as exc:
                raise StudioError(f"无法打开训练数据集目录：{exc}", status=400) from exc
        return self._dataset

    def save_candidate(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        self._require_loaded()
        if len(self._candidates) >= _STYLE_RETURN_LIMIT:
            raise StudioError(
                f"同一原图最多保存 {_STYLE_RETURN_LIMIT} 个候选方案。", status=400
            )
        name = payload.get("name") or payload.get("label")
        if name is not None and (not isinstance(name, str) or not name.strip()):
            raise StudioError("候选方案名称必须是非空字符串。", status=400)
        self._candidate_serial += 1
        candidate_id = f"cand_{self._candidate_serial}"
        resolved_name = name.strip() if isinstance(name, str) else f"候选 {self._candidate_serial}"
        substyle_id = payload.get("substyle_id") or self._current_substyle_id()
        if substyle_id is not None:
            try:
                get_substyle(substyle_id)
            except SubstyleError as exc:
                raise StudioError(str(exc), status=400) from exc
        snapshot_nodes = tuple(self.editor.nodes)
        preview_image = self.session.preview_nodes(snapshot_nodes)
        entry = HistoryEntry(
            action=f"候选方案：{resolved_name}",
            timestamp=datetime.now(timezone.utc),
            nodes=snapshot_nodes,
        )
        try:
            candidate_editor = Editor.restore(
                self.editor.original,
                history_entries=[entry],
                history_index=0,
                guard=self.editor.guard,
            )
        except Exception as exc:
            raise StudioError(f"无法保存候选方案：{exc}", status=400) from exc
        rating = payload.get("rating")
        if rating is not None:
            if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
                raise StudioError("rating 必须是 1-5 的整数或 None。", status=400)
        rank = payload.get("rank")
        if rank is not None:
            if isinstance(rank, bool) or not isinstance(rank, int) or rank <= 0:
                raise StudioError("rank 必须是正整数或 None。", status=400)
        candidate = StudioCandidate(
            candidate_id=candidate_id,
            name=resolved_name,
            substyle_id=substyle_id,
            nodes=snapshot_nodes,
            editor=candidate_editor,
            preview_data_url=_encode_png_data_url(preview_image),
            rating=rating,
            rank=rank,
        )
        self._candidates.append(candidate)
        return {"ok": True, "candidate": candidate.summary(), "state": self.snapshot()}

    def _find_candidate(self, candidate_id: object) -> StudioCandidate:
        if not isinstance(candidate_id, str) or not candidate_id:
            raise StudioError("candidate_id 必须是非空字符串。", status=400)
        for candidate in self._candidates:
            if candidate.candidate_id == candidate_id:
                return candidate
        raise StudioError(f"未找到候选方案：{candidate_id!r}。", status=404)

    def rate_candidate(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        self._require_loaded()
        candidate = self._find_candidate(payload.get("candidate_id"))
        rating = payload.get("rating")
        if rating is not None:
            if isinstance(rating, bool) or not isinstance(rating, int) or not 1 <= rating <= 5:
                raise StudioError("rating 必须是 1-5 的整数或 None。", status=400)
        candidate.rating = rating
        return {"ok": True, "candidate": candidate.summary(), "state": self.snapshot()}

    def rank_candidate(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        self._require_loaded()
        candidate = self._find_candidate(payload.get("candidate_id"))
        rank = payload.get("rank")
        if isinstance(rank, bool) or not isinstance(rank, int) or rank <= 0:
            raise StudioError("rank 必须是正整数。", status=400)
        candidate.rank = rank
        return {"ok": True, "candidate": candidate.summary(), "state": self.snapshot()}

    def delete_candidate(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        self._require_loaded()
        candidate = self._find_candidate(payload.get("candidate_id"))
        self._candidates.remove(candidate)
        return {"ok": True, "state": self.snapshot()}

    def clear_candidates(self) -> dict[str, Any]:
        self._require_loaded()
        self._candidates.clear()
        self._candidate_serial = 0
        return {"ok": True, "state": self.snapshot()}

    def _resolved_ranks(self, payload: Mapping[str, Any]) -> list[int]:
        raw_ranks = payload.get("ranks")
        if raw_ranks is not None:
            if not isinstance(raw_ranks, Sequence) or isinstance(raw_ranks, (str, bytes)):
                raise StudioError("ranks 必须是整数数组。", status=400)
            ranks = list(raw_ranks)
        elif all(candidate.rank is not None for candidate in self._candidates):
            ranks = [int(candidate.rank) for candidate in self._candidates if candidate.rank is not None]
        elif all(candidate.rating is not None for candidate in self._candidates):
            ordered = sorted(
                range(len(self._candidates)),
                key=lambda index: (-int(self._candidates[index].rating or 0), index),
            )
            ranks = [0] * len(self._candidates)
            for rank_value, original_index in enumerate(ordered, start=1):
                ranks[original_index] = rank_value
        else:
            ranks = list(range(1, len(self._candidates) + 1))
        if len(ranks) != len(self._candidates):
            raise StudioError("ranks 长度必须与候选方案数量一致。", status=400)
        for item in ranks:
            if isinstance(item, bool) or not isinstance(item, int) or item <= 0:
                raise StudioError("ranks 中的每一项都必须是正整数。", status=400)
        return ranks

    def export_comparison(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        self._require_loaded()
        if not 2 <= len(self._candidates) <= _STYLE_RETURN_LIMIT:
            raise StudioError("A/B 对比导出需要 2–4 个候选方案。", status=400)
        ranks = self._resolved_ranks(payload)
        tags_payload = payload.get("tags", ())
        if isinstance(tags_payload, str):
            tags = tuple(item.strip() for item in tags_payload.split(",") if item.strip())
        elif isinstance(tags_payload, Sequence) and not isinstance(tags_payload, bytes):
            tags = tuple(str(item).strip() for item in tags_payload if str(item).strip())
        else:
            raise StudioError("tags 必须是字符串或字符串数组。", status=400)
        notes = payload.get("notes", "")
        if not isinstance(notes, str):
            raise StudioError("notes 必须是字符串。", status=400)
        ratings_override = payload.get("ratings")
        if ratings_override is not None:
            if (
                not isinstance(ratings_override, Sequence)
                or isinstance(ratings_override, (str, bytes))
                or len(ratings_override) != len(self._candidates)
            ):
                raise StudioError("ratings 长度必须与候选方案数量一致。", status=400)
            resolved_ratings: list[int | None] = list(ratings_override)
        else:
            resolved_ratings = [candidate.rating for candidate in self._candidates]
        feedbacks: list[Feedback | None] = []
        for rating in resolved_ratings:
            if rating is not None and (
                isinstance(rating, bool)
                or not isinstance(rating, int)
                or not 1 <= rating <= 5
            ):
                raise StudioError("rating 必须是 1-5 的整数或 None。", status=400)
            if rating is None and not tags and not notes:
                feedbacks.append(None)
            else:
                feedbacks.append(Feedback(rating=rating, tags=tags, notes=notes))
        split = payload.get("split", "unspecified")
        if split not in SPLITS:
            raise StudioError(f"split 必须是 {SPLITS!r} 之一。", status=400)
        comparison_group_id = payload.get("comparison_group_id") or payload.get("group_id")
        if comparison_group_id is not None and not isinstance(comparison_group_id, str):
            raise StudioError("comparison_group_id 必须是字符串或 None。", status=400)
        include_style_profile = payload.get("include_style_profile", True)
        if not isinstance(include_style_profile, bool):
            raise StudioError("include_style_profile 必须是 bool。", status=400)
        dataset = self._dataset_instance()
        try:
            samples = dataset.add_comparison_group(
                [candidate.editor for candidate in self._candidates],
                ranks=ranks,
                feedbacks=feedbacks,
                substyle_ids=[candidate.substyle_id for candidate in self._candidates],
                split=split,
                comparison_group_id=comparison_group_id,
                include_style_profile=include_style_profile,
            )
        except (TrainingDataError, ValueError, TypeError, OSError) as exc:
            raise StudioError(f"导出成对训练样本失败：{exc}", status=400) from exc
        group_id = samples[0].comparison_group_id if samples else None
        summaries = [
            {
                "sample_id": sample.sample_id,
                "comparison_group_id": sample.comparison_group_id,
                "candidate_rank": sample.candidate_rank,
                "schema_version": sample.schema_version,
                "substyle_id": sample.substyle_id,
                "feedback": sample.feedback.to_dict(),
                "result": sample.result.to_dict(),
                "has_style_profile": sample.style_profile is not None,
            }
            for sample in samples
        ]
        return {
            "ok": True,
            "comparison_group_id": group_id,
            "dataset_dir": str(self.dataset_dir),
            "samples": summaries,
            "state": self.snapshot(),
        }

    def export_image(self, payload: Mapping[str, Any]) -> dict[str, Any]:
        self._require_loaded()
        bit_depth = payload.get("bit_depth", 8)
        quality = payload.get("quality", 95)
        if isinstance(bit_depth, bool) or not isinstance(bit_depth, int) or bit_depth not in (8, 16):
            raise StudioError("bit_depth 必须是 8 或 16。", status=400)
        if isinstance(quality, bool) or not isinstance(quality, int) or not 1 <= quality <= 100:
            raise StudioError("quality 必须是 1-100 之间的整数。", status=400)
        raw_path = (
            payload.get("path")
            or payload.get("output_path")
            or payload.get("destination")
            or payload.get("target")
        )
        filename = payload.get("filename") or payload.get("name")
        format_hint = payload.get("format")
        if "bit_depth" not in payload:
            if "bits" in payload:
                bit_depth = payload.get("bits")
            elif "depth" in payload:
                bit_depth = payload.get("depth")
            if isinstance(bit_depth, bool) or not isinstance(bit_depth, int) or bit_depth not in (8, 16):
                raise StudioError("bit_depth 必须是 8 或 16。", status=400)
        target: Path
        if raw_path is not None:
            if not isinstance(raw_path, str) or not raw_path.strip():
                raise StudioError("path 必须是非空字符串。", status=400)
            candidate_path = Path(raw_path)
            if candidate_path.is_absolute():
                target = candidate_path.resolve(strict=False)
            else:
                if ".." in candidate_path.parts:
                    raise StudioError("导出路径不能包含 '..'。", status=403)
                target = (self.export_dir / candidate_path).resolve(strict=False)
        else:
            if not isinstance(filename, str) or not filename.strip():
                timestamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
                suffix = ".png" if bit_depth == 16 else ".jpg"
                filename = f"studio_export_{timestamp}{suffix}"
            raw_name = Path(filename.strip())
            if raw_name.name != filename.strip() or raw_name.is_absolute() or ".." in raw_name.parts:
                raise StudioError("filename 只能是单个文件名，不能包含路径。", status=403)
            target = (self.export_dir / raw_name.name).resolve(strict=False)
            if format_hint is not None and target.suffix.lower() not in _EXPORT_SUFFIXES:
                if not isinstance(format_hint, str) or not format_hint.strip():
                    raise StudioError("format 必须是字符串。", status=400)
                suffix = format_hint.strip().lower()
                if not suffix.startswith("."):
                    suffix = f".{suffix}"
                target = (self.export_dir / f"{raw_name.name}{suffix}").resolve(strict=False)
        original_source = (
            Path(self.original.source_path) if self.original.source_path else None
        )
        if _safe_same_file(target, original_source):
            raise StudioError(
                "非破坏性保护：导出路径不能与原始图片相同（禁止覆盖原图）。", status=403
            )
        if not target.suffix or target.suffix.lower() not in _EXPORT_SUFFIXES:
            raise StudioError(
                "导出格式仅支持 8 位 JPG/PNG 或 16 位 PNG/TIFF。", status=400
            )
        if bit_depth == 16 and target.suffix.lower() not in _SIXTEEN_BIT_SUFFIXES:
            raise StudioError("16 位导出仅支持 PNG、TIF、TIFF。", status=400)
        if not _is_within(target, self.export_dir):
            raise StudioError(
                f"禁止导出到调色台输出目录之外：{target}。", status=403
            )
        overwrite = payload.get("overwrite", False)
        if not isinstance(overwrite, bool):
            raise StudioError("overwrite 必须是 bool。", status=400)
        if target.exists() and not overwrite:
            raise StudioError(
                f"目标文件已存在：{target}；请更换文件名或显式设置 overwrite=true。",
                status=409,
            )
        try:
            written = self.session.export(target, quality=quality, bit_depth=bit_depth)
        except SourceOverwriteError as exc:
            raise StudioError(f"非破坏性保护：{exc}", status=403) from exc
        except (ImageIOError, ValueError, TypeError, OSError) as exc:
            raise StudioError(f"导出失败：{exc}", status=400) from exc
        written_path = Path(written).resolve()
        try:
            digest = hashlib.sha256(written_path.read_bytes()).hexdigest()
        except OSError as exc:
            raise StudioError(f"导出后无法读取文件摘要：{exc}", status=500) from exc
        return {
            "ok": True,
            "path": str(written_path),
            "filename": written_path.name,
            "width": self.original.width,
            "height": self.original.height,
            "bit_depth": bit_depth,
            "format": written_path.suffix.lstrip("."),
            "quality": quality,
            "sha256": digest,
        }


__all__ = [
    "StudioCandidate",
    "StudioState",
]
