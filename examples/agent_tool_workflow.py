"""第五阶段示例：模拟 LLM 工具调用（不接入真实 LLM）完成一次后期工作流。

脚本演示的是**工具调用接口**本身：

1. 用 OpenAI / DeepSeek 兼容的 ``tool_calls`` 载荷调用只读工具（状态、操作目录、分析）；
2. 故意提交一个参数非法的 ``add_adjustment``（校验失败、不改变状态），再提交正确调用；
3. 通过 ``update_adjustment`` 局部更新参数、查看状态 / 分析 / 审计；
4. 创建并保存 SQLite 工程；未确认的 ``export_project`` 被确认门控拦截，宿主确认后
   才真正导出成片并记录；可选记录一条训练样本（只记录数据，不做训练 / 审美学习）。

脚本**不会调用任何 LLM**：它把未来模型返回的 ``tool_calls`` 写死在载荷里，用来
验证工具清单、调用解析、执行、错误结构化、确认门控与结果格式。

用法::

    python -m examples.agent_tool_workflow 输入照片.jpg 成片.jpg
    python -m examples.agent_tool_workflow 输入照片.jpg 成片.jpg \\
        --store build/agent_projects --dataset-dir build/agent_training \\
        --rating 4 --tags warm,glow --notes "工具调用示例" --split train
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_photography import (  # noqa: E402
    AdjustmentError,
    AgentError,
    AgentToolbox,
    ContentPolicyError,
    Editor,
    EditorError,
    ImageIOError,
    ProjectDataError,
    ProjectManager,
    ProjectNotFoundError,
    StorageError,
    ToolResult,
    TrainingDataError,
    TrainingDataset,
    load_image,
)


def _openai_call(call_id: str, name: str, arguments: dict[str, Any] | None = None) -> dict[str, Any]:
    """构造一条 OpenAI / DeepSeek 兼容的 tool_call（arguments 为 JSON 字符串）。"""
    return {
        "id": call_id,
        "type": "function",
        "function": {
            "name": name,
            "arguments": json.dumps(arguments or {}, ensure_ascii=False),
        },
    }


def _require_ok(result: ToolResult) -> Any:
    if not result.ok:
        error = result.error
        message = f"{error.code}: {error.message}" if error is not None else "unknown error"
        raise RuntimeError(f"工具 {result.tool} 执行失败（{message}）")
    return result.result


def _summarize(result: ToolResult) -> str:
    if not result.ok:
        assert result.error is not None
        return f"错误 [{result.error.code}] {result.error.message}"
    data = result.result
    name = result.tool
    if name == "get_editor_state":
        return (
            f"节点 {len(data['nodes'])} 个，历史 {data['history_length']} 步 / 当前 {data['history_index']}，"
            f"审计 {data['audit_length']} 条，策略 {data['policy']}"
        )
    if name == "list_operations":
        return f"非生成式操作 {len(data['operations'])} 种，蒙版 kind {len(data['mask_kinds'])} 种"
    if name == "analyze_image":
        tone = data["analysis"]["tone"]
        return (
            f"{data['target']} 平均亮度 {tone['mean_luminance']:.4f}，"
            f"动态范围 {tone['dynamic_range']:.4f}"
        )
    if name == "add_adjustment":
        return f"新增节点 {data['node_id']}（{data['display_name']}），启用={data['enabled']}"
    if name == "update_adjustment":
        return f"节点 {data['node_id']} 更新，changed={data['changed']}"
    if name == "get_audit_log":
        return f"返回 {data['returned']} 条（匹配 {data['matching_total']} / 总计 {data['audit_total']}）"
    if name == "create_project":
        return f"工程 {data['id']}，历史 {data['history_length']} 步"
    if name == "save_project":
        return f"工程 {data['id']} 已保存，历史 {data['history_length']} 步 / 当前 {data['history_index']}"
    if name == "list_exports":
        return f"导出记录 {data['count']} 条"
    if name == "record_training_sample":
        return f"训练样本 {data['sample_id']}（{data['split']}），节点 {data['node_count']} 个"
    return "ok"


def _print_round(title: str, results: tuple[ToolResult, ...]) -> None:
    print(f"\n== {title} ==")
    for result in results:
        mark = "OK" if result.ok else "FAIL"
        print(f"[{mark}] {result.call_id or '-'} {result.tool}：{_summarize(result)}")


def run_agent_tool_workflow(
    input_path: str | Path,
    output_path: str | Path,
    *,
    store_dir: str | Path = "build/agent_projects",
    name: str = "Agent 工具示例",
    dataset_dir: str | Path | None = None,
    rating: int | None = None,
    tags: tuple[str, ...] = (),
    notes: str = "",
    split: str = "unspecified",
    quality: int = 95,
) -> dict[str, Any]:
    """运行模拟 LLM 工具调用流程，返回关键结果与调用统计。

    Raises:
        RuntimeError: 必需的后续工具调用失败（例如导出被拒绝）。
        ImageIOError / AdjustmentError / AgentError / StorageError / TrainingDataError /
        EditorError / OSError / ValueError。工具级错误通常不会抛异常，而是显示在
        轮次输出中；仅关键步骤失败时抛出。
    """
    photo = load_image(input_path)
    editor = Editor(photo)
    dataset = TrainingDataset(dataset_dir) if dataset_dir is not None else None
    total_calls = 0
    successful_calls = 0

    def count(results: tuple[ToolResult, ...]) -> tuple[ToolResult, ...]:
        nonlocal total_calls, successful_calls
        total_calls += len(results)
        successful_calls += sum(1 for result in results if result.ok)
        return results

    with ProjectManager(store_dir) as manager:
        toolbox = AgentToolbox(editor, project_manager=manager, dataset=dataset)
        print(f"照片：{input_path}（{photo.width} x {photo.height}）")
        print(f"绑定工具：{len(toolbox.tool_names())} 个（含工程 / 训练工具）")
        print(f"内容策略：{editor.guard.name}")

        # 轮次 1：像 LLM 一样先读状态、操作目录与分析结果（只读工具）
        round_one = count(
            toolbox.handle_tool_calls(
                [
                    _openai_call("r1-state", "get_editor_state"),
                    _openai_call("r1-ops", "list_operations"),
                    _openai_call("r1-analyze", "analyze_image", {"target": "original"}),
                ]
            )
        )
        _print_round("第 1 轮：只读侦察", round_one)
        for result in round_one:
            _require_ok(result)

        # 轮次 2：先提交一个非法曝光（工具校验失败、不改变状态），再提交正确编辑
        round_two = count(
            toolbox.handle_tool_calls(
                [
                    _openai_call(
                        "r2-bad",
                        "add_adjustment",
                        {"type": "exposure", "params": {"exposure_ev": 99}},
                    ),
                    _openai_call(
                        "r2-exposure",
                        "add_adjustment",
                        {"type": "exposure", "params": {"exposure_ev": 0.25}},
                    ),
                    _openai_call(
                        "r2-hsl",
                        "add_adjustment",
                        {
                            "type": "hsl",
                            "params": {"saturation": 0.18, "color_range": "blue"},
                            "mask": {
                                "kind": "linear_gradient",
                                "start": [photo.width // 2, int(photo.height * 0.57)],
                                "end": [photo.width // 2, 0],
                                "name": "天空渐变",
                            },
                        },
                    ),
                    _openai_call(
                        "r2-golden",
                        "add_adjustment",
                        {"type": "golden_hour", "params": {"strength": 0.22}},
                    ),
                    _openai_call(
                        "r2-glow",
                        "add_adjustment",
                        {"type": "soft_glow", "params": {"strength": 0.16, "threshold": 0.62}},
                    ),
                ]
            )
        )
        _print_round("第 2 轮：非法调用 + 正确编辑", round_two)
        exposure_id = round_two[1].result["node_id"]
        for result in (round_two[1], round_two[2], round_two[3], round_two[4]):
            _require_ok(result)

        # 轮次 3：局部更新曝光，再看状态 / 当前分析 / 审计
        round_three = count(
            toolbox.handle_tool_calls(
                [
                    _openai_call(
                        "r3-update",
                        "update_adjustment",
                        {"node_id": exposure_id, "params": {"exposure_ev": 0.32}},
                    ),
                    _openai_call("r3-state", "get_editor_state"),
                    _openai_call("r3-analyze", "analyze_image", {"target": "current"}),
                    _openai_call("r3-audit", "get_audit_log", {"limit": 6}),
                ]
            )
        )
        _print_round("第 3 轮：局部更新与复核", round_three)
        for result in round_three:
            _require_ok(result)

        # 轮次 4：创建工程（需要 project_id 才能继续，因此单独执行后由宿主续接）
        create_result = toolbox.execute(
            "create_project", {"name": name}, call_id="r4-create"
        )
        total_calls += 1
        successful_calls += int(create_result.ok)
        _print_round("第 4 轮：创建工程", (create_result,))
        project_id = _require_ok(create_result)["id"]

        # 轮次 5：保存工程 + 尝试未确认导出（会被确认门控拦截）+ 查看导出记录
        round_five = count(
            toolbox.handle_tool_calls(
                [
                    _openai_call("r5-save", "save_project", {"project_id": project_id}),
                    _openai_call(
                        "r5-export-unconfirmed",
                        "export_project",
                        {"project_id": project_id, "output_path": str(output_path), "quality": quality},
                    ),
                    _openai_call("r5-exports", "list_exports", {"project_id": project_id}),
                ]
            )
        )
        _print_round("第 5 轮：保存与未确认导出", round_five)
        for result in (round_five[0], round_five[2]):
            _require_ok(result)
        if round_five[1].ok:
            raise RuntimeError("未确认的 export_project 不应成功执行（确认门控失效）")

        # 宿主 / 用户确认后才真正导出
        export_result = toolbox.execute(
            "export_project",
            {"project_id": project_id, "output_path": str(output_path), "quality": quality},
            confirmed=True,
            call_id="r5-export-confirmed",
        )
        total_calls += 1
        successful_calls += int(export_result.ok)
        _print_round("宿主确认后：导出工程成片", (export_result,))
        export_data = _require_ok(export_result)
        print(f"成片：{export_data['export']['output_path']}")
        print(f"SHA-256：{export_data['export']['sha256']}")

        exports_check = toolbox.execute("list_exports", {"project_id": project_id})
        total_calls += 1
        successful_calls += int(exports_check.ok)
        _print_round("导出记录复核", (exports_check,))
        _require_ok(exports_check)

        sample_id: str | None = None
        if dataset is not None:
            record_result = toolbox.execute(
                "record_training_sample",
                {
                    "rating": rating,
                    "tags": list(tags),
                    "notes": notes,
                    "split": split,
                },
                call_id="r6-record-sample",
            )
            total_calls += 1
            successful_calls += int(record_result.ok)
            _print_round("工程 → 训练样本记录（只记录，不训练）", (record_result,))
            sample_data = _require_ok(record_result)
            sample_id = sample_data["sample_id"]
        else:
            print("\n未提供 --dataset-dir：跳过训练样本记录（record_training_sample 只在配置 TrainingDataset 时可用）。")

        print(
            f"\n工具调用完成：共 {total_calls} 次，成功 {successful_calls} 次，"
            f"失败 {total_calls - successful_calls} 次（包含故意提交的非法参数与未确认导出）。"
        )
        print(
            "说明：本示例不调用 LLM；未来接入 LLM 时，把 toolbox.openai_tools() 传给模型，"
            "解析返回的 tool_calls 并用 handle_tool_calls / execute 执行即可。"
        )
        print(
            "训练只记录数据：本示例不做训练、不做审美学习；训练脚本与模型由使用者自行实施。"
        )
        print("原始输入文件未被修改；工程与训练样本文件分别保存在 --store 与 --dataset-dir。")

    return {
        "project_id": project_id,
        "output_path": str(Path(output_path).resolve()),
        "sample_id": sample_id,
        "tool_calls": total_calls,
        "successful_calls": successful_calls,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="第五阶段示例：模拟 LLM 工具调用（不接真实 LLM）完成分析、编辑、工程与训练样本记录"
    )
    parser.add_argument("input", help="输入照片路径（只读使用）")
    parser.add_argument("output", help="成片输出路径（不能与输入相同）")
    parser.add_argument(
        "--store", default="build/agent_projects", help="工程存储根目录，默认 build/agent_projects"
    )
    parser.add_argument("--name", default="Agent 工具示例", help="工程名称")
    parser.add_argument("--quality", type=int, default=95, help="JPEG/WebP 质量 1-100，默认 95")
    parser.add_argument("--dataset-dir", default=None, help="可选：训练数据集目录（启用 record_training_sample）")
    parser.add_argument("--rating", type=int, default=None, help="可选：1-5 星评分")
    parser.add_argument("--tags", default="", help="可选：逗号分隔的反馈标签")
    parser.add_argument("--notes", default="", help="可选：反馈备注")
    parser.add_argument(
        "--split",
        choices=("unspecified", "train", "validation", "test"),
        default="unspecified",
        help="可选：训练样本划分，默认 unspecified",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    tags = tuple(tag.strip() for tag in args.tags.split(",") if tag.strip())
    try:
        run_agent_tool_workflow(
            args.input,
            args.output,
            store_dir=args.store,
            name=args.name,
            dataset_dir=args.dataset_dir,
            rating=args.rating,
            tags=tags,
            notes=args.notes,
            split=args.split,
            quality=args.quality,
        )
    except (
        ImageIOError,
        AdjustmentError,
        AgentError,
        ContentPolicyError,
        ProjectDataError,
        ProjectNotFoundError,
        StorageError,
        TrainingDataError,
        EditorError,
        RuntimeError,
        OSError,
        ValueError,
    ) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
