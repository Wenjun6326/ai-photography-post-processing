# experiment/bolder-style：更狠但仍写实的风格候选

> **实验分支，不自动合并 `main`。** 本目录只使用 `main` 已有的非生成式能力（looks + 偏好 + `SkyToneEffect`）
> 组合候选配方，验证"还能更大胆多少而不脱离现实"。不修改主包、不改默认内容守卫、不生成 / 替换内容；
> 是否采纳由用户决定。

## 问题

第六阶段在 `main` 上已经做了 7 个预设与 6 维偏好，花照的 `golden 1.0 + saturation .12 / contrast .10`
比上一版明显更暖、更鲜明；但还可以继续探索：

1. 把力度 / 饱和度 / 对比度再推高，是否仍然写实、会不会过曝或压黑过度？
2. 对带天空的风景，更强的 `SkyToneEffect`（压深 / 深蓝化 / 地平线暖光）与风格叠加是否更"大片"？
3. 有哪些候选值得在下一阶段变成正式预设 / 模式，哪些应该只作为用户手动可选的极端档？

## 候选配方

花照（`build/flower/DSC09080.webp`，真实照片，仅本地读取，**不提交仓库**）：

| 候选 | 配方 | 观察 |
| --- | --- | --- |
| 基准 | `golden` 1.0 + sat .12 / contrast .10 | 当前 `main` 的"大胆版"基准：暖阳、光晕、背景更绿 |
| A `golden_plus` | `golden` 1.15 + sat .15 / contrast .10 / foliage .08 / sunlight .04 / glow .03 | 更亮更黄；与基准接近，增量有限；花瓣高光更抢眼 |
| B `rich_plus` | `rich` 1.15 + sat .14 / contrast .12 / warmth .05 / foliage .08 | 对比最强、背景压得最深；暗部裁切明显上升（见下），最"重口" |
| C `dramatic_plus` | `dramatic` 1.15 + sat .12 / contrast .06 / warmth .04 / foliage .05 | 暖、浓、深，但没有增加暗部裁切；细节保留较好，**较均衡的大胆候选** |

合成风景（`examples/output/demo_synthetic_source.jpg`，程序绘制，非真实照片）：

| 候选 | 配方 | 观察 |
| --- | --- | --- |
| 基准 | `golden` 1.0 + sat .08 / contrast .06 + `sky_tone` .80/.55/.70/.35 | 现行 `main` 的组合：暖阳 + 深蓝天 + 地平线暖光 |
| A `golden_plus` | `golden` 1.15 + sat .12 / contrast .10 / warmth .05 / sunlight .05 + `sky_tone` .90/.65/.80/.42 | 天空更蓝、阳光更亮；更接近"同风格加强版" |
| B `rich_plus` | `rich` 1.10 + sat .14 / contrast .12 / warmth .05 / foliage .05 + `sky_tone` .85/.60/.80/.40 | 对比更高、天空更深；画面更沉 |
| C `dramatic_plus` | `dramatic` 1.15 + sat .10 / contrast .06 / warmth .04 + `sky_tone` .90/.65/.80/.38 | 最深、最戏剧化的天空；远山 / 暗部明显更深，**风景上最"大片"** |

`sky_tone` 的四个数字依次为 `strength / deepen / blue_depth / horizon_warmth`，均使用线性渐变天空蒙版（画面上方到地平线），不替换云层。

## 实测指标（来自 `build/experiments/bolder_style/metrics.json`）

花照（2508×1672）：

| 候选 | 平均亮度 | P99 亮度 | 亮部通道裁切 | 暗部裁切 | 平均饱和度 |
| --- | --- | --- | --- | --- | --- |
| 基准 | 0.325 | 0.840 | 36.52% | 0.00% | 0.888 |
| A `golden_plus` | 0.330 | 0.871 | 37.44% | 0.00% | 0.880 |
| B `rich_plus` | 0.286 | 0.900 | 39.06% | 44.19% | 0.890 |
| C `dramatic_plus` | 0.287 | 0.844 | 37.89% | 0.00% | 0.827 |

> 注意：花照本身橙红非常浓，`bright_clipped_fraction` 统计的是**任一通道接近 1** 的比例，主要是花瓣红 / 橙通道，
> 不等于整片过曝；视觉上花瓣仍保留纹理。B 的暗部裁切显著上升（背景压黑），C 没有增加暗部裁切，
> 因此从"大胆但仍写实"的平衡看，**C 更值得作为候选**。

合成风景（1200×800）：

| 候选 | 平均亮度 | P99 亮度 | 亮部通道裁切 | 暗部裁切 | 平均饱和度 |
| --- | --- | --- | --- | --- | --- |
| 基准 | 0.277 | 0.699 | 0.89% | 0.00% | 0.475 |
| A `golden_plus` | 0.267 | 0.717 | 1.21% | 0.00% | 0.514 |
| B `rich_plus` | 0.220 | 0.667 | 1.47% | 0.00% | 0.627 |
| C `dramatic_plus` | 0.206 | 0.690 | 1.28% | 0.00% | 0.601 |

风景上 A 是"暖阳加强版"；B / C 天空更深、对比更强，C 最戏剧化。需要按用途选择，而不是把 C 当唯一默认。

## 复现

```bash
# 在当前分支（experiment/bolder-style）运行；依赖 Pillow 仅用于生成对照表，非主包运行依赖
python experiments/bolder_style/style_lab.py

# 只跑合成演示图（不读取真实照片）
python experiments/bolder_style/style_lab.py --skip-flower
```

输出在 `build/experiments/bolder_style/`：

- `flower_<key>.jpg`、`demo_<key>.jpg`：各候选成片；
- `flower_sheet.jpg`、`demo_sheet.jpg`：原图 + 各候选对照表；
- `metrics.json`：指标、节点类型、参数与输出路径。

本分支提交了 `style_lab.py`、本说明与合成演示对照表 `demo_sheet.jpg`（便于在 GitHub 上直接看实验效果）；
**真实花照及其成片、对照表不提交**，由脚本在本地生成。

![合成演示图候选对照](demo_sheet.jpg)

> 说明：`demo_synthetic_source.jpg` 是程序绘制的合成示意图，不是真实照片；用于检查效果趋势与参数行为。
> 真实花照对照表 `build/experiments/bolder_style/flower_sheet.jpg` 只在本地，未提交到 Git。

## 结论与建议

- **花照**：A 增量有限；B 最浓但压黑明显；**C `dramatic_plus` 是较均衡的"更大胆"候选**——暖、深、饱和，同时不增加暗部裁切。
- **风景**：A 属于暖阳加强；B / C 属于更戏剧化的深蓝天空；如果只选一个"大胆风景候选"，**C 更突出且没有新增暗部裁切**。
- **不建议直接把 B 或 C 的数值替换掉 `main` 的预设**：它们属于更极端的档位，应该作为可选"大胆模式 / 新预设"由用户按图选择；`main` 的 7 个预设仍覆盖自然到戏剧的连续范围。
- **真实感边界**：本轮实验仍完全在现行非生成式原则内——没有真正换天空、没有凭空贴太阳、没有改结构；只是更强地组合已有光照 / 调色 / 植被效果。
- **下一步可实验方向**（另开分支，不合并 `main`）：
  1. 自适应力度：根据原图亮部裁切 / 平均亮度自动收敛 `strength` 或偏好，减少"过狠"风险；
  2. 天空自动蒙版（规则 / 轻量模型）与训练好的 `MaskProvider` 联动，让 `sky_tone` 不必依赖手动渐变；
  3. 如用户明确同意放宽内容原则，在 `experiment/content-edits` 做字面意义的"加太阳 / 换天空"原型（显式 opt-in，不进入 `main`）。

实验日期：2026-12-17；基于 `main` 提交 `4395bfc`。
