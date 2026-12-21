# CLAUDE.md

本文件是 AI 编程代理与开发者在本仓库长期工作的规则。开始工作前先阅读本文件和 `README.md`。

## 项目定位

**AI Photography Post-Processing** —— 核心理念是 **"真实照片，真实后期"**。

这不是 AI 图片生成器，而是像专业摄影后期师一样分析照片、制定后期方案、调用非生成式图像编辑工具并检查结果的系统。

- 仓库：`https://github.com/Wenjun6326/ai-photography-post-processing`
- 默认分支：`main`
- 远程：`origin`

## 不可违背的核心原则

1. **尊重原始照片的真实性**：不得擅自改变原始照片中物体的身份、结构、形状、位置和纹理；不得凭空添加或删除物体。
2. **禁止生成式重绘**：不得使用生成式 AI / 扩散模型 / 内容感知填充来重绘原始照片内容，也不得把它作为默认处理方式。
3. **允许真实的后期操作**：在授权范围内调整色彩、曝光、对比度、白平衡、光照、雾气、辉光和氛围是允许的；不要错误地禁止所有像素变化。
4. **尽可能保留原始信息**：调色/光照类操作应在合理工作空间内进行，保留高光余量，最终输出时再裁剪。
5. **非破坏性**：原始图片始终只读；所有修改通过独立调整、蒙版、图层或处理节点表达，支持撤销、重做、启停、改参数、恢复原图；不得把结果写回原图路径。
6. **不虚构能力**：未实现的功能不得用空函数或假接口伪装；必须明确标记为规划中，并说明未来如何接入。

## Git 与阶段提交流程（必须遵守）

本项目**按阶段迭代**。**每完成一个阶段，就立即提交一次并推送到 GitHub**，不要攒到以后再提交。

每个阶段完成时必须依次执行：

1. 确认该阶段实现完整，运行全部测试并通过：
   ```bash
   python -m unittest discover -s ai_photography/tests -t . -v
   ```
2. 同步更新 `README.md`：实现了什么、没实现什么、当前限制、路线图状态、测试数量；必要时同步更新示例与 `CLAUDE.md` 的本阶段记录。
3. 运行 `git status` / `git diff --stat` 检查改动，确保不包含 `__pycache__`、临时文件、密钥、个人凭据或与阶段无关的内容。
4. 每个阶段至少一个独立 Git 提交，不要把多个阶段混进同一个提交，也不要提交未通过测试的代码。提交信息使用 Conventional Commits 风格，并在标题或正文中写明阶段，例如：
   - `feat(stage-2): add masks, local adjustments, and extended color controls`
   - `docs: record stage-2 completion and roadmap`
5. 推送当前分支：
   ```bash
   git push origin main
   ```
6. 推送完成后，更新本文件的"阶段状态"表（如需），并确认 `git status` 干净、本地与远程一致。

补充规则：

- 开始一个新阶段前，先确认上一阶段的提交已经推送到 `origin/main`，工作区没有未说明的改动。
- 禁止对 `main` 使用强制推送（`--force` / `--force-with-lease`）；推送失败先查明原因，修复后再推送。
- 不要跳过测试或把失败测试留在提交里。若测试暴露出实现问题，先修实现或测试，再提交。
- 演示图片、文档中引用的资源可以随阶段提交更新，但不要提交体积大且无法由脚本重新生成的临时产物。
- 如果用户要求"开始下一阶段"，默认从 `README.md` 的路线图中取下一个未完成阶段，完成后按上述流程提交并推送。
- **例外记录**：用户于 2026-12-18 对第八阶段明确要求“做好提交一次”，因此第八阶段实现 / 测试 / 文档 / 交接与进度文件同一次提交并 fast-forward 合入 `main`；这是用户对该阶段的明确指示，优先于上面的拆分细则。后续阶段是否恢复多提交，以用户最新指示为准。

### 分支与实验流程（用户确认，2026-12-17）

用户明确允许使用多个分支进行实验；不必把所有工作都堆在 `main` 上。约定如下：

- **`main`**：稳定、已测试、可部署的阶段历史；始终能通过全部测试；禁止强制推送；阶段完成后仍要把通过测试的代码 / 文档合入或提交到 `main` 并推送。
- **`stage-<n>-<topic>` / `feat/<topic>`**：阶段或较大功能的开发分支；从 `main` 切出，完成后跑全部测试、更新 README / CLAUDE、提交并推送到 `origin`，经检查后合入 `main`；`main` 的阶段记录仍保留提交信息。
- **`experiment/<topic>`**：算法 / 风格 / 内容编辑 / 模型接入等**实验分支**；可大胆尝试当前 `main` 尚未采纳的方案，但默认不合并到 `main`，必须在实验分支或说明文档中明确标注实验性质；合并或带入 `main` 前需用户明确同意、补齐测试与真实感 / 原则评估。实验分支也要推送到 `origin` 作为备份。
- **原则边界**：涉及"真正替换天空 / 凭空添加太阳实体 / 生成式内容编辑 / 放宽核心原则"的实验，**只能**放在单独的 `experiment/*` 分支，采用显式 opt-in（不能悄悄改默认 `ContentGuard` / `main` 原则）；在用户明确批准前不得合并到 `main`。在现行原则内的大胆风格 / 参数 / 光照实验可以直接在 `experiment/bolder-style` 等分支进行。
- **当前分支 / 实验分支**：`feat/stage-9-substyles`（第九阶段参考驱动的子风格、度量与校准，已合入 `main` 并推送；保留分支作为记录）；`feat/stage-8-auto-masks`（第八阶段自动蒙版与局部规划，已 fast-forward 合入 `main` 并推送；按用户要求**一次提交**，含实现 / 测试 / 文档 / 交接与进度文件）；`feat/stage-7-perceptual-soft`（第七阶段，已合入 `main`，保留历史）；`experiment/bolder-style`（第六阶段后更狠风格 / 参数 / 光照候选；其偏硬候选在用户反馈后被第七阶段柔和写实方案取代，分支仅保留实验记录，不合并 `main`）；`experiment/content-edits`（仅设计 / 原型，涉及放宽内容原则，等待用户明确确认；不合并 `main`）。
- **交接 / 进度 / 后续计划文档（第八阶段起）**：`HANDOFF.md`、`PROGRESS.md` 与 [NEXT_STEPS.md](NEXT_STEPS.md) 位于仓库根目录，供用户交给 Codex / Grok Bot 或后续代理；每次阶段完成或重要用户反馈后必须同步更新（保持事实与推断分离、写真实验证 / 失败案例 / 待确认事项）；用户照片、临时脚本与 `build/` 产物不得写入或提交。`NEXT_STEPS.md` 是后续执行计划的单一来源（先做哪一步、参数建议、验收、默认决策）；改优先级时先改它并同步 HANDOFF / PROGRESS / README。
- 任何分支都不要提交 `__pycache__`、临时产物、密钥、个人照片或与实验无关的凭据；实验脚本与说明应可复现；实验分支若引入新代码，应保持主包导入 / 全部测试的基线不被破坏，或明确说明只用于实验、不合并。

### 阶段状态

| 阶段 | 内容 | 状态 | 记录 |
| --- | --- | --- | --- |
| 第一阶段 | 图像 I/O、曝光/对比度/饱和度、非破坏性流水线、历史、导出、CLI、示例、测试 | 已完成并提交 | 初始提交 `317c0c6` |
| 第二阶段 | 蒙版系统（矩形 / 渐变 / 多边形 / 画笔，保存加载，`MaskProvider` 预留接口）与局部调整、白平衡（色温/色调）、高光与阴影、曲线、HSL | 已完成并提交 | 提交 `2a3e87d` |
| 第三阶段 | 基础图像分析（直方图 / 影调 / 色彩 / 质量 + `AnalysisProvider`）、非生成式氛围与光照效果（空气透视 / 薄雾 / 柔光辉光 / 黄金时刻）、统一训练样本格式与 `TrainingDataset`、算法 / 性能优化 | 已完成并提交 | 提交 `65de907` |
| 第四阶段 | 内容守卫与只追加审计（`ContentGuard` / `AuditLog`，接入 Editor 全部操作）、SQLite 工程数据库与 `ProjectManager`（项目创建 / 保存 / 加载 / 删除，完整历史 / 蒙版 / 审计 / 导出记录，完整性校验）、工程 → 训练样本导出桥 | 已完成并提交 | 提交 `c3b747f`（`feat(stage-4): add content guard, audit log, and SQLite project persistence`） |
| 第五阶段 | AI 工具调用接口：`ToolRegistry` / `AgentToolbox`、JSON Schema 参数校验、OpenAI-compatible 工具清单与 `tool_calls` 解析、结构化错误与确认门控、11 种操作参数目录与 5 种蒙版 JSON 描述、工程 / 训练记录工具、`main.py tools`、模拟工具调用示例 | 已完成并提交 | 提交 `82b077e`（`feat(stage-5): add AI tool calling interface with OpenAI-compatible tools`） |
| 第六阶段 | 大胆但写实的风格系统：7 个风格预设 + 6 维用户偏好 + 力度；`SunlightEffect`（程序化阳光光晕）、`SkyToneEffect`（天空调色，需蒙版）、`FoliageEffect`（植被增强）；`looks/`、`apply_look`、`list_looks`、CLI `looks` / `style`、18 个基础 Agent 工具；训练样本自动记录新节点；`MaskProvider` → 新效果的测试链路（不训练模型） | 已完成并提交 | 提交 `27710f3`（`feat(stage-6): add bold realistic looks, sunlight, sky tone, and foliage effects`） |
| 第七阶段 | 感知友好的柔和写实重构（响应用户“不够柔和 / 太多死黑 / 过于油腻”的反馈）：`FilmicToneEffect`（抬黑位 / 托阴影 / 高光肩部 / 高光降彩度，逐像素无光晕）、`VibranceAdjustment`（OKLab 自然饱和度 / 暖色保护）、`core/oklab.py`；旧 7 个预设重构 + 新增 `filmic` 胶片柔调（共 8 个），偏好映射改为自然饱和度 / 胶片柔调；调研文档 `docs/research/perceptual-soft-looks.md`、合成对照图与 269 个测试 | 已完成并提交（`feat/stage-7-perceptual-soft`，合入 `main`） | 实现提交 `8e40258`；文档提交 `c5be8e1`；合并提交 `083a025`（`merge(stage-7): perceptual soft-realistic looks, filmic tone, and OKLab vibrance`）；记录见下方“第七阶段记录” |
| **第八阶段** | 自动蒙版与局部规划（用户问“能不能根据照片，自主使用蒙版”，选“两者都做”）：`HeuristicMaskProvider`（无模型：天空 / 植被 / 前景暗部；黑白只用暗部前景）、`DirectoryMaskProvider`（外部模型 / 手工蒙版）、`AutoMaskPlanner` / `AutoEditPlan` / `apply_auto_plan`；黑白中性基底 + 前景局部托举（+ 模型建筑保护）；`main.py auto`、`examples/auto_mask_workflow.py`；23 个新测试（总 292）；`docs/auto-masks.md`、`HANDOFF.md`、`PROGRESS.md`；真实黑白建筑 / 花照 / 合成风景验证；**没有内置语义分割模型、正式交互窗口、Agent 自动蒙版工具或 `mono` 预设** | 已完成并提交（`feat/stage-8-auto-masks`，fast-forward 合入 `main`） | 用户要求“做好提交一次”：实现 + 测试 + 文档 + 交接 / 进度在同一提交（`feat(stage-8): add auto masks, local planning, and handoff docs`，哈希见 `git log -1`）；已推送 `origin/main` 与 `origin/feat/stage-8-auto-masks`；记录见下方“第八阶段记录” |
| **第九阶段** | 参考驱动的子风格与训练约束（用户提供 Rui Palha / Dimpy Bhalotia / Saul Leiter / Dario Bonetto / Todd Hido / Lasse Erkola / Alex Webb 等参考，强调“视觉参考库，不是参数标签源”）：9 个参考来源、7 个子风格 ID（`mono_quiet` / `mono_light_street` / `color_reflective_layers` / `clarity_asymmetry` / `night_cold_warm` / `night_cyan_orange` / `complex_color_layers`）、四类操作逻辑、`StyleProfile` 52 个可解释度量、本地参考集校准 `substyle-calibration/1`、候选检查（pass / fail / partial / unknown）、`main.py substyle`、`examples/substyle_workflow.py`、15 个新测试（总 307）、`docs/substyles.md`；**只有参考 + 度量 + 校准约束，没有执行配方 / clarity / split-tone / 预设**；不下载参考作品；未在真实参考集上校准 | 已完成并提交（`feat/stage-9-substyles`，合入 `main`；哈希见 `git log`） | 详见下方“第九阶段记录”；`HANDOFF.md` / `PROGRESS.md` 同步 |
| **第十阶段** | 高光余量与色彩 / RAW / 16-bit 底座 + 三大非生成式新原语 + `mono` 预设：修复 `FilmicToneEffect` 超白高光余量提前截断；`save_image` 16-bit PNG/TIFF 无损导出；`load_image` 内嵌 Display P3 / Adobe RGB ICC 自动转 sRGB 与 `rawpy` 相机 RAW 直读；`BlackAndWhiteMixAdjustment`（6 色相通道权重 + 红/橙/黄/绿滤镜预设）、`ClarityEffect`（仅正向保边局部微对比 + 暗部抑噪门限）、`SplitToneEffect`（OKLab 冷暖分离 + 高彩度保护）；第 9 预设 `mono`；`AutoMaskPlanner(monochrome=True, bw_filter=...)`；19 种操作与 9 预设接入 Agent 工具目录与 CLI；12 个新测试（总 **319**） | 已完成并提交（`feat/stage-10-primitives-and-color-io`，合入 `main`） | 详见下方“第十阶段记录”；`HANDOFF.md` / `PROGRESS.md` / `NEXT_STEPS.md` 同步 |
| **第十一阶段** | 抗压缩块清晰度 + 双层软 IQR 校准 + 子风格主导配方总控 + `TrainingSample 1.1` + Agent 闭环：`StyleProfileAnalyzer` 升级为抗 8×8 JPEG 块伪影中频带通清晰度（含 `masked_in_out_ratio`）；7 个子风格拆分 `scene_admission_metrics` 与 `adjustable_metrics`，`substyle-calibration/1.1`（向后兼容 `1`）增加 `p10`/`p90`、双层 `TierSummary` 与连续 `deviation_score`；拆分 `AutoMaskPlanner.detect_regions` 并新增 `MaskSubject.DEFINED_REGION`；`substyles/applier.py` 实现全部 7 个确定性非生成式子风格配方（`recipe_available`），通过 `AdjustmentNode.group` 与 `replace_existing_style=True` 替换旧基底节点防重复堆叠；`TrainingSample` 升级至向后兼容 Schema `1.1`（`substyle_id` / `style_profile` / `comparison_group_id` / `candidate_rank` / 蒙版角色与来源）并新增成对偏好导出；`AgentToolbox` 补齐 5 个 Stage 8–11 工具（共 23 基础 + 7 可选）；CLI 新增 `main.py substyle apply`；新增 11 个测试（总 **330**） | 已完成并提交（`feat/stage-11-substyle-driver-and-schema`，合入 `main`） | 版本 `0.11.0`；详见下方“第十一阶段记录”；`HANDOFF.md` / `PROGRESS.md` / `docs/substyles.md` 同步 |
| **第十二阶段** | 归一化 `[0, 1]` 蒙版 + 跨分辨率 `MaskManager.resize`；1024px 实时预览代理 `ProxyPreviewSession`（只读预览、按节点列表前缀缓存 float32 中间缓冲、滑块暂态预览不写历史 / 审计、`commit` 经 Editor 一次性提交、导出始终全尺寸原图）；本地零构建 Web 调色台 `ai_photography/studio/` + `main.py studio`（标准库 `http.server` + 原生 HTML/CSS/JS；7 子风格 / 9 预设 / 自动蒙版、Before/After、蒙版叠图与归一化画笔、节点管理、实时参数滑块、StyleProfile 摘要与双层软 IQR 检查、2–4 候选 A/B 打分排名导出 `TrainingSample 1.1`、8/16-bit 全尺寸导出与原图 / 任意路径保护）；22 个新测试（总 **352**） | 已完成（`grokbot-main`，`5b34c1c`） | 版本 `0.12.0`；详见下方“第十二阶段记录”；`README.md` / `HANDOFF.md` / `PROGRESS.md` / `NEXT_STEPS.md` / `.cursor/skills/ai-photo-post-processing/SKILL.md` 同步 |
| **第十二阶段增量** | 简易模式：浏览器选图、中文短句、按画面试调、明确限制、一次撤销与原尺寸下载；新增 14 项测试（共 366） | 独立分支 `feat/beginner-edit-f40d`，不合并 | 版本 `0.12.1`；详见下方“第十二阶段增量” |

> **用户约定（第四阶段确认，第五阶段延续）**：后续模型训练由用户自行实施；本仓库只负责预留训练数据格式、模型接口、工程 → 训练样本导出桥与必要的文档，不实现训练脚本、训练循环或模型权重。除非用户明确要求，不要把训练流程加入本仓库。
>
> **第五阶段范围（用户确认）**：用户计划先把基础代码写好再进行训练，**审美学习靠后**；第五阶段只做 AI 工具调用接口（特别是工具调用），不包含 LLM 客户端、真实 LLM 接入、自动 Agent 编排循环、审美评分 / 偏好学习或训练代码。`AgentToolbox` 只负责模型选好工具后的校验、执行、确认门控与结果回填；未来接入 LLM 或做审美学习前，先取得用户明确要求，并保持项目"真实照片、真实后期、不生成重绘"的原则。
>
> **第六阶段范围（用户确认，2026-12-17）**：用户希望算法**更大胆但仍不脱离现实**：不同用户可能喜欢更高饱和 / 更高对比；"太阳不亮就加太阳、天空不好看就改天空、树不好看就变绿一点"，但**不能太脱离现实**。同时用户计划**把基础代码写好后放到 Jetson 等板子上自行训练**，训练完成后希望可部署到任意地方独立使用。第六阶段据此实现**程序化阳光光照 / 已有天空调色 / 已有植被增强 + 风格预设 + 用户偏好**，**没有**生成式重绘、没有凭空添加太阳实体或替换天空云层、没有训练代码或审美学习；`ContentGuard` 与核心原则保持不变。若用户要真正的天空替换 / 凭空加太阳 / 生成式内容编辑，必须先取得明确同意并单独修改原则、守卫、审计与真实感验证，不能伪装成普通效果或风格预设。
>
> **分支实验约定（用户确认，2026-12-17）**：用户指出不必只在 `main` 上开发，可以开多个分支做实验。之后**实验性 / 大胆 / 内容编辑 / 模型接入**工作放到 `experiment/*` 分支并推送，`main` 保持稳定与现行原则；实验分支不自动合并，涉及放宽原则的实验必须显式 opt-in 且需用户明确批准才能进入 `main`。详见"分支与实验流程"。
>
> **第七阶段范围（用户反馈，2026-12-17）**：用户反馈第六阶段大胆版“感觉不够柔和，有太多死黑，画面过于油腻”，要求“让算法理解怎样让人类大脑接受”，并明确允许上网查论文、参考世界各地艺术家 / 摄影师的做法。该反馈属于**现行非生成式原则内的影调 / 色彩 / 风格算法**问题（不涉及替换天空、凭空加太阳或生成式重绘），因此按 `feat/stage-7-perceptual-soft` 开发、经测试后合入 `main`，不放入 `experiment/*`。实现以调研为依据（Ansel Adams 分区系统、Hable / Houdini filmic toe-shoulder、自然感与记忆色研究、OKLab、vibrance、胶片调色与摄影师实践、局部 tone mapping 光晕），但**不是**训练出来的审美模型，也不声称完全模拟人类大脑；详见 `docs/research/perceptual-soft-looks.md`。`experiment/bolder-style` 的偏硬候选不进入 `main`；`experiment/content-edits` 仍等待用户明确批准。

> **第八阶段范围（用户确认，2026-12-18）**：用户先发来黑白建筑照试用柔化算法、追问“有没有交互窗口”，随后明确问“能不能根据照片，自主使用蒙版”，并在“启发式 / 接模型 / 两者都做”中选“**两者都做**”，要求“**做好提交一次**”并写交接文件与进度文件（可能交给 Codex / Grok Bot）。该能力只决定已有非生成式效果作用在哪些已有像素上（蒙版仅为权重），属于现行原则内的自动局部规划，因此走 `feat/stage-8-auto-masks` 并合入 `main`，不放进 `experiment/*`；**不包含**生成式重绘、天空替换、物体增删、内置训练好的分割模型、LLM 接入、审美学习或模型训练。正式交互窗口（浏览器 / 桌面）仍未实现；本地 `build/console/cli_studio.py` 只是未入库的临时命令行交互台。按用户“提交一次”要求，第八阶段实现、测试、README / CLAUDE、`docs/auto-masks.md`、`HANDOFF.md`、`PROGRESS.md` 同一次提交，并 fast-forward 合入 `main`；后续是否恢复分步提交以用户最新指示为准。

> **第九阶段范围（用户参考，2026-12-18）**：用户提供 Rui Palha、Dimpy Bhalotia / Pure Street Photography、Saul Leiter（纪念页 + 官方基金会）、Dario Bonetto、Todd Hido、Lasse Erkola、Alex Webb / Rebecca Norris Webb 的账号与页面，并强调这是“**视觉参考库**”而不是“**参数标签源**”；真正需要的是从作品中提取操作逻辑（暗部过渡策略、清晰度分配方式、冷暖面积比例），判断效果在不同场景下是否稳定出现，再决定是否纳入某个子风格 ID 的训练约束。第九阶段据此只做**参考库 + 子风格 ID + 操作逻辑 + 可解释度量 + 本地参考集校准 / 候选检查**：不把摄影师名字变成预设、不下载 / 转载作品、不训练模型、不改 `TrainingSample` schema、不新增生成式或内容编辑；`clarity_asymmetry` 等当前仅有度量与约束，**没有** clarity / split-tone 效果或执行配方；真实参考集校准结果需用户自行收集本地参考图后产生。该工作属于现行原则内的风格 / 训练前约束准备，走 `feat/stage-9-substyles` 并合入 `main`，不放进 `experiment/*`；若未来实现子风格配方 / clarity / 冷暖分区效果，需单独阶段、真实照片与失败案例验证，不得生成反射 / 雨雾 / 光源 / 遮挡，也不得按摄影师名字命名或复制具体作品。参考图版权归原作者；仅使用本地个人研究副本，不入库 / 不转载；详细边界见 `docs/substyles.md`。

> 阶段完成后请更新本表（状态与提交信息/哈希）。阶段划分以 `README.md` 路线图为准。

### 第七阶段记录（2026-12-17，感知柔化）

- **分支与提交**：`feat/stage-7-perceptual-soft`；实现提交 `8e40258`（`feat(stage-7): add perceptual soft-realistic filmy tone, OKLab vibrance, and reworked looks`）；文档提交 `c5be8e1`（`docs(stage-7): record perceptual soft-looks stage, research, and old/new metrics`）；合并提交 `083a025`（`merge(stage-7): perceptual soft-realistic looks, filmic tone, and OKLab vibrance`）；测试通过并已推送 `origin/main` 与 `origin/feat/stage-7-perceptual-soft`。
- **用户反馈来源**：第六阶段“大胆版”花照被评价为“感觉不够柔和，有太多死黑，画面过于油腻”；用户要求让算法理解人类视觉接受度，并允许查论文 / 参考艺术家与摄影师做法。判断为现行非生成式原则内的影调 / 色彩问题，因此走 `feat/*` 并合入 `main`，不涉及内容编辑。
- **调研依据**：`docs/research/perceptual-soft-looks.md`（14 条参考）：Ansel Adams 分区系统与纹理范围、Houdini / Hable filmic toe-shoulder、Choi / Luo / Pointer 与 Cho+09 自然感（记忆色 / 阴影细节 / 色彩丰富度 / 锐度）、OKLab、vibrance 与肤色保护、Darkroom 胶片指南、Vilmos Zsigmond 关于“太饱和 / 太完美”的访谈、局部 tone mapping 光晕综述、HDR 自然感平衡、Filmmaker's Handbook 伽马权衡。注意：这些是**工程先验依据**，不是训练出来的审美模型。
- **实现**：`FilmicToneEffect`（逐像素高光肩部 / 托阴影 / 抬黑位 / 柔和中段对比 / 高光降彩度 / 柔和色域压缩；无空间模糊与光晕）、`VibranceAdjustment`（OKLab 彩度、低彩多提、高彩克制、55° 暖色 / 肤色保护、色域柔和压缩）、`core/oklab.py`；8 个预设重构 / 新增 `filmic`；偏好 `saturation`→自然饱和度、`contrast`→胶片柔调对比；降低旧版 golden / dramatic 的阳光 / 暖调 / 柔光强度；Agent 目录 16 种操作、8 个预设；测试 258→269。
- **验证**：全套 269 测试通过；花照同一偏好下：亮度 < 0.02 像素 13.79%→0%，P05 0.012→0.043，高光通道裁切 33.99%→30.84%，平均 OKLab 彩度 0.1155→0.1172（色彩保留）；合成风景死黑 0.03%→0%、P05 0.090→0.138、彩度 0.0573→0.0571。本地对照：`build/comparisons/flower_old_vs_new.jpg`、`build/comparisons/demo_old_vs_new.jpg`；合成对照图已入库 `docs/images/demo_old_vs_new.jpg`。
- **保留边界**：没有生成式重绘 / 天空替换 / 凭空加太阳 / 物体增删；没有训练代码、模型权重、LLM 或审美学习；`experiment/content-edits` 仍等待用户明确批准；`experiment/bolder-style` 的偏硬候选不进入 `main`，分支仅保留实验记录。
- **已知限制**：参数在花照 + 合成风景上人工调参；未做心理物理 / 跨设备 / 跨人群验证；`vibrance` 4.2MP 约 2 s，`golden` 约 6 s（普通 CPU）；后续可按用户训练数据再评估 / 调整预设；`docs/research` 的指标只是代理。
- **后续建议**：用户可在 Jetson 上基于 `filmic_tone` / `vibrance` 等节点做偏好学习或训练推荐器；接回接口仍为 `AdjustmentRecommender` / `AnalysisProvider` / `MaskProvider`；若要真正的天空替换 / 凭空加太阳，仍需先明确批准修改原则。

### 第八阶段记录（2026-12-18，自动蒙版与局部规划）

- **分支与提交**：`feat/stage-8-auto-masks`；按用户“做好提交一次”要求，实现 + 测试 + 文档 + `HANDOFF.md` / `PROGRESS.md` 在同一提交（`feat(stage-8): add auto masks, local planning, and handoff docs`；哈希见 `git log -1`），随后 fast-forward 合入 `main`，推送 `origin/main` 与 `origin/feat/stage-8-auto-masks`。没有拆 feat / docs / merge / hash 记录多次提交（与旧阶段流程不同，是用户对本次的明确要求）。
- **用户来源**：黑白建筑照“试试” → 交互窗口询问 → 本地命令行交互台 → “能不能根据照片自主使用蒙版” → “两者都做 + 提交一次 + 交接 / 进度文件”。
- **实现**：
  - `masks/heuristic.py`：OKLab 单色判定；启发式天空（HLS 蓝 / 青 + 明亮低饱和 + 顶部连通 + 保守 0.28–0.40 纵向渐隐）、植被（色相带 + 饱和 / 亮度 + 连通域）、暗部前景（亮度第 35 百分位自适应阈值）；`HeuristicMaskProvider` 实现 `MaskProvider`；天空 / 植被黑白返回全零，建筑 / 人物抛 `MaskError`；
  - `masks/directory.py`：`DirectoryMaskProvider`（`sky` / `plant` / `foreground` / `building` 等默认文件；后缀搜索 / 自定义映射；尺寸校验；`--mask-dir` 的 16 位 PNG 可直接复用为 `--provider-dir`）；
  - `auto/planner.py`：`AutoMaskRegion`、`AutoPlanStep`、`AutoEditPlan`、`AutoMaskPlanner`、`auto_plan`、`apply_auto_plan`；provider 优先、缺类别回退启发式、建筑不猜、覆盖率阈值过滤；彩色 `natural` 基底 + 局部前景 / 建筑 / 天空 / 植被；黑白中性基底 + 前景托举；不自动上色；`--dry-run` / `to_dict` / 保存蒙版 / 守卫预检 / 历史审计 / 训练样本；
  - `main.py auto`、`examples/auto_mask_workflow.py`；本地临时交互台加 `3) 自动蒙版方案`（未入库）；
  - 23 个新测试（总 269 → **292**）；`docs/auto-masks.md`、合成对照图 `docs/images/auto_masks_demo.jpg`、`docs/images/auto_masks_bw_demo.jpg`；README / CLAUDE / HANDOFF / PROGRESS。
- **验证**：
  - 全套 292 测试通过；
  - 黑白建筑（用户照片，本地）：自动检测前景 / 暗部 40.4%；4 节点（1 带蒙版）；死黑 32.35% → 0%，P05 0.0084 → 0.0784，P95 0.4947 → 0.5255，平均亮度 0.1815 → 0.2271，最大 0.879 → 0.882，彩度 → 0；旧全局黑白柔调 P05 0.0431 / P95 0.5765 → 自动方案前景更开、建筑更克制；
  - 花照（用户照片，本地）：植被 26.3% / 前景 28.9%；5 节点（2 带蒙版）；死黑 6.98% → 0%，P05 0.0101 → 0.0793，平均亮度 0.3216 → 0.3636，彩度 0.1111 → 0.1168；
  - 合成风景：天空 27.7% / 植被 5.8% / 前景 19.1%；6 节点（3 带蒙版）；平均亮度 0.3037 → 0.3257，P05 0.1124 → 0.1758，高光裁切 0.26% → 0.21%，彩度 0.0454 → 0.0538；
  - 已知局限：天空亮山脊被并入；植被色相误伤绿色墙面；暗部前景包含深色背景；建筑 / 人物需模型；无真实模型 / 无系统基准；自动黑白中和可能消掉有意色调。
- **保留边界**：没有生成式重绘 / 天空替换 / 物体增删 / 内置训练模型 / LLM / 审美学习；`experiment/content-edits` 仍未合并；未新增运行依赖。
- **后续建议**：正式交互窗口（浏览器 / 桌面）优先级最高；用户确认黑白方案 / `mono` 预设；自动蒙版接入 Agent 工具；真实分割模型与更多场景评估；详见 `PROGRESS.md` 与 `HANDOFF.md`。

### 第九阶段记录（2026-12-18，参考驱动的子风格与训练约束）

- **分支与提交**：`feat/stage-9-substyles`；第九阶段实现 + 测试 + 文档 + `HANDOFF.md` / `PROGRESS.md` 更新，合入 `main` 并推送（具体提交与哈希见 `git log --oneline -3`；不把哈希写死，避免后续文档提交再次过期）。
- **用户来源**：用户提供可直接关注的摄影师 / 平台参考，强调是“视觉参考库”而非“参数标签源”，真正需要的是操作逻辑（暗部过渡、清晰度分配、冷暖面积），以及把效果在不同场景下的稳定性决定为子风格 ID 的训练约束。据此判断为风格 / 训练前约束准备，不涉及生成式内容编辑或模型训练。
- **参考库**：9 个 `ReferenceEntry`（Dimpy Bhalotia、Pure Street Photography、Rui Palha、Saul Leiter 纪念页、Saul Leiter Foundation、Dario Bonetto、Todd Hido、Lasse Erkola、Alex Webb / Rebecca Norris Webb）；明确 `account_type`（personal / joint / memorial / foundation / platform）、`focus`、`use_for`、`cautions`、公开 context 链接；**不下载 / 转载作品**；Instagram 未登录核验；纪念页与官方基金会分开。
- **子风格**：7 个 `SubstyleSpec`（`mono_quiet`、`mono_light_street`、`color_reflective_layers`、`clarity_asymmetry`、`night_cold_warm`、`night_cyan_orange`、`complex_color_layers`）；每个必须有四类 `OperationLogic`（暗部过渡 / 清晰度分配 / 冷暖面积 / 色彩层次 / 硬边 / 反射）与 `key_metrics`；`clarity_asymmetry.required_masks = ("defined_region",)`；当前全部 `constraints_only`，**没有**执行配方 / 新效果 / 预设；ID 不包含摄影师名字。
- **度量**：`StyleProfile` + `ToneProfile`（19）/ `ClarityProfile`（15）/ `ColorProfile`（18）= 52 个 `METRIC_INFO`；`max_side=1024` 缩放；sRGB luma、OKLab 色度 / 色相；暖色 `[330,360) ∪ [0,110)`、冷色 `[170,290)`、`C>=0.03`；清晰度 = 亮度高通残差（σ=1.2 / 6.0）+ 明度带占比 + 中央 / 外围 + 蒙版内外比；`ColorProfile.monochrome` 复用启发式单色判定；全部是代理量，不构成审美评分。
- **校准 / 检查**：`substyle-calibration/1`；本地参考图目录按名字排序、同名主干解析蒙版；描述统计 min / max / mean / std（ddof=0）/ p25 / median / p75；布尔一致值；缺蒙版、小样本（<8）、布尔不一致、部分缺失有 warnings；`coverage` complete / partial；保存原子写入、加载严格校验、不含图片 / 路径 / 哈希；`check_substyle` 要求相同 `max_side`；结果 `pass` / `fail` / `partial` / `unknown`；退出码 0 / 2 / 3 / 1；缺蒙版不伪装通过。
- **入口 / 测试**：`main.py substyle`（list / profile / calibrate / check）；`examples/substyle_workflow.py`（与 CLI 共用 run 函数，也可独立运行）；`ai_photography/tests/test_substyles_stage9.py` 15 个测试（总 307）；`docs/substyles.md` 记录参考链接 / 操作逻辑 / 度量 / 稳定性 / 训练衔接 / 局限；未新增依赖；未改 `TrainingSample` schema / `Editor` / `ContentGuard` / `looks/` / `auto/`。
- **本地验证**：黑白建筑原图 / 自动方案 / 旧全局方案用 `StyleProfile` 分析（长边 1024）：P05 0.0084 → 0.0783 → 0.0431；死黑 0.3427 → 0 → 0；暗部细节占比 0.402 → 0.352 → 0.284；均 `monochrome=true`；证明度量能反映已有方案变化，**不是** `mono_quiet` 校准结果。详细数值见 `docs/substyles.md` §6。
- **保留边界**：没有生成式重绘 / 天空替换 / 物体增删 / 参考作品下载 / 内置分割模型 / LLM / 训练 / 审美学习；没有子风格配方；没有 clarity 效果 / split-tone / 冷暖分区；没有 Agent / UI 接入；`constraints_only` 与“未在真实参考集校准”必须保持明示。
- **后续建议**：用户本地收集 8–20 张 / 子风格的参考图 → 校准并看 p25/p75、std、布尔一致性、失败案例 → 决定哪些指标进入训练约束；下一阶段实现 clarity / split-tone 等非生成式原语并做真实照片验证；在已校准约束下设计子风格配方；考虑把校准 / 标签接入训练与 UI；**具体执行顺序 / 参数建议 / 验收 / 默认决策见 [NEXT_STEPS.md](NEXT_STEPS.md)**（默认立即开始 Stage 10；参考集未到不写配方；详见 `PROGRESS.md` 与 `docs/substyles.md`）。

### 第十阶段记录（2026-12-19，高光余量与色彩 / RAW / 16-bit 底座 + 三大新原语 + `mono` 预设）

- **分支与提交**：`feat/stage-10-primitives-and-color-io`；版本升级至 `0.10.0`，全套 **319 个测试**通过（新增 `ai_photography/tests/test_stage10_primitives_and_io.py` 12 个测试）。
- **用户拍板来源**：第九阶段后工程与摄影后期深度复盘，用户确认 8 项架构定案（子风格主导工作流、保留高光余量 + 16-bit PNG/TIFF + ICC + `rawpy` RAW、黑白通道混合器 + `mono` 预设、仅正向 `ClarityEffect`、OKLab 高彩保护 `SplitToneEffect`、双层软校准、`TrainingSample 1.1`、本地 Web 调色台），并选择立即启动第十阶段。
- **实现**：
  - `effects/filmic.py` & `core/oklab.py`：修复 `FilmicToneEffect` 对 `>1.0` 超白高光余量的提前硬截断，使超白信号按平滑肩部斜率延续，确保下游局部高光保护（如 `HighlightsShadowsAdjustment(highlights < 0)`）能真正找回超白细节；
  - `core/image.py` & `core/editor.py`：`save_image(..., bit_depth=8|16)` 支持 16 位 PNG/TIFF 无损导出；`load_image` 支持内嵌 Display P3 / Adobe RGB ICC Profile 自动转 sRGB，以及通过 `rawpy` 读取 `.dng`/`.arw`/`.cr2`/`.cr3`/`.nef`/`.raf`/`.orf`/`.rw2` 相机 RAW；
  - `adjustments/bw_mix.py`：`BlackAndWhiteMixAdjustment`（红/黄/绿/青/蓝/洋红 6 色相通道权重 + `neutral`/`red_filter`/`orange_filter`/`yellow_filter`/`green_filter` 滤镜预设 + `tint_warmth`，中性灰亮度恒等）；
  - `effects/clarity.py`：`ClarityEffect`（严格仅正向 `0 <= amount <= 1`，拒绝负数；双边滤波保边中频微对比 + 软膝抗白边光晕 + `shadow_protection` 暗部抑噪门限）；
  - `effects/split_tone.py`：`SplitToneEffect`（OKLab 阴影/高光色彩分级 + `balance` + `chroma_protection` 固有高彩度保护，防止深暗部纯色块被染浑）；
  - `looks/presets.py` & `looks/applier.py` & `auto/planner.py`：新增第 9 个预设 `mono`（黑白柔调）；`AutoMaskPlanner.plan` 新增 `monochrome: bool | None` 与 `bw_filter: str`；
  - `agent/catalog.py` & `agent/editor_tools.py` & `main.py`：同步 19 种操作 schema、9 个预设与 `--bit-depth` / `--bw-preset` / `--clarity` / `--split-*` / `--monochrome` / `--bw-filter`。

### 第十一阶段记录（2026-12-19，双层软校准 + 子风格主导配方总控 + `TrainingSample 1.1` + Agent 闭环）

- **分支与提交**：`feat/stage-11-substyle-driver-and-schema` 合入 `main` 并推送；版本升级至 `0.11.0`，全套 **330 个测试**通过（新增 `ai_photography/tests/test_stage11_substyle_driver_and_schema.py` 11 个测试）。
- **实现**：
  - `substyles/profile.py` / `catalog.py` / `calibration.py`：清晰度度量升级为抗 8×8 JPEG 块伪影中频带通残差（并提供 `masked_in_out_ratio` 属性）；7 个子风格完整划分 `scene_admission_metrics` 与 `adjustable_metrics`；校准协议升级至 `substyle-calibration/1.1`（向后兼容 `1`），新增 `p10`/`p90`、双层 `TierSummary` 与连续 `deviation_score`（核心 IQR 内为 0.0，向外平滑递增）；
  - `substyles/applier.py` / `auto/planner.py` / `core/pipeline.py` / `core/editor.py` / `looks/applier.py`：拆分 `AutoMaskPlanner.detect_regions` 并新增 `MaskSubject.DEFINED_REGION`；实现全部 7 个确定性非生成式子风格配方（`build_substyle_plan` / `apply_substyle`）；通过 `AdjustmentNode.group` 与 `replace_existing_style=True` 切换风格时替换旧 `style:*` 基底节点且保留手工节点、保持原子守卫预检；
  - `training/schema.py` / `training/dataset.py` / `storage/project_manager.py`：`TrainingSample` 升级至向后兼容 Schema `1.1`（`substyle_id` / `style_profile` / `comparison_group_id` / `candidate_rank` + `MaskAsset.subject_role` / `source_type`），新增 `TrainingDataset.add_comparison_group` 与 `ProjectManager.export_comparison_group`；
  - `agent/editor_tools.py` / `agent/project_tools.py` / `main.py` / `examples/substyle_workflow.py`：补齐 `preview_auto_plan` / `apply_auto_plan` / `analyze_style_profile` / `check_substyle` / `apply_substyle`（基础工具 23 个，总 30 个），`record_training_sample` 接入 Schema 1.1 字段，新增 `main.py substyle apply`；
  - **边界说明**：7 个子风格状态为 `recipe_available`（确定性启发式非生成式配方），但真实参考集校准 JSON 仍需用户在本地参考图目录上自行运行 `substyle calibrate` 生成；仍无生成式重绘、LLM 调用或训练循环。

### 第十二阶段记录（2026-12-20，归一化蒙版 + 1024px 预览代理 + 本地零构建 Web 调色台）

- **分支与版本**：`feat/stage-12-web-studio-and-proxy`；版本升级至 `0.12.0`，全套 **352 个测试**通过（新增 `ai_photography/tests/test_stage12_normalized_masks_and_proxy.py` 12 个与 `test_stage12_studio_http.py` 10 个）。
- **归一化蒙版与重采样**：`masks/mask_manager.py` 的矩形、线性渐变、径向渐变、多边形、画笔均支持 `normalized: bool = False`；`normalized=True` 接受 `[0, 1]` 相对坐标（画笔 / 径向半径按短边比例），`normalized=False` 保持原像素行为；新增 `MaskManager.resize(mask, width, height)` 在预览代理与全尺寸原图之间平滑重采样已有位图蒙版（缩小 `INTER_AREA` / 放大 `INTER_LINEAR`）。
- **1024px 实时预览代理**：`core/proxy.py` 新增 `ProxyPreviewSession(editor, max_edge=1024)`：从只读 `Editor.original` 生成只读预览代理（长边 ≤ 1024px，不放大，原图不变）；按节点列表前缀缓存中间 float32 缓冲，修改末 / 中间节点只重算受影响后缀；`preview_nodes` / `preview_adjustment` 暂态预览不写 `History` / `AuditLog`，`commit` 通过 `Editor.set_adjustment` / `add_adjustment` 正式写入一次；`export` 始终委托 `Editor.export(..., bit_depth=8|16)` 对全尺寸原图渲染，禁止拿预览图充当成片；全尺寸蒙版在预览中按代理尺寸重采样。
- **本地零构建 Web 调色台**：新增 `ai_photography/studio/`（`state.py` / `server.py` / `errors.py` / `static/index.html` + `style.css` + `app.js`）与 `main.py studio`；Python 标准库 `http.server` + 原生 HTML/CSS/JS，**零前端构建、不新增第三方运行时依赖**，默认绑定 `127.0.0.1`，显式 `--host 0.0.0.0` 时打印局域网访问提示；支持加载本地图片 / 工程、7 子风格 / 9 预设 / 自动蒙版（自动替换旧 `style:*` 基底）、Before/After 滑动对比、蒙版半透明叠图与归一化 `[0, 1]` 画笔（`defined_region` 或节点局部蒙版）、节点启停 / 编辑 / 删除 / 撤销 / 重做、实时参数滑块（走代理缓存、松手 commit）、实时 `StyleProfile` 摘要与本地校准 JSON 双层软 IQR 检查、2–4 候选 A/B 评分排名并经 `TrainingDataset.add_comparison_group` 导出 `TrainingSample 1.1`（`comparison_group_id` / `candidate_rank`）、8-bit JPG/PNG 与 16-bit PNG/TIFF 全尺寸导出。
- **安全 / 非破坏性边界**：所有像素修改仍走 `Editor` 公开 API 与 `ContentGuard`；暂态预览不写历史 / 审计；导出先校验目标不是原图（`SourceOverwriteError` / 服务端 403），且只允许写入调色台导出目录（默认 `build/studio_exports`），拒绝路径穿越、目录外绝对路径与默认覆盖已有文件；不在 `studio/` 中新增生成式、LLM、训练循环、内置分割模型或伪造校准数据；真实参考集校准 JSON 仍需用户本地运行 `substyle calibrate` 生成。
- **测试与验证**：新增 22 个 Stage 12 `unittest`：归一化五类蒙版与校验、跨分辨率对应、`MaskManager.resize`；`ProxyPreviewSession` 1024px / 不放大 / 只读原图、前缀缓存复用与新旧渲染一致性、蒙版重采样、多次 `preview_adjustment` / `preview_nodes` 不写历史审计与 `commit` 一次写入、全尺寸 8/16-bit 导出与覆盖原图保护；HTTP 端点（原生静态资源、加载 / 错误、预览 / commit 防抖、风格切换替换基底与节点生命周期、校准 / 双层检查、归一化画笔蒙版与叠图、8/16-bit 导出与覆盖原图 / 目录外拒绝、A/B 候选评分排名导出 `TrainingSample 1.1`、工程保存 / 加载）与 `main.py studio` 默认地址 / 局域网提示；全套 **352 个测试通过**。
- **仍保留的边界**：没有在真实本地参考集上校准；没有内置语义分割模型 / 训练循环 / 模型权重 / LLM 客户端；Web 调色台不是多用户 / 带认证服务器，无桌面原生窗口；不引入 React / Vite / npm 或新依赖；导出文件与训练产物只写本地目录，不入库。

### 第十二阶段增量（2026-12-21，简易模式）

`feat/beginner-edit-f40d` 从 `grokbot-main` 的 `5b34c1c` 切出，`0.12.1`，新增 14 项测试，总计 366 项。只推送独立分支，不向共享分支提交或合并。

- `studio/requests.py` 只匹配完整短句；不猜未知需求，不把原话写入工程或训练样本。限制在本次照片的简易模式内持续有效，不能用普通反馈冲掉；“不要动脸”没有可靠人脸区域就停止。
- `studio/recommend.py` 基于原图和手工节点做隔离试调，按画面选择已有非生成式节点和原尺寸保护蒙版；高光、暗部和噪声检查失败时减弱或放弃。`Editor.replace_style` 预检整组，保留手工节点，替换 `style:*`，一次撤销，逐节点审计。
- 浏览器选图只接收有大小限制的常规 JPEG / PNG；`/api/download` 从 `Editor` 渲染原尺寸 16 位 PNG，临时文件不保留。细调、旧 API 和训练导出入口保留。没有通用语义理解、人脸识别、跨图学习或实拍盲选结论。

## 技术约束

- Python 3.13.3 已验证；面向普通 CPU 环境，不依赖 CUDA、Jetson 或专业 GPU。
- 运行依赖保持精简：当前为 `numpy` 与 `opencv-python-headless`；测试只使用标准库 `unittest`，不把 pytest 作为必需依赖。
- 不要求用户训练大型模型；不下载或依赖大型模型权重。引入新运行依赖前必须有明确理由。
- 模块化：职责清晰，输入输出与接口明确，便于替换底层算法；不要把功能堆进一个文件。
- 关键函数必须有类型注解、中文文档说明（Args / Returns / Raises）和必要的异常处理。
- **禁止 99% 的代码注释**：因为注释会给 AI 提供“糊弄过关”的借口，而不是去修复根本问题。取而代之的是用 Lint 规则直接拦截错误写法，用类型系统堵死歧义。
- 新增调整的步骤：在 `ai_photography/adjustments/` 定义冻结 dataclass 继承 `Adjustment`，实现 `apply`（不得原地修改输入），用 `@register_adjustment` 注册，并在 `adjustments/__init__.py` 导入；参数校验失败抛 `AdjustmentError`。
- 任何调整 / 效果都不得读取或写入原始图片文件；渲染必须从原始只读 `ImageData` 开始。
- 图像约定：内部工作缓冲区为 float32、sRGB 编码 RGB、允许暂时超出 `[0, 1]` 保留高光；最终渲染裁剪到 `[0, 1]`；`ImageData` 始终只读；alpha 不参与调色。
- 新增旧功能的行为变化必须补测试，并检查对已有测试的影响。

## 常用命令

```bash
# 安装依赖
python -m pip install -r requirements.txt

# 运行全部测试（第十二阶段简易模式完成后共 366 个）
python -m unittest discover -s ai_photography/tests -t . -v

# 运行合成演示（含基础调整、扩展调整、天空蒙版局部 HSL、四种氛围效果；合成图不是 AI 生成，也不是真实照片）
python main.py demo

# 编辑照片（基础三件套；更多调整 / 效果选项见 README / `python main.py edit --help`）
python main.py edit 输入照片 输出照片 --exposure 0.35 --contrast 0.12 --saturation 0.18

# 基础图像分析（文本摘要 / 完整 JSON）
python main.py analyze 输入照片
python main.py analyze 输入照片 --json --bins 256

# 第二阶段示例：扩展调整 + 天空渐变蒙版局部 HSL
python -m examples.local_adjustments 输入照片 输出照片 --mask-output 蒙版.png

# 第三阶段示例：分析 + 氛围效果 + 可选记录训练样本（只记录数据，不训练模型）
python -m examples.stage3_workflow 输入照片 成片.jpg --dataset-dir build/training_demo --rating 4 --tags warm,haze --split train

# 第四阶段示例：内容守卫审计 + SQLite 工程保存/加载/导出 + 可选工程 → 训练样本导出（只记录数据，不训练）
python -m examples.project_workflow 输入照片 成片.jpg --store build/projects_demo --name "演示工程" --dataset-dir build/training_from_project --rating 4 --tags warm,glow --split train

# 第五阶段：查看绑定到照片的 Agent 工具定义（只读，不调用 LLM）
python main.py tools 输入照片
python main.py tools 输入照片 --format json
python main.py tools 输入照片 --format openai

# 第五阶段示例：模拟 LLM 工具调用（不接真实 LLM）+ 工程 / 训练样本工具
python -m examples.agent_tool_workflow 输入照片 成片.jpg --store build/agent_projects --dataset-dir build/agent_training --rating 4 --tags warm,glow --split train

# 第六 / 七阶段：风格预设与偏好（柔和写实；非生成式；第七阶段新增 filmic 胶片柔调）
python main.py looks
python main.py looks --format json
python main.py style 输入照片 成片.jpg --look golden --strength 1.0 --saturation-bias 0.12 --contrast-bias 0.08 --sky-tone 0.7
python main.py style 输入照片 成片.jpg --look filmic
python -m examples.style_workflow 输入照片 成片.jpg --look golden --sky-tone 0.7 --dataset-dir build/style_training --rating 4 --tags golden,sky --split train

# 第八阶段：自动蒙版与局部规划（启发式 / 外部模型蒙版；非生成式；黑白保持黑白）
python main.py auto examples/output/demo_synthetic_source.jpg build/auto_demo.jpg --mask-dir build/auto_masks
python main.py auto examples/output/demo_synthetic_source.jpg --dry-run --mask-dir build/auto_masks
python main.py auto examples/output/demo_synthetic_source.jpg --dry-run --provider-dir build/auto_masks
python main.py auto 输入照片 成片.jpg --provider-dir build/model_masks --dataset-dir build/auto_training --rating 4 --tags auto-mask --split train
python -m examples.auto_mask_workflow 输入照片 成片.jpg --mask-dir build/auto_masks
# 本地临时命令行交互台（未入库；Windows Terminal）：python build\console\cli_studio.py

# 第九 / 十一阶段：参考库 / 子风格 / 风格度量 / 本地参考集校准 / 检查 / 配方应用（不训练、不改图）
python main.py substyle list
python main.py substyle list --json
python main.py substyle profile 输入照片 [--mask 应更清晰区域.png] [--json]
python main.py substyle calibrate mono_quiet build/references/mono_quiet --output build/calibrations/mono_quiet.json
python main.py substyle check mono_quiet build/calibrations/mono_quiet.json 候选成片.jpg
python -m examples.substyle_workflow list

# 第十二阶段：本地零构建 Web 调色台（默认 127.0.0.1，--host 0.0.0.0 打印局域网访问提示）
python3 main.py studio
python3 main.py studio 输入照片 --port 8765 --dataset-dir build/studio_training --store build/studio_projects

# 查看 Git 状态与远程
git status
git remote -v
git log --oneline --decorate -5
```

## 当前代码地图（第十二阶段简易模式，版本 0.12.1）

```text
ai_photography/
  core/image.py         # ImageData、load_image、save_image、覆盖原图保护
  core/colorspace.py    # sRGB <-> 线性光
  core/oklab.py         # OKLab / OKLCh 感知颜色空间、sRGB 往返、线性 RGB 柔和色域压缩
  core/pipeline.py      # AdjustmentNode（含可选 Mask）、Pipeline（渲染 + 蒙版混合 + 最终裁剪）；底层渲染不执行守卫
  core/proxy.py         # ProxyPreviewSession：1024px 预览代理、前缀节点缓存、暂态预览 / commit / 全尺寸导出
  core/history.py       # History 不可变节点快照时间线（含蒙版）；from_entries 供工程恢复
  core/editor.py        # Editor 稳定公开 API：编辑 / 蒙版 / 撤销重做 / 导出 / 守卫与审计 / restore
  adjustments/base.py   # Adjustment 抽象、参数校验、注册表、序列化、available_effects、is_registered_operation
  adjustments/exposure.py  # ExposureAdjustment、ContrastAdjustment、HighlightsShadowsAdjustment
  adjustments/color.py     # SaturationAdjustment、WhiteBalanceAdjustment
  adjustments/vibrance.py  # VibranceAdjustment：OKLab 自然饱和度、低彩多提、暖色 / 肤色保护
  adjustments/curves.py    # CurvesAdjustment（PCHIP -> 16385 点缓存 LUT；RGB + R/G/B 通道曲线）
  adjustments/hsl.py       # HSLAdjustment（OpenCV HLS；色相 / 饱和度 / 明度，8 个颜色范围）
  masks/base.py            # Mask 不可变权重蒙版与异常
  masks/mask_manager.py    # MaskManager、BrushStroke（创建含 normalized=True [0,1] / 加载 / 保存 / resize / from_provider）
  masks/providers.py       # MaskSubject、MaskProvider 协议
  masks/heuristic.py       # HeuristicMaskProvider：单色判定 + 启发式天空 / 植被 / 暗部前景（无模型）
  masks/directory.py       # DirectoryMaskProvider：读取外部模型 / 手工蒙版（sky / plant / foreground / building 等）
  auto/planner.py          # AutoMaskPlanner / AutoEditPlan / AutoMaskRegion / AutoPlanStep / auto_plan / apply_auto_plan
  auto/__init__.py
  analysis/histogram.py    # Histogram、亮度 / RGB 直方图（bincount 优化）
  analysis/providers.py    # AnalysisProvider 协议（分析模型预留接口，无内置实现）
  analysis/image_analyzer.py  # ImageAnalyzer、ImageAnalysis、影调 / 色彩 / 质量统计
  effects/base.py          # VisualEffect（category="effect"）与辅助校验
  effects/atmosphere.py    # AerialPerspectiveEffect、MistEffect（低分辨率缓存噪声）
  effects/lighting.py      # SoftGlowEffect（降采样大半径模糊）、GoldenHourEffect
  effects/sunlight.py      # SunlightEffect：程序化阳光 / 光晕 / 光束（仅光照叠加，不绘制太阳实体）
  effects/sky.py           # SkyToneEffect：压深 / 深蓝化 / 地平线暖光（需天空蒙版，不换云）
  effects/foliage.py       # FoliageEffect：黄绿 / 绿色选择性增强（不增删植物）
  effects/filmic.py        # FilmicToneEffect：抬黑位 / 托阴影 / 高光肩部 / 高光降彩度（逐像素，无光晕）
  looks/presets.py         # StylePreference、LookPreset、9 个预设（含 filmic / mono）与偏好校验
  looks/applier.py         # build_look_adjustments、apply_look（守卫预检 + 普通节点应用）
  looks/__init__.py
  substyles/references.py  # 第九阶段：参考库（9 个来源；账号类型 / 看什么 / 注意什么；不下载作品）
  substyles/catalog.py     # 第九阶段：7 个子风格 ID、四类操作逻辑、关键度量；recipe_available + 场景 / 可调两层
  substyles/profile.py     # 第九阶段：StyleProfile / Tone / Clarity / Color 度量（52 项，METRIC_INFO）
  substyles/calibration.py # 第九阶段：参考集校准 JSON、候选检查、pass/fail/partial/unknown、原子保存与校验
  substyles/errors.py      # SubstyleError / StyleProfileError / CalibrationError
  substyles/__init__.py
  training/schema.py       # TrainingSample / TrainingNode / Feedback 等统一数据格式（schema 1.1，兼容 1.0）
  training/dataset.py      # TrainingDataset：JSONL + originals / results / masks 产物
  training/interfaces.py   # AdjustmentRecommender 协议与 AdjustmentProposal（预留，无内置实现）
  protection/content_guard.py  # ContentGuard、GuardDecision、ContentPolicyError（非生成式权限策略）
  protection/audit.py          # AuditEntry、AuditLog（只追加编辑审计，JSON 可序列化）
  storage/base.py              # StorageError、ProjectNotFoundError、ProjectDataError
  storage/database.py          # ProjectDatabase：SQLite projects / history_entries / exports 与事务
  storage/project_manager.py   # ProjectManager：原图副本、蒙版、完整历史/审计/导出、完整性校验、训练桥接
  agent/errors.py              # AgentError / ToolError 层级、ToolErrorInfo 结构化错误
  agent/validation.py          # 无依赖 JSON Schema 子集校验器（schema 定义 + 实例）
  agent/registry.py            # ToolSpec / ToolCall / ToolResult / ToolRegistry / parse_tool_calls
  agent/catalog.py             # 19 种操作参数目录、9 个风格预设目录、5 种蒙版 JSON 描述与构造
  agent/editor_tools.py        # 绑定 Editor / ImageAnalyzer 的 23 个工具（风格 / 自动蒙版 / 子风格 / 分析 / 编辑 / 历史 / 导出）
  agent/project_tools.py       # 6 个工程工具 + 1 个训练样本记录工具
  agent/toolbox.py             # AgentToolbox：openai_tools / execute / handle_tool_calls
  studio/                  # 第十二阶段：state.py / server.py / errors.py / static（原生 HTML/CSS/JS）
  tests/                   # unittest 测试（366 个，含各阶段与 test_stage12_normalized_masks_and_proxy.py / test_stage12_studio_http.py）
examples/
  basic_adjustments.py     # 第一阶段示例
  local_adjustments.py     # 第二阶段蒙版与扩展调整示例
  stage3_workflow.py       # 第三阶段：分析 + 氛围效果 + 可选训练样本记录
  project_workflow.py      # 第四阶段：内容守卫审计 + SQLite 工程 + 可选训练样本导出
  agent_tool_workflow.py   # 第五阶段：模拟 LLM 工具调用（不接 LLM）+ 工程 / 训练样本工具
  style_workflow.py        # 第六 / 七阶段：风格预设 + 偏好 + 柔化 + 天空调色 + 可选训练样本记录
  auto_mask_workflow.py    # 第八阶段：自动蒙版规划 + 导出 / dry-run / 外部蒙版 / 训练样本
  substyle_workflow.py     # 第九阶段：参考库 / 风格度量 / 本地参考集校准 / 候选检查
  generate_sample.py       # 程序绘制的合成风景演示图生成器
docs/
  research/perceptual-soft-looks.md  # 第七阶段调研、算法、指标、局限与参考文献
  auto-masks.md                      # 第八阶段：启发式 / 模型蒙版 / 自动规划 / 验证 / 局限
  substyles.md                       # 第九阶段：参考库、子风格、52 度量、校准与稳定性、训练衔接、局限
  images/demo_old_vs_new.jpg         # 合成风景旧版 / 新版对照
  images/auto_masks_demo.jpg         # 合成风景自动蒙版对照
  images/auto_masks_bw_demo.jpg      # 合成黑白建筑自动蒙版对照
main.py                    # CLI：edit / demo / analyze / tools / looks / style / auto / substyle / studio
HANDOFF.md                 # 交接文档（给 Codex / Grok Bot / 后续代理；与 PROGRESS.md / NEXT_STEPS.md 同步维护）
PROGRESS.md                # 进度文档（阶段、用户反馈、待办、已知问题）
NEXT_STEPS.md              # 后续执行计划（Stage 12 已完成 → WP0 本地参考集校准 → WP4 Jetson 训练衔接；参数建议 / 验收 / 默认决策）
README.md                  # 项目说明、指标定义、性能记录、限制、路线图
CLAUDE.md                  # 本文件：长期规则与阶段状态
```

`agent/` 已在第五阶段真实实现 AI 工具调用接口（不包含 LLM 客户端、网络请求、自动编排、审美学习或训练）；`looks/` 在第六 / 七阶段真实实现确定性风格预设与偏好；`core/oklab.py`、`effects/filmic.py`、`adjustments/vibrance.py` 在第七阶段真实实现感知友好的影调 / 色彩算法；`masks/heuristic.py`、`masks/directory.py`、`auto/planner.py` 在第八阶段真实实现启发式自动蒙版、外部模型蒙版桥接与自动局部规划（`examples/auto_mask_workflow.py` / `main.py auto` / 本地 `build/console/cli_studio.py` 展示）；`protection/`、`storage/`、`analysis/`、`effects/`、`training/` 均已真实实现。后续若加入 LLM 接入、自动 Agent 编排、审美学习、正式交互窗口、真实语义分割模型或真正的内容替换能力，必须先取得用户明确要求，并真实实现、测试、文档化后再创建对应公开 API；训练脚本 / 模型权重不在本仓库规划内（由用户在 Jetson 等设备上自行实施）。`examples/style_workflow.py` 与 `main.py style` 展示第六 / 七阶段风格系统；`examples/auto_mask_workflow.py` 与 `main.py auto` 展示第八阶段自动蒙版；`examples/agent_tool_workflow.py` 仍展示不接 LLM 的工具调用模拟（第十一阶段 `AgentToolbox` 已补齐自动蒙版 / 子风格 / 校准检查工具，共 30 个）。`examples/substyle_workflow.py` 与 `main.py substyle` 展示参考库 / 度量 / 校准 / 检查与第十一阶段配方应用；`substyles/` 已真实实现参考库、7 个子风格定义、52 个度量、双层软 IQR 校准、7 个确定性非生成式配方与候选检查；`core/proxy.py` 与 `studio/` 实现第十二阶段 1024px 预览代理缓存与本地零构建 Web 调色台；参考作品不下载 / 不入库；7 个子风格为 `recipe_available`，但“未在真实参考集校准”必须保持明示。

## 已确立的架构约定（后续阶段必须保持）

- **蒙版**是节点的一部分（`AdjustmentNode.mask: Mask | None`），与图像等宽高的 float32 只读权重图（[0,1]）；历史快照自动包含蒙版，撤销 / 重做、启停、改参数、重排都不会丢失蒙版。
- **局部渲染**：先全局执行 `operation.apply(working)`，再按 `working*(1-w) + result*w` 混合，所有节点结束后才统一裁剪；不要在调整 / 效果内部直接读写蒙版或原图。
- **蒙版来源（第八阶段修订）**：`MaskManager` 负责几何 / 手动蒙版与 16 位 PNG/TIFF 读写；`MaskProvider.predict(image, subject) -> Mask` 是统一提供器协议；内置 `HeuristicMaskProvider`（无模型：天空 / 植被 / 暗部前景；黑白只用暗部前景）与 `DirectoryMaskProvider`（读取外部模型 / 手工蒙版目录）；**没有内置训练好的语义分割模型 / 权重**。提供器只能产出蒙版 / 分析结果，不得修改原图或生成式重绘；建筑 / 人物等无启发式类别必须由模型 / 外部蒙版提供，缺失则跳过（不猜）。
- **自动蒙版与局部规划（第八阶段确立）**：`AutoMaskPlanner` 只读 `ImageData`，按“单色判定 → provider 优先 / 启发式回退 → 覆盖率阈值过滤 → 全局柔和基底 + 局部节点”生成 `AutoEditPlan`；`plan.regions` 记录覆盖率与来源（`provider:*` / `heuristic:*`），`plan.steps` 是普通已登记操作 + 可选蒙版，`plan.skipped` 记录跳过原因；`--dry-run` / `describe_lines()` / `to_dict()` 可预览，`--mask-dir` 的 16 位 PNG 可直接复用为 `--provider-dir`。`apply_auto_plan` 必须先对全部步骤做 `editor.guard.evaluate` 预检（任一被拒整体 `ContentPolicyError`，不留部分节点 / 审计），通过后逐节点 `Editor.add_adjustment(..., mask=...)`，因此历史 / 撤销重做 / 审计 / 工程 / 训练样本照常生效。默认规则：彩色 `natural` 基底 + 前景托举（`shadows=+0.24`）/ 建筑保护（仅模型，`highlights=-0.28`）/ 天空色调（0.55）/ 植被增强（0.38）；黑白 `saturation(-1)` + 中性胶片柔调 + 前景托举，**不自动上色**；覆盖率 天空 4–80%、植被 2–70%、前景 3–85%、建筑 3–80%，越界不套蒙版。**不要**把自动规划改成生成式 / 内容编辑，不要绕过守卫；它不是 LLM / 审美模型，不自动选风格或学习偏好。修改规则时同步 `docs/auto-masks.md`、`test_auto_masks_stage8.py` 与真实照片对照，并保持“没有可靠区域就不套蒙版”与“建筑不猜”。
- **新增普通调整**：冻结 dataclass + `apply` + `@register_adjustment`；**新增氛围 / 光照效果**：继承 `VisualEffect`（`category="effect"`）并注册；两者自动进入流水线、历史、蒙版局部化、序列化与训练样本，不需要改 Pipeline。
- **分析**：`ImageAnalyzer` 只读取 `ImageData`，输出不可变、可严格 JSON 序列化的 `ImageAnalysis`；`AnalysisProvider` 模型只返回 JSON 映射，结果放在报告的 `providers` 中；执行失败必须抛 `AnalysisError`。当前没有内置任何模型。
- **效果边界**：空气透视、薄雾、柔光辉光、黄金时刻均为传统非生成式像素运算，不生成或增删内容；薄雾噪声必须由 `seed` 可复现；大半径辉光使用降采样模糊优化。第六阶段新增的 `SunlightEffect`（light）只是程序化光照叠加，不绘制太阳圆盘 / 纹理或实体；`SkyToneEffect`（color）只对已有天空像素压深 / 深蓝化 / 地平线暖光，**不替换云层或生成天空**，应配合天空蒙版（无蒙版会作用于整图）；`FoliageEffect`（color）只对已有黄绿 / 绿色像素做选择性增强，不增删植物。第七阶段新增的 `FilmicToneEffect`（tone）是逐像素亮度曲线 + 色度压缩，**不使用空间模糊 / 局部 tone mapping**（避免光晕），只改影调 / 色彩；`VibranceAdjustment` 是普通 color 调整，只在 OKLab 中改变彩度（保持亮度 / 色相、保护暖色），不改结构或生成内容。所有效果都不得被实现成调用生成式模型或添加 / 替换内容。
- **训练预留**：`TrainingSample`（当前 `schema_version="1.1"`，向后兼容 `1.0`）统一记录原图 / 成片 / 节点（含停用节点与第六 / 七阶段新效果，如 `filmic_tone` / `vibrance`）/ 蒙版 / 分析快照 / 反馈 / split；`TrainingDataset` 用 JSONL + `originals/ results/ masks/` 目录记录；**不做模型训练**，不提供模型权重或训练循环。模型接口现状：`AnalysisProvider`、`AdjustmentRecommender` 仍只有预留接口；`MaskProvider` 已有启发式与外部目录两条无训练权重路径，并由 `AutoMaskPlanner` 自动规划使用；**没有内置训练好的语义分割模型**。`MaskSubject` 已含 `SKY`、`PLANT`、`PERSON`、`BUILDING`、`FOREGROUND`、`BACKGROUND`、`SUBJECT`；训练好的分割器实现 `MaskProvider` 或输出外部蒙版目录后，`AutoMaskPlanner` 优先使用（缺类别回退启发式；建筑无回退），也可通过 `MaskManager.from_provider` 直接驱动 `SkyToneEffect` / `FoliageEffect` 等局部效果。自动方案节点 / 蒙版可记录为训练样本（`--dataset-dir` / `TrainingDataset.add_sample`）；自动蒙版不是 ground truth，进训练集前建议人工审阅；训练样本不单独记录 look 名称 / 偏好对象 / provider / plan 信息，需要显式标签时在 `Feedback.tags` 记录或确定训练目标后升级 schema（须保持向后兼容并升级 `schema_version`）。工程 → 训练样本桥接为 `ProjectManager.export_training_sample`；训练脚本 / 权重由用户自行实施。
- **内容守卫与审计（第四阶段确立）**：`Editor.add_adjustment` / `set_adjustment` 必须先调用 `ContentGuard.evaluate`；被拒时写 `allowed=False` 审计并抛 `ContentPolicyError`，不得改变节点 / 历史 / 渲染。每次成功的状态变更（添加 / 修改 / 启停 / 设置与移除蒙版 / 移动 / 删除 / 重置 / 撤销 / 重做）都要写审计；审计只追加，撤销不回退。`ContentGuard` 默认允许 `category in {adjustment, effect}` 且 `effect_family in {tone, color, atmosphere, light}` 的**已登记**操作，拒绝未登记 / 结构性 / 生成式；`Pipeline` 是底层渲染 API，不执行守卫。守卫是策略层，不做像素级结构取证；若未来加入用户授权 / 结构检测 / 防篡改审计，应扩展策略与存储，不要冒充已实现。
- **工程存储（第四阶段确立）**：结构化信息（项目元数据、完整历史快照、审计 JSON、导出记录）放 SQLite（`projects.db`，`PRAGMA user_version = 1`）；原图副本与 16 位蒙版文件放 `projects/<project_id>/`，数据库只存相对路径与摘要。一个工程绑定一张原图（尺寸 + 8 位量化像素摘要校验）。蒙版摘要必须基于 16 位量化权重（与 PNG 存储一致），否则浮点蒙版重载后校验会失败。`save_editor` 保存完整历史（含重做分支）与当前索引；`load_editor` 必须校验原图 SHA-256、像素摘要、蒙版摘要、历史 / 审计结构并用当前守卫重新检查后才能返回 `Editor.restore` 的结果。`export_project` 记录成片绝对路径 / SHA-256 / 尺寸 / 质量 / 时间，不把成片复制进工程目录；`delete_project` 不删除成片 / 训练数据文件。工程管理器不是线程安全的，审计不是防篡改账本。
- **算法优化约定**：直方图用 `np.bincount`；HSL 用 OpenCV HLS；曲线使用缓存 LUT；大半径高斯辉光先降采样；薄雾噪声源按宽高比 / seed 缓存。优化不得改变公开 API 与视觉语义，测试中不做易波动的时间断言，性能数据记录在 README。
- **Agent 工具调用（第五阶段确立）**：`agent/` 只做工具定义 / JSON Schema 校验 / `tool_calls` 解析 / 执行 / 结构化错误 / 确认门控 / 结果回填，**不调用 LLM、不发网络请求、不做自动工具选择 / 多步编排 / 审美学习 / 训练**。工具清单与 OpenAI-compatible `tools` 由 `AgentToolbox.openai_tools()` 导出；`parse_tool_calls()` 解析 OpenAI / DeepSeek `tool_calls` 与简化载荷；工具错误以 `ToolResult(ok=False, error=ToolErrorInfo)` 返回，不抛给 LLM 循环（载荷损坏在解析阶段抛 `ToolCallError`）；工具参数 / 结果必须可严格 JSON 序列化。`export_image`、`export_project`、`delete_project` 必须 `confirmed=True`（默认拒绝且不产生副作用）；`confirmed` 表示宿主已取得用户许可，工具层不做审批 UI。编辑工具必须调用 `Editor` 公开 API，因此内容守卫、审计、撤销 / 重做照常生效；`agent/` 不直接改像素、不绕过守卫。`catalog.py` 必须覆盖全部已登记操作（测试保证）；新增操作需同步补充参数 schema。工具层不是安全沙箱或防篡改边界；自定义 handler 由调用方负责；工具参数 / 错误可能含本地路径，接入远程模型前需评估。工具调用为单进程、非线程安全。`AgentToolbox` 绑定构造时的 `Editor`，加载其他工程后需用新 Editor 重建工具箱。
- **风格与真实感（第六阶段确立，第七阶段修订）**：`looks/` 提供 8 个确定性风格预设（`natural` / `vivid` / `rich` / `golden` / `cinematic` / `airy` / `dramatic` / `filmic`）与 6 维偏好 `StylePreference`（`saturation` / `contrast` / `warmth` / `glow` / `foliage` / `sunlight`，各 [-0.5,0.5]）；`strength` [0,1.5]；`value = clamp(base × strength + bias)`，接近 0 的节点省略。第七阶段起，预设的影调基底是 `FilmicToneEffect`（抬黑位 / 托阴影 / 高光肩部 / 柔和对比 / 高光降彩度，**逐像素、无空间模糊 / 无光晕**），色彩基底是 `VibranceAdjustment`（OKLab 自然饱和度、低彩多提、高彩克制、暖色 / 肤色保护）；`saturation` 偏好映射到自然饱和度，`contrast` 偏好映射到胶片柔调中段对比；预设**不再**使用硬对比、负阴影、全局饱和度来制造冲击。**风格必须"大胆但写实、柔和不油腻"**：保留色彩与中段层次，避免死黑 / 硬截断 / 荧光橙 / 光晕 / 过强暖光叠加；不得改变物体身份 / 结构 / 纹理，不得生成式重绘，不得凭空添加太阳实体或替换天空云层；预设本身仍是全局配方，不自动生成局部蒙版；自动局部蒙版由第八阶段 `AutoMaskPlanner` 另行提供（见“自动蒙版与局部规划”），预设不会自动选 look / 调偏好 / 评估审美。真正的天空替换 / 凭空加太阳 / 生成式内容编辑必须先取得用户明确同意并修改核心原则、守卫、审计与真实感验证；不得把它伪装成普通效果 / 预设。`build_look_adjustments` 只构造普通已登记节点；`apply_look` 必须先对全部操作做 `editor.guard.evaluate` 预检，任一被拒则整体抛 `ContentPolicyError` 且不留下部分节点 / 审计；通过后逐个 `Editor.add_adjustment`，保证历史、审计、撤销重做、工程与训练样本完整；工具 `apply_look` 走同一逻辑。“感知友好”是研究驱动的工程先验（见 `docs/research/perceptual-soft-looks.md`），不是训练出的审美模型，也不声称完整模拟人类视觉；审美学习 / 自动选 look / 自动偏好仍未实现，训练由使用者自行实施。修改预设 / 影调 / 色彩算法时，**不能靠整体加灰、去饱和或压平来伪装柔和**：需同时跟踪死黑 / 高光裁切 / 平均彩度 / 中段对比，并保留新旧对照与测试（`test_perceptual_stage7.py` 已断言无全黑 / 极暗像素、低彩多提、暖色保护、无光晕等）。
- **参考驱动的子风格与校准（第九阶段确立）**：`substyles/` 只做参考库、子风格定义、度量、参考集校准与检查；不修改图像、不调用模型 / 网络、不生成内容、不改 `Editor` / `ContentGuard` / `TrainingSample` schema；当前所有子风格为 `constraints_only`，**没有执行配方 / 预设 / clarity / split-tone 效果**。`ReferenceEntry` 必须区分 `account_type`（personal / joint / memorial / foundation / platform）、提供 `cautions`、保留来源链接；不得保存 / 下载 / 转载作品图像。`SubstyleSpec` 必须包含四类操作逻辑（`shadow_transition` / `clarity_allocation` / `warm_cool_area` / `color_layering`）、有效 `key_metrics` 与参考 ID；ID 不以摄影师名字命名；`clarity_asymmetry` 需 `defined_region` 蒙版。`StyleProfile` 的 52 个度量是**代理量**，不是审美评分；`max_side=1024` 归一化；暖 / 冷 / other / neutral 与清晰度定义是工程近似；任何新度量需同步 `METRIC_INFO`、`to_metrics`、`test_substyles_stage9.py`、`docs/substyles.md`。校准是描述统计（观测包络），不是训练 / 分类器：`substyle-calibration/1` 不记录图片 / 路径 / 哈希；保存原子写入、读取严格校验；`check_substyle` 要求相同 `max_side`；结果必须区分 `pass` / `fail` / `partial` / `unknown`，缺蒙版 / 未校准不得伪装通过；`pass` 不等于审美正确或“像某位摄影师”。参考图由用户本地收集（个人研究 / 训练准备），不入库；`TrainingSample` 标签可暂用 `Feedback.tags` 的 `substyle:<id>` 或外部 manifest；要成为一等字段须单独升级 schema 并保持兼容。下一步实现 clarity / split-tone 等原语与子风格配方时，必须独立阶段、真实照片 / 失败案例验证、不得生成反射 / 雨雾 / 光源 / 遮挡、不得复制具体作品；不要用现有全局预设冒充 `clarity_asymmetry` / `night_*` 配方。修改参考 / 子风格 / 校准逻辑时同步 `docs/substyles.md`、`HANDOFF.md`、`PROGRESS.md` 与测试。
- **归一化蒙版与预览代理（第十二阶段确立）**：`MaskManager` 五类几何 / 画笔蒙版支持 `normalized=True` 的 `[0, 1]` 相对坐标（画笔 / 径向半径按短边比例），`normalized=False` 必须保持原像素坐标行为；`MaskManager.resize(mask, width, height)` 用于预览与全尺寸蒙版重采样。`ProxyPreviewSession` 只从只读 `Editor.original` 构建长边 ≤ 1024px 只读预览（不放大、不改原图）；按节点列表前缀缓存中间 float32 缓冲，节点签名必须包含 id / enabled / adjustment / 蒙版身份，保证缓存命中且与全新渲染一致；`preview_nodes` / `preview_adjustment` 绝不能写 `History` / `AuditLog`，`commit` 才通过 `Editor` 公开 API 写入一次；导出始终走 `Editor.export(..., bit_depth=8|16)` 全尺寸渲染，绝不导出预览代理。
- **本地 Web 调色台（第十二阶段确立）**：`studio/` 只使用 Python 标准库 `http.server` + 原生 HTML/CSS/JS，不引入 React / Vite / npm 或新运行时依赖；默认只绑定 `127.0.0.1`，显式 `--host 0.0.0.0` 才打印局域网提示；所有像素变更仍经 `Editor` 公开 API 与 `ContentGuard`；服务端导出只允许写到调色台导出目录（默认 `build/studio_exports`）、默认拒绝覆盖已有文件、禁止覆盖原图（`SourceOverwriteError` / 403），并拒绝 `..` 路径穿越与目录外绝对路径；A/B 2–4 候选导出必须走 `TrainingDataset.add_comparison_group` 生成带 `comparison_group_id` / `candidate_rank` 的 `TrainingSample 1.1`；不能伪造本地校准结果或把校准检查说成审美评分。
- **版本**：`ai_photography.__version__ == "0.12.1"`；后续阶段完成后应升级版本号并同步 README / 本文件 / 测试数量。
- **测试**：仍使用标准库 `unittest`，不新增测试框架依赖；当前 **366 个测试**全部通过（含第八阶段 `test_auto_masks_stage8.py` 23 个、第九阶段 `test_substyles_stage9.py` 15 个、第十阶段 `test_stage10_primitives_and_io.py` 12 个、第十一阶段 `test_stage11_substyle_driver_and_schema.py` 11 个、第十二阶段 `test_stage12_normalized_masks_and_proxy.py` 12 个、`test_stage12_studio_http.py` 12 个与 `test_stage12_beginner.py` 12 个）。运行依赖为 `numpy` + `opencv-python-headless` + `rawpy`（SQLite 用标准库 `sqlite3`；Web 调色台用标准库 `http.server`；工具层 JSON Schema 校验为自研，无 `jsonschema` / LLM SDK 依赖）。
