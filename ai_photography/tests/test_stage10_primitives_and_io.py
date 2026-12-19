"""第十阶段测试：高光余量保留、16 位导出 / ICC 广色域转换 / RAW 直读、三大新原语与 mono 预设。

覆盖：
1. 高光余量（Highlight Headroom）：曝光提亮产生 >1.0 超白信号后，经过 ``FilmicToneEffect``
   不会被硬截断到 1.0，后续局部 ``HighlightsShadowsAdjustment(highlights < 0)`` 仍能真正找回超白细节；
2. 16 位 PNG/TIFF 无损导出、内嵌 ICC Profile（Display P3 / Adobe RGB → sRGB）自动转换、
   以及 ``rawpy`` 相机 RAW 读取与损坏文件错误处理；
3. ``BlackAndWhiteMixAdjustment``：中性灰恒等、6 色相通道与滤镜预设（如红滤镜压蓝天、提暖色）、
   银盐微暖/微冷 ``tint_warmth``、序列化与内容守卫；
4. ``ClarityEffect``：**严格仅正向（拒绝负数）**、保边微对比增强、暗部抑噪门限 ``shadow_protection``、
   强边缘抗白边光晕、配合蒙版实现清晰度不对称分配（``clarity_asymmetry`` 的 ``mask_detail_ratio`` 提升）；
5. ``SplitToneEffect``：OKLab 阴影冷 / 高光暖分离、``balance`` 偏移、**高彩度保护（``chroma_protection``）**
   避免把暗部固有高饱和纯色块染浑；
6. 第 9 个预设 ``mono``、``AutoMaskPlanner(monochrome=True, bw_filter=...)`` 在彩色原图上的黑白局部规划、
   Agent 工具目录与 CLI ``--bit-depth`` / ``--bw-preset`` / ``--clarity`` / ``--split-*`` / ``--monochrome``。
"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import cv2
import numpy as np

from ai_photography import (
    ALLOWED_BW_PRESETS,
    AdjustmentError,
    AgentToolbox,
    AutoMaskPlanner,
    BlackAndWhiteMixAdjustment,
    ClarityEffect,
    ContentGuard,
    Editor,
    ExposureAdjustment,
    FilmicToneEffect,
    HighlightsShadowsAdjustment,
    ImageData,
    ImageLoadError,
    ImageSaveError,
    MaskManager,
    MaskSubject,
    SplitToneEffect,
    StylePreference,
    adjustment_from_dict,
    analyze_style_profile,
    apply_auto_plan,
    apply_look,
    auto_plan,
    build_look_adjustments,
    is_monochrome_image,
    load_image,
    look_names,
    rgb_to_oklab,
    save_image,
)
from ai_photography.core.colorspace import srgb_to_linear
from ai_photography.tests._helpers import make_image
from ai_photography.tests.test_auto_masks_stage8 import color_landscape_pixels
from main import main as cli_main

_LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


def _ok_chroma(pixel: np.ndarray) -> float:
    lab = rgb_to_oklab(np.asarray(pixel, dtype=np.float32))
    return float(np.hypot(lab[..., 1], lab[..., 2]))


def _ok_hue_deg(pixel: np.ndarray) -> float:
    lab = rgb_to_oklab(np.asarray(pixel, dtype=np.float32))
    return float(np.degrees(np.arctan2(lab[..., 2], lab[..., 1])) % 360.0)


class HighlightHeadroomAndIOTests(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)
        self.addCleanup(self._tmp.cleanup)

    def test_filmic_tone_preserves_super_white_headroom_for_downstream_recovery(self) -> None:
        # 构造带高光层次的图像：窗框 0.75 vs 亮云 0.96；经 +1.5 EV 曝光后两者均 > 1.0
        pixels = np.array(
            [[[0.30, 0.30, 0.30], [0.75, 0.75, 0.75], [0.96, 0.96, 0.96]]],
            dtype=np.float32,
        )
        exposed = ExposureAdjustment(1.5).apply(pixels)
        self.assertGreater(float(exposed[0, 1, 0]), 1.0)
        self.assertGreater(float(exposed[0, 2, 0]), float(exposed[0, 1, 0]) + 0.25)

        filmic = FilmicToneEffect(
            strength=1.0,
            black_lift=0.02,
            shadow_lift=0.22,
            highlight_rolloff=0.50,
            contrast=0.15,
        )
        after_filmic = filmic.apply(exposed)
        # 超白高光余量未被硬截断成相同的值，亮云仍高于窗框且保留 >1.0 余量
        self.assertGreater(float(after_filmic[0, 2, 0]), 1.0)
        self.assertGreater(
            float(after_filmic[0, 2, 0]) - float(after_filmic[0, 1, 0]),
            0.08,
        )

        # 下游再接局部高光回收（如建筑保护 highlights=-0.8），能将超白拉回 [0, 1] 内并保留梯度差
        editor = Editor(ImageData(pixels))
        editor.add_adjustment(ExposureAdjustment(1.5))
        editor.add_adjustment(filmic)
        without_recovery = editor.render().pixels
        editor.add_adjustment(HighlightsShadowsAdjustment(highlights=-0.85))
        with_recovery = editor.render().pixels

        self.assertLess(float(with_recovery[0, 2, 0]), float(without_recovery[0, 2, 0]))
        self.assertGreater(
            float(with_recovery[0, 2, 0]) - float(with_recovery[0, 1, 0]),
            0.04,
            msg="下游高光回收后应找回 0.75 与 0.96 之间的高光层次差异",
        )

    def test_sixteen_bit_png_and_tiff_export_eliminates_quantization_loss(self) -> None:
        # 构造极细微的深暗部渐变（模拟 night_cold_warm / mono_quiet 暗部过渡）
        ramp = np.linspace(0.01, 0.05, 64, dtype=np.float32)
        pixels = np.repeat(ramp[np.newaxis, :, np.newaxis], 8, axis=0)
        pixels = np.repeat(pixels, 3, axis=2)
        image = ImageData(pixels)

        png16 = self.root / "dark_ramp_16.png"
        tif16 = self.root / "dark_ramp_16.tiff"
        png8 = self.root / "dark_ramp_8.png"

        save_image(image, png16, bit_depth=16)
        save_image(image, tif16, bit_depth=16)
        save_image(image, png8, bit_depth=8)

        loaded16 = load_image(png16)
        loaded_tif16 = load_image(tif16)
        loaded8 = load_image(png8)

        self.assertEqual(loaded16.source_dtype, "uint16")
        self.assertEqual(loaded_tif16.source_dtype, "uint16")
        self.assertEqual(loaded8.source_dtype, "uint8")

        err16 = float(np.max(np.abs(loaded16.pixels - pixels)))
        err8 = float(np.max(np.abs(loaded8.pixels - pixels)))
        self.assertLess(err16, 1.0 / 65535.0 + 1e-6)
        self.assertGreater(err8, err16 * 50.0)
        # 16 位导出在 64 阶微渐变中应保持全部 64 个不同亮度级，而 8 位只有约 11 个量化台阶
        unique16 = len(np.unique(loaded16.pixels[0, :, 0]))
        unique8 = len(np.unique(loaded8.pixels[0, :, 0]))
        self.assertEqual(unique16, 64)
        self.assertLessEqual(unique8, 12)

        # 不支持 16 位的格式（如 JPG / WebP）应明确抛 ImageSaveError
        with self.assertRaises(ImageSaveError):
            save_image(image, self.root / "bad16.jpg", bit_depth=16)
        with self.assertRaises(ValueError):
            save_image(image, png16, bit_depth=12)

    def test_embedded_icc_display_p3_and_adobe_rgb_conversion_to_srgb(self) -> None:
        from PIL import Image

        # 构造饱和纯红测试像素 (0.85, 0.15, 0.10)，写入带 Display P3 与 Adobe RGB 描述的 JPEG（避免 libpng 对合成短 ICC profile 的控制台警告）
        p3_rgb = np.full((6, 8, 3), (217, 38, 26), dtype=np.uint8)
        plain_path = self.root / "srgb_plain.jpg"
        p3_path = self.root / "display_p3.jpg"
        adobe_path = self.root / "adobe_rgb.jpg"

        Image.fromarray(p3_rgb, mode="RGB").save(plain_path, quality=100, subsampling=0)
        # 构造包含 "Display P3" 与 "Adobe RGB (1998)" 标识的内嵌 ICC profile 字节流
        fake_p3_icc = b"\x00\x00\x01\x00" + b"appl" + b"\x00" * 28 + b"acsp" + b"\x00" * 60 + b"Display P3" + b"\x00" * 150
        fake_adobe_icc = b"\x00\x00\x01\x00" + b"adbe" + b"\x00" * 28 + b"acsp" + b"\x00" * 60 + b"Adobe RGB (1998)" + b"\x00" * 150
        Image.fromarray(p3_rgb, mode="RGB").save(p3_path, quality=100, subsampling=0, icc_profile=fake_p3_icc)
        Image.fromarray(p3_rgb, mode="RGB").save(adobe_path, quality=100, subsampling=0, icc_profile=fake_adobe_icc)

        plain_img = load_image(plain_path)
        p3_img = load_image(p3_path)
        adobe_img = load_image(adobe_path)

        self.assertEqual(plain_img.color_space, "srgb")
        self.assertEqual(p3_img.color_space, "display_p3->srgb")
        self.assertEqual(adobe_img.color_space, "adobe_rgb->srgb")

        # Display P3 / Adobe RGB 的红色原色比 sRGB 更广，转到 sRGB 后红通道数值应高于未转换的 sRGB 读数
        self.assertGreater(float(p3_img.pixels[0, 0, 0]), float(plain_img.pixels[0, 0, 0]) + 0.02)
        self.assertGreater(float(adobe_img.pixels[0, 0, 0]), float(plain_img.pixels[0, 0, 0]) + 0.03)

    def test_raw_loading_via_rawpy_and_error_handling(self) -> None:
        # 1) 损坏或空的 .dng / .arw 文件应抛出清晰的 ImageLoadError
        empty_raw = self.root / "empty.dng"
        empty_raw.write_bytes(b"")
        with self.assertRaises(ImageLoadError):
            load_image(empty_raw)

        corrupt_raw = self.root / "corrupt.arw"
        corrupt_raw.write_bytes(b"not a valid Sony ARW raw file")
        with self.assertRaises(ImageLoadError):
            load_image(corrupt_raw)

        # 2) 模拟 rawpy.imread 正常返回 16-bit RGB 数组，验证 load_image 完整链路
        fake_raw_path = self.root / "sample.nef"
        fake_raw_path.write_bytes(b"FAKE_NEF_PAYLOAD")
        fake_rgb16 = np.zeros((10, 14, 3), dtype=np.uint16)
        fake_rgb16[:, :] = (65535, 32768, 16384)

        class _DummyRawContext:
            def __enter__(self):
                return self

            def __exit__(self, exc_type, exc, tb):
                return False

            def postprocess(self, **kwargs):
                return fake_rgb16

        with mock.patch("rawpy.imread", return_value=_DummyRawContext()) as mocked_imread:
            loaded = load_image(fake_raw_path)
            self.assertTrue(mocked_imread.called)
            self.assertEqual((loaded.width, loaded.height), (14, 10))
            self.assertEqual(loaded.source_format, "nef")
            self.assertEqual(loaded.source_dtype, "uint16")
            np.testing.assert_allclose(
                loaded.pixels[0, 0],
                np.array([1.0, 32768 / 65535.0, 16384 / 65535.0], dtype=np.float32),
                atol=1e-5,
            )


class BlackAndWhiteMixTests(unittest.TestCase):
    def test_neutral_gray_identity_and_color_filter_separation(self) -> None:
        # 中性灰像素在任意滤镜下保持原始亮度不变
        grays = np.array(
            [[[0.0, 0.0, 0.0], [0.25, 0.25, 0.25], [0.65, 0.65, 0.65], [1.2, 1.2, 1.2]]],
            dtype=np.float32,
        )
        for preset in ALLOWED_BW_PRESETS:
            out = BlackAndWhiteMixAdjustment(preset=preset).apply(grays)
            np.testing.assert_allclose(out, grays, atol=1e-6)

        # 蓝天 vs 暖橙砖墙：红滤镜 / 橙滤镜应显著压暗蓝天并提亮暖橙砖墙
        scene = np.array(
            [
                [
                    [0.18, 0.45, 0.88],  # 蓝天
                    [0.82, 0.42, 0.16],  # 暖橙受光面
                    [0.20, 0.68, 0.22],  # 绿色植被
                ]
            ],
            dtype=np.float32,
        )
        neutral_out = BlackAndWhiteMixAdjustment(preset="neutral").apply(scene)
        red_out = BlackAndWhiteMixAdjustment(preset="red_filter").apply(scene)
        green_out = BlackAndWhiteMixAdjustment(preset="green_filter").apply(scene)

        # 输出严格单色（R=G=B）
        np.testing.assert_allclose(red_out[..., 0], red_out[..., 1], atol=1e-6)
        np.testing.assert_allclose(red_out[..., 1], red_out[..., 2], atol=1e-6)

        # 红滤镜下：蓝天更暗，暖橙更亮，两者反差显著拉大
        self.assertLess(float(red_out[0, 0, 0]), float(neutral_out[0, 0, 0]) - 0.05)
        self.assertGreater(float(red_out[0, 1, 0]), float(neutral_out[0, 1, 0]) + 0.05)
        # 绿滤镜下：绿色植被比红滤镜下明显更亮
        self.assertGreater(float(green_out[0, 2, 0]), float(red_out[0, 2, 0]) + 0.08)

    def test_tint_warmth_and_validation(self) -> None:
        mid = np.full((4, 4, 3), 0.5, dtype=np.float32)
        warm = BlackAndWhiteMixAdjustment(preset="neutral", tint_warmth=0.2).apply(mid)
        cool = BlackAndWhiteMixAdjustment(preset="neutral", tint_warmth=-0.2).apply(mid)
        self.assertGreater(float(warm[0, 0, 0]), float(warm[0, 0, 2]))
        self.assertGreater(float(cool[0, 0, 2]), float(cool[0, 0, 0]))

        adj = BlackAndWhiteMixAdjustment(preset="orange_filter", red=0.1, blue=-0.1, tint_warmth=0.05)
        self.assertEqual(adjustment_from_dict(json.loads(json.dumps(adj.to_dict()))), adj)
        self.assertTrue(ContentGuard().evaluate(adj).allowed)

        for bad in (
            {"preset": "infrared"},
            {"red": 1.2},
            {"blue": -1.5},
            {"tint_warmth": 0.5},
            {"red": True},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(AdjustmentError):
                    BlackAndWhiteMixAdjustment(**bad)  # type: ignore[arg-type]


class ClarityEffectTests(unittest.TestCase):
    def test_positive_only_validation_and_mid_frequency_boost(self) -> None:
        # 严格拒绝负向 clarity（不提供假景深模糊）
        for bad in (
            {"amount": -0.01},
            {"amount": -0.5},
            {"amount": 1.1},
            {"radius": 0.0005},
            {"radius": 0.5},
            {"shadow_protection": -0.1},
            {"shadow_protection": 1.2},
            {"amount": True},
        ):
            with self.subTest(bad=bad):
                with self.assertRaises(AdjustmentError):
                    ClarityEffect(**bad)  # type: ignore[arg-type]

        # 构造中央有棋盘/条纹微纹理、外围平滑的图像，测试 clarity_asymmetry 的 mask_detail_ratio 提升
        yy, xx = np.mgrid[0:64, 0:64].astype(np.float32)
        base = np.full((64, 64, 3), 0.50, dtype=np.float32)
        texture = 0.04 * np.sin(xx * 1.1) * np.cos(yy * 1.1)
        base[:, :] = np.clip(0.50 + texture[..., np.newaxis], 0.0, 1.0)

        image = ImageData(base)
        mask = MaskManager.create_rectangular(64, 64, 16, 16, 48, 48, feather=2.0, name="defined_region")
        before_profile = analyze_style_profile(image, mask, max_side=64)

        editor = Editor(image)
        editor.add_adjustment(ClarityEffect(amount=0.85, radius=0.04), mask=mask)
        rendered = editor.render()
        after_profile = analyze_style_profile(rendered, mask, max_side=64)

        assert before_profile.clarity.mask_detail_ratio is not None
        assert after_profile.clarity.mask_detail_ratio is not None
        self.assertGreater(
            after_profile.clarity.mask_detail_ratio,
            before_profile.clarity.mask_detail_ratio * 1.25,
        )

    def test_shadow_noise_gate_and_step_edge_halo_suppression(self) -> None:
        # 1) 暗部抑噪门限：在极暗区域 (Y ≈ 0.03) 叠加微弱抖动，高 shadow_protection 应显著抑制放大
        yy, xx = np.mgrid[0:32, 0:32].astype(np.float32)
        jitter = 0.015 * np.sin(xx * 1.5)
        dark_noisy = np.clip(0.03 + jitter[..., np.newaxis], 0.0, 1.0) * np.ones((1, 1, 3), dtype=np.float32)

        unprotected = ClarityEffect(amount=1.0, radius=0.05, shadow_protection=0.0).apply(dark_noisy)
        protected = ClarityEffect(amount=1.0, radius=0.05, shadow_protection=1.0).apply(dark_noisy)
        delta_unprotected = float(np.std(unprotected - dark_noisy))
        delta_protected = float(np.std(protected - dark_noisy))
        self.assertLess(delta_protected, delta_unprotected * 0.35)

        # 2) 强阶跃边界（0.15 暗墙 vs 0.85 亮天空）不应产生明显过冲白边
        step = np.full((32, 64, 3), 0.15, dtype=np.float32)
        step[:, 32:] = 0.85
        out = ClarityEffect(amount=1.0, radius=0.05).apply(step)
        self.assertLessEqual(float(out.max()), 0.86)
        self.assertGreaterEqual(float(out.min()), 0.14)


class SplitToneEffectTests(unittest.TestCase):
    def test_oklab_cool_shadows_warm_highlights_and_chroma_protection(self) -> None:
        # 构造三块区域：0=中性暗部(0.15)、1=中性高光(0.82)、2=深暗部中的高饱和纯红块(Alex Webb 场景)
        pixels = np.array(
            [
                [
                    [0.15, 0.15, 0.15],  # 中性暗部
                    [0.82, 0.82, 0.82],  # 中性高光
                    [0.45, 0.04, 0.04],  # 暗部高饱和红块
                ]
            ],
            dtype=np.float32,
        )
        effect = SplitToneEffect(
            shadow_hue_deg=235.0,
            shadow_strength=0.75,
            highlight_hue_deg=55.0,
            highlight_strength=0.75,
            balance=0.0,
            chroma_protection=0.85,
        )
        out = effect.apply(pixels)

        # 中性暗部获得明显的冷蓝倾向（B > R），中性高光获得明显的暖橙倾向（R > B）
        self.assertGreater(float(out[0, 0, 2]), float(out[0, 0, 0]) + 0.03)
        self.assertGreater(float(out[0, 1, 0]), float(out[0, 1, 2]) + 0.03)

        # 高彩度保护：暗部高饱和红块在 chroma_protection=0.85 下的色相偏移应远小于无保护 (0.0)
        unprotected = SplitToneEffect(
            shadow_hue_deg=235.0,
            shadow_strength=0.75,
            highlight_hue_deg=55.0,
            highlight_strength=0.75,
            chroma_protection=0.0,
        ).apply(pixels)
        orig_hue = _ok_hue_deg(pixels[0, 2])
        prot_hue_shift = abs(_ok_hue_deg(out[0, 2]) - orig_hue)
        unprot_hue_shift = abs(_ok_hue_deg(unprotected[0, 2]) - orig_hue)
        self.assertLess(prot_hue_shift, unprot_hue_shift * 0.35)

        self.assertEqual(adjustment_from_dict(json.loads(json.dumps(effect.to_dict()))), effect)
        self.assertTrue(ContentGuard().evaluate(effect).allowed)


class MonoPresetAndAutoPlannerStage10Tests(unittest.TestCase):
    def test_mono_preset_converts_color_image_to_soft_monochrome(self) -> None:
        self.assertIn("mono", look_names())
        color_img = make_image(color_landscape_pixels())
        editor = Editor(color_img)
        node_ids = apply_look(editor, "mono", strength=1.0)
        self.assertEqual(
            [node.adjustment.type_name for node in editor.nodes],
            ["bw_mix", "filmic_tone", "soft_glow"],
        )
        self.assertEqual(len(node_ids), 3)
        rendered = editor.render()
        self.assertTrue(is_monochrome_image(rendered))
        # 黑位抬升后无死黑
        luma = rendered.pixels @ _LUMA
        self.assertEqual(int((luma < 0.015).sum()), 0)

        # 叠加暖度偏好可产生轻微暖银盐色调
        warm_ops = build_look_adjustments("mono", preference=StylePreference(warmth=0.25))
        bw_op = next(op for op in warm_ops if op.type_name == "bw_mix")
        self.assertGreater(bw_op.tint_warmth, 0.0)

    def test_auto_planner_monochrome_override_and_bw_filter_on_color_photo(self) -> None:
        color_img = make_image(color_landscape_pixels())
        self.assertFalse(is_monochrome_image(color_img))

        plan = auto_plan(color_img, monochrome=True, bw_filter="orange_filter")
        self.assertTrue(plan.monochrome)
        self.assertEqual(plan.base, "monochrome")
        self.assertEqual(plan.region_keys, ("foreground",))
        self.assertEqual(
            [step.operation.type_name for step in plan.steps],
            ["bw_mix", "filmic_tone", "soft_glow", "highlights_shadows"],
        )
        self.assertEqual(plan.steps[0].operation.preset, "orange_filter")

        editor = Editor(color_img)
        apply_auto_plan(editor, plan)
        rendered = editor.render()
        self.assertTrue(is_monochrome_image(rendered))

    def test_cli_stage10_options_and_agent_tools(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            src = root / "color.png"
            save_image(make_image(color_landscape_pixels()), src)

            out_edit = root / "edited_16.png"
            stdout = io.StringIO()
            stderr = io.StringIO()
            with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
                code = cli_main(
                    [
                        "edit",
                        str(src),
                        str(out_edit),
                        "--bw-preset",
                        "red_filter",
                        "--clarity",
                        "0.35",
                        "--split-shadow-strength",
                        "0.2",
                        "--split-highlight-strength",
                        "0.2",
                        "--bit-depth",
                        "16",
                    ]
                )
            self.assertEqual(code, 0, msg=stderr.getvalue())
            loaded = load_image(out_edit)
            self.assertEqual(loaded.source_dtype, "uint16")
            self.assertIn("16 位", stdout.getvalue())
            self.assertIn("黑白通道混合", stdout.getvalue())
            self.assertIn("清晰度", stdout.getvalue())
            self.assertIn("冷暖分离", stdout.getvalue())

            # CLI auto --monochrome --bw-filter orange_filter --bit-depth 16
            out_auto = root / "auto_mono_16.tif"
            stdout_auto = io.StringIO()
            with contextlib.redirect_stdout(stdout_auto), contextlib.redirect_stderr(stderr):
                code_auto = cli_main(
                    [
                        "auto",
                        str(src),
                        str(out_auto),
                        "--monochrome",
                        "--bw-filter",
                        "orange_filter",
                        "--bit-depth",
                        "16",
                    ]
                )
            self.assertEqual(code_auto, 0, msg=stderr.getvalue())
            loaded_auto = load_image(out_auto)
            self.assertEqual(loaded_auto.source_dtype, "uint16")
            self.assertTrue(is_monochrome_image(loaded_auto))

            # AgentToolbox 支持新增的 3 个操作和 16 位导出
            toolbox = AgentToolbox(Editor(load_image(src)))
            for op_type, params in (
                ("bw_mix", {"preset": "red_filter", "tint_warmth": 0.05}),
                ("clarity", {"amount": 0.4, "radius": 0.02, "shadow_protection": 0.7}),
                ("split_tone", {"shadow_strength": 0.3, "highlight_strength": 0.25}),
            ):
                res = toolbox.execute("add_adjustment", {"type": op_type, "params": params})
                self.assertTrue(res.ok, msg=res.error)

            # 负向 clarity 在 Agent 工具层同样被拦截
            bad_clarity = toolbox.execute("add_adjustment", {"type": "clarity", "params": {"amount": -0.2}})
            self.assertFalse(bad_clarity.ok)
            self.assertEqual(bad_clarity.error.code, "invalid_arguments")

            agent_out = root / "agent_16.png"
            exp_res = toolbox.execute(
                "export_image",
                {"output_path": str(agent_out), "bit_depth": 16},
                confirmed=True,
            )
            self.assertTrue(exp_res.ok, msg=exp_res.error)
            self.assertEqual(exp_res.result["bit_depth"], 16)
            self.assertEqual(load_image(agent_out).source_dtype, "uint16")


if __name__ == "__main__":
    unittest.main()
