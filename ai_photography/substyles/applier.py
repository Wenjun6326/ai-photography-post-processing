"""子风格主导的顶层规划与非生成式配方应用（第十一阶段）。

上层由 7 个子风格 ID 主导工作流，按各自操作逻辑向 :class:`AutoMaskPlanner` /
:class:`MaskProvider` 请求所需区域蒙版，组装由第十阶段原语构成的“基底 + 局部节点”，
并在切换风格时替换已有 ``style:*`` 分组节点，避免多个 ``FilmicToneEffect`` 重复堆叠。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..adjustments import (
    ALLOWED_BW_PRESETS,
    AdjustmentError,
    BlackAndWhiteMixAdjustment,
    HighlightsShadowsAdjustment,
    VibranceAdjustment,
)
from ..adjustments.base import validate_parameter
from ..auto.planner import AutoMaskPlanner, AutoMaskRegion, AutoPlanStep
from ..core.image import ImageData
from ..effects import (
    ClarityEffect,
    FilmicToneEffect,
    FoliageEffect,
    SkyToneEffect,
    SoftGlowEffect,
    SplitToneEffect,
)
from ..masks.base import Mask
from ..masks.heuristic import is_monochrome_image
from ..masks.providers import MaskProvider
from ..protection.content_guard import ContentPolicyError
from .catalog import get_substyle

if TYPE_CHECKING:
    from ..core.editor import Editor

_STRENGTH_MIN = 0.0
_STRENGTH_MAX = 1.5


def _clamp(value: float, minimum: float, maximum: float) -> float:
    return max(minimum, min(maximum, float(value)))


@dataclass(frozen=True)
class SubstylePlan:
    """一个子风格配方在给定图像上的可执行规划（可预览、可序列化、可应用）。"""

    substyle_id: str
    display_name: str
    width: int
    height: int
    monochrome: bool
    provider_name: str
    strength: float
    regions: tuple[AutoMaskRegion, ...]
    steps: tuple[AutoPlanStep, ...]
    skipped: tuple[str, ...]

    @property
    def node_count(self) -> int:
        return len(self.steps)

    @property
    def masked_node_count(self) -> int:
        return sum(1 for step in self.steps if step.masked)

    @property
    def region_keys(self) -> tuple[str, ...]:
        return tuple(region.key for region in self.regions)

    def to_dict(self) -> dict[str, Any]:
        """转换为可严格 JSON 序列化的字典（不含像素数组）。"""
        return {
            "schema": "substyle-plan/1",
            "substyle_id": self.substyle_id,
            "display_name": self.display_name,
            "width": self.width,
            "height": self.height,
            "monochrome": self.monochrome,
            "provider": self.provider_name,
            "strength": self.strength,
            "node_count": self.node_count,
            "masked_node_count": self.masked_node_count,
            "regions": [region.to_dict() for region in self.regions],
            "steps": [step.to_dict() for step in self.steps],
            "skipped": list(self.skipped),
        }

    def describe_lines(self) -> tuple[str, ...]:
        """生成适合 CLI 或日志输出的人类可读摘要。"""
        lines = [
            f"子风格方案：{self.substyle_id}（{self.display_name}）｜{self.width}×{self.height}；"
            f"{'黑白' if self.monochrome else '彩色'}输出；力度 {self.strength:.2f}；"
            f"蒙版来源：{self.provider_name}",
        ]
        if self.regions:
            lines.append("已检测区域：")
            for region in self.regions:
                note = f"；{region.note}" if region.note else ""
                lines.append(
                    f"  - {region.display_name}（{region.key}）：覆盖 "
                    f"{region.coverage * 100:.1f}%，来源 {region.method}{note}"
                )
        else:
            lines.append("已检测区域：无")
        if self.steps:
            lines.append("计划节点：")
            for step in self.steps:
                scope = "＋蒙版局部" if step.masked else "全局"
                lines.append(
                    f"  - {step.display_name}（{step.operation.type_name}，{scope}）：{step.reason}"
                )
        else:
            lines.append("计划节点：无（strength=0）")
        if self.skipped:
            lines.append("跳过 / 提醒：")
            lines.extend(f"  - {item}" for item in self.skipped)
        return tuple(lines)

    def apply(
        self,
        editor: "Editor",
        *,
        replace_existing_style: bool = True,
    ) -> tuple[str, ...]:
        """将当前计划应用到 Editor，等价于 :func:`apply_substyle_plan`。"""
        return apply_substyle_plan(
            editor, self, replace_existing_style=replace_existing_style
        )


@dataclass(frozen=True)
class _RecipeContext:
    image: ImageData
    scale: float
    monochrome: bool
    bw_filter: str | None
    regions: dict[str, AutoMaskRegion]
    skipped: list[str]


_RecipeBuilder = Callable[[_RecipeContext], list[AutoPlanStep]]


def _append_foreground_lift(
    steps: list[AutoPlanStep],
    regions: dict[str, AutoMaskRegion],
    amount: float,
    reason_prefix: str,
) -> None:
    foreground = regions.get("foreground")
    if foreground is None or amount <= 1e-9:
        return
    steps.append(
        AutoPlanStep(
            key="local:foreground_lift",
            display_name="局部托举前景 / 暗部",
            operation=HighlightsShadowsAdjustment(shadows=_clamp(amount, -1.0, 1.0)),
            mask=foreground.mask,
            reason=(
                f"{reason_prefix}（覆盖 {foreground.coverage * 100:.0f}%，{foreground.method}）"
            ),
        )
    )


def _append_building_protect(
    steps: list[AutoPlanStep],
    regions: dict[str, AutoMaskRegion],
    amount: float,
) -> None:
    building = regions.get("building")
    if building is None or amount >= -1e-9:
        return
    steps.append(
        AutoPlanStep(
            key="local:building_protect",
            display_name="局部保护建筑高光",
            operation=HighlightsShadowsAdjustment(highlights=_clamp(amount, -1.0, 1.0)),
            mask=building.mask,
            reason=(
                f"建筑蒙版（覆盖 {building.coverage * 100:.0f}%，{building.method}）："
                "回收受光墙面与窗框高光"
            ),
        )
    )


def _build_mono_quiet(ctx: _RecipeContext) -> list[AutoPlanStep]:
    preset = ctx.bw_filter or "orange_filter"
    steps = [
        AutoPlanStep(
            key="base:bw_mix",
            display_name="黑白通道混合",
            operation=BlackAndWhiteMixAdjustment(preset=preset),
            mask=None,
            reason=f"黑白安静基底（滤镜 {preset}）：分离受光面与冷阴影，保持纯中性灰",
        ),
        AutoPlanStep(
            key="base:filmic",
            display_name="胶片柔调",
            operation=FilmicToneEffect(
                strength=_clamp(0.88 * ctx.scale, 0.0, 1.0),
                black_lift=0.018,
                shadow_lift=0.22,
                highlight_rolloff=0.50,
                contrast=0.08,
                highlight_desaturation=0.0,
            ),
            mask=None,
            reason="温和抬黑与高光肩部过渡，避免大面积死黑或发灰",
        ),
    ]
    _append_foreground_lift(steps, ctx.regions, 0.22 * ctx.scale, "前景暗部局部托举，保留空间层次")
    _append_building_protect(steps, ctx.regions, -0.24 * ctx.scale)
    defined = ctx.regions.get("defined_region")
    if defined is not None:
        steps.append(
            AutoPlanStep(
                key="local:defined_clarity",
                display_name="局部保边清晰度",
                operation=ClarityEffect(
                    amount=_clamp(0.18 * ctx.scale, 0.0, 1.0),
                    radius=0.014,
                    shadow_protection=0.80,
                ),
                mask=defined.mask,
                reason="仅对指定动机区域轻提微对比，背景与暗部保持安静",
            )
        )
    return steps


def _build_mono_light_street(ctx: _RecipeContext) -> list[AutoPlanStep]:
    preset = ctx.bw_filter or "red_filter"
    steps = [
        AutoPlanStep(
            key="base:bw_mix",
            display_name="黑白通道混合",
            operation=BlackAndWhiteMixAdjustment(preset=preset),
            mask=None,
            reason=f"光感街头黑白基底（滤镜 {preset}）：压暗蓝天与阴影，拉开明暗块",
        ),
        AutoPlanStep(
            key="base:filmic",
            display_name="胶片柔调",
            operation=FilmicToneEffect(
                strength=_clamp(0.92 * ctx.scale, 0.0, 1.0),
                black_lift=0.014,
                shadow_lift=0.16,
                highlight_rolloff=0.42,
                contrast=0.22,
                highlight_desaturation=0.0,
            ),
            mask=None,
            reason="增强中段明暗块与高光空气感，同时保留亮部余量",
        ),
    ]
    defined = ctx.regions.get("defined_region")
    clarity_amount = _clamp(0.22 * ctx.scale, 0.0, 1.0)
    if clarity_amount > 1e-9:
        steps.append(
            AutoPlanStep(
                key="local:street_clarity" if defined is not None else "base:street_clarity",
                display_name="受光硬边清晰度",
                operation=ClarityEffect(
                    amount=clarity_amount,
                    radius=0.014,
                    shadow_protection=0.80,
                ),
                mask=defined.mask if defined is not None else None,
                reason=(
                    "在指定清晰区域强化几何硬边与动作轮廓"
                    if defined is not None
                    else "温和提升中亮部几何硬边，高暗部抑噪保护保持阴影安静"
                ),
            )
        )
    _append_foreground_lift(steps, ctx.regions, 0.15 * ctx.scale, "克制打开前景暗部轮廓")
    _append_building_protect(steps, ctx.regions, -0.28 * ctx.scale)
    return steps


def _build_color_reflective_layers(ctx: _RecipeContext) -> list[AutoPlanStep]:
    steps = [
        AutoPlanStep(
            key="base:filmic",
            display_name="胶片柔调",
            operation=FilmicToneEffect(
                strength=_clamp(0.86 * ctx.scale, 0.0, 1.0),
                black_lift=0.024,
                shadow_lift=0.28,
                highlight_rolloff=0.56,
                contrast=0.06,
                highlight_desaturation=0.24,
            ),
            mask=None,
            reason="柔和暗部开口与高光滚降，为玻璃反射与重叠层留出可读灰阶",
        ),
        AutoPlanStep(
            key="base:vibrance",
            display_name="自然饱和度",
            operation=VibranceAdjustment(
                amount=_clamp(0.12 * ctx.scale, -1.0, 1.0),
                warm_protection=0.70,
            ),
            mask=None,
            reason="保留中低彩度与中性留白，防止糖果色溢出",
        ),
        AutoPlanStep(
            key="base:split_tone",
            display_name="冷暖分离（色彩分级）",
            operation=SplitToneEffect(
                shadow_hue_deg=220.0,
                shadow_strength=_clamp(0.16 * ctx.scale, 0.0, 1.0),
                highlight_hue_deg=60.0,
                highlight_strength=_clamp(0.18 * ctx.scale, 0.0, 1.0),
                balance=0.0,
                chroma_protection=0.82,
            ),
            mask=None,
            reason="在低彩灰区轻注入冷暖层次，高彩度保护守住原有红黄蓝锚点",
        ),
        AutoPlanStep(
            key="base:soft_glow",
            display_name="柔光辉光",
            operation=SoftGlowEffect(
                strength=_clamp(0.08 * ctx.scale, 0.0, 1.0),
                threshold=0.72,
                radius=0.045,
            ),
            mask=None,
            reason="轻微柔光过渡，保留既有反射与雨雾空气感",
        ),
    ]
    _append_foreground_lift(steps, ctx.regions, 0.16 * ctx.scale, "轻抬前景暗层细节")
    defined = ctx.regions.get("defined_region")
    if defined is not None:
        steps.append(
            AutoPlanStep(
                key="local:defined_clarity",
                display_name="局部层次清晰度",
                operation=ClarityEffect(
                    amount=_clamp(0.16 * ctx.scale, 0.0, 1.0),
                    radius=0.016,
                    shadow_protection=0.75,
                ),
                mask=defined.mask,
                reason="仅强化指定反射或局部锚点层次，其余区域保持柔和",
            )
        )
    return steps


def _build_clarity_asymmetry(ctx: _RecipeContext) -> list[AutoPlanStep]:
    steps: list[AutoPlanStep] = []
    if ctx.monochrome:
        preset = ctx.bw_filter or "neutral"
        steps.append(
            AutoPlanStep(
                key="base:bw_mix",
                display_name="黑白通道混合",
                operation=BlackAndWhiteMixAdjustment(preset=preset),
                mask=None,
                reason=f"保持黑白中性影调（滤镜 {preset}），突出清晰度分配而非色相干扰",
            )
        )
    steps.append(
        AutoPlanStep(
            key="base:filmic",
            display_name="胶片柔调",
            operation=FilmicToneEffect(
                strength=_clamp(0.84 * ctx.scale, 0.0, 1.0),
                black_lift=0.018,
                shadow_lift=0.20,
                highlight_rolloff=0.48,
                contrast=0.12,
                highlight_desaturation=0.0 if ctx.monochrome else 0.18,
            ),
            mask=None,
            reason="稳定全图影调底座，避免以死黑伪造清晰度反差",
        )
    )
    defined = ctx.regions.get("defined_region")
    if defined is not None:
        steps.append(
            AutoPlanStep(
                key="local:clarity_asymmetry",
                display_name="清晰度不对称增强",
                operation=ClarityEffect(
                    amount=_clamp(0.42 * ctx.scale, 0.0, 1.0),
                    radius=0.015,
                    shadow_protection=0.70,
                ),
                mask=defined.mask,
                reason=(
                    f"仅在指定清晰区域（覆盖 {defined.coverage * 100:.0f}%，{defined.method}）"
                    "正向提升保边微对比，蒙版外像素保持原样"
                ),
            )
        )
    else:
        ctx.skipped.append(
            "清晰度不对称增强：缺少 defined_region 蒙版，已跳过局部 ClarityEffect（拒绝全图盲目锐化或假模糊）"
        )
    _append_foreground_lift(steps, ctx.regions, 0.14 * ctx.scale, "轻托前景暗部纹理")
    _append_building_protect(steps, ctx.regions, -0.20 * ctx.scale)
    return steps


def _build_night_cold_warm(ctx: _RecipeContext) -> list[AutoPlanStep]:
    steps = [
        AutoPlanStep(
            key="base:filmic",
            display_name="胶片柔调",
            operation=FilmicToneEffect(
                strength=_clamp(0.85 * ctx.scale, 0.0, 1.0),
                black_lift=0.014,
                shadow_lift=0.18,
                highlight_rolloff=0.52,
                contrast=0.14,
                highlight_desaturation=0.16,
            ),
            mask=None,
            reason="克制抬黑保护夜景暗部纹理，柔化窗光高光肩部不刺眼",
        ),
        AutoPlanStep(
            key="base:split_tone",
            display_name="夜景冷暖分离",
            operation=SplitToneEffect(
                shadow_hue_deg=228.0,
                shadow_strength=_clamp(0.38 * ctx.scale, 0.0, 1.0),
                highlight_hue_deg=52.0,
                highlight_strength=_clamp(0.34 * ctx.scale, 0.0, 1.0),
                balance=-0.08,
                chroma_protection=0.75,
            ),
            mask=None,
            reason="暗部冷青蓝与亮部暖琥珀分离，保留现场光源结构与原有纯色",
        ),
        AutoPlanStep(
            key="base:vibrance",
            display_name="自然饱和度",
            operation=VibranceAdjustment(
                amount=_clamp(0.08 * ctx.scale, -1.0, 1.0),
                warm_protection=0.75,
            ),
            mask=None,
            reason="轻微维持深色层次色彩，防止暖窗光溢满画面",
        ),
    ]
    _append_foreground_lift(steps, ctx.regions, 0.16 * ctx.scale, "克制恢复夜景暗部纹理")
    _append_building_protect(steps, ctx.regions, -0.22 * ctx.scale)
    return steps


def _build_night_cyan_orange(ctx: _RecipeContext) -> list[AutoPlanStep]:
    steps = [
        AutoPlanStep(
            key="base:filmic",
            display_name="胶片柔调",
            operation=FilmicToneEffect(
                strength=_clamp(0.86 * ctx.scale, 0.0, 1.0),
                black_lift=0.015,
                shadow_lift=0.16,
                highlight_rolloff=0.54,
                contrast=0.12,
                highlight_desaturation=0.22,
            ),
            mask=None,
            reason="保持雨夜暗调氛围与柔和高光，避免糊黑和刺眼灯箱",
        ),
        AutoPlanStep(
            key="base:vibrance",
            display_name="低饱和控制",
            operation=VibranceAdjustment(
                amount=_clamp(-0.16 * ctx.scale, -1.0, 1.0),
                warm_protection=0.55,
            ),
            mask=None,
            reason="先收低整体彩度，避免青橙沦为高饱和撞色",
        ),
        AutoPlanStep(
            key="base:split_tone",
            display_name="青橙色彩分级",
            operation=SplitToneEffect(
                shadow_hue_deg=205.0,
                shadow_strength=_clamp(0.44 * ctx.scale, 0.0, 1.0),
                highlight_hue_deg=48.0,
                highlight_strength=_clamp(0.38 * ctx.scale, 0.0, 1.0),
                balance=-0.10,
                chroma_protection=0.78,
            ),
            mask=None,
            reason="青蓝阴影与橙黄高光分离，高彩度保护守住中性与原始色块",
        ),
    ]
    defined = ctx.regions.get("defined_region")
    if defined is not None:
        steps.append(
            AutoPlanStep(
                key="local:signage_clarity",
                display_name="局部灯光细节清晰度",
                operation=ClarityEffect(
                    amount=_clamp(0.24 * ctx.scale, 0.0, 1.0),
                    radius=0.014,
                    shadow_protection=0.85,
                ),
                mask=defined.mask,
                reason="仅强化招牌 / 灯光反射细节，高暗部抑噪避免放大夜景颗粒",
            )
        )
    _append_foreground_lift(steps, ctx.regions, 0.14 * ctx.scale, "轻抬前景暗部反光层次")
    _append_building_protect(steps, ctx.regions, -0.22 * ctx.scale)
    return steps


def _build_complex_color_layers(ctx: _RecipeContext) -> list[AutoPlanStep]:
    steps = [
        AutoPlanStep(
            key="base:filmic",
            display_name="胶片柔调",
            operation=FilmicToneEffect(
                strength=_clamp(0.84 * ctx.scale, 0.0, 1.0),
                black_lift=0.010,
                shadow_lift=0.12,
                highlight_rolloff=0.44,
                contrast=0.24,
                highlight_desaturation=0.18,
            ),
            mask=None,
            reason="保留扎实深影与明暗硬边分层，同时控制高光避免通道溢出",
        ),
        AutoPlanStep(
            key="base:vibrance",
            display_name="自然饱和度",
            operation=VibranceAdjustment(
                amount=_clamp(0.24 * ctx.scale, -1.0, 1.0),
                warm_protection=0.55,
            ),
            mask=None,
            reason="提升多色相撞色与暗部保色，高彩色域柔和压缩不发荧光",
        ),
        AutoPlanStep(
            key="base:split_tone",
            display_name="高彩保护色彩分级",
            operation=SplitToneEffect(
                shadow_hue_deg=230.0,
                shadow_strength=_clamp(0.12 * ctx.scale, 0.0, 1.0),
                highlight_hue_deg=55.0,
                highlight_strength=_clamp(0.14 * ctx.scale, 0.0, 1.0),
                balance=0.0,
                chroma_protection=0.90,
            ),
            mask=None,
            reason="极高彩度保护（0.90）只轻塑中性灰，避免染浑深阴影中的红黄绿纯色块",
        ),
    ]
    defined = ctx.regions.get("defined_region")
    clarity_amount = _clamp(0.22 * ctx.scale, 0.0, 1.0)
    if clarity_amount > 1e-9:
        steps.append(
            AutoPlanStep(
                key="local:layer_clarity" if defined is not None else "base:layer_clarity",
                display_name="硬边层次清晰度",
                operation=ClarityEffect(
                    amount=clarity_amount,
                    radius=0.012,
                    shadow_protection=0.75,
                ),
                mask=defined.mask if defined is not None else None,
                reason="保持色块边界与硬边层次清晰，软膝限幅防白边光晕",
            )
        )
    sky = ctx.regions.get("sky")
    if sky is not None:
        steps.append(
            AutoPlanStep(
                key="local:sky_tone",
                display_name="局部天空色调",
                operation=SkyToneEffect(
                    strength=_clamp(0.35 * ctx.scale, 0.0, 1.0),
                    deepen=0.38,
                    blue_depth=0.45,
                    horizon_warmth=0.20,
                    horizon=0.58,
                ),
                mask=sky.mask,
                reason=f"天空蒙版（覆盖 {sky.coverage * 100:.0f}%，{sky.method}）：稳住顶部冷色层",
            )
        )
    plant = ctx.regions.get("plant")
    if plant is not None:
        steps.append(
            AutoPlanStep(
                key="local:foliage",
                display_name="局部植被增强",
                operation=FoliageEffect(
                    strength=_clamp(0.28 * ctx.scale, 0.0, 1.0),
                    lushness=0.50,
                    deepen=0.20,
                ),
                mask=plant.mask,
                reason=f"植被蒙版（覆盖 {plant.coverage * 100:.0f}%，{plant.method}）：保留绿植色彩层",
            )
        )
    _append_building_protect(steps, ctx.regions, -0.22 * ctx.scale)
    return steps


@dataclass(frozen=True)
class _SubstyleRecipeConfig:
    subjects: tuple[str, ...]
    default_monochrome: bool | None
    builder: _RecipeBuilder


_RECIPE_REGISTRY: dict[str, _SubstyleRecipeConfig] = {
    "mono_quiet": _SubstyleRecipeConfig(
        subjects=("foreground", "building", "defined_region"),
        default_monochrome=True,
        builder=_build_mono_quiet,
    ),
    "mono_light_street": _SubstyleRecipeConfig(
        subjects=("foreground", "building", "defined_region"),
        default_monochrome=True,
        builder=_build_mono_light_street,
    ),
    "color_reflective_layers": _SubstyleRecipeConfig(
        subjects=("foreground", "sky", "defined_region"),
        default_monochrome=False,
        builder=_build_color_reflective_layers,
    ),
    "clarity_asymmetry": _SubstyleRecipeConfig(
        subjects=("defined_region", "foreground", "building"),
        default_monochrome=None,
        builder=_build_clarity_asymmetry,
    ),
    "night_cold_warm": _SubstyleRecipeConfig(
        subjects=("foreground", "building", "defined_region"),
        default_monochrome=False,
        builder=_build_night_cold_warm,
    ),
    "night_cyan_orange": _SubstyleRecipeConfig(
        subjects=("foreground", "building", "defined_region"),
        default_monochrome=False,
        builder=_build_night_cyan_orange,
    ),
    "complex_color_layers": _SubstyleRecipeConfig(
        subjects=("sky", "plant", "building", "defined_region"),
        default_monochrome=False,
        builder=_build_complex_color_layers,
    ),
}


def build_substyle_plan(
    substyle_id: str,
    image: ImageData,
    *,
    strength: float = 1.0,
    provider: MaskProvider | None = None,
    defined_region_mask: Mask | None = None,
    monochrome: bool | None = None,
    bw_filter: str | None = None,
    fallback_to_heuristic: bool = True,
    max_side: int = 720,
) -> SubstylePlan:
    """按指定子风格生成包含区域蒙版与非生成式节点的 :class:`SubstylePlan`。"""
    spec = get_substyle(substyle_id)
    if not isinstance(image, ImageData):
        raise TypeError("image 必须是 ImageData。")
    scale = validate_parameter(
        "strength", strength, minimum=_STRENGTH_MIN, maximum=_STRENGTH_MAX
    )
    if monochrome is not None and not isinstance(monochrome, bool):
        raise TypeError("monochrome 必须是 bool 或 None。")
    normalized_filter: str | None = None
    if bw_filter is not None:
        if (
            not isinstance(bw_filter, str)
            or bw_filter.strip().lower() not in ALLOWED_BW_PRESETS
        ):
            raise AdjustmentError(
                f"不支持的 bw_filter {bw_filter!r}；可用：{', '.join(ALLOWED_BW_PRESETS)}。"
            )
        normalized_filter = bw_filter.strip().lower()

    config = _RECIPE_REGISTRY[spec.id]
    if monochrome is not None:
        effective_monochrome = monochrome
    elif config.default_monochrome is not None:
        effective_monochrome = config.default_monochrome
    else:
        effective_monochrome = is_monochrome_image(image)

    planner = AutoMaskPlanner(
        provider=provider,
        fallback_to_heuristic=fallback_to_heuristic,
        max_side=max_side,
    )
    regions, skipped, _ = planner.detect_regions(
        image,
        subjects=config.subjects,
        monochrome=effective_monochrome,
        defined_region_mask=defined_region_mask,
    )
    skipped_list = list(skipped)
    if scale <= 0.0:
        skipped_list.append("strength=0：不添加任何编辑节点")
        return SubstylePlan(
            substyle_id=spec.id,
            display_name=spec.display_name,
            width=image.width,
            height=image.height,
            monochrome=effective_monochrome,
            provider_name=planner.provider_name,
            strength=scale,
            regions=regions,
            steps=(),
            skipped=tuple(skipped_list),
        )

    region_map = {region.key: region for region in regions}
    ctx = _RecipeContext(
        image=image,
        scale=scale,
        monochrome=effective_monochrome,
        bw_filter=normalized_filter,
        regions=region_map,
        skipped=skipped_list,
    )
    steps = config.builder(ctx)
    return SubstylePlan(
        substyle_id=spec.id,
        display_name=spec.display_name,
        width=image.width,
        height=image.height,
        monochrome=effective_monochrome,
        provider_name=planner.provider_name,
        strength=scale,
        regions=regions,
        steps=tuple(steps),
        skipped=tuple(skipped_list),
    )


def apply_substyle_plan(
    editor: "Editor",
    plan: SubstylePlan,
    *,
    replace_existing_style: bool = True,
) -> tuple[str, ...]:
    """把 :class:`SubstylePlan` 应用到 Editor（先守卫预检，再按需替换已有风格基底）。"""
    from ..core.editor import Editor

    if not isinstance(editor, Editor):
        raise TypeError("editor 必须是 Editor。")
    if not isinstance(plan, SubstylePlan):
        raise TypeError("plan 必须是 SubstylePlan。")
    if not isinstance(replace_existing_style, bool):
        raise TypeError("replace_existing_style 必须是 bool。")
    if (
        plan.width != editor.original.width
        or plan.height != editor.original.height
    ):
        raise ValueError(
            f"子风格方案尺寸 {plan.width}×{plan.height} 与当前原图 "
            f"{editor.original.width}×{editor.original.height} 不一致。"
        )
    if not plan.steps:
        return ()
    for step in plan.steps:
        decision = editor.guard.evaluate(step.operation)
        if not decision.allowed:
            raise ContentPolicyError(
                f"子风格 {plan.substyle_id!r} 中的操作 {step.operation.type_name!r} "
                f"被内容守卫拒绝：{decision.reason}",
                decision=decision,
            )
    if replace_existing_style:
        editor.remove_group_nodes("style:")
    group_tag = f"style:substyle:{plan.substyle_id}"
    node_ids: list[str] = []
    for step in plan.steps:
        node_ids.append(
            editor.add_adjustment(step.operation, mask=step.mask, group=group_tag)
        )
    return tuple(node_ids)


def apply_substyle(
    editor: "Editor",
    substyle_id: str,
    *,
    strength: float = 1.0,
    provider: MaskProvider | None = None,
    defined_region_mask: Mask | None = None,
    monochrome: bool | None = None,
    bw_filter: str | None = None,
    fallback_to_heuristic: bool = True,
    max_side: int = 720,
    replace_existing_style: bool = True,
) -> tuple[SubstylePlan, tuple[str, ...]]:
    """为编辑器原图规划并应用指定子风格，返回 ``(SubstylePlan, 新增节点 id 元组)``。"""
    from ..core.editor import Editor

    if not isinstance(editor, Editor):
        raise TypeError("editor 必须是 Editor。")
    plan = build_substyle_plan(
        substyle_id,
        editor.original,
        strength=strength,
        provider=provider,
        defined_region_mask=defined_region_mask,
        monochrome=monochrome,
        bw_filter=bw_filter,
        fallback_to_heuristic=fallback_to_heuristic,
        max_side=max_side,
    )
    node_ids = apply_substyle_plan(
        editor, plan, replace_existing_style=replace_existing_style
    )
    return plan, node_ids


__all__ = [
    "SubstylePlan",
    "apply_substyle",
    "apply_substyle_plan",
    "build_substyle_plan",
]
