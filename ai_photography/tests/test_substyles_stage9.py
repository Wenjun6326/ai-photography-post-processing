"""第九阶段测试：参考库、子风格 ID、风格度量、参考集校准与约束检查。"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from dataclasses import replace
from pathlib import Path

import numpy as np

from ai_photography import (
    DEFAULT_MAX_SIDE,
    METRIC_INFO,
    CalibrationError,
    ImageData,
    Mask,
    MaskManager,
    ReferenceEntry,
    StyleProfile,
    StyleProfileAnalyzer,
    StyleProfileError,
    SubstyleCalibration,
    SubstyleError,
    SubstyleSpec,
    analyze_style_profile,
    calibrate_substyle,
    calibrate_substyle_directory,
    check_substyle,
    collect_image_paths,
    get_reference,
    get_substyle,
    list_references,
    list_substyles,
    load_calibration,
    load_image,
    reference_substyles,
    resolve_mask_paths,
    save_calibration,
    save_image,
)
from ai_photography.substyles import (
    ACCOUNT_TYPE_LABELS,
    ACCOUNT_TYPES,
    CALIBRATION_SCHEMA_VERSION,
    ConstraintResult,
    MetricCalibration,
    OperationLogic,
    SubstyleCheck,
)
from ai_photography.tests._helpers import make_image
from main import main as cli_main


def _image(pixels: np.ndarray) -> ImageData:
    return make_image(np.asarray(pixels, dtype=np.float32))


def _solid(value: float | tuple[float, float, float], height: int = 32, width: int = 32) -> ImageData:
    if isinstance(value, tuple):
        pixels = np.zeros((height, width, 3), dtype=np.float32)
        pixels[:, :] = value
    else:
        pixels = np.full((height, width, 3), value, dtype=np.float32)
    return _image(pixels)


def _gray_gradient(height: int = 64, width: int = 64) -> ImageData:
    ramp = np.linspace(0.0, 1.0, width, dtype=np.float32)
    pixels = np.repeat(ramp[np.newaxis, :, np.newaxis], height, axis=0)
    pixels = np.repeat(pixels, 3, axis=2)
    return _image(pixels)


def _warm_cool_split(height: int = 40, width: int = 40) -> ImageData:
    pixels = np.zeros((height, width, 3), dtype=np.float32)
    pixels[:, : width // 2] = (0.9, 0.5, 0.2)
    pixels[:, width // 2 :] = (0.2, 0.4, 0.9)
    return _image(pixels)


def _night_window(height: int = 40, width: int = 40) -> ImageData:
    pixels = np.zeros((height, width, 3), dtype=np.float32)
    pixels[: height // 5] = (1.0, 0.8, 0.4)
    pixels[height // 5 :] = (0.05, 0.08, 0.18)
    return _image(pixels)


def _center_detail(height: int = 64, width: int = 64) -> tuple[ImageData, Mask]:
    pixels = np.full((height, width, 3), 0.5, dtype=np.float32)
    yy, xx = np.mgrid[0:height, 0:width]
    center = (np.abs(yy - (height - 1) / 2.0) < height / 4.0) & (
        np.abs(xx - (width - 1) / 2.0) < width / 4.0
    )
    checker = ((yy // 4 + xx // 4) % 2).astype(np.float32)
    pixels[center] = (0.35 + 0.30 * checker[center])[:, np.newaxis]
    subtle = 0.49 + 0.02 * ((yy + xx) % 2).astype(np.float32)
    pixels[~center] = subtle[~center][:, np.newaxis]
    return _image(pixels), Mask(center.astype(np.float32), "中央细节")


def _run_cli(arguments: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        try:
            exit_code = cli_main(arguments)
        except SystemExit as exc:  # argparse 参数错误
            exit_code = int(exc.code) if isinstance(exc.code, int) else 1
    return exit_code, stdout.getvalue(), stderr.getvalue()


class ReferenceLibraryTests(unittest.TestCase):
    def test_catalog_has_expected_references_substyles_and_account_types(self) -> None:
        references = {entry.id: entry for entry in list_references()}
        self.assertEqual(
            set(references),
            {
                "dimpy_bhalotia",
                "pure_street_photography",
                "rui_palha",
                "saul_leiter_instagram",
                "saul_leiter_foundation",
                "dario_bonetto",
                "todd_hido",
                "lasse_erkola",
                "alex_webb",
            },
        )
        self.assertEqual(references["dimpy_bhalotia"].account_type, "personal")
        self.assertEqual(references["pure_street_photography"].account_type, "platform")
        self.assertEqual(references["rui_palha"].account_type, "personal")
        self.assertEqual(references["saul_leiter_instagram"].account_type, "memorial")
        self.assertEqual(references["saul_leiter_foundation"].account_type, "foundation")
        self.assertEqual(references["dario_bonetto"].account_type, "personal")
        self.assertEqual(references["todd_hido"].account_type, "personal")
        self.assertEqual(references["lasse_erkola"].account_type, "personal")
        self.assertEqual(references["alex_webb"].account_type, "joint")
        for entry in references.values():
            self.assertIn(entry.account_type, ACCOUNT_TYPES)
            self.assertIn(entry.account_type, ACCOUNT_TYPE_LABELS)
            self.assertTrue(entry.focus)
            self.assertTrue(entry.use_for)
            self.assertTrue(entry.cautions)
            if entry.instagram_url is not None:
                self.assertTrue(entry.instagram_url.startswith("https://www.instagram.com/"))
            for url in entry.website_urls + entry.context_urls:
                self.assertTrue(url.startswith(("http://", "https://")), url)
            payload = entry.to_dict()
            self.assertEqual(payload["account_type_label"], ACCOUNT_TYPE_LABELS[entry.account_type])
            json.dumps(payload, ensure_ascii=False, allow_nan=False)

        # 纪念页面 / 官方基金会是分开的，不把第三方纪念页当官方来源。
        self.assertIn("纪念", references["saul_leiter_instagram"].display_name)
        self.assertIn("Foundation", references["saul_leiter_foundation"].display_name)
        self.assertNotEqual(
            references["saul_leiter_instagram"].website_urls,
            references["saul_leiter_foundation"].website_urls,
        )
        # 联合账号需明确说明包含两位摄影师 / 展览出版信息。
        self.assertIn("Rebecca", references["alex_webb"].person)
        self.assertTrue(any("联合" in caution for caution in references["alex_webb"].cautions))

        substyles = {spec.id: spec for spec in list_substyles()}
        self.assertEqual(
            list(substyles),
            [
                "mono_quiet",
                "mono_light_street",
                "color_reflective_layers",
                "clarity_asymmetry",
                "night_cold_warm",
                "night_cyan_orange",
                "complex_color_layers",
            ],
        )
        used_references = set()
        for spec in substyles.values():
            self.assertEqual(spec.implementation_status, "constraints_only")
            self.assertNotIn("rui", spec.id)
            self.assertNotIn("palha", spec.id)
            self.assertNotIn("leiter", spec.id)
            self.assertNotIn("webb", spec.id)
            self.assertNotIn("hido", spec.id)
            self.assertEqual(
                {item.dimension for item in spec.operation_logic},
                {"shadow_transition", "clarity_allocation", "warm_cool_area", "color_layering"},
            )
            used_references.update(spec.reference_ids)
            for metric in spec.key_metrics:
                self.assertIn(metric, METRIC_INFO)
            payload = spec.to_dict()
            self.assertEqual(payload["implementation_status"], "constraints_only")
            self.assertEqual(len(payload["operation_logic"]), 4)
            json.dumps(payload, ensure_ascii=False, allow_nan=False)
        self.assertEqual(used_references, set(references))
        self.assertIn("saul_leiter_instagram", substyles["color_reflective_layers"].reference_ids)
        self.assertIn("saul_leiter_foundation", substyles["color_reflective_layers"].reference_ids)
        self.assertIn("pure_street_photography", substyles["mono_light_street"].reference_ids)
        self.assertEqual(substyles["clarity_asymmetry"].required_masks, ("defined_region",))
        self.assertEqual(
            [spec.id for spec in reference_substyles("rui_palha")], ["mono_quiet"]
        )
        with self.assertRaises(SubstyleError):
            get_reference("nobody")
        with self.assertRaises(SubstyleError):
            get_substyle("unknown_substyle")
        with self.assertRaises(SubstyleError):
            reference_substyles("unknown_reference")

    def test_invalid_substyle_and_reference_definitions_are_rejected(self) -> None:
        base = get_substyle("mono_quiet")
        with self.assertRaises(SubstyleError):
            replace(base, id="Mono-Quiet")
        with self.assertRaises(SubstyleError):
            replace(base, reference_ids=("not_a_reference",))
        with self.assertRaises(SubstyleError):
            replace(base, reference_ids=("rui_palha", "rui_palha"))
        with self.assertRaises(SubstyleError):
            replace(base, operation_logic=base.operation_logic[:3])
        with self.assertRaises(SubstyleError):
            replace(base, key_metrics=("tone.luminance_p05", "tone.luminance_p05"))
        with self.assertRaises(SubstyleError):
            replace(base, key_metrics=("tone.not_a_metric",))
        with self.assertRaises(SubstyleError):
            replace(base, required_masks=("unknown_role",))
        with self.assertRaises(SubstyleError):
            replace(base, implementation_status="done")
        with self.assertRaises(SubstyleError):
            replace(base, display_name=" ")
        with self.assertRaises(SubstyleError):
            OperationLogic("unknown_dimension", "说明")
        with self.assertRaises(SubstyleError):
            OperationLogic("shadow_transition", " ")

        entry = get_reference("rui_palha")
        with self.assertRaises(SubstyleError):
            replace(entry, account_type="unknown")
        with self.assertRaises(SubstyleError):
            replace(entry, instagram_url="instagram.com/rui_palha")
        with self.assertRaises(SubstyleError):
            replace(entry, website_urls=("ftp://example.com",))
        with self.assertRaises(SubstyleError):
            replace(entry, cautions=("",))

    def test_catalog_and_references_do_not_claim_stage10_primitives_missing(self) -> None:
        """Stage 10 原语已实现，子风格/参考文字不得再声称仓库没有 clarity / split-tone 效果。"""
        forbidden = (
            "没有专用 clarity",
            "没有专用 clarity 效果",
            "尚无专用 clarity",
            "无专用 clarity",
            "没有 clarity 效果",
            "没有 split-tone 效果",
            "没有冷暖分区",
            "当前仓库没有专用 clarity",
        )
        for spec in list_substyles():
            self.assertEqual(spec.implementation_status, "constraints_only")
            payload = spec.to_dict()
            text = json.dumps(payload, ensure_ascii=False)
            for phrase in forbidden:
                self.assertNotIn(phrase, text, msg=f"{spec.id} 仍含过时表述：{phrase}")
            clarity_guidance = next(
                item.guidance
                for item in spec.operation_logic
                if item.dimension == "clarity_allocation"
            )
            if spec.id == "color_reflective_layers":
                self.assertIn("ClarityEffect", clarity_guidance)
                self.assertIn("constraints_only", clarity_guidance)
            if spec.id == "clarity_asymmetry":
                self.assertIn("ClarityEffect", clarity_guidance)
                self.assertIn("defined_region", clarity_guidance)
        for entry in list_references():
            cautions_text = "\n".join(entry.cautions)
            for phrase in forbidden:
                self.assertNotIn(phrase, cautions_text, msg=f"{entry.id} 仍含过时表述：{phrase}")
            if entry.id == "dario_bonetto":
                self.assertIn("ClarityEffect", cautions_text)


class StyleProfileTests(unittest.TestCase):
    def test_tone_transition_and_monochrome_metrics(self) -> None:
        profile = analyze_style_profile(_gray_gradient())
        self.assertEqual(profile.source_width, 64)
        self.assertEqual(profile.source_height, 64)
        self.assertEqual(profile.analyzed_width, 64)
        self.assertTrue(profile.color.monochrome)
        self.assertAlmostEqual(profile.tone.luminance_p05, 0.047619, places=5)
        self.assertAlmostEqual(profile.tone.luminance_p95, 0.952381, places=5)
        self.assertAlmostEqual(profile.tone.deep_shadow_fraction, 0.03125, places=5)
        self.assertAlmostEqual(profile.tone.shadow_fraction, 0.25, places=5)
        self.assertAlmostEqual(profile.tone.highlight_fraction, 0.25, places=5)
        self.assertAlmostEqual(
            profile.tone.midtone_fraction,
            1.0 - profile.tone.shadow_fraction - profile.tone.highlight_fraction,
            places=6,
        )
        self.assertAlmostEqual(
            profile.tone.shadow_span,
            profile.tone.luminance_p25 - profile.tone.luminance_p05,
            places=6,
        )
        self.assertAlmostEqual(
            profile.tone.highlight_span,
            profile.tone.luminance_p95 - profile.tone.luminance_p75,
            places=6,
        )
        # 灰阶渐变：没有彩色像素，warm/cool 面积为 0，ratio 为 None。
        self.assertAlmostEqual(profile.color.warm_area_fraction, 0.0)
        self.assertAlmostEqual(profile.color.cool_area_fraction, 0.0)
        self.assertEqual(profile.color.warm_cool_area_ratio, None)
        self.assertAlmostEqual(profile.color.warm_cool_balance, 0.0)
        self.assertEqual(profile.color.hue_entropy_bits, 0.0)
        self.assertEqual(profile.color.dominant_hue_degrees, None)
        self.assertGreater(profile.tone.tonal_entropy_bits, 4.0)

        flat = analyze_style_profile(_solid(0.12))
        self.assertAlmostEqual(flat.tone.luminance_p05, 0.12, places=5)
        self.assertAlmostEqual(flat.tone.deep_shadow_fraction, 0.0)
        self.assertAlmostEqual(flat.tone.shadow_fraction, 1.0)
        deep = analyze_style_profile(_solid(0.015))
        self.assertAlmostEqual(deep.tone.deep_shadow_fraction, 1.0)
        self.assertAlmostEqual(deep.tone.luminance_p05, 0.015, places=5)
        self.assertAlmostEqual(flat.clarity.detail_energy_fine, 0.0, places=7)
        self.assertEqual(flat.clarity.center_periphery_detail_ratio, 1.0)

        # 近黑白（极低彩度）仍应被判定为单色；不能误加彩色。
        near_gray = np.full((24, 24, 3), 0.4, dtype=np.float32)
        near_gray[:, :, 0] += 0.006
        self.assertTrue(analyze_style_profile(_image(near_gray)).color.monochrome)

    def test_warm_cool_area_and_light_distribution(self) -> None:
        profile = analyze_style_profile(_warm_cool_split())
        self.assertFalse(profile.color.monochrome)
        self.assertAlmostEqual(profile.color.warm_area_fraction, 0.5, places=5)
        self.assertAlmostEqual(profile.color.cool_area_fraction, 0.5, places=5)
        self.assertAlmostEqual(profile.color.neutral_area_fraction, 0.0, places=5)
        self.assertAlmostEqual(profile.color.other_hue_area_fraction, 0.0, places=5)
        self.assertAlmostEqual(profile.color.warm_cool_area_ratio, 1.0, places=4)
        self.assertAlmostEqual(profile.color.warm_cool_balance, 0.0, places=4)
        self.assertAlmostEqual(profile.color.colored_fraction, 1.0, places=5)
        self.assertAlmostEqual(profile.color.hue_entropy_bits, 1.0, places=4)
        self.assertAlmostEqual(
            profile.color.warm_area_fraction
            + profile.color.cool_area_fraction
            + profile.color.neutral_area_fraction
            + profile.color.other_hue_area_fraction,
            1.0,
            places=5,
        )
        # 全部为中间调：高光 / 阴影冷暖比例为 0。
        self.assertEqual(profile.color.warm_highlight_fraction, 0.0)
        self.assertEqual(profile.color.cool_shadow_fraction, 0.0)

        night = analyze_style_profile(_night_window())
        self.assertAlmostEqual(night.color.warm_area_fraction, 0.2, places=5)
        self.assertAlmostEqual(night.color.cool_area_fraction, 0.8, places=5)
        self.assertAlmostEqual(night.color.warm_cool_balance, -0.6, places=4)
        self.assertAlmostEqual(night.color.warm_highlight_fraction, 1.0, places=5)
        self.assertAlmostEqual(night.color.cool_shadow_fraction, 1.0, places=5)
        self.assertAlmostEqual(night.tone.highlight_fraction, 0.2, places=5)
        self.assertAlmostEqual(night.tone.shadow_fraction, 0.8, places=5)
        self.assertAlmostEqual(night.color.warm_cool_area_ratio, 0.25, places=4)

    def test_clarity_allocation_and_mask_metrics(self) -> None:
        image, mask = _center_detail()
        masked = analyze_style_profile(image, mask)
        self.assertAlmostEqual(masked.clarity.mask_coverage, 0.25, places=3)
        self.assertGreater(masked.clarity.center_detail_energy, masked.clarity.periphery_detail_energy * 5.0)
        self.assertGreater(masked.clarity.center_periphery_detail_ratio, 5.0)
        self.assertGreater(masked.clarity.mask_detail_ratio, 5.0)
        self.assertIsNotNone(masked.clarity.mask_detail_energy)
        self.assertIsNotNone(masked.clarity.nonmask_detail_energy)
        self.assertAlmostEqual(
            masked.clarity.detail_share_shadow
            + masked.clarity.detail_share_midtone
            + masked.clarity.detail_share_highlight,
            1.0,
            places=5,
        )
        self.assertAlmostEqual(masked.clarity.detail_share_midtone, 1.0, places=3)
        self.assertGreater(masked.clarity.detail_energy_fine, 0.0)
        self.assertGreater(masked.clarity.detail_energy_coarse, 0.0)

        unmasked = analyze_style_profile(image)
        self.assertIsNone(unmasked.clarity.mask_coverage)
        self.assertIsNone(unmasked.clarity.mask_detail_energy)
        self.assertIsNone(unmasked.clarity.nonmask_detail_energy)
        self.assertIsNone(unmasked.clarity.mask_detail_ratio)
        self.assertAlmostEqual(
            unmasked.clarity.center_periphery_detail_ratio,
            masked.clarity.center_periphery_detail_ratio,
            places=5,
        )

        # 全零蒙版：coverage=0，但内外侧不可同时计算 → mask_ratio 为 None。
        zero_mask = Mask(np.zeros((64, 64), dtype=np.float32))
        zero_profile = analyze_style_profile(image, zero_mask)
        self.assertEqual(zero_profile.clarity.mask_coverage, 0.0)
        self.assertIsNone(zero_profile.clarity.mask_detail_energy)
        self.assertIsNone(zero_profile.clarity.mask_detail_ratio)

    def test_profile_registry_json_and_validation(self) -> None:
        profile = analyze_style_profile(_center_detail()[0])
        metrics = profile.to_metrics()
        self.assertEqual(set(metrics), set(METRIC_INFO))
        self.assertEqual(len(metrics), 52)
        for metric in METRIC_INFO:
            self.assertIn(metric, metrics)
            self.assertEqual(profile.metric(metric), metrics[metric])
        with self.assertRaises(StyleProfileError):
            profile.metric("tone.unknown")
        payload = profile.to_dict()
        restored = json.loads(profile.to_json())
        self.assertEqual(restored, payload)
        json.dumps(payload, ensure_ascii=False, allow_nan=False)

        self.assertEqual(DEFAULT_MAX_SIDE, 1024)
        wide = _solid(0.5, height=100, width=200)
        resized = StyleProfileAnalyzer(max_side=64).analyze(wide)
        self.assertEqual((resized.source_width, resized.source_height), (200, 100))
        self.assertEqual((resized.analyzed_width, resized.analyzed_height), (64, 32))
        full = StyleProfileAnalyzer(max_side=1024).analyze(wide)
        self.assertEqual((full.analyzed_width, full.analyzed_height), (200, 100))

        with self.assertRaises(StyleProfileError):
            StyleProfileAnalyzer(max_side=10)
        with self.assertRaises(StyleProfileError):
            StyleProfileAnalyzer(max_side=10000)
        with self.assertRaises(TypeError):
            StyleProfileAnalyzer().analyze("not-an-image")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            StyleProfileAnalyzer().analyze(wide, "not-a-mask")  # type: ignore[arg-type]
        small_mask = Mask(np.zeros((10, 10), dtype=np.float32))
        with self.assertRaises(StyleProfileError):
            StyleProfileAnalyzer().analyze(wide, small_mask)
        with self.assertRaises(StyleProfileError):
            analyze_style_profile(wide, max_side=32)


class CalibrationTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.addCleanup(self._temporary.cleanup)

    def _mono_references(self) -> tuple[ImageData, ...]:
        return (
            _solid(0.08, 40, 40),
            _solid(0.12, 40, 40),
            _solid(0.16, 40, 40),
            _gray_gradient(40, 40),
        )

    def test_calibrate_check_pass_fail_roundtrip(self) -> None:
        references = self._mono_references()
        calibration = calibrate_substyle("mono_quiet", references, source_note="unit-test")
        self.assertEqual(calibration.substyle_id, "mono_quiet")
        self.assertEqual(calibration.source_count, 4)
        self.assertEqual(calibration.source_note, "unit-test")
        self.assertEqual(calibration.coverage_status, "complete")
        self.assertEqual(calibration.missing_metrics, ())
        self.assertEqual(calibration.metrics["color.monochrome"].required_value, True)
        self.assertEqual(calibration.metrics["color.monochrome"].true_fraction, 1.0)
        # 少于 8 张的提醒存在，但不会阻止校准。
        self.assertTrue(any("参考样本仅" in warning for warning in calibration.warnings))
        p05 = calibration.metrics["tone.luminance_p05"]
        self.assertIsNotNone(p05.minimum)
        self.assertIsNotNone(p05.maximum)
        self.assertLessEqual(p05.minimum, p05.maximum)
        self.assertAlmostEqual(p05.maximum, 0.16, places=5)

        # 保存 / 加载往返，不写入图片路径。
        path = self.root / "calibration.json"
        calibration.save(path)
        text = path.read_text(encoding="utf-8")
        self.assertNotIn(str(self.root), text)
        loaded = SubstyleCalibration.load(path)
        self.assertEqual(loaded, calibration)
        self.assertEqual(loaded.to_dict()["coverage"]["status"], "complete")
        self.assertEqual(loaded.to_dict()["schema_version"], CALIBRATION_SCHEMA_VERSION)
        self.assertEqual(load_calibration(path).substyle_id, "mono_quiet")

        # 用参考图中的一张检查应当通过。
        candidate = references[0]
        check = check_substyle("mono_quiet", calibration, candidate)
        self.assertEqual(check.status, "pass")
        self.assertEqual(check.failed_count, 0)
        self.assertEqual(check.unknown_count, 0)
        self.assertEqual(check.passed_count, len(get_substyle("mono_quiet").key_metrics))
        payload = check.to_dict()
        self.assertEqual(payload["counts"]["pass"], len(check.results))
        self.assertIn("profile", payload)
        json.dumps(payload, ensure_ascii=False, allow_nan=False)
        lines = "\n".join(check.describe_lines())
        self.assertIn("通过", lines)
        self.assertIn("不等于审美判断", lines)
        self.assertIn("校准来源", lines)

        # 彩色图不满足黑白约束，且亮度超出范围 → fail。
        failed = check_substyle("mono_quiet", calibration, _warm_cool_split())
        self.assertEqual(failed.status, "fail")
        self.assertGreater(failed.failed_count, 0)
        monochrome_result = next(
            item for item in failed.results if item.metric == "color.monochrome"
        )
        self.assertEqual(monochrome_result.status, "fail")
        self.assertEqual(monochrome_result.observed, False)
        self.assertIn("未通过", "\n".join(failed.describe_lines()))

    def test_mixed_bool_is_unknown_and_partial(self) -> None:
        calibration = calibrate_substyle(
            "mono_quiet",
            (_solid(0.1, 32, 32), _warm_cool_split()),
        )
        monochrome = calibration.metrics["color.monochrome"]
        self.assertIsNone(monochrome.required_value)
        self.assertGreater(monochrome.true_fraction, 0.0)
        self.assertLess(monochrome.true_fraction, 1.0)
        self.assertTrue(any("不一致" in warning for warning in calibration.warnings))

        check = check_substyle("mono_quiet", calibration, _solid(0.1, 32, 32))
        self.assertEqual(check.status, "partial")
        result = next(item for item in check.results if item.metric == "color.monochrome")
        self.assertEqual(result.status, "unknown")
        self.assertIsNone(result.required_value)
        self.assertGreaterEqual(check.unknown_count, 1)

    def test_clarity_asymmetry_requires_masks_and_reports_partial(self) -> None:
        image_a, mask_a = _center_detail()
        image_b, mask_b = _center_detail()
        # 微调第二张的亮度，避免两个参考完全一样。
        pixels_b = np.asarray(image_b.pixels).copy()
        pixels_b = np.clip(pixels_b * 1.05, 0.0, 1.0).astype(np.float32)
        image_b = _image(pixels_b)

        with_masks = calibrate_substyle(
            "clarity_asymmetry",
            (image_a, image_b),
            masks=(mask_a, mask_b),
        )
        self.assertEqual(with_masks.coverage_status, "complete")
        self.assertIn("clarity.mask_detail_ratio", with_masks.metrics)
        self.assertTrue(any("参考样本仅" in warning for warning in with_masks.warnings))

        passed = check_substyle("clarity_asymmetry", with_masks, image_a, mask_a)
        self.assertEqual(passed.status, "pass")

        # 没有蒙版：mask_* 无法计算 → 不能伪装成通过。
        partial = check_substyle("clarity_asymmetry", with_masks, image_a)
        self.assertEqual(partial.status, "partial")
        mask_result = next(
            item for item in partial.results if item.metric == "clarity.mask_detail_ratio"
        )
        self.assertEqual(mask_result.status, "unknown")
        self.assertIsNone(mask_result.observed)
        self.assertGreaterEqual(partial.unknown_count, 1)
        self.assertEqual(partial.failed_count, 0)

        # 校准参考集本身没有蒙版：mask_* 未校准，coverage partial；检查也无法通过。
        without_masks = calibrate_substyle(
            "clarity_asymmetry", (image_a, image_b)
        )
        self.assertEqual(without_masks.coverage_status, "partial")
        self.assertIn("clarity.mask_detail_ratio", without_masks.missing_metrics)
        self.assertTrue(
            any("蒙版" in warning for warning in without_masks.warnings)
        )
        unchecked = check_substyle(
            "clarity_asymmetry", without_masks, image_a, mask_a
        )
        self.assertEqual(unchecked.status, "partial")
        uncalibrated = next(
            item for item in unchecked.results if item.metric == "clarity.mask_detail_ratio"
        )
        self.assertEqual(uncalibrated.status, "unknown")
        self.assertIn("未在参考集中校准", uncalibrated.reason)

    def test_calibration_input_validation_and_mismatch_errors(self) -> None:
        image_a, mask_a = _center_detail()
        with self.assertRaises(SubstyleError):
            calibrate_substyle("unknown_substyle", [image_a])
        with self.assertRaises(CalibrationError):
            calibrate_substyle("mono_quiet", [])
        with self.assertRaises(CalibrationError):
            calibrate_substyle("mono_quiet", [image_a], masks=[])
        with self.assertRaises(CalibrationError):
            calibrate_substyle("mono_quiet", [image_a], masks=[mask_a, mask_a])
        with self.assertRaises(CalibrationError):
            calibrate_substyle("mono_quiet", [image_a], masks=[Mask(np.zeros((10, 10), np.float32))])
        with self.assertRaises(CalibrationError):
            calibrate_substyle("mono_quiet", [self.root / "missing.png"])
        with self.assertRaises(TypeError):
            calibrate_substyle("mono_quiet", "not-a-sequence")  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            calibrate_substyle("mono_quiet", [image_a], source_note=123)  # type: ignore[arg-type]
        with self.assertRaises(StyleProfileError):
            calibrate_substyle("mono_quiet", [image_a], max_side=10)

        calibration = calibrate_substyle("mono_quiet", [image_a, _solid(0.2)])
        with self.assertRaises(CalibrationError):
            check_substyle("mono_light_street", calibration, image_a)
        with self.assertRaises(CalibrationError):
            check_substyle(
                "mono_quiet",
                calibration,
                image_a,
                analyzer=StyleProfileAnalyzer(max_side=512),
            )
        with self.assertRaises(TypeError):
            check_substyle("mono_quiet", "not-calibration", image_a)  # type: ignore[arg-type]
        with self.assertRaises(TypeError):
            check_substyle("mono_quiet", calibration, 123)  # type: ignore[arg-type]
        with self.assertRaises(CalibrationError):
            check_substyle("mono_quiet", calibration, self.root / "missing.png")
        with self.assertRaises(CalibrationError):
            check_substyle("mono_quiet", calibration, image_a, mask=Mask(np.zeros((8, 8), np.float32)))

    def test_calibration_file_validation_and_tamper_detection(self) -> None:
        calibration = calibrate_substyle("mono_quiet", self._mono_references())
        payload = calibration.to_dict()

        def parse_modified(change) -> None:
            modified = json.loads(json.dumps(payload))
            change(modified)
            with self.assertRaises(CalibrationError):
                SubstyleCalibration.from_dict(modified)

        parse_modified(lambda data: data.__setitem__("schema_version", "wrong/1"))
        parse_modified(lambda data: data.__setitem__("substyle_id", "unknown"))
        parse_modified(lambda data: data.pop("metrics"))
        parse_modified(
            lambda data: data["metrics"]["tone.luminance_p05"].__setitem__("minimum", 9.0)
        )
        parse_modified(
            lambda data: data["metrics"]["tone.luminance_p05"].__setitem__("maximum", 0.0)
        )
        parse_modified(
            lambda data: data["metrics"]["tone.luminance_p05"].__setitem__("kind", "bool")
        )
        parse_modified(
            lambda data: data["metrics"]["tone.luminance_p05"].__setitem__("count", 0)
        )
        parse_modified(
            lambda data: data["metrics"]["tone.luminance_p05"].__setitem__("metric", "tone.other")
        )
        parse_modified(
            lambda data: data["metrics"].__setitem__(
                "color.warm_area_fraction",
                {
                    "metric": "color.warm_area_fraction",
                    "kind": "numeric",
                    "count": 4,
                    "missing_count": 0,
                    "minimum": 0.0,
                    "maximum": 1.0,
                    "mean": 0.5,
                    "std": 0.1,
                    "p25": 0.2,
                    "median": 0.5,
                    "p75": 0.8,
                },
            )
        )
        parse_modified(
            lambda data: data["metrics"]["color.monochrome"].__setitem__("required_value", "yes")
        )

        with self.assertRaises(CalibrationError):
            load_calibration(self.root / "missing.json")
        bad_json = self.root / "bad.json"
        bad_json.write_text("{not json", encoding="utf-8")
        with self.assertRaises(CalibrationError):
            load_calibration(bad_json)
        directory = self.root / "a-dir"
        directory.mkdir()
        with self.assertRaises(CalibrationError):
            calibration.save(directory)

        # 手工构造也做基本校验。
        with self.assertRaises(CalibrationError):
            MetricCalibration("tone.luminance_p05", "numeric", 1, 0)
        with self.assertRaises(CalibrationError):
            MetricCalibration("tone.luminance_p05", "bool", 1, 0)
        with self.assertRaises(CalibrationError):
            SubstyleCalibration(
                substyle_id="mono_quiet",
                created_at="2026-01-01T00:00:00+00:00",
                source_count=1,
                source_note="",
                analyzer_max_side=1024,
                metrics={},
            )

    def test_directory_calibration_and_mask_resolution(self) -> None:
        refs_dir = self.root / "refs"
        masks_dir = self.root / "masks"
        refs_dir.mkdir()
        masks_dir.mkdir()
        image_a, mask_a = _center_detail()
        image_b, mask_b = _center_detail()
        # 不同亮度，便于包络覆盖。
        pixels_b = np.clip(np.asarray(image_b.pixels) * 1.08, 0.0, 1.0).astype(np.float32)
        image_b = _image(pixels_b)
        save_image(image_a, refs_dir / "a.png")
        save_image(image_b, refs_dir / "b.png")
        save_image(image_a, refs_dir / "c.jpg", quality=98)  # 也支持 JPEG 参考图
        MaskManager.save(mask_a, masks_dir / "a.png")
        MaskManager.save(mask_b, masks_dir / "b.png")
        # c.jpg 没有蒙版，用于验证缺失蒙版时的提醒。

        paths = collect_image_paths(refs_dir)
        self.assertEqual([path.name for path in paths], ["a.png", "b.png", "c.jpg"])
        resolved = resolve_mask_paths(paths, masks_dir)
        self.assertEqual([path.name if path else None for path in resolved], ["a.png", "b.png", None])

        calibration = calibrate_substyle_directory(
            "clarity_asymmetry",
            refs_dir,
            mask_directory=masks_dir,
            source_note="directory-test",
        )
        self.assertEqual(calibration.source_count, 3)
        self.assertEqual(calibration.source_note, "directory-test")
        # 3 张里 1 张缺蒙版 → mask 指标只基于 2 张，并给出缺失提醒。
        mask_ratio = calibration.metrics["clarity.mask_detail_ratio"]
        self.assertEqual(mask_ratio.count, 2)
        self.assertEqual(mask_ratio.missing_count, 1)
        self.assertTrue(any("缺失" in warning for warning in calibration.warnings))
        self.assertEqual(calibration.coverage_status, "complete")
        saved = self.root / "dir_cal.json"
        save_calibration(calibration, saved)
        self.assertTrue(saved.exists())
        # 文件不包含临时目录 / 图片名。
        self.assertNotIn(str(self.root), saved.read_text(encoding="utf-8"))
        self.assertNotIn("a.png", saved.read_text(encoding="utf-8"))

        # 无 mask 目录 / 空目录 / 不存在目录。
        with self.assertRaises(CalibrationError):
            calibrate_substyle_directory("mono_quiet", self.root / "missing")
        empty = self.root / "empty"
        empty.mkdir()
        with self.assertRaises(CalibrationError):
            collect_image_paths(empty)
        with self.assertRaises(CalibrationError):
            resolve_mask_paths(paths, self.root / "missing_masks")


class SubstyleCliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.addCleanup(self._temporary.cleanup)
        self.refs = self.root / "refs"
        self.refs.mkdir()
        for index, value in enumerate((0.08, 0.12, 0.16)):
            save_image(_solid(value, 40, 40), self.refs / f"ref{index}.png")
        self.candidate = self.root / "candidate.png"
        save_image(_solid(0.1, 40, 40), self.candidate)
        self.color_candidate = self.root / "color.png"
        save_image(_warm_cool_split(), self.color_candidate)
        self.calibration_path = self.root / "calibration.json"

    def test_list_and_profile_json(self) -> None:
        code, stdout, stderr = _run_cli(["substyle", "list", "--json"])
        self.assertEqual(code, 0, stderr)
        self.assertEqual(stderr, "")
        payload = json.loads(stdout)
        self.assertEqual(len(payload["references"]), 9)
        self.assertEqual(len(payload["substyles"]), 7)
        self.assertIn("不是参数标签", payload["note"])
        self.assertEqual(payload["substyles"][3]["id"], "clarity_asymmetry")

        code, stdout, stderr = _run_cli(["substyle", "list"])
        self.assertEqual(code, 0, stderr)
        self.assertIn("mono_quiet", stdout)
        self.assertIn("saul_leiter_instagram", stdout)
        self.assertIn("constraints_only", stdout)
        self.assertIn("https://www.instagram.com/rui_palha/", stdout)

        code, stdout, stderr = _run_cli(
            ["substyle", "profile", str(self.candidate), "--json"]
        )
        self.assertEqual(code, 0, stderr)
        self.assertEqual(stderr, "")
        payload = json.loads(stdout)
        self.assertEqual(payload["source_width"], 40)
        self.assertIn("tone", payload)
        self.assertIn("clarity", payload)
        self.assertIn("color", payload)

        code, stdout, stderr = _run_cli(["substyle", "profile", str(self.candidate)])
        self.assertEqual(code, 0, stderr)
        self.assertIn("影调与暗部过渡", stdout)
        self.assertIn("清晰度分配", stdout)
        self.assertIn("color.monochrome", stdout)

    def test_calibrate_and_check_exit_codes(self) -> None:
        code, stdout, stderr = _run_cli(
            [
                "substyle",
                "calibrate",
                "mono_quiet",
                str(self.refs),
                "--output",
                str(self.calibration_path),
            ]
        )
        self.assertEqual(code, 0, stderr)
        self.assertEqual(stderr, "")
        self.assertIn("校准文件已保存", stdout)
        self.assertTrue(self.calibration_path.exists())
        calibration = load_calibration(self.calibration_path)
        self.assertEqual(calibration.substyle_id, "mono_quiet")

        # 通过：退出 0；--json 输出纯净 JSON。
        code, stdout, stderr = _run_cli(
            [
                "substyle",
                "check",
                "mono_quiet",
                str(self.calibration_path),
                str(self.candidate),
                "--json",
            ]
        )
        self.assertEqual(code, 0, stderr)
        self.assertEqual(stderr, "")
        payload = json.loads(stdout)
        self.assertEqual(payload["status"], "pass")
        self.assertEqual(payload["counts"]["fail"], 0)

        # 不通过：退出 2。
        code, stdout, stderr = _run_cli(
            [
                "substyle",
                "check",
                "mono_quiet",
                str(self.calibration_path),
                str(self.color_candidate),
            ]
        )
        self.assertEqual(code, 2, stderr)
        self.assertEqual(stderr, "")
        self.assertIn("未通过", stdout)
        self.assertIn("✗", stdout)

        # 部分评估：退出 3；例如没有提供蒙版的 clarity_asymmetry。
        no_mask_cal = self.root / "clarity_cal.json"
        code, stdout, stderr = _run_cli(
            [
                "substyle",
                "calibrate",
                "clarity_asymmetry",
                str(self.refs),
                "--output",
                str(no_mask_cal),
            ]
        )
        self.assertEqual(code, 0, stderr)
        self.assertIn("partial", stdout)
        code, stdout, stderr = _run_cli(
            [
                "substyle",
                "check",
                "clarity_asymmetry",
                str(no_mask_cal),
                str(self.candidate),
            ]
        )
        self.assertEqual(code, 3, stderr)
        self.assertIn("部分评估", stdout)

    def test_cli_errors(self) -> None:
        code, stdout, stderr = _run_cli(["substyle", "calibrate", "unknown", str(self.refs)])
        self.assertEqual(code, 1)
        self.assertIn("错误", stderr)
        self.assertEqual(stdout, "")

        code, stdout, stderr = _run_cli(
            ["substyle", "check", "mono_quiet", str(self.root / "missing.json"), str(self.candidate)]
        )
        self.assertEqual(code, 1)
        self.assertIn("错误", stderr)

        code, stdout, stderr = _run_cli(
            ["substyle", "profile", str(self.root / "missing.png")]
        )
        self.assertEqual(code, 1)
        self.assertIn("错误", stderr)

        code, stdout, stderr = _run_cli(
            ["substyle", "check", "mono_quiet", str(self.calibration_path), str(self.candidate)]
        )
        # 校准文件不存在（尚未生成）→ 命令错误，而不是检查未通过。
        self.assertEqual(code, 1)
        self.assertIn("错误", stderr)


if __name__ == "__main__":
    unittest.main()
