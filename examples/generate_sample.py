"""生成一张程序绘制的合成风景图，用于在缺少测试照片时验证流水线。

这张图完全由 NumPy 数学函数绘制（渐变、径向光晕和山脊曲线），不是 AI 生成
的图片，也不代表真实照片。它只用于本地演示"读取 -> 调整 -> 导出"链路。
真实项目评测仍应使用有授权的真实照片。

用法::

    python -m examples.generate_sample
    python -m examples.generate_sample --output examples/output/my_sample.png
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

import numpy as np

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from ai_photography import ImageData, ImageIOError, save_image  # noqa: E402

HORIZON = 0.57
SUN_X = 0.68
SUN_Y = 0.34


def _smoothstep(edge0: float, edge1: float, values: np.ndarray) -> np.ndarray:
    """平滑阶跃，用于绘制柔和边缘。"""
    t = np.clip((values - edge0) / (edge1 - edge0), 0.0, 1.0)
    return (t * t * (3.0 - 2.0 * t)).astype(np.float32)


def _sky(u: np.ndarray, v: np.ndarray) -> np.ndarray:
    """蓝调到暖橙色的黄昏天空（含太阳光晕和柔和云带）。"""
    top = np.array([0.10, 0.25, 0.48], dtype=np.float32)
    horizon = np.array([0.98, 0.60, 0.34], dtype=np.float32)
    t = np.clip(v / HORIZON, 0.0, 1.0) ** 1.35
    sky = top * (1.0 - t[..., None]) + horizon * t[..., None]

    dx = (u - SUN_X) * 1.5
    dy = v - SUN_Y
    distance = np.sqrt(dx * dx + dy * dy)
    glow = np.exp(-((distance / 0.165) ** 2))[..., None]
    core = np.exp(-((distance / 0.032) ** 2))[..., None]
    sky = sky + glow * np.array([0.46, 0.27, 0.08], dtype=np.float32)
    sky = sky + core * np.array([0.72, 0.60, 0.34], dtype=np.float32)

    # 几条柔和、被夕阳染色的横向云带
    cloud_shape = (
        np.exp(-(((v - 0.30 - 0.018 * np.sin(u * 12.0)) / 0.030) ** 2))
        + 0.7 * np.exp(-(((v - 0.19 - 0.012 * np.sin(u * 17.0 + 1.0)) / 0.022) ** 2))
        + 0.5 * np.exp(-(((v - 0.42 - 0.010 * np.sin(u * 9.0 + 2.0)) / 0.018) ** 2))
    )
    cloud_texture = 0.5 + 0.5 * np.sin(u * 23.0 + v * 9.0)
    cloud = (cloud_shape * np.clip(cloud_texture, 0.0, 1.0) * 0.34)[..., None]
    sun_side = np.clip(1.0 - np.abs(u - SUN_X) * 1.4, 0.0, 1.0)[..., None]
    cloud_color = np.array([0.96, 0.66, 0.58], dtype=np.float32) * (0.65 + 0.35 * sun_side)
    sky = sky * (1.0 - cloud) + cloud_color * cloud

    # 轻微暗角，接近镜头成像的自然衰减
    vignette = 1.0 - 0.20 * (((u - 0.5) / 0.72) ** 2 + ((v - 0.5) / 0.72) ** 2)
    return sky * vignette[..., None]


def _ridge(u: np.ndarray, base_drop: float, peaks: tuple[tuple[float, float, float], ...], phase: float) -> np.ndarray:
    """返回山脊线所在的 v 坐标（越小越高）。"""
    ridge = np.full_like(u, HORIZON - base_drop)
    for center, width, height in peaks:
        ridge = ridge - height * np.exp(-(((u - center) / width) ** 2))
    ridge = ridge + 0.010 * np.sin(u * 31.0 + phase) + 0.006 * np.sin(u * 73.0 + phase * 2.3)
    return ridge


def generate_sample_pixels(width: int = 1200, height: int = 800) -> np.ndarray:
    """生成 ``(H, W, 3)`` 的 float32 合成风景图，范围 [0, 1]。"""
    if width < 64 or height < 64:
        raise ValueError("演示图宽高至少为 64 像素。")
    y = np.linspace(0.0, 1.0, height, dtype=np.float32)[:, None]
    x = np.linspace(0.0, 1.0, width, dtype=np.float32)[None, :]
    u = np.broadcast_to(x, (height, width))
    v = np.broadcast_to(y, (height, width))

    image = _sky(u, v).astype(np.float32)

    # 远山：更浅、更偏蓝，体现空气透视
    far_ridge = _ridge(u, 0.155, ((0.24, 0.17, 0.095), (0.62, 0.13, 0.060), (0.86, 0.12, 0.070)), 0.3)
    far_t = np.clip((v - far_ridge) / 0.16, 0.0, 1.0)[..., None]
    far_color = np.array([0.34, 0.38, 0.56], dtype=np.float32) * (1.0 - far_t) + np.array(
        [0.68, 0.51, 0.53], dtype=np.float32
    ) * far_t
    far_mask = _smoothstep(far_ridge - 0.003, far_ridge + 0.003, v)
    image = image * (1.0 - far_mask[..., None]) + far_color * far_mask[..., None]

    # 近山：颜色更深，遮住远山底部
    near_ridge = _ridge(u, 0.085, ((0.08, 0.14, 0.080), (0.40, 0.12, 0.085), (0.73, 0.16, 0.055)), 1.7)
    near_t = np.clip((v - near_ridge) / 0.18, 0.0, 1.0)[..., None]
    near_color = np.array([0.15, 0.20, 0.30], dtype=np.float32) * (1.0 - near_t) + np.array(
        [0.28, 0.25, 0.32], dtype=np.float32
    ) * near_t
    near_mask = _smoothstep(near_ridge - 0.004, near_ridge + 0.004, v)
    image = image * (1.0 - near_mask[..., None]) + near_color * near_mask[..., None]

    # 湖面：沿地平线镜像天空，加入波纹和太阳倒影
    depth = np.clip((v - HORIZON) / (1.0 - HORIZON), 0.0, 1.0)
    ripple_phase = (v - HORIZON) * 115.0 + 1.4 * np.sin(u * 19.0)
    ripple = 0.012 * np.sin(ripple_phase) * (0.25 + depth)
    reflected_v = np.clip(HORIZON - (v - HORIZON) * 1.18 + ripple, 0.0, HORIZON)
    reflected = _sky(np.clip(u + ripple * 0.7, 0.0, 1.0), reflected_v)
    water_tint = np.array([0.62, 0.76, 0.92], dtype=np.float32)
    water = reflected * water_tint * (0.96 - 0.26 * depth[..., None])
    glitter = (
        np.exp(-(((u - SUN_X) / 0.030) ** 2))
        * np.exp(-((v - HORIZON) / 0.17))
        * (0.45 + 0.55 * np.clip(np.sin(ripple_phase * 1.9), 0.0, 1.0))
    )[..., None]
    water = water + glitter * np.array([0.55, 0.36, 0.16], dtype=np.float32)
    lake_mask = _smoothstep(HORIZON - 0.004, HORIZON + 0.004, v)[..., None]
    image = image * (1.0 - lake_mask) + water * lake_mask

    # 左下角前景坡地
    foreground_ridge = 0.985 - 0.27 * np.exp(-(((u - 0.01) / 0.31) ** 2)) + 0.010 * np.sin(u * 36.0 + 0.6)
    foreground_mask = _smoothstep(foreground_ridge - 0.004, foreground_ridge + 0.004, v)
    foreground_t = np.clip((v - foreground_ridge) / 0.28, 0.0, 1.0)[..., None]
    foreground_color = np.array([0.10, 0.15, 0.09], dtype=np.float32) * (1.0 - foreground_t) + np.array(
        [0.035, 0.055, 0.040], dtype=np.float32
    ) * foreground_t
    # 低频纹理，让坡地不是完全平涂
    texture = 1.0 + 0.10 * np.sin(u * 160.0 + v * 90.0) * np.sin(u * 61.0 - v * 33.0)
    image = image * (1.0 - foreground_mask[..., None]) + foreground_color * texture[..., None] * foreground_mask[..., None]

    # 轻微颗粒，模拟感光噪声；固定随机种子保证演示可复现
    rng = np.random.default_rng(20240517)
    grain = rng.normal(0.0, 0.0075, size=(height, width, 1)).astype(np.float32)
    image = image + grain
    return np.clip(image, 0.0, 1.0).astype(np.float32)


def generate_sample_image(width: int = 1200, height: int = 800) -> ImageData:
    """返回合成风景图的只读 :class:`~ai_photography.ImageData`。"""
    return ImageData(pixels=generate_sample_pixels(width=width, height=height))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="生成程序绘制的合成风景图（非 AI 生成、非真实照片）")
    parser.add_argument("--output", default="examples/output/demo_synthetic_source.jpg", help="输出图片路径")
    parser.add_argument("--width", type=int, default=1200)
    parser.add_argument("--height", type=int, default=800)
    args = parser.parse_args(argv)
    try:
        image = generate_sample_image(width=args.width, height=args.height)
        written = save_image(image, args.output, quality=95)
    except (ValueError, ImageIOError, OSError) as exc:
        print(f"错误：{exc}", file=sys.stderr)
        return 1
    print(f"已生成合成演示图（{image.width} x {image.height}）：{written}")
    print("说明：该图由程序绘制，仅用于验证图像处理流水线，不是真实照片。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
