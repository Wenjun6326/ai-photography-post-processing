"""AI Photography Post-Processing — 命令行入口。

命令::

    python main.py edit 输入照片 输出照片 [选项]
    python main.py demo [选项]
    python main.py analyze 输入照片 [--json] [--bins 256]
    python main.py tools 输入照片 [--format text|json|openai]
    python main.py looks [--format text|json]
    python main.py style 输入照片 输出照片 --look golden [--strength 1.0] [偏好选项]
    python main.py auto 输入照片 [输出照片] [--dry-run] [--mask-dir DIR] [--provider-dir DIR]
    python main.py substyle list [--json]
    python main.py substyle profile 输入照片 [--mask 蒙版] [--json]
    python main.py substyle calibrate 子风格 参考图目录 [--mask-dir DIR] [--output 校准.json]
    python main.py substyle check 子风格 校准.json 候选成片 [--mask 蒙版] [--json]
    python main.py substyle apply 子风格 输入照片 输出照片 [--strength 1.0] [--calibration 校准.json]
    python main.py studio [可选图片路径] [--host 127.0.0.1] [--port 8765] [--dataset-dir build/studio_training] [--store build/studio_projects]

``edit`` 读取照片、添加可选的非破坏性调整 / 效果并导出新文件。默认包含曝光、
对比度、饱和度三个基础调整；其他选项仅在传入非中性值时添加：

    --temperature / --tint            白平衡（色温 / 色调，[-1, 1]）
    --highlights / --shadows          高光与阴影（[-1, 1]）
    --hsl-hue / --hsl-saturation / --hsl-lightness / --hsl-range
                                      HSL 调整（色相 [-180,180]，其余 [-1,1]）
    --curve "0:0,0.25:0.2,0.75:0.8,1:1"
                                      RGB 主曲线控制点（x:y 列表）
    --aerial-perspective / --mist / --golden-hour / --glow
                                      非生成式氛围与光照效果强度 [0, 1]
    --bw-preset                       黑白通道混合预设（neutral / red_filter / orange_filter / yellow_filter / green_filter）
    --clarity                         非生成式清晰度（保边局部微对比，仅正向 [0, 1]）
    --split-shadow-strength / --split-shadow-hue / --split-highlight-strength /
    --split-highlight-hue / --split-balance
                                      OKLab 冷暖分离（阴影 / 高光染色强度、色相角与平衡）

``demo`` 生成一张程序绘制的合成演示图（不是 AI 生成，也不是真实照片），
依次示范基础调整、扩展调整、蒙版局部 HSL 以及氛围 / 光照效果。
``analyze`` 输出不依赖大模型的基础影调、色彩、质量统计；``--json`` 输出完整 JSON。
``tools`` 列出绑定到某张照片的 Agent 工具定义（只读，不调用 LLM）；``--format openai``
输出可直接传给 OpenAI / DeepSeek 兼容函数调用 API 的 ``tools`` JSON。
``looks`` 列出风格预设；``style`` 套用风格预设 + 个人偏好 + 可选天空调色并导出成片
（非生成式、不训练模型；第七阶段以胶片柔调 + OKLab 自然饱和度为基础，偏好中的
saturation 驱动自然饱和度、contrast 驱动柔和对比；可用 --look filmic 选择最柔和档）。
``auto`` 是第八阶段的自动蒙版与局部规划：默认用启发式检测天空 / 植被 / 前景暗部并
只对相应区域做非生成式局部调整（黑白图像改用暗部前景、保持中性黑白）；可选
``--provider-dir`` 接入训练好的分割模型 / 外部蒙版，``--dry-run`` 预览计划，
``--mask-dir`` 保存检测到的蒙版，``--dataset-dir`` 记录含蒙版的训练样本。
``substyle`` 是参考驱动的子风格工具：列出参考库 / 7 个子风格 ID、计算风格度量、用本地
参考图集校准观测包络、检查候选成片，并可用 ``substyle apply`` 应用非生成式配方；7 个子
风格均为 ``recipe_available``，真实参考集校准仍需在本地生成（仓库不附带校准结果）；不训练
模型、不抓取参考作品、不做审美评分、不做生成式重绘。
``check`` 的退出码：0 通过，2 未通过，3 部分评估 / 无法判断；其他错误为 1。
``studio`` 启动本地零构建 Web 交互调色台（Python 标准库 http.server + 原生
HTML/CSS/JS）：默认绑定 127.0.0.1，1024px 实时预览代理缓存，滑块松手提交，
支持 7 子风格 / 9 预设 / 自动蒙版、Before/After、归一化蒙版画笔、双层软 IQR
校准检查、A/B 多候选打分导出 TrainingSample 1.1 与全尺寸无损导出。
Windows 一键包使用 ``python -m ai_photography.studio.launcher``：绑定
127.0.0.1，端口占用时自动改用空闲端口，服务就绪后打开默认浏览器。
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
from pathlib import Path
from typing import Any, Callable

from ai_photography import (
    ALLOWED_BW_PRESETS,
    AerialPerspectiveEffect,
    AdjustmentError,
    AnalysisError,
    BlackAndWhiteMixAdjustment,
    ClarityEffect,
    ContentPolicyError,
    ContrastAdjustment,
    CurvesAdjustment,
    Editor,
    EditorError,
    ExposureAdjustment,
    GoldenHourEffect,
    HighlightsShadowsAdjustment,
    HSLAdjustment,
    ImageAnalysis,
    ImageAnalyzer,
    ImageIOError,
    MaskError,
    MaskManager,
    MistEffect,
    SaturationAdjustment,
    SoftGlowEffect,
    SplitToneEffect,
    WhiteBalanceAdjustment,
    list_looks,
    load_image,
    look_names,
    save_image,
)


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
    parser.add_argument(
        "--aerial-perspective",
        type=float,
        default=0.0,
        help="空气透视强度 [0, 1]，默认 0（不添加）",
    )
    parser.add_argument(
        "--mist",
        type=float,
        default=0.0,
        help="薄雾强度 [0, 1]（固定 seed=7、height=0.55），默认 0（不添加）",
    )
    parser.add_argument(
        "--golden-hour",
        type=float,
        default=0.0,
        help="黄金时刻氛围强度 [0, 1]，默认 0（不添加）",
    )
    parser.add_argument(
        "--glow",
        type=float,
        default=0.0,
        help="柔光辉光强度 [0, 1]（阈值 0.6、半径 0.03），默认 0（不添加）",
    )
    parser.add_argument(
        "--bw-preset",
        choices=ALLOWED_BW_PRESETS,
        default=None,
        help="可选：使用黑白通道混合器转为黑白（neutral / red_filter / orange_filter / yellow_filter / green_filter）",
    )
    parser.add_argument(
        "--clarity",
        type=float,
        default=0.0,
        help="清晰度（保边局部微对比，仅正向 [0, 1]），默认 0（不添加）",
    )
    parser.add_argument(
        "--split-shadow-strength",
        type=float,
        default=0.0,
        help="OKLab 冷暖分离：阴影染色强度 [0, 1]，默认 0",
    )
    parser.add_argument(
        "--split-shadow-hue",
        type=float,
        default=225.0,
        help="OKLab 冷暖分离：阴影色相角 [0, 360]，默认 225（冷青蓝）",
    )
    parser.add_argument(
        "--split-highlight-strength",
        type=float,
        default=0.0,
        help="OKLab 冷暖分离：高光染色强度 [0, 1]，默认 0",
    )
    parser.add_argument(
        "--split-highlight-hue",
        type=float,
        default=55.0,
        help="OKLab 冷暖分离：高光色相角 [0, 360]，默认 55（暖琥珀橙）",
    )
    parser.add_argument(
        "--split-balance",
        type=float,
        default=0.0,
        help="OKLab 冷暖分离：阴影与高光平衡 [-1, 1]，默认 0",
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
    if args.aerial_perspective != 0.0:
        editor.add_adjustment(AerialPerspectiveEffect(amount=args.aerial_perspective))
    if args.mist != 0.0:
        editor.add_adjustment(MistEffect(intensity=args.mist, seed=7))
    if args.golden_hour != 0.0:
        editor.add_adjustment(GoldenHourEffect(strength=args.golden_hour))
    if args.glow != 0.0:
        editor.add_adjustment(SoftGlowEffect(strength=args.glow))
    if getattr(args, "bw_preset", None) is not None:
        editor.add_adjustment(BlackAndWhiteMixAdjustment(preset=args.bw_preset))
    if getattr(args, "clarity", 0.0) != 0.0:
        editor.add_adjustment(ClarityEffect(amount=args.clarity))
    if (
        getattr(args, "split_shadow_strength", 0.0) != 0.0
        or getattr(args, "split_highlight_strength", 0.0) != 0.0
    ):
        editor.add_adjustment(
            SplitToneEffect(
                shadow_hue_deg=args.split_shadow_hue,
                shadow_strength=args.split_shadow_strength,
                highlight_hue_deg=args.split_highlight_hue,
                highlight_strength=args.split_highlight_strength,
                balance=args.split_balance,
            )
        )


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


def _add_demo_stage3_adjustments(editor: Editor) -> None:
    """演示第三阶段能力：空气透视、薄雾、黄金时刻与柔光辉光（均为非生成式）。"""
    editor.add_adjustment(AerialPerspectiveEffect(amount=0.10, horizon=0.57))
    editor.add_adjustment(MistEffect(intensity=0.16, height=0.60, seed=7))
    editor.add_adjustment(GoldenHourEffect(strength=0.30))
    editor.add_adjustment(SoftGlowEffect(strength=0.20, threshold=0.65, radius=0.03))


def _run_edit(
    input_path: Path,
    output_path: Path,
    *,
    quality: int,
    bit_depth: int = 8,
    add_adjustments: Callable[[Editor], None],
) -> Path:
    """读取、编辑并导出；所有调整构建完成后才渲染与写盘。"""
    photo = load_image(input_path)
    editor = Editor(photo)
    add_adjustments(editor)
    written = editor.export(output_path, quality=quality, bit_depth=bit_depth)

    print(f"输入：{input_path}（{photo.width} x {photo.height}，{photo.source_format} / {photo.source_dtype}）")
    print("调整节点：" + "，".join(node.adjustment.display_name for node in editor.nodes))
    for node in editor.nodes:
        if node.mask is not None:
            print(f"  局部调整：{node.adjustment.display_name} 使用蒙版「{node.mask.name or '未命名'}」")
    print(f"输出：{written}（{editor.original.width} x {editor.original.height}，{bit_depth} 位）")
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
        bit_depth=args.bit_depth,
        add_adjustments=lambda editor: _add_configured_adjustments(editor, args),
    )
    return 0


def _format_analysis_text(report: ImageAnalysis) -> str:
    """把分析报告格式化为适合终端阅读的中文摘要。"""
    basic = report.basic
    tone = report.tone
    color = report.color
    quality = report.quality
    dominant = (
        "无（缺少足够彩色的像素）"
        if color.dominant_hue_degrees is None
        else f"{color.dominant_hue_degrees:.1f}°"
    )
    lines = [
        f"图像：{basic.width} x {basic.height}，{basic.megapixels:.2f} MP，"
        f"宽高比 {basic.aspect_ratio:.3f}，透明通道：{'有' if basic.has_alpha else '无'}，"
        f"来源：{basic.source_format or '未知'} / {basic.source_dtype or '未知'}",
        "影调：",
        f"  平均亮度 {tone.mean_luminance:.4f}，中位数 {tone.median_luminance:.4f}，"
        f"标准差 {tone.std_luminance:.4f}，动态范围(P99-P01) {tone.dynamic_range:.4f}",
        f"  分位：P01 {tone.luminance_p01:.4f} / P05 {tone.luminance_p05:.4f} / "
        f"P95 {tone.luminance_p95:.4f} / P99 {tone.luminance_p99:.4f}",
        f"  阴影 {tone.shadows_fraction * 100:.2f}%，中间调 {tone.midtones_fraction * 100:.2f}%，"
        f"高光 {tone.highlights_fraction * 100:.2f}%",
        f"  暗部通道裁切 {tone.dark_clipped_fraction * 100:.2f}%，"
        f"亮部通道裁切 {tone.bright_clipped_fraction * 100:.2f}%，"
        f"亮度熵 {tone.tonal_entropy_bits:.3f} bit",
        "色彩：",
        f"  RGB 均值 ({color.mean_red:.4f}, {color.mean_green:.4f}, {color.mean_blue:.4f})，"
        f"平均饱和度 {color.mean_saturation:.4f}，饱和度标准差 {color.saturation_std:.4f}",
        f"  冷暖平衡 {color.warm_cool_balance:+.4f}（正值偏暖 / 负值偏冷），"
        f"中性色占比 {color.neutral_fraction * 100:.2f}%，主色相 {dominant}",
        "基础质量（启发式指标，不是审美评分）：",
        f"  锐度 Laplacian 方差 {quality.sharpness_laplacian_variance:.6f}，"
        f"噪声 sigma 估计 {quality.noise_sigma_estimate:.6f}",
        "说明：以上为传统统计指标，不代表曝光一定正确，也不构成审美判断。",
    ]
    return "\n".join(lines)


def _command_analyze(args: argparse.Namespace) -> int:
    photo = load_image(args.input)
    analyzer = ImageAnalyzer(histogram_bins=args.bins)
    report = analyzer.analyze(photo, include_histograms=args.json)
    if args.json:
        print(report.to_json(indent=2))
    else:
        print(_format_analysis_text(report))
    return 0


def _command_tools(args: argparse.Namespace) -> int:
    """列出绑定到给定照片的 Agent 工具定义（不执行任何编辑 / 不调用 LLM）。"""
    from ai_photography import AgentToolbox

    toolbox = AgentToolbox(Editor(load_image(args.input)))
    schemas = toolbox.tool_schemas()
    if args.format == "json":
        print(json.dumps(schemas, ensure_ascii=False, indent=2))
    elif args.format == "openai":
        print(json.dumps(toolbox.openai_tools(), ensure_ascii=False, indent=2))
    else:
        print(f"可用 Agent 工具（{len(schemas)} 个；绑定到照片 {args.input}）：")
        print(
            "说明：以上为编辑器 / 分析 / 导出工具；工程与训练工具需在 Python 中为 "
            "AgentToolbox 配置 ProjectManager / TrainingDataset。"
        )
        for schema in schemas:
            if schema["read_only"]:
                flags = "只读"
            elif schema["requires_confirmation"]:
                flags = "写操作，需宿主确认"
            else:
                flags = "写操作"
            print(f"- {schema['name']} [{schema['category']} / {flags}]：{schema['description']}")
        print(
            f"OpenAI-compatible tools JSON：python main.py tools {args.input} --format openai"
        )
    return 0


def _command_looks(args: argparse.Namespace) -> int:
    """列出风格预设与偏好字段（不读取照片、不修改文件）。"""
    looks = list_looks()
    if args.format == "json":
        print(
            json.dumps(
                {
                    "looks": [preset.to_dict() for preset in looks],
                    "strength": {"min": 0.0, "max": 1.5, "default": 1.0},
                    "preference": {
                        "fields": [
                            "saturation",
                            "contrast",
                            "warmth",
                            "glow",
                            "foliage",
                            "sunlight",
                        ],
                        "min": -0.5,
                        "max": 0.5,
                        "default": 0.0,
                    },
                },
                ensure_ascii=False,
                indent=2,
            )
        )
    else:
        print(f"可用风格预设（{len(looks)} 个；非生成式，全部展开为普通可撤销节点）：")
        for preset in looks:
            print(f"- {preset.name}（{preset.display_name}）：{preset.description}")
        print(
            "个人偏好：--saturation-bias（自然饱和度） / --contrast-bias（胶片柔调中段对比） / "
            "--warmth-bias / --glow-bias / --foliage-bias / --sunlight-bias（各 [-0.5, 0.5]）；"
            "--strength 控制整体力度 [0, 1.5]。"
        )
        print(
            "用法：python main.py style 输入照片 输出照片 --look golden "
            "--saturation-bias 0.12 --contrast-bias 0.08"
        )
    return 0


def _command_style(args: argparse.Namespace) -> int:
    """套用风格预设 + 偏好 + 可选天空调色并导出。"""
    from examples.style_workflow import run_style_workflow

    tags = tuple(tag.strip() for tag in args.tags.split(",") if tag.strip())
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
    return 0


def _command_auto(args: argparse.Namespace) -> int:
    """自动检测蒙版（启发式 / 外部模型）并应用局部方案。"""
    from examples.auto_mask_workflow import run_auto_workflow

    tags = tuple(tag.strip() for tag in args.tags.split(",") if tag.strip())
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
    return 0


def _command_substyle(args: argparse.Namespace) -> int:
    """参考库 / 风格度量 / 参考集校准 / 候选检查与配方应用（不训练模型）。"""
    from examples.substyle_workflow import (
        run_apply as run_substyle_apply,
        run_calibrate as run_substyle_calibrate,
        run_check as run_substyle_check,
        run_list as run_substyle_list,
        run_profile as run_substyle_profile,
    )

    action = args.substyle_command
    if action == "list":
        return run_substyle_list(as_json=args.json)
    if action == "profile":
        return run_substyle_profile(
            args.image,
            mask=args.mask,
            max_side=args.max_side,
            as_json=args.json,
        )
    if action == "calibrate":
        return run_substyle_calibrate(
            args.substyle,
            args.image_directory,
            mask_directory=args.mask_dir,
            max_side=args.max_side,
            output=args.output,
            source_note=args.source_note,
            as_json=args.json,
        )
    if action == "check":
        return run_substyle_check(
            args.substyle,
            args.calibration,
            args.image,
            mask=args.mask,
            as_json=args.json,
        )
    if action == "apply":
        return run_substyle_apply(
            args.substyle,
            args.input,
            args.output,
            strength=args.strength,
            monochrome=True if args.monochrome else None,
            bw_filter=args.bw_filter,
            mask=args.mask,
            provider_dir=args.provider_dir,
            fallback_to_heuristic=not args.no_heuristic_fallback,
            replace_existing_style=args.replace_style,
            calibration_path=args.calibration,
            quality=args.quality,
            bit_depth=args.bit_depth,
            as_json=args.json,
        )
    raise ValueError(f"未知的 substyle 子命令：{action!r}")  # pragma: no cover


def run_studio(*args: Any, **kwargs: Any) -> int:
    """延迟加载并启动本地零构建 Web 交互调色台（保留 main.run_studio 作为 monkeypatch 目标）。"""
    from ai_photography.studio import run_studio as _run_studio

    return _run_studio(*args, **kwargs)


def _command_studio(args: argparse.Namespace) -> int:
    """启动本地零构建 Web 交互调色台。"""
    return run_studio(
        args.image,
        host=args.host,
        port=args.port,
        dataset_dir=args.dataset_dir,
        store_dir=args.store,
        export_dir=args.export_dir,
        calibration_path=args.calibration,
    )


def _command_demo(args: argparse.Namespace) -> int:
    from examples.generate_sample import generate_sample_image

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
        _add_demo_stage3_adjustments(editor)

    _run_edit(source_path, output_path, quality=args.quality, add_adjustments=add_adjustments)
    if source_path.read_bytes() != source_bytes:
        raise EditorError("导出后演示原图的字节内容发生了变化，违反非破坏性要求。")
    print("原图保护检查通过：导出后原图文件字节未变化。")
    return 0


_OPTIONAL_FEATURES: dict[str, tuple[str, ...]] = {
    "tools": (
        "ai_photography.agent",
        "ai_photography.storage",
        "ai_photography.training",
        "ai_photography.substyles",
        "ai_photography.auto",
        "ai_photography.masks.heuristic",
        "ai_photography.masks.directory",
    ),
    "auto": (
        "ai_photography.auto",
        "ai_photography.training",
        "ai_photography.masks.heuristic",
        "ai_photography.masks.directory",
        "examples.auto_mask_workflow",
    ),
    "substyle": (
        "ai_photography.substyles",
        "ai_photography.auto",
        "ai_photography.masks.heuristic",
        "ai_photography.masks.directory",
        "examples.substyle_workflow",
    ),
    "studio": (
        "ai_photography.studio",
        "ai_photography.agent",
        "ai_photography.storage",
        "ai_photography.training",
        "ai_photography.substyles",
        "ai_photography.auto",
        "ai_photography.masks.heuristic",
        "ai_photography.masks.directory",
    ),
}


def _available(*modules: str) -> bool:
    """检查可选模块是否可定位（只查 spec，不导入包，避免拖慢 --help）。"""
    try:
        return all(importlib.util.find_spec(module) is not None for module in modules)
    except (ImportError, ValueError):
        return False


def _feature_available(name: str) -> bool:
    """检查一个可选 CLI 命令的全部依赖是否就绪。"""
    return _available(*_OPTIONAL_FEATURES[name])


def _command_error_types() -> tuple[type[BaseException], ...]:
    """返回 CLI 统一捕获的异常类型；substyles / studio 不可用时省略对应错误。"""
    errors: tuple[type[BaseException], ...] = (
        ImageIOError,
        AdjustmentError,
        AnalysisError,
        ContentPolicyError,
        EditorError,
        MaskError,
        OSError,
        ValueError,
    )
    for module_name, class_name in (
        ("ai_photography.substyles", "SubstyleError"),
        ("ai_photography.studio", "StudioError"),
    ):
        try:
            module = importlib.import_module(module_name)
        except ImportError:
            continue
        errors += (getattr(module, class_name),)
    return errors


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
    edit_parser.add_argument("--bit-depth", type=int, choices=(8, 16), default=8, help="导出位深：8（默认）或 16（仅限 PNG/TIFF 无损格式）")
    edit_parser.set_defaults(handler=_command_edit)

    demo_parser = subparsers.add_parser(
        "demo", help="生成合成演示图并运行完整链路（含蒙版局部调整与氛围效果）"
    )
    demo_parser.add_argument("--output-dir", default="examples/output", help="演示输出目录")
    demo_parser.add_argument("--width", type=int, default=1200, help="演示图宽度，默认 1200")
    demo_parser.add_argument("--height", type=int, default=800, help="演示图高度，默认 800")
    _add_adjustment_arguments(demo_parser)
    demo_parser.add_argument("--quality", type=int, default=95, help="JPEG/WebP 质量 1-100，默认 95")
    demo_parser.set_defaults(handler=_command_demo)

    analyze_parser = subparsers.add_parser(
        "analyze", help="分析照片的影调、色彩与基础质量指标（不依赖大模型）"
    )
    analyze_parser.add_argument("input", help="输入照片路径")
    analyze_parser.add_argument(
        "--json", action="store_true", help="输出完整 JSON（包含直方图 counts 与提供器结果）"
    )
    analyze_parser.add_argument(
        "--bins", type=int, default=256, help="直方图分箱数 2-1024，默认 256"
    )
    analyze_parser.set_defaults(handler=_command_analyze)

    if _feature_available("tools"):
        tools_parser = subparsers.add_parser(
            "tools", help="列出绑定到某张照片的 Agent 工具定义（只读，不调用 LLM）"
        )
        tools_parser.add_argument("input", help="输入照片路径（工具绑定到该照片的编辑器；不修改照片）")
        tools_parser.add_argument(
            "--format",
            choices=("text", "json", "openai"),
            default="text",
            help="输出格式：text 摘要 / json 中立 tool schemas / openai OpenAI-compatible tools JSON",
        )
        tools_parser.set_defaults(handler=_command_tools)

    looks_parser = subparsers.add_parser(
        "looks", help="列出风格预设与个人偏好字段（非生成式；不训练模型）"
    )
    looks_parser.add_argument(
        "--format",
        choices=("text", "json"),
        default="text",
        help="输出格式：text 摘要 / json 完整预设参数",
    )
    looks_parser.set_defaults(handler=_command_looks)

    style_parser = subparsers.add_parser(
        "style", help="套用风格预设 + 个人偏好 + 可选天空调色并导出成片"
    )
    style_parser.add_argument("input", help="输入照片路径（只读使用）")
    style_parser.add_argument("output", help="成片输出路径（不能与输入相同）")
    style_parser.add_argument(
        "--look", choices=look_names(), default="golden", help="风格预设，默认 golden"
    )
    style_parser.add_argument(
        "--strength", type=float, default=1.0, help="整体力度 [0, 1.5]，默认 1.0"
    )
    for flag, label in (
        ("saturation", "自然饱和度"),
        ("contrast", "胶片柔调中段对比"),
        ("warmth", "暖度"),
        ("glow", "光晕"),
        ("foliage", "植被"),
        ("sunlight", "阳光"),
    ):
        style_parser.add_argument(
            f"--{flag}-bias",
            type=float,
            default=0.0,
            help=f"个人偏好：{label}增量 [-0.5, 0.5]，默认 0",
        )
    style_parser.add_argument(
        "--sky-tone",
        type=float,
        default=0.0,
        help="可选：天空色调强度 [0, 1]；用线性渐变天空蒙版限制在画面上方（不替换天空）",
    )
    style_parser.add_argument(
        "--sky-horizon", type=float, default=0.57, help="天空渐变地平线位置 [0,1]，默认 0.57"
    )
    style_parser.add_argument(
        "--quality", type=int, default=95, help="JPEG / WebP 质量 1-100，默认 95"
    )
    style_parser.add_argument(
        "--bit-depth", type=int, choices=(8, 16), default=8, help="导出位深：8（默认）或 16（仅限 PNG/TIFF 无损格式）"
    )
    style_parser.add_argument("--dataset-dir", default=None, help="可选：训练数据集目录")
    style_parser.add_argument("--rating", type=int, default=None, help="可选：1-5 星评分")
    style_parser.add_argument("--tags", default="", help="可选：逗号分隔的反馈标签")
    style_parser.add_argument("--notes", default="", help="可选：反馈备注")
    style_parser.add_argument(
        "--split",
        choices=("unspecified", "train", "validation", "test"),
        default="unspecified",
        help="可选：训练样本划分，默认 unspecified",
    )
    style_parser.set_defaults(handler=_command_style)

    if _feature_available("auto"):
        auto_parser = subparsers.add_parser(
            "auto",
            help="自动蒙版与局部规划：根据照片检测天空 / 植被 / 前景 / 建筑并局部调整",
        )
        auto_parser.add_argument("input", help="输入照片路径（只读使用）")
        auto_parser.add_argument(
            "output",
            nargs="?",
            default=None,
            help="成片输出路径（不能与输入相同；--dry-run 时可省略）",
        )
        auto_parser.add_argument("--strength", type=float, default=1.0, help="整体力度 [0, 1.5]，默认 1.0")
        auto_parser.add_argument(
            "--monochrome",
            action="store_true",
            help="强制将照片按黑白局部方案处理（使用黑白通道混合器 + 暗部前景局部托举）",
        )
        auto_parser.add_argument(
            "--bw-filter",
            choices=ALLOWED_BW_PRESETS,
            default="neutral",
            help="黑白通道混合滤镜预设（neutral / red_filter / orange_filter / yellow_filter / green_filter），默认 neutral",
        )
        auto_parser.add_argument(
            "--provider-dir",
            default=None,
            help="可选：外部模型 / 手工蒙版目录（sky.png / plant.png / foreground.png / building.png 等）",
        )
        auto_parser.add_argument(
            "--no-heuristic-fallback",
            action="store_true",
            help="外部提供器缺失类别时不回退启发式",
        )
        auto_parser.add_argument(
            "--mask-dir",
            default=None,
            help="可选：保存自动检测到的区域蒙版（16 位 PNG；可直接复用为 --provider-dir）",
        )
        auto_parser.add_argument(
            "--dry-run",
            action="store_true",
            help="只打印自动计划 / 保存蒙版，不写成品、不应用节点",
        )
        auto_parser.add_argument("--quality", type=int, default=95, help="JPEG / WebP 质量 1-100，默认 95")
        auto_parser.add_argument(
            "--bit-depth", type=int, choices=(8, 16), default=8, help="导出位深：8（默认）或 16（仅限 PNG/TIFF 无损格式）"
        )
        auto_parser.add_argument("--dataset-dir", default=None, help="可选：训练数据集目录（只记录，不训练）")
        auto_parser.add_argument("--rating", type=int, default=None, help="可选：1-5 星评分")
        auto_parser.add_argument("--tags", default="", help="可选：逗号分隔的反馈标签")
        auto_parser.add_argument("--notes", default="", help="可选：反馈备注")
        auto_parser.add_argument(
            "--split",
            choices=("unspecified", "train", "validation", "test"),
            default="unspecified",
            help="可选：训练样本划分，默认 unspecified",
        )
        auto_parser.set_defaults(handler=_command_auto)

    if _feature_available("substyle"):
        substyle_parser = subparsers.add_parser(
            "substyle",
            help="参考库 / 风格度量 / 本地校准 / 候选检查 / 子风格配方应用（7 个配方 recipe_available；校准需在本地生成）",
        )
        substyle_subparsers = substyle_parser.add_subparsers(
            dest="substyle_command", required=True
        )

        substyle_list_parser = substyle_subparsers.add_parser(
            "list", help="列出视觉参考库、7 个子风格 ID 与实现状态（均为 recipe_available；校准需本地生成）"
        )
        substyle_list_parser.add_argument("--json", action="store_true", help="输出 JSON")
        substyle_list_parser.set_defaults(handler=_command_substyle)

        substyle_profile_parser = substyle_subparsers.add_parser(
            "profile", help="计算一张图的风格度量（不改图、不做审美评分）"
        )
        substyle_profile_parser.add_argument("image", help="输入照片路径")
        substyle_profile_parser.add_argument(
            "--mask", default=None, help="可选：应更清晰区域的蒙版（用于 clarity.mask_* 指标）"
        )
        substyle_profile_parser.add_argument(
            "--max-side", type=int, default=1024, help="分析长边上限（64-8192），默认 1024"
        )
        substyle_profile_parser.add_argument("--json", action="store_true", help="输出 JSON")
        substyle_profile_parser.set_defaults(handler=_command_substyle)

        substyle_calibrate_parser = substyle_subparsers.add_parser(
            "calibrate", help="用本地参考图目录校准子风格（只做描述统计 / 观测包络，不训练）"
        )
        substyle_calibrate_parser.add_argument("substyle", help="子风格 ID（见 substyle list）")
        substyle_calibrate_parser.add_argument(
            "image_directory", help="本地参考图目录（不递归；建议 8-20 张、多场景）"
        )
        substyle_calibrate_parser.add_argument(
            "--mask-dir",
            default=None,
            help="可选：蒙版目录；按 image_dir 中图片的同名主干找 .png/.tif/.tiff",
        )
        substyle_calibrate_parser.add_argument(
            "--max-side", type=int, default=1024, help="分析长边上限（64-8192），默认 1024"
        )
        substyle_calibrate_parser.add_argument(
            "--output", default=None, help="可选：保存校准 JSON 的路径（检查时使用）"
        )
        substyle_calibrate_parser.add_argument(
            "--source-note", default="", help="可选：来源 / 分组备注（不要写敏感路径）"
        )
        substyle_calibrate_parser.add_argument("--json", action="store_true", help="输出 JSON")
        substyle_calibrate_parser.set_defaults(handler=_command_substyle)

        substyle_check_parser = substyle_subparsers.add_parser(
            "check", help="检查候选成片是否落在子风格参考观测包络内"
        )
        substyle_check_parser.add_argument("substyle", help="子风格 ID")
        substyle_check_parser.add_argument("calibration", help="校准 JSON 路径")
        substyle_check_parser.add_argument("image", help="候选成片路径")
        substyle_check_parser.add_argument(
            "--mask", default=None, help="可选：应更清晰区域的蒙版（clarity_asymmetry 需要）"
        )
        substyle_check_parser.add_argument("--json", action="store_true", help="输出 JSON")
        substyle_check_parser.set_defaults(handler=_command_substyle)

        substyle_apply_parser = substyle_subparsers.add_parser(
            "apply", help="以子风格驱动自动蒙版并应用非生成式配方，导出成片"
        )
        substyle_apply_parser.add_argument("substyle", help="子风格 ID（见 substyle list）")
        substyle_apply_parser.add_argument("input", help="输入照片路径")
        substyle_apply_parser.add_argument("output", help="输出成片路径（不能覆盖原图）")
        substyle_apply_parser.add_argument(
            "--strength", type=float, default=1.0, help="整体力度 [0, 1.5]，默认 1.0"
        )
        substyle_apply_parser.add_argument(
            "--monochrome",
            action="store_true",
            help="强制按黑白模式执行当前子风格",
        )
        substyle_apply_parser.add_argument(
            "--bw-filter",
            choices=ALLOWED_BW_PRESETS,
            default=None,
            help="可选：覆盖黑白子风格的光学滤镜预设",
        )
        substyle_apply_parser.add_argument(
            "--mask",
            default=None,
            help="可选：defined_region 应更清晰区域蒙版路径",
        )
        substyle_apply_parser.add_argument(
            "--provider-dir",
            default=None,
            help="可选：外部模型或手工蒙版目录（DirectoryMaskProvider）",
        )
        substyle_apply_parser.add_argument(
            "--no-heuristic-fallback",
            action="store_true",
            help="禁用启发式蒙版回退（仅使用外部提供器）",
        )
        substyle_apply_parser.add_argument(
            "--replace-style",
            action=argparse.BooleanOptionalAction,
            default=True,
            help="替换已有 style:* 风格基底节点（默认开启，可用 --no-replace-style 关闭）",
        )
        substyle_apply_parser.add_argument(
            "--calibration",
            default=None,
            help="可选：导出后立即使用该校准 JSON 检查成片",
        )
        substyle_apply_parser.add_argument(
            "--quality", type=int, default=95, help="JPEG / WebP 质量 1-100，默认 95"
        )
        substyle_apply_parser.add_argument(
            "--bit-depth",
            type=int,
            choices=(8, 16),
            default=8,
            help="导出位深：8（默认）或 16（仅限 PNG / TIF / TIFF）",
        )
        substyle_apply_parser.add_argument("--json", action="store_true", help="输出 JSON")
        substyle_apply_parser.set_defaults(handler=_command_substyle)
        substyle_parser.set_defaults(handler=_command_substyle)

    if _feature_available("studio"):
        studio_parser = subparsers.add_parser(
            "studio",
            help="启动本地零构建 Web 交互调色台（1024px 预览代理 + A/B 打分导出）",
        )
        studio_parser.add_argument(
            "image", nargs="?", default=None, help="可选：启动时加载的本地图片路径"
        )
        studio_parser.add_argument(
            "--host", default="127.0.0.1", help="绑定地址，默认 127.0.0.1（本机 loopback）"
        )
        studio_parser.add_argument(
            "--port", type=int, default=8765, help="监听端口，默认 8765"
        )
        studio_parser.add_argument(
            "--dataset-dir",
            default="build/studio_training",
            help="A/B 成对训练样本输出目录，默认 build/studio_training",
        )
        studio_parser.add_argument(
            "--store",
            default="build/studio_projects",
            help="本地工程存储目录，默认 build/studio_projects",
        )
        studio_parser.add_argument(
            "--export-dir",
            default=None,
            help="可选：成片导出目录（默认 build/studio_exports；服务端会拒绝写到该目录之外或覆盖原图）",
        )
        studio_parser.add_argument(
            "--calibration",
            default=None,
            help="可选：启动时加载的本地子风格校准 JSON 路径",
        )
        studio_parser.set_defaults(handler=_command_studio)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.handler(args))
    except _command_error_types() as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
