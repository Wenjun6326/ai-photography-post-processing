"""Stage 12 fast preview：POST /api/preview 的 ``fast: true`` 契约（低分辨率 JPEG 暂态预览）。

默认预览保持完整 PNG + profile/summary/check；fast 不写 history/audit、不改节点/状态、
不污染完整预览；提交仍只写一次 history/audit。
"""

from __future__ import annotations

import base64
import json
import tempfile
import threading
import unittest
from pathlib import Path
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import cv2
import numpy as np

from ai_photography import METRIC_INFO, save_image
from ai_photography.studio import StudioState, create_server
from ai_photography.studio.state import FAST_PREVIEW_MAX_EDGE
from ai_photography.tests._helpers import gradient_pixels, make_image

_WIDTH, _HEIGHT = 1024, 768
_LUMA = np.array([0.2126, 0.7152, 0.0722], dtype=np.float32)


def _mean_luminance(rgb: np.ndarray) -> float:
    return float(np.mean(rgb @ _LUMA))


def _mean_warmth(rgb: np.ndarray) -> float:
    return float(np.mean(rgb[..., 0] - rgb[..., 2]))


class FastPreviewTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.source = self.root / "source.png"
        save_image(make_image(gradient_pixels(height=_HEIGHT, width=_WIDTH)), self.source)
        self.state = StudioState(dataset_dir=self.root / "training", store_dir=self.root / "store", export_dir=self.root / "exports", initial_image=self.source)
        self.server = create_server("127.0.0.1", 0, state=self.state)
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

    def _request(self, method: str, path: str, payload: dict | None = None) -> tuple[int, dict]:
        data = b"{}" if payload is None and method == "POST" else (json.dumps(payload).encode("utf-8") if payload is not None else None)
        request = Request(f"{self.base}{path}", data=data, method=method, headers={"Content-Type": "application/json"})
        try:
            with urlopen(request, timeout=60) as response:
                return response.status, json.loads(response.read().decode("utf-8"))
        except HTTPError as exc:
            body = exc.read().decode("utf-8")
            return exc.code, json.loads(body) if body else {}

    def _state(self) -> dict:
        status, state = self._request("GET", "/api/state")
        self.assertEqual(status, 200)
        return state

    def _view(self, state: dict) -> dict:
        keys = ("original", "preview", "profile", "summary", "check", "nodes", "history", "audit_length", "candidates", "defined_region_mask", "current_substyle_id")
        return {key: state[key] for key in keys}

    def _preview(self, payload: dict, expected: int = 200) -> dict:
        status, body = self._request("POST", "/api/preview", payload)
        self.assertEqual(status, expected, msg=f"preview 返回 {status}: {str(body)[:300]}")
        return body

    def _decode(self, data_url: str, image_format: str) -> np.ndarray:
        prefix, _, encoded = data_url.partition(",")
        self.assertEqual(prefix, f"data:image/{image_format};base64")
        raw = base64.b64decode(encoded)
        if image_format == "jpeg":
            self.assertTrue(raw.startswith(b"\xff\xd8"))
        else:
            self.assertTrue(raw.startswith(b"\x89PNG\r\n\x1a\n"))
        decoded = cv2.imdecode(np.frombuffer(raw, dtype=np.uint8), cv2.IMREAD_COLOR)
        self.assertIsNotNone(decoded)
        return cv2.cvtColor(decoded, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0

    def _add_node(self, type_name: str, params: dict) -> tuple[str, dict]:
        status, body = self._request("POST", "/api/node/add", {"type": type_name, "params": params})
        self.assertEqual(status, 200)
        return body["node_id"], body["state"]

    def _assert_fast(self, response: dict, *, node_id: str | None = None, before_state: dict) -> np.ndarray:
        self.assertEqual((response.get("ok"), response.get("fast"), response.get("transient")), (True, True, True))
        for key in ("original", "profile", "summary", "check"):
            self.assertNotIn(key, response)
        preview = response["preview"]
        height = int(round(_HEIGHT * FAST_PREVIEW_MAX_EDGE / _WIDTH))
        self.assertEqual(preview["max_edge"], FAST_PREVIEW_MAX_EDGE)
        self.assertEqual((preview["width"], preview["height"]), (FAST_PREVIEW_MAX_EDGE, height))
        self.assertLess(FAST_PREVIEW_MAX_EDGE, _WIDTH)
        rgb = self._decode(preview["data_url"], "jpeg")
        self.assertEqual(rgb.shape[:2], (height, FAST_PREVIEW_MAX_EDGE))
        self.assertEqual(response.get("node_id"), node_id)
        self.assertEqual("node_id" in response, node_id is not None)
        self.assertEqual(
            (response["history_index"], response["history_length"], response["audit_length"]),
            (before_state["history"]["index"], before_state["history"]["length"], before_state["audit_length"]),
        )
        return rgb

    def _assert_full(self, response: dict, *, transient: bool, before_state: dict, node_id: str | None = None) -> np.ndarray:
        self.assertEqual((response.get("ok"), response.get("fast"), response.get("transient")), (True, None, transient))
        preview = response["preview"]
        self.assertNotIn("max_edge", preview)
        self.assertEqual((preview["width"], preview["height"]), (_WIDTH, _HEIGHT))
        rgb = self._decode(preview["data_url"], "png")
        self.assertEqual(rgb.shape[:2], (_HEIGHT, _WIDTH))
        self.assertEqual(response.get("node_id"), node_id)
        self.assertEqual("node_id" in response, node_id is not None)
        self.assertEqual(response["original"], {"width": _WIDTH, "height": _HEIGHT})
        flat = {f"{group}.{name}" for group in ("tone", "clarity", "color") for name in response["profile"][group]}
        self.assertEqual(flat, set(METRIC_INFO))
        self.assertTrue(isinstance(response["summary"], dict) and response["summary"])
        self.assertIn("check", response)
        self.assertEqual(
            (response["history_index"], response["history_length"], response["audit_length"]),
            (before_state["history"]["index"], before_state["history"]["length"], before_state["audit_length"]),
        )
        return rgb

    def _assert_not_mutated(self, before_state: dict) -> dict:
        after = self._state()
        self.assertEqual(self._view(after), self._view(before_state))
        return after

    def _assert_direction(self, before_rgb: np.ndarray, fast_rgb: np.ndarray, full_rgb: np.ndarray, metric, *, label: str) -> tuple[float, float]:
        fast_delta, full_delta = metric(fast_rgb) - metric(before_rgb), metric(full_rgb) - metric(before_rgb)
        self.assertNotEqual(full_delta, 0.0, msg=f"{label}：完整预览未改变画面")
        self.assertEqual(np.sign(fast_delta), np.sign(full_delta), msg=f"{label}：fast/full 方向不一致（{fast_delta:.4f} vs {full_delta:.4f}）")
        self.assertGreater(abs(fast_delta), abs(full_delta) * 0.4, msg=f"{label}：fast 变化过小")
        self.assertLess(abs(fast_delta), abs(full_delta) * 2.5, msg=f"{label}：fast 变化过大")
        return fast_delta, full_delta

    def test_default_preview_unchanged_png_with_profile_summary_check(self) -> None:
        node_id, before = self._add_node("exposure", {"exposure_ev": 0.1})
        before_rgb = self._decode(before["preview"]["data_url"], "png")
        baseline = self._preview({})
        self._assert_full(baseline, transient=False, before_state=before)
        self.assertIsNone(baseline["check"])
        edited = self._preview({"node_id": node_id, "params": {"exposure_ev": 0.5}})
        edited_rgb = self._assert_full(edited, transient=True, before_state=before, node_id=node_id)
        explicit_false = self._preview({"node_id": node_id, "params": {"exposure_ev": 0.5}, "fast": False})
        self._assert_full(explicit_false, transient=True, before_state=before, node_id=node_id)
        self.assertEqual(explicit_false["preview"]["data_url"], edited["preview"]["data_url"])
        self.assertGreater(_mean_luminance(edited_rgb), _mean_luminance(before_rgb))
        self._assert_not_mutated(before)

    def test_fast_node_edit_low_res_jpeg_no_mutation_cache_and_commit_once(self) -> None:
        exposure_id, _ = self._add_node("exposure", {"exposure_ev": 0.1})
        wb_id, before = self._add_node("white_balance", {"temperature": 0.1})
        before_rgb = self._decode(before["preview"]["data_url"], "png")
        order_before = [node["id"] for node in before["nodes"]]
        self.assertEqual(order_before, [exposure_id, wb_id])

        fast_edit = self._preview({"node_id": exposure_id, "params": {"exposure_ev": 0.6}, "fast": True})
        fast_rgb = self._assert_fast(fast_edit, node_id=exposure_id, before_state=before)
        repeat = self._preview({"node_id": exposure_id, "params": {"exposure_ev": 0.6}, "fast": True})
        self.assertEqual(repeat["preview"], fast_edit["preview"])
        self.assertEqual((repeat["fast"], repeat["transient"]), (True, True))
        fast_adj_edit = self._preview({"node_id": exposure_id, "adjustment": {"type": "exposure", "params": {"exposure_ev": 0.6}}, "fast": True})
        self._assert_fast(fast_adj_edit, node_id=exposure_id, before_state=before)
        self.assertEqual(fast_adj_edit["preview"], fast_edit["preview"])
        full_edit = self._preview({"node_id": exposure_id, "params": {"exposure_ev": 0.6}})
        full_rgb = self._assert_full(full_edit, transient=True, before_state=before, node_id=exposure_id)
        self._assert_direction(before_rgb, fast_rgb, full_rgb, _mean_luminance, label="曝光节点改参数")
        self._assert_not_mutated(before)

        fast_wb = self._preview({"node_id": wb_id, "params": {"temperature": 0.6}, "fast": True})
        fast_wb_rgb = self._assert_fast(fast_wb, node_id=wb_id, before_state=before)
        full_wb = self._preview({"node_id": wb_id, "params": {"temperature": 0.6}})
        full_wb_rgb = self._assert_full(full_wb, transient=True, before_state=before, node_id=wb_id)
        self._assert_direction(before_rgb, fast_wb_rgb, full_wb_rgb, _mean_warmth, label="白平衡节点改参数")

        self._preview({"node_id": exposure_id, "params": {"exposure_ev": 0.9}, "fast": True})
        full_again = self._preview({"node_id": exposure_id, "params": {"exposure_ev": 0.6}})
        self.assertEqual(full_again["preview"], full_edit["preview"])
        self.assertEqual(full_again["profile"], full_edit["profile"])
        self._assert_not_mutated(before)

        status, committed = self._request("POST", "/api/commit", {"node_id": exposure_id, "params": {"exposure_ev": 0.6}})
        self.assertEqual(status, 200)
        self.assertEqual(committed["node_id"], exposure_id)
        state = committed["state"]
        self.assertEqual(state["history"]["length"], before["history"]["length"] + 1)
        self.assertEqual(state["audit_length"], before["audit_length"] + 1)
        self.assertEqual([node["id"] for node in state["nodes"]], order_before)
        self.assertEqual(next(node for node in state["nodes"] if node["id"] == exposure_id)["params"]["exposure_ev"], 0.6)
        self.assertEqual(next(node for node in state["nodes"] if node["id"] == wb_id)["params"], {"temperature": 0.1, "tint": 0.0})
        self.assertEqual((state["preview"]["width"], state["preview"]["height"]), (_WIDTH, _HEIGHT))
        self.assertTrue(state["preview"]["data_url"].startswith("data:image/png;base64,"))
        flat = {f"{group}.{name}" for group in ("tone", "clarity", "color") for name in state["profile"][group]}
        self.assertEqual(flat, set(METRIC_INFO))
        self.assertIsInstance(state["summary"], dict)
        self.assertIn("check", state)
        self.assertGreater(_mean_luminance(self._decode(state["preview"]["data_url"], "png")), _mean_luminance(before_rgb))

        status, again = self._request("POST", "/api/commit", {"node_id": exposure_id, "params": {"exposure_ev": 0.6}})
        self.assertEqual(status, 200)
        self.assertEqual(again["state"]["history"]["length"], state["history"]["length"])
        self.assertEqual(again["state"]["audit_length"], state["audit_length"])
        after_commit = again["state"]
        fast_after = self._preview({"node_id": exposure_id, "params": {"exposure_ev": 0.7}, "fast": True})
        self._assert_fast(fast_after, node_id=exposure_id, before_state=after_commit)
        self._assert_not_mutated(after_commit)

    def test_fast_temporary_adjustments_baseline_and_direction(self) -> None:
        before = self._state()
        before_rgb = self._decode(before["preview"]["data_url"], "png")
        self.assertEqual(before["nodes"], [])

        baseline = self._preview({"fast": True})
        self._assert_fast(baseline, before_state=before)

        fast_exposure = self._preview({"type": "exposure", "params": {"exposure_ev": 0.6}, "fast": True})
        fast_exposure_rgb = self._assert_fast(fast_exposure, before_state=before)
        full_exposure = self._preview({"type": "exposure", "params": {"exposure_ev": 0.6}})
        full_exposure_rgb = self._assert_full(full_exposure, transient=True, before_state=before)
        fast_delta, _ = self._assert_direction(before_rgb, fast_exposure_rgb, full_exposure_rgb, _mean_luminance, label="临时曝光")
        self.assertGreater(fast_delta, 0.0)

        fast_wb = self._preview({"type": "white_balance", "params": {"temperature": 0.6}, "fast": True})
        fast_wb_rgb = self._assert_fast(fast_wb, before_state=before)
        full_wb = self._preview({"type": "white_balance", "params": {"temperature": 0.6}})
        full_wb_rgb = self._assert_full(full_wb, transient=True, before_state=before)
        fast_delta, _ = self._assert_direction(before_rgb, fast_wb_rgb, full_wb_rgb, _mean_warmth, label="临时白平衡")
        self.assertGreater(fast_delta, 0.0)

        fast_adjustment = self._preview({"adjustment": {"type": "white_balance", "params": {"temperature": -0.6}}, "fast": True})
        fast_adj_rgb = self._assert_fast(fast_adjustment, before_state=before)
        full_adjustment = self._preview({"adjustment": {"type": "white_balance", "params": {"temperature": -0.6}}})
        full_adj_rgb = self._assert_full(full_adjustment, transient=True, before_state=before)
        fast_delta, full_delta = self._assert_direction(before_rgb, fast_adj_rgb, full_adj_rgb, _mean_warmth, label="adjustment 形式白平衡")
        self.assertLess(fast_delta, 0.0)
        self.assertLess(full_delta, 0.0)
        self._assert_not_mutated(before)

    def test_fast_validation_errors_and_masked_node(self) -> None:
        node_id, before = self._add_node("exposure", {"exposure_ev": 0.1})

        default_status, _ = self._request("POST", "/api/preview", {"node_id": "missing-node", "params": {"exposure_ev": 0.5}})
        fast_status, fast_missing = self._request("POST", "/api/preview", {"node_id": "missing-node", "params": {"exposure_ev": 0.5}, "fast": True})
        self.assertEqual((default_status, fast_status), (404, 404))
        self.assertIs(fast_missing.get("ok"), False)
        self.assertTrue(fast_missing.get("error"))

        for payload in (
            {"node_id": node_id, "params": {"exposure_ev": 99.0}, "fast": True}, {"node_id": node_id, "params": {"exposure_ev": "x"}, "fast": True},
            {"type": "generative_repaint", "params": {}, "fast": True}, {"type": "exposure", "params": {"exposure_ev": 0.3, "bogus": 1}, "fast": True},
            {"adjustment": "x", "fast": True}, {"adjustment": {"type": "exposure"}, "fast": True},
            {"adjustment": {"type": "generative_repaint", "params": {}}, "fast": True}, {"node_id": node_id, "adjustment": {"type": "white_balance", "params": {"temperature": 0.3}}, "fast": True},
            {"node_id": 123, "params": {"exposure_ev": 0.3}, "fast": True},
            {"node_id": "", "params": {"exposure_ev": 0.3}, "fast": True}, {"type": "exposure", "params": {"exposure_ev": 0.3}, "fast": "yes"},
            {"type": "exposure", "params": {"exposure_ev": 0.3}, "fast": 1}, {"type": "exposure", "params": {"exposure_ev": 0.3}, "fast": []},
            {"type": "exposure", "params": {"exposure_ev": 0.3}, "fast": {}}, {"type": "exposure", "params": {"exposure_ev": 0.3}, "fast": None},
        ):
            with self.subTest(payload=payload):
                status, error = self._request("POST", "/api/preview", payload)
                self.assertEqual(status, 400, msg=str(error)[:300])
                self.assertIs(error.get("ok"), False)
                self.assertTrue(error.get("error"))
        self._assert_not_mutated(before)

        mask_payload = {
            "kind": "brush", "points": [[0.2, 0.2], [0.5, 0.6], [0.8, 0.8]], "radius": 0.1,
            "feather": 2.0, "normalized": True, "target": "node", "node_id": node_id,
        }
        status, masked = self._request("POST", "/api/mask", mask_payload)
        self.assertEqual(status, 200)
        masked_state = masked["state"]
        self.assertIsNotNone(next(node for node in masked_state["nodes"] if node["id"] == node_id)["mask"])
        masked_rgb = self._decode(masked_state["preview"]["data_url"], "png")
        fast_mask = self._preview({"node_id": node_id, "params": {"exposure_ev": 0.6}, "fast": True})
        fast_mask_rgb = self._assert_fast(fast_mask, node_id=node_id, before_state=masked_state)
        full_mask = self._preview({"node_id": node_id, "params": {"exposure_ev": 0.6}})
        full_mask_rgb = self._assert_full(full_mask, transient=True, before_state=masked_state, node_id=node_id)
        self._assert_direction(masked_rgb, fast_mask_rgb, full_mask_rgb, _mean_luminance, label="带蒙版节点")
        after_mask = self._assert_not_mutated(masked_state)
        self.assertIsNotNone(next(node for node in after_mask["nodes"] if node["id"] == node_id)["mask"])


if __name__ == "__main__":
    unittest.main()
