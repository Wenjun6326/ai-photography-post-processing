# 交接文档（HANDOFF）

> 面向接手的编码代理 / 开发者（Codex、Grok Bot 或其他）。先读本文件，再读
> [`NEXT_STEPS.md`](NEXT_STEPS.md)（**后续执行计划，先做哪一步看它**）、
> [`CLAUDE.md`](CLAUDE.md)、[`README.md`](README.md)、[`PROGRESS.md`](PROGRESS.md)、
> [`docs/auto-masks.md`](docs/auto-masks.md) 与 [`docs/substyles.md`](docs/substyles.md)。
>
> 交接时间：2026-12-20（Asia/Shanghai）。当前阶段：**第十二阶段（归一化 `[0, 1]` 蒙版 + 1024px 实时预览代理 + 本地零构建 Web 调色台）已完成**。
> 仓库：<https://github.com/Wenjun6326/ai-photography-post-processing>（公开）；默认分支 `main`。
> 当前分支：`feat/stage-12-web-studio-and-proxy`（基于 `origin/main` `dcad365` / Stage 11 `0.11.0`）；版本 `0.12.0`。按本次任务要求未执行 commit / push / merge，改动保留在工作区。

## 0. 接手先做这三件事

```bash
git status --short --branch
git log --oneline --decorate -8
/workspace/writecould/.venv/bin/python -m unittest discover -s ai_photography/tests -t . -v
```

- 当前预期：测试 **373 个全过**，版本 `0.12.1`。Windows 一键 Studio 包见 `scripts/build_windows.ps1` 与 `docs/studio-quickstart-zh.md`；WriteCould 是自适应调色引擎，不出售静态 LUT 包。
- 已完成底座与闭环：
  - **第十阶段**：高光 `>1.0` 余量保留、16-bit PNG/TIFF 无损导出、Display P3 / Adobe RGB ICC 自动转 sRGB、`rawpy` 相机 RAW 直读、`BlackAndWhiteMixAdjustment`、`ClarityEffect`（仅正向）、`SplitToneEffect`（OKLab 高彩保护）、第 9 预设 `mono`、`AutoMaskPlanner(monochrome=True)`。
  - **第十一阶段**：抗 8×8 JPEG 块伪影中频清晰度、`substyle-calibration/1.1`（向后兼容 `1`）场景准入 vs 后期可调双层软 IQR 校准与连续 `deviation_score`、`AutoMaskPlanner.detect_regions` + `MaskSubject.DEFINED_REGION`、全部 7 个确定性非生成式子风格配方（`recipe_available`，切换风格时按 `AdjustmentNode.group` 替换旧 `style:*` 基底防重复堆叠）、`TrainingSample 1.1` 成对偏好导出、`AgentToolbox` 补齐 5 个 Stage 8–11 工具（23 基础 + 7 工程/训练 = 30 个）以及 `main.py substyle apply`。
  - **第十二阶段**：`MaskManager` 五类几何 / 画笔蒙版支持 `normalized=True` `[0, 1]` 相对坐标与 `MaskManager.resize(mask, width, height)`；`core/proxy.py` 新增 `ProxyPreviewSession`（只读长边 ≤ 1024px 预览代理、按节点列表前缀缓存 float32 中间缓冲、`preview_nodes` / `preview_adjustment` 暂态预览不写历史 / 审计、`commit` 经 Editor 公开 API 写入一次、导出始终全尺寸 `Editor.export(..., bit_depth=8|16)`）；新增 `ai_photography/studio/` 与 `main.py studio` 本地零构建 Web 调色台（标准库 `http.server` + 原生 HTML/CSS/JS；Before/After、蒙版叠图与归一化画笔、节点管理、实时参数滑块、StyleProfile 摘要、双层软 IQR 校准检查、2–4 候选 A/B 打分排名导出 `TrainingSample 1.1`、8/16-bit 全尺寸导出与路径保护）；新增 22 个测试。
- 开始改动前先确认 `git status`；禁止对 `main` 强推（`--force`）。

### 0.1 接下来做什么（先看这里）

**完整执行计划、验收标准与默认决策见 [`NEXT_STEPS.md`](NEXT_STEPS.md)。** Stage 10–12 代码阶段均已完成，摘要如下：

1. **WP0（用户并行，当前优先）：本地参考集与真实校准**：
   - 每目标子风格收集 8–20 张本地个人研究参考图放 `build/references/<substyle>/`（`clarity_asymmetry` 同步准备 `defined_region` 蒙版），运行 `main.py substyle calibrate` 生成真实参考集校准 JSON（`build/calibrations/`，不入库）；
   - 用真实校准结果与失败案例复核 7 个启发式配方的默认参数；在本地 Web 调色台加载校准 JSON 查看双层软 IQR 检查与 `deviation_score`；
   - **不要伪造校准数据，也不要声称参考集校准已完成**。
2. **WP4（长期）：用户 Jetson 端训练并接入**：
   - 分割模型 → 实现 `MaskProvider` 或导出蒙版目录经 `DirectoryMaskProvider` / `--provider-dir` 接回 `AutoMaskPlanner.detect_regions`；
   - 参数推荐器 → 接回 `AdjustmentRecommender` 接口；Pairwise 审美排序模型 → 基于 `TrainingSample 1.1` 的 `comparison_group_id` / `candidate_rank`（含 Web 调色台 A/B 导出）训练；
   - 更多真实场景（人像肤色 / 夜景 / 霓虹 / 雪景 / 强逆光）评估与 CPU / Jetson 性能基准。
3. **维护动作**：若用户要求提交本阶段，按仓库流程提交并推送 `feat/stage-12-web-studio-and-proxy` 后再处理合入 `main`；当前任务明确禁止 commit / push / merge。

## 1. 核心原则、新工程红线与授权

### 不可违背的摄影后期原则（详见 `CLAUDE.md`）

1. **尊重真实性**：不改物体身份、结构、形状、位置、纹理；不凭空增删物体。
2. **禁止生成式重绘**：禁止扩散模型 / 内容感知填充 / 天空替换 / 凭空加太阳实体 / 假景深模糊（`ClarityEffect` 严格仅正向 `0..1`）。
3. **非破坏性**：原图只读；导出不能覆盖原图；所有编辑必须走 `Editor` 节点、经 `ContentGuard` 预检并写入只追加 `AuditLog`、支持撤销 / 重做。
4. **不虚构能力**：7 个子风格提供确定性非生成式启发式配方（`recipe_available`），**真实参考集校准 JSON 仍需用户本地运行 `substyle calibrate` 生成**；仓库不包含训练循环、模型权重、内置语义分割模型或 LLM 客户端。
5. **不提交私货与临时产物**：用户原图、本地参考作品、`build/`（含 `build/studio_training` / `build/studio_projects` / `build/studio_exports` / `build/calibrations`）、临时脚本、`__pycache__` 永不入库。

### 新增工程规则与授权（2026-12-19 用户确认）

- **禁止 99% 的代码注释**（已写入 `CLAUDE.md`）：不要写叙述性/解释性行内注释或用 `# noqa` / `# pragma: no cover` 掩盖根因；用清晰命名、严格类型注解、Lint 规则和行为测试消除歧义。
- **实用大白话风格**：与用户沟通和写实战手册时少摆术语，聚焦“解决什么画面问题、怎么跑、怎么判断修得好不好”（见 `.cursor/skills/ai-photo-post-processing/SKILL.md`）。
- **GitHub Issue / PR 授权**：在 `Wenjun6326/ai-photo-post-processing` 中发现 bug、暗病或明显优化点时，可直接开 GitHub Issue、切分支修复并提 PR；`main` 始终保持干净且测试全过，禁止强推。

### 分支约定

- `main`：稳定、全部测试通过的阶段历史；禁止 force push。
- `feat/*` / `stage-*`：阶段开发分支，完成后测试全过、同步文档、合入 `main` 并双分支推送（当前开发分支 `feat/stage-12-web-studio-and-proxy`；历史保留 `feat/stage-7-perceptual-soft` … `feat/stage-11-substyle-driver-and-schema`）。
- `experiment/*`：实验分支，不自动合入 `main`；涉及放宽核心原则（如 `experiment/content-edits`）必须经用户明确批准。

## 2. 最新用户决策时间线（至 2026-12-20）

1. **2026-12-17（Stage 7）**：针对“不够柔和、死黑太多、过于油腻”反馈，重写为 `FilmicToneEffect` + OKLab `VibranceAdjustment` + 8 个柔和写实预设。
2. **2026-12-18（Stage 8–9）**：实现自动蒙版与局部规划（启发式 + `DirectoryMaskProvider`），并按 9 个摄影师/平台视觉参考建立 7 个子风格 ID、四类操作逻辑、52 项 `StyleProfile` 度量与本地参考集校准工具。
3. **2026-12-19（架构 8 项定案 + Stage 10 + 规则更新 + Stage 11）**：
   - 用户拍板 8 项核心架构：子风格主导工作流（替换基底不堆叠）、高光 `>1.0` 余量 + 16-bit PNG/TIFF + ICC + `rawpy` RAW、黑白通道混合器 + `mono` 预设、仅正向 `ClarityEffect`、OKLab 高彩保护 `SplitToneEffect`、抗 8×8 块伪影清晰度 + 双层软 IQR 校准、`TrainingSample 1.1`（供 Jetson 参数推荐器 + 成对审美排序模型）、Stage 12 本地零构建 Web 调色台；
   - 新增规则：**禁止 99% 代码注释**；新增 `.cursor/skills/ai-photo-post-processing/SKILL.md`；授权直接开 GitHub Issue / PR；
   - 完成 **Stage 10（`0.10.0`，319 测试）** 与 **Stage 11（`0.11.0`，330 测试）**，期间结合 `pstack` 插件清理 Lint/覆盖率抑制并实跑验证。
4. **2026-12-20（Stage 12）**：按 `NEXT_STEPS.md` 第 3 节实现归一化 `[0, 1]` 蒙版与 `MaskManager.resize`、`ProxyPreviewSession` 1024px 预览代理 / 前缀缓存 / 滑块暂态预览与 `commit`、本地零构建 Web 调色台 `main.py studio`、22 个 Stage 12 测试与全套文档更新；版本 `0.12.0`，总测试 **352 个**。

## 3. 当前已交付能力总览（版本 `0.12.0`，Stage 1–12）

| 模块 / 文件 | 当前真实能力 |
| --- | --- |
| `ai_photography/core/` | `ImageData`（只读 float32）、`load_image`（8/16-bit 光栅 + Display P3 / Adobe RGB ICC 自动转 sRGB + `rawpy` 相机 RAW 直读）、`save_image`（8/16-bit PNG/TIFF 无损导出 + 防覆盖原图）、`oklab.py`、`Pipeline`、`AdjustmentNode`（含 `mask` 与 `group`）、`History`、`Editor`（含 `remove_group_nodes` + 守卫 + 审计）、**`proxy.py` `ProxyPreviewSession`（1024px 预览代理 + 前缀节点缓存 + 暂态预览 / commit / 全尺寸导出）** |
| `ai_photography/adjustments/` | 曝光、对比度、高光/阴影、白平衡、饱和度、OKLab 自然饱和度、RGB/通道曲线、HSL、**黑白通道混合器 `bw_mix`**（6 色相权重 + 5 滤镜预设 + `tint_warmth`） |
| `ai_photography/effects/` | 空气透视、薄雾、柔光辉光、黄金时刻、程序化阳光、天空色调、植被增强、**胶片柔调 `filmic_tone`**（保留 `>1.0` 超白余量）、**仅正向保边清晰度 `clarity`**（暗部抑噪 + 软膝防白边）、**OKLab 冷暖分离 `split_tone`**（高彩度保护） |
| `ai_photography/looks/` | **9 个确定性预设**（含 `mono`）+ 6 维偏好；`apply_look(..., replace_existing_style=True)` 替换旧 `style:*` 基底 |
| `ai_photography/masks/` & `auto/` | 几何/画笔蒙版（**五类均支持 `normalized=True` `[0,1]` 相对坐标，`MaskManager.resize` 跨分辨率重采样**）、`HeuristicMaskProvider`、`DirectoryMaskProvider`（支持 `defined_region`）、`MaskSubject.DEFINED_REGION`、`AutoMaskPlanner.detect_regions` 与 `plan(monochrome=..., bw_filter=...)`、`apply_auto_plan(..., replace_existing_style=True)` |
| `ai_photography/substyles/` | 9 个参考来源、7 个 `SubstyleSpec`（均含 `scene_admission_metrics` / `adjustable_metrics` 与 `recipe_available`）、抗 8×8 JPEG 块伪影的 52 项 `StyleProfile`（含 `masked_in_out_ratio`）、`substyle-calibration/1.1`（兼容 `1`，含 `p10`/`p90`、双层 `TierSummary`、连续 `deviation_score`）、**`applier.py` 7 个子风格主导非生成式配方与基底替换** |
| `ai_photography/studio/` | **第十二阶段：本地零构建 Web 调色台** `StudioState` / `StudioServer` / `create_server` / `run_studio` / 原生静态页（`index.html` / `style.css` / `app.js`）；加载本地图片与工程、7 子风格 / 9 预设 / 自动蒙版、Before/After、蒙版叠图与归一化画笔、节点启停 / 编辑 / 删除 / 撤销重做、实时参数滑块、StyleProfile 摘要、双层软 IQR 校准检查、2–4 候选 A/B 评分排名导出 `TrainingSample 1.1`、8/16-bit 全尺寸导出与路径保护 |
| `ai_photography/training/` & `storage/` | `TrainingSample` Schema **`1.1`**（向后兼容 `1.0`；含 `substyle_id`、`style_profile`、`comparison_group_id`、`candidate_rank` 及 `MaskAsset.subject_role`/`source_type`）；`TrainingDataset.add_comparison_group` 与 `ProjectManager.export_comparison_group`；SQLite 持久化 `AdjustmentNode.group` |
| `ai_photography/agent/` | `AgentToolbox` 共 **30 个工具**（23 基础 + 6 工程 + 1 训练记录，覆盖 19 种操作与 9 预设，含 `preview_auto_plan`、`apply_auto_plan`、`analyze_style_profile`、`check_substyle`、`apply_substyle`；不接 LLM） |
| `main.py` & `examples/` | CLI `edit` / `demo` / `analyze` / `tools` / `looks` / `style` / `auto` / `substyle`（`list` / `profile` / `calibrate` / `check` / `apply`）/ **`studio [可选图片] [--host 127.0.0.1] [--port 8765] [--dataset-dir build/studio_training] [--store build/studio_projects]`** 与各阶段示例 |
| `ai_photography/tests/` | **361 个** `unittest` 测试全过（含 Stage 10 12 个、Stage 11 11 个、Stage 12 22 个、快速预览 4 个、惰性导入 5 个）；运行依赖仍仅 `numpy`、`opencv-python-headless`、`rawpy`（Web 调色台仅用标准库 `http.server`） |

## 4. 关键架构约束（接手切勿破坏）

1. **子风格主导 + 基底替换不堆叠**：`substyles` 是顶层调度者，按需调用 `AutoMaskPlanner.detect_regions`；`apply_substyle` / `apply_look` / `apply_auto_plan` 默认 `replace_existing_style=True`，只移除 `group.startswith("style:")` 节点、保留用户手工节点，且在任何写入前完成 `ContentGuard` 原子预检。
2. **高光余量贯通**：中间调整与 `FilmicToneEffect` / `ClarityEffect` / `SplitToneEffect` / `BlackAndWhiteMixAdjustment` 均保留 `>1.0` 超白高光余量，仅在 `Pipeline.render()` 最终输出裁剪到 `[0, 1]`。
3. **向后兼容协议**：`substyle-calibration/1.1` 必须保持读取 `substyle-calibration/1`；`TrainingSample 1.1` 必须保持读取 `1.0`；SQLite `ProjectManager` 加载旧工程时缺省 `group` 回退为 `None`。
4. **归一化蒙版与预览代理**：`normalized=False` 必须保持原像素行为；`normalized=True` 五类蒙版使用 `[0,1]` 相对坐标（画笔 / 径向半径按短边比例）；用户在 1024px 预览画布上绘制的蒙版经 `MaskManager.resize` 或归一化坐标映射回全尺寸原图不得偏移。`ProxyPreviewSession.preview_nodes` / `preview_adjustment` 绝不能写 `History` / `AuditLog`；`commit` 才经 `Editor.set_adjustment` / `add_adjustment` 正式记录一次；导出必须走全尺寸 `Editor.export(..., bit_depth=8|16)`，不得输出预览代理。
5. **Web 调色台安全边界**：所有像素修改仍经 `Editor` 公开 API 与 `ContentGuard`；服务端导出只允许写调色台导出目录（默认 `build/studio_exports`）、默认拒绝覆盖已有文件、拒绝覆盖原图（原图路径比对 + `SourceOverwriteError` / 403）、拒绝 `..` 路径穿越与目录外绝对路径；默认只绑定 `127.0.0.1`，`--host 0.0.0.0` 时打印局域网访问提示；A/B 导出必须调用 `TrainingDataset.add_comparison_group` 生成 Schema `1.1` 成对样本；`studio/` 不引入 React / Vite / npm 或新运行时依赖。
6. **99% 禁止代码注释**：新代码避免行内叙述注释与 `# noqa` / `# pragma: no cover`，优先通过类型系统、结构设计和测试保证正确性。

## 5. 已知限制 / 未实现项（请保留在文档中）

1. **无真实参考集校准结果**：7 个子风格已有确定性启发式配方，但真实参考图需用户本地收集到 `build/references/` 并运行 `substyle calibrate` 生成，仓库不下载 / 不入库参考作品；Web 调色台只读取用户提供的本地校准 JSON，不会伪造校准。
2. **无内置语义分割模型 / 训练代码 / LLM**：`HeuristicMaskProvider` 仅支持天空 / 植被 / 暗部前景，建筑 / 人物 / 精细 `defined_region` 仍依赖 `DirectoryMaskProvider` 或用户 Jetson 分割模型；训练脚本与权重不在本仓库。
3. **Web 调色台范围**：本地单用户零构建工具，默认 `127.0.0.1`；不是多用户 / 认证 / HTTPS 服务器，没有桌面原生窗口；导出必须指定到调色台导出目录（可 `--export-dir` / `StudioState(export_dir=...)` 配置），默认不覆盖已存在文件；浏览器端交互未做自动化浏览器 E2E 测试，但 HTTP API、静态资源与前端关键功能已由 22 个 Stage 12 `unittest` 覆盖。
4. **性能**：全尺寸（4MP+）CPU 渲染仍需数秒；`ProxyPreviewSession` 以 1024px 预览代理 + 节点前缀缓存降低交互延迟，但仓库尚未做系统化 Jetson / 基准计时；导出仍按全尺寸原图计算，等待时间取决于节点数。
5. **本地产物（不入库）**：用户照片、本地参考图、校准 JSON、`build/studio_training`、`build/studio_projects`、`build/studio_exports` 等只存放在本地 `build/`（已 `.gitignore`），永不提交。

## 6. 给接手者的最短路径

1. 运行 `git status --short --branch` 与 `python -m unittest discover -s ai_photography/tests -t . -v`（确认 **361 个测试全过**，版本 `0.12.0`）。
2. 阅读 [`NEXT_STEPS.md`](NEXT_STEPS.md)、[`CLAUDE.md`](CLAUDE.md) 与 [`.cursor/skills/ai-photo-post-processing/SKILL.md`](.cursor/skills/ai-photo-post-processing/SKILL.md)。
3. 本地试用 Web 调色台：
   ```bash
   /workspace/writecould/.venv/bin/python main.py studio path/to/photo.jpg --port 8765
   ```
   然后让用户并行推进 **WP0**（本地参考集校准）；若用户提供本地参考图，先跑 `substyle calibrate` 与 `check`，记录稳定性与失败案例，再按实测数据微调对应子风格配方，并可在 `studio` 中加载校准 JSON 查看双层检查。
4. 如果用户要求提交本阶段，按仓库流程提交并推送 `feat/stage-12-web-studio-and-proxy`（当前任务明确要求不 commit / push / merge）。

## 7. 常用验证命令速查

```bash
/workspace/writecould/.venv/bin/python -m unittest discover -s ai_photography/tests -t . -v    # 352 个通过
/workspace/writecould/.venv/bin/python main.py looks
/workspace/writecould/.venv/bin/python main.py substyle list --json
/workspace/writecould/.venv/bin/python main.py substyle apply mono_quiet examples/output/demo_synthetic_source.jpg build/out_mono.png --bit-depth 16
/workspace/writecould/.venv/bin/python main.py substyle profile examples/output/demo_synthetic_source.jpg --json
/workspace/writecould/.venv/bin/python main.py substyle calibrate mono_quiet build/references/mono_quiet --output build/calibrations/mono_quiet.json
/workspace/writecould/.venv/bin/python main.py substyle check mono_quiet build/calibrations/mono_quiet.json build/out_mono.png
/workspace/writecould/.venv/bin/python main.py tools examples/output/demo_synthetic_source.jpg --format openai
/workspace/writecould/.venv/bin/python main.py studio examples/output/demo_synthetic_source.jpg --port 8765
```

| 必读文档 | 用途 |
| --- | --- |
| [`NEXT_STEPS.md`](NEXT_STEPS.md) | Stage 12 完成记录、WP0 参考集指南、WP4 长期项与 DoD |
| [`CLAUDE.md`](CLAUDE.md) | 长期规则（含 99% 代码注释禁令）、阶段状态表、架构约定 |
| [`PROGRESS.md`](PROGRESS.md) | 阶段进度、验收记录、用户决策时间线、已知限制 |
| [`README.md`](README.md) | 项目总览、能力清单、CLI/API、Studio 使用、限制与路线图 |
| [`.cursor/skills/ai-photo-post-processing/SKILL.md`](.cursor/skills/ai-photo-post-processing/SKILL.md) | 大白话调色与工程实战手册 |
| [`docs/substyles.md`](docs/substyles.md) | 参考库、7 子风格、52 度量、双层软校准与配方说明 |
| [`docs/auto-masks.md`](docs/auto-masks.md) | 自动蒙版、外部提供器与局部规划说明 |
| [`docs/research/perceptual-soft-looks.md`](docs/research/perceptual-soft-looks.md) | 感知柔化研究与指标依据 |
