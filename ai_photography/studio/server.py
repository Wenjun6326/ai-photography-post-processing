"""本地浏览器调色台后端：仅本机回环、带 token、标准库 HTTP 服务器（Stage 11 硬化）。

设计边界：

* 只监听回环地址（默认 ``127.0.0.1``，端口 ``0`` 表示由系统分配）；非回环 host
  直接拒绝；不联网、不下载、不调用生成式模型、不训练；
* 所有 ``/api/*`` 请求必须带 ``X-Studio-Token``，缺失 / 错误返回 401 JSON；
* Host 白名单防 DNS rebinding；写操作（POST / DELETE / PUT / PATCH）校验
  ``Origin`` / ``Sec-Fetch-Site`` 同源策略；不设置任何 CORS 头，OPTIONS 返回 405；
* 静态资源只从包内 ``static/`` 读取固定的 ``/``、``/app.js``、``/style.css``
  （``/favicon.ico`` 返回 204），不接受任意路径，杜绝路径穿越 / 目录枚举；
* 上传先做大小上限与**解码前文件头尺寸检查**（PNG / JPEG / WebP / BMP / TIFF），
  拒绝解压炸弹；会话不长期保存解码 ``ImageData``；限制会话数量、临时字节预算与
  全局渲染并发（忙返回 429，不排队）；
* 上传照片只写入系统临时目录（``tempfile.mkdtemp``）的随机会话目录，用随机
  文件名保存；用户原图只读、不覆盖；导出在临时目录生成后返回二进制并删除；
  服务关闭 / 会话删除时清理临时目录；
* 所有编辑都委托给 :mod:`ai_photography.studio.engine`，后者只通过 ``Editor`` /
  ``apply_look`` / ``apply_auto_plan`` 操作图像（内容守卫、审计、历史生效）；
* 响应带 ``X-Content-Type-Options: nosniff``、``Referrer-Policy: no-referrer``、
  ``Cache-Control: no-store``；HTML 带 CSP；不设置任何 CORS 头，不响应预检；
* 错误响应统一为 ``{"ok": false, "error": {"code": ..., "message": ...}}``，
  不返回 traceback / 服务器路径 / ``source_path`` / 临时文件名；
* 预览在缩小的预览尺寸上渲染，导出才完整分辨率；自动蒙版计划在完整原图上规划
  一次并缓存，预览使用缩小蒙版、导出使用完整蒙版。

公开接口见 :mod:`ai_photography.studio`：``DEFAULT_PORT``、``StudioServer``、
``create_studio_server``、``run_studio``。
"""

from __future__ import annotations

import hmac
import ipaddress
import json
import os
import re
import secrets
import select
import shutil
import socket
import socketserver
import sys
import tempfile
import threading
import time
import urllib.parse
import webbrowser
from collections import OrderedDict
from contextlib import contextmanager
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from uuid import uuid4

from ..auto import AutoMaskPlanner
from ..core.image import (
    ImageIOError,
    ImageLoadError,
    UnsupportedImageFormatError,
    load_image,
)
from . import engine
from .engine import ApiError, ExportResult

#: 默认监听端口（仅绑定 ``127.0.0.1``）。
DEFAULT_PORT = 8765

#: 包内静态资源目录（前端独占；后端只读固定文件名）。
_STATIC_DIR = Path(__file__).resolve().parent / "static"

#: 允许的静态路由：路径 → (静态文件名, Content-Type)。
_STATIC_ROUTES: dict[str, tuple[str, str]] = {
    "/": ("index.html", "text/html; charset=utf-8"),
    "/app.js": ("app.js", "text/javascript; charset=utf-8"),
    "/style.css": ("style.css", "text/css; charset=utf-8"),
}

#: HTML 页面 CSP（前端不使用 inline script / inline style / 外部资源）。
_CSP = (
    "default-src 'self'; img-src 'self' data: blob:; style-src 'self'; "
    "script-src 'self'; connect-src 'self'; object-src 'none'; "
    "base-uri 'none'; frame-ancestors 'none'"
)

#: 请求体超限时，最多读取并丢弃多少字节（且只等待很短时间），避免被超大上传拖住。
_OVERSIZE_DRAIN_BYTES = 64 * 1024
_OVERSIZE_DRAIN_TIMEOUT = 0.05
#: 单次读取请求体的块大小。
_READ_CHUNK_BYTES = 64 * 1024
#: 单个客户端连接的读写超时（秒）。
_SOCKET_TIMEOUT_SECONDS = 30

#: 允许的 Host 头主机名（防 DNS rebinding；请求未带 Host 时放行原始客户端）。
_LOOPBACK_HOSTNAMES = frozenset({"127.0.0.1", "localhost", "::1"})

#: BaseHTTPRequestHandler.send_error 的兜底映射（保持 JSON 错误格式）。
_ERROR_CODES: dict[int, str] = {
    400: "bad_request",
    404: "not_found",
    405: "method_not_allowed",
    408: "request_timeout",
    411: "length_required",
    413: "payload_too_large",
    414: "uri_too_long",
    431: "headers_too_large",
    500: "internal_error",
    505: "http_version_not_supported",
}
_ERROR_MESSAGES: dict[int, str] = {
    400: "请求格式无效。",
    404: "未找到请求的资源。",
    405: "该接口不支持此请求方法。",
    408: "请求处理超时，请重试。",
    411: "请求必须提供 Content-Length，不支持分块传输。",
    413: "请求体过大。",
    414: "请求地址过长。",
    431: "请求头过大。",
    500: "服务器处理请求时出错，请稍后重试。",
    505: "不支持的 HTTP 版本。",
}

_LOG_PREFIX = "[studio]"


def _log_line(text: str) -> None:
    """向 stderr 输出一行简短诊断（不输出 traceback / base64 / 图片内容）。"""
    try:
        print(f"{_LOG_PREFIX} {text}", file=sys.stderr, flush=True)
    except Exception:  # pragma: no cover - 控制台不可用时静默
        pass


def _log_internal(exc: BaseException | None, context: str) -> None:
    """记录一行简短内部错误（只记录异常类型 + 上下文），不打印消息 / traceback。

    异常消息可能包含系统临时目录路径、用户文件名或原始文件路径；既不返回给
    客户端，也不写入控制台，避免路径泄漏。
    """
    if exc is None:
        _log_line(f"internal error ({context})")
        return
    _log_line(f"internal error ({context}): {type(exc).__name__}")


def _normalize_loopback_host(host: Any) -> str:
    """校验并规范化监听 host：只允许回环地址（127.0.0.1 / localhost / ::1 等）。

    Raises:
        ValueError: host 不是字符串、为空，或不是回环地址。
    """
    if not isinstance(host, str) or not host.strip():
        raise ValueError("host 必须是非空的回环地址字符串（例如 127.0.0.1）。")
    value = host.strip()
    if value.lower() == "localhost":
        return "localhost"
    try:
        address = ipaddress.ip_address(value)
    except ValueError as exc:
        raise ValueError(
            f"不允许绑定非回环地址 {value!r}；调色台仅允许本机回环 host"
            "（例如 127.0.0.1 / localhost / ::1）。"
        ) from exc
    if not address.is_loopback:
        raise ValueError(
            f"不允许绑定非回环地址 {value!r}；调色台仅允许本机回环 host"
            "（例如 127.0.0.1 / localhost / ::1）。"
        )
    return str(address)


def _validate_port(port: Any) -> int:
    """校验监听端口（0–65535 的整数；0 表示由系统分配）。

    Raises:
        ValueError: 端口不是合法整数或超出范围。
    """
    if isinstance(port, bool) or not isinstance(port, int) or not 0 <= port <= 65535:
        raise ValueError("port 必须是 0–65535 的整数（0 表示自动选择空闲端口）。")
    return int(port)


def _validate_preview_max_side(value: Any) -> int:
    """校验预览长边上限（64–8192 的整数；默认 1200）。"""
    if (
        isinstance(value, bool)
        or not isinstance(value, int)
        or not engine.PREVIEW_MAX_SIDE_MIN <= value <= engine.PREVIEW_MAX_SIDE_MAX
    ):
        raise ValueError(
            f"preview_max_side 必须是 {engine.PREVIEW_MAX_SIDE_MIN}–"
            f"{engine.PREVIEW_MAX_SIDE_MAX} 的整数。"
        )
    return int(value)


def _validate_concurrency(value: Any) -> int:
    """校验全局重操作并发上限（1–32 的整数）。"""
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= 32:
        raise ValueError("max_concurrent_renders 必须是 1–32 的整数。")
    return int(value)


@dataclass
class _Session:
    """一个上传会话：临时原图路径、元数据、缓存预览 / 度量 / 自动方案。

    不在会话对象中长期保存完整解码后的 ``ImageData``：每次预览 / 导出请求在
    并发上限保护下从临时原图重新解码，请求结束后即释放。
    """

    session_id: str
    filename: str
    source_path: Path
    directory: Path
    width: int
    height: int
    size_bytes: int
    source_preview: str
    source_profile: dict[str, Any]
    last_access: float = field(default_factory=time.monotonic)
    render_lock: threading.Lock = field(default_factory=threading.Lock)
    auto_plan: Any | None = None


class _StudioHTTPServer(ThreadingHTTPServer):
    """带 StudioServer 引用、精简错误输出与回环绑定的 ThreadingHTTPServer。

    * ``daemon_threads = False`` + ``block_on_close = True``：``server_close()``
      会等待在途请求线程结束，确保随后清理临时目录时没有文件仍被占用；
    * 重写 ``server_bind`` 跳过 ``socket.getfqdn``（避免不必要的本机 DNS 查询）；
    * 重写 ``handle_error`` 只输出一行简短错误（不打印 traceback / 请求内容）。
    """

    daemon_threads = False
    block_on_close = True
    # Windows 上 SO_REUSEADDR 允许重复绑定同一端口（端口劫持）；只在 POSIX 复用。
    allow_reuse_address = os.name != "nt"
    request_queue_size = 32

    def __init__(
        self,
        server_address: tuple[str, int],
        handler_cls: type[BaseHTTPRequestHandler],
        studio: "StudioServer",
    ) -> None:
        self.studio = studio
        super().__init__(server_address, handler_cls)

    def server_bind(self) -> None:
        """绑定并记录 server_name / server_port，不做反向 DNS 查询。"""
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name = str(host)
        self.server_port = int(port)

    def handle_error(self, request: Any, client_address: Any) -> None:
        """线程内未捕获异常：只记录一行简短信息，不打印 traceback。"""
        exc = sys.exc_info()[1]
        _log_internal(exc, "request")


class _StudioHTTPServerV6(_StudioHTTPServer):
    """IPv6 回环（``::1``）版本。"""

    address_family = socket.AF_INET6


class _StudioRequestHandler(BaseHTTPRequestHandler):
    """调色台 HTTP 请求处理器：路由、token、静态资源、安全头与 JSON 错误。"""

    protocol_version = "HTTP/1.1"
    server_version = "AI-Photography-Studio"
    sys_version = ""
    timeout = _SOCKET_TIMEOUT_SECONDS

    # ------------------------------------------------------------------
    # 基础工具
    # ------------------------------------------------------------------
    @property
    def studio(self) -> "StudioServer":
        """当前请求所属的 :class:`StudioServer`。"""
        return self.server.studio  # type: ignore[attr-defined]

    def log_message(self, format: str, *args: Any) -> None:
        """不输出逐请求访问日志（避免噪声；错误由 ``_log_internal`` 简短记录）。"""
        return None

    def version_string(self) -> str:
        """只暴露产品名，不暴露 Python / 实现细节。"""
        return self.server_version

    def send_error(self, code: int, message: str | None = None, explain: str | None = None) -> None:
        """把 BaseHTTPRequestHandler 的兜底错误统一成 JSON 格式（不泄漏细节）。"""
        try:
            status = int(code)
        except (TypeError, ValueError):
            status = 500
        error_code = _ERROR_CODES.get(status, "http_error")
        if status == 501:
            # 未实现的请求方法统一视为 405（/api/* 未支持方法要求 405 JSON）。
            status, error_code = 405, "method_not_allowed"
        if not hasattr(self, "close_connection"):
            self.close_connection = True
        self._response_sent = False
        try:
            self._send_json_error(status, error_code, _ERROR_MESSAGES.get(status, "请求无法处理。"))
        except OSError:
            self.close_connection = True

    # ------------------------------------------------------------------
    # 分发
    # ------------------------------------------------------------------
    def do_GET(self) -> None:  # noqa: N802 - BaseHTTPRequestHandler 约定
        self._safe_handle("GET")

    def do_HEAD(self) -> None:  # noqa: N802
        self._safe_handle("HEAD")

    def do_POST(self) -> None:  # noqa: N802
        self._safe_handle("POST")

    def do_DELETE(self) -> None:  # noqa: N802
        self._safe_handle("DELETE")

    def do_OPTIONS(self) -> None:  # noqa: N802
        self._safe_handle("OPTIONS")

    def do_PUT(self) -> None:  # noqa: N802
        self._safe_handle("PUT")

    def do_PATCH(self) -> None:  # noqa: N802
        self._safe_handle("PATCH")

    def _safe_handle(self, method: str) -> None:
        """统一异常边界：ApiError → JSON；断连静默；其他异常 → 500 通用 JSON。"""
        self._response_sent = False
        try:
            self._handle(method)
        except ApiError as exc:
            if exc.status >= 500:
                _log_line(f"api error {exc.status} {exc.code}")
            self._try_send_error(exc)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            self.close_connection = True
        except (TimeoutError, socket.timeout):
            self._try_send_error(ApiError(408, "request_timeout", "请求处理超时，请重试。"))
        except OSError as exc:
            if self._response_sent:
                self.close_connection = True
                return
            _log_internal(exc, "request")
            self._try_send_error(
                ApiError(500, "internal_error", "服务器处理请求时出错，请稍后重试。")
            )
        except Exception as exc:  # noqa: BLE001 - 错误响应绝不泄漏 traceback
            _log_internal(exc, "request")
            self._try_send_error(
                ApiError(500, "internal_error", "服务器处理请求时出错，请稍后重试。")
            )

    def _handle(self, method: str) -> None:
        """按路径与方法路由请求。"""
        try:
            path = urllib.parse.urlsplit(self.path).path or "/"
        except ValueError as exc:
            raise ApiError(400, "bad_request", "请求路径无效。") from exc

        if not self._host_allowed():
            raise ApiError(403, "forbidden_host", "仅允许通过本机回环地址访问调色台。")

        if method == "OPTIONS":
            # 不响应跨域预检：始终 405、不带任何 CORS 头。
            self._send_json_error(
                405,
                "method_not_allowed",
                "不响应跨域预检请求；调色台仅允许本机同源访问。",
                headers={"Allow": self._allow_for_path(path)},
            )
            return

        if path.startswith("/api/"):
            self._require_token()
            if method in ("POST", "DELETE", "PUT", "PATCH") and not self._cross_origin_allowed():
                raise ApiError(
                    403,
                    "forbidden_origin",
                    "仅允许本机同源请求修改调色台状态（Origin / Sec-Fetch-Site 校验失败）。",
                )
            if method == "HEAD":
                self._send_json_error(
                    405,
                    "method_not_allowed",
                    "该接口不支持 HEAD 请求。",
                    headers={"Allow": self._allow_for_path(path)},
                    head_only=True,
                )
                return
            self._handle_api(method, path)
            return

        if method in ("POST", "DELETE", "PUT", "PATCH") and not self._cross_origin_allowed():
            raise ApiError(
                403,
                "forbidden_origin",
                "仅允许本机同源请求修改调色台状态（Origin / Sec-Fetch-Site 校验失败）。",
            )

        if method == "HEAD":
            self._handle_static(path, head_only=True)
            return
        if method == "GET":
            self._handle_static(path, head_only=False)
            return
        if path in _STATIC_ROUTES or path == "/favicon.ico":
            self._send_json_error(
                405,
                "method_not_allowed",
                "该资源仅支持 GET / HEAD 请求。",
                headers={"Allow": "GET, HEAD"},
            )
            return
        raise ApiError(404, "not_found", "未找到请求的资源。")

    def _allow_for_path(self, path: str) -> str:
        """粗略计算某路径允许的方法（用于 405 的 ``Allow`` 头与 OPTIONS）。"""
        if path == "/api/meta":
            return "GET"
        if path in ("/api/session", "/api/render", "/api/export"):
            return "POST"
        if path.startswith("/api/session/"):
            return "DELETE"
        if path in _STATIC_ROUTES or path == "/favicon.ico":
            return "GET, HEAD"
        return "GET, HEAD"

    # ------------------------------------------------------------------
    # 安全：Host / token
    # ------------------------------------------------------------------
    def _host_allowed(self) -> bool:
        """校验 Host 头：只接受本机回环主机名与当前端口（防 DNS rebinding）。

        未携带 Host 的原始请求（如 HTTP/1.0 客户端）放行；浏览器与测试客户端
        都会带 Host；空 Host / 非回环 Host（例如 ``evil.example``）→ 403。
        """
        raw_host = self.headers.get("Host") if self.headers is not None else None
        if raw_host is None:
            return True
        host = raw_host.strip()
        if not host:
            return False
        if "@" in host or "/" in host or "\\" in host:
            return False
        try:
            parsed = urllib.parse.urlsplit("//" + host)
            hostname = parsed.hostname
            port = parsed.port
        except ValueError:
            return False
        if hostname is None:
            return False
        allowed = set(_LOOPBACK_HOSTNAMES)
        allowed.add(self.studio.host.lower())
        if hostname.lower() not in allowed:
            return False
        if port is not None and port != self.studio.port:
            return False
        return True

    def _cross_origin_allowed(self) -> bool:
        """校验写操作（POST / DELETE / PUT / PATCH）的同源策略。

        策略（与 ``docs/studio.md`` / 契约一致）：

        * ``Origin`` 存在时必须是当前调色台的本机同源（scheme 为 ``http``，主机名
          在本机回环白名单内，端口等于当前服务端口）；``null`` / 其他源 / 畸形值
          一律拒绝；
        * ``Sec-Fetch-Site`` 存在时只接受 ``same-origin`` / ``none``；``cross-site``
          及其他值拒绝（纵深防御，不依赖 Host 唯一）；
        * 两个头都缺失（非浏览器 / 老客户端）时放行，仍受 Host 白名单 + token 保护。
        """
        if self.headers is None:
            return True
        raw_origin = self.headers.get("Origin")
        if raw_origin is not None:
            origin = raw_origin.strip()
            if not origin or origin.lower() == "null":
                return False
            try:
                parsed = urllib.parse.urlsplit(origin)
            except ValueError:
                return False
            if parsed.scheme.lower() != "http" or parsed.username or parsed.password:
                return False
            hostname = parsed.hostname
            try:
                port = parsed.port
            except ValueError:
                return False
            if hostname is None or port != self.studio.port:
                return False
            allowed = set(_LOOPBACK_HOSTNAMES)
            allowed.add(self.studio.host.lower())
            if hostname.lower() not in allowed:
                return False
            if parsed.path not in ("", "/") or parsed.query or parsed.fragment:
                return False
        raw_fetch_site = self.headers.get("Sec-Fetch-Site")
        if raw_fetch_site is not None:
            site = raw_fetch_site.strip().lower()
            if site not in ("same-origin", "none"):
                return False
        return True

    def _client_gone(self) -> bool:
        """尽力判断客户端连接是否已断开（用于在重操作之间尽早停止后续工作）。"""
        connection = getattr(self, "connection", None)
        if connection is None:
            return False
        try:
            readable, _, _ = select.select([connection], [], [], 0)
            if not readable:
                return False
            peeked = connection.recv(1, socket.MSG_PEEK)
            return peeked == b""
        except (OSError, ValueError):
            return True

    def _require_token(self) -> None:
        """校验 ``X-Studio-Token``；缺失 / 错误 → 401 JSON。"""
        provided = self.headers.get("X-Studio-Token") if self.headers is not None else None
        expected = self.studio.token
        ok = False
        if isinstance(provided, str):
            try:
                ok = hmac.compare_digest(
                    provided.encode("utf-8"), expected.encode("utf-8")
                )
            except (TypeError, UnicodeEncodeError):  # pragma: no cover - 防御性
                ok = False
        if not ok:
            raise ApiError(
                401,
                "unauthorized",
                "缺少或无效的访问令牌（X-Studio-Token）。请从调色台页面进入。",
            )

    # ------------------------------------------------------------------
    # 静态资源
    # ------------------------------------------------------------------
    def _handle_static(self, path: str, *, head_only: bool) -> None:
        """只提供固定静态路由；未知路径 404；/favicon.ico → 204。"""
        if path == "/favicon.ico":
            self._send_no_content()
            return
        route = _STATIC_ROUTES.get(path)
        if route is None:
            raise ApiError(404, "not_found", "未找到请求的资源。")
        filename, content_type = route
        if path == "/":
            body = self._render_index()
            headers = [
                ("Content-Type", content_type),
                ("Content-Security-Policy", _CSP),
            ]
        else:
            body = self._read_static_asset(filename)
            headers = [("Content-Type", content_type)]
        self._send_bytes(200, body, headers, head_only=head_only)

    def _read_static_asset(self, filename: str) -> bytes:
        """读取固定的静态文件名（不接受请求路径拼接，杜绝路径穿越）。"""
        target = self.studio.static_dir / filename
        try:
            return target.read_bytes()
        except OSError as exc:
            raise ApiError(
                503,
                "static_missing",
                "前端静态资源尚未就绪，请稍后重试或重新安装完整包。",
            ) from exc

    def _render_index(self) -> bytes:
        """读取 index.html 并替换 ``__STUDIO_TOKEN__`` 为本次服务 token。"""
        try:
            text = (self.studio.static_dir / "index.html").read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError) as exc:
            raise ApiError(
                503,
                "static_missing",
                "前端静态资源尚未就绪，请稍后重试或重新安装完整包。",
            ) from exc
        token = self.studio.token
        html = text.replace("__STUDIO_TOKEN__", token)
        if 'name="studio-token"' not in html:
            # 防御性兜底：前端若漏写占位符，仍在 <head> 起始处注入 meta token。
            meta = f'<meta name="studio-token" content="{token}">'
            match = re.search(r"<head[^>]*>", html, flags=re.IGNORECASE)
            if match is None:
                html = meta + html
            else:
                html = html[: match.end()] + meta + html[match.end() :]
        return html.encode("utf-8")

    # ------------------------------------------------------------------
    # API 路由
    # ------------------------------------------------------------------
    def _handle_api(self, method: str, path: str) -> None:
        """处理 ``/api/*``（调用前已校验 token）。"""
        if path == "/api/meta":
            if method != "GET":
                self._send_json_error(
                    405,
                    "method_not_allowed",
                    "该接口仅支持 GET 请求。",
                    headers={"Allow": "GET"},
                )
                return
            payload: dict[str, Any] = {"ok": True}
            payload.update(
                engine.build_meta(
                    preview_max_side=self.studio.preview_max_side,
                    max_sessions=self.studio.max_sessions,
                    max_temp_bytes=self.studio.max_temp_bytes,
                    max_concurrent_renders=self.studio.max_concurrent_renders,
                )
            )
            self._send_json(200, payload)
            return

        if path == "/api/session":
            if method != "POST":
                self._send_json_error(
                    405,
                    "method_not_allowed",
                    "该接口仅支持 POST 请求。",
                    headers={"Allow": "POST"},
                )
                return
            self._handle_upload()
            return

        if path == "/api/render":
            if method != "POST":
                self._send_json_error(
                    405,
                    "method_not_allowed",
                    "该接口仅支持 POST 请求。",
                    headers={"Allow": "POST"},
                )
                return
            self._handle_render()
            return

        if path == "/api/export":
            if method != "POST":
                self._send_json_error(
                    405,
                    "method_not_allowed",
                    "该接口仅支持 POST 请求。",
                    headers={"Allow": "POST"},
                )
                return
            self._handle_export()
            return

        if path.startswith("/api/session/"):
            session_id = path[len("/api/session/") :]
            if method != "DELETE":
                self._send_json_error(
                    405,
                    "method_not_allowed",
                    "该接口仅支持 DELETE 请求。",
                    headers={"Allow": "DELETE"},
                )
                return
            self.studio.delete_session(session_id)
            self._send_json(200, {"ok": True})
            return

        raise ApiError(404, "not_found", "未找到请求的 API。")

    def _handle_upload(self) -> None:
        """``POST /api/session``：读取原始图片字节并创建会话（201）。"""
        raw = self._read_body(engine.MAX_UPLOAD_BYTES)
        filename_header = self.headers.get("X-Filename") if self.headers is not None else None
        result = self.studio.create_session(raw, filename_header)
        payload: dict[str, Any] = {"ok": True}
        payload.update(result)
        self._send_json(201, payload)

    def _handle_render(self) -> None:
        """``POST /api/render``：解析 JSON → 会话渲染 → 200 JSON。"""
        raw = self._read_body(engine.MAX_JSON_BYTES)
        payload = engine.decode_json_object(raw)
        result = self.studio.render(payload, should_cancel=self._client_gone)
        response: dict[str, Any] = {"ok": True}
        response.update(result)
        self._send_json(200, response)

    def _handle_export(self) -> None:
        """``POST /api/export``：解析 JSON → 完整分辨率成片 → 200 二进制。"""
        raw = self._read_body(engine.MAX_JSON_BYTES)
        payload = engine.decode_json_object(raw)
        result: ExportResult = self.studio.export(payload, should_cancel=self._client_gone)
        headers = [
            ("Content-Type", result.content_type),
            ("Content-Disposition", f'attachment; filename="{result.filename}"'),
        ]
        self._send_bytes(200, result.data, headers)

    # ------------------------------------------------------------------
    # 请求体读取
    # ------------------------------------------------------------------
    def _read_body(self, limit: int) -> bytes:
        """读取受限于 ``limit`` 的请求体；超限 → 413（尽量排空以便客户端读到响应）。"""
        transfer_encoding = (
            self.headers.get("Transfer-Encoding") if self.headers is not None else None
        )
        if transfer_encoding is not None and transfer_encoding.strip().lower() not in (
            "",
            "identity",
        ):
            raise ApiError(
                411,
                "length_required",
                "请求必须提供 Content-Length，不支持分块传输。",
            )
        raw_length = self.headers.get("Content-Length") if self.headers is not None else None
        if raw_length is None:
            return b""
        try:
            length = int(str(raw_length).strip())
        except (TypeError, ValueError) as exc:
            raise ApiError(400, "bad_request", "Content-Length 无效。") from exc
        if length < 0:
            raise ApiError(400, "bad_request", "Content-Length 无效。")
        if length > limit:
            self._drain_body(length)
            raise ApiError(
                413,
                "payload_too_large",
                f"请求体过大：上限为 {limit} 字节（约 {limit // (1024 * 1024)} MiB）。",
            )
        if length == 0:
            return b""
        try:
            data = self.rfile.read(length)
        except (TimeoutError, socket.timeout) as exc:
            raise ApiError(408, "request_timeout", "读取请求内容超时，请重试。") from exc
        if len(data) != length:
            raise ApiError(400, "bad_request", "请求体不完整，请重试。")
        return data

    def _drain_body(self, length: int) -> None:
        """超限时最多短暂读取一小段请求体；不等待超大上传完成。

        只尝试读取 ``_OVERSIZE_DRAIN_BYTES`` 且单次读取超时很短；随后立即发送
        413 并关闭连接，避免恶意 / 误传超大文件拖住线程或占满内存。
        """
        remaining = min(length, _OVERSIZE_DRAIN_BYTES)
        connection = getattr(self, "connection", None)
        old_timeout: Any = None
        if connection is not None:
            try:
                old_timeout = connection.gettimeout()
                connection.settimeout(_OVERSIZE_DRAIN_TIMEOUT)
            except OSError:
                connection = None
        try:
            while remaining > 0:
                chunk = self.rfile.read(min(_READ_CHUNK_BYTES, remaining))
                if not chunk:
                    break
                remaining -= len(chunk)
        except (OSError, TimeoutError, socket.timeout):
            pass
        finally:
            if connection is not None and old_timeout is not None:
                try:
                    connection.settimeout(old_timeout)
                except OSError:
                    pass

    # ------------------------------------------------------------------
    # 响应发送
    # ------------------------------------------------------------------
    def _send_json(
        self,
        status: int,
        payload: dict[str, Any],
        *,
        extra_headers: Any = (),
        head_only: bool = False,
    ) -> None:
        """发送 JSON 响应（UTF-8、no-store、统一安全头）。"""
        try:
            body = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        except (TypeError, ValueError, RecursionError):
            _log_line("response serialization failed")
            status = 500
            body = json.dumps(
                {
                    "ok": False,
                    "error": {
                        "code": "internal_error",
                        "message": "服务器处理请求时出错，请稍后重试。",
                    },
                },
                ensure_ascii=False,
            ).encode("utf-8")
            extra_headers = ()
        if isinstance(extra_headers, dict):
            pairs = list(extra_headers.items())
        else:
            pairs = [tuple(pair) for pair in extra_headers]
        headers = [("Content-Type", "application/json; charset=utf-8"), *pairs]
        self._send_bytes(status, body, headers, head_only=head_only)

    def _send_json_error(
        self,
        status: int,
        code: str,
        message: str,
        *,
        headers: Any = (),
        head_only: bool = False,
    ) -> None:
        """发送统一错误 JSON：``{"ok": false, "error": {"code", "message"}}``。"""
        payload = {"ok": False, "error": {"code": code, "message": message}}
        self._send_json(status, payload, extra_headers=headers, head_only=head_only)

    def _send_bytes(
        self,
        status: int,
        body: bytes,
        headers: list[tuple[str, str]],
        *,
        head_only: bool = False,
    ) -> None:
        """发送响应：自动补全 Content-Length 与安全头，并始终关闭连接。"""
        self._response_sent = True
        self.send_response(status)
        for name, value in headers:
            lowered = name.lower()
            if lowered in {
                "content-length",
                "connection",
                "cache-control",
                "x-content-type-options",
                "referrer-policy",
                "x-frame-options",
                "cross-origin-resource-policy",
            }:
                continue
            self.send_header(name, value)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        if body and not head_only:
            self.wfile.write(body)

    def _send_no_content(self) -> None:
        """发送 204 No Content（favicon 用；无 body、无 Content-Length）。"""
        self._response_sent = True
        self.send_response(204)
        self.send_header("Cache-Control", "no-store")
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("X-Frame-Options", "DENY")
        self.send_header("Cross-Origin-Resource-Policy", "same-origin")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

    def _try_send_error(self, exc: ApiError) -> None:
        """在尚未发送响应时发送错误 JSON；连接已断开时静默。"""
        if getattr(self, "_response_sent", False):
            self.close_connection = True
            return
        try:
            self._send_json_error(
                exc.status,
                exc.code,
                exc.message,
                headers=tuple(exc.headers.items()),
            )
        except OSError:
            self.close_connection = True


class StudioServer:
    """本地调色台服务器：包装 ``ThreadingHTTPServer``，管理 token / 会话 / 临时目录。

    典型用法::

        server = create_studio_server(port=0)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        # 访问 server.url；所有 /api/* 请求带 X-Studio-Token: server.token
        server.shutdown()
        server.server_close()   # 或 server.close()；清理临时会话目录

    也可以把 ``create_studio_server`` 的结果用作上下文管理器（``with``）：退出时
    自动 ``close()``。``shutdown()`` / ``server_close()`` / ``close()`` 都是幂等的；
    未启动 ``serve_forever`` 时调用 ``shutdown()`` 不会阻塞。

    Args:
        host: 监听地址；只允许回环地址（默认 ``127.0.0.1``；也支持 ``localhost`` /
            ``::1``）。非回环地址抛 :class:`ValueError`。
        port: 监听端口 0–65535；默认 0 由系统分配空闲端口。``self.port`` 始终是
            实际绑定的端口。
        static_dir: 可选静态资源目录（默认包内 ``ai_photography/studio/static``；
            主要供测试 / 开发替换）。
        preview_max_side: 预览长边上限（64–8192，默认 1200；只缩小不放大）。
        max_concurrent_renders: 全局同时进行中的渲染 / 导出请求上限（默认 2）。
        max_sessions: 会话数量上限（默认 32；超出从最旧会话开始清理）。
        max_temp_bytes: 会话临时原图总字节预算（默认 256 MiB；超出清理最旧会话）。
    """

    def __init__(
        self,
        host: str = "127.0.0.1",
        port: int = 0,
        *,
        static_dir: str | os.PathLike[str] | None = None,
        preview_max_side: int | None = None,
        max_concurrent_renders: int | None = None,
        max_sessions: int | None = None,
        max_temp_bytes: int | None = None,
    ) -> None:
        normalized_host = _normalize_loopback_host(host)
        requested_port = _validate_port(port)
        self._preview_max_side = _validate_preview_max_side(
            engine.PREVIEW_MAX_SIDE if preview_max_side is None else preview_max_side
        )
        self._max_concurrent_renders = _validate_concurrency(
            engine.MAX_CONCURRENT_RENDERS
            if max_concurrent_renders is None
            else max_concurrent_renders
        )
        resolved_max_sessions = (
            engine.MAX_SESSIONS if max_sessions is None else max_sessions
        )
        if (
            isinstance(resolved_max_sessions, bool)
            or not isinstance(resolved_max_sessions, int)
            or resolved_max_sessions < 1
        ):
            raise ValueError("max_sessions 必须是正整数。")
        resolved_max_temp_bytes = (
            engine.MAX_TEMP_BYTES if max_temp_bytes is None else max_temp_bytes
        )
        if (
            isinstance(resolved_max_temp_bytes, bool)
            or not isinstance(resolved_max_temp_bytes, int)
            or resolved_max_temp_bytes < 1
        ):
            raise ValueError("max_temp_bytes 必须是正整数。")
        self._host = normalized_host
        self._token = secrets.token_urlsafe(32)
        self._static_dir = (
            Path(static_dir).resolve() if static_dir is not None else _STATIC_DIR
        )
        self._sessions: "OrderedDict[str, _Session]" = OrderedDict()
        self._lock = threading.RLock()
        self._close_lock = threading.Lock()
        self._state_lock = threading.Lock()
        self._serving_started = False
        self._closed = False
        self._max_sessions = int(resolved_max_sessions)
        self._max_temp_bytes = int(resolved_max_temp_bytes)
        self._total_bytes = 0
        self._render_semaphore = threading.BoundedSemaphore(self._max_concurrent_renders)

        temp_root = Path(tempfile.mkdtemp(prefix="ai_photo_studio_"))
        bind_host = "127.0.0.1" if normalized_host == "localhost" else normalized_host
        server_cls = _StudioHTTPServerV6 if ":" in bind_host else _StudioHTTPServer
        try:
            httpd = server_cls((bind_host, requested_port), _StudioRequestHandler, self)
        except BaseException:
            shutil.rmtree(temp_root, ignore_errors=True)
            raise
        self._temp_root = temp_root
        self._httpd = httpd
        self._port = int(httpd.server_address[1])

    # ------------------------------------------------------------------
    # 只读属性
    # ------------------------------------------------------------------
    @property
    def host(self) -> str:
        """监听主机名（回环地址；``localhost`` 会绑定到 127.0.0.1）。"""
        return self._host

    @property
    def port(self) -> int:
        """实际监听端口（即使创建时传入 0 也是真实端口）。"""
        return self._port

    @property
    def url(self) -> str:
        """调色台首页 URL，例如 ``http://127.0.0.1:PORT/``。"""
        display_host = f"[{self._host}]" if ":" in self._host else self._host
        return f"http://{display_host}:{self._port}/"

    @property
    def token(self) -> str:
        """本次服务实例的随机 URL-safe 访问令牌（所有 ``/api/*`` 需要）。"""
        return self._token

    @property
    def static_dir(self) -> Path:
        """静态资源目录（只读；后端只取固定文件名）。"""
        return self._static_dir

    @property
    def temp_dir(self) -> Path:
        """会话临时根目录（位于系统临时目录；关闭后会被清理）。"""
        return self._temp_root

    @property
    def closed(self) -> bool:
        """是否已关闭（``server_close`` 已执行）。"""
        return self._closed

    @property
    def preview_max_side(self) -> int:
        """预览长边上限（``/api/render`` 与源图预览共用；不放大）。"""
        return self._preview_max_side

    @property
    def max_sessions(self) -> int:
        """同时保留的会话数量上限。"""
        return self._max_sessions

    @property
    def max_temp_bytes(self) -> int:
        """会话临时原图总字节预算。"""
        return self._max_temp_bytes

    @property
    def max_concurrent_renders(self) -> int:
        """全局同时进行中的渲染 / 导出请求上限。"""
        return self._max_concurrent_renders

    # ------------------------------------------------------------------
    # 生命周期
    # ------------------------------------------------------------------
    def serve_forever(self, poll_interval: float = 0.5) -> None:
        """阻塞运行 HTTP 服务，直到 :meth:`shutdown` 被调用（或进程被中断）。"""
        with self._state_lock:
            if self._closed:
                raise RuntimeError("调色台已关闭，不能再次启动。")
            self._serving_started = True
        self._httpd.serve_forever(poll_interval)

    def shutdown(self) -> None:
        """请求 HTTP 循环停止并等待其退出（幂等；未启动时安全返回）。"""
        with self._state_lock:
            started = self._serving_started
        if started:
            self._httpd.shutdown()

    def server_close(self) -> None:
        """停止服务、关闭监听套接字、等待在途请求结束并清理临时目录（幂等）。"""
        self.shutdown()
        with self._close_lock:
            if self._closed:
                return
            self._closed = True
            try:
                self._httpd.server_close()
            finally:
                self._cleanup_temp()

    def close(self) -> None:
        """等价于 :meth:`server_close`（方便显式调用 / ``with`` 退出）。"""
        self.server_close()

    def __enter__(self) -> "StudioServer":
        return self

    def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> bool:
        self.close()
        return False

    def _cleanup_temp(self) -> None:
        """删除全部会话与临时根目录；Windows 上文件被短暂占用时尽力重试。"""
        with self._lock:
            sessions = list(self._sessions.values())
            self._sessions.clear()
            self._total_bytes = 0
        for session in sessions:
            try:
                with session.render_lock:
                    shutil.rmtree(session.directory, ignore_errors=True)
            except Exception:  # pragma: no cover - 清理不应影响关闭
                pass
        root = self._temp_root
        for _attempt in range(3):
            if root is None or not root.exists():
                break
            shutil.rmtree(root, ignore_errors=True)
            if root.exists():
                time.sleep(0.05)
        if root is not None and root.exists():  # pragma: no cover - 极端占用
            _log_line("temp directory cleanup incomplete; it will be removed by the OS temp cleaner")

    # ------------------------------------------------------------------
    # 会话
    # ------------------------------------------------------------------
    def create_session(self, data: bytes, filename_header: str | None = None) -> dict[str, Any]:
        """校验上传字节、**解码前**检查文件头尺寸、保存临时副本并生成预览 / 度量。

        不在会话对象中长期保留解码后的 ``ImageData``：上传阶段解码一次生成源图
        预览与 52 项度量后即释放；后续预览 / 导出请求在有界并发下重新从临时原图
        解码。上传先以文件头尺寸拦截解压炸弹 / 超限像素（413），再写入临时目录
        并做解码后的二次校验；失败时不遗留临时目录、不改变会话 / 字节计数。

        Args:
            data: 原始图片字节（非 multipart）。
            filename_header: ``X-Filename`` 原始值（可为 None）。

        Returns:
            含 ``session_id`` / ``filename`` / ``width`` / ``height`` /
            ``source_preview`` / ``source_profile`` 的字典（供 201 响应）。

        Raises:
            ApiError: 空 body（400）、文件名 / 格式非法（400）、解码失败（400）、
                分辨率过高（413）或临时存储失败（500）。
        """
        if not isinstance(data, (bytes, bytearray)) or not data:
            raise ApiError(400, "empty_upload", "上传内容为空，请选择一张图片。")
        payload = bytes(data)
        if len(payload) > engine.MAX_UPLOAD_BYTES:
            raise ApiError(
                413,
                "payload_too_large",
                f"请求体过大：上限为 {engine.MAX_UPLOAD_BYTES} 字节。",
            )
        if len(payload) > self._max_temp_bytes:
            raise ApiError(
                413,
                "payload_too_large",
                "上传已超过调色台临时存储预算，请缩小文件后再试。",
            )
        filename, suffix = engine.resolve_upload_filename(filename_header)
        header_width, header_height = engine.check_upload_dimensions(payload)
        session_id = uuid4().hex
        directory = self._temp_root / session_id
        source_path = directory / f"source{suffix}"
        source_preview = ""
        source_profile: dict[str, Any] = {}
        try:
            directory.mkdir(parents=True, exist_ok=False)
            source_path.write_bytes(payload)
            image = load_image(source_path)
            width, height = int(image.width), int(image.height)
            if (
                width * height > engine.MAX_IMAGE_PIXELS
                or width > engine.MAX_IMAGE_SIDE
                or height > engine.MAX_IMAGE_SIDE
            ):
                raise ApiError(
                    413,
                    "image_too_large",
                    f"图片分辨率过高（上限 {engine.MAX_IMAGE_PIXELS} 像素 / "
                    f"单边 {engine.MAX_IMAGE_SIDE} 像素），请缩小后再上传。",
                )
            if (width, height) != (header_width, header_height):
                raise ApiError(
                    400,
                    "invalid_image",
                    "图片文件头尺寸与实际解码尺寸不一致，请重新导出后再上传。",
                )
            source_preview, _preview_width, _preview_height = engine.encode_preview(
                image, max_side=self._preview_max_side
            )
            source_profile = engine.compute_profile(image)
            # 释放完整解码图像；会话只保存临时原图路径与摘要。
            del image
        except ApiError:
            shutil.rmtree(directory, ignore_errors=True)
            raise
        except (
            UnsupportedImageFormatError,
            ImageLoadError,
            ImageIOError,
            ValueError,
        ) as exc:
            shutil.rmtree(directory, ignore_errors=True)
            raise ApiError(
                400,
                "invalid_image",
                "无法读取图片，请确认文件是有效的 JPG / PNG / WebP / BMP / TIFF 图片。",
            ) from exc
        except MemoryError as exc:
            shutil.rmtree(directory, ignore_errors=True)
            raise ApiError(
                413,
                "image_too_large",
                "图片过大，服务器内存不足，请缩小后再上传。",
            ) from exc
        except OSError as exc:
            shutil.rmtree(directory, ignore_errors=True)
            raise ApiError(
                500, "storage_error", "保存临时文件失败，请稍后重试。"
            ) from exc
        except Exception:
            shutil.rmtree(directory, ignore_errors=True)
            raise

        session = _Session(
            session_id=session_id,
            filename=filename,
            source_path=source_path,
            directory=directory,
            width=width,
            height=height,
            size_bytes=len(payload),
            source_preview=source_preview,
            source_profile=source_profile,
        )
        evicted: list[_Session] = []
        with self._lock:
            self._sessions[session_id] = session
            self._total_bytes += session.size_bytes
            while (
                len(self._sessions) > self._max_sessions
                or self._total_bytes > self._max_temp_bytes
            ) and len(self._sessions) > 1:
                _old_id, old_session = self._sessions.popitem(last=False)
                self._total_bytes = max(
                    0, self._total_bytes - old_session.size_bytes
                )
                evicted.append(old_session)
        for old_session in evicted:
            try:
                with old_session.render_lock:
                    shutil.rmtree(old_session.directory, ignore_errors=True)
            except Exception:  # pragma: no cover - 清理旧会话失败不影响上传
                pass
        return {
            "session_id": session_id,
            "filename": filename,
            "width": width,
            "height": height,
            "source_preview": source_preview,
            "source_profile": source_profile,
        }

    def _require_session(self, session_id: str) -> _Session:
        """按 ID 取会话并刷新 LRU 顺序；未知 / 已删除 → 404。"""
        with self._lock:
            session = self._sessions.get(session_id)
            if session is None:
                raise ApiError(404, "session_not_found", "会话不存在或已失效，请重新上传照片。")
            self._sessions.move_to_end(session_id)
            session.last_access = time.monotonic()
            return session

    def _load_session_image(self, session: _Session) -> Any:
        """在单次请求内从会话临时原图重新解码（不长期缓存 ``ImageData``）。"""
        try:
            return load_image(session.source_path)
        except (
            UnsupportedImageFormatError,
            ImageLoadError,
            ImageIOError,
            ValueError,
        ) as exc:
            raise ApiError(
                500,
                "internal_error",
                "无法读取会话原图，请重新上传照片。",
            ) from exc

    def _ensure_auto_plan(self, session: _Session, image: Any) -> Any:
        """在完整原图上规划自动蒙版方案一次并缓存于会话（调用方须持会话锁）。"""
        if session.auto_plan is None:
            session.auto_plan = AutoMaskPlanner().plan(image)
        return session.auto_plan

    @contextmanager
    def _heavy_slot(self, session: _Session):
        """为一次渲染 / 导出取得每会话独占 + 全局并发上限；忙时返回 429。

        使用非阻塞获取，不排队：同一会话已有渲染 / 导出，或全局并发已满时立即
        抛出 :class:`ApiError` 429 ``busy``，避免线程 / 内存无界堆积。
        """
        if not session.render_lock.acquire(blocking=False):
            raise ApiError(
                429,
                "busy",
                "该会话正在渲染或导出，请稍后重试。",
                headers={"Retry-After": "1"},
            )
        semaphore_acquired = False
        try:
            with self._lock:
                still_active = self._sessions.get(session.session_id) is session
            if not still_active:
                raise ApiError(
                    404,
                    "session_not_found",
                    "会话不存在或已失效，请重新上传照片。",
                )
            if not self._render_semaphore.acquire(blocking=False):
                raise ApiError(
                    429,
                    "busy",
                    "本地服务正忙（同时渲染请求已达上限），请稍后重试。",
                    headers={"Retry-After": "1"},
                )
            semaphore_acquired = True
            yield
        finally:
            if semaphore_acquired:
                self._render_semaphore.release()
            session.render_lock.release()

    def render(self, payload: Any, *, should_cancel: Any = None) -> dict[str, Any]:
        """校验配置并在预览尺寸上渲染会话；返回 ``/api/render`` 载荷（不含 ``ok``）。

        自动蒙版在完整原图上规划一次并缓存；预览从原图缩小后应用该计划的缩小
        蒙版。忙（同会话或全局并发已满）时抛 429 ``busy``。

        Raises:
            ApiError: 参数错误（400）、会话不存在（404）、守卫拒绝（403）、
                原语不可用（503）、忙（429）等。
        """
        config = engine.parse_render_config(payload)
        session = self._require_session(config.session_id)
        with self._heavy_slot(session):
            image = self._load_session_image(session)
            auto_plan = (
                self._ensure_auto_plan(session, image) if config.auto_mask else None
            )
            return engine.render_session(
                image,
                session.source_profile,
                config,
                auto_plan=auto_plan,
                preview_max_side=self._preview_max_side,
                should_cancel=should_cancel,
            )

    def export(self, payload: Any, *, should_cancel: Any = None) -> ExportResult:
        """校验配置并导出完整分辨率成片（JPEG / PNG）。

        自动蒙版复用会话缓存的完整原图计划（完整蒙版），与预览节点 / 方案摘要
        一致。忙（同会话或全局并发已满）时抛 429 ``busy``。

        Raises:
            ApiError: 参数错误（400）、会话不存在（404）、透明通道不支持 JPEG
                （400）、守卫拒绝（403）、导出失败（500）或忙（429）。
        """
        config = engine.parse_export_config(payload)
        session = self._require_session(config.render.session_id)
        with self._heavy_slot(session):
            image = self._load_session_image(session)
            auto_plan = (
                self._ensure_auto_plan(session, image)
                if config.render.auto_mask
                else None
            )
            return engine.export_session(
                image,
                session.filename,
                config,
                session.directory,
                auto_plan=auto_plan,
                should_cancel=should_cancel,
            )

    def delete_session(self, session_id: str) -> None:
        """删除会话并清理其临时目录；未知 / 非法 ID → 404。"""
        if not engine.is_valid_session_id(session_id):
            raise ApiError(404, "session_not_found", "会话不存在或已删除。")
        with self._lock:
            session = self._sessions.pop(session_id, None)
            if session is not None:
                self._total_bytes = max(
                    0, self._total_bytes - session.size_bytes
                )
        if session is None:
            raise ApiError(404, "session_not_found", "会话不存在或已删除。")
        with session.render_lock:
            shutil.rmtree(session.directory, ignore_errors=True)

    def session_count(self) -> int:
        """当前保留的会话数量（诊断 / 测试用）。"""
        with self._lock:
            return len(self._sessions)


def create_studio_server(
    host: str = "127.0.0.1",
    port: int = 0,
    *,
    static_dir: str | os.PathLike[str] | None = None,
    preview_max_side: int | None = None,
    max_concurrent_renders: int | None = None,
    max_sessions: int | None = None,
    max_temp_bytes: int | None = None,
) -> StudioServer:
    """创建并绑定一个本地调色台服务器（默认随机空闲端口，仅回环）。

    Args:
        host: 回环监听地址；默认 ``127.0.0.1``。非回环地址抛 :class:`ValueError`。
        port: 监听端口；默认 0（系统分配）。绑定失败抛 :class:`OSError`。
        static_dir: 可选静态资源目录（默认包内 ``static/``）。
        preview_max_side: 可选预览长边上限（64–8192，默认 1200）。
        max_concurrent_renders: 可选全局渲染并发上限（默认 2）。
        max_sessions: 可选会话数量上限（默认 32）。
        max_temp_bytes: 可选会话临时原图总字节预算（默认 256 MiB）。

    Returns:
        已绑定端口的 :class:`StudioServer`；调用方负责 ``serve_forever`` 与关闭。

    Raises:
        ValueError: host 非回环或 port 非法。
        OSError: 端口被占用 / 无权限等绑定失败（临时目录已清理）。
    """
    return StudioServer(
        host=host,
        port=port,
        static_dir=static_dir,
        preview_max_side=preview_max_side,
        max_concurrent_renders=max_concurrent_renders,
        max_sessions=max_sessions,
        max_temp_bytes=max_temp_bytes,
    )


def run_studio(port: int = DEFAULT_PORT, open_browser: bool = False) -> int:
    """阻塞运行调色台，直到 Ctrl+C；返回进程退出码。

    只绑定 ``127.0.0.1``。启动后打印本机 URL；``open_browser=True`` 时用标准库
    ``webbrowser.open`` 尝试打开默认浏览器（失败不影响服务）。

    Args:
        port: 监听端口（默认 8765）。
        open_browser: 是否尝试自动打开浏览器。

    Returns:
        ``0`` 表示正常结束（含 ``KeyboardInterrupt``）；端口绑定失败等启动错误
        返回 ``1``。
    """
    try:
        server = create_studio_server(host="127.0.0.1", port=port)
    except (OSError, ValueError) as exc:
        _log_line(f"failed to start studio: {type(exc).__name__}: {exc}")
        return 1

    try:
        print(f"AI Photography Studio 已启动：{server.url}")
        print("仅监听本机回环地址；所有编辑通过非破坏性流水线；按 Ctrl+C 结束。")
        try:
            sys.stdout.flush()
        except Exception:  # pragma: no cover - 非交互输出
            pass
        if open_browser:
            try:
                webbrowser.open(server.url)
            except Exception as exc:  # pragma: no cover - 浏览器不可用时忽略
                _log_line(f"could not open browser: {type(exc).__name__}")
        try:
            server.serve_forever()
        except KeyboardInterrupt:
            print("\n已停止本地调色台。")
            return 0
        return 0
    finally:
        server.close()


__all__ = [
    "DEFAULT_PORT",
    "StudioServer",
    "create_studio_server",
    "run_studio",
]
