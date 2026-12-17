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

### 阶段状态

| 阶段 | 内容 | 状态 | 记录 |
| --- | --- | --- | --- |
| 第一阶段 | 图像 I/O、曝光/对比度/饱和度、非破坏性流水线、历史、导出、CLI、示例、测试 | 已完成并提交 | 初始提交 `317c0c6` |
| 第二阶段 | 蒙版系统（矩形 / 渐变 / 多边形 / 画笔，保存加载，`MaskProvider` 预留接口）与局部调整、白平衡（色温/色调）、高光与阴影、曲线、HSL | 已完成并提交 | 提交 `2a3e87d` |
| 第三阶段 | 基础图像分析（直方图 / 影调 / 色彩 / 质量 + `AnalysisProvider`）、非生成式氛围与光照效果（空气透视 / 薄雾 / 柔光辉光 / 黄金时刻）、统一训练样本格式与 `TrainingDataset`、算法 / 性能优化 | 已完成并提交 | 提交 `65de907` |
| 第四阶段 | 内容守卫与只追加审计（`ContentGuard` / `AuditLog`，接入 Editor 全部操作）、SQLite 工程数据库与 `ProjectManager`（项目创建 / 保存 / 加载 / 删除，完整历史 / 蒙版 / 审计 / 导出记录，完整性校验）、工程 → 训练样本导出桥 | 已完成并提交 | 提交 `c3b747f`（`feat(stage-4): add content guard, audit log, and SQLite project persistence`） |
| 第五阶段 | AI 工具调用接口：`ToolRegistry` / `AgentToolbox`、JSON Schema 参数校验、OpenAI-compatible 工具清单与 `tool_calls` 解析、结构化错误与确认门控、11 种操作参数目录与 5 种蒙版 JSON 描述、工程 / 训练记录工具、`main.py tools`、模拟工具调用示例 | 已完成并提交 | 提交 `82b077e`（`feat(stage-5): add AI tool calling interface with OpenAI-compatible tools`） |
| 后续阶段 | LLM 实际接入与 Agent 自动编排（可选）、个人审美学习（按用户安排靠后）、可选语义分析 / 蒙版 / 参数建议模型接入（只分析与建议，不生成重绘）、更多效果与保护能力 | 未开始 | 见 README 路线图 |

> **用户约定（第四阶段确认，第五阶段延续）**：后续模型训练由用户自行实施；本仓库只负责预留训练数据格式、模型接口、工程 → 训练样本导出桥与必要的文档，不实现训练脚本、训练循环或模型权重。除非用户明确要求，不要把训练流程加入本仓库。
>
> **第五阶段范围（用户确认）**：用户计划先把基础代码写好再进行训练，**审美学习靠后**；第五阶段只做 AI 工具调用接口（特别是工具调用），不包含 LLM 客户端、真实 LLM 接入、自动 Agent 编排循环、审美评分 / 偏好学习或训练代码。`AgentToolbox` 只负责模型选好工具后的校验、执行、确认门控与结果回填；未来接入 LLM 或做审美学习前，先取得用户明确要求，并保持项目"真实照片、真实后期、不生成重绘"的原则。

> 阶段完成后请更新本表（状态与提交信息/哈希）。阶段划分以 `README.md` 路线图为准。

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

# 运行全部测试（第五阶段完成后共 247 个）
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

# 查看 Git 状态与远程
git status
git remote -v
git log --oneline --decorate -5
```

## 当前代码地图（第五阶段完成时，版本 0.5.0）

```text
ai_photography/
  core/image.py         # ImageData、load_image、save_image、覆盖原图保护
  core/colorspace.py    # sRGB <-> 线性光
  core/pipeline.py      # AdjustmentNode（含可选 Mask）、Pipeline（渲染 + 蒙版混合 + 最终裁剪）；底层渲染不执行守卫
  core/history.py       # History 不可变节点快照时间线（含蒙版）；from_entries 供工程恢复
  core/editor.py        # Editor 稳定公开 API：编辑 / 蒙版 / 撤销重做 / 导出 / 守卫与审计 / restore
  adjustments/base.py   # Adjustment 抽象、参数校验、注册表、序列化、available_effects、is_registered_operation
  adjustments/exposure.py  # ExposureAdjustment、ContrastAdjustment、HighlightsShadowsAdjustment
  adjustments/color.py     # SaturationAdjustment、WhiteBalanceAdjustment
  adjustments/curves.py    # CurvesAdjustment（PCHIP -> 16385 点缓存 LUT；RGB + R/G/B 通道曲线）
  adjustments/hsl.py       # HSLAdjustment（OpenCV HLS；色相 / 饱和度 / 明度，8 个颜色范围）
  masks/base.py            # Mask 不可变权重蒙版与异常
  masks/mask_manager.py    # MaskManager、BrushStroke（创建 / 加载 / 保存 / from_provider）
  masks/providers.py       # MaskSubject、MaskProvider 协议（自动识别预留接口，无内置实现）
  analysis/histogram.py    # Histogram、亮度 / RGB 直方图（bincount 优化）
  analysis/providers.py    # AnalysisProvider 协议（分析模型预留接口，无内置实现）
  analysis/image_analyzer.py  # ImageAnalyzer、ImageAnalysis、影调 / 色彩 / 质量统计
  effects/base.py          # VisualEffect（category="effect"）与辅助校验
  effects/atmosphere.py    # AerialPerspectiveEffect、MistEffect（低分辨率缓存噪声）
  effects/lighting.py      # SoftGlowEffect（降采样大半径模糊）、GoldenHourEffect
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
  agent/catalog.py             # 11 种操作参数目录、5 种蒙版 JSON 描述与构造
  agent/editor_tools.py        # 绑定 Editor / ImageAnalyzer 的 16 个工具
  agent/project_tools.py       # 6 个工程工具 + 1 个训练样本记录工具
  agent/toolbox.py             # AgentToolbox：openai_tools / execute / handle_tool_calls
  tests/                   # unittest 测试（247 个）
examples/
  basic_adjustments.py     # 第一阶段示例
  local_adjustments.py     # 第二阶段蒙版与扩展调整示例
  stage3_workflow.py       # 第三阶段：分析 + 氛围效果 + 可选训练样本记录
  project_workflow.py      # 第四阶段：内容守卫审计 + SQLite 工程 + 可选训练样本导出
  agent_tool_workflow.py   # 第五阶段：模拟 LLM 工具调用（不接 LLM）+ 工程 / 训练样本工具
  generate_sample.py       # 程序绘制的合成演示图生成器
main.py                    # CLI：edit / demo / analyze / tools（前三个无状态；tools 只读列出 Agent 工具定义）
README.md                  # 项目说明、指标定义、性能记录、限制、路线图
CLAUDE.md                  # 本文件：长期规则与阶段状态
```

`agent/` 已在第五阶段真实实现 AI 工具调用接口（不包含 LLM 客户端、网络请求、自动编排、审美学习或训练）；`protection/`、`storage/`、`analysis/`、`effects/`、`training/` 均已真实实现。后续若加入 LLM 接入、自动 Agent 编排、审美学习或可选语义模型，必须先取得用户明确要求，并真实实现、测试、文档化后再创建对应公开 API；训练脚本 / 模型权重不在本仓库规划内（由用户自行实施）。

## 已确立的架构约定（后续阶段必须保持）

- **蒙版**是节点的一部分（`AdjustmentNode.mask: Mask | None`），与图像等宽高的 float32 只读权重图（[0,1]）；历史快照自动包含蒙版，撤销 / 重做、启停、改参数、重排都不会丢失蒙版。
- **局部渲染**：先全局执行 `operation.apply(working)`，再按 `working*(1-w) + result*w` 混合，所有节点结束后才统一裁剪；不要在调整 / 效果内部直接读写蒙版或原图。
- **蒙版来源**：`MaskManager` 负责几何 / 手动蒙版与 16 位 PNG/TIFF 读写；`MaskProvider.predict(image, subject) -> Mask` 是自动识别预留接口，当前**没有内置提供器**；未来模型只能产出蒙版 / 分析结果，不得生成式重绘。
- **新增普通调整**：冻结 dataclass + `apply` + `@register_adjustment`；**新增氛围 / 光照效果**：继承 `VisualEffect`（`category="effect"`）并注册；两者自动进入流水线、历史、蒙版局部化、序列化与训练样本，不需要改 Pipeline。
- **分析**：`ImageAnalyzer` 只读取 `ImageData`，输出不可变、可严格 JSON 序列化的 `ImageAnalysis`；`AnalysisProvider` 模型只返回 JSON 映射，结果放在报告的 `providers` 中；执行失败必须抛 `AnalysisError`。当前没有内置任何模型。
- **效果边界**：空气透视、薄雾、柔光辉光、黄金时刻均为传统非生成式像素运算，不生成或增删内容；薄雾噪声必须由 `seed` 可复现；大半径辉光使用降采样模糊优化。
- **训练预留**：`TrainingSample`（`schema_version="1.0"`）统一记录原图 / 成片 / 节点（含停用节点）/ 蒙版 / 分析快照 / 反馈 / split；`TrainingDataset` 用 JSONL + `originals/ results/ masks/` 目录记录；**不做模型训练**，不提供模型权重或训练循环。未来模型接口：`AnalysisProvider`、`MaskProvider`、`AdjustmentRecommender`（均无内置实现）。数据集改动必须保持向后兼容或显式升级 `schema_version`。工程 → 训练样本的桥接为 `ProjectManager.export_training_sample`；训练脚本 / 权重由用户自行实施。
- **内容守卫与审计（第四阶段确立）**：`Editor.add_adjustment` / `set_adjustment` 必须先调用 `ContentGuard.evaluate`；被拒时写 `allowed=False` 审计并抛 `ContentPolicyError`，不得改变节点 / 历史 / 渲染。每次成功的状态变更（添加 / 修改 / 启停 / 设置与移除蒙版 / 移动 / 删除 / 重置 / 撤销 / 重做）都要写审计；审计只追加，撤销不回退。`ContentGuard` 默认允许 `category in {adjustment, effect}` 且 `effect_family in {tone, color, atmosphere, light}` 的**已登记**操作，拒绝未登记 / 结构性 / 生成式；`Pipeline` 是底层渲染 API，不执行守卫。守卫是策略层，不做像素级结构取证；若未来加入用户授权 / 结构检测 / 防篡改审计，应扩展策略与存储，不要冒充已实现。
- **工程存储（第四阶段确立）**：结构化信息（项目元数据、完整历史快照、审计 JSON、导出记录）放 SQLite（`projects.db`，`PRAGMA user_version = 1`）；原图副本与 16 位蒙版文件放 `projects/<project_id>/`，数据库只存相对路径与摘要。一个工程绑定一张原图（尺寸 + 8 位量化像素摘要校验）。蒙版摘要必须基于 16 位量化权重（与 PNG 存储一致），否则浮点蒙版重载后校验会失败。`save_editor` 保存完整历史（含重做分支）与当前索引；`load_editor` 必须校验原图 SHA-256、像素摘要、蒙版摘要、历史 / 审计结构并用当前守卫重新检查后才能返回 `Editor.restore` 的结果。`export_project` 记录成片绝对路径 / SHA-256 / 尺寸 / 质量 / 时间，不把成片复制进工程目录；`delete_project` 不删除成片 / 训练数据文件。工程管理器不是线程安全的，审计不是防篡改账本。
- **算法优化约定**：直方图用 `np.bincount`；HSL 用 OpenCV HLS；曲线使用缓存 LUT；大半径高斯辉光先降采样；薄雾噪声源按宽高比 / seed 缓存。优化不得改变公开 API 与视觉语义，测试中不做易波动的时间断言，性能数据记录在 README。
- **Agent 工具调用（第五阶段确立）**：`agent/` 只做工具定义 / JSON Schema 校验 / `tool_calls` 解析 / 执行 / 结构化错误 / 确认门控 / 结果回填，**不调用 LLM、不发网络请求、不做自动工具选择 / 多步编排 / 审美学习 / 训练**。工具清单与 OpenAI-compatible `tools` 由 `AgentToolbox.openai_tools()` 导出；`parse_tool_calls()` 解析 OpenAI / DeepSeek `tool_calls` 与简化载荷；工具错误以 `ToolResult(ok=False, error=ToolErrorInfo)` 返回，不抛给 LLM 循环（载荷损坏在解析阶段抛 `ToolCallError`）；工具参数 / 结果必须可严格 JSON 序列化。`export_image`、`export_project`、`delete_project` 必须 `confirmed=True`（默认拒绝且不产生副作用）；`confirmed` 表示宿主已取得用户许可，工具层不做审批 UI。编辑工具必须调用 `Editor` 公开 API，因此内容守卫、审计、撤销 / 重做照常生效；`agent/` 不直接改像素、不绕过守卫。`catalog.py` 必须覆盖全部已登记操作（测试保证）；新增操作需同步补充参数 schema。工具层不是安全沙箱或防篡改边界；自定义 handler 由调用方负责；工具参数 / 错误可能含本地路径，接入远程模型前需评估。工具调用为单进程、非线程安全。`AgentToolbox` 绑定构造时的 `Editor`，加载其他工程后需用新 Editor 重建工具箱。
- **版本**：`ai_photography.__version__ == "0.5.0"`；后续阶段完成后应升级版本号并同步 README / 本文件 / 测试数量。
- **测试**：仍使用标准库 `unittest`，不新增测试框架依赖；当前 247 个测试全部通过。新增运行依赖必须有明确理由，目前仍只有 `numpy` + `opencv-python-headless`（SQLite 用标准库 `sqlite3`；工具层 JSON Schema 校验为自研，无 `jsonschema` / LLM SDK 依赖）。
