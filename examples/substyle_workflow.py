"""第九阶段示例：参考库 → 风格度量 → 本地参考集校准 → 候选检查。

不训练模型、不修改图像、不把参考图写入校准文件；参考图应使用你在本地收集的
个人研究副本（不是自动抓取 / 转载）。常用命令（也可用 ``main.py substyle ...``）::

    # 列出参考库与子风格 ID
    python -m examples.substyle_workflow list

    # 查看一张图的风格度量
    python -m examples.substyle_workflow profile 输入照片.jpg --mask 可选的应更清晰区域.png

    # 用本地参考图目录校准一个子风格（参考图长边建议统一到相同尺度）
    python -m examples.substyle_workflow calibrate mono_quiet 参考图目录 \
        --mask-dir 蒙版目录 --output build/mono_quiet_calibration.json

    # 检查候选成片是否落在参考观测包络内（退出码：0 通过 / 2 未通过 / 3 部分或未知）
    python -m examples.substyle_workflow check mono_quiet build/mono_quiet_calibration.json 候选成片.jpg

当前子风格只有“参考 + 度量 + 校准约束”，没有执行配方 / 新效果；详见
``docs/substyles.md`` 与 ``ai_photography/substyles/``。
"""

from __future__ import annotations

import argparse
import json
import sys

from ai_photography import (
    ALLOWED_BW_PRESETS,
    DEFAULT_MAX_SIDE,
    METRIC_INFO,
    DirectoryMaskProvider,
    Editor,
    ImageIOError,
    MaskError,
    MaskManager,
    StyleProfile,
    SubstyleError,
    analyze_style_profile,
    apply_substyle,
    calibrate_substyle_directory,
    check_substyle,
    list_references,
    list_substyles,
    load_calibration,
    load_image,
)
from ai_photography.substyles import ACCOUNT_TYPE_LABELS


def _format_value(value: float | bool | None) -> str:
    if value is None:
        return "—"
    if isinstance(value, bool):
        return "True" if value else "False"
    return f"{float(value):.6g}"


def _profile_lines(profile: StyleProfile, label: str = "") -> list[str]:
    metrics = profile.to_metrics()
    groups = (
        ("tone.", "影调与暗部过渡"),
        ("clarity.", "清晰度分配"),
        ("color.", "色彩 / 冷暖面积 / 色相复杂度"),
    )
    lines = [
        (f"图像：{label}" if label else "图像")
        + f"（原始 {profile.source_width}x{profile.source_height}，"
        f"分析 {profile.analyzed_width}x{profile.analyzed_height}）",
        "",
    ]
    for prefix, title in groups:
        lines.append(f"{title}：")
        for name, info in METRIC_INFO.items():
            if name.startswith(prefix):
                lines.append(
                    f"  {info.description}（{name}）：{_format_value(metrics[name])}"
                )
        lines.append("")
    lines.extend(
        [
            "说明：以上均为可解释代理量，不是审美评分，也不能单独证明“像某位摄影师”；",
            "     清晰度的 mask_* 指标需要 --mask（应更清晰区域的蒙版）。",
        ]
    )
    return lines


def run_list(*, as_json: bool = False) -> int:
    """列出参考库与子风格 ID。"""
    if as_json:
        payload = {
            "references": [entry.to_dict() for entry in list_references()],
            "substyles": [spec.to_dict() for spec in list_substyles()],
            "note": (
                "参考库是视觉参考，不是参数标签；7 个子风格已提供确定性非生成式启发式配方（recipe_available），"
                "真实参考集校准 JSON 仍需用户在本地参考图目录上运行 substyle calibrate 生成；"
                "不训练模型、不抓取 / 转载作品。"
            ),
        }
        print(json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2))
        return 0
    print("参考库（视觉参考来源，不是预设 / 参数标签）：")
    for entry in list_references():
        print(f"  - {entry.id}｜{entry.display_name}｜{ACCOUNT_TYPE_LABELS[entry.account_type]}")
        if entry.instagram_url:
            print(f"      Instagram: {entry.instagram_url}")
        for website in entry.website_urls:
            print(f"      Website: {website}")
    print("")
    print("子风格 ID（已支持确定性非生成式配方 recipe_available；真实参考集校准需用户本地生成）：")
    for spec in list_substyles():
        refs = "、".join(spec.reference_ids)
        print(f"  - {spec.id}（{spec.display_name}）｜参考：{refs}｜{spec.implementation_status}")
    print("")
    print("下一步：")
    print("  python main.py substyle profile 图片.jpg [--mask 蒙版.png] [--json]")
    print("  python main.py substyle apply mono_quiet 输入.jpg 输出.png [--mask 蒙版.png] [--bit-depth 16]")
    print("  python main.py substyle calibrate mono_quiet 本地参考图目录 --output 校准.json")
    print("  python main.py substyle check mono_quiet 校准.json 候选成片.jpg")
    print("注意：不训练模型；不抓取 / 不转载参考作品；参考图只从本地目录读取。")
    return 0


def run_profile(
    image: str,
    *,
    mask: str | None = None,
    max_side: int = DEFAULT_MAX_SIDE,
    as_json: bool = False,
) -> int:
    """计算并打印一张图的风格度量。"""
    from ai_photography import load_image

    loaded_mask = MaskManager.load(mask) if mask is not None else None
    profile = analyze_style_profile(load_image(image), loaded_mask, max_side=max_side)
    if as_json:
        print(profile.to_json())
    else:
        print("\n".join(_profile_lines(profile, label=image)))
    return 0


def run_calibrate(
    substyle_id: str,
    image_directory: str,
    *,
    mask_directory: str | None = None,
    max_side: int = DEFAULT_MAX_SIDE,
    output: str | None = None,
    source_note: str = "",
    as_json: bool = False,
) -> int:
    """在本地参考图目录上校准子风格，并可选保存校准 JSON。"""
    calibration = calibrate_substyle_directory(
        substyle_id,
        image_directory,
        mask_directory=mask_directory,
        max_side=max_side,
        source_note=source_note,
    )
    saved: str | None = None
    if output is not None:
        calibration.save(output)
        saved = output
    if as_json:
        print(calibration.to_json())
    else:
        print("\n".join(calibration.describe_lines()))
        if saved is not None:
            print(f"\n校准文件已保存：{saved}")
        else:
            print("\n提示：用 --output 保存校准 JSON，之后可用 substyle check 检查候选成片。")
    return 0


def run_check(
    substyle_id: str,
    calibration_path: str,
    image: str,
    *,
    mask: str | None = None,
    as_json: bool = False,
) -> int:
    """用校准 JSON 检查候选成片；返回 0 通过 / 2 未通过 / 3 部分或未知。"""
    calibration = load_calibration(calibration_path)
    result = check_substyle(substyle_id, calibration, image, mask)
    if as_json:
        print(result.to_json())
    else:
        print("\n".join(result.describe_lines()))
    if result.status == "pass":
        return 0
    if result.status == "fail":
        return 2
    return 3


def run_apply(
    substyle_id: str,
    image: str,
    output: str,
    *,
    strength: float = 1.0,
    monochrome: bool | None = None,
    bw_filter: str | None = None,
    mask: str | None = None,
    provider_dir: str | None = None,
    fallback_to_heuristic: bool = True,
    replace_existing_style: bool = True,
    calibration_path: str | None = None,
    quality: int = 95,
    bit_depth: int = 8,
    as_json: bool = False,
) -> int:
    """用子风格驱动自动蒙版并应用非生成式配方，导出成片并可选执行校准检查。"""
    source_image = load_image(image)
    defined_mask = MaskManager.load(mask) if mask is not None else None
    provider = DirectoryMaskProvider(provider_dir) if provider_dir is not None else None
    editor = Editor(source_image)
    plan, node_ids = apply_substyle(
        editor,
        substyle_id,
        strength=strength,
        provider=provider,
        defined_region_mask=defined_mask,
        monochrome=monochrome,
        bw_filter=bw_filter,
        fallback_to_heuristic=fallback_to_heuristic,
        replace_existing_style=replace_existing_style,
    )
    written = editor.export(output, quality=quality, bit_depth=bit_depth)
    check_payload: dict[str, object] | None = None
    if calibration_path is not None:
        calibration = load_calibration(calibration_path)
        check_result = check_substyle(
            substyle_id, calibration, editor.render(), defined_mask
        )
        check_payload = check_result.to_dict()

    if as_json:
        payload = {
            "output": str(written),
            "bit_depth": bit_depth,
            "node_ids": list(node_ids),
            "plan": plan.to_dict(),
            "check": check_payload,
        }
        print(json.dumps(payload, ensure_ascii=False, allow_nan=False, indent=2))
        return 0

    print("\n".join(plan.describe_lines()))
    print(f"已导出：{written}（{bit_depth} 位，{len(node_ids)} 个节点）")
    if check_payload is not None:
        print(
            f"校准检查：{check_payload['status']}（偏离度 {check_payload['deviation_score']}）"
        )
    return 0


def build_parser() -> argparse.ArgumentParser:
    """构建本示例独立运行的参数解析器。"""
    parser = argparse.ArgumentParser(
        description="第九阶段子风格工作流：参考库 / 度量 / 校准 / 检查（不训练模型）"
    )
    subparsers = parser.add_subparsers(dest="command", required=True)

    list_parser = subparsers.add_parser("list", help="列出参考库与子风格 ID")
    list_parser.add_argument("--json", action="store_true", help="输出 JSON")

    profile_parser = subparsers.add_parser("profile", help="计算一张图的风格度量")
    profile_parser.add_argument("image", help="输入照片路径")
    profile_parser.add_argument("--mask", default=None, help="可选：应更清晰区域的蒙版")
    profile_parser.add_argument("--max-side", type=int, default=DEFAULT_MAX_SIDE, help="分析长边上限，默认 1024")
    profile_parser.add_argument("--json", action="store_true", help="输出 JSON")

    calibrate_parser = subparsers.add_parser("calibrate", help="用本地参考图目录校准子风格")
    calibrate_parser.add_argument("substyle", help="子风格 ID")
    calibrate_parser.add_argument("image_directory", help="本地参考图目录（不递归）")
    calibrate_parser.add_argument("--mask-dir", default=None, help="可选：按同名主干提供应更清晰区域的蒙版")
    calibrate_parser.add_argument("--max-side", type=int, default=DEFAULT_MAX_SIDE, help="分析长边上限，默认 1024")
    calibrate_parser.add_argument("--output", default=None, help="可选：保存校准 JSON 的路径")
    calibrate_parser.add_argument("--source-note", default="", help="可选：来源 / 分组备注（不要写敏感路径）")
    calibrate_parser.add_argument("--json", action="store_true", help="输出 JSON")

    check_parser = subparsers.add_parser("check", help="检查候选成片是否落在参考观测包络内")
    check_parser.add_argument("substyle", help="子风格 ID")
    check_parser.add_argument("calibration", help="校准 JSON 路径")
    check_parser.add_argument("image", help="候选成片路径")
    check_parser.add_argument("--mask", default=None, help="可选：应更清晰区域的蒙版")
    check_parser.add_argument("--json", action="store_true", help="输出 JSON")

    apply_parser = subparsers.add_parser("apply", help="以子风格驱动自动蒙版并应用非生成式配方")
    apply_parser.add_argument("substyle", help="子风格 ID")
    apply_parser.add_argument("input", help="输入照片路径")
    apply_parser.add_argument("output", help="输出成片路径")
    apply_parser.add_argument("--strength", type=float, default=1.0, help="整体力度 [0, 1.5]，默认 1.0")
    apply_parser.add_argument("--monochrome", action="store_true", help="强制黑白模式")
    apply_parser.add_argument("--bw-filter", choices=ALLOWED_BW_PRESETS, default=None, help="可选黑白滤镜")
    apply_parser.add_argument("--mask", default=None, help="可选：defined_region 蒙版")
    apply_parser.add_argument("--provider-dir", default=None, help="可选：外部蒙版目录")
    apply_parser.add_argument("--no-heuristic-fallback", action="store_true", help="禁用启发式回退")
    apply_parser.add_argument(
        "--replace-style",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="替换已有 style:* 风格基底节点（默认开启）",
    )
    apply_parser.add_argument("--calibration", default=None, help="可选：导出后检查的校准 JSON")
    apply_parser.add_argument("--quality", type=int, default=95, help="JPEG / WebP 质量")
    apply_parser.add_argument("--bit-depth", type=int, choices=(8, 16), default=8, help="导出位深")
    apply_parser.add_argument("--json", action="store_true", help="输出 JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    """示例入口；错误返回 1，检查未通过返回 2，部分 / 未知返回 3。"""
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        if args.command == "list":
            return run_list(as_json=args.json)
        if args.command == "profile":
            return run_profile(
                args.image,
                mask=args.mask,
                max_side=args.max_side,
                as_json=args.json,
            )
        if args.command == "calibrate":
            return run_calibrate(
                args.substyle,
                args.image_directory,
                mask_directory=args.mask_dir,
                max_side=args.max_side,
                output=args.output,
                source_note=args.source_note,
                as_json=args.json,
            )
        if args.command == "check":
            return run_check(
                args.substyle,
                args.calibration,
                args.image,
                mask=args.mask,
                as_json=args.json,
            )
        if args.command == "apply":
            return run_apply(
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
    except (SubstyleError, ImageIOError, MaskError, OSError, ValueError, TypeError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    parser.error("未知命令。")  # pragma: no cover
    return 1


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
