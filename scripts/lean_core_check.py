"""可复现的 lean-core 检查（grokbot-main）：复制工作树、删除可选切片、验证核心仍可运行。

用法（在任意目录）::

    python scripts/lean_core_check.py [--keep] [--full-tests]

脚本只写入仓库 ``build/lean-core-check/``（运行副本 + latest-report.txt /
latest-result.json），不会改动原工作树。默认清理临时副本；``--keep`` 保留以便排查。
退出码：0 全部检查通过；1 有失败项。
"""

from __future__ import annotations

import argparse
import ast
import hashlib
import json
import os
import re
import shutil
import statistics
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
BUILD_DIR = REPO_ROOT / "build" / "lean-core-check"

OPTIONAL_SLICES = (
    "ai_photography/substyles",
    "ai_photography/agent",
    "ai_photography/storage",
    "ai_photography/training",
    "ai_photography/auto",
    "ai_photography/studio",
    "ai_photography/masks/heuristic.py",
    "ai_photography/masks/directory.py",
)
REMOVED_PACKAGES = ("substyles", "agent", "storage", "training", "auto", "studio")
REMOVED_SUBMODULES = ("masks.heuristic", "masks.directory")
ALWAYS_CORE_TESTS = {"test_stage12_lean_imports.py"}
EXPECTED_VERSION = "0.12.1"
CORE_COMMANDS = ("edit", "demo", "analyze", "looks", "style")
FULL_COMMANDS = ("edit", "demo", "analyze", "tools", "looks", "style", "auto", "substyle", "studio")
OPTIONAL_COMMANDS = ("tools", "auto", "substyle", "studio")

EDITOR_SMOKE = r"""
import hashlib, sys
from pathlib import Path
from ai_photography import (
    ContrastAdjustment, Editor, ExposureAdjustment, MaskManager, SaturationAdjustment,
    load_image,
)
src = Path(sys.argv[1]); out = Path(sys.argv[2])
before = hashlib.sha256(src.read_bytes()).hexdigest()
photo = load_image(src)
editor = Editor(photo)
editor.add_adjustment(ExposureAdjustment(exposure_ev=0.25))
editor.add_adjustment(ContrastAdjustment(amount=0.08))
mask = MaskManager.create_linear_gradient(
    photo.width, photo.height,
    start=(photo.width // 2, photo.height // 2), end=(photo.width // 2, 0), name="sky",
)
editor.add_adjustment(SaturationAdjustment(amount=0.12), mask=mask)
written = editor.export(out, quality=92)
after = hashlib.sha256(src.read_bytes()).hexdigest()
assert before == after, "source bytes changed"
assert written.exists() and written.stat().st_size > 1000
assert len(editor.history_entries) >= 4 and len(editor.nodes) == 3
print(f"EDITOR_OK nodes={len(editor.nodes)} history={len(editor.history_entries)} bytes={written.stat().st_size}")
"""


def _line_count(path: Path) -> int:
    return len(path.read_text(encoding="utf-8", errors="replace").splitlines())


def _env() -> dict[str, str]:
    env = os.environ.copy()
    env["PYTHONIOENCODING"] = "utf-8"
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    return env


def _run(args: list[str], cwd: Path, *, timeout: int = 120) -> dict[str, object]:
    started = time.perf_counter()
    try:
        proc = subprocess.run(
            args,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=_env(),
        )
        code, out, err = proc.returncode, proc.stdout, proc.stderr
    except subprocess.TimeoutExpired as exc:
        code = -9
        out = exc.stdout or ""
        err = (exc.stderr or "") + "\nTIMEOUT"
    return {"exit": code, "out": out, "err": err, "seconds": round(time.perf_counter() - started, 2)}


def _median(values: list[float]) -> float:
    return round(statistics.median(values), 4) if values else -1.0


def _import_seconds(python: str, cwd: Path, runs: int = 5) -> dict[str, float]:
    code = "import time; t=time.perf_counter(); import ai_photography; print(f'{time.perf_counter()-t:.6f}')"
    values: list[float] = []
    for _ in range(runs):
        result = _run([python, "-c", code], cwd, timeout=60)
        if result["exit"] == 0:
            lines = str(result["out"]).strip().splitlines()
            if lines:
                values.append(float(lines[-1]))
    return {"median": _median(values), "min": round(min(values), 4) if values else -1.0, "max": round(max(values), 4) if values else -1.0}


def _help_seconds(python: str, cwd: Path, runs: int = 3) -> float:
    values = []
    for _ in range(runs):
        result = _run([python, "main.py", "--help"], cwd, timeout=60)
        if result["exit"] == 0:
            values.append(float(result["seconds"]))
    return _median(values)


def _copy_ignore(directory: str, names: list[str]) -> set[str]:
    ignored = {name for name in names if name in {"__pycache__", ".git", ".cursor", ".mypy_cache", ".ruff_cache", ".pytest_cache"}}
    current = Path(directory).resolve()
    if current == REPO_ROOT and "build" in names:
        ignored.add("build")
    if current == (REPO_ROOT / "examples").resolve() and "output" in names:
        ignored.add("output")
    return ignored


def _slice_stats(root: Path, rels: tuple[str, ...]) -> list[tuple[str, int, int]]:
    rows: list[tuple[str, int, int]] = []
    for rel in rels:
        target = root / rel
        if target.is_dir():
            files = [p for p in target.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
            rows.append((rel, len(files), sum(_line_count(p) for p in files)))
        elif target.exists():
            rows.append((rel, 1, _line_count(target)))
        else:
            raise FileNotFoundError(f"可选切片不存在：{rel}")
    return rows


def _file_rows(root: Path, paths: list[Path]) -> list[tuple[str, int, int]]:
    rows = []
    for path in paths:
        rows.append((path.relative_to(root).as_posix(), 1, _line_count(path)))
    return rows


def _py_stats(root: Path, *, include_tests: bool) -> tuple[int, int]:
    base = root / "ai_photography"
    files = []
    lines = 0
    for path in sorted(base.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        if not include_tests and "tests" in path.relative_to(base).parts:
            continue
        files.append(path)
        lines += _line_count(path)
    return lines, len(files)


def _examples_stats(root: Path) -> tuple[int, int]:
    files = sorted((root / "examples").glob("*.py"))
    return sum(_line_count(p) for p in files), len(files)


def _tests_stats(root: Path) -> tuple[int, int]:
    files = sorted((root / "ai_photography" / "tests").glob("*.py"))
    return sum(_line_count(p) for p in files), len(files)


def _static_stats(root: Path) -> tuple[int, int, int]:
    static = root / "ai_photography" / "studio" / "static"
    if not static.is_dir():
        return 0, 0, 0
    files = [p for p in sorted(static.rglob("*")) if p.is_file()]
    return sum(_line_count(p) for p in files), len(files), sum(p.stat().st_size for p in files)


def _package_breakdown(root: Path) -> list[tuple[str, int, int]]:
    base = root / "ai_photography"
    packages: dict[str, list[int]] = {}
    for path in sorted(base.rglob("*.py")):
        if "__pycache__" in path.parts:
            continue
        rel = path.relative_to(base)
        if rel.parts[0] == "tests":
            continue
        key = rel.parts[0] if len(rel.parts) > 1 else "(root)"
        packages.setdefault(key, [0, 0])
        packages[key][0] += _line_count(path)
        packages[key][1] += 1
    return sorted(((k, v[0], v[1]) for k, v in packages.items()), key=lambda row: -row[1])


def _help_commands(output: str) -> list[str]:
    match = re.search(r"\{([^{}]+)\}", output)
    if not match:
        return []
    return [item.strip() for item in match.group(1).split(",") if item.strip()]


def _unittest_summary(output: str) -> dict[str, object]:
    ran = re.search(r"Ran (\d+) tests?", output)
    lines = [line.strip() for line in output.splitlines() if line.strip()]
    last = lines[-1] if lines else ""
    return {
        "ran": int(ran.group(1)) if ran else 0,
        "ok": last == "OK" or last.startswith("OK ("),
    }


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest() if path.exists() else "missing"


def _check(ok: bool, label: str, detail: str, failures: list[str]) -> str:
    status = "PASS" if ok else "FAIL"
    if not ok:
        failures.append(f"{label}: {detail}")
    return f"[{status}] {label} — {detail}"


def _removed_export_names(full: Path) -> set[str]:
    """从 full 副本的 __init__ 中收集属于被删模块的顶层导出名（兼容惰性 _EXPORTS 与 eager import）。"""
    src = (full / "ai_photography" / "__init__.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    mapping: dict[str, str] = {}
    names: set[str] = set()
    for node in tree.body:
        if isinstance(node, ast.Assign):
            for target in node.targets:
                if isinstance(target, ast.Name) and target.id == "_EXPORTS":
                    loaded = ast.literal_eval(node.value)
                    if isinstance(loaded, dict):
                        mapping.update({str(k): str(v) for k, v in loaded.items()})
        if isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name) and node.target.id == "_EXPORTS" and node.value is not None:
            loaded = ast.literal_eval(node.value)
            if isinstance(loaded, dict):
                mapping.update({str(k): str(v) for k, v in loaded.items()})
        if isinstance(node, ast.ImportFrom) and node.level == 1 and node.module:
            for alias in node.names:
                mapping[alias.asname or alias.name] = node.module
    for name, module in mapping.items():
        short = module.lstrip(".")
        if short in REMOVED_PACKAGES or short in REMOVED_SUBMODULES or any(short.startswith(p + ".") for p in REMOVED_PACKAGES):
            names.add(name)
    return names


def _top_level_imports(path: Path) -> list[tuple[str, list[str]]]:
    """返回模块顶层 import 语句（不深入函数内部，避免把可选懒加载误判为必需）。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    result: list[tuple[str, list[str]]] = []
    for node in tree.body:
        if isinstance(node, ast.ImportFrom):
            result.append((node.module or "", [alias.name for alias in node.names]))
        elif isinstance(node, ast.Import):
            for alias in node.names:
                result.append((alias.name, []))
    return result


def _is_optional_source(imports: list[tuple[str, list[str]]], removed_names: set[str], optional_examples: set[str]) -> bool:
    for module, names in imports:
        short = module[len("ai_photography."):] if module.startswith("ai_photography.") else None
        if short is not None:
            if short in REMOVED_PACKAGES or any(short.startswith(p + ".") for p in REMOVED_PACKAGES):
                return True
            if short in REMOVED_SUBMODULES:
                return True
        if module == "ai_photography" and any(name in removed_names for name in names):
            return True
        if module in optional_examples:
            return True
    return False


def _classify_optional(root: Path, removed_names: set[str]) -> tuple[list[Path], list[Path]]:
    """识别依赖被删切片的 examples 与测试（依据顶层 import 的 AST 分类）。"""
    examples_dir = root / "examples"
    example_files = [p for p in sorted(examples_dir.glob("*.py")) if p.name != "__init__.py"]
    optional_examples: list[Path] = []
    for path in example_files:
        if _is_optional_source(_top_level_imports(path), removed_names, set()):
            optional_examples.append(path)
    optional_example_modules = {f"examples.{path.stem}" for path in optional_examples}
    tests_dir = root / "ai_photography" / "tests"
    optional_tests: list[Path] = []
    for path in sorted(tests_dir.glob("test_*.py")):
        if path.name in ALWAYS_CORE_TESTS:
            continue
        if _is_optional_source(_top_level_imports(path), removed_names, optional_example_modules):
            optional_tests.append(path)
    return optional_examples, optional_tests


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="lean-core 可删减性检查（grokbot-main 版：复制工作树、删除可选切片、验证核心）")
    parser.add_argument("--keep", action="store_true", help="保留 build/lean-core-check/run-* 副本供排查")
    parser.add_argument("--full-tests", action="store_true", help="同时在完整副本运行全套 unittest（较慢）")
    parser.add_argument("--python", default=sys.executable, help="用于子进程的 Python 解释器")
    args = parser.parse_args(argv)
    python = args.python

    for stream in (sys.stdout, sys.stderr):
        try:
            stream.reconfigure(encoding="utf-8", errors="replace")
        except (AttributeError, ValueError):
            pass

    BUILD_DIR.mkdir(parents=True, exist_ok=True)
    run_id = f"run-{time.strftime('%Y%m%d-%H%M%S')}-{os.getpid()}"
    run_dir = BUILD_DIR / run_id
    full = run_dir / "full"
    cut = run_dir / "cut"
    logs = run_dir / "logs"
    logs.mkdir(parents=True, exist_ok=False)

    report: list[str] = []
    failures: list[str] = []
    info: dict[str, object] = {"run_dir": str(run_dir)}

    def emit(line: str = "") -> None:
        report.append(line)
        print(line)

    try:
        emit(f"=== lean-core check (grokbot-main) — {time.strftime('%Y-%m-%d %H:%M:%S')} ===")
        emit(f"repo: {REPO_ROOT}")
        emit(f"python: {python}")
        emit(f"run dir: {run_dir}")
        emit("")

        shutil.copytree(REPO_ROOT, full, ignore=_copy_ignore)
        shutil.copytree(full, cut)
        emit("[copy] full/cut worktree copies created (build/.git/__pycache__/examples/output excluded)")
        emit("")

        py_before, py_files_before = _py_stats(full, include_tests=False)
        static_before, static_files_before, static_bytes_before = _static_stats(full)
        examples_before, example_files_before = _examples_stats(full)
        tests_before, test_files_before = _tests_stats(full)

        slice_rows = _slice_stats(full, OPTIONAL_SLICES)
        removed_names = _removed_export_names(full)
        optional_example_paths, optional_test_paths = _classify_optional(full, removed_names)
        example_rows = _file_rows(full, optional_example_paths)
        test_rows = _file_rows(full, optional_test_paths)

        for rel in OPTIONAL_SLICES:
            target = cut / rel
            if target.is_dir():
                shutil.rmtree(target)
            else:
                target.unlink()
        for path in optional_example_paths:
            (cut / path.relative_to(full)).unlink()
        for path in optional_test_paths:
            (cut / path.relative_to(full)).unlink()
        emit("[cut] optional slices + optional examples/tests removed from cut copy")
        emit("")

        py_after, py_files_after = _py_stats(cut, include_tests=False)
        static_after, static_files_after, static_bytes_after = _static_stats(cut)
        examples_after, example_files_after = _examples_stats(cut)
        tests_after, test_files_after = _tests_stats(cut)

        removed_py = py_before - py_after
        removed_total = (py_before + static_before) - (py_after + static_after)
        removed_examples = examples_before - examples_after
        removed_tests = tests_before - tests_after
        ratio_py = 100.0 * removed_py / py_before if py_before else 0.0
        ratio_total = 100.0 * removed_total / (py_before + static_before) if (py_before + static_before) else 0.0

        emit("--- 1. LOC ---")
        emit(f"{'category':32s} {'before':>8s} {'after':>8s} {'removed':>8s} {'ratio':>7s}")
        for label, before, after in (
            ("production python (ai_photography)", py_before, py_after),
            ("studio static (html/js/css)", static_before, static_after),
            ("production py + static", py_before + static_before, py_after + static_after),
            ("examples python", examples_before, examples_after),
            ("tests python", tests_before, tests_after),
        ):
            removed = before - after
            ratio = 100.0 * removed / before if before else 0.0
            emit(f"{label:32s} {before:8d} {after:8d} {removed:8d} {ratio:6.1f}%")
        emit(
            f"production files: {py_files_before} -> {py_files_after}; "
            f"studio static files: {static_files_before} -> {static_files_after} ({static_bytes_before} -> {static_bytes_after} bytes)"
        )
        emit("")

        emit("--- 2. removed slices ---")
        emit(f"{'slice':42s} {'files':>5s} {'lines':>6s}")
        for rel, files, lines in slice_rows:
            emit(f"{rel:42s} {files:5d} {lines:6d}")
        emit(f"optional examples: {sum(r[1] for r in example_rows)} files / {sum(r[2] for r in example_rows)} lines")
        for rel, _, lines in example_rows:
            emit(f"    - {rel} ({lines} lines)")
        emit(f"optional tests:    {sum(r[1] for r in test_rows)} files / {sum(r[2] for r in test_rows)} lines")
        for rel, _, lines in test_rows:
            emit(f"    - {rel} ({lines} lines)")
        emit("")

        info.update(
            {
                "loc": {
                    "production_python_before": py_before,
                    "production_python_after": py_after,
                    "production_python_removed": removed_py,
                    "production_python_removed_pct": round(ratio_py, 1),
                    "production_python_files_before": py_files_before,
                    "production_python_files_after": py_files_after,
                    "studio_static_before": static_before,
                    "studio_static_after": static_after,
                    "production_total_before": py_before + static_before,
                    "production_total_after": py_after + static_after,
                    "production_total_removed": removed_total,
                    "production_total_removed_pct": round(ratio_total, 1),
                    "examples_before": examples_before,
                    "examples_after": examples_after,
                    "examples_removed": removed_examples,
                    "tests_before": tests_before,
                    "tests_after": tests_after,
                    "tests_removed": removed_tests,
                },
                "slices": [{"path": r[0], "files": r[1], "lines": r[2]} for r in slice_rows],
                "optional_examples": [r[0] for r in example_rows],
                "optional_tests": [r[0] for r in test_rows],
            }
        )

        emit("--- 3. full-install checks ---")
        import_check = _run(
            [
                python,
                "-c",
                "from ai_photography import Editor, MaskManager, ProxyPreviewSession, __version__; "
                f"assert __version__ == '{EXPECTED_VERSION}'; print('IMPORT_OK')",
            ],
            full,
            timeout=60,
        )
        emit(
            _check(
                import_check["exit"] == 0 and "IMPORT_OK" in str(import_check["out"]),
                "full import + version + ProxyPreviewSession",
                f"exit={import_check['exit']} {str(import_check['out']).strip()[:80]} {str(import_check['err']).strip()[:120]}",
                failures,
            )
        )
        full_help = _run([python, "main.py", "--help"], full, timeout=60)
        full_commands = _help_commands(str(full_help["out"]))
        emit(
            _check(
                full_help["exit"] == 0 and set(FULL_COMMANDS).issubset(set(full_commands)),
                "full --help lists all commands",
                f"exit={full_help['exit']} commands={full_commands}",
                failures,
            )
        )
        studio_help = _run([python, "main.py", "studio", "--help"], full, timeout=60)
        studio_help_text = str(studio_help["out"]) + "\n" + str(studio_help["err"])
        studio_help_ok = (
            studio_help["exit"] == 0
            and "--export-dir" in studio_help_text
            and "--calibration" in studio_help_text
            and "[image]" in studio_help_text
        )
        emit(
            _check(
                studio_help_ok,
                "full studio --help keeps grokbot path/options",
                f"exit={studio_help['exit']} export_dir={'--export-dir' in studio_help_text} calibration={'--calibration' in studio_help_text} positional={'[image]' in studio_help_text}",
                failures,
            )
        )

        full_import_timing = _import_seconds(python, full)
        full_help_seconds = _help_seconds(python, full)
        emit(
            f"[INFO] full import median={full_import_timing['median']}s "
            f"(min={full_import_timing['min']}, max={full_import_timing['max']}); --help median={full_help_seconds}s"
        )

        full_tests: dict[str, object] | None = None
        if args.full_tests:
            result = _run(
                [python, "-m", "unittest", "discover", "-s", "ai_photography/tests", "-t", "."],
                full,
                timeout=600,
            )
            (logs / "full_tests.txt").write_text(str(result["out"]) + "\n" + str(result["err"]), encoding="utf-8")
            summary = _unittest_summary(str(result["err"]) + "\n" + str(result["out"]))
            full_tests = {"exit": result["exit"], **summary}
            emit(
                _check(
                    result["exit"] == 0 and summary["ok"],
                    "full test suite",
                    f"exit={result['exit']} ran={summary['ran']}",
                    failures,
                )
            )
        else:
            emit("[SKIP] full test suite (pass --full-tests to run it in the copy)")
        emit("")

        emit("--- 4. cut checks (core after deleting optional slices) ---")
        cut_import = _run(
            [
                python,
                "-c",
                "import sys; from ai_photography import Editor, MaskManager, ProxyPreviewSession, __version__; "
                f"assert __version__ == '{EXPECTED_VERSION}'; "
                "assert not any(name in sys.modules for name in ('ai_photography.studio', 'ai_photography.substyles', 'ai_photography.agent', 'ai_photography.storage', 'ai_photography.training', 'ai_photography.auto')); "
                "print('IMPORT_OK')",
            ],
            cut,
            timeout=60,
        )
        emit(
            _check(
                cut_import["exit"] == 0 and "IMPORT_OK" in str(cut_import["out"]),
                "cut import + version + ProxyPreviewSession + no optional packages",
                f"exit={cut_import['exit']} {str(cut_import['out']).strip()[:80]} {str(cut_import['err']).strip()[:160]}",
                failures,
            )
        )
        cut_help = _run([python, "main.py", "--help"], cut, timeout=60)
        cut_commands = _help_commands(str(cut_help["out"]))
        emit(
            _check(
                cut_help["exit"] == 0 and set(cut_commands) == set(CORE_COMMANDS),
                "cut --help exposes only core commands",
                f"exit={cut_help['exit']} commands={cut_commands}",
                failures,
            )
        )

        fixture = _run(
            [
                python,
                "-c",
                "from examples.generate_sample import generate_sample_image; "
                "from ai_photography import save_image; "
                "save_image(generate_sample_image(width=480, height=320), 'source.jpg', quality=92)",
            ],
            cut,
            timeout=120,
        )
        source = cut / "source.jpg"
        emit(
            _check(
                fixture["exit"] == 0 and source.exists() and source.stat().st_size > 1000,
                "cut fixture generation",
                f"exit={fixture['exit']} bytes={source.stat().st_size if source.exists() else 0}",
                failures,
            )
        )
        source_hash_before = _sha256(source)

        editor_result = _run([python, "-c", EDITOR_SMOKE, "source.jpg", "editor_out.jpg"], cut, timeout=120)
        (logs / "editor_smoke.txt").write_text(str(editor_result["out"]) + "\n" + str(editor_result["err"]), encoding="utf-8")
        emit(
            _check(
                editor_result["exit"] == 0 and "EDITOR_OK" in str(editor_result["out"]),
                "Editor edit + mask + export (source untouched)",
                f"exit={editor_result['exit']} {str(editor_result['out']).strip()[:120]} {str(editor_result['err']).strip()[:120]}",
                failures,
            )
        )

        cli_runs: list[tuple[str, list[str], str | None]] = [
            ("edit", ["main.py", "edit", "source.jpg", "edit_out.jpg", "--exposure", "0.3", "--contrast", "0.1", "--saturation", "0.1"], "edit_out.jpg"),
            ("analyze", ["main.py", "analyze", "source.jpg"], None),
            ("looks", ["main.py", "looks"], None),
            ("style", ["main.py", "style", "source.jpg", "style_out.jpg", "--look", "filmic", "--strength", "1.0"], "style_out.jpg"),
            ("demo", ["main.py", "demo", "--output-dir", "demo_out", "--width", "160", "--height", "120"], "demo_out/demo_edited.jpg"),
        ]
        cli_summary: dict[str, object] = {}
        for name, command, artifact in cli_runs:
            result = _run([python, *command], cut, timeout=180)
            (logs / f"cli_{name}.txt").write_text(str(result["out"]) + "\n" + str(result["err"]), encoding="utf-8")
            artifact_ok = artifact is None or (cut / artifact).exists()
            cli_summary[name] = {"exit": result["exit"], "artifact": artifact, "artifact_ok": artifact_ok}
            emit(
                _check(
                    result["exit"] == 0 and artifact_ok,
                    f"CLI {name}",
                    f"exit={result['exit']} artifact={artifact or '-'} ok={artifact_ok}",
                    failures,
                )
            )
        emit("")

        emit("--- 5. removed commands are cleanly absent (argparse exit 2) ---")
        absent_summary: dict[str, object] = {}
        for name in OPTIONAL_COMMANDS:
            result = _run([python, "main.py", name], cut, timeout=60)
            combined = str(result["out"]) + "\n" + str(result["err"])
            clean = result["exit"] == 2 and "invalid choice" in combined and "Traceback" not in combined
            absent_summary[name] = {"exit": result["exit"], "clean": clean}
            emit(_check(clean, f"CLI {name} absent", f"exit={result['exit']} invalid_choice={'invalid choice' in combined}", failures))
        emit("")

        emit("--- 6. cut remaining test suite ---")
        cut_tests = _run(
            [python, "-m", "unittest", "discover", "-s", "ai_photography/tests", "-t", "."],
            cut,
            timeout=300,
        )
        (logs / "cut_tests.txt").write_text(str(cut_tests["out"]) + "\n" + str(cut_tests["err"]), encoding="utf-8")
        cut_summary = _unittest_summary(str(cut_tests["err"]) + "\n" + str(cut_tests["out"]))
        emit(
            _check(
                cut_tests["exit"] == 0 and cut_summary["ok"] and int(cut_summary["ran"] or 0) >= 180,
                "cut core tests",
                f"exit={cut_tests['exit']} ran={cut_summary['ran']} ok={cut_summary['ok']}",
                failures,
            )
        )
        emit("")

        source_hash_after = _sha256(source)
        emit(
            _check(
                source_hash_before == source_hash_after,
                "source image unchanged after all cut commands",
                "sha256 match" if source_hash_before == source_hash_after else "sha256 mismatch",
                failures,
            )
        )

        cut_import_timing = _import_seconds(python, cut)
        cut_help_seconds = _help_seconds(python, cut)
        emit("")
        emit("--- 7. timing ---")
        emit(
            f"import ai_photography: full median={full_import_timing['median']}s "
            f"(min={full_import_timing['min']}, max={full_import_timing['max']}) | "
            f"cut median={cut_import_timing['median']}s (min={cut_import_timing['min']}, max={cut_import_timing['max']})"
        )
        emit(f"main.py --help: full median={full_help_seconds}s | cut median={cut_help_seconds}s")
        emit("")

        emit("--- 8. remaining core composition (cut) ---")
        for name, lines, files in _package_breakdown(cut):
            emit(f"{name:16s} {lines:6d} lines / {files:3d} files")
        emit("")

        info.update(
            {
                "full_import_seconds": full_import_timing,
                "cut_import_seconds": cut_import_timing,
                "full_help_seconds": full_help_seconds,
                "cut_help_seconds": cut_help_seconds,
                "full_commands": full_commands,
                "cut_commands": cut_commands,
                "studio_help_ok": studio_help_ok,
                "full_tests": full_tests,
                "cut_tests": {"exit": cut_tests["exit"], **cut_summary},
                "cli": cli_summary,
                "absent": absent_summary,
                "source_unchanged": source_hash_before == source_hash_after,
                "failures": failures,
            }
        )
    except Exception as exc:
        failures.append(f"unexpected error: {type(exc).__name__}: {exc}")
        report.append("")
        report.append(f"unexpected error: {type(exc).__name__}: {exc}")

    keep = args.keep or bool(failures)
    if not keep:
        shutil.rmtree(run_dir, ignore_errors=True)
    kept_note = f"kept: {run_dir}" if keep else "cleaned (use --keep to retain the run dir)"
    report.append(f"work dir: {kept_note}")
    report.append(f"RESULT: {'PASS' if not failures else 'FAIL'} ({len(failures)} failure(s))")
    if failures:
        report.append("failures:")
        for failure in failures:
            report.append(f"  - {failure}")
    text = "\n".join(report).rstrip() + "\n"
    (BUILD_DIR / "latest-report.txt").write_text(text, encoding="utf-8")
    info["result"] = "PASS" if not failures else "FAIL"
    info["kept"] = keep
    (BUILD_DIR / "latest-result.json").write_text(json.dumps(info, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print("")
    print(f"report: {BUILD_DIR / 'latest-report.txt'}")
    print(f"work dir: {kept_note}")
    print(f"RESULT: {'PASS' if not failures else 'FAIL'} ({len(failures)} failure(s))")
    return 0 if not failures else 1


if __name__ == "__main__":
    raise SystemExit(main())
