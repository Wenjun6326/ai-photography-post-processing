# 进度文档（PROGRESS）

> 活文档：记录项目进度、用户反馈、验收结果、待办与已知问题。接手前请同时读
> [`HANDOFF.md`](HANDOFF.md)、[`NEXT_STEPS.md`](NEXT_STEPS.md)、[`CLAUDE.md`](CLAUDE.md)、[`README.md`](README.md)。
>
> 最近更新：2026-12-21（北京时间）。
> 当前版本：`0.12.1`；测试：**366 个全部通过**；`feat/beginner-edit-f40d` 基于 `grokbot-main` 的 `5b34c1c`，只推送独立优化分支。
> 下一步执行计划见 [`NEXT_STEPS.md`](NEXT_STEPS.md)；交接优先读 [`HANDOFF.md`](HANDOFF.md)。

## 1. 一句话状态

新手默认直接优化一张，可以继续说“再浓点”“太艳了，退一点”，按住对照、撤销并下载原尺寸 16 位 PNG；原来的调色台收在“自己细调”。

### 简易模式实测（2026-12-21，北京时间）

原分支 352 项测试通过，本轮增加 12 项新手场景测试和 2 项 HTTP 集成测试。Chrome 实测空白启动、文件选择器、留空优化、“颜色浓一点，但别变暖”、后续暖调被限制、调淡、按住对照、撤销重做、未知请求保留、返回细调以及下载。下载复读为 1200×800、16 位 PNG，源 JPG 摘要未变。首次测试发现 375px 细调页超宽 19px、说明未区分浓淡、未知请求被清空和模式切换提示陈旧，已修复并复测。刷新接续同一服务端会话；浏览器选图刷新后显示“当前照片”，不记录原文件名。提交后需等待渲染。

同一张仓库合成图 `examples/output/demo_synthetic_source.jpg`，原尺寸渲染后用 `ImageAnalyzer` 复测：

| 方案 | 暗部 P05 | 平均亮度 | 平均 HSV 饱和度 | 亮端通道裁切 |
| --- | ---: | ---: | ---: | ---: |
| 原图 | 0.1124 | 0.3037 | 0.3561 | 0.263% |
| 原有自动蒙版 | 0.1759 | 0.3258 | 0.3780 | 0.213% |
| 简易模式默认 | 0.1247 | 0.3188 | 0.3607 | 0.263% |
| 再浓一点 | 0.1246 | 0.3181 | 0.3773 | 0.263% |
| 再淡一点 | 0.1247 | 0.3188 | 0.3607 | 0.263% |

最初只靠全图缩减力度，亮点导致整版试调被拒；加入原尺寸高光保护蒙版后合成图可正常优化。测试中同一句“颜色浓一点”，低彩与高彩渐变图平均饱和度分别从 0.2260 → 0.2626、0.5802 → 0.5965。近乎全黑 / 全白图和“不要动脸”会保留当前画面。尚无授权实拍盲选；亮点蒙版和肤色近似都不是语义识别，试调检查也可能漏掉极细小的区域。

### 共同代码基线

在第十阶段打好色彩 / RAW / 16-bit 与三大非生成式原语底座、第十一阶段完成子风格主导配方 / 双层软 IQR 校准 / `TrainingSample 1.1` / Agent 闭环之后，**第十二阶段（`0.12.0`）**完成交互调色闭环：`MaskManager` 五类蒙版支持 `normalized=True` `[0,1]` 相对坐标并新增 `MaskManager.resize`；新增 `ProxyPreviewSession`（1024px 只读预览代理、按节点列表前缀缓存 float32 中间缓冲、`preview_nodes` / `preview_adjustment` 暂态预览不写历史与审计、`commit` 经 Editor 公开 API 写入一次、导出始终全尺寸原图）；新增本地零构建 Web 调色台 `ai_photography/studio/` 与 `main.py studio`（Python 标准库 `http.server` + 原生 HTML/CSS/JS；Before/After、蒙版叠图与归一化画笔、节点管理、实时参数滑块、StyleProfile 摘要、双层软 IQR 校准检查、A/B 2–4 候选评分排名导出 `TrainingSample 1.1`、8/16-bit 全尺寸导出与路径保护），新增 22 个测试（总 **352**）。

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
| 第十一阶段 | ✅ | 抗 8×8 块伪影清晰度 + 场景准入/后期可调双层软 IQR 校准（`substyle-calibration/1.1` + `deviation_score`）+ `AutoMaskPlanner.detect_regions` + 7 个子风格主导非生成式配方（替换基底不堆叠）+ `TrainingSample 1.1` 成对偏好导出 + `AgentToolbox` 5 新工具 + `main.py substyle apply` + 11 新测试（共 330） | `496fa37`（功能 `eb3a0f5`）；分支 `feat/stage-11-substyle-driver-and-schema`；版本 `0.11.0` |
| **第十二阶段** | ✅ **本次** | **归一化 `[0, 1]` 蒙版五类几何/画笔 + `MaskManager.resize`；`ProxyPreviewSession` 1024px 预览代理 + 前缀节点缓存 + 暂态 `preview_nodes` / `preview_adjustment` 不写历史审计 + `commit` 一次写入 + 全尺寸 8/16-bit 导出；本地零构建 Web 调色台 `main.py studio`（7 子风格/9 预设/自动蒙版、Before/After、蒙版叠图与归一化画笔、节点管理、实时参数滑块、StyleProfile 摘要、双层软 IQR 校准检查、A/B 2–4 候选评分排名导出 `TrainingSample 1.1`、8/16-bit 全尺寸导出与原图/任意路径保护）+ 22 新测试（共 352）** | `grokbot-main` 的 `5b34c1c`（基于 `dcad365`）；版本 `0.12.0` |

## 3. 第十至第十二阶段验收记录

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

### 3.3 第十二阶段验收（`0.12.0`，工作区实现）

- [x] **归一化 `[0, 1]` 蒙版与跨分辨率重采样**：矩形 / 线性渐变 / 径向渐变 / 多边形 / 画笔均支持 `normalized: bool = False`；`normalized=True` 接受 `[0, 1]` 相对坐标（画笔 / 径向半径按短边比例），`normalized=False` 保持原像素坐标行为；`MaskManager.resize(mask, width, height)` 支持预览代理与全尺寸原图之间平滑重采样；
- [x] **1024px 实时预览代理**：`ProxyPreviewSession(editor)` 从只读原图生成只读长边 ≤ 1024px 预览（不放大、不改原图）；按节点列表前缀缓存中间 float32 缓冲，修改单节点只重算后缀（测试断言前缀 apply 次数不增加且与全新渲染一致）；全尺寸蒙版在预览中按代理尺寸重采样；
- [x] **滑块防抖 / 暂态预览与提交**：`preview_nodes` / `preview_adjustment` 多次调用不写 `History` / `AuditLog`，`commit` 经 `Editor.set_adjustment` / `add_adjustment` 正式写入一次；重复 commit 相同参数不产生多余历史 / 审计；
- [x] **全尺寸导出与覆盖保护**：`ProxyPreviewSession.export` / Studio 导出始终调用全尺寸 `Editor.export(..., bit_depth=8|16)`（1400×1050 测试输出仍是 1400×1050 而非 1024×768；16-bit PNG 为 uint16）；覆盖原图抛 `SourceOverwriteError` / 服务端 403，原图字节不变；
- [x] **本地零构建 Web 调色台**：`ai_photography/studio/` + `main.py studio [image] [--host 127.0.0.1] [--port 8765] [--dataset-dir build/studio_training] [--store build/studio_projects]`；标准库 `http.server` + 原生 HTML/CSS/JS，无 React/Vite/npm / 新依赖；默认绑定 `127.0.0.1`，`--host 0.0.0.0` 打印访问提示；HTTP 端点覆盖加载、预览 / commit、风格切换替换旧 `style:*` 基底、节点启停 / 删除 / 撤销重做、本地校准 JSON 加载与双层软 IQR 检查（`scene_admission` / `adjustable_targets` / `deviation_score`）、归一化画笔蒙版与叠图、8/16-bit 导出与覆盖原图 / 目录外 / 路径穿越拒绝、A/B 2–4 候选评分排名经 `TrainingDataset.add_comparison_group` 导出 `TrainingSample 1.1`（`comparison_group_id` / `candidate_rank`）、工程保存 / 列表 / 加载；
- [x] **测试与文档**：新增 `test_stage12_normalized_masks_and_proxy.py` 12 个 + `test_stage12_studio_http.py` 10 个；全套 **352 个测试通过**；版本 `0.12.0`；同步 `README.md`、`CLAUDE.md`、`HANDOFF.md`、`PROGRESS.md`、`NEXT_STEPS.md`、`.cursor/skills/ai-photo-post-processing/SKILL.md`；
- [x] **边界**：所有像素修改仍走 `Editor` 公开 API 与 `ContentGuard`；预览不写历史 / 审计；未新增生成式 / LLM / 训练循环 / 内置分割模型；未伪造参考集校准数据；未新增第三方依赖；未修改原图；未 commit / push / merge（按任务指示）。

### 3.4 验证命令

```bash
python3 -m unittest discover -s ai_photography/tests -t . -v   # 366 个通过
python3 main.py substyle list --json
python3 main.py substyle apply mono_quiet examples/output/demo_synthetic_source.jpg build/out_mono.png --bit-depth 16
python3 main.py substyle profile examples/output/demo_synthetic_source.jpg --json
python3 main.py substyle calibrate mono_quiet build/references/mono_quiet --output build/calibrations/mono_quiet.json
python3 main.py substyle check mono_quiet build/calibrations/mono_quiet.json build/out_mono.png
python3 main.py studio examples/output/demo_synthetic_source.jpg --port 8765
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
| 2026-12-20 | 按 `NEXT_STEPS.md` 第 3 节实现 Stage 12（归一化蒙版、1024px 预览代理缓存、本地零构建 Web 调色台），要求完整测试与同步文档、版本 `0.12.0`、不 commit / push / merge | 完成 22 个 Stage 12 测试（总 352 通过）；同步 6 份文档；版本 `0.12.0`；工作区保留在 `feat/stage-12-web-studio-and-proxy` |

## 5. 后续计划（摘要；完整执行清单见 [`NEXT_STEPS.md`](NEXT_STEPS.md)）

| 顺序 | 工作包 | 谁做 | 依赖 | 交付 / 备注 |
| --- | --- | --- | --- | --- |
| 已完成 | **Stage 12：归一化蒙版 + 1024px 预览代理 + 本地零构建 Web 调色台** | 编码代理 | 无 | 已在工作区完成（`0.12.0`，352 测试通过）；`main.py studio` 可用；见 `grokbot-main` 的 `5b34c1c` |
| 1（下一步） | **WP0：本地参考集与真实校准** | 用户 | 无 | 每目标子风格 8–20 张放 `build/references/`；运行 `substyle calibrate` 产出真实校准 JSON，在 Web 调色台加载查看双层检查并据此微调启发式配方参数 |
| 2（长期） | **WP4：模型接入 / 真实场景 / Jetson 训练衔接** | 用户 + 编码代理 | 用户模型 / 数据 | Jetson 分割模型接入 `MaskProvider` / `--provider-dir`、参数推荐器与 Pairwise 审美排序训练、人像/夜景/雪景评估、性能基准 |

### 5.1 下一步默认动作（WP0 / WP4）

- [ ] **WP0**：用户在本地收集参考图并运行 `substyle calibrate`，产出真实校准 JSON（不伪造数据、不下载作品入库）；
- [ ] **WP0 复核**：用真实校准结果与失败案例复核 7 个启发式配方；在 `python3 main.py studio --calibration <json>` 中查看 `scene_admission` / `adjustable_targets` 与 `deviation_score`；
- [ ] **WP4**：在 Jetson 侧使用 `TrainingSample 1.1`（含 A/B `comparison_group_id` / `candidate_rank`）训练分割 / 推荐 / Pairwise 排序模型并接回 `MaskProvider` / `AdjustmentRecommender` 接口；补充多场景真实照片与性能基准。

## 6. 已知问题 / 风险（请保留，不要隐藏）

1. **尚未在真实本地参考集上校准**：7 个子风格目前提供的均为确定性非生成式启发式配方（`recipe_available`），尚未用用户本地 8–20 张真实参考图校准；真实参考集校准 JSON 需用户本地运行 `substyle calibrate` 生成，操作逻辑与配方参数届时应按真实样本与反例微调。Web 调色台只读取本地校准 JSON，不伪造数据。
2. **Web 调色台 / 预览代理范围**：第十二阶段已交付本地零构建 Web 调色台与 1024px 预览代理缓存，但它是单用户本机工具：默认只监听 `127.0.0.1`，无登录 / 权限 / HTTPS / 多用户隔离；没有桌面原生窗口；导出只允许写到调色台导出目录且默认不覆盖已有文件；未做浏览器 E2E 自动化与系统基准，全尺寸导出仍需按原图节点数等待数秒。
3. **无内置训练好的语义分割模型**：`HeuristicMaskProvider` 仅覆盖天空 / 植被 / 暗部前景；建筑、人物、精细 `defined_region` 仍需 `DirectoryMaskProvider` 或用户训练的 `MaskProvider`。
4. **度量仍是代理量**：`StyleProfile` 的 52 项度量与 `deviation_score` 是可解释工程代理，不是审美评分；`pass` 不代表“像某位摄影师”。
5. **`clarity_asymmetry` 依赖 `defined_region` 蒙版**：未提供该蒙版时配方会诚实跳过局部 `ClarityEffect`（不退化为全图锐化，也不生成背景虚化）。
6. **参考作品与版权**：仓库永不抓取、下载或入库参考作品；参考图仅作用户本地个人研究与校准。
7. **内容编辑 / LLM / 训练边界**：仍无生成式重绘、天空替换、凭空加太阳、LLM 客户端或训练循环；`experiment/content-edits` 仍等待用户明确批准。

## 7. 本地不提交产物

- 用户照片与历史本地输出：`build/architecture/`、`build/flower/`、`build/auto_stage8/`；
- 临时命令行交互台：`build/console/cli_studio.py`、`build/console_out/`（未入库）；
- Web 调色台默认本地目录：`build/studio_training/`（A/B 训练样本）、`build/studio_projects/`（工程）、`build/studio_exports/`（全尺寸导出）；
- 建议本地参考图与校准路径：`build/references/<substyle_id>/`、`build/calibrations/<substyle_id>.json`（均不入库）。

## 8. 交接前检查（2026-12-21 已刷新）

- [x] 全套测试通过（**366 个**）
- [x] 简易模式基于 `grokbot-main` 的 `5b34c1c`，只在 `feat/beginner-edit-f40d` 开发
- [x] 用户照片 / 参考作品 / 临时脚本 / `build/` 未入库
- [x] `README.md` / `CLAUDE.md` / `HANDOFF.md` / `PROGRESS.md` / `NEXT_STEPS.md` 已更新至 `0.12.1`（简易模式，366 测试）
- [x] Stage 10（`04160c2`）、Stage 11（`496fa37`）已合入 `main` 并推送（基线 `dcad365`）
- [x] `CLAUDE.md` 已写入“禁止 99% 代码注释”规则，Stage 12 新代码未使用叙述性注释或 Lint 抑制
- [x] 运行依赖保持精简（`numpy` + `opencv-python-headless` + `rawpy`；Web 调色台用标准库 `http.server`，无新第三方依赖）
- [x] 未加入训练循环 / 模型权重 / LLM / 参考作品图像；核心原则与 `ContentGuard` 未放宽
- [x] **Stage 12**：归一化 `[0, 1]` 蒙版 + 1024px 实时预览代理缓存/防抖 + 本地零构建 Web 调色台 — **已完成**
- [ ] **WP0**：用户提供本地参考集并运行 `substyle calibrate` 校准真实阈值 — **下一步，待用户**
- [ ] **WP4**：Jetson 分割模型 / 参数推荐器 / Pairwise 审美排序模型训练与接入 — **长期，待用户模型与数据**

## 9. 给接手者的最短路径

1. 跑全套测试（期望 **366 个全过**）；确认当前分支与工作区状态；
2. 读 [`NEXT_STEPS.md`](NEXT_STEPS.md)、[`HANDOFF.md`](HANDOFF.md) 与 [`.cursor/skills/ai-photo-post-processing/SKILL.md`](.cursor/skills/ai-photo-post-processing/SKILL.md)；
3. 本地试用 `python3 main.py studio`（默认 `127.0.0.1:8765`），并推进 **WP0** 本地参考集校准（真实校准 JSON 仍需用户生成，不伪造数据）；
4. 严守 `CLAUDE.md` 原则（非生成式、原图只读、禁止 99% 代码注释、不提交 `build/` 或私图）；若用户要求提交本阶段，再按流程 commit / push。
