"""第八阶段测试：自动蒙版与局部规划（启发式 + 外部 / 模型蒙版）。

覆盖：
* 启发式天空 / 植被 / 前景蒙版；黑白图像不做颜色启发式，改用暗部前景；
* 自动规划：仅对检测到的区域应用局部节点，没有可靠区域就不套蒙版；
* 模型 / 外部蒙版路径：``MaskProvider`` 优先、缺失回退启发式、建筑无启发式；
* ``DirectoryMaskProvider`` 读取外部蒙版并校验尺寸；
* 安全边界：内容守卫预检失败不留下部分节点 / 审计；黑白保持黑白；非生成式；
* 计划可序列化、蒙版进入历史 / 审计 / 训练样本；CLI ``auto`` 的导出、预览、
  蒙版保存、外部蒙版复用与错误处理。
"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from ai_photography import (
    AdjustmentError,
    AutoEditPlan,
    AutoMaskPlanner,
    AutoMaskRegion,
    AutoPlanStep,
    ContentGuard,
    ContentPolicyError,
    DirectoryMaskProvider,
    Editor,
    Feedback,
    HeuristicMaskProvider,
    Mask,
    MaskDimensionError,
    MaskError,
    MaskManager,
    MaskProvider,
    MaskSubject,
    TrainingDataset,
    apply_auto_plan,
    auto_plan,
    is_monochrome_image,
    is_monochrome_pixels,
    load_image,
    rgb_to_oklab,
    save_image,
)
from ai_photography.tests._helpers import make_image
from main import main as cli_main

_LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


def color_landscape_pixels(height: int = 140, width: int = 180) -> np.ndarray:
    """合成彩色风景：蓝色天空 + 暖阳、绿色山坡、深色前景（用于启发式测试）。"""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    y = yy / (height - 1)
    x = xx / (width - 1)
    pixels = np.zeros((height, width, 3), dtype=np.float32)
    sky = y < 0.48
    pixels[sky] = np.stack(
        [
            0.18 + 0.10 * (y / 0.48),
            0.36 + 0.14 * (y / 0.48),
            0.78 - 0.08 * (y / 0.48),
        ],
        axis=-1,
    )[sky]
    radius = np.sqrt((x - 0.72) ** 2 + ((y - 0.22) * width / height) ** 2)
    sun = np.exp(-((radius / 0.09) ** 2))[..., np.newaxis]
    pixels = np.clip(pixels + sun * np.array([0.65, 0.55, 0.35], dtype=np.float32), 0.0, 1.0)
    hill = (y >= 0.48) & (y < 0.80)
    pixels[hill] = np.stack(
        [
            0.10 + 0.04 * (1.0 - y),
            0.34 + 0.10 * (1.0 - y),
            0.08 + 0.02 * (1.0 - y),
        ],
        axis=-1,
    )[hill]
    dark = y >= 0.80
    pixels[dark] = np.array([0.025, 0.028, 0.030], dtype=np.float32)
    return pixels.astype(np.float32)


def monochrome_arch_pixels(height: int = 160, width: int = 120) -> np.ndarray:
    """合成黑白建筑：亮建筑 + 深色前景墙 / 底部 + 少量窗格（用于黑白规划测试）。"""
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    y = yy / (height - 1)
    x = xx / (width - 1)
    pixels = np.full((height, width, 3), 0.55, dtype=np.float32)
    pixels[(y > 0.08) & (y < 0.13)] = 0.86
    pixels[(y > 0.36) & (y < 0.40)] = 0.82
    for x0 in (0.38, 0.60, 0.80):
        pixels[(y > 0.18) & (y < 0.33) & (x > x0) & (x < x0 + 0.12)] = 0.07
    left = slice(0, int(0.32 * width))
    pixels[:, left] = np.stack(
        [
            0.035 + 0.015 * (1.0 - x[:, left]),
            0.037 + 0.015 * (1.0 - x[:, left]),
            0.042 + 0.012 * (1.0 - x[:, left]),
        ],
        axis=-1,
    )
    pixels[int(0.80 * height) :, :] = 0.018
    cx, cy = int(0.52 * width), int(0.72 * height)
    pixels[cy - 12 : cy + 8, cx - 2 : cx + 2] = 0.25
    return pixels.astype(np.float32)


def rect_weights(
    height: int,
    width: int,
    *,
    top: float = 0.0,
    bottom: float = 1.0,
    left: float = 0.0,
    right: float = 1.0,
) -> np.ndarray:
    """生成矩形权重蒙版（测试用）。"""
    weights = np.zeros((height, width), dtype=np.float32)
    y0, y1 = int(round(top * height)), int(round(bottom * height))
    x0, x1 = int(round(left * width)), int(round(right * width))
    weights[y0:y1, x0:x1] = 1.0
    return weights


class StaticProvider:
    """测试用模型提供器：返回预置蒙版，可按主体模拟失败，并记录调用。"""

    name = "stub-model"

    def __init__(
        self,
        masks: dict[MaskSubject, np.ndarray],
        *,
        fail: set[MaskSubject] | None = None,
    ) -> None:
        self.masks = masks
        self.fail = set(fail or ())
        self.calls: list[MaskSubject] = []

    def predict(self, image, subject: MaskSubject) -> Mask:
        self.calls.append(subject)
        if subject in self.fail:
            raise MaskError(f"stub 无法处理 {subject.name}")
        weights = self.masks.get(subject)
        if weights is None:
            raise MaskError(f"stub 缺少 {subject.name} 蒙版")
        if weights.shape != (image.height, image.width):
            raise MaskDimensionError("stub 蒙版尺寸不匹配")
        return Mask(weights.astype(np.float32), name=f"stub_{subject.name.lower()}")


def luma_stats(pixels: np.ndarray) -> dict[str, float]:
    lum = pixels @ _LUMA
    return {
        "mean": float(lum.mean()),
        "p05": float(np.percentile(lum, 5)),
        "dark": float((lum < 0.02).mean()),
        "max": float(lum.max()),
    }


class HeuristicMaskTests(unittest.TestCase):
    def setUp(self) -> None:
        self.color = make_image(color_landscape_pixels())
        self.mono = make_image(monochrome_arch_pixels())
        self.provider = HeuristicMaskProvider()

    def test_color_landscape_regions_and_mask_properties(self) -> None:
        sky = self.provider.predict(self.color, MaskSubject.SKY)
        plant = self.provider.predict(self.color, MaskSubject.PLANT)
        foreground = self.provider.predict(self.color, MaskSubject.FOREGROUND)
        for mask in (sky, plant, foreground):
            self.assertEqual((mask.height, mask.width), (140, 180))
            self.assertEqual(mask.weights.dtype, np.float32)
            self.assertGreaterEqual(float(mask.weights.min()), 0.0)
            self.assertLessEqual(float(mask.weights.max()), 1.0)
        self.assertGreater(float(sky.weights.mean()), 0.15)
        self.assertGreater(float(plant.weights.mean()), 0.10)
        self.assertGreater(float(foreground.weights.mean()), 0.05)
        # 前景权重应集中在底部暗区，建筑 / 天空区域基本不响应
        self.assertGreater(float(foreground.weights[125:, :].mean()), 0.8)
        self.assertLess(float(foreground.weights[:30, :].mean()), 0.05)
        # 天空权重应集中在顶部，底部暗区 / 山坡基本不响应
        self.assertGreater(float(sky.weights[:30, :].mean()), 0.7)
        self.assertLess(float(sky.weights[120:, :].mean()), 0.05)
        # 植被权重应集中在绿色山坡
        self.assertGreater(float(plant.weights[75:105, 10:160].mean()), 0.6)
        self.assertLess(float(plant.weights[:25, :].mean()), 0.05)

    def test_monochrome_uses_dark_foreground_and_skips_color_beliefs(self) -> None:
        self.assertTrue(is_monochrome_image(self.mono))
        self.assertFalse(is_monochrome_image(self.color))
        sky = self.provider.predict(self.mono, MaskSubject.SKY)
        plant = self.provider.predict(self.mono, MaskSubject.PLANT)
        foreground = self.provider.predict(self.mono, MaskSubject.FOREGROUND)
        self.assertEqual(float(sky.weights.max()), 0.0)
        self.assertEqual(float(plant.weights.max()), 0.0)
        self.assertGreater(float(foreground.weights.mean()), 0.05)
        # 前景应集中在左侧暗墙 / 底部暗区
        self.assertGreater(float(foreground.weights[130:, :].mean()), 0.9)
        self.assertGreater(float(foreground.weights[20:100, :30].mean()), 0.1)
        # 亮建筑区域不应被暗部前景蒙版覆盖
        self.assertLess(float(foreground.weights[10:100, 45:115].mean()), 0.05)

    def test_unsupported_subjects_and_validation(self) -> None:
        for subject in (MaskSubject.BUILDING, MaskSubject.PERSON, MaskSubject.BACKGROUND):
            with self.assertRaises(MaskError):
                self.provider.predict(self.color, subject)
        self.assertIsInstance(self.provider, MaskProvider)
        with self.assertRaises(TypeError):
            self.provider.predict("not-image", MaskSubject.SKY)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            self.provider.predict(self.color, "sky")  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            HeuristicMaskProvider(max_side=10)
        with self.assertRaises(ValueError):
            HeuristicMaskProvider(max_side=True)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            is_monochrome_pixels(np.zeros((2, 2), dtype=np.float32))
        with self.assertRaises(TypeError):
            is_monochrome_image("not-image")  # type: ignore[arg-type]


class AutoPlanHeuristicTests(unittest.TestCase):
    def setUp(self) -> None:
        self.color_pixels = color_landscape_pixels()
        self.mono_pixels = monochrome_arch_pixels()
        self.color = make_image(self.color_pixels)
        self.mono = make_image(self.mono_pixels)
        self.planner = AutoMaskPlanner()

    def test_color_plan_detects_and_masks_only_relevant_regions(self) -> None:
        plan = self.planner.plan(self.color)
        self.assertIsInstance(plan, AutoEditPlan)
        self.assertEqual((plan.width, plan.height), (180, 140))
        self.assertFalse(plan.monochrome)
        self.assertEqual(plan.provider_name, "heuristic")
        self.assertEqual(plan.base, "natural")
        self.assertEqual(plan.region_keys, ("sky", "plant", "foreground"))
        methods = {region.key: region.method for region in plan.regions}
        self.assertEqual(
            methods,
            {
                "sky": "heuristic:sky-color",
                "plant": "heuristic:foliage-hue",
                "foreground": "heuristic:dark-region",
            },
        )
        self.assertEqual(
            [step.operation.type_name for step in plan.steps],
            ["filmic_tone", "vibrance", "soft_glow", "highlights_shadows", "sky_tone", "foliage"],
        )
        self.assertEqual(plan.node_count, 6)
        self.assertEqual(plan.masked_node_count, 3)
        self.assertEqual(
            [step.key for step in plan.steps if step.masked],
            ["local:foreground_lift", "local:sky_tone", "local:foliage"],
        )
        self.assertTrue(any("建筑" in reason for reason in plan.skipped))

        data = plan.to_dict()
        self.assertEqual(data["schema"], "auto-plan/1")
        self.assertEqual(data["provider"], "heuristic")
        self.assertEqual(data["node_count"], 6)
        self.assertEqual(data["masked_node_count"], 3)
        self.assertEqual([region["key"] for region in data["regions"]], ["sky", "plant", "foreground"])
        self.assertEqual(data["steps"][-1]["operation"]["type"], "foliage")
        self.assertTrue(data["steps"][-1]["masked"])
        # 严格 JSON 可序列化，且不含原始 2D 蒙版数组
        encoded = json.dumps(data, ensure_ascii=False, allow_nan=False)
        self.assertNotIn("weights", encoded)
        self.assertNotIn("NDArray", encoded)
        self.assertGreater(len(encoded), 100)
        text = "\n".join(plan.describe_lines())
        self.assertIn("自动蒙版方案", text)
        self.assertIn("天空", text)
        self.assertIn("局部托举前景", text)

    def test_monochrome_plan_keeps_bw_and_only_lifts_foreground(self) -> None:
        plan = self.planner.plan(self.mono)
        self.assertTrue(plan.monochrome)
        self.assertEqual(plan.base, "monochrome")
        self.assertEqual(plan.provider_name, "heuristic")
        self.assertEqual(plan.region_keys, ("foreground",))
        self.assertEqual(
            [step.operation.type_name for step in plan.steps],
            ["saturation", "filmic_tone", "soft_glow", "highlights_shadows"],
        )
        self.assertEqual(plan.steps[0].key, "base:neutralize")
        self.assertEqual(plan.node_count, 4)
        self.assertEqual(plan.masked_node_count, 1)
        self.assertEqual(plan.steps[-1].key, "local:foreground_lift")
        self.assertIsNotNone(plan.steps[-1].mask)
        self.assertTrue(any("黑白图像保持黑白" in reason for reason in plan.skipped))
        self.assertTrue(any("建筑" in reason for reason in plan.skipped))

        editor = Editor(self.mono)
        node_ids = plan.apply(editor)
        self.assertEqual(len(node_ids), 4)
        self.assertEqual(
            [node.adjustment.type_name for node in editor.nodes],
            ["saturation", "filmic_tone", "soft_glow", "highlights_shadows"],
        )
        self.assertEqual([node.mask is not None for node in editor.nodes], [False, False, False, True])
        result = editor.render().pixels
        # 黑白保持纯中性：没有彩度、没有色偏
        chroma = np.hypot(*rgb_to_oklab(result)[..., 1:].transpose(2, 0, 1))
        self.assertLess(float(chroma.mean()), 1e-6)
        self.assertLess(float(np.abs(result[..., 0] - result[..., 2]).max()), 1e-6)
        before = luma_stats(self.mono_pixels)
        after = luma_stats(result)
        self.assertLess(after["dark"], before["dark"])
        self.assertLess(after["dark"], 0.01)
        self.assertGreater(after["mean"], before["mean"])
        self.assertGreater(after["p05"], before["p05"])
        self.assertLess(after["max"], 1.0)

        # 局部托举：前景暗墙 / 底部提亮幅度应明显大于亮建筑
        before_lum = self.mono_pixels @ _LUMA
        after_lum = result @ _LUMA
        foreground_mask = plan.steps[-1].mask.weights
        foreground_delta = float((after_lum - before_lum)[foreground_mask > 0.5].mean())
        building_region = (slice(10, 100), slice(45, 115))
        building_delta = float(
            (after_lum[building_region] - before_lum[building_region]).mean()
        )
        self.assertGreater(foreground_delta, building_delta + 0.015)
        self.assertGreater(foreground_delta, 0.03)

    def test_strength_zero_validation_and_no_editor_side_effects(self) -> None:
        before = self.color.pixels.copy()
        plan = self.planner.plan(self.color, strength=0.0)
        self.assertEqual(plan.node_count, 0)
        self.assertEqual(plan.region_keys, ("sky", "plant", "foreground"))
        self.assertTrue(any("strength=0" in reason for reason in plan.skipped))
        editor = Editor(self.color)
        self.assertEqual(plan.apply(editor), ())
        self.assertEqual(editor.nodes, ())
        self.assertEqual(len(editor.history_entries), 1)
        self.assertEqual(len(editor.audit_entries), 0)
        np.testing.assert_array_equal(self.color.pixels, before)

        stronger = self.planner.plan(self.color, strength=1.5)
        self.assertGreater(stronger.node_count, 0)
        self.assertLessEqual(float(stronger.steps[-1].operation.strength), 1.0)
        with self.assertRaises(AdjustmentError):
            self.planner.plan(self.color, strength=2.0)
        with self.assertRaises(AdjustmentError):
            self.planner.plan(self.color, strength=-0.1)
        with self.assertRaises(TypeError):
            self.planner.plan("not-image")  # type: ignore[arg-type]

    def test_planner_configuration_validation_and_protocol(self) -> None:
        self.assertIsInstance(self.planner, AutoMaskPlanner)
        with self.assertRaises(TypeError):
            AutoMaskPlanner(provider="not-provider")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            AutoMaskPlanner(fallback_to_heuristic=1)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            AutoMaskPlanner(min_sky_coverage=0.9, max_sky_coverage=0.1)
        with self.assertRaises(ValueError):
            AutoMaskPlanner(min_sky_coverage=-0.1)
        with self.assertRaises(AdjustmentError):
            AutoMaskPlanner(min_sky_coverage=1.5)
        # 关闭回退仅影响提供器缺失时；没有提供器时启发式仍工作
        plan = AutoMaskPlanner(fallback_to_heuristic=False).plan(self.color)
        self.assertEqual(plan.region_keys, ("sky", "plant", "foreground"))
        self.assertEqual(plan.provider_name, "heuristic")


class AutoPlanProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.color = make_image(color_landscape_pixels())
        self.mono = make_image(monochrome_arch_pixels())
        self.height, self.width = 140, 180
        self.mono_height, self.mono_width = 160, 120
        self.color_masks = {
            MaskSubject.SKY: rect_weights(self.height, self.width, bottom=0.45),
            MaskSubject.PLANT: rect_weights(
                self.height, self.width, top=0.55, left=0.35
            ),
            MaskSubject.FOREGROUND: rect_weights(
                self.height, self.width, top=0.50, right=0.30
            ),
            MaskSubject.BUILDING: rect_weights(
                self.height, self.width, top=0.10, bottom=0.65, left=0.65
            ),
        }

    def test_provider_masks_are_preferred_and_building_gets_local_protection(self) -> None:
        provider = StaticProvider(self.color_masks)
        plan = AutoMaskPlanner(provider=provider).plan(self.color)
        self.assertEqual(plan.provider_name, "stub-model")
        self.assertEqual(plan.region_keys, ("sky", "plant", "foreground", "building"))
        self.assertEqual(
            [region.method for region in plan.regions],
            ["provider:stub-model"] * 4,
        )
        self.assertEqual(
            [subject for subject in provider.calls],
            [MaskSubject.SKY, MaskSubject.PLANT, MaskSubject.FOREGROUND, MaskSubject.BUILDING],
        )
        self.assertEqual(
            [step.key for step in plan.steps],
            [
                "base:filmic_tone",
                "base:vibrance",
                "base:soft_glow",
                "local:foreground_lift",
                "local:building_protect",
                "local:sky_tone",
                "local:foliage",
            ],
        )
        self.assertEqual(plan.masked_node_count, 4)
        building_step = next(step for step in plan.steps if step.key == "local:building_protect")
        self.assertEqual(building_step.operation.type_name, "highlights_shadows")
        self.assertLess(building_step.operation.highlights, 0.0)
        self.assertIsNotNone(building_step.mask)
        self.assertFalse(any("建筑" in reason for reason in plan.skipped))
        # 蒙版确实取自 provider，而不是启发式
        sky_region = next(region for region in plan.regions if region.key == "sky")
        np.testing.assert_allclose(
            sky_region.mask.weights, rect_weights(self.height, self.width, bottom=0.45)
        )

        editor = Editor(self.color)
        apply_auto_plan(editor, plan)
        self.assertEqual(len(editor.nodes), plan.node_count)
        self.assertEqual(
            sum(1 for node in editor.nodes if node.mask is not None),
            plan.masked_node_count,
        )
        self.assertTrue(all(entry.allowed for entry in editor.audit_entries))

    def test_provider_failure_falls_back_to_heuristic_and_skips_building(self) -> None:
        provider = StaticProvider(
            {MaskSubject.SKY: self.color_masks[MaskSubject.SKY]},
            fail={MaskSubject.PLANT, MaskSubject.FOREGROUND, MaskSubject.BUILDING},
        )
        plan = AutoMaskPlanner(provider=provider).plan(self.color)
        self.assertEqual(plan.provider_name, "stub-model")
        methods = {region.key: region.method for region in plan.regions}
        self.assertEqual(methods["sky"], "provider:stub-model")
        self.assertEqual(methods["plant"], "heuristic:foliage-hue")
        self.assertEqual(methods["foreground"], "heuristic:dark-region")
        self.assertNotIn("building", methods)
        for key in ("plant", "foreground"):
            region = next(region for region in plan.regions if region.key == key)
            self.assertIn("回退启发式", region.note)
        self.assertTrue(any("提供器 stub-model 未提供" in reason for reason in plan.skipped))
        # 建筑仍被跳过，不凭空猜测
        self.assertTrue(any("建筑" in reason for reason in plan.skipped))

        # 关闭回退后：缺失的植被 / 前景直接跳过；只有 provider 的天空 + 全局基底
        plan_no_fallback = AutoMaskPlanner(
            provider=provider, fallback_to_heuristic=False
        ).plan(self.color)
        self.assertEqual(plan_no_fallback.region_keys, ("sky",))
        self.assertEqual(
            [step.key for step in plan_no_fallback.steps],
            ["base:filmic_tone", "base:vibrance", "base:soft_glow", "local:sky_tone"],
        )
        self.assertEqual(plan_no_fallback.masked_node_count, 1)
        self.assertTrue(any("已关闭启发式回退" in reason for reason in plan_no_fallback.skipped))

    def test_bw_provider_uses_semantic_foreground_and_building_without_color_ops(self) -> None:
        masks = {
            MaskSubject.SKY: rect_weights(self.mono_height, self.mono_width, bottom=0.4),
            MaskSubject.PLANT: rect_weights(
                self.mono_height, self.mono_width, top=0.7, left=0.6
            ),
            MaskSubject.FOREGROUND: rect_weights(
                self.mono_height, self.mono_width, top=0.55, right=0.35
            ),
            MaskSubject.BUILDING: rect_weights(
                self.mono_height, self.mono_width, top=0.05, bottom=0.75, left=0.38
            ),
        }
        provider = StaticProvider(masks)
        plan = AutoMaskPlanner(provider=provider).plan(self.mono)
        self.assertTrue(plan.monochrome)
        self.assertEqual(plan.region_keys, ("foreground", "building"))
        # 黑白图像不调用颜色主体（天空 / 植被），保持黑白
        self.assertEqual(provider.calls, [MaskSubject.FOREGROUND, MaskSubject.BUILDING])
        self.assertEqual(
            [step.operation.type_name for step in plan.steps],
            ["saturation", "filmic_tone", "soft_glow", "highlights_shadows", "highlights_shadows"],
        )
        self.assertEqual(
            [step.key for step in plan.steps],
            [
                "base:neutralize",
                "base:filmic",
                "base:glow",
                "local:foreground_lift",
                "local:building_protect",
            ],
        )
        self.assertEqual(plan.masked_node_count, 2)
        self.assertFalse(any(step.operation.type_name in {"sky_tone", "foliage"} for step in plan.steps))
        self.assertTrue(any("天空" in reason and "黑白" in reason for reason in plan.skipped))
        self.assertTrue(any("植被" in reason and "黑白" in reason for reason in plan.skipped))
        self.assertFalse(any("建筑" in reason for reason in plan.skipped))

    def test_training_sample_records_auto_masks(self) -> None:
        provider = StaticProvider(self.color_masks)
        plan = AutoMaskPlanner(provider=provider).plan(self.color)
        editor = Editor(self.color)
        node_ids = apply_auto_plan(editor, plan)
        with tempfile.TemporaryDirectory() as tmp:
            dataset = TrainingDataset(Path(tmp) / "auto_training")
            sample = dataset.add_sample(
                editor,
                feedback=Feedback(rating=5, tags=("auto-mask", "stage8"), notes="自动蒙版"),
                split="train",
            )
            self.assertEqual(len(sample.nodes), len(node_ids))
            self.assertEqual(len(sample.masks), plan.masked_node_count)
            self.assertEqual(sample.split, "train")
            self.assertEqual(sample.nodes[0].type, "filmic_tone")
            self.assertEqual(
                [node.type for node in sample.nodes],
                [step.operation.type_name for step in plan.steps],
            )
            self.assertTrue(any(node.mask for node in sample.nodes))
            self.assertEqual(len(list((dataset.root / "masks").glob("*"))), plan.masked_node_count)


class DirectoryMaskProviderTests(unittest.TestCase):
    def setUp(self) -> None:
        self.color = make_image(color_landscape_pixels())
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.masks_dir = self.root / "external_masks"
        self.masks_dir.mkdir()
        self.sky_weights = rect_weights(140, 180, bottom=0.40)
        self.foreground_weights = rect_weights(140, 180, top=0.60, right=0.35)
        MaskManager.save(Mask(self.sky_weights, name="sky"), self.masks_dir / "sky.png")
        MaskManager.save(
            Mask(self.foreground_weights, name="foreground"),
            self.masks_dir / "foreground.png",
        )

    def test_loads_external_masks_and_validates(self) -> None:
        provider = DirectoryMaskProvider(self.masks_dir)
        self.assertIsInstance(provider, MaskProvider)
        sky = provider.predict(self.color, MaskSubject.SKY)
        np.testing.assert_allclose(sky.weights, self.sky_weights, atol=1e-4)
        foreground = provider.predict(self.color, MaskSubject.FOREGROUND)
        np.testing.assert_allclose(foreground.weights, self.foreground_weights, atol=1e-4)
        with self.assertRaises(MaskError):
            provider.predict(self.color, MaskSubject.PLANT)
        with self.assertRaises(MaskError):
            DirectoryMaskProvider(self.root / "missing")
        with self.assertRaises(MaskError):
            DirectoryMaskProvider(self.root / "sky.png")

    def test_custom_file_mapping_dimension_check_and_fallback(self) -> None:
        renamed = self.masks_dir / "my_sky.png"
        MaskManager.save(Mask(self.sky_weights, name="my_sky"), renamed)
        provider = DirectoryMaskProvider(
            self.masks_dir, files={MaskSubject.SKY: "my_sky.png"}
        )
        np.testing.assert_allclose(provider.predict(self.color, MaskSubject.SKY).weights, self.sky_weights, atol=1e-4)

        wrong = Mask(np.ones((10, 10), dtype=np.float32), name="wrong")
        MaskManager.save(wrong, self.masks_dir / "building.png")
        with self.assertRaises(MaskDimensionError):
            provider.predict(self.color, MaskSubject.BUILDING)

        # 外部目录只有天空 / 前景；缺失植被回退启发式，建筑跳过
        plan = AutoMaskPlanner(provider=DirectoryMaskProvider(self.masks_dir)).plan(self.color)
        methods = {region.key: region.method for region in plan.regions}
        self.assertEqual(methods["sky"], "provider:directory")
        self.assertEqual(methods["foreground"], "provider:directory")
        self.assertEqual(methods["plant"], "heuristic:foliage-hue")
        self.assertNotIn("building", methods)
        plant = next(region for region in plan.regions if region.key == "plant")
        self.assertIn("回退启发式", plant.note)
        self.assertTrue(any("建筑" in reason for reason in plan.skipped))

        # 关闭回退：植被也不使用启发式，只剩外部蒙版区域
        plan_no_fallback = AutoMaskPlanner(
            provider=DirectoryMaskProvider(self.masks_dir),
            fallback_to_heuristic=False,
        ).plan(self.color)
        self.assertEqual(plan_no_fallback.region_keys, ("sky", "foreground"))
        self.assertEqual(
            [step.key for step in plan_no_fallback.steps if step.masked],
            ["local:foreground_lift", "local:sky_tone"],
        )

    def test_missing_required_mask_with_no_fallback_skips_gracefully(self) -> None:
        plan = AutoMaskPlanner(
            provider=DirectoryMaskProvider(self.masks_dir),
            fallback_to_heuristic=False,
        ).plan(self.color)
        self.assertEqual(plan.region_keys, ("sky", "foreground"))
        self.assertTrue(any("植被" in reason for reason in plan.skipped))
        self.assertTrue(any("建筑" in reason for reason in plan.skipped))
        # 错误信息使用主体名称，便于模型侧排查
        provider = DirectoryMaskProvider(self.masks_dir, files={MaskSubject.BUILDING: "nope.png"})
        with self.assertRaises(MaskError) as caught:
            provider.predict(self.color, MaskSubject.BUILDING)
        self.assertIn("BUILDING", str(caught.exception))

    def test_provider_error_does_not_break_plan(self) -> None:
        class BrokenProvider:
            name = "broken"

            def predict(self, image, subject):
                raise MaskError("模型暂时不可用")

        plan = AutoMaskPlanner(provider=BrokenProvider()).plan(self.color)
        # 全部回退启发式（天空 / 植被 / 前景）；建筑跳过；不抛异常
        self.assertEqual(plan.region_keys, ("sky", "plant", "foreground"))
        self.assertTrue(all(region.method.startswith("heuristic:") for region in plan.regions))
        self.assertTrue(any("提供器 broken 未提供" in reason for reason in plan.skipped))
        self.assertTrue(any("建筑" in reason for reason in plan.skipped))


class AutoPlanSafetyTests(unittest.TestCase):
    def setUp(self) -> None:
        self.color_pixels = color_landscape_pixels()
        self.color = make_image(self.color_pixels)

    def test_guard_preflight_failure_leaves_no_partial_nodes_or_audit(self) -> None:
        plan = AutoMaskPlanner().plan(self.color)
        restricted = Editor(
            self.color,
            guard=ContentGuard(allowed_effect_families=("tone",)),
        )
        with self.assertRaises(ContentPolicyError) as caught:
            apply_auto_plan(restricted, plan)
        self.assertIsNotNone(caught.exception.decision)
        self.assertFalse(caught.exception.decision.allowed)
        self.assertEqual(restricted.nodes, ())
        self.assertEqual(len(restricted.history_entries), 1)
        self.assertEqual(len(restricted.audit_entries), 0)
        # 原图未被修改
        np.testing.assert_array_equal(self.color.pixels, self.color_pixels)

    def test_apply_validation_and_dimension_mismatch(self) -> None:
        plan = AutoMaskPlanner().plan(self.color)
        other = Editor(make_image(np.zeros((20, 24, 3), dtype=np.float32)))
        with self.assertRaises(ValueError):
            apply_auto_plan(other, plan)
        self.assertEqual(other.nodes, ())
        with self.assertRaises(TypeError):
            apply_auto_plan("not-editor", plan)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            apply_auto_plan(Editor(self.color), "not-plan")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            auto_plan("not-image")  # type: ignore[arg-type]

    def test_plan_is_non_generative_and_uses_registered_operations(self) -> None:
        from ai_photography import available_adjustments, available_effects

        known = set(available_adjustments()) | set(available_effects())
        plan = AutoMaskPlanner().plan(self.color)
        self.assertGreater(plan.node_count, 0)
        for step in plan.steps:
            self.assertIn(step.operation.type_name, known)
            self.assertTrue(ContentGuard().evaluate(step.operation).allowed)
        # 每一步只是 tone / color / light 等已有非生成式操作；没有生成式节点
        self.assertTrue(
            all(
                step.operation.type_name
                in {
                    "filmic_tone",
                    "vibrance",
                    "soft_glow",
                    "highlights_shadows",
                    "sky_tone",
                    "foliage",
                    "saturation",
                }
                for step in plan.steps
            )
        )

    def test_history_undo_redo_and_original_protection(self) -> None:
        plan = AutoMaskPlanner().plan(self.color)
        editor = Editor(self.color)
        node_ids = plan.apply(editor)
        self.assertEqual(len(editor.nodes), plan.node_count)
        self.assertEqual(len(editor.history_entries), 1 + plan.node_count)
        self.assertEqual(len(editor.audit_entries), plan.node_count)
        self.assertTrue(all(entry.allowed for entry in editor.audit_entries))
        self.assertEqual([entry.action for entry in editor.audit_entries], ["add_adjustment"] * plan.node_count)
        masked_audit = [entry for entry in editor.audit_entries if entry.region["scope"] == "mask"]
        self.assertEqual(len(masked_audit), plan.masked_node_count)
        # 撤销 / 重做保持蒙版
        self.assertTrue(editor.undo())
        self.assertEqual(len(editor.nodes), plan.node_count - 1)
        self.assertTrue(editor.redo())
        self.assertEqual([node.adjustment.type_name for node in editor.nodes], [s.operation.type_name for s in plan.steps])
        self.assertEqual(sum(1 for node in editor.nodes if node.mask is not None), plan.masked_node_count)
        # 原始 ImageData 未被改写
        np.testing.assert_array_equal(self.color.pixels, self.color_pixels)


class CliAutoTests(unittest.TestCase):
    def setUp(self) -> None:
        self.temporary = tempfile.TemporaryDirectory()
        self.addCleanup(self.temporary.cleanup)
        self.root = Path(self.temporary.name)
        self.color_path = self.root / "landscape.png"
        save_image(make_image(color_landscape_pixels()), self.color_path)
        self.color_bytes = self.color_path.read_bytes()
        self.mono_path = self.root / "arch.png"
        save_image(make_image(monochrome_arch_pixels()), self.mono_path)
        self.mono_bytes = self.mono_path.read_bytes()

    def _run(self, arguments: list[str]) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            try:
                code = cli_main(arguments)
            except SystemExit as exc:
                code = int(exc.code) if isinstance(exc.code, int) else 1
        return code, stdout.getvalue(), stderr.getvalue()

    def test_auto_exports_applies_masks_and_records_dataset(self) -> None:
        output = self.root / "out" / "auto.jpg"
        masks_dir = self.root / "masks_out"
        dataset_dir = self.root / "training"
        code, stdout, stderr = self._run(
            [
                "auto",
                str(self.color_path),
                str(output),
                "--mask-dir",
                str(masks_dir),
                "--dataset-dir",
                str(dataset_dir),
                "--rating",
                "5",
                "--tags",
                "auto-mask,sky",
                "--split",
                "train",
            ]
        )
        self.assertEqual(code, 0, stderr)
        self.assertTrue(output.is_file())
        self.assertEqual(self.color_path.read_bytes(), self.color_bytes)
        self.assertIn("自动蒙版方案", stdout)
        self.assertIn("检测到的区域", stdout)
        self.assertIn("天空", stdout)
        self.assertIn("植被", stdout)
        self.assertIn("前景 / 暗部", stdout)
        self.assertIn("其中带蒙版节点：3 / 6", stdout)
        self.assertIn("训练样本", stdout)
        self.assertIn("原图未修改", stdout)
        self.assertEqual(stderr, "")
        for key in ("sky", "plant", "foreground"):
            self.assertTrue((masks_dir / f"{key}.png").is_file(), key)
        # 输出图片保持原尺寸，并记录了训练样本与蒙版产物
        edited = load_image(output)
        self.assertEqual((edited.width, edited.height), (180, 140))
        self.assertTrue((dataset_dir / "samples.jsonl").is_file())
        self.assertGreaterEqual(len(list((dataset_dir / "masks").glob("*"))), 3)
        # 蒙版文件 16 位 PNG 可读回，且与原区域尺寸一致
        sky_mask = MaskManager.load(masks_dir / "sky.png")
        self.assertEqual((sky_mask.width, sky_mask.height), (180, 140))
        self.assertGreater(float(sky_mask.weights.mean()), 0.15)

    def test_auto_dry_run_and_external_masks_via_provider_dir(self) -> None:
        masks_dir = self.root / "reuse_masks"
        code, stdout, stderr = self._run(
            [
                "auto",
                str(self.color_path),
                "--dry-run",
                "--mask-dir",
                str(masks_dir),
            ]
        )
        self.assertEqual(code, 0, stderr)
        self.assertIn("dry-run", stdout)
        self.assertIn("蒙版来源：heuristic", stdout)
        self.assertFalse((self.root / "out").exists())

        code, stdout, stderr = self._run(
            [
                "auto",
                str(self.color_path),
                "--dry-run",
                "--provider-dir",
                str(masks_dir),
                "--no-heuristic-fallback",
            ]
        )
        self.assertEqual(code, 0, stderr)
        self.assertIn("蒙版来源：directory", stdout)
        self.assertIn("provider:directory", stdout)
        self.assertIn("蒙版来源", stdout)
        # 只提供天空 / 植被 / 前景，建筑仍不猜测
        self.assertIn("建筑", stdout)
        self.assertIn("跳过", stdout)
        self.assertEqual(self.color_path.read_bytes(), self.color_bytes)

    def test_auto_monochrome_keeps_bw_and_reports_masks(self) -> None:
        output = self.root / "out" / "arch_auto.jpg"
        code, stdout, stderr = self._run(["auto", str(self.mono_path), str(output)])
        self.assertEqual(code, 0, stderr)
        self.assertTrue(output.is_file())
        self.assertEqual(self.mono_path.read_bytes(), self.mono_bytes)
        self.assertIn("黑白图像", stdout)
        self.assertIn("保持黑白", stdout)
        self.assertIn("其中带蒙版节点：1 / 4", stdout)
        self.assertNotIn("天空色调", stdout)
        edited = load_image(output)
        chroma = np.hypot(*rgb_to_oklab(edited.pixels)[..., 1:].transpose(2, 0, 1))
        self.assertLess(float(chroma.mean()), 0.005)

    def test_auto_errors_are_clean_and_do_not_overwrite_source(self) -> None:
        code, stdout, stderr = self._run(["auto", str(self.color_path)])
        self.assertEqual(code, 1)
        self.assertIn("未指定输出路径", stderr)
        self.assertEqual(stdout, "")

        code, stdout, stderr = self._run(["auto", str(self.color_path), str(self.color_path)])
        self.assertEqual(code, 1)
        self.assertIn("不能与输入相同", stderr)
        self.assertEqual(self.color_path.read_bytes(), self.color_bytes)

        output = self.root / "out" / "x.jpg"
        code, stdout, stderr = self._run(
            ["auto", str(self.color_path), str(output), "--provider-dir", str(self.root / "missing")]
        )
        self.assertEqual(code, 1)
        self.assertIn("外部蒙版目录不存在", stderr)
        self.assertFalse(output.exists())
        self.assertEqual(self.color_path.read_bytes(), self.color_bytes)

        code, stdout, stderr = self._run(["auto", str(self.color_path), str(output), "--strength", "2"])
        self.assertEqual(code, 1)
        self.assertFalse(output.exists())
        self.assertEqual(self.color_path.read_bytes(), self.color_bytes)


if __name__ == "__main__":
    unittest.main()
