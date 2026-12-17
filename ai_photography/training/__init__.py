"""未来模型训练的数据与接口预留（当前阶段不做模型训练）。

* :class:`TrainingDataset` / :class:`TrainingSample`：统一记录原图、成片、完整
  编辑节点、蒙版、分析快照和用户反馈为 JSONL 数据集；
* :class:`AdjustmentRecommender` / :class:`AdjustmentProposal`：未来参数建议模型
  的预留接口；
* 分析模型与蒙版模型接口分别位于 ``ai_photography.analysis.AnalysisProvider``
  与 ``ai_photography.masks.MaskProvider``。
"""

from .dataset import TrainingDataset
from .interfaces import AdjustmentProposal, AdjustmentRecommender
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

__all__ = [
    "AdjustmentProposal",
    "AdjustmentRecommender",
    "ArtifactRef",
    "Feedback",
    "MaskAsset",
    "SCHEMA_VERSION",
    "SPLITS",
    "TrainingDataError",
    "TrainingDataset",
    "TrainingNode",
    "TrainingSample",
]
