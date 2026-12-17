"""命令行入口与示例的端到端测试。"""

from __future__ import annotations

import contextlib
import io
import tempfile
import unittest
from pathlib import Path

from ai_photography import load_image, save_image
from ai_photography.tests._helpers import make_image
from examples.basic_adjustments import adjust_photo
from main import main as cli_main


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
        source_image = load_image(source)
        edited_image = load_image(edited)
        self.assertEqual((source_image.width, source_image.height), (160, 120))
        self.assertEqual((edited_image.width, edited_image.height), (160, 120))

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


if __name__ == "__main__":
    unittest.main()
