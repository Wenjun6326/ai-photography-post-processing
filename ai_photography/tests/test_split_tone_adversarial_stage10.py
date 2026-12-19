"""第十阶段对抗测试：SplitToneEffect（冷暖分离）——独立于实现者测试的挑错视角。

审查目标：``ai_photography/effects/split_tone.py``（import 时完成注册）。本文件只通过
公开 API 与 OKLab 度量做**黑盒**验证，不导入实现的私有常量 / 私有权重函数，也不复用
实现者测试 ``test_split_tone_stage10.py`` 的辅助函数与阈值；两者独立运行、互为对照。

对抗覆盖（对应 build/team_reports/split-tone-review.md 的检查表）：

* 方向：默认冷阴影（OKLab 220°）/ 暖高光（45°）、反向着色、全色相扫描、0/360 等价；
* 亮度：中性 / 彩色黑→白渐变、全 sRGB 网格上的 OKLab ``L`` 漂移；不抬高亮度（不是
  光源 / 辉光）、逐像素无空间扩散、无光晕；
* 中性：灰阶按带染色且不出现随机色相、中间调克制（并刻画 sRGB 0.60–0.65 的过渡带）、
  纯黑 / 纯白 / 近黑 / 近白保护（默认与极端 tint、balance=±1 均成立）；
* balance：中灰在冷 / 暖之间翻转、两侧单调、极端时“偏暖高光 / 偏冷阴影”的语义；
  并刻画其副作用（让位一侧峰值振幅明显下降，文档未说明）；
* 极端参数 / 色域：24×24 色相全扫描、全 sRGB 网格、扩展高光余量、通道被色域边界钉住
  （含默认强度下饱和暗蓝 / 暗绿 R=0、亮绿 B=0）、整像素不坍塌、无荧光爆炸；
* 已有颜色：加色语义（暖棕 / 绿 / 蓝 / 亮黄 / 冷高光）与已知局限（暖暗部先掉彩度并
  经过黄绿 / 橄榄区间，默认 0.35 不会变冷蓝；tint≥0.7 才明显转冷）；
* 契约：恒等、输入不被修改、确定性（含非连续视图）、参数校验、序列化、注册、
  Agent 工具、Editor 蒙版 / 审计 / 撤销重做、训练样本往返、catalog 声明；
* “不会被误解为生成光源”：类文档与 Agent catalog 明确声明不生成光源，且行为上无亮度
  增量、逐像素、无新增亮像素、纯黑 / 纯白不被点亮。

已知局限 / 行为侧写用 ``characterization`` 标注：它们把当前实现里**并非规格要求**的
现象固定下来（详见报告），若后续有意改进实现，应同步更新这些断言而不是当作回归失败。
"""

from __future__ import annotations

import inspect
import json
import tempfile
import unittest
from dataclasses import FrozenInstanceError
from pathlib import Path

import numpy as np

import ai_photography
import ai_photography.effects as effects_package
from ai_photography import (
    AdjustmentError,
    AgentToolbox,
    ContentGuard,
    Editor,
    Feedback,
    ImageData,
    MaskManager,
    ProjectManager,
    SplitToneEffect,
    TrainingDataset,
    adjustment_from_dict,
    available_effects,
    load_image,
    rgb_to_oklab,
    save_image,
)
from ai_photography.adjustments.base import is_registered_operation
from ai_photography.agent.catalog import operation_catalog
from ai_photography.effects.base import VisualEffect
from ai_photography.tests._helpers import gradient_pixels

_PARAM_NAMES = (
    "strength",
    "shadow_hue",
    "shadow_tint",
    "highlight_hue",
    "highlight_tint",
    "balance",
)
_PARAM_RANGES = {
    "strength": (0.0, 1.0),
    "shadow_hue": (0.0, 360.0),
    "shadow_tint": (0.0, 1.0),
    "highlight_hue": (0.0, 360.0),
    "highlight_tint": (0.0, 1.0),
    "balance": (-1.0, 1.0),
}
_MAX_DELTA = 0.12  # 规格：色度加幅 strength * tint * MAX_TINT，MAX_TINT 约 0.10–0.15


# ---------------------------------------------------------------------------
# 黑盒度量辅助
# ---------------------------------------------------------------------------
def _stats(pixels: np.ndarray) -> tuple[np.ndarray, np.ndarray, np.ndarray]:
    """返回摊平后的 OKLab 亮度 L、彩度 C、色相角 h（度，[0,360)）。"""
    lab = rgb_to_oklab(np.asarray(pixels, dtype=np.float32).reshape(-1, 3))
    lightness = lab[:, 0]
    a_channel = lab[:, 1]
    b_channel = lab[:, 2]
    chroma = np.hypot(a_channel, b_channel)
    hue = np.degrees(np.arctan2(b_channel, a_channel)) % 360.0
    return lightness, chroma, hue


def _pixel_stats(rgb: np.ndarray) -> tuple[float, float, float]:
    """单个 RGB 像素的 (L, C, h)。"""
    lightness, chroma, hue = _stats(np.asarray(rgb, dtype=np.float32).reshape(1, 1, 3))
    return float(lightness[0]), float(chroma[0]), float(hue[0])


def _gray(value: float) -> np.ndarray:
    return np.full((1, 1, 3), value, dtype=np.float32)


def _grays(*values: float) -> np.ndarray:
    """一行 n 个中性灰像素（每个灰像素 R=G=B），形状 (n, 1, 3)。"""
    flat = np.repeat(np.array(values, dtype=np.float32), 3)
    return flat.reshape(-1, 1, 3)


def _pixels(colors: list[tuple[float, float, float]]) -> np.ndarray:
    return np.array(colors, dtype=np.float32).reshape(-1, 1, 3)


def _gray_ramp(steps: int = 256) -> np.ndarray:
    values = np.linspace(0.0, 1.0, steps, dtype=np.float32)
    return values[:, None, None] * np.ones((1, 1, 3), dtype=np.float32)


def _dense_srgb_grid(levels: int = 17) -> np.ndarray:
    """levels³ 个 sRGB 立方体网格点，覆盖高饱和 / 暗部 / 亮部 / 黑 / 白。"""
    values = np.linspace(0.0, 1.0, levels, dtype=np.float32)
    grid = np.stack(np.meshgrid(values, values, values, indexing="ij"), axis=-1)
    return grid.reshape(-1, 1, 3).astype(np.float32)


def _hue_distance(first: float, second: float) -> float:
    difference = abs(first - second) % 360.0
    return min(difference, 360.0 - difference)


def _gray_index(steps: int, value: float) -> int:
    return int(round(value * (steps - 1)))


# ---------------------------------------------------------------------------
# 契约：元数据 / 恒等 / 校验 / 序列化 / 确定性
# ---------------------------------------------------------------------------
class SplitToneContractAdversarialTests(unittest.TestCase):
    """接口契约的独立复核：默认值、注册、恒等、输入只读、校验、序列化、确定性。"""

    def test_defaults_metadata_registration_frozen_and_guard(self) -> None:
        effect = SplitToneEffect()
        self.assertEqual(
            (effect.strength, effect.shadow_hue, effect.shadow_tint,
             effect.highlight_hue, effect.highlight_tint, effect.balance),
            (0.0, 220.0, 0.35, 45.0, 0.35, 0.0),
        )
        # 规格 B：继承 VisualEffect；effect_family="color"；type_name="split_tone"；display_name="冷暖分离"
        self.assertIsInstance(effect, VisualEffect)
        self.assertEqual(effect.category, "effect")
        self.assertEqual(effect.effect_family, "color")
        self.assertEqual(effect.type_name, "split_tone")
        self.assertEqual(effect.display_name, "冷暖分离")

        # 注册表 / 内容守卫：已登记的 effect + color 默认允许
        self.assertIn("split_tone", available_effects())
        self.assertTrue(is_registered_operation(effect))
        decision = ContentGuard().evaluate(effect)
        self.assertTrue(decision.allowed, msg=decision.reason)

        # 公共导出与模块导入指向同一个类（集成后 root / effects 包均可用）
        self.assertIs(ai_photography.SplitToneEffect, SplitToneEffect)
        self.assertIs(effects_package.SplitToneEffect, SplitToneEffect)

        # 冻结 dataclass：不能改字段
        with self.assertRaises(FrozenInstanceError):
            effect.strength = 1.0  # type: ignore[misc]

        # 文档层面明确“不生成光源”（防止被误解为光照 / 发光效果）；docstring 可能因换行断开
        class_doc = "".join((inspect.getdoc(SplitToneEffect) or "").split())
        self.assertIn("不生成光源", class_doc)

    def test_zero_strength_or_zero_tints_is_exact_identity_and_input_untouched(self) -> None:
        in_range = _gray_ramp(48)
        in_range[0, 0] = (0.0, 0.0, 0.0)
        in_range[-1, 0] = (1.0, 1.0, 1.0)
        extended = _pixels(
            [(1.3, 0.8, 0.4), (0.0, 0.0, 0.0), (1.0, 1.0, 1.0), (0.2, 0.7, 0.9), (2.0, 2.0, 2.0)]
        )

        # strength=0：即使其它参数非默认 / 很强，也必须精确恒等（逐位相等且返回新数组）
        zero = SplitToneEffect(
            strength=0.0,
            shadow_hue=120.0,
            shadow_tint=0.9,
            highlight_hue=300.0,
            highlight_tint=0.9,
            balance=0.8,
        )
        for pixels in (in_range, extended):
            snapshot = pixels.copy()
            out = zero.apply(pixels)
            self.assertIsNot(out, pixels, msg="恒等时应返回副本而不是输入本身")
            self.assertEqual(out.dtype, np.float32)
            self.assertTrue(np.array_equal(out, pixels), msg="strength=0 必须逐位恒等")
            self.assertTrue(np.array_equal(pixels, snapshot), msg="输入不得被原地修改")

        # 两种 tint 都为 0：即使 strength=1 也精确恒等
        no_tint = SplitToneEffect(
            strength=1.0,
            shadow_hue=200.0,
            shadow_tint=0.0,
            highlight_hue=30.0,
            highlight_tint=0.0,
            balance=-0.4,
        )
        for pixels in (in_range, extended):
            snapshot = pixels.copy()
            out = no_tint.apply(pixels)
            self.assertIsNot(out, pixels)
            self.assertTrue(np.array_equal(out, pixels), msg="tints=0 必须逐位恒等")
            self.assertTrue(np.array_equal(pixels, snapshot))
            self.assertTrue(np.isfinite(out).all())

        # 只启用一侧 tint：另一侧在往返误差内不变（不串色）
        only_highlight = SplitToneEffect(strength=1.0, shadow_tint=0.0, highlight_tint=0.6)
        shadow_out = only_highlight.apply(_gray(0.15))
        _, shadow_chroma, _ = _pixel_stats(shadow_out[0, 0])
        self.assertLess(shadow_chroma, 1e-4, msg="shadow_tint=0 时阴影不应被染色")
        self.assertLess(float(np.abs(shadow_out - _gray(0.15)).max()), 2e-4)
        highlight_out = only_highlight.apply(_gray(0.85))
        self.assertGreater(_pixel_stats(highlight_out[0, 0])[1], 0.03)

        only_shadow = SplitToneEffect(strength=1.0, shadow_tint=0.6, highlight_tint=0.0)
        bright_out = only_shadow.apply(_gray(0.85))
        _, bright_chroma, _ = _pixel_stats(bright_out[0, 0])
        self.assertLess(bright_chroma, 1e-4, msg="highlight_tint=0 时高光不应被染色")
        self.assertLess(float(np.abs(bright_out - _gray(0.85)).max()), 2e-4)
        dark_out = only_shadow.apply(_gray(0.15))
        self.assertGreater(_pixel_stats(dark_out[0, 0])[1], 0.03)

    def test_parameter_validation_matrix_boundaries_and_invalid_inputs(self) -> None:
        # 边界值必须被接受，且被规范成 float
        for name, (low, high) in _PARAM_RANGES.items():
            for value in (low, high, 0.5 * (low + high), np.float32(low), np.float64(high)):
                with self.subTest(field=name, value=value):
                    effect = SplitToneEffect(**{name: value})
                    self.assertIsInstance(getattr(effect, name), float)
                    self.assertGreaterEqual(getattr(effect, name), low)
                    self.assertLessEqual(getattr(effect, name), high)

        # 越界 / 非有限 / 类型错误 / bool 一律抛 AdjustmentError（按字段各自的合法区间构造越界值）
        for name, (low, high) in _PARAM_RANGES.items():
            invalid_values = (
                low - 0.01,
                high + 0.01,
                low - 1.0,
                high + 1.0,
                float("nan"),
                float("inf"),
                float("-inf"),
                True,
                False,
                "0.5",
                None,
                [0.5],
                (0.5,),
                {"value": 0.5},
            )
            for value in invalid_values:
                with self.subTest(field=name, value=value):
                    with self.assertRaises(AdjustmentError):
                        SplitToneEffect(**{name: value})

        # 越界值不应被静默裁剪（构造即失败）
        for overrides in (
            {"strength": 1.5, "shadow_tint": 1.0},
            {"shadow_hue": 360.5},
            {"highlight_hue": -0.5},
            {"highlight_tint": 1.2},
            {"balance": 1.5},
            {"balance": -1.5},
        ):
            with self.subTest(overrides=overrides):
                with self.assertRaises(AdjustmentError):
                    SplitToneEffect(**overrides)  # type: ignore[arg-type]

        # strength=0 也不能绕过参数校验
        with self.assertRaises(AdjustmentError):
            SplitToneEffect(strength=0.0, shadow_hue=400.0)
        with self.assertRaises(AdjustmentError):
            SplitToneEffect(strength=0.0, shadow_tint=float("nan"))

        # 反序列化入口同样校验 / 包装错误
        with self.assertRaises(AdjustmentError):
            SplitToneEffect.from_params({"warmth": 0.5})
        with self.assertRaises(AdjustmentError):
            SplitToneEffect.from_params({"strength": "1.0"})
        with self.assertRaises(AdjustmentError):
            adjustment_from_dict({"type": "split_tone", "params": {"balance": 2.0}})
        with self.assertRaises(AdjustmentError):
            adjustment_from_dict({"type": "split_tone", "params": {"strength": float("nan")}})

        # 输入图像校验：形状 / 空 / NaN / Inf / 负值
        effect = SplitToneEffect(strength=1.0)
        bad_inputs = (
            np.zeros((4, 4, 4), dtype=np.float32),
            np.zeros((4, 4), dtype=np.float32),
            np.zeros((3,), dtype=np.float32),
            np.zeros((0, 4, 3), dtype=np.float32),
            np.full((2, 2, 3), -0.001, dtype=np.float32),
            np.full((2, 2, 3), np.nan, dtype=np.float32),
            np.full((2, 2, 3), np.inf, dtype=np.float32),
            np.array([[[0.2, -0.1, 0.3]]], dtype=np.float32),
        )
        for bad in bad_inputs:
            with self.subTest(shape=bad.shape):
                with self.assertRaises(AdjustmentError):
                    effect.apply(bad)

    def test_serialization_round_trip_strict_json_and_defaults(self) -> None:
        effect = SplitToneEffect(
            strength=0.85,
            shadow_hue=205.5,
            shadow_tint=0.55,
            highlight_hue=38.0,
            highlight_tint=0.6,
            balance=-0.35,
        )
        data = effect.to_dict()
        self.assertEqual(data["type"], "split_tone")
        self.assertEqual(set(data["params"]), set(_PARAM_NAMES))
        self.assertEqual(data["params"]["shadow_hue"], 205.5)

        # 严格 JSON（禁止 NaN / Infinity）往返
        text = json.dumps(data, ensure_ascii=False, allow_nan=False)
        restored = adjustment_from_dict(json.loads(text))
        self.assertIsInstance(restored, SplitToneEffect)
        self.assertEqual(restored, effect)
        self.assertEqual(restored.to_dict(), data)

        # 缺省 params 使用默认值；整数 / numpy 数值可接受
        self.assertEqual(adjustment_from_dict({"type": "split_tone", "params": {}}), SplitToneEffect())
        self.assertEqual(
            SplitToneEffect.from_params({"strength": 1, "shadow_hue": 360, "balance": -1}),
            SplitToneEffect(strength=1.0, shadow_hue=360.0, balance=-1.0),
        )

        # 未知键 / 缺 type / 未注册类型
        with self.assertRaises(AdjustmentError):
            adjustment_from_dict({"type": "split_tone", "params": {"warmth": 0.2}})
        with self.assertRaises(AdjustmentError):
            adjustment_from_dict({"params": {}})

    def test_determinism_non_contiguous_view_and_batch_independence(self) -> None:
        pixels = gradient_pixels(16, 20)
        effect = SplitToneEffect(
            strength=0.9,
            shadow_hue=215.0,
            shadow_tint=0.6,
            highlight_hue=50.0,
            highlight_tint=0.55,
            balance=-0.2,
        )
        snapshot = pixels.copy()
        first = effect.apply(pixels)
        second = effect.apply(pixels)
        rebuilt = SplitToneEffect(**effect.to_dict()["params"])
        third = rebuilt.apply(pixels)
        self.assertTrue(np.array_equal(first, second), msg="同一输入重复运行应逐位一致")
        self.assertTrue(np.array_equal(first, third), msg="同一参数重新构造应逐位一致")
        self.assertTrue(np.array_equal(pixels, snapshot), msg="输入不得被修改")

        # 非连续视图（翻转列）应与非连续数据的连续副本一致，且不破坏原数组
        view = pixels[:, ::-1]
        self.assertFalse(view.flags["C_CONTIGUOUS"])
        self.assertTrue(np.allclose(effect.apply(view), effect.apply(np.ascontiguousarray(view)), atol=1e-6))

        # 输入 dtype 为 float64 时输出仍为 float32、形状一致
        out64 = effect.apply(pixels.astype(np.float64))
        self.assertEqual(out64.dtype, np.float32)
        self.assertEqual(out64.shape, pixels.shape)


# ---------------------------------------------------------------------------
# 方向 / 色相 / 缩放
# ---------------------------------------------------------------------------
class SplitToneDirectionAdversarialTests(unittest.TestCase):
    """色相方向与缩放：用 OKLab 色相角 / 色度独立度量，而不是只看 RGB 通道大小。"""

    def test_default_direction_cool_shadows_warm_highlights(self) -> None:
        effect = SplitToneEffect(strength=1.0)
        shadow_in = _gray(0.15)
        highlight_in = _gray(0.85)
        shadow = effect.apply(shadow_in)[0, 0]
        highlight = effect.apply(highlight_in)[0, 0]
        shadow_l, shadow_c, shadow_h = _pixel_stats(shadow)
        highlight_l, highlight_c, highlight_h = _pixel_stats(highlight)

        # 阴影冷：OKLab 色相 ≈ 220°（蓝青方向），蓝通道显著大于红通道
        self.assertLess(_hue_distance(shadow_h, 220.0), 1.0, msg=f"阴影色相 {shadow_h:.2f}° 偏离 220°")
        self.assertGreater(shadow_c, 0.035, msg="默认 tint=0.35 的阴影染色应可见")
        self.assertGreater(float(shadow[2]), float(shadow[0]) + 0.10)

        # 高光暖：OKLab 色相 ≈ 45°（橙黄方向），红通道显著大于蓝通道
        self.assertLess(_hue_distance(highlight_h, 45.0), 1.0, msg=f"高光色相 {highlight_h:.2f}° 偏离 45°")
        self.assertGreater(highlight_c, 0.035, msg="默认 tint=0.35 的高光染色应可见")
        self.assertGreater(float(highlight[0]), float(highlight[2]) + 0.10)

        # 亮度保持
        self.assertAlmostEqual(shadow_l, _pixel_stats(shadow_in[0, 0])[0], delta=0.002)
        self.assertAlmostEqual(highlight_l, _pixel_stats(highlight_in[0, 0])[0], delta=0.002)

    def test_reverse_direction_warm_shadows_cool_highlights(self) -> None:
        reverse = SplitToneEffect(strength=1.0, shadow_hue=45.0, highlight_hue=220.0)
        shadow_in = _gray(0.15)
        highlight_in = _gray(0.85)
        shadow = reverse.apply(shadow_in)[0, 0]
        highlight = reverse.apply(highlight_in)[0, 0]
        shadow_l, shadow_c, shadow_h = _pixel_stats(shadow)
        highlight_l, highlight_c, highlight_h = _pixel_stats(highlight)

        # 阴影变暖（≈45°），高光变冷（≈220°），与默认方向相反
        self.assertLess(_hue_distance(shadow_h, 45.0), 1.0, msg=f"反向阴影色相 {shadow_h:.2f}° 偏离 45°")
        self.assertGreater(shadow_c, 0.035)
        self.assertGreater(float(shadow[0]), float(shadow[2]) + 0.10)
        self.assertLess(_hue_distance(highlight_h, 220.0), 1.0, msg=f"反向高光色相 {highlight_h:.2f}° 偏离 220°")
        self.assertGreater(highlight_c, 0.035)
        self.assertGreater(float(highlight[2]), float(highlight[0]) + 0.10)

        self.assertAlmostEqual(shadow_l, _pixel_stats(shadow_in[0, 0])[0], delta=0.002)
        self.assertAlmostEqual(highlight_l, _pixel_stats(highlight_in[0, 0])[0], delta=0.002)

        # 不是把默认方向“减淡”：交换后的输出与默认方向差异显著
        default = SplitToneEffect(strength=1.0)
        self.assertGreater(float(np.abs(reverse.apply(shadow_in) - default.apply(shadow_in)).max()), 0.05)
        self.assertGreater(float(np.abs(reverse.apply(highlight_in) - default.apply(highlight_in)).max()), 0.05)

        # 更强 tint 下反向仍保持目标色相（0.6 时仍在色域内）
        strong = SplitToneEffect(
            strength=1.0,
            shadow_hue=45.0,
            shadow_tint=0.6,
            highlight_hue=220.0,
            highlight_tint=0.6,
        )
        self.assertLess(_hue_distance(_pixel_stats(strong.apply(_gray(0.15))[0, 0])[2], 45.0), 1.0)
        self.assertLess(_hue_distance(_pixel_stats(strong.apply(_gray(0.85))[0, 0])[2], 220.0), 1.0)

    def test_hue_angle_sweep_is_exact_in_gamut_and_endpoints_wrap(self) -> None:
        # 选在色域内、单一色带主导的亮度点：g=0.30 阴影（L≈0.418，权重≈0.46）；
        # g=0.80 高光（L≈0.845，权重≈0.92）。此时目标色相应被精确复现。
        failures: list[str] = []
        for hue in range(0, 360, 15):
            target = float(hue)
            shadow_effect = SplitToneEffect(
                strength=1.0, shadow_hue=target, shadow_tint=0.6, highlight_tint=0.0
            )
            out = shadow_effect.apply(_gray(0.30))[0, 0]
            _, chroma, measured = _pixel_stats(out)
            if _hue_distance(measured, target) > 0.5:
                failures.append(f"shadow hue {target}: 实测 {measured:.2f}°")
            if not 0.032 <= chroma <= 0.035:
                failures.append(f"shadow hue {target}: 色度 {chroma:.4f} 不是预期的 ≈0.0333")

            highlight_effect = SplitToneEffect(
                strength=1.0, highlight_hue=target, highlight_tint=0.6, shadow_tint=0.0
            )
            out = highlight_effect.apply(_gray(0.80))[0, 0]
            _, chroma, measured = _pixel_stats(out)
            if _hue_distance(measured, target) > 0.5:
                failures.append(f"highlight hue {target}: 实测 {measured:.2f}°")
            if not 0.065 <= chroma <= 0.068:
                failures.append(f"highlight hue {target}: 色度 {chroma:.4f} 不是预期的 ≈0.0664")
        self.assertEqual(failures, [], msg="色相角扫描失败：\n" + "\n".join(failures))

        # 0° 与 360° 等价（环形色相端点）
        low = SplitToneEffect(strength=1.0, shadow_hue=0.0, shadow_tint=0.6, highlight_hue=360.0, highlight_tint=0.6)
        high = SplitToneEffect(strength=1.0, shadow_hue=360.0, shadow_tint=0.6, highlight_hue=0.0, highlight_tint=0.6)
        ramp = _gray_ramp(64)
        self.assertTrue(np.allclose(low.apply(ramp), high.apply(ramp), atol=1e-6))

        # 非默认色相组合：绿阴影（120°）+ 品红高光（300°）
        green_magenta = SplitToneEffect(
            strength=1.0,
            shadow_hue=120.0,
            shadow_tint=0.6,
            highlight_hue=300.0,
            highlight_tint=0.6,
        )
        shadow_hue = _pixel_stats(green_magenta.apply(_gray(0.30))[0, 0])[2]
        highlight_hue = _pixel_stats(green_magenta.apply(_gray(0.80))[0, 0])[2]
        self.assertLess(_hue_distance(shadow_hue, 120.0), 1.0)
        self.assertLess(_hue_distance(highlight_hue, 300.0), 1.0)

    def test_strength_and_tint_scale_linearly_inside_gamut(self) -> None:
        # 阴影：g=0.30，色相 220°、tint=0.6 → 色度 ≈0.03334；tint=1.0 → ≈0.05556，均在色域内
        for strength in (0.1, 0.25, 0.5, 0.75, 1.0):
            effect = SplitToneEffect(strength=strength, shadow_tint=0.6, highlight_tint=0.0)
            chroma = _pixel_stats(effect.apply(_gray(0.30))[0, 0])[1]
            self.assertAlmostEqual(chroma, 0.03334 * strength, delta=5e-4, msg=f"阴影 strength={strength}")
        for tint in (0.1, 0.25, 0.5, 0.75, 1.0):
            effect = SplitToneEffect(strength=1.0, shadow_tint=tint, highlight_tint=0.0)
            chroma = _pixel_stats(effect.apply(_gray(0.30))[0, 0])[1]
            self.assertAlmostEqual(chroma, 0.05556 * tint, delta=6e-4, msg=f"阴影 tint={tint}")

        # 高光：g=0.65 在 tint 1.0 时仍在色域内（输出 R≈0.762）；tint=0.6 时色度 ≈0.0307，
        # 即随 strength 线性：C ≈ 0.0307 * strength（= 0.0512 * (0.6 * strength)）。
        for strength in (0.25, 0.5, 0.75, 1.0):
            effect = SplitToneEffect(strength=strength, highlight_tint=0.6, shadow_tint=0.0)
            chroma = _pixel_stats(effect.apply(_gray(0.65))[0, 0])[1]
            self.assertAlmostEqual(chroma, 0.0307 * strength, delta=5e-4, msg=f"高光 strength={strength}")
        for tint in (0.1, 0.25, 0.5, 0.75, 1.0):
            effect = SplitToneEffect(strength=1.0, highlight_tint=tint, shadow_tint=0.0)
            chroma = _pixel_stats(effect.apply(_gray(0.65))[0, 0])[1]
            self.assertAlmostEqual(chroma, 0.0512 * tint, delta=6e-4, msg=f"高光 tint={tint}")

        # 加幅不超过规格上限 strength * tint * MAX_TINT（MAX_TINT 约 0.10–0.15）
        worst = _pixel_stats(
            SplitToneEffect(strength=1.0, shadow_tint=1.0, highlight_tint=1.0).apply(_gray(0.30))[0, 0]
        )[1]
        self.assertLessEqual(worst, _MAX_DELTA + 1e-3)


# ---------------------------------------------------------------------------
# 亮度 / 中性 / 渐变 / 无光源
# ---------------------------------------------------------------------------
class SplitToneToneAndNeutralAdversarialTests(unittest.TestCase):
    """亮度保持、中性灰阶、纯黑 / 纯白保护、渐变、逐像素与“不是光源”的证据。"""

    def test_neutral_ramp_is_tinted_by_band_never_randomly(self) -> None:
        ramp = _gray_ramp(256)
        effect = SplitToneEffect(strength=1.0)
        out = effect.apply(ramp)
        lightness_in, chroma_in, _ = _stats(ramp)
        lightness_out, chroma_out, hue_out = _stats(out)
        gray_values = ramp[:, 0, 0]

        # 灰阶上 OKLab L 保持（默认 strength=1；实测漂移 < 1e-6）
        self.assertLess(float(np.abs(lightness_out - lightness_in).max()), 0.001)

        # 任何带色像素只能属于两个目标色相（冷阴影 220° / 暖高光 45°），不得出现随机色相
        bad: list[str] = []
        for index in range(len(ramp)):
            if chroma_out[index] <= 0.0015:
                continue
            if min(_hue_distance(hue_out[index], 220.0), _hue_distance(hue_out[index], 45.0)) > 5.0:
                bad.append(
                    f"sRGB {gray_values[index]:.3f}: C={chroma_out[index]:.4f}, h={hue_out[index]:.1f}°"
                )
        self.assertEqual(bad, [], msg="中性灰阶出现非目标色相：\n" + "\n".join(bad[:10]))

        # 阴影带（sRGB 0.15–0.42）：冷色 220°，峰值在 sRGB≈0.15 附近
        for value, chroma_min in ((0.15, 0.035), (0.30, 0.015), (0.42, 0.002)):
            index = _gray_index(256, value)
            self.assertLess(_hue_distance(hue_out[index], 220.0), 1.0, msg=f"sRGB {value}")
            self.assertGreater(chroma_out[index], chroma_min, msg=f"sRGB {value}")
        # 高光带（sRGB 0.70–0.90）：暖色 45°
        for value, chroma_min in ((0.70, 0.020), (0.85, 0.035), (0.90, 0.020)):
            index = _gray_index(256, value)
            self.assertLess(_hue_distance(hue_out[index], 45.0), 1.0, msg=f"sRGB {value}")
            self.assertGreater(chroma_out[index], chroma_min, msg=f"sRGB {value}")

        # 中间调分界附近（sRGB 0.45–0.55）确实克制；sRGB 0.48/0.50 几乎完全中性
        for value in (0.45, 0.48, 0.50, 0.52, 0.55):
            index = _gray_index(256, value)
            self.assertLess(chroma_out[index], 0.005, msg=f"中间调 sRGB {value} 染色过强")
        for value in (0.48, 0.50):
            index = _gray_index(256, value)
            self.assertLess(chroma_out[index], 0.001, msg=f"分界附近 sRGB {value} 应接近中性")

        shadow_peak = float(chroma_out[gray_values <= 0.45].max())
        highlight_peak = float(chroma_out[gray_values >= 0.60].max())
        mid_mean = float(chroma_out[(gray_values >= 0.45) & (gray_values <= 0.55)].mean())
        self.assertGreater(shadow_peak, 0.035)
        self.assertGreater(highlight_peak, 0.035)
        self.assertLess(mid_mean, 0.10 * min(shadow_peak, highlight_peak), msg="中间调平均染色应远小于峰值")

        # characterization：真正克制的只是 sRGB≈0.45–0.55；0.60 / 0.65 已处在高光过渡带，
        # 分别约为峰值的 25% / 44%。文档若写“中间调尽量少染”，应同时说明过渡带范围。
        self.assertTrue(0.008 < chroma_out[_gray_index(256, 0.60)] < 0.012)
        self.assertTrue(0.015 < chroma_out[_gray_index(256, 0.65)] < 0.021)

    def test_pure_black_and_white_stay_neutral_under_extreme_configs(self) -> None:
        configs = (
            dict(strength=1.0),
            dict(strength=1.0, shadow_tint=1.0, highlight_tint=1.0),
            dict(strength=1.0, shadow_tint=1.0, highlight_tint=1.0, balance=1.0),
            dict(strength=1.0, shadow_tint=1.0, highlight_tint=1.0, balance=-1.0),
            dict(strength=1.0, shadow_hue=120.0, highlight_hue=300.0, shadow_tint=1.0, highlight_tint=1.0),
            dict(strength=1.0, shadow_hue=0.0, highlight_hue=360.0, shadow_tint=1.0, highlight_tint=1.0),
            dict(strength=1.0, shadow_hue=315.0, highlight_hue=165.0, shadow_tint=1.0, highlight_tint=1.0, balance=1.0),
        )
        for overrides in configs:
            with self.subTest(config=overrides):
                effect = SplitToneEffect(**overrides)
                out = effect.apply(_grays(0.0, 1.0))
                black = out[0, 0]
                white = out[1, 0]
                self.assertTrue(np.array_equal(black, np.zeros(3, dtype=np.float32)), msg=f"纯黑被染色：{black}")
                np.testing.assert_allclose(white, np.ones(3, dtype=np.float32), atol=1e-6)
                self.assertLess(_pixel_stats(black)[1], 1e-7)
                self.assertLess(_pixel_stats(white)[1], 1e-6)

                # 灰阶渐变：只有原本纯黑 / 纯白的端点落在整像素 0 / 1，其余像素不坍塌
                ramp_out = effect.apply(_gray_ramp(256))
                self.assertEqual(int((ramp_out <= 0.001).all(axis=-1).sum()), 1)
                self.assertEqual(int((ramp_out >= 0.999).all(axis=-1).sum()), 1)

    def test_near_black_and_near_white_protection_default_and_extreme(self) -> None:
        levels = (0.0, 0.005, 0.02, 0.05, 0.10, 0.15, 0.85, 0.90, 0.95, 0.98, 0.99, 1.0)
        for tint in (0.35, 1.0):
            with self.subTest(tint=tint):
                effect = SplitToneEffect(strength=1.0, shadow_tint=tint, highlight_tint=tint)
                chroma = _stats(effect.apply(_grays(*levels)))[1]
                (
                    c_black, c_005, c_02, c_05, c_10, c_15,
                    c_85, c_90, c_95, c_98, c_99, c_white,
                ) = (float(value) for value in chroma)

                # 纯黑 / 纯白几乎零染色
                self.assertLess(c_black, 1e-7)
                self.assertLess(c_white, 1e-6)

                # 近黑：随亮度上升单调增加，且相对阴影峰值被明显压低
                self.assertLess(c_005, c_02)
                self.assertLess(c_02, c_05)
                self.assertLess(c_05, c_10)
                self.assertLess(c_10, c_15)
                self.assertLess(c_005, 0.40 * c_15, msg=f"近黑 sRGB 0.005 保护不足：{c_005:.4f} vs {c_15:.4f}")
                self.assertLess(c_02, 0.55 * c_15, msg=f"近黑 sRGB 0.02 保护不足：{c_02:.4f} vs {c_15:.4f}")

                # 近白：从峰值（≈sRGB 0.85）向纯白单调衰减，sRGB 0.95 / 0.98 被明显压低
                self.assertGreater(c_85, c_90)
                self.assertGreater(c_90, c_95)
                self.assertGreater(c_95, c_98)
                self.assertGreater(c_98, c_99)
                self.assertGreater(c_99, c_white)
                self.assertLess(c_98, 0.10 * c_85, msg=f"近白 sRGB 0.98 保护不足：{c_98:.4f} vs {c_85:.4f}")
                self.assertLess(c_95, 0.40 * c_85, msg=f"近白 sRGB 0.95 保护不足：{c_95:.4f} vs {c_85:.4f}")
                self.assertLess(c_90, 0.80 * c_85, msg=f"近白 sRGB 0.90 保护不足：{c_90:.4f} vs {c_85:.4f}")

        # balance=±1 的极端 tint 下保护仍然成立（分界移动不应突破纯黑 / 纯白保护）
        for balance in (-1.0, 0.0, 1.0):
            with self.subTest(balance=balance):
                effect = SplitToneEffect(
                    strength=1.0, shadow_tint=1.0, highlight_tint=1.0, balance=balance
                )
                chroma = _stats(effect.apply(_grays(0.0, 0.005, 0.15, 0.85, 0.98, 1.0)))[1]
                c_black, c_005, c_15, c_85, c_98, c_white = (float(value) for value in chroma)
                self.assertLess(c_black, 1e-7)
                self.assertLess(c_white, 1e-6)
                self.assertLess(c_005, 0.40 * c_15)
                self.assertLess(c_98, 0.10 * c_85)

    def test_black_to_white_gradient_band_assignment_and_lightness(self) -> None:
        height, width = 48, 64
        yy = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
        xx = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]
        tone = (0.5 * (yy + xx)).astype(np.float32)  # 黑→白二维渐变（左上黑、右下白）
        gray = tone[:, :, None] * np.ones((1, 1, 3), dtype=np.float32)
        flat_tone = tone.reshape(-1)

        for name, overrides, shadow_hue, highlight_hue in (
            ("default", {}, 220.0, 45.0),
            ("reverse", {"shadow_hue": 45.0, "highlight_hue": 220.0}, 45.0, 220.0),
        ):
            with self.subTest(direction=name):
                effect = SplitToneEffect(strength=1.0, **overrides)
                out = effect.apply(gray)
                self.assertEqual(out.shape, gray.shape)
                self.assertEqual(out.dtype, np.float32)
                self.assertTrue(np.isfinite(out).all())
                self.assertGreaterEqual(float(out.min()), 0.0)
                self.assertLessEqual(float(out.max()), 1.0)

                lightness_in, chroma_in, _ = _stats(gray)
                lightness_out, chroma_out, hue_out = _stats(out)
                self.assertLess(float(np.abs(lightness_out - lightness_in).max()), 0.002, msg="渐变上亮度应保持")
                self.assertLess(float(np.abs(lightness_out - lightness_in).mean()), 0.0005)

                # 阴影带：冷 / 暖（按配置）且不含随机色相
                shadow_mask = (flat_tone >= 0.08) & (flat_tone <= 0.40)
                self.assertGreater(float(chroma_out[shadow_mask].min()), 0.0015)
                shadow_hue_dev = [float(_hue_distance(h, shadow_hue)) for h in hue_out[shadow_mask]]
                self.assertLess(max(shadow_hue_dev), 2.0, msg="阴影带出现偏离目标色相的像素")

                # 高光带：目标色相
                highlight_mask = (flat_tone >= 0.68) & (flat_tone <= 0.92)
                self.assertGreater(float(chroma_out[highlight_mask].min()), 0.015)
                highlight_hue_dev = [float(_hue_distance(h, highlight_hue)) for h in hue_out[highlight_mask]]
                self.assertLess(max(highlight_hue_dev), 2.0, msg="高光带出现偏离目标色相的像素")

                # 中间调分界附近保持中性
                mid_mask = (flat_tone >= 0.46) & (flat_tone <= 0.52)
                self.assertLess(float(chroma_out[mid_mask].max()), 0.002)

                # 任何带色像素都属于两个目标色相之一
                random_band = [
                    (float(flat_tone[i]), float(chroma_out[i]), float(hue_out[i]))
                    for i in range(len(flat_tone))
                    if chroma_out[i] > 0.0015
                    and min(
                        _hue_distance(hue_out[i], shadow_hue),
                        _hue_distance(hue_out[i], highlight_hue),
                    ) > 5.0
                ]
                self.assertEqual(random_band, [])

                # 只有原本纯黑（左上角）与纯白（右下角）的整像素落在 0 / 1
                self.assertEqual(int((out <= 0.001).all(axis=-1).sum()), 1)
                self.assertEqual(int((out >= 0.999).all(axis=-1).sum()), 1)
                self.assertEqual(int((chroma_in > 1e-6).sum()), 0, msg="灰阶输入应为中性")

    def test_lightness_drift_and_no_light_boost_on_full_srgb_grid(self) -> None:
        grid = _dense_srgb_grid(17)  # 4913 个点，覆盖整个 sRGB 立方体
        lightness_in, chroma_in, _ = _stats(grid)
        cases = (
            # 名称, 参数, |dL| 上界, 色度增量上界, 正向 dL（提亮）上界
            ("default", dict(strength=1.0), 0.008, 0.045, 0.008),
            ("extreme", dict(strength=1.0, shadow_tint=1.0, highlight_tint=1.0), 0.022, 0.125, 0.022),
            ("extreme_balance_plus", dict(strength=1.0, shadow_tint=1.0, highlight_tint=1.0, balance=1.0), 0.022, 0.125, 0.022),
            ("extreme_balance_minus", dict(strength=1.0, shadow_tint=1.0, highlight_tint=1.0, balance=-1.0), 0.022, 0.125, 0.022),
            (
                "reverse_extreme",
                dict(
                    strength=1.0,
                    shadow_hue=45.0,
                    highlight_hue=220.0,
                    shadow_tint=1.0,
                    highlight_tint=1.0,
                ),
                0.022,
                0.125,
                0.022,
            ),
            (
                "green_magenta_extreme",
                dict(
                    strength=1.0,
                    shadow_hue=120.0,
                    highlight_hue=300.0,
                    shadow_tint=1.0,
                    highlight_tint=1.0,
                    balance=-0.5,
                ),
                0.022,
                0.125,
                0.022,
            ),
        )
        for name, overrides, dl_bound, gain_bound, positive_bound in cases:
            with self.subTest(config=name):
                effect = SplitToneEffect(**overrides)
                out = effect.apply(grid)
                self.assertEqual(out.shape, grid.shape)
                self.assertEqual(out.dtype, np.float32)
                self.assertTrue(np.isfinite(out).all())
                self.assertGreaterEqual(float(out.min()), 0.0)
                self.assertLessEqual(float(out.max()), 1.0)

                lightness_out, chroma_out, _ = _stats(out)
                delta_l = lightness_out - lightness_in
                # 亮度保持：实测默认 |dL|max≈0.0068、极端≈0.0191（色域压缩导致 OKLab L 小漂移），
                # 远小于“把阴影提亮 / 给高光加光”的量级；平均漂移接近 0。
                self.assertLessEqual(float(np.abs(delta_l).max()), dl_bound, msg=f"{name}: |dL| 超界")
                self.assertLessEqual(float(delta_l.max()), positive_bound, msg=f"{name}: 出现明显亮度抬升")
                self.assertLess(float(abs(delta_l.mean())), 0.003, msg=f"{name}: 平均亮度漂移过大")

                # 色度增量有界：每像素加幅不超过 strength*tint*MAX_TINT 的物理上限
                chroma_gain = chroma_out - chroma_in
                self.assertLessEqual(float(chroma_gain.max()), gain_bound, msg=f"{name}: 色度增量超界")
                self.assertLessEqual(float(chroma_out.max()), float(chroma_in.max()) + gain_bound)

                # 整像素不坍塌：只有全黑 / 全白输入本身对应整像素 0 / 1
                self.assertEqual(int((out <= 0.001).all(axis=-1).sum()), 1, msg=f"{name}: 出现额外整像素黑")
                self.assertEqual(int((out >= 0.999).all(axis=-1).sum()), 1, msg=f"{name}: 出现额外整像素白")

    def test_pointwise_no_spatial_spread_halo_or_brightening(self) -> None:
        effect = SplitToneEffect(
            strength=1.0, shadow_tint=0.7, highlight_tint=0.7, balance=0.2
        )
        target = (0.22, 0.18, 0.12)

        # 逐像素：把同一个暖色像素分别放在暗背景与亮背景中，结果必须完全相同（无邻域混合 / 光晕）
        isolated = np.full((7, 7, 3), 0.12, dtype=np.float32)
        isolated[3, 3] = target
        surrounded = np.full((7, 7, 3), 0.90, dtype=np.float32)
        surrounded[3, 3] = target
        self.assertTrue(
            np.allclose(effect.apply(isolated)[3, 3], effect.apply(surrounded)[3, 3], atol=1e-7),
            msg="中心像素结果依赖邻域 → 存在空间混合 / 光晕",
        )

        # 整图应用 == 逐像素应用（无空间运算）
        rng = np.random.default_rng(20261219)
        image = rng.random((9, 11, 3), dtype=np.float32)
        full = effect.apply(image)
        per_pixel = np.concatenate(
            [effect.apply(image[i : i + 1, j : j + 1]) for i in range(9) for j in range(11)], axis=0
        ).reshape(9, 11, 3)
        # 批处理与单像素的 float32 矩阵乘 / 幂运算路径不同，实测最大差异 ≈1.9e-6；
        # 这里用 1e-5 容差即可区分“逐像素”与真正的空间混合（后者差异在 1e-2 量级）。
        self.assertTrue(np.allclose(full, per_pixel, atol=1e-5), msg="整图结果与逐像素结果不一致")

        # 不是光源：暗像素不会被提亮成亮块，最亮像素不会被推高，平均亮度不变
        lightness_in, _, _ = _stats(image)
        lightness_out, _, _ = _stats(full)
        delta_l = lightness_out - lightness_in
        self.assertLessEqual(float(np.abs(delta_l).max()), 0.012)
        self.assertLessEqual(float(delta_l.mean()), 0.001, msg="平均亮度上升 → 可能被当作加光")
        self.assertGreaterEqual(float(delta_l.mean()), -0.002)
        self.assertLessEqual(
            float(lightness_out.max()), float(lightness_in.max()) + 0.010, msg="高光被推亮 → 可能被当作加光"
        )
        dark = lightness_in < 0.40
        self.assertTrue(dark.any())
        self.assertLess(float(lightness_out[dark].max()), 0.42, msg="暗部被明显提亮")
        # 确定性随机图上 RGB 通道值不被推到 [0,1] 之外
        self.assertGreaterEqual(float(full.min()), 0.0)
        self.assertLessEqual(float(full.max()), 1.0)

    def test_weight_profile_is_continuous_with_no_band_edge_jumps(self) -> None:
        """阴影带 / 高光带 / 近黑近白保护 / 分界点的权重都应平滑，不能在灰阶上出现阶跃。

        在 4097 级 sRGB 灰阶上一阶差分检查：色度每步变化、可见色度处的色相跳变、亮度漂移。
        实测（默认）：max|ΔC|≈0.0011/步、色相跳变 ≤0.02°、dL=0；
        极端 tint=1：max|ΔC|≈0.0031/步、色相跳变 ≤0.5°、|dL|≤0.005。
        """
        steps = 4097
        ramp = _gray_ramp(steps)
        lightness_in, _, _ = _stats(ramp)
        cases = (
            ("default", dict(strength=1.0), 0.0015, 0.10, 0.001),
            ("extreme", dict(strength=1.0, shadow_tint=1.0, highlight_tint=1.0), 0.004, 1.0, 0.010),
            (
                "extreme_balance_plus",
                dict(strength=1.0, shadow_tint=1.0, highlight_tint=1.0, balance=1.0),
                0.004,
                1.0,
                0.010,
            ),
            (
                "extreme_balance_minus",
                dict(strength=1.0, shadow_tint=1.0, highlight_tint=1.0, balance=-1.0),
                0.004,
                1.0,
                0.010,
            ),
        )
        for name, overrides, chroma_step_bound, hue_step_bound, lightness_bound in cases:
            with self.subTest(config=name):
                out = SplitToneEffect(**overrides).apply(ramp)
                lightness_out, chroma_out, hue_out = _stats(out)
                chroma_steps = np.abs(np.diff(chroma_out))
                worst_index = int(chroma_steps.argmax())
                self.assertLessEqual(
                    float(chroma_steps.max()),
                    chroma_step_bound,
                    msg=f"{name}: 色度在 sRGB≈{worst_index / (steps - 1):.3f} 处出现跳变 {chroma_steps.max():.4f}",
                )
                # 连续两步色度均可见时，色相不应跳变；分界处色度趋 0，色相翻转不可见
                visible = (chroma_out[:-1] > 0.002) & (chroma_out[1:] > 0.002)
                if visible.any():
                    hue_steps = [
                        _hue_distance(float(hue_out[i]), float(hue_out[i + 1]))
                        for i in np.where(visible)[0]
                    ]
                    self.assertLessEqual(
                        max(hue_steps), hue_step_bound, msg=f"{name}: 色相在可见色度处跳变 {max(hue_steps):.2f}°"
                    )
                self.assertLess(
                    float(np.abs(lightness_out - lightness_in).max()),
                    lightness_bound,
                    msg=f"{name}: 灰阶亮度漂移",
                )

    def test_extended_highlight_headroom_is_preserved_not_amplified(self) -> None:
        effect = SplitToneEffect(strength=1.0, shadow_tint=0.6, highlight_tint=0.6)
        inputs = _pixels(
            [
                (1.2, 0.8, 0.5),
                (1.5, 1.2, 0.9),
                (2.0, 2.0, 2.0),
                (1.0, 1.5, 0.2),
                (0.999, 1.5, 0.2),
                (0.8, 0.8, 0.8),
            ]
        )
        out = effect.apply(inputs)
        self.assertTrue(np.isfinite(out).all())
        self.assertGreaterEqual(float(out.min()), 0.0)

        base = np.minimum(inputs, np.float32(1.0))
        excess = np.maximum(inputs - np.float32(1.0), np.float32(0.0))
        # 大于 1 的高光余量应“原样加回”：out - excess == apply(base)
        self.assertTrue(np.allclose(out - excess, effect.apply(base), atol=2e-7))

        # 余量通道不被放大或吃掉：R 通道 1.5 保持 ≥1.5，纯白扩展 2.0 保持 2.0
        self.assertAlmostEqual(float(out[1, 0, 0]), 1.5, delta=1e-5)
        np.testing.assert_allclose(out[2, 0], (2.0, 2.0, 2.0), atol=1e-6)
        # 整体不产生比输入更高的通道（没有凭空加光）
        self.assertLessEqual(float(out.max()), float(inputs.max()) + 1e-6)

        # 基底 [0,1] 的亮度保持；余量保持不改变这一点
        lightness_in, _, _ = _stats(base)
        lightness_out, _, _ = _stats(out - excess)
        self.assertLess(float(np.abs(lightness_out - lightness_in).max()), 0.01)


# ---------------------------------------------------------------------------
# balance 语义与副作用
# ---------------------------------------------------------------------------
class SplitToneBalanceAdversarialTests(unittest.TestCase):
    """balance：移动阴影 / 高光分界（按亮度带，而不是按颜色），并刻画振幅副作用。"""

    _BASE = dict(strength=1.0, shadow_hue=220.0, shadow_tint=0.6, highlight_hue=45.0, highlight_tint=0.6)

    def test_balance_flips_mid_gray_between_cool_shadow_and_warm_highlight(self) -> None:
        mid = _gray(0.50)
        chroma: dict[float, float] = {}
        hue: dict[float, float] = {}
        for balance in (-1.0, -0.5, 0.0, 0.5, 1.0):
            effect = SplitToneEffect(**self._BASE, balance=balance)
            _, c_value, h_value = _pixel_stats(effect.apply(mid)[0, 0])
            chroma[balance] = c_value
            hue[balance] = h_value

        # 负 balance：中灰被划入阴影 → 冷色 220°，且 -1 比 -0.5 更强
        self.assertGreater(chroma[-1.0], 0.02)
        self.assertGreater(chroma[-0.5], 0.004)
        self.assertLess(_hue_distance(hue[-1.0], 220.0), 3.0)
        self.assertLess(_hue_distance(hue[-0.5], 220.0), 3.0)
        # 默认：中灰几乎不染（分界落在中灰附近）
        self.assertLess(chroma[0.0], 0.0015)
        # 正 balance：中灰被划入高光 → 暖色 45°；+1 比 +0.5 更强
        self.assertGreater(chroma[0.5], 0.01)
        self.assertGreater(chroma[1.0], 0.03)
        self.assertLess(_hue_distance(hue[0.5], 45.0), 3.0)
        self.assertLess(_hue_distance(hue[1.0], 45.0), 3.0)

        # 形状：以 0 附近为谷，两侧各自单调增强
        self.assertLess(chroma[0.0], chroma[-0.5])
        self.assertLess(chroma[0.0], chroma[0.5])
        self.assertLess(chroma[0.0], chroma[0.5])
        self.assertLess(chroma[0.5], chroma[1.0])
        self.assertLess(chroma[-0.5], chroma[-1.0])

        # balance 是“按影调带移动”，不是“固定给某些颜色加色”：
        # 交换色相后，同一中灰在负 balance 下变暖、正 balance 下变冷。
        reverse = dict(strength=1.0, shadow_hue=45.0, shadow_tint=0.6, highlight_hue=220.0, highlight_tint=0.6)
        _, c_neg, h_neg = _pixel_stats(SplitToneEffect(**reverse, balance=-1.0).apply(mid)[0, 0])
        _, c_pos, h_pos = _pixel_stats(SplitToneEffect(**reverse, balance=1.0).apply(mid)[0, 0])
        self.assertGreater(c_neg, 0.02)
        self.assertGreater(c_pos, 0.03)
        self.assertLess(_hue_distance(h_neg, 45.0), 3.0, msg="负 balance 应把中灰交给阴影（此处阴影为暖色）")
        self.assertLess(_hue_distance(h_pos, 220.0), 3.0, msg="正 balance 应把中灰交给高光（此处高光为冷色）")

    def test_balance_moves_boundary_monotonically_on_both_sides_and_flips_dark_midtone(self) -> None:
        balances = (-1.0, -0.75, -0.5, -0.25, 0.0, 0.25, 0.5, 0.75, 1.0)

        def chroma_curve(value: float) -> list[float]:
            return [
                _pixel_stats(SplitToneEffect(**self._BASE, balance=b).apply(_gray(value))[0, 0])[1]
                for b in balances
            ]

        # 暗部（sRGB 0.20 / 0.30）：越偏正 balance，阴影染色越弱（分界下移，暗部让位给高光）
        for value in (0.20, 0.30):
            curve = chroma_curve(value)
            for earlier, later in zip(curve, curve[1:]):
                self.assertGreaterEqual(earlier + 1e-5, later, msg=f"sRGB {value} 阴影色度应随 balance 单调不增")
            self.assertGreater(curve[0], curve[-1] * 1.5, msg=f"sRGB {value} 两端应有明显差异")

        # 亮部（sRGB 0.65 / 0.72 / 0.80）：越偏正 balance，高光染色越强（分界下移，更多中间调进入高光）
        for value in (0.65, 0.72, 0.80):
            curve = chroma_curve(value)
            for earlier, later in zip(curve, curve[1:]):
                self.assertLessEqual(earlier - 1e-5, later, msg=f"sRGB {value} 高光色度应随 balance 单调不减")
            self.assertGreater(curve[-1], curve[0] * 1.5, msg=f"sRGB {value} 两端应有明显差异")

        # 暗中间调 sRGB 0.35（L≈0.465）：在 balance=+0.5 仍属阴影（冷 220°），
        # balance=+1 时被下移的分界（L=0.42）划入高光（暖 45°）——色带随 balance 翻转。
        low = _pixel_stats(SplitToneEffect(**self._BASE, balance=0.5).apply(_gray(0.35))[0, 0])
        high = _pixel_stats(SplitToneEffect(**self._BASE, balance=1.0).apply(_gray(0.35))[0, 0])
        self.assertLess(_hue_distance(low[2], 220.0), 3.0, msg="balance=+0.5 时 sRGB 0.35 仍应为阴影冷色")
        self.assertLess(_hue_distance(high[2], 45.0), 3.0, msg="balance=+1 时 sRGB 0.35 应被划入高光暖色")
        self.assertGreater(low[1], 0.001, msg="balance=+0.5 时 sRGB 0.35 仍是弱冷色")
        self.assertGreater(high[1], 0.003, msg="balance=+1 时 sRGB 0.35 应有可见暖色")

    def test_balance_amplitude_side_effect_characterization(self) -> None:
        """characterization：balance 不只移动分界，也会明显改变让位一侧的峰值振幅。

        实测（默认 hue / tint=0.35）：
        * balance=-1 时高光峰值从 sRGB 0.85 的 C≈0.0415 降到 ≈0.0179（约 43%）；
        * balance=+1 时 sRGB 0.20 的阴影从 C≈0.0360 降到 ≈0.0086（约 24%）。
        原因是阴影带 [pivot-0.34, pivot] / 高光带 [pivot, pivot+0.32] 随 pivot 整体滑动，
        遇固定的近黑 / 近白保护后被截断。语义方向正确（见其他 balance 测试），但文档只写
        “移动分界”，未提振幅变化；详见报告 Should / 文档建议。
        """
        default = SplitToneEffect(strength=1.0)
        highlight_shift = SplitToneEffect(strength=1.0, balance=-1.0)
        shadow_shift = SplitToneEffect(strength=1.0, balance=1.0)

        c_hi_default = _pixel_stats(default.apply(_gray(0.85))[0, 0])[1]
        c_hi_neg = _pixel_stats(highlight_shift.apply(_gray(0.85))[0, 0])[1]
        self.assertLess(c_hi_neg, 0.5 * c_hi_default, msg="balance=-1 应显著压低高光染色峰值")
        self.assertLess(c_hi_neg, 0.019)
        self.assertGreater(c_hi_neg, 0.015)

        c_sh_default = _pixel_stats(default.apply(_gray(0.20))[0, 0])[1]
        c_sh_pos = _pixel_stats(shadow_shift.apply(_gray(0.20))[0, 0])[1]
        self.assertLess(c_sh_pos, 0.35 * c_sh_default, msg="balance=+1 应显著压低暗部阴影染色")
        self.assertLess(c_sh_pos, 0.010)
        self.assertGreater(c_sh_pos, 0.006)

        # 副作用不破坏亮度保持与目标色相
        l_in, _, _ = _pixel_stats(_gray(0.85)[0, 0])
        l_out, _, hue_out = _pixel_stats(highlight_shift.apply(_gray(0.85))[0, 0])
        self.assertAlmostEqual(l_out, l_in, delta=0.003)
        self.assertLess(_hue_distance(hue_out, 45.0), 3.0)


# ---------------------------------------------------------------------------
# 极端参数 / 色域 / 裁切 / 已有颜色
# ---------------------------------------------------------------------------
class SplitToneExtremeAndGamutAdversarialTests(unittest.TestCase):
    """极端参数、全色相扫描、全 sRGB 网格、色域边界、通道钉住与已有颜色交互。"""

    def test_extreme_full_hue_pair_sweep_on_neutral_ramp_is_bounded(self) -> None:
        ramp = _gray_ramp(64)
        lightness_in, _, _ = _stats(ramp)
        worst_abs_dl = 0.0
        worst_positive_dl = 0.0
        worst_chroma = 0.0
        worst_case: tuple[int, int, float] | None = None

        for shadow_hue in range(0, 360, 15):
            for highlight_hue in range(0, 360, 15):
                effect = SplitToneEffect(
                    strength=1.0,
                    shadow_hue=float(shadow_hue),
                    shadow_tint=1.0,
                    highlight_hue=float(highlight_hue),
                    highlight_tint=1.0,
                )
                out = effect.apply(ramp)
                self.assertEqual(out.shape, ramp.shape)
                self.assertEqual(out.dtype, np.float32)
                self.assertTrue(np.isfinite(out).all())
                self.assertGreaterEqual(float(out.min()), 0.0)
                self.assertLessEqual(float(out.max()), 1.0)

                lightness_out, chroma_out, _ = _stats(out)
                delta_l = lightness_out - lightness_in
                abs_dl = float(np.abs(delta_l).max())
                positive_dl = float(delta_l.max())
                chroma_max = float(chroma_out.max())
                if abs_dl > worst_abs_dl:
                    worst_abs_dl = abs_dl
                if positive_dl > worst_positive_dl:
                    worst_positive_dl = positive_dl
                if chroma_max > worst_chroma:
                    worst_chroma = chroma_max
                    worst_case = (shadow_hue, highlight_hue, float(ramp[int(chroma_out.argmax()), 0, 0]))

                # 整像素不坍塌：只有原本纯黑 / 纯白的端点落在整像素 0 / 1
                self.assertEqual(int((out <= 0.001).all(axis=-1).sum()), 1)
                self.assertEqual(int((out >= 0.999).all(axis=-1).sum()), 1)

        # 全色相极端扫描（strength=1、tint=1）实测：64 级灰阶上 |dL|max≈0.0083、
        # 正向≈+0.0083、最高色度≈0.118（高光 135°、sRGB≈0.841；256 级灰阶上 165° 达 0.1188；
        # 暗部品红 315° 约 0.117）；仍在 <0.125 的“非荧光”范围内。
        self.assertLessEqual(worst_abs_dl, 0.010, msg=f"极端全色相：|dL|max={worst_abs_dl:.5f}")
        self.assertLessEqual(worst_positive_dl, 0.010, msg=f"极端全色相：正向 dL={worst_positive_dl:.5f}")
        self.assertLessEqual(worst_chroma, 0.125, msg=f"极端全色相：最高色度 {worst_chroma:.4f} 接近荧光")
        # 确认扫描确实覆盖了高强度区间（非空测）
        self.assertGreater(worst_chroma, 0.10)
        self.assertGreater(worst_abs_dl, 0.005)
        # 灰阶上 0.125 已属“明显但非霓虹”的上限；记录最坏组合便于报告复现
        self.assertIsNotNone(worst_case)

        # 最坏色度样例（暗部品红 315° / 高光暖绿 165°）应仍在色域内且不爆亮度
        violet = SplitToneEffect(
            strength=1.0, shadow_hue=315.0, shadow_tint=1.0, highlight_hue=0.0, highlight_tint=0.0
        ).apply(_gray(0.145))[0, 0]
        self.assertEqual(int((violet > 0.0).sum()) >= 2, True)
        self.assertLessEqual(float(violet.max()), 1.0)
        self.assertLess(abs(_pixel_stats(violet)[0] - _pixel_stats(_gray(0.145)[0, 0])[0]), 0.010)

    def test_extreme_gamut_clipping_is_bounded_and_only_endpoints_collapse(self) -> None:
        # 极端参数下，近黑 / 高光通道可能被色域压缩钉在 0 / 1（如 g=0.10 的 R=0、g=0.80 的 R=1）；
        # 这是压缩到色域边界（不是越界），但需确认：(a) 只在边界；(b) 无整像素坍塌；
        # (c) 无溢出 / NaN；(d) 灰阶上只有纯黑 / 纯白两个端点整像素落在 0 / 1。
        ramp = _gray_ramp(257)
        effect = SplitToneEffect(strength=1.0, shadow_tint=1.0, highlight_tint=1.0)
        out = effect.apply(ramp)
        self.assertTrue(np.isfinite(out).all())
        self.assertGreaterEqual(float(out.min()), 0.0)
        self.assertLessEqual(float(out.max()), 1.0)
        self.assertEqual(int((out <= 0.001).all(axis=-1).sum()), 1)
        self.assertEqual(int((out >= 0.999).all(axis=-1).sum()), 1)

        # 通道钉住发生在 0 边界（精确 0.0）与 1 边界附近（float32 的 0.99999994 / 1.0）；
        # 不存在越界值；下面统计钉住通道数量，确认不是整个画面被裁平。
        pinned_zero = int((out <= 1e-6).sum())
        pinned_one = int((out >= 1.0 - 1e-6).sum())

        # 默认强度下中性灰阶内部没有任何通道撞到 0 / 1（不硬裁切）
        default_out = SplitToneEffect(strength=1.0).apply(ramp)
        interior = default_out[1:-1]
        self.assertGreater(float(interior.min()), 0.001)
        self.assertLess(float(interior.max()), 0.999)
        self.assertEqual(int((interior <= 0.0005).sum()), 0)
        self.assertEqual(int((interior >= 0.9995).sum()), 0)

        # 极端参数下灰阶通道钉住的数量有界（实测 257 级灰阶：≤1e-6 约 71 个通道，
        # 其中 69 个精确 0；≥1-1e-6 约 52 个通道，均为 float32 的 0.99999994；
        # 集中在暗部蓝青与高光暖色，非整个画面被裁平）。
        self.assertGreater(pinned_zero, 40, msg="极端参数应确实把部分暗部通道压到 0 边界（非空测）")
        self.assertLess(pinned_zero, 120, msg=f"极端参数下过多通道钉在 0：{pinned_zero}/{out.size}")
        self.assertGreater(pinned_one, 20, msg="极端参数应确实把部分高光通道推到 1 附近（非空测）")
        self.assertLess(pinned_one, 100, msg=f"极端参数下过多通道钉在 1：{pinned_one}/{out.size}")
        # 仍保留渐变层次：相邻灰阶的平均 L 单调、内部像素不大量相同
        lightness_out, _, _ = _stats(out)
        self.assertTrue(bool((np.diff(lightness_out) >= -0.005).all()), msg="灰阶亮度顺序被破坏")

    def test_default_saturated_colors_hit_gamut_boundary_without_whole_pixel_clipping(self) -> None:
        # 默认 strength=1 对中性 / 低彩场景不钉通道（见上）；但对高饱和色，加冷 / 暖色度会
        # 把某一通道压到色域边界（柔和压缩后恰为 0 或 1）。这是“色域边界”而非硬裁剪，
        # 但值得记录：深蓝 / 暗绿阴影 R=0、亮绿高光 B=0。
        effect = SplitToneEffect(strength=1.0)
        colors = _pixels(
            [
                (0.125, 0.250, 0.125),  # 暗绿（植被阴影）
                (0.100, 0.150, 0.350),  # 深蓝
                (0.125, 0.875, 0.125),  # 亮绿
                (0.000, 0.000, 0.500),  # 纯蓝
            ]
        )
        out = effect.apply(colors)
        lightness_in, chroma_in, hue_in = _stats(colors)
        lightness_out, chroma_out, hue_out = _stats(out)
        self.assertTrue(np.isfinite(out).all())
        self.assertGreaterEqual(float(out.min()), 0.0)
        self.assertLessEqual(float(out.max()), 1.0)
        # 不产生整像素黑 / 白
        self.assertEqual(int((out <= 0.001).all(axis=-1).sum()), 0)
        self.assertEqual(int((out >= 0.999).all(axis=-1).sum()), 0)
        # 亮度保持、色度增量有界
        self.assertLess(float(np.abs(lightness_out - lightness_in).max()), 0.010)
        self.assertLessEqual(float((chroma_out - chroma_in).max()), 0.045)

        # 暗绿 / 深蓝 / 纯蓝：冷阴影把 R 压到 0 边界
        for index in (0, 1, 3):
            self.assertLess(float(out[index, 0, 0]), 1e-6, msg=f"行 {index} 的 R 通道应被压到 0 边界")
        # 亮绿：暖高光把 B 压到 0 边界
        self.assertLess(float(out[2, 0, 2]), 1e-6, msg="亮绿的 B 通道应被压到 0 边界")

        # 方向正确：冷阴影把暗绿 / 深蓝的色相拉向 220°；暖高光把亮绿拉向 45°
        self.assertLess(_hue_distance(hue_out[0], 220.0), _hue_distance(hue_in[0], 220.0))
        self.assertLess(_hue_distance(hue_out[1], 220.0), _hue_distance(hue_in[1], 220.0))
        self.assertLess(_hue_distance(hue_out[2], 45.0), _hue_distance(hue_in[2], 45.0))

        # 暗绿被拉向冷色后仍保留一定绿 / 青，而不是直接变成蓝：色相 143.9°→167.6°
        self.assertGreater(float(hue_out[0]), float(hue_in[0]))
        self.assertLess(float(hue_out[0]), 220.0)

    def test_colored_inputs_additive_semantics_and_known_limitations(self) -> None:
        """已有颜色上的加色语义与已知局限（characterization）。

        加色是“在 (a,b) 上叠加固定向量”。对中性 / 低彩像素效果符合直觉；但对**暖色暗部**
        （C 与默认加幅同量级），向量先抵消原有暖色度：彩度下降、色相沿短弧朝目标色相移动
        一小段，落到黄绿 / 橄榄区间，并不会变成冷蓝。例如深棕 (0.20,0.14,0.08)：
        C 0.035→0.018、h 65.5°→162.3°、输出 (0.124,0.165,0.144)（G 最大，偏绿灰）。
        这不是规格违规（规格就是叠加色度），但属于视觉上“冷阴影变橄榄 / 绿灰”的局限；
        详见报告 Should。若后续改为“向目标色相旋转 / 混合”，请更新本测试的 characterization 断言。
        """
        effect = SplitToneEffect(strength=1.0)
        colors = _pixels(
            [
                (0.125, 0.250, 0.125),  # 暗绿
                (0.100, 0.150, 0.350),  # 深蓝
                (0.200, 0.140, 0.080),  # 暖深棕（已知局限样例）
                (1.000, 0.900, 0.500),  # 亮黄
                (0.720, 0.800, 0.860),  # 冷亮高光
            ]
        )
        out = effect.apply(colors)
        lightness_in, chroma_in, hue_in = _stats(colors)
        lightness_out, chroma_out, hue_out = _stats(out)
        self.assertTrue(np.isfinite(out).all())
        self.assertGreaterEqual(float(out.min()), 0.0)
        self.assertLessEqual(float(out.max()), 1.0)
        # 所有样例的 L 都保持（默认 strength=1 的实测漂移 ≤0.001）
        self.assertLess(float(np.abs(lightness_out - lightness_in).max()), 0.01)

        # 1) 暗绿：冷色把绿拉向青（143.9°→167.6°），彩度略增，R 到 0
        self.assertGreater(float(hue_out[0]), float(hue_in[0]))
        self.assertLess(_hue_distance(hue_out[0], 220.0), _hue_distance(hue_in[0], 220.0))
        self.assertLessEqual(float(chroma_out[0] - chroma_in[0]), 0.01)
        self.assertLess(float(out[0, 0, 0]), 1e-6)

        # 2) 深蓝：色相 269.3°→258.1°（朝 220° 靠近），彩度 0.093→0.108，R 到 0
        self.assertLess(float(hue_out[1]), float(hue_in[1]))
        self.assertLess(_hue_distance(hue_out[1], 220.0), _hue_distance(hue_in[1], 220.0))
        self.assertGreater(float(chroma_out[1]), float(chroma_in[1]))
        self.assertLess(float(out[1, 0, 0]), 1e-6)

        # 3) 已知局限：暖深棕 → 彩度几乎减半，色相 65.5°→162.3°，输出绿通道最大（橄榄 / 绿灰）
        self.assertLess(float(chroma_out[2]), 0.65 * float(chroma_in[2]))
        self.assertGreater(float(hue_out[2]), 140.0)
        self.assertLess(_hue_distance(hue_out[2], 220.0), _hue_distance(hue_in[2], 220.0))
        self.assertGreater(float(out[2, 0, 1]), float(out[2, 0, 0]) + 0.02, msg="暖深棕输出应偏绿灰（已知局限）")
        self.assertGreater(float(out[2, 0, 1]), float(out[2, 0, 2]) + 0.01)
        # 同一暖深棕：tint 提高到 0.7 / 1.0 才会明显进入冷色区间（h≳195°），彩度回升
        for tint in (0.7, 1.0):
            warm = SplitToneEffect(strength=1.0, shadow_tint=tint, highlight_tint=0.0)
            warm_out = warm.apply(_pixels([(0.200, 0.140, 0.080)]))
            _, c_warm, h_warm = _pixel_stats(warm_out[0, 0])
            self.assertGreater(h_warm, 195.0, msg=f"tint={tint} 时应明显转冷")
            self.assertGreater(c_warm, 0.04)
        # tint=0.5 处于过渡：h≈191°
        mid = SplitToneEffect(strength=1.0, shadow_tint=0.5, highlight_tint=0.0).apply(
            _pixels([(0.200, 0.140, 0.080)])
        )
        self.assertTrue(185.0 < _pixel_stats(mid[0, 0])[2] < 197.0)

        # 4) 亮黄：暖高光把黄推向橙（95.7°→82.3°），并在色域边界压掉彩度（0.126→0.076），R=1
        self.assertLess(_hue_distance(hue_out[3], 45.0), _hue_distance(hue_in[3], 45.0))
        self.assertLess(float(chroma_out[3]), float(chroma_in[3]) - 0.03)
        self.assertGreater(float(out[3, 0, 0]), 1.0 - 1e-6)

        # 5) 冷亮高光：暖高光先抵消冷色度（C 0.031→0.011，h 240°→≈358°），趋向中性 / 微暖
        self.assertLess(float(chroma_out[4]), float(chroma_in[4]) - 0.01)
        self.assertLess(_hue_distance(hue_out[4], 45.0), _hue_distance(hue_in[4], 45.0))

    def test_extended_default_gradient_does_not_boost_highlights(self) -> None:
        # 黑→白→黑？这里用含纯黑 / 纯白 / 中间灰的 1D 叠层：确认没有“光晕 / 提亮”式溢出
        values = np.concatenate(
            [
                np.linspace(0.0, 0.20, 16, dtype=np.float32),
                np.array([0.30, 0.42, 0.48, 0.50, 0.52, 0.58, 0.65, 0.72, 0.80, 0.85, 0.90, 0.95, 0.98, 1.0], dtype=np.float32),
            ]
        )
        ramp = values[:, None, None] * np.ones((1, 1, 3), dtype=np.float32)
        effect = SplitToneEffect(strength=1.0, shadow_tint=0.7, highlight_tint=0.7)
        out = effect.apply(ramp)
        lightness_in, _, _ = _stats(ramp)
        lightness_out, _, _ = _stats(out)
        # 亮度顺序基本保持：排序后的亮度不被反转（单调不降，允许 float32 误差）
        order = np.argsort(lightness_in)
        sorted_out = lightness_out[order]
        self.assertTrue(bool((np.diff(sorted_out) >= -0.012).all()))
        # 逐灰阶：暗部不被抬亮、高光不被推高
        self.assertTrue(bool((lightness_out <= lightness_in + 0.010).all()))
        self.assertTrue(bool((lightness_out >= lightness_in - 0.015).all()))
        # 灰阶端点保持
        self.assertTrue(np.array_equal(out[0, 0], np.zeros(3, dtype=np.float32)))
        np.testing.assert_allclose(out[-1, 0], (1.0, 1.0, 1.0), atol=1e-6)


# ---------------------------------------------------------------------------
# Editor 蒙版 / 审计 / 训练样本 / Agent 集成
# ---------------------------------------------------------------------------
class SplitToneIntegrationAdversarialTests(unittest.TestCase):
    """Editor 蒙版局部化、审计、撤销重做、训练样本往返、Agent catalog / 工具调用。"""

    @staticmethod
    def _scene() -> ImageData:
        height, width = 12, 16
        xs = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]
        pixels = np.empty((height, width, 3), dtype=np.float32)
        pixels[:, :, 0] = 0.15 + 0.70 * xs
        pixels[:, :, 1] = 0.15 + 0.70 * xs
        pixels[:, :, 2] = 0.15 + 0.70 * xs
        pixels[0, 0] = (0.0, 0.0, 0.0)
        pixels[-1, -1] = (1.0, 1.0, 1.0)
        pixels[5, 8] = (0.20, 0.14, 0.08)  # 混入一个暖深棕像素，检查蒙版 / 序列化
        return ImageData(pixels=pixels)

    def test_editor_mask_audit_undo_redo_and_guard(self) -> None:
        image = self._scene()
        original = image.pixels.copy()
        width, height = image.width, image.height
        mask = MaskManager.create_linear_gradient(
            width, height, start=(0.0, 0.0), end=(float(width - 1), 0.0), name="left-to-right"
        )
        effect = SplitToneEffect(
            strength=1.0, shadow_hue=220.0, shadow_tint=0.7, highlight_hue=45.0, highlight_tint=0.7, balance=0.1
        )
        editor = Editor(image)
        self.assertTrue(editor.guard.evaluate(effect).allowed)

        node_id = editor.add_adjustment(effect, mask=mask)
        self.assertEqual(len(editor.nodes), 1)
        self.assertEqual(len(editor.audit_entries), 1)
        entry = editor.audit_entries[-1]
        self.assertEqual(entry.action, "add_adjustment")
        self.assertTrue(entry.allowed)
        self.assertEqual(entry.operation_type, "split_tone")
        self.assertEqual(entry.display_name, "冷暖分离")
        self.assertEqual(entry.category, "effect")
        self.assertEqual(entry.effect_family, "color")
        self.assertEqual(entry.params, effect.to_dict()["params"])
        self.assertEqual(entry.region["scope"], "mask")
        self.assertEqual(entry.region["mask"]["name"], "left-to-right")
        self.assertEqual(entry.region["mask"]["width"], width)
        self.assertEqual(entry.region["mask"]["height"], height)
        self.assertEqual(entry.node_id, node_id)

        rendered = editor.render()
        out = rendered.pixels
        self.assertTrue(np.isfinite(out).all())
        self.assertGreaterEqual(float(out.min()), 0.0)
        self.assertLessEqual(float(out.max()), 1.0)
        full_effect = effect.apply(original)
        weights = mask.weights[:, :, None]
        expected = np.clip(
            original * (np.float32(1.0) - weights) + full_effect * weights, 0.0, 1.0
        )
        self.assertTrue(np.allclose(out, expected, atol=1e-6), msg="蒙版混合应与流水线公式一致")
        # 蒙版最左列权重为 0：完全保留原像素；最右列权重为 1：完全采用效果结果
        self.assertTrue(np.array_equal(out[:, 0], original[:, 0]), msg="蒙版权重 0 处像素应逐位不变")
        self.assertTrue(np.allclose(out[:, -1], full_effect[:, -1], atol=1e-6))
        # 原图只读
        self.assertTrue(np.array_equal(image.pixels, original))
        # 渲染确定性
        self.assertTrue(np.array_equal(editor.render().pixels, out))

        # 撤销 / 重做
        self.assertTrue(editor.undo())
        self.assertTrue(np.allclose(editor.render().pixels, original, atol=1e-7))
        self.assertTrue(editor.redo())
        self.assertTrue(np.allclose(editor.render().pixels, out, atol=1e-7))
        self.assertEqual(editor.audit_entries[-1].action, "redo")

        # 修改参数保留蒙版；审计记录新参数
        updated = SplitToneEffect(strength=0.6, shadow_tint=0.5, highlight_tint=0.5, balance=-0.4)
        editor.set_adjustment(node_id, updated)
        self.assertEqual(editor.nodes[0].adjustment, updated)
        self.assertEqual(editor.nodes[0].mask, mask)
        last = editor.audit_entries[-1]
        self.assertEqual(last.action, "set_adjustment")
        self.assertEqual(last.params, updated.to_dict()["params"])
        self.assertEqual(last.region["scope"], "mask")
        self.assertIsNotNone(last.node_id)

        # 停用 / 启用节点
        editor.set_enabled(node_id, False)
        self.assertTrue(np.array_equal(editor.render().pixels, np.clip(original, 0.0, 1.0)))
        editor.set_enabled(node_id, True)
        self.assertEqual(editor.audit_entries[-1].action, "set_enabled")

        # 移除蒙版：作用域变为整图，审计 region 同步；此时渲染应等于“更新后的参数”作用于全图
        updated_full = updated.apply(original)
        editor.clear_mask(node_id)
        self.assertIsNone(editor.nodes[0].mask)
        self.assertEqual(editor.audit_entries[-1].action, "clear_mask")
        self.assertEqual(editor.audit_entries[-1].region, {"scope": "full_image", "mask": None})
        self.assertTrue(np.allclose(editor.render().pixels, np.clip(updated_full, 0.0, 1.0), atol=1e-6))
        self.assertTrue(np.array_equal(image.pixels, original))

        # 重置 + 撤销可恢复
        editor.reset()
        self.assertEqual(len(editor.nodes), 0)
        self.assertTrue(np.allclose(editor.render().pixels, original, atol=1e-7))
        self.assertTrue(editor.undo())
        self.assertEqual(len(editor.nodes), 1)

    def test_training_sample_round_trip_records_split_tone_and_mask(self) -> None:
        image = self._scene()
        width, height = image.width, image.height
        mask = MaskManager.create_linear_gradient(
            width, height, start=(0.0, 0.0), end=(float(width - 1), 0.0), name="split-mask"
        )
        effect = SplitToneEffect(
            strength=0.85, shadow_hue=215.0, shadow_tint=0.6, highlight_hue=40.0, highlight_tint=0.55, balance=-0.25
        )
        editor = Editor(image)
        node_id = editor.add_adjustment(effect, mask=mask)
        self.assertTrue(editor.audit_entries[-1].allowed)

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "split_tone_training"
            dataset = TrainingDataset(root)
            feedback = Feedback(rating=4, tags=("stage10", "split-tone", "masked"), notes="冷暖分离小样本")
            sample = dataset.add_sample(
                editor, feedback=feedback, split="train", sample_id="split-tone-sample"
            )
            self.assertEqual(sample.sample_id, "split-tone-sample")
            self.assertEqual(sample.split, "train")
            self.assertEqual(sample.feedback.tags, ("stage10", "split-tone", "masked"))
            self.assertEqual(len(sample.nodes), 1)
            node = sample.nodes[0]
            self.assertEqual(node.type, "split_tone")
            self.assertEqual(node.params, effect.to_dict()["params"])
            self.assertTrue(node.enabled)
            self.assertIsNotNone(node.mask)
            self.assertEqual(len(sample.masks), 1)
            self.assertEqual(sample.masks[0].name, "split-mask")
            self.assertEqual((sample.masks[0].width, sample.masks[0].height), (width, height))
            self.assertEqual(sample.masks[0].path, node.mask)

            # 数据集产物：JSONL + 原图 / 成片 / 蒙版
            self.assertTrue((root / "samples.jsonl").is_file())
            self.assertTrue((root / "originals" / "split-tone-sample.png").is_file())
            self.assertTrue((root / "results" / "split-tone-sample.png").is_file())
            self.assertTrue((root / sample.masks[0].path).is_file())

            # JSONL 是严格 JSON，且记录 split_tone 类型 / 参数 / 蒙版
            raw = (root / "samples.jsonl").read_text(encoding="utf-8")
            payload = json.loads(raw.strip())
            self.assertEqual(payload["sample_id"], "split-tone-sample")
            self.assertEqual(payload["nodes"][0]["adjustment"]["type"], "split_tone")
            self.assertEqual(payload["nodes"][0]["adjustment"]["params"], effect.to_dict()["params"])
            self.assertIn("split_tone", raw)
            self.assertIn("shadow_hue", raw)
            self.assertIn("highlight_tint", raw)
            self.assertEqual(len(payload["masks"]), 1)
            self.assertEqual(payload["masks"][0]["path"], sample.masks[0].path)

            # 重新加载：训练样本可往返，节点参数与蒙版引用完整
            reloaded_dataset = TrainingDataset(root)
            loaded = list(reloaded_dataset.iter_samples())
            self.assertEqual(len(loaded), 1)
            reloaded = loaded[0]
            self.assertEqual(reloaded.sample_id, "split-tone-sample")
            self.assertEqual(reloaded.nodes[0].type, "split_tone")
            self.assertEqual(reloaded.nodes[0].params, effect.to_dict()["params"])
            self.assertEqual(reloaded.nodes[0].mask, node.mask)
            self.assertEqual(reloaded.masks[0].to_dict(), sample.masks[0].to_dict())
            self.assertEqual(reloaded.to_dict(), sample.to_dict())

            # 训练样本中的节点可被当前注册表 / 守卫重新识别（非生成式 effect）
            restored_effect = adjustment_from_dict(payload["nodes"][0]["adjustment"])
            self.assertEqual(restored_effect, effect)
            self.assertTrue(is_registered_operation(restored_effect))
            self.assertEqual(restored_effect.category, "effect")

    def test_project_persistence_round_trip_with_split_tone_mask(self) -> None:
        """SQLite 工程往返：split_tone 节点 + 蒙版 + 审计可保存并恢复（16 位蒙版量化误差内）。"""
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "input.png"
            save_image(self._scene(), source)
            editor = Editor(load_image(source))
            width, height = editor.original.width, editor.original.height
            mask = MaskManager.create_linear_gradient(
                width, height, start=(0.0, 0.0), end=(float(width - 1), 0.0), name="grad"
            )
            effect = SplitToneEffect(
                strength=0.8,
                shadow_hue=210.0,
                shadow_tint=0.5,
                highlight_hue=40.0,
                highlight_tint=0.6,
                balance=-0.3,
            )
            editor.add_adjustment(effect, mask=mask)
            rendered_before = editor.render().pixels

            manager = ProjectManager(root / "store")
            try:
                info = manager.create_project("split tone project", editor)
                loaded = manager.load_editor(info.id)
                self.assertEqual(len(loaded.nodes), 1)
                restored = loaded.nodes[0].adjustment
                self.assertIsInstance(restored, SplitToneEffect)
                self.assertEqual(restored, effect)
                self.assertEqual(restored.to_dict(), effect.to_dict())
                restored_mask = loaded.nodes[0].mask
                self.assertIsNotNone(restored_mask)
                assert restored_mask is not None
                self.assertEqual(restored_mask.name, "grad")
                # 蒙版经 16 位 PNG 量化：权重误差 ≤1e-4，渲染结果误差 ≤1e-3
                self.assertLess(float(np.abs(restored_mask.weights - mask.weights).max()), 1e-4)
                rendered_after = loaded.render().pixels
                self.assertTrue(np.allclose(rendered_after, rendered_before, atol=1e-3))
                self.assertLess(float(np.abs(rendered_after - rendered_before).max()), 1e-4)
                # 审计与历史完整恢复，且节点仍被当前守卫认可
                self.assertEqual(
                    [entry.to_dict() for entry in loaded.audit_entries],
                    [entry.to_dict() for entry in editor.audit_entries],
                )
                self.assertEqual(loaded.audit_entries[-1].operation_type, "split_tone")
                self.assertEqual(loaded.audit_entries[-1].region["scope"], "mask")
                self.assertEqual(loaded.history_index, editor.history_index)
                self.assertEqual(len(loaded.history_entries), len(editor.history_entries))
            finally:
                manager.close()

    def test_agent_catalog_and_tool_call_integration(self) -> None:
        specs = {spec.type_name: spec for spec in operation_catalog()}
        self.assertIn("split_tone", specs)
        spec = specs["split_tone"]

        # 参数目录：默认值与类默认值一致，范围与校验范围一致
        properties = spec.params_schema["properties"]
        self.assertEqual(set(properties), set(_PARAM_NAMES))
        expected_defaults = {
            "strength": 0.0,
            "shadow_hue": 220.0,
            "shadow_tint": 0.35,
            "highlight_hue": 45.0,
            "highlight_tint": 0.35,
            "balance": 0.0,
        }
        for name, expected in expected_defaults.items():
            self.assertEqual(properties[name]["default"], expected, msg=f"catalog 默认值 {name}")
        for name, (low, high) in _PARAM_RANGES.items():
            self.assertEqual(properties[name]["minimum"], low, msg=f"catalog 下界 {name}")
            self.assertEqual(properties[name]["maximum"], high, msg=f"catalog 上界 {name}")

        # 文档 / 元数据层面明确“不生成光源、非生成式”，避免被误解为光照效果
        self.assertIn("不生成光源", spec.summary)
        self.assertIn("非生成式", spec.summary)
        self.assertIn("蒙版", spec.summary)

        # Agent 工具链：添加参数合法的 split_tone 成功；越界参数被结构化拒绝且不改变编辑器
        editor = Editor(self._scene())
        toolbox = AgentToolbox(editor)
        listed = toolbox.execute("list_operations")
        self.assertTrue(listed.ok)
        listed_types = {item["type"] for item in listed.result["operations"]}
        self.assertIn("split_tone", listed_types)

        added = toolbox.execute(
            "add_adjustment",
            {
                "type": "split_tone",
                "params": {
                    "strength": 0.8,
                    "shadow_hue": 220.0,
                    "shadow_tint": 0.5,
                    "highlight_hue": 45.0,
                    "highlight_tint": 0.5,
                    "balance": -0.2,
                },
            },
        )
        self.assertTrue(added.ok, msg=str(added.error))
        self.assertEqual([node.adjustment.type_name for node in editor.nodes], ["split_tone"])
        self.assertEqual(editor.nodes[0].adjustment.to_dict()["params"]["balance"], -0.2)
        self.assertEqual(len(editor.audit_entries), 1)
        self.assertEqual(editor.audit_entries[0].operation_type, "split_tone")
        rendered = editor.render().pixels
        self.assertTrue(np.isfinite(rendered).all())
        self.assertGreaterEqual(float(rendered.min()), 0.0)
        self.assertLessEqual(float(rendered.max()), 1.0)

        # 越界 / 未知字段由 JSON Schema 校验拒绝（invalid_arguments）；NaN 不是严格 JSON，
        # 在 arguments 解析阶段即被拒绝（invalid_tool_call）。两类都必须无副作用。
        range_cases = (
            {"shadow_hue": 400.0},
            {"highlight_hue": -1.0},
            {"strength": 1.5},
            {"shadow_tint": 2.0},
            {"balance": -1.5},
            {"unknown": 1.0},
        )
        for bad_params in range_cases:
            with self.subTest(bad_params=bad_params):
                rejected = toolbox.execute(
                    "add_adjustment", {"type": "split_tone", "params": bad_params}
                )
                self.assertFalse(rejected.ok, msg=f"非法参数应被拒绝：{bad_params}")
                self.assertEqual(rejected.error.code, "invalid_arguments")
        with self.subTest(bad_params="nan"):
            rejected = toolbox.execute(
                "add_adjustment", {"type": "split_tone", "params": {"shadow_hue": float("nan")}}
            )
            self.assertFalse(rejected.ok)
            self.assertIn(rejected.error.code, ("invalid_arguments", "invalid_tool_call"))
        # 被拒绝的调用不改变节点 / 审计
        self.assertEqual(len(editor.nodes), 1)
        self.assertEqual(len(editor.audit_entries), 1)


if __name__ == "__main__":
    unittest.main()
