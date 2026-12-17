"""实验分支 experiment/bolder-style：更狠但仍写实的风格候选实验室。

实验性质：

* 本脚本只在**实验分支**使用现有第六阶段能力（looks + 偏好 + SkyToneEffect）组合候选配方；
* 不修改主包、不改变默认内容守卫、不引入生成式模型、不新增 / 替换照片内容；
* 结果只用于比较与收集证据，不自动合并进 `main`；是否采纳由用户决定。

用法::

    python experiments/bolder_style/style_lab.py
    python experiments/bolder_style/style_lab.py --flower build/flower/DSC09080.webp
    python experiments/bolder_style/style_lab.py --skip-flower

输出在 `build/experiments/bolder_style/`：各候选成片、联系表（sheet）、`metrics.json`。

注意：如果提供的是真实照片，脚本只读取它、把导出的实验图写到 `build/` 下，不会把原图复制到仓库；
提交到 Git 的只有合成演示图的对照表（如 `demo_sheet.jpg`）与本脚本 / 说明。
"""

from __future__ import annotations

import argparse
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any

from PIL import Image, ImageDraw, ImageFont

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[2]))

from ai_photography import (  # noqa: E402
    AdjustmentError,
    Editor,
    ImageAnalyzer,
    MaskManager,
    SkyToneEffect,
    StylePreference,
    apply_look,
    load_image,
)


@dataclass(frozen=True)
class SkyRecipe:
    strength: float
    deepen: float
    blue_depth: float
    horizon_warmth: float
    horizon: float = 0.57


@dataclass(frozen=True)
class Recipe:
    key: str
    label: str
    look: str
    strength: float
    preference: StylePreference
    sky: SkyRecipe | None = None


FLOWER_RECIPES: tuple[Recipe, ...] = (
    Recipe(
        key="baseline",
        label="基准：golden 1.0 + sat .12 / contrast .10",
        look="golden",
        strength=1.0,
        preference=StylePreference(saturation=0.12, contrast=0.10),
    ),
    Recipe(
        key="golden_plus",
        label="候选 A：golden 1.15 + 更高饱和/对比 + 植被/阳光",
        look="golden",
        strength=1.15,
        preference=StylePreference(
            saturation=0.15, contrast=0.10, foliage=0.08, sunlight=0.04, glow=0.03
        ),
    ),
    Recipe(
        key="rich_plus",
        label="候选 B：rich 1.15 + 高饱和/高对比 + 暖调",
        look="rich",
        strength=1.15,
        preference=StylePreference(
            saturation=0.14, contrast=0.12, warmth=0.05, foliage=0.08
        ),
    ),
    Recipe(
        key="dramatic_plus",
        label="候选 C：dramatic 1.15 + 更暖更饱和",
        look="dramatic",
        strength=1.15,
        preference=StylePreference(
            saturation=0.12, contrast=0.06, warmth=0.04, foliage=0.05
        ),
    ),
)

DEMO_RECIPES: tuple[Recipe, ...] = (
    Recipe(
        key="baseline",
        label="基准：golden 1.0 + sky .8",
        look="golden",
        strength=1.0,
        preference=StylePreference(saturation=0.08, contrast=0.06),
        sky=SkyRecipe(strength=0.80, deepen=0.55, blue_depth=0.70, horizon_warmth=0.35),
    ),
    Recipe(
        key="golden_plus",
        label="候选 A：golden 1.15 + 更强阳光/天空",
        look="golden",
        strength=1.15,
        preference=StylePreference(
            saturation=0.12, contrast=0.10, warmth=0.05, sunlight=0.05
        ),
        sky=SkyRecipe(strength=0.90, deepen=0.65, blue_depth=0.80, horizon_warmth=0.42),
    ),
    Recipe(
        key="rich_plus",
        label="候选 B：rich 1.10 + 强对比/天空",
        look="rich",
        strength=1.10,
        preference=StylePreference(
            saturation=0.14, contrast=0.12, warmth=0.05, foliage=0.05
        ),
        sky=SkyRecipe(strength=0.85, deepen=0.60, blue_depth=0.80, horizon_warmth=0.40),
    ),
    Recipe(
        key="dramatic_plus",
        label="候选 C：dramatic 1.15 + 强天空/暗部",
        look="dramatic",
        strength=1.15,
        preference=StylePreference(saturation=0.10, contrast=0.06, warmth=0.04),
        sky=SkyRecipe(strength=0.90, deepen=0.65, blue_depth=0.80, horizon_warmth=0.38),
    ),
)


def _analyze_summary(analysis: Any) -> dict[str, float]:
    return {
        "mean_luminance": round(float(analysis.tone.mean_luminance), 4),
        "luminance_p99": round(float(analysis.tone.luminance_p99), 4),
        "bright_clipped_fraction": round(float(analysis.tone.bright_clipped_fraction), 4),
        "dark_clipped_fraction": round(float(analysis.tone.dark_clipped_fraction), 4),
        "mean_saturation": round(float(analysis.color.mean_saturation), 4),
    }


def _run_recipe(
    photo: Any,
    recipe: Recipe,
    out_dir: Path,
    *,
    prefix: str,
    quality: int,
) -> dict[str, Any]:
    editor = Editor(photo)
    node_ids = apply_look(editor, recipe.look, strength=recipe.strength, preference=recipe.preference)
    if recipe.sky is not None:
        sky = recipe.sky
        mask = MaskManager.create_linear_gradient(
            photo.width,
            photo.height,
            start=(photo.width * 0.5, photo.height * sky.horizon),
            end=(photo.width * 0.5, 0.0),
            name="实验天空渐变",
        )
        node_ids = node_ids + (
            editor.add_adjustment(
                SkyToneEffect(
                    strength=sky.strength,
                    deepen=sky.deepen,
                    blue_depth=sky.blue_depth,
                    horizon_warmth=sky.horizon_warmth,
                    horizon=sky.horizon,
                ),
                mask=mask,
            ),
        )
    output = out_dir / f"{prefix}_{recipe.key}.jpg"
    editor.export(output, quality=quality)
    analysis = ImageAnalyzer().analyze(editor.render(), include_histograms=False)
    summary = _analyze_summary(analysis)
    summary.update(
        {
            "key": recipe.key,
            "label": recipe.label,
            "look": recipe.look,
            "strength": recipe.strength,
            "preference": recipe.preference.to_dict(),
            "node_types": [node.adjustment.type_name for node in editor.nodes],
            "output": str(output),
        }
    )
    print(
        f"[{prefix}] {recipe.key}: nodes={len(node_ids)} "
        f"mean={summary['mean_luminance']:.3f} p99={summary['luminance_p99']:.3f} "
        f"brightclip={summary['bright_clipped_fraction']:.2%} "
        f"darkclip={summary['dark_clipped_fraction']:.2%} "
        f"sat={summary['mean_saturation']:.3f}"
    )
    return summary


def _font(size: int) -> ImageFont.FreeTypeFont | ImageFont.ImageFont:
    for candidate in (
        "C:/Windows/Fonts/msyh.ttc",
        "C:/Windows/Fonts/simhei.ttf",
        "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
        "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    ):
        try:
            return ImageFont.truetype(candidate, size)
        except OSError:
            continue
    return ImageFont.load_default()


def _make_sheet(
    original: Path,
    images: list[tuple[Path, str]],
    output: Path,
    *,
    columns: int = 3,
    panel_w: int = 720,
    panel_h: int = 480,
    label_h: int = 54,
) -> None:
    items = [(original, "原图")] + images
    rows = (len(items) + columns - 1) // columns
    canvas = Image.new("RGB", (panel_w * columns, (panel_h + label_h) * rows), (18, 18, 18))
    draw = ImageDraw.Draw(canvas)
    font = _font(26)
    for index, (path, label) in enumerate(items):
        row, column = divmod(index, columns)
        x = column * panel_w
        y = row * (panel_h + label_h)
        draw.text((x + 16, y + 12), label, fill=(245, 245, 245), font=font)
        with Image.open(path) as img:
            img = img.convert("RGB").resize((panel_w, panel_h), Image.LANCZOS)
            canvas.paste(img, (x, y + label_h))
    canvas.save(output, quality=90, optimize=True)
    print(f"contact sheet: {output} ({output.stat().st_size} bytes, {canvas.size[0]}x{canvas.size[1]})")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="experiment/bolder-style 风格候选实验室（非生成式）")
    parser.add_argument("--flower", default="build/flower/DSC09080.webp", help="可选真实花照路径（只读）")
    parser.add_argument("--demo", default="examples/output/demo_synthetic_source.jpg", help="合成演示图路径")
    parser.add_argument("--out-dir", default="build/experiments/bolder_style", help="输出目录")
    parser.add_argument("--quality", type=int, default=95, help="JPEG 质量，默认 95")
    parser.add_argument("--skip-flower", action="store_true", help="跳过真实花照（只跑合成演示图）")
    args = parser.parse_args(argv)

    out_dir = Path(args.out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    report: dict[str, Any] = {"experiment": "bolder-style", "flower": [], "demo": []}

    flower_path = Path(args.flower)
    if not args.skip_flower and flower_path.is_file():
        photo = load_image(flower_path)
        results = []
        for recipe in FLOWER_RECIPES:
            results.append(_run_recipe(photo, recipe, out_dir, prefix="flower", quality=args.quality))
        report["flower"] = results
        _make_sheet(
            flower_path,
            [(Path(item["output"]), item["label"]) for item in results],
            out_dir / "flower_sheet.jpg",
        )
    else:
        print(f"跳过花照（未找到或 --skip-flower）：{flower_path}")

    demo_path = Path(args.demo)
    if not demo_path.is_file():
        print(f"错误：找不到演示图 {demo_path}", file=sys.stderr)
        return 1
    demo = load_image(demo_path)
    demo_results = []
    for recipe in DEMO_RECIPES:
        demo_results.append(_run_recipe(demo, recipe, out_dir, prefix="demo", quality=args.quality))
    report["demo"] = demo_results
    _make_sheet(
        demo_path,
        [(Path(item["output"]), item["label"]) for item in demo_results],
        out_dir / "demo_sheet.jpg",
    )

    metrics_path = out_dir / "metrics.json"
    metrics_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"metrics: {metrics_path}")
    print("实验完成；结果仅在 experiment/bolder-style 分支用于比较，不自动合入 main。")
    return 0


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except (AdjustmentError, OSError, ValueError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        raise SystemExit(1)
