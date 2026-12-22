"""自动蒙版与局部规划（"根据照片自主使用蒙版"）。

两层能力：

1. **蒙版从哪来**：``AutoMaskPlanner`` 优先使用调用方提供的
   :class:`~ai_photography.masks.providers.MaskProvider`（本地训练的分割模型，或
   :class:`~ai_photography.masks.directory.DirectoryMaskProvider` 读取外部蒙版）；
   未提供或提供器失败时，按配置回退到
   :class:`~ai_photography.masks.heuristic.HeuristicMaskProvider`（无模型经典 CV）。
2. **蒙版怎么用**：规划器根据照片自动决定是否以及在哪里使用蒙版，生成
   :class:`AutoEditPlan`（普通调整 / 效果节点 + 可选蒙版），再由
   :func:`apply_auto_plan` / :meth:`AutoEditPlan.apply` 预先经过内容守卫预检后
   逐节点写入 Editor（历史、审计、撤销重做、工程与训练样本照常生效）。

默认规则（保守、非生成式）：

* **黑白图像**：保持黑白；不使用天空 / 植被等彩色处理；先中和轻微色偏，再用
  温和胶片柔调；若检测到前景 / 建筑蒙版，仅对前景局部托举、对建筑局部收高光；
* **彩色图像**：以 ``natural``（胶片柔调 + OKLab 自然饱和度 + 轻微柔光）为柔和
  基底；只对检测到的天空做局部色调、对植被做选择性增强、对前景 / 暗部做局部
  托举、对模型提供的建筑蒙版做轻微高光保护；
* **没有可靠区域就不套蒙版**：天空 / 植被 / 前景 / 建筑的覆盖率必须在阈值区间内；
  黑白图像不调用颜色启发式；没有提供器时建筑不猜测；
* **不改内容**：所有操作仍是已登记的非生成式调整 / 效果；蒙版只是作用范围权重；
  不替换天空、不生成物体、不重绘；`ContentGuard`、审计与训练样本照常生效。

自动规划是确定性的工程规则（启发式 + 可插拔模型），不是审美评分或 LLM 自主
Agent；"自主"指程序根据图像自动选择蒙版与局部方案，用户仍可预览、改参、关闭或
替换为人工蒙版。详见 ``docs/auto-masks.md``。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from ..adjustments import (
    ALLOWED_BW_PRESETS,
    Adjustment,
    AdjustmentError,
    BlackAndWhiteMixAdjustment,
    HighlightsShadowsAdjustment,
    SaturationAdjustment,
    VibranceAdjustment,
)
from ..adjustments.base import validate_parameter
from ..core.image import ImageData
from ..effects import (
    FilmicToneEffect,
    FoliageEffect,
    SkyToneEffect,
    SoftGlowEffect,
)
from ..looks import get_look
from .adapt import AutoToneStats, analyze_auto_tone
from ..masks import (
    HeuristicMaskProvider,
    Mask,
    MaskError,
    MaskManager,
    MaskProvider,
    MaskSubject,
)
from ..masks.heuristic import is_monochrome_image
from ..protection.content_guard import ContentPolicyError

if TYPE_CHECKING:
    from ..core.editor import Editor

_DEFAULT_MAX_SIDE = 720
_DEFAULT_MIN_SKY = 0.04
_DEFAULT_MAX_SKY = 0.80
_DEFAULT_MIN_PLANT = 0.02
_DEFAULT_MAX_PLANT = 0.70
_DEFAULT_MIN_FOREGROUND = 0.03
_DEFAULT_MAX_FOREGROUND = 0.85
_DEFAULT_MIN_BUILDING = 0.03
_DEFAULT_MAX_BUILDING = 0.80

_HEURISTIC_SKY_METHOD = "heuristic:sky-color"
_HEURISTIC_PLANT_METHOD = "heuristic:foliage-hue"
_HEURISTIC_FOREGROUND_METHOD = "heuristic:dark-region"


@dataclass(frozen=True)
class AutoMaskRegion:
    """自动检测到的一个区域及其蒙版。

    Attributes:
        key: 稳定区域标识：``sky`` / ``plant`` / ``foreground`` / ``building``。
        display_name: 中文显示名。
        subject: 对应 ``MaskSubject``（用于模型 / 外部蒙版接口）。
        mask: 原图尺寸的 :class:`Mask` 权重图。
        coverage: 蒙版平均权重（0–1），用于判断区域是否足够明确。
        method: 来源，例如 ``provider:MySkyModel`` / ``heuristic:dark-region``。
        note: 可选说明（例如模型失败后回退启发式）。
    """

    key: str
    display_name: str
    subject: MaskSubject | None
    mask: Mask
    coverage: float
    method: str
    note: str = ""

    def to_dict(self) -> dict[str, Any]:
        """转换为 JSON 友好字典（不含原始蒙版数组）。"""
        return {
            "key": self.key,
            "display_name": self.display_name,
            "coverage": round(float(self.coverage), 6),
            "method": self.method,
            "note": self.note,
            "mask": self.mask.summary(),
        }


@dataclass(frozen=True)
class AutoPlanStep:
    """自动规划中的一个编辑节点（可带蒙版）。"""

    key: str
    display_name: str
    operation: Adjustment
    mask: Mask | None
    reason: str

    @property
    def masked(self) -> bool:
        """该节点是否作用在蒙版区域上。"""
        return self.mask is not None

    def to_dict(self) -> dict[str, Any]:
        """转换为 JSON 友好字典。"""
        return {
            "key": self.key,
            "display_name": self.display_name,
            "reason": self.reason,
            "masked": self.masked,
            "operation": self.operation.to_dict(),
            "mask": self.mask.summary() if self.mask is not None else None,
        }


@dataclass(frozen=True)
class AutoEditPlan:
    """自动蒙版与局部调整计划：可预览、可审计、可应用。

    Attributes:
        width: 原图宽度。
        height: 原图高度。
        monochrome: 是否判定为黑白 / 近黑白图像。
        provider_name: 使用的蒙版来源（``heuristic`` 或模型 / 外部提供器名称）。
        base: 影调基底：``natural``（彩色）或 ``monochrome``（黑白）。
        regions: 检测到的区域与蒙版。
        steps: 计划应用的操作（含蒙版）；顺序即应用顺序。
        skipped: 跳过原因列表（例如"黑白图像不做彩色处理"、"覆盖率过低"）。
        adapt: 根据照片状态得到的自适应力度；``strength=0`` 时仍会分析。
    """

    width: int
    height: int
    monochrome: bool
    provider_name: str
    base: str
    regions: tuple[AutoMaskRegion, ...]
    steps: tuple[AutoPlanStep, ...]
    skipped: tuple[str, ...]
    adapt: AutoToneStats | None = None

    @property
    def node_count(self) -> int:
        """计划中的编辑节点数量。"""
        return len(self.steps)

    @property
    def masked_node_count(self) -> int:
        """计划中带蒙版的节点数量。"""
        return sum(1 for step in self.steps if step.masked)

    @property
    def region_keys(self) -> tuple[str, ...]:
        """检测到的区域标识（按检测顺序）。"""
        return tuple(region.key for region in self.regions)

    def to_dict(self) -> dict[str, Any]:
        """转换为 JSON 友好字典（严格可序列化，不含原始数组）。"""
        return {
            "schema": "auto-plan/1",
            "width": self.width,
            "height": self.height,
            "monochrome": self.monochrome,
            "provider": self.provider_name,
            "base": self.base,
            "node_count": self.node_count,
            "masked_node_count": self.masked_node_count,
            "regions": [region.to_dict() for region in self.regions],
            "steps": [step.to_dict() for step in self.steps],
            "skipped": list(self.skipped),
            "adapt": None if self.adapt is None else self.adapt.to_dict(),
        }

    def describe_lines(self) -> tuple[str, ...]:
        """人类可读的计划摘要（CLI / 交互台 / 日志使用）。"""
        lines = [
            f"自动蒙版方案：{self.width}×{self.height}；"
            f"{'黑白' if self.monochrome else '彩色'}图像；"
            f"蒙版来源：{self.provider_name}；影调基底：{self.base}",
        ]
        if self.adapt is not None:
            state = "已较好，降低处理力度" if self.adapt.already_good else "需要修复，保持处理力度"
            lines.append(
                f"自适应：{state}；基底增益 {self.adapt.base_gain:.2f}，"
                f"阴影增益 {self.adapt.shadow_gain:.2f}，彩度增益 {self.adapt.vibrance_gain:.2f}"
            )
        if self.regions:
            lines.append("检测到的区域：")
            for region in self.regions:
                note = f"；{region.note}" if region.note else ""
                lines.append(
                    f"  - {region.display_name}（{region.key}）：覆盖 "
                    f"{region.coverage * 100:.1f}%，来源 {region.method}{note}"
                )
        else:
            lines.append("检测到的区域：无")
        if self.steps:
            lines.append("计划节点：")
            for step in self.steps:
                scope = "＋蒙版局部" if step.masked else "全局"
                lines.append(
                    f"  - {step.display_name}（{step.operation.type_name}，{scope}）："
                    f"{step.reason}"
                )
        else:
            lines.append("计划节点：无（不应用任何编辑）")
        if self.skipped:
            lines.append("跳过 / 未检测到：")
            for reason in self.skipped:
                lines.append(f"  - {reason}")
        return tuple(lines)

    def apply(
        self,
        editor: "Editor",
        *,
        replace_existing_style: bool = True,
    ) -> tuple[str, ...]:
        """把计划应用到 Editor；等价于 :func:`apply_auto_plan`。"""
        return apply_auto_plan(
            editor, self, replace_existing_style=replace_existing_style
        )


class AutoMaskPlanner:
    """根据照片自动选择蒙版与局部调整的规划器（启发式 + 可插拔模型）。

    Args:
        provider: 可选的 :class:`MaskProvider`（训练好的分割模型，或
            :class:`DirectoryMaskProvider` 外部蒙版）。省略时只使用启发式。
        fallback_to_heuristic: 当提供器失败 / 缺少某个类别时，是否回退到启发式
            （天空 / 植被 / 前景）；建筑无启发式，仍会跳过。默认 True。
        max_side: 启发式蒙版的长边上限，默认 720。
        min_sky_coverage / max_sky_coverage: 天空区域覆盖率阈值，默认 4%–80%。
        min_plant_coverage / max_plant_coverage: 植被阈值，默认 2%–70%。
        min_foreground_coverage / max_foreground_coverage: 前景 / 暗部阈值，默认 3%–85%。
        min_building_coverage / max_building_coverage: 建筑阈值，默认 3%–80%。

    Raises:
        TypeError: ``provider`` 不是 MaskProvider 实现，或 ``fallback_to_heuristic`` 非法。
        ValueError: 覆盖率阈值之间的大小关系非法，或 ``max_side`` 非法。
        AdjustmentError: 覆盖率阈值超出 [0, 1]。
    """

    def __init__(
        self,
        provider: MaskProvider | None = None,
        *,
        fallback_to_heuristic: bool = True,
        max_side: int = _DEFAULT_MAX_SIDE,
        min_sky_coverage: float = _DEFAULT_MIN_SKY,
        max_sky_coverage: float = _DEFAULT_MAX_SKY,
        min_plant_coverage: float = _DEFAULT_MIN_PLANT,
        max_plant_coverage: float = _DEFAULT_MAX_PLANT,
        min_foreground_coverage: float = _DEFAULT_MIN_FOREGROUND,
        max_foreground_coverage: float = _DEFAULT_MAX_FOREGROUND,
        min_building_coverage: float = _DEFAULT_MIN_BUILDING,
        max_building_coverage: float = _DEFAULT_MAX_BUILDING,
    ) -> None:
        if provider is not None and not isinstance(provider, MaskProvider):
            raise TypeError("provider 必须实现 MaskProvider 协议（提供 predict 方法）。")
        if not isinstance(fallback_to_heuristic, bool):
            raise TypeError("fallback_to_heuristic 必须是 bool。")
        self.provider = provider
        self.fallback_to_heuristic = fallback_to_heuristic
        self._heuristic = HeuristicMaskProvider(max_side=max_side)
        bounds = {
            "sky": (min_sky_coverage, max_sky_coverage),
            "plant": (min_plant_coverage, max_plant_coverage),
            "foreground": (min_foreground_coverage, max_foreground_coverage),
            "building": (min_building_coverage, max_building_coverage),
        }
        for label, (minimum, maximum) in bounds.items():
            for name, value in (
                (f"min_{label}_coverage", minimum),
                (f"max_{label}_coverage", maximum),
            ):
                validate_parameter(name, value, minimum=0.0, maximum=1.0)
            if minimum >= maximum:
                raise ValueError(
                    f"{label} 的最小覆盖率必须小于最大覆盖率（{minimum} >= {maximum}）。"
                )
        self._bounds = bounds
        self._provider_name = self._resolve_provider_name(provider)
        self._provider_method = (
            f"provider:{self._provider_name}" if provider is not None else "heuristic"
        )

    @staticmethod
    def _resolve_provider_name(provider: MaskProvider | None) -> str:
        if provider is None:
            return "heuristic"
        if isinstance(provider, HeuristicMaskProvider):
            return "heuristic"
        name = getattr(provider, "name", None)
        if isinstance(name, str) and name.strip():
            return name.strip()
        return type(provider).__name__

    @property
    def provider_name(self) -> str:
        """当前使用的蒙版来源名称。"""
        return self._provider_name

    def detect_regions(
        self,
        image: ImageData,
        *,
        subjects: Sequence[str] | None = None,
        monochrome: bool | None = None,
        defined_region_mask: Mask | None = None,
    ) -> tuple[tuple[AutoMaskRegion, ...], tuple[str, ...], bool]:
        """按需检测指定区域蒙版（不生成编辑步骤，供上层子风格或自动方案调用）。"""
        if not isinstance(image, ImageData):
            raise TypeError("image 必须是 ImageData。")
        if monochrome is not None and not isinstance(monochrome, bool):
            raise TypeError("monochrome 必须是 bool 或 None。")
        if defined_region_mask is not None:
            if not isinstance(defined_region_mask, Mask):
                raise TypeError("defined_region_mask 必须是 Mask 或 None。")
            if (
                defined_region_mask.width != image.width
                or defined_region_mask.height != image.height
            ):
                raise MaskError(
                    f"defined_region_mask 尺寸 {defined_region_mask.width}×{defined_region_mask.height} "
                    f"与图像 {image.width}×{image.height} 不一致。"
                )

        default_subjects = ("sky", "plant", "foreground", "building")
        requested = default_subjects if subjects is None else tuple(subjects)
        allowed_keys = frozenset({"sky", "plant", "foreground", "building", "defined_region"})
        unknown = [key for key in requested if key not in allowed_keys]
        if unknown:
            raise ValueError(f"不支持的区域标识：{unknown!r}；可用：{sorted(allowed_keys)}。")

        detected_monochrome = is_monochrome_image(image)
        effective_monochrome = (
            detected_monochrome if monochrome is None else monochrome
        )
        custom = self.provider is not None
        spec_map = {
            "sky": ("天空", MaskSubject.SKY, True, _HEURISTIC_SKY_METHOD, True),
            "plant": ("植被", MaskSubject.PLANT, True, _HEURISTIC_PLANT_METHOD, True),
            "foreground": (
                "前景 / 暗部",
                MaskSubject.FOREGROUND,
                False,
                _HEURISTIC_FOREGROUND_METHOD,
                True,
            ),
            "building": ("建筑", MaskSubject.BUILDING, False, "", False),
        }
        regions: list[AutoMaskRegion] = []
        skipped: list[str] = []

        for key in dict.fromkeys(requested):
            if key == "defined_region":
                region, skip_note = self._detect_defined_region(image, defined_region_mask)
                if region is not None:
                    regions.append(region)
                elif skip_note:
                    skipped.append(skip_note)
                continue

            display_name, subject, color_only, heuristic_method, heuristic_supported = spec_map[key]
            minimum, maximum = self._bounds[key]
            if color_only and effective_monochrome:
                skipped.append(
                    f"{display_name}：黑白方案保持黑白，不做彩色局部处理（未使用颜色启发式）"
                    if not detected_monochrome
                    else f"{display_name}：黑白图像保持黑白，不做彩色局部处理（未使用颜色启发式）"
                )
                continue

            mask: Mask | None = None
            method = ""
            note = ""
            primary_error = ""

            if custom:
                try:
                    assert self.provider is not None
                    mask = MaskManager.from_provider(
                        image, self.provider, subject, name=f"auto_{key}"
                    )
                    method = self._provider_method
                except MaskError as exc:
                    primary_error = str(exc).strip().rstrip("。")

            if mask is None and heuristic_supported:
                if (not custom) or self.fallback_to_heuristic:
                    try:
                        mask = MaskManager.from_provider(
                            image,
                            self._heuristic,
                            subject,
                            name=f"auto_{key}",
                        )
                        method = heuristic_method
                        if custom and primary_error:
                            note = f"提供器未提供该类别（{primary_error}），已回退启发式"
                    except MaskError as exc:
                        if not primary_error:
                            primary_error = str(exc)

            if mask is None:
                if custom and primary_error:
                    reason = f"提供器 {self._provider_name} 未提供：{primary_error}"
                    if heuristic_supported and not self.fallback_to_heuristic:
                        reason += "；已关闭启发式回退"
                    elif not heuristic_supported:
                        reason += "；该类别无启发式回退，需接入对应分割模型 / 外部蒙版"
                elif not heuristic_supported:
                    reason = (
                        "未提供分割模型 / 外部蒙版；启发式不支持建筑语义识别"
                        "（可接入 MaskProvider 或 DirectoryMaskProvider）"
                    )
                else:
                    reason = "启发式未生成可用蒙版"
                skipped.append(f"{display_name}：{reason}")
                continue

            coverage = float(mask.weights.mean())
            if coverage < minimum:
                skipped.append(
                    f"{display_name}：覆盖 {coverage * 100:.1f}% 低于阈值 "
                    f"{minimum * 100:.0f}%，不套蒙版"
                )
                continue
            if coverage > maximum:
                skipped.append(
                    f"{display_name}：覆盖 {coverage * 100:.1f}% 高于阈值 "
                    f"{maximum * 100:.0f}%，定位过于宽泛，不套蒙版"
                )
                continue
            regions.append(
                AutoMaskRegion(
                    key=key,
                    display_name=display_name,
                    subject=subject,
                    mask=mask,
                    coverage=coverage,
                    method=method,
                    note=note,
                )
            )

        return tuple(regions), tuple(skipped), effective_monochrome

    def _detect_defined_region(
        self, image: ImageData, defined_region_mask: Mask | None
    ) -> tuple[AutoMaskRegion | None, str]:
        if defined_region_mask is not None:
            coverage = float(defined_region_mask.weights.mean())
            if coverage <= 1e-6:
                return None, "指定清晰区域：传入的 defined_region 蒙版权重全为 0，跳过"
            return (
                AutoMaskRegion(
                    key="defined_region",
                    display_name="指定清晰区域",
                    subject=MaskSubject.DEFINED_REGION,
                    mask=defined_region_mask,
                    coverage=coverage,
                    method="explicit:defined_region",
                ),
                "",
            )
        if self.provider is not None:
            for candidate_subject in (MaskSubject.DEFINED_REGION, MaskSubject.SUBJECT):
                try:
                    mask = MaskManager.from_provider(
                        image,
                        self.provider,
                        candidate_subject,
                        name="auto_defined_region",
                    )
                    coverage = float(mask.weights.mean())
                    if coverage <= 1e-6:
                        return None, "指定清晰区域：提供器返回全零蒙版，跳过"
                    return (
                        AutoMaskRegion(
                            key="defined_region",
                            display_name="指定清晰区域",
                            subject=candidate_subject,
                            mask=mask,
                            coverage=coverage,
                            method=self._provider_method,
                        ),
                        "",
                    )
                except MaskError:
                    continue
        return (
            None,
            "指定清晰区域：未提供 defined_region 蒙版或外部模型主体蒙版；不猜测、不对整图盲目锐化",
        )

    def _detect_regions(
        self,
        image: ImageData,
        *,
        monochrome_override: bool | None = None,
    ) -> tuple[tuple[AutoMaskRegion, ...], tuple[str, ...], bool]:
        return self.detect_regions(image, monochrome=monochrome_override)

    def detect(
        self,
        image: ImageData,
        *,
        monochrome: bool | None = None,
    ) -> tuple[tuple[AutoMaskRegion, ...], tuple[str, ...], bool]:
        """检测可用区域，不生成编辑计划。

        Returns:
            ``(regions, skipped, monochrome)``；``regions`` 只包含覆盖率在阈值内、
            来源可靠的区域。不修改图像。
        """
        return self.detect_regions(image, monochrome=monochrome)

    def plan(
        self,
        image: ImageData,
        *,
        strength: float = 1.0,
        monochrome: bool | None = None,
        bw_filter: str = "neutral",
    ) -> AutoEditPlan:
        """根据照片生成自动蒙版与局部编辑计划（不修改 Editor）。

        Args:
            image: 只读输入图像。
            strength: 整体强度，范围 [0, 1.5]；0 表示检测但不添加任何节点。
            monochrome: 可选布尔覆盖：``None``（默认）按图像彩度自动判定是否黑白；
                ``True`` 强制按黑白局部方案处理（彩色原图用 ``BlackAndWhiteMixAdjustment``
                结合 ``bw_filter`` 转为黑白）；``False`` 强制按彩色方案处理。
            bw_filter: 强制黑白或选用黑白滤镜时的通道混合预设（``"neutral"`` /
                ``"red_filter"`` / ``"orange_filter"`` / ``"yellow_filter"`` /
                ``"green_filter"``），默认 ``"neutral"``。

        Returns:
            :class:`AutoEditPlan`；可先 ``describe_lines()`` / ``to_dict()`` 预览，
            通过 :meth:`AutoEditPlan.apply` 或 :func:`apply_auto_plan` 应用。

        Raises:
            TypeError: 输入类型错误。
            AdjustmentError: ``strength`` 或 ``bw_filter`` 非法。
        """
        if not isinstance(image, ImageData):
            raise TypeError("image 必须是 ImageData。")
        if monochrome is not None and not isinstance(monochrome, bool):
            raise TypeError("monochrome 必须是 bool 或 None。")
        if not isinstance(bw_filter, str) or bw_filter.strip().lower() not in ALLOWED_BW_PRESETS:
            raise AdjustmentError(
                f"不支持的 bw_filter {bw_filter!r}；可用：{', '.join(ALLOWED_BW_PRESETS)}。"
            )
        normalized_bw_filter = bw_filter.strip().lower()
        scale = validate_parameter("strength", strength, minimum=0.0, maximum=1.5)
        detected_monochrome = is_monochrome_image(image)
        regions, skipped, effective_monochrome = self._detect_regions(
            image, monochrome_override=monochrome
        )
        adapt = analyze_auto_tone(image)
        base = "monochrome" if effective_monochrome else "natural"
        steps: list[AutoPlanStep] = []
        skipped_list = list(skipped)
        if adapt.already_good:
            skipped_list.append("照片影调与色彩已较均衡，自动降低处理力度以避免过度处理")

        if scale <= 0.0:
            skipped_list.append("strength=0：不添加任何编辑节点")
            return AutoEditPlan(
                width=image.width,
                height=image.height,
                monochrome=effective_monochrome,
                provider_name=self._provider_name,
                base=base,
                regions=regions,
                steps=(),
                skipped=tuple(skipped_list),
                adapt=adapt,
            )

        # 1) 全局柔和基底：先让画面没有死黑 / 硬高光，再由局部蒙版做"只改该改的地方"。
        if effective_monochrome:
            # 原图本身已是黑白且未指定滤镜时保持 SaturationAdjustment(-1.0) 中和轻微色偏；
            # 若原图是彩色被强制转为黑白，或显式指定了有色黑白滤镜，则使用 BlackAndWhiteMixAdjustment。
            if (not detected_monochrome) or normalized_bw_filter != "neutral":
                steps.append(
                    AutoPlanStep(
                        key="base:bw_mix",
                        display_name="黑白通道混合",
                        operation=BlackAndWhiteMixAdjustment(preset=normalized_bw_filter),
                        mask=None,
                        reason=(
                            f"黑白转换（滤镜：{normalized_bw_filter}）：按色相通道权重将画面转为"
                            "有层次的纯正黑白"
                        ),
                    )
                )
            else:
                steps.append(
                    AutoPlanStep(
                        key="base:neutralize",
                        display_name="黑白中和",
                        operation=SaturationAdjustment(amount=-1.0),
                        mask=None,
                        reason="黑白图像：先中和轻微色偏，保持纯黑白",
                    )
                )
            filmic_strength = min(1.0, 0.85 * scale * adapt.base_gain)
            if filmic_strength > 1e-9:
                steps.append(
                    AutoPlanStep(
                        key="base:filmic",
                        display_name="胶片柔调",
                        operation=FilmicToneEffect(
                            strength=filmic_strength,
                            black_lift=0.020,
                            shadow_lift=0.16 * adapt.shadow_gain,
                            highlight_rolloff=0.44 * max(adapt.highlight_gain, 0.55),
                            contrast=0.08,
                            highlight_desaturation=0.0,
                        ),
                        mask=None,
                        reason="黑白基底：轻抬黑位 / 托阴影 / 柔和肩部（逐像素、无光晕）",
                    )
                )
            glow_strength = min(1.0, 0.03 * scale * adapt.glow_gain)
            if glow_strength > 1e-9:
                steps.append(
                    AutoPlanStep(
                        key="base:glow",
                        display_name="柔光辉光",
                        operation=SoftGlowEffect(
                            strength=glow_strength, threshold=0.72, radius=0.045
                        ),
                        mask=None,
                        reason="轻微柔光，让黑白高光更柔（无内容生成）",
                    )
                )
        else:
            preset = get_look("natural")
            filmic_strength = min(1.0, preset.filmic_strength * scale * adapt.base_gain)
            if filmic_strength > 1e-9:
                steps.append(
                    AutoPlanStep(
                        key="base:filmic_tone",
                        display_name="胶片柔调",
                        operation=FilmicToneEffect(
                            strength=filmic_strength,
                            black_lift=preset.filmic_black_lift,
                            shadow_lift=preset.filmic_shadow_lift * adapt.shadow_gain,
                            highlight_rolloff=preset.filmic_highlight_rolloff
                            * max(adapt.highlight_gain, 0.55),
                            contrast=preset.filmic_contrast,
                            highlight_desaturation=preset.filmic_highlight_desaturation,
                        ),
                        mask=None,
                        reason="彩色基底（自然预设）：按照片状态自适应胶片柔调",
                    )
                )
            vibrance_amount = preset.vibrance * scale * adapt.vibrance_gain
            if abs(vibrance_amount) > 1e-9:
                steps.append(
                    AutoPlanStep(
                        key="base:vibrance",
                        display_name="自然饱和度",
                        operation=VibranceAdjustment(
                            amount=min(1.0, vibrance_amount),
                            warm_protection=0.65,
                        ),
                        mask=None,
                        reason="彩色基底：按当前彩度自适应自然饱和度，保护暖色",
                    )
                )
            glow_strength = min(1.0, preset.glow * scale * adapt.glow_gain)
            if glow_strength > 1e-9:
                steps.append(
                    AutoPlanStep(
                        key="base:soft_glow",
                        display_name="柔光辉光",
                        operation=SoftGlowEffect(
                            strength=glow_strength, threshold=0.74, radius=0.04
                        ),
                        mask=None,
                        reason="彩色基底：轻微柔光；已均衡照片会跳过以免发雾",
                    )
                )

        region_by_key = {region.key: region for region in regions}

        # 2) 局部蒙版：前景托举 / 建筑高光保护 / 天空色调 / 植被增强。
        foreground = region_by_key.get("foreground")
        if foreground is not None:
            # 前景蒙版只做温和的局部托举（约 +0.05 线性光），避免把暗部整体抬成灰雾；
            # 基底胶片柔调负责消除死黑，局部蒙版负责"只把前景 / 暗部再打开一点"。
            shadow_amount = validate_parameter(
                "shadows", 0.24 * scale * adapt.shadow_gain, minimum=-1.0, maximum=1.0
            )
            if shadow_amount > 1e-9:
                steps.append(
                    AutoPlanStep(
                        key="local:foreground_lift",
                        display_name="局部托举前景 / 暗部",
                        operation=HighlightsShadowsAdjustment(shadows=shadow_amount),
                        mask=foreground.mask,
                        reason=(
                            f"前景 / 暗部蒙版（覆盖 {foreground.coverage * 100:.0f}%，"
                            f"{foreground.method}）：只局部托举暗部，不额外提亮其他区域"
                        ),
                    )
                )

        building = region_by_key.get("building")
        if building is not None:
            highlight_amount = validate_parameter(
                "highlights",
                -0.28 * scale * adapt.highlight_gain,
                minimum=-1.0,
                maximum=1.0,
            )
            if highlight_amount < -1e-9:
                steps.append(
                    AutoPlanStep(
                        key="local:building_protect",
                        display_name="局部保护建筑高光",
                        operation=HighlightsShadowsAdjustment(
                            highlights=highlight_amount
                        ),
                        mask=building.mask,
                        reason=(
                            f"建筑蒙版（覆盖 {building.coverage * 100:.0f}%，"
                            f"{building.method}）：轻微收高光，保护窗框 / 墙面层次"
                        ),
                    )
                )

        sky = region_by_key.get("sky")
        if sky is not None:
            sky_strength = min(1.0, 0.55 * scale * adapt.sky_gain)
            if sky_strength > 1e-9:
                steps.append(
                    AutoPlanStep(
                        key="local:sky_tone",
                        display_name="局部天空色调",
                        operation=SkyToneEffect(
                            strength=sky_strength,
                            deepen=0.42,
                            blue_depth=0.52,
                            horizon_warmth=0.28,
                            horizon=0.58,
                        ),
                        mask=sky.mask,
                        reason=(
                            f"天空蒙版（覆盖 {sky.coverage * 100:.0f}%，{sky.method}）："
                            "只对已检测到的天空做柔和色调，不替换云层 / 不生成天空"
                        ),
                    )
                )

        plant = region_by_key.get("plant")
        if plant is not None:
            foliage_strength = min(1.0, 0.38 * scale * adapt.foliage_gain)
            if foliage_strength > 1e-9:
                steps.append(
                    AutoPlanStep(
                        key="local:foliage",
                        display_name="局部植被增强",
                        operation=FoliageEffect(
                            strength=foliage_strength,
                            lushness=0.55,
                            deepen=0.22,
                        ),
                        mask=plant.mask,
                        reason=(
                            f"植被蒙版（覆盖 {plant.coverage * 100:.0f}%，{plant.method}）："
                            "只对已检测到的植被做选择性增强，不增删植物"
                        ),
                    )
                )

        return AutoEditPlan(
            width=image.width,
            height=image.height,
            monochrome=effective_monochrome,
            provider_name=self._provider_name,
            base=base,
            regions=regions,
            steps=tuple(steps),
            skipped=tuple(skipped_list),
            adapt=adapt,
        )


def auto_plan(
    image: ImageData,
    *,
    provider: MaskProvider | None = None,
    strength: float = 1.0,
    monochrome: bool | None = None,
    bw_filter: str = "neutral",
    **planner_options: Any,
) -> AutoEditPlan:
    """便捷函数：用默认 :class:`AutoMaskPlanner` 生成自动蒙版编辑计划。

    Args:
        image: 只读输入图像。
        provider: 可选模型 / 外部蒙版提供器；省略时使用启发式。
        strength: 整体强度 [0, 1.5]。
        monochrome: 可选布尔覆盖：None 自动判定；True 强制黑白局部方案；False 强制彩色。
        bw_filter: 黑白通道混合滤镜预设，默认 ``"neutral"``。
        **planner_options: 传给 :class:`AutoMaskPlanner` 的其他选项（如
            ``fallback_to_heuristic`` / ``max_side`` / 覆盖率阈值）。

    Returns:
        :class:`AutoEditPlan`；不修改图像，不自动写入 Editor。
    """
    planner = AutoMaskPlanner(provider=provider, **planner_options)
    return planner.plan(
        image,
        strength=strength,
        monochrome=monochrome,
        bw_filter=bw_filter,
    )


def apply_auto_plan(
    editor: "Editor",
    plan: AutoEditPlan,
    *,
    replace_existing_style: bool = True,
) -> tuple[str, ...]:
    """把自动计划应用到 Editor：先守卫预检，再按需替换已有风格基底并逐节点写入历史 / 审计。"""
    from ..core.editor import Editor

    if not isinstance(editor, Editor):
        raise TypeError("editor 必须是 Editor。")
    if not isinstance(plan, AutoEditPlan):
        raise TypeError("plan 必须是 AutoEditPlan。")
    if not isinstance(replace_existing_style, bool):
        raise TypeError("replace_existing_style 必须是 bool。")
    if (
        plan.width != editor.original.width
        or plan.height != editor.original.height
    ):
        raise ValueError(
            f"自动计划尺寸 {plan.width}×{plan.height} 与当前原图 "
            f"{editor.original.width}×{editor.original.height} 不一致。"
        )
    if not plan.steps:
        return ()
    for step in plan.steps:
        decision = editor.guard.evaluate(step.operation)
        if not decision.allowed:
            raise ContentPolicyError(
                f"自动方案中的操作 {step.operation.type_name!r} 被内容守卫拒绝："
                f"{decision.reason}",
                decision=decision,
            )
    if replace_existing_style:
        editor.remove_group_nodes("style:")
    group_tag = f"style:auto:{plan.base}"
    node_ids: list[str] = []
    for step in plan.steps:
        node_ids.append(
            editor.add_adjustment(step.operation, mask=step.mask, group=group_tag)
        )
    return tuple(node_ids)


__all__ = [
    "AutoEditPlan",
    "AutoMaskPlanner",
    "AutoMaskRegion",
    "AutoPlanStep",
    "apply_auto_plan",
    "auto_plan",
]
