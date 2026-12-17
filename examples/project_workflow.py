"""第四阶段示例：内容守卫审计 + SQLite 工程持久化 + 可选训练样本导出。

流程：

1. 用内容守卫（默认非生成式策略）创建编辑器并完成局部调整 / 氛围效果；
2. 把原图、完整历史、蒙版、审计日志保存为工程（SQLite + 工程目录）；
3. 继续编辑、保存、导出成片并记录导出结果；
4. 重新加载工程，展示历史 / 审计 / 导出记录完整恢复；
5. 可选：通过 ``ProjectManager.export_training_sample`` 把工程当前状态写入
   ``TrainingDataset``（只记录数据；训练本身由使用者自己的训练流程完成）。

用法::

    python -m examples.project_workflow 输入照片.jpg 成片.jpg
    python -m examples.project_workflow 输入照片.jpg 成片.jpg \\
        --store build/projects_demo --dataset-dir build/training_from_project \\
        --rating 4 --tags warm,glow --notes "工程导出" --split train
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_photography import (  # noqa: E402
    AdjustmentError,
    ContentPolicyError,
    Editor,
    EditorError,
    ExposureAdjustment,
    Feedback,
    GoldenHourEffect,
    HSLAdjustment,
    ImageIOError,
    MaskManager,
    ProjectDataError,
    ProjectManager,
    ProjectNotFoundError,
    SoftGlowEffect,
    StorageError,
    TrainingDataError,
    TrainingDataset,
    load_image,
)


def run_project_workflow(
    input_path: str | Path,
    output_path: str | Path,
    *,
    store_dir: str | Path = "build/projects_demo",
    name: str = "示例工程",
    dataset_dir: str | Path | None = None,
    rating: int | None = None,
    tags: tuple[str, ...] = (),
    notes: str = "",
    split: str = "unspecified",
    quality: int = 95,
) -> tuple[str, Path]:
    """运行完整的工程持久化示例，返回（工程 id, 成片路径）。

    Raises:
        ImageIOError / AdjustmentError / ContentPolicyError / ProjectDataError /
        ProjectNotFoundError / StorageError / TrainingDataError / EditorError / OSError / ValueError。
    """
    photo = load_image(input_path)
    print(f"原图：{input_path}（{photo.width} x {photo.height}）")

    editor = Editor(photo)
    exposure_id = editor.add_adjustment(ExposureAdjustment(0.25))
    sun_mask = MaskManager.create_radial_gradient(
        photo.width,
        photo.height,
        center=(photo.width * 0.70, photo.height * 0.35),
        radius=float(min(photo.width, photo.height)) * 0.35,
        name="太阳附近",
    )
    editor.add_adjustment(
        HSLAdjustment(saturation=0.12, lightness=-0.03, color_range="blue"),
        mask=sun_mask,
    )
    editor.add_adjustment(GoldenHourEffect(0.22))

    with ProjectManager(store_dir) as manager:
        project = manager.create_project(name, editor)
        print(
            f"已创建工程：{project.id}，名称「{project.name}」，"
            f"历史 {project.history_length} 步，工作目录：{project.path}"
        )
        print(f"内容策略：{editor.guard.name}；已记录审计 {len(editor.audit_entries)} 条")

        # 创建工程后继续编辑，然后保存并导出；导出记录写入 SQLite
        editor.set_adjustment(exposure_id, ExposureAdjustment(0.35))
        editor.add_adjustment(SoftGlowEffect(0.18, threshold=0.62, radius=0.03))
        manager.save_editor(project.id, editor)
        export = manager.export_project(
            project.id, editor, output_path, quality=quality, save_state=False
        )
        print(
            f"已导出成片并记录：{export.output_path}，"
            f"SHA-256 {export.sha256[:12]}…，{export.width} x {export.height}，质量 {export.quality}"
        )

        # 从数据库 + 工程目录重新加载，历史 / 撤销重做 / 审计完整恢复
        loaded = manager.load_editor(project.id)
        print(
            f"已重新加载工程：节点 {len(loaded.nodes)} 个，"
            f"历史 {len(loaded.history_entries)} 步（当前位置 {loaded.history_index}），"
            f"可撤销 {loaded.can_undo} / 可重做 {loaded.can_redo}，"
            f"审计 {len(loaded.audit_entries)} 条（含被拒尝试 {sum(not entry.allowed for entry in loaded.audit_entries)} 条）"
        )
        print("节点：" + "，".join(node.adjustment.display_name for node in loaded.nodes))
        print(f"导出记录：{len(manager.list_exports(project.id))} 条")

        if dataset_dir is not None:
            dataset = TrainingDataset(dataset_dir)
            sample = manager.export_training_sample(
                project.id,
                dataset,
                feedback=Feedback(rating=rating, tags=tags, notes=notes),
                split=split,
            )
            print(
                f"已从工程导出训练样本：{sample.sample_id}（划分：{sample.split}），"
                f"索引：{dataset.samples_path}"
            )
            print(
                f"  原图：{sample.source.path}；成片：{sample.result.path}；"
                f"节点 {len(sample.nodes)} 个；蒙版 {len(sample.masks)} 个"
            )
            print("  说明：这里只记录训练数据；训练脚本、模型与训练由使用者自行实现。")
        print("说明：原始输入文件未被修改；工程保存的是原图副本、完整历史、审计与蒙版。")
    return project.id, Path(output_path)


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="第四阶段示例：内容守卫审计 + SQLite 工程保存/加载/导出 + 可选训练样本导出"
    )
    parser.add_argument("input", help="输入照片路径（只读使用）")
    parser.add_argument("output", help="成片输出路径（不能与输入相同）")
    parser.add_argument(
        "--store", default="build/projects_demo", help="工程存储根目录，默认 build/projects_demo"
    )
    parser.add_argument("--name", default="示例工程", help="工程名称，默认「示例工程」")
    parser.add_argument("--quality", type=int, default=95, help="JPEG/WebP 质量 1-100，默认 95")
    parser.add_argument("--dataset-dir", default=None, help="可选：从工程导出训练样本的数据集目录")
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
        run_project_workflow(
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
        ContentPolicyError,
        ProjectDataError,
        ProjectNotFoundError,
        StorageError,
        TrainingDataError,
        EditorError,
        OSError,
        ValueError,
    ) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
