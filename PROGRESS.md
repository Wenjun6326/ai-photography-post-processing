# 进度文档（PROGRESS）

> 活文档：记录项目进度、用户反馈、验收结果、待办与已知问题。接手前请同时读
> [`HANDOFF.md`](HANDOFF.md)、[`NEXT_STEPS.md`](NEXT_STEPS.md)、[`CLAUDE.md`](CLAUDE.md)、[`README.md`](README.md)。
>
> 最近更新：2026-12-20（Asia/Shanghai，第十一阶段完成并同步全套交接文档）。
> 当前版本：`0.11.0`；测试：**330 个全部通过**；当前阶段：**第十一阶段（抗压缩块清晰度 + 双层软 IQR 校准 + 子风格主导配方总控 + `TrainingSample 1.1` + Agent 闭环）已完成**。
> 下一步执行计划见 [`NEXT_STEPS.md`](NEXT_STEPS.md)；交接优先读 [`HANDOFF.md`](HANDOFF.md)。

## 1. 一句话状态

在第十阶段打好色彩 / RAW / 16-bit 与三大非生成式原语底座后，**第十一阶段（`0.11.0`）**完成了子风格主导工作流与训练数据 Schema 闭环：`StyleProfileAnalyzer` 升级为抗 8×8 JPEG 块伪影的中频带通清晰度；7 个子风格全部划分 `scene_admission_metrics`（场景准入）与 `adjustable_metrics`（后期可调目标），`substyle-calibration/1.1`（向后兼容 `1`）新增 `p10`/`p90`、双层 `TierSummary` 与连续 `deviation_score`；拆分 `AutoMaskPlanner.detect_regions` 并新增 `substyles/applier.py` 实现 7 个确定性非生成式子风格配方（通过 `AdjustmentNode.group` 与 `replace_existing_style=True` 替换旧基底防重复堆叠）；`TrainingSample` 升级至向后兼容 Schema `1.1`（`substyle_id`、`style_profile`、`comparison_group_id`、`candidate_rank`、蒙版角色与来源）并支持成对偏好对比组导出；`AgentToolbox` 补齐 5 个 Stage 8–11 工具（23 基础 + 7 可选 = 30 个），CLI 新增 `main.py substyle apply`。下一阶段（**Stage 12**）将推进归一化 `[0, 1]` 蒙版坐标、1024px 实时预览代理管线 + 节点缓存与本地零构建 Web 交互调色台。

## 2. 阶段进度

| 阶段 | 状态 | 内容 | 提交 / 备注 |
| --- | --- | --- | --- |
| 第一阶段 | ✅ | 图像 I/O、基础调整、非破坏性流水线、历史、导出、CLI、测试 | `317c0c6` |
| 第二阶段 | ✅ | 蒙版系统、局部调整、白平衡、高光与阴影、曲线、HSL | `2a3e87d` |
| 第三阶段 | ✅ | 图像分析、非生成式氛围 / 光照效果、训练样本格式、性能 | `65de907` |
| 第四阶段 | ✅ | 内容守卫 / 审计、SQLite 工程持久化、工程 → 训练样本桥 | `c3b747f` |
| 第五阶段 | ✅ | Agent 工具调用接口（不接 LLM）、目录 / 校验 / 确认门控 | `82b077e` |
| 第六阶段 | ✅ | 大胆但写实：阳光 / 天空调色 / 植被、预设 + 偏好 | `27710f3` |
| 第七阶段 | ✅ | 感知柔化：`FilmicToneEffect`、OKLab `VibranceAdjustment`、8 预设、调研 | `083a025` |
| 第八阶段 | ✅ | 自动蒙版 + 局部规划（启发式 + 模型 / 外部蒙版）+ CLI + 示例 + 23 测试 + 交接 / 进度 | `ccce900` |
| 第九阶段 | ✅ | 参考库 + 7 个子风格 ID + 四类操作逻辑 + 52 度量 + 本地参考集校准 / 候选检查 + CLI + 示例 + 15 测试 | `974177e` |
| 第十阶段 | ✅ | 高光余量保留 + 16-bit PNG/TIFF 导出 + Display P3/AdobeRGB ICC 转 sRGB + `rawpy` RAW 直读 + `BlackAndWhiteMixAdjustment` + 正向 `ClarityEffect` + OKLab `SplitToneEffect` + 第 9 预设 `mono` + `AutoMaskPlanner(monochrome=True)` + 12 新测试（共 319） | `04160c2`（功能 `0813efe`）；版本 `0.10.0` |
| **第十一阶段** | ✅ **本次** | **抗 8×8 块伪影清晰度 + 场景准入/后期可调双层软 IQR 校准（`substyle-calibration/1.1` + `deviation_score`）+ `AutoMaskPlanner.detect_regions` + 7 个子风格主导非生成式配方（替换基底不堆叠）+ `TrainingSample 1.1` 成对偏好导出 + `AgentToolbox` 5 新工具 + `main.py substyle apply` + 11 新测试（共 330）** | `496fa37`（功能 `eb3a0f5`）；分支 `feat/stage-11-substyle-driver-and-schema`；版本 `0.11.0` |
| **第十二阶段** | ⏳ **下一阶段** | **归一化 `[0, 1]` 蒙版坐标、1024px 实时预览代理管线 + 节点缓存 + 滑块防抖、本地零构建 Web 交互调色台（Before/After 对比、蒙版叠图/画笔、实时双层校准、A/B 多方案对比打分与成对训练样本导出）** | 见第 5 节与 [`NEXT_STEPS.md`](NEXT_STEPS.md) |

## 3. 第十与第十一阶段验收记录

### 3.1 第十阶段验收（`0.10.0`，已合入 `main`）

- [x] `FilmicToneEffect` 与 `oklab.py` 平滑保留 `>1.0` 超白高光余量，下游 `HighlightsShadowsAdjustment(highlights < 0)` 可真实找回超白细节；
- [x] `save_image(..., bit_depth=16)` 支持 16-bit PNG / TIFF 无损导出；
- [x] `load_image` 支持内嵌 Display P3 / Adobe RGB ICC 自动转 sRGB 及 `rawpy` 读取 `.dng`/`.arw`/`.cr2`/`.cr3`/`.nef`/`.raf`/`.orf`/`.rw2` 相机 RAW；
- [x] 实现 `BlackAndWhiteMixAdjustment`（6 色相通道 + 5 光学滤镜预设 + `tint_warmth`）、`ClarityEffect`（严格仅正向 `0..1` + 保边防白边 + `shadow_protection` 暗部抑噪）、`SplitToneEffect`（OKLab 冷暖分级 + `chroma_protection` 高彩度保护）；
- [x] 新增第 9 个风格预设 `mono`（黑白柔调），`AutoMaskPlanner` 支持彩色原片通过 `monochrome=True` + `bw_filter` 进入黑白局部规划；
- [x] 19 种操作与 9 预设全部同步至 Agent 目录与 CLI；12 个新测试（总 319 通过）。

### 3.2 第十一阶段验收（`0.11.0`，已合入 `main`）

- [x] **抗压缩块清晰度**：`StyleProfileAnalyzer` 升级为中频 DoG 带通（`sigma=1.1` vs `2.8`），实测 Q60 JPEG 重压缩下 `masked_in_out_ratio` 仅漂移 `0.015`（`2.287` → `2.272`），保留全部 52 项 `METRIC_INFO` 指标；
- [x] **双层软 IQR 校准**：7 个 `SubstyleSpec` 全部完整划分 `scene_admission_metrics` 与 `adjustable_metrics`；`calibration.py` 升级至 `substyle-calibration/1.1`（向后兼容 `substyle-calibration/1`），输出 `p10`/`p90`、双层 `TierSummary`、`soft_status`（`core_iqr` / `soft_band` / `outside` / `unknown`）及连续 `deviation_score`（核心 IQR 内为 0.0，向外平滑递增）；
- [x] **子风格主导总控与基底替换**：拆分 `AutoMaskPlanner.detect_regions` 并新增 `MaskSubject.DEFINED_REGION`（`DirectoryMaskProvider` 支持 `defined_region.png`）；`substyles/applier.py` 实现全部 7 个确定性非生成式子风格配方（`recipe_available`）；`AdjustmentNode.group` + `Editor.remove_group_nodes` + `replace_existing_style=True` 确保连续切换 7 个子风格及 `apply_look` 始终只保留 1 个 `filmic_tone` 基底且保留手工节点、保持原子守卫预检与 SQLite 持久化；
- [x] **`TrainingSample 1.1` 与成对偏好导出**：`SCHEMA_VERSION = "1.1"`（向后兼容读取 `"1.0"`），新增 `substyle_id`、`style_profile`、`comparison_group_id`、`candidate_rank` 及 `MaskAsset.subject_role`/`source_type`；新增 `TrainingDataset.add_comparison_group` 与 `ProjectManager.export_comparison_group`；
- [x] **Agent 闭环与 CLI**：`AgentToolbox` 补齐 `preview_auto_plan`、`apply_auto_plan`、`analyze_style_profile`、`check_substyle`、`apply_substyle`（基础工具 18 → 23，含工程/训练共 30 个），`record_training_sample` 接入 Schema 1.1 字段；CLI 新增 `main.py substyle apply`；
- [x] **质量与 `pstack` 验证**：全套 **330 个测试**通过（新增 `test_stage11_substyle_driver_and_schema.py` 11 个）；运行 `pstack` 的 `comment-sicko` 审计并清除 4 处 `# noqa` / `# pragma: no cover` 抑制，实跑 `blast-radius` 证明脚本验证所有关键不变量。

### 3.3 验证命令

```bash
python3 -m unittest discover -s ai_photography/tests -t . -v   # 330 个通过
python3 main.py substyle list --json
python3 main.py substyle apply mono_quiet examples/output/demo_synthetic_source.jpg build/out_mono.png --bit-depth 16
python3 main.py substyle profile examples/output/demo_synthetic_source.jpg --json
python3 main.py substyle calibrate mono_quiet build/references/mono_quiet --output build/calibrations/mono_quiet.json
python3 main.py substyle check mono_quiet build/calibrations/mono_quiet.json build/out_mono.png
```

## 4. 用户反馈 / 决策时间线

| 日期 | 用户反馈 / 决定 | 我们的处理 |
| --- | --- | --- |
| 2026-12-17 | 第六阶段花照：“不够柔和，有太多死黑，画面过于油腻”；希望算法理解人眼接受度 | 第七阶段重写影调与色彩（`FilmicToneEffect`、OKLab `VibranceAdjustment`、8 预设）；死黑归零、彩度保留 |
| 2026-12-18 | 黑白建筑照试用 + 询问交互窗口 + 要求“自主使用蒙版（启发式 + 模型两者都做）”+ 交接与进度文件 | 第八阶段：启发式 + `DirectoryMaskProvider` + `AutoMaskPlanner` + CLI + 23 测试 + `HANDOFF.md` / `PROGRESS.md` |
| 2026-12-18 | 提供 9 个摄影师/平台视觉参考，强调“视觉参考库，而非参数标签源”，要提取操作逻辑与子风格约束 | 第九阶段：参考库 + 7 个子风格 ID + 四类操作逻辑 + 52 度量 + 本地参考集校准与检查 |
| 2026-12-19 | 深度架构复盘并拍板 8 项定案（子风格主导、高光余量/16-bit/ICC/RAW、`bw_mix`+`mono`、仅正向 `clarity`、高彩保护 `split_tone`、双层软 IQR 校准、`TrainingSample 1.1`、Stage 12 本地 Web 调色台） | 先落地 **Stage 10（`0.10.0`，319 测试）**，全部原语与色彩/RAW/16-bit I/O 合入 `main` |
| 2026-12-19 | 明确 3 项工程偏好：大白话实用风格、**禁止 99% 代码注释**（靠类型系统/Lint/测试）、授权直接开 GitHub Issue/PR；并要求结合 `pstack` 推进 Stage 11 并推送 | 更新 `CLAUDE.md`（提交 `dba3961`）、新增项目技能手册（提交 `dd6d8f6`）；使用 `pstack`（Feature Playbook + `comment-sicko` + `blast-radius`）完成 **Stage 11（`0.11.0`，330 测试）** 并合入推送（`496fa37`） |
| 2026-12-20 | 检查并要求全面同步 4 份交接/进度/计划/技能文档至 Stage 11（`0.11.0`） | 全文同步 `HANDOFF.md`、`PROGRESS.md`、`NEXT_STEPS.md` 与 `.cursor/skills/ai-photo-post-processing/SKILL.md` 并推送 `origin/main` |

## 5. 后续计划（摘要；完整执行清单见 [`NEXT_STEPS.md`](NEXT_STEPS.md)）

| 顺序 | 工作包 | 谁做 | 依赖 | 交付 / 备注 |
| --- | --- | --- | --- | --- |
| 1（默认立即开始） | **Stage 12：本地零构建 Web 调色台 + 1024px 实时预览代理** | 编码代理 | 无 | 归一化 `[0, 1]` 蒙版、`ProxyPreviewSession`（1024px 代理 + 节点缓存 + 滑块防抖）、`main.py studio`（Before/After、蒙版叠图/画笔、实时双层校准、A/B 多方案打分导出 `TrainingSample 1.1`） |
| 0（并行） | **WP0：本地参考集与真实校准** | 用户 | 无 | 每目标子风格 8–20 张放 `build/references/`；运行 `substyle calibrate` 产出真实校准 JSON 并据此微调启发式配方参数 |
| 2（长期） | **WP4：模型接入 / 真实场景 / Jetson 训练衔接** | 用户 + 编码代理 | 用户模型 / 数据 | Jetson 分割模型接入 `MaskProvider` / `--provider-dir`、参数推荐器与 Pairwise 审美排序训练、人像/夜景/雪景评估、性能基准 |

### 5.1 下一步默认动作（Stage 12）

- [ ] **归一化 `[0, 1]` 蒙版坐标与跨分辨率重采样**（`masks/mask_manager.py`）：几何与画笔蒙版支持 `normalized: bool = False`，确保 1024px 预览画布绘制的蒙版精确映射到全尺寸原图；
- [ ] **1024px 实时预览代理管线 + 节点缓存 + 滑块防抖**（`core/pipeline.py`、`core/editor.py`）：新增 `ProxyPreviewSession`，拖动滑块实时跑 1024px 预览并复用前置未改节点缓存（延迟压至 ~100–250ms），拖动不写历史/审计、松手 `commit` 才写正式节点，导出跑全尺寸原图；
- [ ] **本地零构建 Web 交互调色台**（`studio/`、`main.py studio`）：Python 标准库 `http.server` + 原生单页前端，支持本机 `127.0.0.1` 与 Jetson 局域网调图、Before/After 滑动画布、蒙版半透明叠图与画笔、实时 `StyleProfile` 与双层软 IQR 校准检查、A/B 多候选并排打分并一键导出为 `TrainingSample 1.1` 成对样本。

## 6. 已知问题 / 风险（请保留，不要隐藏）

1. **尚未在真实本地参考集上校准**：7 个子风格目前提供的均为确定性非生成式启发式配方（`recipe_available`），尚未用用户本地 8–20 张真实参考图校准；真实参考集校准 JSON 需用户本地运行 `substyle calibrate` 生成，操作逻辑与配方参数届时应按真实样本与反例微调。
2. **正式交互窗口与 1024px 实时预览代理尚未实现**：全尺寸原图（4MP+）CPU 渲染仍需数秒，拖动调参体验待 Stage 12 落地解决；本地 `build/console/cli_studio.py` 仅为未入库的临时命令行脚本。
3. **无内置训练好的语义分割模型**：`HeuristicMaskProvider` 仅覆盖天空 / 植被 / 暗部前景；建筑、人物、精细 `defined_region` 仍需 `DirectoryMaskProvider` 或用户训练的 `MaskProvider`。
4. **度量仍是代理量**：`StyleProfile` 的 52 项度量与 `deviation_score` 是可解释工程代理，不是审美评分；`pass` 不代表“像某位摄影师”。
5. **`clarity_asymmetry` 依赖 `defined_region` 蒙版**：未提供该蒙版时配方会诚实跳过局部 `ClarityEffect`（不退化为全图锐化，也不生成背景虚化）。
6. **参考作品与版权**：仓库永不抓取、下载或入库参考作品；参考图仅作用户本地个人研究与校准。
7. **内容编辑 / LLM / 训练边界**：仍无生成式重绘、天空替换、凭空加太阳、LLM 客户端或训练循环；`experiment/content-edits` 仍等待用户明确批准。

## 7. 本地不提交产物

- 用户照片与历史本地输出：`build/architecture/`、`build/flower/`、`build/auto_stage8/`；
- 临时命令行交互台：`build/console/cli_studio.py`、`build/console_out/`（未入库）；
- 建议本地参考图与校准路径：`build/references/<substyle_id>/`、`build/calibrations/<substyle_id>.json`（均不入库）。

## 8. 交接前检查（2026-12-20 已刷新）

- [x] 全套测试通过（**330 个**）
- [x] `main` 工作区干净、与 `origin/main` 同步
- [x] 用户照片 / 参考作品 / 临时脚本 / `build/` 未入库
- [x] `README.md` / `CLAUDE.md` / `HANDOFF.md` / `PROGRESS.md` / `NEXT_STEPS.md` / `docs/substyles.md` / `.cursor/skills/ai-photo-post-processing/SKILL.md` 全面同步至 `0.11.0`（Stage 11，330 测试，Stage 12 为下一步）
- [x] Stage 10（`04160c2`）与 Stage 11（`496fa37`）均已合入 `main` 并推送
- [x] `CLAUDE.md` 已写入“禁止 99% 代码注释”规则，Stage 11 代码已过 `pstack` `comment-sicko` 审计
- [x] 运行依赖保持精简（`numpy` + `opencv-python-headless` + `rawpy`；标准库 `sqlite3` / `unittest`）
- [x] 未加入训练循环 / 模型权重 / LLM / 参考作品图像；核心原则与 `ContentGuard` 未放宽
- [ ] **Stage 12**：1024px 实时预览代理 + 归一化 `[0, 1]` 蒙版 + 本地零构建 Web 调色台 — **下一步立即开始**
- [ ] **WP0**：用户提供本地参考集并运行 `substyle calibrate` 校准真实阈值 — **待用户（与 Stage 12 并行）**
- [ ] **WP4**：Jetson 分割模型 / 参数推荐器 / Pairwise 审美排序模型训练与接入 — **待用户模型与数据**

## 9. 给接手者的最短路径

1. 跑全套测试（期望 **330 个全过**）；确认 `git status` 干净、`main` 与 `origin/main` 同步；
2. 读 [`NEXT_STEPS.md`](NEXT_STEPS.md)、[`HANDOFF.md`](HANDOFF.md) 与 [`.cursor/skills/ai-photo-post-processing/SKILL.md`](.cursor/skills/ai-photo-post-processing/SKILL.md)；
3. 按 `NEXT_STEPS.md` 直接切 `feat/stage-12-web-studio-and-proxy` 开始 **Stage 12**（归一化 `[0, 1]` 蒙版 → `ProxyPreviewSession` 1024px 预览与节点缓存 → 标准库零构建本地 Web 调色台）；
4. 严守 `CLAUDE.md` 原则（非生成式、原图只读、禁止 99% 代码注释、不提交 `build/` 或私图）；阶段完成后跑全量测试、同步全部文档并推送。
