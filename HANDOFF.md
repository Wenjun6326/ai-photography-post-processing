# 交接文档（HANDOFF）

> 面向接手的编码代理 / 开发者（Codex、Grok Bot 或其他）。先读本文件，再读
> [`NEXT_STEPS.md`](NEXT_STEPS.md)（**后续执行计划，先做哪一步看它**）、
> [`CLAUDE.md`](CLAUDE.md)、[`README.md`](README.md)、[`PROGRESS.md`](PROGRESS.md)、
> [`docs/auto-masks.md`](docs/auto-masks.md) 与 [`docs/substyles.md`](docs/substyles.md)。
>
> 交接时间：2026-12-20（Asia/Shanghai）。当前阶段：**第十一阶段（抗压缩块清晰度 + 双层软 IQR 校准 + 子风格主导配方总控 + `TrainingSample 1.1` + Agent 闭环）已完成**。
> 仓库：<https://github.com/Wenjun6326/ai-photography-post-processing>（公开）；默认分支 `main`。
> 第十一阶段合并提交：`496fa37`（功能提交 `eb3a0f5`）；最新提交以 `git log` 为准。

## 0. 接手先做这三件事

```bash
git status --short --branch
git log --oneline --decorate -8
python3 -m unittest discover -s ai_photography/tests -t . -v
```

- 当前预期：测试 **330 个全过**，版本 `0.11.0`，`main` 与 `origin/main` 同步、工作区干净。
- 已完成底座与闭环：
  - **第十阶段**：高光 `>1.0` 余量保留、16-bit PNG/TIFF 无损导出、Display P3 / Adobe RGB ICC 自动转 sRGB、`rawpy` 相机 RAW 直读、`BlackAndWhiteMixAdjustment`、`ClarityEffect`（仅正向）、`SplitToneEffect`（OKLab 高彩保护）、第 9 预设 `mono`、`AutoMaskPlanner(monochrome=True)`。
  - **第十一阶段**：抗 8×8 JPEG 块伪影中频清晰度、`substyle-calibration/1.1`（向后兼容 `1`）场景准入 vs 后期可调双层软 IQR 校准与连续 `deviation_score`、`AutoMaskPlanner.detect_regions` + `MaskSubject.DEFINED_REGION`、全部 7 个确定性非生成式子风格配方（`recipe_available`，切换风格时按 `AdjustmentNode.group` 替换旧 `style:*` 基底防重复堆叠）、`TrainingSample 1.1` 成对偏好导出、`AgentToolbox` 补齐 5 个 Stage 8–11 工具（23 基础 + 7 工程/训练 = 30 个）以及 `main.py substyle apply`。
- 开始改动前先确认 `git status` 干净；禁止对 `main` 强推（`--force`）。

### 0.1 接下来做什么（先看这里）

**完整执行计划、验收标准与默认决策见 [`NEXT_STEPS.md`](NEXT_STEPS.md)。** 摘要如下：

1. **默认立即开始：Stage 12 —— 归一化 `[0, 1]` 蒙版 + 1024px 预览代理管线 + 本地零构建 Web 交互调色台**：
   - `MaskManager` 几何与画笔蒙版支持归一化 `[0, 1]` 坐标与跨分辨率重采样；
   - 新增 `ProxyPreviewSession`：1024px 预览代理 + 前置未变动节点缓存 + 滑块拖动防抖（松手 `commit` 才写历史与审计，导出时跑全尺寸原图）；
   - 基于 Python 标准库 `http.server` + 零构建原生前端实现 `main.py studio`（本机 `127.0.0.1` 或经确认的 Jetson 局域网访问）：Before/After 滑动画布、蒙版半透明叠图与画笔、实时 `StyleProfile` 与双层软校准检查面板、多候选 A/B 并排对比打分并一键导出为 `TrainingSample 1.1` 成对对比组；
   - 建议分支 `feat/stage-12-web-studio-and-proxy`，版本升级至 `0.12.0`。
2. **并行（用户做）：WP0 本地参考集校准**：
   - 每目标子风格收集 8–20 张本地个人研究参考图放 `build/references/<substyle>/`（`clarity_asymmetry` 同步准备 `defined_region` 蒙版），运行 `main.py substyle calibrate` 生成真实参考集校准 JSON（`build/calibrations/`，不入库）；
   - 用真实校准结果与失败案例复核 7 个启发式配方的默认参数，按需微调。
3. **长期（WP4）**：用户 Jetson 端训练并接入分割模型（`MaskProvider` / `--provider-dir`）与 `AdjustmentRecommender` / Pairwise 审美排序模型；更多真实场景（人像肤色 / 夜景 / 霓虹 / 雪景 / 强逆光）评估；性能基准与 Jetson 实测。

## 1. 核心原则、新工程红线与授权

### 不可违背的摄影后期原则（详见 `CLAUDE.md`）

1. **尊重真实性**：不改物体身份、结构、形状、位置、纹理；不凭空增删物体。
2. **禁止生成式重绘**：禁止扩散模型 / 内容感知填充 / 天空替换 / 凭空加太阳实体 / 假景深模糊（`ClarityEffect` 严格仅正向 `0..1`）。
3. **非破坏性**：原图只读；导出不能覆盖原图；所有编辑必须走 `Editor` 节点、经 `ContentGuard` 预检并写入只追加 `AuditLog`、支持撤销 / 重做。
4. **不虚构能力**：7 个子风格当前提供的是确定性非生成式启发式配方（`recipe_available`），**真实参考集校准 JSON 仍需用户本地运行 `substyle calibrate` 生成**；仓库不包含训练循环、模型权重、内置语义分割模型或 LLM 客户端。
5. **不提交私货与临时产物**：用户原图、本地参考作品、`build/`、临时脚本、`__pycache__` 永不入库。

### 新增工程规则与授权（2026-12-19 用户确认）

- **禁止 99% 的代码注释**（已写入 `CLAUDE.md`）：不要写叙述性/解释性行内注释或用 `# noqa` / `# pragma: no cover` 掩盖根因；用清晰命名、严格类型注解、Lint 规则和行为测试消除歧义。
- **实用大白话风格**：与用户沟通和写实战手册时少摆术语，聚焦“解决什么画面问题、怎么跑、怎么判断修得好不好”（见 `.cursor/skills/ai-photo-post-processing/SKILL.md`）。
- **GitHub Issue / PR 授权**：在 `Wenjun6326/ai-photography-post-processing` 中发现 bug、暗病或明显优化点时，可直接开 GitHub Issue、切分支修复并提 PR；`main` 始终保持干净且测试全过，禁止强推。

### 分支约定

- `main`：稳定、全部测试通过的阶段历史；禁止 force push。
- `feat/*` / `stage-*`：阶段开发分支，完成后测试全过、同步文档、合入 `main` 并双分支推送（当前已保留 `feat/stage-7-perceptual-soft`、`feat/stage-8-auto-masks`、`feat/stage-9-substyles`、`feat/stage-10-primitives-and-color-io`、`feat/stage-11-substyle-driver-and-schema`）。
- `experiment/*`：实验分支，不自动合入 `main`；涉及放宽核心原则（如 `experiment/content-edits`）必须经用户明确批准。

## 2. 最新用户决策时间线（至 2026-12-20）

1. **2026-12-17（Stage 7）**：针对“不够柔和、死黑太多、过于油腻”反馈，重写为 `FilmicToneEffect` + OKLab `VibranceAdjustment` + 8 个柔和写实预设。
2. **2026-12-18（Stage 8–9）**：实现自动蒙版与局部规划（启发式 + `DirectoryMaskProvider`），并按 9 个摄影师/平台视觉参考建立 7 个子风格 ID、四类操作逻辑、52 项 `StyleProfile` 度量与本地参考集校准工具。
3. **2026-12-19（架构 8 项定案 + Stage 10 + 规则更新 + Stage 11）**：
   - 用户拍板 8 项核心架构：子风格主导工作流（替换基底不堆叠）、高光 `>1.0` 余量 + 16-bit PNG/TIFF + ICC + `rawpy` RAW、黑白通道混合器 + `mono` 预设、仅正向 `ClarityEffect`、OKLab 高彩保护 `SplitToneEffect`、抗 8×8 块伪影清晰度 + 双层软 IQR 校准、`TrainingSample 1.1`（供 Jetson 参数推荐器 + 成对审美排序模型）、Stage 12 本地零构建 Web 调色台；
   - 新增规则：**禁止 99% 代码注释**；新增 `.cursor/skills/ai-photo-post-processing/SKILL.md`；授权直接开 GitHub Issue / PR；
   - 完成 **Stage 10（`0.10.0`，319 测试）** 与 **Stage 11（`0.11.0`，330 测试）**，期间结合 `pstack` 插件（Feature Playbook、`comment-sicko` 清除 4 处 Lint/覆盖率抑制、`blast-radius` 实跑验证）收尾并推送。

## 3. 当前已交付能力总览（版本 `0.11.0`，Stage 1–11）

| 模块 / 文件 | 当前真实能力 |
| --- | --- |
| `ai_photography/core/` | `ImageData`（只读 float32）、`load_image`（8/16-bit 光栅 + Display P3 / Adobe RGB ICC 自动转 sRGB + `rawpy` 相机 RAW 直读）、`save_image`（8/16-bit PNG/TIFF 无损导出 + 防覆盖原图）、`oklab.py`、`Pipeline`、`AdjustmentNode`（含 `mask` 与 `group`）、`History`、`Editor`（含 `remove_group_nodes` + 守卫 + 审计） |
| `ai_photography/adjustments/` | 曝光、对比度、高光/阴影、白平衡、饱和度、OKLab 自然饱和度、RGB/通道曲线、HSL、**黑白通道混合器 `bw_mix`**（6 色相权重 + 5 滤镜预设 + `tint_warmth`） |
| `ai_photography/effects/` | 空气透视、薄雾、柔光辉光、黄金时刻、程序化阳光、天空色调、植被增强、**胶片柔调 `filmic_tone`**（保留 `>1.0` 超白余量）、**仅正向保边清晰度 `clarity`**（暗部抑噪 + 软膝防白边）、**OKLab 冷暖分离 `split_tone`**（高彩度保护） |
| `ai_photography/looks/` | **9 个确定性预设**（含第 9 预设 `mono`）+ 6 维偏好；`apply_look(..., replace_existing_style=True)` 替换旧 `style:*` 基底 |
| `ai_photography/masks/` & `auto/` | 几何/画笔蒙版、`HeuristicMaskProvider`、`DirectoryMaskProvider`（支持 `defined_region`）、`MaskSubject.DEFINED_REGION`、`AutoMaskPlanner.detect_regions`（按需检测区域）与 `plan(monochrome=..., bw_filter=...)`、`apply_auto_plan(..., replace_existing_style=True)` |
| `ai_photography/substyles/` | 9 个参考来源、7 个 `SubstyleSpec`（均含 `scene_admission_metrics` / `adjustable_metrics` 与 `recipe_available`）、抗 8×8 JPEG 块伪影的 52 项 `StyleProfile`（含 `masked_in_out_ratio`）、`substyle-calibration/1.1`（兼容 `1`，含 `p10`/`p90`、双层 `TierSummary`、连续 `deviation_score`）、**`applier.py` 7 个子风格主导非生成式配方与基底替换** |
| `ai_photography/training/` & `storage/` | `TrainingSample` Schema **`1.1`**（向后兼容 `1.0`；含 `substyle_id`、`style_profile`、`comparison_group_id`、`candidate_rank` 及 `MaskAsset.subject_role`/`source_type`）；`TrainingDataset.add_comparison_group` 与 `ProjectManager.export_comparison_group`；SQLite 持久化 `AdjustmentNode.group` |
| `ai_photography/agent/` | `AgentToolbox` 共 **30 个工具**（23 基础 + 6 工程 + 1 训练记录，覆盖 19 种操作与 9 预设，含 `preview_auto_plan`、`apply_auto_plan`、`analyze_style_profile`、`check_substyle`、`apply_substyle`；不接 LLM） |
| `main.py` & `examples/` | CLI `edit` / `demo` / `analyze` / `tools` / `looks` / `style` / `auto` / `substyle`（`list` / `profile` / `calibrate` / `check` / `apply`）与各阶段示例 |
| `ai_photography/tests/` | **330 个** `unittest` 测试全过（含 Stage 10 12 个、Stage 11 11 个）；运行依赖仅 `numpy`、`opencv-python-headless`、`rawpy` |

## 4. 关键架构约束（接手切勿破坏）

1. **子风格主导 + 基底替换不堆叠**：`substyles` 是顶层调度者，按需调用 `AutoMaskPlanner.detect_regions`；`apply_substyle` / `apply_look` / `apply_auto_plan` 默认 `replace_existing_style=True`，只移除 `group.startswith("style:")` 节点、保留用户手工节点，且在任何写入前完成 `ContentGuard` 原子预检。
2. **高光余量贯通**：中间调整与 `FilmicToneEffect` / `ClarityEffect` / `SplitToneEffect` / `BlackAndWhiteMixAdjustment` 均保留 `>1.0` 超白高光余量，仅在 `Pipeline.render()` 最终输出裁剪到 `[0, 1]`。
3. **向后兼容协议**：`substyle-calibration/1.1` 必须保持读取 `substyle-calibration/1`；`TrainingSample 1.1` 必须保持读取 `1.0`；SQLite `ProjectManager` 加载旧工程时缺省 `group` 回退为 `None`。
4. **诚实区分启发式配方与真实校准**：`clarity_asymmetry` 缺 `defined_region` 蒙版时必须跳过局部 `ClarityEffect` 并记录原因（不得全局盲目锐化）；校准 JSON 的 `pass` / `deviation_score` 是统计代理，不是审美评分。
5. **99% 禁止代码注释**：新代码避免行内叙述注释与 `# noqa` / `# pragma: no cover`，优先通过类型系统、结构设计和测试保证正确性。

## 5. 已知限制 / 未实现项（请保留在文档中）

1. **正式交互窗口未实现（Stage 12 首要目标）**：尚无浏览器本地调色台与 1024px 实时预览代理管线；本地 `build/console/cli_studio.py` 仅为未入库的临时命令行交互台。
2. **无真实参考集校准结果**：7 个子风格已有确定性启发式配方，但真实参考图需用户本地收集到 `build/references/` 并运行 `substyle calibrate` 生成，仓库不下载 / 不入库参考作品。
3. **无内置语义分割模型 / 训练代码 / LLM**：`HeuristicMaskProvider` 仅支持天空 / 植被 / 暗部前景，建筑 / 人物 / 精细 `defined_region` 仍依赖 `DirectoryMaskProvider` 或用户 Jetson 分割模型；训练脚本与权重不在本仓库。
4. **性能**：当前全尺寸（4MP+）CPU 渲染需数秒，Stage 12 必须通过 1024px 预览代理与节点缓存将交互延迟压至百毫秒级。
5. **本地产物（不入库）**：用户照片、本地参考图、校准 JSON、临时交互台均只存放在本地 `build/`（已 `.gitignore`），永不提交。

## 6. 给接手者的最短路径

1. 运行 `git status --short --branch` 与 `python3 -m unittest discover -s ai_photography/tests -t . -v`（确认 **330 个测试全过**、`main` 干净且与 `origin/main` 同步）。
2. 阅读 [`NEXT_STEPS.md`](NEXT_STEPS.md)（重点看 Stage 12 执行清单）、[`CLAUDE.md`](CLAUDE.md) 与 [`.cursor/skills/ai-photo-post-processing/SKILL.md`](.cursor/skills/ai-photo-post-processing/SKILL.md)。
3. 切分支 `feat/stage-12-web-studio-and-proxy` 开始 **Stage 12**：先做归一化 `[0, 1]` 蒙版与 `ProxyPreviewSession`（1024px 预览代理 + 节点缓存 + 滑块防抖），再建标准库零构建本地 Web 调色台（含 Before/After、蒙版叠图/画笔、实时双层校准检查、A/B 多候选打分导出 `TrainingSample 1.1`）。
4. 若用户同步提供了本地参考图（`build/references/`），先跑 `main.py substyle calibrate` 与 `check`，记录稳定性与失败案例，再按实测数据微调对应子风格配方。

## 7. 常用验证命令速查

```bash
python3 -m unittest discover -s ai_photography/tests -t . -v    # 330 个通过
python3 main.py looks
python3 main.py substyle list --json
python3 main.py substyle apply mono_quiet examples/output/demo_synthetic_source.jpg build/out_mono.png --bit-depth 16
python3 main.py substyle profile examples/output/demo_synthetic_source.jpg --json
python3 main.py substyle calibrate mono_quiet build/references/mono_quiet --output build/calibrations/mono_quiet.json
python3 main.py substyle check mono_quiet build/calibrations/mono_quiet.json build/out_mono.png
python3 main.py tools examples/output/demo_synthetic_source.jpg --format openai
```

| 必读文档 | 用途 |
| --- | --- |
| [`NEXT_STEPS.md`](NEXT_STEPS.md) | Stage 12 执行清单、WP0 参考集指南、WP4 长期项与 DoD |
| [`CLAUDE.md`](CLAUDE.md) | 长期规则（含 99% 代码注释禁令）、阶段状态表、架构约定 |
| [`PROGRESS.md`](PROGRESS.md) | 阶段进度、验收记录、用户决策时间线、已知限制 |
| [`README.md`](README.md) | 项目总览、能力清单、CLI/API、限制与路线图 |
| [`.cursor/skills/ai-photo-post-processing/SKILL.md`](.cursor/skills/ai-photo-post-processing/SKILL.md) | 大白话调色与工程实战手册 |
| [`docs/substyles.md`](docs/substyles.md) | 参考库、7 子风格、52 度量、双层软校准与配方说明 |
| [`docs/auto-masks.md`](docs/auto-masks.md) | 自动蒙版、外部提供器与局部规划说明 |
| [`docs/research/perceptual-soft-looks.md`](docs/research/perceptual-soft-looks.md) | 感知柔化研究与指标依据 |
