"""本地零构建 Web 调色台的 HTTP 服务（Python 标准库 http.server）。"""

from __future__ import annotations

import json
import mimetypes
import shutil
import tempfile
from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from typing import Any, Mapping
from urllib.parse import parse_qs, urlsplit

from ..adjustments.base import AdjustmentError
from ..agent.errors import AgentError
from ..core.editor import EditorError, NodeNotFoundError
from ..core.image import ImageIOError, SourceOverwriteError
from ..masks.base import MaskError
from ..protection.content_guard import ContentPolicyError
from ..substyles.errors import SubstyleError
from .errors import StudioError
from .state import StudioState
from .upload import MAX_UPLOAD

_STATIC_DIR = Path(__file__).with_name("static")
_MAX_BODY_BYTES = 8 * 1024 * 1024
_CONTENT_TYPES = {
    ".html": "text/html; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".js": "application/javascript; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".png": "image/png",
    ".svg": "image/svg+xml",
}

_POST_ROUTES: dict[str, str] = {
    "/api/upload": "upload",
    "/api/optimize": "optimize",
    "/api/download": "download",
    "/api/load": "load",
    "/api/project/load": "project_load",
    "/api/project/save": "project_save",
    "/api/projects/save": "project_save",
    "/api/style": "style",
    "/api/style/apply": "style",
    "/api/apply_style": "style",
    "/api/substyle": "style",
    "/api/substyle/apply": "style",
    "/api/substyles/apply": "style",
    "/api/look": "style",
    "/api/look/apply": "style",
    "/api/looks/apply": "style",
    "/api/auto": "auto_style",
    "/api/auto/apply": "auto_style",
    "/api/preview": "preview",
    "/api/commit": "commit",
    "/api/node/add": "node_add",
    "/api/adjustment/add": "node_add",
    "/api/node/enable": "node_enable",
    "/api/node/toggle": "node_enable",
    "/api/node/delete": "node_delete",
    "/api/node/remove": "node_delete",
    "/api/undo": "undo",
    "/api/redo": "redo",
    "/api/reset": "reset",
    "/api/mask": "mask",
    "/api/mask/apply": "mask",
    "/api/mask/brush": "mask",
    "/api/mask/clear": "mask_clear",
    "/api/mask/delete": "mask_clear",
    "/api/calibration": "calibration",
    "/api/calibration/load": "calibration",
    "/api/calibration/check": "check",
    "/api/check": "check",
    "/api/profile": "profile",
    "/api/candidate/save": "candidate_save",
    "/api/candidate/rate": "candidate_rate",
    "/api/candidate/rank": "candidate_rank",
    "/api/candidate/delete": "candidate_delete",
    "/api/candidates/clear": "candidates_clear",
    "/api/comparison/export": "comparison_export",
    "/api/candidates/export": "comparison_export",
    "/api/candidate/export": "comparison_export",
    "/api/ab/export": "comparison_export",
    "/api/export/comparison": "comparison_export",
    "/api/export": "export",
}


def format_startup_message(host: str, port: int) -> str:
    """生成启动提示；绑定 0.0.0.0 时给出局域网访问提示。"""
    if host in ("0.0.0.0", "::"):
        return (
            f"本地调色台已启动并绑定 {host}:{port}。\n"
            f"访问提示：局域网设备可通过 http://<本机局域网IP>:{port}/ 打开调色台；\n"
            "仅请在自己可信的局域网使用，按 Ctrl+C 停止。"
        )
    return (
        f"本地调色台已启动：http://{host}:{port}/\n"
        "默认仅本机可访问；按 Ctrl+C 停止。"
    )


class StudioRequestHandler(BaseHTTPRequestHandler):
    """调色台 HTTP 请求处理器。"""

    server_version = "AIStudio/0.12.1"

    @property
    def studio_state(self) -> StudioState:
        state = getattr(self.server, "studio_state", None)
        if not isinstance(state, StudioState):
            raise StudioError("服务器未初始化调色台状态。", status=500)
        return state

    def log_message(self, format: str, *args: Any) -> None:
        return None

    def _send_bytes(self, payload: bytes, content_type: str, status: int = 200) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(payload)

    def _send_json(self, payload: Mapping[str, Any], status: int = 200) -> None:
        body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        self._send_bytes(body, "application/json; charset=utf-8", status=status)

    def _send_error_payload(self, message: str, status: int, *, error_type: str = "StudioError") -> None:
        self._send_json(
            {"ok": False, "error": message, "error_type": error_type},
            status=status,
        )

    def _read_body(self, limit: int) -> bytes:
        content_length_header = self.headers.get("Content-Length")
        if content_length_header is None:
            return b""
        try:
            length = int(content_length_header)
        except ValueError as exc:
            raise StudioError("Content-Length 无效。", status=400) from exc
        if length < 0 or length > limit:
            raise StudioError("请求体过大或长度无效。", status=400)
        return self.rfile.read(length)

    def _read_json(self) -> dict[str, Any]:
        raw = self._read_body(_MAX_BODY_BYTES)
        if not raw.strip():
            return {}
        try:
            payload = json.loads(raw.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise StudioError(f"请求体不是合法 JSON：{exc}", status=400) from exc
        if not isinstance(payload, dict):
            raise StudioError("请求体必须是 JSON 对象。", status=400)
        return payload

    def _download(self) -> None:
        state = self.studio_state
        session = state.session
        state.export_dir.mkdir(parents=True, exist_ok=True)
        with tempfile.TemporaryDirectory(dir=state.export_dir) as folder:
            path = session.export(Path(folder) / "optimized.png", bit_depth=16)
            with path.open("rb") as output:
                self.send_response(200)
                self.send_header("Content-Type", "image/png")
                self.send_header("Content-Disposition", 'attachment; filename="optimized.png"')
                self.send_header("Content-Length", str(path.stat().st_size))
                self.send_header("Cache-Control", "no-store")
                self.end_headers()
                shutil.copyfileobj(output, self.wfile)

    def _serve_static(self, relative: str) -> bool:
        if relative in ("", "/"):
            relative = "index.html"
        candidate = (_STATIC_DIR / relative.lstrip("/")).resolve()
        if _STATIC_DIR.resolve() not in candidate.parents and candidate != _STATIC_DIR.resolve():
            return False
        if not candidate.is_file():
            return False
        content_type = _CONTENT_TYPES.get(
            candidate.suffix.lower(),
            mimetypes.guess_type(candidate.name)[0] or "application/octet-stream",
        )
        self._send_bytes(candidate.read_bytes(), content_type)
        return True

    def _query_dict(self, query: str) -> dict[str, str]:
        parsed = parse_qs(query, keep_blank_values=True)
        return {key: values[-1] for key, values in parsed.items() if values}

    def do_GET(self) -> None:
        parsed = urlsplit(self.path)
        route = parsed.path
        try:
            if route in ("/", "/index.html"):
                self._serve_static("index.html")
                return
            if route.startswith("/static/"):
                if self._serve_static(route[len("/static/") :]):
                    return
                self._send_error_payload("静态文件不存在。", 404, error_type="NotFound")
                return
            if route == "/favicon.ico":
                self.send_response(204)
                self.end_headers()
                return
            query = self._query_dict(parsed.query)
            if route == "/api/state":
                self._send_json(self.studio_state.snapshot())
                return
            if route == "/api/projects":
                self._send_json(self.studio_state.list_projects())
                return
            if route == "/api/preview":
                self._send_json(self.studio_state.preview_node(query))
                return
            if route == "/api/profile":
                self._send_json(self.studio_state.profile(query))
                return
            if route == "/api/check":
                self._send_json(self.studio_state.check(query))
                return
            if route == "/api/mask/overlay":
                node_id = query.get("node_id")
                target = query.get("target")
                self._send_json(
                    self.studio_state.mask_overlay(node_id=node_id, target=target)
                )
                return
            self._send_error_payload(f"未知接口：{route}", 404, error_type="NotFound")
        except StudioError as exc:
            self._send_error_payload(str(exc), exc.status)
        except Exception as exc:
            self._send_error_payload(f"服务器内部错误：{exc}", 500, error_type=type(exc).__name__)

    def do_POST(self) -> None:
        parsed = urlsplit(self.path)
        route = parsed.path
        action = _POST_ROUTES.get(route)
        if action is None:
            self._send_error_payload(f"未知接口：{route}", 404, error_type="NotFound")
            return
        try:
            if action == "upload":
                if self.headers.get_content_type() != "application/octet-stream":
                    raise StudioError("请用文件选择器打开照片。", status=415)
                self._send_json(self.studio_state.upload(self._read_body(MAX_UPLOAD)))
                return
            payload = self._read_json()
            if action == "download":
                self._download()
                return
            result = self._dispatch_post(action, payload)
            self._send_json(result)
        except StudioError as exc:
            self._send_error_payload(str(exc), exc.status)
        except ContentPolicyError as exc:
            self._send_error_payload(f"内容守卫拒绝该操作：{exc}", 403, error_type="ContentPolicyError")
        except NodeNotFoundError as exc:
            self._send_error_payload(str(exc), 404, error_type="NodeNotFoundError")
        except SourceOverwriteError as exc:
            self._send_error_payload(str(exc), 403, error_type="SourceOverwriteError")
        except (AdjustmentError, AgentError, MaskError, SubstyleError, EditorError, ImageIOError, ValueError, TypeError, KeyError) as exc:
            self._send_error_payload(str(exc), 400, error_type=type(exc).__name__)
        except Exception as exc:
            self._send_error_payload(f"服务器内部错误：{exc}", 500, error_type=type(exc).__name__)

    def _dispatch_post(self, action: str, payload: dict[str, Any]) -> dict[str, Any]:
        state = self.studio_state
        if action == "optimize":
            return state.optimize(payload.get("text", ""))
        if action == "load":
            project_id = payload.get("project_id") or payload.get("project")
            if project_id is not None:
                return state.load_project(str(project_id))
            image_path = (
                payload.get("path")
                or payload.get("image")
                or payload.get("image_path")
            )
            if image_path is None:
                raise StudioError("load 需要 path 或 project_id。", status=400)
            return state.load_image(image_path)
        if action == "project_load":
            project_id = payload.get("project_id") or payload.get("id")
            if project_id is None:
                raise StudioError("project_id 不能为空。", status=400)
            return state.load_project(str(project_id))
        if action == "project_save":
            return state.save_project(
                payload.get("name"),
                project_id=payload.get("project_id") or payload.get("id"),
            )
        if action == "style":
            return state.apply_style(payload)
        if action == "auto_style":
            merged = dict(payload)
            merged.setdefault("kind", "auto")
            return state.apply_style(merged)
        if action == "preview":
            return state.preview_node(payload)
        if action == "commit":
            return state.commit_node(payload)
        if action == "node_add":
            return state.add_node(payload)
        if action == "node_enable":
            return state.set_node_enabled(payload)
        if action == "node_delete":
            return state.delete_node(payload)
        if action == "undo":
            return state.undo()
        if action == "redo":
            return state.redo()
        if action == "reset":
            return state.reset()
        if action == "mask":
            return state.apply_mask(payload)
        if action == "mask_clear":
            return state.clear_mask(payload)
        if action == "calibration":
            calibration_path = (
                payload.get("path")
                or payload.get("calibration_path")
                or payload.get("file")
            )
            if calibration_path is None:
                raise StudioError("calibration 需要 path。", status=400)
            result = state.load_calibration_file(calibration_path)
            result["state"] = state.snapshot()
            return result
        if action == "check":
            merged = dict(payload)
            if (
                "calibration_path" not in merged
                and merged.get("path") is not None
            ):
                merged["calibration_path"] = merged.get("path")
            return state.check(merged)
        if action == "profile":
            return state.profile(payload)
        if action == "candidate_save":
            return state.save_candidate(payload)
        if action == "candidate_rate":
            return state.rate_candidate(payload)
        if action == "candidate_rank":
            return state.rank_candidate(payload)
        if action == "candidate_delete":
            return state.delete_candidate(payload)
        if action == "candidates_clear":
            return state.clear_candidates()
        if action == "comparison_export":
            return state.export_comparison(payload)
        if action == "export":
            return state.export_image(payload)
        raise StudioError(f"未知操作：{action}", status=404)


class StudioServer(HTTPServer):
    """绑定 :class:`StudioRequestHandler` 与 :class:`StudioState` 的 HTTP 服务器。"""

    allow_reuse_address = True

    def __init__(self, server_address: tuple[str, int], state: StudioState) -> None:
        if not isinstance(state, StudioState):
            raise TypeError("state 必须是 StudioState。")
        self.studio_state = state
        super().__init__(server_address, StudioRequestHandler)


def create_server(
    host: str = "127.0.0.1",
    port: int = 8765,
    state: StudioState | None = None,
    *,
    state_kwargs: Mapping[str, Any] | None = None,
    **kwargs: Any,
) -> StudioServer:
    """创建调色台服务器（测试可传 ``port=0`` 获取随机端口）。"""
    if not isinstance(host, str) or not host.strip():
        raise ValueError("host 必须是非空字符串。")
    if isinstance(port, bool) or not isinstance(port, int) or not 0 <= port <= 65535:
        raise ValueError("port 必须在 0-65535 之间。")
    if state is None:
        merged: dict[str, Any] = dict(state_kwargs or {})
        merged.update(kwargs)
        state = StudioState(**merged)
    elif kwargs or state_kwargs:
        raise TypeError("传入 state 时不能再传 state_kwargs 或其他参数。")
    return StudioServer((host, port), state)


def run_studio(
    image: str | None = None,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    dataset_dir: str = "build/studio_training",
    store_dir: str = "build/studio_projects",
    export_dir: str | None = None,
    calibration_path: str | None = None,
) -> int:
    """启动本地零构建 Web 调色台并阻塞直到 Ctrl+C。"""
    state = StudioState(
        dataset_dir=dataset_dir,
        store_dir=store_dir,
        export_dir=export_dir,
        initial_image=image,
        calibration_path=calibration_path,
    )
    server = create_server(host, port, state=state)
    bound_host, bound_port = server.server_address[0], server.server_address[1]
    print(format_startup_message(host, bound_port))
    print(f"工作目录：数据集 {state.dataset_dir}；工程 {state.store_dir}；导出 {state.export_dir}")
    if bound_host != host:
        print(f"实际绑定地址：{bound_host}:{bound_port}")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\n已停止本地调色台。")
    finally:
        server.server_close()
        state.close()
    return 0


__all__ = [
    "StudioRequestHandler",
    "StudioServer",
    "create_server",
    "format_startup_message",
    "run_studio",
]
