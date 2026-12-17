"""风格预设与用户偏好系统（确定性、非生成式）。

* :class:`StylePreference`：自然饱和度 / 柔和对比 / 暖度 / 光晕 / 植被 / 阳光偏好增量；
* :class:`LookPreset`：可复现的风格配方（自然 / 鲜明 / 浓郁 / 暖阳 / 电影 / 通透 /
  戏剧 / 胶片柔调）；第七阶段起以胶片柔调 + OKLab 自然饱和度为基础；
* :func:`build_look_adjustments`：把预设 + 力度 + 偏好展开为普通调整 / 效果节点；
* :func:`apply_look`：通过 Editor 应用（内容守卫预检 + 历史 + 审计）。

审美学习 / 模型训练不在此模块：这里只提供确定性的风格与偏好基础设施；感知柔化
是依据研究与实践的工程先验（见 docs/research/perceptual-soft-looks.md），不是训练
出的审美模型，训练由使用者自行实施。
"""

from .applier import apply_look, build_look_adjustments
from .presets import (
    PREFERENCE_FIELDS,
    PREFERENCE_LIMIT,
    STRENGTH_MAX,
    STRENGTH_MIN,
    LookPreset,
    StylePreference,
    get_look,
    list_looks,
    look_names,
)

__all__ = [
    "LookPreset",
    "PREFERENCE_FIELDS",
    "PREFERENCE_LIMIT",
    "STRENGTH_MAX",
    "STRENGTH_MIN",
    "StylePreference",
    "apply_look",
    "build_look_adjustments",
    "get_look",
    "list_looks",
    "look_names",
]
