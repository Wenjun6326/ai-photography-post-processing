"""第十一阶段测试：抗压缩块清晰度、双层软 IQR 校准、子风格主导总控、TrainingSample 1.1 与 Agent 闭环。"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import cv2
import numpy as np

from ai_photography import (
    CALIBRATION_SCHEMA_VERSION,
    MASK_SOURCE_TYPES,
    MASK_SUBJECT_ROLES,
    METRIC_ROLES,
    SCHEMA_VERSION,
    AgentToolbox,
    AutoMaskPlanner,
    ContentGuard,
    ContentPolicyError,
    DirectoryMaskProvider,
    Editor,
    ExposureAdjustment,
    Feedback,
    ImageData,
    Mask,
    MaskAsset,
    MaskManager,
    ProjectManager,
    SubstyleCalibration,
    TrainingDataError,
    TrainingDataset,
    TrainingSample,
    __version__,
    analyze_style_profile,
    apply_auto_plan,
    apply_look,
    apply_substyle,
    build_substyle_plan,
    calibrate_substyle,
    check_substyle,
    get_substyle,
    list_substyles,
    load_image,
    save_image,
    substyle_names,
)
from ai_photography.tests._helpers import make_image
from examples.generate_sample import generate_sample_image
from main import main as cli_main


def _make_textured_scene(height: int = 96, width: int = 96) -> tuple[ImageData, Mask]:
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    base = np.full((height, width, 3), 0.48, dtype=np.float32)
    center = (np.abs(yy - (height - 1) / 2.0) < height / 4.0) & (
        np.abs(xx - (width - 1) / 2.0) < width / 4.0
    )
    mid_wave = 0.5 + 0.25 * np.sin(xx * np.pi / 4.0) * np.sin(yy * np.pi / 4.0)
    base[center] = mid_wave[center, np.newaxis]
    nyquist_noise = 0.48 + 0.03 * (((yy.astype(np.int32) + xx.astype(np.int32)) % 2) * 2 - 1)
    base[~center] = nyquist_noise[~center, np.newaxis]
    return make_image(np.clip(base, 0.0, 1.0)), Mask(center.astype(np.float32), "defined_region")


def _make_night_scene(height: int = 64, width: int = 64) -> ImageData:
    pixels = np.zeros((height, width, 3), dtype=np.float32)
    pixels[:, :] = (0.06, 0.09, 0.16)
    pixels[8:22, 16:48] = (0.95, 0.72, 0.32)
    pixels[36:52, 8:20] = (0.82, 0.14, 0.12)
    return make_image(pixels)


def _run_cli(arguments: list[str]) -> tuple[int, str, str]:
    stdout = io.StringIO()
    stderr = io.StringIO()
    with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
        try:
            exit_code = cli_main(arguments)
        except SystemExit as exc:
            exit_code = int(exc.code) if isinstance(exc.code, int) else 1
    return exit_code, stdout.getvalue(), stderr.getvalue()


class AntiBlockClarityAndTwoTierCalibrationTests(unittest.TestCase):
    def test_mid_frequency_bandpass_suppresses_high_freq_and_jpeg_block_artifacts(self) -> None:
        image, mask = _make_textured_scene()
        profile = analyze_style_profile(image, mask)
        self.assertIsNotNone(profile.clarity.mask_detail_ratio)
        self.assertEqual(profile.clarity.masked_in_out_ratio, profile.clarity.mask_detail_ratio)
        assert profile.clarity.masked_in_out_ratio is not None
        self.assertGreater(profile.clarity.masked_in_out_ratio, 4.0)
        self.assertGreater(profile.clarity.center_periphery_detail_ratio, 4.0)

        with tempfile.TemporaryDirectory() as tmp:
            jpg_path = Path(tmp) / "recompressed.jpg"
            save_image(image, jpg_path, quality=65)
            reloaded = load_image(jpg_path)
            reloaded_profile = analyze_style_profile(reloaded, mask)
            assert reloaded_profile.clarity.masked_in_out_ratio is not None
            self.assertGreater(reloaded_profile.clarity.masked_in_out_ratio, 3.0)

        yy, xx = np.mgrid[0:64, 0:64]
        block_grid = np.full((64, 64, 3), 0.5, dtype=np.float32)
        block_grid[(yy % 8 == 0) | (xx % 8 == 0)] = 0.54
        ringing_profile = analyze_style_profile(make_image(block_grid))
        self.assertLess(ringing_profile.clarity.detail_energy_fine, profile.clarity.mask_detail_energy or 1.0)

    def test_two_tier_metric_roles_cover_all_substyles(self) -> None:
        for spec in list_substyles():
            self.assertEqual(spec.implementation_status, "recipe_available")
            self.assertTrue(spec.scene_admission_metrics)
            self.assertTrue(spec.adjustable_metrics)
            scene_set = set(spec.scene_admission_metrics)
            adj_set = set(spec.adjustable_metrics)
            self.assertEqual(scene_set & adj_set, set())
            self.assertEqual(scene_set | adj_set, set(spec.key_metrics))
            for metric in spec.key_metrics:
                self.assertIn(spec.metric_role(metric), METRIC_ROLES)
            payload = spec.to_dict()
            self.assertEqual(payload["scene_admission_metrics"], list(spec.scene_admission_metrics))
            self.assertEqual(payload["adjustable_metrics"], list(spec.adjustable_metrics))

    def test_soft_iqr_calibration_v11_deviation_score_and_v10_backward_compat(self) -> None:
        levels = (0.10, 0.12, 0.14, 0.16, 0.18, 0.20, 0.22, 0.24)
        refs = [make_image(np.full((32, 32, 3), val, dtype=np.float32)) for val in levels]
        calibration = calibrate_substyle("mono_quiet", refs, source_note="iqr-test")
        self.assertEqual(calibration.schema_version, CALIBRATION_SCHEMA_VERSION)
        p05 = calibration.metrics["tone.luminance_p05"]
        self.assertIsNotNone(p05.p10)
        self.assertIsNotNone(p05.p25)
        self.assertIsNotNone(p05.p75)
        self.assertIsNotNone(p05.p90)
        assert p05.p10 is not None and p05.p25 is not None and p05.p75 is not None and p05.p90 is not None
        self.assertLessEqual(p05.minimum or 0.0, p05.p10)
        self.assertLessEqual(p05.p10, p05.p25)
        self.assertLessEqual(p05.p25, p05.p75)
        self.assertLessEqual(p05.p75, p05.p90)
        self.assertLessEqual(p05.p90, p05.maximum or 1.0)

        core_candidate = make_image(np.full((32, 32, 3), 0.17, dtype=np.float32))
        core_check = check_substyle("mono_quiet", calibration, core_candidate)
        self.assertEqual(core_check.status, "pass")
        self.assertIsNotNone(core_check.deviation_score)
        assert core_check.deviation_score is not None
        self.assertAlmostEqual(core_check.deviation_score, 0.0, places=6)
        assert core_check.scene_admission is not None and core_check.adjustable_targets is not None
        self.assertEqual(core_check.scene_admission.role, "scene_admission")
        self.assertEqual(core_check.adjustable_targets.role, "adjustable")
        self.assertEqual(core_check.scene_admission.status, "pass")
        self.assertEqual(core_check.adjustable_targets.status, "pass")

        near_edge = make_image(np.full((32, 32, 3), 0.25, dtype=np.float32))
        far_edge = make_image(np.full((32, 32, 3), 0.65, dtype=np.float32))
        near_check = check_substyle("mono_quiet", calibration, near_edge)
        far_check = check_substyle("mono_quiet", calibration, far_edge)
        assert near_check.deviation_score is not None and far_check.deviation_score is not None
        self.assertGreater(near_check.deviation_score, 0.0)
        self.assertGreater(far_check.deviation_score, near_check.deviation_score)

        legacy_payload = calibration.to_dict()
        legacy_payload["schema_version"] = "substyle-calibration/1"
        for item in legacy_payload["metrics"].values():
            item.pop("p10", None)
            item.pop("p90", None)
        loaded_legacy = SubstyleCalibration.from_dict(legacy_payload)
        self.assertEqual(loaded_legacy.schema_version, "substyle-calibration/1")
        legacy_check = check_substyle("mono_quiet", loaded_legacy, core_candidate)
        self.assertEqual(legacy_check.status, "pass")
        self.assertIsNotNone(legacy_check.scene_admission)
        self.assertIsNotNone(legacy_check.adjustable_targets)


class SubstyleDriverAndReplacementTests(unittest.TestCase):
    def test_auto_mask_planner_detect_regions_and_defined_region_provider(self) -> None:
        scene = generate_sample_image(width=120, height=80)
        explicit_mask = MaskManager.create_rectangular(120, 80, 30, 20, 90, 60, name="subject_box")
        planner = AutoMaskPlanner()
        regions, skipped, mono = planner.detect_regions(
            scene,
            subjects=("defined_region", "foreground"),
            defined_region_mask=explicit_mask,
        )
        self.assertFalse(mono)
        keys = [region.key for region in regions]
        self.assertIn("defined_region", keys)
        self.assertNotIn("sky", keys)
        self.assertNotIn("plant", keys)

        with tempfile.TemporaryDirectory() as tmp:
            mask_dir = Path(tmp) / "masks"
            mask_dir.mkdir()
            MaskManager.save(explicit_mask, mask_dir / "defined_region.png")
            provider = DirectoryMaskProvider(mask_dir)
            dir_planner = AutoMaskPlanner(provider=provider, fallback_to_heuristic=False)
            dir_regions, _, _ = dir_planner.detect_regions(scene, subjects=("defined_region",))
            self.assertEqual([region.key for region in dir_regions], ["defined_region"])
            self.assertEqual(dir_regions[0].method, "provider:directory")

    def test_all_seven_substyles_build_and_apply_cleanly(self) -> None:
        scene = generate_sample_image(width=96, height=64)
        defined_mask = MaskManager.create_rectangular(96, 64, 24, 16, 72, 48, name="focus")
        for substyle_id in substyle_names():
            with self.subTest(substyle_id=substyle_id):
                editor = Editor(scene)
                plan, node_ids = apply_substyle(
                    editor,
                    substyle_id,
                    strength=1.0,
                    defined_region_mask=defined_mask,
                )
                self.assertEqual(plan.substyle_id, substyle_id)
                self.assertGreater(len(node_ids), 0)
                rendered = editor.render()
                self.assertEqual((rendered.width, rendered.height), (96, 64))
                self.assertTrue(np.isfinite(rendered.pixels).all())
                if substyle_id in ("mono_quiet", "mono_light_street"):
                    self.assertTrue(analyze_style_profile(rendered).color.monochrome)
                if substyle_id == "clarity_asymmetry":
                    clarity_nodes = [
                        node for node in editor.nodes if node.adjustment.type_name == "clarity"
                    ]
                    self.assertEqual(len(clarity_nodes), 1)
                    self.assertIsNotNone(clarity_nodes[0].mask)
                json.dumps(plan.to_dict(), ensure_ascii=False, allow_nan=False)

        no_mask_plan = build_substyle_plan("clarity_asymmetry", scene)
        self.assertFalse(any(step.operation.type_name == "clarity" for step in no_mask_plan.steps))
        self.assertTrue(any("defined_region" in item for item in no_mask_plan.skipped))

    def test_switching_substyles_and_looks_replaces_base_nodes_without_double_stacking(self) -> None:
        scene = _make_night_scene()
        editor = Editor(scene)
        manual_id = editor.add_adjustment(ExposureAdjustment(exposure_ev=0.2))

        _, first_ids = apply_substyle(editor, "mono_quiet", strength=1.0)
        self.assertEqual(sum(1 for node in editor.nodes if node.adjustment.type_name == "filmic_tone"), 1)
        self.assertIn(manual_id, [node.id for node in editor.nodes])

        _, second_ids = apply_substyle(editor, "night_cold_warm", strength=1.0)
        self.assertEqual(sum(1 for node in editor.nodes if node.adjustment.type_name == "filmic_tone"), 1)
        self.assertIn(manual_id, [node.id for node in editor.nodes])
        for old_id in first_ids:
            self.assertNotIn(old_id, [node.id for node in editor.nodes])
        for new_id in second_ids:
            self.assertIn(new_id, [node.id for node in editor.nodes])

        look_ids = apply_look(editor, "golden", strength=0.9)
        self.assertEqual(sum(1 for node in editor.nodes if node.adjustment.type_name == "filmic_tone"), 1)
        self.assertIn(manual_id, [node.id for node in editor.nodes])
        self.assertEqual(len(editor.nodes), 1 + len(look_ids))

        editor_append = Editor(scene)
        apply_look(editor_append, "natural", strength=0.8)
        apply_look(editor_append, "filmic", strength=0.8, replace_existing_style=False)
        self.assertEqual(
            sum(1 for node in editor_append.nodes if node.adjustment.type_name == "filmic_tone"), 2
        )

    def test_substyle_guard_preflight_is_atomic_and_group_persists_in_project(self) -> None:
        scene = _make_night_scene()
        restricted = Editor(scene, guard=ContentGuard(allowed_effect_families=("tone",)))
        manual_id = restricted.add_adjustment(ExposureAdjustment(exposure_ev=0.1))
        with self.assertRaises(ContentPolicyError):
            apply_substyle(restricted, "night_cold_warm")
        self.assertEqual([node.id for node in restricted.nodes], [manual_id])

        with tempfile.TemporaryDirectory() as tmp:
            with ProjectManager(Path(tmp) / "store") as manager:
                editor = Editor(scene)
                apply_substyle(editor, "night_cyan_orange")
                info = manager.create_project("stage11-group-test", editor)
                reloaded = manager.load_editor(info.id)
                self.assertEqual(
                    [node.group for node in reloaded.nodes],
                    [node.group for node in editor.nodes],
                )
                self.assertTrue(
                    all(node.group == "style:substyle:night_cyan_orange" for node in reloaded.nodes)
                )


class TrainingSchemaV11AndPairwiseExportTests(unittest.TestCase):
    def test_schema_v11_roundtrip_and_v10_backward_compatibility(self) -> None:
        self.assertEqual(SCHEMA_VERSION, "1.1")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scene = generate_sample_image(width=96, height=64)
            editor = Editor(scene)
            apply_substyle(editor, "complex_color_layers")
            dataset = TrainingDataset(root / "dataset")
            sample = dataset.add_sample(
                editor,
                feedback=Feedback(rating=5, tags=("street",), notes="rich layers"),
                split="train",
                substyle_id="complex_color_layers",
                include_style_profile=True,
                comparison_group_id="cmp_demo_01",
                candidate_rank=1,
            )
            self.assertEqual(sample.schema_version, "1.1")
            self.assertEqual(sample.substyle_id, "complex_color_layers")
            self.assertEqual(sample.comparison_group_id, "cmp_demo_01")
            self.assertEqual(sample.candidate_rank, 1)
            self.assertIsNotNone(sample.style_profile)
            assert sample.style_profile is not None
            self.assertIn("tone", sample.style_profile)
            self.assertIn("clarity", sample.style_profile)
            self.assertIn("color", sample.style_profile)
            if sample.masks:
                for mask_asset in sample.masks:
                    self.assertIn(mask_asset.subject_role, MASK_SUBJECT_ROLES)
                    self.assertIn(mask_asset.source_type, MASK_SOURCE_TYPES)

            loaded_samples = list(dataset.iter_samples())
            self.assertEqual(len(loaded_samples), 1)
            self.assertEqual(loaded_samples[0], sample)

            legacy_dict = sample.to_dict()
            legacy_dict["schema_version"] = "1.0"
            for field_name in ("substyle_id", "style_profile", "comparison_group_id", "candidate_rank"):
                legacy_dict.pop(field_name, None)
            for mask_dict in legacy_dict["masks"]:
                mask_dict.pop("subject_role", None)
                mask_dict.pop("source_type", None)
            restored_v10 = TrainingSample.from_dict(legacy_dict)
            self.assertEqual(restored_v10.schema_version, "1.0")
            self.assertIsNone(restored_v10.substyle_id)
            self.assertIsNone(restored_v10.style_profile)
            self.assertIsNone(restored_v10.comparison_group_id)
            self.assertIsNone(restored_v10.candidate_rank)

            with self.assertRaises(TrainingDataError):
                MaskAsset("masks/m.png", "a" * 64, "m", 10, 10, 0.5, subject_role="invalid")
            with self.assertRaises(TrainingDataError):
                MaskAsset("masks/m.png", "a" * 64, "m", 10, 10, 0.5, source_type="alien")

    def test_pairwise_comparison_group_export_in_dataset_and_project_manager(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scene = _make_night_scene()
            editor_a = Editor(scene)
            apply_substyle(editor_a, "night_cold_warm")
            editor_b = Editor(scene)
            apply_substyle(editor_b, "night_cyan_orange")

            dataset = TrainingDataset(root / "pairwise_dataset")
            group = dataset.add_comparison_group(
                [editor_a, editor_b],
                ranks=[1, 2],
                feedbacks=[Feedback(rating=5), Feedback(rating=3)],
                substyle_ids=["night_cold_warm", "night_cyan_orange"],
                split="train",
            )
            self.assertEqual(len(group), 2)
            self.assertEqual(group[0].comparison_group_id, group[1].comparison_group_id)
            self.assertEqual((group[0].candidate_rank, group[1].candidate_rank), (1, 2))
            self.assertIsNotNone(group[0].style_profile)
            self.assertIsNotNone(group[1].style_profile)

            other_editor = Editor(generate_sample_image(width=64, height=64))
            with self.assertRaises(TrainingDataError):
                dataset.add_comparison_group([editor_a, other_editor])

            with ProjectManager(root / "projects") as manager:
                prj_a = manager.create_project("cand-a", editor_a)
                prj_b = manager.create_project("cand-b", editor_b)
                exported = manager.export_comparison_group(
                    [prj_a.id, prj_b.id],
                    dataset,
                    ranks=[1, 2],
                    substyle_ids=["night_cold_warm", "night_cyan_orange"],
                )
                self.assertEqual(len(exported), 2)
                self.assertEqual(exported[0].comparison_group_id, exported[1].comparison_group_id)


class AgentToolsAndCliStage11Tests(unittest.TestCase):
    def test_agent_toolbox_stage8_to_11_tools_and_version(self) -> None:
        self.assertEqual(__version__, "0.11.0")
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            scene = generate_sample_image(width=96, height=64)
            refs = [make_image(np.full((32, 32, 3), val, dtype=np.float32)) for val in (0.1, 0.2, 0.3)]
            cal_path = root / "mono_cal.json"
            calibrate_substyle("mono_quiet", refs).save(cal_path)

            dataset = TrainingDataset(root / "agent_ds")
            editor = Editor(scene)
            toolbox = AgentToolbox(editor, dataset=dataset)

            preview = toolbox.execute("preview_auto_plan", {"strength": 1.0})
            self.assertTrue(preview.ok)
            self.assertEqual(len(editor.nodes), 0)
            self.assertIn("plan", preview.result)

            applied_auto = toolbox.execute("apply_auto_plan", {"strength": 0.9})
            self.assertTrue(applied_auto.ok)
            self.assertGreater(len(editor.nodes), 0)

            applied_sub = toolbox.execute(
                "apply_substyle",
                {
                    "substyle_id": "clarity_asymmetry",
                    "defined_region_mask": {
                        "kind": "rectangular",
                        "left": 20,
                        "top": 12,
                        "right": 76,
                        "bottom": 52,
                    },
                },
            )
            self.assertTrue(applied_sub.ok)
            self.assertEqual(
                sum(1 for node in editor.nodes if node.adjustment.type_name == "filmic_tone"), 1
            )

            profile_res = toolbox.execute(
                "analyze_style_profile",
                {
                    "target": "current",
                    "mask": {
                        "kind": "rectangular",
                        "left": 20,
                        "top": 12,
                        "right": 76,
                        "bottom": 52,
                    },
                },
            )
            self.assertTrue(profile_res.ok)
            self.assertIsNotNone(profile_res.result["profile"]["clarity"]["mask_detail_ratio"])

            mono_res = toolbox.execute("apply_substyle", {"substyle_id": "mono_quiet"})
            self.assertTrue(mono_res.ok)
            check_res = toolbox.execute(
                "check_substyle",
                {
                    "substyle_id": "mono_quiet",
                    "calibration_path": str(cal_path),
                    "target": "current",
                },
            )
            self.assertTrue(check_res.ok)
            self.assertIn("tiers", check_res.result["check"])
            self.assertIn("deviation_score", check_res.result["check"])

            recorded = toolbox.execute(
                "record_training_sample",
                {
                    "rating": 4,
                    "substyle_id": "mono_quiet",
                    "include_style_profile": True,
                    "comparison_group_id": "agent_cmp_1",
                    "candidate_rank": 1,
                },
            )
            self.assertTrue(recorded.ok)
            self.assertEqual(recorded.result["schema_version"], "1.1")
            self.assertTrue(recorded.result["has_style_profile"])

    def test_cli_substyle_apply_with_calibration_and_16bit_export(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "input.png"
            output = root / "output_mono.png"
            mask_path = root / "defined.png"
            cal_path = root / "cal.json"

            scene = generate_sample_image(width=96, height=64)
            save_image(scene, source)
            mask = MaskManager.create_rectangular(96, 64, 24, 16, 72, 48, name="focus")
            MaskManager.save(mask, mask_path)
            refs = [make_image(np.full((32, 32, 3), val, dtype=np.float32)) for val in (0.1, 0.2, 0.3)]
            calibrate_substyle("mono_quiet", refs).save(cal_path)

            code, stdout, stderr = _run_cli(
                [
                    "substyle",
                    "apply",
                    "mono_quiet",
                    str(source),
                    str(output),
                    "--mask",
                    str(mask_path),
                    "--calibration",
                    str(cal_path),
                    "--bit-depth",
                    "16",
                    "--json",
                ]
            )
            self.assertEqual(code, 0, stderr)
            self.assertEqual(stderr, "")
            payload = json.loads(stdout)
            self.assertEqual(payload["bit_depth"], 16)
            self.assertEqual(payload["plan"]["substyle_id"], "mono_quiet")
            self.assertIsNotNone(payload["check"])
            self.assertIn("tiers", payload["check"])
            self.assertTrue(output.is_file())
            raw = cv2.imread(str(output), cv2.IMREAD_UNCHANGED)
            self.assertEqual(raw.dtype, np.uint16)


if __name__ == "__main__":
    unittest.main()
