"""非生成式视觉效果的基础类型与参数校验辅助。"""

from __future__ import annotations

from typing import Any

import numpy as np

from ..adjustments.base import Adjustment, AdjustmentError, validate_parameter


class VisualEffect(Adjustment):
    """氛围 / 光照效果的抽象基类。

    效果与普通调整共享同一套非破坏性节点机制：冻结 dataclass、注册表、
    序列化、历史快照、可撤销 / 可关闭、可选局部蒙版。区别只在于元数据
    ``category = "effect"`` 以及效果类别 ``effect_family``。

    所有视觉效果必须是传统、可解释的像素运算，不得使用生成式模型重绘或
    增删原始照片内容。
    """

    category = "effect"


def validate_rgb_color(name: str, value: Any) -> tuple[float, float, float]:
    """校验 RGB 颜色参数并返回三元 float 元组（各通道范围 [0,1]）。"""
    if isinstance(value, (str, bytes)):
        raise AdjustmentError(f"{name} 必须是 (R, G, B) 三元组。")
    try:
        raw_red, raw_green, raw_blue = value
    except (TypeError, ValueError) as exc:
        raise AdjustmentError(f"{name} 必须是 (R, G, B) 三元组，实际得到 {value!r}。") from exc
    red = validate_parameter(f"{name}.red", raw_red, minimum=0.0, maximum=1.0)
    green = validate_parameter(f"{name}.green", raw_green, minimum=0.0, maximum=1.0)
    blue = validate_parameter(f"{name}.blue", raw_blue, minimum=0.0, maximum=1.0)
    return (red, green, blue)


def smoothstep01(values: np.ndarray) -> np.ndarray:
    """对已裁剪到 [0,1] 的数组做三次平滑阶跃。"""
    return (values * values * (3.0 - 2.0 * values)).astype(np.float32, copy=False)
