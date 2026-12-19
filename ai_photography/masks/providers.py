"""自动主体识别蒙版接口与主体类别。

当前阶段**没有**内置任何训练好的语义分割、深度估计或主体识别模型，也没有依赖
大模型；但已有两个**不依赖训练权重**的提供器：

* :class:`~ai_photography.masks.heuristic.HeuristicMaskProvider`：经典 CV 启发式
  （天空颜色 / 植被色相 / 暗部前景），适合彩色照片的快速自动蒙版；
* :class:`~ai_photography.masks.directory.DirectoryMaskProvider`：读取本地模型或
  外部工具生成的蒙版文件（如 ``sky.png`` / ``plant.png`` / ``foreground.png`` /
  ``building.png``），把训练好的分割模型接进来。

这里仍定义统一接入点：

* :class:`MaskSubject` 列出支持的主体类别；
* :class:`MaskProvider` 规定识别器需要实现的 ``predict`` 方法；
* 训练好的分割 / 深度 / 检测模型实现该接口后，可以通过
  :meth:`MaskManager.from_provider` 生成同尺寸蒙版，再由
  :class:`~ai_photography.auto.planner.AutoMaskPlanner` 自动规划局部调整。

识别器只负责输出权重蒙版，不得修改原始照片内容。
"""

from __future__ import annotations

from enum import Enum
from typing import TYPE_CHECKING, Protocol, runtime_checkable

from .base import Mask

if TYPE_CHECKING:
    from ..core.image import ImageData


class MaskSubject(str, Enum):
    """计划支持的主体 / 区域类别。"""

    PERSON = "person"
    SKY = "sky"
    BUILDING = "building"
    PLANT = "plant"
    FOREGROUND = "foreground"
    BACKGROUND = "background"
    SUBJECT = "subject"
    DEFINED_REGION = "defined_region"


@runtime_checkable
class MaskProvider(Protocol):
    """自动蒙版识别器的统一接口。

    可使用内置的无模型启发式 / 外部蒙版目录提供器，或自行实现本协议接入训练
    好的分割模型。实现示例::

        class MySkySegmenter:
            def predict(self, image: ImageData, subject: MaskSubject) -> Mask:
                ...  # 运行本地模型或传统算法，返回与 image 等尺寸的 Mask

        mask = MaskManager.from_provider(image, MySkySegmenter(), MaskSubject.SKY)
    """

    def predict(self, image: "ImageData", subject: MaskSubject) -> Mask:
        """为给定图像和主体类别生成蒙版。

        Args:
            image: 只读输入图像。
            subject: 请求的主体类别。

        Returns:
            与 ``image`` 等宽高的 :class:`Mask`。

        Raises:
            MaskError: 当前实现无法处理该主体或输入。
        """
        ...
