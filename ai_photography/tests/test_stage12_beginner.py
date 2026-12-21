"""一句话成片：验证方向、边界、失败回退及撤销粒度，不断言好不好看。"""

import tempfile
import unittest
from unittest.mock import patch

import cv2
import numpy as np

from ai_photography import ContentGuard, ContentPolicyError, Editor, ExposureAdjustment, VibranceAdjustment
from ai_photography.analysis.image_analyzer import AnalysisError
from ai_photography.core.oklab import rgb_to_oklab
from ai_photography.studio import StudioError, StudioState
from ai_photography.studio.requests import Taste, parse_request
from ai_photography.tests._helpers import gradient_pixels, make_image, rgb_to_bgr_uint8


def scene(light: float = 0.45, color: float = 0.3) -> np.ndarray:
    gradient = gradient_pixels(height=40, width=64)
    return light * (gradient * color + gradient.mean(axis=2, keepdims=True) * (1 - color))


def encode(pixels: np.ndarray, extension: str = ".png") -> bytes:
    return cv2.imencode(extension, rgb_to_bgr_uint8(pixels))[1].tobytes()


def chroma(pixels: np.ndarray) -> float:
    lab = rgb_to_oklab(pixels)
    return float(np.hypot(lab[..., 1], lab[..., 2]).mean())


class BeginnerTests(unittest.TestCase):
    def setUp(self) -> None:
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.state = StudioState(store_dir=folder.name)
        self.addCleanup(self.state.close)
        self.state.upload(encode(scene()))

    def test_short_requests_are_bounded_and_not_arbitrary_substrings(self) -> None:
        for text in ("", "  ", "帮我优化", "好看一点", "让它自然些", "帮我修得好看一点"):
            result = parse_request(text, Taste(), frozenset())
            self.assertEqual(result.taste, Taste())
            self.assertFalse(result.pause)
        self.assertEqual(parse_request("太艳了，退一点", Taste(), frozenset()).taste.color, -1)
        self.assertEqual(parse_request("再浓点", Taste(color=3), frozenset()).taste.color, 3)
        self.assertEqual(parse_request("太暗了", Taste(), frozenset()).taste.light, 1)
        self.assertEqual(parse_request("再暖点", Taste(), frozenset()).taste.warmth, 1)
        self.assertTrue(parse_request("颜色浓一点但别改天空", Taste(), frozenset()).clarify)
        with self.assertRaises(StudioError):
            StudioState().optimize()

    def test_same_words_adapt_to_saturation_and_brightness(self) -> None:
        boosts = []
        for saturation in (0.3, 1.0):
            self.state.upload(encode(scene(color=saturation)))
            self.state.optimize("颜色浓一点")
            boosts.append(next(n.adjustment.amount for n in self.state.editor.nodes
                               if isinstance(n.adjustment, VibranceAdjustment)))
        self.assertGreater(boosts[0], boosts[1] * 2)
        lifts = []
        for brightness in (0.45, 1.0):
            self.state.upload(encode(scene(light=brightness)))
            self.state.optimize()
            lifts.append(float((self.state.editor.render().pixels - self.state.original.pixels).mean()))
        self.assertGreater(lifts[0], lifts[1] + 0.01)

    def test_feedback_from_original_and_one_step_history(self) -> None:
        editor = self.state.editor
        self.assertTrue(self.state.optimize()["changed"])
        default = editor.render().pixels
        self.assertGreater(len(editor.nodes), 1)
        self.assertEqual(len(editor.audit_entries), len(editor.nodes))
        self.assertEqual(editor.history_index, 1)
        self.assertFalse(self.state.optimize("好看一点")["changed"])
        self.assertEqual(editor.history_index, 1)
        self.state.optimize("再浓一点")
        rich = editor.render().pixels
        self.assertGreater(chroma(rich), chroma(default))
        self.assertEqual(editor.history_index, 2)
        self.state.undo()
        np.testing.assert_array_equal(editor.render().pixels, default)
        self.state.redo()
        np.testing.assert_array_equal(editor.render().pixels, rich)
        self.state.optimize("太艳了，退一点")
        np.testing.assert_array_equal(editor.render().pixels, default)
        self.state.optimize("淡一点")
        self.assertLess(chroma(editor.render().pixels), chroma(default))
        self.state.undo()
        self.state.optimize("浓一点")
        np.testing.assert_array_equal(editor.render().pixels, rich)
        self.assertFalse(editor.can_redo)

    def test_manual_nodes_survive_style_replacement_and_project_restore(self) -> None:
        editor = self.state.editor
        manual_id = editor.add_adjustment(ExposureAdjustment(exposure_ev=0.05))
        self.state.apply_style({"look": "natural"})
        previous = editor.nodes
        self.state.optimize("优化一下")
        self.assertEqual(editor.nodes[0].id, manual_id)
        self.assertEqual({n.group for n in editor.nodes[1:]}, {"style:recommend"})
        expected = editor.render().pixels
        project = self.state.save_project("试调")["project"]
        self.state.load_project(project["id"])
        np.testing.assert_allclose(self.state.editor.render().pixels, expected, atol=2e-5)
        self.state.undo()
        self.assertEqual([n.id for n in self.state.editor.nodes], [n.id for n in previous])

    def test_explicit_limits_persist_until_reset_or_new_image(self) -> None:
        self.state.optimize("优化一下，但别变暖，保留夜里的暗")
        self.state.optimize("亮一点，再暖点，浓一点")
        editor = self.state.editor
        self.assertFalse(any(n.adjustment.type_name == "white_balance" for n in editor.nodes))
        dark = (editor.original.pixels @ [0.2126, 0.7152, 0.0722]) <= 0.25
        np.testing.assert_array_equal(editor.render().pixels[dark], editor.original.pixels[dark])
        self.state.reset()
        self.assertFalse(self.state.snapshot()["limits"])
        self.state.optimize("再暖点")
        self.assertTrue(any(n.adjustment.type_name == "white_balance" for n in editor.nodes))
        self.state.optimize("别变暖")
        self.assertFalse(any(n.adjustment.type_name == "white_balance" for n in editor.nodes))
        self.state.upload(encode(scene(), ".jpg"))
        self.assertFalse(self.state.snapshot()["limits"])
        self.assertEqual(self.state.editor.history_index, 0)

    def test_face_request_freezes_existing_result_without_face_mask(self) -> None:
        self.state.optimize()
        previous = self.state.editor.describe()
        for text in ("好看一点，但不要动脸", "再浓点"):
            response = self.state.optimize(text)
            self.assertIn("没有可靠的人脸区域", response["message"])
            self.assertEqual(self.state.editor.describe(), previous)

    def test_unknown_contradiction_or_content_change_keeps_current_version(self) -> None:
        self.state.optimize("再暖点")
        previous = self.state.editor.describe()
        for text in ("优化一下，换个天空", "不要把颜色变浓一点", "淡一点，再浓一点", "拍成电影大片"):
            result = self.state.optimize(text)
            self.assertTrue(result["clarify"])
            self.assertEqual(self.state.editor.describe(), previous)

    def test_black_and_white_never_tinted(self) -> None:
        gray = np.repeat(scene().mean(axis=2, keepdims=True), 3, axis=2)
        self.state.upload(encode(gray))
        result = self.state.optimize("颜色浓一点，再暖一点")
        self.assertIn("保持黑白", result["message"])
        rgb = self.state.editor.render().pixels
        np.testing.assert_array_equal(rgb[..., 0], rgb[..., 1])
        np.testing.assert_array_equal(rgb[..., 1], rgb[..., 2])

    def test_neon_and_warm_tones_protected(self) -> None:
        pixels = scene()
        pixels[:4, :] = [1.0, 0.05, 0.11]
        pixels[4:8, :] = [0.67, 0.48, 0.36]
        self.state.upload(encode(pixels))
        self.state.optimize()
        before = self.state.editor.render().pixels
        self.state.optimize("再浓点")
        after = self.state.editor.render().pixels
        np.testing.assert_array_equal(after[:4], self.state.original.pixels[:4])
        self.assertLess(chroma(after[4:8]) - chroma(before[4:8]), 0.002)
        self.assertGreater(chroma(after[8:]), chroma(before[8:]))

    def test_insufficient_details_do_not_create_history(self) -> None:
        for constant in (0.0, 1.0):
            self.state.upload(encode(np.full((48, 64, 3), constant)))
            self.assertFalse(self.state.optimize()["changed"])
            self.assertEqual(self.state.editor.history_index, 0)
            self.assertEqual(len(self.state.editor.audit_entries), 0)

    def test_risky_trial_reduces_strength_then_falls_back(self) -> None:
        with patch("ai_photography.studio.recommend._safe", side_effect=[False, True]):
            result = self.state.optimize()
        self.assertIn("减轻", result["message"])
        self.assertEqual(self.state.editor.nodes[0].adjustment.strength, 0.5)
        previous = self.state.editor.describe()
        with patch("ai_photography.studio.recommend._safe", return_value=False) as check:
            self.assertFalse(self.state.optimize("再浓点")["changed"])
            self.assertEqual(check.call_count, 3)
        with patch("ai_photography.studio.recommend.ImageAnalyzer.analyze", side_effect=AnalysisError):
            self.assertFalse(self.state.optimize("暖一点")["changed"])
        self.assertEqual(self.state.editor.describe(), previous)

    def test_whole_style_rejected_before_any_changes(self) -> None:
        editor = Editor(make_image(), guard=ContentGuard(allowed_effect_families=("tone",)))
        editor.add_adjustment(ExposureAdjustment(0.1), group="style:old")
        previous = editor.describe()
        with self.assertRaises(ContentPolicyError):
            editor.replace_style([ExposureAdjustment(0.2), VibranceAdjustment(0.2)], group="style:new")
        self.assertEqual(editor.describe(), previous)
