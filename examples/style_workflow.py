"""第六 / 七阶段示例：柔和写实的风格预设、偏好覆盖与天空调色。

演示内容：

1. 读取照片并做基础分析（不修改原图）；
2. 用一个风格预设（自然 / 鲜明 / 浓郁 / 暖阳 / 电影 / 通透 / 戏剧 / 胶片柔调）+ 力度 +
   个人偏好（自然饱和度 / 柔和对比 / 暖度 / 光晕 / 植被 / 阳光）生成一组普通编辑节点；
   第七阶段起，预设以胶片柔调 + OKLab 自然饱和度为基础，避免死黑与油腻；
3. 可选叠加天空色调（用线性渐变天空蒙版限制在画面上方，不替换云层或生成天空）；
4. 导出成片、对比前后启发式统计；可选把当前编辑记录为训练样本（只记录，不训练）。

用法::

    python -m examples.style_workflow 输入照片.jpg 成片.jpg --look golden
    python -m examples.style_workflow 输入照片.jpg 成片.jpg --look filmic
    python -m examples.style_workflow 输入照片.jpg 成片.jpg --look rich \\
        --strength 1.1 --saturation-bias 0.12 --contrast-bias 0.08
    python -m examples.style_workflow examples/output/demo_synthetic_source.jpg \\
        build/style_demo.jpg --look golden --sky-tone 0.7 \\
        --dataset-dir build/style_training --rating 4 --tags golden,sky --split train

注意：本示例不调用 LLM、不做审美学习、不训练模型；太阳是程序化光照，天空是已有像素
的色调处理，植被是已有绿色的选择性增强，胶片柔调 / 自然饱和度只改影调与色彩；不新增 /
替换物体，不生成式重绘。感知柔化不是训练出的审美模型，依据见 docs/research/perceptual-soft-looks.md。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Any

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_photography import (  # noqa: E402
    AdjustmentError,
    ContentPolicyError,
    Editor,
    EditorError,
    Feedback,
    ImageAnalyzer,
    ImageIOError,
    MaskManager,
    SkyToneEffect,
    StylePreference,
    TrainingDataError,
    TrainingDataset,
    apply_look,
    get_look,
    load_image,
    look_names,
)


def run_style_workflow(
    input_path: str | Path,
    output_path: str | Path,
    *,
    look: str = "golden",
    strength: float = 1.0,
    saturation_bias: float = 0.0,
    contrast_bias: float = 0.0,
    warmth_bias: float = 0.0,
    glow_bias: float = 0.0,
    foliage_bias: float = 0.0,
    sunlight_bias: float = 0.0,
    sky_tone: float = 0.0,
    sky_horizon: float = 0.57,
    quality: int = 95,
    bit_depth: int = 8,
    dataset_dir: str | Path | None = None,
    rating: int | None = None,
    tags: tuple[str, ...] = (),
    notes: str = "",
    split: str = "unspecified",
) -> dict[str, Any]:
    """应用风格预设 + 偏好 + 可选天空调色并导出，返回预览统计与节点信息。

    Raises:
        AdjustmentError / ImageIOError / EditorError / TrainingDataError / OSError /
        ValueError：参数、读写、训练记录或导出失败。
    """
    photo = load_image(input_path)
    editor = Editor(photo)
    analyzer = ImageAnalyzer()
    preference = StylePreference(
        saturation=saturation_bias,
        contrast=contrast_bias,
        warmth=warmth_bias,
        glow=glow_bias,
        foliage=foliage_bias,
        sunlight=sunlight_bias,
    )
    before = analyzer.analyze(photo, include_histograms=False)
    node_ids = apply_look(editor, look, strength=strength, preference=preference)
    if sky_tone > 0.0:
        sky_mask = MaskManager.create_linear_gradient(
            photo.width,
            photo.height,
            start=(photo.width * 0.5, photo.height * sky_horizon),
            end=(photo.width * 0.5, 0.0),
            name="天空渐变",
        )
        node_ids = node_ids + (
            editor.add_adjustment(SkyToneEffect(strength=sky_tone, horizon=sky_horizon), mask=sky_mask),
        )
    written = Path(editor.export(output_path, quality=quality, bit_depth=bit_depth)).resolve()
    after = analyzer.analyze(editor.render(), include_histograms=False)
    preset = get_look(look)

    print(f"风格预设：{preset.name}（{preset.display_name}），力度 {strength:.2f}")
    print(
        "个人偏好："
        + "，".join(
            f"{name}={value:+.2f}" for name, value in preference.to_dict().items() if value != 0.0
        )
        + ("（无）" if all(value == 0.0 for value in preference.to_dict().values()) else "")
    )
    print("应用节点：" + " → ".join(node.adjustment.display_name for node in editor.nodes))
    print(f"成片：{written}（{photo.width} x {photo.height}，{bit_depth} 位，质量 {quality}）")
    print(
        f"分析对比：平均亮度 {before.tone.mean_luminance:.3f} → {after.tone.mean_luminance:.3f}；"
        f"平均饱和度 {before.color.mean_saturation:.3f} → {after.color.mean_saturation:.3f}；"
        f"亮部通道裁切 {before.tone.bright_clipped_fraction:.2%} → {after.tone.bright_clipped_fraction:.2%}"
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
        "look": preset.name,
        "strength": strength,
        "preference": preference.to_dict(),
        "node_ids": list(node_ids),
        "output_path": str(written),
        "sample_id": sample_id,
        "before": before,
        "after": after,
    }


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="第六 / 七阶段示例：柔和写实风格预设 + 用户偏好 + 可选天空调色（非生成式、不训练模型）"
    )
    parser.add_argument("input", help="输入照片路径（只读使用）")
    parser.add_argument("output", help="成片输出路径（不能与输入相同）")
    parser.add_argument("--look", choices=look_names(), default="golden", help="风格预设，默认 golden")
    parser.add_argument("--strength", type=float, default=1.0, help="整体力度 [0, 1.5]，默认 1.0")
    for flag, label in (
        ("saturation", "自然饱和度"),
        ("contrast", "胶片柔调中段对比"),
        ("warmth", "暖度"),
        ("glow", "光晕"),
        ("foliage", "植被"),
        ("sunlight", "阳光"),
    ):
        parser.add_argument(
            f"--{flag}-bias",
            type=float,
            default=0.0,
            help=f"个人偏好：{label}增量 [-0.5, 0.5]，默认 0",
        )
    parser.add_argument(
        "--sky-tone",
        type=float,
        default=0.0,
        help="可选：天空色调强度 [0, 1]；用线性渐变天空蒙版限制在画面上方（不替换天空）",
    )
    parser.add_argument("--sky-horizon", type=float, default=0.57, help="天空渐变地平线位置 [0,1]，默认 0.57")
    parser.add_argument("--quality", type=int, default=95, help="JPEG / WebP 质量 1-100，默认 95")
    parser.add_argument("--bit-depth", type=int, choices=(8, 16), default=8, help="导出位深：8（默认）或 16（仅限 PNG/TIFF）")
    parser.add_argument("--dataset-dir", default=None, help="可选：训练数据集目录")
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
        run_style_workflow(
            args.input,
            args.output,
            look=args.look,
            strength=args.strength,
            saturation_bias=args.saturation_bias,
            contrast_bias=args.contrast_bias,
            warmth_bias=args.warmth_bias,
            glow_bias=args.glow_bias,
            foliage_bias=args.foliage_bias,
            sunlight_bias=args.sunlight_bias,
            sky_tone=args.sky_tone,
            sky_horizon=args.sky_horizon,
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
        TrainingDataError,
        OSError,
        ValueError,
    ) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
