"""非生成式氛围与光照效果。

当前实现：空气透视、薄雾、柔光辉光、黄金时刻，第六阶段的程序化阳光光晕、
天空色调和植被增强，以及第七阶段的胶片柔调（FilmicToneEffect：抬黑位、
托阴影、柔和高光肩部与高光降彩度）。它们都是可注册、可序列化、可撤销并
支持局部蒙版的非破坏性编辑操作，不使用生成式模型重绘照片，也不会凭空添加 /
替换物体；太阳是光照叠加，天空与植被只作用于已有像素（天空建议配合天空蒙版）。
"""

from .atmosphere import AerialPerspectiveEffect, MistEffect
from .base import VisualEffect, smoothstep01, validate_rgb_color
from .filmic import FilmicToneEffect
from .foliage import FoliageEffect
from .lighting import GoldenHourEffect, SoftGlowEffect
from .sky import SkyToneEffect
from .sunlight import SunlightEffect

__all__ = [
    "AerialPerspectiveEffect",
    "FilmicToneEffect",
    "FoliageEffect",
    "GoldenHourEffect",
    "MistEffect",
    "SkyToneEffect",
    "SoftGlowEffect",
    "SunlightEffect",
    "VisualEffect",
    "smoothstep01",
    "validate_rgb_color",
]
