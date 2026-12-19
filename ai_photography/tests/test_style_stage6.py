"""第六阶段测试：阳光 / 天空 / 植被效果、风格预设、偏好与训练数据记录。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from ai_photography import (
    AdjustmentError,
    AgentToolbox,
    ContentGuard,
    ContentPolicyError,
    Editor,
    Feedback,
    FoliageEffect,
    LookPreset,
    Mask,
    MaskManager,
    MaskSubject,
    SkyToneEffect,
    StylePreference,
    SunlightEffect,
    ToolValidationError,
    TrainingDataset,
    adjustment_from_dict,
    apply_look,
    build_look_adjustments,
    get_look,
    list_looks,
    look_names,
)
from ai_photography.tests._helpers import gradient_pixels, make_image


def _hls_saturation(pixel: np.ndarray) -> float:
    array = np.asarray([[pixel]], dtype=np.float32)
    hls = cv2.cvtColor(array, cv2.COLOR_RGB2HLS)
    return float(hls[0, 0, 2])


def _luminance(pixel: np.ndarray) -> float:
    return float(np.dot(np.asarray(pixel, dtype=np.float32), np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)))


class NewEffectTests(unittest.TestCase):
    def test_sunlight_identity_validation_and_behavior(self) -> None:
        gray = np.full((12, 16, 3), 0.30, dtype=np.float32)
        identity = SunlightEffect(strength=0.0).apply(gray)
        self.assertTrue(np.allclose(identity, gray))
        self.assertIsNot(identity, gray)
        self.assertTrue(np.allclose(gray, 0.30))

        effect = SunlightEffect(
            strength=0.6, center_x=0.75, center_y=0.25, radius=0.40, warmth=0.70, rays=0.20
        )
        result = effect.apply(gray)
        self.assertEqual(result.shape, gray.shape)
        self.assertEqual(result.dtype, np.float32)
        self.assertTrue(np.isfinite(result).all())
        self.assertGreaterEqual(float(result.min()), 0.0)
        self.assertTrue(np.allclose(gray, 0.30))
        self.assertTrue(np.allclose(result, effect.apply(gray)))

        center = float(result[2:4, 10:13].mean())
        corner = float(result[9:12, 0:3].mean())
        self.assertGreater(center - 0.30, 0.15)
        self.assertLess(corner - 0.30, 0.01)
        center_pixel = result[2, 11]
        self.assertGreater(float(center_pixel[0]), float(center_pixel[2]))

        stronger = SunlightEffect(strength=0.9, center_x=0.75, center_y=0.25, radius=0.40).apply(gray)
        self.assertGreater(float(stronger[2:4, 10:13].mean()), center)
        warmer = SunlightEffect(strength=0.8, center_x=0.75, center_y=0.25, warmth=1.0).apply(gray)
        cooler = SunlightEffect(strength=0.8, center_x=0.75, center_y=0.25, warmth=0.0).apply(gray)
        self.assertLess(float(warmer[2, 11, 2]), float(cooler[2, 11, 2]))
        no_rays = SunlightEffect(strength=0.6, center_x=0.75, center_y=0.25, radius=0.40, rays=0.0).apply(gray)
        strong_rays = SunlightEffect(strength=0.6, center_x=0.75, center_y=0.25, radius=0.40, rays=1.0).apply(gray)
        self.assertFalse(np.allclose(no_rays, strong_rays))

        restored = adjustment_from_dict(json.loads(json.dumps(effect.to_dict())))
        self.assertEqual(restored, effect)
        self.assertEqual(effect.category, "effect")
        self.assertEqual(effect.effect_family, "light")
        self.assertTrue(ContentGuard().evaluate(effect).allowed)

        for overrides in (
            {"strength": -0.1},
            {"strength": 1.1},
            {"center_x": 1.1},
            {"center_y": -0.1},
            {"radius": 0.01},
            {"radius": 1.6},
            {"warmth": 1.2},
            {"rays": -0.1},
            {"strength": True},
        ):
            with self.subTest(overrides=overrides):
                with self.assertRaises(AdjustmentError):
                    SunlightEffect(**overrides)  # type: ignore[arg-type]

    def test_sky_tone_identity_validation_and_mask_local(self) -> None:
        blue = np.tile(np.array([0.18, 0.42, 0.85], dtype=np.float32), (8, 8, 1))
        identity = SkyToneEffect(strength=0.0).apply(blue)
        self.assertTrue(np.allclose(identity, blue))
        self.assertIsNot(identity, blue)

        effect = SkyToneEffect(
            strength=0.8, deepen=0.6, blue_depth=0.7, horizon_warmth=0.0, horizon=0.8
        )
        result = effect.apply(blue)
        self.assertTrue(np.isfinite(result).all())
        self.assertGreaterEqual(float(result.min()), 0.0)
        before_l = np.mean([_luminance(pixel) for pixel in blue.reshape(-1, 3)])
        after_l = np.mean([_luminance(pixel) for pixel in result.reshape(-1, 3)])
        self.assertLess(after_l, before_l)
        self.assertGreater(_hls_saturation(result[0, 0]), _hls_saturation(blue[0, 0]))
        self.assertLess(float(result[0, 0, 0]), float(blue[0, 0, 0]))
        self.assertTrue(np.allclose(result, effect.apply(blue)))

        # 地平线暖光：底部明显变暖，顶部基本不变（horizon=0.8 时顶部权重接近 0）
        base = SkyToneEffect(strength=0.8, deepen=0.0, blue_depth=0.0, horizon_warmth=0.0).apply(blue)
        warm = SkyToneEffect(
            strength=0.8, deepen=0.0, blue_depth=0.0, horizon_warmth=0.8, horizon=0.8
        ).apply(blue)
        self.assertGreater(float(warm[-1, 0, 0] - base[-1, 0, 0]), 0.05)
        self.assertLess(abs(float(warm[0, 0, 0] - base[0, 0, 0])), 0.01)

        # 局部蒙版：只在蒙版区域生效
        pixels = np.tile(np.array([0.18, 0.42, 0.85], dtype=np.float32), (12, 16, 1))
        editor = Editor(make_image(pixels))
        mask = MaskManager.create_rectangular(16, 12, 0, 0, 8, 12, name="左半天空")
        editor.add_adjustment(effect, mask=mask)
        rendered = editor.render().pixels
        self.assertFalse(np.allclose(rendered[:, :8], pixels[:, :8]))
        self.assertTrue(np.allclose(rendered[:, 8:], pixels[:, 8:], atol=1e-6))
        self.assertIsNotNone(editor.nodes[0].mask)
        self.assertEqual(editor.audit_entries[-1].region["scope"], "mask")
        self.assertTrue(ContentGuard().evaluate(effect).allowed)
        self.assertEqual(adjustment_from_dict(json.loads(json.dumps(effect.to_dict()))), effect)

        for overrides in (
            {"strength": -0.1},
            {"strength": 1.1},
            {"deepen": 1.1},
            {"blue_depth": -0.1},
            {"horizon_warmth": 1.2},
            {"horizon": -0.01},
            {"horizon": True},
        ):
            with self.subTest(overrides=overrides):
                with self.assertRaises(AdjustmentError):
                    SkyToneEffect(**overrides)  # type: ignore[arg-type]

    def test_future_trained_mask_provider_plugs_into_sky_and_foliage_effects(self) -> None:
        """训练好的天空 / 植被分割模型实现 MaskProvider 后即可驱动新效果（当前无内置模型）。"""

        class _StubSegmenter:
            def predict(self, image, subject):
                weights = np.zeros((image.height, image.width), dtype=np.float32)
                if subject is MaskSubject.SKY:
                    weights[: image.height // 2, :] = 1.0
                elif subject is MaskSubject.PLANT:
                    weights[image.height // 2 :, :] = 1.0
                else:
                    raise AssertionError(f"unexpected subject: {subject}")
                return Mask(weights=weights, name=f"stub-{subject.value}")

        pixels = gradient_pixels()
        editor = Editor(make_image(pixels))
        provider = _StubSegmenter()
        sky_mask = MaskManager.from_provider(editor.original, provider, MaskSubject.SKY, name="模型天空")
        plant_mask = MaskManager.from_provider(editor.original, provider, MaskSubject.PLANT, name="模型植被")
        self.assertEqual((sky_mask.width, sky_mask.height, sky_mask.name), (16, 12, "模型天空"))
        editor.add_adjustment(SkyToneEffect(strength=0.6, horizon_warmth=0.2), mask=sky_mask)
        editor.add_adjustment(FoliageEffect(strength=0.5), mask=plant_mask)
        rendered = editor.render().pixels
        self.assertTrue(np.isfinite(rendered).all())
        self.assertFalse(np.allclose(rendered, pixels))
        self.assertEqual([node.adjustment.type_name for node in editor.nodes], ["sky_tone", "foliage"])
        self.assertEqual(editor.audit_entries[-1].region["scope"], "mask")
        self.assertEqual(editor.audit_entries[-1].region["mask"]["name"], "模型植被")
        # 模型只输出蒙版权重；原图内容仍由非生成式效果处理。
        self.assertTrue(np.allclose(editor.original.pixels, pixels))

    def test_foliage_selective_behavior_and_validation(self) -> None:
        base = np.array(
            [
                [
                    [0.20, 0.55, 0.20],  # 绿色
                    [0.75, 0.45, 0.12],  # 橙色
                    [0.50, 0.50, 0.50],  # 灰色
                    [0.20, 0.45, 0.85],  # 蓝色
                    [0.55, 0.50, 0.15],  # 黄绿
                ]
            ],
            dtype=np.float32,
        )
        identity = FoliageEffect(strength=0.0).apply(base)
        self.assertTrue(np.allclose(identity, base))
        self.assertIsNot(identity, base)

        effect = FoliageEffect(strength=1.0, lushness=0.8, deepen=0.4)
        result = effect.apply(base)
        self.assertTrue(np.isfinite(result).all())
        self.assertGreaterEqual(float(result.min()), 0.0)
        green_before, green_after = base[0, 0], result[0, 0]
        self.assertGreater(_hls_saturation(green_after), _hls_saturation(green_before))
        self.assertLess(_luminance(green_after), _luminance(green_before))
        orange_before, orange_after = base[0, 1], result[0, 1]
        self.assertTrue(np.allclose(orange_before, orange_after, atol=0.02))
        self.assertTrue(np.allclose(base[0, 2], result[0, 2], atol=1e-5))
        self.assertTrue(np.allclose(base[0, 3], result[0, 3], atol=1e-5))
        yellow_before, yellow_after = base[0, 4], result[0, 4]
        self.assertGreater(_hls_saturation(yellow_after), _hls_saturation(yellow_before))
        self.assertGreater(float(yellow_after[1] - yellow_after[0]), float(yellow_before[1] - yellow_before[0]))
        self.assertTrue(np.allclose(result, effect.apply(base)))
        self.assertEqual(adjustment_from_dict(json.loads(json.dumps(effect.to_dict()))), effect)
        self.assertTrue(ContentGuard().evaluate(effect).allowed)
        self.assertEqual(effect.effect_family, "color")

        for overrides in (
            {"strength": -0.1},
            {"strength": 1.1},
            {"lushness": -0.1},
            {"lushness": 1.1},
            {"deepen": 1.2},
            {"lushness": True},
        ):
            with self.subTest(overrides=overrides):
                with self.assertRaises(AdjustmentError):
                    FoliageEffect(**overrides)  # type: ignore[arg-type]


class LookPresetTests(unittest.TestCase):
    def test_preset_catalog_preference_validation_and_lookup(self) -> None:
        presets = list_looks()
        self.assertEqual(
            look_names(),
            (
                "natural",
                "vivid",
                "rich",
                "golden",
                "cinematic",
                "airy",
                "dramatic",
                "filmic",
                "mono",
            ),
        )
        self.assertEqual(tuple(preset.name for preset in presets), look_names())
        for preset in presets:
            self.assertTrue(preset.display_name)
            self.assertTrue(preset.description)
            self.assertIsInstance(preset.to_dict(), dict)
            self.assertTrue(ContentGuard().evaluate(build_look_adjustments(preset)[0]).allowed)
        self.assertEqual(get_look("golden").display_name, "暖阳")
        self.assertEqual(get_look(" GOLDEN ").name, "golden")
        self.assertIs(get_look(presets[0]), presets[0])
        with self.assertRaises(AdjustmentError):
            get_look("unknown")
        with self.assertRaises(AdjustmentError):
            get_look(3)  # type: ignore[arg-type]

        preference = StylePreference(saturation=0.2, contrast=0.1, warmth=-0.1, glow=0.05, foliage=0.2, sunlight=0.15)
        self.assertEqual(
            preference.to_dict(),
            {
                "saturation": 0.2,
                "contrast": 0.1,
                "warmth": -0.1,
                "glow": 0.05,
                "foliage": 0.2,
                "sunlight": 0.15,
            },
        )
        self.assertEqual(StylePreference.from_dict(preference.to_dict()), preference)
        self.assertEqual(StylePreference.from_dict(None), StylePreference())
        for kwargs in (
            {"saturation": 0.51},
            {"contrast": -0.51},
            {"warmth": float("nan")},
            {"glow": True},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(AdjustmentError):
                    StylePreference(**kwargs)  # type: ignore[arg-type]
        with self.assertRaises(AdjustmentError):
            StylePreference.from_dict({"unknown": 0.1})
        with self.assertRaises(AdjustmentError):
            StylePreference.from_dict("bad")  # type: ignore[arg-type]

        # 预设定义本身也做校验
        with self.assertRaises(AdjustmentError):
            LookPreset(name="Bad Name", display_name="x", description="x")
        with self.assertRaises(AdjustmentError):
            LookPreset(name="custom", display_name="", description="x")
        with self.assertRaises(AdjustmentError):
            LookPreset(name="custom", display_name="x", description="x", vibrance=2.0)
        with self.assertRaises(AdjustmentError):
            LookPreset(name="custom", display_name="x", description="x", filmic_contrast=2.0)

    def test_build_look_adjustments_scaling_and_preferences(self) -> None:
        # 第七阶段：预设先用胶片柔调 + OKLab 自然饱和度，而不是硬对比 / 普通饱和度
        natural = build_look_adjustments("natural")
        self.assertEqual(
            [op.type_name for op in natural],
            ["filmic_tone", "vibrance", "soft_glow"],
        )
        by_type = {op.type_name: op.to_dict()["params"] for op in natural}
        self.assertAlmostEqual(by_type["filmic_tone"]["strength"], 0.8)
        self.assertAlmostEqual(by_type["filmic_tone"]["black_lift"], 0.018)
        self.assertAlmostEqual(by_type["filmic_tone"]["shadow_lift"], 0.22)
        self.assertAlmostEqual(by_type["filmic_tone"]["highlight_rolloff"], 0.40)
        self.assertAlmostEqual(by_type["filmic_tone"]["contrast"], 0.08)
        self.assertAlmostEqual(by_type["filmic_tone"]["highlight_desaturation"], 0.15)
        self.assertAlmostEqual(by_type["vibrance"]["amount"], 0.12)
        self.assertAlmostEqual(by_type["vibrance"]["warm_protection"], 0.65)
        self.assertAlmostEqual(by_type["soft_glow"]["strength"], 0.035)
        self.assertEqual(build_look_adjustments("natural", strength=0.0), ())

        half = {
            op.type_name: op.to_dict()["params"]
            for op in build_look_adjustments("natural", strength=0.5)
        }
        self.assertAlmostEqual(half["filmic_tone"]["strength"], 0.4)
        self.assertAlmostEqual(half["filmic_tone"]["contrast"], 0.04)
        self.assertAlmostEqual(half["vibrance"]["amount"], 0.06)
        self.assertAlmostEqual(half["soft_glow"]["strength"], 0.0175)

        preference = StylePreference(
            saturation=0.2, contrast=0.1, warmth=0.2, glow=0.2, foliage=0.2, sunlight=0.2
        )
        tuned_ops = build_look_adjustments("natural", preference=preference)
        tuned = {op.type_name: op.to_dict()["params"] for op in tuned_ops}
        self.assertEqual(
            [op.type_name for op in tuned_ops],
            ["white_balance", "filmic_tone", "vibrance", "foliage", "sunlight", "soft_glow"],
        )
        self.assertAlmostEqual(tuned["white_balance"]["temperature"], 0.2)
        self.assertAlmostEqual(tuned["filmic_tone"]["contrast"], 0.18)
        self.assertAlmostEqual(tuned["vibrance"]["amount"], 0.32)
        self.assertAlmostEqual(tuned["foliage"]["strength"], 0.2)
        self.assertAlmostEqual(tuned["sunlight"]["strength"], 0.2)
        self.assertEqual(tuned["sunlight"]["center_x"], 0.72)
        self.assertEqual(tuned["sunlight"]["center_y"], 0.22)
        self.assertAlmostEqual(tuned["soft_glow"]["strength"], 0.235)

        # 负的对比偏好直接降低 filmic 对比，而不是移除 / 压死阴影
        reduced = {
            op.type_name: op.to_dict()["params"]
            for op in build_look_adjustments("natural", preference=StylePreference(contrast=-0.08))
        }
        self.assertAlmostEqual(reduced["filmic_tone"]["contrast"], 0.0)
        self.assertIn("filmic_tone", reduced)
        # 负的饱和偏好把自然饱和度降为负值（降低彩度），节点仍存在
        muted = {
            op.type_name: op.to_dict()["params"]
            for op in build_look_adjustments("natural", preference=StylePreference(saturation=-0.2))
        }
        self.assertAlmostEqual(muted["vibrance"]["amount"], -0.08)

        golden_ops = build_look_adjustments("golden")
        golden = {op.type_name: op.to_dict()["params"] for op in golden_ops}
        self.assertEqual(
            [op.type_name for op in golden_ops],
            [
                "white_balance",
                "filmic_tone",
                "vibrance",
                "foliage",
                "golden_hour",
                "sunlight",
                "soft_glow",
            ],
        )
        self.assertIn("golden_hour", golden)
        self.assertIn("sunlight", golden)
        self.assertIn("foliage", golden)
        self.assertGreater(golden["sunlight"]["strength"], 0.2)
        self.assertLess(golden["sunlight"]["strength"], 0.36)  # 比第六阶段更克制、更柔和
        self.assertAlmostEqual(golden["filmic_tone"]["black_lift"], 0.018)
        self.assertGreater(golden["filmic_tone"]["shadow_lift"], 0.2)
        self.assertGreater(golden["filmic_tone"]["highlight_rolloff"], 0.4)

        vivid = {op.type_name for op in build_look_adjustments("vivid")}
        self.assertIn("filmic_tone", vivid)
        self.assertIn("vibrance", vivid)
        self.assertIn("foliage", vivid)
        rich = {op.type_name for op in build_look_adjustments("rich")}
        self.assertIn("filmic_tone", rich)
        self.assertIn("vibrance", rich)
        self.assertIn("foliage", rich)
        filmic = {op.type_name for op in build_look_adjustments("filmic")}
        self.assertIn("filmic_tone", filmic)
        self.assertIn("vibrance", filmic)
        self.assertIn("soft_glow", filmic)

        dramatic = {
            op.type_name: op.to_dict()["params"]
            for op in build_look_adjustments("dramatic")
        }
        natural_map = {op.type_name: op.to_dict()["params"] for op in natural}
        self.assertGreater(
            dramatic["filmic_tone"]["contrast"], natural_map["filmic_tone"]["contrast"]
        )
        self.assertGreater(dramatic["vibrance"]["amount"], 0.0)
        self.assertGreater(dramatic["filmic_tone"]["black_lift"], 0.0)
        # 旧版第六阶段式的硬对比 / 负阴影 / 普通饱和度不应再出现在预设里
        all_preset_types = {
            op.type_name
            for look in look_names()
            for op in build_look_adjustments(look)
        }
        self.assertNotIn("contrast", all_preset_types)
        self.assertNotIn("highlights_shadows", all_preset_types)
        self.assertNotIn("saturation", all_preset_types)
        self.assertIn("filmic_tone", all_preset_types)
        self.assertIn("vibrance", all_preset_types)

        # 力度上限与非法参数
        bold = {
            op.type_name: op.to_dict()["params"]
            for op in build_look_adjustments("dramatic", strength=1.5)
        }
        self.assertLessEqual(bold["filmic_tone"]["strength"], 1.0)
        self.assertLessEqual(abs(bold["filmic_tone"]["contrast"]), 0.8)
        self.assertLessEqual(bold["sunlight"]["strength"], 1.0)
        for kwargs in (
            {"look": "unknown"},
            {"strength": -0.1},
            {"strength": 1.6},
            {"preference": "bad"},
        ):
            with self.subTest(kwargs=kwargs):
                with self.assertRaises(AdjustmentError):
                    build_look_adjustments(**kwargs)  # type: ignore[arg-type]

    def test_apply_look_history_audit_and_guard_preflight(self) -> None:
        editor = Editor(make_image())
        preference = StylePreference(saturation=0.1, contrast=0.05)
        node_ids = apply_look(editor, "golden", strength=0.8, preference=preference)
        expected_types = [
            "white_balance",
            "filmic_tone",
            "vibrance",
            "foliage",
            "golden_hour",
            "sunlight",
            "soft_glow",
        ]
        self.assertEqual([node.adjustment.type_name for node in editor.nodes], expected_types)
        self.assertEqual(editor.nodes[0].id, node_ids[0])
        self.assertEqual(len(editor.history_entries), 1 + len(node_ids))
        self.assertEqual(editor.history_index, len(node_ids))
        self.assertEqual(len(editor.audit_entries), len(node_ids))
        self.assertTrue(all(entry.allowed for entry in editor.audit_entries))
        self.assertEqual([entry.action for entry in editor.audit_entries], ["add_adjustment"] * len(node_ids))

        history_before = len(editor.history_entries)
        self.assertEqual(apply_look(editor, "natural", strength=0.0), ())
        self.assertEqual(len(editor.history_entries), history_before)

        self.assertTrue(editor.undo())
        self.assertEqual(len(editor.nodes), len(node_ids) - 1)
        self.assertTrue(editor.redo())
        self.assertEqual(len(editor.nodes), len(node_ids))
        self.assertEqual([node.adjustment.type_name for node in editor.nodes], expected_types)

        # 内容策略预检：任一节点被拒绝时整体失败，不留下部分节点 / 审计
        restricted = Editor(make_image(), guard=ContentGuard(allowed_effect_families=("tone",)))
        with self.assertRaises(ContentPolicyError) as caught:
            apply_look(restricted, "golden")
        self.assertIsNotNone(caught.exception.decision)
        self.assertFalse(caught.exception.decision.allowed)
        self.assertEqual(restricted.nodes, ())
        self.assertEqual(len(restricted.history_entries), 1)
        self.assertEqual(len(restricted.audit_entries), 0)

        with self.assertRaises(TypeError):
            apply_look("not-editor", "natural")  # type: ignore[arg-type]
        with self.assertRaises(AdjustmentError):
            apply_look(Editor(make_image()), "unknown")

    def test_looks_record_new_effects_in_training_dataset(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            editor = Editor(make_image())
            node_ids = apply_look(
                editor, "golden", preference=StylePreference(saturation=0.12, contrast=0.08)
            )
            dataset = TrainingDataset(root / "style_training")
            sample = dataset.add_sample(
                editor,
                feedback=Feedback(rating=4, tags=("golden", "warm"), notes="风格样本"),
                split="train",
                sample_id="style-sample-1",
            )
            self.assertEqual(sample.sample_id, "style-sample-1")
            self.assertEqual(len(sample.nodes), len(node_ids))
            node_types = [node.type for node in sample.nodes]
            self.assertEqual(
                node_types,
                [
                    "white_balance",
                    "filmic_tone",
                    "vibrance",
                    "foliage",
                    "golden_hour",
                    "sunlight",
                    "soft_glow",
                ],
            )
            self.assertEqual(sample.feedback.tags, ("golden", "warm"))
            self.assertEqual(sample.feedback.rating, 4)
            loaded = list(dataset.iter_samples())[0]
            self.assertEqual([node.type for node in loaded.nodes], node_types)
            self.assertTrue((root / "style_training" / "samples.jsonl").is_file())
            rendered = editor.render().pixels
            self.assertTrue(np.isfinite(rendered).all())
            self.assertGreaterEqual(float(rendered.min()), 0.0)
            self.assertLessEqual(float(rendered.max()), 1.0)


class AgentStyleToolTests(unittest.TestCase):
    def test_agent_list_looks_and_apply_look_tools(self) -> None:
        editor = Editor(make_image())
        toolbox = AgentToolbox(editor)

        listed = toolbox.execute("list_looks")
        self.assertTrue(listed.ok)
        self.assertEqual(len(listed.result["looks"]), 9)
        self.assertEqual(
            [item["name"] for item in listed.result["looks"]],
            [
                "natural",
                "vivid",
                "rich",
                "golden",
                "cinematic",
                "airy",
                "dramatic",
                "filmic",
                "mono",
            ],
        )
        self.assertEqual(
            listed.result["preference"]["fields"],
            ["saturation", "contrast", "warmth", "glow", "foliage", "sunlight"],
        )
        self.assertEqual(listed.result["strength"]["max"], 1.5)

        applied = toolbox.execute(
            "apply_look",
            {
                "look": "golden",
                "strength": 0.9,
                "preference": {"saturation": 0.1, "contrast": 0.05},
            },
            call_id="look-1",
        )
        self.assertTrue(applied.ok)
        self.assertEqual(applied.call_id, "look-1")
        self.assertEqual(applied.result["look"], "golden")
        self.assertEqual(applied.result["display_name"], "暖阳")
        self.assertAlmostEqual(applied.result["strength"], 0.9)
        self.assertEqual(applied.result["preference"]["saturation"], 0.1)
        self.assertEqual(
            [item["type"] for item in applied.result["operations"]],
            [
                "white_balance",
                "filmic_tone",
                "vibrance",
                "foliage",
                "golden_hour",
                "sunlight",
                "soft_glow",
            ],
        )
        self.assertEqual(len(applied.result["node_ids"]), 7)
        self.assertEqual(applied.result["audit_length"], 7)
        self.assertEqual([node.adjustment.type_name for node in editor.nodes], [item["type"] for item in applied.result["operations"]])

        zero = toolbox.execute("apply_look", {"look": "natural", "strength": 0.0})
        self.assertTrue(zero.ok)
        self.assertEqual(zero.result["node_ids"], [])
        self.assertEqual(zero.result["operations"], [])
        self.assertEqual(len(editor.nodes), 7)

        for arguments in (
            {"look": "unknown"},
            {"look": "golden", "strength": 2.0},
            {"look": "golden", "preference": {"contrast": 0.9}},
            {"look": "golden", "preference": {"unknown": 0.1}},
            {"look": "golden", "extra": 1},
        ):
            with self.subTest(arguments=arguments):
                result = toolbox.execute("apply_look", arguments)
                self.assertFalse(result.ok)
                self.assertEqual(result.error.code, ToolValidationError.code)

        restricted = AgentToolbox(Editor(make_image(), guard=ContentGuard(allowed_effect_families=("tone",))))
        denied = restricted.execute("apply_look", {"look": "golden"})
        self.assertFalse(denied.ok)
        self.assertEqual(denied.error.code, "content_policy_denied")
        self.assertEqual(restricted.editor.nodes, ())
        self.assertEqual(len(restricted.editor.audit_entries), 0)

    def test_agent_add_new_effects_with_mask(self) -> None:
        editor = Editor(make_image())
        toolbox = AgentToolbox(editor)

        sun = toolbox.execute(
            "add_adjustment",
            {"type": "sunlight", "params": {"strength": 0.35, "center_x": 0.3, "center_y": 0.2}},
        )
        self.assertTrue(sun.ok)
        self.assertEqual(sun.result["adjustment"]["params"]["strength"], 0.35)

        foliage = toolbox.execute(
            "add_adjustment", {"type": "foliage", "params": {"strength": 0.4, "lushness": 0.7}}
        )
        self.assertTrue(foliage.ok)
        self.assertEqual(foliage.result["adjustment"]["params"]["lushness"], 0.7)

        sky = toolbox.execute(
            "add_adjustment",
            {
                "type": "sky_tone",
                "params": {"strength": 0.6, "deepen": 0.5},
                "mask": {"kind": "linear_gradient", "start": [8, 12], "end": [8, 0], "name": "天空"},
            },
        )
        self.assertTrue(sky.ok)
        self.assertEqual(sky.result["mask"]["name"], "天空")
        self.assertEqual(
            [node.adjustment.type_name for node in editor.nodes],
            ["sunlight", "foliage", "sky_tone"],
        )
        self.assertIsNotNone(editor.nodes[2].mask)
        self.assertEqual(len(editor.audit_entries), 3)
        self.assertEqual(toolbox.execute("add_adjustment", {"type": "sunlight", "params": {"strength": 2.0}}).error.code, ToolValidationError.code)
        self.assertEqual(toolbox.execute("add_adjustment", {"type": "sky_tone", "params": {"horizon": -1}}).error.code, ToolValidationError.code)


if __name__ == "__main__":
    unittest.main()
