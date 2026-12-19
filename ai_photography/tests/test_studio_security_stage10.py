"""Stage 11 Studio 安全 / 资源边界测试（对应 ``build/team_reports/principles-design-review.md`` B2 / B3 / B4）。

覆盖：

* 仅回环监听与拒绝非回环 host；
* token 保护（缺失 / 空 / 错误 / 查询参数）且 token 不出现在其它响应 / 错误中；
* Host allowlist（DNS rebinding）与 Origin / Sec-Fetch-Site 写操作同源策略；
* OPTIONS 405、无任何 CORS 头、XFO / CSP frame-ancestors；
* 路径穿越 / 静态白名单 / 未知方法 / 头部信息；
* 上传大小上限（超限 413、缺 Content-Length、chunked 411、损坏 / 不支持格式）；
* 解码前文件头尺寸检查：PNG / JPEG / WebP / BMP / TIFF 有效尺寸与解压炸弹 413；
* 文件名清洗、X-Filename 路径穿越 / CRLF / 反射型字段不 XSS、导出头安全；
* 错误响应不泄漏临时路径 / source_path / traceback / token；
* 错误码 → HTTP 状态映射（含守卫 403、导出失败 500、内部错误 500、503、429 busy）；
* 并发上限（全局 + 每会话非阻塞 429 busy）、断开客户端取消钩子；
* 会话数量 / 临时字节预算驱逐与清理、失败上传不遗留目录；
* 静态检查：无外部网络 / 无 SQLite / 无 innerHTML / eval / inline 脚本 / 外部资源。

测试只通过本机回环 HTTP 与公开接口；合成图片在内存或系统临时目录生成，不写仓库 /
``build/`` / 用户照片；不包含时间断言。
"""

from __future__ import annotations

import json
import math
import re
import shutil
import socket
import struct
import tempfile
import threading
import unittest
from contextlib import contextmanager
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from unittest import mock

import cv2
import numpy as np

import ai_photography
from ai_photography import list_looks, list_substyles, save_image
from ai_photography.auto import AutoMaskPlanner
from ai_photography.core.image import load_image
from ai_photography.protection.content_guard import ContentPolicyError
from ai_photography.core.image import ImageSaveError
from ai_photography.studio import (
    DEFAULT_PORT,
    StudioServer,
    create_studio_server,
    run_studio,
)
from ai_photography.studio import engine as studio_engine
from ai_photography.studio import server as studio_server_module
from ai_photography.studio.image_probe import probe_image_dimensions
from ai_photography.studio import image_probe
from examples.generate_sample import generate_sample_image

REPO_ROOT = Path(__file__).resolve().parents[2]
STATIC_DIR = REPO_ROOT / "ai_photography" / "studio" / "static"
STUDIO_DIR = REPO_ROOT / "ai_photography" / "studio"
TOKEN_PATTERN = re.compile(r'<meta\s+name="studio-token"\s+content="([^"]+)"')
TOKEN_PLACEHOLDER = "__STUDIO_TOKEN__"
_DEFAULT_TOKEN: Any = object()


def _reject_json_constant(value: str) -> Any:
    """拒绝响应中的非标准 JSON 常量。"""
    raise ValueError(f"非标准 JSON 常量：{value}")


@dataclass(frozen=True)
class _Response:
    """原始 HTTP 响应（支持重复响应头）。"""

    status: int
    headers: tuple[tuple[str, str], ...]
    body: bytes

    def header(self, name: str, default: str | None = None) -> str | None:
        """按名称取第一个响应头（大小写不敏感）。"""
        lowered = name.lower()
        for key, value in self.headers:
            if key.lower() == lowered:
                return value
        return default

    def header_values(self, name: str) -> list[str]:
        """取全部同名响应头值。"""
        lowered = name.lower()
        return [value for key, value in self.headers if key.lower() == lowered]

    def json(self) -> Any:
        """严格解析 JSON 响应体。"""
        return json.loads(
            self.body.decode("utf-8"), parse_constant=_reject_json_constant
        )


def _raw_request(
    host: str,
    port: int,
    method: str,
    path: str,
    *,
    headers: dict[str, str] | list[tuple[str, str]] | None = None,
    body: bytes = b"",
    include_host: bool = True,
    add_content_length: bool = True,
    http_version: str = "HTTP/1.1",
    timeout: float = 10.0,
) -> _Response:
    """发送原始 HTTP 请求并解析响应（用于测试自定义 Host / Origin / 超大声明等）。"""
    pairs: list[tuple[str, str]] = []
    if isinstance(headers, dict):
        pairs.extend(headers.items())
    elif headers:
        pairs.extend(headers)
    lowered = {name.lower() for name, _ in pairs}
    if include_host and "host" not in lowered:
        pairs.insert(0, ("Host", f"{host}:{port}"))
    if body and add_content_length and "content-length" not in lowered:
        pairs.append(("Content-Length", str(len(body))))
    if "connection" not in lowered:
        pairs.append(("Connection", "close"))
    request_head = f"{method} {path} {http_version}\r\n" + "".join(
        f"{name}: {value}\r\n" for name, value in pairs
    ) + "\r\n"
    raw_request = request_head.encode("latin-1") + body

    with socket.create_connection((host, port), timeout=timeout) as sock:
        sock.settimeout(timeout)
        sock.sendall(raw_request)
        reader = sock.makefile("rb")
        status_line = reader.readline()
        if not status_line:
            return _Response(0, (), b"")
        parts = status_line.decode("latin-1").strip().split(" ", 2)
        status = int(parts[1]) if len(parts) >= 2 else 0
        response_headers: list[tuple[str, str]] = []
        while True:
            line = reader.readline()
            if not line or line in (b"\r\n", b"\n"):
                break
            decoded = line.decode("latin-1").rstrip("\r\n")
            if ":" in decoded:
                key, value = decoded.split(":", 1)
                response_headers.append((key.strip(), value.strip()))
        content_length: int | None = None
        for key, value in response_headers:
            if key.lower() == "content-length":
                try:
                    content_length = int(value)
                except ValueError:
                    content_length = None
        if method == "HEAD":
            response_body = b""
        elif content_length is not None:
            response_body = reader.read(content_length)
        else:
            response_body = reader.read()
    return _Response(status, tuple(response_headers), response_body)


def _make_sample_png(width: int = 96, height: int = 64) -> bytes:
    """用合成图生成 PNG 字节（内存中，不写文件）。"""
    image = generate_sample_image(width=width, height=height)
    bgr = np.rint(np.clip(image.pixels[..., ::-1], 0.0, 1.0) * 255.0).astype(np.uint8)
    ok, encoded = cv2.imencode(".png", bgr)
    if not ok:
        raise RuntimeError("测试 PNG 编码失败")
    return encoded.tobytes()


SAMPLE_PNG = _make_sample_png()


@contextmanager
def _running_server(**kwargs: Any):
    """启动一台仅本机服务器（后台线程），退出时关闭并清理临时目录。"""
    server = create_studio_server(port=0, **kwargs)
    thread = threading.Thread(
        target=server.serve_forever,
        kwargs={"poll_interval": 0.05},
        name="studio-security-extra-server",
        daemon=True,
    )
    thread.start()
    try:
        yield server
    finally:
        try:
            server.shutdown()
            server.server_close()
        finally:
            thread.join(timeout=10.0)
            if thread.is_alive():
                shutil.rmtree(server.temp_dir, ignore_errors=True)


class _StudioSecurityTestCase(unittest.TestCase):
    """共享一台仅本机调色台服务器与一个测试用会话。"""

    server: StudioServer
    thread: threading.Thread
    host = "127.0.0.1"

    @classmethod
    def setUpClass(cls) -> None:
        cls.server = create_studio_server(host="127.0.0.1", port=0)
        cls.port = cls.server.port
        cls.thread = threading.Thread(
            target=cls.server.serve_forever,
            kwargs={"poll_interval": 0.05},
            name="studio-security-test-server",
            daemon=True,
        )
        cls.thread.start()
        home = _raw_request(cls.host, cls.port, "GET", "/")
        if home.status != 200:
            raise AssertionError(f"首页不可用：{home.status}")
        match = TOKEN_PATTERN.search(home.body.decode("utf-8"))
        if match is None:
            raise AssertionError("首页缺少 token meta")
        cls.token = match.group(1)
        cls.uploaded = cls._upload(cls, SAMPLE_PNG, "scene.png")
        if cls.uploaded.status != 201:
            raise AssertionError(f"测试会话创建失败：{cls.uploaded.status} {cls.uploaded.body[:200]!r}")
        cls.session_id = cls.uploaded.json()["session_id"]

    @classmethod
    def tearDownClass(cls) -> None:
        temp_root = cls.server.temp_dir
        try:
            cls.server.shutdown()
            cls.server.server_close()
            cls.thread.join(timeout=10.0)
        finally:
            if temp_root.exists():
                shutil.rmtree(temp_root, ignore_errors=True)

    # ------------------------------------------------------------------
    # 请求辅助
    # ------------------------------------------------------------------
    def _headers(
        self,
        *,
        token: Any = _DEFAULT_TOKEN,
        extra: dict[str, str] | None = None,
        server: StudioServer | None = None,
    ) -> dict[str, str]:
        headers: dict[str, str] = {}
        effective = self.token if token is _DEFAULT_TOKEN else token
        if effective is not None:
            headers["X-Studio-Token"] = str(effective)
        if extra:
            headers.update(extra)
        return headers

    def _request(
        self,
        method: str,
        path: str,
        *,
        headers: dict[str, str] | None = None,
        body: bytes = b"",
        token: Any = _DEFAULT_TOKEN,
        server: StudioServer | None = None,
        include_host: bool = True,
        add_content_length: bool = True,
        http_version: str = "HTTP/1.1",
        timeout: float = 10.0,
    ) -> _Response:
        target = server or self.server
        if token is _DEFAULT_TOKEN:
            effective_token: Any = (
                target.token if target is not self.server else self.token
            )
        else:
            effective_token = token
        merged = self._headers(token=effective_token)
        if headers:
            merged.update(headers)
        return _raw_request(
            "127.0.0.1",
            target.port,
            method,
            path,
            headers=merged,
            body=body,
            include_host=include_host,
            add_content_length=add_content_length,
            http_version=http_version,
            timeout=timeout,
        )

    @staticmethod
    def _upload(
        testcase: Any,
        data: bytes,
        filename: str | None = None,
        *,
        content_type: str = "image/png",
        token: Any = _DEFAULT_TOKEN,
        server: StudioServer | None = None,
        path: str = "/api/session",
    ) -> _Response:
        """上传原始图片字节；filename 经 URL 编码放进 X-Filename。"""
        import urllib.parse

        target = server or testcase.server
        headers: dict[str, str] = {"Content-Type": content_type}
        if token is _DEFAULT_TOKEN:
            effective = (
                target.token if target is not testcase.server else testcase.token
            )
        else:
            effective = token
        if effective is not None:
            headers["X-Studio-Token"] = str(effective)
        if filename is not None:
            headers["X-Filename"] = urllib.parse.quote(filename, safe="")
        return _raw_request(
            "127.0.0.1", target.port, "POST", path, headers=headers, body=data
        )

    def _post_json(
        self,
        path: str,
        payload: Any,
        *,
        server: StudioServer | None = None,
        token: Any = _DEFAULT_TOKEN,
        headers: dict[str, str] | None = None,
    ) -> _Response:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        merged = {"Content-Type": "application/json"}
        if headers:
            merged.update(headers)
        return self._request(
            "POST", path, headers=merged, body=body, token=token, server=server
        )

    def _assert_error(
        self,
        response: _Response,
        status: int,
        code: str | None = None,
        *,
        server: StudioServer | None = None,
    ) -> dict[str, Any]:
        """断言统一 JSON 错误结构，且不泄漏路径 / traceback / token。"""
        self.assertEqual(response.status, status, msg=response.body[:400])
        content_type = (response.header("Content-Type") or "").lower()
        self.assertIn("application/json", content_type)
        payload = response.json()
        self.assertIsInstance(payload, dict)
        self.assertIs(payload.get("ok"), False)
        error = payload.get("error")
        self.assertIsInstance(error, dict)
        self.assertIsInstance(error.get("code"), str)
        self.assertTrue(error["code"])
        self.assertIsInstance(error.get("message"), str)
        self.assertTrue(error["message"])
        if code is not None:
            self.assertEqual(error["code"], code)
        target = server or self.server
        text = response.body.decode("utf-8", errors="replace")
        for marker in (
            "Traceback",
            'File "',
            str(REPO_ROOT),
            json.dumps(str(REPO_ROOT))[1:-1],
            "site-packages",
            str(target.temp_dir),
            "ai_photo_studio_",
            "source_path",
            "source.png",
            self.token,
        ):
            self.assertNotIn(marker, text, msg=f"错误响应泄漏了 {marker!r}")
        for header_name, header_value in response.headers:
            self.assertNotIn(self.token, header_value)
        return payload

    def _assert_no_cors(self, response: _Response) -> None:
        """断言响应中没有任何 Access-Control-* 头。"""
        for name, _value in response.headers:
            self.assertFalse(
                name.lower().startswith("access-control-"),
                msg=f"响应不应包含 CORS 头：{name}",
            )

    # ------------------------------------------------------------------
    # 回环 / token / Host / Origin
    # ------------------------------------------------------------------
    def test_loopback_only_and_public_interface(self) -> None:
        """仅允许回环 host；默认端口 8765；run_studio 不接受 host；临时目录不在仓库。"""
        self.assertEqual(DEFAULT_PORT, 8765)
        import inspect

        self.assertNotIn("host", inspect.signature(run_studio).parameters)
        for host in ("0.0.0.0", "192.168.1.10", "evil.example", "10.0.0.1"):
            with self.subTest(host=host):
                with self.assertRaises(ValueError):
                    create_studio_server(host=host, port=0)
        with create_studio_server(host="127.0.0.1", port=0) as server:
            self.assertEqual(server.host, "127.0.0.1")
            self.assertTrue(server.url.startswith("http://127.0.0.1:"))
            root = server.temp_dir.resolve()
            self.assertEqual(root.parent, Path(tempfile.gettempdir()).resolve())
            self.assertNotIn(REPO_ROOT.resolve(), root.parents)
            self.assertFalse(server.closed)
        self.assertTrue(server.closed)
        self.assertFalse(server.temp_dir.exists())

    def test_token_required_and_not_leaked(self) -> None:
        """所有 /api/* 要求 token（缺失 / 空 / 错误 / 查询参数 → 401）；token 不泄漏到其它响应。"""
        protected = (
            ("GET", "/api/meta", b""),
            ("POST", "/api/session", b""),
            ("POST", "/api/render", b"{}"),
            ("POST", "/api/export", b"{}"),
            ("DELETE", f"/api/session/{self.session_id}", b""),
            ("GET", "/api/unknown", b""),
        )
        before_count = self.server.session_count()
        before_entries = {p.name for p in self.server.temp_dir.iterdir()}
        for method, path, body in protected:
            for token in (None, "", "wrong-token", self.token + "x"):
                with self.subTest(method=method, path=path, token=token):
                    response = self._request(
                        method,
                        path,
                        body=body,
                        token=token,
                        headers={"Content-Type": "application/json"},
                    )
                    self._assert_error(response, 401, code="unauthorized")
                    self._assert_no_cors(response)
        # 查询字符串里的 token 不算；多次 / 错误头仍 401。
        query = self._request(
            "GET", f"/api/meta?token={self.token}", token=None
        )
        self._assert_error(query, 401, code="unauthorized")
        self.assertEqual(self.server.session_count(), before_count)
        self.assertEqual({p.name for p in self.server.temp_dir.iterdir()}, before_entries)

        # token 只在首页 HTML 里；meta / render / upload / static / 错误都不含 token。
        home = _raw_request(self.host, self.port, "GET", "/")
        self.assertIn(self.token, home.body.decode("utf-8"))
        self.assertNotIn(TOKEN_PLACEHOLDER, home.body.decode("utf-8"))
        meta = self._request("GET", "/api/meta")
        self.assertNotIn(self.token.encode(), meta.body)
        for name, value in meta.headers:
            self.assertNotIn(self.token, value)
        render = self._post_json(
            "/api/render", {"session_id": self.session_id, "include_profile": False}
        )
        self.assertEqual(render.status, 200)
        self.assertNotIn(self.token.encode(), render.body)
        for path in ("/", "/app.js", "/style.css"):
            response = self._request("GET", path, token=None)
            self.assertEqual(response.status, 200)
            for name, value in response.headers:
                self.assertNotIn(self.token, value)
        # 重启 / 新 server token 不同。
        with create_studio_server(port=0) as other:
            self.assertNotEqual(other.token, self.token)
            self.assertRegex(other.token, r"^[A-Za-z0-9_-]{32,}$")

    def test_host_allowlist_and_dns_rebinding(self) -> None:
        """Host 白名单：仅本机回环 + 当前端口；恶意 Host 403；缺失 Host 按契约放行原始客户端。"""
        valid_headers = self._headers()
        other_port = self.port + 1 if self.port < 65000 else self.port - 1
        invalid_hosts = (
            f"evil.example:{self.port}",
            f"127.0.0.1.evil:{self.port}",
            f"127.0.0.1:{other_port}",
            f"127.0.0.1:{self.port}@evil",
            "evil/..",
            "evil\\..",
            "localhost.evil",
            "",
        )
        for bad_host in invalid_hosts:
            with self.subTest(host=bad_host):
                response = _raw_request(
                    self.host,
                    self.port,
                    "GET",
                    "/api/meta",
                    headers={**valid_headers, "Host": bad_host},
                )
                self._assert_error(response, 403, code="forbidden_host")
                self._assert_no_cors(response)
        for good_host in (
            f"127.0.0.1:{self.port}",
            f"localhost:{self.port}",
            f"[::1]:{self.port}",
        ):
            with self.subTest(host=good_host):
                response = _raw_request(
                    self.host,
                    self.port,
                    "GET",
                    "/api/meta",
                    headers={**valid_headers, "Host": good_host},
                )
                self.assertEqual(response.status, 200, msg=response.body[:200])
                self._assert_no_cors(response)
        # 缺失 Host 的 HTTP/1.0 原始客户端放行（契约明确取舍；浏览器始终带 Host）。
        missing_host = _raw_request(
            self.host,
            self.port,
            "GET",
            "/api/meta",
            headers=valid_headers,
            include_host=False,
            http_version="HTTP/1.0",
        )
        self.assertEqual(missing_host.status, 200)
        self._assert_no_cors(missing_host)
        # 空 Host 在实现中同样拒绝（403）；上面 invalid_hosts 已覆盖。
        # 无 token 的恶意 Host 仍先返回 403 Host 错误；首页（含 token）同样受保护。
        no_token_bad_host = _raw_request(
            self.host,
            self.port,
            "GET",
            "/api/meta",
            headers={"Host": f"evil.example:{self.port}"},
        )
        self._assert_error(no_token_bad_host, 403, code="forbidden_host")
        root_bad_host = _raw_request(
            self.host,
            self.port,
            "GET",
            "/",
            headers={"Host": f"evil.example:{self.port}"},
        )
        self._assert_error(root_bad_host, 403, code="forbidden_host")
        self.assertNotIn(self.token.encode("utf-8"), root_bad_host.body)

    def test_origin_and_sec_fetch_site_policy(self) -> None:
        """POST / DELETE 跨源 Origin / cross-site Sec-Fetch-Site → 403，且无副作用。"""
        before_count = self.server.session_count()
        before_entries = {p.name for p in self.server.temp_dir.iterdir()}
        evil_origins = (
            "http://evil.example",
            f"http://evil.example:{self.port}",
            f"http://127.0.0.1:{self.port + 1 if self.port < 65000 else self.port - 1}",
            "https://127.0.0.1:" + str(self.port),
            "null",
            "not-a-url",
        )
        for origin in evil_origins:
            with self.subTest(origin=origin):
                response = self._post_json(
                    "/api/render",
                    {"session_id": self.session_id},
                    headers={"Origin": origin},
                )
                self._assert_error(response, 403, code="forbidden_origin")
                self._assert_no_cors(response)
        # 跨源上传 / DELETE 均被拒且不产生副作用。
        # _upload 辅助不接受额外 headers，这里直接用 _request。
        upload_resp = self._request(
            "POST",
            "/api/session",
            headers={
                "Content-Type": "image/png",
                "X-Filename": "evil.png",
                "Origin": "http://evil.example",
            },
            body=SAMPLE_PNG,
        )
        self._assert_error(upload_resp, 403, code="forbidden_origin")
        delete_resp = self._request(
            "DELETE",
            f"/api/session/{self.session_id}",
            headers={"Origin": "http://evil.example"},
        )
        self._assert_error(delete_resp, 403, code="forbidden_origin")
        self.assertEqual(self.server.session_count(), before_count)
        self.assertEqual({p.name for p in self.server.temp_dir.iterdir()}, before_entries)
        # 会话仍然存在且可渲染。
        still_there = self._post_json(
            "/api/render",
            {"session_id": self.session_id, "include_profile": False},
        )
        self.assertEqual(still_there.status, 200)

        # Sec-Fetch-Site：cross-site / same-site / 未知拒绝；same-origin / none 允许。
        for site in ("cross-site", "same-site", "other"):
            with self.subTest(sec_fetch_site=site):
                response = self._post_json(
                    "/api/render",
                    {"session_id": self.session_id},
                    headers={"Sec-Fetch-Site": site},
                )
                self._assert_error(response, 403, code="forbidden_origin")
        for site in ("same-origin", "none"):
            with self.subTest(sec_fetch_site=site):
                response = self._post_json(
                    "/api/render",
                    {"session_id": self.session_id, "include_profile": False},
                    headers={"Sec-Fetch-Site": site},
                )
                self.assertEqual(response.status, 200, msg=response.body[:200])
        for origin in (
            f"http://127.0.0.1:{self.port}",
            f"http://localhost:{self.port}",
            f"http://[::1]:{self.port}",
        ):
            with self.subTest(origin=origin):
                response = self._post_json(
                    "/api/render",
                    {"session_id": self.session_id, "include_profile": False},
                    headers={"Origin": origin},
                )
                self.assertEqual(response.status, 200, msg=response.body[:200])
        # PUT / PATCH 也受同源策略保护。
        for method in ("PUT", "PATCH"):
            response = self._request(
                method,
                "/api/render",
                headers={"Content-Type": "application/json", "Origin": "http://evil.example"},
                body=b"{}",
            )
            self._assert_error(response, 403, code="forbidden_origin")

    # ------------------------------------------------------------------
    # OPTIONS / CORS / iframe / 静态 / 路径
    # ------------------------------------------------------------------
    def test_options_cors_and_frame_headers(self) -> None:
        """OPTIONS 405 且无 CORS；所有响应无 Access-Control-*；CSP / XFO 防 iframe。"""
        for path in (
            "/",
            "/app.js",
            "/api/meta",
            "/api/session",
            "/api/render",
            "/api/export",
            f"/api/session/{self.session_id}",
            "/api/unknown",
        ):
            with self.subTest(path=path):
                response = self._request("OPTIONS", path, token=None)
                self.assertEqual(response.status, 405, msg=response.body[:200])
                self._assert_no_cors(response)
                self.assertIsInstance(response.json().get("error"), dict)
                self.assertEqual(response.json()["error"]["code"], "method_not_allowed")

        # 跨源 GET 不返回 CORS 头（浏览器无法读取）；仍要求 token。
        for path in ("/", "/api/meta", "/app.js"):
            response = self._request(
                "GET",
                path,
                token=None if path != "/api/meta" else _DEFAULT_TOKEN,
                headers={"Origin": "http://evil.example"},
            )
            self._assert_no_cors(response)
            self.assertNotIn(
                "Access-Control-Allow-Origin",
                response.header_values("Access-Control-Allow-Origin"),
            )
        # 代表性状态码都无 CORS 头。
        responses: list[_Response] = [
            self._request("GET", "/"),
            self._request("GET", "/app.js", token=None),
            self._request("GET", "/favicon.ico", token=None),
            self._request("GET", "/api/meta"),
            self._request("GET", "/api/meta", token=None),
            self._request("GET", "/missing"),
            self._request("GET", "/api/meta", headers={"Origin": "http://evil.example"}),
            self._request("GET", "/api/meta", headers={"Host": "evil.example"}),
            self._request("POST", "/api/session", token=None),
            self._post_json("/api/render", {"session_id": "0" * 32}),
            self._post_json("/api/render", {"session_id": self.session_id, "bogus": 1}),
            self._post_json(
                "/api/export", {"session_id": self.session_id, "format": "png"}
            ),
        ]
        for response in responses:
            self._assert_no_cors(response)
            self.assertEqual(response.header("X-Content-Type-Options"), "nosniff")
            self.assertEqual(response.header("X-Frame-Options"), "DENY")
            self.assertEqual(
                response.header("Cross-Origin-Resource-Policy"), "same-origin"
            )
        root = self._request("GET", "/")
        csp = root.header("Content-Security-Policy") or ""
        self.assertIn("default-src 'self'", csp)
        self.assertIn("frame-ancestors 'none'", csp)
        self.assertNotIn("unsafe-inline", csp)
        # 响应不经 HTML 注入 token；index 无 inline script/style。
        html = root.body.decode("utf-8")
        self.assertIn('<meta name="studio-token"', html)
        self.assertIn('src="/app.js"', html)
        self.assertIn('href="/style.css"', html)
        self.assertNotRegex(html, r"<script(?![^>]*\bsrc=)[^>]*>")
        self.assertNotRegex(html, r"\son[a-z]+\s*=", msg="HTML 不应有 inline 事件")
        self.assertNotRegex(html, r"\sstyle\s*=", msg="HTML 不应有 inline style")

    def test_path_traversal_static_whitelist_and_methods(self) -> None:
        """静态白名单 / 路径穿越 / favicon / HEAD / 未知方法 / 服务器头。"""
        traversal_paths = (
            "/..",
            "/../",
            "/%2e%2e/",
            "/%2e%2e%2fserver.py",
            "/static/index.html",
            "/server.py",
            "/engine.py",
            "/app.js/..",
            "//etc/passwd",
            "/..%5c..%5cserver.py",
            "/index.html%00",
            "/" + "a" * 3000,
        )
        for path in traversal_paths:
            with self.subTest(path=path):
                response = self._request("GET", path, token=None)
                self.assertIn(response.status, (400, 404, 414))
                body = response.body
                self.assertNotIn(b"def create_studio_server", body)
                self.assertNotIn(b"from pathlib import Path", body)
                self.assertNotIn(b"root:x:", body)
                self.assertNotIn(b"class StudioServer", body)
        favicon = self._request("GET", "/favicon.ico", token=None)
        self.assertEqual(favicon.status, 204)
        self.assertEqual(favicon.body, b"")
        self._assert_no_cors(favicon)
        head_root = self._request("HEAD", "/", token=None)
        self.assertEqual(head_root.status, 200)
        self.assertEqual(head_root.body, b"")
        head_api = self._request("HEAD", "/api/meta")
        self.assertEqual(head_api.status, 405, msg=head_api.body[:200])
        self.assertEqual(head_api.body, b"")
        self.assertIn("application/json", (head_api.header("Content-Type") or "").lower())
        self.assertIn("GET", head_api.header("Allow") or "")
        unknown_method = self._request("TRACE", "/", token=None)
        self.assertEqual(unknown_method.status, 405)
        self.assertEqual(unknown_method.json()["error"]["code"], "method_not_allowed")
        self.assertNotIn(b"<html", unknown_method.body)
        self.assertNotIn(b"Python", unknown_method.body)
        server_header = self._request("GET", "/", token=None).header("Server") or ""
        self.assertIn("AI-Photography-Studio", server_header)
        self.assertNotIn("Python", server_header)
        # 未知 API（带 token）→ 404 not_found；不带 token → 401。
        self._assert_error(self._request("GET", "/api/unknown"), 404, code="not_found")
        self._assert_error(
            self._request("GET", "/api/unknown", token=None), 401, code="unauthorized"
        )

    # ------------------------------------------------------------------
    # 上传安全 / 解压炸弹 / 文件头尺寸
    # ------------------------------------------------------------------
    def test_upload_limits_and_header_sanitization(self) -> None:
        """超限 413、缺 CL / chunked、非法格式 / 损坏图、文件名清洗与 XSS 反射字段。"""
        before_count = self.server.session_count()
        before_entries = {p.name for p in self.server.temp_dir.iterdir()}

        # 声明 64 MiB + 1 但不发送 body：服务器应迅速 413，不读完、不建会话。
        huge_upload = self._request(
            "POST",
            "/api/session",
            headers={
                "Content-Type": "image/png",
                "X-Filename": "huge.png",
                "Content-Length": str(studio_engine.MAX_UPLOAD_BYTES + 1),
            },
            body=b"",
            add_content_length=False,
            timeout=5.0,
        )
        self._assert_error(huge_upload, 413, code="payload_too_large")
        self._assert_no_cors(huge_upload)
        huge_json = self._request(
            "POST",
            "/api/render",
            headers={
                "Content-Type": "application/json",
                "Content-Length": str(studio_engine.MAX_JSON_BYTES + 1),
            },
            body=b"",
            add_content_length=False,
            timeout=5.0,
        )
        self._assert_error(huge_json, 413, code="payload_too_large")

        # chunked → 411；缺 Content-Length → 按空 body 400；非法 Content-Length → 400。
        chunked = self._request(
            "POST",
            "/api/session",
            headers={
                "Content-Type": "image/png",
                "Transfer-Encoding": "chunked",
                "X-Filename": "x.png",
            },
            body=b"",
            add_content_length=False,
        )
        self._assert_error(chunked, 411, code="length_required")
        missing_cl = self._request(
            "POST",
            "/api/session",
            headers={"Content-Type": "image/png", "X-Filename": "x.png"},
            body=b"",
            add_content_length=False,
        )
        self._assert_error(missing_cl, 400, code="empty_upload")
        for bad_cl in ("abc", "-1"):
            response = self._request(
                "POST",
                "/api/session",
                headers={
                    "Content-Type": "image/png",
                    "X-Filename": "x.png",
                    "Content-Length": bad_cl,
                },
                body=b"",
                add_content_length=False,
            )
            self._assert_error(response, 400, code="bad_request")

        # 非法扩展名 / 无扩展名 / 损坏 / 非图片。
        for data, filename, expected_status, expected_code in (
            (SAMPLE_PNG, "notes.txt", 400, "unsupported_format"),
            (SAMPLE_PNG, "image.svg", 400, "unsupported_format"),
            (SAMPLE_PNG, "photo", 400, "unsupported_format"),
            (b"definitely not an image", "broken.png", 400, "invalid_image"),
            (b"\x00" * 200, "zeros.jpg", 400, "invalid_image"),
        ):
            with self.subTest(filename=filename):
                response = self._upload(self, data, filename)
                self._assert_error(response, expected_status, code=expected_code)
        # 文件名仅含控制字符 → invalid_filename。
        bad_name = self._request(
            "POST",
            "/api/session",
            headers={
                "Content-Type": "image/png",
                "X-Filename": "%00%00",
            },
            body=SAMPLE_PNG,
        )
        self._assert_error(bad_name, 400, code="invalid_filename")

        # 文件名路径穿越 / CRLF / XSS 反射：只取 basename、去控制字符、不进路径、不执行。
        for raw_name, expected_display in (
            ("../../evil.jpg", "evil.jpg"),
            ("..\\..\\evil.jpg", "evil.jpg"),
            ("%2e%2e%2fevil.jpg", "evil.jpg"),
            ("photo%00.jpg", "photo.jpg"),
            ("evil%0d%0aX-Test:%201.jpg", "evilX-Test: 1.jpg"),
        ):
            # 传入已编码字符串（_upload 会再次编码 %，因此这里直接手工设置头）。
            with self.subTest(raw_name=raw_name):
                response = self._request(
                    "POST",
                    "/api/session",
                    headers={
                        "Content-Type": "image/png",
                        "X-Filename": raw_name,
                    },
                    body=SAMPLE_PNG,
                )
                self.assertEqual(response.status, 201, msg=response.body[:300])
                payload = response.json()
                self.assertEqual(payload["filename"], expected_display)
                self.assertNotIn("\r", payload["filename"])
                self.assertNotIn("\n", payload["filename"])
                self.assertNotIn("\\", payload["filename"])
                self.assertNotIn("/", payload["filename"])
                session_dir = self.server.temp_dir / payload["session_id"]
                self.assertEqual([p.name for p in session_dir.iterdir()], ["source.jpg"])
                # 清理以免占用会话数量 / 临时预算。
                self._request("DELETE", f"/api/session/{payload['session_id']}")

        xss_name = "<img src=x onerror=alert(1)>.jpg"
        xss_upload = self._upload(self, SAMPLE_PNG, xss_name)
        self.assertEqual(xss_upload.status, 201, msg=xss_upload.body[:300])
        self.assertEqual(
            (xss_upload.header("Content-Type") or "").lower(),
            "application/json; charset=utf-8",
        )
        xss_payload = xss_upload.json()
        self.assertEqual(xss_payload["filename"], xss_name)
        xss_id = xss_payload["session_id"]
        self.addCleanup(
            lambda: self._request("DELETE", f"/api/session/{xss_id}")
        )
        # 导出 Content-Disposition 只含安全 ASCII 主名，无 CRLF / 引号 / 路径。
        export = self._post_json(
            "/api/export", {"session_id": xss_id, "format": "jpeg"}
        )
        self.assertEqual(export.status, 200, msg=export.body[:200])
        disposition = export.header("Content-Disposition") or ""
        self.assertRegex(
            disposition,
            r'^attachment; filename="studio_[A-Za-z0-9._-]+_edited\.jpg"$',
        )
        self.assertNotIn("\r", disposition)
        self.assertNotIn("\n", disposition)
        # 未知 look / preference 字段回显用户输入时仍是 JSON（不反射成 HTML）。
        for payload in (
            {"session_id": self.session_id, "look": "<script>alert(1)</script>"},
            {"session_id": self.session_id, "preference": {"<img src=x>": 0.1}},
        ):
            response = self._post_json("/api/render", payload)
            self.assertEqual(response.status, 400)
            self.assertIn("application/json", (response.header("Content-Type") or "").lower())
            self.assertTrue(response.body.lstrip().startswith(b"{"))
            self._assert_no_cors(response)

        # 失败上传未建会话、未留临时目录；xss 会话清理后计数恢复。
        self._request("DELETE", f"/api/session/{xss_id}")
        self.assertEqual(self.server.session_count(), before_count)
        self.assertEqual({p.name for p in self.server.temp_dir.iterdir()}, before_entries)

    def test_decompression_bombs_and_header_probe(self) -> None:
        """小文件声明巨大尺寸：解码前从 PNG/JPEG/WebP/BMP/TIFF 文件头识别并 413。"""
        # 合法小图：全部受支持格式都能从文件头得到与解码一致的尺寸。
        base = generate_sample_image(width=64, height=64)
        bgr = np.rint(np.clip(base.pixels[..., ::-1], 0.0, 1.0) * 255.0).astype(np.uint8)
        for extension, filename in (
            (".png", "small.png"),
            (".jpg", "small.jpg"),
            (".webp", "small.webp"),
            (".bmp", "small.bmp"),
            (".tif", "small.tif"),
        ):
            with self.subTest(format=extension):
                ok, encoded = cv2.imencode(extension, bgr)
                self.assertTrue(ok)
                data = encoded.tobytes()
                self.assertEqual(probe_image_dimensions(data), (64, 64))
                response = self._upload(self, data, filename)
                self.assertEqual(response.status, 201, msg=response.body[:300])
                payload = response.json()
                self.assertEqual((payload["width"], payload["height"]), (64, 64))
                self._request("DELETE", f"/api/session/{payload['session_id']}")

        # 解压炸弹头：只包含文件头，声明 20000×20000（超过 64MP / 单边上限）。
        png_bomb = (
            b"\x89PNG\r\n\x1a\n"
            + struct.pack(">I", 13)
            + b"IHDR"
            + struct.pack(">IIBBBBB", 20000, 20000, 8, 2, 0, 0, 0)
            + b"\x00\x00\x00\x00"
        )
        jpeg_payload = (
            bytes([8])
            + struct.pack(">HH", 20000, 20000)
            + bytes([3, 1, 0x11, 0, 2, 0x11, 0, 3, 0x11, 0])
        )
        jpeg_bomb = (
            b"\xff\xd8\xff\xc0" + struct.pack(">H", len(jpeg_payload) + 2) + jpeg_payload + b"\xff\xd9"
        )
        webp_bomb = (
            b"RIFF"
            + struct.pack("<I", 22)
            + b"WEBPVP8X"
            + struct.pack("<I", 10)
            + b"\x00\x00\x00\x00"
            + (19999).to_bytes(3, "little")
            + (19999).to_bytes(3, "little")
        )
        bmp_bomb = (
            b"BM"
            + b"\x00" * 12
            + struct.pack("<I", 40)
            + struct.pack("<ii", 20000, 20000)
            + b"\x00" * 20
        )
        tiff_bomb = (
            b"II"
            + struct.pack("<H", 42)
            + struct.pack("<I", 8)
            + struct.pack("<H", 2)
            + struct.pack("<HHII", 256, 4, 1, 20000)
            + struct.pack("<HHII", 257, 4, 1, 20000)
            + struct.pack("<I", 0)
        )
        for label, data in (
            ("png", png_bomb),
            ("jpeg", jpeg_bomb),
            ("webp", webp_bomb),
            ("bmp", bmp_bomb),
            ("tiff", tiff_bomb),
        ):
            with self.subTest(bomb=label):
                self.assertEqual(probe_image_dimensions(data), (20000, 20000))
                with self.assertRaises(studio_engine.ApiError) as raised:
                    studio_engine.check_upload_dimensions(data)
                self.assertEqual(raised.exception.status, 413)
                self.assertEqual(raised.exception.code, "image_too_large")
        # 通过 HTTP 上传 PNG / JPEG 炸弹：413、不建会话、不遗留临时目录、不触发大内存解码。
        before_count = self.server.session_count()
        before_entries = {p.name for p in self.server.temp_dir.iterdir()}
        for filename, data in (
            ("bomb.png", png_bomb),
            ("bomb.jpg", jpeg_bomb),
        ):
            with self.subTest(filename=filename):
                response = self._upload(self, data, filename)
                self._assert_error(response, 413, code="image_too_large")
                self.assertEqual(self.server.session_count(), before_count)
                self.assertEqual(
                    {p.name for p in self.server.temp_dir.iterdir()}, before_entries
                )

    # ------------------------------------------------------------------
    # 错误 / 路径 / token / 错误码映射
    # ------------------------------------------------------------------
    def test_error_mapping_and_no_path_leaks(self) -> None:
        """错误码 → HTTP 映射；错误响应 / 正常响应不泄漏路径、source_path、traceback、token。"""
        # 400
        self._assert_error(self._post_json("/api/render", {}), 400, code="invalid_request")
        self._assert_error(
            self._post_json("/api/render", {"session_id": self.session_id, "strength": 9}),
            400,
            code="invalid_parameters",
        )
        self._assert_error(
            self._request(
                "POST",
                "/api/render",
                headers={"Content-Type": "application/json"},
                body=b"{bad json",
            ),
            400,
            code="invalid_json",
        )
        self._assert_error(
            self._request(
                "POST",
                "/api/render",
                headers={"Content-Type": "application/json"},
                body=b"\xff\xfe",
            ),
            400,
            code="invalid_json",
        )
        # 重复键 / NaN / 非对象 / 深层嵌套 → 400 invalid_json / invalid_request
        dup = json.dumps({"session_id": self.session_id}).encode()
        dup = b'{"session_id":"' + self.session_id.encode() + b'","session_id":"' + b"0" * 32 + b'"}'
        self._assert_error(
            self._request(
                "POST", "/api/render", headers={"Content-Type": "application/json"}, body=dup
            ),
            400,
            code="invalid_json",
        )
        for raw in (
            b'{"session_id":"' + self.session_id.encode() + b'","strength": NaN}',
            b'{"session_id":"' + self.session_id.encode() + b'","strength": Infinity}',
            b"[]",
            b"[" * 2000 + b"]" * 2000,
        ):
            response = self._request(
                "POST", "/api/render", headers={"Content-Type": "application/json"}, body=raw
            )
            self.assertEqual(response.status, 400, msg=response.body[:200])
            self.assertEqual(response.json()["ok"], False)
            self._assert_no_cors(response)
        # 404
        self._assert_error(self._request("GET", "/missing"), 404, code="not_found")
        self._assert_error(
            self._post_json("/api/render", {"session_id": "0" * 32}),
            404,
            code="session_not_found",
        )
        # 405
        self._assert_error(
            self._request("GET", "/api/render"), 405, code="method_not_allowed"
        )
        # 413 payload too large 已在其他测试覆盖；这里验证 JSON 路径。
        # 500 storage_error
        real_write = Path.write_bytes

        def failing_write(self_path: Any, data: Any) -> int:
            raise OSError(f"disk full at {self.server.temp_dir}/secret_path")

        with mock.patch.object(Path, "write_bytes", failing_write):
            storage_error = self._upload(self, SAMPLE_PNG, "disk.png")
        self._assert_error(storage_error, 500, code="storage_error")
        self.assertEqual(Path.write_bytes, real_write)
        # 500 export_failed
        with mock.patch.object(
            studio_engine.Editor,
            "export",
            side_effect=ImageSaveError(f"cannot write {self.server.temp_dir}/secret_export.jpg"),
        ):
            failed_export = self._post_json(
                "/api/export", {"session_id": self.session_id, "format": "jpeg"}
            )
        self._assert_error(failed_export, 500, code="export_failed")
        self.assertIsNone(failed_export.header("Content-Disposition"))
        self.assertEqual(
            sorted(p.name for p in (self.server.temp_dir / self.session_id).iterdir()),
            ["source.png"],
        )
        # 500 internal_error
        with mock.patch.object(
            studio_engine, "build_meta", side_effect=RuntimeError("/secret/path/boom")
        ):
            internal = self._request("GET", "/api/meta")
        self._assert_error(internal, 500, code="internal_error")
        # 403 content_policy_blocked（render / export 均不产生副作用或临时文件）
        with mock.patch.object(
            studio_engine,
            "apply_look",
            side_effect=ContentPolicyError("内容策略测试拒绝"),
        ):
            blocked_render = self._post_json(
                "/api/render", {"session_id": self.session_id}
            )
            blocked_export = self._post_json(
                "/api/export", {"session_id": self.session_id, "format": "png"}
            )
        self._assert_error(blocked_render, 403, code="content_policy_blocked")
        self._assert_error(blocked_export, 403, code="content_policy_blocked")
        self.assertIsNone(blocked_export.header("Content-Disposition"))
        self.assertEqual(
            sorted(p.name for p in (self.server.temp_dir / self.session_id).iterdir()),
            ["source.png"],
        )
        # 503 effect_unavailable
        with mock.patch.object(studio_engine, "load_clarity_effect", return_value=None):
            meta = self._request("GET", "/api/meta")
            self.assertEqual(meta.status, 200)
            self.assertIs(meta.json()["features"]["clarity"], False)
            unavailable = self._post_json(
                "/api/render",
                {"session_id": self.session_id, "clarity": {"strength": 0.5}},
            )
        self._assert_error(unavailable, 503, code="effect_unavailable")
        # 503 static_missing（独立服务器 + 空静态目录），错误文本不含包内路径。
        with tempfile.TemporaryDirectory(prefix="studio_empty_static_") as empty_dir:
            with _running_server(static_dir=empty_dir) as broken:
                response = _raw_request("127.0.0.1", broken.port, "GET", "/")
                self._assert_error(response, 503, code="static_missing", server=broken)
                self.assertNotIn("ai_photography/studio/static", response.body.decode("utf-8"))
        # 正常响应也不含临时路径 / source_path / 源临时文件名。
        render = self._post_json(
            "/api/render", {"session_id": self.session_id, "auto_mask": True}
        )
        self.assertEqual(render.status, 200)
        body_text = render.body.decode("utf-8")
        for marker in (
            str(self.server.temp_dir),
            "ai_photo_studio_",
            "source.png",
            "source_path",
            self.token,
        ):
            self.assertNotIn(marker, body_text)
        nodes = render.json()["nodes"]
        for node in nodes:
            self.assertEqual(
                set(node),
                {"index", "type", "display_name", "enabled", "has_mask", "params"},
            )
        meta = self._request("GET", "/api/meta")
        self.assertNotIn(str(self.server.temp_dir), meta.body.decode("utf-8"))
        self.assertNotIn("source_path", meta.body.decode("utf-8"))

    # ------------------------------------------------------------------
    # 并发 / 忙碌 / 断开客户端
    # ------------------------------------------------------------------
    def test_global_and_session_concurrency_busy(self) -> None:
        """全局 / 每会话非阻塞并发上限：忙时 429 busy，不无界排队；释放后恢复。"""
        with _running_server(max_concurrent_renders=1) as server:
            uploaded_a = self._upload(self, SAMPLE_PNG, "a.png", server=server)
            uploaded_b = self._upload(self, SAMPLE_PNG, "b.png", server=server)
            self.assertEqual(uploaded_a.status, 201)
            self.assertEqual(uploaded_b.status, 201)
            session_a = uploaded_a.json()["session_id"]
            session_b = uploaded_b.json()["session_id"]
            entered = threading.Event()
            release = threading.Event()
            original_render = studio_engine.render_session

            def blocked_render(*args: Any, **kwargs: Any) -> Any:
                entered.set()
                if not release.wait(timeout=10.0):
                    raise RuntimeError("测试等待超时")
                return original_render(*args, **kwargs)

            result: dict[str, _Response] = {}

            def run_first() -> None:
                result["first"] = self._post_json(
                    "/api/render",
                    {"session_id": session_a, "include_profile": False},
                    server=server,
                )

            try:
                with mock.patch.object(studio_engine, "render_session", blocked_render):
                    thread = threading.Thread(target=run_first, daemon=True)
                    thread.start()
                    self.assertTrue(entered.wait(timeout=5.0), msg="首个渲染请求未进入渲染")
                    busy_same = self._post_json(
                        "/api/render",
                        {"session_id": session_a, "include_profile": False},
                        server=server,
                    )
                    self._assert_error(busy_same, 429, code="busy", server=server)
                    self._assert_no_cors(busy_same)
                    self.assertEqual(busy_same.header("Retry-After"), "1")
                    busy_other = self._post_json(
                        "/api/render",
                        {"session_id": session_b, "include_profile": False},
                        server=server,
                    )
                    self._assert_error(busy_other, 429, code="busy", server=server)
                    self._assert_no_cors(busy_other)
                    # 导出同样受并发上限保护（复用同一会话 / 全局槽）。
                    busy_export = self._post_json(
                        "/api/export",
                        {"session_id": session_a, "format": "jpeg"},
                        server=server,
                    )
                    self._assert_error(busy_export, 429, code="busy", server=server)
                    release.set()
                    thread.join(timeout=10.0)
                    self.assertFalse(thread.is_alive(), msg="首个渲染线程未退出")
                self.assertEqual(result["first"].status, 200, msg=result["first"].body[:200])
            finally:
                release.set()
            # 释放后有界恢复：两个会话都能正常渲染 / 导出。
            for session_id in (session_a, session_b):
                ok = self._post_json(
                    "/api/render",
                    {"session_id": session_id, "include_profile": False},
                    server=server,
                )
                self.assertEqual(ok.status, 200, msg=ok.body[:200])

        # 断开客户端的取消钩子：engine.render_session 在重操作前检查 should_cancel。
        image = load_image(self.server.temp_dir / self.session_id / "source.png")
        config = studio_engine.parse_render_config(
            {"session_id": self.session_id, "include_profile": False}
        )
        with self.assertRaises(ConnectionAbortedError):
            studio_engine.render_session(
                image,
                None,
                config,
                should_cancel=lambda: True,
            )

    def test_render_cancel_checked_before_profile_stage(self) -> None:
        """断连取消钩子在编码之后、计算 result_profile 之前也会检查（不再做无效重活）。"""
        image = load_image(self.server.temp_dir / self.session_id / "source.png")
        config = studio_engine.parse_render_config(
            {"session_id": self.session_id, "include_profile": True}
        )
        calls = {"count": 0}

        def should_cancel() -> bool:
            calls["count"] += 1
            return calls["count"] >= 4

        with mock.patch.object(
            studio_engine,
            "compute_profile",
            side_effect=AssertionError("取消后不应再计算 result_profile"),
        ):
            with self.assertRaises(ConnectionAbortedError):
                studio_engine.render_session(
                    image,
                    {"tone.mean_luminance": 0.0},
                    config,
                    should_cancel=should_cancel,
                )
        self.assertGreaterEqual(calls["count"], 4)

    # ------------------------------------------------------------------
    # 会话数量 / 临时预算 / 清理
    # ------------------------------------------------------------------
    def test_session_count_and_temp_budget_eviction(self) -> None:
        """会话数量上限与临时字节预算：超出清理最旧会话及目录；失败上传不遗留 / 不超额。"""
        # 数量上限：max_sessions=2，上传 3 个 → 最旧被驱逐。
        with _running_server(max_sessions=2) as server:
            ids: list[str] = []
            for index in range(3):
                uploaded = self._upload(
                    self, SAMPLE_PNG, f"s{index}.png", server=server
                )
                self.assertEqual(uploaded.status, 201, msg=uploaded.body[:200])
                ids.append(uploaded.json()["session_id"])
            self.assertEqual(server.session_count(), 2)
            entries = {p.name for p in server.temp_dir.iterdir()}
            self.assertEqual(entries, set(ids[1:]))
            self.assertFalse((server.temp_dir / ids[0]).exists())
            evicted = self._post_json("/api/render", {"session_id": ids[0]}, server=server)
            self._assert_error(evicted, 404, code="session_not_found", server=server)
            # 删除一个会话清理目录；关闭后根目录清理。
            delete = self._request(
                "DELETE", f"/api/session/{ids[1]}", server=server
            )
            self.assertEqual(delete.status, 200)
            self.assertFalse((server.temp_dir / ids[1]).exists())
            temp_root = server.temp_dir
        self.assertFalse(temp_root.exists())

        # 临时字节预算：每个文件都 < 预算，但两个合计 > 预算 → 驱逐最旧；超预算单文件拒绝。
        budget = len(SAMPLE_PNG) + max(32, len(SAMPLE_PNG) // 8)
        with _running_server(max_sessions=10, max_temp_bytes=budget) as server:
            first = self._upload(self, SAMPLE_PNG, "b1.png", server=server)
            self.assertEqual(first.status, 201)
            first_id = first.json()["session_id"]
            second = self._upload(self, SAMPLE_PNG, "b2.png", server=server)
            self.assertEqual(second.status, 201)
            second_id = second.json()["session_id"]
            self.assertEqual(server.session_count(), 1)
            self.assertFalse((server.temp_dir / first_id).exists())
            self.assertTrue((server.temp_dir / second_id).is_dir())
            temp_root = server.temp_dir
        self.assertFalse(temp_root.exists())

        # 单个文件超过临时存储预算 / 64 MiB 预算（用自定义小预算验证不建目录）。
        tiny_budget = max(16, len(SAMPLE_PNG) - 1)
        with _running_server(max_temp_bytes=tiny_budget) as server:
            rejected = self._upload(self, SAMPLE_PNG, "too_big.png", server=server)
            self._assert_error(rejected, 413, code="payload_too_large", server=server)
            self.assertEqual(server.session_count(), 0)
            self.assertEqual(list(server.temp_dir.iterdir()), [])

    # ------------------------------------------------------------------
    # 静态边界 / 无网络 / 无写入
    # ------------------------------------------------------------------
    def test_static_no_forbidden_patterns_or_network(self) -> None:
        """静态检查：studio 后端不引入网络客户端 / SQLite / 训练；前端无 innerHTML / eval / 外部 URL。"""
        python_sources = {
            path.name: path.read_text(encoding="utf-8")
            for path in STUDIO_DIR.glob("*.py")
        }
        for name, text in python_sources.items():
            with self.subTest(file=name):
                for forbidden in (
                    "import requests",
                    "from requests",
                    "urllib.request",
                    "http.client",
                    "import openai",
                    "from openai",
                    "sqlite3",
                    "TrainingDataset",
                    "ProjectManager",
                    "TrainingDatabase",
                    "subprocess",
                ):
                    self.assertNotIn(forbidden, text, msg=f"{name} 不应包含 {forbidden}")
        app_js = (STATIC_DIR / "app.js").read_text(encoding="utf-8")
        for forbidden in (
            "innerHTML",
            "outerHTML",
            "insertAdjacentHTML",
            "document.write",
            "eval(",
            "new Function",
            "localStorage",
            "sessionStorage",
        ):
            self.assertNotIn(forbidden, app_js, msg=f"app.js 不应包含 {forbidden}")
        self.assertNotRegex(app_js, r"https?://")
        index_html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        self.assertNotRegex(index_html, r"https?://")
        self.assertNotIn("__STUDIO_TOKEN__", (STATIC_DIR / "style.css").read_text(encoding="utf-8"))
        self.assertNotIn("innerHTML", index_html)
        # 参考库不下载 / 不展示作品 URL：/api/meta references 无 URL 字段。
        meta = self._request("GET", "/api/meta").json()
        for reference in meta["references"]:
            self.assertNotIn("url", reference)
            self.assertNotIn("instagram_url", reference)
            self.assertNotIn("website_urls", reference)
        for substyle in meta["substyles"]:
            self.assertEqual(substyle["implementation_status"], "constraints_only")
            self.assertNotIn("recipe_available", substyle["note"])
        # 所有预设列表与子风格来自真实目录（8 个 look、7 个 constraints_only）。
        self.assertEqual(len(meta["looks"]), 8)
        self.assertEqual(len(list_looks()), 8)
        self.assertEqual(len(list_substyles()), 7)
        self.assertEqual(meta["version"], ai_photography.__version__)
        self.assertEqual(meta["version"], "0.10.0")
        # 入库文档不得包含本机环境专用路径（/workspace/... / A:\py\python.exe）。
        for doc_name in (
            "README.md",
            "CLAUDE.md",
            "HANDOFF.md",
            "PROGRESS.md",
            "NEXT_STEPS.md",
            "docs/studio.md",
            "docs/primitives.md",
        ):
            with self.subTest(doc=doc_name):
                doc_text = (REPO_ROOT / doc_name).read_text(encoding="utf-8")
                self.assertNotIn("/workspace/", doc_text)
                self.assertNotIn("A:\\py\\python.exe", doc_text)


if __name__ == "__main__":
    unittest.main()
