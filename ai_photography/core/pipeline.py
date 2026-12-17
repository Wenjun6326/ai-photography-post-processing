"""非破坏性处理流水线。

流水线是有序调整节点的集合。每次渲染都从原始只读图像开始，按顺序执行启用的
节点，最后统一裁剪到 [0, 1] 并生成新的只读 :class:`ImageData`。原始图像既不会
被修改，也不会被写回文件。

后续阶段将在节点循环处接入局部蒙版：蒙版只限制调整的作用范围，不改变这里的
"原图只读、重新渲染、最终裁剪" 流程。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

import numpy as np

from ..adjustments.base import Adjustment
from .image import ImageData


class PipelineError(RuntimeError):
    """某个调整节点无法正确执行，或返回了不合法的像素缓冲区。"""


@dataclass(frozen=True)
class AdjustmentNode:
    """流水线中的一个调整节点。

    Attributes:
        id: 节点唯一标识，由编辑器生成。
        adjustment: 调整操作对象（不可变）。
        enabled: 是否参与渲染；关闭后节点及其参数仍保留，可随时重新启用。
    """

    id: str
    adjustment: Adjustment
    enabled: bool = True

    def __post_init__(self) -> None:
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("调整节点 id 必须是非空字符串。")
        if not isinstance(self.adjustment, Adjustment):
            raise TypeError("adjustment 必须是 Adjustment 实例。")
        if not isinstance(self.enabled, bool):
            raise TypeError("enabled 必须是 bool。")


class Pipeline:
    """按顺序将调整节点应用到图像上的纯渲染器。

    ``Pipeline`` 本身不保存编辑历史，也不持有原图；编辑器每次调用 ``render``
    时都会用当前节点快照创建流水线，保证撤销 / 重做后结果可重现。
    """

    def __init__(self, nodes: Iterable[AdjustmentNode] = ()) -> None:
        node_tuple = tuple(nodes)
        if any(not isinstance(node, AdjustmentNode) for node in node_tuple):
            raise TypeError("Pipeline 的每个元素都必须是 AdjustmentNode。")
        self._nodes = node_tuple

    @property
    def nodes(self) -> tuple[AdjustmentNode, ...]:
        """当前流水线中的节点（只读元组）。"""
        return self._nodes

    def render(self, image: ImageData) -> ImageData:
        """渲染流水线并返回新的只读图像。

        Args:
            image: 作为输入的只读图像（通常就是原始照片）。

        Returns:
            新的 :class:`ImageData`，保留原图的 alpha 与来源元数据。

        Raises:
            TypeError: ``image`` 不是 :class:`ImageData`。
            PipelineError: 节点执行失败或返回非法缓冲区。
        """
        if not isinstance(image, ImageData):
            raise TypeError("Pipeline.render 的输入必须是 ImageData。")

        # 从只读原图缓冲区开始：内建调整都会返回新数组，不会也不需要改写原图。
        working = image.pixels
        expected_shape = working.shape

        for node in self._nodes:
            if not node.enabled:
                continue
            try:
                rendered = node.adjustment.apply(working)
                result = np.asarray(rendered, dtype=np.float32)
            except Exception as exc:
                raise PipelineError(
                    f"调整节点 {node.id}（{node.adjustment.display_name or node.adjustment.type_name}）"
                    f"执行失败：{exc}"
                ) from exc
            if result.shape != expected_shape:
                raise PipelineError(
                    f"调整节点 {node.id} 返回了错误的数组形状："
                    f"期望 {expected_shape!r}，实际 {result.shape!r}。"
                )
            if not np.isfinite(result).all():
                raise PipelineError(f"调整节点 {node.id} 的输出包含 NaN 或无穷大值。")
            if float(result.min()) < 0.0:
                raise PipelineError(f"调整节点 {node.id} 的输出包含负值。")
            working = result

        final_pixels = np.clip(working, 0.0, 1.0).astype(np.float32, copy=False)
        return ImageData(
            pixels=final_pixels,
            alpha=image.alpha,
            source_path=image.source_path,
            source_format=image.source_format,
            source_dtype=image.source_dtype,
        )
