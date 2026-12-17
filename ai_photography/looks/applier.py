"""把风格预设 + 用户偏好展开为普通编辑节点，并通过 Editor 应用。"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..adjustments import (
    Adjustment,
    AdjustmentError,
    ContrastAdjustment,
    ExposureAdjustment,
    HighlightsShadowsAdjustment,
    SaturationAdjustment,
    WhiteBalanceAdjustment,
)
from ..adjustments.base import validate_parameter
from ..effects import (
    FoliageEffect,
    GoldenHourEffect,
    SoftGlowEffect,
    SunlightEffect,
)
from ..protection.content_guard import ContentPolicyError
from .presets import (
    STRENGTH_MAX,
    STRENGTH_MIN,
    LookPreset,
    StylePreference,
    get_look,
)

if TYPE_CHECKING:
    from ..core.editor import Editor

_SUNLIGHT_CENTER_X = 0.72
_SUNLIGHT_CENTER_Y = 0.22
_SUNLIGHT_RADIUS = 0.42
_SUNLIGHT_WARMTH = 0.68
_SUNLIGHT_RAYS = 0.18
_GLOW_THRESHOLD = 0.72
_GLOW_RADIUS = 0.03
_FOLIAGE_LUSHNESS = 0.65
_FOLIAGE_DEEPEN = 0.35


def _clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, float(value)))


def build_look_adjustments(
    look: str | LookPreset = "natural",
    *,
    strength: float = 1.0,
    preference: StylePreference | None = None,
) -> tuple[Adjustment, ...]:
    """把预设 + 力度 + 用户偏好展开为不可变调整 / 效果节点（不修改 Editor）。

    计算方式：``预设基础值 × strength``，再对相应维度加上 **偏好增量**
    （``StylePreference``），最后裁剪到各操作的合法范围；接近 0 的节点会被省略。
    返回顺序：曝光 → 高光/阴影 → 白平衡 → 对比度 → 饱和度 → 植被 → 黄金时刻
    → 阳光 → 柔光辉光。

    Args:
        look: 预设名称或 :class:`LookPreset`。
        strength: 整体力度，范围 [0, 1.5]，默认 1.0；0 返回空元组。
        preference: 可选个人偏好增量；None 视为全 0。

    Returns:
        调整 / 效果节点元组；均为已登记的非生成式操作，可直接交给 Editor。

    Raises:
        AdjustmentError: 预设名称未知、力度或偏好参数非法、对象类型不对。
    """
    preset = get_look(look)
    scale = validate_parameter(
        "strength", strength, minimum=STRENGTH_MIN, maximum=STRENGTH_MAX
    )
    if preference is None:
        preference = StylePreference()
    if not isinstance(preference, StylePreference):
        raise AdjustmentError("preference 必须是 StylePreference 或 None。")

    exposure_ev = _clamp(preset.exposure_ev * scale, -10.0, 10.0)
    highlights = _clamp(preset.highlights * scale, -1.0, 1.0)
    shadows = _clamp(preset.shadows * scale, -1.0, 1.0)
    temperature = _clamp(preset.temperature * scale + preference.warmth, -1.0, 1.0)
    contrast = _clamp(preset.contrast * scale + preference.contrast, -1.0, 1.0)
    saturation = _clamp(preset.saturation * scale + preference.saturation, -1.0, 1.0)
    foliage = _clamp(preset.foliage * scale + preference.foliage, 0.0, 1.0)
    golden_hour = _clamp(preset.golden_hour * scale, 0.0, 1.0)
    sunlight = _clamp(preset.sunlight * scale + preference.sunlight, 0.0, 1.0)
    glow = _clamp(preset.glow * scale + preference.glow, 0.0, 1.0)

    operations: list[Adjustment] = []
    if abs(exposure_ev) > 1e-9:
        operations.append(ExposureAdjustment(exposure_ev))
    if abs(highlights) > 1e-9 or abs(shadows) > 1e-9:
        operations.append(HighlightsShadowsAdjustment(highlights=highlights, shadows=shadows))
    if abs(temperature) > 1e-9:
        operations.append(WhiteBalanceAdjustment(temperature=temperature, tint=0.0))
    if abs(contrast) > 1e-9:
        operations.append(ContrastAdjustment(contrast))
    if abs(saturation) > 1e-9:
        operations.append(SaturationAdjustment(saturation))
    if foliage > 1e-9:
        operations.append(
            FoliageEffect(
                strength=foliage, lushness=_FOLIAGE_LUSHNESS, deepen=_FOLIAGE_DEEPEN
            )
        )
    if golden_hour > 1e-9:
        operations.append(GoldenHourEffect(golden_hour))
    if sunlight > 1e-9:
        operations.append(
            SunlightEffect(
                strength=sunlight,
                center_x=_SUNLIGHT_CENTER_X,
                center_y=_SUNLIGHT_CENTER_Y,
                radius=_SUNLIGHT_RADIUS,
                warmth=_SUNLIGHT_WARMTH,
                rays=_SUNLIGHT_RAYS,
            )
        )
    if glow > 1e-9:
        operations.append(
            SoftGlowEffect(
                strength=glow, threshold=_GLOW_THRESHOLD, radius=_GLOW_RADIUS
            )
        )
    return tuple(operations)


def apply_look(
    editor: "Editor",
    look: str | LookPreset = "natural",
    *,
    strength: float = 1.0,
    preference: StylePreference | None = None,
) -> tuple[str, ...]:
    """把预设展开为节点并逐个应用到 ``editor``，返回新增节点 id 元组。

    先对全部节点做内容守卫预检：只要其中任一操作不被当前策略允许，就在修改
    Editor 之前抛出 :class:`ContentPolicyError`，不会留下半套风格。预检通过后
    仍逐个调用 ``Editor.add_adjustment``，因此每个节点都会进入历史与审计。

    Args:
        editor: 目标 :class:`~ai_photography.core.editor.Editor`。
        look: 预设名称或 :class:`LookPreset`。
        strength: 整体力度 [0, 1.5]。
        preference: 可选个人偏好增量。

    Returns:
        新增节点 id 元组（按应用顺序）；strength=0 时为空元组。
    """
    from ..core.editor import Editor  # 延迟导入，避免 core <-> looks 循环

    if not isinstance(editor, Editor):
        raise TypeError("editor 必须是 Editor。")
    operations = build_look_adjustments(
        look, strength=strength, preference=preference
    )
    preset = get_look(look)
    for adjustment in operations:
        decision = editor.guard.evaluate(adjustment)
        if not decision.allowed:
            raise ContentPolicyError(
                f"风格预设 {preset.name!r} 中的操作 {adjustment.type_name!r} "
                f"被内容守卫拒绝：{decision.reason}",
                decision=decision,
            )
    node_ids: list[str] = []
    for adjustment in operations:
        node_ids.append(editor.add_adjustment(adjustment))
    return tuple(node_ids)
