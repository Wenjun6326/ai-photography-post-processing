"""自动蒙版与局部规划（启发式 + 可插拔 MaskProvider）。

* :class:`AutoMaskPlanner`：根据照片自动检测区域并生成局部编辑计划；
* :class:`AutoEditPlan`：可预览、可序列化、可审计的计划（普通节点 + 可选蒙版）；
* :func:`auto_plan` / :func:`apply_auto_plan`：便捷入口；
* 蒙版来源：默认 :class:`~ai_photography.masks.heuristic.HeuristicMaskProvider`，
  也可传入训练好的分割模型或
  :class:`~ai_photography.masks.directory.DirectoryMaskProvider`。

自动规划是非生成式的、确定性的；只限制 / 选择已有调整的作用区域，不替换天空、
不生成物体、不重绘。详见 ``docs/auto-masks.md``。
"""

from .adapt import AutoToneStats, analyze_auto_tone
from .planner import (
    AutoEditPlan,
    AutoMaskPlanner,
    AutoMaskRegion,
    AutoPlanStep,
    apply_auto_plan,
    auto_plan,
)

__all__ = [
    "AutoEditPlan",
    "AutoMaskPlanner",
    "AutoMaskRegion",
    "AutoPlanStep",
    "AutoToneStats",
    "analyze_auto_tone",
    "apply_auto_plan",
    "auto_plan",
]
