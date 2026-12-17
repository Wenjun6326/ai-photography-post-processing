"""调整操作的抽象基类、参数校验与注册表。

新增调整操作的步骤：

1. 在本包中新建模块，定义一个冻结的 dataclass，继承 :class:`Adjustment`；
2. 声明 ``type_name``、``display_name``、``effect_family``；
3. 实现 ``apply``（不得原地修改输入数组）；
4. 用 ``@register_adjustment`` 装饰并让参数校验失败时抛出
   :class:`AdjustmentError`；
5. 在 ``ai_photography/adjustments/__init__.py`` 中导入该模块，使其完成注册。

当前只注册了曝光、对比度和饱和度三个基础调整。"结构变化 / 生成式重绘"
类操作不属于本项目的编辑工具，未来也不应通过注册表接入编辑流水线。
"""

from __future__ import annotations

import math
import numbers
from abc import ABC, abstractmethod
from dataclasses import asdict
from typing import Any, ClassVar, Mapping, TypeVar

import numpy as np


class AdjustmentError(ValueError):
    """调整参数无效或调整执行失败。"""


class UnknownAdjustmentError(AdjustmentError):
    """反序列化时遇到未注册的调整类型。"""


AdjustmentT = TypeVar("AdjustmentT", bound="Adjustment")
_ADJUSTMENT_TYPES: dict[str, type["Adjustment"]] = {}


def register_adjustment(cls: type[AdjustmentT]) -> type[AdjustmentT]:
    """把调整类登记到全局注册表，供历史/工程反序列化使用。"""
    type_name = cls.type_name
    if not type_name:
        raise ValueError(f"{cls.__name__} 必须声明非空的 type_name。")
    if type_name in _ADJUSTMENT_TYPES:
        raise ValueError(f"调整类型 {type_name!r} 已被注册，不能重复注册。")
    _ADJUSTMENT_TYPES[type_name] = cls
    return cls


def available_adjustments() -> tuple[str, ...]:
    """返回当前已注册的全部编辑操作类型名（含普通调整与视觉效果，排序后）。"""
    return tuple(sorted(_ADJUSTMENT_TYPES))


def available_effects() -> tuple[str, ...]:
    """返回当前已注册且 ``category == "effect"`` 的视觉效果类型名（排序后）。"""
    return tuple(
        sorted(name for name, cls in _ADJUSTMENT_TYPES.items() if cls.category == "effect")
    )


def validate_parameter(
    name: str,
    value: Any,
    *,
    minimum: float | None = None,
    maximum: float | None = None,
) -> float:
    """校验一个有限的数值参数，并统一转换为 float。

    Args:
        name: 参数名，用于错误信息。
        value: 待校验的值；布尔值会被拒绝。
        minimum: 可选的最小值（包含）。
        maximum: 可选的最大值（包含）。

    Returns:
        校验并转换后的 float。

    Raises:
        AdjustmentError: 不是有限实数，或超出允许范围。
    """
    if isinstance(value, bool) or not isinstance(value, numbers.Real):
        raise AdjustmentError(f"参数 {name} 必须是数值，实际得到 {value!r}。")
    numeric = float(value)
    if not math.isfinite(numeric):
        raise AdjustmentError(f"参数 {name} 必须是有限数值，实际得到 {value!r}。")
    if minimum is not None and numeric < minimum:
        raise AdjustmentError(f"参数 {name} 不能小于 {minimum}，实际得到 {numeric}。")
    if maximum is not None and numeric > maximum:
        raise AdjustmentError(f"参数 {name} 不能大于 {maximum}，实际得到 {numeric}。")
    return numeric


def prepare_pixels(pixels: np.ndarray) -> np.ndarray:
    """校验工作缓冲区并返回 float32 视图。

    工作缓冲区为 sRGB 编码的 RGB 数组，允许大于 1.0 的高光余量，但不允许
    负值、非有限值或错误的通道数。本函数不复制数据，调用方不得原地修改它。
    """
    array = np.asarray(pixels, dtype=np.float32)
    if array.ndim != 3 or array.shape[2] != 3:
        raise AdjustmentError(
            f"调整操作的输入必须是 (H, W, 3) 的 RGB 数组，实际形状为 {array.shape!r}。"
        )
    if array.size == 0:
        raise AdjustmentError("调整操作的输入图像不能为空。")
    if not np.isfinite(array).all():
        raise AdjustmentError("调整操作的输入包含 NaN 或无穷大值。")
    if float(array.min()) < 0.0:
        raise AdjustmentError("调整操作的输入包含负值。")
    return array


class Adjustment(ABC):
    """一次非破坏性调整操作的抽象接口。

    Attributes:
        type_name: 序列化时使用的唯一类型名。
        display_name: 面向用户展示的中文名称。
        effect_family: 效果类别，例如 ``"tone"``（明暗）、``"color"``（色彩）、
            ``"atmosphere"``（氛围）或 ``"light"``（光照）。该元数据为后续的内容
            保护策略和审计预留，不影响像素运算。
        category: ``"adjustment"``（普通色调 / 色彩调整）或 ``"effect"``（氛围 /
            光照效果）；用于区分可用操作，并帮助后续 Agent 与训练数据标注。

    子类必须是冻结的 dataclass，不得在 ``apply`` 中修改输入数组，也不得读取
    或改写原始图片文件。``apply`` 的返回值允许暂时超过 1.0；流水线会在所有
    启用节点执行完毕后统一裁剪并生成 :class:`~ai_photography.core.image.ImageData`。
    """

    type_name: ClassVar[str] = ""
    display_name: ClassVar[str] = ""
    effect_family: ClassVar[str] = ""
    category: ClassVar[str] = "adjustment"

    @abstractmethod
    def apply(self, pixels: np.ndarray) -> np.ndarray:
        """对工作缓冲区应用调整，返回新的 float32 RGB 数组。

        Args:
            pixels: 形如 ``(H, W, 3)`` 的 sRGB 编码 float32 数组。数值不小于 0，
                可能大于 1。实现不得原地修改该数组。

        Returns:
            与输入同形状的非负 float32 数组。
        """

    def validate(self) -> None:
        """复核调整参数；默认无需额外操作，子类可在 ``__post_init__`` 校验。"""

    def to_dict(self) -> dict[str, Any]:
        """序列化为可写入 JSON 的字典。"""
        return {"type": self.type_name, "params": asdict(self)}  # type: ignore[call-overload]

    @classmethod
    def from_params(cls: type[AdjustmentT], params: Mapping[str, Any]) -> AdjustmentT:
        """从参数字典构造调整对象；参数不合法时抛出 AdjustmentError。"""
        if not isinstance(params, Mapping):
            raise AdjustmentError("params 必须是映射类型。")
        try:
            return cls(**dict(params))  # type: ignore[call-arg]
        except (TypeError, ValueError) as exc:
            raise AdjustmentError(
                f"无法构造调整 {cls.type_name or cls.__name__}：{exc}"
            ) from exc


def adjustment_from_dict(data: Mapping[str, Any]) -> Adjustment:
    """从 ``to_dict`` 产生的字典恢复调整对象。

    Raises:
        UnknownAdjustmentError: 类型未注册。
        AdjustmentError: 字典结构或参数不合法。
    """
    if not isinstance(data, Mapping):
        raise AdjustmentError("调整描述必须是映射类型。")
    type_name = data.get("type")
    if not isinstance(type_name, str) or not type_name:
        raise AdjustmentError("调整描述缺少有效的 type 字段。")
    adjustment_cls = _ADJUSTMENT_TYPES.get(type_name)
    if adjustment_cls is None:
        raise UnknownAdjustmentError(
            f"未注册的调整类型 {type_name!r}；可用类型：{available_adjustments()!r}。"
        )
    if "params" not in data or not isinstance(data["params"], Mapping):
        raise AdjustmentError("调整描述缺少有效的 params 字段（必须是映射类型）。")
    return adjustment_cls.from_params(data["params"])


def is_registered_operation(adjustment: Any) -> bool:
    """判断对象是否为已登记的内置调整 / 效果实例。

    注册表是内容守卫的信任边界之一：只有通过 ``@register_adjustment`` 登记、
    且实例类型与登记类型完全一致的操作才视为已审核的编辑工具。自定义的
    "结构变化 / 生成式重绘" 类即使伪装成 ``Adjustment`` 子类也无法通过守卫。
    """
    if not isinstance(adjustment, Adjustment):
        return False
    return _ADJUSTMENT_TYPES.get(adjustment.type_name) is type(adjustment)


def registered_adjustment_class(type_name: str) -> type[Adjustment]:
    """按类型名返回已登记的调整 / 效果类（供工具参数目录等元数据使用）。

    Raises:
        UnknownAdjustmentError: 类型未注册或名称非法。
    """
    if not isinstance(type_name, str) or not type_name:
        raise UnknownAdjustmentError(f"无效的调整类型名：{type_name!r}。")
    adjustment_cls = _ADJUSTMENT_TYPES.get(type_name)
    if adjustment_cls is None:
        raise UnknownAdjustmentError(
            f"未注册的调整类型 {type_name!r}；可用类型：{available_adjustments()!r}。"
        )
    return adjustment_cls
