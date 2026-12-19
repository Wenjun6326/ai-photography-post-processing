"""第八阶段示例：自动蒙版与局部规划（启发式 + 可插拔模型蒙版）。

"根据照片自主使用蒙版"的一条完整链路：

1. 读取照片（只读），``AutoMaskPlanner`` 自动检测区域：
   * 默认：启发式（无模型）——天空颜色 / 植被色相 / 暗部前景；黑白照片只用暗部前景，
     不做彩色处理；
   * 可选：``--provider-dir`` 读取外部模型 / 手工蒙版（``sky.png`` / ``plant.png`` /
     ``foreground.png`` / ``building.png``），缺的类别可按开关回退启发式；
2. 自动生成 :class:`AutoEditPlan`：柔和基底 + 只作用于对应区域的局部节点；
3. 可先 ``--dry-run`` 预览计划，并可 ``--mask-dir`` 把检测到的蒙版保存为 16 位 PNG；
4. 应用计划时先经过内容守卫预检，再逐节点写入 Editor（历史 / 审计 / 导出）；
   可选导出训练样本（含蒙版，只记录数据，不训练模型）。

用法::

    python -m examples.auto_mask_workflow examples/output/demo_synthetic_source.jpg \\
        build/auto_demo.jpg --mask-dir build/auto_demo_masks
    python -m examples.auto_mask_workflow build/architecture/IMG_20261030_150643_677.jpg \\
        build/auto_arch.jpg
    # 只看自动检测与计划，不写成品（可同时保存蒙版）
    python -m examples.auto_mask_workflow 输入照片.jpg --dry-run --mask-dir build/masks_out
    # 使用外部模型蒙版；缺失的天空 / 植被 / 前景可回退启发式，建筑不猜
    python -m examples.auto_mask_workflow 输入照片.jpg 成片.jpg --provider-dir build/model_masks
    python -m examples.auto_mask_workflow examples/output/demo_synthetic_source.jpg \\
        build/auto_demo.jpg --dataset-dir build/auto_training --rating 4 \\
        --tags auto-mask,sky --split train

边界：自动规划只决定"用哪个已有非生成式效果、作用在哪些已有像素上"，不替换天空、
不生成 / 删除物体、不重绘；启发式不是语义分割，亮山脊 / 亮建筑可能被并入天空，
可用模型或外部蒙版替换；黑白照片不会自动上色。详见 ``docs/auto-masks.md``。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_photography import (  # noqa: E402
    ALLOWED_BW_PRESETS,
    AdjustmentError,
    AutoMaskPlanner,
    ContentPolicyError,
    DirectoryMaskProvider,
    Editor,
    EditorError,
    Feedback,
    ImageAnalyzer,
    ImageIOError,
    MaskError,
    MaskManager,
    TrainingDataError,
    TrainingDataset,
    apply_auto_plan,
    load_image,
)


def _save_masks(plan, mask_dir: str | Path) -> tuple[Path, ...]:
    """把检测到的区域蒙版保存为 16 位 PNG（文件名 = 区域 key，可直接作为外部蒙版复用）。"""
    directory = Path(mask_dir)
    directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for region in plan.regions:
        path = directory / f"{region.key}.png"
        MaskManager.save(region.mask, path)
        written.append(path.resolve())
    return tuple(written)


def run_auto_workflow(
    input_path: str | Path,
    output_path: str | Path | None = None,
    *,
    strength: float = 1.0,
    monochrome: bool | None = None,
    bw_filter: str = "neutral",
    provider_dir: str | Path | None = None,
    fallback_to_heuristic: bool = True,
    mask_dir: str | Path | None = None,
    dry_run: bool = False,
    quality: int = 95,
    bit_depth: int = 8,
    dataset_dir: str | Path | None = None,
    rating: int | None = None,
    tags: tuple[str, ...] = (),
    notes: str = "",
    split: str = "unspecified",
) -> dict[str, Any]:
    """运行自动蒙版规划并导出；返回计划、节点与前后分析。

    Args:
        input_path: 输入照片路径（只读）。
        output_path: 成片输出路径；``dry_run=True`` 时可为 None。
        strength: 整体强度 [0, 1.5]，默认 1.0。
        monochrome: 可选布尔覆盖：None 按图像彩度自动判定；True 强制走黑白局部方案；
            False 强制走彩色方案。
        bw_filter: 黑白通道混合滤镜预设（``neutral`` / ``red_filter`` / ``orange_filter`` /
            ``yellow_filter`` / ``green_filter``），默认 ``neutral``。
        provider_dir: 可选外部蒙版目录；提供时优先使用目录中的蒙版。
        fallback_to_heuristic: 外部 / 模型提供器缺类别或失败时是否回退启发式。
        mask_dir: 可选：把检测到的区域蒙版保存到该目录（16 位 PNG）。
        dry_run: 只检测并打印计划 / 保存蒙版，不写成品、不应用节点。
        quality: JPEG / WebP 质量 1–100。
        bit_depth: 导出位深 8（默认）或 16（仅限 PNG/TIFF）。
        dataset_dir: 可选：训练数据集目录（只记录，不训练）。
        rating / tags / notes / split: 训练样本反馈字段。

    Returns:
        含 ``plan``、``node_ids``、``output_path``、``mask_paths``、``sample_id``、
        ``before`` / ``after`` 分析（dry-run 时 ``after`` 为 None）的字典。

    Raises:
        MaskError: 外部蒙版目录 / 文件不可用。
        ImageIOError / AdjustmentError / ContentPolicyError / EditorError /
        TrainingDataError / OSError / ValueError: 读写、计划、守卫、训练或导出失败。
    """
    # 先做输出路径校验，参数错误时快速失败、不读取 / 渲染图片，也不写任何文件。
    if not dry_run:
        if output_path is None:
            raise EditorError("未指定输出路径；如果只想预览计划，请使用 --dry-run。")
        input_resolved = Path(input_path).expanduser().resolve()
        output_resolved = Path(output_path).expanduser().resolve()
        if input_resolved == output_resolved:
            raise EditorError("输出路径不能与输入相同（非破坏性：不得覆盖原图）。")

    photo = load_image(input_path)
    provider = DirectoryMaskProvider(provider_dir) if provider_dir is not None else None
    planner = AutoMaskPlanner(
        provider=provider, fallback_to_heuristic=fallback_to_heuristic
    )
    plan = planner.plan(
        photo,
        strength=strength,
        monochrome=monochrome,
        bw_filter=bw_filter,
    )

    print(f"照片：{Path(input_path).resolve()}（{photo.width} × {photo.height}）")
    for line in plan.describe_lines():
        print(line)

    mask_paths: tuple[Path, ...] = ()
    if mask_dir is not None:
        mask_paths = _save_masks(plan, mask_dir)
        if mask_paths:
            print("已保存蒙版：" + "，".join(str(path) for path in mask_paths))
        else:
            print("没有检测到可用区域，未保存蒙版。")

    if dry_run:
        print("dry-run：未写成品、未修改原图、未向 Editor 写入节点。")
        return {
            "plan": plan,
            "node_ids": [],
            "output_path": None,
            "mask_paths": mask_paths,
            "sample_id": None,
            "before": None,
            "after": None,
        }

    analyzer = ImageAnalyzer()
    before = analyzer.analyze(photo, include_histograms=False)
    editor = Editor(photo)
    node_ids = apply_auto_plan(editor, plan)
    written = Path(
        editor.export(output_path, quality=quality, bit_depth=bit_depth)
    ).resolve()
    after = analyzer.analyze(editor.render(), include_histograms=False)

    print("应用节点：" + " → ".join(node.adjustment.display_name for node in editor.nodes))
    print(
        f"其中带蒙版节点：{sum(1 for node in editor.nodes if node.mask is not None)} / "
        f"{len(editor.nodes)}；原图未修改。"
    )
    print(f"成片：{written}（{photo.width} × {photo.height}，{bit_depth} 位，质量 {quality}）")
    print(
        f"分析对比：平均亮度 {before.tone.mean_luminance:.3f} → {after.tone.mean_luminance:.3f}；"
        f"暗部裁切 {before.tone.dark_clipped_fraction:.2%} → {after.tone.dark_clipped_fraction:.2%}；"
        f"亮部裁切 {before.tone.bright_clipped_fraction:.2%} → {after.tone.bright_clipped_fraction:.2%}"
    )

    sample_id: str | None = None
    if dataset_dir is not None:
        dataset = TrainingDataset(dataset_dir)
        sample = dataset.add_sample(
            editor,
            feedback=Feedback(rating=rating, tags=tuple(tags), notes=notes),
            split=split,
        )
        sample_id = sample.sample_id
        print(
            f"训练样本：{sample.sample_id}（split={sample.split}，节点 {len(sample.nodes)} 个，"
            f"蒙版 {len(sample.masks)} 个）→ {dataset.samples_path}"
        )
        print("说明：只记录训练数据；模型训练、审美学习由使用者自行实施。")
    else:
        print("未提供 --dataset-dir：不记录训练样本。")

    return {
        "plan": plan,
        "node_ids": list(node_ids),
        "output_path": str(written),
        "mask_paths": mask_paths,
        "sample_id": sample_id,
        "before": before,
        "after": after,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="第八阶段示例：根据照片自动选择蒙版与局部调整（启发式 + 外部模型蒙版；非生成式）"
    )
    parser.add_argument("input", help="输入照片路径（只读使用）")
    parser.add_argument(
        "output",
        nargs="?",
        default=None,
        help="成片输出路径（不能与输入相同；--dry-run 时可省略）",
    )
    parser.add_argument("--strength", type=float, default=1.0, help="整体力度 [0, 1.5]，默认 1.0")
    parser.add_argument(
        "--monochrome",
        action="store_true",
        help="强制将照片按黑白局部方案处理（使用黑白通道混合器 + 暗部前景局部托举）",
    )
    parser.add_argument(
        "--bw-filter",
        choices=ALLOWED_BW_PRESETS,
        default="neutral",
        help="黑白通道混合滤镜预设（neutral / red_filter / orange_filter / yellow_filter / green_filter），默认 neutral",
    )
    parser.add_argument(
        "--provider-dir",
        default=None,
        help="可选：外部模型 / 手工蒙版目录（sky.png / plant.png / foreground.png / building.png 等）",
    )
    parser.add_argument(
        "--no-heuristic-fallback",
        action="store_true",
        help="外部提供器缺失类别时，不回退启发式（建筑本来就没有启发式）",
    )
    parser.add_argument(
        "--mask-dir",
        default=None,
        help="可选：把自动检测到的区域蒙版保存到该目录（16 位 PNG；可复用为 --provider-dir）",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="只检测并打印自动计划 / 保存蒙版，不写成品、不应用节点",
    )
    parser.add_argument("--quality", type=int, default=95, help="JPEG / WebP 质量 1-100，默认 95")
    parser.add_argument("--bit-depth", type=int, choices=(8, 16), default=8, help="导出位深：8（默认）或 16（仅限 PNG/TIFF）")
    parser.add_argument("--dataset-dir", default=None, help="可选：训练数据集目录（只记录，不训练）")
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
        run_auto_workflow(
            args.input,
            args.output,
            strength=args.strength,
            monochrome=True if args.monochrome else None,
            bw_filter=args.bw_filter,
            provider_dir=args.provider_dir,
            fallback_to_heuristic=not args.no_heuristic_fallback,
            mask_dir=args.mask_dir,
            dry_run=args.dry_run,
            quality=args.quality,
            bit_depth=args.bit_depth,
            dataset_dir=args.dataset_dir,
            rating=args.rating,
            tags=tags,
            notes=args.notes,
            split=args.split,
        )
    except (
        ImageIOError,
        AdjustmentError,
        ContentPolicyError,
        EditorError,
        MaskError,
        TrainingDataError,
        OSError,
        ValueError,
    ) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
