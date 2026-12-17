"""第二阶段示例：全局扩展调整 + 渐变蒙版的局部 HSL 调整。

演示内容：

1. 读取照片（原图只读）；
2. 全局添加白平衡、高光与阴影、RGB 曲线；
3. 用 ``MaskManager.create_linear_gradient`` 创建"顶部天空 → 地平线"的渐变蒙版；
4. 只为天空区域添加 HSL 调整（饱和度、明度、蓝色范围）；
5. 导出成片，并可选择把蒙版保存为 16 位 PNG / TIFF。

用法::

    python -m examples.local_adjustments 输入照片.jpg 输出照片.jpg \\
        --mask-output sky_mask.png

在合成演示图上运行::

    python -m examples.local_adjustments examples/output/demo_synthetic_source.jpg \\
        examples/output/demo_local_edited.jpg --mask-output examples/output/demo_sky_mask.png

合成演示图由程序绘制，不是 AI 生成，也不是真实照片。
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_photography import (  # noqa: E402
    AdjustmentError,
    CurvesAdjustment,
    Editor,
    EditorError,
    HighlightsShadowsAdjustment,
    HSLAdjustment,
    ImageIOError,
    MaskError,
    MaskManager,
    WhiteBalanceAdjustment,
    load_image,
)


def edit_with_sky_mask(
    input_path: str | Path,
    output_path: str | Path,
    *,
    mask_output: str | Path | None = None,
    quality: int = 95,
) -> Path:
    """读取照片，应用扩展全局调整与天空渐变蒙版局部 HSL，并导出新文件。

    Args:
        input_path: 原始照片路径（只读使用）。
        output_path: 成片输出路径（不能与原图相同）。
        mask_output: 可选，保存天空渐变蒙版的路径（PNG / TIFF，16 位灰度）。
        quality: JPEG / WebP 质量，1-100。

    Returns:
        实际写出的成片路径。
    """
    photo = load_image(input_path)
    print(f"读取照片：{photo.width} x {photo.height}，格式 {photo.source_format}")

    editor = Editor(photo)
    editor.add_adjustment(WhiteBalanceAdjustment(temperature=0.06, tint=0.02))
    editor.add_adjustment(HighlightsShadowsAdjustment(highlights=-0.2, shadows=0.15))
    editor.add_adjustment(
        CurvesAdjustment(
            master=((0.0, 0.0), (0.25, 0.23), (0.5, 0.5), (0.75, 0.79), (1.0, 1.0))
        )
    )

    # 蒙版权重：地平线附近为 0（不调整），越靠近顶部越接近 1（完全调整）。
    # 这是一张与照片等宽高的单通道权重图，不包含任何图像内容。
    horizon = max(1, int(round(photo.height * 0.57)))
    sky_mask = MaskManager.create_linear_gradient(
        photo.width,
        photo.height,
        start=(photo.width // 2, horizon),
        end=(photo.width // 2, 0),
        name="天空渐变",
    )
    if mask_output is not None:
        saved_mask = MaskManager.save(sky_mask, mask_output)
        print(f"已保存蒙版（16 位灰度）：{saved_mask}")
    print(
        f"蒙版「{sky_mask.name}」：{sky_mask.width} x {sky_mask.height}，"
        f"平均权重 {float(sky_mask.weights.mean()):.3f}"
    )

    editor.add_adjustment(
        HSLAdjustment(saturation=0.20, lightness=-0.03, color_range="blue"),
        mask=sky_mask,
    )

    written = editor.export(output_path, quality=quality)
    print(f"已导出成片：{written}")
    print("操作历史：")
    for index, entry in enumerate(editor.history_entries):
        marker = "→" if index == editor.history_index else " "
        print(f"  {marker} [{index}] {entry.action}")
    return written


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="第二阶段示例：扩展调整 + 渐变蒙版局部 HSL（非生成式）"
    )
    parser.add_argument("input", help="输入照片路径")
    parser.add_argument("output", help="输出照片路径（不能与输入相同）")
    parser.add_argument("--mask-output", default=None, help="可选：保存天空渐变蒙版的路径（.png / .tif / .tiff）")
    parser.add_argument("--quality", type=int, default=95, help="JPEG/WebP 质量 1-100，默认 95")
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    try:
        edit_with_sky_mask(
            args.input,
            args.output,
            mask_output=args.mask_output,
            quality=args.quality,
        )
    except (ImageIOError, AdjustmentError, EditorError, MaskError, OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
