"""命令行入口与示例的端到端测试。"""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path

import numpy as np

from ai_photography import (
    AerialPerspectiveEffect,
    ContrastAdjustment,
    CurvesAdjustment,
    Editor,
    ExposureAdjustment,
    GoldenHourEffect,
    HighlightsShadowsAdjustment,
    HSLAdjustment,
    MaskManager,
    MistEffect,
    ProjectManager,
    SaturationAdjustment,
    SoftGlowEffect,
    TrainingDataset,
    WhiteBalanceAdjustment,
    analyze_image,
    load_image,
    save_image,
)
from ai_photography.tests._helpers import make_image
from examples.agent_tool_workflow import run_agent_tool_workflow
from examples.basic_adjustments import adjust_photo
from examples.local_adjustments import edit_with_sky_mask
from examples.project_workflow import run_project_workflow
from examples.stage3_workflow import analyze_and_enhance
from main import _parse_curve_points, main as cli_main


class CliTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.addCleanup(self._temporary.cleanup)
        self.source = self.root / "input.png"
        save_image(make_image(), self.source)
        self.original_bytes = self.source.read_bytes()

    def _run(self, arguments: list[str]) -> tuple[int, str, str]:
        stdout = io.StringIO()
        stderr = io.StringIO()
        with contextlib.redirect_stdout(stdout), contextlib.redirect_stderr(stderr):
            try:
                exit_code = cli_main(arguments)
            except SystemExit as exc:  # argparse 参数错误
                exit_code = int(exc.code) if isinstance(exc.code, int) else 1
        return exit_code, stdout.getvalue(), stderr.getvalue()

    def test_edit_command_applies_adjustments_and_exports(self) -> None:
        destination = self.root / "output" / "edited.jpg"
        code, stdout, stderr = self._run(
            [
                "edit",
                str(self.source),
                str(destination),
                "--exposure",
                "0.4",
                "--contrast",
                "0.2",
                "--saturation",
                "0.3",
            ]
        )

        self.assertEqual(code, 0, msg=stderr)
        self.assertEqual(stderr, "")
        self.assertTrue(destination.is_file())
        self.assertIn("操作历史", stdout)
        self.assertIn("添加 曝光", stdout)
        self.assertIn("添加 对比度", stdout)
        self.assertIn("添加 饱和度", stdout)
        exported = load_image(destination)
        self.assertEqual((exported.width, exported.height), (16, 12))
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

    def test_edit_command_refuses_to_overwrite_source(self) -> None:
        code, stdout, stderr = self._run(["edit", str(self.source), str(self.source)])
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("非破坏性保护", stderr)
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

    def test_edit_command_reports_invalid_parameters(self) -> None:
        destination = self.root / "out.png"
        code, stdout, stderr = self._run(
            ["edit", str(self.source), str(destination), "--exposure", "99"]
        )
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("exposure_ev", stderr)
        self.assertFalse(destination.exists())
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

    def test_demo_command_creates_source_and_edited_image(self) -> None:
        output_dir = self.root / "demo"
        code, stdout, stderr = self._run(
            ["demo", "--output-dir", str(output_dir), "--width", "160", "--height", "120"]
        )

        self.assertEqual(code, 0, msg=stderr)
        self.assertEqual(stderr, "")
        source = output_dir / "demo_synthetic_source.jpg"
        edited = output_dir / "demo_edited.jpg"
        self.assertTrue(source.is_file())
        self.assertTrue(edited.is_file())
        self.assertIn("合成演示", stdout)
        self.assertIn("原图保护检查通过", stdout)
        self.assertIn("白平衡", stdout)
        self.assertIn("高光与阴影", stdout)
        self.assertIn("曲线", stdout)
        self.assertIn("HSL", stdout)
        self.assertIn("局部调整", stdout)
        self.assertIn("天空渐变", stdout)
        for effect_name in ("空气透视", "薄雾", "黄金时刻", "柔光辉光"):
            self.assertIn(effect_name, stdout)
        source_image = load_image(source)
        edited_image = load_image(edited)
        self.assertEqual((source_image.width, source_image.height), (160, 120))
        self.assertEqual((edited_image.width, edited_image.height), (160, 120))
        # 演示应产生可见的像素变化，而不是只跑通命令
        source_pixels = np.asarray(source_image.pixels)
        edited_pixels = np.asarray(edited_image.pixels)
        self.assertGreater(float(np.mean(np.abs(edited_pixels - source_pixels))), 0.005)

    def test_edit_command_supports_stage2_adjustments(self) -> None:
        destination = self.root / "stage2.png"
        curve_text = "0:0,0.25:0.2,0.75:0.8,1:1"
        code, stdout, stderr = self._run(
            [
                "edit",
                str(self.source),
                str(destination),
                "--exposure",
                "0.2",
                "--contrast",
                "0.1",
                "--saturation",
                "0.05",
                "--temperature",
                "0.2",
                "--tint",
                "0.05",
                "--highlights",
                "-0.2",
                "--shadows",
                "0.15",
                "--hsl-hue",
                "8",
                "--hsl-saturation",
                "0.1",
                "--hsl-lightness",
                "-0.05",
                "--hsl-range",
                "blue",
                "--curve",
                curve_text,
            ]
        )

        self.assertEqual(code, 0, msg=stderr)
        self.assertEqual(stderr, "")
        self.assertIn("白平衡", stdout)
        self.assertIn("高光与阴影", stdout)
        self.assertIn("HSL", stdout)
        self.assertIn("曲线", stdout)
        self.assertTrue(destination.is_file())
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

        # CLI 生成的成片应与等价 Python API 的渲染结果一致
        reference = Editor(load_image(self.source))
        reference.add_adjustment(ExposureAdjustment(exposure_ev=0.2))
        reference.add_adjustment(ContrastAdjustment(amount=0.1))
        reference.add_adjustment(SaturationAdjustment(amount=0.05))
        reference.add_adjustment(WhiteBalanceAdjustment(temperature=0.2, tint=0.05))
        reference.add_adjustment(HighlightsShadowsAdjustment(highlights=-0.2, shadows=0.15))
        reference.add_adjustment(
            HSLAdjustment(
                hue_shift=8.0,
                saturation=0.1,
                lightness=-0.05,
                color_range="blue",
            )
        )
        reference.add_adjustment(CurvesAdjustment(master=_parse_curve_points(curve_text)))
        expected = np.rint(reference.render().pixels * 255.0) / 255.0
        exported = load_image(destination)
        np.testing.assert_allclose(exported.pixels, expected, atol=1e-6)

    def test_curve_argument_parsing(self) -> None:
        self.assertEqual(
            _parse_curve_points("0:0, 0.5:0.6, 1:1"),
            ((0.0, 0.0), (0.5, 0.6), (1.0, 1.0)),
        )
        self.assertEqual(_parse_curve_points("0.5:0.7"), ((0.0, 0.0), (0.5, 0.7), (1.0, 1.0)))
        for invalid in ("", "0:0,0.5", "0:0,abc:0.5", "0:0,1:2", "0:0,0.5:0.6,1:1,0.5:0.4"):
            with self.subTest(value=invalid):
                with self.assertRaises(Exception) as context:
                    _parse_curve_points(invalid)
                self.assertIn("ArgumentTypeError", type(context.exception).__name__)

    def test_edit_command_supports_stage3_effects(self) -> None:
        destination = self.root / "stage3.png"
        code, stdout, stderr = self._run(
            [
                "edit",
                str(self.source),
                str(destination),
                "--aerial-perspective",
                "0.2",
                "--mist",
                "0.3",
                "--golden-hour",
                "0.2",
                "--glow",
                "0.25",
            ]
        )

        self.assertEqual(code, 0, msg=stderr)
        self.assertEqual(stderr, "")
        for effect_name in ("空气透视", "薄雾", "黄金时刻", "柔光辉光"):
            self.assertIn(effect_name, stdout)
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

        reference = Editor(load_image(self.source))
        reference.add_adjustment(ExposureAdjustment(exposure_ev=0.35))
        reference.add_adjustment(ContrastAdjustment(amount=0.12))
        reference.add_adjustment(SaturationAdjustment(amount=0.18))
        reference.add_adjustment(AerialPerspectiveEffect(amount=0.2))
        reference.add_adjustment(MistEffect(intensity=0.3, seed=7))
        reference.add_adjustment(GoldenHourEffect(strength=0.2))
        reference.add_adjustment(SoftGlowEffect(strength=0.25))
        expected = np.rint(reference.render().pixels * 255.0) / 255.0
        np.testing.assert_allclose(load_image(destination).pixels, expected, atol=1e-6)

    def test_edit_command_reports_invalid_effect_parameters(self) -> None:
        destination = self.root / "bad_effect.png"
        for flag, value, expected_text in (
            ("--mist", "2.0", "intensity"),
            ("--glow", "-1.0", "strength"),
            ("--aerial-perspective", "1.5", "amount"),
            ("--golden-hour", "nan", "strength"),
        ):
            with self.subTest(flag=flag):
                code, stdout, stderr = self._run(
                    ["edit", str(self.source), str(destination), flag, value]
                )
                self.assertEqual(code, 1)
                self.assertEqual(stdout, "")
                self.assertIn(expected_text, stderr)
                self.assertFalse(destination.exists())

    def test_analyze_command_text_and_json(self) -> None:
        code, stdout, stderr = self._run(["analyze", str(self.source)])
        self.assertEqual(code, 0, msg=stderr)
        self.assertEqual(stderr, "")
        self.assertIn("影调", stdout)
        self.assertIn("色彩", stdout)
        self.assertIn("基础质量", stdout)
        self.assertIn("16 x 12", stdout)

        code, json_stdout, stderr = self._run(["analyze", str(self.source), "--json", "--bins", "8"])
        self.assertEqual(code, 0, msg=stderr)
        self.assertEqual(stderr, "")
        payload = json.loads(json_stdout)
        self.assertEqual(payload["basic"]["width"], 16)
        self.assertEqual(payload["basic"]["height"], 12)
        self.assertEqual(payload["histograms"]["bins"], 8)
        self.assertEqual(len(payload["histograms"]["luminance"]["counts"]), 8)
        self.assertEqual(payload["histograms"]["luminance"]["total"], 192)
        self.assertEqual(payload["providers"], [])

        direct = analyze_image(load_image(self.source), histogram_bins=8).to_dict()
        self.assertEqual(payload, json.loads(json.dumps(direct)))

    def test_analyze_command_errors(self) -> None:
        code, stdout, stderr = self._run(["analyze", str(self.source), "--bins", "1"])
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("bins", stderr)

        code, stdout, stderr = self._run(["analyze", str(self.root / "missing.png")])
        self.assertEqual(code, 1)
        self.assertEqual(stdout, "")
        self.assertIn("不存在", stderr)

    def test_edit_command_reports_invalid_stage2_parameters(self) -> None:
        destination = self.root / "bad.png"
        for flag, value, expected_text in (
            ("--temperature", "2.0", "temperature"),
            ("--highlights", "-2.0", "highlights"),
            ("--hsl-hue", "200", "hue_shift"),
        ):
            with self.subTest(flag=flag):
                code, stdout, stderr = self._run(["edit", str(self.source), str(destination), flag, value])
                self.assertEqual(code, 1)
                self.assertEqual(stdout, "")
                self.assertIn(expected_text, stderr)
                self.assertFalse(destination.exists())

    def test_example_function_exports_and_keeps_source_unchanged(self) -> None:
        destination = self.root / "example_out" / "edited.png"
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            written = adjust_photo(
                self.source,
                destination,
                exposure_ev=0.25,
                contrast=0.1,
                saturation=-0.2,
                quality=95,
            )
        self.assertEqual(written, destination)
        self.assertTrue(destination.is_file())
        self.assertIn("操作历史", stdout.getvalue())
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

    def test_stage2_example_with_sky_mask_exports_image_and_mask(self) -> None:
        destination = self.root / "masked_edit.png"
        mask_path = self.root / "sky_mask.png"
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            written = edit_with_sky_mask(
                self.source, destination, mask_output=mask_path, quality=95
            )

        self.assertEqual(written, destination)
        self.assertTrue(destination.is_file())
        self.assertTrue(mask_path.is_file())
        saved_mask = MaskManager.load(mask_path)
        self.assertEqual((saved_mask.width, saved_mask.height), (16, 12))
        self.assertEqual(saved_mask.name, "sky_mask")
        self.assertIn("天空渐变", stdout.getvalue())
        self.assertIn("已保存蒙版", stdout.getvalue())
        self.assertEqual(self.source.read_bytes(), self.original_bytes)
        exported = load_image(destination)
        original = load_image(self.source)
        # 蒙版只限制作用范围，输出仍是合法可显示的 8 位图像
        self.assertEqual((exported.width, exported.height), (original.width, original.height))
        self.assertFalse(np.allclose(exported.pixels, original.pixels))

    def test_stage3_example_exports_effects_and_records_training_sample(self) -> None:
        destination = self.root / "stage3_workflow.png"
        dataset_dir = self.root / "training_dataset"
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            written = analyze_and_enhance(
                self.source,
                destination,
                dataset_dir=dataset_dir,
                rating=4,
                tags=("haze", "warm"),
                notes="示例反馈",
                split="train",
                quality=95,
            )

        self.assertEqual(written, destination)
        self.assertTrue(destination.is_file())
        self.assertEqual(self.source.read_bytes(), self.original_bytes)
        text = stdout.getvalue()
        self.assertIn("原图分析", text)
        self.assertIn("已记录训练样本", text)
        self.assertIn("不训练模型", text)

        dataset = TrainingDataset(dataset_dir)
        samples = list(dataset.iter_samples())
        self.assertEqual(len(samples), 1)
        sample = samples[0]
        self.assertEqual(sample.split, "train")
        self.assertEqual(sample.feedback.rating, 4)
        self.assertEqual(sample.feedback.tags, ("haze", "warm"))
        self.assertEqual(sample.feedback.notes, "示例反馈")
        self.assertEqual(
            [node.type for node in sample.nodes],
            ["aerial_perspective", "mist", "golden_hour", "soft_glow"],
        )
        assert sample.analysis is not None
        self.assertIsNone(sample.analysis["histograms"])  # 示例传入的是不含直方图的报告
        for artifact in (sample.source, sample.result, *sample.masks):
            self.assertTrue((dataset_dir / artifact.path).is_file())
        self.assertTrue((dataset_dir / "samples.jsonl").is_file())

    def test_project_workflow_example_records_project_export_and_training_sample(self) -> None:
        output = self.root / "project_workflow_out.jpg"
        store = self.root / "projects_store"
        dataset_dir = self.root / "project_training"
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            project_id, written = run_project_workflow(
                self.source,
                output,
                store_dir=store,
                name="CLI 工程",
                dataset_dir=dataset_dir,
                rating=4,
                tags=("warm", "glow"),
                notes="工程示例",
                split="train",
                quality=92,
            )

        self.assertEqual(written, output)
        self.assertTrue(output.is_file())
        self.assertEqual(self.source.read_bytes(), self.original_bytes)
        text = stdout.getvalue()
        for marker in ("已创建工程", "已导出成片并记录", "已重新加载工程", "已从工程导出训练样本", "只记录训练数据"):
            self.assertIn(marker, text)

        with ProjectManager(store) as manager:
            info = manager.get_project(project_id)
            self.assertEqual(info.name, "CLI 工程")
            self.assertEqual(info.export_count, 1)
            self.assertEqual(info.history_index, 5)
            self.assertEqual(info.history_length, 6)
            exports = manager.list_exports(project_id)
            self.assertEqual(len(exports), 1)
            self.assertEqual(exports[0].output_path, str(output.resolve()))
            self.assertEqual(exports[0].quality, 92)
            loaded = manager.load_editor(project_id)
            self.assertEqual(
                [node.adjustment.type_name for node in loaded.nodes],
                ["exposure", "hsl", "golden_hour", "soft_glow"],
            )
            self.assertEqual(loaded.nodes[0].adjustment, ExposureAdjustment(0.35))
            self.assertEqual(loaded.audit_entries[-1].action, "add_adjustment")
            self.assertEqual(loaded.audit_entries[-1].operation_type, "soft_glow")
            self.assertIn("set_adjustment", [entry.action for entry in loaded.audit_entries])
            self.assertTrue(all(entry.allowed for entry in loaded.audit_entries))

        dataset = TrainingDataset(dataset_dir)
        samples = list(dataset.iter_samples())
        self.assertEqual(len(samples), 1)
        sample = samples[0]
        self.assertEqual(sample.split, "train")
        self.assertEqual(sample.feedback.rating, 4)
        self.assertEqual(sample.feedback.tags, ("warm", "glow"))
        self.assertEqual(
            [node.type for node in sample.nodes],
            ["exposure", "hsl", "golden_hour", "soft_glow"],
        )
        self.assertEqual(len(sample.masks), 1)
        self.assertEqual(sample.nodes[0].params, {"exposure_ev": 0.35})
        for artifact in (sample.source, sample.result, *sample.masks):
            self.assertTrue((dataset_dir / artifact.path).is_file())

    def test_looks_and_style_commands_apply_bold_look_preferences_and_sky(self) -> None:
        code, stdout, stderr = self._run(["looks", "--format", "json"])
        self.assertEqual(code, 0, msg=stderr)
        self.assertEqual(stderr, "")
        looks = json.loads(stdout)
        self.assertEqual(
            [item["name"] for item in looks["looks"]],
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
        self.assertEqual(len(looks["looks"]), 9)
        self.assertEqual(
            looks["preference"]["fields"],
            ["saturation", "contrast", "warmth", "glow", "foliage", "sunlight"],
        )
        code, stdout, stderr = self._run(["looks"])
        self.assertEqual(code, 0, msg=stderr)
        self.assertIn("可用风格预设（9 个", stdout)
        self.assertIn("golden（暖阳）", stdout)
        self.assertIn("filmic（胶片柔调）", stdout)
        self.assertIn("mono（黑白柔调）", stdout)

        output = self.root / "style_out.jpg"
        dataset_dir = self.root / "style_training"
        code, stdout, stderr = self._run(
            [
                "style",
                str(self.source),
                str(output),
                "--look",
                "rich",
                "--strength",
                "1.0",
                "--saturation-bias",
                "0.1",
                "--contrast-bias",
                "0.05",
                "--foliage-bias",
                "0.1",
                "--sky-tone",
                "0.4",
                "--sky-horizon",
                "0.6",
                "--quality",
                "90",
                "--dataset-dir",
                str(dataset_dir),
                "--rating",
                "4",
                "--tags",
                "bold,style",
                "--notes",
                "风格示例",
                "--split",
                "train",
            ]
        )
        self.assertEqual(code, 0, msg=stderr)
        self.assertEqual(stderr, "")
        self.assertTrue(output.is_file())
        self.assertEqual(self.source.read_bytes(), self.original_bytes)
        for marker in ("风格预设：rich（浓郁）", "应用节点：", "天空色调", "训练样本：", "分析对比："):
            self.assertIn(marker, stdout)
        exported = load_image(output)
        self.assertEqual((exported.width, exported.height), (16, 12))

        dataset = TrainingDataset(dataset_dir)
        samples = list(dataset.iter_samples())
        self.assertEqual(len(samples), 1)
        sample = samples[0]
        self.assertEqual(sample.split, "train")
        self.assertEqual(sample.feedback.rating, 4)
        self.assertEqual(sample.feedback.tags, ("bold", "style"))
        node_types = [node.type for node in sample.nodes]
        for type_name in (
            "filmic_tone",
            "vibrance",
            "foliage",
            "golden_hour",
            "soft_glow",
            "sky_tone",
        ):
            self.assertIn(type_name, node_types)
        self.assertNotIn("contrast", node_types)
        self.assertNotIn("saturation", node_types)
        self.assertEqual(len(sample.masks), 1)
        self.assertTrue((dataset_dir / "samples.jsonl").is_file())

        code, stdout, stderr = self._run(["style", str(self.source), str(self.source), "--look", "natural"])
        self.assertEqual(code, 1)
        self.assertIn("错误：", stderr)
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

    def test_tools_command_lists_agent_tool_schemas(self) -> None:
        code, stdout, stderr = self._run(["tools", str(self.source), "--format", "json"])
        self.assertEqual(code, 0, msg=stderr)
        self.assertEqual(stderr, "")
        schemas = json.loads(stdout)
        self.assertIsInstance(schemas, list)
        by_name = {item["name"]: item for item in schemas}
        self.assertEqual(len(schemas), 23)
        self.assertIn("get_editor_state", by_name)
        self.assertIn("add_adjustment", by_name)
        self.assertIn("export_image", by_name)
        self.assertEqual(by_name["export_image"]["requires_confirmation"], True)
        self.assertEqual(by_name["get_editor_state"]["read_only"], True)
        self.assertTrue(all(item["parameters"]["type"] == "object" for item in schemas))

        code, stdout, stderr = self._run(["tools", str(self.source), "--format", "openai"])
        self.assertEqual(code, 0, msg=stderr)
        openai_tools = json.loads(stdout)
        self.assertEqual(len(openai_tools), 23)
        self.assertEqual(openai_tools[0]["type"], "function")
        self.assertEqual(
            {item["function"]["name"] for item in openai_tools},
            {item["name"] for item in schemas},
        )

        code, stdout, stderr = self._run(["tools", str(self.source)])
        self.assertEqual(code, 0, msg=stderr)
        self.assertIn("可用 Agent 工具（23 个", stdout)
        self.assertIn("export_image", stdout)
        self.assertIn("写操作，需宿主确认", stdout)
        self.assertIn("--format openai", stdout)
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

    def test_agent_tool_workflow_example_runs_simulated_tool_calls(self) -> None:
        output = self.root / "agent_tool_out.jpg"
        store = self.root / "agent_projects"
        dataset_dir = self.root / "agent_training"
        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            result = run_agent_tool_workflow(
                self.source,
                output,
                store_dir=store,
                name="CLI 工具工程",
                dataset_dir=dataset_dir,
                rating=5,
                tags=("warm", "tool"),
                notes="工具调用示例",
                split="train",
                quality=91,
            )

        self.assertTrue(output.is_file())
        self.assertEqual(self.source.read_bytes(), self.original_bytes)
        self.assertEqual(result["output_path"], str(output.resolve()))
        self.assertEqual(result["tool_calls"], 19)
        self.assertEqual(result["successful_calls"], 17)
        self.assertRegex(result["project_id"], r"^prj_[0-9a-f]{16}$")
        self.assertIsNotNone(result["sample_id"])

        text = stdout.getvalue()
        for marker in (
            "第 1 轮：只读侦察",
            "第 2 轮：非法调用 + 正确编辑",
            "第 3 轮：局部更新与复核",
            "错误 [invalid_arguments]",
            "错误 [confirmation_required]",
            "宿主确认后：导出工程成片",
            "工程 → 训练样本记录（只记录，不训练）",
            "训练只记录数据",
            "原始输入文件未被修改",
        ):
            self.assertIn(marker, text)

        with ProjectManager(store) as manager:
            info = manager.get_project(result["project_id"])
            self.assertEqual(info.name, "CLI 工具工程")
            self.assertEqual(info.export_count, 1)
            self.assertEqual(info.history_length, 6)
            self.assertEqual(info.history_index, 5)
            exports = manager.list_exports(result["project_id"])
            self.assertEqual(len(exports), 1)
            self.assertEqual(exports[0].output_path, str(output.resolve()))
            self.assertEqual(exports[0].quality, 91)
            loaded = manager.load_editor(result["project_id"])
            self.assertEqual(
                [node.adjustment.type_name for node in loaded.nodes],
                ["exposure", "hsl", "golden_hour", "soft_glow"],
            )
            self.assertEqual(loaded.nodes[0].adjustment, ExposureAdjustment(0.32))
            self.assertEqual(loaded.nodes[1].mask is not None, True)
            self.assertEqual(len(loaded.audit_entries), 5)
            self.assertEqual(loaded.audit_entries[-1].action, "set_adjustment")

        dataset = TrainingDataset(dataset_dir)
        samples = list(dataset.iter_samples())
        self.assertEqual(len(samples), 1)
        sample = samples[0]
        self.assertEqual(sample.sample_id, result["sample_id"])
        self.assertEqual(sample.split, "train")
        self.assertEqual(sample.feedback.rating, 5)
        self.assertEqual(sample.feedback.tags, ("warm", "tool"))
        self.assertEqual(sample.feedback.notes, "工具调用示例")
        self.assertEqual(
            [node.type for node in sample.nodes],
            ["exposure", "hsl", "golden_hour", "soft_glow"],
        )
        self.assertEqual(len(sample.masks), 1)
        for artifact in (sample.source, sample.result, *sample.masks):
            self.assertTrue((dataset_dir / artifact.path).is_file())


if __name__ == "__main__":
    unittest.main()
