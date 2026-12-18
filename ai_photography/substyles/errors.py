"""子风格参考、风格度量与约束校准相关的错误类型。"""

from __future__ import annotations


class SubstyleError(Exception):
    """子风格工具链的基类异常。"""


class StyleProfileError(SubstyleError):
    """风格度量计算失败或输入不合法。"""


class CalibrationError(SubstyleError):
    """参考集校准、约束文件读取或检查失败。"""
