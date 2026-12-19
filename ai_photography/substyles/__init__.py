"""参考驱动的子风格定义、风格度量与约束校准工具（第九阶段）。

这里不提供生成式重绘、不提供“某某摄影师风格”预设，也不训练模型。它把用户
提供的视觉参考（Rui Palha、Dimpy Bhalotia、Saul Leiter、Dario Bonetto、
Todd Hido、Lasse Erkola、Alex Webb / Rebecca Norris Webb）整理成：

* 可浏览的参考库（``references.py``）：账号类型、看什么、怎么用、注意什么；
* 7 个子风格 ID 及其操作逻辑（``catalog.py``）：暗部过渡、清晰度分配、冷暖
  面积、色彩层次 / 硬边 / 反射；当前只有 ``constraints_only``，没有执行配方；
* 可解释的风格度量（``profile.py``）：影调、清晰度分配、冷暖面积、色相复杂度、
  单色判定等；
* 本地参考集校准与检查（``calibration.py``）：观测包络 JSON、通过 / 未通过 /
  部分评估 / 无法判断；不训练、不把参考图写入文件。

典型用法::

    from ai_photography.substyles import (
        analyze_style_profile,
        calibrate_substyle_directory,
        check_substyle,
        list_substyles,
    )

    calibration = calibrate_substyle_directory("mono_quiet", "refs/mono_quiet")
    calibration.save("build/mono_quiet_calibration.json")
    check = check_substyle("mono_quiet", calibration, "candidate.jpg")
    print(check.to_dict()["status"])

重要：这些工具只做“度量 / 参考集统计 / 约束检查”，不代替审美判断，不训练模型，
也不把通过约束说成“像某位摄影师”。参考作品应使用本地收集的副本；本项目不抓取
Instagram、不下载 / 转载作品。
"""

from .applier import (
    SubstylePlan,
    apply_substyle,
    apply_substyle_plan,
    build_substyle_plan,
)
from .calibration import (
    CALIBRATION_SCHEMA_VERSION,
    IMAGE_SUFFIXES,
    MASK_SUFFIXES,
    SOFT_STATUSES,
    SUPPORTED_CALIBRATION_SCHEMA_VERSIONS,
    ConstraintResult,
    MetricCalibration,
    SubstyleCalibration,
    SubstyleCheck,
    TierSummary,
    calibrate_substyle,
    calibrate_substyle_directory,
    check_substyle,
    collect_image_paths,
    load_calibration,
    resolve_mask_paths,
    save_calibration,
)
from .catalog import (
    IMPLEMENTATION_STATUSES,
    MASK_ROLES,
    METRIC_ROLES,
    METRIC_ROLE_LABELS,
    OPERATION_DIMENSIONS,
    OPERATION_LABELS,
    OperationLogic,
    SubstyleSpec,
    get_substyle,
    list_substyles,
    reference_substyles,
    substyle_names,
)
from .errors import CalibrationError, StyleProfileError, SubstyleError
from .profile import (
    DEFAULT_MAX_SIDE,
    METRIC_INFO,
    ClarityProfile,
    ColorProfile,
    MetricInfo,
    StyleProfile,
    StyleProfileAnalyzer,
    ToneProfile,
    analyze_style_profile,
    metric_info,
    metric_names,
)
from .references import (
    ACCOUNT_TYPES,
    ACCOUNT_TYPE_LABELS,
    ReferenceEntry,
    get_reference,
    list_references,
    reference_names,
)

__all__ = [
    "ACCOUNT_TYPES",
    "ACCOUNT_TYPE_LABELS",
    "CALIBRATION_SCHEMA_VERSION",
    "DEFAULT_MAX_SIDE",
    "IMAGE_SUFFIXES",
    "IMPLEMENTATION_STATUSES",
    "MASK_ROLES",
    "MASK_SUFFIXES",
    "METRIC_INFO",
    "METRIC_ROLES",
    "METRIC_ROLE_LABELS",
    "OPERATION_DIMENSIONS",
    "OPERATION_LABELS",
    "SOFT_STATUSES",
    "SUPPORTED_CALIBRATION_SCHEMA_VERSIONS",
    "CalibrationError",
    "ClarityProfile",
    "ColorProfile",
    "ConstraintResult",
    "MetricCalibration",
    "MetricInfo",
    "OperationLogic",
    "ReferenceEntry",
    "StyleProfile",
    "StyleProfileAnalyzer",
    "StyleProfileError",
    "SubstyleCalibration",
    "SubstyleCheck",
    "SubstyleError",
    "SubstylePlan",
    "SubstyleSpec",
    "TierSummary",
    "ToneProfile",
    "analyze_style_profile",
    "apply_substyle",
    "apply_substyle_plan",
    "build_substyle_plan",
    "calibrate_substyle",
    "calibrate_substyle_directory",
    "check_substyle",
    "collect_image_paths",
    "get_reference",
    "get_substyle",
    "list_references",
    "list_substyles",
    "load_calibration",
    "metric_info",
    "metric_names",
    "reference_names",
    "reference_substyles",
    "resolve_mask_paths",
    "save_calibration",
    "substyle_names",
]
