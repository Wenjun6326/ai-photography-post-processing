"""AI Photography Post-Processing — 命令行入口（第二阶段）。

命令::

    python main.py edit 输入照片 输出照片 [选项]
    python main.py demo [选项]

``edit`` 读取照片、添加可选的非破坏性调整并导出新文件。默认包含曝光、对比度、
饱和度三个基础调整；新增第二阶段选项仅在传入非中性值时添加：

    --temperature / --tint            白平衡（色温 / 色调，[-1, 1]）
    --highlights / --shadows          高光与阴影（[-1, 1]）
    --hsl-hue / --hsl-saturation / --hsl-lightness / --hsl-range
                                      HSL 调整（色相 [-180,180]，其余 [-1,1]）
    --curve "0:0,0.25:0.2,0.75:0.8,1:1"
                                      RGB 主曲线控制点（x:y 列表）

``demo`` 生成一张程序绘制的合成演示图（不是 AI 生成，也不是真实照片），
并额外示范白平衡、高光/阴影、曲线以及带渐变蒙版的局部 HSL 调整。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Callable

from ai_photography import (
    AdjustmentError,
    ContrastAdjustment,
    CurvesAdjustment,
    Editor,
    EditorError,
    ExposureAdjustment,
    HighlightsShadowsAdjustment,
    HSLAdjustment,
    ImageIOError,
    MaskManager,
    SaturationAdjustment,
    WhiteBalanceAdjustment,
    load_image,
    save_image,
)
from examples.generate_sample import generate_sample_image


def _add_adjustment_arguments(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--exposure", type=float, default=0.35, help="曝光补偿 EV，默认 0.35")
    parser.add_argument("--contrast", type=float, default=0.12, help="对比度增量 [-1, 1]，默认 0.12")
    parser.add_argument("--saturation", type=float, default=0.18, help="饱和度增量 [-1, 1]，默认 0.18")
    parser.add_argument("--temperature", type=float, default=0.0, help="色温偏移 [-1, 1]，默认 0（不添加白平衡）")
    parser.add_argument("--tint", type=float, default=0.0, help="色调（绿-洋红）偏移 [-1, 1]，默认 0")
    parser.add_argument("--highlights", type=float, default=0.0, help="高光增量 [-1, 1]，默认 0（不添加高光/阴影）")
    parser.add_argument("--shadows", type=float, default=0.0, help="阴影增量 [-1, 1]，默认 0")
    parser.add_argument("--hsl-hue", type=float, default=0.0, help="HSL 色相旋转，范围 [-180, 180] 度")
    parser.add_argument("--hsl-saturation", type=float, default=0.0, help="HSL 饱和度增量 [-1, 1]")
    parser.add_argument("--hsl-lightness", type=float, default=0.0, help="HSL 明度增量 [-1, 1]")
    parser.add_argument(
        "--hsl-range",
        choices=HSLAdjustment.ALLOWED_COLOR_RANGES,
        default="all",
        help="HSL 作用的颜色范围，默认 all",
    )
    parser.add_argument(
        "--curve",
        type=_parse_curve_points,
        default=None,
        metavar="x:y,x:y,...",
        help='RGB 主曲线控制点，例如 "0:0,0.25:0.2,0.75:0.8,1:1"；默认不添加曲线',
    )


def _parse_curve_points(value: str) -> tuple[tuple[float, float], ...]:
    """解析命令行曲线参数 ``x:y,x:y,...`` 并返回规范化控制点。"""
    points: list[tuple[float, float]] = []
    for entry in value.split(","):
        entry = entry.strip()
        if not entry:
            continue
        parts = entry.split(":")
        if len(parts) != 2:
            raise argparse.ArgumentTypeError(
                f"曲线控制点格式错误：{entry!r}；应为 x:y，例如 0:0,0.5:0.6,1:1。"
            )
        try:
            points.append((float(parts[0]), float(parts[1])))
        except ValueError as exc:
            raise argparse.ArgumentTypeError(f"曲线控制点不是数值：{entry!r}。") from exc
    if not points:
        raise argparse.ArgumentTypeError("曲线至少需要一个 x:y 控制点。")
    try:
        return CurvesAdjustment(master=tuple(points)).master
    except AdjustmentError as exc:
        raise argparse.ArgumentTypeError(f"曲线控制点无效：{exc}") from exc


def _add_configured_adjustments(editor: Editor, args: argparse.Namespace) -> None:
    """按命令行选项添加调整节点；中性选项不产生额外节点。"""
    editor.add_adjustment(ExposureAdjustment(exposure_ev=args.exposure))
    editor.add_adjustment(ContrastAdjustment(amount=args.contrast))
    editor.add_adjustment(SaturationAdjustment(amount=args.saturation))

    if args.temperature != 0.0 or args.tint != 0.0:
        editor.add_adjustment(
            WhiteBalanceAdjustment(temperature=args.temperature, tint=args.tint)
        )
    if args.highlights != 0.0 or args.shadows != 0.0:
        editor.add_adjustment(
            HighlightsShadowsAdjustment(highlights=args.highlights, shadows=args.shadows)
        )
    if args.hsl_hue != 0.0 or args.hsl_saturation != 0.0 or args.hsl_lightness != 0.0:
        editor.add_adjustment(
            HSLAdjustment(
                hue_shift=args.hsl_hue,
                saturation=args.hsl_saturation,
                lightness=args.hsl_lightness,
                color_range=args.hsl_range,
            )
        )
    if args.curve is not None:
        editor.add_adjustment(CurvesAdjustment(master=args.curve))


def _add_demo_stage2_adjustments(editor: Editor, width: int, height: int) -> None:
    """演示第二阶段能力：全局白平衡、高光/阴影、曲线，以及渐变蒙版局部 HSL。"""
    editor.add_adjustment(WhiteBalanceAdjustment(temperature=0.08, tint=0.02))
    editor.add_adjustment(HighlightsShadowsAdjustment(highlights=-0.25, shadows=0.18))
    editor.add_adjustment(
        CurvesAdjustment(
            master=((0.0, 0.0), (0.25, 0.23), (0.5, 0.5), (0.75, 0.79), (1.0, 1.0))
        )
    )
    # 线性渐变：地平线处权重 0，向上到画面顶部权重 1；权重为 0 的起点在前。
    horizon = max(1, int(round(height * 0.57)))
    sky_mask = MaskManager.create_linear_gradient(
        width, height, start=(width // 2, horizon), end=(width // 2, 0), name="天空渐变"
    )
    editor.add_adjustment(
        HSLAdjustment(saturation=0.20, lightness=-0.03, color_range="blue"),
        mask=sky_mask,
    )


def _run_edit(
    input_path: Path,
    output_path: Path,
    *,
    quality: int,
    add_adjustments: Callable[[Editor], None],
) -> Path:
    """读取、编辑并导出；所有调整构建完成后才渲染与写盘。"""
    photo = load_image(input_path)
    editor = Editor(photo)
    add_adjustments(editor)
    written = editor.export(output_path, quality=quality)

    print(f"输入：{input_path}（{photo.width} x {photo.height}，{photo.source_format} / {photo.source_dtype}）")
    print("调整节点：" + "，".join(node.adjustment.display_name for node in editor.nodes))
    for node in editor.nodes:
        if node.mask is not None:
            print(f"  局部调整：{node.adjustment.display_name} 使用蒙版「{node.mask.name or '未命名'}」")
    print(f"输出：{written}（{editor.original.width} x {editor.original.height}，8 位）")
    print("操作历史：")
    for index, entry in enumerate(editor.history_entries):
        marker = "→" if index == editor.history_index else " "
        print(f"  {marker} [{index}] {entry.action}")
    return written


def _command_edit(args: argparse.Namespace) -> int:
    _run_edit(
        Path(args.input),
        Path(args.output),
        quality=args.quality,
        add_adjustments=lambda editor: _add_configured_adjustments(editor, args),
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

    def add_adjustments(editor: Editor) -> None:
        _add_configured_adjustments(editor, args)
        # 演示额外加入固定展示项；若命令行已显式加入同类调整，两者会按顺序叠加。
        _add_demo_stage2_adjustments(editor, sample.width, sample.height)

    _run_edit(source_path, output_path, quality=args.quality, add_adjustments=add_adjustments)
    if source_path.read_bytes() != source_bytes:
        raise EditorError("导出后演示原图的字节内容发生了变化，违反非破坏性要求。")
    print("原图保护检查通过：导出后原图文件字节未变化。")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="python main.py",
        description="AI Photography Post-Processing（真实照片，真实后期）：非生成式照片后期工具",
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    edit_parser = subparsers.add_parser("edit", help="调整一张照片并导出成片")
    edit_parser.add_argument("input", help="输入照片路径")
    edit_parser.add_argument("output", help="输出照片路径（不能与输入相同）")
    _add_adjustment_arguments(edit_parser)
    edit_parser.add_argument("--quality", type=int, default=95, help="JPEG/WebP 质量 1-100，默认 95")
    edit_parser.set_defaults(handler=_command_edit)

    demo_parser = subparsers.add_parser("demo", help="生成合成演示图并运行完整链路（含蒙版局部调整）")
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
