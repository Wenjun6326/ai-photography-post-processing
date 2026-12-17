"""图像容器与读写测试。"""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

import numpy as np

from ai_photography import (
    ImageData,
    ImageLoadError,
    ImageSaveError,
    SourceOverwriteError,
    UnsupportedImageFormatError,
    load_image,
    save_image,
)
from ai_photography.tests._helpers import gradient_pixels, make_image, rgb_to_bgr_uint8, write_image


class ImageDataTests(unittest.TestCase):
    def test_constructor_copies_and_freezes_arrays(self) -> None:
        pixels = gradient_pixels()
        alpha = np.full((pixels.shape[0], pixels.shape[1]), 0.5, dtype=np.float32)
        image = ImageData(pixels=pixels, alpha=alpha)

        self.assertFalse(image.pixels.flags.writeable)
        self.assertFalse(image.alpha.flags.writeable)
        self.assertEqual(image.pixels.dtype, np.float32)

        # 修改外部数组不会影响 ImageData
        pixels[:] = 0.0
        alpha[:] = 0.0
        self.assertGreater(float(image.pixels.max()), 0.0)
        self.assertEqual(float(image.alpha[0, 0]), 0.5)

        with self.assertRaises(ValueError):
            image.pixels[0, 0, 0] = 0.5
        with self.assertRaises(ValueError):
            image.alpha[0, 0] = 1.0

    def test_rejects_invalid_pixels(self) -> None:
        invalid_arrays = [
            np.zeros((4, 4), dtype=np.float32),
            np.zeros((4, 4, 4), dtype=np.float32),
            np.zeros((0, 4, 3), dtype=np.float32),
            np.full((4, 4, 3), 1.01, dtype=np.float32),
            np.full((4, 4, 3), -0.01, dtype=np.float32),
            np.full((4, 4, 3), np.nan, dtype=np.float32),
            np.full((4, 4, 3), np.inf, dtype=np.float32),
        ]
        for array in invalid_arrays:
            with self.subTest(shape=array.shape, value=str(array.flat[0]) if array.size else "empty"):
                with self.assertRaises(ValueError):
                    ImageData(pixels=array)

    def test_rejects_invalid_alpha(self) -> None:
        pixels = gradient_pixels(6, 8)
        bad_alphas = [
            np.zeros((6, 7), dtype=np.float32),
            np.full((6, 8), 1.5, dtype=np.float32),
            np.full((6, 8), -0.1, dtype=np.float32),
            np.full((6, 8), np.nan, dtype=np.float32),
        ]
        for alpha in bad_alphas:
            with self.subTest(alpha_shape=alpha.shape):
                with self.assertRaises(ValueError):
                    ImageData(pixels=pixels, alpha=alpha)

    def test_properties_and_summary(self) -> None:
        pixels = gradient_pixels(10, 20)
        alpha = np.ones((10, 20), dtype=np.float32)
        image = ImageData(
            pixels=pixels,
            alpha=alpha,
            source_path="C:/photos/example.png",
            source_format="png",
            source_dtype="uint8",
        )
        self.assertEqual(image.width, 20)
        self.assertEqual(image.height, 10)
        self.assertTrue(image.has_alpha)
        summary = image.summary()
        self.assertEqual(
            summary,
            {
                "width": 20,
                "height": 10,
                "channels": 3,
                "has_alpha": True,
                "source_path": "C:/photos/example.png",
                "source_format": "png",
                "source_dtype": "uint8",
            },
        )
        with self.assertRaises(TypeError):
            ImageData(pixels=pixels, source_path=123)  # type: ignore[arg-type]


class ImageIOTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.addCleanup(self._temporary.cleanup)

    def test_load_jpeg_preserves_rgb_channel_order_and_metadata(self) -> None:
        source = self.root / "input.jpeg"
        # 纯色方便检查 BGR -> RGB 通道顺序
        pixels = np.zeros((12, 18, 3), dtype=np.float32)
        pixels[:, :] = (200 / 255.0, 100 / 255.0, 50 / 255.0)
        write_image(source, rgb_to_bgr_uint8(pixels))

        image = load_image(source)

        self.assertEqual((image.width, image.height), (18, 12))
        self.assertEqual(image.source_format, "jpeg")
        self.assertEqual(image.source_dtype, "uint8")
        self.assertEqual(image.source_path, str(source.resolve()))
        self.assertFalse(image.has_alpha)
        self.assertFalse(image.pixels.flags.writeable)
        expected = np.array([200, 100, 50], dtype=np.float32) / 255.0
        np.testing.assert_allclose(image.pixels[5, 7], expected, atol=0.03)

    def test_png_round_trip_with_unicode_path_and_nested_directory(self) -> None:
        source_image = make_image()
        destination = self.root / "输出目录" / "照片_结果.png"

        written = save_image(source_image, destination)

        self.assertEqual(written, destination)
        self.assertTrue(destination.is_file())
        loaded = load_image(destination)
        self.assertEqual((loaded.width, loaded.height), (source_image.width, source_image.height))
        self.assertEqual(loaded.source_format, "png")
        # 8 位量化误差最多约 1/255
        np.testing.assert_allclose(loaded.pixels, source_image.pixels, atol=1 / 255 + 1e-6)
        # 保存过程不应修改原图像对象
        self.assertFalse(source_image.pixels.flags.writeable)

    def test_format_conversion_png_to_jpeg(self) -> None:
        png_path = self.root / "source.png"
        save_image(make_image(), png_path)
        image = load_image(png_path)
        jpg_path = self.root / "converted.jpg"

        save_image(image, jpg_path, quality=98)

        converted = load_image(jpg_path)
        self.assertEqual(converted.source_format, "jpg")
        self.assertEqual((converted.width, converted.height), (image.width, image.height))
        # 合成测试图含高对比纯色角点，JPEG 色度抽样与量化会带来数个量化级误差
        mean_error = float(np.mean(np.abs(converted.pixels - image.pixels)))
        self.assertLess(mean_error, 0.04)

    def test_grayscale_png_becomes_three_channel_rgb(self) -> None:
        gray = np.tile(np.linspace(0, 255, 20, dtype=np.uint8), (8, 1))
        path = self.root / "gray.png"
        write_image(path, gray)

        image = load_image(path)

        self.assertEqual(image.pixels.shape, (8, 20, 3))
        self.assertFalse(image.has_alpha)
        np.testing.assert_array_equal(image.pixels[:, :, 0], image.pixels[:, :, 1])
        np.testing.assert_array_equal(image.pixels[:, :, 1], image.pixels[:, :, 2])
        self.assertAlmostEqual(float(image.pixels[0, 0, 0]), 0.0, places=6)
        self.assertAlmostEqual(float(image.pixels[0, -1, 0]), 1.0, places=6)

    def test_sixteen_bit_png_is_loaded_as_float_rgb(self) -> None:
        gray16 = np.array([[0, 32768, 65535]], dtype=np.uint16)
        path = self.root / "gray16.png"
        write_image(path, gray16)

        image = load_image(path)

        self.assertEqual(image.source_dtype, "uint16")
        self.assertEqual(image.pixels.shape, (1, 3, 3))
        np.testing.assert_allclose(
            image.pixels[0, 1],
            np.full(3, 32768 / 65535.0, dtype=np.float32),
            atol=1e-6,
        )
        np.testing.assert_allclose(image.pixels[0, 2], np.ones(3, dtype=np.float32))

    def test_rgba_png_round_trip_keeps_alpha(self) -> None:
        height, width = 10, 14
        bgra = np.zeros((height, width, 4), dtype=np.uint8)
        bgra[:, :] = (10, 50, 200, 128)
        source = self.root / "alpha.png"
        write_image(source, bgra)

        image = load_image(source)

        self.assertTrue(image.has_alpha)
        assert image.alpha is not None
        self.assertAlmostEqual(float(image.alpha[0, 0]), 128 / 255.0, places=6)
        np.testing.assert_allclose(
            image.pixels[0, 0], np.array([200, 50, 10], dtype=np.float32) / 255.0, atol=1e-6
        )

        destination = self.root / "alpha_round_trip.png"
        save_image(image, destination)
        loaded = load_image(destination)
        self.assertTrue(loaded.has_alpha)
        assert loaded.alpha is not None
        np.testing.assert_array_equal(loaded.alpha, image.alpha)
        np.testing.assert_allclose(loaded.pixels, image.pixels, atol=1 / 255 + 1e-6)

        # 透明通道不能静默丢失
        jpg_target = self.root / "alpha.jpg"
        with self.assertRaises(ImageSaveError):
            save_image(image, jpg_target)
        self.assertFalse(jpg_target.exists())

    def test_load_errors(self) -> None:
        with self.assertRaises(ImageLoadError):
            load_image(self.root / "does_not_exist.png")

        unsupported = self.root / "notes.txt"
        unsupported.write_text("not an image", encoding="utf-8")
        with self.assertRaises(UnsupportedImageFormatError):
            load_image(unsupported)

        corrupt = self.root / "broken.png"
        corrupt.write_bytes(b"this is not a png file")
        with self.assertRaises(ImageLoadError):
            load_image(corrupt)

        empty = self.root / "empty.png"
        empty.write_bytes(b"")
        with self.assertRaises(ImageLoadError):
            load_image(empty)

    def test_save_errors_and_arguments(self) -> None:
        image = make_image()
        with self.assertRaises(TypeError):
            save_image("not an image", self.root / "x.png")  # type: ignore[arg-type]
        with self.assertRaises(UnsupportedImageFormatError):
            save_image(image, self.root / "x.gif")
        with self.assertRaises(UnsupportedImageFormatError):
            save_image(image, self.root / "no_extension")
        for quality in (0, 101, -5, 95.5, True, "95"):
            with self.subTest(quality=quality):
                with self.assertRaises(ValueError):
                    save_image(image, self.root / "x.png", quality=quality)  # type: ignore[arg-type]

        directory_target = self.root / "folder.png"
        directory_target.mkdir()
        with self.assertRaises(ImageSaveError):
            save_image(image, directory_target)
        self.assertFalse((self.root / "x.png").exists())

    def test_save_refuses_to_overwrite_source_file(self) -> None:
        source = self.root / "original.png"
        save_image(make_image(), source)
        original_bytes = source.read_bytes()
        image = load_image(source)

        alias = source.parent / "." / source.name
        for target in (source, alias):
            with self.subTest(target=target):
                with self.assertRaises(SourceOverwriteError):
                    save_image(image, target)
                self.assertEqual(source.read_bytes(), original_bytes)

        # 导出到其他路径是允许的
        exported = self.root / "exported.png"
        save_image(image, exported)
        self.assertEqual(source.read_bytes(), original_bytes)
        self.assertTrue(exported.is_file())

    def test_save_creates_parent_and_leaves_no_temporary_files(self) -> None:
        destination = self.root / "nested" / "deep" / "out.png"
        save_image(make_image(), destination)
        self.assertTrue(destination.is_file())
        entries = list(destination.parent.iterdir())
        self.assertEqual([entry.name for entry in entries], ["out.png"])


if __name__ == "__main__":
    unittest.main()
