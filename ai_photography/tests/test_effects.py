"""第三阶段氛围与光照效果测试。"""

from __future__ import annotations

import json
import unittest

import numpy as np

from ai_photography import (
    AdjustmentError,
    AdjustmentNode,
    Editor,
    MaskManager,
    Pipeline,
    adjustment_from_dict,
    available_adjustments,
    available_effects,
)
from ai_photography.effects import (
    AerialPerspectiveEffect,
    ClarityEffect,
    FilmicToneEffect,
    FoliageEffect,
    GoldenHourEffect,
    MistEffect,
    SkyToneEffect,
    SoftGlowEffect,
    SplitToneEffect,
    SunlightEffect,
    VisualEffect,
)
from ai_photography.tests._helpers import make_image


class EffectRegistryTests(unittest.TestCase):
    def test_effects_are_registered_and_distinguishable_from_adjustments(self) -> None:
        self.assertEqual(
            available_effects(),
            (
                "aerial_perspective",
                "clarity",
                "filmic_tone",
                "foliage",
                "golden_hour",
                "mist",
                "sky_tone",
                "soft_glow",
                "split_tone",
                "sunlight",
            ),
        )
        for type_name in available_effects():
            self.assertIn(type_name, available_adjustments())
        for effect_cls in (
            AerialPerspectiveEffect,
            MistEffect,
            SoftGlowEffect,
            GoldenHourEffect,
            SunlightEffect,
            SkyToneEffect,
            FoliageEffect,
            FilmicToneEffect,
            ClarityEffect,
            SplitToneEffect,
        ):
            effect = effect_cls()
            self.assertIsInstance(effect, VisualEffect)
            self.assertEqual(effect.category, "effect")
            self.assertIn(effect.effect_family, {"atmosphere", "light", "color", "tone"})

    def test_effects_json_round_trip(self) -> None:
        effects = [
            AerialPerspectiveEffect(amount=0.4, horizon=0.5, haze_color=(0.7, 0.8, 0.9)),
            MistEffect(intensity=0.5, height=0.6, seed=7, color=(0.8, 0.85, 0.9)),
            SoftGlowEffect(strength=0.4, threshold=0.55, radius=0.05),
            GoldenHourEffect(strength=0.35),
        ]
        for effect in effects:
            with self.subTest(type_name=effect.type_name):
                restored = adjustment_from_dict(json.loads(json.dumps(effect.to_dict())))
                self.assertEqual(restored, effect)
                self.assertIsInstance(restored, type(effect))
                self.assertEqual(restored.category, "effect")


class AerialPerspectiveEffectTests(unittest.TestCase):
    def test_neutral_is_identity_and_does_not_mutate_input(self) -> None:
        pixels = make_image().pixels
        before = pixels.copy()
        result = AerialPerspectiveEffect().apply(pixels)
        np.testing.assert_array_equal(result, pixels)
        self.assertIsNot(result, pixels)
        np.testing.assert_array_equal(pixels, before)

    def test_effect_is_strongest_above_horizon_and_absent_at_bottom(self) -> None:
        base_color = np.array([0.60, 0.20, 0.20], dtype=np.float32)
        pixels = np.empty((20, 10, 3), dtype=np.float32)
        pixels[:, :] = base_color
        effect = AerialPerspectiveEffect(amount=1.0, horizon=0.5)

        result = effect.apply(pixels)

        top = result[0, 5]
        bottom = result[-1, 5]
        # 顶部更接近浅蓝灰雾色：蓝通道明显提升，红绿相对被拉近
        self.assertGreater(float(top[2]), float(base_color[2]))
        self.assertGreater(float(top[1]), float(base_color[1]))
        self.assertGreater(float(top[0]), float(base_color[0]))
        self.assertLess(float(np.ptp(top)), float(np.ptp(base_color)))
        # 底部是 0 权重的近景近似区域，应保持原值
        np.testing.assert_allclose(bottom, base_color, atol=1e-6)
        # 上方像素作用强度大于中间偏下像素
        upper_delta = float(np.abs(result[2, 5] - base_color).sum())
        lower_delta = float(np.abs(result[15, 5] - base_color).sum())
        self.assertGreater(upper_delta, lower_delta)

    def test_amount_controls_strength(self) -> None:
        pixels = np.full((12, 6, 3), (0.6, 0.2, 0.2), dtype=np.float32)
        weak = AerialPerspectiveEffect(amount=0.2).apply(pixels)
        strong = AerialPerspectiveEffect(amount=0.9).apply(pixels)
        self.assertGreater(float(np.abs(strong - pixels).mean()), float(np.abs(weak - pixels).mean()))

    def test_parameter_validation(self) -> None:
        invalid = [
            {"amount": -0.1},
            {"amount": 1.1},
            {"amount": float("nan")},
            {"horizon": -0.1},
            {"horizon": 1.1},
            {"horizon": True},
            {"haze_color": (0.5, 0.5)},
            {"haze_color": (0.5, 0.5, 1.2)},
            {"haze_color": "white"},
            {"haze_color": (0.5, 0.5, float("nan"))},
        ]
        for kwargs in invalid:
            with self.subTest(**kwargs):
                with self.assertRaises(AdjustmentError):
                    AerialPerspectiveEffect(**kwargs)  # type: ignore[arg-type]


class MistEffectTests(unittest.TestCase):
    def test_neutral_and_deterministic_output(self) -> None:
        image = make_image()
        pixels = image.pixels
        np.testing.assert_array_equal(MistEffect().apply(pixels), pixels)

        effect = MistEffect(intensity=0.8, height=0.5, seed=123)
        first = effect.apply(pixels)
        second = effect.apply(pixels)
        np.testing.assert_array_equal(first, second)
        self.assertEqual(first.shape, pixels.shape)
        self.assertEqual(first.dtype, np.float32)
        self.assertTrue(np.isfinite(first).all())
        self.assertGreaterEqual(float(first.min()), 0.0)

        different_seed = MistEffect(intensity=0.8, height=0.5, seed=124).apply(pixels)
        self.assertFalse(np.allclose(first, different_seed))

    def test_mist_band_is_centered_at_height(self) -> None:
        pixels = np.full((64, 48, 3), 0.30, dtype=np.float32)
        effect = MistEffect(intensity=1.0, height=0.5, seed=0)
        result = effect.apply(pixels)
        delta = np.abs(result - pixels).mean(axis=(1, 2))
        center_delta = float(delta[24:41].mean())
        edge_delta = float(np.concatenate([delta[:8], delta[-8:]]).mean())
        self.assertGreater(center_delta, edge_delta * 2.0)
        self.assertGreater(center_delta, 0.0)
        # 混合结果不会超出输入与雾色之间的逐通道范围
        mist_color = np.array(effect.color, dtype=np.float32)
        self.assertGreaterEqual(float(result.min()), 0.30 - 1e-5)
        self.assertLessEqual(float(result.max()), max(0.30, float(mist_color.max())) + 1e-5)

    def test_height_moves_the_fog_band(self) -> None:
        pixels = np.full((64, 48, 3), 0.3, dtype=np.float32)
        low_band = MistEffect(intensity=1.0, height=0.15, seed=5).apply(pixels)
        high_band = MistEffect(intensity=1.0, height=0.85, seed=5).apply(pixels)
        low_delta = np.abs(low_band - pixels).mean(axis=(1, 2))
        high_delta = np.abs(high_band - pixels).mean(axis=(1, 2))
        self.assertGreater(float(low_delta[:16].mean()), float(low_delta[-16:].mean()))
        self.assertGreater(float(high_delta[-16:].mean()), float(high_delta[:16].mean()))

    def test_parameter_validation(self) -> None:
        invalid = [
            {"intensity": -0.1},
            {"intensity": 1.1},
            {"height": -0.1},
            {"height": 1.1},
            {"height": float("inf")},
            {"seed": -1},
            {"seed": True},
            {"seed": 1.5},
            {"seed": 2**32},
            {"color": (0.5, 0.5)},
            {"color": (0.5, 0.5, -0.1)},
            {"color": (0.5, 0.5, 1.1)},
            {"color": "mist"},
        ]
        for kwargs in invalid:
            with self.subTest(**kwargs):
                with self.assertRaises(AdjustmentError):
                    MistEffect(**kwargs)  # type: ignore[arg-type]


class SoftGlowEffectTests(unittest.TestCase):
    def test_neutral_and_dark_images_are_unchanged(self) -> None:
        pixels = make_image().pixels
        neutral = SoftGlowEffect().apply(pixels)
        np.testing.assert_array_equal(neutral, pixels)
        self.assertIsNot(neutral, pixels)

        dark = np.full((48, 48, 3), 0.2, dtype=np.float32)
        unchanged = SoftGlowEffect(strength=1.0, threshold=0.6).apply(dark)
        np.testing.assert_array_equal(unchanged, dark)

    def test_glow_spreads_from_bright_regions(self) -> None:
        pixels = np.full((65, 65, 3), 0.2, dtype=np.float32)
        pixels[28:37, 28:37] = 1.0
        effect = SoftGlowEffect(strength=1.0, threshold=0.6, radius=0.03)
        result = effect.apply(pixels)
        delta = result - pixels
        # 中心亮部附近被辉光提亮
        self.assertGreater(float(delta[32, 39].mean()), 0.0)
        self.assertGreater(float(delta[26, 32].mean()), 0.0)
        # 距离亮部更远的角落增量应小于亮部附近（允许 0 或极小值）
        self.assertGreater(float(delta[32, 39].mean()), float(delta[0, 0].mean()))
        self.assertGreaterEqual(float(result.min()), 0.0)
        self.assertEqual(result.shape, pixels.shape)

    def test_large_radius_downsampled_blur_path(self) -> None:
        pixels = np.full((192, 256, 3), 0.15, dtype=np.float32)
        pixels[88:104, 120:136] = 1.0
        effect = SoftGlowEffect(strength=0.8, threshold=0.5, radius=0.2)
        result = effect.apply(pixels)
        self.assertTrue(np.isfinite(result).all())
        self.assertEqual(result.shape, pixels.shape)
        # 大半径下辉光应传播到更远处
        self.assertGreater(float(result[96, 160, 1]), float(pixels[96, 160, 1]))
        self.assertGreater(float(result[96, 160, 1]), 0.15)

    def test_parameter_validation(self) -> None:
        invalid = [
            {"strength": -0.1},
            {"strength": 1.1},
            {"strength": True},
            {"threshold": -0.1},
            {"threshold": 1.1},
            {"threshold": float("nan")},
            {"radius": 0.0},
            {"radius": -0.1},
            {"radius": 0.26},
            {"radius": float("nan")},
        ]
        for kwargs in invalid:
            with self.subTest(**kwargs):
                with self.assertRaises(AdjustmentError):
                    SoftGlowEffect(**kwargs)  # type: ignore[arg-type]
        # 边界值可用
        SoftGlowEffect(strength=0.0, threshold=0.0, radius=0.001)
        SoftGlowEffect(strength=1.0, threshold=1.0, radius=0.25)


class GoldenHourEffectTests(unittest.TestCase):
    def test_neutral_and_warm_color_shift(self) -> None:
        pixels = make_image().pixels
        np.testing.assert_array_equal(GoldenHourEffect().apply(pixels), pixels)

        gray = np.full((32, 32, 3), 0.5, dtype=np.float32)
        warmed = GoldenHourEffect(strength=1.0).apply(gray)
        self.assertGreater(float(warmed[..., 0].mean()), float(warmed[..., 2].mean()))
        self.assertGreater(float(warmed[..., 0].mean()), 0.5)
        self.assertLess(float(warmed[..., 2].mean()), 0.5)
        self.assertTrue(np.isfinite(warmed).all())

    def test_highlights_glow_and_shadows_lift(self) -> None:
        dark_scene = np.full((65, 65, 3), 0.15, dtype=np.float32)
        bright_scene = dark_scene.copy()
        bright_scene[27:38, 27:38] = 1.0
        effect = GoldenHourEffect(strength=1.0)
        dark_out = effect.apply(dark_scene)
        bright_out = effect.apply(bright_scene)

        # 亮部附近的像素在含亮部场景中被额外暖色辉光提亮
        self.assertGreater(float(bright_out[32, 41].mean()), float(dark_out[32, 41].mean()))
        # 暗部被暖色提升
        self.assertGreater(float(dark_out[0, 0].mean()), float(dark_scene[0, 0].mean()))
        self.assertGreater(float(dark_out[0, 0, 0]), float(dark_out[0, 0, 2]))

    def test_strength_scales_effect_and_validates(self) -> None:
        pixels = np.full((48, 48, 3), 0.5, dtype=np.float32)
        weak = GoldenHourEffect(strength=0.2).apply(pixels)
        strong = GoldenHourEffect(strength=0.9).apply(pixels)
        self.assertGreater(float(np.abs(strong - pixels).mean()), float(np.abs(weak - pixels).mean()))
        for value in (-0.1, 1.1, float("nan"), True, "0.5"):
            with self.subTest(value=value):
                with self.assertRaises(AdjustmentError):
                    GoldenHourEffect(strength=value)  # type: ignore[arg-type]


class EffectEditorIntegrationTests(unittest.TestCase):
    def test_effect_with_mask_is_local_undoable_and_serializable(self) -> None:
        original = make_image()
        editor = Editor(original)
        mask = MaskManager.create_rectangular(original.width, original.height, 0, 0, 8, 12, name="左侧")
        effect = SoftGlowEffect(strength=0.8, threshold=0.3, radius=0.15)
        node_id = editor.add_adjustment(effect, mask=mask)

        rendered = editor.render()
        np.testing.assert_array_equal(rendered.pixels[:, 8:], original.pixels[:, 8:])
        self.assertFalse(np.allclose(rendered.pixels[:, :8], original.pixels[:, :8]))
        self.assertEqual(
            [node.adjustment.type_name for node in editor.nodes], ["soft_glow"]
        )
        self.assertIsInstance(editor.nodes[0].adjustment, VisualEffect)

        self.assertTrue(editor.undo())
        self.assertEqual(editor.nodes, ())
        self.assertTrue(editor.redo())
        self.assertEqual(editor.nodes[0].mask, mask)

        editor.set_enabled(node_id, False)
        np.testing.assert_array_equal(editor.render().pixels, original.pixels)
        editor.set_enabled(node_id, True)
        np.testing.assert_allclose(editor.render().pixels, rendered.pixels, atol=1e-6)

    def test_pipeline_renders_effect_without_mutating_original(self) -> None:
        original = make_image()
        before = original.pixels.copy()

        result = Pipeline(
            [AdjustmentNode("mist", MistEffect(intensity=0.6, seed=3))]
        ).render(original)

        self.assertEqual(result.width, original.width)
        np.testing.assert_array_equal(original.pixels, before)
        self.assertFalse(np.allclose(result.pixels, before))
        np.testing.assert_allclose(result.pixels, MistEffect(intensity=0.6, seed=3).apply(before), atol=1e-6)


if __name__ == "__main__":
    unittest.main()
