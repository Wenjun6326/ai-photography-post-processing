"""第十阶段 Studio 测试：本地浏览器调色台 HTTP 端到端（静态页 / token / 元数据 / 上传 / 渲染 / 导出 / 清理）。

测试只通过公开接口 ``create_studio_server(host="127.0.0.1", port=0)`` 在后台
daemon 线程启动仅本机回环的服务器，用 ``urllib.request`` 走完整 HTTP：

* 首页与静态资源、未知路径 404、API token 校验（无 / 错 token → 401）；
* ``GET /api/meta``：looks（8 个，含 filmic）、substyles（7 个，全部
  ``constraints_only``）、preferences、features（auto_mask / clarity / split_tone）、
  版本与 limits；
* ``POST /api/session``：合成图上传统计（尺寸 / 预览 data URL / 52 项源图度量），
  空 body / 不支持扩展名 / 非法图片 → 4xx JSON，且不遗留会话或临时目录；
* ``POST /api/render``：默认 / natural / golden（strength + preference）/ 自动蒙版 /
  清晰度 / 冷暖分离 / 组合；断言预览、节点摘要（无蒙版数组）、auto_plan、
  source_profile / result_profile、warnings；非法 session / 参数 → 4xx JSON；
* ``POST /api/export``：JPEG / PNG 二进制、Content-Type / Content-Disposition /
  Content-Length、可被 ``cv2.imdecode`` 解码、尺寸等于原图、原图字节不变、
  导出临时文件被清理；非法格式 / 质量 / session → 4xx JSON；
* ``DELETE /api/session/<id>`` 成功与未知 id 404；关闭服务器与 ``with`` 退出不报错，
  临时目录与会话被清理。

测试图像由 ``examples.generate_sample`` 在系统临时目录内程序合成（不写用户照片、
不写仓库 / ``build/``）；token 从 ``GET /`` 的 ``<meta name="studio-token">`` 解析；
所有 ``/api/*`` 请求带 ``X-Studio-Token``；不依赖固定端口或外部网络。
"""

from __future__ import annotations

import base64
import contextlib
import io
import json
import math
import re
import shutil
import sys
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import cv2
import numpy as np

import ai_photography
from ai_photography import (
    METRIC_INFO,
    PREFERENCE_FIELDS,
    list_looks,
    list_references,
    list_substyles,
    save_image,
)
from ai_photography.studio import (
    DEFAULT_PORT,
    StudioServer,
    create_studio_server,
    run_studio,
)
from ai_photography.studio import engine as studio_engine
from ai_photography.auto import AutoMaskPlanner
from ai_photography.core.image import ImageData, load_image
from examples.generate_sample import generate_sample_image

#: 仓库根目录（用于断言错误响应 / 临时目录不泄漏本地路径）。
REPO_ROOT = Path(__file__).resolve().parents[2]
#: 合成原图尺寸；同时用于断言渲染 / 预览 / 导出尺寸。
IMAGE_WIDTH = 320
IMAGE_HEIGHT = 220
#: 第二张 JPEG（无 X-Filename 上传测试）尺寸。
JPEG_WIDTH = 160
JPEG_HEIGHT = 120

LOOK_NAMES = [
    "natural",
    "vivid",
    "rich",
    "golden",
    "cinematic",
    "airy",
    "dramatic",
    "filmic",
]
SUBSTYLE_IDS = [
    "mono_quiet",
    "mono_light_street",
    "color_reflective_layers",
    "clarity_asymmetry",
    "night_cold_warm",
    "night_cyan_orange",
    "complex_color_layers",
]
TOKEN_PATTERN = re.compile(r'<meta\s+name="studio-token"\s+content="([^"]+)"')
TITLE_PATTERN = re.compile(r"<title>(.*?)</title>", flags=re.DOTALL)
TOKEN_PLACEHOLDER = "__STUDIO_TOKEN__"

#: 导出测试 / 组合渲染共用的配置（带偏好 + 两个原语）。
COMBO_CONFIG: dict[str, Any] = {
    "look": "golden",
    "strength": 0.8,
    "preference": {
        "saturation": 0.2,
        "contrast": -0.1,
        "warmth": 0.15,
        "glow": 0.1,
        "foliage": 0.0,
        "sunlight": 0.1,
    },
    "clarity": {"strength": 0.5, "radius": 0.03},
    "split_tone": {
        "strength": 0.7,
        "shadow_hue": 220.0,
        "shadow_tint": 0.4,
        "highlight_hue": 45.0,
        "highlight_tint": 0.4,
        "balance": 0.0,
    },
}

_DEFAULT_TOKEN: Any = object()


def _reject_json_constant(value: str) -> Any:
    """拒绝响应中的非标准 JSON 常量（NaN / Infinity）。"""
    raise ValueError(f"响应包含非标准 JSON 常量：{value}")


@dataclass(frozen=True)
class _HttpResponse:
    """一次 HTTP 响应（4xx / 5xx 也作为普通响应返回，便于断言 JSON 错误体）。"""

    status: int
    headers: Any
    body: bytes

    def header(self, name: str, default: str | None = None) -> str | None:
        """按名称读取响应头（大小写不敏感）。"""
        return self.headers.get(name, default)

    def json(self) -> Any:
        """把响应体按严格 JSON 解析（拒绝 NaN / Infinity）。"""
        return json.loads(
            self.body.decode("utf-8"), parse_constant=_reject_json_constant
        )


class _Client:
    """极简测试 HTTP 客户端：绕过环境代理、支持 token 头与 4xx / 5xx 响应。"""

    def __init__(self, base_url: str) -> None:
        self.base_url = base_url.rstrip("/")
        self.opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        self.token: str | None = None

    def request(
        self,
        method: str,
        path: str,
        *,
        body: bytes | None = None,
        headers: dict[str, str] | None = None,
        token: Any = _DEFAULT_TOKEN,
        timeout: float = 60.0,
    ) -> _HttpResponse:
        """发送请求；4xx / 5xx 吞掉 HTTPError 并返回响应体。"""
        merged: dict[str, str] = {}
        effective_token = self.token if token is _DEFAULT_TOKEN else token
        if effective_token is not None:
            merged["X-Studio-Token"] = str(effective_token)
        if headers:
            merged.update(headers)
        request = urllib.request.Request(
            self.base_url + path, data=body, method=method, headers=merged
        )
        try:
            with self.opener.open(request, timeout=timeout) as response:
                return _HttpResponse(response.status, response.headers, response.read())
        except urllib.error.HTTPError as exc:
            try:
                payload = exc.read()
            finally:
                exc.close()
            return _HttpResponse(exc.code, exc.headers, payload)

    def get(
        self,
        path: str,
        *,
        token: Any = _DEFAULT_TOKEN,
        headers: dict[str, str] | None = None,
    ) -> _HttpResponse:
        """GET 请求。"""
        return self.request("GET", path, token=token, headers=headers)

    def post_json(
        self,
        path: str,
        payload: Any = None,
        *,
        token: Any = _DEFAULT_TOKEN,
        raw: bytes | None = None,
    ) -> _HttpResponse:
        """POST JSON 请求；``raw`` 可直接发送损坏 / 非标准 JSON 字节。"""
        body = (
            raw
            if raw is not None
            else json.dumps(payload, ensure_ascii=False).encode("utf-8")
        )
        return self.request(
            "POST",
            path,
            body=body,
            token=token,
            headers={"Content-Type": "application/json"},
        )

    def upload(
        self,
        data: bytes,
        filename: str | None = None,
        *,
        content_type: str | None = "image/png",
        token: Any = _DEFAULT_TOKEN,
    ) -> _HttpResponse:
        """上传原始图片字节；文件名经 ``X-Filename`` URL 编码。"""
        headers: dict[str, str] = {}
        if content_type is not None:
            headers["Content-Type"] = content_type
        if filename is not None:
            headers["X-Filename"] = urllib.parse.quote(filename, safe="")
        return self.request("POST", "/api/session", body=data, headers=headers, token=token)

    def delete(self, path: str, *, token: Any = _DEFAULT_TOKEN) -> _HttpResponse:
        """DELETE 请求。"""
        return self.request("DELETE", path, token=token)


class _StudioHttpTestCase(unittest.TestCase):
    """共享一台本机调色台服务器与一张系统临时目录内的合成图。"""

    server: StudioServer
    client: _Client
    thread: threading.Thread

    @classmethod
    def setUpClass(cls) -> None:
        cls._temporary = tempfile.TemporaryDirectory(prefix="studio_stage10_test_")
        cls.root = Path(cls._temporary.name)
        cls.source_path = cls.root / "scene.png"
        save_image(
            generate_sample_image(width=IMAGE_WIDTH, height=IMAGE_HEIGHT),
            cls.source_path,
        )
        cls.source_bytes = cls.source_path.read_bytes()
        cls.jpg_path = cls.root / "scene.jpg"
        save_image(generate_sample_image(width=JPEG_WIDTH, height=JPEG_HEIGHT), cls.jpg_path)
        cls.jpg_bytes = cls.jpg_path.read_bytes()

        cls.server = create_studio_server(host="127.0.0.1", port=0)
        cls.thread = threading.Thread(
            target=cls.server.serve_forever,
            kwargs={"poll_interval": 0.05},
            name="studio-stage10-test-server",
            daemon=True,
        )
        cls.thread.start()
        cls.client = _Client(cls.server.url)
        home = cls.client.get("/")
        if home.status != 200:
            raise AssertionError(f"首页不可用：{home.status} {home.body[:200]!r}")
        match = TOKEN_PATTERN.search(home.body.decode("utf-8"))
        if match is None:
            raise AssertionError('首页缺少 <meta name="studio-token">，无法解析 token')
        cls.token = match.group(1)
        cls.client.token = cls.token
        uploaded = cls.client.upload(cls.source_bytes, "scene.png", content_type="image/png")
        if uploaded.status != 201:
            raise AssertionError(
                f"共享会话创建失败：{uploaded.status} {uploaded.body[:300]!r}"
            )
        cls.session = uploaded.json()
        cls.session_id = cls.session["session_id"]

    @classmethod
    def tearDownClass(cls) -> None:
        temp_root = cls.server.temp_dir
        try:
            cls.server.shutdown()
            cls.server.server_close()
            cls.thread.join(timeout=10.0)
            thread_stopped = not cls.thread.is_alive()
            temp_removed = not temp_root.exists()
        finally:
            if temp_root.exists():
                shutil.rmtree(temp_root, ignore_errors=True)
            cls._temporary.cleanup()
        if not thread_stopped:
            raise AssertionError("服务线程未在关闭后退出")
        if not temp_removed:
            raise AssertionError("关闭调色台后临时会话根目录未被清理")

    # ------------------------------------------------------------------
    # 通用辅助
    # ------------------------------------------------------------------
    def _temp_entries(self) -> set[str]:
        """调色台临时根目录下的条目名（用于观测会话 / 导出临时目录清理）。"""
        root = self.server.temp_dir
        if not root.exists():
            return set()
        return {path.name for path in root.iterdir()}

    def _upload_ok(
        self,
        data: bytes | None = None,
        filename: str = "scene.png",
        *,
        content_type: str = "image/png",
    ) -> dict[str, Any]:
        """上传并断言 201；返回 JSON 载荷。"""
        response = self.client.upload(
            self.source_bytes if data is None else data,
            filename,
            content_type=content_type,
        )
        self.assertEqual(response.status, 201, msg=response.body[:400])
        payload = response.json()
        self.assertIs(payload.get("ok"), True)
        return payload

    def _cleanup_session(self, session_id: str) -> None:
        """测试清理：尽力删除会话（忽略失败，避免掩盖真正的断言失败）。"""
        try:
            self.client.delete(f"/api/session/{session_id}")
        except Exception:  # pragma: no cover - 清理失败不改变测试结论
            pass

    def _render(self, payload: dict[str, Any], *, expected: int = 200) -> _HttpResponse:
        """POST /api/render 并断言状态码。"""
        response = self.client.post_json("/api/render", payload)
        self.assertEqual(response.status, expected, msg=response.body[:600])
        return response

    def _render_ok(
        self,
        payload: dict[str, Any],
        *,
        expect_auto_plan: bool = False,
        expect_profile: bool = True,
        expected_size: tuple[int, int] = (IMAGE_WIDTH, IMAGE_HEIGHT),
        compare_shared_source: bool = True,
    ) -> dict[str, Any]:
        """渲染并完整校验 200 响应结构；返回 JSON 载荷。"""
        body = self._render(payload).json()
        self.assertIs(body.get("ok"), True)
        self._assert_render_payload(
            body,
            expect_auto_plan=expect_auto_plan,
            expect_profile=expect_profile,
            expected_size=expected_size,
            compare_shared_source=compare_shared_source,
        )
        return body

    def _assert_json_error(
        self, response: _HttpResponse, status: int, *, code: str | None = None
    ) -> dict[str, Any]:
        """断言统一 JSON 错误结构：``{"ok": false, "error": {"code", "message"}}``。"""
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
        # 错误响应不得泄漏 traceback / 服务器路径 / 仓库路径。
        text = response.body.decode("utf-8", errors="replace")
        escaped_repo = json.dumps(str(REPO_ROOT))[1:-1]
        for marker in ("Traceback", 'File "', str(REPO_ROOT), escaped_repo, "site-packages"):
            self.assertNotIn(marker, text)
        return payload

    def _assert_profile(self, profile: Any, label: str) -> dict[str, Any]:
        """断言 52 项 StyleProfile 度量齐全、纯 JSON 安全。"""
        self.assertIsInstance(profile, dict, msg=label)
        self.assertEqual(set(profile), set(METRIC_INFO), msg=f"{label} 键集合应与 METRIC_INFO 一致")
        self.assertEqual(len(profile), 52, msg=f"{label} 应包含 52 项度量")
        for key, value in profile.items():
            self.assertIn(key, METRIC_INFO)
            if value is None:
                continue
            self.assertIn(
                type(value),
                (bool, int, float),
                msg=f"{label}[{key}] 不是纯 JSON 数值：{type(value).__name__}",
            )
            if isinstance(value, float):
                self.assertTrue(math.isfinite(value), msg=f"{label}[{key}] 不是有限浮点：{value!r}")
        json.dumps(profile, ensure_ascii=False, allow_nan=False)
        return profile

    def _assert_no_mask_array(self, value: Any, path: str) -> None:
        """断言摘要中不含蒙版数组 / 原始数组 / 过长列表 / 二进制数据。"""
        if isinstance(value, np.ndarray):
            self.fail(f"{path} 含 numpy 数组（蒙版 / 原始数组不应进入摘要）")
        if isinstance(value, (bytes, bytearray)):
            self.fail(f"{path} 含二进制数据，不应进入 JSON 摘要")
        if isinstance(value, dict):
            for key, item in value.items():
                self.assertNotIn(
                    str(key).lower(),
                    {"mask", "masks", "mask_array"},
                    msg=f"{path} 含蒙版字段 {key!r}",
                )
                self._assert_no_mask_array(item, f"{path}.{key}")
        elif isinstance(value, (list, tuple)):
            self.assertLessEqual(
                len(value),
                64,
                msg=f"{path} 列表过长（{len(value)} 项），疑似携带蒙版 / 原始数组",
            )
            for index, item in enumerate(value):
                self._assert_no_mask_array(item, f"{path}[{index}]")

    def _assert_nodes(self, nodes: Any) -> list[dict[str, Any]]:
        """断言节点摘要精确 6 键：index / type / display_name / enabled / has_mask / params。"""
        self.assertIsInstance(nodes, list)
        self.assertTrue(nodes, msg="节点摘要不应为空")
        for index, node in enumerate(nodes):
            with self.subTest(node=index):
                self.assertIsInstance(node, dict)
                self.assertEqual(
                    set(node),
                    {"index", "type", "display_name", "enabled", "has_mask", "params"},
                )
                self.assertEqual(node["index"], index)
                self.assertIsInstance(node["type"], str)
                self.assertTrue(node["type"])
                self.assertIsInstance(node["display_name"], str)
                self.assertTrue(node["display_name"])
                self.assertIsInstance(node["enabled"], bool)
                self.assertIsInstance(node["has_mask"], bool)
                self.assertIsInstance(node["params"], dict)
                # 不携带蒙版 / 原始数组；params 等摘要保持 JSON 安全且有大小上限。
                self._assert_no_mask_array(node, f"nodes[{index}]")
                serialized = json.dumps(node, ensure_ascii=False, allow_nan=False)
                self.assertLess(len(serialized), 8192, msg=f"nodes[{index}] 摘要过大，疑似携带原始数据")
        return nodes

    def _assert_render_payload(
        self,
        payload: Any,
        *,
        expect_auto_plan: bool = False,
        expect_profile: bool = True,
        expected_size: tuple[int, int] = (IMAGE_WIDTH, IMAGE_HEIGHT),
        compare_shared_source: bool = True,
    ) -> list[dict[str, Any]]:
        """校验 /api/render 成功响应：预览、尺寸、节点、auto_plan、度量与 warnings。"""
        self.assertIsInstance(payload, dict)
        self.assertIs(payload.get("ok"), True)

        # 预览：JPEG data URL，长边不放大（默认 1200 上限下小图保持原尺寸），可解码。
        expected_width, expected_height = expected_size
        preview = self._decode_preview(payload.get("preview"))
        self.assertEqual(
            (payload.get("preview_width"), payload.get("preview_height")),
            (expected_width, expected_height),
        )
        self.assertEqual((preview.shape[1], preview.shape[0]), (expected_width, expected_height))
        self.assertEqual(preview.shape[2], 3)
        self.assertLessEqual(max(payload["preview_width"], payload["preview_height"]), 1200)
        self.assertEqual((payload.get("width"), payload.get("height")), (expected_width, expected_height))
        self.assertEqual(payload.get("result_profile_scope"), "preview")

        nodes = self._assert_nodes(payload.get("nodes"))

        # 源图度量与上传时缓存一致；结果度量 52 项齐全（include_profile=false 时省略）。
        source_profile = self._assert_profile(payload.get("source_profile"), "source_profile")
        if compare_shared_source:
            self.assertEqual(source_profile, self.session["source_profile"])
        if expect_profile:
            self._assert_profile(payload.get("result_profile"), "result_profile")
        else:
            self.assertNotIn("result_profile", payload)

        # warnings：字符串列表，不泄漏本地路径 / base64。
        warnings = payload.get("warnings")
        self.assertIsInstance(warnings, list)
        for warning in warnings:
            self.assertIsInstance(warning, str)
            self.assertTrue(warning)
            self.assertNotIn(str(REPO_ROOT), warning)
            self.assertNotIn("base64", warning.lower())

        auto_plan = payload.get("auto_plan")
        if expect_auto_plan:
            self.assertIsInstance(auto_plan, dict)
            self.assertIs(auto_plan.get("applied"), True)
            lines = auto_plan.get("lines")
            self.assertIsInstance(lines, list)
            self.assertTrue(lines)
            for line in lines:
                self.assertIsInstance(line, str)
                self.assertTrue(line)
            self.assertIsInstance(auto_plan.get("node_count"), int)
            self.assertIsInstance(auto_plan.get("skipped_count"), int)
            self.assertGreaterEqual(auto_plan["node_count"], 1)
            self.assertLessEqual(auto_plan["node_count"], len(nodes))
            self.assertGreaterEqual(auto_plan["skipped_count"], 0)
            self._assert_no_mask_array(auto_plan, "auto_plan")
            self.assertLess(
                len(json.dumps(auto_plan, ensure_ascii=False, allow_nan=False)),
                20_000,
                msg="auto_plan 摘要过大，疑似携带原始蒙版",
            )
        else:
            self.assertIsNone(auto_plan)
        return nodes

    def _decode_preview(self, data_url: Any) -> np.ndarray:
        """解码 data:image/jpeg;base64 预览并返回 OpenCV 图像。"""
        self.assertIsInstance(data_url, str)
        self.assertTrue(data_url.startswith("data:image/jpeg;base64,"), msg=str(data_url)[:48])
        encoded = data_url.split(",", 1)[1]
        raw = base64.b64decode(encoded, validate=True)
        self.assertTrue(raw.startswith(b"\xff\xd8\xff"), msg="预览不是 JPEG 字节")
        image = cv2.imdecode(np.frombuffer(raw, np.uint8), cv2.IMREAD_COLOR)
        self.assertIsNotNone(image, msg="预览 JPEG 无法解码")
        assert image is not None
        return image

    def _decode_image_bytes(self, data: bytes, *, magic: bytes) -> np.ndarray:
        """校验导出二进制文件头并用 ``cv2.imdecode`` 解码。"""
        self.assertTrue(data.startswith(magic), msg=f"导出文件头不是预期格式：{data[:8]!r}")
        image = cv2.imdecode(np.frombuffer(data, np.uint8), cv2.IMREAD_UNCHANGED)
        self.assertIsNotNone(image, msg="导出字节无法被 cv2.imdecode 解码")
        assert image is not None
        return image

    def _post_and_assert_error(
        self,
        path: str,
        payload: dict[str, Any],
        status: int,
        *,
        code: str | None = None,
    ) -> dict[str, Any]:
        """POST JSON 并断言错误响应。"""
        response = self.client.post_json(path, payload)
        return self._assert_json_error(response, status, code=code)

    # ------------------------------------------------------------------
    # 测试
    # ------------------------------------------------------------------
    def test_static_pages_token_and_rejections(self) -> None:
        """GET / 注入 token / 标题；/app.js、/style.css 可读；未知路径 404；无 / 错 token → 401。"""
        root_response = self.client.get("/")
        self.assertEqual(root_response.status, 200)
        content_type = (root_response.header("Content-Type") or "").lower()
        self.assertTrue(content_type.startswith("text/html"), msg=content_type)
        html = root_response.body.decode("utf-8")

        token_match = TOKEN_PATTERN.search(html)
        self.assertIsNotNone(token_match, msg='首页缺少 <meta name="studio-token">')
        assert token_match is not None
        parsed_token = token_match.group(1)
        # token 从首页 HTML 解析；与服务器属性一致，占位符已被替换。
        self.assertEqual(parsed_token, self.token)
        self.assertEqual(parsed_token, self.server.token)
        self.assertNotEqual(parsed_token, TOKEN_PLACEHOLDER)
        self.assertNotIn(TOKEN_PLACEHOLDER, html)
        self.assertGreaterEqual(len(parsed_token), 32)
        self.assertRegex(parsed_token, r"^[A-Za-z0-9_-]+$")

        title_match = TITLE_PATTERN.search(html)
        self.assertIsNotNone(title_match, msg="首页缺少 <title>")
        assert title_match is not None
        title = title_match.group(1).strip()
        self.assertIn("AI Photography Studio", title)
        self.assertIn("本地调色台", title)

        self.assertEqual(root_response.header("Cache-Control"), "no-store")
        self.assertEqual(root_response.header("X-Content-Type-Options"), "nosniff")
        self.assertEqual(root_response.header("Referrer-Policy"), "no-referrer")
        self.assertEqual(root_response.header("X-Frame-Options"), "DENY")
        csp = root_response.header("Content-Security-Policy") or ""
        self.assertIn("frame-ancestors 'none'", csp)

        # 静态资源：/app.js、/style.css 可读，且不需要 token。
        for path, expected_type, minimum_size in (
            ("/app.js", "javascript", 10_000),
            ("/style.css", "text/css", 5_000),
        ):
            with self.subTest(path=path):
                response = self.client.get(path, token=None)
                self.assertEqual(response.status, 200)
                self.assertIn(expected_type, (response.header("Content-Type") or "").lower())
                self.assertGreater(len(response.body), minimum_size)
                self.assertEqual(response.header("Cache-Control"), "no-store")
                self.assertEqual(response.header("X-Content-Type-Options"), "nosniff")
        script = self.client.get("/app.js", token=None).body.decode("utf-8")
        self.assertIn("X-Studio-Token", script)
        self.assertIn("studio-token", script)

        # 未知 / 非白名单路径 → 404，不枚举目录、不泄漏源码。
        for path in (
            "/missing-page",
            "/index.html",
            "/server.py",
            "/static/app.js",
            "/api/unknown",
        ):
            with self.subTest(path=path):
                response = self.client.get(path)
                self._assert_json_error(response, 404)
                self.assertNotIn(b"def create_studio_server", response.body)
                self.assertNotIn(b"from pathlib import Path", response.body)

        # 所有 /api/* 都要求 X-Studio-Token：缺失 / 错误 → 401 JSON。
        before_entries = self._temp_entries()
        before_count = self.server.session_count()
        protected: tuple[tuple[str, str, bytes | None], ...] = (
            ("GET", "/api/meta", None),
            ("POST", "/api/render", json.dumps({"session_id": self.session_id}).encode("utf-8")),
            ("POST", "/api/export", json.dumps({"session_id": self.session_id}).encode("utf-8")),
            ("POST", "/api/session", b"not-an-image"),
            ("DELETE", f"/api/session/{self.session_id}", None),
        )
        for method, path, body in protected:
            for token in (None, "wrong-token"):
                with self.subTest(method=method, path=path, token=token):
                    headers = {"Content-Type": "application/json"} if body is not None else None
                    response = self.client.request(
                        method, path, body=body, headers=headers, token=token
                    )
                    self._assert_json_error(response, 401, code="unauthorized")
        # token 只接受请求头；查询参数里的 token 不算。
        query_response = self.client.get(
            f"/api/meta?token={urllib.parse.quote(self.token)}", token=None
        )
        self._assert_json_error(query_response, 401, code="unauthorized")

        # 401 请求没有建立 / 删除会话，也没有遗留临时目录；服务器仍正常工作。
        self.assertEqual(self.server.session_count(), before_count)
        self.assertEqual(self._temp_entries(), before_entries)
        self.assertIn(self.session_id, self._temp_entries())
        meta_response = self.client.get("/api/meta")
        self.assertEqual(meta_response.status, 200)
        self.assertIs(meta_response.json().get("ok"), True)

    def test_meta_endpoint_describes_looks_substyles_and_features(self) -> None:
        """GET /api/meta：8 个 look（含 filmic）、7 个 constraints_only 子风格、偏好、features、版本、limits。"""
        response = self.client.get("/api/meta")
        self.assertEqual(response.status, 200)
        self.assertEqual(
            (response.header("Content-Type") or "").lower(),
            "application/json; charset=utf-8",
        )
        self.assertEqual(response.header("Cache-Control"), "no-store")
        self.assertEqual(response.header("X-Content-Type-Options"), "nosniff")
        self.assertEqual(response.header("Referrer-Policy"), "no-referrer")
        self.assertIsNone(response.header("Access-Control-Allow-Origin"))

        meta = response.json()
        self.assertIsInstance(meta, dict)
        self.assertIs(meta.get("ok"), True)
        self.assertEqual(meta["name"], "AI Photography Studio")
        self.assertEqual(meta["version"], ai_photography.__version__)
        self.assertEqual(meta["version"], "0.10.0")

        # looks：8 个，顺序 / 名称 / 显示名与 list_looks() 一致，包含 filmic。
        looks = meta["looks"]
        self.assertIsInstance(looks, list)
        self.assertEqual(len(looks), 8)
        self.assertEqual([item["name"] for item in looks], LOOK_NAMES)
        self.assertEqual([item["name"] for item in looks], [preset.name for preset in list_looks()])
        self.assertIn("filmic", [item["name"] for item in looks])
        for preset, item in zip(list_looks(), looks):
            self.assertEqual(item["display_name"], preset.display_name)
            self.assertIsInstance(item.get("description"), str)
            self.assertTrue(item["description"])

        # 偏好 / 力度范围与契约一致。
        self.assertEqual(
            meta["preference_fields"],
            ["saturation", "contrast", "warmth", "glow", "foliage", "sunlight"],
        )
        self.assertEqual(meta["preference_fields"], list(PREFERENCE_FIELDS))
        self.assertEqual(meta["preference_limit"], 0.5)
        self.assertEqual(meta["strength_range"], [0.0, 1.5])

        # 子风格：7 个，全部 constraints_only；只展示参考 / 度量 / 约束，无执行配方。
        substyles = meta["substyles"]
        self.assertIsInstance(substyles, list)
        self.assertEqual(len(substyles), 7)
        self.assertEqual([item["id"] for item in substyles], SUBSTYLE_IDS)
        self.assertEqual([item["id"] for item in substyles], [spec.id for spec in list_substyles()])
        for spec, item in zip(list_substyles(), substyles):
            self.assertEqual(item["display_name"], spec.display_name)
            self.assertEqual(item["implementation_status"], "constraints_only")
            self.assertEqual(item["required_masks"], list(spec.required_masks))
            self.assertEqual(item["key_metrics"], list(spec.key_metrics))
            self.assertTrue(item["key_metrics"])
            self.assertIn("constraints_only", item["note"])
            self.assertNotIn("recipe_available", item["note"])
        self.assertTrue(any("constraints_only" in note for note in meta["notes"]))

        # 参考库：9 个来源的安全子集（id / person / 账号类型 / focus）。
        references = meta["references"]
        self.assertIsInstance(references, list)
        self.assertEqual(len(references), 9)
        self.assertEqual(
            [item["id"] for item in references],
            [entry.id for entry in list_references()],
        )
        for entry, item in zip(list_references(), references):
            self.assertEqual(item["id"], entry.id)
            self.assertEqual(item["person"], entry.person)
            self.assertEqual(item["account_type"], entry.account_type)
            self.assertTrue(item["account_type_label"])
            self.assertTrue(item["focus"])

        # features：自动蒙版 / 清晰度 / 冷暖分离均已就绪；导出格式 jpeg + png。
        features = meta["features"]
        self.assertIs(features["auto_mask"], True)
        self.assertEqual(features["auto_mask_provider"], "heuristic")
        self.assertIs(features["clarity"], True)
        self.assertIs(features["split_tone"], True)
        self.assertIs(features["substyle_profile"], True)
        self.assertEqual(features["export_formats"], ["jpeg", "png"])
        for forbidden_flag in ("recipe_available", "calibration", "mono", "agent", "model"):
            self.assertNotIn(forbidden_flag, features)

        # limits 数值与上传 / 预览 / 导出行为一致。
        limits = meta["limits"]
        self.assertEqual(limits["max_upload_bytes"], 64 * 1024 * 1024)
        self.assertEqual(limits["max_json_bytes"], 1024 * 1024)
        self.assertEqual(limits["max_image_pixels"], studio_engine.MAX_IMAGE_PIXELS)
        self.assertEqual(limits["max_image_side"], studio_engine.MAX_IMAGE_SIDE)
        self.assertEqual(limits["max_sessions"], studio_engine.MAX_SESSIONS)
        self.assertEqual(limits["max_temp_bytes"], studio_engine.MAX_TEMP_BYTES)
        self.assertEqual(
            limits["max_concurrent_renders"], studio_engine.MAX_CONCURRENT_RENDERS
        )
        self.assertEqual(limits["preview_max_side"], 1200)
        self.assertEqual(limits["preview_quality"], 86)
        self.assertEqual(limits["export_jpeg_quality"], 95)

        self.assertIsInstance(meta["notes"], list)
        self.assertTrue(meta["notes"])
        notes_text = "\n".join(meta["notes"])
        for required in (
            "仅本机",
            "非生成式",
            "临时目录",
            "启发式",
            "没有内置语义分割模型",
            "建筑",
            "constraints_only",
            "无执行配方",
            "无参考集校准",
            "无 mono 预设",
            "无 Agent",
            "result_profile",
            "预览",
        ):
            self.assertIn(required, notes_text, msg=f"meta.notes 缺少限制说明：{required}")
        # 不得把这些未实现能力描述为可用 / 已校准 / 配方。
        for forbidden in ("已校准", "recipe_available", "夜景模拟", "生成式超分"):
            self.assertNotIn(forbidden, notes_text)
        # 整个载荷严格 JSON 安全（无 NaN / Infinity / numpy 类型）。
        json.dumps(meta, ensure_ascii=False, allow_nan=False)

    def test_upload_creates_session_with_preview_and_profile(self) -> None:
        """POST /api/session：尺寸、预览 data URL、52 项源图度量；无 X-Filename 时为 photo.jpg；原图不变。"""
        session = self.session
        self.assertIs(session.get("ok"), True)
        self.assertRegex(session["session_id"], r"^[0-9a-f]{32}$")
        self.assertEqual(session["session_id"], self.session_id)
        self.assertEqual(session["filename"], "scene.png")
        self.assertEqual((session["width"], session["height"]), (IMAGE_WIDTH, IMAGE_HEIGHT))

        # source_preview：JPEG data URL；小图不放大，解码尺寸等于原图。
        preview = self._decode_preview(session["source_preview"])
        self.assertEqual((preview.shape[1], preview.shape[0]), (IMAGE_WIDTH, IMAGE_HEIGHT))
        self.assertEqual(preview.shape[2], 3)

        # source_profile：52 项 flat 度量，JSON 安全。
        profile = self._assert_profile(session["source_profile"], "source_profile")
        self.assertFalse(profile["color.monochrome"])

        # 原图文件只读；会话临时文件在系统临时目录（不在仓库 / build）。
        self.assertEqual(self.source_path.read_bytes(), self.source_bytes)
        temp_root = self.server.temp_dir.resolve()
        self.assertTrue(temp_root.is_dir())
        self.assertEqual(temp_root.parent, Path(tempfile.gettempdir()).resolve())
        self.assertNotIn(REPO_ROOT, temp_root.parents)
        self.assertNotIn((REPO_ROOT / "build").resolve(), temp_root.parents)
        self.assertIn(self.session_id, self._temp_entries())
        session_dir = self.server.temp_dir / self.session_id
        self.assertTrue(session_dir.is_dir())
        self.assertEqual([path.name for path in session_dir.iterdir()], ["source.png"])
        self.assertEqual(session_dir.joinpath("source.png").read_bytes(), self.source_bytes)

        # 省略 X-Filename 的 JPEG 上传：默认名 photo.jpg、正常解码；测试后删除。
        before_count = self.server.session_count()
        jpeg_session = self._upload_ok(
            self.jpg_bytes, filename=None, content_type="image/jpeg"
        )
        self.addCleanup(self._cleanup_session, jpeg_session["session_id"])
        self.assertEqual(jpeg_session["filename"], "photo.jpg")
        self.assertEqual((jpeg_session["width"], jpeg_session["height"]), (JPEG_WIDTH, JPEG_HEIGHT))
        jpeg_preview = self._decode_preview(jpeg_session["source_preview"])
        self.assertEqual((jpeg_preview.shape[1], jpeg_preview.shape[0]), (JPEG_WIDTH, JPEG_HEIGHT))
        self._assert_profile(jpeg_session["source_profile"], "jpeg source_profile")
        self.assertEqual(self.server.session_count(), before_count + 1)
        self.assertIn(jpeg_session["session_id"], self._temp_entries())
        self.assertEqual(self.source_path.read_bytes(), self.source_bytes)

    def test_upload_rejects_empty_unsupported_and_invalid_images(self) -> None:
        """空 body / 不支持扩展名 / 非法图片 → 400 JSON；不建会话、不遗留临时目录、不写测试目录。"""
        before_entries = self._temp_entries()
        before_count = self.server.session_count()
        root_before = sorted(path.name for path in self.root.iterdir())
        cases: tuple[tuple[str, bytes, str], ...] = (
            ("空 body", b"", "empty.png"),
            ("不支持的扩展名", self.source_bytes, "notes.txt"),
            ("缺少扩展名", self.source_bytes, "photo"),
            ("非法图片字节", b"this is definitely not an image", "broken.png"),
            ("全零字节", b"\x00" * 256, "zeros.jpg"),
        )
        for label, data, filename in cases:
            with self.subTest(case=label):
                response = self.client.upload(data, filename, content_type="image/png")
                self._assert_json_error(response, 400)
                self.assertEqual(self._temp_entries(), before_entries, msg="失败上传遗留了临时目录")
                self.assertEqual(self.server.session_count(), before_count)
                self.assertEqual(sorted(path.name for path in self.root.iterdir()), root_before)
                self.assertEqual(self.source_path.read_bytes(), self.source_bytes)
        # 失败上传后共享会话仍可用、临时目录仍是原样。
        self.assertIn(self.session_id, self._temp_entries())
        self.assertIn(self.session_id, [path.name for path in self.server.temp_dir.iterdir()])
        self.assertEqual(self.source_path.read_bytes(), self.source_bytes)

    def test_render_default_and_natural(self) -> None:
        """默认渲染（natural / strength 1.0 / 偏好 0）与显式 natural 等价；预览、节点、度量、warnings 齐全。"""
        default = self._render_ok({"session_id": self.session_id})
        types = [node["type"] for node in default["nodes"]]
        self.assertEqual(types[0], "filmic_tone")
        self.assertIn("vibrance", types)
        self.assertTrue(all(node["enabled"] for node in default["nodes"]))
        self.assertFalse(any(node["has_mask"] for node in default["nodes"]))
        self.assertEqual(default["warnings"], [])
        self.assertEqual(default["result_profile_scope"], "preview")
        # 成片确实被编辑过：预览 / 度量都不同于源图；胶片柔调抬升暗部（P05 上升）。
        self.assertNotEqual(default["preview"], self.session["source_preview"])
        self.assertNotEqual(default["result_profile"], self.session["source_profile"])
        self.assertGreater(
            default["result_profile"]["tone.luminance_p05"],
            self.session["source_profile"]["tone.luminance_p05"],
        )

        # 显式 natural + 默认力度 + 全 0 偏好应与默认请求完全一致（确定性）。
        natural = self._render_ok(
            {
                "session_id": self.session_id,
                "look": "natural",
                "strength": 1.0,
                "preference": {name: 0.0 for name in PREFERENCE_FIELDS},
            }
        )
        self.assertEqual(natural["nodes"], default["nodes"])
        self.assertEqual(natural["preview"], default["preview"])
        self.assertEqual(natural["result_profile"], default["result_profile"])
        self.assertEqual(natural["warnings"], default["warnings"])

        # include_profile=false：省略 result_profile，其余结果不变。
        no_profile = self._render_ok(
            {"session_id": self.session_id, "include_profile": False},
            expect_profile=False,
        )
        self.assertEqual(no_profile["nodes"], default["nodes"])
        self.assertEqual(no_profile["preview"], default["preview"])
        self.assertEqual(no_profile["source_profile"], default["source_profile"])

    def test_render_golden_with_preference(self) -> None:
        """golden + strength 0.8 + 偏好：look 节点生效，偏好进入节点参数与成片（更暖 / 更高彩度）。"""
        preference = dict(COMBO_CONFIG["preference"])
        golden = self._render_ok(
            {
                "session_id": self.session_id,
                "look": "golden",
                "strength": 0.8,
                "preference": preference,
            }
        )
        types = [node["type"] for node in golden["nodes"]]
        for expected in ("white_balance", "filmic_tone", "golden_hour", "sunlight", "soft_glow"):
            self.assertIn(expected, types)
        self.assertNotIn("clarity", types)
        self.assertNotIn("split_tone", types)
        self.assertFalse(any(node["has_mask"] for node in golden["nodes"]))
        self.assertEqual(golden["warnings"], [])
        filmic = next(node for node in golden["nodes"] if node["type"] == "filmic_tone")
        self.assertEqual(filmic["params"]["strength"], 0.8)
        self.assertNotEqual(golden["preview"], self.session["source_preview"])
        self.assertNotEqual(golden["result_profile"], self.session["source_profile"])

        # 同一 look / 力度但不带偏好：偏好应改变节点参数与成片。
        plain = self._render_ok(
            {"session_id": self.session_id, "look": "golden", "strength": 0.8}
        )
        self.assertEqual([node["type"] for node in plain["nodes"]], types)
        self.assertNotEqual(plain["nodes"], golden["nodes"])
        self.assertNotEqual(plain["preview"], golden["preview"])
        plain_profile = plain["result_profile"]
        preferred_profile = golden["result_profile"]
        # 正 warmth + saturation 偏好 → 暖色面积更大、暖冷平衡更正、平均彩度更高。
        self.assertGreater(
            preferred_profile["color.warm_area_fraction"],
            plain_profile["color.warm_area_fraction"],
        )
        self.assertGreater(
            preferred_profile["color.warm_cool_balance"],
            plain_profile["color.warm_cool_balance"],
        )
        self.assertGreater(
            preferred_profile["color.mean_chroma"],
            plain_profile["color.mean_chroma"],
        )

    def test_render_auto_mask_plan_and_ignored_look(self) -> None:
        """auto_mask=true：自动方案生效（auto_plan / 带蒙版节点 / 不崩溃），忽略 look / 力度 / 偏好；原语追加在后。"""
        auto = self._render_ok(
            {"session_id": self.session_id, "auto_mask": True}, expect_auto_plan=True
        )
        plan = auto["auto_plan"]
        self.assertEqual(plan["node_count"], len(auto["nodes"]))
        self.assertGreaterEqual(plan["node_count"], 2)
        # 合成风景无建筑模型：建筑被跳过并在方案摘要与 warnings 中说明。
        self.assertGreaterEqual(plan["skipped_count"], 1)
        self.assertTrue(any("自动蒙版方案" in line for line in plan["lines"]))
        self.assertTrue(any("建筑" in line for line in plan["lines"]))
        self.assertTrue(any("跳过" in warning for warning in auto["warnings"]))

        types = [node["type"] for node in auto["nodes"]]
        # 彩色基底（natural）在前，随后是带蒙版的自动局部节点。
        self.assertEqual(types[:3], ["filmic_tone", "vibrance", "soft_glow"])
        self.assertFalse(any(node["has_mask"] for node in auto["nodes"][:3]))
        masked_types = [node["type"] for node in auto["nodes"] if node["has_mask"]]
        self.assertEqual(len(masked_types), 3)
        self.assertEqual(set(masked_types), {"highlights_shadows", "sky_tone", "foliage"})
        self.assertNotEqual(auto["preview"], self.session["source_preview"])
        self.assertNotEqual(auto["result_profile"], self.session["source_profile"])

        # 自动蒙版忽略 look / strength / preference；clarity / split_tone 仍追加在自动方案之后。
        full = self._render_ok(
            {
                "session_id": self.session_id,
                "auto_mask": True,
                "look": "golden",
                "strength": 0.8,
                "preference": {"warmth": 0.3, "saturation": 0.2},
                "clarity": {"strength": 0.4, "radius": 0.02},
                "split_tone": {"strength": 0.5},
            },
            expect_auto_plan=True,
        )
        full_plan = full["auto_plan"]
        self.assertEqual(full_plan, plan)
        self.assertEqual(
            full["nodes"][: plan["node_count"]],
            auto["nodes"],
            msg="auto_mask=true 时应忽略 look / strength / preference，基底节点与纯自动方案一致",
        )
        self.assertEqual([node["type"] for node in full["nodes"][-2:]], ["clarity", "split_tone"])
        self.assertEqual(len(full["nodes"]), plan["node_count"] + 2)
        self.assertEqual(full["nodes"][-2]["params"], {"strength": 0.4, "radius": 0.02})
        self.assertEqual(full["nodes"][-1]["params"]["strength"], 0.5)
        self.assertTrue(any("忽略" in warning for warning in full["warnings"]))
        self.assertTrue(any("预设" in warning for warning in full["warnings"]))
        implicit_warning = next(
            warning for warning in full["warnings"] if "忽略" in warning
        )
        for ignored_label in ("预设", "力度", "偏好"):
            self.assertIn(ignored_label, implicit_warning)
        self.assertNotEqual(full["preview"], auto["preview"])
        # auto_plan 额外字段：基底 / 是否黑白 / 来源（当前为启发式）。
        self.assertEqual(plan["base"], "natural")
        self.assertIs(plan["monochrome"], False)
        self.assertEqual(plan["provider"], "heuristic")

    def test_render_clarity_split_tone_and_combo(self) -> None:
        """清晰度 / 冷暖分离分别启用与组合：节点顺序固定 base → clarity → split_tone，效果方向符合预期。"""
        natural = self._render_ok({"session_id": self.session_id, "look": "natural"})
        baseline = natural["result_profile"]

        # 清晰度：节点追加在 natural 基底之后；局部细节能量上升、整体亮度漂移很小。
        clarity_cfg = {"strength": 0.5, "radius": 0.03}
        clarity = self._render_ok(
            {"session_id": self.session_id, "look": "natural", "clarity": clarity_cfg}
        )
        self.assertEqual(
            [node["type"] for node in clarity["nodes"]],
            ["filmic_tone", "vibrance", "soft_glow", "clarity"],
        )
        clarity_node = clarity["nodes"][-1]
        self.assertEqual(clarity_node["params"], {"strength": 0.5, "radius": 0.03})
        self.assertIn("清晰度", clarity_node["display_name"])
        self.assertFalse(clarity_node["has_mask"])
        self.assertNotEqual(clarity["preview"], natural["preview"])
        self.assertGreater(
            clarity["result_profile"]["clarity.detail_energy_fine"],
            baseline["clarity.detail_energy_fine"],
        )
        self.assertGreater(
            clarity["result_profile"]["clarity.detail_energy_coarse"],
            baseline["clarity.detail_energy_coarse"],
        )
        self.assertLess(
            abs(
                clarity["result_profile"]["tone.mean_luminance"]
                - baseline["tone.mean_luminance"]
            ),
            0.01,
            msg="清晰度不应明显改变整体曝光",
        )

        # 冷暖分离：冷阴影方向；阴影冷色占比 / 冷色面积上升。
        split_cfg = {
            "strength": 0.7,
            "shadow_hue": 220.0,
            "shadow_tint": 0.4,
            "highlight_hue": 45.0,
            "highlight_tint": 0.4,
            "balance": 0.0,
        }
        split = self._render_ok(
            {"session_id": self.session_id, "look": "natural", "split_tone": split_cfg}
        )
        self.assertEqual(
            [node["type"] for node in split["nodes"]],
            ["filmic_tone", "vibrance", "soft_glow", "split_tone"],
        )
        split_node = split["nodes"][-1]
        self.assertEqual(split_node["params"], split_cfg)
        self.assertIn("冷暖分离", split_node["display_name"])
        self.assertFalse(split_node["has_mask"])
        self.assertNotEqual(split["preview"], natural["preview"])
        self.assertGreater(
            split["result_profile"]["color.cool_shadow_fraction"],
            baseline["color.cool_shadow_fraction"],
        )
        self.assertGreater(
            split["result_profile"]["color.cool_area_fraction"],
            baseline["color.cool_area_fraction"],
        )

        # 组合：golden + 偏好 + 清晰度 + 冷暖分离；顺序固定为 base → clarity → split_tone。
        combo = self._render_ok({"session_id": self.session_id, **COMBO_CONFIG})
        combo_types = [node["type"] for node in combo["nodes"]]
        self.assertEqual(combo_types[-2:], ["clarity", "split_tone"])
        self.assertIn("golden_hour", combo_types[: len(combo_types) - 2])
        self.assertEqual(combo["nodes"][-2]["params"], clarity_cfg)
        self.assertEqual(combo["nodes"][-1]["params"], split_cfg)
        self.assertFalse(any(node["has_mask"] for node in combo["nodes"]))
        self.assertIsNone(combo["auto_plan"])
        self.assertNotEqual(combo["preview"], clarity["preview"])
        self.assertNotEqual(combo["preview"], split["preview"])
        self.assertNotEqual(combo["preview"], natural["preview"])
        self.assertNotEqual(combo["result_profile"], clarity["result_profile"])
        self.assertNotEqual(combo["result_profile"], split["result_profile"])
        # 组合同时体现两者：局部细节能量更高、冷阴影占比更高。
        self.assertGreater(
            combo["result_profile"]["clarity.detail_energy_fine"],
            baseline["clarity.detail_energy_fine"],
        )
        self.assertGreater(
            combo["result_profile"]["color.cool_shadow_fraction"],
            baseline["color.cool_shadow_fraction"],
        )

    def test_render_invalid_requests(self) -> None:
        """非法 session / 非法参数 / 损坏 JSON → 4xx JSON；不崩溃、不污染会话与临时文件。"""
        session_dir = self.server.temp_dir / self.session_id
        before_entries = self._temp_entries()
        root_before = sorted(path.name for path in self.root.iterdir())
        before_profile = dict(self.session["source_profile"])

        cases: tuple[tuple[str, dict[str, Any] | None, bytes | None, int], ...] = (
            ("未知 session", {"session_id": "0" * 32}, None, 404),
            ("非法 session 形态", {"session_id": "not-a-session"}, None, 404),
            ("缺少 session_id", {}, None, 400),
            ("session_id 非字符串", {"session_id": 123}, None, 400),
            ("未知 look", {"session_id": self.session_id, "look": "no_such_look"}, None, 400),
            ("strength 过大", {"session_id": self.session_id, "strength": 1.6}, None, 400),
            ("strength 过小", {"session_id": self.session_id, "strength": -0.1}, None, 400),
            ("strength 非数值", {"session_id": self.session_id, "strength": "1.0"}, None, 400),
            (
                "preference 未知键",
                {"session_id": self.session_id, "preference": {"bogus": 0.1}},
                None,
                400,
            ),
            (
                "preference 超界",
                {"session_id": self.session_id, "preference": {"saturation": 0.9}},
                None,
                400,
            ),
            (
                "preference 非对象",
                {"session_id": self.session_id, "preference": [0.1]},
                None,
                400,
            ),
            ("auto_mask 非布尔", {"session_id": self.session_id, "auto_mask": "yes"}, None, 400),
            (
                "clarity strength 越界",
                {"session_id": self.session_id, "clarity": {"strength": 2.0}},
                None,
                400,
            ),
            (
                "clarity radius 越界",
                {"session_id": self.session_id, "clarity": {"radius": 0.001}},
                None,
                400,
            ),
            (
                "clarity 未知字段",
                {"session_id": self.session_id, "clarity": {"radius": 0.02, "bogus": 1}},
                None,
                400,
            ),
            ("clarity 非对象", {"session_id": self.session_id, "clarity": "on"}, None, 400),
            (
                "split_tone 色相越界",
                {"session_id": self.session_id, "split_tone": {"shadow_hue": 400}},
                None,
                400,
            ),
            (
                "split_tone balance 越界",
                {"session_id": self.session_id, "split_tone": {"balance": 2.0}},
                None,
                400,
            ),
            ("split_tone 非对象", {"session_id": self.session_id, "split_tone": 1}, None, 400),
            (
                "auto_mask 开启时非法 look",
                {"session_id": self.session_id, "auto_mask": True, "look": "bogus"},
                None,
                400,
            ),
            (
                "auto_mask 开启时非法 strength",
                {"session_id": self.session_id, "auto_mask": True, "strength": 9},
                None,
                400,
            ),
            (
                "auto_mask 开启时非法 preference",
                {"session_id": self.session_id, "auto_mask": True, "preference": {"bogus": 0.1}},
                None,
                400,
            ),
            ("损坏的 JSON", None, b"{not valid json", 400),
            ("JSON 顶层为数组", None, b"[]", 400),
            (
                "JSON NaN 常量",
                None,
                b'{"session_id": "' + self.session_id.encode("utf-8") + b'", "strength": NaN}',
                400,
            ),
        )
        for label, payload, raw, expected in cases:
            with self.subTest(case=label):
                if raw is not None:
                    response = self.client.post_json("/api/render", None, raw=raw)
                else:
                    response = self.client.post_json("/api/render", payload)
                self._assert_json_error(response, expected)
                self.assertFalse(
                    (response.header("Content-Type") or "").lower().startswith("image/")
                )

        # 非法请求没有改动会话、临时目录或原图。
        self.assertEqual(self._temp_entries(), before_entries)
        self.assertEqual([path.name for path in session_dir.iterdir()], ["source.png"])
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), root_before)
        self.assertEqual(self.source_path.read_bytes(), self.source_bytes)
        # 会话仍健康：随后可正常渲染，且源图度量未变。
        healthy = self._render_ok({"session_id": self.session_id})
        self.assertEqual(healthy["source_profile"], before_profile)
        self.assertTrue(healthy["nodes"])

    def test_export_jpeg_png_and_download_metadata(self) -> None:
        """导出 JPEG / PNG：二进制、响应头、可解码、尺寸等于原图、原图字节不变、临时文件清理；非法导出 4xx JSON。"""
        session_dir = self.server.temp_dir / self.session_id
        root_before = sorted(path.name for path in self.root.iterdir())
        source_bgr = cv2.imdecode(np.frombuffer(self.source_bytes, np.uint8), cv2.IMREAD_COLOR)
        self.assertIsNotNone(source_bgr)
        assert source_bgr is not None

        exported: dict[str, np.ndarray] = {}
        for export_format, quality, expected_type, extension, magic in (
            ("jpeg", 90, "image/jpeg", ".jpg", b"\xff\xd8\xff"),
            ("png", None, "image/png", ".png", b"\x89PNG\r\n\x1a\n"),
        ):
            with self.subTest(format=export_format):
                payload: dict[str, Any] = {
                    "session_id": self.session_id,
                    "format": export_format,
                    **COMBO_CONFIG,
                }
                if quality is not None:
                    payload["quality"] = quality
                response = self.client.post_json("/api/export", payload)
                self.assertEqual(response.status, 200, msg=response.body[:400])
                content_type = (response.header("Content-Type") or "").split(";")[0].strip().lower()
                self.assertEqual(content_type, expected_type)
                self.assertEqual(
                    response.header("Content-Disposition"),
                    f'attachment; filename="studio_scene_edited{extension}"',
                )
                self.assertEqual(
                    int(response.header("Content-Length") or "-1"), len(response.body)
                )
                self.assertGreater(len(response.body), 1000)
                self.assertEqual(response.header("Cache-Control"), "no-store")
                self.assertEqual(response.header("X-Content-Type-Options"), "nosniff")
                self.assertEqual(response.header("Referrer-Policy"), "no-referrer")

                decoded = self._decode_image_bytes(response.body, magic=magic)
                self.assertEqual(decoded.dtype, np.uint8)
                self.assertEqual(decoded.shape, (IMAGE_HEIGHT, IMAGE_WIDTH, 3))
                exported[export_format] = decoded

                # 成片确实经过编辑（不是原图拷贝），且不是对源图的原地改写。
                mean_diff = float(
                    np.mean(np.abs(decoded.astype(np.float32) - source_bgr.astype(np.float32)))
                )
                self.assertGreater(mean_diff, 5.0, msg=f"{export_format} 成片与源图差异过小：{mean_diff:.3f}")
                self.assertEqual(self.source_path.read_bytes(), self.source_bytes)
                self.assertEqual(sorted(path.name for path in self.root.iterdir()), root_before)
                # 导出临时文件已删除：会话目录只剩上传的源图。
                self.assertEqual([path.name for path in session_dir.iterdir()], ["source.png"])

        # JPEG 与 PNG 应来自同一次渲染（仅压缩差异）；均值差远小于与源图的差异。
        mean_jpeg_png = float(
            np.mean(np.abs(exported["jpeg"].astype(np.float32) - exported["png"].astype(np.float32)))
        )
        self.assertLess(mean_jpeg_png, 10.0, msg=f"JPEG 与 PNG 成片差异过大：{mean_jpeg_png:.3f}")

        # 含中文 / 空格的原始文件名：展示名保留，但下载文件名回退为安全 ASCII 主名。
        chinese_name = "黄昏 测试.png"
        cn_response = self.client.upload(self.source_bytes, chinese_name, content_type="image/png")
        self.assertEqual(cn_response.status, 201, msg=cn_response.body[:300])
        cn_session = cn_response.json()
        self.addCleanup(self._cleanup_session, cn_session["session_id"])
        self.assertEqual(cn_session["filename"], chinese_name)
        self.assertNotIn("..", cn_session["filename"])
        cn_export = self.client.post_json(
            "/api/export", {"session_id": cn_session["session_id"], "format": "jpeg"}
        )
        self.assertEqual(cn_export.status, 200, msg=cn_export.body[:300])
        disposition = cn_export.header("Content-Disposition")
        self.assertEqual(disposition, 'attachment; filename="studio_photo_edited.jpg"')
        assert disposition is not None
        self.assertTrue(disposition.isascii())
        self.assertNotIn("\r", disposition)
        self.assertNotIn("\n", disposition)
        self.assertEqual(
            (cn_export.header("Content-Type") or "").split(";")[0].strip().lower(), "image/jpeg"
        )
        cn_decoded = self._decode_image_bytes(cn_export.body, magic=b"\xff\xd8\xff")
        self.assertEqual(cn_decoded.shape, (IMAGE_HEIGHT, IMAGE_WIDTH, 3))
        self.assertEqual(self.source_path.read_bytes(), self.source_bytes)

        # 非法导出：格式 / 质量 / session → 4xx JSON（不是图片），不遗留文件。
        before_entries = self._temp_entries()
        invalid_cases: tuple[tuple[str, dict[str, Any], int], ...] = (
            ("未知格式", {"session_id": self.session_id, "format": "gif"}, 400),
            ("format 非字符串", {"session_id": self.session_id, "format": 123}, 400),
            ("format 为 MIME", {"session_id": self.session_id, "format": "image/png"}, 400),
            ("quality 过低", {"session_id": self.session_id, "format": "jpeg", "quality": 79}, 400),
            ("quality 过高", {"session_id": self.session_id, "format": "jpeg", "quality": 101}, 400),
            (
                "quality 非整数",
                {"session_id": self.session_id, "format": "jpeg", "quality": 90.5},
                400,
            ),
            (
                "quality 字符串",
                {"session_id": self.session_id, "format": "jpeg", "quality": "90"},
                400,
            ),
            ("缺少 session_id", {"format": "jpeg"}, 400),
            ("未知 session", {"session_id": "a" * 32, "format": "png"}, 404),
        )
        for label, payload, expected in invalid_cases:
            with self.subTest(case=label):
                response = self.client.post_json("/api/export", payload)
                self._assert_json_error(response, expected)
                self.assertFalse(
                    (response.header("Content-Type") or "").lower().startswith("image/")
                )
                self.assertIsNone(response.header("Content-Disposition"))
        self.assertEqual(self._temp_entries(), before_entries)
        self.assertEqual([path.name for path in session_dir.iterdir()], ["source.png"])
        self.assertTrue((self.server.temp_dir / cn_session["session_id"]).is_dir())
        self.assertEqual(self.source_path.read_bytes(), self.source_bytes)
        self.assertEqual(sorted(path.name for path in self.root.iterdir()), root_before)

    def test_delete_session_and_unknown_ids(self) -> None:
        """DELETE /api/session/<id>：成功 200 并清理临时目录；未知 / 非法 id 404；不影响其他会话。"""
        own = self._upload_ok()
        own_id = own["session_id"]
        self.assertNotEqual(own_id, self.session_id)
        self.addCleanup(self._cleanup_session, own_id)
        own_dir = self.server.temp_dir / own_id
        self.assertTrue(own_dir.is_dir())
        self.assertIn(own_id, self._temp_entries())
        self.assertIn(self.session_id, self._temp_entries())

        response = self.client.delete(f"/api/session/{own_id}")
        self.assertEqual(response.status, 200, msg=response.body[:300])
        payload = response.json()
        self.assertEqual(payload, {"ok": True})
        self.assertFalse(own_dir.exists(), msg="删除会话后临时会话目录仍存在")
        self.assertNotIn(own_id, self._temp_entries())
        self.assertIn(self.session_id, self._temp_entries())
        self.assertGreaterEqual(self.server.session_count(), 1)

        # 已删除会话不能再渲染 / 导出 / 再次删除。
        self._post_and_assert_error("/api/render", {"session_id": own_id}, 404)
        self._post_and_assert_error("/api/export", {"session_id": own_id, "format": "jpeg"}, 404)
        self._assert_json_error(self.client.delete(f"/api/session/{own_id}"), 404)

        # 未知 / 非法 id → 404 JSON，不改变临时目录。
        before = self._temp_entries()
        for bad_id in ("0" * 32, "f" * 32, "not-a-session", "deadbeef"):
            with self.subTest(session_id=bad_id):
                self._assert_json_error(self.client.delete(f"/api/session/{bad_id}"), 404)
        self.assertEqual(self._temp_entries(), before)
        self.assertEqual(self.source_path.read_bytes(), self.source_bytes)

        # 删除一个会话后，其他会话仍可正常渲染 / 导出。
        remaining = self._render_ok({"session_id": self.session_id})
        self.assertEqual((remaining["width"], remaining["height"]), (IMAGE_WIDTH, IMAGE_HEIGHT))
        export_response = self.client.post_json(
            "/api/export", {"session_id": self.session_id, "format": "png"}
        )
        self.assertEqual(export_response.status, 200, msg=export_response.body[:300])
        self.assertEqual(
            self._decode_image_bytes(export_response.body, magic=b"\x89PNG\r\n\x1a\n").shape,
            (IMAGE_HEIGHT, IMAGE_WIDTH, 3),
        )

    def test_public_interface_and_server_close_cleans_up(self) -> None:
        """公开接口 / 仅回环约束；shutdown + server_close + join 不报错并清理临时目录；with 退出不报错。"""
        self.assertEqual(DEFAULT_PORT, 8765)
        self.assertTrue(callable(run_studio))
        self.assertIsInstance(StudioServer, type)
        # 仅允许回环 host：非 loopback 直接拒绝。
        for host in ("0.0.0.0", "192.168.1.10", "example.com"):
            with self.subTest(host=host):
                with self.assertRaises(ValueError):
                    create_studio_server(host=host, port=0)

        server = create_studio_server(host="127.0.0.1", port=0)
        temp_root = server.temp_dir
        thread: threading.Thread | None = None
        try:
            self.assertEqual(server.host, "127.0.0.1")
            self.assertGreater(server.port, 0)
            self.assertEqual(server.url, f"http://127.0.0.1:{server.port}/")
            self.assertRegex(server.token, r"^[A-Za-z0-9_-]{32,}$")
            self.assertNotEqual(server.token, self.token, msg="每个服务器实例应使用独立随机 token")
            self.assertFalse(server.closed)
            self.assertTrue(temp_root.is_dir())
            self.assertNotIn(REPO_ROOT, temp_root.resolve().parents)

            thread = threading.Thread(
                target=server.serve_forever,
                kwargs={"poll_interval": 0.05},
                name="studio-stage10-test-close",
                daemon=True,
            )
            thread.start()
            client = _Client(server.url)
            home = client.get("/")
            self.assertEqual(home.status, 200)
            token_match = TOKEN_PATTERN.search(home.body.decode("utf-8"))
            self.assertIsNotNone(token_match)
            assert token_match is not None
            client.token = token_match.group(1)
            self.assertEqual(client.token, server.token)

            uploaded = client.upload(self.source_bytes, "cleanup.png", content_type="image/png")
            self.assertEqual(uploaded.status, 201, msg=uploaded.body[:300])
            own_id = uploaded.json()["session_id"]
            own_dir = temp_root / own_id
            self.assertTrue(own_dir.is_dir())
            self.assertEqual(server.session_count(), 1)

            # 关闭服务器：shutdown + server_close + join 不报错；幂等；会话与临时根目录被清理。
            server.shutdown()
            server.server_close()
            thread.join(timeout=10.0)
            self.assertFalse(thread.is_alive(), msg="服务线程未在关闭后退出")
            server.shutdown()  # 幂等：再次关闭不报错、不阻塞
            server.server_close()
            self.assertTrue(server.closed)
            self.assertFalse(temp_root.exists(), msg="关闭后临时根目录仍存在")
            self.assertFalse(own_dir.exists(), msg="关闭后会话临时目录仍存在")
            self.assertEqual(server.session_count(), 0)
            # 关闭过程没有改写原图 / 往测试目录写文件。
            self.assertEqual(self.source_path.read_bytes(), self.source_bytes)
            self.assertEqual(sorted(path.name for path in self.root.iterdir()), ["scene.jpg", "scene.png"])
        finally:
            try:
                server.shutdown()
            except Exception:  # pragma: no cover - 兜底清理
                pass
            if not server.closed:
                try:
                    server.server_close()
                except Exception:  # pragma: no cover - 兜底清理
                    pass
            if thread is not None and thread.is_alive():
                thread.join(timeout=5.0)
            if temp_root.exists():  # pragma: no cover - 测试失败时的兜底清理
                shutil.rmtree(temp_root, ignore_errors=True)

        # with 上下文：未启动 serve_forever 也能关闭并清理（shutdown 不阻塞）。
        scoped_root: Path | None = None
        with create_studio_server(host="127.0.0.1", port=0) as scoped:
            scoped_root = scoped.temp_dir
            self.assertTrue(scoped_root.is_dir())
            self.assertFalse(scoped.closed)
        self.assertTrue(scoped.closed)
        assert scoped_root is not None
        self.assertFalse(scoped_root.exists(), msg="with 退出后临时根目录仍存在")

    # ------------------------------------------------------------------
    # Stage 11 硬化新增：预览 / 导出分离、自动方案一致性、契约字段、CLI
    # ------------------------------------------------------------------
    def _start_extra_server(self, **kwargs: Any) -> tuple[StudioServer, threading.Thread, _Client, str]:
        """为单个测试启动独立服务器并返回 ``(server, thread, client, token)``。"""
        server = create_studio_server(host="127.0.0.1", port=0, **kwargs)
        thread = threading.Thread(
            target=server.serve_forever,
            kwargs={"poll_interval": 0.05},
            daemon=True,
        )
        thread.start()
        client = _Client(server.url)
        home = client.get("/")
        if home.status != 200:
            server.close()
            raise AssertionError(f"独立服务器首页不可用：{home.status}")
        match = TOKEN_PATTERN.search(home.body.decode("utf-8"))
        assert match is not None
        client.token = match.group(1)
        return server, thread, client, match.group(1)

    def _stop_extra_server(self, server: StudioServer, thread: threading.Thread) -> None:
        """关闭独立服务器并等待线程退出。"""
        try:
            server.shutdown()
            server.server_close()
        finally:
            thread.join(timeout=10.0)
            if thread.is_alive():
                shutil.rmtree(server.temp_dir, ignore_errors=True)

    def test_preview_downscale_export_full_and_profile_scope(self) -> None:
        """B1：/api/render 从原图缩到 preview_max_side 渲染（不放大）；仅 /api/export 完整分辨率。"""
        server, thread, client, _token = self._start_extra_server(preview_max_side=80)
        try:
            meta = client.get("/api/meta")
            self.assertEqual(meta.status, 200)
            self.assertEqual(meta.json()["limits"]["preview_max_side"], 80)
            uploaded = client.upload(self.source_bytes, "scene.png", content_type="image/png")
            self.assertEqual(uploaded.status, 201, msg=uploaded.body[:300])
            session_id = uploaded.json()["session_id"]
            # 源图预览同样缩小到 80x55（320x220 等比例，长边 80）。
            source_preview = self._decode_preview(uploaded.json()["source_preview"])
            self.assertEqual((source_preview.shape[1], source_preview.shape[0]), (80, 55))
            self.assertEqual(
                (uploaded.json()["width"], uploaded.json()["height"]),
                (IMAGE_WIDTH, IMAGE_HEIGHT),
            )

            rendered = client.post_json("/api/render", {"session_id": session_id})
            self.assertEqual(rendered.status, 200, msg=rendered.body[:400])
            body = rendered.json()
            self.assertEqual(body["result_profile_scope"], "preview")
            self.assertEqual((body["preview_width"], body["preview_height"]), (80, 55))
            self.assertEqual((body["width"], body["height"]), (IMAGE_WIDTH, IMAGE_HEIGHT))
            preview = self._decode_preview(body["preview"])
            self.assertEqual((preview.shape[1], preview.shape[0]), (80, 55))
            self._assert_profile(body["result_profile"], "preview result_profile")

            exported = client.post_json(
                "/api/export", {"session_id": session_id, "format": "png"}
            )
            self.assertEqual(exported.status, 200, msg=exported.body[:300])
            decoded = self._decode_image_bytes(
                exported.body, magic=b"\x89PNG\r\n\x1a\n"
            )
            self.assertEqual(decoded.shape, (IMAGE_HEIGHT, IMAGE_WIDTH, 3))

            # 小图不放大：shared server 的 preview_max_side=1200 下 320x220 预览保持原尺寸（已有断言）。
            # 配置非法值被拒绝。
            for bad in (0, 10, 99999, True, "1200"):
                with self.subTest(preview_max_side=bad):
                    with self.assertRaises(ValueError):
                        create_studio_server(port=0, preview_max_side=bad)  # type: ignore[arg-type]
            for bad in (0, 33, True, "2"):
                with self.subTest(max_concurrent_renders=bad):
                    with self.assertRaises(ValueError):
                        create_studio_server(port=0, max_concurrent_renders=bad)  # type: ignore[arg-type]
        finally:
            self._stop_extra_server(server, thread)

    def test_auto_mask_plan_cached_and_preview_export_consistent(self) -> None:
        """B1：自动方案在完整原图规划一次并缓存；预览用缩小蒙版、导出用完整蒙版，节点 / 摘要一致。"""
        uploaded = self._upload_ok()
        own_id = uploaded["session_id"]
        self.addCleanup(self._cleanup_session, own_id)
        calls: list[tuple[int, int, float]] = []
        original_plan = AutoMaskPlanner.plan

        def counted_plan(planner_self: Any, image: Any, *, strength: float = 1.0) -> Any:
            calls.append((image.width, image.height, float(strength)))
            return original_plan(planner_self, image, strength=strength)

        from unittest import mock

        with mock.patch.object(AutoMaskPlanner, "plan", counted_plan):
            first = self._render_ok(
                {
                    "session_id": own_id,
                    "auto_mask": True,
                    "clarity": {"strength": 0.4, "radius": 0.02},
                },
                expect_auto_plan=True,
            )
            second = self._render_ok(
                {
                    "session_id": own_id,
                    "auto_mask": True,
                    "look": "golden",
                    "strength": 0.5,
                    "preference": {"warmth": 0.2},
                },
                expect_auto_plan=True,
            )
            exported = self.client.post_json(
                "/api/export",
                {
                    "session_id": own_id,
                    "auto_mask": True,
                    "clarity": {"strength": 0.4, "radius": 0.02},
                    "format": "jpeg",
                },
            )
            self.assertEqual(exported.status, 200, msg=exported.body[:300])
        # 无论 preview 渲染两次还是 export 一次，都在完整原图上只规划了一次。
        self.assertEqual(calls, [(IMAGE_WIDTH, IMAGE_HEIGHT, 1.0)])
        self.assertEqual(first["auto_plan"], second["auto_plan"])
        self.assertEqual(
            first["nodes"][: first["auto_plan"]["node_count"]],
            second["nodes"][: second["auto_plan"]["node_count"]],
        )
        self.assertEqual(len(first["nodes"]), first["auto_plan"]["node_count"] + 1)

        # 同一计划在不同 preview_max_side 下（缩小蒙版 vs 完整蒙版）节点 / 摘要一致。
        full_image = load_image(self.source_path)
        config = studio_engine.parse_render_config(
            {
                "session_id": "0" * 32,
                "auto_mask": True,
                "clarity": {"strength": 0.3, "radius": 0.02},
            }
        )
        plan_full = AutoMaskPlanner().plan(full_image)
        small = studio_engine.render_session(
            full_image,
            self.session["source_profile"],
            config,
            auto_plan=plan_full,
            preview_max_side=80,
        )
        large = studio_engine.render_session(
            full_image,
            self.session["source_profile"],
            config,
            auto_plan=plan_full,
            preview_max_side=1200,
        )
        self.assertEqual(small["nodes"], large["nodes"])
        self.assertEqual(small["auto_plan"], large["auto_plan"])
        self.assertEqual(small["warnings"], large["warnings"])
        self.assertEqual((small["preview_width"], small["preview_height"]), (80, 55))
        self.assertEqual((large["preview_width"], large["preview_height"]), (IMAGE_WIDTH, IMAGE_HEIGHT))
        self.assertEqual(small["result_profile_scope"], "preview")

    def test_contract_semantics_look_null_identity_and_unknown_fields(self) -> None:
        """B4：look:null=natural；恒等对象仍添加节点；未知顶层字段 400；profile 允许 null。"""
        natural = self._render_ok({"session_id": self.session_id, "look": "natural"})
        look_null = self._render_ok({"session_id": self.session_id, "look": None})
        self.assertEqual(look_null["nodes"], natural["nodes"])
        self.assertEqual(look_null["preview"], natural["preview"])
        self.assertEqual(look_null["result_profile"], natural["result_profile"])

        # clarity: {} / split_tone: {}（以及 strength=0）仍添加恒等节点，像素不变。
        clarity_identity = self._render_ok(
            {"session_id": self.session_id, "clarity": {}}
        )
        clarity_types = [node["type"] for node in clarity_identity["nodes"]]
        self.assertEqual(clarity_types, ["filmic_tone", "vibrance", "soft_glow", "clarity"])
        clarity_node = clarity_identity["nodes"][-1]
        self.assertEqual(clarity_node["params"], {"strength": 0.0, "radius": 0.02})
        self.assertFalse(clarity_node["has_mask"])
        self.assertEqual(clarity_identity["preview"], natural["preview"])
        self.assertEqual(clarity_identity["result_profile"], natural["result_profile"])

        split_identity = self._render_ok(
            {"session_id": self.session_id, "split_tone": {}}
        )
        self.assertEqual(
            [node["type"] for node in split_identity["nodes"]],
            ["filmic_tone", "vibrance", "soft_glow", "split_tone"],
        )
        self.assertEqual(
            split_identity["nodes"][-1]["params"],
            {
                "strength": 0.0,
                "shadow_hue": 220.0,
                "shadow_tint": 0.35,
                "highlight_hue": 45.0,
                "highlight_tint": 0.35,
                "balance": 0.0,
            },
        )
        self.assertEqual(split_identity["preview"], natural["preview"])
        self.assertEqual(split_identity["result_profile"], natural["result_profile"])
        both_identity = self._render_ok(
            {
                "session_id": self.session_id,
                "clarity": {"strength": 0.0, "radius": 0.02},
                "split_tone": {"strength": 0.0},
            }
        )
        self.assertEqual(
            [node["type"] for node in both_identity["nodes"]][-2:],
            ["clarity", "split_tone"],
        )
        self.assertEqual(both_identity["preview"], natural["preview"])

        # source_profile / result_profile 可含 null：studio 不提供蒙版 → clarity.mask_* 恒为 null。
        for profile_name in ("source_profile", "result_profile"):
            profile = natural[profile_name]
            for key in (
                "clarity.mask_coverage",
                "clarity.mask_detail_energy",
                "clarity.nonmask_detail_energy",
                "clarity.mask_detail_ratio",
            ):
                self.assertIsNone(profile[key], msg=f"{profile_name}[{key}] 应为 null")

        # 未知顶层字段一律 400（避免拼错的 auto_masks / splitTones 被静默忽略）。
        for label, payload in (
            ("render 未知字段", {"session_id": self.session_id, "bogus": 1}),
            ("render 拼错字段", {"session_id": self.session_id, "auto_masks": True}),
            ("render 带 format", {"session_id": self.session_id, "format": "jpeg"}),
            ("render 带 quality", {"session_id": self.session_id, "quality": 90}),
        ):
            with self.subTest(case=label):
                self._post_and_assert_error(
                    "/api/render", payload, 400, code="invalid_parameters"
                )
        self._post_and_assert_error(
            "/api/export",
            {"session_id": self.session_id, "format": "jpeg", "bogus": 1},
            400,
            code="invalid_parameters",
        )

        # 常量交叉一致性：engine 范围 / 默认值与真实效果类 & Agent catalog 一致。
        from dataclasses import fields as dataclass_fields

        from ai_photography.agent.catalog import operation_catalog

        clarity_cls = studio_engine.load_clarity_effect()
        split_cls = studio_engine.load_split_tone_effect()
        assert clarity_cls is not None and split_cls is not None
        catalog = {spec.type_name: spec for spec in operation_catalog()}
        for name, cls, ranges in (
            ("clarity", clarity_cls, studio_engine.CLARITY_RANGES),
            ("split_tone", split_cls, studio_engine.SPLIT_TONE_RANGES),
        ):
            with self.subTest(effect=name):
                defaults = {
                    item.name: item.default for item in dataclass_fields(cls)
                }
                params_schema = catalog[name].params_schema
                self.assertEqual(set(ranges), set(params_schema["properties"]))
                for key, (minimum, maximum) in ranges.items():
                    schema = params_schema["properties"][key]
                    self.assertEqual(schema["minimum"], minimum)
                    self.assertEqual(schema["maximum"], maximum)
                    self.assertEqual(schema["default"], defaults[key])
                # 范围外 / 非数值构造被效果自身校验拒绝。
                for key, (minimum, maximum) in ranges.items():
                    with self.assertRaises(Exception):
                        cls(**{**defaults, key: maximum + 1.0})
                    with self.assertRaises(Exception):
                        cls(**{**defaults, key: minimum - 1.0})

    def test_auto_mask_monochrome_split_tone_warning(self) -> None:
        """黑白图 + auto_mask + 显式 split_tone：非阻塞 warning，不改默认值 / 行为。"""
        base = generate_sample_image(width=160, height=120)
        luma = (
            0.2126 * base.pixels[..., 0]
            + 0.7152 * base.pixels[..., 1]
            + 0.0722 * base.pixels[..., 2]
        )
        gray = np.repeat(luma[..., None], 3, axis=2).astype(np.float32)
        ok, encoded = cv2.imencode(
            ".png", np.rint(np.clip(gray[..., ::-1], 0.0, 1.0) * 255.0).astype(np.uint8)
        )
        self.assertTrue(ok)
        uploaded = self._upload_ok(encoded.tobytes(), "gray.png", content_type="image/png")
        own_id = uploaded["session_id"]
        self.addCleanup(self._cleanup_session, own_id)
        self.assertIs(uploaded["source_profile"]["color.monochrome"], True)
        self.assertIsNone(uploaded["source_profile"]["color.dominant_hue_degrees"])
        self.assertIsNone(uploaded["source_profile"]["color.warm_cool_area_ratio"])

        body = self._render_ok(
            {
                "session_id": own_id,
                "auto_mask": True,
                "split_tone": {"strength": 0.4},
            },
            expect_auto_plan=True,
            expected_size=(160, 120),
            compare_shared_source=False,
        )
        self.assertIs(body["auto_plan"]["monochrome"], True)
        self.assertEqual(body["auto_plan"]["base"], "monochrome")
        self.assertTrue(
            any("黑白" in warning and "冷暖分离" in warning for warning in body["warnings"]),
            msg=f"缺少黑白 + 冷暖分离非阻塞提示：{body['warnings']}",
        )
        self.assertEqual([node["type"] for node in body["nodes"]][-1], "split_tone")
        # 仍可正常导出（非阻塞）。
        export = self.client.post_json(
            "/api/export",
            {"session_id": own_id, "auto_mask": True, "split_tone": {"strength": 0.4}, "format": "png"},
        )
        self.assertEqual(export.status, 200, msg=export.body[:300])
        decoded = self._decode_image_bytes(export.body, magic=b"\x89PNG\r\n\x1a\n")
        self.assertEqual(decoded.shape, (120, 160, 3))

    def test_export_parameters_and_alpha_handling(self) -> None:
        """B4：format 大小写 / PNG 也校验 quality / 默认质量 / include_profile 忽略；alpha JPEG→400、PNG 保留。"""
        # format 忽略大小写；PNG 也要求 quality 在 80–100 整数范围（即使仅 JPEG 生效）。
        upper_png = self.client.post_json(
            "/api/export",
            {
                "session_id": self.session_id,
                "format": "PNG",
                "quality": 80,
                "include_profile": False,
            },
        )
        self.assertEqual(upper_png.status, 200, msg=upper_png.body[:300])
        self.assertEqual(
            (upper_png.header("Content-Type") or "").split(";")[0].strip().lower(),
            "image/png",
        )
        self.assertEqual(
            self._decode_image_bytes(upper_png.body, magic=b"\x89PNG\r\n\x1a\n").shape,
            (IMAGE_HEIGHT, IMAGE_WIDTH, 3),
        )
        invalid_png_quality = self.client.post_json(
            "/api/export",
            {"session_id": self.session_id, "format": "png", "quality": 79},
        )
        self._assert_json_error(invalid_png_quality, 400, code="invalid_parameters")
        default_export = self.client.post_json(
            "/api/export", {"session_id": self.session_id}
        )
        self.assertEqual(default_export.status, 200, msg=default_export.body[:300])
        self.assertEqual(
            (default_export.header("Content-Type") or "").split(";")[0].strip().lower(),
            "image/jpeg",
        )
        self.assertEqual(
            default_export.header("Content-Disposition"),
            'attachment; filename="studio_scene_edited.jpg"',
        )

        # 带透明通道 PNG：render warning；JPEG 导出 400 alpha_not_supported；PNG 保留 alpha。
        base = generate_sample_image(width=96, height=64)
        bgra = np.zeros((64, 96, 4), dtype=np.uint8)
        bgra[..., :3] = np.rint(np.clip(base.pixels[..., ::-1], 0.0, 1.0) * 255.0).astype(np.uint8)
        bgra[..., 3] = 128
        ok, encoded = cv2.imencode(".png", bgra)
        self.assertTrue(ok)
        uploaded = self._upload_ok(encoded.tobytes(), "alpha.png", content_type="image/png")
        own_id = uploaded["session_id"]
        self.addCleanup(self._cleanup_session, own_id)
        rendered = self._render_ok(
            {"session_id": own_id},
            expected_size=(96, 64),
            compare_shared_source=False,
        )
        self.assertTrue(any("透明" in warning for warning in rendered["warnings"]))
        jpeg = self.client.post_json(
            "/api/export", {"session_id": own_id, "format": "jpeg"}
        )
        self._assert_json_error(jpeg, 400, code="alpha_not_supported")
        png = self.client.post_json(
            "/api/export", {"session_id": own_id, "format": "png"}
        )
        self.assertEqual(png.status, 200, msg=png.body[:300])
        decoded = self._decode_image_bytes(png.body, magic=b"\x89PNG\r\n\x1a\n")
        self.assertEqual(decoded.shape, (64, 96, 4))

    def test_main_studio_cli_help_and_port_validation(self) -> None:
        """B4.11：main.py studio --help 说明 --port 0；非法端口返回 1 且无 traceback。"""
        import main as main_module

        stdout = io.StringIO()
        with contextlib.redirect_stdout(stdout):
            with self.assertRaises(SystemExit) as raised:
                main_module.main(["studio", "--help"])
        self.assertEqual(raised.exception.code, 0)
        help_text = stdout.getvalue()
        self.assertIn("--port", help_text)
        self.assertIn("0", help_text)
        self.assertIn("自动选择空闲端口", help_text)
        self.assertIn("127.0.0.1", help_text)
        self.assertNotIn("--host", help_text)
        # docstring 不再写“蒙版计划”，而是“自动蒙版方案摘要”。
        self.assertIn("自动蒙版方案摘要", main_module.__doc__ or "")
        self.assertNotIn("蒙版计划", main_module.__doc__ or "")

        for bad_port in ("-1", "70000"):
            with self.subTest(port=bad_port):
                stderr = io.StringIO()
                stdout = io.StringIO()
                with contextlib.redirect_stderr(stderr), contextlib.redirect_stdout(stdout):
                    code = main_module.main(["studio", "--port", bad_port])
                self.assertEqual(code, 1)
                output = stderr.getvalue() + stdout.getvalue()
                self.assertNotIn("Traceback", output)


if __name__ == "__main__":
    unittest.main()
