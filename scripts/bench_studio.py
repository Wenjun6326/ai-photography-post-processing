"""Stage 12 Studio 交互预览基准：全尺寸渲染 vs 1024 代理预览 vs 低分辨率快速预览。

用法::

    python scripts/bench_studio.py
    python scripts/bench_studio.py --size 6000x4000 --runs 3 --json build/bench.json
    python scripts/bench_studio.py --image path/to/photo.jpg --skip-full

默认生成 4000x3000 合成图（不入库），测量 7 节点 golden + clarity + split
在「全尺寸渲染 / 1024 代理 / 320 快速预览」下的真实耗时。基准只用于性能记录，
测试不做时间断言。
"""
from __future__ import annotations

import argparse
import json
import os
import platform
import statistics
import sys
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from ai_photography.core.image import ImageData, load_image, save_image
from ai_photography.studio.state import FAST_PREVIEW_MAX_EDGE, StudioState


def _synthetic_image(width: int, height: int) -> ImageData:
    yy, xx = np.mgrid[0:height, 0:width].astype(np.float32)
    red = (0.25 + 0.45 * xx / width + 0.08 * np.sin(yy / 200.0)).clip(0.0, 1.0)
    green = (0.35 + 0.35 * yy / height + 0.08 * np.sin(xx / 150.0)).clip(0.0, 1.0)
    blue = (0.55 + 0.25 * np.cos((xx + yy) / 600.0)).clip(0.0, 1.0)
    return ImageData(pixels=np.stack([red, green, blue], axis=-1).astype(np.float32))


@dataclass
class Timing:
    name: str
    median_ms: float
    min_ms: float
    max_ms: float
    runs: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "median_ms": round(self.median_ms, 2),
            "min_ms": round(self.min_ms, 2),
            "max_ms": round(self.max_ms, 2),
            "runs": self.runs,
        }


def _measure(name: str, action: Callable[[], Any], runs: int) -> Timing:
    samples: list[float] = []
    for _ in range(max(1, runs)):
        start = time.perf_counter()
        action()
        samples.append((time.perf_counter() - start) * 1000.0)
    return Timing(name, statistics.median(samples), min(samples), max(samples), len(samples))


def _measure_varying(
    name: str, action: Callable[[int], Any], runs: int
) -> Timing:
    """每次用不同参数触发真实重算（避免同一参数连续命中缓存）。"""
    samples: list[float] = []
    for index in range(max(1, runs)):
        start = time.perf_counter()
        action(index)
        samples.append((time.perf_counter() - start) * 1000.0)
    return Timing(name, statistics.median(samples), min(samples), max(samples), len(samples))


def _setup_state(source: Path, work: Path, export_dir: Path) -> tuple[StudioState, str, str, str]:
    state = StudioState(
        dataset_dir=work / "dataset",
        store_dir=work / "store",
        export_dir=export_dir,
        initial_image=source,
    )
    applied = state.apply_style({"kind": "look", "look": "golden", "strength": 1.0})
    nodes = applied["state"]["nodes"]
    filmic = next(node for node in nodes if node["type"] == "filmic_tone")
    clarity = state.add_node({"type": "clarity", "params": {"amount": 0.5}})
    split = state.add_node(
        {"type": "split_tone", "params": {"shadow_strength": 0.2, "highlight_strength": 0.2}}
    )
    return state, clarity["node_id"], split["node_id"], filmic["id"]


def _warm(state: StudioState, clarity_id: str, split_id: str) -> None:
    state.preview_node({"node_id": split_id, "params": {"shadow_strength": 0.2, "highlight_strength": 0.2}})
    state.preview_node(
        {"node_id": split_id, "params": {"shadow_strength": 0.2, "highlight_strength": 0.2}, "fast": True}
    )
    state.preview_node({"node_id": clarity_id, "params": {"amount": 0.5}})
    state.preview_node({"node_id": clarity_id, "params": {"amount": 0.5}, "fast": True})


def run_benchmark(
    *,
    image: Path | None,
    width: int,
    height: int,
    runs: int,
    full_runs: int,
    skip_full: bool,
) -> dict[str, Any]:
    with tempfile.TemporaryDirectory(prefix="studio_bench_") as tmp:
        root = Path(tmp)
        if image is None:
            source = root / "synthetic.jpg"
            save_image(_synthetic_image(width, height), source, quality=95)
        else:
            source = image.resolve()
            loaded = load_image(source)
            width, height = loaded.width, loaded.height
        state, clarity_id, split_id, filmic_id = _setup_state(source, root / "work", root / "exports")
        try:
            _warm(state, clarity_id, split_id)
            timings: list[Timing] = []

            def fast(key: str, make_params: Callable[[int], dict[str, float]]) -> Callable[[int], Any]:
                return lambda index: state.preview_node(
                    {"node_id": key, "params": make_params(index), "fast": True}
                )

            def normal(
                key: str, make_params: Callable[[int], dict[str, float]]
            ) -> Callable[[int], Any]:
                return lambda index: state.preview_node(
                    {"node_id": key, "params": make_params(index)}
                )

            def fast_split_params(index: int) -> dict[str, float]:
                return {"shadow_strength": 0.30 + 0.01 * index, "highlight_strength": 0.2}

            def fast_clarity_params(index: int) -> dict[str, float]:
                return {"amount": 0.80 + 0.02 * index}

            def fast_filmic_params(index: int) -> dict[str, float]:
                return {"contrast": 0.25 + 0.01 * index}

            def normal_split_params(index: int) -> dict[str, float]:
                return {"shadow_strength": 0.35 + 0.01 * index, "highlight_strength": 0.2}

            def normal_clarity_params(index: int) -> dict[str, float]:
                return {"amount": 0.80 + 0.02 * index}

            timings.append(
                _measure_varying(
                    "fast_preview_split_last", fast(split_id, fast_split_params), runs
                )
            )
            timings.append(
                _measure_varying(
                    "fast_preview_clarity_then_split",
                    fast(clarity_id, fast_clarity_params),
                    runs,
                )
            )
            timings.append(
                _measure_varying(
                    "fast_preview_first_node",
                    fast(filmic_id, fast_filmic_params),
                    runs,
                )
            )
            timings.append(
                _measure_varying(
                    "normal_preview_split_last",
                    normal(split_id, normal_split_params),
                    runs,
                )
            )
            timings.append(
                _measure_varying(
                    "normal_preview_clarity_then_split",
                    normal(clarity_id, normal_clarity_params),
                    runs,
                )
            )
            timings.append(
                _measure_varying(
                    "commit_clarity",
                    lambda index: state.commit_node(
                        {"node_id": clarity_id, "params": {"amount": 0.70 + 0.03 * index}}
                    ),
                    runs,
                )
            )
            timings.append(_measure("snapshot_full_state", state.snapshot, max(1, runs - 1)))
            if runs > 1:
                fixed_split = fast_split_params(0)
                state.preview_node({"node_id": split_id, "params": fixed_split, "fast": True})
                timings.append(
                    _measure(
                        "fast_preview_same_state_cache_hit",
                        lambda: state.preview_node(
                            {"node_id": split_id, "params": fixed_split, "fast": True}
                        ),
                        runs,
                    )
                )
            full_ms: float | None = None
            if not skip_full:
                full = _measure("full_resolution_render", state.session.render_full, full_runs)
                full_ms = full.median_ms
                timings.append(full)
            fast_split_ms = next(t.median_ms for t in timings if t.name == "fast_preview_split_last")
            fast_clarity_ms = next(
                t.median_ms for t in timings if t.name == "fast_preview_clarity_then_split"
            )
            normal_split_ms = next(t.median_ms for t in timings if t.name == "normal_preview_split_last")
            normal_clarity_ms = next(
                t.median_ms for t in timings if t.name == "normal_preview_clarity_then_split"
            )
            result: dict[str, Any] = {
                "environment": {
                    "python": sys.version.split()[0],
                    "platform": platform.platform(),
                    "cpu_count": os.cpu_count(),
                    "source": str(image) if image is not None else f"synthetic {width}x{height}",
                    "fast_preview_max_edge": FAST_PREVIEW_MAX_EDGE,
                    "runs": runs,
                    "full_runs": full_runs,
                },
                "timings": [t.to_dict() for t in timings],
                "speedups": {
                    "full_vs_fast_split": round(full_ms / fast_split_ms, 1) if full_ms else None,
                    "full_vs_fast_clarity": round(full_ms / fast_clarity_ms, 1) if full_ms else None,
                    "normal1024_vs_fast_split": round(normal_split_ms / fast_split_ms, 1),
                    "normal1024_vs_fast_clarity": round(normal_clarity_ms / fast_clarity_ms, 1),
                },
                "notes": [
                    "fast_preview_* 每次使用不同参数（真实重算改变的后缀节点），不是同参数缓存命中。",
                    "fast_preview_same_state_cache_hit 才代表同参数重复请求的纯缓存命中。",
                    "全尺寸渲染为 naive 全分辨率基线；导出耗时与此相当或更高。",
                ],
            }
            return result
        finally:
            state.close()


def _print_table(result: dict[str, Any]) -> None:
    print("Studio benchmark")
    env = result["environment"]
    print(f"  source: {env['source']} | cpu_count: {env['cpu_count']} | python: {env['python']}")
    print(f"  fast preview edge: {env['fast_preview_max_edge']}px | runs: {env['runs']} (full: {env['full_runs']})")
    for item in result["timings"]:
        print(f"  {item['name']:34s} median {item['median_ms']:9.2f} ms  [{item['min_ms']:.2f} .. {item['max_ms']:.2f}]")
    print("Speedups:")
    for key, value in result["speedups"].items():
        print(f"  {key:34s} {value if value is None else f'{value}x'}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Stage 12 Studio preview benchmark")
    parser.add_argument("--image", type=Path, default=None, help="可选：用本地照片（只读；不入库）；默认生成合成图")
    parser.add_argument("--size", default="4000x3000", help="合成图尺寸 WxH，默认 4000x3000")
    parser.add_argument("--runs", type=int, default=3, help="交互预览 / commit 重复次数，默认 3")
    parser.add_argument("--full-runs", type=int, default=1, help="全尺寸渲染重复次数，默认 1")
    parser.add_argument("--skip-full", action="store_true", help="跳过慢的全尺寸渲染基线")
    parser.add_argument("--json", type=Path, default=None, help="可选：把结果 JSON 写到文件")
    args = parser.parse_args(argv)
    try:
        width_text, height_text = args.size.lower().split("x", 1)
        width, height = int(width_text), int(height_text)
    except ValueError:
        parser.error("--size 必须形如 4000x3000")
    if width < 64 or height < 64:
        parser.error("--size 至少 64x64")
    if args.image is not None and not args.image.is_file():
        parser.error(f"图片不存在：{args.image}")
    result = run_benchmark(
        image=args.image,
        width=width,
        height=height,
        runs=max(1, args.runs),
        full_runs=max(1, args.full_runs),
        skip_full=args.skip_full,
    )
    _print_table(result)
    if args.json is not None:
        args.json.parent.mkdir(parents=True, exist_ok=True)
        args.json.write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"JSON: {args.json}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
