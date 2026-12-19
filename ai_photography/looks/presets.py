"""风格预设与用户偏好（确定性、非生成式、感知友好）。

第七阶段在第六阶段"大胆但写实"的基础上，依据摄影 / 电影调色与视觉感知研究重做
了预设的底层配方：

* 不再用硬对比、硬压阴影与全局高饱和来制造"大片感"；
* 用 ``FilmicToneEffect`` 做抬黑位、托阴影、柔和高光肩部与高光降彩度，避免死黑、
  硬截断与油腻的高光；
* 用 OKLab 感知空间的 ``VibranceAdjustment`` 替代普通饱和度：优先提升中低彩度，
  保护暖色 / 肤色记忆色，已经高饱和的颜色克制处理；
* 保留植被、阳光、黄金时刻、柔光等非生成式手段，但整体更克制，强调"柔和、
  有空气感、仍然有层次"。

审美评分 / 自动选择预设 / 审美学习仍不在本模块，训练由使用者自行实施；
研究依据与限制见 ``docs/research/perceptual-soft-looks.md``。

用户仍通过 ``StylePreference`` 显式表达偏好：

* ``saturation``：自然饱和度增量（映射到 OKLab vibrance，而非普通全局饱和）；
* ``contrast``：中段柔和对比增量（映射到 filmic 的 contrast）；
* ``warmth``：白平衡暖度增量；
* ``glow``：柔光辉光强度增量；
* ``foliage``：植被增强强度增量；
* ``sunlight``：程序化阳光强度增量。
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from ..adjustments.base import AdjustmentError, validate_parameter
from ..adjustments.bw_mix import ALLOWED_BW_PRESETS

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

    * ``StylePreference(saturation=0.20, contrast=0.15)``：希望更鲜活、层次更强；
    * ``StylePreference(saturation=-0.15)``：希望更克制、更低彩度；
    * ``StylePreference(foliage=0.25, sunlight=0.20)``：希望植被更绿、阳光更亮。

    注意：``saturation`` 现在驱动 **OKLab 自然饱和度**（低彩度提升多、高彩度与
    暖色 / 肤色受保护），不是把整张图统一乘饱和系数；因此"高饱和偏好"也不容易
    出现荧光橙 / 油腻感。``contrast`` 驱动胶片柔调的中段柔和对比，不会压死黑位。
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
        temperature: 白平衡色温偏移，范围 [-1, 1]（正值偏暖）。
        filmic_strength: 胶片柔调强度，范围 [0, 1]；包含抬黑位、托阴影、高光肩部、
            柔和中段对比与高光降彩度。
        filmic_black_lift: 胶片黑位抬升，范围 [0, 0.15]，默认 0.018。
        filmic_shadow_lift: 胶片阴影托举，范围 [0, 1]，默认 0.25。
        filmic_highlight_rolloff: 高光肩部压缩，范围 [0, 1]，默认 0.50。
        filmic_contrast: 中段柔和对比，范围 [-0.8, 0.8]，默认 0.15。
        filmic_highlight_desaturation: 高光降彩度，范围 [0, 1]，默认 0.20。
        vibrance: OKLab 自然饱和度基础增量，范围 [0, 1]；低彩度提升多、高彩度克制，
            暖色 / 肤色受保护。
        foliage: 植被增强强度，范围 [0, 1]。
        golden_hour: 黄金时刻强度，范围 [0, 1]。
        sunlight: 程序化阳光强度，范围 [0, 1]。
        glow: 柔光辉光强度，范围 [0, 1]。
        monochrome: 是否为黑白风格预设（True 时优先使用 ``BlackAndWhiteMixAdjustment``
            做色相通道混合黑白转换，不再添加彩色自然饱和度或植被节点）。
        bw_preset: 黑白预设使用的光学滤镜模式（默认 ``"neutral"``，可选
            ``"orange_filter"``、``"red_filter"`` 等）。
    """

    name: str
    display_name: str
    description: str
    exposure_ev: float = 0.0
    temperature: float = 0.0
    filmic_strength: float = 0.0
    filmic_black_lift: float = 0.018
    filmic_shadow_lift: float = 0.25
    filmic_highlight_rolloff: float = 0.50
    filmic_contrast: float = 0.15
    filmic_highlight_desaturation: float = 0.20
    vibrance: float = 0.0
    foliage: float = 0.0
    golden_hour: float = 0.0
    sunlight: float = 0.0
    glow: float = 0.0
    monochrome: bool = False
    bw_preset: str = "neutral"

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
        if not isinstance(self.monochrome, bool):
            raise AdjustmentError("LookPreset.monochrome 必须是 bool。")
        if not isinstance(self.bw_preset, str) or self.bw_preset.strip().lower() not in ALLOWED_BW_PRESETS:
            raise AdjustmentError(
                f"LookPreset.bw_preset 必须是 {ALLOWED_BW_PRESETS!r} 之一，实际得到 {self.bw_preset!r}。"
            )
        object.__setattr__(self, "bw_preset", self.bw_preset.strip().lower())
        ranges = {
            "exposure_ev": (-2.0, 10.0),
            "temperature": (-1.0, 1.0),
            "filmic_strength": (0.0, 1.0),
            "filmic_black_lift": (0.0, 0.15),
            "filmic_shadow_lift": (0.0, 1.0),
            "filmic_highlight_rolloff": (0.0, 1.0),
            "filmic_contrast": (-0.8, 0.8),
            "filmic_highlight_desaturation": (0.0, 1.0),
            "vibrance": (0.0, 1.0),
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
            "temperature": self.temperature,
            "filmic_strength": self.filmic_strength,
            "filmic_black_lift": self.filmic_black_lift,
            "filmic_shadow_lift": self.filmic_shadow_lift,
            "filmic_highlight_rolloff": self.filmic_highlight_rolloff,
            "filmic_contrast": self.filmic_contrast,
            "filmic_highlight_desaturation": self.filmic_highlight_desaturation,
            "vibrance": self.vibrance,
            "foliage": self.foliage,
            "golden_hour": self.golden_hour,
            "sunlight": self.sunlight,
            "glow": self.glow,
            "monochrome": self.monochrome,
            "bw_preset": self.bw_preset,
        }


_LOOKS: tuple[LookPreset, ...] = (
    LookPreset(
        name="natural",
        display_name="自然",
        description="克制的基础优化：胶片柔调轻抬黑位、柔化高光，少量自然饱和度与柔光；尽量保持原始观感，暗部通透不死黑。",
        filmic_strength=0.80,
        filmic_black_lift=0.018,
        filmic_shadow_lift=0.22,
        filmic_highlight_rolloff=0.40,
        filmic_contrast=0.08,
        filmic_highlight_desaturation=0.15,
        vibrance=0.12,
        glow=0.035,
    ),
    LookPreset(
        name="vivid",
        display_name="鲜明",
        description="明快但不油腻：柔和的胶片对比与自然饱和度，阴影托举、高光滚降，植被更绿；适合旅行、花卉、日常记录。",
        exposure_ev=0.01,
        temperature=-0.01,
        filmic_strength=1.00,
        filmic_black_lift=0.016,
        filmic_shadow_lift=0.20,
        filmic_highlight_rolloff=0.42,
        filmic_contrast=0.22,
        filmic_highlight_desaturation=0.18,
        vibrance=0.34,
        foliage=0.28,
        golden_hour=0.03,
        glow=0.06,
    ),
    LookPreset(
        name="rich",
        display_name="浓郁",
        description="有层次的浓郁色调：较深的中间调、柔和高光、自然饱和度与植被增强；抬黑托阴影，避免旧版硬对比与死黑。",
        temperature=0.02,
        filmic_strength=1.00,
        filmic_black_lift=0.016,
        filmic_shadow_lift=0.20,
        filmic_highlight_rolloff=0.50,
        filmic_contrast=0.44,
        filmic_highlight_desaturation=0.22,
        vibrance=0.42,
        foliage=0.36,
        golden_hour=0.08,
        glow=0.08,
    ),
    LookPreset(
        name="golden",
        display_name="暖阳",
        description="柔和暖阳：轻暖白平衡 + 适量阳光光晕 + 柔和黄金时刻，保留阴影细节与高光层次；温暖但不发黄、不油腻。",
        temperature=0.12,
        filmic_strength=1.00,
        filmic_black_lift=0.018,
        filmic_shadow_lift=0.24,
        filmic_highlight_rolloff=0.48,
        filmic_contrast=0.20,
        filmic_highlight_desaturation=0.20,
        vibrance=0.30,
        foliage=0.22,
        golden_hour=0.22,
        sunlight=0.26,
        glow=0.10,
    ),
    LookPreset(
        name="cinematic",
        display_name="电影",
        description="电影感但柔和：偏冷阴影、克制的自然饱和度与中段层次，轻微暖光与光晕；高光滚降、暗部有细节。",
        exposure_ev=-0.02,
        temperature=-0.05,
        filmic_strength=1.00,
        filmic_black_lift=0.020,
        filmic_shadow_lift=0.22,
        filmic_highlight_rolloff=0.52,
        filmic_contrast=0.26,
        filmic_highlight_desaturation=0.24,
        vibrance=0.16,
        foliage=0.16,
        golden_hour=0.08,
        sunlight=0.10,
        glow=0.07,
    ),
    LookPreset(
        name="airy",
        display_name="通透",
        description="明亮、轻盈、有空气感：更高黑位与阴影托举、柔和低对比、轻自然饱和度；适合人像、室内与日系清新风格。",
        exposure_ev=0.05,
        temperature=-0.02,
        filmic_strength=0.95,
        filmic_black_lift=0.025,
        filmic_shadow_lift=0.32,
        filmic_highlight_rolloff=0.42,
        filmic_contrast=0.06,
        filmic_highlight_desaturation=0.16,
        vibrance=0.18,
        foliage=0.10,
        glow=0.06,
    ),
    LookPreset(
        name="dramatic",
        display_name="戏剧",
        description="大胆但柔和的戏剧感：较高但温和的中段对比、抬黑托阴影、柔和高光肩部、自然饱和度与暖光；强烈光影但不死黑、不油腻。",
        exposure_ev=-0.03,
        temperature=0.04,
        filmic_strength=1.00,
        filmic_black_lift=0.014,
        filmic_shadow_lift=0.18,
        filmic_highlight_rolloff=0.58,
        filmic_contrast=0.62,
        filmic_highlight_desaturation=0.24,
        vibrance=0.34,
        foliage=0.24,
        golden_hour=0.14,
        sunlight=0.20,
        glow=0.08,
    ),
    LookPreset(
        name="filmic",
        display_name="胶片柔调",
        description="柔和的胶片 / 哑光质感：明显抬黑位、柔和低对比、高光降彩度与轻微暖调；适合人像、日常、逆光与想要温柔空气感的画面。",
        temperature=0.04,
        filmic_strength=1.00,
        filmic_black_lift=0.030,
        filmic_shadow_lift=0.30,
        filmic_highlight_rolloff=0.55,
        filmic_contrast=0.14,
        filmic_highlight_desaturation=0.26,
        vibrance=0.22,
        foliage=0.14,
        golden_hour=0.06,
        glow=0.08,
    ),
    LookPreset(
        name="mono",
        display_name="黑白柔调",
        description="经典黑白街头与建筑柔调：通过黑白通道混合（默认中性 / 支持暖度微偏）转为灰阶，配胶片柔调轻抬黑位、托阴影与柔和高光肩部，通透有层次而不死黑。",
        filmic_strength=0.88,
        filmic_black_lift=0.020,
        filmic_shadow_lift=0.22,
        filmic_highlight_rolloff=0.46,
        filmic_contrast=0.12,
        filmic_highlight_desaturation=0.0,
        glow=0.035,
        monochrome=True,
        bw_preset="neutral",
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
