"""从原图与手工节点试调一版；不选预设，不覆盖上一版失败前的结果。"""

from __future__ import annotations

from dataclasses import dataclass

import numpy as np

from ..adjustments.base import Adjustment
from ..adjustments.color import WhiteBalanceAdjustment
from ..adjustments.exposure import ExposureAdjustment
from ..adjustments.vibrance import VibranceAdjustment
from ..analysis.image_analyzer import AnalysisError, ImageAnalysis, ImageAnalyzer
from ..core.editor import Editor
from ..core.image import ImageData
from ..core.pipeline import AdjustmentNode, PipelineError
from ..core.proxy import ProxyPreviewSession
from ..effects.filmic import FilmicToneEffect
from ..masks.base import Mask
from ..masks.heuristic import is_monochrome_image
from ..protection.content_guard import ContentPolicyError
from .requests import Request


GROUP = "style:recommend"


@dataclass(frozen=True)
class Recommendation:
    operations: tuple[Adjustment, ...] | None
    message: str


def _unit(value: float) -> float:
    return min(1.0, max(0.0, value))


def protection_mask(image: ImageData, keep_dark: bool) -> Mask:
    """用原尺寸最亮通道保护灯牌等高彩亮点；按要求跳过深阴影。"""
    peak = image.pixels.max(axis=2)
    weight = np.clip((0.97 - peak) / 0.24, 0, 1)
    if keep_dark:
        luma = image.pixels @ np.array([0.2126, 0.7152, 0.0722], np.float32)
        weight *= np.clip((luma - 0.25) / 0.2, 0, 1)
    return Mask(weight, "保护高光和暗部" if keep_dark else "保护高光")


def _plan(stats: ImageAnalysis, mono: bool, request: Request, scale: float) -> Recommendation:
    tone, color = stats.tone, stats.color
    limits, taste = request.limits, request.taste
    operations: list[Adjustment] = []
    changes = []
    noise = _unit(stats.quality.noise_sigma_estimate / 0.045)
    darkness = _unit((0.43 - tone.median_luminance) / 0.34)
    headroom = _unit((tone.luminance_p99 - 0.80) / 0.19)
    vivid = _unit((color.mean_saturation - 0.16) / 0.56)
    night = tone.median_luminance < 0.16 and tone.luminance_p99 > 0.7
    lift = 0.31 * darkness + 0.10 * _unit((0.08 - tone.luminance_p05) / 0.08)
    lift *= (0.34 if night else 1.0) * (1 - noise) * (1 - 0.7 * vivid)
    if "保留暗部" in limits or taste.light < 0:
        lift = 0
    else:
        lift += 0.16 * taste.light * (1 - 0.75 * noise)
    shoulder = 0.32 * headroom + (0.12 if "保护高光" in limits else 0)
    contrast = 0.21 * _unit((0.47 - tone.dynamic_range) / 0.30)
    if tone.median_luminance < 0.32 or "保留暗部" in limits:
        contrast = 0
    if taste.light < 0:
        operations.append(ExposureAdjustment(exposure_ev=0.23 * scale * taste.light))
        changes.append("稍微压暗")
    if max(lift, shoulder, contrast) > 0.015:
        operations.append(FilmicToneEffect(
            strength=scale, shadow_lift=lift, black_lift=0.028 * lift,
            contrast=contrast, highlight_rolloff=shoulder, highlight_desaturation=0,
        ))
        if lift > 0.015:
            changes.append("轻提暗部" if night or noise > 0.5 else "提亮暗部")
        if shoulder > 0.015:
            changes.append("收住亮部")
        if contrast > 0.015:
            changes.append("拉开明暗层次")
    if mono:
        changes.append("保持黑白")
    elif "保留原色" not in limits:
        if taste.warmth:
            direction = 1 if taste.warmth > 0 else -1
            bias = _unit(3 * color.warm_cool_balance * direction)
            temperature = scale * taste.warmth * (0.12 - 0.085 * bias)
            operations.append(WhiteBalanceAdjustment(temperature=temperature))
            changes.append("调暖" if temperature > 0 else "调冷")
        base = 0.22 * _unit((0.44 - color.mean_saturation) / 0.30)
        if "不要太艳" in limits:
            base = -0.10 * vivid
        if taste.color < 0:
            amount = taste.color * (0.13 + 0.12 * vivid)
        else:
            amount = (base + 0.23 * taste.color) * (1 - 0.92 * vivid)
        if abs(amount) > 0.01:
            operations.append(VibranceAdjustment(amount=scale * amount, warm_protection=1.0))
            if amount < 0:
                changes.append("让颜色淡一点")
            elif taste.color:
                changes.append("颜色已很浓，只轻调低彩区域" if vivid > 0.75 else "让偏淡的颜色更浓一点")
            else:
                changes.append("轻提偏淡的颜色")
    if not operations:
        changes.append("无需额外调整")
    return Recommendation(tuple(operations), "，".join(changes) + "。")


def _safe(before: ImageData, after: ImageData, original: ImageAnalysis, result: ImageAnalysis) -> bool:
    new_clipping = (before.pixels < 0.999) & (after.pixels >= 0.999)
    return (
        not np.any(new_clipping)
        and result.tone.luminance_p05 >= original.tone.luminance_p05 - 0.025
        and result.quality.noise_sigma_estimate <= original.quality.noise_sigma_estimate * 1.15 + 0.001
    )


def recommend(editor: Editor, request: Request, mask: Mask) -> Recommendation:
    """在隔离的预览会话内检查试调，不写正式历史、审计或滑块待提交状态。

    Args:
        editor: 当前照片及可撤销节点。
        request: 已解析的偏好与限制。
        mask: 本图的亮部或明暗保护权重。
    Returns:
        安全方案，或 operations=None 表示保留当前版。
    Raises:
        ContentPolicyError: 任一候选节点未通过守卫。
    """
    if request.pause:
        return Recommendation(None, request.pause)
    try:
        proxy = ProxyPreviewSession(editor, max_edge=512)
        manual = tuple(n for n in editor.nodes if not (n.group or "").startswith("style:"))
        before = proxy.preview_nodes(manual)
        analyzer = ImageAnalyzer()
        stats = analyzer.analyze(before, include_histograms=False)
        if stats.tone.luminance_p99 < 0.025 or stats.tone.luminance_p01 > 0.975:
            return Recommendation(None, "可用的明暗细节太少，保留当前画面。")
        mono = is_monochrome_image(before) or is_monochrome_image(proxy.preview_original)
        for scale in (1.0, 0.5, 0.25):
            plan = _plan(stats, mono, request, scale)
            if not plan.operations:
                return plan
            for op in plan.operations:
                decision = editor.guard.evaluate(op)
                if not decision.allowed:
                    raise ContentPolicyError(decision.reason, decision=decision)
            trial = tuple(
                AdjustmentNode(f"trial-{i}", op, mask=mask) for i, op in enumerate(plan.operations)
            )
            after = proxy.preview_nodes(manual + trial)
            if np.allclose(after.pixels, before.pixels, atol=1e-5):
                return Recommendation((), "没有适合继续调整的区域，不额外处理。")
            result = analyzer.analyze(after, include_histograms=False)
            if _safe(before, after, stats, result):
                prefix = "为保护亮部和暗部细节，已减轻力度。" if scale < 1 else ""
                return Recommendation(plan.operations, prefix + plan.message)
    except (AnalysisError, PipelineError, FloatingPointError):
        return Recommendation(None, "试调没能完成，保留当前画面。")
    return Recommendation(None, "试调可能损失细节或放大噪点，保留当前画面。")
