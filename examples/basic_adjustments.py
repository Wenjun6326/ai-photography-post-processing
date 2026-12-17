"""第一阶段示例：读取照片 -> 调整曝光/对比度/饱和度 -> 导出成片。

示例使用非破坏性 API：原图只读、每次修改只记录调整节点，导出到新文件。

用法::

    python -m examples.basic_adjustments 输入照片.jpg 输出照片.jpg \
        --exposure 0.35 --contrast 0.12 --saturation 0.18

也可以直接运行 ``python examples/basic_adjustments.py ...``。
默认参数针对 ``examples/output/demo_synthetic_source.jpg`` 这张合成演示图选取，
对真实照片请根据画面自行调整。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_photography import (  # noqa: E402
    AdjustmentError,
    ContrastAdjustment,
    Editor,
    EditorError,
    ExposureAdjustment,
    ImageIOError,
    SaturationAdjustment,
    load_image,
)


def adjust_photo(
    input_path: str | Path,
    output_path: str | Path,
    *,
    exposure_ev: float = 0.35,
    contrast: float = 0.12,
    saturation: float = 0.18,
    quality: int = 95,
) -> Path:
    """读取照片，应用三个基础调整并导出到新文件。

    Args:
        input_path: 原始照片路径（只读使用）。
        output_path: 成片输出路径，后缀决定格式；不能与原图路径相同。
        exposure_ev: 曝光补偿（EV）。
        contrast: 对比度增量，范围 [-1, 1]。
        saturation: 饱和度增量，范围 [-1, 1]。
        quality: JPEG / WebP 质量，1-100。

    Returns:
        实际写出的成片路径。
    """
    photo = load_image(input_path)
    print(f"读取照片：{photo.width} x {photo.height}，格式 {photo.source_format}，位深 {photo.source_dtype}")

    # 1. 用只读原图创建编辑器。原始文件不会被打开写入，原始像素也不会被改动。
    editor = Editor(photo)

    # 2. 把三个调整作为独立节点加入非破坏性流水线。
    exposure_id = editor.add_adjustment(ExposureAdjustment(exposure_ev=exposure_ev))
    contrast_id = editor.add_adjustment(ContrastAdjustment(amount=contrast))
    saturation_id = editor.add_adjustment(SaturationAdjustment(amount=saturation))
    print(f"调整节点：曝光={exposure_id}，对比度={contrast_id}，饱和度={saturation_id}")

    # 3. 预览：从原图按节点顺序重新计算，不写文件。
    preview = editor.render()
    print(
        f"预览：{preview.width} x {preview.height}，"
        f"平均亮度 {float(preview.pixels.mean()):.4f}（仅内存，不写盘）"
    )

    # 4. 导出：导出到新文件；如果 output_path 与原图相同会抛出 SourceOverwriteError。
    written = editor.export(output_path, quality=quality)
    print(f"已导出成片：{written}")

    # 5. 操作历史保存在内存中，可随时撤销、重做、关闭单个效果或恢复原图。
    print("操作历史：")
    for index, entry in enumerate(editor.history_entries):
        marker = "→" if index == editor.history_index else " "
        print(f"  {marker} [{index}] {entry.action}")
    return written


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="AI Photography 第一阶段示例：曝光、对比度、饱和度调整并导出成片"
    )
    parser.add_argument("input", help="输入照片路径")
    parser.add_argument("output", help="输出照片路径（不能与输入相同）")
    parser.add_argument("--exposure", type=float, default=0.35, help="曝光补偿 EV，默认 0.35")
    parser.add_argument("--contrast", type=float, default=0.12, help="对比度增量 [-1, 1]，默认 0.12")
    parser.add_argument("--saturation", type=float, default=0.18, help="饱和度增量 [-1, 1]，默认 0.18")
    parser.add_argument("--quality", type=int, default=95, help="JPEG/WebP 质量 1-100，默认 95")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        adjust_photo(
            args.input,
            args.output,
            exposure_ev=args.exposure,
            contrast=args.contrast,
            saturation=args.saturation,
            quality=args.quality,
        )
    except (ImageIOError, AdjustmentError, EditorError, OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
