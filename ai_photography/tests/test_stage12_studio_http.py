"""第十二阶段测试：本地零构建 Web 调色台 HTTP API 与 CLI 启动参数。"""

from __future__ import annotations

import base64
import json
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import cv2
import numpy as np

from ai_photography import (
    TrainingDataset,
    calibrate_substyle,
    load_image,
    save_image,
)
from ai_photography.studio import (
    StudioState,
    create_server,
    format_startup_message,
)
from ai_photography.studio.server import StudioServer
from ai_photography.tests._helpers import gradient_pixels, make_image


def _source_image() -> np.ndarray:
    return gradient_pixels(height=120, width=160)


class StudioHttpTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.source = self.root / "source.png"
        save_image(make_image(_source_image()), self.source)
        self.original_bytes = self.source.read_bytes()
        self.export_dir = self.root / "exports"
        self.dataset_dir = self.root / "training"
        self.store_dir = self.root / "store"
        self.state = StudioState(
            dataset_dir=self.dataset_dir,
            store_dir=self.store_dir,
            export_dir=self.export_dir,
            initial_image=self.source,
        )
        self.server: StudioServer = create_server("127.0.0.1", 0, state=self.state)
        self.thread = threading.Thread(target=self._serve_forever, daemon=True)
        self.thread.start()
        self.base = f"http://127.0.0.1:{self.server.server_address[1]}"

        def stop() -> None:
            self.server.shutdown()
            self.server.server_close()
            self.thread.join(timeout=3)

        self.addCleanup(self._temporary.cleanup)
        self.addCleanup(stop)

    def _serve_forever(self) -> None:
        try:
            self.server.serve_forever()
        finally:
            self.state.close()

    def _request(
        self,
        method: str,
        path: str,
        payload: dict | None = None,
        *,
        raw_body: bytes | None = None,
    ) -> tuple[int, dict]:
        data = None
        if raw_body is not None:
            data = raw_body
        elif payload is not None:
            data = json.dumps(payload).encode("utf-8")
        elif method == "POST":
            data = b"{}"
        request = Request(
            f"{self.base}{path}",
            data=data,
            method=method,
            headers={"Content-Type": "application/json"},
        )
        try:
            with urlopen(request, timeout=20) as response:
                body = response.read().decode("utf-8")
                return response.status, json.loads(body) if body else {}
        except HTTPError as exc:
            body = exc.read().decode("utf-8")
            return exc.code, json.loads(body) if body else {}

    def _raw_get(self, path: str) -> tuple[int, str, bytes]:
        with urlopen(f"{self.base}{path}", timeout=20) as response:
            return response.status, response.headers.get("Content-Type", ""), response.read()

    def _decode_data_url(self, data_url: str) -> np.ndarray:
        self.assertTrue(data_url.startswith("data:image/png;base64,"))
        payload = base64.b64decode(data_url.split(",", 1)[1])
        decoded = cv2.imdecode(np.frombuffer(payload, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        self.assertIsNotNone(decoded)
        return decoded

    def test_beginner_upload_optimize_and_download_original_size(self) -> None:
        rgb = gradient_pixels(height=96, width=1300)
        png = cv2.imencode(".png", np.rint(rgb[:, :, ::-1] * 65535).astype(np.uint16))[1]
        request = Request(
            self.base + "/api/upload", data=png.tobytes(),
            headers={"Content-Type": "application/octet-stream"},
        )
        with urlopen(request, timeout=10) as response:
            loaded = json.load(response)
        self.assertIsNone(loaded["original"]["source_path"])
        self.assertEqual(loaded["original"]["source_dtype"], "uint16")
        self.assertEqual(loaded["preview"]["width"], 1024)
        status, response = self._request("POST", "/api/optimize", {"text": "颜色浓一点"})
        self.assertEqual(status, 200)
        self.assertTrue(response["changed"])
        self.assertEqual(response["state"]["history"]["index"], 1)
        with urlopen(self.base + "/api/download", data=b"{}", timeout=10) as response:
            self.assertIn("attachment", response.headers["Content-Disposition"])
            downloaded = cv2.imdecode(np.frombuffer(response.read(), np.uint8), cv2.IMREAD_UNCHANGED)
        self.assertEqual(downloaded.dtype, np.uint16)
        self.assertEqual(downloaded.shape, (96, 1300, 3))
        expected = np.rint(self.state.editor.render().pixels[:, :, ::-1] * 65535)
        np.testing.assert_array_equal(downloaded, expected)
        self.assertEqual(list(self.export_dir.iterdir()), [])
        self.assertFalse(self.dataset_dir.exists())
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

    def test_beginner_rejects_invalid_inputs_without_replacing_photo(self) -> None:
        for text in (123, [], None, "好" * 121):
            status, _ = self._request("POST", "/api/optimize", {"text": text})
            self.assertEqual(status, 400)
        self.assertEqual(self._request("POST", "/api/upload", {})[0], 415)
        for data, expected in (
            (b"not an image", 400),
            (b"\xff\xd8\xff\xc0\x00\x08", 400),
            (b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR" + b"\xff" * 8, 413),
        ):
            request = Request(
                self.base + "/api/upload", data=data,
                headers={"Content-Type": "application/octet-stream"},
            )
            with self.assertRaises(HTTPError) as caught:
                urlopen(request, timeout=10)
            self.assertEqual(caught.exception.code, expected)
        self.assertEqual(self.state.original.source_path, str(self.source))
        self.assertEqual(self.state.editor.history_index, 0)

    def test_native_static_assets_and_initial_state(self) -> None:
        status, content_type, body = self._raw_get("/")
        self.assertEqual(status, 200)
        self.assertIn("text/html", content_type)
        html = body.decode("utf-8")
        for marker in (
            "Before/After",
            "子风格",
            "风格预设",
            "自动蒙版",
            "A/B",
            "16-bit",
            "双层软 IQR",
            "app.js",
        ):
            self.assertIn(marker, html)
        self.assertNotIn("react", html.lower())
        self.assertNotIn("vite", html.lower())

        status, _, js_body = self._raw_get("/static/app.js")
        self.assertEqual(status, 200)
        script = js_body.decode("utf-8")
        for marker in ("/api/preview", "/api/commit", "/api/mask", "/api/comparison/export", "/api/export"):
            self.assertIn(marker, script)
        status, _, css_body = self._raw_get("/static/style.css")
        self.assertEqual(status, 200)
        self.assertIn(b".canvas-wrap", css_body)

        status, state = self._request("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertTrue(state["loaded"])
        self.assertEqual(len(state["substyles"]), 7)
        self.assertEqual(len(state["looks"]), 9)
        self.assertEqual(state["original"]["width"], 160)
        self.assertEqual(state["preview"]["width"], 160)
        self.assertEqual(state["preview"]["height"], 120)
        decoded = self._decode_data_url(state["preview"]["data_url"])
        self.assertEqual(decoded.shape[:2], (120, 160))

        status, missing = self._request("GET", "/api/not-found")
        self.assertEqual(status, 404)
        self.assertFalse(missing["ok"])

    def test_load_and_load_errors(self) -> None:
        status, state = self._request("POST", "/api/load", {"path": str(self.source)})
        self.assertEqual(status, 200)
        self.assertTrue(state["loaded"])
        self.assertEqual(state["original"]["source_name"], "source.png")
        self.assertEqual(state["history"]["length"], 1)
        self.assertEqual(state["audit_length"], 0)

        status, error = self._request("POST", "/api/load", {"path": str(self.root / "missing.png")})
        self.assertEqual(status, 400)
        self.assertFalse(error["ok"])
        self.assertIn("无法加载", error["error"])

        status, error = self._request(
            "POST", "/api/load", raw_body=b"not-json", payload=None
        )
        self.assertEqual(status, 400)
        self.assertFalse(error["ok"])

    def test_preview_is_transient_and_commit_writes_once(self) -> None:
        status, applied = self._request(
            "POST", "/api/style", {"kind": "look", "look": "golden", "strength": 1.0}
        )
        self.assertEqual(status, 200)
        nodes = applied["state"]["nodes"]
        filmic = next(node for node in nodes if node["type"] == "filmic_tone")
        node_id = filmic["id"]
        current_contrast = float(filmic["params"]["contrast"])
        schema = filmic["edit_schema"]["properties"]["contrast"]
        target_contrast = current_contrast + 0.12
        if target_contrast > schema["maximum"]:
            target_contrast = current_contrast - 0.12
        history_before = applied["state"]["history"]["length"]
        audit_before = applied["state"]["audit_length"]

        previews = []
        for value in (current_contrast - 0.05, target_contrast):
            status, response = self._request(
                "POST",
                "/api/preview",
                {"node_id": node_id, "params": {"contrast": value}},
            )
            self.assertEqual(status, 200)
            self.assertTrue(response["transient"])
            self.assertEqual(response["history_length"], history_before)
            self.assertEqual(response["audit_length"], audit_before)
            previews.append(self._decode_data_url(response["preview"]["data_url"]))
        status, state = self._request("GET", "/api/state")
        self.assertEqual(state["history"]["length"], history_before)
        self.assertEqual(state["audit_length"], audit_before)
        self.assertEqual(
            next(node for node in state["nodes"] if node["id"] == node_id)["params"]["contrast"],
            filmic["params"]["contrast"],
        )

        status, committed = self._request(
            "POST",
            "/api/commit",
            {"node_id": node_id, "params": {"contrast": target_contrast}},
        )
        self.assertEqual(status, 200)
        self.assertEqual(committed["state"]["history"]["length"], history_before + 1)
        self.assertEqual(committed["state"]["audit_length"], audit_before + 1)
        updated = next(node for node in committed["state"]["nodes"] if node["id"] == node_id)
        self.assertAlmostEqual(updated["params"]["contrast"], target_contrast, places=6)

        status, again = self._request(
            "POST",
            "/api/commit",
            {"node_id": node_id, "params": {"contrast": target_contrast}},
        )
        self.assertEqual(status, 200)
        self.assertEqual(again["state"]["history"]["length"], history_before + 1)
        self.assertEqual(again["state"]["audit_length"], audit_before + 1)

        status, error = self._request(
            "POST",
            "/api/preview",
            {"node_id": node_id, "params": {"contrast": 99.0}},
        )
        self.assertEqual(status, 400)
        self.assertFalse(error["ok"])
        status, state = self._request("GET", "/api/state")
        self.assertEqual(state["history"]["length"], history_before + 1)

    def test_style_switch_replaces_old_base_and_node_lifecycle(self) -> None:
        status, response = self._request(
            "POST", "/api/style", {"kind": "substyle", "substyle_id": "mono_quiet"}
        )
        self.assertEqual(status, 200)
        first_nodes = response["state"]["nodes"]
        self.assertTrue(first_nodes)
        self.assertTrue(
            all(node["group"] == "style:substyle:mono_quiet" for node in first_nodes)
        )
        first_ids = {node["id"] for node in first_nodes}

        status, response = self._request(
            "POST", "/api/style", {"kind": "look", "look": "golden"}
        )
        self.assertEqual(status, 200)
        second_nodes = response["state"]["nodes"]
        second_ids = {node["id"] for node in second_nodes}
        self.assertTrue(first_ids.isdisjoint(second_ids))
        self.assertTrue(all(node["group"] == "style:look:golden" for node in second_nodes))
        self.assertEqual(
            sum(1 for node in second_nodes if node["type"] == "filmic_tone"), 1
        )

        status, response = self._request("POST", "/api/style", {"kind": "auto"})
        self.assertEqual(status, 200)
        auto_nodes = response["state"]["nodes"]
        self.assertTrue(all(node["group"].startswith("style:auto:") for node in auto_nodes))
        self.assertTrue(second_ids.isdisjoint({node["id"] for node in auto_nodes}))
        self.assertEqual(sum(1 for node in auto_nodes if node["type"] == "filmic_tone"), 1)

        status, added = self._request(
            "POST",
            "/api/node/add",
            {"type": "exposure", "params": {"exposure_ev": 0.1}},
        )
        self.assertEqual(status, 200)
        manual_id = added["node_id"]
        self.assertIn(manual_id, [node["id"] for node in added["state"]["nodes"]])
        status, toggled = self._request(
            "POST", "/api/node/enable", {"node_id": manual_id, "enabled": False}
        )
        self.assertEqual(status, 200)
        self.assertFalse(
            next(node for node in toggled["state"]["nodes"] if node["id"] == manual_id)["enabled"]
        )
        status, undone = self._request("POST", "/api/undo", {})
        self.assertEqual(status, 200)
        self.assertTrue(
            next(node for node in undone["state"]["nodes"] if node["id"] == manual_id)["enabled"]
        )
        status, redone = self._request("POST", "/api/redo", {})
        self.assertEqual(status, 200)
        self.assertFalse(
            next(node for node in redone["state"]["nodes"] if node["id"] == manual_id)["enabled"]
        )
        status, deleted = self._request("POST", "/api/node/delete", {"node_id": manual_id})
        self.assertEqual(status, 200)
        self.assertNotIn(manual_id, [node["id"] for node in deleted["state"]["nodes"]])

        history_before = deleted["state"]["history"]["length"]
        status, error = self._request(
            "POST", "/api/node/add", {"type": "generative_repaint", "params": {}}
        )
        self.assertEqual(status, 400)
        self.assertFalse(error["ok"])
        status, state = self._request("GET", "/api/state")
        self.assertEqual(state["history"]["length"], history_before)

        status, reset = self._request("POST", "/api/reset", {})
        self.assertEqual(status, 200)
        self.assertEqual(reset["state"]["nodes"], [])

    def test_calibration_load_check_and_tiers(self) -> None:
        levels = (0.10, 0.12, 0.14, 0.16, 0.18, 0.20, 0.22, 0.24)
        refs = [
            make_image(np.full((32, 32, 3), value, dtype=np.float32))
            for value in levels
        ]
        calibration_path = self.root / "mono_cal.json"
        calibrate_substyle("mono_quiet", refs, source_note="stage12-http-test").save(
            calibration_path
        )

        status, loaded = self._request(
            "POST", "/api/calibration", {"path": str(calibration_path)}
        )
        self.assertEqual(status, 200)
        self.assertEqual(loaded["substyle_id"], "mono_quiet")
        self.assertIn("mono_quiet", loaded["state"]["calibrations"])

        status, checked = self._request(
            "POST", "/api/check", {"substyle_id": "mono_quiet"}
        )
        self.assertEqual(status, 200)
        check = checked["check"]
        self.assertEqual(check["substyle_id"], "mono_quiet")
        self.assertIn(check["status"], ("pass", "fail", "partial", "unknown"))
        self.assertIn("scene_admission", check["tiers"])
        self.assertIn("adjustable_targets", check["tiers"])
        self.assertEqual(check["tiers"]["scene_admission"]["role"], "scene_admission")
        self.assertEqual(check["tiers"]["adjustable_targets"]["role"], "adjustable")
        self.assertIn("deviation_score", check)
        self.assertIn("profile", checked)
        self.assertIn("summary", checked)

        status, applied = self._request(
            "POST", "/api/style", {"kind": "substyle", "substyle_id": "mono_quiet"}
        )
        self.assertEqual(status, 200)
        self.assertIsNotNone(applied["state"]["check"])
        self.assertIn("tiers", applied["state"]["check"])

        status, error = self._request(
            "POST", "/api/check", {"substyle_id": "night_cold_warm"}
        )
        self.assertEqual(status, 400)
        self.assertFalse(error["ok"])

        status, error = self._request(
            "POST", "/api/calibration", {"path": str(self.root / "missing.json")}
        )
        self.assertEqual(status, 400)

    def test_normalized_brush_mask_and_overlay_endpoints(self) -> None:
        status, applied = self._request(
            "POST", "/api/style", {"kind": "look", "look": "golden"}
        )
        self.assertEqual(status, 200)
        node_id = applied["state"]["nodes"][0]["id"]
        history_before = applied["state"]["history"]["length"]
        audit_before = applied["state"]["audit_length"]

        status, masked = self._request(
            "POST",
            "/api/mask",
            {
                "kind": "brush",
                "points": [[0.2, 0.2], [0.5, 0.6], [0.8, 0.8]],
                "radius": 0.1,
                "feather": 2.0,
                "normalized": True,
                "target": "node",
                "node_id": node_id,
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(masked["state"]["history"]["length"], history_before + 1)
        self.assertEqual(masked["state"]["audit_length"], audit_before + 1)
        node = next(
            item for item in masked["state"]["nodes"] if item["id"] == node_id
        )
        self.assertIsNotNone(node["mask"])
        self.assertEqual((node["mask"]["width"], node["mask"]["height"]), (160, 120))
        self.assertGreater(node["mask"]["coverage"], 0.0)
        self.assertLess(node["mask"]["coverage"], 1.0)

        status, overlay = self._request("GET", f"/api/mask/overlay?node_id={node_id}")
        self.assertEqual(status, 200)
        decoded = self._decode_data_url(overlay["overlay"])
        self.assertEqual(decoded.shape[:2], (120, 160))
        self.assertEqual(decoded.shape[2], 4)

        status, region = self._request(
            "POST",
            "/api/mask",
            {
                "kind": "radial",
                "center": [0.5, 0.5],
                "radius": 0.3,
                "normalized": True,
                "target": "defined_region",
            },
        )
        self.assertEqual(status, 200)
        self.assertIsNotNone(region["state"]["defined_region_mask"])
        self.assertEqual(region["state"]["defined_region_mask"]["width"], 160)
        status, region_overlay = self._request(
            "GET", "/api/mask/overlay?target=defined_region"
        )
        self.assertEqual(status, 200)
        self.assertIsNotNone(region_overlay["overlay"])

        status, cleared = self._request(
            "POST", "/api/mask/clear", {"target": "node", "node_id": node_id}
        )
        self.assertEqual(status, 200)
        node = next(
            item for item in cleared["state"]["nodes"] if item["id"] == node_id
        )
        self.assertIsNone(node["mask"])
        status, cleared_region = self._request(
            "POST", "/api/mask/clear", {"target": "defined_region"}
        )
        self.assertEqual(status, 200)
        self.assertIsNone(cleared_region["state"]["defined_region_mask"])

        history_before = cleared_region["state"]["history"]["length"]
        status, error = self._request(
            "POST",
            "/api/mask",
            {
                "kind": "brush",
                "points": [[1.2, 0.5]],
                "radius": 0.1,
                "normalized": True,
                "target": "node",
                "node_id": node_id,
            },
        )
        self.assertEqual(status, 400)
        self.assertFalse(error["ok"])
        status, state = self._request("GET", "/api/state")
        self.assertEqual(state["history"]["length"], history_before)

    def test_export_8_and_16_bit_and_refuses_overwrite_or_arbitrary_paths(self) -> None:
        status, applied = self._request(
            "POST", "/api/style", {"kind": "look", "look": "natural"}
        )
        self.assertEqual(status, 200)

        status, exported16 = self._request(
            "POST",
            "/api/export",
            {"filename": "final16.png", "bit_depth": 16},
        )
        self.assertEqual(status, 200)
        path16 = Path(exported16["path"])
        self.assertTrue(path16.is_file())
        self.assertTrue(str(path16).startswith(str(self.export_dir)))
        raw16 = cv2.imread(str(path16), cv2.IMREAD_UNCHANGED)
        self.assertEqual(raw16.dtype, np.uint16)
        self.assertEqual((raw16.shape[1], raw16.shape[0]), (160, 120))
        self.assertEqual((exported16["width"], exported16["height"]), (160, 120))
        self.assertEqual(exported16["bit_depth"], 16)

        status, exported8 = self._request(
            "POST",
            "/api/export",
            {"filename": "final8.jpg", "bit_depth": 8, "quality": 90},
        )
        self.assertEqual(status, 200)
        path8 = Path(exported8["path"])
        self.assertTrue(path8.is_file())
        self.assertEqual(cv2.imread(str(path8)).shape[:2], (120, 160))

        status, error = self._request(
            "POST",
            "/api/export",
            {"filename": "bad16.jpg", "bit_depth": 16},
        )
        self.assertEqual(status, 400)
        self.assertFalse(error["ok"])

        status, conflict = self._request(
            "POST", "/api/export", {"filename": "final16.png", "bit_depth": 16}
        )
        self.assertEqual(status, 409)
        self.assertFalse(conflict["ok"])
        status, overwritten = self._request(
            "POST",
            "/api/export",
            {"filename": "final16.png", "bit_depth": 16, "overwrite": True},
        )
        self.assertEqual(status, 200)
        self.assertTrue(Path(overwritten["path"]).is_file())

        status, original_attempt = self._request(
            "POST", "/api/export", {"path": str(self.source), "bit_depth": 8}
        )
        self.assertEqual(status, 403)
        self.assertFalse(original_attempt["ok"])
        self.assertIn("原图", original_attempt["error"])
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

        sentinel = self.root / "sentinel.png"
        sentinel.write_bytes(b"keep-me")
        status, outside_attempt = self._request(
            "POST", "/api/export", {"path": str(sentinel), "bit_depth": 8}
        )
        self.assertEqual(status, 403)
        self.assertFalse(outside_attempt["ok"])
        self.assertEqual(sentinel.read_bytes(), b"keep-me")

        status, traversal = self._request(
            "POST", "/api/export", {"filename": "../escape.png", "bit_depth": 8}
        )
        self.assertEqual(status, 403)
        self.assertFalse((self.root / "escape.png").exists())
        self.assertEqual(self.source.read_bytes(), self.original_bytes)

    def test_ab_candidates_ratings_ranks_and_training_sample_export(self) -> None:
        self._request(
            "POST", "/api/style", {"kind": "look", "look": "golden", "strength": 1.0}
        )
        status, first = self._request(
            "POST",
            "/api/candidate/save",
            {"name": "warm", "rating": 5, "rank": 1},
        )
        self.assertEqual(status, 200)
        first_id = first["candidate"]["candidate_id"]

        self._request(
            "POST",
            "/api/style",
            {"kind": "substyle", "substyle_id": "mono_quiet"},
        )
        status, second = self._request(
            "POST",
            "/api/candidate/save",
            {"name": "mono", "rating": 3, "rank": 2},
        )
        self.assertEqual(status, 200)
        second_id = second["candidate"]["candidate_id"]
        self.assertEqual(len(second["state"]["candidates"]), 2)

        status, rated = self._request(
            "POST", "/api/candidate/rate", {"candidate_id": first_id, "rating": 4}
        )
        self.assertEqual(status, 200)
        self.assertEqual(rated["candidate"]["rating"], 4)
        status, ranked = self._request(
            "POST", "/api/candidate/rank", {"candidate_id": second_id, "rank": 2}
        )
        self.assertEqual(status, 200)
        self.assertEqual(ranked["candidate"]["rank"], 2)
        status, error = self._request(
            "POST", "/api/candidate/rate", {"candidate_id": first_id, "rating": 9}
        )
        self.assertEqual(status, 400)

        status, exported = self._request(
            "POST",
            "/api/comparison/export",
            {
                "split": "train",
                "tags": ["studio_ab"],
                "notes": "A/B test",
            },
        )
        self.assertEqual(status, 200)
        self.assertEqual(len(exported["samples"]), 2)
        group_id = exported["comparison_group_id"]
        self.assertTrue(group_id)
        self.assertEqual(
            {sample["comparison_group_id"] for sample in exported["samples"]},
            {group_id},
        )
        self.assertEqual(
            [sample["candidate_rank"] for sample in exported["samples"]], [1, 2]
        )
        self.assertTrue(
            all(sample["schema_version"] == "1.1" for sample in exported["samples"])
        )
        self.assertTrue(
            all(sample["has_style_profile"] for sample in exported["samples"])
        )

        dataset = TrainingDataset(self.dataset_dir)
        samples = list(dataset.iter_samples())
        self.assertEqual(len(samples), 2)
        self.assertEqual({sample.schema_version for sample in samples}, {"1.1"})
        self.assertEqual({sample.comparison_group_id for sample in samples}, {group_id})
        self.assertEqual([sample.candidate_rank for sample in samples], [1, 2])
        self.assertEqual([sample.feedback.rating for sample in samples], [4, 3])
        self.assertEqual(
            [sample.feedback.tags for sample in samples],
            [("studio_ab",), ("studio_ab",)],
        )
        self.assertEqual(samples[0].substyle_id, None)
        self.assertEqual(samples[1].substyle_id, "mono_quiet")
        self.assertEqual(samples[0].split, "train")
        for sample in samples:
            self.assertIsNotNone(sample.style_profile)
            result_path = self.dataset_dir / sample.result.path
            self.assertTrue(result_path.is_file())
            loaded_result = load_image(result_path)
            self.assertEqual((loaded_result.width, loaded_result.height), (160, 120))
            self.assertTrue((self.dataset_dir / sample.source.path).is_file())

        status, single_test = self._request(
            "POST", "/api/candidate/delete", {"candidate_id": first_id}
        )
        self.assertEqual(status, 200)
        status, error = self._request("POST", "/api/comparison/export", {})
        self.assertEqual(status, 400)
        self.assertFalse(error["ok"])

    def test_project_save_list_and_load_roundtrip(self) -> None:
        status, applied = self._request(
            "POST", "/api/style", {"kind": "look", "look": "golden"}
        )
        self.assertEqual(status, 200)
        saved_nodes = applied["state"]["nodes"]
        status, saved = self._request(
            "POST", "/api/project/save", {"name": "studio-project"}
        )
        self.assertEqual(status, 200)
        project_id = saved["project"]["id"]
        self.assertTrue(saved["project"]["name"] == "studio-project")

        status, projects = self._request("GET", "/api/projects")
        self.assertEqual(status, 200)
        self.assertIn(project_id, [item["id"] for item in projects["projects"]])

        self._request("POST", "/api/style", {"kind": "look", "look": "mono"})
        status, loaded = self._request(
            "POST", "/api/project/load", {"project_id": project_id}
        )
        self.assertEqual(status, 200)
        self.assertEqual(
            [node["type"] for node in loaded["nodes"]],
            [node["type"] for node in saved_nodes],
        )
        self.assertEqual(
            [node["group"] for node in loaded["nodes"]],
            [node["group"] for node in saved_nodes],
        )
        self.assertEqual(loaded["history"]["index"], applied["state"]["history"]["index"])


class StudioCliTests(unittest.TestCase):
    def test_studio_cli_defaults_and_lan_access_hint(self) -> None:
        from main import build_parser, main as cli_main

        parser = build_parser()
        defaults = parser.parse_args(["studio"])
        self.assertIsNone(defaults.image)
        self.assertEqual(defaults.host, "127.0.0.1")
        self.assertEqual(defaults.port, 8765)
        self.assertEqual(defaults.dataset_dir, "build/studio_training")
        self.assertEqual(defaults.store, "build/studio_projects")

        custom = parser.parse_args(
            [
                "studio",
                "photo.jpg",
                "--host",
                "0.0.0.0",
                "--port",
                "9000",
                "--dataset-dir",
                "custom_training",
                "--store",
                "custom_projects",
            ]
        )
        self.assertEqual(custom.image, "photo.jpg")
        self.assertEqual(custom.host, "0.0.0.0")
        self.assertEqual(custom.port, 9000)
        self.assertEqual(custom.dataset_dir, "custom_training")
        self.assertEqual(custom.store, "custom_projects")

        hint = format_startup_message("0.0.0.0", 8765)
        self.assertIn("访问提示", hint)
        self.assertIn("局域网", hint)
        self.assertIn("127.0.0.1", format_startup_message("127.0.0.1", 8765))

        with mock.patch("main.run_studio", return_value=0) as run_studio_mock:
            exit_code = cli_main(
                [
                    "studio",
                    "photo.jpg",
                    "--host",
                    "0.0.0.0",
                    "--port",
                    "9001",
                    "--dataset-dir",
                    "d",
                    "--store",
                    "s",
                ]
            )
        self.assertEqual(exit_code, 0)
        run_studio_mock.assert_called_once_with(
            "photo.jpg",
            host="0.0.0.0",
            port=9001,
            dataset_dir="d",
            store_dir="s",
            export_dir=None,
            calibration_path=None,
        )


if __name__ == "__main__":
    unittest.main()
