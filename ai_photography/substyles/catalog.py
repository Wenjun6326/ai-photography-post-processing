"""子风格目录：把参考作品方向转成“操作逻辑 + 可校准度量”，而不是参数标签。

第九阶段先定义 7 个**运营意义上的子风格 ID**，每个 ID 都来自用户提供的视觉参考
方向，但不以摄影师名字命名预设，也不直接写死“某位摄影师的参数”：

* ``mono_quiet``：黑白 · 安静孤独（Rui Palha 方向）；
* ``mono_light_street``：黑白 · 光感街头（Dimpy Bhalotia / Pure Street 方向）；
* ``color_reflective_layers``：彩色 · 层次与反射（Saul Leiter 方向）；
* ``clarity_asymmetry``：清晰度不对称（Dario Bonetto / Urban Dissociation 方向）；
* ``night_cold_warm``：夜景 · 冷暖分离（Todd Hido 方向）；
* ``night_cyan_orange``：夜景 · 青橙低饱和（Lasse Erkola 方向）；
* ``complex_color_layers``：彩色 · 复杂撞色与硬边分层（Alex Webb 方向）。

每个子风格包含四类操作逻辑：暗部过渡策略、清晰度分配方式、冷暖面积比例、
色彩层次 / 硬边 / 反射。它们是**待校准的视觉假设**，不是已验证的艺术标准；
``key_metrics`` 指向 ``profile.py`` 中可测量的代理指标，供 ``calibration.py``
在用户本地参考集上估算稳定范围。

重要边界（不要让后续阶段误读）：

* 本模块**不提供图像配方 / 预设 / 新效果**；``implementation_status`` 当前均为
  ``constraints_only``，表示只有参考方向、操作逻辑与度量。尤其：仓库目前没有
  专用的 clarity（微对比 / 清晰度分配）效果，也没有冷暖分区 / split-tone 效果；
  因此 ``clarity_asymmetry`` 等子风格还不能“一键套用”，也不能用现有全局预设
  冒充。后续实现需要单独设计非生成式效果、蒙版与真实感验证；
* 不生成反射、雨雾、霓虹、遮挡、色块、光源或任何内容；参考中的这些元素如果
  原图没有，就不能补出来；
* 不训练模型、不写权重；校准只是从本地参考图计算描述统计，不是训练分类器；
* 不把子风格当作审美评分；约束通过也不代表作品“像某位摄影师”，只表示某些
  可测代理量落在参考集的观测包络内。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .errors import SubstyleError
from .profile import METRIC_INFO
from .references import get_reference, reference_names

OPERATION_DIMENSIONS: tuple[str, ...] = (
    "shadow_transition",
    "clarity_allocation",
    "warm_cool_area",
    "color_layering",
)
OPERATION_LABELS: dict[str, str] = {
    "shadow_transition": "暗部过渡策略",
    "clarity_allocation": "清晰度分配方式",
    "warm_cool_area": "冷暖面积比例",
    "color_layering": "色彩层次 / 硬边 / 反射",
}
IMPLEMENTATION_STATUSES: tuple[str, ...] = (
    "constraints_only",
    "recipe_available",
)
METRIC_ROLES: tuple[str, ...] = (
    "scene_admission",
    "adjustable",
)
METRIC_ROLE_LABELS: dict[str, str] = {
    "scene_admission": "场景准入指标",
    "adjustable": "后期可调目标",
}
MASK_ROLES: tuple[str, ...] = (
    "defined_region",
    "subject",
    "foreground",
    "building",
    "sky",
    "plant",
)


@dataclass(frozen=True)
class OperationLogic:
    """一个操作逻辑维度上的文字说明（待校准的视觉假设）。"""

    dimension: str
    guidance: str

    def __post_init__(self) -> None:
        if self.dimension not in OPERATION_DIMENSIONS:
            raise SubstyleError(
                f"OperationLogic.dimension 必须是 {OPERATION_DIMENSIONS!r} 之一，"
                f"实际得到 {self.dimension!r}。"
            )
        if not isinstance(self.guidance, str) or not self.guidance.strip():
            raise SubstyleError("OperationLogic.guidance 必须是非空字符串。")

    def to_dict(self) -> dict[str, str]:
        return {
            "dimension": self.dimension,
            "label": OPERATION_LABELS[self.dimension],
            "guidance": self.guidance,
        }


@dataclass(frozen=True)
class SubstyleSpec:
    """一个子风格 ID 的参考定义（不含执行配方）。

    Attributes:
        id: 稳定的小写下划线 ID（用于训练约束、校准文件与报告）。
        display_name: 中文显示名。
        summary: 这个子风格想解决什么视觉问题 / 看什么。
        reference_ids: 参考来源 ID（见 ``references.py``）。
        operation_logic: 四个维度的操作逻辑（四类假设）。
        key_metrics: 建议校准 / 追踪的度量名称（来自 ``profile.METRIC_INFO``）。
        required_masks: 需要的蒙版角色；如 ``("defined_region",)`` 表示需要
            “应更清晰区域”的蒙版。当前只作说明，缺失时校准会记录警告。
        implementation_status: ``constraints_only``（只有参考与度量，无配方）或
            ``recipe_available``（未来阶段实现配方后使用）。
        calibration_note: 校准 / 使用时的注意事项。
        notes: 其他边界说明。
    """

    id: str
    display_name: str
    summary: str
    reference_ids: tuple[str, ...]
    operation_logic: tuple[OperationLogic, ...]
    key_metrics: tuple[str, ...]
    scene_admission_metrics: tuple[str, ...] = ()
    adjustable_metrics: tuple[str, ...] = ()
    required_masks: tuple[str, ...] = ()
    implementation_status: str = "constraints_only"
    calibration_note: str = ""
    notes: str = ""

    def __post_init__(self) -> None:
        if (
            not isinstance(self.id, str)
            or not self.id
            or not all(ch.islower() or ch.isdigit() or ch == "_" for ch in self.id)
            or not self.id[0].isalpha()
        ):
            raise SubstyleError(
                "SubstyleSpec.id 必须以小写字母开头，只能包含小写字母、数字和下划线。"
            )
        for name in ("display_name", "summary"):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip():
                raise SubstyleError(f"SubstyleSpec.{name} 必须是非空字符串。")
        if not isinstance(self.reference_ids, tuple) or not self.reference_ids:
            raise SubstyleError("SubstyleSpec.reference_ids 必须是非空 tuple。")
        known_references = set(reference_names())
        for reference_id in self.reference_ids:
            if reference_id not in known_references:
                raise SubstyleError(
                    f"SubstyleSpec {self.id!r} 引用了未知参考来源 {reference_id!r}。"
                )
        if len(set(self.reference_ids)) != len(self.reference_ids):
            raise SubstyleError(f"SubstyleSpec {self.id!r} 的 reference_ids 有重复。")

        if not isinstance(self.operation_logic, tuple):
            raise SubstyleError("SubstyleSpec.operation_logic 必须是 tuple。")
        if any(not isinstance(item, OperationLogic) for item in self.operation_logic):
            raise SubstyleError("SubstyleSpec.operation_logic 的每一项必须是 OperationLogic。")
        dimensions = [item.dimension for item in self.operation_logic]
        if set(dimensions) != set(OPERATION_DIMENSIONS) or len(dimensions) != len(
            OPERATION_DIMENSIONS
        ):
            raise SubstyleError(
                f"SubstyleSpec {self.id!r} 必须完整覆盖且不重复四类操作逻辑："
                f"{OPERATION_DIMENSIONS!r}。"
            )

        if not isinstance(self.key_metrics, tuple) or not self.key_metrics:
            raise SubstyleError("SubstyleSpec.key_metrics 必须是非空 tuple。")
        if len(set(self.key_metrics)) != len(self.key_metrics):
            raise SubstyleError(f"SubstyleSpec {self.id!r} 的 key_metrics 有重复。")
        unknown_metrics = [name for name in self.key_metrics if name not in METRIC_INFO]
        if unknown_metrics:
            raise SubstyleError(
                f"SubstyleSpec {self.id!r} 引用了未知度量：{unknown_metrics!r}。"
            )

        for field_name in ("scene_admission_metrics", "adjustable_metrics"):
            group = getattr(self, field_name)
            if not isinstance(group, tuple) or any(not isinstance(item, str) for item in group):
                raise SubstyleError(f"SubstyleSpec.{field_name} 必须是字符串 tuple。")
            if len(set(group)) != len(group):
                raise SubstyleError(f"SubstyleSpec {self.id!r} 的 {field_name} 有重复。")
        key_set = set(self.key_metrics)
        scene_set = set(self.scene_admission_metrics)
        adjustable_set = set(self.adjustable_metrics)
        if not scene_set.issubset(key_set) or not adjustable_set.issubset(key_set):
            raise SubstyleError(
                f"SubstyleSpec {self.id!r} 的 scene_admission_metrics / adjustable_metrics 必须属于 key_metrics。"
            )
        if scene_set & adjustable_set:
            raise SubstyleError(
                f"SubstyleSpec {self.id!r} 的 scene_admission_metrics 与 adjustable_metrics 不能重叠。"
            )
        if (scene_set or adjustable_set) and (scene_set | adjustable_set) != key_set:
            raise SubstyleError(
                f"SubstyleSpec {self.id!r} 的两层指标必须完整划分 key_metrics。"
            )

        if not isinstance(self.required_masks, tuple):
            raise SubstyleError("SubstyleSpec.required_masks 必须是 tuple。")
        for role in self.required_masks:
            if role not in MASK_ROLES:
                raise SubstyleError(
                    f"SubstyleSpec {self.id!r} 的蒙版角色 {role!r} 不在 {MASK_ROLES!r} 中。"
                )
        if self.implementation_status not in IMPLEMENTATION_STATUSES:
            raise SubstyleError(
                f"SubstyleSpec.implementation_status 必须是 {IMPLEMENTATION_STATUSES!r} 之一。"
            )
        for name in ("calibration_note", "notes"):
            if not isinstance(getattr(self, name), str):
                raise SubstyleError(f"SubstyleSpec.{name} 必须是字符串。")

    def metric_role(self, metric: str) -> str:
        """返回指定度量在当前子风格中的层级角色（scene_admission 或 adjustable）。"""
        if metric not in self.key_metrics:
            raise SubstyleError(f"度量 {metric!r} 不是子风格 {self.id!r} 的 key_metrics 之一。")
        if metric in self.scene_admission_metrics:
            return "scene_admission"
        return "adjustable"

    def operation(self, dimension: str) -> OperationLogic:
        """读取某一维度的操作逻辑。

        Raises:
            SubstyleError: 维度未知。
        """
        for item in self.operation_logic:
            if item.dimension == dimension:
                return item
        raise SubstyleError(f"未知的操作逻辑维度 {dimension!r}。")

    def to_dict(self) -> dict[str, Any]:
        """转换为可严格 JSON 序列化的字典。"""
        return {
            "id": self.id,
            "display_name": self.display_name,
            "summary": self.summary,
            "reference_ids": list(self.reference_ids),
            "references": [
                {
                    "id": reference.id,
                    "person": reference.person,
                    "account_type": reference.account_type,
                }
                for reference in (get_reference(ref) for ref in self.reference_ids)
            ],
            "operation_logic": [item.to_dict() for item in self.operation_logic],
            "key_metrics": list(self.key_metrics),
            "scene_admission_metrics": list(self.scene_admission_metrics),
            "adjustable_metrics": list(self.adjustable_metrics),
            "required_masks": list(self.required_masks),
            "implementation_status": self.implementation_status,
            "calibration_note": self.calibration_note,
            "notes": self.notes,
        }


def _logic(
    shadow: str,
    clarity: str,
    warm_cool: str,
    color: str,
) -> tuple[OperationLogic, ...]:
    """按固定维度顺序构造四类操作逻辑。"""
    return (
        OperationLogic("shadow_transition", shadow),
        OperationLogic("clarity_allocation", clarity),
        OperationLogic("warm_cool_area", warm_cool),
        OperationLogic("color_layering", color),
    )


_SUBSTYLES: tuple[SubstyleSpec, ...] = (
    SubstyleSpec(
        id="mono_quiet",
        display_name="黑白 · 安静孤独",
        summary=(
            "黑白街头中的独处感：不靠高反差和死黑制造冲击，而是用有层次的暗部、"
            "克制的亮部与大面积负空间，把注意力留给人的比例、阴影方向与几何。"
        ),
        reference_ids=("rui_palha",),
        operation_logic=_logic(
            shadow=(
                "黑位可以较深，但暗部内部要读出层次、方向与人物轮廓；优先保住阴影渐变和"
                "受光边缘，避免大块死黑吞掉空间；也不要用抬黑把画面洗成灰雾。"
            ),
            clarity=(
                "清晰度优先给人物、受光边缘与几何结构，背景和暗部保持安静；不要全图强"
                "锐化或把微对比拉满。当前仓库没有专用 clarity（清晰度分配）效果，"
                "本子风格当前只能度量、校准，不能伪造配方。"
            ),
            warm_cool=(
                "黑白子风格不适用；保持中性灰，不自动上色、不自动加暖调；若原片带轻微"
                "色偏，是否中和由作者明确决定并记录。"
            ),
            color=(
                "无彩色层次；层次来自灰阶、负空间、光区形状与人物比例。不要把“黑白”"
                "简化成简单去饱和，也不要用高反差替代灰阶设计。"
            ),
        ),
        key_metrics=(
            "color.monochrome",
            "tone.luminance_p05",
            "tone.luminance_p25",
            "tone.shadow_span",
            "tone.deep_shadow_fraction",
            "tone.clipped_dark_fraction",
            "tone.shadow_fraction",
            "tone.luminance_p95",
            "tone.highlight_span",
            "tone.tonal_entropy_bits",
            "clarity.detail_energy_fine",
            "clarity.detail_share_shadow",
            "clarity.detail_share_highlight",
            "clarity.center_periphery_detail_ratio",
        ),
        scene_admission_metrics=(
            "tone.shadow_fraction",
            "tone.tonal_entropy_bits",
            "clarity.center_periphery_detail_ratio",
        ),
        adjustable_metrics=(
            "color.monochrome",
            "tone.luminance_p05",
            "tone.luminance_p25",
            "tone.shadow_span",
            "tone.deep_shadow_fraction",
            "tone.clipped_dark_fraction",
            "tone.luminance_p95",
            "tone.highlight_span",
            "clarity.detail_energy_fine",
            "clarity.detail_share_shadow",
            "clarity.detail_share_highlight",
        ),
        implementation_status="recipe_available",
        calibration_note=(
            "暗部与高光数值高度依赖拍摄场景；先按场景（强光 / 阴影 / 夜景）分组看稳定性，"
            "不要只取整体最小 / 最大值；已提供启发式非生成式配方，真实参考集校准 JSON 仍需用户本地生成。"
        ),
        notes=(
            "公开资料强调 Rui Palha 的几何、人的比例与里斯本街头；本项目未下载 / 分析"
            "具体作品，操作逻辑是待校准假设。"
        ),
    ),
    SubstyleSpec(
        id="mono_light_street",
        display_name="黑白 · 光感街头",
        summary=(
            "黑白街头中的强光、硬边、几何与瞬间动作：亮部有空气感，人物常以剪影或"
            "小比例出现；重点不是一味高对比，而是让光区形状、硬边与瞬间清楚。"
        ),
        reference_ids=("dimpy_bhalotia", "pure_street_photography"),
        operation_logic=_logic(
            shadow=(
                "受光面与阴影形成清楚的明暗块，但暗部仍留细节与方向；高光可为造型服务，"
                "但尽量保留余量；不要用全局硬对比制造“亮”，也不要让暗部变成无信息的黑洞。"
            ),
            clarity=(
                "清晰度优先给受光面、硬边几何与主体动作；暗部和留白可以更安静；避免"
                "全图过锐。当前没有专用 clarity 效果，先记录目标与度量。"
            ),
            warm_cool=(
                "黑白子风格不适用；保持中性灰，不自动上色、不自动暖调（除非作者明确选择"
                "并记录为另一个变体）。"
            ),
            color=(
                "无彩色层次；层次由明暗块、形状、瞬间与留白构成。高对比不是目的，"
                "“光感”来自亮部面积、边缘、空气感与瞬时动作。"
            ),
        ),
        key_metrics=(
            "color.monochrome",
            "tone.luminance_p05",
            "tone.luminance_p25",
            "tone.luminance_p95",
            "tone.highlight_span",
            "tone.highlight_fraction",
            "tone.clipped_bright_fraction",
            "tone.shadow_fraction",
            "tone.tonal_entropy_bits",
            "clarity.detail_energy_fine",
            "clarity.detail_share_highlight",
            "clarity.center_periphery_detail_ratio",
        ),
        scene_admission_metrics=(
            "tone.highlight_fraction",
            "tone.shadow_fraction",
            "tone.tonal_entropy_bits",
            "clarity.center_periphery_detail_ratio",
        ),
        adjustable_metrics=(
            "color.monochrome",
            "tone.luminance_p05",
            "tone.luminance_p25",
            "tone.luminance_p95",
            "tone.highlight_span",
            "tone.clipped_bright_fraction",
            "clarity.detail_energy_fine",
            "clarity.detail_share_highlight",
        ),
        implementation_status="recipe_available",
        calibration_note=(
            "“光感”受拍摄时间 / 天气影响很大；黑白街头的高光比例与硬边程度差异可能"
            "很大，建议多场景、多时段取样；已提供启发式非生成式配方，真实参考集校准 JSON 仍需用户本地生成。"
        ),
        notes=(
            "参考 Dimpy Bhalotia 的个人作品流与 Pure Street Photography 策展平台；"
            "平台是补充观察来源，不要当成单一作者风格；本项目未下载 / 分析具体作品。"
        ),
    ),
    SubstyleSpec(
        id="color_reflective_layers",
        display_name="彩色 · 层次与反射",
        summary=(
            "不靠高饱和或糖果色取胜：通过画面已有的反射、玻璃、雨雪、前后景遮挡与"
            "柔和色块形成层次；中低彩度中保留红 / 黄 / 蓝的局部锚点，整体可以有"
            "一点雾感与柔和过渡。"
        ),
        reference_ids=("saul_leiter_instagram", "saul_leiter_foundation"),
        operation_logic=_logic(
            shadow=(
                "暗部偏柔和、可略抬，为玻璃 / 反射 / 半透明层留出可读空间；避免死黑吞掉"
                "内部层次；高光柔和过渡，不追求硬白；用暗部开口、暗部跨度与高光跨度观察。"
            ),
            clarity=(
                "清晰度可偏向反射 / 玻璃后的色彩块、近景形状或局部锚点；前景遮挡可比内部"
                "层次更柔；不要把全图锐化，也不要用假景深 / 生成式模糊制造层次。当前没有"
                "专用 clarity 效果；不能生成反射或遮挡。"
            ),
            warm_cool=(
                "暖色与冷色并存，但常是局部锚点（红 / 黄 vs 蓝 / 青），大量中性 / 灰区"
                "作为留白；不要全局加暖或加冷。用暖 / 冷面积、面积比、暖高光 / 冷阴影比例"
                "记录，并同时看中性比例，防止“满屏染色”。"
            ),
            color=(
                "颜色层次来自已有的重叠平面、反射、雨雪与色块；调色只能强化已有关系；"
                "保持中低彩度与灰区，避免高饱和溢出、暗部统一染蓝或红黄过火。色相熵可作"
                "复杂度参考，但低彩 + 柔和关系比高熵更重要。"
            ),
        ),
        key_metrics=(
            "color.mean_chroma",
            "color.chroma_p95",
            "color.colored_fraction",
            "color.neutral_area_fraction",
            "color.warm_area_fraction",
            "color.cool_area_fraction",
            "color.warm_cool_balance",
            "color.warm_highlight_fraction",
            "color.cool_shadow_fraction",
            "color.hue_entropy_bits",
            "tone.luminance_p05",
            "tone.highlight_span",
            "clarity.detail_share_shadow",
            "clarity.detail_share_highlight",
        ),
        scene_admission_metrics=(
            "color.colored_fraction",
            "color.neutral_area_fraction",
            "color.warm_area_fraction",
            "color.cool_area_fraction",
            "color.hue_entropy_bits",
        ),
        adjustable_metrics=(
            "color.mean_chroma",
            "color.chroma_p95",
            "color.warm_cool_balance",
            "color.warm_highlight_fraction",
            "color.cool_shadow_fraction",
            "tone.luminance_p05",
            "tone.highlight_span",
            "clarity.detail_share_shadow",
            "clarity.detail_share_highlight",
        ),
        implementation_status="recipe_available",
        calibration_note=(
            "Leiter 的作品横跨彩色 / 黑白、强反射与柔焦；不要把全部作品混成一个子风格。"
            "建议只挑“彩色层次与反射”样本；已提供启发式非生成式配方，真实参考集校准 JSON 仍需用户本地生成。"
        ),
        notes=(
            "Saul Leiter 的 Instagram 分享页是纪念性质、非本人运营；官方基金会是更权威"
            "的档案来源。两者仅作视觉参考；本项目未下载 / 分析具体作品。"
        ),
    ),
    SubstyleSpec(
        id="clarity_asymmetry",
        display_name="清晰度不对称",
        summary=(
            "清晰度不是全图均匀分配：把可读的边缘与细节留给承载情绪的动机（人物、"
            "屏幕、反射、光斑等），周围保持更低微对比、更安静。参考 Urban Dissociation "
            "的黑白系列：反射与屏幕光有时比人物本身更清晰。"
        ),
        reference_ids=("dario_bonetto",),
        operation_logic=_logic(
            shadow=(
                "深影可以保留，但不要把清晰度差异建立在死黑上；暗部纹理与轮廓仍需可读；"
                "观察暗部跨度与死黑面积，避免整图硬对比把空间压平。"
            ),
            clarity=(
                "核心逻辑：用蒙版标出“应当更清晰”的动机（人物 / 屏幕 / 反射 / 光斑等），"
                "让该区域的蒙版内外细节比、中央 / 外围细节比高于周围；周围可以更安静，"
                "但不得用生成式模糊 / 背景替换。当前仓库没有专用 clarity 效果，因此本子"
                "风格暂时只提供度量与约束，不提供执行配方。"
            ),
            warm_cool=(
                "参考系列以黑白为主；不以冷暖作为分离主轴。若做彩色变体，需要单独收集"
                "样本并重新校准冷暖关系。"
            ),
            color=(
                "层次来自清晰度差异、反射 / 屏幕的图层感与明暗组织；不要用高饱和或重色调"
                "掩盖清晰度分配；黑白参考应保持中性（可用单色指标检查参考集一致性）。"
            ),
        ),
        key_metrics=(
            "color.monochrome",
            "clarity.mask_coverage",
            "clarity.mask_detail_energy",
            "clarity.nonmask_detail_energy",
            "clarity.mask_detail_ratio",
            "clarity.center_periphery_detail_ratio",
            "clarity.detail_energy_fine",
            "clarity.detail_share_shadow",
            "clarity.detail_share_highlight",
            "tone.shadow_span",
            "tone.tonal_entropy_bits",
        ),
        scene_admission_metrics=(
            "clarity.mask_coverage",
            "tone.tonal_entropy_bits",
        ),
        adjustable_metrics=(
            "color.monochrome",
            "clarity.mask_detail_energy",
            "clarity.nonmask_detail_energy",
            "clarity.mask_detail_ratio",
            "clarity.center_periphery_detail_ratio",
            "clarity.detail_energy_fine",
            "clarity.detail_share_shadow",
            "clarity.detail_share_highlight",
            "tone.shadow_span",
        ),
        required_masks=("defined_region",),
        implementation_status="recipe_available",
        calibration_note=(
            "必须为每张参考图提供“应更清晰区域”的蒙版（可用 --mask-dir 或显式 masks）；"
            "缺少蒙版时 mask_* 指标不会校准，配方也不会对整图盲目锐化；真实参考集校准 JSON 仍需用户本地生成。"
        ),
        notes=(
            "参考 Dario Bonetto 的 Urban Dissociation 系列；公开介绍指出反射 / 屏幕光"
            "常比人物更清晰。本项目未下载 / 分析具体作品；具体比例需用本地参考集校准。"
        ),
    ),
    SubstyleSpec(
        id="night_cold_warm",
        display_name="夜景 · 冷暖分离",
        summary=(
            "夜间郊区 / 室内外：室外暗部面积大但有层次与纹理，整体偏冷或中性；少量"
            "暖色光（窗、灯）面积不大但明亮，成为情绪锚点；暖光不溢满画面，冷区不"
            "统一染蓝。"
        ),
        reference_ids=("todd_hido",),
        operation_logic=_logic(
            shadow=(
                "夜景外层可以暗，但暗部纹理与深色层次要保留；允许较深对比，避免死黑；"
                "抬黑 / 托阴影要克制，别把夜景洗灰。观察暗部开口、暗部跨度、死黑面积与"
                "暗部细节占比。"
            ),
            clarity=(
                "暗部和室外环境保持安静但可读；窗 / 灯 / 室内可保留更多细节与边缘；"
                "避免全图降噪成塑料或锐化过度。当前没有专用 clarity 效果，先记录目标"
                "与度量，不冒充已实现。"
            ),
            warm_cool=(
                "暖色（窗 / 灯）通常面积小、亮度高；冷色 / 中性暗部面积大、亮度低。"
                "用暖 / 冷面积、面积平衡、暖高光比例、冷阴影比例观察；避免全局暖调或"
                "全局蓝调，也避免把暖色铺满画面。"
            ),
            color=(
                "冷暖分离优先于高饱和；深色中保留色彩差异，暖光保持自然（钠灯橙 / "
                "室内黄），不要凭空添加光源 / 替换窗户；夜景的暖窗光是现场已有内容，"
                "算法只能强化，不能生成。"
            ),
        ),
        key_metrics=(
            "tone.luminance_p05",
            "tone.deep_shadow_fraction",
            "tone.shadow_fraction",
            "tone.shadow_span",
            "tone.luminance_p95",
            "tone.highlight_span",
            "color.mean_chroma",
            "color.warm_area_fraction",
            "color.cool_area_fraction",
            "color.warm_cool_balance",
            "color.warm_highlight_fraction",
            "color.cool_shadow_fraction",
            "clarity.detail_share_shadow",
        ),
        scene_admission_metrics=(
            "tone.shadow_fraction",
            "color.warm_area_fraction",
            "color.cool_area_fraction",
        ),
        adjustable_metrics=(
            "tone.luminance_p05",
            "tone.deep_shadow_fraction",
            "tone.shadow_span",
            "tone.luminance_p95",
            "tone.highlight_span",
            "color.mean_chroma",
            "color.warm_cool_balance",
            "color.warm_highlight_fraction",
            "color.cool_shadow_fraction",
            "clarity.detail_share_shadow",
        ),
        implementation_status="recipe_available",
        calibration_note=(
            "Hido 的 Homes at Night 包含不同季节 / 天气 / 灯光；暖窗面积与亮度差异大。"
            "建议按“有窗光 / 少窗光 / 无窗光”分组；已提供启发式非生成式配方，真实参考集校准 JSON 仍需用户本地生成。"
        ),
        notes=(
            "参考 Todd Hido 的 Homes at Night / Interiors / Landscapes；公开评论指出"
            "其夜景使用现场已有光源、未额外布光。本项目不下载作品、不生成光源。"
        ),
    ),
    SubstyleSpec(
        id="night_cyan_orange",
        display_name="夜景 · 青橙低饱和",
        summary=(
            "日本街头夜景、电车、便利店、雨夜与灯箱：整体低饱和、偏暗，青蓝阴影与"
            "橙黄灯光形成识别度；湿地面 / 雨雾 / 反光提供层次，而不是高彩度撞色。"
        ),
        reference_ids=("lasse_erkola",),
        operation_logic=_logic(
            shadow=(
                "整体偏暗、低饱和；暗部要保留层次与细节，避免死黑；高光柔和不刺眼，"
                "雨夜反光有层次；不要把“暗调”做成一片没有信息的糊黑。"
            ),
            clarity=(
                "灯光 / 招牌 / 反射处保留更多细节；背景与雨雾可以更柔；避免全图锐化；"
                "当前无专用 clarity 效果，先度量并等待后续实现。"
            ),
            warm_cool=(
                "青蓝阴影面积通常较大，橙黄暖光面积较小但明亮；两者并存而不互相淹没；"
                "保留中性 / 其他颜色，不要把全图染成青橙。用暖 / 冷面积与面积平衡、暖高光"
                "与冷阴影比例记录。"
            ),
            color=(
                "低饱和暗调 + 局部青橙；避免高彩度撞色；善用已有灯光、反射、雨雾；"
                "不能生成霓虹、雨、雾或反光。同时看平均彩度、P95 彩度与色相熵，防止"
                "调色过火或色彩过散。"
            ),
        ),
        key_metrics=(
            "tone.luminance_p05",
            "tone.deep_shadow_fraction",
            "tone.shadow_fraction",
            "tone.luminance_p95",
            "color.mean_chroma",
            "color.chroma_p95",
            "color.warm_area_fraction",
            "color.cool_area_fraction",
            "color.warm_cool_balance",
            "color.warm_highlight_fraction",
            "color.cool_shadow_fraction",
            "color.hue_entropy_bits",
            "clarity.detail_share_highlight",
        ),
        scene_admission_metrics=(
            "tone.shadow_fraction",
            "color.warm_area_fraction",
            "color.cool_area_fraction",
            "color.hue_entropy_bits",
        ),
        adjustable_metrics=(
            "tone.luminance_p05",
            "tone.deep_shadow_fraction",
            "tone.luminance_p95",
            "color.mean_chroma",
            "color.chroma_p95",
            "color.warm_cool_balance",
            "color.warm_highlight_fraction",
            "color.cool_shadow_fraction",
            "clarity.detail_share_highlight",
        ),
        implementation_status="recipe_available",
        calibration_note=(
            "参考以 Instagram 为主，场景（车站 / 街道 / 便利店 / 雨夜 / 雾天）差异大；"
            "建议分场景收集本地样本；已提供启发式非生成式配方，真实参考集校准 JSON 仍需用户本地生成。"
        ),
        notes=(
            "Lasse Erkola 主要发布于 Instagram；本项目未抓取作品，具体数值需本地参考集"
            "校准；雨夜 / 霓虹 / 反光原图没有时不能生成。"
        ),
    ),
    SubstyleSpec(
        id="complex_color_layers",
        display_name="彩色 · 复杂撞色与硬边分层",
        summary=(
            "复杂彩色街头：多个色相、色块与明暗层同时出现，边界清楚、撞色强，深阴影"
            "中仍保有色彩；高彩度不是均匀铺满，而是色块 / 层次互相挤压、彼此咬合。"
        ),
        reference_ids=("alex_webb",),
        operation_logic=_logic(
            shadow=(
                "深阴影可以更硬、更黑，但应保留色彩与内部层次；不要用抬黑把暗部压平；"
                "高光与暗部都可较硬（硬边分层），避免拉成灰平对比。"
            ),
            clarity=(
                "层次边界与硬边需要清楚；可接受较高的全局细节 / 微对比，但要避免过锐化"
                "白边、光晕与脏噪；当前没有专用 clarity 效果，先定义度量与约束，"
                "不冒充已实现。"
            ),
            warm_cool=(
                "冷暖可以同时大面积出现（红 / 黄 vs 蓝 / 青），不追求单一暖或单一冷；"
                "用面积、面积平衡与高光 / 阴影中的冷暖比例记录；避免把复杂撞色统一成"
                "一个色调。"
            ),
            color=(
                "高色相多样性 + 高彩度但受控：保留多色相、暗部保色、高光降彩，避免荧光"
                "与通道溢出；层次来自已有色块、遮挡与明暗层；不能生成遮挡或色块。"
                "同时看色相熵、平均 / P95 彩度与死黑面积，不只看饱和度。"
            ),
        ),
        key_metrics=(
            "color.mean_chroma",
            "color.chroma_p95",
            "color.colored_fraction",
            "color.hue_entropy_bits",
            "color.hue_entropy_normalized",
            "color.warm_area_fraction",
            "color.cool_area_fraction",
            "color.warm_cool_balance",
            "tone.deep_shadow_fraction",
            "tone.shadow_fraction",
            "tone.luminance_p95",
            "tone.tonal_entropy_bits",
            "clarity.detail_energy_fine",
            "clarity.center_periphery_detail_ratio",
        ),
        scene_admission_metrics=(
            "color.colored_fraction",
            "color.hue_entropy_bits",
            "color.hue_entropy_normalized",
            "color.warm_area_fraction",
            "color.cool_area_fraction",
            "tone.shadow_fraction",
            "tone.tonal_entropy_bits",
        ),
        adjustable_metrics=(
            "color.mean_chroma",
            "color.chroma_p95",
            "color.warm_cool_balance",
            "tone.deep_shadow_fraction",
            "tone.luminance_p95",
            "clarity.detail_energy_fine",
            "clarity.center_periphery_detail_ratio",
        ),
        implementation_status="recipe_available",
        calibration_note=(
            "高复杂度撞色很大程度上依赖现场构图与光线；数值高不代表风格成立。"
            "已提供启发式非生成式配方，真实参考集校准 JSON 仍需用户本地生成。"
        ),
        notes=(
            "参考 Alex Webb 与 Rebecca Norris Webb 的联合账号及个人网站；账号含展览 / "
            "出版信息，不全是街头作品，取样时需筛选；本项目未下载 / 分析具体作品。"
        ),
    ),
)

_SUBSTYLES_BY_ID: dict[str, SubstyleSpec] = {spec.id: spec for spec in _SUBSTYLES}
if len(_SUBSTYLES_BY_ID) != len(_SUBSTYLES):  # pragma: no cover - 开发期保护
    raise SubstyleError("子风格 ID 重复。")


def list_substyles() -> tuple[SubstyleSpec, ...]:
    """按展示顺序返回全部子风格定义。"""
    return _SUBSTYLES


def get_substyle(substyle_id: str) -> SubstyleSpec:
    """按 ID 获取子风格定义。

    Raises:
        SubstyleError: ID 未知或不是字符串。
    """
    if not isinstance(substyle_id, str):
        raise SubstyleError("substyle_id 必须是字符串。")
    spec = _SUBSTYLES_BY_ID.get(substyle_id.strip())
    if spec is None:
        raise SubstyleError(
            f"未知的子风格 {substyle_id!r}；可用：{', '.join(_SUBSTYLES_BY_ID)}。"
        )
    return spec


def substyle_names() -> tuple[str, ...]:
    """全部子风格 ID（按展示顺序）。"""
    return tuple(spec.id for spec in _SUBSTYLES)


def reference_substyles(reference_id: str) -> tuple[SubstyleSpec, ...]:
    """返回引用了某个参考来源的全部子风格。"""
    get_reference(reference_id)  # 校验存在
    return tuple(spec for spec in _SUBSTYLES if reference_id in spec.reference_ids)


__all__ = [
    "IMPLEMENTATION_STATUSES",
    "MASK_ROLES",
    "METRIC_ROLES",
    "METRIC_ROLE_LABELS",
    "OPERATION_DIMENSIONS",
    "OPERATION_LABELS",
    "OperationLogic",
    "SubstyleSpec",
    "get_substyle",
    "list_substyles",
    "reference_substyles",
    "substyle_names",
]
