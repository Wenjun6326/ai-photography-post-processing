"""1024px 实时预览代理会话、前置节点缓存与滑块暂态预览。

全尺寸原图可能达到 4MP / 24MP / RAW，直接在交互时逐次重算会带来秒级延迟。
:class:`ProxyPreviewSession` 从只读原图生成一份长边不超过 1024px 的预览代理，
按节点列表前缀缓存中间 float32 工作缓冲：只修改末尾或中间某个节点时，前缀未变动
节点的缓存直接被复用，只重算受影响的后缀节点。

暂态预览方法 ``preview_nodes`` / ``preview_adjustment`` 只渲染预览图，**不写入**
``History`` 或 ``AuditLog``；用户松开滑块后调用 ``commit`` 通过 ``Editor`` 公开 API
正式提交一次，历史与审计各只增加一条。最终导出始终由 ``Editor.export`` 对全尺寸
原图重新渲染，绝不使用 1024px 预览图充当成片。
"""

from __future__ import annotations

from collections.abc import Iterable
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from ..adjustments.base import Adjustment
from ..masks.base import Mask
from ..masks.mask_manager import MaskManager
from .image import ImageData
from .pipeline import AdjustmentNode, PipelineError

PREVIEW_MAX_EDGE = 1024
_MAX_CACHE_ENTRIES = 64


def _validate_max_edge(max_edge: object) -> int:
    if isinstance(max_edge, bool) or not isinstance(max_edge, int) or max_edge <= 0:
        raise ValueError(f"max_edge 必须是正整数，实际得到 {max_edge!r}。")
    return max_edge


def _resize_pixels(
    pixels: np.ndarray,
    width: int,
    height: int,
    interpolation: int,
) -> np.ndarray:
    resized = cv2.resize(pixels, (width, height), interpolation=interpolation)
    return np.ascontiguousarray(np.clip(resized, 0.0, 1.0).astype(np.float32, copy=False))


class ProxyPreviewSession:
    """一张照片的 1024px 实时预览会话。

    Args:
        editor: 目标 :class:`~ai_photography.core.editor.Editor`；原图始终只读。
        max_edge: 预览代理的长边上限，默认 1024；只缩小、不放大。

    Raises:
        TypeError: ``editor`` 不是 Editor。
        ValueError: ``max_edge`` 不是正整数。
    """

    def __init__(self, editor: "Editor", *, max_edge: int = PREVIEW_MAX_EDGE) -> None:
        from .editor import Editor

        if not isinstance(editor, Editor):
            raise TypeError("editor 必须是 Editor。")
        self._editor = editor
        self._max_edge = _validate_max_edge(max_edge)
        self._proxy_original = self._build_proxy_original(editor.original, self._max_edge)
        self._prefix_cache: dict[tuple[Any, ...], np.ndarray] = {}
        self._preview_mask_cache: dict[int, tuple[Mask, Mask]] = {}
        self._mask_refs: dict[int, Mask] = {}
        self._pending: tuple[str, str | None, Adjustment] | None = None
        self._last_recomputed_nodes = 0
        self._last_cache_hits = 0
        self._preview_node_serial = 0

    @staticmethod
    def _build_proxy_original(original: ImageData, max_edge: int) -> ImageData:
        longest = max(original.width, original.height)
        if longest <= max_edge:
            return ImageData(
                pixels=original.pixels,
                alpha=original.alpha,
                source_path=None,
                source_format=original.source_format,
                source_dtype=original.source_dtype,
                color_space=original.color_space,
            )
        scale = float(max_edge) / float(longest)
        width = max(1, int(round(original.width * scale)))
        height = max(1, int(round(original.height * scale)))
        if width >= original.width and height >= original.height:
            pixels = original.pixels
            alpha = original.alpha
        else:
            pixels = _resize_pixels(original.pixels, width, height, cv2.INTER_AREA)
            if original.alpha is None:
                alpha = None
            else:
                alpha = _resize_pixels(original.alpha, width, height, cv2.INTER_AREA)
        return ImageData(
            pixels=pixels,
            alpha=alpha,
            source_path=None,
            source_format=original.source_format,
            source_dtype=original.source_dtype,
            color_space=original.color_space,
        )

    @property
    def editor(self) -> "Editor":
        """绑定的编辑器。"""
        return self._editor

    @property
    def original(self) -> ImageData:
        """全尺寸只读原图。"""
        return self._editor.original

    @property
    def preview_original(self) -> ImageData:
        """长边不超过 1024px（可配置）的只读预览原图。"""
        return self._proxy_original

    @property
    def proxy_original(self) -> ImageData:
        """``preview_original`` 的别名。"""
        return self._proxy_original

    @property
    def max_edge(self) -> int:
        """预览代理长边上限。"""
        return self._max_edge

    @property
    def preview_width(self) -> int:
        """预览代理宽度。"""
        return self._proxy_original.width

    @property
    def preview_height(self) -> int:
        """预览代理高度。"""
        return self._proxy_original.height

    @property
    def width(self) -> int:
        """预览代理宽度（别名）。"""
        return self._proxy_original.width

    @property
    def height(self) -> int:
        """预览代理高度（别名）。"""
        return self._proxy_original.height

    @property
    def scale(self) -> float:
        """预览原图相对全尺寸原图的长边缩放比例。"""
        return float(max(self._proxy_original.width, self._proxy_original.height)) / float(
            max(self.original.width, self.original.height)
        )

    @property
    def cache_entries(self) -> int:
        """当前前缀缓存条目数。"""
        return len(self._prefix_cache)

    @property
    def last_recomputed_nodes(self) -> int:
        """最近一次预览实际重算的节点数。"""
        return self._last_recomputed_nodes

    @property
    def last_cache_hits(self) -> int:
        """最近一次预览命中的前缀缓存节点数。"""
        return self._last_cache_hits

    @property
    def pending(self) -> tuple[str, str | None, Adjustment] | None:
        """尚未提交的暂态预览操作。"""
        return self._pending

    def clear_cache(self) -> None:
        """清空前缀缓存与预览蒙版缓存。"""
        self._prefix_cache.clear()
        self._preview_mask_cache.clear()
        self._mask_refs.clear()

    def preview_mask(self, mask: Mask) -> Mask:
        """把原图尺寸蒙版转换为预览代理尺寸。"""
        if not isinstance(mask, Mask):
            raise TypeError("mask 必须是 Mask。")
        if mask.width == self._proxy_original.width and mask.height == self._proxy_original.height:
            return mask
        if mask.width != self.original.width or mask.height != self.original.height:
            raise PipelineError(
                "节点蒙版尺寸与原图或预览代理不一致："
                f"蒙版 {mask.width}x{mask.height}，原图 {self.original.width}x{self.original.height}，"
                f"预览 {self._proxy_original.width}x{self._proxy_original.height}。"
            )
        cached = self._preview_mask_cache.get(id(mask))
        if cached is not None and cached[0] is mask:
            return cached[1]
        resized = MaskManager.resize(mask, self._proxy_original.width, self._proxy_original.height)
        self._preview_mask_cache[id(mask)] = (mask, resized)
        return resized

    def preview_nodes(
        self,
        nodes: Iterable[AdjustmentNode] | None = None,
    ) -> ImageData:
        """渲染节点列表的预览图（不写入 History / AuditLog）。

        Args:
            nodes: 要预览的节点序列；``None`` 表示当前 ``editor.nodes``。

        Returns:
            预览代理尺寸的只读 :class:`ImageData`。

        Raises:
            TypeError: 节点元素不是 :class:`AdjustmentNode`。
            PipelineError: 节点执行失败、输出非法或蒙版尺寸无效。
        """
        explicit_nodes = nodes is not None
        node_tuple = self._editor.nodes if nodes is None else tuple(nodes)
        if any(not isinstance(node, AdjustmentNode) for node in node_tuple):
            raise TypeError("nodes 中的每一项都必须是 AdjustmentNode。")
        if explicit_nodes:
            self._record_pending_from_nodes(node_tuple)

        working = self._proxy_original.pixels
        prefix_signature: tuple[Any, ...] = ()
        recomputed = 0
        hits = 0

        for node in node_tuple:
            signature = (
                node.id,
                node.enabled,
                node.adjustment,
                self._mask_signature(node.mask),
            )
            prefix_signature = prefix_signature + (signature,)
            cached = self._prefix_cache.get(prefix_signature)
            if cached is not None:
                working = cached
                hits += 1
                continue
            working = self._apply_node(node, working)
            self._store_cache(prefix_signature, working)
            recomputed += 1

        self._last_recomputed_nodes = recomputed
        self._last_cache_hits = hits
        return self._wrap_preview(working)

    def preview_adjustment(
        self,
        node_id: str | Adjustment | None = None,
        adjustment: Adjustment | None = None,
    ) -> ImageData:
        """暂态预览修改节点参数或临时添加节点（不写入 History / AuditLog）。

        支持两种调用方式：

        * ``preview_adjustment(node_id, new_adjustment)``：替换已有节点参数的预览；
        * ``preview_adjustment(new_adjustment)``：临时追加新节点的预览。
        """
        if isinstance(node_id, Adjustment) and adjustment is None:
            self._preview_node_serial += 1
            preview_id = f"preview-{self._preview_node_serial:04d}"
            transient_node = AdjustmentNode(id=preview_id, adjustment=node_id)
            self._pending = ("add", None, node_id)
            return self.preview_nodes((*self._editor.nodes, transient_node))
        if node_id is None and isinstance(adjustment, Adjustment):
            self._preview_node_serial += 1
            preview_id = f"preview-{self._preview_node_serial:04d}"
            transient_node = AdjustmentNode(id=preview_id, adjustment=adjustment)
            self._pending = ("add", None, adjustment)
            return self.preview_nodes((*self._editor.nodes, transient_node))
        if not isinstance(node_id, str) or not node_id:
            raise TypeError("preview_adjustment 需要 node_id 或 Adjustment 实例。")
        if not isinstance(adjustment, Adjustment):
            raise TypeError("adjustment 必须是 Adjustment 实例。")
        nodes = list(self._editor.nodes)
        index = next((i for i, node in enumerate(nodes) if node.id == node_id), None)
        if index is None:
            from .editor import NodeNotFoundError

            raise NodeNotFoundError(f"未找到调整节点：{node_id!r}。")
        original = nodes[index]
        nodes[index] = AdjustmentNode(
            id=original.id,
            adjustment=adjustment,
            enabled=original.enabled,
            mask=original.mask,
            group=original.group,
        )
        self._pending = ("replace", node_id, adjustment)
        return self.preview_nodes(tuple(nodes))

    def commit(
        self,
        node_id: str | Adjustment | None = None,
        adjustment: Adjustment | None = None,
    ) -> str | None:
        """通过 Editor 公开 API 提交暂态预览，只写入一次历史与审计。

        * 无参数：提交最近一次 ``preview_adjustment`` 的暂态修改；
        * ``commit(node_id, adjustment)``：直接提交已有节点参数修改；
        * ``commit(adjustment)``：提交新增节点。

        Returns:
            受影响节点 id；没有待提交内容时返回 None。
        """
        if isinstance(node_id, Adjustment) and adjustment is None:
            created = self._editor.add_adjustment(node_id)
            self._pending = None
            return created
        if node_id is None and isinstance(adjustment, Adjustment):
            created = self._editor.add_adjustment(adjustment)
            self._pending = None
            return created
        if isinstance(node_id, str) and adjustment is not None:
            self._editor.set_adjustment(node_id, adjustment)
            if self._pending is not None and self._pending[1] == node_id:
                self._pending = None
            return node_id
        if node_id is None and adjustment is None:
            if self._pending is None:
                return None
            kind, pending_node_id, pending_adjustment = self._pending
            if kind == "replace":
                assert pending_node_id is not None
                self._editor.set_adjustment(pending_node_id, pending_adjustment)
                self._pending = None
                return pending_node_id
            created = self._editor.add_adjustment(pending_adjustment)
            self._pending = None
            return created
        if isinstance(node_id, str) and adjustment is None:
            if self._pending is not None and self._pending[1] == node_id:
                return self.commit()
            raise ValueError(f"节点 {node_id!r} 没有待提交的暂态预览。")
        raise TypeError("commit 参数必须是 node_id 字符串、Adjustment 或 None。")

    def export(
        self,
        path: str | Path,
        *,
        quality: int = 95,
        bit_depth: int = 8,
    ) -> Path:
        """对全尺寸原图执行正式导出（绝不导出 1024px 预览图）。"""
        return self._editor.export(path, quality=quality, bit_depth=bit_depth)

    def render_full(self) -> ImageData:
        """对全尺寸原图渲染当前已提交节点。"""
        return self._editor.render()

    def render(self) -> ImageData:
        """``render_full`` 的别名：始终渲染全尺寸原图。"""
        return self.render_full()

    def _record_pending_from_nodes(self, node_tuple: tuple[AdjustmentNode, ...]) -> None:
        current = self._editor.nodes
        if len(node_tuple) == len(current):
            differences = [
                index
                for index, (old, new) in enumerate(zip(current, node_tuple))
                if old != new
            ]
            if len(differences) == 1:
                index = differences[0]
                old = current[index]
                new = node_tuple[index]
                if (
                    new.id == old.id
                    and new.enabled == old.enabled
                    and new.mask is old.mask
                    and new.group == old.group
                ):
                    self._pending = ("replace", new.id, new.adjustment)
            return
        if len(node_tuple) == len(current) + 1 and node_tuple[: len(current)] == current:
            self._pending = ("add", None, node_tuple[-1].adjustment)

    def _apply_node(self, node: AdjustmentNode, working: np.ndarray) -> np.ndarray:
        if not node.enabled:
            return working
        try:
            rendered = node.adjustment.apply(working)
            result = np.asarray(rendered, dtype=np.float32)
        except Exception as exc:
            raise PipelineError(
                f"调整节点 {node.id}（{node.adjustment.display_name or node.adjustment.type_name}）"
                f"执行失败：{exc}"
            ) from exc
        if result.shape != working.shape:
            raise PipelineError(
                f"调整节点 {node.id} 返回了错误的数组形状：期望 {working.shape!r}，实际 {result.shape!r}。"
            )
        if not np.isfinite(result).all():
            raise PipelineError(f"调整节点 {node.id} 的输出包含 NaN 或无穷大值。")
        if float(result.min()) < 0.0:
            raise PipelineError(f"调整节点 {node.id} 的输出包含负值。")
        if node.mask is None:
            output = result
        else:
            mask = self.preview_mask(node.mask)
            weights = mask.weights[:, :, np.newaxis]
            output = (
                working * (np.float32(1.0) - weights) + result * weights
            ).astype(np.float32, copy=False)
        readonly = np.asarray(output, dtype=np.float32)
        readonly.setflags(write=False)
        return readonly

    def _mask_signature(self, mask: Mask | None) -> tuple[Any, ...] | None:
        if mask is None:
            return None
        identity = id(mask)
        self._mask_refs[identity] = mask
        return (identity, mask.width, mask.height, mask.name)

    def _store_cache(self, key: tuple[Any, ...], buffer: np.ndarray) -> None:
        if len(self._prefix_cache) >= _MAX_CACHE_ENTRIES and key not in self._prefix_cache:
            oldest = next(iter(self._prefix_cache))
            del self._prefix_cache[oldest]
        self._prefix_cache[key] = buffer

    def _wrap_preview(self, working: np.ndarray) -> ImageData:
        clipped = np.clip(working, 0.0, 1.0).astype(np.float32, copy=False)
        return ImageData(
            pixels=clipped,
            alpha=self._proxy_original.alpha,
            source_path=None,
            source_format=self._proxy_original.source_format,
            source_dtype=self._proxy_original.source_dtype,
            color_space=self._proxy_original.color_space,
        )


__all__ = [
    "PREVIEW_MAX_EDGE",
    "ProxyPreviewSession",
]
