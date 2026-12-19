"""非生成式氛围与光照效果。

当前实现：空气透视、薄雾、柔光辉光、黄金时刻，第六阶段的程序化阳光光晕、
天空色调和植被增强，第七阶段的胶片柔调（FilmicToneEffect：抬黑位、
托阴影、柔和高光肩部与高光降彩度），以及第十阶段的清晰度 / 局部微对比
（ClarityEffect：亮度大半径局部对比，带软限幅与影调 / 色域保护）和冷暖分离
（SplitToneEffect：OKLab 阴影 / 高光色度分级，保持感知亮度并保护近黑 / 近白）。
它们都是可注册、可序列化、可撤销并支持局部蒙版的非破坏性编辑操作，不使用
生成式模型重绘照片，也不会凭空添加 / 替换物体；太阳是光照叠加，天空与植被
只作用于已有像素（天空建议配合天空蒙版）。
"""

from .atmosphere import AerialPerspectiveEffect, MistEffect
from .base import VisualEffect, smoothstep01, validate_rgb_color
from .clarity import ClarityEffect
from .filmic import FilmicToneEffect
from .foliage import FoliageEffect
from .lighting import GoldenHourEffect, SoftGlowEffect
from .sky import SkyToneEffect
from .split_tone import SplitToneEffect
from .sunlight import SunlightEffect

__all__ = [
    "AerialPerspectiveEffect",
    "ClarityEffect",
    "FilmicToneEffect",
    "FoliageEffect",
    "GoldenHourEffect",
    "MistEffect",
    "SkyToneEffect",
    "SoftGlowEffect",
    "SplitToneEffect",
    "SunlightEffect",
    "VisualEffect",
    "smoothstep01",
    "validate_rgb_color",
]
