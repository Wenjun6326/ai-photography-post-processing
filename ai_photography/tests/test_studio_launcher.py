"""Studio 一键启动：端口回退、就绪探测与干净关闭。"""

from __future__ import annotations

import socket
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock
from urllib.request import urlopen

from ai_photography.studio.launcher import (
    choose_listen_port,
    launch_studio,
    main as launcher_main,
    port_is_available,
    studio_url,
    wait_until_ready,
)
from ai_photography.studio.server import create_server, studio_static_dir
from ai_photography.studio.state import StudioState


class StudioLauncherTests(unittest.TestCase):
    def setUp(self) -> None:
        self._temporary = tempfile.TemporaryDirectory()
        self.root = Path(self._temporary.name)
        self.addCleanup(self._temporary.cleanup)

    def test_static_dir_points_to_existing_studio_assets(self) -> None:
        static_dir = studio_static_dir()
        self.assertTrue((static_dir / "index.html").is_file())
        self.assertTrue((static_dir / "app.js").is_file())
        self.assertTrue((static_dir / "style.css").is_file())

    def test_choose_listen_port_falls_back_when_preferred_port_is_busy(self) -> None:
        holder = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        holder.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        holder.bind(("127.0.0.1", 0))
        holder.listen(1)
        busy_port = int(holder.getsockname()[1])
        self.addCleanup(holder.close)
        self.assertFalse(port_is_available("127.0.0.1", busy_port))
        chosen = choose_listen_port("127.0.0.1", busy_port, auto_fallback=True)
        self.assertNotEqual(chosen, busy_port)
        self.assertTrue(port_is_available("127.0.0.1", chosen) or chosen != busy_port)
        with self.assertRaises(OSError):
            choose_listen_port("127.0.0.1", busy_port, auto_fallback=False)

    def test_launch_studio_smoke_test_serves_index_and_shuts_down(self) -> None:
        dataset_dir = self.root / "training"
        store_dir = self.root / "store"
        export_dir = self.root / "exports"
        opened: list[str] = []

        def fake_open(url: str, new: int = 0, autoraise: bool = True) -> bool:
            opened.append(url)
            return True

        with mock.patch("ai_photography.studio.launcher.webbrowser.open", side_effect=fake_open):
            exit_code = launch_studio(
                host="127.0.0.1",
                port=0,
                auto_port=True,
                open_browser=True,
                dataset_dir=str(dataset_dir),
                store_dir=str(store_dir),
                export_dir=str(export_dir),
                smoke_test=True,
            )
        self.assertEqual(exit_code, 0)
        self.assertEqual(opened, [])

    def test_launch_studio_opens_browser_after_ready_and_stops_cleanly(self) -> None:
        dataset_dir = self.root / "training"
        store_dir = self.root / "store"
        export_dir = self.root / "exports"
        stop_event = threading.Event()
        opened: list[str] = []

        def fake_open(url: str, new: int = 0, autoraise: bool = True) -> bool:
            opened.append(url)
            stop_event.set()
            return True

        with mock.patch("ai_photography.studio.launcher.webbrowser.open", side_effect=fake_open):
            exit_code = launch_studio(
                host="127.0.0.1",
                port=0,
                auto_port=True,
                open_browser=True,
                dataset_dir=str(dataset_dir),
                store_dir=str(store_dir),
                export_dir=str(export_dir),
                smoke_test=False,
                stop_event=stop_event,
            )
        self.assertEqual(exit_code, 0)
        self.assertEqual(len(opened), 1)
        self.assertTrue(opened[0].startswith("http://127.0.0.1:"))

    def test_wait_until_ready_succeeds_against_live_server(self) -> None:
        state = StudioState(
            dataset_dir=self.root / "training",
            store_dir=self.root / "store",
            export_dir=self.root / "exports",
        )
        server = create_server("127.0.0.1", 0, state=state)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        port = int(server.server_address[1])
        url = studio_url("127.0.0.1", port)
        try:
            wait_until_ready(url, timeout=5)
            with urlopen(url, timeout=2) as response:
                self.assertEqual(response.status, 200)
                body = response.read().decode("utf-8")
            self.assertIn("html", body.lower())
        finally:
            server.shutdown()
            server.server_close()
            state.close()
            thread.join(timeout=3)

    def test_launcher_cli_smoke_test(self) -> None:
        code = launcher_main(
            [
                "--port",
                "0",
                "--no-browser",
                "--smoke-test",
                "--dataset-dir",
                str(self.root / "training"),
                "--store",
                str(self.root / "store"),
                "--export-dir",
                str(self.root / "exports"),
            ]
        )
        self.assertEqual(code, 0)
