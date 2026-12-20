"""第十二阶段测试：归一化 [0, 1] 蒙版、跨分辨率重采样与 1024px 预览代理会话。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from ai_photography import (
    BrushStroke,
    ContrastAdjustment,
    Editor,
    ExposureAdjustment,
    ImageData,
    Mask,
    MaskDimensionError,
    MaskError,
    MaskManager,
    Pipeline,
    PipelineError,
    ProxyPreviewSession,
    SaturationAdjustment,
    SourceOverwriteError,
    load_image,
    save_image,
)
from ai_photography.core.pipeline import AdjustmentNode
from ai_photography.tests._helpers import make_image


class NormalizedMaskTests(unittest.TestCase):
    def test_normalized_rectangular_matches_pixel_coordinates_and_validation(self) -> None:
        normalized = MaskManager.create_rectangular(
            100,
            80,
            0.1,
            0.2,
            0.5,
            0.6,
            name="norm_rect",
            normalized=True,
        )
        pixel = MaskManager.create_rectangular(100, 80, 10, 16, 50, 48, name="norm_rect")
        self.assertEqual((normalized.width, normalized.height), (100, 80))
        np.testing.assert_allclose(normalized.weights, pixel.weights, atol=1e-6)
        self.assertAlmostEqual(float(normalized.weights.mean()), 0.16, places=6)

        full = MaskManager.create_rectangular(20, 10, 0.0, 0.0, 1.0, 1.0, normalized=True)
        self.assertTrue(np.allclose(full.weights, 1.0))

        with self.assertRaises(MaskError):
            MaskManager.create_rectangular(10, 10, 0.5, 0.0, 0.5, 1.0, normalized=True)
        for kwargs in (
            dict(left=-0.1, top=0.0, right=0.5, bottom=0.5),
            dict(left=0.0, top=0.0, right=1.1, bottom=0.5),
            dict(left=0.9, top=0.0, right=0.91, bottom=0.5),
        ):
            with self.subTest(**kwargs):
                with self.assertRaises(MaskError):
                    MaskManager.create_rectangular(10, 10, normalized=True, **kwargs)
        with self.assertRaises(MaskError):
            MaskManager.create_rectangular(
                10, 10, 0.0, 0.0, 0.5, 0.5, normalized="yes"  # type: ignore[arg-type]
            )
        with self.assertRaises(MaskError):
            MaskManager.create_rectangular(100, 80, 10.5, 0, 50, 40)

    def test_normalized_linear_gradient_matches_pixel_coordinates(self) -> None:
        normalized = MaskManager.create_linear_gradient(
            100,
            80,
            (0.0, 0.0),
            (0.0, 0.5),
            normalized=True,
        )
        pixel = MaskManager.create_linear_gradient(100, 80, (0.0, 0.0), (0.0, 40.0))
        np.testing.assert_allclose(normalized.weights, pixel.weights, atol=1e-6)
        self.assertAlmostEqual(float(normalized.weights[0, 20]), 0.0, places=6)
        self.assertAlmostEqual(float(normalized.weights[-1, 20]), 1.0, places=5)

        horizontal = MaskManager.create_linear_gradient(
            50,
            20,
            (0.0, 0.5),
            (1.0, 0.5),
            normalized=True,
        )
        self.assertAlmostEqual(float(horizontal.weights[10, 0]), 0.0, places=6)
        self.assertAlmostEqual(float(horizontal.weights[10, -1]), 1.0, places=6)

        for start, end in (
            ((-0.1, 0.0), (1.0, 1.0)),
            ((0.0, 0.0), (1.2, 1.0)),
            ((0.5, 0.5), (0.5, 0.5)),
        ):
            with self.subTest(start=start, end=end):
                with self.assertRaises(MaskError):
                    MaskManager.create_linear_gradient(
                        20, 20, start, end, normalized=True
                    )

    def test_normalized_radial_gradient_uses_short_side_fraction(self) -> None:
        normalized = MaskManager.create_radial_gradient(
            100, 80, (0.5, 0.5), 0.25, normalized=True
        )
        pixel = MaskManager.create_radial_gradient(100, 80, (50.0, 40.0), 20.0)
        np.testing.assert_allclose(normalized.weights, pixel.weights, atol=1e-6)
        self.assertAlmostEqual(float(normalized.weights[40, 50]), 1.0, places=6)
        self.assertLess(float(normalized.weights[0, 0]), 0.01)

        with self.assertRaises(MaskError):
            MaskManager.create_radial_gradient(20, 20, (1.2, 0.5), 0.2, normalized=True)
        with self.assertRaises(MaskError):
            MaskManager.create_radial_gradient(20, 20, (0.5, 0.5), 0.0, normalized=True)

    def test_normalized_polygon_matches_pixel_coordinates(self) -> None:
        normalized = MaskManager.create_polygon(
            100,
            100,
            [(0.2, 0.2), (0.8, 0.2), (0.8, 0.7), (0.2, 0.7)],
            name="poly",
            normalized=True,
        )
        pixel = MaskManager.create_polygon(
            100,
            100,
            [(20.0, 20.0), (80.0, 20.0), (80.0, 70.0), (20.0, 70.0)],
            name="poly",
        )
        np.testing.assert_allclose(normalized.weights, pixel.weights, atol=1e-6)
        self.assertAlmostEqual(float(normalized.weights[50, 50]), 1.0, places=5)
        self.assertAlmostEqual(float(normalized.weights[5, 5]), 0.0, places=5)

        for points in (
            [(-0.1, 0.0), (1.0, 0.0), (0.5, 1.0)],
            [(0.0, 0.0), (1.1, 0.0), (0.5, 1.0)],
        ):
            with self.subTest(points=points):
                with self.assertRaises(MaskError):
                    MaskManager.create_polygon(20, 20, points, normalized=True)

    def test_normalized_brush_uses_relative_points_and_short_side_radius(self) -> None:
        normalized = MaskManager.create_brush(
            100,
            80,
            BrushStroke([(0.1, 0.2), (0.5, 0.5)], radius=0.05),
            normalized=True,
        )
        pixel = MaskManager.create_brush(
            100,
            80,
            BrushStroke([(10.0, 16.0), (50.0, 40.0)], radius=4.0),
        )
        np.testing.assert_allclose(normalized.weights, pixel.weights, atol=1e-6)
        self.assertAlmostEqual(float(normalized.weights[16, 10]), 1.0, places=5)
        self.assertAlmostEqual(float(normalized.weights[40, 50]), 1.0, places=5)

        with self.assertRaises(MaskError):
            MaskManager.create_brush(
                20, 20, BrushStroke([(1.2, 0.5)], radius=0.1), normalized=True
            )
        with self.assertRaises(MaskError):
            MaskManager.create_brush(
                20, 20, BrushStroke([(0.5, 0.5)], radius=0.0), normalized=True
            )

    def test_normalized_masks_map_preview_to_full_resolution_without_shifting(self) -> None:
        preview = MaskManager.create_brush(
            1024,
            768,
            BrushStroke([(0.25, 0.4), (0.75, 0.6)], radius=0.08),
            feather=2.0,
            normalized=True,
        )
        full = MaskManager.create_brush(
            4000,
            3000,
            BrushStroke([(0.25, 0.4), (0.75, 0.6)], radius=0.08),
            feather=2.0,
            normalized=True,
        )
        self.assertAlmostEqual(float(preview.weights.mean()), float(full.weights.mean()), delta=0.01)
        for x_norm, y_norm in ((0.25, 0.4), (0.5, 0.5), (0.75, 0.6)):
            preview_value = float(preview.weights[int(y_norm * 768), int(x_norm * 1024)])
            full_value = float(full.weights[int(y_norm * 3000), int(x_norm * 4000)])
            self.assertGreater(preview_value, 0.5)
            self.assertGreater(full_value, 0.5)

        resized_back = MaskManager.resize(full, 1024, 768)
        self.assertEqual((resized_back.width, resized_back.height), (1024, 768))
        self.assertGreater(float(resized_back.weights[384, 512]), 0.5)
        self.assertAlmostEqual(
            float(resized_back.weights.mean()), float(preview.weights.mean()), delta=0.01
        )

    def test_resize_mask_validates_and_preserves_shape(self) -> None:
        mask = MaskManager.create_rectangular(100, 80, 20, 10, 60, 50, name="box")
        down = MaskManager.resize(mask, 50, 40)
        self.assertEqual((down.width, down.height, down.name), (50, 40, "box"))
        self.assertAlmostEqual(float(down.weights.mean()), 0.2, places=2)
        self.assertAlmostEqual(float(down.weights[15, 20]), 1.0, places=4)
        self.assertAlmostEqual(float(down.weights[0, 0]), 0.0, places=4)

        same = MaskManager.resize(mask, 100, 80)
        self.assertEqual(same, mask)
        up = MaskManager.resize(down, 100, 80)
        self.assertAlmostEqual(float(up.weights.mean()), 0.2, places=2)

        with self.assertRaises(TypeError):
            MaskManager.resize("not a mask", 10, 10)  # type: ignore[arg-type]
        with self.assertRaises(MaskError):
            MaskManager.resize(mask, 0, 10)
        with self.assertRaises(MaskError):
            MaskManager.resize(mask, 10, -1)


def _counting_apply(original, calls: dict[str, int], key: str):
    def wrapper(self, pixels):
        calls[key] = calls.get(key, 0) + 1
        return original(self, pixels)

    return wrapper


class ProxyPreviewSessionTests(unittest.TestCase):
    def test_preview_proxy_is_1024px_long_edge_without_upscaling_or_mutating_original(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pixels = np.linspace(0.0, 1.0, 1400 * 1050 * 3, dtype=np.float32).reshape(
                1050, 1400, 3
            )
            source = root / "large.png"
            save_image(ImageData(pixels=pixels), source)
            original_bytes = source.read_bytes()
            editor = Editor(load_image(source))
            session = ProxyPreviewSession(editor)

            self.assertEqual((session.preview_width, session.preview_height), (1024, 768))
            self.assertEqual(session.proxy_original.width, 1024)
            self.assertEqual(session.proxy_original.height, 768)
            self.assertEqual((session.original.width, session.original.height), (1400, 1050))
            self.assertLessEqual(max(session.preview_width, session.preview_height), 1024)
            self.assertFalse(session.preview_original.pixels.flags.writeable)
            self.assertIsNone(session.preview_original.source_path)
            self.assertAlmostEqual(session.scale, 1024 / 1400, places=6)
            self.assertEqual(source.read_bytes(), original_bytes)

            result = session.preview_nodes()
            self.assertEqual((result.width, result.height), (1024, 768))
            self.assertFalse(result.pixels.flags.writeable)

            small = Editor(make_image(np.linspace(0, 1, 60 * 80 * 3, dtype=np.float32).reshape(60, 80, 3)))
            small_session = ProxyPreviewSession(small)
            self.assertEqual((small_session.preview_width, small_session.preview_height), (80, 60))
            np.testing.assert_allclose(
                small_session.preview_original.pixels, small.original.pixels, atol=0.0
            )

            custom = ProxyPreviewSession(editor, max_edge=512)
            self.assertEqual(max(custom.preview_width, custom.preview_height), 512)

    def test_prefix_cache_reuses_unchanged_nodes_and_matches_fresh_render(self) -> None:
        image = make_image(
            np.linspace(0.0, 1.0, 150 * 200 * 3, dtype=np.float32).reshape(150, 200, 3)
        )
        editor = Editor(image)
        exposure_id = editor.add_adjustment(ExposureAdjustment(0.2))
        contrast_id = editor.add_adjustment(ContrastAdjustment(0.15))
        saturation_id = editor.add_adjustment(SaturationAdjustment(0.12))
        nodes = editor.nodes
        session = ProxyPreviewSession(editor)

        calls: dict[str, int] = {}
        with (
            mock.patch.object(
                ExposureAdjustment,
                "apply",
                _counting_apply(ExposureAdjustment.apply, calls, "exposure"),
            ),
            mock.patch.object(
                ContrastAdjustment,
                "apply",
                _counting_apply(ContrastAdjustment.apply, calls, "contrast"),
            ),
            mock.patch.object(
                SaturationAdjustment,
                "apply",
                _counting_apply(SaturationAdjustment.apply, calls, "saturation"),
            ),
        ):
            first = session.preview_nodes()
            self.assertEqual(calls, {"exposure": 1, "contrast": 1, "saturation": 1})
            self.assertEqual(session.last_recomputed_nodes, 3)
            self.assertEqual(session.last_cache_hits, 0)

            second = session.preview_nodes(nodes)
            self.assertEqual(calls, {"exposure": 1, "contrast": 1, "saturation": 1})
            self.assertEqual(session.last_recomputed_nodes, 0)
            self.assertEqual(session.last_cache_hits, 3)
            np.testing.assert_array_equal(first.pixels, second.pixels)

            change_last = nodes[:-1] + (
                AdjustmentNode(
                    id=saturation_id,
                    adjustment=SaturationAdjustment(0.4),
                    enabled=True,
                    mask=None,
                    group=None,
                ),
            )
            changed_last = session.preview_nodes(change_last)
            self.assertEqual(calls, {"exposure": 1, "contrast": 1, "saturation": 2})
            self.assertEqual(session.last_recomputed_nodes, 1)
            self.assertEqual(session.last_cache_hits, 2)
            fresh_last = ProxyPreviewSession(editor).preview_nodes(change_last)
            np.testing.assert_allclose(changed_last.pixels, fresh_last.pixels, atol=1e-6)

            baseline_middle = dict(calls)
            change_middle = (
                nodes[0],
                AdjustmentNode(
                    id=contrast_id,
                    adjustment=ContrastAdjustment(0.35),
                    enabled=True,
                    mask=None,
                    group=None,
                ),
                nodes[2],
            )
            changed_middle = session.preview_nodes(change_middle)
            self.assertEqual(
                calls,
                {
                    "exposure": baseline_middle["exposure"],
                    "contrast": baseline_middle["contrast"] + 1,
                    "saturation": baseline_middle["saturation"] + 1,
                },
            )
            self.assertEqual(session.last_recomputed_nodes, 2)
            self.assertEqual(session.last_cache_hits, 1)
            fresh_middle = ProxyPreviewSession(editor).preview_nodes(change_middle)
            np.testing.assert_allclose(changed_middle.pixels, fresh_middle.pixels, atol=1e-6)

        self.assertEqual(editor.nodes[2].adjustment, SaturationAdjustment(0.12))
        self.assertNotEqual(exposure_id, contrast_id)

    def test_preview_resizes_full_size_masks_and_matches_pipeline_render(self) -> None:
        pixels = np.linspace(0.0, 1.0, 240 * 320 * 3, dtype=np.float32).reshape(240, 320, 3)
        editor = Editor(ImageData(pixels=pixels))
        mask = MaskManager.create_radial_gradient(
            320, 240, (0.5, 0.5), 0.35, name="radial", normalized=True
        )
        node_id = editor.add_adjustment(ExposureAdjustment(0.4), mask=mask)
        session = ProxyPreviewSession(editor)
        preview = session.preview_nodes()
        preview_mask = MaskManager.resize(mask, session.preview_width, session.preview_height)
        expected = Pipeline(
            (
                AdjustmentNode(
                    id=node_id,
                    adjustment=ExposureAdjustment(0.4),
                    enabled=True,
                    mask=preview_mask,
                    group=None,
                ),
            )
        ).render(session.preview_original)
        np.testing.assert_allclose(preview.pixels, expected.pixels, atol=1e-6)

        bad_mask = Mask(weights=np.ones((10, 10), dtype=np.float32))
        bad_node = AdjustmentNode(
            id="bad-mask", adjustment=ExposureAdjustment(0.1), mask=bad_mask
        )
        with self.assertRaises(PipelineError):
            session.preview_nodes((bad_node,))

    def test_preview_adjustment_is_transient_and_commit_writes_history_audit_once(self) -> None:
        editor = Editor(make_image())
        node_id = editor.add_adjustment(ExposureAdjustment(0.2))
        session = ProxyPreviewSession(editor)
        history_before = len(editor.history_entries)
        audit_before = len(editor.audit_entries)

        previews = []
        for value in (0.3, 0.5, 0.7, 0.9):
            rendered = session.preview_adjustment(node_id, ExposureAdjustment(value))
            previews.append(rendered)
            self.assertEqual(len(editor.history_entries), history_before)
            self.assertEqual(len(editor.audit_entries), audit_before)
            self.assertEqual(editor.nodes[0].adjustment, ExposureAdjustment(0.2))
            self.assertIsNotNone(session.pending)
        self.assertGreater(
            float(np.mean(np.abs(previews[-1].pixels - previews[0].pixels))), 1e-4
        )

        modified_nodes = (
            AdjustmentNode(
                id=node_id,
                adjustment=ExposureAdjustment(0.9),
                enabled=True,
                mask=None,
                group=None,
            ),
        )
        session.preview_nodes(modified_nodes)
        self.assertEqual(len(editor.history_entries), history_before)
        self.assertEqual(len(editor.audit_entries), audit_before)

        committed = session.commit()
        self.assertEqual(committed, node_id)
        self.assertEqual(len(editor.history_entries), history_before + 1)
        self.assertEqual(len(editor.audit_entries), audit_before + 1)
        self.assertEqual(editor.nodes[0].adjustment, ExposureAdjustment(0.9))
        self.assertIsNone(session.pending)
        self.assertIsNone(session.commit())
        self.assertEqual(len(editor.history_entries), history_before + 1)
        self.assertEqual(len(editor.audit_entries), audit_before + 1)

        transient_add = session.preview_adjustment(ContrastAdjustment(0.25))
        self.assertEqual(transient_add.width, session.preview_width)
        self.assertEqual(len(editor.nodes), 1)
        self.assertEqual(len(editor.history_entries), history_before + 1)
        new_id = session.commit()
        self.assertIsNotNone(new_id)
        self.assertEqual(len(editor.nodes), 2)
        self.assertEqual(len(editor.history_entries), history_before + 2)
        self.assertEqual(len(editor.audit_entries), audit_before + 2)

    def test_export_renders_full_size_original_never_preview_and_blocks_overwrite(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            pixels = np.linspace(0.0, 1.0, 1050 * 1400 * 3, dtype=np.float32).reshape(
                1050, 1400, 3
            )
            source = root / "input.png"
            save_image(ImageData(pixels=pixels), source)
            source_bytes = source.read_bytes()
            editor = Editor(load_image(source))
            editor.add_adjustment(ExposureAdjustment(0.25))
            session = ProxyPreviewSession(editor)
            self.assertEqual((session.preview_width, session.preview_height), (1024, 768))

            output8 = root / "out8.png"
            session.export(output8, bit_depth=8)
            loaded8 = load_image(output8)
            self.assertEqual((loaded8.width, loaded8.height), (1400, 1050))
            self.assertEqual(cv2.imread(str(output8), cv2.IMREAD_UNCHANGED).dtype, np.uint8)

            output16 = root / "out16.png"
            session.export(output16, bit_depth=16)
            raw16 = cv2.imread(str(output16), cv2.IMREAD_UNCHANGED)
            self.assertEqual(raw16.dtype, np.uint16)
            self.assertEqual((raw16.shape[1], raw16.shape[0]), (1400, 1050))

            rendered_full = session.render_full()
            self.assertEqual((rendered_full.width, rendered_full.height), (1400, 1050))

            with self.assertRaises(SourceOverwriteError):
                session.export(source)
            self.assertEqual(source.read_bytes(), source_bytes)


if __name__ == "__main__":
    unittest.main()
