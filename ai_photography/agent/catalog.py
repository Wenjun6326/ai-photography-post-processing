"""Agent 工具使用的操作参数目录与蒙版描述构造器。

LLM 通过 ``list_operations`` 获取每个调整 / 效果的参数 schema、默认值与说明；
``add_adjustment`` / ``update_adjustment`` 使用同一份 schema 校验参数后再构造真正的
调整对象。蒙版用 JSON 形状描述（矩形 / 线性渐变 / 径向渐变 / 多边形 / 画笔），
由 :func:`build_mask_spec` 转换为不可变 :class:`~ai_photography.masks.base.Mask`。

本模块只描述**已登记的非生成式编辑工具**；自定义 / 结构性 / 生成式操作不会出现
在这里，也无法通过工具调用构造。
"""

from __future__ import annotations

import copy
import json
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from ..adjustments.base import (
    Adjustment,
    AdjustmentError,
    adjustment_from_dict,
    available_adjustments,
    registered_adjustment_class,
)
from ..masks.base import Mask, MaskError
from ..masks.mask_manager import BrushStroke, MaskManager
from .errors import AgentError, ToolValidationError
from .validation import validate_instance, validate_schema_definition


def _number(
    description: str,
    *,
    default: float,
    minimum: float | None = None,
    maximum: float | None = None,
    exclusive_minimum: float | None = None,
    exclusive_maximum: float | None = None,
) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "type": "number",
        "description": description,
        "default": default,
    }
    if minimum is not None:
        schema["minimum"] = minimum
    if maximum is not None:
        schema["maximum"] = maximum
    if exclusive_minimum is not None:
        schema["exclusiveMinimum"] = exclusive_minimum
    if exclusive_maximum is not None:
        schema["exclusiveMaximum"] = exclusive_maximum
    return schema


def _integer(
    description: str,
    *,
    default: int,
    minimum: int | None = None,
    maximum: int | None = None,
) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "type": "integer",
        "description": description,
        "default": default,
    }
    if minimum is not None:
        schema["minimum"] = minimum
    if maximum is not None:
        schema["maximum"] = maximum
    return schema


def _color(description: str, default: list[float]) -> dict[str, Any]:
    return {
        "type": "array",
        "description": description,
        "items": {"type": "number", "minimum": 0.0, "maximum": 1.0},
        "minItems": 3,
        "maxItems": 3,
        "default": default,
    }


def _curve(description: str) -> dict[str, Any]:
    return {
        "type": "array",
        "description": (
            description
            + "；每个控制点为 [x, y]，x/y ∈ [0,1]，x 必须严格递增；"
            "缺失的 (0,0)/(1,1) 端点会自动补全"
        ),
        "items": {
            "type": "array",
            "items": {"type": "number", "minimum": 0.0, "maximum": 1.0},
            "minItems": 2,
            "maxItems": 2,
        },
        "minItems": 1,
        "default": [[0.0, 0.0], [1.0, 1.0]],
    }


def _params_schema(properties: dict[str, Any]) -> dict[str, Any]:
    return {
        "type": "object",
        "properties": properties,
        "additionalProperties": False,
        "description": "参数均为可选；未提供字段使用默认值，更新时未提供字段保留当前值。",
    }


_OPERATION_DEFINITIONS: dict[str, dict[str, Any]] = {
    "exposure": {
        "summary": "调整曝光（EV）。正值提亮、负值压暗；在线性光空间乘以 2^EV。",
        "params_schema": _params_schema(
            {
                "exposure_ev": _number(
                    "曝光补偿，单位 EV，范围 [-10, 10]", default=0.0, minimum=-10.0, maximum=10.0
                )
            }
        ),
    },
    "contrast": {
        "summary": "调整对比度。正值增强明暗差异，负值降低对比；-1 使画面趋近中灰。",
        "params_schema": _params_schema(
            {
                "amount": _number(
                    "对比度增量，范围 [-1, 1]", default=0.0, minimum=-1.0, maximum=1.0
                )
            }
        ),
    },
    "highlights_shadows": {
        "summary": "回收高光 / 提亮阴影。highlights 为负时压缩高光，shadows 为正时提亮阴影。",
        "params_schema": _params_schema(
            {
                "highlights": _number(
                    "高光增量，范围 [-1, 1]；负值回收高光", default=0.0, minimum=-1.0, maximum=1.0
                ),
                "shadows": _number(
                    "阴影增量，范围 [-1, 1]；正值提亮阴影", default=0.0, minimum=-1.0, maximum=1.0
                ),
            }
        ),
    },
    "white_balance": {
        "summary": "白平衡：temperature 正值偏暖、负值偏冷；tint 正值偏洋红、负值偏绿。在线性光调整。",
        "params_schema": _params_schema(
            {
                "temperature": _number(
                    "色温，范围 [-1, 1]；正值偏暖", default=0.0, minimum=-1.0, maximum=1.0
                ),
                "tint": _number(
                    "色调，范围 [-1, 1]；正值偏洋红", default=0.0, minimum=-1.0, maximum=1.0
                ),
            }
        ),
    },
    "saturation": {
        "summary": "调整饱和度；-1 为灰度，正值增强色彩。",
        "params_schema": _params_schema(
            {
                "amount": _number(
                    "饱和度增量，范围 [-1, 1]", default=0.0, minimum=-1.0, maximum=1.0
                )
            }
        ),
    },
    "curves": {
        "summary": "RGB 主曲线与 R/G/B 通道曲线。控制点 [x,y] 定义 sRGB 编码值映射；先通道曲线后主曲线。",
        "params_schema": _params_schema(
            {
                "master": _curve("主曲线控制点"),
                "red": _curve("红色通道曲线控制点"),
                "green": _curve("绿色通道曲线控制点"),
                "blue": _curve("蓝色通道曲线控制点"),
            }
        ),
    },
    "hsl": {
        "summary": "HSL 调整：色相旋转、饱和度、明度；可用 color_range 限定到单个色相范围（低饱和中性色不受影响）。",
        "params_schema": _params_schema(
            {
                "hue_shift": _number(
                    "色相旋转角度（度），范围 [-180, 180]", default=0.0, minimum=-180.0, maximum=180.0
                ),
                "saturation": _number(
                    "饱和度增量，范围 [-1, 1]", default=0.0, minimum=-1.0, maximum=1.0
                ),
                "lightness": _number(
                    "明度增量，范围 [-1, 1]", default=0.0, minimum=-1.0, maximum=1.0
                ),
                "color_range": {
                    "type": "string",
                    "description": "作用范围：all 或指定色相范围",
                    "enum": [
                        "all",
                        "red",
                        "orange",
                        "yellow",
                        "green",
                        "aqua",
                        "blue",
                        "purple",
                        "magenta",
                    ],
                    "default": "all",
                },
            }
        ),
    },
    "aerial_perspective": {
        "summary": "空气透视（非生成式氛围效果）：以画面纵向位置为景深代理，向雾霾色混合并降低饱和度；horizon 以下近景基本不变。",
        "params_schema": _params_schema(
            {
                "amount": _number(
                    "效果强度，范围 [0, 1]", default=0.0, minimum=0.0, maximum=1.0
                ),
                "horizon": _number(
                    "地平线所在的归一化纵向位置（0 顶部，1 底部）",
                    default=0.55,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "haze_color": _color(
                    "雾霾颜色 RGB，各通道 [0,1]", [0.72, 0.80, 0.90]
                ),
            }
        ),
    },
    "mist": {
        "summary": "薄雾（非生成式氛围效果）：垂直高斯带 × 可复现程序噪声，向雾色混合；不生成新物体。",
        "params_schema": _params_schema(
            {
                "intensity": _number(
                    "雾气强度，范围 [0, 1]", default=0.0, minimum=0.0, maximum=1.0
                ),
                "height": _number(
                    "雾气最浓处的归一化纵向位置（0 顶部，1 底部）",
                    default=0.55,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "seed": _integer(
                    "程序噪声种子（非负整数），固定种子结果可复现",
                    default=0,
                    minimum=0,
                    maximum=2**32 - 1,
                ),
                "color": _color("雾气颜色 RGB，各通道 [0,1]", [0.82, 0.86, 0.90]),
            }
        ),
    },
    "soft_glow": {
        "summary": "柔光辉光（非生成式光照效果）：从高于 threshold 的亮部提取光源并高斯扩散叠加；可配合蒙版做局部辉光。",
        "params_schema": _params_schema(
            {
                "strength": _number(
                    "辉光强度，范围 [0, 1]", default=0.0, minimum=0.0, maximum=1.0
                ),
                "threshold": _number(
                    "亮部阈值，范围 [0, 1]", default=0.60, minimum=0.0, maximum=1.0
                ),
                "radius": _number(
                    "高斯扩散半径，作为较短边长的比例（sigma），范围 [0.001, 0.25]",
                    default=0.03,
                    minimum=0.001,
                    maximum=0.25,
                ),
            }
        ),
    },
    "golden_hour": {
        "summary": "黄金时刻（非生成式光照效果）：暖色白平衡、暖阴影、轻微增饱和与暖色高光扩散的组合；不是生成式夕阳。",
        "params_schema": _params_schema(
            {
                "strength": _number(
                    "整体强度，范围 [0, 1]", default=0.0, minimum=0.0, maximum=1.0
                )
            }
        ),
    },
    "sunlight": {
        "summary": "程序化阳光光晕：在指定方位叠加暖色核心亮区、大范围光晕与可选光束；只是光照叠加，不绘制太阳实体或纹理。可用蒙版限制到天空 / 画面一角。",
        "params_schema": _params_schema(
            {
                "strength": _number(
                    "阳光光照强度，范围 [0, 1]；0 不生效，日常 0.15-0.45，大胆 0.5-0.9，默认 0.0",
                    default=0.0,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "center_x": _number(
                    "光源中心归一化横坐标（0 左，1 右），默认 0.72",
                    default=0.72,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "center_y": _number(
                    "光源中心归一化纵坐标（0 上，1 下），默认 0.22",
                    default=0.22,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "radius": _number(
                    "光晕半径（较短边长的比例），范围 [0.05, 1.5]，默认 0.42",
                    default=0.42,
                    minimum=0.05,
                    maximum=1.5,
                ),
                "warmth": _number(
                    "光色暖度，0 偏中性白，1 偏金橙，默认 0.65",
                    default=0.65,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "rays": _number(
                    "角度光束强度，0 为纯光晕，默认 0.15",
                    default=0.15,
                    minimum=0.0,
                    maximum=1.0,
                ),
            }
        ),
    },
    "sky_tone": {
        "summary": "天空色调（非生成式）：压深天空、把蓝 / 青推向深蓝并提升饱和度、在地平线附近叠加暖色大气辉光；不替换云层或生成天空。强烈建议配合天空蒙版使用（无蒙版会作用于整图）。",
        "params_schema": _params_schema(
            {
                "strength": _number(
                    "整体强度，范围 [0, 1]；0 不生效，默认 0.0",
                    default=0.0,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "deepen": _number(
                    "压深天空明度的程度，范围 [0, 1]，默认 0.55",
                    default=0.55,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "blue_depth": _number(
                    "深蓝化 / 提饱和程度，范围 [0, 1]，默认 0.55",
                    default=0.55,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "horizon_warmth": _number(
                    "地平线暖色大气辉光强度，范围 [0, 1]，默认 0.35",
                    default=0.35,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "horizon": _number(
                    "地平线归一化纵向位置（0 顶部，1 底部），默认 0.58",
                    default=0.58,
                    minimum=0.0,
                    maximum=1.0,
                ),
            }
        ),
    },
    "foliage": {
        "summary": "植被增强（非生成式选择性色彩）：只对已有像素中的黄绿 / 绿色区域做向绿牵引、增饱和与可选压深；不改叶片形状、不新增植物；红橙蓝与灰色基本不受影响。",
        "params_schema": _params_schema(
            {
                "strength": _number(
                    "植被增强强度，范围 [0, 1]；0 不生效，默认 0.0",
                    default=0.0,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "lushness": _number(
                    "鲜绿程度：把黄绿 / 褐绿向绿色牵引并提升饱和度，范围 [0, 1]，默认 0.65",
                    default=0.65,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "deepen": _number(
                    "压深程度，让植被更有层次，范围 [0, 1]，默认 0.35",
                    default=0.35,
                    minimum=0.0,
                    maximum=1.0,
                ),
            }
        ),
    },
    "filmic_tone": {
        "summary": "胶片柔调（非生成式影调映射）：抬黑位、托阴影、柔和高光肩部、温和中段对比与高光降彩度；逐像素运算、无空间模糊 / 光晕，不生成或替换内容。用于避免死黑、硬截断与'油腻'高光。",
        "params_schema": _params_schema(
            {
                "strength": _number(
                    "整体强度，范围 [0, 1]；0 不生效，默认 0.0",
                    default=0.0,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "black_lift": _number(
                    "输出黑位抬升，范围 [0, 0.15]，默认 0.018；避免纯黑死黑",
                    default=0.018,
                    minimum=0.0,
                    maximum=0.15,
                ),
                "shadow_lift": _number(
                    "阴影托举，范围 [0, 1]，默认 0.25；越大暗部越通透",
                    default=0.25,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "highlight_rolloff": _number(
                    "高光肩部压缩，范围 [0, 1]，默认 0.50；越大高光越柔和",
                    default=0.50,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "contrast": _number(
                    "中段柔和对比，范围 [-0.8, 0.8]，默认 0.15；正值更有层次，负值更柔",
                    default=0.15,
                    minimum=-0.8,
                    maximum=0.8,
                ),
                "highlight_desaturation": _number(
                    "高光降彩度，范围 [0, 1]，默认 0.20；越高高光越柔和、越不油腻",
                    default=0.20,
                    minimum=0.0,
                    maximum=1.0,
                ),
            }
        ),
    },
    "vibrance": {
        "summary": "自然饱和度（OKLab 感知彩度）：优先提升中低彩度，高彩度克制，保护暖色 / 肤色记忆色；保持感知亮度与色相，色域柔和压缩。比普通饱和度更不容易产生荧光橙 / 油腻感。",
        "params_schema": _params_schema(
            {
                "amount": _number(
                    "自然饱和度增量，范围 [-1, 1]；正值提升、负值降低，0 不变，默认 0.0",
                    default=0.0,
                    minimum=-1.0,
                    maximum=1.0,
                ),
                "warm_protection": _number(
                    "暖色 / 肤色记忆色保护，范围 [0, 1]，默认 0.65；越大暖橙红越克制",
                    default=0.65,
                    minimum=0.0,
                    maximum=1.0,
                ),
            }
        ),
    },
    "bw_mix": {
        "summary": "黑白通道混合器（非生成式）：按红 / 黄 / 绿 / 青 / 蓝 / 洋红 6 个色相通道权重与经典黑白光学滤镜预设（neutral / red_filter / orange_filter / yellow_filter / green_filter）将图像转换为黑白；中性灰亮度恒等，可选极轻微银盐冷暖色调 tint_warmth。",
        "params_schema": _params_schema(
            {
                "preset": {
                    "type": "string",
                    "description": "黑白光学滤镜预设",
                    "enum": [
                        "neutral",
                        "red_filter",
                        "orange_filter",
                        "yellow_filter",
                        "green_filter",
                    ],
                    "default": "neutral",
                },
                "red": _number(
                    "红色通道明度权重增量，范围 [-1, 1]，默认 0.0",
                    default=0.0,
                    minimum=-1.0,
                    maximum=1.0,
                ),
                "yellow": _number(
                    "黄色通道明度权重增量，范围 [-1, 1]，默认 0.0",
                    default=0.0,
                    minimum=-1.0,
                    maximum=1.0,
                ),
                "green": _number(
                    "绿色通道明度权重增量，范围 [-1, 1]，默认 0.0",
                    default=0.0,
                    minimum=-1.0,
                    maximum=1.0,
                ),
                "cyan": _number(
                    "青色通道明度权重增量，范围 [-1, 1]，默认 0.0",
                    default=0.0,
                    minimum=-1.0,
                    maximum=1.0,
                ),
                "blue": _number(
                    "蓝色通道明度权重增量，范围 [-1, 1]，默认 0.0",
                    default=0.0,
                    minimum=-1.0,
                    maximum=1.0,
                ),
                "magenta": _number(
                    "洋红通道明度权重增量，范围 [-1, 1]，默认 0.0",
                    default=0.0,
                    minimum=-1.0,
                    maximum=1.0,
                ),
                "tint_warmth": _number(
                    "银盐冷暖微偏，范围 [-0.3, 0.3]，0.0 为纯正中性黑白，默认 0.0",
                    default=0.0,
                    minimum=-0.3,
                    maximum=0.3,
                ),
            }
        ),
    },
    "clarity": {
        "summary": "清晰度 / 保边局部微对比（非生成式，严格仅正向增强）：基于保边双边滤波与软膝边缘保护提升局部中频微对比，支持暗部抑噪门限 shadow_protection 防止夜景/高 ISO 噪点放大；配合蒙版可实现清晰度不对称分配（clarity_asymmetry）。",
        "params_schema": _params_schema(
            {
                "amount": _number(
                    "清晰度正向增强强度，严格限制在 [0, 1]（0 不变，拒绝负数），默认 0.0",
                    default=0.0,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "radius": _number(
                    "局部对比空间半径（较短边比例），范围 [0.002, 0.15]，默认 0.015",
                    default=0.015,
                    minimum=0.002,
                    maximum=0.15,
                ),
                "shadow_protection": _number(
                    "暗部抑噪门限，范围 [0, 1]，默认 0.60；越高深暗部噪点越不被放大",
                    default=0.60,
                    minimum=0.0,
                    maximum=1.0,
                ),
            }
        ),
    },
    "split_tone": {
        "summary": "OKLab 冷暖分离 / 色彩分级（非生成式）：按亮度分区向阴影与高光注入指定色相与强度，内置高彩度保护 chroma_protection 避免把深阴影或高光中原本高饱和的纯色块染浑。",
        "params_schema": _params_schema(
            {
                "shadow_hue_deg": _number(
                    "阴影染色色相角（OKLab 度，[0, 360]），默认 225.0（冷青蓝）",
                    default=225.0,
                    minimum=0.0,
                    maximum=360.0,
                ),
                "shadow_strength": _number(
                    "阴影染色强度，范围 [0, 1]，默认 0.0",
                    default=0.0,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "highlight_hue_deg": _number(
                    "高光染色色相角（OKLab 度，[0, 360]），默认 55.0（暖琥珀橙）",
                    default=55.0,
                    minimum=0.0,
                    maximum=360.0,
                ),
                "highlight_strength": _number(
                    "高光染色强度，范围 [0, 1]，默认 0.0",
                    default=0.0,
                    minimum=0.0,
                    maximum=1.0,
                ),
                "balance": _number(
                    "阴影与高光分界平衡，范围 [-1, 1]，默认 0.0（正值偏向高光色调，负值偏向阴影色调）",
                    default=0.0,
                    minimum=-1.0,
                    maximum=1.0,
                ),
                "chroma_protection": _number(
                    "固有高彩度保护强度，范围 [0, 1]，默认 0.70；保护已有饱和色块不被染浑",
                    default=0.70,
                    minimum=0.0,
                    maximum=1.0,
                ),
            }
        ),
    },
}


@dataclass(frozen=True)
class OperationSpec:
    """一个可被工具调用的调整 / 效果操作说明。"""

    type_name: str
    display_name: str
    category: str
    effect_family: str
    summary: str
    params_schema: dict[str, Any]
    defaults: dict[str, Any]

    def to_dict(self) -> dict[str, Any]:
        return {
            "type": self.type_name,
            "display_name": self.display_name,
            "category": self.category,
            "effect_family": self.effect_family,
            "summary": self.summary,
            "params_schema": copy.deepcopy(self.params_schema),
            "defaults": copy.deepcopy(self.defaults),
        }


def _collect_defaults(schema: Mapping[str, Any]) -> dict[str, Any]:
    defaults: dict[str, Any] = {}
    for key, prop in schema.get("properties", {}).items():
        if "default" in prop:
            defaults[key] = copy.deepcopy(prop["default"])
    return defaults


def operation_catalog() -> tuple[OperationSpec, ...]:
    """返回全部已登记操作的参数目录（用于发现 / 校验）。

    Raises:
        AgentError: 某个已登记操作缺少工具参数定义（说明需要同步更新本目录）。
        ToolDefinitionError: 本模块内的参数 schema 自身不合法。
    """
    registered = available_adjustments()
    missing = [name for name in registered if name not in _OPERATION_DEFINITIONS]
    if missing:
        raise AgentError(
            f"以下已登记操作尚未在 Agent 工具目录中定义参数 schema：{missing!r}。"
        )
    entries: list[OperationSpec] = []
    for type_name in registered:
        definition = _OPERATION_DEFINITIONS[type_name]
        params_schema = definition["params_schema"]
        validate_schema_definition(params_schema, path=f"操作 {type_name} 的 params_schema")
        adjustment_cls = registered_adjustment_class(type_name)
        entries.append(
            OperationSpec(
                type_name=type_name,
                display_name=adjustment_cls.display_name,
                category=adjustment_cls.category,
                effect_family=adjustment_cls.effect_family,
                summary=definition["summary"],
                params_schema=copy.deepcopy(params_schema),
                defaults=_collect_defaults(params_schema),
            )
        )
    return tuple(entries)


def _normalize_json_object(value: Any, name: str) -> dict[str, Any]:
    if not isinstance(value, Mapping):
        raise ToolValidationError(f"{name} 必须是 JSON 对象。")
    try:
        normalized = json.loads(json.dumps(dict(value), ensure_ascii=False, allow_nan=False))
    except (TypeError, ValueError) as exc:
        raise ToolValidationError(f"{name} 必须可严格 JSON 序列化：{exc}") from exc
    if not isinstance(normalized, dict):
        raise ToolValidationError(f"{name} 必须是 JSON 对象。")
    return normalized


def build_adjustment(
    type_name: str,
    params: Mapping[str, Any] | None = None,
    *,
    base_params: Mapping[str, Any] | None = None,
) -> Adjustment:
    """按工具目录校验并构造调整 / 效果对象。

    Args:
        type_name: 已登记的操作类型名，例如 ``"exposure"``、``"mist"``。
        params: 调用方提供的（可部分）参数；未提供字段使用默认值或 ``base_params``。
        base_params: 更新已有节点时传入当前参数；仅当调用方未提供某字段时保留。

    Returns:
        构造好的不可变 :class:`Adjustment` 实例。

    Raises:
        ToolValidationError: 未知操作类型、参数不是 JSON 对象、字段未知 / 越界 /
            类型错误，或操作构造校验失败。
    """
    if not isinstance(type_name, str) or not type_name:
        raise ToolValidationError("type 必须是非空字符串。")
    catalog = {spec.type_name: spec for spec in operation_catalog()}
    spec = catalog.get(type_name)
    if spec is None:
        raise ToolValidationError(
            f"未知的操作类型 {type_name!r}；可用操作：{', '.join(sorted(catalog))}。"
        )
    if params is None:
        provided: dict[str, Any] = {}
    else:
        provided = _normalize_json_object(params, "params")
    if base_params is None:
        merged = copy.deepcopy(spec.defaults)
    else:
        merged = _normalize_json_object(base_params, "当前节点参数")
        # 只保留该操作 schema 中声明的字段，避免历史参数里的未知键污染构造。
        merged = {key: value for key, value in merged.items() if key in spec.params_schema["properties"]}
    merged.update(provided)
    validate_instance(merged, spec.params_schema, path="params")
    try:
        adjustment = adjustment_from_dict({"type": type_name, "params": merged})
        adjustment.validate()
    except (AdjustmentError, TypeError, ValueError) as exc:
        raise ToolValidationError(f"操作 {type_name} 的参数构造失败：{exc}") from exc
    return adjustment


# ----------------------------------------------------------------------
# 蒙版 JSON 描述
# ----------------------------------------------------------------------
_POINT_SCHEMA: dict[str, Any] = {
    "type": "array",
    "description": "[x, y] 像素坐标",
    "items": {"type": "number"},
    "minItems": 2,
    "maxItems": 2,
}

_MASK_KINDS: tuple[str, ...] = (
    "rectangular",
    "linear_gradient",
    "radial_gradient",
    "polygon",
    "brush",
)

_MASK_STROKE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "description": "一条画笔笔触",
    "properties": {
        "points": {
            "type": "array",
            "description": "笔触中心经过的 [x, y] 坐标序列（像素）",
            "items": _POINT_SCHEMA,
            "minItems": 1,
        },
        "radius": {
            "type": "number",
            "description": "笔刷半径（像素，> 0），默认 24",
            "exclusiveMinimum": 0,
            "default": 24.0,
        },
    },
    "required": ["points"],
    "additionalProperties": False,
}

MASK_SPEC_SCHEMA: dict[str, Any] = {
    "type": "object",
    "description": (
        "可选局部蒙版描述。kind 必填；不同 kind 的字段不同："
        "rectangular 需要 left/top/right/bottom（像素整数，[left,right)×[top,bottom)）；"
        "linear_gradient 需要 start/end（权重 0 到 1）；"
        "radial_gradient 需要 center/radius（中心 1，到 radius 降为 0）；"
        "polygon 需要 points（至少 3 个顶点）；"
        "brush 需要 strokes（每条含 points 与 radius）。"
        "可选 name；rectangular/polygon/brush 支持 feather（高斯羽化 sigma，像素）。"
    ),
    "properties": {
        "kind": {"type": "string", "enum": list(_MASK_KINDS)},
        "name": {"type": "string", "maxLength": 128, "default": ""},
        "feather": {"type": "number", "minimum": 0.0},
        "left": {"type": "integer", "minimum": 0},
        "top": {"type": "integer", "minimum": 0},
        "right": {"type": "integer", "minimum": 1},
        "bottom": {"type": "integer", "minimum": 1},
        "start": _POINT_SCHEMA,
        "end": _POINT_SCHEMA,
        "center": _POINT_SCHEMA,
        "radius": {"type": "number", "exclusiveMinimum": 0},
        "points": {
            "type": "array",
            "description": "多边形顶点 [x, y] 序列，至少 3 个",
            "items": _POINT_SCHEMA,
            "minItems": 3,
        },
        "strokes": {
            "type": "array",
            "description": "画笔笔触列表，至少 1 条",
            "items": _MASK_STROKE_SCHEMA,
            "minItems": 1,
        },
    },
    "required": ["kind"],
    "additionalProperties": False,
}


def _mask_kind_schemas() -> dict[str, dict[str, Any]]:
    name_prop = {"type": "string", "maxLength": 128, "default": ""}
    feather_prop = {"type": "number", "minimum": 0.0, "default": 0.0}
    return {
        "rectangular": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["rectangular"]},
                "name": name_prop,
                "feather": feather_prop,
                "left": {"type": "integer", "minimum": 0},
                "top": {"type": "integer", "minimum": 0},
                "right": {"type": "integer", "minimum": 1},
                "bottom": {"type": "integer", "minimum": 1},
            },
            "required": ["kind", "left", "top", "right", "bottom"],
            "additionalProperties": False,
        },
        "linear_gradient": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["linear_gradient"]},
                "name": name_prop,
                "start": _POINT_SCHEMA,
                "end": _POINT_SCHEMA,
            },
            "required": ["kind", "start", "end"],
            "additionalProperties": False,
        },
        "radial_gradient": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["radial_gradient"]},
                "name": name_prop,
                "center": _POINT_SCHEMA,
                "radius": {"type": "number", "exclusiveMinimum": 0},
            },
            "required": ["kind", "center", "radius"],
            "additionalProperties": False,
        },
        "polygon": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["polygon"]},
                "name": name_prop,
                "feather": feather_prop,
                "points": {
                    "type": "array",
                    "items": _POINT_SCHEMA,
                    "minItems": 3,
                },
            },
            "required": ["kind", "points"],
            "additionalProperties": False,
        },
        "brush": {
            "type": "object",
            "properties": {
                "kind": {"type": "string", "enum": ["brush"]},
                "name": name_prop,
                "feather": feather_prop,
                "strokes": {
                    "type": "array",
                    "items": _MASK_STROKE_SCHEMA,
                    "minItems": 1,
                },
            },
            "required": ["kind", "strokes"],
            "additionalProperties": False,
        },
    }


_KIND_SCHEMAS = _mask_kind_schemas()


def mask_kinds_catalog() -> list[dict[str, Any]]:
    """返回工具可用的蒙版种类及字段说明。"""
    return [
        {
            "kind": "rectangular",
            "description": "矩形区域 [left,right) × [top,bottom)，可用 feather 羽化",
            "required_fields": ["left", "top", "right", "bottom"],
            "optional_fields": ["feather", "name"],
        },
        {
            "kind": "linear_gradient",
            "description": "线性渐变：start 处权重 0，end 处权重 1；常用于天空/地面渐变",
            "required_fields": ["start", "end"],
            "optional_fields": ["name"],
        },
        {
            "kind": "radial_gradient",
            "description": "径向渐变：center 处权重 1，到 radius 平滑降为 0；适合亮部/主体附近",
            "required_fields": ["center", "radius"],
            "optional_fields": ["name"],
        },
        {
            "kind": "polygon",
            "description": "多边形区域，顶点至少 3 个，可用 feather 羽化",
            "required_fields": ["points"],
            "optional_fields": ["feather", "name"],
        },
        {
            "kind": "brush",
            "description": "一条或多条圆形笔触（中心点序列 + 半径），可用 feather 羽化",
            "required_fields": ["strokes"],
            "optional_fields": ["feather", "name"],
        },
    ]


def build_mask_spec(spec: Any, *, width: int, height: int) -> Mask:
    """把 JSON 蒙版描述转换为 :class:`~ai_photography.masks.base.Mask`。

    Args:
        spec: 蒙版描述字典；``kind`` 取 rectangular / linear_gradient /
            radial_gradient / polygon / brush。
        width / height: 目标图像尺寸（像素，正整数）。

    Raises:
        ToolValidationError: 描述结构 / 类型 / 字段 / 范围不合法，或蒙版几何越界。
    """
    if isinstance(width, bool) or not isinstance(width, int) or width <= 0:
        raise ToolValidationError("width 必须是正整数。")
    if isinstance(height, bool) or not isinstance(height, int) or height <= 0:
        raise ToolValidationError("height 必须是正整数。")
    if not isinstance(spec, Mapping):
        raise ToolValidationError("mask 必须是蒙版描述对象。")
    validate_instance(spec, MASK_SPEC_SCHEMA, path="mask")
    kind = spec["kind"]
    validate_instance(spec, _KIND_SCHEMAS[kind], path="mask")
    name = spec.get("name", "")
    feather = float(spec.get("feather", 0.0))

    def point(raw: Any) -> tuple[float, float]:
        return (float(raw[0]), float(raw[1]))

    try:
        if kind == "rectangular":
            return MaskManager.create_rectangular(
                width,
                height,
                int(spec["left"]),
                int(spec["top"]),
                int(spec["right"]),
                int(spec["bottom"]),
                feather=feather,
                name=name,
            )
        if kind == "linear_gradient":
            return MaskManager.create_linear_gradient(
                width,
                height,
                start=point(spec["start"]),
                end=point(spec["end"]),
                name=name,
            )
        if kind == "radial_gradient":
            return MaskManager.create_radial_gradient(
                width,
                height,
                center=point(spec["center"]),
                radius=float(spec["radius"]),
                name=name,
            )
        if kind == "polygon":
            return MaskManager.create_polygon(
                width,
                height,
                points=tuple(point(item) for item in spec["points"]),
                feather=feather,
                name=name,
            )
        if kind == "brush":
            strokes = tuple(
                BrushStroke(
                    points=tuple(point(item) for item in stroke["points"]),
                    radius=float(stroke.get("radius", 24.0)),
                )
                for stroke in spec["strokes"]
            )
            return MaskManager.create_brush(
                width, height, strokes, feather=feather, name=name
            )
    except MaskError as exc:
        raise ToolValidationError(f"蒙版参数无效：{exc}") from exc
    raise ToolValidationError(f"不支持的蒙版种类：{kind!r}。")  # pragma: no cover


__all__ = [
    "MASK_SPEC_SCHEMA",
    "OperationSpec",
    "build_adjustment",
    "build_mask_spec",
    "mask_kinds_catalog",
    "operation_catalog",
]
