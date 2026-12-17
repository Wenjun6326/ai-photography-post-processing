"""非生成式内容守卫：编辑权限检查与作用区域描述。

设计目标（与项目核心原则一致）：

* **允许真实的后期操作**：已注册的明暗 / 色彩调整和空气透视、薄雾、柔光辉光、
  黄金时刻等非生成式效果默认允许；不会因为"像素变化"而一刀切禁止。
* **禁止结构性 / 生成式操作**：未被注册表登记的对象、被标记为结构变化或生成式
  重绘的操作、以及任何带有 ``structural`` / ``generative`` 效果类别的操作默认
  拒绝。守卫基于注册表与操作声明的元数据执行策略，不做像素级内容鉴定。
* **作用区域可审计**：整图操作记录为 ``full_image``；局部操作记录蒙版摘要
  （名称、尺寸、平均权重），供审计与后续权限策略使用。

当前阶段不包含区域授权数据库、用户身份 / 审批流或结构变化检测；这些属于后续
规划。``ContentGuard`` 是执行入口，默认拒绝未知 / 生成式 / 结构性操作。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any

from ..adjustments.base import Adjustment, is_registered_operation
from ..masks.base import Mask

DEFAULT_ALLOWED_CATEGORIES: tuple[str, ...] = ("adjustment", "effect")
DEFAULT_ALLOWED_EFFECT_FAMILIES: tuple[str, ...] = ("tone", "color", "atmosphere", "light")

_STRUCTURAL_FAMILIES = frozenset({"structural", "geometry", "warp", "object_edit", "content_edit"})
_GENERATIVE_FAMILIES = frozenset(
    {"generative", "repaint", "inpainting", "outpainting", "content_generation", "synthesis"}
)


class ContentPolicyError(Exception):
    """编辑操作被内容守卫拒绝。"""

    def __init__(self, message: str, *, decision: "GuardDecision | None" = None) -> None:
        super().__init__(message)
        self.decision = decision


@dataclass(frozen=True)
class GuardDecision:
    """内容守卫对一次操作的判定结果。"""

    allowed: bool
    reason: str
    policy_name: str

    def to_dict(self) -> dict[str, Any]:
        """序列化为便于日志 / 审计使用的字典。"""
        return {"allowed": self.allowed, "reason": self.reason, "policy": self.policy_name}


class ContentGuard:
    """非生成式编辑权限策略。

    Args:
        name: 策略名称，写入审计与判定结果。
        allowed_categories: 允许的操作类别；默认 ``("adjustment", "effect")``。
        allowed_effect_families: 允许的效果类别；默认明暗 / 色彩 / 氛围 / 光照。
        allow_structural_changes: 是否允许结构变化类操作；默认 False（禁止）。
        allow_generative_edits: 是否允许生成式重绘类操作；默认 False（禁止）。
            即便设为 True，也仍需在 ``allowed_effect_families`` 中允许对应类别并
            通过注册表登记，才可能被放行；当前仓库未登记任何此类操作。

    说明：守卫是策略层，不是内容取证工具。它根据操作类型、注册表归属与声明的
    元数据（``category`` / ``effect_family`` / 可选 ``modifies_structure`` /
    ``generative`` 标志）执行拒绝；像素级结构检测与授权区域数据库属于后续阶段。
    """

    def __init__(
        self,
        *,
        name: str = "non-generative-photo-editing",
        allowed_categories: Iterable[str] = DEFAULT_ALLOWED_CATEGORIES,
        allowed_effect_families: Iterable[str] = DEFAULT_ALLOWED_EFFECT_FAMILIES,
        allow_structural_changes: bool = False,
        allow_generative_edits: bool = False,
    ) -> None:
        if not isinstance(name, str) or not name.strip():
            raise ValueError("ContentGuard.name 必须是非空字符串。")
        self._name = name
        self._allowed_categories = self._validate_names("allowed_categories", allowed_categories)
        self._allowed_effect_families = self._validate_names(
            "allowed_effect_families", allowed_effect_families
        )
        for flag_name, value in (
            ("allow_structural_changes", allow_structural_changes),
            ("allow_generative_edits", allow_generative_edits),
        ):
            if not isinstance(value, bool):
                raise TypeError(f"{flag_name} 必须是 bool。")
        self._allow_structural_changes = allow_structural_changes
        self._allow_generative_edits = allow_generative_edits

    @staticmethod
    def _validate_names(field_name: str, values: Iterable[str]) -> frozenset[str]:
        if isinstance(values, (str, bytes)):
            raise TypeError(f"{field_name} 必须是字符串集合，而不是单个字符串。")
        try:
            normalized = frozenset(values)
        except TypeError as exc:
            raise TypeError(f"{field_name} 必须是可迭代的字符串集合。") from exc
        if any(not isinstance(value, str) or not value.strip() for value in normalized):
            raise ValueError(f"{field_name} 只能包含非空字符串。")
        return normalized

    @property
    def name(self) -> str:
        """策略名称。"""
        return self._name

    @property
    def allowed_categories(self) -> frozenset[str]:
        """允许的操作类别集合。"""
        return self._allowed_categories

    @property
    def allowed_effect_families(self) -> frozenset[str]:
        """允许的效果类别集合。"""
        return self._allowed_effect_families

    @property
    def allow_structural_changes(self) -> bool:
        """是否允许结构变化类操作。"""
        return self._allow_structural_changes

    @property
    def allow_generative_edits(self) -> bool:
        """是否允许生成式重绘类操作。"""
        return self._allow_generative_edits

    def evaluate(self, adjustment: Any) -> GuardDecision:
        """判定一次调整 / 效果操作是否被允许。

        Args:
            adjustment: 待判定的对象；应为 :class:`~ai_photography.adjustments.base.Adjustment`
                实例。

        Returns:
            :class:`GuardDecision`；被拒绝时给出可读原因，不抛异常。
        """
        if not isinstance(adjustment, Adjustment):
            return self._deny("操作对象不是 Adjustment / VisualEffect 实例。")
        category = getattr(adjustment, "category", "")
        family = getattr(adjustment, "effect_family", "")
        modifies_structure = bool(getattr(adjustment, "modifies_structure", False))
        generative = bool(
            getattr(adjustment, "generative", False)
            or getattr(adjustment, "uses_generative_model", False)
        )

        if (modifies_structure or family in _STRUCTURAL_FAMILIES) and not self._allow_structural_changes:
            return self._deny(
                f"禁止结构性 / 几何 / 物体增删操作（类别 {family!r}）：本项目只允许"
                "非生成式的明暗、色彩、氛围与光照调整，不得改变物体结构或凭空增删内容。"
            )
        if (generative or family in _GENERATIVE_FAMILIES) and not self._allow_generative_edits:
            return self._deny(
                f"禁止生成式重绘 / 内容生成操作（类别 {family!r}）：本项目不是 AI 图片"
                "生成器，不得重绘、补全或合成原始照片内容。"
            )
        if category not in self._allowed_categories:
            return self._deny(
                f"操作类别 {category!r} 不在允许的策略范围内（允许：{sorted(self._allowed_categories)!r}）。"
            )
        if family not in self._allowed_effect_families:
            return self._deny(
                f"效果类别 {family!r} 不在允许的策略范围内"
                f"（允许：{sorted(self._allowed_effect_families)!r}）。"
            )
        if not is_registered_operation(adjustment):
            return self._deny(
                f"操作类型 {getattr(adjustment, 'type_name', '')!r} 未在注册表登记，"
                "拒绝执行未审核的编辑工具。"
            )
        return GuardDecision(
            allowed=True,
            reason=(
                f"操作 {adjustment.type_name!r}（类别 {category}，效果类别 {family}）"
                "属于已登记的非生成式编辑工具。"
            ),
            policy_name=self._name,
        )

    def describe_region(self, mask: Mask | None) -> dict[str, Any]:
        """把作用区域描述为审计字段。

        Args:
            mask: 节点蒙版；None 表示作用于整张图像。

        Returns:
            ``{"scope": "full_image", "mask": None}`` 或
            ``{"scope": "mask", "mask": {"name", "width", "height", "coverage"}}``。
        """
        if mask is None:
            return {"scope": "full_image", "mask": None}
        if not isinstance(mask, Mask):
            raise TypeError("mask 必须是 Mask 或 None。")
        return {"scope": "mask", "mask": mask.summary()}

    def _deny(self, reason: str) -> GuardDecision:
        return GuardDecision(allowed=False, reason=reason, policy_name=self._name)
