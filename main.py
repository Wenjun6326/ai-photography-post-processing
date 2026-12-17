"""AI Photography Post-Processing — 第一阶段命令行入口。

命令::

    python main.py edit 输入照片 输出照片 [--exposure 0.35] [--contrast 0.12] [--saturation 0.18]
    python main.py demo [--output-dir examples/output]

``edit`` 对任意支持的图片执行"曝光 + 对比度 + 饱和度"并导出新文件。
``demo`` 生成一张程序绘制的合成演示图（不是 AI 生成，也不是真实照片），
对同一套 API 做端到端演示。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from ai_photography import (
    AdjustmentError,
    ContrastAdjustment,
    Editor,
    EditorError,
    ExposureAdjustment,
    ImageIOError,
    SaturationAdjustment,
    load_image,
    save_image,
)
from examples.generate_sample import generate_sample_image


def _add_adjustment_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--exposure", type=float, default=0.35, help="曝光补偿 EV，默认 0.35")
    parser.add_argument("--contrast", type=float, default=0.12, help="对比度增量 [-1, 1]，默认 0.12")
    parser.add_argument("--saturation", type=float, default=0.18, help="饱和度增量 [-1, 1]，默认 0.18")


def _apply_basic_adjustments(
    input_path: Path,
    output_path: Path,
    *,
    exposure_ev: float,
    contrast: float,
    saturation: float,
    quality: int,
) -> Path:
    """读取照片，添加三个基础调整并导出；中间不写任何文件。"""
    photo = load_image(input_path)
    editor = Editor(photo)
    editor.add_adjustment(ExposureAdjustment(exposure_ev=exposure_ev))
    editor.add_adjustment(ContrastAdjustment(amount=contrast))
    editor.add_adjustment(SaturationAdjustment(amount=saturation))
    written = editor.export(output_path, quality=quality)

    print(f"输入：{input_path}（{photo.width} x {photo.height}，{photo.source_format} / {photo.source_dtype}）")
    print(f"调整：曝光 {exposure_ev:+.2f} EV，对比度 {contrast:+.2f}，饱和度 {saturation:+.2f}")
    print(f"输出：{written}（{editor.original.width} x {editor.original.height}，8 位）")
    print("操作历史：")
    for index, entry in enumerate(editor.history_entries):
        marker = "→" if index == editor.history_index else " "
        print(f"  {marker} [{index}] {entry.action}")
    return written


def _command_edit(args: argparse.Namespace) -> int:
    _apply_basic_adjustments(
        Path(args.input),
        Path(args.output),
        exposure_ev=args.exposure,
        contrast=args.contrast,
        saturation=args.saturation,
        quality=args.quality,
    )
    return 0


def _command_demo(args: argparse.Namespace) -> int:
    output_dir = Path(args.output_dir)
    source_path = output_dir / "demo_synthetic_source.jpg"
    output_path = output_dir / "demo_edited.jpg"

    print("提示：demo 使用的是程序绘制的合成演示图，不是 AI 生成图片，也不是真实照片。")
    sample = generate_sample_image(width=args.width, height=args.height)
    save_image(sample, source_path, quality=95)
    source_bytes = source_path.read_bytes()
    print(f"已生成合成演示原图：{source_path}")
    _apply_basic_adjustments(
        source_path,
        output_path,
        exposure_ev=args.exposure,
        contrast=args.contrast,
        saturation=args.saturation,
        quality=args.quality,
    )
    if source_path.read_bytes() != source_bytes:
        raise EditorError("导出后演示原图的字节内容发生了变化，违反非破坏性要求。")
    print("原图保护检查通过：导出后原图文件字节未变化。")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python main.py",
        description="AI Photography Post-Processing（第一阶段 MVP）：真实照片，真实后期",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    edit_parser = subparsers.add_parser("edit", help="调整一张照片并导出成片")
    edit_parser.add_argument("input", help="输入照片路径")
    edit_parser.add_argument("output", help="输出照片路径（不能与输入相同）")
    _add_adjustment_arguments(edit_parser)
    edit_parser.add_argument("--quality", type=int, default=95, help="JPEG/WebP 质量 1-100，默认 95")
    edit_parser.set_defaults(handler=_command_edit)

    demo_parser = subparsers.add_parser("demo", help="生成合成演示图并运行完整链路")
    demo_parser.add_argument("--output-dir", default="examples/output", help="演示输出目录")
    demo_parser.add_argument("--width", type=int, default=1200, help="演示图宽度，默认 1200")
    demo_parser.add_argument("--height", type=int, default=800, help="演示图高度，默认 800")
    _add_adjustment_arguments(demo_parser)
    demo_parser.add_argument("--quality", type=int, default=95, help="JPEG/WebP 质量 1-100，默认 95")
    demo_parser.set_defaults(handler=_command_demo)
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except (ImageIOError, AdjustmentError, EditorError, OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
