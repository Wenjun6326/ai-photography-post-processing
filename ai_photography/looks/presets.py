"""风格预设与用户偏好（确定性、非生成式、可审计）。

风格不是用大模型"生成"的：每个预设都是若干已登记调整 / 效果的**固定配方**
（曝光、高光阴影、白平衡、对比度、饱和度、植被、黄金时刻、阳光、柔光）。
用户可以：

* 选择预设（自然 / 鲜明 / 浓郁 / 暖阳 / 电影 / 通透 / 戏剧）；
* 用 ``strength`` 调整整体力度（0 关闭，1 标准，最高 1.5 更大胆）；
* 用 ``StylePreference`` 在预设计算结果上追加个人偏好（饱和度、对比度、
  暖度、光晕、植被、阳光），部分用户可以更高饱和，部分用户可以更高对比。

所有结果仍然通过 ``Editor.add_adjustment`` 写入普通节点（可撤销、可关闭、
有审计、可进入训练样本），不会绕过内容守卫，也不会生成或替换图像内容。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..adjustments.base import AdjustmentError, validate_parameter

PREFERENCE_FIELDS: tuple[str, ...] = (
    "saturation",
    "contrast",
    "warmth",
    "glow",
    "foliage",
    "sunlight",
)
PREFERENCE_LIMIT = 0.5
STRENGTH_MIN = 0.0
STRENGTH_MAX = 1.5


@dataclass(frozen=True)
class StylePreference:
    """用户偏好增量；在预设力度缩放后的参数上做加法，并限制到合法范围。

    每个字段范围为 [-0.5, 0.5]，默认 0（不改变预设）。例如：

    * ``StylePreference(saturation=0.20, contrast=0.15)``：希望更饱和、更高对比；
    * ``StylePreference(saturation=-0.15)``：希望更克制、更自然；
    * ``StylePreference(foliage=0.25, sunlight=0.20)``：希望植被更绿、阳光更亮。

    这些偏好只影响对应节点的强度 / 参数，不改变项目原则，也不修改原始照片。
    """

    saturation: float = 0.0
    contrast: float = 0.0
    warmth: float = 0.0
    glow: float = 0.0
    foliage: float = 0.0
    sunlight: float = 0.0

    def __post_init__(self) -> None:
        for name in PREFERENCE_FIELDS:
            value = validate_parameter(
                name,
                getattr(self, name),
                minimum=-PREFERENCE_LIMIT,
                maximum=PREFERENCE_LIMIT,
            )
            object.__setattr__(self, name, value)

    def to_dict(self) -> dict[str, float]:
        """转换为 JSON 友好的字典。"""
        return {name: float(getattr(self, name)) for name in PREFERENCE_FIELDS}

    @classmethod
    def from_dict(cls, data: dict[str, Any] | None) -> "StylePreference":
        """从字典构造（只接受已知字段；None 表示全 0）。"""
        if data is None:
            return cls()
        if not isinstance(data, dict):
            raise AdjustmentError("preference 必须是对象或 None。")
        unknown = sorted(set(data) - set(PREFERENCE_FIELDS))
        if unknown:
            raise AdjustmentError(f"preference 包含未知字段：{unknown!r}。")
        return cls(**data)


@dataclass(frozen=True)
class LookPreset:
    """一个可复现的风格配方（基础参数；实际值 = 基础值 × strength + 偏好）。

    Attributes:
        name: 预设英文名（小写字母 / 数字 / 下划线）。
        display_name: 中文显示名。
        description: 风格说明与适用场景。
        exposure_ev: 曝光补偿（EV），范围 [-2, 10]。
        highlights / shadows: 高光 / 阴影增量，范围 [-1, 1]。
        temperature: 白平衡色温偏移，范围 [-1, 1]（正值偏暖）。
        contrast: 对比度增量，范围 [-1, 1]。
        saturation: 饱和度增量，范围 [-1, 1]。
        foliage: 植被增强强度，范围 [0, 1]。
        golden_hour: 黄金时刻强度，范围 [0, 1]。
        sunlight: 程序化阳光强度，范围 [0, 1]。
        glow: 柔光辉光强度，范围 [0, 1]。
    """

    name: str
    display_name: str
    description: str
    exposure_ev: float = 0.0
    highlights: float = 0.0
    shadows: float = 0.0
    temperature: float = 0.0
    contrast: float = 0.0
    saturation: float = 0.0
    foliage: float = 0.0
    golden_hour: float = 0.0
    sunlight: float = 0.0
    glow: float = 0.0

    def __post_init__(self) -> None:
        if (
            not isinstance(self.name, str)
            or not self.name
            or not all(ch.islower() or ch.isdigit() or ch == "_" for ch in self.name)
            or not self.name[0].isalpha()
        ):
            raise AdjustmentError(
                "LookPreset.name 必须以小写字母开头，只能包含小写字母、数字和下划线。"
            )
        if not isinstance(self.display_name, str) or not self.display_name.strip():
            raise AdjustmentError("LookPreset.display_name 必须是非空字符串。")
        if not isinstance(self.description, str) or not self.description.strip():
            raise AdjustmentError("LookPreset.description 必须是非空字符串。")
        ranges = {
            "exposure_ev": (-2.0, 10.0),
            "highlights": (-1.0, 1.0),
            "shadows": (-1.0, 1.0),
            "temperature": (-1.0, 1.0),
            "contrast": (-1.0, 1.0),
            "saturation": (-1.0, 1.0),
            "foliage": (0.0, 1.0),
            "golden_hour": (0.0, 1.0),
            "sunlight": (0.0, 1.0),
            "glow": (0.0, 1.0),
        }
        for name, (minimum, maximum) in ranges.items():
            value = validate_parameter(
                name, getattr(self, name), minimum=minimum, maximum=maximum
            )
            object.__setattr__(self, name, value)

    def to_dict(self) -> dict[str, Any]:
        """转换为 JSON 友好的字典（供工具 / CLI / 文档展示）。"""
        return {
            "name": self.name,
            "display_name": self.display_name,
            "description": self.description,
            "exposure_ev": self.exposure_ev,
            "highlights": self.highlights,
            "shadows": self.shadows,
            "temperature": self.temperature,
            "contrast": self.contrast,
            "saturation": self.saturation,
            "foliage": self.foliage,
            "golden_hour": self.golden_hour,
            "sunlight": self.sunlight,
            "glow": self.glow,
        }


_LOOKS: tuple[LookPreset, ...] = (
    LookPreset(
        name="natural",
        display_name="自然",
        description="克制的基础优化：轻压高光、轻抬阴影、极少对比与柔光，尽量保持原始观感。",
        exposure_ev=0.01,
        highlights=-0.10,
        shadows=0.06,
        contrast=0.03,
        glow=0.05,
    ),
    LookPreset(
        name="vivid",
        display_name="鲜明",
        description="更明快通透：适度提高对比与饱和度，提亮阴影并让植被更绿；适合旅行、花卉、日常记录。",
        exposure_ev=0.02,
        highlights=-0.16,
        shadows=0.10,
        temperature=-0.02,
        contrast=0.12,
        saturation=0.18,
        foliage=0.32,
        golden_hour=0.04,
        glow=0.08,
    ),
    LookPreset(
        name="rich",
        display_name="浓郁",
        description="高对比、高饱和的浓郁风格：压高光、加深层次、强化植被与暖调光感；适合花木、人物与色彩丰富的场景。",
        highlights=-0.22,
        shadows=0.07,
        temperature=0.03,
        contrast=0.22,
        saturation=0.22,
        foliage=0.40,
        golden_hour=0.08,
        glow=0.12,
    ),
    LookPreset(
        name="golden",
        display_name="暖阳",
        description="阳光感更强的暖调：金色时刻氛围 + 右上角程序化阳光光晕 + 暖白平衡与柔光；适合逆光、黄昏、花卉与开阔场景。",
        exposure_ev=0.02,
        highlights=-0.18,
        shadows=0.10,
        temperature=0.18,
        contrast=0.08,
        saturation=0.10,
        foliage=0.25,
        golden_hour=0.28,
        sunlight=0.36,
        glow=0.16,
    ),
    LookPreset(
        name="cinematic",
        display_name="电影",
        description="偏冷阴影、较高对比与克制的饱和度，配轻微暖光与光晕；适合叙事、街景、建筑与情绪化画面。",
        exposure_ev=-0.03,
        highlights=-0.26,
        shadows=0.05,
        temperature=-0.07,
        contrast=0.20,
        saturation=-0.05,
        foliage=0.18,
        golden_hour=0.10,
        sunlight=0.14,
        glow=0.10,
    ),
    LookPreset(
        name="airy",
        display_name="通透",
        description="明亮、轻盈、阴影通透：提高曝光与阴影、压低对比、轻微增饱和；适合人像、室内与日系清新风格。",
        exposure_ev=0.09,
        highlights=-0.12,
        shadows=0.20,
        temperature=-0.03,
        saturation=0.06,
        foliage=0.12,
        glow=0.09,
    ),
    LookPreset(
        name="dramatic",
        display_name="戏剧",
        description="大胆但仍然写实：强对比、压高光、加深阴影、较高饱和度与明显阳光光晕；适合需要强烈光影氛围的画面。",
        exposure_ev=-0.03,
        highlights=-0.30,
        shadows=-0.10,
        temperature=0.05,
        contrast=0.28,
        saturation=0.14,
        foliage=0.22,
        golden_hour=0.16,
        sunlight=0.28,
        glow=0.12,
    ),
)

_LOOKS_BY_NAME: dict[str, LookPreset] = {preset.name: preset for preset in _LOOKS}
if len(_LOOKS_BY_NAME) != len(_LOOKS):  # pragma: no cover - 开发期保护
    raise RuntimeError("风格预设名称重复。")


def list_looks() -> tuple[LookPreset, ...]:
    """按展示顺序返回全部风格预设。"""
    return _LOOKS


def get_look(look: str | LookPreset) -> LookPreset:
    """按名称或预设对象返回 :class:`LookPreset`。

    Raises:
        AdjustmentError: 名称未知或不是预设对象。
    """
    if isinstance(look, LookPreset):
        return look
    if not isinstance(look, str):
        raise AdjustmentError("look 必须是预设名称或 LookPreset。")
    preset = _LOOKS_BY_NAME.get(look.strip().lower())
    if preset is None:
        raise AdjustmentError(
            f"未知的风格预设 {look!r}；可用预设：{', '.join(_LOOKS_BY_NAME)}。"
        )
    return preset


def look_names() -> tuple[str, ...]:
    """全部风格预设名称（按展示顺序）。"""
    return tuple(preset.name for preset in _LOOKS)
