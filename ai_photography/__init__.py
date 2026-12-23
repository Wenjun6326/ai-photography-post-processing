"""AI Photography Post-Processing — 真实照片，真实后期。

当前版本（0.12.0，第十二阶段）提供真实可用的非生成式后期能力：

* 图片读取、格式转换、导出（8 / 16 位）与原始图片保护；内嵌 ICC Profile 自动转换与 RAW 读取；
* 曝光、对比度、高光与阴影、白平衡（色温 / 色调）、饱和度、自然饱和度（OKLab）、
  RGB / 通道曲线、HSL、黑白通道混合；非生成式氛围与光照效果、胶片柔调（逐像素无光晕）、
  清晰度（保边局部微对比）与 OKLab 冷暖分离；
* 手动 / 几何蒙版与局部调整；非破坏性流水线、撤销 / 重做历史；归一化蒙版坐标、缩放与
  16 位读写；
* 风格预设与用户偏好（全部展开为可撤销节点）、自动蒙版与局部规划（启发式 / 外部
  MaskProvider）、参考驱动的子风格工具：7 个子风格均提供非生成式配方（recipe_available）；
  真实参考集校准需在本地生成，仓库不附带校准结果；
* 第十二阶段的本地零构建 Web 调色台（`ai_photography.studio`）：1024px 预览代理缓存
  （`ProxyPreviewSession`）与快速预览、7 子风格 / 9 预设 / 自动蒙版、Before/After、
  归一化画笔蒙版、双层软 IQR 校准检查、A/B 多候选打分导出 TrainingSample 1.1、工程保存 /
  打开、全尺寸无损导出；全部经 Editor 公开 API 与内容守卫，仅本机 loopback 默认；
* 基础图像分析（AnalysisProvider 可插拔）、内容守卫与只追加审计、SQLite 工程持久化、
  AI 工具调用接口（不接入 LLM）、TrainingSample 1.1 与 TrainingDataset 记录，以及预留的
  模型训练接口（训练本身由使用者自行实施）。

尚未实现、也不伪造的能力：模型训练流程 / 模型权重、内置自动语义分割或主体识别模型、
像素级结构变化检测 / 授权区域数据库、LLM 对话与自动编排循环、审美学习，以及
"凭空添加太阳实体 / 替换天空云层 / 生成式重绘" 等改变原始内容的能力。详见 README。
"""

from __future__ import annotations

import importlib
from typing import Any

__version__ = "0.12.1"

_EXPORTS: dict[str, str] = {
    "ACCOUNT_TYPES": ".substyles",
    "ACCOUNT_TYPE_LABELS": ".substyles",
    "ALLOWED_BW_PRESETS": ".adjustments",
    "Adjustment": ".adjustments",
    "AdjustmentError": ".adjustments",
    "AdjustmentNode": ".core",
    "AdjustmentProposal": ".training",
    "AdjustmentRecommender": ".training",
    "AerialPerspectiveEffect": ".effects",
    "AgentError": ".agent",
    "AgentToolbox": ".agent",
    "AnalysisError": ".analysis",
    "AnalysisProvider": ".analysis",
    "ArtifactRef": ".training",
    "AuditEntry": ".protection",
    "AuditLog": ".protection",
    "AutoEditPlan": ".auto",
    "AutoMaskPlanner": ".auto",
    "AutoMaskRegion": ".auto",
    "AutoPlanStep": ".auto",
    "BW_FILTER_PRESETS": ".adjustments",
    "BasicStats": ".analysis",
    "BlackAndWhiteMixAdjustment": ".adjustments",
    "BrushStroke": ".masks",
    "CALIBRATION_SCHEMA_VERSION": ".substyles",
    "CalibrationError": ".substyles",
    "ClarityEffect": ".effects",
    "ClarityProfile": ".substyles",
    "ColorProfile": ".substyles",
    "ColorStats": ".analysis",
    "ConstraintResult": ".substyles",
    "ContentGuard": ".protection",
    "ContentPolicyError": ".protection",
    "ContrastAdjustment": ".adjustments",
    "CurvesAdjustment": ".adjustments",
    "DEFAULT_MAX_SIDE": ".substyles",
    "DirectoryMaskProvider": ".masks",
    "Editor": ".core",
    "EditorError": ".core",
    "ExportRecord": ".storage",
    "ExposureAdjustment": ".adjustments",
    "Feedback": ".training",
    "FilmicToneEffect": ".effects",
    "FoliageEffect": ".effects",
    "GoldenHourEffect": ".effects",
    "GuardDecision": ".protection",
    "HSLAdjustment": ".adjustments",
    "HeuristicMaskProvider": ".masks",
    "HighlightsShadowsAdjustment": ".adjustments",
    "Histogram": ".analysis",
    "Histograms": ".analysis",
    "History": ".core",
    "HistoryEntry": ".core",
    "IMPLEMENTATION_STATUSES": ".substyles",
    "ImageAnalysis": ".analysis",
    "ImageAnalyzer": ".analysis",
    "ImageData": ".core",
    "ImageIOError": ".core",
    "ImageLoadError": ".core",
    "ImageSaveError": ".core",
    "LookPreset": ".looks",
    "MASK_ROLES": ".substyles",
    "MASK_SOURCE_TYPES": ".training",
    "MASK_SUBJECT_ROLES": ".training",
    "METRIC_INFO": ".substyles",
    "METRIC_ROLES": ".substyles",
    "METRIC_ROLE_LABELS": ".substyles",
    "Mask": ".masks",
    "MaskAsset": ".training",
    "MaskDimensionError": ".masks",
    "MaskError": ".masks",
    "MaskIOError": ".masks",
    "MaskManager": ".masks",
    "MaskProvider": ".masks",
    "MaskSubject": ".masks",
    "MetricCalibration": ".substyles",
    "MetricInfo": ".substyles",
    "MistEffect": ".effects",
    "NodeNotFoundError": ".core",
    "OPERATION_DIMENSIONS": ".substyles",
    "OPERATION_LABELS": ".substyles",
    "OperationLogic": ".substyles",
    "OperationSpec": ".agent",
    "PREFERENCE_FIELDS": ".looks",
    "PREFERENCE_LIMIT": ".looks",
    "PREVIEW_MAX_EDGE": ".core",
    "Pipeline": ".core",
    "PipelineError": ".core",
    "ProjectDataError": ".storage",
    "ProjectInfo": ".storage",
    "ProjectManager": ".storage",
    "ProjectNotFoundError": ".storage",
    "ProviderResult": ".analysis",
    "ProxyPreviewSession": ".core",
    "QualityStats": ".analysis",
    "RAW_READ_SUFFIXES": ".core",
    "ReferenceEntry": ".substyles",
    "SCHEMA_VERSION": ".training",
    "SOFT_STATUSES": ".substyles",
    "STRENGTH_MAX": ".looks",
    "STRENGTH_MIN": ".looks",
    "SUPPORTED_CALIBRATION_SCHEMA_VERSIONS": ".substyles",
    "SUPPORTED_SCHEMA_VERSIONS": ".training",
    "SaturationAdjustment": ".adjustments",
    "SkyToneEffect": ".effects",
    "SoftGlowEffect": ".effects",
    "SourceOverwriteError": ".core",
    "SplitToneEffect": ".effects",
    "StorageError": ".storage",
    "StylePreference": ".looks",
    "StyleProfile": ".substyles",
    "StyleProfileAnalyzer": ".substyles",
    "StyleProfileError": ".substyles",
    "SubstyleCalibration": ".substyles",
    "SubstyleCheck": ".substyles",
    "SubstyleError": ".substyles",
    "SubstylePlan": ".substyles",
    "SubstyleSpec": ".substyles",
    "SunlightEffect": ".effects",
    "TierSummary": ".substyles",
    "ToneProfile": ".substyles",
    "ToneStats": ".analysis",
    "ToolCall": ".agent",
    "ToolCallError": ".agent",
    "ToolConfirmationRequiredError": ".agent",
    "ToolDefinitionError": ".agent",
    "ToolError": ".agent",
    "ToolErrorInfo": ".agent",
    "ToolExecutionError": ".agent",
    "ToolNotFoundError": ".agent",
    "ToolRegistry": ".agent",
    "ToolResult": ".agent",
    "ToolSpec": ".agent",
    "ToolValidationError": ".agent",
    "TrainingDataError": ".training",
    "TrainingDataset": ".training",
    "TrainingNode": ".training",
    "TrainingSample": ".training",
    "UnknownAdjustmentError": ".adjustments",
    "UnsupportedImageFormatError": ".core",
    "VibranceAdjustment": ".adjustments",
    "VisualEffect": ".effects",
    "WhiteBalanceAdjustment": ".adjustments",
    "adjustment_from_dict": ".adjustments",
    "analyze_image": ".analysis",
    "analyze_style_profile": ".substyles",
    "apply_auto_plan": ".auto",
    "apply_look": ".looks",
    "apply_substyle": ".substyles",
    "apply_substyle_plan": ".substyles",
    "auto_plan": ".auto",
    "available_adjustments": ".adjustments",
    "available_effects": ".adjustments",
    "build_adjustment": ".agent",
    "build_look_adjustments": ".looks",
    "build_mask_spec": ".agent",
    "build_substyle_plan": ".substyles",
    "calibrate_substyle": ".substyles",
    "calibrate_substyle_directory": ".substyles",
    "channel_histogram": ".analysis",
    "check_substyle": ".substyles",
    "collect_image_paths": ".substyles",
    "compress_linear_rgb_to_srgb_gamut": ".core",
    "get_look": ".looks",
    "get_reference": ".substyles",
    "get_substyle": ".substyles",
    "is_monochrome_image": ".masks",
    "is_monochrome_pixels": ".masks",
    "linear_to_srgb": ".core",
    "list_looks": ".looks",
    "list_references": ".substyles",
    "list_substyles": ".substyles",
    "load_calibration": ".substyles",
    "load_image": ".core",
    "look_names": ".looks",
    "luminance_histogram": ".analysis",
    "luminance_values": ".analysis",
    "mask_kinds_catalog": ".agent",
    "metric_info": ".substyles",
    "metric_names": ".substyles",
    "oklab_to_linear_rgb": ".core",
    "oklab_to_rgb": ".core",
    "oklch_to_oklab": ".core",
    "operation_catalog": ".agent",
    "parse_tool_calls": ".agent",
    "reference_names": ".substyles",
    "reference_substyles": ".substyles",
    "register_adjustment": ".adjustments",
    "resolve_mask_paths": ".substyles",
    "rgb_histograms": ".analysis",
    "rgb_to_oklab": ".core",
    "save_calibration": ".substyles",
    "save_image": ".core",
    "srgb_to_linear": ".core",
    "substyle_names": ".substyles",
    "validate_instance": ".agent",
    "validate_schema_definition": ".agent",
}

_SUBMODULES: tuple[str, ...] = (
    "adjustments",
    "agent",
    "analysis",
    "auto",
    "core",
    "effects",
    "looks",
    "masks",
    "protection",
    "storage",
    "studio",
    "substyles",
    "training",
)

__all__ = sorted([*_EXPORTS, "__version__"])


def __getattr__(name: str) -> Any:
    module_name = _EXPORTS.get(name)
    if module_name is not None:
        if module_name in (".adjustments", ".effects"):
            importlib.import_module(".effects", __name__)
        value = getattr(importlib.import_module(module_name, __name__), name)
        globals()[name] = value
        return value
    if name in _SUBMODULES:
        try:
            module = importlib.import_module(f".{name}", __name__)
        except ImportError as exc:
            raise AttributeError(f"module {__name__!r} has no attribute {name!r}") from exc
        globals()[name] = module
        return module
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


def __dir__() -> list[str]:
    return sorted(set(globals()) | set(_EXPORTS) | set(_SUBMODULES))
