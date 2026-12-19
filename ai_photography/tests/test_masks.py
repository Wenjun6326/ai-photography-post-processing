"""蒙版数据结构、MaskManager 与预留 MaskProvider 接口的测试。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

from ai_photography import (
    BrushStroke,
    Mask,
    MaskDimensionError,
    MaskError,
    MaskIOError,
    MaskManager,
    MaskProvider,
    MaskSubject,
)
from ai_photography.tests._helpers import make_image, write_image


class MaskDataTests(unittest.TestCase):
    def test_constructor_copies_freezes_and_summarizes(self) -> None:
        weights = np.array([[0.0, 0.5], [1.0, 0.25]], dtype=np.float32)
        mask = Mask(weights=weights, name="测试蒙版")

        self.assertEqual((mask.width, mask.height), (2, 2))
        self.assertEqual(mask.weights.dtype, np.float32)
        self.assertFalse(mask.weights.flags.writeable)
        self.assertEqual(
            mask.summary(),
            {"name": "测试蒙版", "width": 2, "height": 2, "coverage": 0.4375},
        )

        weights[:] = 0.0
        self.assertEqual(float(mask.weights[0, 1]), 0.5)
        with self.assertRaises(ValueError):
            mask.weights[0, 0] = 0.8

    def test_rejects_invalid_weights_and_name(self) -> None:
        invalid = [
            np.zeros((4,), dtype=np.float32),
            np.zeros((2, 2, 1), dtype=np.float32),
            np.zeros((0, 4), dtype=np.float32),
            np.full((2, 2), -0.01, dtype=np.float32),
            np.full((2, 2), 1.01, dtype=np.float32),
            np.full((2, 2), np.nan, dtype=np.float32),
            np.full((2, 2), np.inf, dtype=np.float32),
        ]
        for weights in invalid:
            with self.subTest(shape=weights.shape):
                with self.assertRaises(ValueError):
                    Mask(weights=weights)
        with self.assertRaises(TypeError):
            Mask(weights=np.zeros((2, 2), dtype=np.float32), name=123)  # type: ignore[arg-type]

    def test_equality_compares_name_and_weights(self) -> None:
        weights = np.full((2, 2), 0.5, dtype=np.float32)
        first = Mask(weights=weights, name="a")
        same = Mask(weights=weights.copy(), name="a")
        different_name = Mask(weights=weights.copy(), name="b")
        different_weights = Mask(weights=np.full((2, 2), 0.6, dtype=np.float32), name="a")
        self.assertEqual(first, same)
        self.assertNotEqual(first, different_name)
        self.assertNotEqual(first, different_weights)
        self.assertNotEqual(first, "not a mask")


class MaskCreationTests(unittest.TestCase):
    def test_rectangular_mask(self) -> None:
        mask = MaskManager.create_rectangular(10, 8, 2, 1, 6, 5, name="rect")
        self.assertEqual((mask.width, mask.height, mask.name), (10, 8, "rect"))
        self.assertEqual(float(mask.weights[1, 2]), 1.0)
        self.assertEqual(float(mask.weights[4, 5]), 1.0)
        self.assertEqual(float(mask.weights[0, 2]), 0.0)  # 上边界外
        self.assertEqual(float(mask.weights[1, 6]), 0.0)  # 右边界外（right 不含）
        self.assertEqual(float(mask.weights[5, 2]), 0.0)  # 下边界外（bottom 不含）
        self.assertAlmostEqual(float(mask.weights.mean()), 16 / 80, places=6)

    def test_rectangular_mask_feather_softens_edges(self) -> None:
        hard = MaskManager.create_rectangular(24, 24, 6, 6, 18, 18)
        soft = MaskManager.create_rectangular(24, 24, 6, 6, 18, 18, feather=2.0)
        self.assertAlmostEqual(float(hard.weights[6, 6]), 1.0)
        self.assertGreater(float(soft.weights[6, 6]), 0.0)
        self.assertLess(float(soft.weights[6, 6]), 1.0)
        # 原来完全在区域外的邻近像素被羽化出部分权重
        self.assertGreater(float(soft.weights[5, 12]), 0.0)
        self.assertLess(float(soft.weights[5, 12]), 1.0)
        self.assertGreater(float(soft.weights[12, 12]), 0.95)
        self.assertTrue(np.all(soft.weights <= 1.0) and np.all(soft.weights >= 0.0))

    def test_rectangular_validation(self) -> None:
        invalid_calls = [
            dict(width=0, height=5, left=0, top=0, right=1, bottom=1),
            dict(width=10, height=5, left=2, top=0, right=2, bottom=1),
            dict(width=10, height=5, left=0, top=0, right=11, bottom=1),
            dict(width=10, height=5, left=-1, top=0, right=5, bottom=1),
            dict(width=10, height=5, left=0, top=0, right=5.5, bottom=1),
            dict(width=10, height=5, left=0, top=0, right=5, bottom=1, feather=-1.0),
            dict(width=10, height=5, left=0, top=0, right=5, bottom=1, feather=float("nan")),
            dict(width=True, height=5, left=0, top=0, right=1, bottom=1),
        ]
        for kwargs in invalid_calls:
            with self.subTest(**kwargs):
                with self.assertRaises(MaskError):
                    MaskManager.create_rectangular(**kwargs)  # type: ignore[arg-type]

    def test_linear_gradient_mask(self) -> None:
        mask = MaskManager.create_linear_gradient(12, 11, (0, 0), (0, 10), name="vertical")
        column = mask.weights[:, 5]
        self.assertAlmostEqual(float(column[0]), 0.0, places=6)
        self.assertAlmostEqual(float(column[5]), 0.5, places=5)
        self.assertAlmostEqual(float(column[10]), 1.0, places=6)
        self.assertTrue(np.all(np.diff(column) >= 0.0))
        np.testing.assert_allclose(mask.weights[:, 0], mask.weights[:, 11], atol=1e-6)

        # 投影在线段两端之外时，权重分别保持 0 和 1
        padded = MaskManager.create_linear_gradient(10, 10, (3, 2), (3, 8))
        self.assertAlmostEqual(float(padded.weights[0, 5]), 0.0, places=6)
        self.assertAlmostEqual(float(padded.weights[9, 5]), 1.0, places=6)
        self.assertAlmostEqual(float(padded.weights[5, 5]), 0.5, places=6)

        # 水平渐变
        horizontal = MaskManager.create_linear_gradient(11, 4, (0, 0), (10, 0))
        self.assertAlmostEqual(float(horizontal.weights[2, 5]), 0.5, places=5)
        self.assertAlmostEqual(float(horizontal.weights[2, 0]), 0.0, places=6)
        self.assertAlmostEqual(float(horizontal.weights[2, 10]), 1.0, places=6)

        for args in (
            (0, 5, (0, 0), (0, 1)),
            (5, 5, (0, 0), (0, 0)),
            (5, 5, (0, 0), (0, float("nan"))),
            (5, 5, (0,), (0, 1)),
        ):
            with self.subTest(args=args):
                with self.assertRaises(MaskError):
                    MaskManager.create_linear_gradient(*args)  # type: ignore[arg-type]

    def test_radial_gradient_mask(self) -> None:
        mask = MaskManager.create_radial_gradient(21, 21, (10, 10), 10, name="glow")
        self.assertAlmostEqual(float(mask.weights[10, 10]), 1.0, places=6)
        # 距离中心 5 像素：t=0.5，平滑阶跃后权重为 0.5
        self.assertAlmostEqual(float(mask.weights[10, 15]), 0.5, places=5)
        self.assertAlmostEqual(float(mask.weights[10, 20]), 0.0, places=6)
        self.assertAlmostEqual(float(mask.weights[0, 0]), 0.0, places=6)
        self.assertTrue(np.all(np.diff(mask.weights[10, 10:]) <= 1e-6))

        for kwargs in (
            dict(center=(1, 1), radius=0.0),
            dict(center=(1, 1), radius=-2.0),
            dict(center=(1,), radius=2.0),
            dict(center=(1, float("inf")), radius=2.0),
        ):
            with self.subTest(**kwargs):
                with self.assertRaises(MaskError):
                    MaskManager.create_radial_gradient(10, 10, **kwargs)  # type: ignore[arg-type]

    def test_polygon_mask(self) -> None:
        mask = MaskManager.create_polygon(
            24, 20, [(2, 2), (21, 2), (21, 17), (2, 17)], name="poly"
        )
        self.assertEqual(float(mask.weights[10, 10]), 1.0)
        self.assertEqual(float(mask.weights[0, 0]), 0.0)
        self.assertEqual(float(mask.weights[18, 22]), 0.0)

        soft = MaskManager.create_polygon(
            24, 20, [(2, 2), (21, 2), (21, 17), (2, 17)], feather=1.5
        )
        self.assertGreater(float(soft.weights[10, 10]), 0.95)
        self.assertGreater(float(soft.weights[2, 2]), 0.0)
        self.assertLess(float(soft.weights[2, 2]), 1.0)

        invalid_polygons = [
            [],
            [(0, 0), (1, 1)],
            [(-1, 0), (2, 2), (3, 3)],
            [(0, 0), (24.1, 2), (3, 3)],
            [(0, 0), (2, float("nan")), (3, 3)],
        ]
        for points in invalid_polygons:
            with self.subTest(points=points):
                with self.assertRaises(MaskError):
                    MaskManager.create_polygon(24, 20, points)  # type: ignore[arg-type]
        with self.assertRaises(MaskError):
            MaskManager.create_polygon(24, 20, [(0, 0), (2, 2), (3, 3)], feather=-0.5)

    def test_brush_mask(self) -> None:
        stroke = BrushStroke(points=[(10, 10), (10.4, 10.2)], radius=3.0)
        self.assertEqual(stroke.points, ((10.0, 10.0), (10.4, 10.2)))
        self.assertEqual(stroke.radius, 3.0)

        single = MaskManager.create_brush(30, 24, stroke, name="dot")
        self.assertEqual(float(single.weights[10, 10]), 1.0)
        self.assertEqual(float(single.weights[2, 2]), 0.0)
        self.assertGreater(float(single.weights[12, 10]), 0.0)
        self.assertEqual(float(single.weights[20, 25]), 0.0)

        line = BrushStroke([(5, 12), (24, 12)], radius=2.0)
        drawn = MaskManager.create_brush(30, 24, line)
        self.assertEqual(float(drawn.weights[12, 15]), 1.0)
        self.assertEqual(float(drawn.weights[4, 15]), 0.0)
        self.assertEqual(float(drawn.weights[20, 15]), 0.0)

        union = MaskManager.create_brush(
            30, 24, [BrushStroke([(5, 5)], radius=2), BrushStroke([(24, 18)], radius=2)]
        )
        self.assertEqual(float(union.weights[5, 5]), 1.0)
        self.assertEqual(float(union.weights[18, 24]), 1.0)
        self.assertEqual(float(union.weights[12, 15]), 0.0)

        soft = MaskManager.create_brush(30, 24, line, feather=1.5)
        # 4 像素宽的细线经过 1.5 像素高斯羽化后中心权重会下降但仍保持较高值
        self.assertGreater(float(soft.weights[12, 15]), 0.85)
        self.assertGreater(float(soft.weights[9, 15]), 0.0)

        with self.assertRaises(MaskError):
            BrushStroke([], radius=2)
        with self.assertRaises(MaskError):
            BrushStroke([(1, 1)], radius=0)
        with self.assertRaises(MaskError):
            BrushStroke([(1, float("nan"))], radius=2)
        for strokes in (
            [],
            "not strokes",
            [object()],
        ):
            with self.subTest(strokes=strokes):
                with self.assertRaises(MaskError):
                    MaskManager.create_brush(30, 24, strokes)  # type: ignore[arg-type]
        with self.assertRaises(MaskError):
            MaskManager.create_brush(30, 24, BrushStroke([(30, 5)], radius=2))
        with self.assertRaises(MaskError):
            MaskManager.create_brush(30, 24, BrushStroke([(5, 5)], radius=2), feather=-1.0)

    def test_mask_manager_methods_are_usable_without_instance_state(self) -> None:
        manager = MaskManager()
        mask = manager.create_rectangular(4, 4, 0, 0, 2, 2)
        self.assertIsInstance(mask, Mask)


class _StubProvider:
    """测试用的伪提供器：不运行任何模型，只返回固定权重。"""

    def __init__(self, mode: str = "ok") -> None:
        self.mode = mode
        self.calls: list[tuple[int, int, MaskSubject]] = []

    def predict(self, image, subject: MaskSubject) -> Mask:
        self.calls.append((image.width, image.height, subject))
        if self.mode == "ok":
            return Mask(
                weights=np.full((image.height, image.width), 0.25, dtype=np.float32),
                name=f"provider-{subject.value}",
            )
        if self.mode == "wrong_size":
            return Mask(weights=np.zeros((image.height, image.width + 1), dtype=np.float32))
        return "not a mask"  # type: ignore[return-value]


class MaskProviderTests(unittest.TestCase):
    def test_subject_categories_are_reserved(self) -> None:
        self.assertEqual(
            {subject.value for subject in MaskSubject},
            {
                "person",
                "sky",
                "building",
                "plant",
                "foreground",
                "background",
                "subject",
                "defined_region",
            },
        )
        self.assertTrue(issubclass(MaskSubject, str))

    def test_from_provider_adapts_and_validates(self) -> None:
        image = make_image()
        provider = _StubProvider()
        self.assertIsInstance(provider, MaskProvider)  # 运行时协议检查

        mask = MaskManager.from_provider(image, provider, MaskSubject.SKY)

        self.assertEqual(provider.calls, [(image.width, image.height, MaskSubject.SKY)])
        self.assertEqual(mask.name, "provider-sky")
        self.assertEqual((mask.width, mask.height), (image.width, image.height))
        self.assertTrue(np.allclose(mask.weights, 0.25))

        renamed = MaskManager.from_provider(image, provider, MaskSubject.SUBJECT, name="我的主体")
        self.assertEqual(renamed.name, "我的主体")
        self.assertEqual(provider.calls[-1][2], MaskSubject.SUBJECT)

    def test_from_provider_rejects_bad_inputs_and_outputs(self) -> None:
        image = make_image()
        with self.assertRaises(TypeError):
            MaskManager.from_provider("not an image", _StubProvider(), MaskSubject.SKY)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            MaskManager.from_provider(image, _StubProvider(), "sky")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            MaskManager.from_provider(image, object(), MaskSubject.SKY)  # type: ignore[arg-type]
        with self.assertRaises(MaskError):
            MaskManager.from_provider(image, _StubProvider("bad_type"), MaskSubject.SKY)
        with self.assertRaises(MaskDimensionError):
            MaskManager.from_provider(image, _StubProvider("wrong_size"), MaskSubject.SKY)


class MaskIOTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.addCleanup(self._temporary.cleanup)

    def test_save_load_round_trip_png_and_tiff_preserve_16_bit_precision(self) -> None:
        weights = np.array(
            [[0.0, 0.1234, 0.5], [0.7777, 0.999, 1.0]], dtype=np.float32
        )
        mask = Mask(weights=weights, name="原始名称")
        for suffix in (".png", ".tiff"):
            with self.subTest(suffix=suffix):
                target = self.root / f"nested_{suffix.lstrip('.')}" / f"my_mask{suffix}"
                written = MaskManager.save(mask, target)
                self.assertEqual(written, target)
                self.assertTrue(target.is_file())
                loaded = MaskManager.load(target)
                self.assertEqual(loaded.name, "my_mask")
                self.assertEqual((loaded.width, loaded.height), (3, 2))
                # 16 位保存精度约 1/65535，远好于 8 位的 1/255
                np.testing.assert_allclose(loaded.weights, mask.weights, atol=1e-4)
                self.assertEqual(
                    [entry.name for entry in target.parent.iterdir()], [target.name]
                )

    def test_load_colored_or_rgba_image_as_luminance_mask(self) -> None:
        rgb = np.zeros((4, 6, 3), dtype=np.uint8)
        rgb[:, :3] = 255  # OpenCV BGR 白色区域
        path = self.root / "colored_mask.png"
        write_image(path, rgb)
        loaded = MaskManager.load(path)
        self.assertEqual((loaded.width, loaded.height), (6, 4))
        self.assertTrue(np.allclose(loaded.weights[:, :3], 1.0))
        self.assertTrue(np.allclose(loaded.weights[:, 3:], 0.0))

        bgra = np.zeros((3, 4, 4), dtype=np.uint8)
        bgra[:, :, :3] = 255
        bgra[:, :, 3] = 0  # alpha 被忽略
        rgba_path = self.root / "rgba_mask.png"
        write_image(rgba_path, bgra)
        rgba_loaded = MaskManager.load(rgba_path)
        self.assertTrue(np.allclose(rgba_loaded.weights, 1.0))

    def test_save_errors(self) -> None:
        mask = Mask(weights=np.full((4, 4), 0.5, dtype=np.float32))
        with self.assertRaises(TypeError):
            MaskManager.save("not a mask", self.root / "x.png")  # type: ignore[arg-type]
        with self.assertRaises(MaskIOError):
            MaskManager.save(mask, self.root / "mask.jpg")
        with self.assertRaises(MaskIOError):
            MaskManager.save(mask, self.root / "mask.webp")
        directory_target = self.root / "folder.png"
        directory_target.mkdir()
        with self.assertRaises(MaskIOError):
            MaskManager.save(mask, directory_target)
        self.assertFalse((self.root / "mask.jpg").exists())

    def test_load_errors(self) -> None:
        with self.assertRaises(MaskIOError):
            MaskManager.load(self.root / "missing.png")
        text = self.root / "mask.txt"
        text.write_text("x", encoding="utf-8")
        with self.assertRaises(MaskIOError):
            MaskManager.load(text)
        empty = self.root / "empty.png"
        empty.write_bytes(b"")
        with self.assertRaises(MaskIOError):
            MaskManager.load(empty)
        corrupt = self.root / "corrupt.png"
        corrupt.write_bytes(b"not a real png")
        with self.assertRaises(MaskIOError):
            MaskManager.load(corrupt)
        directory = self.root / "folder.png"
        directory.mkdir()
        with self.assertRaises(MaskIOError):
            MaskManager.load(directory)


if __name__ == "__main__":
    unittest.main()
