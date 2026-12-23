"""Stage 12：包顶层与 masks 惰性导入、版本号与 ProxyPreviewSession 顶层导出测试。"""

from __future__ import annotations

import json
import subprocess
import sys
import unittest
from pathlib import Path
from textwrap import dedent

from ai_photography import Editor, ImageData, ProxyPreviewSession, __version__
from ai_photography.tests._helpers import gradient_pixels, make_image

_ROOT = Path(__file__).resolve().parents[2]


def _run_python(code: str) -> dict[str, object]:
    """在仓库根目录运行独立 Python 进程，并解析其最后一行 JSON 输出。"""
    process = subprocess.run(
        [sys.executable, "-c", code],
        cwd=str(_ROOT),
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    if process.returncode != 0:
        raise AssertionError(
            f"子进程失败（{process.returncode}）：\n{process.stdout}\n{process.stderr}"
        )
    return json.loads(process.stdout.strip().splitlines()[-1])


class LeanImportTests(unittest.TestCase):
    def test_top_level_import_is_lazy_and_keeps_metadata(self) -> None:
        payload = _run_python(
            dedent(
                """
                import json, sys
                import ai_photography as ap
                print(json.dumps({
                    "version": ap.__version__,
                    "all": ap.__all__,
                    "loaded": [
                        name for name in (
                            "ai_photography.core", "ai_photography.agent",
                            "ai_photography.studio", "ai_photography.substyles",
                            "ai_photography.training", "ai_photography.storage",
                            "ai_photography.auto",
                        ) if name in sys.modules
                    ],
                    "dir": [
                        name for name in ("ProxyPreviewSession", "Editor", "__version__", "adjustments")
                        if name in dir(ap)
                    ],
                }))
                """
            )
        )
        self.assertEqual(payload["version"], "0.12.1")
        self.assertEqual(payload["loaded"], [])
        self.assertIn("ProxyPreviewSession", payload["all"])
        self.assertIn("Editor", payload["all"])
        self.assertIn("__version__", payload["all"])
        self.assertEqual(
            set(payload["dir"]),
            {"ProxyPreviewSession", "Editor", "__version__", "adjustments"},
        )

    def test_exports_resolve_lazily_and_masks_core_avoids_providers(self) -> None:
        payload = _run_python(
            dedent(
                """
                import json, sys
                import ai_photography as ap
                from ai_photography import Editor, MaskManager, ProxyPreviewSession, __version__
                result = {
                    "version": __version__,
                    "proxy_module": ProxyPreviewSession.__module__,
                    "editor_name": Editor.__name__,
                    "mask_manager_name": MaskManager.__name__,
                    "heuristic_loaded": "ai_photography.masks.heuristic" in sys.modules,
                    "directory_loaded": "ai_photography.masks.directory" in sys.modules,
                    "submodule": ap.adjustments.__name__,
                    "unknown_attr": False,
                }
                try:
                    ap.definitely_missing_attribute
                except AttributeError:
                    result["unknown_attr"] = True
                print(json.dumps(result))
                """
            )
        )
        self.assertEqual(payload["version"], "0.12.1")
        self.assertEqual(payload["proxy_module"], "ai_photography.core.proxy")
        self.assertEqual(payload["editor_name"], "Editor")
        self.assertEqual(payload["mask_manager_name"], "MaskManager")
        self.assertFalse(payload["heuristic_loaded"])
        self.assertFalse(payload["directory_loaded"])
        self.assertEqual(payload["submodule"], "ai_photography.adjustments")
        self.assertTrue(payload["unknown_attr"])

    def test_masks_package_keeps_core_exports_and_loads_providers_on_demand(self) -> None:
        payload = _run_python(
            dedent(
                """
                import importlib.util, json, sys
                from ai_photography.masks import Mask, MaskManager, MaskProvider, MaskSubject
                before = {
                    "heuristic": "ai_photography.masks.heuristic" in sys.modules,
                    "directory": "ai_photography.masks.directory" in sys.modules,
                    "mask_manager": "ai_photography.masks.mask_manager" in sys.modules,
                }
                available = all(
                    importlib.util.find_spec(name) is not None
                    for name in ("ai_photography.masks.directory", "ai_photography.masks.heuristic")
                )
                after = {}
                if available:
                    from ai_photography.masks import DirectoryMaskProvider, HeuristicMaskProvider
                    after = {
                        "heuristic": "ai_photography.masks.heuristic" in sys.modules,
                        "directory": "ai_photography.masks.directory" in sys.modules,
                        "names": [
                            Mask.__name__, MaskManager.__name__, MaskProvider.__name__,
                            MaskSubject.__name__, DirectoryMaskProvider.__name__,
                            HeuristicMaskProvider.__name__,
                        ],
                    }
                print(json.dumps({"providers": available, "before": before, "after": after}))
                """
            )
        )
        before = payload["before"]
        after = payload["after"]
        assert isinstance(before, dict) and isinstance(after, dict)
        self.assertFalse(before["heuristic"])
        self.assertFalse(before["directory"])
        self.assertTrue(before["mask_manager"])
        if not payload["providers"]:
            self.assertEqual(after, {})
            return
        self.assertTrue(after["heuristic"])
        self.assertTrue(after["directory"])
        self.assertEqual(
            after["names"],
            [
                "Mask",
                "MaskManager",
                "MaskProvider",
                "MaskSubject",
                "DirectoryMaskProvider",
                "HeuristicMaskProvider",
            ],
        )

    def test_registry_exports_register_effects_in_fresh_process(self) -> None:
        payload = _run_python(
            dedent(
                """
                import json, sys
                import ai_photography as ap
                result = {
                    "adjustments": len(ap.available_adjustments()),
                    "effects": len(ap.available_effects()),
                    "looks": len(ap.list_looks()),
                    "look_names": len(ap.look_names()),
                    "optional_loaded": [
                        name for name in ("agent", "substyles", "storage", "training", "auto", "studio")
                        if f"ai_photography.{name}" in sys.modules
                    ],
                }
                print(json.dumps(result))
                """
            )
        )
        self.assertEqual(payload["adjustments"], 19)
        self.assertEqual(payload["effects"], 10)
        self.assertEqual(payload["looks"], 9)
        self.assertEqual(payload["look_names"], 9)
        self.assertEqual(payload["optional_loaded"], [])

    def test_proxy_preview_session_top_level_export_works(self) -> None:
        self.assertEqual(__version__, "0.12.1")
        self.assertEqual(ProxyPreviewSession.__module__, "ai_photography.core.proxy")
        image = make_image(gradient_pixels(height=24, width=32))
        editor = Editor(image)
        session = ProxyPreviewSession(editor, max_edge=16)
        self.assertEqual(session.max_edge, 16)
        self.assertEqual((session.preview_original.width, session.preview_original.height), (16, 12))
        preview = session.preview_nodes()
        self.assertIsInstance(preview, ImageData)
        self.assertEqual((preview.width, preview.height), (16, 12))
        self.assertEqual(len(editor.history_entries), 1)


if __name__ == "__main__":
    unittest.main()
