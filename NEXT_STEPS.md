# 下一步执行计划（NEXT_STEPS）

> 交接用执行清单。谁接手、先做什么、交付什么、怎么验收，看这一页。
> 与 [`HANDOFF.md`](HANDOFF.md)、[`PROGRESS.md`](PROGRESS.md)、[`CLAUDE.md`](CLAUDE.md)、
> [`docs/substyles.md`](docs/substyles.md) 同步维护；冲突时以用户最新指示为准。
>
> 最近更新：2026-12-20（Asia/Shanghai）。
> 当前基线：**第十二阶段已完成**（版本 `0.12.0`，测试 **352 个全部通过**；工作区在 `feat/stage-12-web-studio-and-proxy`，按本次任务要求未 commit / push / merge）：包含第十阶段色彩/RAW/16-bit 底座与三大非生成式原语（`bw_mix` / 正向 `clarity` / OKLab `split_tone` / `mono` 预设），第十一阶段抗 8×8 JPEG 块伪影清晰度、双层软 IQR 校准（`substyle-calibration/1.1` + `deviation_score`）、7 个子风格主导非生成式配方（`recipe_available`，替换基底防重复堆叠）、`TrainingSample 1.1` 成对偏好导出、`AgentToolbox` 30 个工具与 `main.py substyle apply`，以及第十二阶段归一化 `[0, 1]` 蒙版 / `MaskManager.resize`、`ProxyPreviewSession` 1024px 实时预览代理（前缀节点缓存 + 滑块暂态预览 / 一次 `commit` + 全尺寸导出）、本地零构建 Web 调色台 `main.py studio`（Before/After、蒙版叠图 / 归一化画笔、节点管理、实时参数滑块、StyleProfile 与双层软 IQR 检查、A/B 2–4 候选评分排名导出 `TrainingSample 1.1`、8/16-bit 全尺寸导出与原图 / 任意路径保护）。
> 当前待做核心：代码阶段 Stage 10–12 已全部完成；下一步由用户推进 **WP0 本地参考集与真实校准**（产出真实校准 JSON，不伪造数据），长期推进 **WP4 Jetson 训练接入与更多场景 / 性能评估**。

## 0. 一句话计划

**Stage 10、Stage 11 与 Stage 12 已全部完成（当前版本 `0.12.0`，352 个测试通过）。代码侧下一步优先：本地调色台已可用，等待用户并行推进 WP0 本地参考图集校准（产出真实校准 JSON 并微调 7 个启发式配方）与 WP4 Jetson 训练 / 模型接入、多场景真实照片评估与性能基准。**

## 1. 当前基线 / 不可破坏的红线

- 版本 `0.12.0`；测试 **352 个全过**；基于 `origin/main` `dcad365`（Stage 11 `0.11.0`），当前工作区在 `feat/stage-12-web-studio-and-proxy`（按本次任务要求未 commit / push / merge）；运行依赖仍仅 `numpy`、`opencv-python-headless`、`rawpy`（Web 调色台只用 Python 标准库 `http.server`）。
- **摄影后期六大底线**：非生成式、非破坏性、原图只读、不覆盖原图、不增删物体、不改结构纹理；所有编辑必须经 `Editor` + `ContentGuard` + 只追加 `AuditLog`；`ClarityEffect` 严格仅正向（不做假景深模糊）；切换风格时按 `AdjustmentNode.group` 替换旧 `style:*` 基底，不重复堆叠多个 `FilmicToneEffect`。
- **工程新红线（2026-12-19 用户确认）**：
  - **禁止 99% 代码注释**（见 `CLAUDE.md`）：靠清晰代码、严格类型注解、Lint 规则和测试堵死问题，不写叙述性行内注释，不用 `# noqa` / `# pragma: no cover` 糊弄；
  - **实用大白话沟通**：关注“解决什么画面硬伤、怎么跑、怎么判断效果”；
  - **GitHub Issue / PR 授权**：在仓库中发现 bug 或明确优化点时，可直接开 Issue、切分支修完并提 PR；禁止对 `main` 强推。
- **诚实边界**：7 个子风格当前提供的是确定性非生成式启发式配方（`recipe_available`），**真实参考集校准 JSON 仍需用户本地收集参考图后运行 `substyle calibrate` 生成**；仓库不包含训练循环、模型权重、内置语义分割模型或 LLM 客户端；用户原图、参考作品、`build/` 永不入库。

## 2. 总体顺序与状态

| 顺序 | 工作包 | 谁做 | 状态 | 依赖 | 核心交付 |
| --- | --- | --- | --- | --- | --- |
| — | **Stage 10：色彩/RAW/16-bit 底座 + 三大原语 + `mono`** | 编码代理 | ✅ 已完成（`04160c2`） | — | 高光余量保留、16-bit PNG/TIFF、ICC、RAW、`bw_mix`、`clarity`、`split_tone`、`mono` |
| — | **Stage 11：双层软 IQR 校准 + 子风格总控 + `TrainingSample 1.1` + Agent 闭环** | 编码代理 | ✅ 已完成（`496fa37`） | — | 抗 8×8 块清晰度、`substyle-calibration/1.1`、7 子风格配方与基底替换、`TrainingSample 1.1` 成对导出、30 Agent 工具、`substyle apply` |
| — | **Stage 12：1024px 实时预览代理 + 归一化蒙版 + 本地零构建 Web 调色台** | 编码代理 | ✅ 已完成（`0.12.0`，工作区待提交） | 无 | 归一化 `[0, 1]` 蒙版 + `MaskManager.resize`、`ProxyPreviewSession` 前缀节点缓存与滑块暂态预览 / 一次 `commit`、`main.py studio` Web 调色台 + A/B 导出 `TrainingSample 1.1` + 22 新测试（总 352） |
| **1（下一步）** | **WP0：用户本地参考集与真实校准** | 用户 | ⏳ 待用户 | 无 | 每目标子风格 8–20 张放 `build/references/`；产出真实校准 JSON 并微调启发式配方；Web 调色台加载本地校准 JSON 查看双层软 IQR 与 `deviation_score` |
| 2（长期） | **WP4：Jetson 模型训练与接入 / 更多场景 / 性能基准** | 用户 + 编码代理 | ⏳ 长期 | 用户模型与数据 | 分割模型接 `MaskProvider` / `--provider-dir`、`AdjustmentRecommender` 与 Pairwise 排序模型、多场景实拍验证 |

## 3. Stage 12：1024px 预览代理 + 归一化蒙版 + 本地零构建 Web 调色台（✅ 已完成，`0.12.0`）

**分支**：`feat/stage-12-web-studio-and-proxy`；版本 `0.12.0`；**未新增第三方运行依赖**（使用 Python 标准库 `http.server` + 原生 HTML/CSS/JS，零前端构建步骤）；按本次任务要求未 commit / push / merge。实现文件：`ai_photography/masks/mask_manager.py`、`ai_photography/core/proxy.py`、`ai_photography/studio/`、`main.py`、`ai_photography/tests/test_stage12_normalized_masks_and_proxy.py`、`ai_photography/tests/test_stage12_studio_http.py`；全套 **352 个测试通过**。

### 3.1 归一化 `[0, 1]` 蒙版坐标与跨分辨率重采样（`ai_photography/masks/mask_manager.py`）

- 矩形、线性渐变、径向渐变、多边形、画笔蒙版支持 `normalized: bool = False`：
  - `normalized=False`（默认）完全兼容现有像素坐标调用；
  - `normalized=True` 接受 `[0, 1]` 相对坐标（画笔半径按短边比例），保证在 1024px 预览画布上绘制或调整的蒙版套回全尺寸原图（4MP/24MP/RAW）丝毫不偏。
- 提供 `MaskManager.resize(mask, width, height)` 辅助，用于在 1024px 预览代理与全尺寸原图之间平滑重采样已有位图蒙版。

### 3.2 1024px 实时预览代理管线 + 节点缓存 + 滑块防抖（`ai_photography/core/proxy.py` 或 `core/pipeline.py`）

- 新增 `ProxyPreviewSession`：
  - 构造时从 `Editor.original` 生成一份只读的 1024px 长边预览原图（不放大，保留原图不变）；
  - **前置节点级缓存**：按节点列表前缀缓存中间 float32 缓冲区，当用户只拖动最后一个或某个节点滑块时，直接复用前面未变动节点的缓存输出，仅重算受影响后缀节点（将 4MP 渲染 6s 级延迟压至 1024px 约 100–250ms）；
  - **滑块防抖 / 暂态预览**：提供 `preview_nodes(...)` / `preview_adjustment(...)` 渲染实时预览图，**拖动过程中不写入 `History` 和 `AuditLog`**；用户松手确认时调用 `commit` 走 `Editor` 公开 API 正式写入一次历史与审计，防止拖动滑块产生几百条垃圾历史；
  - 导出成片时始终对全尺寸 `Editor.original` 执行 `Editor.export(..., bit_depth=8|16)`，绝不拿 1024px 预览图充当成片。

### 3.3 本地零构建 Web 调色台（`ai_photography/studio/` + `main.py studio`）

- 启动方式：`python3 main.py studio [可选图片路径] [--host 127.0.0.1] [--port 8765] [--dataset-dir build/studio_training] [--store build/studio_projects]`；默认绑定 `127.0.0.1`（若在 Jetson 上局域网访问需显式 `--host 0.0.0.0` 并打印访问提示）。
- 核心界面与交互（零构建单页原生前端，不引入 React/Vite/npm）：
  1. **左侧栏**：加载本地图片 / 工程、选择 7 个子风格（`apply_substyle`）或 9 个预设（`apply_look`）或自动蒙版（`apply_auto_plan`），切换时自动替换旧 `style:*` 基底；
  2. **中间画布**：Before/After 滑动对比条、蒙版半透明叠图、鼠标画笔绘制 `defined_region` 或局部蒙版（归一化 `[0, 1]` 坐标实时映射到预览与全尺寸原图）；
  3. **右侧参数与体检面板**：当前节点列表（启停 / 删改 / 撤销 / 重做）、实时参数滑块（走 1024px 代理缓存，松手 commit）、实时 `StyleProfile` 摘要与本地校准 JSON 的双层软 IQR 检查进度条（分别展示场景准入与后期可调偏离度 `deviation_score`）；
  4. **底部 A/B 多候选对比与训练数据导出栏**：对同一张原图一键保存 2–4 个候选方案（例如对比不同子风格或不同 `clarity`/`split_tone` 力度），并排看图、打 1–5 星并排定名次（`candidate_rank`），一键调用 `TrainingDataset.add_comparison_group` 导出带 `comparison_group_id` 的 `TrainingSample 1.1` 训练数据；
  5. **无损导出按钮**：支持 8-bit JPG/PNG 与 16-bit PNG/TIFF 导出，严格禁止覆盖原图路径。
- 安全与工程边界：
  - 所有像素修改必须走 `Editor` 公开 API 与 `ContentGuard`，服务端禁止任意路径覆盖写盘（导出路径校验 + 防覆盖原图）；
  - 针对归一化蒙版、`ProxyPreviewSession` 缓存一致性 / 防抖语义、HTTP API 端点（加载/预览/commit/切风格/校准检查/A/B 导出/防覆盖原图）编写完整 `unittest` 自动化测试。

### 3.4 Stage 12 完成标准（Definition of Done）

- [x] 归一化 `[0, 1]` 蒙版、1024px `ProxyPreviewSession` 缓存与防抖、本地 Web 调色台与 `main.py studio` 全部真实可用；
- [x] 新增 Stage 12 完整测试（22 个），全套 `unittest` 100% 通过（**352 个**）；
- [x] 预览拖动不污染 `History` / `AuditLog`，导出走全尺寸原图且禁止覆盖原图；
- [x] 零新增第三方依赖；遵循 99% 代码注释禁令（用类型、结构与测试代替注释）；
- [x] 同步更新 `README.md`、`CLAUDE.md`、`HANDOFF.md`、`PROGRESS.md`、`NEXT_STEPS.md` 与 `.cursor/skills/ai-photo-post-processing/SKILL.md`，版本号升至 `0.12.0`；
- [ ] 合入 `main` 并推送（按本次任务要求未执行 commit / push / merge，保留工作区改动待用户决定）。

## 4. WP0：用户本地参考集与真实校准（与 Stage 12 并行）

> Owner：用户。仓库永不抓取、下载或入库参考作品；参考图仅存本地 `build/references/`。

- 每个目标子风格收集 8–20 张多场景、多光线本地参考图（`clarity_asymmetry` 准备同名 `defined_region` 蒙版），运行：

```bash
python3 main.py substyle calibrate mono_quiet build/references/mono_quiet \
    --output build/calibrations/mono_quiet.json \
    --source-note "本地个人研究参考集；多场景"
python3 main.py substyle calibrate clarity_asymmetry build/references/clarity_asymmetry \
    --mask-dir build/references/clarity_asymmetry_masks \
    --output build/calibrations/clarity_asymmetry.json
```

- 检查输出中的双层指标（场景准入 vs 后期可调）、`p10`/`p25`/`p75`/`p90` 稳定性、warnings 与反例 `deviation_score`；若发现某子风格启发式配方在实拍图上系统性偏离真实校准核心区间，再开单独优化 PR 微调配方参数。

## 5. WP4：长期 / 用户 Jetson 训练与生态

- **Jetson 训练与接回**：用户利用 Stage 11 已就绪的 `TrainingSample 1.1`（含 52 项 `style_profile`、`substyle_id`、带 `subject_role`/`source_type` 的蒙版、`comparison_group_id` 与 `candidate_rank`）在 Jetson 上自行训练：
  1. 分割模型 → 实现 `MaskProvider` 或导出蒙版目录经 `DirectoryMaskProvider` 接回 `AutoMaskPlanner.detect_regions`；
  2. 参数推荐器 → 接回 `AdjustmentRecommender` 接口；
  3. Pairwise 审美排序模型 → 基于 A/B 对比组自动在多个候选方案中择优。
- **更多实拍场景与性能基准**：补齐人像肤色、夜景、霓虹、雪景、强逆光、建筑细边缘实测与 Jetson CPU 耗时基准（写入 `README.md`）。
- **LLM 编排 / 内容编辑边界**：`AgentToolbox` 已具备 30 个 OpenAI-compatible 工具，但是否接入真实 LLM 或放宽内容守卫做内容编辑（`experiment/content-edits`），均需用户明确批准后另立阶段，不默认开启。

## 6. 用户未回复时的默认决策

| 问题 | 默认策略 |
| --- | --- |
| 下一步做什么？ | Stage 10–12 代码阶段已完成；优先推进 **WP0**（本地参考集校准）与 **WP4**（Jetson 模型训练 / 多场景 / 性能），不伪造校准数据 |
| Web 调色台绑定地址？ | 默认 `127.0.0.1` loopback；显式 `--host 0.0.0.0` 时才开放局域网（便于 Jetson 场景）并打印访问提示 |
| 参考集未到如何处理子风格？ | 保留当前 7 个确定性启发式配方（`recipe_available`），不伪造真实校准 JSON，等用户本地参考集到位后再按数据微调 |
| 调色台导出路径？ | 只允许写到调色台导出目录（默认 `build/studio_exports`，可 `--export-dir` 配置），默认拒绝覆盖已有文件、绝不覆盖原图；不开放任意路径写盘 |
| 发现 bug 或优化点怎么处理？ | 依用户授权，直接开 GitHub Issue、切分支修完并提 PR；禁止对 `main` 强推 |
| 注释规范？ | 严格执行 `CLAUDE.md` 的 99% 代码注释禁令（用清晰结构、类型注解与测试表达约束） |
