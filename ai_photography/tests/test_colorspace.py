"""sRGB 传递函数测试。"""

from __future__ import annotations

import unittest

import numpy as np

from ai_photography.core.colorspace import linear_to_srgb, srgb_to_linear


class ColorSpaceTests(unittest.TestCase):
    def test_known_reference_values(self) -> None:
        self.assertAlmostEqual(float(srgb_to_linear(np.float32(0.0))), 0.0, places=7)
        self.assertAlmostEqual(float(srgb_to_linear(np.float32(1.0))), 1.0, places=6)
        # IEC 61966-2-1: sRGB 0.5 -> 线性光约 0.214041
        self.assertAlmostEqual(float(srgb_to_linear(np.float32(0.5))), 0.214041, places=5)
        self.assertAlmostEqual(float(linear_to_srgb(np.float32(0.214041))), 0.5, places=5)
        self.assertAlmostEqual(float(linear_to_srgb(np.float32(1.0))), 1.0, places=6)

    def test_round_trip_including_extended_highlights(self) -> None:
        encoded = np.array(
            [0.0, 1e-4, 0.003, 0.04045, 0.05, 0.25, 0.5, 0.75, 1.0, 1.4, 3.0],
            dtype=np.float32,
        )
        linear = srgb_to_linear(encoded)
        restored = linear_to_srgb(linear)
        np.testing.assert_allclose(restored, encoded, rtol=2e-6, atol=2e-6)

        extended_linear = np.array([1.0, 2.0, 8.0], dtype=np.float32)
        np.testing.assert_allclose(
            srgb_to_linear(linear_to_srgb(extended_linear)),
            extended_linear,
            rtol=2e-6,
            atol=2e-6,
        )

    def test_extended_srgb_above_one_is_not_clipped(self) -> None:
        result = linear_to_srgb(np.array([2.0], dtype=np.float32))
        self.assertGreater(float(result[0]), 1.0)

    def test_negative_values_are_clamped_to_zero(self) -> None:
        np.testing.assert_array_equal(
            srgb_to_linear(np.array([-0.5, 0.0, 0.5], dtype=np.float32))[:2],
            np.array([0.0, 0.0], dtype=np.float32),
        )
        np.testing.assert_array_equal(
            linear_to_srgb(np.array([-1.0, 0.0], dtype=np.float32)),
            np.array([0.0, 0.0], dtype=np.float32),
        )

    def test_returns_new_float32_arrays(self) -> None:
        source = np.array([0.25, 0.5, 0.75], dtype=np.float32)
        result = srgb_to_linear(source)
        self.assertEqual(result.dtype, np.float32)
        self.assertIsNot(result, source)
        np.testing.assert_array_equal(source, np.array([0.25, 0.5, 0.75], dtype=np.float32))


if __name__ == "__main__":
    unittest.main()
