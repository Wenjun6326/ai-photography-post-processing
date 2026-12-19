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
- **当前分支 / 实验分支**：`feat/stage-10-primitives-studio`（当前工作区分支；Stage 10 原语 `ClarityEffect` / `SplitToneEffect` + 文档 / 验证与 **Stage 11 本地浏览器调色台硬化**均已在工作区完成，**均待提交 / 推送 / 合入**；Stage 10 交付不含 Studio 文件，Studio 应评审后作为 Stage 11 单独提交（建议版本 `0.11.0`），**不得描述为已发布 / 已交付**；仅本机 loopback、CPU 导出可能数秒至数十秒、预览降分辨率近似、自动蒙版启发式、无配方 / 校准 / `mono` / Agent）；`feat/stage-9-substyles`（第九阶段参考驱动的子风格、度量与校准，已合入 `main` 并推送；保留分支作为记录）；`feat/stage-8-auto-masks`（第八阶段自动蒙版与局部规划，已 fast-forward 合入 `main` 并推送；按用户要求**一次提交**，含实现 / 测试 / 文档 / 交接与进度文件）；`feat/stage-7-perceptual-soft`（第七阶段，已合入 `main`，保留历史）；`experiment/bolder-style`（第六阶段后更狠风格 / 参数 / 光照候选；其偏硬候选在用户反馈后被第七阶段柔和写实方案取代，分支仅保留实验记录，不合并 `main`）；`experiment/content-edits`（仅设计 / 原型，涉及放宽内容原则，等待用户明确确认；不合并 `main`）。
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
| **第九阶段** | 参考驱动的子风格与训练约束（用户提供 Rui Palha / Dimpy Bhalotia / Saul Leiter / Dario Bonetto / Todd Hido / Lasse Erkola / Alex Webb 等参考，强调“视觉参考库，不是参数标签源”）：9 个参考来源、7 个子风格 ID（`mono_quiet` / `mono_light_street` / `color_reflective_layers` / `clarity_asymmetry` / `night_cold_warm` / `night_cyan_orange` / `complex_color_layers`）、四类操作逻辑、`StyleProfile` 52 个可解释度量、本地参考集校准 `substyle-calibration/1`、候选检查（pass / fail / partial / unknown）、`main.py substyle`、`examples/substyle_workflow.py`、15 个新测试（总 307）、`docs/substyles.md`；**只有参考 + 度量 + 校准约束，没有执行配方 / 预设**（Stage 10 才新增原语，仍非配方）；不下载参考作品；未在真实参考集上校准 | 已完成并提交（`feat/stage-9-substyles`，合入 `main`；哈希见 `git log`） | 详见下方“第九阶段记录”；`HANDOFF.md` / `PROGRESS.md` 同步 |
| **第十阶段** | **仅原语交付（拆分决策）**：`ClarityEffect`（清晰度 / 局部微对比；大 sigma 降采样低通近似 + tanh 0.10 软限幅 + 阴影 0.20 / 高光 0.88 保护 + 柔和色域压缩；**扩展高光 `strength→0+` 连续性修复**；21 + 6 测试）与 `SplitToneEffect`（冷暖分离；OKLab 加色式、`MAX_TINT=0.12`、近黑 0.28 / 近白 0.88 保护、保留高光余量；19 + 29 测试）；导出 / Agent catalog（**18 种操作 / 10 个效果**）；`docs/primitives.md`、`docs/primitives-validation.md`；根文档同步；**子风格仍全部 `constraints_only`，无配方 / 校准 / 预设**；Stage 10 提交不含 Studio 文件；**不是超分 / 恢复失焦 / 背景虚化，不生成光源 / 夜景** | 已实现并完成文档 / 验证（**待 commit / push / 合入**）；当前工作区测试 **414 OK**（原语及前序 382 + Stage 11 Studio 功能 18 + Studio 安全 13 + 子风格文字回归 1；Studio 测试不随 Stage 10 交付） | 详见下方“第十阶段记录”；设计 / 验证材料在 `build/`（不提交）；`HANDOFF.md` / `PROGRESS.md` / `NEXT_STEPS.md` 同步 |
| **第十一阶段（新拆分，提议编号待用户确认）** | **本地浏览器调色台硬化（工作区完成、未提交 / 未交付）**：`ai_photography/studio/`（仅本机 loopback 标准库 HTTP）+ `main.py studio` + `docs/studio.md`；`/api/render` 预览降分辨率近似 / `/api/export` 完整分辨率、自动蒙版完整原图规划一次缓存并缩放蒙版、全局 / 每会话并发 429 busy、解码前文件头尺寸检查（PNG/JPEG/WebP/BMP/TIFF）+ 64MP / 16384 上限、会话不长期保存 `ImageData` + 会话 / 临时字节预算驱逐、Host 白名单 + Origin / Sec-Fetch-Site、无 CORS / OPTIONS 405 / CSP / XFO / CORP、契约字段与错误码、前端预览单飞 / 导出暂停、18 功能 + 13 安全 / 资源测试、12MP 计时、本地无头 Chrome smoke；**仅本机单用户 loopback、CPU 导出可能数秒至数十秒、预览近似、自动蒙版启发式、无配方 / 校准 / `mono` / Agent**；**不含**桌面窗口 / 多用户 / TLS / 后台导出队列 / 真实分割模型 | 已实现并完成测试 / 文档 / 性能记录（**待评审 / 单独 commit / push**；版本未 bump、仍 `0.10.0`）；建议 Stage 11 交付 `0.11.0` | 详见下方“第十一阶段记录”与 `docs/studio.md`；工作区证据 / 报告在 `build/`（不提交）；**不属于 Stage 10 交付** |
| 后续阶段（Stage 12–13 + 长期） | **Stage 12（原 Stage 11，待本地参考集）**：校准 + 稳定性报告 + `apply_substyle` / 子风格配方（只有验证通过才 `recipe_available`）；**Stage 13（原 Stage 12，按用户确认）**：交互窗口增强 + Agent 工具 + `mono` 预设；**长期**：Jetson 分割模型 / 更多场景 / 性能 / 训练衔接 / LLM（用户明确要求后）/ 内容编辑（需明确批准） | 计划中；**Stage 10 原语与 Stage 11 Studio 均在工作区完成，均待提交**；下一步默认 = 评审 / 提交 Stage 10 → 评审 / 提交 Stage 11 → 参考集到位可做 Stage 12 校准 / 配方；Stage 11 起重新编号为提议，待用户确认 | **执行计划单一来源：[NEXT_STEPS.md](NEXT_STEPS.md)**（WP0 参考集 / Stage 10 原语 / Stage 11 Studio 硬化 / Stage 12 校准配方 / Stage 13 Agent / WP4；参数建议、验收、默认决策）；`HANDOFF.md`、`PROGRESS.md` §5、README 路线图摘要；用户改优先级时先改 `NEXT_STEPS.md` |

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

> **第九阶段范围（用户参考，2026-12-18）**：用户提供 Rui Palha、Dimpy Bhalotia / Pure Street Photography、Saul Leiter（纪念页 + 官方基金会）、Dario Bonetto、Todd Hido、Lasse Erkola、Alex Webb / Rebecca Norris Webb 的账号与页面，并强调这是“**视觉参考库**”而不是“**参数标签源**”；真正需要的是从作品中提取操作逻辑（暗部过渡策略、清晰度分配方式、冷暖面积比例），判断效果在不同场景下是否稳定出现，再决定是否纳入某个子风格 ID 的训练约束。第九阶段据此只做**参考库 + 子风格 ID + 操作逻辑 + 可解释度量 + 本地参考集校准 / 候选检查**：不把摄影师名字变成预设、不下载 / 转载作品、不训练模型、不改 `TrainingSample` schema、不新增生成式或内容编辑；`clarity_asymmetry` 等当时仅有度量与约束，**没有** clarity / split-tone 效果或执行配方（Stage 10 后来单独实现了两个原语，但不等于子风格配方）；真实参考集校准结果需用户自行收集本地参考图后产生。该工作属于现行原则内的风格 / 训练前约束准备，走 `feat/stage-9-substyles` 并合入 `main`，不放进 `experiment/*`；若未来实现子风格配方，需单独阶段、真实照片与失败案例验证，不得生成反射 / 雨雾 / 光源 / 遮挡，也不得按摄影师名字命名或复制具体作品。参考图版权归原作者；仅使用本地个人研究副本，不入库 / 不转载；详细边界见 `docs/substyles.md`。

> **第十阶段范围（2026-12-19，拆分交付）**：Stage 10 的目标是补齐两个不依赖参考集、非生成式的原语：`ClarityEffect`（清晰度 / 局部微对比，支持蒙版；大半径降采样低通近似 + tanh 软限幅 + 影调 / 色域保护 + 扩展高光连续性修复）与 `SplitToneEffect`（OKLab 加色式冷暖分离，支持蒙版；不生成光源 / 夜景 / 内容）。实现过程中发现清晰度在 `>1` 扩展高光余量上 `strength→0+` 有强度无关“漂白”，已修复并加 6 个对抗测试；同时并行生成了本地浏览器调色台 MVP，但有性能 / 安全 / 契约 P0 阻塞。**交付决定（已拆分）**：Stage 10 只交付原语 + 导出 / catalog / 测试 + 原语文档 + 根文档同步（版本 `0.10.0`，待提交）；`ai_photography/studio/`、`main.py` 的 studio 接线、`test_studio_stage10.py` 留在工作区给 Stage 11，**不得描述为已交付**；子风格全部保持 `constraints_only`，没有配方 / 校准 / 预设；split-tone 默认值不变，已知色域边界（暗冷 `R=0`、暖高光降彩、单色图染色）写入 `docs/primitives.md` / `docs/primitives-validation.md`。stage 11 起编号调整（Stage 11 = Studio 硬化，原 Stage 11/12 顺延为 Stage 12/13）为提议，待用户确认。

> **第十一阶段范围（2026-12-19，工作区完成，未提交 / 未交付）**：按拆分决策，Stage 11 = 本地浏览器调色台硬化（`ai_photography/studio/`、`main.py studio`、`docs/studio.md`、`test_studio_stage10.py` 18 + `test_studio_security_stage10.py` 13 测试）。实现预览降分辨率近似 / 导出完整分辨率、自动蒙版完整原图规划一次缓存并缩放蒙版、并发 429、解码前文件头尺寸上限与解压炸弹 413、会话不长期存 `ImageData` 与会话 / 临时字节预算、Host + Origin/Sec-Fetch-Site 策略、无 CORS / OPTIONS 405 / CSP / XFO / CORP、契约字段 / 错误码、前端单飞 / 导出暂停、`meta.notes` 边界、无头 Chrome smoke、12MP 基准；**仅做本地单用户 loopback 工具**，CPU 导出可能数秒至数十秒且同步等待、预览是近似、自动蒙版是启发式（无模型 / 建筑人物不猜）、无配方 / 校准 / `mono` / Agent；未改 `ClarityEffect` / `SplitToneEffect` 行为或默认值，未 bump 版本（仍 `0.10.0`），未改 `ContentGuard` / `TrainingSample` schema / 子风格 `constraints_only`。仍待用户确认 Stage 11 起编号与实际交付范围（建议单独提交 `0.11.0`）。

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
- **保留边界**：没有生成式重绘 / 天空替换 / 物体增删 / 参考作品下载 / 内置分割模型 / LLM / 训练 / 审美学习；没有子风格配方；第九阶段当时没有 clarity 效果 / split-tone / 冷暖分区（Stage 10 后来单独实现了两个非生成式原语，但仍不等于子风格配方）；没有 Agent / UI 接入；`constraints_only` 与“未在真实参考集校准”必须保持明示。
- **后续建议**：用户本地收集 8–20 张 / 子风格的参考图 → 校准并看 p25/p75、std、布尔一致性、失败案例 → 决定哪些指标进入训练约束；Stage 10 已实现 clarity / split-tone 原语并做真实照片验证；在已校准约束下设计子风格配方；考虑把校准 / 标签接入训练与 UI；**具体执行顺序 / 参数建议 / 验收 / 默认决策见 [NEXT_STEPS.md](NEXT_STEPS.md)**（参考集未到不写配方；详见 `PROGRESS.md` 与 `docs/substyles.md`）。

### 第十阶段记录（2026-12-19，非生成式原语；拆分交付）

- **分支与状态**：`feat/stage-10-primitives-studio`；Stage 10 原语 + 文档 / 验证**已实现，尚未 commit / push / 合入**；`main` 仍停在 Stage 9 收尾（具体哈希见 `git log`）。**交付决定已拆分**：Stage 10 交付仅含原语（`ClarityEffect` + `SplitToneEffect` + 导出 / Agent catalog / 测试 + `docs/primitives.md` + `docs/primitives-validation.md` + 根文档同步），版本 `0.10.0`；`ai_photography/studio/`、`main.py` studio 接线、`test_studio_stage10.py` / `test_studio_security_stage10.py` / `docs/studio.md` 留在工作区给 Stage 11（已在工作区完成硬化，仍未提交 / 未交付），**不随 Stage 10 提交、不描述为已交付**。
- **实现**：
  - `effects/clarity.py`：`ClarityEffect(strength ∈ [0,1] 默认 0, radius ∈ [0.003,0.08] 默认 0.02)`，`VisualEffect` / `effect_family="tone"` / `type_name="clarity"`；sRGB 亮度差分高斯、`0.10·tanh(D/0.10)` 软限幅、深阴影 `<0.20` / 高光 `>0.88` 保护、近黑 `0.02–0.08` 中性加法、比例映射回 RGB、柔和色域压缩；**大 sigma（`>24px` 且短边 ≥32）用降采样 → 小图高斯 → 双线性上采样近似低通**（非规格字面全分辨率高斯，非多尺度堆叠）；**扩展高光连续性修复**：输入已有 `>1` 通道余量时不做高侧色域压缩、保留余量到流水线最终裁剪，使 `strength→0+` 连续、消除强度无关“漂白”；
  - `effects/split_tone.py`：`SplitToneEffect(strength 默认 0, shadow_hue=220, shadow_tint=0.35, highlight_hue=45, highlight_tint=0.35, balance=0)`，`effect_family="color"` / `type_name="split_tone"`；OKLab 加色式，`MAX_TINT=0.12`、近黑 `L/0.28` / 近白 `0.88–1.00` 保护、`pivot=0.58−0.16·balance`、`>1` 高光余量保留、`oklab_to_rgb` 柔和压缩；逐像素无邻域；**不生成光源 / 夜景 / 内容**；
  - 集成：`effects/__init__.py` / 根 `__init__.py` 导出；`agent/catalog.py` 新增 `clarity` / `split_tone`（操作目录 16 → **18**，`available_effects()` 8 → **10**）；旧测试计数最小同步；`__version__ = "0.10.0"`；
  - 测试：`test_clarity_stage10.py` 21 个 + `test_clarity_adversarial_stage10.py` 6 个（连续性 / B6 噪声上界 / 降采样近似误差 / 跨半径 halo）+ `test_split_tone_stage10.py` 19 个 + `test_split_tone_adversarial_stage10.py` 29 个 = 75 个新测试；当前工作区全套 **414 OK**（原语及前序 382 + Stage 11 Studio 功能 18 + Studio 安全 / 资源 13 + 子风格文字回归 1；Studio 测试不随 Stage 10 交付）；新增运行依赖无；未改 `ContentGuard` / `TrainingSample` schema / `looks/` / `auto/` / `substyles` 状态；
  - 文档：`docs/primitives.md`（API / 参数 / 默认 / 行为 / 保证 / 局限 / 蒙版 / 与 look 组合；Clarity 降采样近似与连续性修复；Split-tone S1–S4 准确口径与色域边界 / 单色染色）；`docs/primitives-validation.md`（黑白建筑 / 花照 / 合成演示图只读验证 + split-tone 跨强度）；README / CLAUDE / PROGRESS / NEXT_STEPS / `docs/substyles.md` 同步；`substyles/catalog.py` 只改过时文字、**保持 `constraints_only`**。
- **真实照片 / 合成图验证（本地 `build/`，不提交）**：
  - Clarity：黑白建筑 / 花照 / 合成图细节能量 ×1.17–1.90（s=0.3–1.0）、中调更明显；平均亮度漂移 ≤约 0.0027；max`|ΔY|` ≤0.100（tanh 上界）；halo 代理最大 over/under ≤0.100，合成阶跃 0.09803；蒙版内细节提升与全图一致、蒙版外严格不变（0）；`golden` 后花照 32.53% 像素带 `>1` 余量（合成图 0.628%）；连续性：三图 `strength=1e-6` 最大差 <5e-7、`B>0.05` 像素 0，`strength` 增大差异随强度缩放；
  - Split-tone：默认 `strength=0.6` 下合成图暗冷 `R≤0.001` 0%→14.09%、花照 `R==0` 5.80%→17.51%、暖高光彩度下降（花照 `L≥0.85` C 0.1771→0.1337）；黑白建筑平均彩度 0.0054→0.0139（1.0 时 0.0205、有色面积 22.87%），**单色图会被染色**；默认值不变，文档明确不要与黑白 / mono 预设组合；详见 `docs/primitives.md` / `docs/primitives-validation.md`。
- **保留边界**：没有生成式重绘 / 超分 / 恢复失焦 / 背景虚化 / 内容增删 / 天空替换 / 光源或夜景生成；没有子风格配方 / `recipe_available` / 自动选参 / 训练；Stage 11 Studio 硬化已在工作区完成但未提交 / 未交付（仅本机 loopback、CPU 导出可能数秒至数十秒、预览降分辨率近似、自动蒙版启发式、无配方 / 校准 / `mono` / Agent）；Stage 11 起拆分编号（Stage 11 = Studio 硬化，原 Stage 11/12 顺延为 Stage 12/13）为提议，待用户确认。
- **已知限制**：Clarity 大 sigma 用降采样近似（存在小量局部差异，非位级全分辨率高斯）、无降噪 / coring（中调噪声增益约 1+strength）、高饱和花照最终裁剪高光比例略升、无负向清晰度；Split-tone 色域内保 L、色域外 L 漂移 ≤约 0.02、暖暗部可能绿灰 / 橄榄、`balance` 压缩让位一侧峰值（−1 高光约 43% / +1 阴影约 24%）、亮高光几乎不暖（峰值 sRGB≈0.85）、默认会推高暗冷 `R=0` 并降低暖高光彩度、单色图染色、性能 4.2MP 约 1.5–2s / 12MP 约 20s 量级；真实照片验证仅 2 张真实 + 1 张合成、无夜景 / 人像 / 心理物理验证。
- **下一步**：Stage 10 提交 / 推送（另一次流程）→ **Stage 11 评审 / 单独提交**（工作区硬化已完成，建议版本 `0.11.0`）→ 用户并行准备参考集 → Stage 12（原 Stage 11）校准 / 配方 → Stage 13（原 Stage 12）Agent / 剩余 UI 增强 / `mono`；编号待用户确认。详见 `NEXT_STEPS.md` / `HANDOFF.md`。

### 第十一阶段记录（2026-12-19，本地浏览器调色台硬化；工作区完成、未提交）

- **分支与状态**：`feat/stage-10-primitives-studio`；Stage 11 硬化已实现 / 测试 / 文档 / 性能记录 / 本地无头 Chrome smoke，**尚未 commit / push**；按拆分不随 Stage 10 提交，建议单独交付 `0.11.0`；版本按本轮规则未 bump（仍 `0.10.0`）。
- **实现**：
  - `studio/image_probe.py`：只读文件头解析 PNG IHDR / JPEG SOF / WebP VP8X·VP8·VP8L / BMP / TIFF 尺寸，不解码；`engine.check_upload_dimensions` 解码前拦截 >64MP 或单边 >16384 → 413 `image_too_large`，解码后二次校验与头 / 解码尺寸一致性检查；
  - `studio/engine.py`：`/api/render` 从原图缩到长边 ≤ `preview_max_side`（默认 1200，不放大）后渲染，`result_profile` 基于预览结果并标 `result_profile_scope="preview"`；只有 `/api/export` 完整分辨率；`scale_auto_plan` 将完整原图计划蒙版按面积缩到预览，导出用完整蒙版；`auto_plan` 摘要来自完整原图计划并新增 `base` / `monochrome` / `provider`；黑白自动方案 + 显式 `split_tone` 给非阻塞 warning（不改 `SplitToneEffect` 默认值 / 行为）；严格未知顶层字段 / 重复 JSON 键 400；`exports` 参数语义（格式大小写 / quality 始终校验 / alpha）；`build_meta` 新 limits / notes / `auto_mask_provider="heuristic"`；
  - `studio/server.py`：全局渲染信号量（默认 2）+ 每会话渲染锁，非阻塞忙返回 429 `busy`（`Retry-After: 1`）；客户端断开取消钩子（在构建 Editor / render / encode / profile 之间检查）；会话不长期保存完整 `ImageData`（请求内重新解码），会话数量 32 + 临时字节预算 256 MiB（LRU 驱逐 + 目录清理）；解码前尺寸校验 + 超限请求短时排空后 413、chunked 411；Host 白名单（拒绝恶意 / 空 Host；缺失 Host 的 HTTP/1.0 按契约放行）+ 写操作 `Origin` / `Sec-Fetch-Site` 同源策略；OPTIONS 405 无 CORS；CSP / XFO / CORP / nosniff / no-referrer / no-store；错误只记类型、响应不泄漏路径 / token / traceback；静态 503 无包内路径；
  - 前端 `static/app.js` / `index.html`：预览渲染单飞（同一时刻最多 1 个 in-flight）、只保留最新待发配置、导出期间暂停渲染并补渲染、渲染中禁用导出、429 默认提示、预览近似 / 结果口径 / 原语否定句 / 黑白 + split-tone 非阻塞提示 / profile null 说明；
  - `main.py`：studio docstring 改为“自动蒙版方案摘要”、`--port 0` 自动选端口 / 范围帮助；仅 studio 相关接线改动；
  - 文档 / 测试：`docs/studio.md`（启动 / 功能 / API / 安全 / 错误码 / 性能 / 限制 / 测试）；`test_studio_stage10.py` 12 → 18、新建 `test_studio_security_stage10.py` 12（本轮终审补取消检查后 13 个）；`substyles/references.py` 与 `catalog.py` 修正过时“没有 clarity”文字（保持全部 `constraints_only`）；
  - 本地 `build/`（不提交）：12MP 基准、无头 Chrome smoke（20 项检查通过）、角色报告；本轮终审独立复测 12MP 预览 0.73–1.51 s / 导出 7.06–12.96 s（本容器 CPU；与旧开发机 58 s 全渲染 / 6 s 预览相比更快，但低功耗 / Windows 机器仍可能数十秒）。
- **边界与限制**：仅本机单用户 loopback（无 TLS / 多用户 / 公网）；CPU 导出同步等待、无后台进度 / 取消 UI；预览是降分辨率近似；自动蒙版是内置启发式（无内置分割模型，建筑 / 人物不猜）；子风格仍全部 `constraints_only`（无配方 / 真实参考集校准 / `mono` / Agent）；参考库只展示文字元数据；不联网 / 不训练 / 不调用 LLM / 不写回原图 / 不写仓库；不生成 / 重绘 / 超分 / 失焦恢复 / 夜景 / 光源。
- **本轮终审修复**：修正 `color_reflective_layers` clarity 文案残留“没有专用 clarity 效果”；`render_session` 在编码后 / `result_profile` 计算前补 `should_cancel` 检查；清理 `docs/studio.md` / `HANDOFF.md` / README 中本机专用路径并加静态回归断言；补齐 Host 首页 token 保护与子风格文字回归测试；同步根文档。
- **下一步**：先按拆分提交 Stage 10 原语（排除全部 Studio 文件；根文档同时描述了 Stage 11 工作区状态，提交 Stage 10 时需按用户分开提交的流程只暂存 Stage 10 相关段落，或经用户确认后调整）；随后评审 / 提交 Stage 11（建议 `0.11.0`）；参考集到位后 Stage 12。

## 技术约束

- Python 3.13.3 已验证；面向普通 CPU 环境，不依赖 CUDA、Jetson 或专业 GPU。
- 运行依赖保持精简：当前为 `numpy` 与 `opencv-python-headless`；测试只使用标准库 `unittest`，不把 pytest 作为必需依赖。
- 不要求用户训练大型模型；不下载或依赖大型模型权重。引入新运行依赖前必须有明确理由。
- 模块化：职责清晰，输入输出与接口明确，便于替换底层算法；不要把功能堆进一个文件。
- 关键函数必须有类型注解、中文文档说明（Args / Returns / Raises）和必要的异常处理。
- 新增调整的步骤：在 `ai_photography/adjustments/` 定义冻结 dataclass 继承 `Adjustment`，实现 `apply`（不得原地修改输入），用 `@register_adjustment` 注册，并在 `adjustments/__init__.py` 导入；参数校验失败抛 `AdjustmentError`。
- 任何调整 / 效果都不得读取或写入原始图片文件；渲染必须从原始只读 `ImageData` 开始。
- 图像约定：内部工作缓冲区为 float32、sRGB 编码 RGB、允许暂时超出 `[0, 1]` 保留高光；最终渲染裁剪到 `[0, 1]`；`ImageData` 始终只读；alpha 不参与调色。
- 新增旧功能的行为变化必须补测试，并检查对已有测试的影响。

## 常用命令

```bash
# 安装依赖
python -m pip install -r requirements.txt

# 运行全部测试（当前工作区 414 个：原语及前序 382 + Stage 11 Studio 功能 18 + Studio 安全 13 + 子风格文字回归 1；Studio 测试按拆分不随 Stage 10 交付）
python -m unittest discover -s ai_photography/tests -t . -v

# 第十阶段原语专项
python -m unittest ai_photography.tests.test_clarity_stage10 -v              # 21 个
python -m unittest ai_photography.tests.test_clarity_adversarial_stage10 -v  # 6 个
python -m unittest ai_photography.tests.test_split_tone_stage10 -v           # 19 个
python -m unittest ai_photography.tests.test_split_tone_adversarial_stage10 -v  # 29 个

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

# 第九阶段：参考库 / 子风格 / 风格度量 / 本地参考集校准 / 检查（不训练、不改图；当前无执行配方）
python main.py substyle list
python main.py substyle list --json
python main.py substyle profile 输入照片 [--mask 应更清晰区域.png] [--json]
python main.py substyle calibrate mono_quiet build/references/mono_quiet --output build/calibrations/mono_quiet.json
python main.py substyle check mono_quiet build/calibrations/mono_quiet.json 候选成片.jpg
python -m examples.substyle_workflow list

# 第十阶段原语通过 Python API / Agent add_adjustment 使用（无新增 CLI 标志；具体见 docs/primitives.md）
# 第十一阶段（工作区完成、尚未提交 / 交付）：本地浏览器调色台（仅本机 loopback；非生成式；
# CPU 导出可能数秒至数十秒；预览是降分辨率近似；自动蒙版仅启发式无模型；子风格全部
# constraints_only，无配方 / 校准 / mono / Agent；不要描述为已发布产品）
python main.py studio --port 0 --open
python -m unittest ai_photography.tests.test_studio_stage10 -v          # 18 个
python -m unittest ai_photography.tests.test_studio_security_stage10 -v # 13 个
node --check ai_photography/studio/static/app.js

# 查看 Git 状态与远程
git status
git remote -v
git log --oneline --decorate -5
```

## 当前代码地图（Stage 10 原语 + Stage 11 Studio 硬化工作区完成时，版本 0.10.0）

```text
ai_photography/
  core/image.py         # ImageData、load_image、save_image、覆盖原图保护
  core/colorspace.py    # sRGB <-> 线性光
  core/oklab.py         # OKLab / OKLCh 感知颜色空间、sRGB 往返、线性 RGB 柔和色域压缩
  core/pipeline.py      # AdjustmentNode（含可选 Mask）、Pipeline（渲染 + 蒙版混合 + 最终裁剪）；底层渲染不执行守卫
  core/history.py       # History 不可变节点快照时间线（含蒙版）；from_entries 供工程恢复
  core/editor.py        # Editor 稳定公开 API：编辑 / 蒙版 / 撤销重做 / 导出 / 守卫与审计 / restore
  adjustments/base.py   # Adjustment 抽象、参数校验、注册表、序列化、available_effects、is_registered_operation
  adjustments/exposure.py  # ExposureAdjustment、ContrastAdjustment、HighlightsShadowsAdjustment
  adjustments/color.py     # SaturationAdjustment、WhiteBalanceAdjustment
  adjustments/vibrance.py  # VibranceAdjustment：OKLab 自然饱和度、低彩多提、暖色 / 肤色保护
  adjustments/curves.py    # CurvesAdjustment（PCHIP -> 16385 点缓存 LUT；RGB + R/G/B 通道曲线）
  adjustments/hsl.py       # HSLAdjustment（OpenCV HLS；色相 / 饱和度 / 明度，8 个颜色范围）
  masks/base.py            # Mask 不可变权重蒙版与异常
  masks/mask_manager.py    # MaskManager、BrushStroke（创建 / 加载 / 保存 / from_provider）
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
  effects/clarity.py       # 第十阶段：ClarityEffect：大半径局部微对比 + tanh 软限幅 + 影调 / 色域保护（大 sigma 降采样近似；扩展高光连续性修复）
  effects/split_tone.py    # 第十阶段：SplitToneEffect：OKLab 加色式冷暖分离（近黑 / 近白保护、高光余量保留；不生成光源 / 夜景）
  looks/presets.py         # StylePreference、LookPreset、8 个预设（含 filmic 胶片柔调）与偏好校验
  looks/applier.py         # build_look_adjustments、apply_look（守卫预检 + 普通节点应用）
  looks/__init__.py
  substyles/references.py  # 第九阶段：参考库（9 个来源；账号类型 / 看什么 / 注意什么；不下载作品）
  substyles/catalog.py     # 第九阶段：7 个子风格 ID、四类操作逻辑、关键度量；全部 constraints_only
  substyles/profile.py     # 第九阶段：StyleProfile / Tone / Clarity / Color 度量（52 项，METRIC_INFO）
  substyles/calibration.py # 第九阶段：参考集校准 JSON、候选检查、pass/fail/partial/unknown、原子保存与校验
  substyles/errors.py      # SubstyleError / StyleProfileError / CalibrationError
  substyles/__init__.py
  training/schema.py       # TrainingSample / TrainingNode / Feedback 等统一数据格式（schema 1.0）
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
  agent/catalog.py             # 18 种操作参数目录（含 clarity / split_tone）、8 个风格预设目录、5 种蒙版 JSON 描述与构造
  agent/editor_tools.py        # 绑定 Editor / ImageAnalyzer 的 18 个工具（风格 / 分析 / 编辑 / 历史 / 导出）
  agent/project_tools.py       # 6 个工程工具 + 1 个训练样本记录工具
  agent/toolbox.py             # AgentToolbox：openai_tools / execute / handle_tool_calls
  studio/                  # 第十一阶段（工作区，未提交）：engine.py / server.py / image_probe.py / static/（本地调色台，仅 loopback）
  tests/                   # 当前工作区 414 个 unittest 测试（原语及前序 382 + Studio 功能 18 + Studio 安全 13 + 子风格文字回归 1）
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
  primitives.md                      # 第十阶段：ClarityEffect / SplitToneEffect 参数、算法、保证、S1–S4、边界与组合
  primitives-validation.md           # 第十阶段：真实照片 / 合成演示图指标与 split-tone 跨强度验证
  studio.md                          # 第十一阶段：本地浏览器调色台启动 / 功能 / API / 安全 / 错误码 / 性能 / 限制
  images/demo_old_vs_new.jpg         # 合成风景旧版 / 新版对照
  images/auto_masks_demo.jpg         # 合成风景自动蒙版对照
  images/auto_masks_bw_demo.jpg      # 合成黑白建筑自动蒙版对照
main.py                    # CLI：edit / demo / analyze / tools / looks / style / auto / substyle / studio（studio 为 Stage 11 工作区、未提交）
HANDOFF.md                 # 交接文档（给 Codex / Grok Bot / 后续代理；与 PROGRESS.md / NEXT_STEPS.md 同步维护）
PROGRESS.md                # 进度文档（阶段、用户反馈、待办、已知问题）
NEXT_STEPS.md              # 后续执行计划（Stage 10 原语 + Stage 11 Studio 硬化均在工作区完成待提交；Stage 12 校准/配方 → Stage 13 Agent/mono；编号提议待确认）
README.md                  # 项目说明、指标定义、性能记录、限制、路线图
CLAUDE.md                  # 本文件：长期规则与阶段状态
```

`agent/` 已在第五阶段真实实现 AI 工具调用接口（不包含 LLM 客户端、网络请求、自动编排、审美学习或训练）；`looks/` 在第六 / 七阶段真实实现确定性风格预设与偏好；`core/oklab.py`、`effects/filmic.py`、`adjustments/vibrance.py` 在第七阶段真实实现感知友好的影调 / 色彩算法；`masks/heuristic.py`、`masks/directory.py`、`auto/planner.py` 在第八阶段真实实现启发式自动蒙版、外部模型蒙版桥接与自动局部规划（`examples/auto_mask_workflow.py` / `main.py auto` / 本地 `build/console/cli_studio.py` 展示）；`effects/clarity.py`、`effects/split_tone.py` 在第十阶段真实实现两个非生成式原语（文档 `docs/primitives.md` / `docs/primitives-validation.md`）；`studio/` 在第十一阶段工作区真实实现本地浏览器调色台硬化（仅本机 loopback、非生成式、预览降分辨率近似 / 导出完整分辨率、自动蒙版启发式、无配方 / 校准 / `mono` / Agent；功能 18 + 安全 13 测试、`docs/studio.md`，尚未提交 / 交付，不属于 Stage 10 原语交付）；`protection/`、`storage/`、`analysis/`、`effects/`、`training/` 均已真实实现。后续若加入 LLM 接入、自动 Agent 编排、审美学习、正式交互窗口、真实语义分割模型或真正的内容替换能力，必须先取得用户明确要求，并真实实现、测试、文档化后再创建对应公开 API；训练脚本 / 模型权重不在本仓库规划内（由用户在 Jetson 等设备上自行实施）。`examples/style_workflow.py` 与 `main.py style` 展示第六 / 七阶段风格系统；`examples/auto_mask_workflow.py` 与 `main.py auto` 展示第八阶段自动蒙版；`examples/agent_tool_workflow.py` 仍展示不接 LLM 的工具调用模拟（Agent 尚未新增自动蒙版工具）。`examples/substyle_workflow.py` 与 `main.py substyle` 展示第九阶段参考库 / 度量 / 校准 / 检查（没有执行配方）；`substyles/` 已真实实现参考库、7 个子风格定义、52 个度量、校准 JSON 与候选检查；参考作品不下载 / 不入库；`constraints_only` 与“未在真实参考集校准”必须保持明示。`studio/` 与 `main.py studio` 只存在于当前工作区、**已按 Stage 11 硬化但尚未提交 / 交付**，不是已发布产品，也不随 Stage 10 提交。

## 已确立的架构约定（后续阶段必须保持）

- **蒙版**是节点的一部分（`AdjustmentNode.mask: Mask | None`），与图像等宽高的 float32 只读权重图（[0,1]）；历史快照自动包含蒙版，撤销 / 重做、启停、改参数、重排都不会丢失蒙版。
- **局部渲染**：先全局执行 `operation.apply(working)`，再按 `working*(1-w) + result*w` 混合，所有节点结束后才统一裁剪；不要在调整 / 效果内部直接读写蒙版或原图。
- **蒙版来源（第八阶段修订）**：`MaskManager` 负责几何 / 手动蒙版与 16 位 PNG/TIFF 读写；`MaskProvider.predict(image, subject) -> Mask` 是统一提供器协议；内置 `HeuristicMaskProvider`（无模型：天空 / 植被 / 暗部前景；黑白只用暗部前景）与 `DirectoryMaskProvider`（读取外部模型 / 手工蒙版目录）；**没有内置训练好的语义分割模型 / 权重**。提供器只能产出蒙版 / 分析结果，不得修改原图或生成式重绘；建筑 / 人物等无启发式类别必须由模型 / 外部蒙版提供，缺失则跳过（不猜）。
- **自动蒙版与局部规划（第八阶段确立）**：`AutoMaskPlanner` 只读 `ImageData`，按“单色判定 → provider 优先 / 启发式回退 → 覆盖率阈值过滤 → 全局柔和基底 + 局部节点”生成 `AutoEditPlan`；`plan.regions` 记录覆盖率与来源（`provider:*` / `heuristic:*`），`plan.steps` 是普通已登记操作 + 可选蒙版，`plan.skipped` 记录跳过原因；`--dry-run` / `describe_lines()` / `to_dict()` 可预览，`--mask-dir` 的 16 位 PNG 可直接复用为 `--provider-dir`。`apply_auto_plan` 必须先对全部步骤做 `editor.guard.evaluate` 预检（任一被拒整体 `ContentPolicyError`，不留部分节点 / 审计），通过后逐节点 `Editor.add_adjustment(..., mask=...)`，因此历史 / 撤销重做 / 审计 / 工程 / 训练样本照常生效。默认规则：彩色 `natural` 基底 + 前景托举（`shadows=+0.24`）/ 建筑保护（仅模型，`highlights=-0.28`）/ 天空色调（0.55）/ 植被增强（0.38）；黑白 `saturation(-1)` + 中性胶片柔调 + 前景托举，**不自动上色**；覆盖率 天空 4–80%、植被 2–70%、前景 3–85%、建筑 3–80%，越界不套蒙版。**不要**把自动规划改成生成式 / 内容编辑，不要绕过守卫；它不是 LLM / 审美模型，不自动选风格或学习偏好。修改规则时同步 `docs/auto-masks.md`、`test_auto_masks_stage8.py` 与真实照片对照，并保持“没有可靠区域就不套蒙版”与“建筑不猜”。
- **新增普通调整**：冻结 dataclass + `apply` + `@register_adjustment`；**新增氛围 / 光照效果**：继承 `VisualEffect`（`category="effect"`）并注册；两者自动进入流水线、历史、蒙版局部化、序列化与训练样本，不需要改 Pipeline。
- **分析**：`ImageAnalyzer` 只读取 `ImageData`，输出不可变、可严格 JSON 序列化的 `ImageAnalysis`；`AnalysisProvider` 模型只返回 JSON 映射，结果放在报告的 `providers` 中；执行失败必须抛 `AnalysisError`。当前没有内置任何模型。
- **效果边界**：空气透视、薄雾、柔光辉光、黄金时刻均为传统非生成式像素运算，不生成或增删内容；薄雾噪声必须由 `seed` 可复现；大半径辉光使用降采样模糊优化。第六阶段新增的 `SunlightEffect`（light）只是程序化光照叠加，不绘制太阳圆盘 / 纹理或实体；`SkyToneEffect`（color）只对已有天空像素压深 / 深蓝化 / 地平线暖光，**不替换云层或生成天空**，应配合天空蒙版（无蒙版会作用于整图）；`FoliageEffect`（color）只对已有黄绿 / 绿色像素做选择性增强，不增删植物。第七阶段新增的 `FilmicToneEffect`（tone）是逐像素亮度曲线 + 色度压缩，**不使用空间模糊 / 局部 tone mapping**（避免光晕），只改影调 / 色彩；`VibranceAdjustment` 是普通 color 调整，只在 OKLab 中改变彩度（保持亮度 / 色相、保护暖色），不改结构或生成内容。第十阶段 `ClarityEffect`（tone）只在 sRGB 亮度上做单尺度局部明暗重分配（大 sigma 用降采样近似低通 + tanh 0.10 软限幅 + 阴影 / 高光保护 + 柔和色域压缩；输入已有 `>1` 余量时不做高侧压缩以保留连续性）；`SplitToneEffect`（color）逐像素在 OKLab 加色式叠加阴影 / 高光色度（保留高光余量；不新增亮度 / 光源 / 内容）。两者都不得被宣传为超分 / 恢复失焦 / 背景虚化 / 光源生成 / 夜景模拟。所有效果都不得被实现成调用生成式模型或添加 / 替换内容。
- **第十阶段原语（拆分交付约定）**：`ClarityEffect` 与 `SplitToneEffect` 已实现并导出（`available_adjustments()` 18、`available_effects()` 10），默认 `ContentGuard` 允许，支持蒙版 / 历史 / 审计 / 工程 / 训练样本 / Agent catalog（`clarity` / `split_tone`）。`ClarityEffect` 默认 `strength=0, radius=0.02`，大 sigma（`>24px` 且短边 ≥32）用“降采样 → 高斯 → 双线性上采样”近似低通（不是规格字面全分辨率高斯，误差界在测试与 `docs/primitives.md`）；`strength=0` 恒等；对 `[0,1]` 输入输出仍在 `[0,1]`，输入已含 `>1` 通道余量时保留余量且不做高侧色域压缩（否则 `strength→0+` 会强度无关漂白低通道）；**不要**改回对扩展高光做与强度无关的高侧压缩；没有负向清晰度 / 超分 / 虚化 / 降噪 coring。`SplitToneEffect` 默认参数与 `MAX_TINT=0.12` 不变；在 OKLab 内保持 L、色域外由 `oklab_to_rgb` 柔和压缩（OKLab L 漂移 ≤约 0.02，默认饱和色 ≤0.007）；`balance` 移动影调分界并压缩让位一侧峰值；近白保护覆盖较宽（暖高光峰值约 sRGB 0.85，亮高光几乎不暖）；已知色域边界：默认 tint 会推高暗冷 `R=0`、降低暖高光彩度，**单色 / 黑白图会被染色**，文档明确不要与 mono / 黑白预设组合；不生成光源 / 夜景 / 内容。真实照片验证与局限见 `docs/primitives-validation.md`；修改任一原语时同步测试、`docs/primitives*.md`、README / 本文件，并保持 `strength=0` 恒等、输入只读、确定性、蒙版 / 审计 / 训练样本 / Agent catalog 链路；**不要**改默认值或加新行为而不先与用户确认。Stage 11 Studio（`ai_photography/studio/`、`main.py studio`、`test_studio_*.py`、`docs/studio.md`）不属于 Stage 10 交付，已在工作区完成硬化但未提交 / 未交付，不得描述为已发布；Stage 11 起拆分编号为提议待用户确认。
- **Stage 11 Studio 硬化（工作区约定，未提交）**：`studio/` 只监听回环地址、单用户本地工具；所有 `/api/*` 需要 `X-Studio-Token`，Host 白名单 + 写操作 `Origin` / `Sec-Fetch-Site` 同源策略，无 CORS / OPTIONS 405，CSP / XFO / CORP；上传仅 JPG/JPEG/PNG/WebP/BMP/TIFF，解码前从文件头检查尺寸（≤64MP / 单边 ≤16384）防解压炸弹，上传 ≤64 MiB、JSON ≤1 MiB；会话只在系统临时目录保存原图副本、不长期保存 `ImageData`，有会话数量 / 临时字节预算驱逐；全局 + 每会话渲染锁非阻塞忙返回 429；`/api/render` 预览降分辨率近似（默认长边 ≤1200，不放大）并基于预览算 `result_profile`（`result_profile_scope="preview"`），`/api/export` 完整分辨率；自动蒙版计划在完整原图规划一次并缓存，预览用缩小蒙版、导出用完整蒙版；前端预览单飞、只保留最新待发配置、导出期间暂停并补渲染；错误响应不泄漏路径 / token / traceback；照片不入库 / 不上传外网 / 不写回原图。**限制**：仅本机 loopback（无 TLS / 多用户 / 公网）、CPU 导出可能数秒至数十秒且同步等待、预览是近似、自动蒙版仅启发式（无内置分割模型，建筑 / 人物不猜）、子风格仍全部 `constraints_only`（无配方 / 校准 / `mono` / Agent）、参考库只展示文字元数据；不生成 / 重绘 / 超分 / 恢复失焦 / 夜景 / 光源。改动 Studio 需同步 `docs/studio.md`、`test_studio_stage10.py`、`test_studio_security_stage10.py` 与根文档；不要把 Stage 11 混入 Stage 10 提交。
- **训练预留**：`TrainingSample`（`schema_version="1.0"`）统一记录原图 / 成片 / 节点（含停用节点与第六 / 七阶段新效果，如 `filmic_tone` / `vibrance`）/ 蒙版 / 分析快照 / 反馈 / split；`TrainingDataset` 用 JSONL + `originals/ results/ masks/` 目录记录；**不做模型训练**，不提供模型权重或训练循环。模型接口现状：`AnalysisProvider`、`AdjustmentRecommender` 仍只有预留接口；`MaskProvider` 已有启发式与外部目录两条无训练权重路径，并由 `AutoMaskPlanner` 自动规划使用；**没有内置训练好的语义分割模型**。`MaskSubject` 已含 `SKY`、`PLANT`、`PERSON`、`BUILDING`、`FOREGROUND`、`BACKGROUND`、`SUBJECT`；训练好的分割器实现 `MaskProvider` 或输出外部蒙版目录后，`AutoMaskPlanner` 优先使用（缺类别回退启发式；建筑无回退），也可通过 `MaskManager.from_provider` 直接驱动 `SkyToneEffect` / `FoliageEffect` 等局部效果。自动方案节点 / 蒙版可记录为训练样本（`--dataset-dir` / `TrainingDataset.add_sample`）；自动蒙版不是 ground truth，进训练集前建议人工审阅；训练样本不单独记录 look 名称 / 偏好对象 / provider / plan 信息，需要显式标签时在 `Feedback.tags` 记录或确定训练目标后升级 schema（须保持向后兼容并升级 `schema_version`）。工程 → 训练样本桥接为 `ProjectManager.export_training_sample`；训练脚本 / 权重由用户自行实施。
- **内容守卫与审计（第四阶段确立）**：`Editor.add_adjustment` / `set_adjustment` 必须先调用 `ContentGuard.evaluate`；被拒时写 `allowed=False` 审计并抛 `ContentPolicyError`，不得改变节点 / 历史 / 渲染。每次成功的状态变更（添加 / 修改 / 启停 / 设置与移除蒙版 / 移动 / 删除 / 重置 / 撤销 / 重做）都要写审计；审计只追加，撤销不回退。`ContentGuard` 默认允许 `category in {adjustment, effect}` 且 `effect_family in {tone, color, atmosphere, light}` 的**已登记**操作，拒绝未登记 / 结构性 / 生成式；`Pipeline` 是底层渲染 API，不执行守卫。守卫是策略层，不做像素级结构取证；若未来加入用户授权 / 结构检测 / 防篡改审计，应扩展策略与存储，不要冒充已实现。
- **工程存储（第四阶段确立）**：结构化信息（项目元数据、完整历史快照、审计 JSON、导出记录）放 SQLite（`projects.db`，`PRAGMA user_version = 1`）；原图副本与 16 位蒙版文件放 `projects/<project_id>/`，数据库只存相对路径与摘要。一个工程绑定一张原图（尺寸 + 8 位量化像素摘要校验）。蒙版摘要必须基于 16 位量化权重（与 PNG 存储一致），否则浮点蒙版重载后校验会失败。`save_editor` 保存完整历史（含重做分支）与当前索引；`load_editor` 必须校验原图 SHA-256、像素摘要、蒙版摘要、历史 / 审计结构并用当前守卫重新检查后才能返回 `Editor.restore` 的结果。`export_project` 记录成片绝对路径 / SHA-256 / 尺寸 / 质量 / 时间，不把成片复制进工程目录；`delete_project` 不删除成片 / 训练数据文件。工程管理器不是线程安全的，审计不是防篡改账本。
- **算法优化约定**：直方图用 `np.bincount`；HSL 用 OpenCV HLS；曲线使用缓存 LUT；大半径高斯辉光先降采样；薄雾噪声源按宽高比 / seed 缓存。优化不得改变公开 API 与视觉语义，测试中不做易波动的时间断言，性能数据记录在 README。
- **Agent 工具调用（第五阶段确立）**：`agent/` 只做工具定义 / JSON Schema 校验 / `tool_calls` 解析 / 执行 / 结构化错误 / 确认门控 / 结果回填，**不调用 LLM、不发网络请求、不做自动工具选择 / 多步编排 / 审美学习 / 训练**。工具清单与 OpenAI-compatible `tools` 由 `AgentToolbox.openai_tools()` 导出；`parse_tool_calls()` 解析 OpenAI / DeepSeek `tool_calls` 与简化载荷；工具错误以 `ToolResult(ok=False, error=ToolErrorInfo)` 返回，不抛给 LLM 循环（载荷损坏在解析阶段抛 `ToolCallError`）；工具参数 / 结果必须可严格 JSON 序列化。`export_image`、`export_project`、`delete_project` 必须 `confirmed=True`（默认拒绝且不产生副作用）；`confirmed` 表示宿主已取得用户许可，工具层不做审批 UI。编辑工具必须调用 `Editor` 公开 API，因此内容守卫、审计、撤销 / 重做照常生效；`agent/` 不直接改像素、不绕过守卫。`catalog.py` 必须覆盖全部已登记操作（测试保证）；新增操作需同步补充参数 schema。工具层不是安全沙箱或防篡改边界；自定义 handler 由调用方负责；工具参数 / 错误可能含本地路径，接入远程模型前需评估。工具调用为单进程、非线程安全。`AgentToolbox` 绑定构造时的 `Editor`，加载其他工程后需用新 Editor 重建工具箱。
- **风格与真实感（第六阶段确立，第七阶段修订）**：`looks/` 提供 8 个确定性风格预设（`natural` / `vivid` / `rich` / `golden` / `cinematic` / `airy` / `dramatic` / `filmic`）与 6 维偏好 `StylePreference`（`saturation` / `contrast` / `warmth` / `glow` / `foliage` / `sunlight`，各 [-0.5,0.5]）；`strength` [0,1.5]；`value = clamp(base × strength + bias)`，接近 0 的节点省略。第七阶段起，预设的影调基底是 `FilmicToneEffect`（抬黑位 / 托阴影 / 高光肩部 / 柔和对比 / 高光降彩度，**逐像素、无空间模糊 / 无光晕**），色彩基底是 `VibranceAdjustment`（OKLab 自然饱和度、低彩多提、高彩克制、暖色 / 肤色保护）；`saturation` 偏好映射到自然饱和度，`contrast` 偏好映射到胶片柔调中段对比；预设**不再**使用硬对比、负阴影、全局饱和度来制造冲击。**风格必须"大胆但写实、柔和不油腻"**：保留色彩与中段层次，避免死黑 / 硬截断 / 荧光橙 / 光晕 / 过强暖光叠加；不得改变物体身份 / 结构 / 纹理，不得生成式重绘，不得凭空添加太阳实体或替换天空云层；预设本身仍是全局配方，不自动生成局部蒙版；自动局部蒙版由第八阶段 `AutoMaskPlanner` 另行提供（见“自动蒙版与局部规划”），预设不会自动选 look / 调偏好 / 评估审美。真正的天空替换 / 凭空加太阳 / 生成式内容编辑必须先取得用户明确同意并修改核心原则、守卫、审计与真实感验证；不得把它伪装成普通效果 / 预设。`build_look_adjustments` 只构造普通已登记节点；`apply_look` 必须先对全部操作做 `editor.guard.evaluate` 预检，任一被拒则整体抛 `ContentPolicyError` 且不留下部分节点 / 审计；通过后逐个 `Editor.add_adjustment`，保证历史、审计、撤销重做、工程与训练样本完整；工具 `apply_look` 走同一逻辑。“感知友好”是研究驱动的工程先验（见 `docs/research/perceptual-soft-looks.md`），不是训练出的审美模型，也不声称完整模拟人类视觉；审美学习 / 自动选 look / 自动偏好仍未实现，训练由使用者自行实施。修改预设 / 影调 / 色彩算法时，**不能靠整体加灰、去饱和或压平来伪装柔和**：需同时跟踪死黑 / 高光裁切 / 平均彩度 / 中段对比，并保留新旧对照与测试（`test_perceptual_stage7.py` 已断言无全黑 / 极暗像素、低彩多提、暖色保护、无光晕等）。
- **参考驱动的子风格与校准（第九阶段确立）**：`substyles/` 只做参考库、子风格定义、度量、参考集校准与检查；不修改图像、不调用模型 / 网络、不生成内容、不改 `Editor` / `ContentGuard` / `TrainingSample` schema；当前所有子风格仍为 `constraints_only`，**没有执行配方 / 预设 / 自动选参 / 真实参考集校准结果**（Stage 10 的 `ClarityEffect` / `SplitToneEffect` 只是可用原语，不等于子风格配方；`clarity_asymmetry` 仍需 `defined_region` 蒙版，不能用全局 clarity / split-tone 或全局预设冒充 `clarity_asymmetry` / `night_*`）。`ReferenceEntry` 必须区分 `account_type`（personal / joint / memorial / foundation / platform）、提供 `cautions`、保留来源链接；不得保存 / 下载 / 转载作品图像。`SubstyleSpec` 必须包含四类操作逻辑（`shadow_transition` / `clarity_allocation` / `warm_cool_area` / `color_layering`）、有效 `key_metrics` 与参考 ID；ID 不以摄影师名字命名；`clarity_asymmetry` 需 `defined_region` 蒙版。`StyleProfile` 的 52 个度量是**代理量**，不是审美评分；`max_side=1024` 归一化；暖 / 冷 / other / neutral 与清晰度定义是工程近似；任何新度量需同步 `METRIC_INFO`、`to_metrics`、`test_substyles_stage9.py`、`docs/substyles.md`。校准是描述统计（观测包络），不是训练 / 分类器：`substyle-calibration/1` 不记录图片 / 路径 / 哈希；保存原子写入、读取严格校验；`check_substyle` 要求相同 `max_side`；结果必须区分 `pass` / `fail` / `partial` / `unknown`，缺蒙版 / 未校准不得伪装通过；`pass` 不等于审美正确或“像某位摄影师”。参考图由用户本地收集（个人研究 / 训练准备），不入库；`TrainingSample` 标签可暂用 `Feedback.tags` 的 `substyle:<id>` 或外部 manifest；要成为一等字段须单独升级 schema 并保持兼容。下一步在已校准约束下实现子风格配方时，必须独立阶段、真实照片 / 失败案例验证、不得生成反射 / 雨雾 / 光源 / 遮挡、不得复制具体作品；不要用现有全局预设冒充 `clarity_asymmetry` / `night_*` 配方。修改参考 / 子风格 / 校准逻辑时同步 `docs/substyles.md`、`HANDOFF.md`、`PROGRESS.md` 与测试。
- **版本**：`ai_photography.__version__ == "0.10.0"`（Stage 11 工作区硬化未 bump；单独交付时建议 `0.11.0`）；后续阶段完成后应升级版本号并同步 README / 本文件 / 测试数量。
- **测试**：仍使用标准库 `unittest`，不新增测试框架依赖；当前工作区 **414 个测试**全部通过（原语及前序 **382 个** + Stage 11 Studio 功能 18 + Studio 安全 / 资源 13 + 子风格文字回归 1；Studio 测试按拆分不属于 Stage 10 交付范围；含第八阶段 `test_auto_masks_stage8.py` 23 个、第九阶段 `test_substyles_stage9.py` 16 个、`test_clarity_stage10.py` 21 个、`test_clarity_adversarial_stage10.py` 6 个、`test_split_tone_stage10.py` 19 个、`test_split_tone_adversarial_stage10.py` 29 个、`test_studio_stage10.py` 18 个、`test_studio_security_stage10.py` 13 个）。新增运行依赖必须有明确理由，目前仍只有 `numpy` + `opencv-python-headless`（SQLite 用标准库 `sqlite3`；工具层 JSON Schema 校验为自研，无 `jsonschema` / LLM SDK 依赖）。
