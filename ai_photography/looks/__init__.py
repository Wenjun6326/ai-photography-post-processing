"""风格预设与用户偏好系统（确定性、非生成式）。

* :class:`StylePreference`：饱和度 / 对比度 / 暖度 / 光晕 / 植被 / 阳光偏好增量；
* :class:`LookPreset`：可复现的风格配方（自然 / 鲜明 / 浓郁 / 暖阳 / 电影 / 通透 / 戏剧）；
* :func:`build_look_adjustments`：把预设 + 力度 + 偏好展开为普通调整 / 效果节点；
* :func:`apply_look`：通过 Editor 应用（内容守卫预检 + 历史 + 审计）。

审美学习 / 模型训练不在此模块：这里只提供确定性的风格与偏好基础设施，训练由
使用者自行实施。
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
