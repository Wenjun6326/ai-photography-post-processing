"""把风格预设 + 用户偏好展开为普通编辑节点，并通过 Editor 应用。

第七阶段起，预设不再使用硬对比 / 硬压阴影 / 全局饱和度，而是展开为：

曝光 → 白平衡 → 胶片柔调（抬黑位 / 托阴影 / 高光肩部 / 中段柔和对比 / 高光降彩度）
→ 自然饱和度（OKLab，低彩度多提、高彩度克制、保护暖色记忆色）→ 植被增强 →
黄金时刻 → 程序化阳光 → 柔光辉光。

所有操作仍然是普通已登记的非生成式节点，经过内容守卫预检、历史、审计、撤销重做
与训练样本；不生成或替换内容。研究依据见 ``docs/research/perceptual-soft-looks.md``。
"""

from __future__ import annotations

from typing import TYPE_CHECKING

from ..adjustments import (
    Adjustment,
    AdjustmentError,
    BlackAndWhiteMixAdjustment,
    ExposureAdjustment,
    VibranceAdjustment,
    WhiteBalanceAdjustment,
)
from ..adjustments.base import validate_parameter
from ..effects import (
    FilmicToneEffect,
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
_SUNLIGHT_RADIUS = 0.55
_SUNLIGHT_WARMTH = 0.62
_SUNLIGHT_RAYS = 0.12
_GLOW_THRESHOLD = 0.74
_GLOW_RADIUS = 0.04
_FOLIAGE_LUSHNESS = 0.62
_FOLIAGE_DEEPEN = 0.28
_VIBRANCE_WARM_PROTECTION = 0.65


def _clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, float(value)))


def build_look_adjustments(
    look: str | LookPreset = "natural",
    *,
    strength: float = 1.0,
    preference: StylePreference | None = None,
) -> tuple[Adjustment, ...]:
    """把预设 + 力度 + 用户偏好展开为不可变调整 / 效果节点（不修改 Editor）。

    计算方式：``预设基础值 × strength``；再对相应维度加上 **偏好增量**
    （``StylePreference``），最后裁剪到各操作的合法范围；接近 0 的节点省略。

    * ``preference.saturation`` → ``VibranceAdjustment.amount``（自然饱和度，保护暖色）；
    * ``preference.contrast`` → ``FilmicToneEffect.contrast``（中段柔和对比，不压死黑）；
    * ``preference.warmth`` → ``WhiteBalanceAdjustment.temperature``；
    * ``preference.glow / foliage / sunlight`` → 对应效果强度。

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

    if scale <= 0.0:
        return ()

    exposure_ev = _clamp(preset.exposure_ev * scale, -10.0, 10.0)
    temperature = _clamp(preset.temperature * scale + preference.warmth, -1.0, 1.0)
    filmic_strength = _clamp(preset.filmic_strength * scale, 0.0, 1.0)
    filmic_contrast = _clamp(
        preset.filmic_contrast * scale + preference.contrast, -0.8, 0.8
    )
    vibrance = _clamp(preset.vibrance * scale + preference.saturation, -1.0, 1.0)
    foliage = _clamp(preset.foliage * scale + preference.foliage, 0.0, 1.0)
    golden_hour = _clamp(preset.golden_hour * scale, 0.0, 1.0)
    sunlight = _clamp(preset.sunlight * scale + preference.sunlight, 0.0, 1.0)
    glow = _clamp(preset.glow * scale + preference.glow, 0.0, 1.0)

    operations: list[Adjustment] = []
    if abs(exposure_ev) > 1e-9:
        operations.append(ExposureAdjustment(exposure_ev))
    if preset.monochrome:
        tint_warmth = _clamp(preference.warmth * 0.4, -0.3, 0.3)
        operations.append(
            BlackAndWhiteMixAdjustment(
                preset=preset.bw_preset,
                tint_warmth=tint_warmth,
            )
        )
        if filmic_strength > 1e-9:
            operations.append(
                FilmicToneEffect(
                    strength=filmic_strength,
                    black_lift=preset.filmic_black_lift,
                    shadow_lift=preset.filmic_shadow_lift,
                    highlight_rolloff=preset.filmic_highlight_rolloff,
                    contrast=filmic_contrast,
                    highlight_desaturation=preset.filmic_highlight_desaturation,
                )
            )
        if glow > 1e-9:
            operations.append(
                SoftGlowEffect(
                    strength=glow, threshold=_GLOW_THRESHOLD, radius=_GLOW_RADIUS
                )
            )
        return tuple(operations)

    if abs(temperature) > 1e-9:
        operations.append(WhiteBalanceAdjustment(temperature=temperature, tint=0.0))
    if filmic_strength > 1e-9:
        operations.append(
            FilmicToneEffect(
                strength=filmic_strength,
                black_lift=preset.filmic_black_lift,
                shadow_lift=preset.filmic_shadow_lift,
                highlight_rolloff=preset.filmic_highlight_rolloff,
                contrast=filmic_contrast,
                highlight_desaturation=preset.filmic_highlight_desaturation,
            )
        )
    if abs(vibrance) > 1e-9:
        operations.append(
            VibranceAdjustment(
                amount=vibrance, warm_protection=_VIBRANCE_WARM_PROTECTION
            )
        )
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
    replace_existing_style: bool = True,
) -> tuple[str, ...]:
    """把预设展开为节点并逐个应用到 ``editor``，返回新增节点 id 元组。

    先对全部节点做内容守卫预检：只要其中任一操作不被当前策略允许，就在修改
    Editor 之前抛出 :class:`ContentPolicyError`，不会留下半套风格。默认替换此前
    通过风格 / 子风格 / 自动方案挂载的 ``style:*`` 基底节点，避免重复堆叠多个胶片柔调。

    Args:
        editor: 目标 :class:`~ai_photography.core.editor.Editor`。
        look: 预设名称或 :class:`LookPreset`。
        strength: 整体力度 [0, 1.5]。
        preference: 可选个人偏好增量。
        replace_existing_style: 是否先移除已有 ``style:*`` 风格节点（默认 True），
            保留用户手工节点。

    Returns:
        新增节点 id 元组（按应用顺序）；strength=0 时为空元组。
    """
    from ..core.editor import Editor

    if not isinstance(editor, Editor):
        raise TypeError("editor 必须是 Editor。")
    if not isinstance(replace_existing_style, bool):
        raise TypeError("replace_existing_style 必须是 bool。")
    operations = build_look_adjustments(
        look, strength=strength, preference=preference
    )
    if not operations:
        return ()
    preset = get_look(look)
    for adjustment in operations:
        decision = editor.guard.evaluate(adjustment)
        if not decision.allowed:
            raise ContentPolicyError(
                f"风格预设 {preset.name!r} 中的操作 {adjustment.type_name!r} "
                f"被内容守卫拒绝：{decision.reason}",
                decision=decision,
            )
    if replace_existing_style:
        editor.remove_group_nodes("style:")
    group_tag = f"style:look:{preset.name}"
    node_ids: list[str] = []
    for adjustment in operations:
        node_ids.append(editor.add_adjustment(adjustment, group=group_tag))
    return tuple(node_ids)
