"""面向买家的本地 Studio 一键启动：本机绑定、端口回退、就绪后打开浏览器。"""

from __future__ import annotations

import argparse
import socket
import sys
import threading
import time
import webbrowser
from pathlib import Path
from urllib.error import URLError
from urllib.request import urlopen

from .errors import StudioError
from .server import create_server, format_startup_message
from .state import StudioState

DEFAULT_HOST = "127.0.0.1"
DEFAULT_PORT = 8765
_READY_TIMEOUT_SECONDS = 15.0
_READY_POLL_SECONDS = 0.05


def default_runtime_root() -> Path:
    """返回 Studio 可写工作目录：冻结包使用 exe 旁目录，源码运行使用当前目录。"""
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent / "WriteCould-Studio-data"
    return Path.cwd()


def port_is_available(host: str, port: int) -> bool:
    """检查 ``host:port`` 当前是否可以绑定。

    Args:
        host: 绑定地址。
        port: 端口号；``0`` 表示由系统分配，视为可用。

    Returns:
        可以绑定则为 True。
    """
    if port == 0:
        return True
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind((host, port))
    except OSError:
        return False
    finally:
        probe.close()
    return True


def choose_listen_port(host: str, preferred: int, *, auto_fallback: bool) -> int:
    """选择监听端口；首选端口被占用且允许回退时改为系统分配的空闲端口。

    Args:
        host: 绑定地址。
        preferred: 首选端口，``0`` 表示直接让系统分配。
        auto_fallback: 首选端口被占用时是否回退。

    Returns:
        可用于后续 ``create_server`` 的端口号。

    Raises:
        ValueError: 端口超出范围。
        OSError: 端口被占用且不允许回退。
    """
    if isinstance(preferred, bool) or not isinstance(preferred, int) or not 0 <= preferred <= 65535:
        raise ValueError("port 必须在 0-65535 之间。")
    if preferred == 0 or port_is_available(host, preferred):
        return preferred
    if not auto_fallback:
        raise OSError(f"端口 {preferred} 已被占用。")
    probe = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        probe.bind((host, 0))
        assigned = int(probe.getsockname()[1])
    finally:
        probe.close()
    return assigned


def studio_url(host: str, port: int) -> str:
    """生成本机访问 URL。"""
    display_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
    return f"http://{display_host}:{port}/"


def wait_until_ready(url: str, *, timeout: float = _READY_TIMEOUT_SECONDS) -> None:
    """轮询直到 Studio 首页可访问。

    Args:
        url: 启动后的访问地址。
        timeout: 最长等待秒数。

    Raises:
        StudioError: 超时仍无法访问。
    """
    deadline = time.monotonic() + timeout
    last_error = "尚未开始探测"
    while time.monotonic() < deadline:
        try:
            with urlopen(url, timeout=0.5) as response:
                if 200 <= int(response.status) < 500:
                    return
                last_error = f"HTTP {response.status}"
        except (URLError, TimeoutError, OSError) as exc:
            last_error = str(exc)
        time.sleep(_READY_POLL_SECONDS)
    raise StudioError(f"本地调色台在 {timeout:.1f} 秒内未能就绪：{last_error}")


def open_studio_browser(url: str) -> bool:
    """用系统默认浏览器打开 Studio；失败时返回 False，不中断服务。"""
    try:
        return bool(webbrowser.open(url, new=2, autoraise=True))
    except Exception:
        return False


def _runtime_paths(
    *,
    dataset_dir: str | None,
    store_dir: str | None,
    export_dir: str | None,
) -> dict[str, str | None]:
    root = default_runtime_root()
    if getattr(sys, "frozen", False):
        return {
            "dataset_dir": dataset_dir or str(root / "studio_training"),
            "store_dir": store_dir or str(root / "studio_projects"),
            "export_dir": export_dir or str(root / "studio_exports"),
        }
    return {
        "dataset_dir": dataset_dir or "build/studio_training",
        "store_dir": store_dir or "build/studio_projects",
        "export_dir": export_dir,
    }


def launch_studio(
    image: str | None = None,
    *,
    host: str = DEFAULT_HOST,
    port: int = DEFAULT_PORT,
    auto_port: bool = True,
    open_browser: bool = True,
    dataset_dir: str | None = None,
    store_dir: str | None = None,
    export_dir: str | None = None,
    calibration_path: str | None = None,
    smoke_test: bool = False,
    stop_event: threading.Event | None = None,
) -> int:
    """启动本地 Studio，必要时更换端口，并在服务就绪后打开浏览器。

    Args:
        image: 可选的启动预加载图片路径。
        host: 绑定地址，一键启动默认 ``127.0.0.1``。
        port: 首选端口，默认 8765。
        auto_port: 首选端口被占用时是否改用空闲端口。
        open_browser: 服务就绪后是否打开默认浏览器。
        dataset_dir: A/B 训练样本目录。
        store_dir: 工程存储目录。
        export_dir: 成片导出目录。
        calibration_path: 可选校准 JSON。
        smoke_test: 为 True 时在首页可访问后立即关闭，供打包冒烟测试。

    Returns:
        进程退出码，成功为 0。
    """
    if host != DEFAULT_HOST and not smoke_test:
        print(f"提示：一键启动默认仅本机访问；当前绑定 {host}。")
    listen_port = choose_listen_port(host, port, auto_fallback=auto_port)
    if listen_port != port and port != 0:
        print(f"端口 {port} 已被占用，已改用空闲端口 {listen_port}。")
    paths = _runtime_paths(
        dataset_dir=dataset_dir,
        store_dir=store_dir,
        export_dir=export_dir,
    )
    state = StudioState(
        dataset_dir=str(paths["dataset_dir"]),
        store_dir=str(paths["store_dir"]),
        export_dir=paths["export_dir"],
        initial_image=image,
        calibration_path=calibration_path,
    )
    server = create_server(host, listen_port, state=state)
    bound_host, bound_port = str(server.server_address[0]), int(server.server_address[1])
    url = studio_url(bound_host, bound_port)
    print(format_startup_message(host, bound_port))
    print(f"工作目录：数据集 {state.dataset_dir}；工程 {state.store_dir}；导出 {state.export_dir}")
    thread = threading.Thread(target=server.serve_forever, name="writecould-studio", daemon=True)
    thread.start()
    try:
        wait_until_ready(url)
        if smoke_test:
            print(f"冒烟测试通过：{url}")
            return 0
        if open_browser:
            opened = open_studio_browser(url)
            if opened:
                print(f"已在默认浏览器中打开：{url}")
            else:
                print(f"未能自动打开浏览器，请手动访问：{url}")
        print("关闭本窗口或按 Ctrl+C 即可停止调色台。")
        while thread.is_alive():
            if stop_event is not None and stop_event.is_set():
                print("已停止本地调色台。")
                break
            thread.join(timeout=0.5)
    except KeyboardInterrupt:
        print("\n已停止本地调色台。")
    finally:
        server.shutdown()
        server.server_close()
        state.close()
        thread.join(timeout=3)
    return 0


def build_launcher_parser() -> argparse.ArgumentParser:
    """构造一键启动命令行参数。"""
    parser = argparse.ArgumentParser(
        prog="WriteCould Studio",
        description="启动本地 WriteCould Studio 调色台（默认仅本机 127.0.0.1）",
    )
    parser.add_argument("image", nargs="?", default=None, help="可选：启动时加载的本地图片路径")
    parser.add_argument("--host", default=DEFAULT_HOST, help="绑定地址，默认 127.0.0.1")
    parser.add_argument("--port", type=int, default=DEFAULT_PORT, help="首选端口，默认 8765")
    parser.add_argument(
        "--no-auto-port",
        action="store_true",
        help="首选端口被占用时直接失败，不自动更换端口",
    )
    parser.add_argument(
        "--no-browser",
        action="store_true",
        help="启动后不自动打开浏览器",
    )
    parser.add_argument("--dataset-dir", default=None, help="A/B 训练样本输出目录")
    parser.add_argument("--store", default=None, help="本地工程存储目录")
    parser.add_argument("--export-dir", default=None, help="成片导出目录")
    parser.add_argument("--calibration", default=None, help="可选：本地子风格校准 JSON")
    parser.add_argument(
        "--smoke-test",
        action="store_true",
        help="启动后探测首页并立即退出，供打包验证",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    """一键启动入口。"""
    parser = build_launcher_parser()
    args = parser.parse_args(argv)
    try:
        return launch_studio(
            args.image,
            host=args.host,
            port=args.port,
            auto_port=not args.no_auto_port,
            open_browser=not args.no_browser and not args.smoke_test,
            dataset_dir=args.dataset_dir,
            store_dir=args.store,
            export_dir=args.export_dir,
            calibration_path=args.calibration,
            smoke_test=args.smoke_test,
        )
    except (StudioError, OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
