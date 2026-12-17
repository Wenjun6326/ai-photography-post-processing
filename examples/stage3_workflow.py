"""第三阶段端到端示例：基础分析 + 氛围 / 光照效果 + 可选训练样本记录。

流程：

1. 用 ``ImageAnalyzer`` 对原图做不依赖大模型的基础分析；
2. 用非生成式效果（薄雾、黄金时刻、柔光辉光等）调整，并导出成片；
3. 可选：把原图、成片、完整编辑节点、分析快照和用户反馈记录为一个训练样本
   （``TrainingDataset``，JSONL + 文件目录）。当前阶段只记录数据，不训练模型。

用法::

    python -m examples.stage3_workflow 输入照片.jpg 成片.jpg
    python -m examples.stage3_workflow 输入照片.jpg 成片.jpg \\
        --mist 0.2 --golden-hour 0.25 --glow 0.2 \\
        --dataset-dir build/training_demo --rating 4 --tags warm,haze --notes "示例反馈"

合成演示图不是 AI 生成，也不是真实照片。示例中的默认效果强度仅用于演示，
对真实照片请按画面调整或使用 Python API 自行组合。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_photography import (  # noqa: E402
    AerialPerspectiveEffect,
    AdjustmentError,
    AnalysisError,
    Editor,
    EditorError,
    Feedback,
    GoldenHourEffect,
    ImageAnalyzer,
    ImageIOError,
    MistEffect,
    SoftGlowEffect,
    TrainingDataError,
    TrainingDataset,
    load_image,
)


def analyze_and_enhance(
    input_path: str | Path,
    output_path: str | Path,
    *,
    mist: float = 0.18,
    golden_hour: float = 0.25,
    glow: float = 0.20,
    aerial_perspective: float = 0.08,
    dataset_dir: str | Path | None = None,
    rating: int | None = None,
    tags: tuple[str, ...] = (),
    notes: str = "",
    split: str = "unspecified",
    quality: int = 95,
) -> Path:
    """分析原图、应用氛围效果并导出；可选写入一个训练样本。

    Args:
        input_path: 原始照片路径（只读使用）。
        output_path: 成片输出路径（不能与原图相同）。
        mist / golden_hour / glow / aerial_perspective: 四个氛围效果的强度 [0, 1]。
        dataset_dir: 可选；提供时在该目录创建 / 追加训练数据集样本。
        rating: 可选 1-5 星人工评分（仅在提供 dataset_dir 时写入）。
        tags: 可选反馈标签（仅在提供 dataset_dir 时写入）。
        notes: 可选反馈备注（仅在提供 dataset_dir 时写入）。
        split: 数据集划分（仅提供 dataset_dir 时写入）。
        quality: JPEG / WebP 质量 1-100。

    Returns:
        写出的成片路径。

    Raises:
        ImageIOError / AdjustmentError / AnalysisError / TrainingDataError / ValueError / OSError。
    """
    photo = load_image(input_path)
    report = ImageAnalyzer().analyze(photo, include_histograms=False)
    print(
        f"原图分析：{photo.width} x {photo.height}，平均亮度 {report.tone.mean_luminance:.4f}，"
        f"平均饱和度 {report.color.mean_saturation:.4f}，"
        f"锐度 {report.quality.sharpness_laplacian_variance:.6f}，"
        f"噪声 sigma 估计 {report.quality.noise_sigma_estimate:.6f}"
    )

    editor = Editor(photo)
    editor.add_adjustment(AerialPerspectiveEffect(amount=aerial_perspective))
    editor.add_adjustment(MistEffect(intensity=mist, height=0.60, seed=7))
    editor.add_adjustment(GoldenHourEffect(strength=golden_hour))
    editor.add_adjustment(SoftGlowEffect(strength=glow, threshold=0.60, radius=0.03))

    written = editor.export(output_path, quality=quality)
    print(f"已导出成片：{written}")
    print("编辑节点：" + "，".join(node.adjustment.display_name for node in editor.nodes))

    if dataset_dir is not None:
        dataset = TrainingDataset(dataset_dir)
        sample = dataset.add_sample(
            editor,
            feedback=Feedback(rating=rating, tags=tags, notes=notes),
            analysis=report,
            split=split,
        )
        print(
            f"已记录训练样本：{sample.sample_id}（划分：{sample.split}），"
            f"索引：{dataset.samples_path}"
        )
        print(
            f"  原图：{sample.source.path}；成片：{sample.result.path}；"
            f"节点 {len(sample.nodes)} 个；蒙版 {len(sample.masks)} 个"
        )
        print("  说明：这里只记录数据，不训练模型；训练脚本可读取 samples.jsonl。")
    return written


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="第三阶段示例：图像分析 + 非生成式氛围效果 + 可选训练数据记录"
    )
    parser.add_argument("input", help="输入照片路径")
    parser.add_argument("output", help="输出照片路径（不能与输入相同）")
    parser.add_argument("--mist", type=float, default=0.18, help="薄雾强度 [0,1]，默认 0.18")
    parser.add_argument("--golden-hour", type=float, default=0.25, help="黄金时刻强度 [0,1]，默认 0.25")
    parser.add_argument("--glow", type=float, default=0.20, help="柔光辉光强度 [0,1]，默认 0.20")
    parser.add_argument(
        "--aerial-perspective", type=float, default=0.08, help="空气透视强度 [0,1]，默认 0.08"
    )
    parser.add_argument("--quality", type=int, default=95, help="JPEG/WebP 质量 1-100，默认 95")
    parser.add_argument("--dataset-dir", default=None, help="可选：训练数据集根目录")
    parser.add_argument("--rating", type=int, default=None, help="可选：1-5 星评分")
    parser.add_argument("--tags", default="", help="可选：逗号分隔的反馈标签")
    parser.add_argument("--notes", default="", help="可选：反馈备注")
    parser.add_argument(
        "--split",
        choices=("unspecified", "train", "validation", "test"),
        default="unspecified",
        help="可选：数据集划分，默认 unspecified",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    tags = tuple(tag.strip() for tag in args.tags.split(",") if tag.strip())
    try:
        analyze_and_enhance(
            args.input,
            args.output,
            mist=args.mist,
            golden_hour=args.golden_hour,
            glow=args.glow,
            aerial_perspective=args.aerial_perspective,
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
        AnalysisError,
        EditorError,
        TrainingDataError,
        OSError,
        ValueError,
    ) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
