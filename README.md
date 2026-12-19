# AI Photography Post-Processing

> 真实照片，真实后期。

一个面向真实照片的非生成式、非破坏性 AI 摄影后期系统。它不是 AI 图片生成器：不做生成式重绘、不增删物体、不改变结构；原始图片始终只读，所有修改都是可撤销、可关闭、可重排的独立节点，并可通过蒙版限制作用范围。内容守卫在编辑入口拒绝结构性 / 生成式操作，审计日志记录每次操作的类型、参数与作用区域；工程可持久化到 SQLite 并完整恢复历史、蒙版、审计与导出记录；第五阶段提供**不接入 LLM 的 AI 工具调用接口**；第六阶段加入**大胆但仍写实的风格系统**：程序化阳光光晕、天空色调（配合天空蒙版）、植被增强，以及可调力度与个人偏好的风格预设；第七阶段根据用户反馈（“不够柔和、死黑太多、过于油腻”）与摄影 / 色彩感知调研，重做为**感知友好的柔和写实算法**：胶片柔调（抬黑位、托阴影、高光肩部、高光降彩度）+ OKLab 自然饱和度（低彩多提、高彩克制、保护暖色记忆色）+ 8 个重写预设（含新增的“胶片柔调”）；第八阶段回答“能不能根据照片自主使用蒙版”：实现**自动蒙版与局部规划**——无模型启发式（天空 / 植被 / 前景暗部）+ 可插拔模型 / 外部蒙版（`MaskProvider` / `DirectoryMaskProvider`）+ `AutoMaskPlanner` / `AutoEditPlan`，只对检测到的区域做非生成式局部调整，黑白照片保持中性黑白并只托举前景暗部；第九阶段按用户提供的摄影师 / 平台参考（Rui Palha、Dimpy Bhalotia、Saul Leiter、Dario Bonetto、Todd Hido、Lasse Erkola、Alex Webb / Rebecca Norris Webb）建立**参考驱动的子风格与训练约束层**：参考库 + 7 个操作逻辑子风格 ID + 影调 / 清晰度分配 / 冷暖面积 / 色相复杂度等 52 个可解释度量 + 本地参考集校准与候选检查；第十阶段新增两个非生成式原语 **`ClarityEffect`（清晰度 / 局部微对比）** 与 **`SplitToneEffect`（冷暖分离）**，支持蒙版并进入操作目录（18 种操作 / 10 个效果）；Stage 11 硬化**本地浏览器调色台**（工作区完成、尚未提交 / 交付）：预览降分辨率近似、导出完整分辨率、自动蒙版方案缓存一致、全局 / 每会话并发 429、文件头尺寸检查、Host + Origin/Sec-Fetch-Site 策略与安全测试。子风格仍全部 `constraints_only`，**没有执行配方 / 预设 / 真实参考集校准结果**，不下载或转载参考作品，也不训练模型；调色台仅本机 loopback、CPU 导出可能数秒至数十秒、自动蒙版为启发式（无模型 / 建筑人物不猜）、无配方 / 校准 / `mono` / Agent。

当前版本：`0.10.0`（按本轮规则未 bump；**Stage 10 原语 + Stage 11 Studio 硬化均已在工作区完成实现 / 测试 / 文档，尚未 commit / push**）：Stage 10 = `ClarityEffect`（含扩展高光连续性修复）+ `SplitToneEffect` + 导出 / Agent catalog（18 种操作 / 10 个效果）+ 75 个原语测试 + `docs/primitives.md` / `docs/primitives-validation.md`；Stage 11 = 本地浏览器调色台硬化（`ai_photography/studio/`、`main.py studio`、`docs/studio.md`、18 个功能测试 + 13 个安全 / 资源测试、12MP 基准、工作区 `build/` 无头 UI smoke）；当前工作区总测试 **414 个**（原语及前序 382 + Studio 功能 18 + Studio 安全 13 + 子风格文档文字回归 1）；`HANDOFF.md` / `PROGRESS.md` / `NEXT_STEPS.md` 同步；**后续执行计划见 [NEXT_STEPS.md](NEXT_STEPS.md)**）。**仍不做生成式重绘、不凭空添加太阳实体或替换天空云层、不接入 LLM、不做审美学习 / 模型训练；没有内置语义分割模型、仍无桌面窗口 / 已发布交互产品、子风格配方或真实参考集校准结果**；Stage 10 原语不等于子风格配方，子风格仍全部 `constraints_only`；本地浏览器调色台按拆分**不随 Stage 10 单独提交**，将在评审后作为 Stage 11 单独提交（建议版本 `0.11.0`），当前**不是已发布 / 已交付**；参考图只在本地由使用者收集，训练由使用者在 Jetson 等设备上自行实施。

---

## 1. 当前阶段真正实现了什么

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| 图片读取 | 已实现 | 8 位 / 16 位 JPG、JPEG、PNG、TIFF、BMP、WebP；支持非 ASCII 路径；灰度扩展为 RGB；透明通道保留 |
| 图片保存 / 格式转换 | 已实现 | 8 位成片输出；格式由输出后缀决定；JPEG / WebP 质量参数；自动建父目录；临时文件 + 原子替换 |
| 基础调整 | 已实现 | 曝光、对比度、高光与阴影、白平衡（色温 / 色调）、饱和度、**自然饱和度（OKLab，低彩多提 / 保护暖色）**、RGB + 通道曲线、HSL（全部颜色或 8 个色相范围） |
| 蒙版系统 | 已实现 | 矩形、线性渐变、径向渐变、多边形、画笔；高斯羽化；16 位 PNG / TIFF 保存；8 / 16 位图片加载 |
| 局部调整 | 已实现 | 调整或效果节点携带蒙版，逐像素按 `原值 × (1 - w) + 结果 × w` 混合；蒙版随节点保存、撤销、重做 |
| 图像分析（无大模型） | 已实现 | 亮度 / RGB 直方图、曝光分布、百分位、动态范围、通道裁切、亮度熵、RGB / 饱和度 / 冷暖 / 主色相、Laplacian 锐度、MAD 噪声估计 |
| 可插拔分析模型接口 | 预留接口 | `AnalysisProvider` 协议 + `ImageAnalyzer(providers=[...])` 适配；**不内置任何模型** |
| 氛围与光照效果 | 已实现 | 空气透视、薄雾、柔光辉光（可局部化）、黄金时刻、程序化阳光光晕、天空色调、植被增强、**胶片柔调（FilmicToneEffect）**、**清晰度 / 局部微对比（ClarityEffect）**、**冷暖分离（SplitToneEffect）**；全部传统非生成式运算，支持蒙版 |
| 胶片柔调（第七阶段） | 已实现 | `FilmicToneEffect`：逐像素的高光肩部 + 温和中段对比 + 阴影托举 + 黑位抬升 + 高光降彩度 + 柔和色域压缩；无空间模糊 / 无局部 tone mapping，不产生光晕；用来替代旧版硬对比 / 负阴影，消除死黑与生硬高光 |
| 自然饱和度（第七阶段） | 已实现 | `VibranceAdjustment`：在 OKLab 感知空间调整彩度；低 / 中彩度提升多、高彩度克制；保护暖色 / 肤色记忆色；保持感知亮度与色相；越界只收彩度、柔和压缩；用来替代旧版全局饱和度 |
| 清晰度 / 局部微对比（第十阶段） | 已实现 | `ClarityEffect`：sRGB 亮度上的大半径局部对比（差分高斯；大 sigma 用降采样低通近似）+ tanh 软限幅（0.10）+ 深阴影 / 高光保护 + 按亮度比例映射回 RGB + 柔和色域压缩；保留 `>1` 扩展高光余量并修复 `strength→0+` 连续性；支持蒙版；**不是超分 / 恢复失焦 / 背景虚化 / 细节生成**，只重新分配已有像素的局部明暗；详见 [docs/primitives.md](docs/primitives.md) |
| 冷暖分离（第十阶段） | 已实现 | `SplitToneEffect`：OKLab 中按亮度权重给阴影 / 高光叠加色度（默认冷阴影 220° / 暖高光 45°，`MAX_TINT=0.12`），保持感知亮度（色域外 OKLab L 漂移 ≤约 0.02）、保护近黑 / 近白、保留高光余量、逐像素无邻域；支持蒙版；**不生成光源 / 窗光 / 霓虹 / 夜景 / 内容**；已知边界：默认参数可能推高暗冷像素 R=0、降低暖高光彩度，单色图会被染色（不要与黑白预设组合）；详见 [docs/primitives.md](docs/primitives.md) |
| 程序化阳光光晕 | 已实现 | `SunlightEffect`：指定方位叠加暖色核心亮区 + 大范围光晕 + 可选光束；只是光照叠加，不绘制太阳圆盘 / 纹理、不添加实体；强度最高 1.0，可大胆但保留画面结构 |
| 天空色调 | 已实现（需蒙版） | `SkyToneEffect`：压深天空、将蓝 / 青推向深蓝并增饱和、地平线暖色辉光；**不替换云层、不生成天空**；建议配合天空蒙版（线性渐变、多边形，或未来训练好的 `MaskProvider` 天空分割模型） |
| 植被增强 | 已实现 | `FoliageEffect`：只对已有像素中的黄绿 / 绿色区域向饱满绿色牵引、增饱和、可选压深；橙 / 红 / 蓝 / 灰基本不受影响，不新增或替换植物 |
| 风格预设与个人偏好 | 已实现 | 8 个预设（自然 / 鲜明 / 浓郁 / 暖阳 / 电影 / 通透 / 戏剧 / **胶片柔调**）× 力度 [0,1.5] × 6 维偏好（饱和度 / 对比度 / 暖度 / 光晕 / 植被 / 阳光，各 [-0.5,0.5]）；偏好映射到自然饱和度 / 胶片柔调 / 白平衡 / 效果强度；全部展开为普通可撤销节点，不绕过守卫与审计 |
| 非破坏性流水线 | 已实现 | 原图只读；每次渲染从原图重算；节点可启停、修改参数、删除、重排；效果与蒙版一起进入历史 |
| 撤销 / 重做 / 恢复原图 | 已实现 | 不可变节点快照时间线（含蒙版）；撤销后新编辑丢弃重做分支 |
| 导出保护 | 已实现 | 禁止覆盖原始图片路径（`SourceOverwriteError`）；允许覆盖自己之前的导出 |
| 自动蒙版与局部规划（第八阶段） | 已实现 | `HeuristicMaskProvider`（无模型：天空 / 植被 / 前景暗部；黑白只用暗部前景）；`MaskProvider` + `DirectoryMaskProvider`（外部模型 / 手工蒙版）；`AutoMaskPlanner` 自动检测区域、按覆盖率阈值过滤，生成 `AutoEditPlan`（全局柔和基底 + 只对对应区域的局部节点）；`apply_auto_plan` 预检后写入历史 / 审计；黑白保持纯黑白；不替换天空 / 不增删内容 |
| 自动主体识别 | 启发式 + 模型接口；**无内置语义分割模型** | `MaskSubject` + `MaskProvider` 协议；`HeuristicMaskProvider` 支持天空 / 植被 / 前景；`DirectoryMaskProvider` 读取外部模型 / 手工蒙版（`sky.png` / `plant.png` / `foreground.png` / `building.png` 等）；建筑 / 人物等语义类别需用户模型；未训练模型 / 权重不在仓库 |
| 参考驱动的子风格与训练约束（第九阶段） | 已实现（参考 + 度量 + 校准；**无执行配方**） | 9 个参考来源（7 位摄影师 / 平台，含官方基金会 / 纪念页 / 联合账号 / 平台区分）；7 个子风格 ID（`mono_quiet`、`mono_light_street`、`color_reflective_layers`、`clarity_asymmetry`、`night_cold_warm`、`night_cyan_orange`、`complex_color_layers`）；每个含暗部过渡 / 清晰度分配 / 冷暖面积 / 色彩层次四类操作逻辑；`StyleProfile` 52 个可解释度量；本地参考集校准（`substyle-calibration/1` 观测包络）+ 候选检查（pass / fail / partial / unknown）；不改图、不训练、不下载作品；**全部子风格仍为 `constraints_only`，没有执行配方 / 预设 / 校准结果**（Stage 10 的 clarity / split-tone 只是原语，不等于子风格配方） |
| 内容守卫 | 已实现（策略层） | `ContentGuard` 在 Editor / ProjectManager 入口检查操作：默认允许全部已登记的非生成式调整 / 效果，拒绝未登记、结构性、生成式重绘操作；基于注册表与操作元数据，**不是像素级结构检测** |
| 只追加审计日志 | 已实现 | 每次编辑（含被拒绝尝试）记录动作、节点、类型、显示名、类别、效果类别、参数、作用区域（整图 / 蒙版摘要）、允许状态、策略与原因；随工程持久化；**不是防篡改账本** |
| SQLite 工程持久化 | 已实现 | `ProjectManager` + `ProjectDatabase`：项目创建 / 保存 / 加载 / 列表 / 删除；完整撤销重做历史、审计、原图副本、16 位蒙版文件、导出记录；加载时校验原图摘要、蒙版摘要、历史与审计结构 |
| 工程 → 训练数据桥 | 已实现（只记录） | `ProjectManager.export_training_sample` 从工程加载编辑器并写入 `TrainingDataset`；训练本身不实现 |
| AI 工具调用接口（不接 LLM） | 已实现 | `AgentToolbox` + `ToolRegistry`：18 个编辑器 / 风格 / 分析 / 历史 / 导出工具；配置可选 `ProjectManager` / `TrainingDataset` 后增加 6 个工程工具与 1 个训练样本记录工具（共 25 个）；不调用任何 LLM 或网络 |
| 工具参数校验与目录 | 已实现 | 自研无依赖 JSON Schema 子集校验器（object / array / string / number / integer / boolean / null、范围、枚举、必填、额外字段）；**18 种操作**（含 `clarity` / `split_tone`）的参数 schema / 范围 / 默认值目录、8 个风格预设目录与 5 种蒙版 JSON 描述 |
| LLM 工具协议适配 | 已实现（接口层） | `openai_tools()` 输出 OpenAI / DeepSeek 兼容 `tools`；`parse_tool_calls()` 解析 `tool_calls` 载荷；`ToolResult.to_openai_tool_message()` 回填 `role="tool"` 消息；支持单个调用 / 消息字典 / 空列表 |
| 工具错误与确认门控 | 已实现 | 结构化错误码（`tool_not_found` / `invalid_arguments` / `confirmation_required` / `content_policy_denied` / `execution_error` 等）；导出成片、导出工程、删除工程必须显式 `confirmed=True`；编辑仍经过 `ContentGuard` 与只追加审计 |
| 工具发现命令 | 已实现 | `python main.py tools 输入照片`（文本摘要）/ `--format json`（中立 schema）/ `--format openai`（OpenAI-compatible tools JSON）；只读，不调用 LLM |
| 未来模型训练预留 | 数据与接口已就绪，**不做训练** | 统一 `TrainingSample` 格式、`TrainingDataset` JSONL 记录器（原图 / 成片 / 节点（含新效果）/ 蒙版 / 分析快照 / 反馈）；`AnalysisProvider`、`MaskProvider`、`AdjustmentRecommender` 三类模型接口；训练好的天空 / 植被 / 建筑 / 前景分割模型实现 `MaskProvider` 或输出外部蒙版后，`AutoMaskPlanner` 会优先使用并自动规划局部效果；`DirectoryMaskProvider` 可零代码接入 |
| CLI / 示例 | 已实现 | `python main.py edit` / `demo` / `analyze` / `tools` / `looks` / `style` / `auto` / `substyle`，以及工作区中的 `studio`（Stage 11 硬化完成、尚未提交 / 交付；仅本机 loopback、非生成式、CPU 导出可能数秒至数十秒、预览降分辨率近似、自动蒙版启发式、无配方 / 校准 / `mono` / Agent）；示例脚本（含自动蒙版、参考库 / 风格度量 / 校准检查、工具调用模拟、风格预设与偏好、工程持久化与训练样本导出）；调研 / 验证文档见 `docs/research/perceptual-soft-looks.md`、`docs/auto-masks.md`、`docs/substyles.md`、`docs/primitives.md`、`docs/primitives-validation.md`、`docs/studio.md`；合成演示图由程序绘制，并非 AI 生成或真实照片。Stage 11 Studio 改动按拆分不随 Stage 10 交付 |
| 自动化测试 | 已实现 | 当前工作区 **414 个** `unittest` 测试（原语及前序 382 + Stage 11 Studio 功能 18 + Studio 安全 / 资源 13 + 子风格文档文字回归 1；含 23 个第八阶段测试、16 个第九阶段测试、21 clarity + 6 clarity 对抗 + 19 split-tone + 29 split-tone 对抗测试）；无 pytest / 网络 / GPU 依赖 |
| 运行依赖 | 保持精简 | 仍只有 NumPy + `opencv-python-headless`；SQLite 使用 Python 标准库 `sqlite3`，未新增运行依赖 |

### 尚未实现（规划中，**没有**用空函数或假接口冒充）

- **模型训练本身**：没有训练循环、优化器、模型权重、预训练模型或推理引擎；当前只提供训练数据结构、模型接口与“工程 → 训练样本”导出桥；训练由使用者自行完成；
- 自动人物 / 天空 / 建筑 / 植物 / 前景 / 背景 / 主体**语义分割模型本身**、深度估计、光照分析模型：第八阶段实现了无模型启发式（天空 / 植被 / 前景暗部）与外部模型蒙版桥接（`MaskProvider` / `DirectoryMaskProvider`）以及自动局部规划，但**没有内置训练好的语义分割模型或权重**；建筑 / 人物 / 精细天空仍需用户自行训练或提供模型；`AnalysisProvider` / `AdjustmentRecommender` 仍只有接口；
- **已发布的正式交互窗口（桌面 / 多用户 / 公网）**：仍没有桌面窗口或多用户 / 公网服务；当前阶段交付入口仍是 CLI / Python API / Agent 工具。工作区中的**本地浏览器调色台**（`ai_photography/studio/` 标准库 HTTP 后端 + 原生前端，`main.py studio` 接线）已完成 **Stage 11 硬化**（预览降分辨率近似、导出完整分辨率、自动蒙版方案缓存一致、全局 / 每会话并发 429、解码前文件头尺寸上限、Host / Origin / Sec-Fetch-Site 策略、18 + 13 测试、`docs/studio.md`），但**尚未 commit / push，不属于 Stage 10 交付，也不应描述为已发布 / 已交付**；已知边界：仅本机 loopback（无 TLS / 多用户 / 公网）、CPU 导出可能数秒至数十秒且同步等待、页面预览是降分辨率近似、自动蒙版仅启发式（无真实语义分割模型，建筑 / 人物不自动处理）、子风格全部 `constraints_only`（无配方 / 校准 / `mono` / Agent）。旧的本地临时命令行交互台 `build/console/cli_studio.py` 也仍未入库、不随仓库交付；
- **自动蒙版的 Agent 工具**：`AgentToolbox` 尚未新增 `preview_auto_plan` / `apply_auto_plan`；自动规划本身是确定性规则，**不是 LLM 自主 Agent**，不会自动选风格 / 调参 / 审美评分；`AgentToolbox` 仍 18 个基础 + 7 个可选工具，操作目录已 18 种（含 `clarity` / `split_tone`）、预设仍 8 个；
- **`mono` 第 9 个预设**：尚未添加；自动方案内部有中性黑白基底，临时交互台有固定 `mono` 配方，但 `looks/` 仍 8 个预设；是否固化等待用户确认；
- **子风格的执行配方 / 自动选参**：第九阶段只定义参考库、子风格 ID、操作逻辑、52 个度量、本地校准与检查，**没有**把任何子风格做成一键预设或自动方案；Stage 10 已实现 **`ClarityEffect`（清晰度 / 局部微对比）** 与 **`SplitToneEffect`（冷暖分离）** 两个非生成式原语，但 `clarity_asymmetry`、`night_cold_warm` 等仍全部保持 `constraints_only`，没有配方 / `apply_substyle` / `recipe_available`，也不能用全局原语或现有预设冒充子风格配方；
- **真实参考作品校准**：仓库不下载 / 不抓取 / 不转载 Instagram 或网站作品；只提供工具与本地验证（合成图 + 用户本地照片的度量可复现性检查；Stage 10 原语验证见 `docs/primitives-validation.md`），**没有**在真实参考集上校准出数值约束；各子风格的操作逻辑是待校准假设，`implementation_status` 均为 `constraints_only`；
- **真正的天空替换 / 云层生成、凭空添加太阳圆盘或物体、局部光斑 / 轮廓光 / 物理体积雾、基于真实深度图的空气透视**等改变原始内容或更高级的物理光照效果；当前提供的是**程序化阳光光照**（不绘制太阳实体）、**天空色调**（只作用于已有像素，需天空蒙版，不换云）与**植被增强**（只增强已有绿色），不是内容替换；第七阶段的胶片柔调 / 自然饱和度也只是影调与色彩层面；
- 像素级 / 语义级结构变化检测、基于用户身份与授权区域的权限策略、审批流、多用户隔离、防篡改审计账本（当前 `ContentGuard` 是策略层，审计可被拥有数据库写权限的人改写）；
- **LLM 接入与自动 Agent 编排**：没有 LLM 客户端、对话循环、自动工具选择、多步规划 / 重试编排或提示词模板；`AgentToolbox` 只负责“模型选好工具后”的校验、执行、确认门控与结果回填，`tool_calls` 载荷由调用方 / 测试模拟；
- **个人审美学习 / 自动风格推荐**：没有审美评分模型、偏好学习、排序学习、用户画像或自动选择 look / 参数策略；当前只有可插拔 `AnalysisProvider`、工具调用接口与**显式**的风格预设 / 偏好。第七阶段的“感知友好”是**基于文献与摄影 / 调色实践的确定性工程先验**（胶片柔调、OKLab 自然饱和度、记忆色保护、避免局部光晕等），不是训练出来的审美模型，也不声称能完全模拟人类大脑；详见 [docs/research/perceptual-soft-looks.md](docs/research/perceptual-soft-looks.md)；
- EXIF / ICC / XMP 元数据保留、RAW 解码、16 位成片导出、完整色彩管理、GPU 加速；
- 工程云同步、跨机迁移、并发写入协调、数据库加密、导出文件移动后的自动重定位。

> `agent/` 已真实实现工具调用协议与编辑器 / 风格 / 工程 / 训练记录工具；`looks/` 真实实现确定性风格预设与偏好；`core/oklab.py`、`effects/filmic.py`、`adjustments/vibrance.py` 真实实现第七阶段的感知友好影调 / 色彩算法；`masks/heuristic.py`、`masks/directory.py`、`auto/planner.py`、`examples/auto_mask_workflow.py` 与 `main.py auto` 真实实现第八阶段的启发式自动蒙版、外部模型蒙版桥接与自动局部规划（测试 23 个）；`substyles/`、`examples/substyle_workflow.py` 与 `main.py substyle` 真实实现第九阶段的参考库、子风格定义、风格度量、本地校准与检查（测试 16 个）；`effects/clarity.py` / `effects/split_tone.py` 真实实现第十阶段两个非生成式原语（测试 21 + 6 与 19 + 29 个，文档 `docs/primitives.md` / `docs/primitives-validation.md`）；`studio/` 真实实现 Stage 11 本地浏览器调色台硬化（功能 18 + 安全 / 资源 13 测试、`docs/studio.md`，工作区完成但尚未提交 / 交付；仅本机 loopback、CPU 导出可能数秒至数十秒、预览降分辨率近似、自动蒙版启发式、无配方 / 校准 / `mono` / Agent）；**当前仍没有子风格执行配方 / 预设 / 真实参考集校准结果；Stage 11 Studio 尚未 commit，不属于 Stage 10 交付，也不是已发布产品**；其中**不包含 LLM 客户端、网络请求、审美学习、训练代码或内置分割模型**。`protection/`、`storage/`、`analysis/`、`effects/`、`training/` 只包含本 README 所述、经过测试的真实能力；没有用空函数或假接口冒充未实现功能。自动蒙版只限制已有非生成式效果的作用范围，不替换天空、不增删物体、不重绘；预览 / 审计 / 训练样本均为普通 Editor 节点与蒙版。
>
> **关于“加太阳 / 改天空 / 树更绿”**：本轮按“大胆但真实、不改变原始内容”的原则实现为**程序化阳光光照**（`SunlightEffect`）、**已有天空的色调处理**（`SkyToneEffect`，建议配天空蒙版）与**已有植被的选择性绿色增强**（`FoliageEffect`）；没有生成新太阳 / 云层、没有替换天空或增删物体。若需要真正的天空替换、凭空加太阳或生成式内容编辑，必须由使用者明确同意放宽项目核心原则、调整 `ContentGuard` 并另行设计 / 训练相应模型；当前没有这样做。

---

## 2. 验证环境

本次实际检查与运行的环境：

| 项目 | 版本 / 状态 |
| --- | --- |
| 操作系统 | Windows |
| Python | 3.13.3 |
| NumPy | 2.3.3 |
| OpenCV | `opencv-python-headless` 4.13.0.92 |
| Pillow | 12.1.1（环境中已安装，但代码与测试**不依赖** Pillow） |
| pytest | 未安装；测试使用标准库 `unittest`，安装 pytest 后也可直接收集 |
| SQLite | Python 标准库 `sqlite3`（第四阶段工程存储使用，无额外依赖） |
| JSON Schema / LLM SDK | 工具层使用自研 JSON Schema 子集校验器；**不依赖** `jsonschema`、OpenAI / DeepSeek SDK 或任何 LLM 客户端，工具调用不发起网络请求 |
| 运行依赖 | 仅 `numpy`、`opencv-python-headless`（见 `requirements.txt`） |
| GPU / 专用硬件 | 不依赖，全部在普通 CPU 上运行；不强制 CUDA / GPU |
| 目标部署环境 | 普通 CPU 与 64 位 Linux（如 Jetson、树莓派）均可运行；**当前未在 Jetson / 树莓派实机验证**。依赖中 NumPy 2.3 需要 Python ≥ 3.11；建议 4GB+ 内存，Jetson / 树莓派按 CPU 推理或批量处理预期；模型训练由使用者在 Jetson 等设备上自行实施 |

安装依赖：

```bash
python -m pip install -r requirements.txt
```

---

## 3. 快速开始

以下命令均在项目根目录执行。

### 3.1 一条命令运行第三阶段演示

```bash
python main.py demo
```

会生成并处理一张**程序绘制的合成风景图**（由 NumPy 数学函数绘制，不是 AI 生成图片，也不是真实照片）：

- `examples/output/demo_synthetic_source.jpg`：合成演示原图；
- `examples/output/demo_edited.jpg`：当前成片。

`demo` 的固定流程：

1. 基础三件套：曝光 +0.35 EV、对比度 +0.12、饱和度 +0.18；
2. 第二阶段：白平衡（色温 +0.08、色调 +0.02）、高光与阴影（-0.25 / +0.18）、轻微 S 曲线、带"天空渐变"蒙版的局部 HSL（蓝色范围饱和度 +0.20、明度 -0.03）；
3. 第三阶段氛围：空气透视（0.10，地平线 0.57）、薄雾（0.16，高度 0.60，seed=7）、黄金时刻（0.30）、柔光辉光（0.20，阈值 0.65，半径 0.03）。

| 合成演示原图（程序绘制） | 第三阶段处理后的成片 |
| --- | --- |
| ![合成演示原图](examples/output/demo_synthetic_source.jpg) | ![第三阶段成片](examples/output/demo_edited.jpg) |

### 3.2 编辑你自己的照片

```bash
# 基础调整
python main.py edit path/to/your_photo.jpg path/to/your_photo_edited.jpg \
    --exposure 0.35 --contrast 0.12 --saturation 0.18

# 第二阶段扩展调整
python main.py edit path/to/your_photo.jpg path/to/your_photo_edited.jpg \
    --exposure 0.25 --contrast 0.10 --saturation 0.05 \
    --temperature 0.12 --tint 0.02 \
    --highlights -0.25 --shadows 0.18 \
    --hsl-hue 0 --hsl-saturation 0.12 --hsl-lightness -0.04 --hsl-range blue \
    --curve "0:0,0.25:0.23,0.5:0.5,0.75:0.79,1:1"

# 第三阶段：加入非生成式氛围 / 光照效果
python main.py edit path/to/your_photo.jpg path/to/your_photo_edited.jpg \
    --exposure 0.20 --contrast 0.08 --saturation 0.04 \
    --temperature 0.08 --highlights -0.20 --shadows 0.12 \
    --aerial-perspective 0.10 --mist 0.18 --golden-hour 0.25 --glow 0.20
```

选项说明：

| 选项 | 含义 |
| --- | --- |
| `--exposure` | 曝光补偿 EV |
| `--contrast` / `--saturation` | 全局对比度 / 饱和度增量，[-1, 1] |
| `--temperature` / `--tint` | 白平衡色温 / 色调，[-1, 1]；任一非零时添加"白平衡" |
| `--highlights` / `--shadows` | 高光 / 阴影增量，[-1, 1]；任一非零时添加"高光与阴影" |
| `--hsl-hue` / `--hsl-saturation` / `--hsl-lightness` / `--hsl-range` | HSL 色相旋转（度）、饱和度、明度与颜色范围 |
| `--curve "x:y,x:y,..."` | RGB 主曲线控制点；缺失端点自动补 (0,0) / (1,1) |
| `--aerial-perspective` | 空气透视强度 [0, 1]；固定 horizon=0.55、默认雾霾色 |
| `--mist` | 薄雾强度 [0, 1]；固定 seed=7、height=0.55、默认雾色 |
| `--golden-hour` | 黄金时刻氛围强度 [0, 1] |
| `--glow` | 柔光辉光强度 [0, 1]；固定 threshold=0.6、radius=0.03 |
| `--quality` | JPEG / WebP 质量 1-100，默认 95 |

注意：

- 输出后缀决定格式（例如 `.png` 即转换为 PNG）；
- 输出路径**必须与原图不同**，否则命令失败且不写任何文件；
- 命令行只暴露主曲线；R / G / B 独立通道曲线、空间蒙版局部调整、效果高级参数（雾色、辉光半径、空气透视地平线等）请使用 Python API / 示例脚本；
- 原图不会被写入或修改。

### 3.3 图像分析命令

```bash
# 中文摘要
python main.py analyze examples/output/demo_synthetic_source.jpg

# 完整 JSON（含亮度 / RGB 直方图 counts 与分析提供器结果）；可指定分箱数
python main.py analyze examples/output/demo_synthetic_source.jpg --json --bins 256
```

文本摘要示例（合成演示原图）：

```text
图像：1200 x 800，0.96 MP，宽高比 1.500，透明通道：无，来源：jpg / uint8
影调：
  平均亮度 0.3037，中位数 0.2851，标准差 0.1250，动态范围(P99-P01) 0.5863
  分位：P01 0.0706 / P05 0.1124 / P95 0.4945 / P99 0.6570
  阴影 40.67%，中间调 58.88%，高光 0.45%
  暗部通道裁切 0.00%，亮部通道裁切 0.26%，亮度熵 6.854 bit
色彩：
  RGB 均值 (0.3061, 0.2984, 0.3482)，平均饱和度 0.3561，饱和度标准差 0.1760
  冷暖平衡 -0.0644（正值偏暖 / 负值偏冷），中性色占比 2.67%，主色相 225.0°
基础质量（启发式指标，不是审美评分）：
  锐度 Laplacian 方差 0.004956，噪声 sigma 估计 0.005981
说明：以上为传统统计指标，不代表曝光一定正确，也不构成审美判断。
```

### 3.4 示例脚本

```bash
# 第一阶段：基础三件套
python -m examples.basic_adjustments examples/output/demo_synthetic_source.jpg \
    build/basic_edited.jpg --exposure 0.35 --contrast 0.12 --saturation 0.18

# 第二阶段：扩展调整 + 天空渐变蒙版局部 HSL，并保存 16 位蒙版
python -m examples.local_adjustments examples/output/demo_synthetic_source.jpg \
    build/local_edited.jpg --mask-output build/sky_mask.png

# 第三阶段：分析 + 氛围效果 + 可选训练样本记录（JSONL 数据集）
python -m examples.stage3_workflow examples/output/demo_synthetic_source.jpg \
    build/stage3_edited.jpg \
    --mist 0.18 --golden-hour 0.25 --glow 0.20 --aerial-perspective 0.08 \
    --dataset-dir build/training_demo --rating 4 --tags warm,haze \
    --notes "示例反馈" --split train

# 第四阶段：内容守卫审计 + SQLite 工程保存/加载/导出 + 可选工程 → 训练样本导出
python -m examples.project_workflow examples/output/demo_synthetic_source.jpg \
    build/project_edited.jpg \
    --store build/projects_demo --name "演示工程" \
    --dataset-dir build/training_from_project \
    --rating 4 --tags warm,glow --notes "工程导出示例" --split train

# 第五阶段：模拟 LLM 工具调用（不接真实 LLM）+ 工程 / 训练样本工具
python -m examples.agent_tool_workflow examples/output/demo_synthetic_source.jpg \
    build/agent_tool_edited.jpg \
    --store build/agent_projects --name "工具调用示例" \
    --dataset-dir build/agent_training \
    --rating 4 --tags warm,glow --notes "工具调用示例" --split train

# 第六阶段：大胆但写实的风格预设 + 个人偏好 + 天空调色（非生成式）
python -m examples.style_workflow examples/output/demo_synthetic_source.jpg \
    build/style_edited.jpg \
    --look golden --strength 1.0 \
    --saturation-bias 0.08 --contrast-bias 0.06 \
    --sky-tone 0.7 --dataset-dir build/style_training \
    --rating 4 --tags golden,sky --notes "风格示例" --split train

# 第九阶段：参考库 / 风格度量 / 本地参考集校准 / 候选检查（不训练、不改图；参考集不入库）
python -m examples.substyle_workflow list
python -m examples.substyle_workflow profile examples/output/demo_synthetic_source.jpg --json
python -m examples.substyle_workflow calibrate mono_quiet build/references/mono_quiet \
    --output build/calibrations/mono_quiet.json
python -m examples.substyle_workflow check mono_quiet build/calibrations/mono_quiet.json 候选成片.jpg
```

合成演示图可用 `python -m examples.generate_sample` 重建。

### 3.5 保存工程、重新加载与导出训练样本

第四阶段的工程管理通过 Python API 和 [examples/project_workflow.py](examples/project_workflow.py) 使用；`main.py` 的 `edit / demo / analyze / tools` 中，`edit / demo / analyze` 是无状态命令行工具，`tools` 只列出绑定到照片的 Agent 工具定义。运行示例：

```bash
python -m examples.project_workflow examples/output/demo_synthetic_source.jpg \
    build/project_edited.jpg \
    --store build/projects_demo --name "演示工程" \
    --dataset-dir build/training_from_project \
    --rating 4 --tags warm,glow --notes "工程导出示例" --split train
```

示例会：

1. 在默认非生成式内容守卫下创建编辑器，做局部 HSL / 黄金时刻 / 柔光辉光调整；
2. 创建工程，将原图副本、完整历史、蒙版与审计写入 `build/projects_demo/projects.db` 与工程目录；
3. 继续编辑、保存、导出成片，并在 SQLite 中记录导出结果；
4. 重新加载工程，验证节点、撤销 / 重做历史、审计与蒙版恢复；
5. 可选通过 `ProjectManager.export_training_sample` 将工程当前状态写入 `TrainingDataset`（只记录数据，不训练模型）。

工程目录结构：

```text
<store>/
├── projects.db                       # SQLite：工程元数据、历史快照、审计、导出记录
└── projects/<project_id>/
    ├── original.<ext>                # 原图副本（原图文件不被修改）
    └── masks/<digest>.png            # 16 位蒙版文件（按内容寻址去重）
```

工程保存的是**工程副本**：创建工程时会把原图复制 / 保存进工程目录；删除工程默认同时删除该副本与蒙版文件，但用户导出的成片和训练数据集文件不受影响。

### 3.6 AI 工具调用接口（不接 LLM）

第五阶段提供了给未来 LLM / Agent 使用的**工具调用接口**，但本仓库**不调用任何 LLM**。查看绑定到某张照片的工具清单：

```bash
# 文本摘要（工具名、类别、只读 / 需确认、用途）
python main.py tools examples/output/demo_synthetic_source.jpg

# 提供商中立的 tool schemas（含 read_only / requires_confirmation / category）
python main.py tools examples/output/demo_synthetic_source.jpg --format json

# 可直接传给 OpenAI / DeepSeek 兼容函数调用 API 的 tools 数组
python main.py tools examples/output/demo_synthetic_source.jpg --format openai
```

`tools` 命令只加载照片用于绑定编辑器，**不修改照片、不执行编辑、不调用 LLM**；它列出编辑器 / 风格 / 分析 / 历史 / 导出共 18 个工具。工程与训练工具在 Python 中为 `AgentToolbox` 配置 `ProjectManager` / `TrainingDataset` 后自动加入（共 25 个；见 4.7 与 [examples/agent_tool_workflow.py](examples/agent_tool_workflow.py)）。

模拟 LLM 工具调用的端到端示例（不接真实 LLM，`tool_calls` 载荷写死在脚本里）：

```bash
python -m examples.agent_tool_workflow examples/output/demo_synthetic_source.jpg \
    build/agent_tool_edited.jpg \
    --store build/agent_projects --name "工具调用示例" \
    --dataset-dir build/agent_training \
    --rating 4 --tags warm,glow --notes "工具调用示例" --split train
```

示例会依次演示：只读工具（状态 / 操作目录 / 分析）→ 一个故意参数非法的 `add_adjustment`（返回 `invalid_arguments`，状态不变）→ 正确的曝光 / 带天空渐变蒙版的 HSL / 黄金时刻 / 柔光辉光 → `update_adjustment` 局部更新 → 创建并保存工程 → 未确认的 `export_project` 被 `confirmation_required` 拦截 → 宿主确认后导出 → 记录训练样本。示例末尾会打印工具调用总数与成功 / 失败统计；它不训练模型，也不做审美学习。

### 3.7 风格预设、个人偏好与大胆但真实的调整

第六阶段提供两套入口：命令行 `looks` / `style`，以及 Python / Agent 工具。

```bash
# 查看风格预设（8 个）与偏好字段
python main.py looks
python main.py looks --format json

# 用「浓郁」风格 + 更高饱和 / 更高对比 + 天空调色处理照片
python main.py style 输入照片.jpg 成片.jpg \
    --look rich --strength 1.0 \
    --saturation-bias 0.12 --contrast-bias 0.08 \
    --sky-tone 0.7 --sky-horizon 0.57

# 更暖、更有阳光感的「暖阳」风格，并记录一条训练样本（只记录，不训练）
python main.py style 输入照片.jpg 成片.jpg \
    --look golden --sunlight-bias 0.1 \
    --dataset-dir build/style_training --rating 4 --tags golden,warm --split train

# 最柔和的一档：胶片柔调（抬黑位、低对比、软高光）；适合人像 / 日常 / 逆光
python main.py style 输入照片.jpg 成片.jpg --look filmic
```

也可以直接运行风格示例（内含前后分析对比与可选训练样本记录）：

```bash
python -m examples.style_workflow examples/output/demo_synthetic_source.jpg \
    build/style_edited.jpg --look golden --sky-tone 0.7 \
    --dataset-dir build/style_training --rating 4 --tags golden,sky --split train
```

- **预设（8 个）**：`natural` 自然、`vivid` 鲜明、`rich` 浓郁、`golden` 暖阳、`cinematic` 电影、`airy` 通透、`dramatic` 戏剧、`filmic` 胶片柔调。每个预设是固定参数配方，全部展开为普通节点（可撤销、可关闭、可审计、可进入训练样本）。旧版第六阶段的硬对比 / 负阴影 / 普通饱和度配方已被**胶片柔调 + 自然饱和度**取代，用于解决“死黑 / 油腻 / 不柔和”的反馈。
- **力度**：`--strength`（0–1.5）；0 不添加节点，1 标准，>1 更大胆（并经过胶片柔调的黑位 / 高光保护与自然饱和度限制，不再靠硬压暗部制造冲击）。
- **个人偏好**：`--saturation-bias`、`--contrast-bias`、`--warmth-bias`、`--glow-bias`、`--foliage-bias`、`--sunlight-bias`，各 [-0.5, 0.5]，加在预设计算结果上并裁剪到合法范围。注意语义变化：
  - `--saturation-bias` 现在驱动 **OKLab 自然饱和度**（低 / 中彩度多提、高彩度克制、暖色 / 肤色受保护），不是无差别全局饱和；
  - `--contrast-bias` 现在驱动 **胶片柔调的中段柔和对比**，不会压死黑位或硬截高光；
  - 其余仍是暖度 / 柔光 / 植被 / 阳光强度。
- **天空调色**：`--sky-tone`（0–1）用线性渐变天空蒙版限制在画面上方，做压深 / 深蓝化 / 地平线暖光；**不替换天空云层，不生成新内容**。更精确的天空 / 植被区域可来自手动蒙版或未来训练好的 `MaskProvider`。
- **太阳**：`golden` / `dramatic` 等预设包含程序化 `SunlightEffect`（暖色光晕 + 可选光束），只是光照叠加，不绘制太阳实体；新版已降低强度并放大光晕半径，让阳光更柔；可用 `sunlight-bias` 增强 / 减弱，或在 Python / 工具里单独添加并指定方位。

> 风格是“大胆但写实、柔和不油腻”的：抬黑位、托阴影、高光柔和滚降，保留色彩层次与自然饱和度，但不改变物体身份 / 结构 / 纹理，不生成式重绘，不替换天空或凭空添加太阳实体。详见 6.9 与 [调研记录](docs/research/perceptual-soft-looks.md)。

### 3.8 第七阶段：为什么更柔和了（调研与效果）

用户反馈第六阶段“不够柔和、死黑太多、画面油腻”。第七阶段基于摄影 / 调色与视觉感知调研重写了底层配方：

- **胶片柔调**：抬黑位（纯黑不落到 0）、托阴影、高光肩部柔和滚降、温和中段对比、高光渐进降彩度；**逐像素**运算，不引入局部 tone mapping 的光晕；
- **自然饱和度**：在 OKLab 中做彩度调整，低 / 中彩度多提、高彩度克制、保护暖色 / 肤色记忆色；保持感知亮度与色相；越界只收彩度；
- **预设重构**：不再使用硬对比 / 负阴影 / 普通饱和度；降低 golden / dramatic 的暖调、阳光、柔光强度；新增 `filmic` 胶片柔调；
- **实证**（花照，同一偏好 `saturation=0.12, contrast=0.10`）：亮度 < 0.02 的“死黑”像素 **13.79% → 0%**，亮度 P05 **0.012 → 0.043**，高光通道裁切 **33.99% → 30.84%**，平均 OKLab 彩度 **0.1155 → 0.1172**（色彩保留，没有洗白）；合成风景的死黑也归零。

![合成风景：原图 / 第六阶段偏硬 / 第七阶段柔和 + 天空调色](docs/images/demo_old_vs_new.jpg)

> 更完整的调研来源（Ansel Adams 分区系统、Hable / Houdini filmic toe-shoulder、自然感与记忆色研究、OKLab、vibrance、Darkroom 胶片指南、Vilmos Zsigmond 访谈、局部 tone mapping 光晕等）、算法公式、新旧指标与局限见 [docs/research/perceptual-soft-looks.md](docs/research/perceptual-soft-looks.md)。真实花照的新旧对照仅在本地 `build/comparisons/flower_old_vs_new.jpg`（用户照片不提交仓库）。

### 3.9 第八阶段：自动蒙版与局部规划

用户问“能不能根据照片，自主使用蒙版”。第八阶段同时做了两条路径，并给出可预览、
可审计的自动局部方案：

- **无模型启发式**：`HeuristicMaskProvider` 用经典 CV 估计天空（蓝 / 青 + 明亮低饱和
  + 顶部连通 + 保守纵向渐隐）、植被（黄绿 / 绿色相带）、前景 / 暗部（亮度低分位）；
  黑白照片不调用颜色启发式，只用暗部前景；
- **模型 / 外部蒙版**：训练好的分割模型实现 `MaskProvider`，或把模型输出写成
  `sky.png` / `plant.png` / `foreground.png` / `building.png` 放进目录，用
  `DirectoryMaskProvider` / `--provider-dir` 接入；自动规划优先使用模型蒙版，缺失
  类别按开关回退启发式（建筑不猜）；
- **自动规划**：`AutoMaskPlanner` 只对通过覆盖率阈值的区域生成局部节点：
  - 彩色：`natural` 柔和基底 + 前景局部托举 + 天空色调 + 植被增强（+ 模型建筑高光保护）；
  - 黑白：中和轻微色偏 + 中性黑白胶片柔调 + 前景局部托举（+ 模型建筑保护），**不自动上色**；
  - 没有可靠区域就不套蒙版；`strength=0` 只检测不应用；
- **安全 / 预览**：`--dry-run` 只打印计划；`--mask-dir` 保存 16 位 PNG 蒙版（可直接
  作为 `--provider-dir` 复用 / 替换）；`--dataset-dir` 记录含蒙版的训练样本；
  `apply_auto_plan` 先经内容守卫预检（失败不留部分节点 / 审计），再写历史 / 审计。

```bash
# 自动方案 + 保存蒙版（合成风景可直接运行）
python main.py auto examples/output/demo_synthetic_source.jpg build/auto_demo.jpg \
    --mask-dir build/auto_demo_masks

# 只看自动检测与计划、保存蒙版，不写成品
python main.py auto examples/output/demo_synthetic_source.jpg --dry-run \
    --mask-dir build/auto_demo_masks

# 复用外部模型 / 手工蒙版（缺天空 / 植被 / 前景默认回退启发式；建筑不猜）
python main.py auto 输入照片.jpg 成片.jpg --provider-dir build/model_masks

# 真实照片（本地）：黑白建筑自动方案；花照自动方案
python main.py auto build/architecture/IMG_20261030_150643_677.jpg build/auto_arch.jpg
python main.py auto build/flower/DSC09080.webp build/auto_flower.jpg
```

合成彩色风景自动蒙版对照（原图 / 自动结果 / 检测蒙版：红=天空、绿=植被、蓝=前景暗部）：

![合成风景自动蒙版对照](docs/images/auto_masks_demo.jpg)

合成黑白建筑自动蒙版对照（原图 / 自动 / 蒙版：只有前景 / 暗部，无彩色处理）：

![合成黑白建筑自动蒙版对照](docs/images/auto_masks_bw_demo.jpg)

真实照片验证（用户照片只存本地 `build/`，不提交）：

- **黑白建筑**：自动检测前景 / 暗部 40.4%，无天空 / 植被，建筑跳过；4 节点（1 个带
  蒙版）；死黑 32.35% → 0%，P05 0.0084 → 0.0784，P95 0.4947 → 0.5255，平均亮度
  0.1815 → 0.2271，最大 0.879 → 0.882（未裁切），彩度 → 0（纯黑白）。与上一版全局
  黑白柔调相比：前景 P05 更高（0.078 vs 0.043），建筑 P95 更低（0.526 vs 0.577）——
  蒙版让前景多开、建筑少提，证明是局部而非全局。对照：
  `build/auto_stage8/arch_auto_compare.jpg`；
- **花照**：植被 26.3%、前景 28.9%、天空被过滤；5 节点（2 个带蒙版）；死黑
  6.98% → 0%，平均亮度 0.3216 → 0.3636，P05 0.0101 → 0.0793，彩度 0.1111 → 0.1168；
  对照 `build/auto_stage8/flower_auto_compare.jpg`。

> 自动规划是**确定性规则**，不是 LLM / 审美模型；启发式**不是语义分割**（亮山脊可能
> 被并入天空、绿色墙面可能被当植被、暗部前景包含深色背景、建筑 / 人物无启发式）。
> 详细算法、阈值、模型接入、验证与局限见 [docs/auto-masks.md](docs/auto-masks.md)。
> 交接 / 进度 / 后续计划：[HANDOFF.md](HANDOFF.md)、[PROGRESS.md](PROGRESS.md)、[NEXT_STEPS.md](NEXT_STEPS.md)（先做哪一步、参数建议、验收与默认决策看它）。

### 3.10 第九阶段：参考驱动的子风格与训练约束

用户提供了一批可直接关注的摄影师 / 平台参考（Rui Palha、Dimpy Bhalotia、Saul
Leiter、Dario Bonetto、Todd Hido、Lasse Erkola、Alex Webb / Rebecca Norris Webb），
并强调它们是“视觉参考库”而非“参数标签源”，真正需要的是**暗部过渡策略、清晰度
分配方式、冷暖面积比例**等操作逻辑，用来判断某些效果在不同场景下是否稳定出现，
再决定是否纳入某个子风格 ID 的训练约束。

第九阶段按这个思路实现，**没有**直接做摄影师风格预设，也**没有**下载 / 转载
参考作品：

- **参考库**：9 个来源（7 位摄影师 / 平台 + Saul Leiter 纪念页与官方基金会分开，
  以及 Pure Street 平台）；区分本人运营、联合账号、纪念页、官方基金会与平台；
  记录看什么、怎么用、注意什么；
- **7 个子风格 ID**：`mono_quiet`（黑白 · 安静孤独）、`mono_light_street`（黑白 ·
  光感街头）、`color_reflective_layers`（彩色 · 层次与反射）、`clarity_asymmetry`
  （清晰度不对称）、`night_cold_warm`（夜景 · 冷暖分离）、`night_cyan_orange`
  （夜景 · 青橙低饱和）、`complex_color_layers`（彩色 · 复杂撞色与硬边分层）；
  每个包含暗部过渡 / 清晰度分配 / 冷暖面积 / 色彩层次四类操作逻辑与关键度量；
- **度量**：`StyleProfile` 提供 52 个可解释代理量：影调（百分位、死黑、暗部 /
  高光跨度、熵）、清晰度分配（细 / 粗尺度细节、明度带分布、中央 / 外围、蒙版内外
  细节比）、色彩（OKLab 彩度、冷暖面积 / 平衡、暖高光 / 冷阴影、色相熵、单色）；
- **校准与检查**：在本地参考图目录上计算描述统计（最小 / 最大 / 均值 / 标准差 /
  分位数）生成 `substyle-calibration/1` 观测包络；候选成片逐项检查，明确区分
  `pass` / `fail` / `partial` / `unknown`；缺蒙版或参考集未校准不会被伪装成通过；
- **边界**：当前所有子风格都是 `constraints_only`，**没有执行配方 / 预设 / 自动
  选参**；第九阶段本身没有新增效果；Stage 10 已另外实现可配蒙版的 `ClarityEffect`
  与 `SplitToneEffect` 两个非生成式原语（见 §3.11 与 `docs/primitives.md`），但它们
  不等于子风格配方，`clarity_asymmetry` / `night_*` 仍需蒙版、校准与真实照片验证；
  不训练模型、不改 `TrainingSample` schema、不改变 Editor / 内容守卫；参考图只由
  使用者在本地收集，校准 JSON 不记录图片路径。

```bash
# 参考库 / 子风格 ID
python main.py substyle list
python main.py substyle list --json

# 单张图的风格度量（--mask 为“应更清晰区域”的蒙版）
python main.py substyle profile 照片.jpg
python main.py substyle profile 照片.jpg --mask 应更清晰区域.png --json

# 用本地参考图目录校准（建议每个子风格 8–20 张、多场景；参考图不入库）
python main.py substyle calibrate mono_quiet build/references/mono_quiet \
    --output build/calibrations/mono_quiet.json

# 检查候选成片；退出码 0 通过 / 2 未通过 / 3 部分或未知 / 1 命令错误
python main.py substyle check mono_quiet build/calibrations/mono_quiet.json 候选成片.jpg
```

> 参考库是视觉参考，不是参数标签；操作逻辑是**待校准假设**，不是已验证的艺术
> 标准；`pass` 只表示落在参考观测包络内，不等于审美正确或“像某位摄影师”。
> 完整参考链接、操作逻辑、度量口径、校准稳定性判断、局限与下一步见
> [docs/substyles.md](docs/substyles.md)。`AgentToolbox` / 交互窗口尚未接入这些
> 工具；`looks/` 仍 8 个预设。

### 3.11 第十阶段：清晰度 / 局部微对比与冷暖分离原语

Stage 10 只交付两个不依赖参考集、不生成内容的原语（**按拆分不含 Stage 11 Studio
文件**；Stage 11 本地浏览器调色台硬化已在工作区完成，但尚未提交 / 交付，见 §3.12 与
[docs/studio.md](docs/studio.md)）：

- **`ClarityEffect`（`clarity`，清晰度 / 局部微对比，`effect_family="tone"`）**：
  `strength ∈ [0,1]` 默认 0、`radius ∈ [0.003,0.08]` 默认 0.02（短边比例）。
  在 sRGB 亮度上做单尺度大半径局部对比；大 `sigma`（`>24px` 且短边 `≥32`）用
  **降采样 → 小图高斯 → 双线性上采样**近似低通（不是规格字面的全分辨率高斯，
  误差见 `docs/primitives.md`），再经 `0.10·tanh(D/0.10)` 软限幅、深阴影 `<0.20` /
  高光 `>0.88` 影调保护、按亮度比例映射回 RGB（近黑中性加法）与柔和色域压缩。
  **扩展高光连续性修复**：输入已带 `>1` 通道余量（如 `golden` 后）时不做高侧色域
  压缩，保留余量到流水线最终裁剪，修复 `strength→0+` 的强度无关“漂白”；6 个新
  对抗测试覆盖连续性 / 噪声增益上界 / 降采样近似误差 / 跨半径 halo。支持蒙版；
  **不是超分 / 恢复失焦 / 背景虚化 / 细节生成**。
- **`SplitToneEffect`（`split_tone`，冷暖分离，`effect_family="color"`）**：
  `strength ∈ [0,1]` 默认 0、`shadow_hue=220°`、`shadow_tint=0.35`、
  `highlight_hue=45°`、`highlight_tint=0.35`、`balance ∈ [-1,1]` 默认 0；
  `MAX_TINT=0.12`。在 OKLab 中按亮度平滑权重只给 `(a,b)` 加色度；纯黑 / 纯白 /
  近黑近白保护、中间调接近中性、高光余量原样保留、逐像素无空间扩散。色域内保持
  OKLab L，超出 sRGB 时柔和压缩，最终 OKLab L 漂移最多约 0.02；暖暗部加色可能先
  降彩并呈绿灰 / 橄榄（不是直接变冷蓝）；`balance` 会压缩让位一侧峰值；近白保护
  覆盖较宽（暖高光峰值约在 sRGB 0.85，亮高光 0.93–0.99 几乎不暖）。默认设置下真实
  照片实测会推高暗冷像素 `R=0` 比例、压低暖高光彩度；**单色 / 黑白图会被染色，
  不要与 mono / 黑白预设组合**。**不生成光源 / 窗光 / 霓虹 / 夜景 / 内容**；默认值
  未改变，边界与数据见 `docs/primitives.md` 与 `docs/primitives-validation.md`。

```python
from ai_photography import ClarityEffect, Editor, MaskManager, SplitToneEffect, load_image

photo = load_image("input.jpg")
editor = Editor(photo)
mask = MaskManager.create_rectangular(photo.width, photo.height, 100, 80, 900, 700, feather=0.05)
editor.add_adjustment(ClarityEffect(strength=0.45, radius=0.02), mask=mask)
editor.add_adjustment(SplitToneEffect(strength=0.6, shadow_tint=0.35, highlight_tint=0.3))
result = editor.render()
```

> 完整参数、算法、保证、已知色域边界（默认 tint 的 `R=0` 与暖高光降彩）、S1–S4
> 文档化取舍、蒙版与 look 组合说明见 [docs/primitives.md](docs/primitives.md)；
> 黑白建筑 / 花照 / 合成演示图的只读验证与 split-tone 跨强度数据见
> [docs/primitives-validation.md](docs/primitives-validation.md)（真实照片与
> `build/` 输出不提交）。

### 3.12 第十一阶段（工作区，尚未提交）：本地浏览器调色台硬化

`ai_photography/studio/` 提供仅本机 loopback、无新依赖、原生前端的调色台：
上传本地照片 → 预设 / 6 维偏好或自动蒙版方案 → 可选 `ClarityEffect` /
`SplitToneEffect` → 查看 6 键节点摘要、自动方案摘要、前后对比与 52 项风格度量 →
导出完整分辨率成片。所有编辑经 `Editor` / `apply_look` / `apply_auto_plan`（守卫、
审计、历史、导出保护照常生效）；用户照片只在系统临时目录，不写回原图、不入库、不联网。

```bash
python main.py studio                 # 默认 127.0.0.1:8765
python main.py studio --port 0 --open # 系统分配空闲端口并打开浏览器
```

- **Stage 11 硬化内容**：`/api/render` 按 `preview_max_side`（默认 1200，不放大）降分辨率
  近似渲染并基于预览计算 `result_profile`；只有 `/api/export` 按完整分辨率渲染。自动蒙版在
  完整原图上规划一次并缓存，预览用缩小蒙版、导出用完整蒙版，节点顺序 / 数量 / 摘要一致。
  全局渲染并发上限 + 每会话非阻塞 429 `busy`；解码前文件头尺寸检查（PNG / JPEG / WebP /
  BMP / TIFF，上限 64MP / 单边 16384）防解压炸弹；会话不长期保存完整 `ImageData`，有会话
  数量与临时字节预算驱逐；Host 白名单 + 写操作 Origin / Sec-Fetch-Site 同源策略、无 CORS、
  OPTIONS 405、CSP / XFO / CORP；前端预览单飞、只保留最新待发配置、导出期间暂停并补渲染；
  `docs/studio.md`、18 个功能测试与 13 个安全 / 资源测试、12MP 基准与本地无头 Chrome smoke。
- **诚实限制**：**仅本机单用户 loopback**（无 TLS / 多用户 / 公网）；**CPU 完整分辨率导出可能
  耗时数秒至数十秒**且是同步等待，没有后台任务 / 进度 / 取消 UI（断开连接只在重操作间尽早
  停止）；**页面预览是降分辨率近似**（不是完整结果）；**自动蒙版是内置启发式**（无内置语义
  分割模型，建筑 / 人物等语义区域不自动处理并给 warning）；**子风格全部 `constraints_only`，
  没有配方 / 真实参考集校准 / `mono` 预设 / Agent 工具**；参考库只展示文字元数据；不是桌面
  窗口，也不是已发布产品。完整说明见 [docs/studio.md](docs/studio.md)。

### 3.13 运行测试

```bash
python -m unittest discover -s ai_photography/tests -t . -v
```

当前工作区验证结果：**414 个测试全部通过**（原语及前序 382 个：21 clarity +
6 clarity 对抗 + 19 split-tone + 29 split-tone 对抗 + 既有 307；另有 Stage 11 Studio
功能 18 + 安全 / 资源 13 + 子风格文档文字回归 1，**按拆分不在 Stage 10 交付范围**）。
测试只依赖标准库 `unittest` 与运行依赖，不需要 pytest、网络或 GPU。

---

## 4. Python API 示例

### 4.1 基础 / 第二阶段：调整与蒙版局部编辑

```python
from ai_photography import (
    CurvesAdjustment,
    Editor,
    HighlightsShadowsAdjustment,
    HSLAdjustment,
    MaskManager,
    WhiteBalanceAdjustment,
    load_image,
)

photo = load_image("input.jpg")      # 原图只读
editor = Editor(photo)

editor.add_adjustment(WhiteBalanceAdjustment(temperature=0.12, tint=0.02))
editor.add_adjustment(HighlightsShadowsAdjustment(highlights=-0.25, shadows=0.18))
editor.add_adjustment(
    CurvesAdjustment(
        master=((0.0, 0.0), (0.25, 0.23), (0.5, 0.5), (0.75, 0.79), (1.0, 1.0)),
        red=((0.0, 0.0), (0.5, 0.48), (1.0, 1.0)),
    )
)

# start 权重 0 → end 权重 1；这里让画面顶部权重 1、地平线附近权重 0
horizon = int(photo.height * 0.57)
sky_mask = MaskManager.create_linear_gradient(
    photo.width,
    photo.height,
    start=(photo.width // 2, horizon),
    end=(photo.width // 2, 0),
    name="天空渐变",
)
hsl_node = editor.add_adjustment(
    HSLAdjustment(saturation=0.20, lightness=-0.03, color_range="blue"),
    mask=sky_mask,
)

# 保存 / 加载 / 替换 / 移除蒙版（全部可撤销）
MaskManager.save(sky_mask, "sky_mask.png")
loaded_mask = MaskManager.load("sky_mask.png")
editor.set_mask(hsl_node, loaded_mask)
editor.clear_mask(hsl_node)
editor.undo()
```

### 4.2 第三阶段：图像分析

```python
from ai_photography import AnalysisProvider, ImageAnalyzer, analyze_image, load_image

photo = load_image("input.jpg")

# 默认内置分析器（无大模型）
report = analyze_image(photo)
print(report.tone.mean_luminance, report.tone.highlights_fraction)
print(report.color.mean_saturation, report.color.dominant_hue_degrees)
print(report.quality.sharpness_laplacian_variance)

payload = report.to_dict()          # 普通 dict，可直接 JSON 序列化
text = report.to_json(indent=2)     # 严格 JSON 字符串（不允许 NaN）
hist = report.histograms.luminance  # 直方图对象；include_histograms=False 时为 None
print(hist.counts[0], hist.frequencies()[-1])


# 未来训练的模型 / 规则模块：实现 AnalysisProvider 接口后注入
class MyAestheticModel:             # 仅示意接口；仓库没有训练好的模型
    name = "my-local-aesthetic-v1"

    def analyze(self, image):
        return {"aesthetic_score": 0.0, "scene": "unknown"}


analyzer = ImageAnalyzer([MyAestheticModel()], histogram_bins=256)
report_with_model = analyzer.analyze(photo)
print(report_with_model.provider_results[0].provider)
print(report_with_model.to_dict()["providers"])
```

### 4.3 第三阶段：氛围与光照效果

```python
from ai_photography import (
    AerialPerspectiveEffect,
    GoldenHourEffect,
    MaskManager,
    MistEffect,
    SoftGlowEffect,
)

# 空气透视：画面上方 / 地平线附近权重高，底部近景基本不变
editor.add_adjustment(AerialPerspectiveEffect(amount=0.10, horizon=0.57))

# 薄雾：height 是雾气最浓处的归一化纵向位置；seed 决定程序噪声，可复现
mist_node = editor.add_adjustment(MistEffect(intensity=0.18, height=0.60, seed=7))

# 黄金时刻：暖色白平衡 + 暖阴影 + 轻微增饱和 + 暖色高光扩散
editor.add_adjustment(GoldenHourEffect(strength=0.25))

# 柔光辉光：阈值 / 半径 / 强度可调，并可用蒙版限制为"局部辉光"
glow_mask = MaskManager.create_radial_gradient(
    photo.width, photo.height, center=(photo.width * 0.7, photo.height * 0.35),
    radius=min(photo.width, photo.height) * 0.3, name="太阳附近",
)
glow_node = editor.add_adjustment(
    SoftGlowEffect(strength=0.28, threshold=0.60, radius=0.03),
    mask=glow_mask,
)

editor.set_enabled(mist_node, False)   # 关闭单个效果，蒙版 / 参数仍保留
editor.undo()                          # 撤销关闭
editor.export("output.jpg", quality=95)
```

所有效果都继承 `VisualEffect`（`category == "effect"`），可序列化、可被 `Editor` 添加 / 启停 / 改参 / 重排 / 应用蒙版，并自动进入历史和训练样本。

### 4.4 未来模型训练：数据记录与接口预留（当前不训练）

```python
from ai_photography import Feedback, TrainingDataset, load_image

# 沿用上面的 editor（已经添加了调整 / 效果 / 蒙版）
dataset = TrainingDataset("build/training_demo")   # 目录不存在会自动创建

sample = dataset.add_sample(
    editor,
    feedback=Feedback(rating=4, tags=("warm", "haze"), notes="整体氛围满意，高光稍强"),
    split="train",                                  # unspecified / train / validation / test
    # sample_id="my-sample-001",                    # 可选；默认自动生成 16 位十六进制 id
    # analysis=report,                              # 可选；默认用数据集配置的分析器分析原图
)
print(sample.sample_id, sample.source.path, sample.result.path)
print([node.type for node in sample.nodes])
print([mask.path for mask in sample.masks])

for loaded_sample in dataset.iter_samples():
    print(loaded_sample.sample_id, loaded_sample.feedback.rating)
```

`build/training_demo/` 的结构：

```text
build/training_demo/
├── samples.jsonl                  # 每行一个 TrainingSample（schema_version = "1.0"）
├── originals/<sample_id>.<ext>    # 原图：存在源文件时按原始字节复制，否则保存为 PNG
├── results/<sample_id>.png        # 当前编辑渲染的成片（无损 PNG）
└── masks/<sample_id>__00.png      # 编辑中用到的蒙版（16 位灰度 PNG；同内容去重）
```

训练脚本可以读取 `samples.jsonl`，把原图 / 成片路径解析到数据集根目录，从 `nodes` 取得调整类型与参数（如曝光 EV、曲线控制点、效果强度）作为监督或条件，从 `masks` 取得分割 / 局部编辑监督，从 `feedback` 取得评分、标签、备注，从 `analysis` 取得原图统计与已接入模型的输出。**本仓库目前不包含读取后训练模型的代码。** 第四阶段起也可以从已保存的工程直接导出训练样本，见 4.6；完整工程（含全部撤销 / 重做历史与审计）保存在 SQLite 工程库中，训练样本记录的是当前状态。

### 4.5 第四阶段：内容守卫与审计日志

```python
from ai_photography import (
    ContentGuard,
    ContentPolicyError,
    Editor,
    GoldenHourEffect,
    SaturationAdjustment,
    load_image,
)

photo = load_image("input.jpg")

# 自定义策略：只允许明暗（tone）与色彩（color）类操作，不允许氛围 / 光照效果
guard = ContentGuard(allowed_effect_families=("tone", "color"))
editor = Editor(photo, guard=guard)

editor.add_adjustment(SaturationAdjustment(0.15))       # color：允许，写入审计
try:
    editor.add_adjustment(GoldenHourEffect(0.2))        # light：被拒绝
except ContentPolicyError as exc:
    print(exc.decision.to_dict())
    # {'allowed': False, 'reason': "...效果类别 'light' 不在允许的策略范围内...", 'policy': 'non-generative-photo-editing'}

for entry in editor.audit_entries:
    print(
        entry.sequence,
        entry.action,            # add_adjustment / set_mask / undo / ...
        entry.allowed,           # 被拒绝的尝试也会记录，allowed=False
        entry.operation_type,    # exposure / hsl / mist / ...
        entry.category,          # adjustment 或 effect
        entry.effect_family,     # tone / color / atmosphere / light
        entry.params,            # 当时的参数（JSON 对象）
        entry.region,            # full_image 或蒙版摘要
    )
```

- 默认 `ContentGuard()` 允许全部 8 个已登记调整 + 8 个已登记效果（含程序化阳光、天空色调、植被增强、胶片柔调与自然饱和度）；拒绝未登记操作、结构性 / 几何 / 物体增删类操作，以及生成式重绘 / 内容生成类操作（即使它们伪装成 `Adjustment` 子类，只要未通过注册表登记或声明了对应效果类别 / 标志）。
- 守卫在 `Editor` 入口执行（`add_adjustment` / `set_adjustment`）并在 `ProjectManager` 创建、保存、加载工程时重新校验历史；直接调用底层 `Pipeline` 属于渲染 API，不经过内容守卫，不应作为对外编辑入口。
- 被拒绝的尝试不会改变节点、历史或渲染结果，但会生成 `allowed=False` 的审计记录；审计只追加，撤销 / 重做不会删除它。审计也会随工程写入 SQLite，并在加载时恢复。
- 当前守卫是**策略层**（注册表 + 操作元数据），不是像素级结构取证；不做用户身份、审批流、区域授权数据库。详见 6.6 与限制说明。

### 4.6 第四阶段：SQLite 工程持久化与训练样本导出

```python
from ai_photography import (
    ContentGuard,
    Editor,
    ExposureAdjustment,
    Feedback,
    GoldenHourEffect,
    MaskManager,
    ProjectManager,
    TrainingDataset,
    load_image,
)

photo = load_image("input.jpg")
editor = Editor(photo, guard=ContentGuard())
editor.add_adjustment(ExposureAdjustment(0.25))

sun_mask = MaskManager.create_radial_gradient(
    photo.width,
    photo.height,
    center=(photo.width * 0.70, photo.height * 0.35),
    radius=min(photo.width, photo.height) * 0.35,
    name="太阳附近",
)
editor.add_adjustment(GoldenHourEffect(0.2), mask=sun_mask)

with ProjectManager("projects_store") as manager:
    project = manager.create_project("第一张成片", editor)

    # 继续编辑，保存并导出成片；导出路径 / SHA-256 / 尺寸 / 质量写入 SQLite
    editor.add_adjustment(GoldenHourEffect(0.1))
    manager.save_editor(project.id, editor)
    export = manager.export_project(project.id, editor, "output.jpg", quality=95)

    # 从 SQLite + 工程目录恢复：节点、完整撤销/重做历史、审计、蒙版
    loaded = manager.load_editor(project.id)
    print(project.id, export.sha256)
    print(len(loaded.nodes), len(loaded.history_entries), loaded.history_index)
    print(len(loaded.audit_entries), [item.output_path for item in manager.list_exports(project.id)])

    # 预留的“工程 → 训练样本”桥接：只记录数据，不训练模型
    dataset = TrainingDataset("build/training_from_projects")
    sample = manager.export_training_sample(
        project.id,
        dataset,
        feedback=Feedback(rating=4, tags=("warm", "glow"), notes="工程导出示例"),
        split="train",
    )
    print(sample.sample_id, sample.source.path, sample.result.path)
```

- `ProjectManager(root)` 在 `root/projects.db` 创建 SQLite 数据库，在 `root/projects/<project_id>/` 保存原图副本（`original.<ext>`）与内容寻址蒙版（`masks/<digest>.png`）；完整历史、审计、导出记录在 SQLite 中。
- 一个工程绑定一张原图：创建时把原图复制 / 保存进工程目录，之后 `save_editor` / `export_project` 校验编辑器原图与工程记录是否一致；加载时校验原图文件 SHA-256、8 位量化像素摘要、尺寸与蒙版内容摘要。
- `export_project` 默认先保存当前状态再导出并记录；若目标路径是原图（源文件或工程原图副本），会被 `SourceOverwriteError` 拒绝且不新增导出记录。
- 完整工程历史与审计保存在工程库；`export_training_sample` 只把工程当前状态的节点 / 蒙版 / 原图 / 成片与反馈写入 `TrainingDataset`。若训练需要全过程轨迹，可读取工程库或在后续版本扩展训练样本 schema（当前 `schema_version="1.0"`）。
- `ProjectManager` 不是线程安全的，也不提供多用户 / 防篡改保证；`delete_project` 是破坏性操作。详见 6.7 与限制说明。

### 4.7 第五阶段：Agent 工具调用接口（不调用 LLM）

`AgentToolbox` 把一个 `Editor`（可选 `ProjectManager`、`TrainingDataset`、`ImageAnalyzer`）包装成工具集：既导出 OpenAI / DeepSeek 兼容的工具清单，也解析并执行模型返回的 `tool_calls`。下例中的 `llm_tool_calls` 是模拟的模型响应，**没有**调用任何 LLM：

```python
import json

from ai_photography import (
    AgentToolbox,
    ContentGuard,
    Editor,
    ProjectManager,
    TrainingDataset,
    load_image,
    parse_tool_calls,
)

photo = load_image("input.jpg")
editor = Editor(photo, guard=ContentGuard())
dataset = TrainingDataset("build/agent_training")

with ProjectManager("build/agent_projects") as manager:
    toolbox = AgentToolbox(editor, project_manager=manager, dataset=dataset)

    # 1) 传给 OpenAI / DeepSeek 兼容函数调用 API 的 tools 数组（示例不发起请求）
    tools = toolbox.openai_tools()
    # response = client.chat.completions.create(
    #     model="...", messages=[...], tools=tools, tool_choice="auto"
    # )

    # 2) 假设这是模型返回的 tool_calls（标准 OpenAI / DeepSeek 结构）
    llm_tool_calls = [
        {
            "id": "call_1",
            "type": "function",
            "function": {
                "name": "add_adjustment",
                "arguments": json.dumps(
                    {
                        "type": "hsl",
                        "params": {"saturation": 0.18, "color_range": "blue"},
                        "mask": {
                            "kind": "linear_gradient",
                            "start": [photo.width / 2, photo.height * 0.57],
                            "end": [photo.width / 2, 0],
                            "name": "天空渐变",
                        },
                    }
                ),
            },
        },
        {
            "id": "call_2",
            "type": "function",
            "function": {"name": "get_editor_state", "arguments": "{}"},
        },
    ]

    calls = parse_tool_calls(llm_tool_calls)
    results = toolbox.execute_calls(calls)
    for result in results:
        if result.ok:
            print(result.tool, "OK", result.result)
        else:
            print(result.tool, "FAILED", result.error.code, result.error.message)

    # 3) 回填给下一轮模型消息（role="tool"）；内容为严格 JSON
    tool_messages = [result.to_openai_tool_message() for result in results]
    # messages += tool_messages

    # 4) 也可以直接解析消息字典 / 单个调用，一次完成：
    add_result = toolbox.execute(
        "add_adjustment",
        {"type": "exposure", "params": {"exposure_ev": 0.25}},
        call_id="call_3",
    )
    print(add_result.to_dict())

    # 5) 需要宿主确认的工具：未确认时返回 confirmation_required；确认后才写文件
    blocked = toolbox.execute("export_image", {"output_path": "build/out.jpg"})
    print(blocked.ok, blocked.error.code)  # False confirmation_required
    exported = toolbox.execute(
        "export_image", {"output_path": "build/out.jpg"}, confirmed=True
    )
    print(exported.result["output_path"], exported.result["sha256"])

    # 6) 工程与训练工具：配置 ProjectManager / TrainingDataset 后自动注册
    created = toolbox.execute("create_project", {"name": "工具工程"})
    project_id = created.result["id"]
    toolbox.execute("save_project", {"project_id": project_id})
    toolbox.execute(
        "record_training_sample",
        {"rating": 4, "tags": ["warm", "glow"], "split": "train"},
    )
```

工具与约定：

- **基础工具（18 个）**：`get_editor_state`、`get_history`、`get_audit_log`、`list_operations`、`list_looks`、`analyze_image`、`add_adjustment`、`apply_look`、`update_adjustment`、`set_enabled`、`remove_adjustment`、`move_adjustment`、`set_mask`、`clear_mask`、`reset_editor`、`undo`、`redo`、`export_image`。
- **可选工程工具（6 个，配置 `ProjectManager` 时）**：`list_projects`、`create_project`、`save_project`、`export_project`、`list_exports`、`delete_project`。
- **可选训练工具（1 个，配置 `TrainingDataset` 时）**：`record_training_sample`，只记录当前状态与反馈，不训练、不做审美学习。
- **工具参数**：`openai_tools()` / `tool_schemas()` 给出 JSON Schema；`add_adjustment` / `update_adjustment` 的 `params` 与 `mask` 在工具内按目录进一步严格校验：先用 `list_operations` 获取 18 种操作（含 `clarity` / `split_tone`）的参数 schema / 范围 / 默认值与 5 种蒙版 kind；`list_looks` 获取 8 个风格预设与偏好字段，`apply_look` 一次套用风格并按偏好覆盖。
- **结构约定**：`add_adjustment` 的省略参数使用默认值；`update_adjustment` 只更新给定字段（其余保留当前值）。`set_enabled` / `move_adjustment` / `set_mask` / `clear_mask` / `undo` / `redo` 等都不直接改像素，执行结果带有当前历史位置 / 审计条数，便于模型判断下一步。
- **确认门控**：`export_image`、`export_project`、`delete_project` 标记 `requires_confirmation=True`，只有宿主传入 `confirmed=True` 才执行；否则返回 `confirmation_required` 错误结果，不写 / 不删文件。宿主应在向用户展示目标路径并取得许可后再确认。编辑操作不需要逐次确认（非破坏、可撤销、受内容守卫约束），但都会写入审计。
- **结构化错误**：`ToolResult(ok=False, error=ToolErrorInfo(code, type, message))`；常见 `code` 为 `tool_not_found`、`invalid_arguments`、`confirmation_required`、`content_policy_denied`、`execution_error`、`invalid_tool_call`（解析阶段抛 `ToolCallError`）。参数错误不会改变节点 / 历史 / 状态，LLM 循环可以把错误作为工具消息回填并自我修正。
- **内容守卫**：编辑工具仍调用 `Editor.add_adjustment` / `set_adjustment`，因此默认策略与自定义 `ContentGuard` 照常生效；被拒时返回 `content_policy_denied`，并留下 `allowed=False` 审计（可经 `get_audit_log(only_denied=True)` 查看）。工具目录只暴露已登记的非生成式操作，无法通过工具调用构造结构性 / 生成式操作。
- **自定义工具**：`toolbox.registry.register_tool(name, description, parameters, handler, read_only=..., requires_confirmation=..., category=...)` 可登记额外工具；`ToolRegistry` 会校验 schema、参数与返回值 JSON 合法性。
- **绑定关系**：`AgentToolbox` 绑定构造时的 `Editor`（以及可选的 `ProjectManager` / `TrainingDataset`）；若用 `ProjectManager.load_editor` 加载了另一个工程，请用新 Editor 重新创建 `AgentToolbox`，工具箱不会自动切换编辑器。
- **不包含**：LLM 客户端 / 对话循环 / 自动工具选择 / 多步编排 / 重试策略、审美学习或任何训练代码。`handle_tool_calls()` 只做“解析载荷 → 执行 → 返回结果”；是否重试、如何提示模型、何时请求用户确认由未来接入层决定。

### 4.8 第六 / 七阶段：风格预设、偏好、感知柔化与阳光 / 天空 / 植被效果

```python
from ai_photography import (
    Editor,
    FilmicToneEffect,
    FoliageEffect,
    MaskManager,
    MaskSubject,
    SkyToneEffect,
    StylePreference,
    SunlightEffect,
    VibranceAdjustment,
    apply_look,
    list_looks,
    load_image,
)

photo = load_image("input.jpg")
editor = Editor(photo)

# 1) 选风格 + 力度 + 个人偏好：希望更鲜活、更有层次、植被和阳光更足
#    第七阶段起：saturation 驱动 OKLab 自然饱和度；contrast 驱动胶片柔调的中段柔和对比
print([(item.name, item.display_name) for item in list_looks()])
preference = StylePreference(
    saturation=0.15, contrast=0.10, foliage=0.10, sunlight=0.10, glow=0.05
)
node_ids = apply_look(editor, "golden", strength=1.1, preference=preference)
# 也可以直接套用最柔和的一档：apply_look(editor, "filmic")

# 2) 天空调色：用线性渐变天空蒙版限制在画面上方（不替换云层）
sky_mask = MaskManager.create_linear_gradient(
    photo.width,
    photo.height,
    start=(photo.width * 0.5, photo.height * 0.57),
    end=(photo.width * 0.5, 0.0),
    name="天空渐变",
)
editor.add_adjustment(
    SkyToneEffect(strength=0.8, deepen=0.55, blue_depth=0.7, horizon_warmth=0.35, horizon=0.58),
    mask=sky_mask,
)

# 3) 单独使用感知柔化 / 阳光 / 植被（预设里已包含 filmic + vibrance；以下便于按图微调）
# editor.add_adjustment(FilmicToneEffect(strength=0.9, black_lift=0.02, shadow_lift=0.28, highlight_rolloff=0.5, contrast=0.18, highlight_desaturation=0.22))
# editor.add_adjustment(VibranceAdjustment(amount=0.35, warm_protection=0.65))
# editor.add_adjustment(SunlightEffect(strength=0.28, center_x=0.75, center_y=0.22, radius=0.55, warmth=0.62, rays=0.12))
# editor.add_adjustment(FoliageEffect(strength=0.40, lushness=0.62, deepen=0.28))

editor.export("out.jpg", quality=95)
print(len(editor.nodes), len(editor.audit_entries), node_ids)
```

- **8 个预设**：`natural` 自然、`vivid` 鲜明、`rich` 浓郁、`golden` 暖阳、`cinematic` 电影、`airy` 通透、`dramatic` 戏剧、`filmic` 胶片柔调；用 `look_names()` / `list_looks()` / `get_look(name)` 查看。每个预设计算基础参数 × `strength`，再叠加偏好增量并裁剪；`apply_look` 会先做内容守卫预检，任一节点被拒则整体失败、不产生部分节点，然后再逐个 `Editor.add_adjustment`（写入历史、审计）。展开顺序：曝光 → 白平衡 → 胶片柔调 → 自然饱和度 → 植被 → 黄金时刻 → 阳光 → 柔光。
- **偏好 `StylePreference`**：`saturation`、`contrast`、`warmth`、`glow`、`foliage`、`sunlight`，各 [-0.5, 0.5]。第七阶段语义：`saturation` 映射到 OKLab 自然饱和度（例如 `saturation=0.2` 更鲜活，但高彩与暖色被克制 / 保护）；`contrast` 映射到胶片柔调中段对比（`contrast=0.15` 更有层次，不压死黑）；`warmth` 白平衡暖度；`foliage=0.2` 树更绿；`sunlight=0.2` 阳光更亮；`glow` 柔光。负值可降低 / 抵消预设中的对应节点。
- **感知柔化两个新操作（第七阶段）**：
  - `FilmicToneEffect(strength, black_lift, shadow_lift, highlight_rolloff, contrast, highlight_desaturation)`：逐像素高光肩部 + 温和中段对比 + 阴影托举 + 黑位抬升 + 高光降彩度 + 柔和色域压缩；没有空间模糊 / 局部对比 / 光晕；黑位 > 0、高光肩部 < 1，避免死黑与硬截断；
  - `VibranceAdjustment(amount, warm_protection)`：OKLab 自然饱和度；低 / 中彩度多提、高彩度克制；约 55° 暖色 / 肤色带受保护；保持感知亮度与色相；越界只收缩彩度；`amount` ∈ [-1,1]，`warm_protection` ∈ [0,1]；
  - 这两个操作也都可以通过 `add_adjustment` 单独调用、配合蒙版局部使用，并进入历史 / 审计 / 训练样本。
- **第六阶段三个非生成式效果（保留）**：
  - `SunlightEffect(strength, center_x, center_y, radius, warmth, rays)`：程序化暖色光晕 + 可选角度光束（screen 叠加，保留高光余量）；**仅光照，不绘制太阳圆盘 / 纹理**，不添加物体；可全局或配合蒙版定位；
  - `SkyToneEffect(strength, deepen, blue_depth, horizon_warmth, horizon)`：压深天空、深蓝化、地平线暖光；**只作用于已有像素**，不换云 / 不生成天空，建议配合天空蒙版；
  - `FoliageEffect(strength, lushness, deepen)`：只对黄绿 / 绿色像素向饱满绿色牵引、增饱和、可选压深；橙 / 红 / 蓝 / 灰基本不动，不增删植物。
- **与训练模型衔接**：`MaskSubject` 已包含 `SKY`、`PLANT` 等类别；在 Jetson 等设备上训练好天空 / 植被分割模型后，实现 `MaskProvider.predict(image, subject) -> Mask`，即可：
  ```python
  from ai_photography import MaskManager, MaskSubject, SkyToneEffect

  class MySkySegmenter:  # 你训练好的本地模型 / 推理封装
      def predict(self, image, subject):
          ...  # 只返回与 image 等尺寸的 Mask，不修改原图
  sky_mask = MaskManager.from_provider(editor.original, MySkySegmenter(), MaskSubject.SKY, name="模型天空")
  editor.add_adjustment(SkyToneEffect(strength=0.8), mask=sky_mask)
  ```
  当前仓库**不包含**分割 / 审美 / 推荐模型或训练代码；`AnalysisProvider`、`MaskProvider`、`AdjustmentRecommender` 是预留接口，训练由使用者自行实施。
- **训练数据**：`apply_look` 展开后的普通节点（含 `filmic_tone` / `vibrance` / `sunlight` / `sky_tone` / `foliage`）与蒙版自动进入 `History`、审计、训练样本和工程；`record_training_sample` / `export_training_sample` 无需改动。预设名称本身不单独写入训练样本，但节点参数可完整还原实际编辑；如需把 look 名称 / 偏好作为显式标签，可在 `Feedback.tags` 中记录，或在确定训练目标后扩展训练样本 schema。
- **真实感边界**：以上效果不会生成式重绘、不增删或替换内容、不改变物体结构 / 纹理；`SkyToneEffect` 不是天空替换，`SunlightEffect` 不是插入太阳物体；`FilmicToneEffect` / `VibranceAdjustment` 只改影调与色彩。详见 6.9 与 [调研记录](docs/research/perceptual-soft-looks.md)。

### 4.9 第八阶段：自动蒙版与局部规划（启发式 + 模型 / 外部蒙版）

```python
from ai_photography import (
    AutoMaskPlanner, DirectoryMaskProvider, Editor, Mask, MaskError, MaskManager,
    MaskSubject, apply_auto_plan, auto_plan, load_image,
)

photo = load_image("photo.jpg")

# 1) 无模型启发式：自动检测天空 / 植被 / 前景暗部，生成可预览的计划
plan = auto_plan(photo, strength=1.0)
print("\n".join(plan.describe_lines()))   # 中文：区域、覆盖率、节点、跳过原因
print(plan.to_dict())                     # 严格 JSON 友好字典（不含原始蒙版数组）
print(plan.region_keys, plan.node_count, plan.masked_node_count)

# 2) 预览 / 保存蒙版（16 位 PNG，可直接作为外部蒙版复用）
for region in plan.regions:
    MaskManager.save(region.mask, f"build/auto_masks/{region.key}.png")

# 3) 应用：先内容守卫预检，再逐节点写入历史 / 审计（蒙版随节点保存）
editor = Editor(photo)
node_ids = apply_auto_plan(editor, plan)
editor.export("out.jpg", quality=95)

# 4) 外部模型 / 手工蒙版：目录里放 sky.png / plant.png / foreground.png / building.png
provider = DirectoryMaskProvider("build/model_masks")
plan = AutoMaskPlanner(provider=provider, fallback_to_heuristic=True).plan(photo)
# 也可自定义文件名：DirectoryMaskProvider(dir, files={MaskSubject.SKY: "my_sky.png"})
# 关闭回退：AutoMaskPlanner(provider=provider, fallback_to_heuristic=False)
# 建筑 / 人物等无启发式的类别必须由模型 / 外部蒙版提供；缺失则跳过并写入 plan.skipped

# 5) 自定义 MaskProvider：Jetson 上训练 / 推理的模型只需返回同尺寸 Mask
class MySegmenter:
    name = "my-jetson-segmenter"

    def predict(self, image, subject: MaskSubject):
        if subject not in {MaskSubject.SKY, MaskSubject.PLANT,
                           MaskSubject.FOREGROUND, MaskSubject.BUILDING}:
            raise MaskError(f"暂不支持 {subject.name}")
        weights = run_my_model(image.pixels, subject)   # 你的推理代码，不得改名 / 生成内容
        return Mask(weights.astype("float32"), name=f"model_{subject.name.lower()}")

plan = AutoMaskPlanner(provider=MySegmenter()).plan(photo, strength=0.9)

# 6) 可选：把自动方案记录为训练样本（含蒙版；只记录，不训练）
# dataset = TrainingDataset("build/auto_training")
# dataset.add_sample(editor, feedback=Feedback(rating=4, tags=("auto-mask",)), split="train")
```

自动规划规则（默认，详见 [docs/auto-masks.md](docs/auto-masks.md)）：

| 区域 | 来源 | 局部节点（默认 × strength） | 覆盖率阈值 |
| --- | --- | --- | --- |
| `sky`（仅彩色） | 启发式或模型 | `SkyToneEffect(strength=0.55, deepen=.42, blue_depth=.52, horizon_warmth=.28, horizon=.58)` + 天空蒙版 | 4%–80% |
| `plant`（仅彩色） | 启发式或模型 | `FoliageEffect(strength=0.38, lushness=.55, deepen=.22)` + 植被蒙版 | 2%–70% |
| `foreground` | 启发式（暗部）或模型 | `HighlightsShadowsAdjustment(shadows=+0.24)` + 前景蒙版 | 3%–85% |
| `building` | 仅模型 / 外部蒙版 | `HighlightsShadowsAdjustment(highlights=-0.28)` + 建筑蒙版 | 3%–80% |

- 彩色全局基底复用 `natural`（`filmic_tone → vibrance → soft_glow`）；黑白全局基底
  为 `saturation(-1)` → `filmic_tone`（0.85×，black .020 / shadow .16 / rolloff .44 /
  contrast .08）→ `soft_glow`（0.03×）；黑白不会自动套天空 / 植被颜色效果；
- 覆盖率为蒙版平均权重；低于 / 高于阈值都跳过并写入 `plan.skipped`（宁可不套）；
- 自动检测 / 规划不修改图片、不修改 Editor；`apply_auto_plan` 才写历史 / 审计；
- 模型失败（`MaskError` / 尺寸错）会按类别回退 / 跳过，不中断整张照片；所有回退 /
  跳过原因记录在 `region.note` / `plan.skipped` / `plan.to_dict()`；
- 自动方案是确定性规则，不学习偏好、不选风格、不做审美评分；真实模型推理由用户
  提供并自行验证。

### 4.10 第九阶段：参考库、风格度量、本地校准与检查

```python
from ai_photography import (
    analyze_style_profile,
    calibrate_substyle,
    calibrate_substyle_directory,
    check_substyle,
    get_substyle,
    list_references,
    list_substyles,
    load_image,
    load_calibration,
)
from ai_photography import MaskManager

# 1) 参考库与子风格 ID（参考 + 操作逻辑 + 关键度量；当前没有执行配方）
references = list_references()
substyles = list_substyles()
spec = get_substyle("mono_quiet")
print(spec.display_name, spec.implementation_status)   # constraints_only
print(spec.operation("shadow_transition").guidance)    # 暗部过渡策略（待校准假设）

# 2) 单张图的风格度量；mask 可选，表示“应更清晰区域”
photo = load_image("candidate.jpg")
profile = analyze_style_profile(photo)
print(profile.tone.luminance_p05, profile.tone.deep_shadow_fraction)
print(profile.color.warm_cool_area_ratio, profile.color.hue_entropy_bits)
print(profile.clarity.mask_detail_ratio)               # 未传 mask → None
mask = MaskManager.load("defined_region.png")
masked = analyze_style_profile(photo, mask)
print(masked.clarity.mask_detail_ratio, masked.clarity.mask_coverage)

# 3) 在本地参考图目录上校准（不训练、不抓取、不记录路径）
#    目录按文件名排序读取；建议 8–20 张、多场景；蒙版按同名主干解析：
#    mask_dir/<图片 stem>.png（或 .tif/.tiff）
calibration = calibrate_substyle_directory(
    "mono_quiet",
    "build/references/mono_quiet",
    source_note="本地参考集；仅个人研究",
)
calibration.save("build/calibrations/mono_quiet.json")
print(calibration.coverage_status, calibration.missing_metrics)
print(calibration.describe_lines()[:3])

# 也可显式传 ImageData / Mask（用于测试 / 已加载图像）：
# calibration = calibrate_substyle(
#     "clarity_asymmetry", [image_a, image_b], masks=[mask_a, mask_b]
# )

# 4) 检查候选成片：pass / fail / partial / unknown
loaded = load_calibration("build/calibrations/mono_quiet.json")
check = check_substyle("mono_quiet", loaded, "candidate.jpg")
print(check.status, check.passed_count, check.failed_count, check.unknown_count)
print("\n".join(check.describe_lines()))

# 5) 训练标签约定（本阶段不改 TrainingSample schema；训练由使用者实施）：
#    Feedback(tags=("substyle:mono_quiet", "calibrated-envelope"), ...)
#    校准 JSON 可被外部训练 / 筛选脚本读取；通过检查不等于 ground truth。
```

- 52 个度量与中文说明见 `METRIC_INFO` / `substyle profile --json`；定义、口径、
  校准稳定性判断与局限见 [docs/substyles.md](docs/substyles.md)；
- 当前**没有** `apply_substyle` / 子风格预设 / 新效果：`implementation_status` 均
  为 `constraints_only`；`AgentToolbox`、UI 与训练脚本尚未接入；参考作品版权归
  原作者 / 机构，仅使用本地个人研究副本，不下载 / 转载 / 入库。

---

## 5. 项目结构

```text
.
├── ai_photography/
│   ├── __init__.py              # 公开 API 导出（版本 0.10.0；含 ClarityEffect / SplitToneEffect）
│   ├── core/
│   │   ├── colorspace.py        # sRGB ↔ 线性光传递函数（含扩展高光）
│   │   ├── oklab.py             # OKLab / OKLCh 感知颜色空间、sRGB 往返、线性 RGB 柔和色域压缩
│   │   ├── image.py             # ImageData、load_image、save_image、I/O 异常与覆盖保护
│   │   ├── pipeline.py          # AdjustmentNode（含可选 Mask）、Pipeline（执行 + 蒙版混合 + 最终裁剪）
│   │   ├── history.py           # History：不可变节点快照（含蒙版）的撤销 / 重做时间线；from_entries 恢复
│   │   └── editor.py            # Editor：稳定编辑 API（节点 / 蒙版 / 重排 / 撤销重做 / 渲染导出 / 守卫审计 / restore）
│   ├── adjustments/
│   │   ├── base.py              # Adjustment 抽象、参数校验、注册表、序列化；is_registered_operation()
│   │   ├── exposure.py          # Exposure、Contrast、HighlightsShadows
│   │   ├── color.py             # Saturation、WhiteBalance（色温 / 色调）
│   │   ├── vibrance.py          # VibranceAdjustment：OKLab 自然饱和度、低彩多提、暖色 / 肤色保护
│   │   ├── curves.py            # CurvesAdjustment：PCHIP + 16385 点缓存 LUT；RGB / 通道曲线
│   │   └── hsl.py               # HSLAdjustment：OpenCV HLS 转换 + 8 个色相范围
│   ├── masks/
│   │   ├── base.py              # Mask 不可变权重蒙版与异常
│   │   ├── mask_manager.py      # MaskManager、BrushStroke：创建 / 加载 / 保存 / from_provider
│   │   ├── providers.py         # MaskSubject、MaskProvider 协议
│   │   ├── heuristic.py         # 第八阶段：单色判定 + 启发式天空 / 植被 / 暗部前景蒙版（无模型）
│   │   └── directory.py         # 第八阶段：DirectoryMaskProvider（读取外部模型 / 手工蒙版）
│   ├── auto/
│   │   ├── planner.py           # 第八阶段：AutoMaskPlanner / AutoEditPlan / AutoMaskRegion / AutoPlanStep / auto_plan / apply_auto_plan
│   │   └── __init__.py
│   ├── analysis/
│   │   ├── histogram.py         # Histogram、亮度 / RGB 直方图（bincount 优化）
│   │   ├── providers.py         # AnalysisProvider 协议（分析模型预留接口）
│   │   └── image_analyzer.py    # ImageAnalyzer、ImageAnalysis、各类统计与质量指标
│   ├── effects/
│   │   ├── base.py              # VisualEffect、颜色校验、平滑阶跃
│   │   ├── atmosphere.py        # AerialPerspectiveEffect、MistEffect
│   │   ├── lighting.py          # SoftGlowEffect、GoldenHourEffect、降采样高斯辉光
│   │   ├── sunlight.py          # SunlightEffect：程序化阳光 / 光晕 / 光束（仅光照叠加）
│   │   ├── sky.py               # SkyToneEffect：压深 / 深蓝化 / 地平线暖光（配合天空蒙版）
│   │   ├── foliage.py           # FoliageEffect：已有黄绿 / 绿色的选择性增强
│   │   ├── filmic.py            # FilmicToneEffect：抬黑位 / 托阴影 / 高光肩部 / 高光降彩度（逐像素，无光晕）
│   │   ├── clarity.py           # 第十阶段：ClarityEffect：大半径局部微对比 + tanh 软限幅 + 影调 / 色域保护（大 sigma 降采样近似）
│   │   └── split_tone.py        # 第十阶段：SplitToneEffect：OKLab 加色式冷暖分离（近黑 / 近白保护、高光余量保留）
│   ├── looks/
│   │   ├── presets.py           # StylePreference、LookPreset、8 个预设与偏好校验
│   │   ├── applier.py           # build_look_adjustments、apply_look（守卫预检 + 节点应用）
│   │   └── __init__.py
│   ├── substyles/
│   │   ├── references.py        # 第九阶段：参考库（账号类型 / 看什么 / 注意什么；不下载作品）
│   │   ├── catalog.py           # 第九阶段：7 个子风格 ID、四类操作逻辑、关键度量；均为 constraints_only
│   │   ├── profile.py           # 第九阶段：StyleProfile / 52 个度量（影调、清晰度分配、冷暖面积、色相）
│   │   ├── calibration.py       # 第九阶段：本地参考集校准 JSON、候选检查、约束判定、原子保存 / 校验
│   │   ├── errors.py            # SubstyleError / StyleProfileError / CalibrationError
│   │   └── __init__.py
│   ├── training/
│   │   ├── schema.py            # TrainingSample / TrainingNode / Feedback 等统一数据格式（1.0）
│   │   ├── dataset.py           # TrainingDataset：JSONL + 文件产物记录器
│   │   ├── interfaces.py        # AdjustmentRecommender 协议与 AdjustmentProposal（预留）
│   │   └── __init__.py
│   ├── protection/
│   │   ├── content_guard.py     # ContentGuard、GuardDecision、ContentPolicyError：非生成式权限策略
│   │   ├── audit.py             # AuditEntry、AuditLog：只追加编辑审计（JSON 可序列化）
│   │   └── __init__.py
│   ├── storage/
│   │   ├── base.py              # StorageError / ProjectNotFoundError / ProjectDataError
│   │   ├── database.py          # ProjectDatabase：SQLite projects / history_entries / exports 表与事务
│   │   ├── project_manager.py   # ProjectManager：原图副本、蒙版、历史 / 审计 / 导出、完整性校验、训练桥接
│   │   └── __init__.py
│   ├── agent/
│   │   ├── errors.py            # AgentError / ToolError 层级与结构化 ToolErrorInfo
│   │   ├── validation.py        # 无依赖 JSON Schema 子集校验（schema 定义校验 + 实例校验）
│   │   ├── registry.py          # ToolSpec / ToolCall / ToolResult / ToolRegistry / parse_tool_calls
│   │   ├── catalog.py           # 18 种操作参数目录、8 个风格预设目录与 5 种蒙版 JSON 描述构造
│   │   ├── editor_tools.py      # 绑定 Editor / ImageAnalyzer 的 18 个工具（风格 / 分析 / 编辑 / 历史 / 导出）
│   │   ├── project_tools.py     # 工程工具（6 个）与训练样本记录工具（1 个）
│   │   ├── toolbox.py           # AgentToolbox：工具清单、OpenAI tools、调用执行与消息回填
│   │   └── __init__.py
│   ├── studio/                  # Stage 11（工作区，未提交）：本地浏览器调色台（engine/server/image_probe/static）
│   └── tests/                   # 当前工作区 414 个 unittest 测试（原语及前序 382 + Studio 功能 18 + Studio 安全 13 + 子风格文字回归 1）
├── examples/
│   ├── basic_adjustments.py     # 第一阶段示例
│   ├── local_adjustments.py     # 第二阶段蒙版示例
│   ├── stage3_workflow.py       # 第三阶段：分析 + 氛围效果 + 可选训练样本记录
│   ├── project_workflow.py      # 第四阶段：内容守卫审计 + SQLite 工程 + 可选训练样本导出
│   ├── agent_tool_workflow.py   # 第五阶段：模拟 LLM 工具调用（不接 LLM）+ 工程 / 训练样本工具
│   ├── style_workflow.py        # 第六 / 七阶段：风格预设 + 偏好 + 柔化 + 天空调色 + 可选训练样本记录
│   ├── auto_mask_workflow.py    # 第八阶段：自动蒙版规划 + 导出 / dry-run / 外部蒙版 / 训练样本
│   ├── substyle_workflow.py     # 第九阶段：参考库 / 风格度量 / 本地参考集校准 / 候选检查
│   ├── generate_sample.py       # 程序绘制的合成风景演示图生成器
│   └── output/                  # 运行 demo 后生成的演示图片
├── docs/
│   ├── research/perceptual-soft-looks.md  # 第七阶段调研、算法公式、新旧指标、局限与参考文献
│   ├── auto-masks.md                      # 第八阶段：启发式 / 模型蒙版 / 自动规划 / 验证 / 局限
│   ├── substyles.md                       # 第九阶段：参考库、子风格、度量、校准、稳定性与局限
│   ├── primitives.md                      # 第十阶段：ClarityEffect / SplitToneEffect 参数、算法、保证、S1–S4、边界与组合
│   ├── primitives-validation.md           # 第十阶段：真实照片 / 合成演示图指标与 split-tone 跨强度验证
│   ├── studio.md                          # Stage 11：本地浏览器调色台启动 / 功能 / API / 安全 / 限制 / 性能 / 测试
│   └── images/
│       ├── demo_old_vs_new.jpg            # 合成风景旧版 / 新版对照（程序绘制，可复现）
│       ├── auto_masks_demo.jpg            # 合成风景自动蒙版对照
│       └── auto_masks_bw_demo.jpg         # 合成黑白建筑自动蒙版对照
├── main.py                      # CLI：edit / demo / analyze / tools / looks / style / auto / substyle / studio（studio 为 Stage 11 工作区、未提交）
├── requirements.txt
├── CLAUDE.md                    # 项目规则、阶段提交流程与阶段状态
├── HANDOFF.md                   # 交接文档（给 Codex / Grok Bot / 后续代理）
├── PROGRESS.md                  # 进度文档（阶段、反馈、待办、已知问题）
├── NEXT_STEPS.md                # 后续执行计划（Stage 10 原语 + Stage 11 Studio 硬化均在工作区完成待提交；Stage 12 校准配方 → Stage 13 Agent/mono；编号提议待确认）
├── README.md
└── .gitignore
```

各模块职责边界：

- **`core/image.py`**：只关心"文件 ↔ 只读浮点 sRGB 图像"，不含审美或调整逻辑。
- **`adjustments/`**：每个调整是冻结 dataclass，只把输入工作缓冲区映射为输出工作缓冲区，不读写文件、不感知编辑器。
- **`effects/`**：与调整共享同一套节点 / 注册 / 历史机制；`VisualEffect.category = "effect"`，只做传统非生成式像素变换。第十阶段的 `clarity.py`（局部亮度对比，大 sigma 用降采样近似低通，保留扩展高光余量、连续趋近 `strength=0`）与 `split_tone.py`（OKLab 加色式冷暖分离，逐像素）都只是已有像素的明暗 / 色度重分配，不生成内容。
- **`masks/`**：只负责蒙版数据结构、几何 / 手动蒙版生成、文件读写与提供器适配；第八阶段新增启发式蒙版（经典 CV，无模型）与外部蒙版目录提供器；都只输出权重，不生成 / 修改图像内容。
- **`auto/`**：第八阶段的确定性自动蒙版与局部规划；读取 `ImageData`，调用 `MaskProvider` / 启发式得到区域，生成可预览 / 可序列化的 `AutoEditPlan`；`apply_auto_plan` 只通过 `Editor.add_adjustment` 写入普通节点与蒙版并先做守卫预检；不直接改像素、不绕过守卫 / 审计、不做 LLM 编排或审美学习。
- **`analysis/`**：只读取 `ImageData` 并输出可序列化统计；不修改输入，不调用生成式模型。
- **`training/`**：把一次编辑会话记录为可复现数据样本；不执行训练，不修改原始图片，不应用生成式模型。
- **`protection/`**：内容守卫与审计策略、记录结构；不读写像素文件；守卫基于注册表与操作元数据，不做像素级结构检测。
- **`storage/`**：SQLite 工程库与工程目录（原图副本 / 蒙版 / 历史 / 审计 / 导出记录）；只持久化，不执行生成式操作；加载时重新经过内容守卫。
- **`agent/`**：只负责工具定义 / 校验 / 调用协议 / 结果回填 / 确认门控；编辑动作通过公开 `Editor` API 执行并照常经过内容守卫与审计；不调用 LLM、不发网络请求、不做审美学习或训练。
- **`looks/`**：确定性的风格预设与用户偏好；把预设展开为普通调整 / 效果节点并交给 `Editor`，不直接改像素、不绕过守卫；不做审美学习或自动选择，训练由使用者实施。
- **`substyles/`**：第九阶段的参考库、子风格 ID、操作逻辑、风格度量、本地校准与检查；只读图像 / 蒙版，不修改图片、不调用模型或网络、不生成内容、不改 `Editor` / `ContentGuard`；参考库只保存链接 / 说明 / 注意，不保存作品图像；`constraints_only` 表示没有执行配方，校准只是描述统计，不是训练或审美评分。
- **Stage 11 Studio（工作区完成、未提交）**：`ai_photography/studio/`、`main.py` 的 studio 接线、`test_studio_stage10.py` 与 `test_studio_security_stage10.py` 只存在于当前工作区，**不属于 Stage 10 原语交付**；已完成硬化（预览 / 导出分离、并发、上传解码上限、Host / Origin、安全测试、`docs/studio.md`），但**尚未 commit / 交付**，本 README 不把它描述为已发布 / 已交付产品；仅本机、CPU 导出可能数秒至数十秒、预览降分辨率近似、自动蒙版启发式、无配方 / 校准 / `mono` / Agent。
- **`core/pipeline.py`**：顺序执行节点、校验输出、按蒙版混合、最终裁剪；不保存历史，也不执行内容守卫（底层渲染 API）。
- **`core/history.py`**：只管理快照时间线；`from_entries` 供工程恢复。
- **`core/editor.py`**：组合以上模块，对外提供稳定 API；每次渲染用当前节点快照重新创建 `Pipeline`；所有编辑动作经过内容守卫并写入审计；`restore` 供工程加载恢复历史与审计。

---

## 6. 设计说明

### 6.1 非破坏性数据流

```text
原始图片文件（永不写入）
        │  load_image()
        ▼
  ImageData（pixels / alpha 只读）
        │
        │  Editor 保存节点 + 参数 + 可选蒙版 + 历史快照
        ▼
  Pipeline.render()
     └─ working = 原图工作缓冲区
     └─ 对每个启用节点（调整或效果）：
          result   = operation.apply(working)
          if mask: working = working*(1-w) + result*w
          else:    working = result
     └─ 所有节点完成后统一裁剪到 [0, 1]
        ▼
  新的只读 ImageData（内存预览）
        ├── Editor.export() → 新成片文件（不得覆盖原图）
        ├── TrainingDataset.add_sample() → 新训练样本（复制原图 / 保存成片与蒙版 / 追加 JSONL）
        └── ProjectManager.create/save_editor() → SQLite 工程库 + 工程目录（原图副本 / 蒙版 / 历史 / 审计）
```

- 调整 / 效果从不读写原图文件；原始像素始终只读且不会被原地修改。
- 编辑入口：`Editor` 在添加 / 修改调整前调用 `ContentGuard`，并把每次动作（含被拒尝试）写入只追加 `AuditLog`；被拒操作不改变节点 / 历史。
- 分析器只读取图像，不修改像素，也不写文件。
- 训练样本记录器复制原图字节，不修改原图；蒙版另外保存为 16 位 PNG。
- 工程管理器在创建时把原图复制 / 保存为工程副本，之后只写工程目录与 SQLite；加载时校验摘要并用 `Editor.restore` 恢复完整历史与审计。
- 每个节点结束后统一保留高光余量，流水线最终才裁剪到 `[0, 1]`。

### 6.2 基础调整与效果语义

| 类型 | 参数 | 数学 / 行为 | 说明 |
| --- | --- | --- | --- |
| 曝光 `ExposureAdjustment` | `exposure_ev ∈ [-10, 10]` | 线性光乘以 `2 ** exposure_ev` | +1 EV 线性光翻倍 |
| 对比度 `ContrastAdjustment` | `amount ∈ [-1, 1]` | `(x - 0.5) * (1 + amount) + 0.5`，负值截 0 | -1 全变中灰 |
| 高光与阴影 `HighlightsShadowsAdjustment` | `highlights, shadows ∈ [-1, 1]` | 高光权重亮度 0.55→1.0，乘性；阴影权重亮度 0→0.5，加性；强度常数 0.45 / 0.22 | 高光 - 回收，阴影 + 提亮 |
| 白平衡 `WhiteBalanceAdjustment` | `temperature, tint ∈ [-1, 1]` | 线性光 RGB 增益，按 Rec.709 亮度归一化 | 温度 + 偏暖，色调 + 偏洋红 |
| 饱和度 `SaturationAdjustment` | `amount ∈ [-1, 1]` | `luma + (x - luma) * (1 + amount)` | -1 为灰度 |
| 曲线 `CurvesAdjustment` | `master / red / green / blue` 控制点 | PCHIP 保形三次插值 → 16385 点缓存 LUT → 向量化查表；先通道曲线，后主曲线 | 缺失端点自动补 (0,0)/(1,1)；>1 高光按 `曲线(1)+(x-1)` 保留余量 |
| HSL `HSLAdjustment` | `hue_shift ∈ [-180,180]`、`saturation, lightness ∈ [-1,1]`、`color_range` | OpenCV RGB↔HLS；色相旋转、饱和度缩放、明度向白 / 向黑移动；颜色范围中心 ±15° 全效、±45° 衰减到 0，低饱和度中性色不受定向影响 | >1 的高光余量在末尾加回 |
| 空气透视 `AerialPerspectiveEffect` | `amount ∈ [0,1]`、`horizon ∈ [0,1]`、`haze_color` | 上方与地平线附近权重 1，向下到画底平滑衰减为 0；按权重去饱和（最多 35%）并向雾霾色混合（最多 60% × amount） | 垂直位置是景深粗略代理，**不是深度估计**；底部近景近似不受影响 |
| 薄雾 `MistEffect` | `intensity ∈ [0,1]`、`height ∈ [0,1]`、`seed`（非负整数）、`color` | 垂直高斯带（σ=0.22）× 双尺度程序噪声（seed 决定，65% / 35%）× intensity，最大不透明度 65%，向雾色混合 | 程序化、可复现；不生成新物体；不模拟物理体积散射 |
| 柔光辉光 `SoftGlowEffect` | `strength ∈ [0,1]`、`threshold ∈ [0,1]`、`radius ∈ [0.001, 0.25]` | 亮度阈值提取亮部（平滑权重），高斯扩散（σ = radius × 较短边，像素）后按 `pixels + strength × 0.60 × glow` 叠加 | 辉光来自图像自身亮部；配合蒙版即"局部辉光" |
| 黄金时刻 `GoldenHourEffect` | `strength ∈ [0,1]` | 线性光暖色增益（红 +20%、蓝 -22%，亮度归一化）→ 暖色阴影提升（最大 0.055）→ 饱和度 +6% → 阈值 0.65、半径 0.03、增益 0.25 的暖色辉光 | 可解释的传统组合预设，不是物理光照模拟或生成式夕阳 |
| 阳光光晕 `SunlightEffect` | `strength ∈ [0,1]`、`center_x, center_y ∈ [0,1]`、`radius ∈ [0.05,1.5]`、`warmth, rays ∈ [0,1]` | 以归一化中心计算径向距离；核心高亮 + 宽光晕（高斯衰减）+ 可选确定性角度光束；screen 叠加 `array + light × (1 - min(array,1))`，保留高光余量 | 程序化暖光；不绘制太阳圆盘 / 纹理，不添加实体；可配合蒙版定位；高 strength 可很强烈 |
| 天空色调 `SkyToneEffect` | `strength, deepen, blue_depth, horizon_warmth, horizon ∈ [0,1]` | HLS 中按 `L^γ`（γ = 1 + 0.80·deepen·strength）压深；蓝 / 青像素向 225° 深蓝微移并增饱和；在 `horizon` 附近用纵向高斯带叠加暖色大气光 | **只处理已有像素**；建议配合天空蒙版（线性渐变 / 多边形 / 训练好的 `MaskProvider`）；不换云、不生成天空；无蒙版会作用于整图 |
| 植被增强 `FoliageEffect` | `strength, lushness, deepen ∈ [0,1]` | HLS 中按黄绿 / 绿色带（中心 100°，内 35° 全效、外 70° 衰减）与饱和度置信度取权重；向 120° 绿牵引、提升饱和度、按 deepen 压深；其它色相权重为 0 | 只增强已有绿色 / 黄绿植被，不增删或替换植物 |
| 清晰度 / 局部微对比 `ClarityEffect` | `strength ∈ [0,1]` 默认 0、`radius ∈ [0.003,0.08]` 默认 0.02（短边比例） | `Y_low` 高斯低通（大 sigma 降采样近似）→ `D=Y-Y_low` → `0.10·tanh(D/0.10)` → 深阴影 `0–0.20` / 高光 `0.88–1.00` 保护 → `Y_new=Y+strength·w·D_lim` → 按比例映射回 RGB（近黑 `0.02–0.08` 中性加法）→ 柔和色域压缩；输入已有 `>1` 通道余量时不做高侧压缩、保留余量 | 单尺度局部明暗对比，**不是**超分 / 恢复失焦 / 背景虚化 / 细节生成；`strength=0` 恒等；大 sigma 低通是降采样近似而非字面全分辨率高斯；有界 halo（≤0.10）、无降噪 / coring；支持蒙版；详见 `docs/primitives.md` |
| 冷暖分离 `SplitToneEffect` | `strength ∈ [0,1]` 默认 0、`shadow_hue=220°`、`shadow_tint=0.35`、`highlight_hue=45°`、`highlight_tint=0.35`、`balance ∈ [-1,1]` 默认 0 | OKLab 中按亮度权重（pivot `0.58−0.16·balance`；近黑 `L/0.28`、近白 `0.88–1.00` 保护）叠加 `(a,b)` 色度向量，`δ=strength·tint·0.12`；`oklab_to_rgb` 柔和色域压缩；保留 `>1` 高光余量 | 逐像素无空间邻域；色域内保持 L，色域外 L 漂移 ≤约 0.02；默认可能推高暗冷 `R=0`、降低暖高光彩度；单色图会被染色（不要与黑白预设组合）；**不生成光源 / 夜景 / 内容**；支持蒙版；详见 `docs/primitives.md` |

说明：

- 上述全部为非生成式逐像素运算：不改变物体身份、结构、形状、位置、纹理，不增删内容。三个第六阶段效果也不生成新对象：阳光是光照叠加、天空是已有像素调色、植被是已有颜色选择性增强。
- 调整 / 效果顺序可能影响结果；`Editor.move_adjustment` 可调整顺序，关闭节点不丢失参数 / 蒙版。风格预设按固定顺序展开：曝光 → 高光/阴影 → 白平衡 → 对比度 → 饱和度 → 植被 → 黄金时刻 → 阳光 → 柔光辉光。
- 效果类已注册到同一个操作表：`available_adjustments()` 返回全部 **18 种**（8 个调整 + 10 个效果），`available_effects()` 返回 **10 个**效果类型名（新增 `clarity` / `split_tone`）；`looks/` 在它们之上提供 8 个确定性预设与 6 维偏好，不新增底层操作类型（第七阶段新增的 `vibrance` 是普通调整、`filmic_tone` 是效果，第十阶段新增 `clarity` / `split_tone` 是效果，均已登记）。
- 效果的更精细控制（如雾色、光辉半径、阳光方位、天空 deepen / horizon、预设力度与偏好）通过 Python API 设置；命令行 `style` 暴露预设、力度、偏好、天空调色与常用参数。

### 6.3 图像分析指标

`ImageAnalyzer` 的内置分析全部是传统统计 / 启发式指标：

| 分组 | 指标 | 定义 |
| --- | --- | --- |
| 基础 | 宽高、像素数（MP）、宽高比、透明通道、来源格式 / 位深 | 来自 `ImageData` |
| 直方图 | 亮度、R、G、B 直方图 | 均匀分箱（默认 256，可在分析器中配置 2-1024）；在裁剪后的 sRGB 编码值上统计 |
| 影调 | 平均 / 中位 / 标准差、P01 / P05 / P95 / P99、动态范围 | 亮度使用 Rec.709 编码值加权；动态范围 = P99 - P01 |
| 曝光分布 | 阴影 / 中间调 / 高光占比 | 按感知亮度 `<0.25`、`0.25–0.75`、`>=0.75` 划分 |
| 裁切 | `dark_clipped_fraction` / `bright_clipped_fraction` | 任一通道为 0 / 1 的像素占比（逐通道裁切） |
| 影调复杂度 | `tonal_entropy_bits` | 亮度直方图上的 Shannon 熵（bit） |
| 色彩 | RGB 均值、平均 / 标准差饱和度、中性色占比、主色相 | OpenCV HSV；饱和度 < 0.10 为中性色；主色相为饱和像素按饱和度加权后的 36 个 10° 区间峰值中心（无彩色像素时为 None） |
| 冷暖 | `warm_cool_balance = (mean_r - mean_b) / (mean_r + mean_b)` | 范围 [-1, 1]，正值偏暖、负值偏冷 |
| 基础质量 | `sharpness_laplacian_variance`、`noise_sigma_estimate` | 亮度 Laplacian 方差（锐度，随分辨率 / 内容变化）；亮度减高斯低通残差的 MAD / 0.6745（噪声 sigma 估计）；均为启发式，**不是审美评分** |

`ImageAnalysis.to_dict()` 总是包含 `basic / tone / color / quality / histograms / providers` 六个键；`histograms` 在 `include_histograms=False` 时为 None，`providers` 在无提供器时为 `[]`；`to_json()` 使用严格 JSON（不允许 NaN / 无穷大）。

`AnalysisProvider` 约定：

- 对象必须有非空字符串 `name` 和可调用的 `analyze(image) -> Mapping`；
- 返回结果必须可严格 JSON 序列化；分析器会做 JSON 往返规范化并保存到 `provider_results` / 报告的 `providers`；
- 执行异常、缺少属性、返回非映射或不可序列化数据时抛 `AnalysisError`，不会静默忽略；
- 提供器只做分析，不修改输入像素；**当前不内置任何提供器**。

### 6.4 蒙版语义与 API

- 蒙版是与图像等宽高的单通道 float32 只读权重图，数值 `[0,1]`：0 不调整，1 完全调整。
- `MaskManager`：`create_rectangular`、`create_linear_gradient`、`create_radial_gradient`、`create_polygon`、`create_brush`、`save`、`load`、`from_provider`。
- 线性渐变：`start` 权重 0，`end` 权重 1；投影超出线段两端时分别保持 0 / 1。矩形区域为 `[left,right) × [top,bottom)`。径向渐变中心 1，到 `radius` 平滑降为 0。多边形顶点需在图像范围内；画笔中心点需在图像内。`feather` 为高斯标准差（像素）。
- 保存为 16 位灰度 PNG / TIFF；加载支持 8 / 16 位 PNG、TIFF、BMP、JPEG、WebP，彩色图按亮度转为权重，忽略 alpha，名称默认为文件名主干。
- 每个节点至多一个蒙版；蒙版保存在节点历史快照中；启停节点、修改参数、重排节点都不会丢失蒙版；撤销 / 重做可恢复设置或移除前的蒙版。

自动蒙版 / 主体识别（第八阶段）：

```python
from ai_photography import (
    AutoMaskPlanner, DirectoryMaskProvider, HeuristicMaskProvider,
    MaskManager, MaskSubject,
)

# 1) 无模型启发式：天空 / 植被 / 暗部前景（黑白只用暗部前景）
sky = HeuristicMaskProvider().predict(photo, MaskSubject.SKY)

# 2) 外部模型 / 手工蒙版：目录里放 sky.png / plant.png / foreground.png / building.png
provider = DirectoryMaskProvider("build/model_masks")

# 3) 自动规划：检测区域 + 只对相应区域的局部节点；建筑需模型，启发式不猜
plan = AutoMaskPlanner(provider=provider).plan(photo, strength=1.0)
for region in plan.regions:                # AutoMaskRegion：key / coverage / method / mask
    print(region.key, region.coverage, region.method)
editor = Editor(photo)
from ai_photography import apply_auto_plan
apply_auto_plan(editor, plan)              # 守卫预检 → 写历史 / 审计
```

也可自行实现 `MaskProvider`（`predict(image, subject) -> Mask`）接 Jetson 等设备上的
分割模型；`MaskManager.from_provider` 校验返回类型与尺寸。`MaskSubject` 包含
`person`、`sky`、`building`、`plant`、`foreground`、`background`、`subject`；自动规划
目前消费 `sky` / `plant` / `foreground` / `building`（其余类别保留给未来）。

**提供器现状**：内置 `HeuristicMaskProvider`（无模型：天空 / 植被 / 前景）与
`DirectoryMaskProvider`（读取外部模型 / 手工蒙版）；**没有内置训练好的语义分割 /
深度 / 主体检测模型或权重**；建筑 / 人物 / 精细天空需用户模型或外部蒙版。自动蒙版
规则、阈值、回退行为与局限见 [docs/auto-masks.md](docs/auto-masks.md)。

### 6.5 训练预留：数据格式与模型接口

**原则**：训练好的模型可以用于分析、评分、生成蒙版、建议编辑参数；不得用于重绘或增删原始照片内容。建议模型只输出工具参数，最终由非破坏性 `Editor` 执行。

`TrainingSample`（`schema_version = "1.0"`）字段：

| 字段 | 说明 |
| --- | --- |
| `sample_id` | `[A-Za-z0-9][A-Za-z0-9._-]{0,63}`；由调用方指定或自动生成 16 位十六进制 id |
| `created_at` / `app_version` | UTC ISO 时间与生成时的 `ai_photography.__version__` |
| `split` | `unspecified` / `train` / `validation` / `test` |
| `source` | `ArtifactRef`：相对路径、SHA-256、宽、高、格式；原图来自 `originals/` |
| `result` | `ArtifactRef`：当前编辑渲染的成片（PNG） |
| `analysis` | `ImageAnalysis.to_dict()` 或自定义 JSON 对象；默认记录原图分析（可含 `AnalysisProvider` 模型输出） |
| `masks` | `MaskAsset` 列表：相对路径、SHA-256、名称、宽高、平均权重 |
| `nodes` | `TrainingNode` 列表（按编辑顺序）：`adjustment.type / params`、`enabled`、`mask`（引用 `masks` 中的路径或 None）；包含已停用节点 |
| `feedback` | `Feedback`：`rating`（1-5 或 None）、`tags`、`notes` |

- `TrainingDataset(root, analyzer=None)` 自动创建目录；加载已有 `samples.jsonl` 的 id，拒绝重复 id；`add_sample(...)` 写出原图 / 成片 / 蒙版并追加索引；`iter_samples()` 逐行校验读取。
- 原始图片来源：存在源文件且后缀受支持时按**原始字节**复制（保留原始位深 / 编码）；无源文件或格式不在支持集合时把 `ImageData` 保存为 PNG。无论哪种方式都记录 SHA-256。
- 同一编辑中多个节点使用权重完全相同的蒙版时只保存一份文件（按蒙版内容去重），节点通过路径引用。
- 结构 / 校验失败抛 `TrainingDataError`；`TrainingSample.from_dict` 会校验版本、字段、JSON 可序列化性、蒙版引用完整性等。
- 数据集以 JSONL + 文件目录保存（`schema_version="1.0"`）；工程数据库使用独立的 SQLite 存储完整工程 / 历史 / 审计。两者通过 `ProjectManager.export_training_sample` 桥接：从工程加载当前编辑器并生成训练样本，不复制完整撤销历史到样本中（完整历史留在工程库；如训练需要全过程轨迹，可在后续版本扩展 schema）。

模型接口现状（仍无训练好的分析 / 推荐 / 语义分割模型）：

| 接口 | 现状 | 用途 | 位置 |
| --- | --- | --- | --- |
| `AnalysisProvider` | 预留接口，无内置实现 | 审美评分、场景 / 光照分类、曝光评估等分析模型 | `ai_photography.analysis.providers` |
| `MaskProvider` | 协议 + 两个无训练权重提供器 + 自动规划 | 人物 / 天空 / 建筑 / 植物 / 前景 / 背景 / 主体蒙版模型 | `ai_photography.masks.providers`、`masks/heuristic.py`、`masks/directory.py`、`auto/planner.py` |
| `AdjustmentRecommender` | 预留接口，无内置实现 | 输出 `AdjustmentProposal`（调整 / 效果 + 可选蒙版 + 置信度 + 理由）的参数建议模型 | `ai_photography.training.interfaces` |

`MaskProvider` 已有可运行的两条路径：启发式（无模型，经典 CV）与外部蒙版目录
（用户模型 / 手工蒙版），并由 `AutoMaskPlanner` 自动选择区域和局部效果；**没有内置
训练好的分割模型 / 权重**，训练由用户实施。`AdjustmentRecommender` 仅定义协议与
`AdjustmentProposal` 数据结构；**没有内置推荐模型、训练循环、自动应用逻辑**。自动
蒙版节点与蒙版可作为训练样本记录（`sample.masks` / `masks/`）；自动蒙版不是 ground
truth，进训练集前建议人工审阅。未来 Agent 阶段可在应用建议前增加内容守卫与人工确认。

### 6.6 内容守卫与审计

**策略模型**（`ai_photography.protection.ContentGuard`）：

- 默认 `allowed_categories = {"adjustment", "effect"}`，默认 `allowed_effect_families = {"tone", "color", "atmosphere", "light"}`；因此当前 8 个已登记调整和 8 个已登记效果全部允许（不会错误地禁止真实后期所需的像素变化）。`SunlightEffect`（light）、`SkyToneEffect` / `FoliageEffect`（color）、`FilmicToneEffect`（tone）都是已登记的非生成式效果；`VibranceAdjustment` 是普通 color 调整；它们仍不是"生成 / 替换内容"的许可。
- 拒绝顺序：先检查结构性 / 生成式（操作声明 `effect_family` 属于 `structural / geometry / warp / object_edit / content_edit` 或 `generative / repaint / inpainting / outpainting / content_generation / synthesis`，或实例带有 `modifies_structure` / `generative` / `uses_generative_model` 标志）；再检查 `category` 与 `effect_family` 是否在允许集合；最后检查对象是否为**已登记**的调整 / 效果实例（`is_registered_operation`）。
- 未通过 `@register_adjustment` 登记的自定义 `Adjustment` 子类默认被拒绝，即使它声明 `effect_family="tone"`。`allow_structural_changes` / `allow_generative_edits` 默认 False；即使显式打开，也必须同时放开对应类别并通过注册表登记，才可能被放行（当前没有任何此类登记）。
- 守卫是**策略层**：它依据注册表与操作自报元数据执行拒绝，不做像素级 / 语义级内容鉴定，也不识别"某个已登记调整被恶意改写为生成式实现"的情况；可信的编辑工具集合由代码审查与注册表保证。

**执行位置**：

- `Editor.add_adjustment` / `Editor.set_adjustment` 在改变状态前调用守卫；被拒时写一条 `allowed=False` 审计记录并抛 `ContentPolicyError`（`decision` 字段带原因与策略名），节点、历史与渲染结果保持不变。
- `ProjectManager.create_project` / `save_editor` 对全部历史节点按当前守卫重新检查；`load_editor` 通过 `Editor.restore` 再次检查历史节点。对已保存工程换用更严格策略加载时，包含不允许操作的工程会被拒绝。
- 底层 `Pipeline` 是纯渲染 API，不执行守卫；直接构造 `Pipeline` / `AdjustmentNode` 可绕过策略，因此不应作为对外编辑入口。

**审计日志**（`AuditEntry` / `AuditLog`）：

| 字段 | 说明 |
| --- | --- |
| `sequence` | 当前编辑器内从 1 递增；恢复工程时保留原序号，后续追加继续递增 |
| `timestamp` | UTC 时间（ISO 字符串存储） |
| `action` | `add_adjustment` / `set_adjustment` / `set_enabled` / `set_mask` / `clear_mask` / `remove_adjustment` / `move_adjustment` / `reset` / `undo` / `redo` |
| `allowed` / `policy` / `detail` | 是否允许、策略名、操作说明或被拒原因 |
| `node_id` / `operation_type` / `display_name` / `category` / `effect_family` | 相关节点与操作元数据；重置 / 撤销 / 重做等无单一操作时可为 None |
| `params` | 操作参数（严格 JSON 对象）；无参数 / 无法序列化的自定义操作回退 None |
| `region` | `{"scope": "full_image", "mask": None}`、`{"scope": "mask", "mask": {"name", "width", "height", "coverage"}}`，以及生命周期动作的 `history` / `full_image` 作用域 |

- 每次成功的状态变更（含启停、设置 / 移除蒙版、移动、重置、撤销、重做）都会追加一条 `allowed=True` 记录；被拒绝的添加 / 修改尝试也会留下 `allowed=False` 记录。
- 审计是只追加的：撤销 / 重做不会删除或回滚记录；`Editor.audit_entries` 返回只读元组。`describe()` 返回 `policy` 与 `audit_length`。
- 审计只记录元数据、参数与区域摘要，不保存像素；不记录蒙版权重本身（工程中另有 16 位 PNG 文件）。
- 审计随工程保存到 SQLite `projects.audit_json`，加载时恢复并继续追加。它不是独立的审计库，也没有签名 / 哈希链等防篡改机制；拥有数据库写权限的人可以修改审计内容。多用户身份、审批流、区域授权数据库属于后续规划。

### 6.7 SQLite 工程持久化

**目录与数据库**：

```text
<root>/
├── projects.db                       # SQLite（PRAGMA user_version = 1）
└── projects/<project_id>/
    ├── original.<ext>                # 原图副本（.jpg/.jpeg/.png/.tif/.tiff/.bmp/.webp）
    └── masks/<digest>.png            # 16 位蒙版，按内容摘要寻址去重
```

SQLite 表：

| 表 | 内容 |
| --- | --- |
| `projects` | id、名称、创建 / 更新时间、生成时应用版本、原图相对路径与 SHA-256、原图像素摘要、宽高 / 格式 / 位深、当前历史索引、审计 JSON |
| `history_entries` | `project_id`、`position`、动作说明、时间戳、节点快照 JSON（`nodes_json`，含节点 id、enabled、调整 / 效果参数与蒙版摘要引用） |
| `exports` | 自增 id、`project_id`、成片绝对路径、SHA-256、宽高、质量、导出时间 |

**保存内容**：

- **原图副本**：创建工程时若源文件存在且后缀受支持，按原始字节复制（保留 16 位 / 编码）；否则把内存 `ImageData` 保存为 8 位 PNG。原图文件本身不被修改。工程只保存原图副本，不依赖外部源文件路径即可重新加载。
- **完整历史**：保存 `HistoryEntry` 的全部时间线（包括当前失效的重做分支）与当前索引；加载后节点、可撤销 / 可重做状态、时间戳均恢复，接着可以继续编辑或重做。
- **蒙版**：对历史中每个带蒙版的节点，把蒙版保存为 16 位 PNG（文件名是 16 位量化权重的 SHA-256 摘要）；节点快照记录 `{"digest", "name"}`。同一内容只存一份文件；保存后清理不再被任何历史状态引用的旧蒙版（尽力而为）。
- **审计**：完整 `AuditLog`（含被拒记录与序号）存入 `projects.audit_json`，加载后恢复并继续递增序号。
- **导出记录**：`export_project` 默认先保存当前状态，再通过 `Editor.export` 导出成片，并在 `exports` 表记录绝对路径、SHA-256、尺寸、质量、时间；成片文件本身留在用户指定路径，不会复制进工程目录。删除工程不会删除成片文件或训练数据集文件。

**完整性校验与恢复**：

- 加载时校验：原图文件 SHA-256（精确字节）、8 位量化像素摘要与尺寸（检测同尺寸不同图 / 位深量化差异）、每份蒙版文件的 16 位量化内容摘要与尺寸、历史位置连续性与 JSON 结构、审计 JSON 与序号、历史索引范围。任一校验失败抛 `ProjectDataError`，不会返回半加载编辑器。
- 保存 / 导出 / 加载时校验编辑器原图与工程记录一致（尺寸 + 8 位量化像素摘要）；一个工程只能保存同一张原始照片的编辑，不能用不同照片的编辑器覆盖工程。
- 节点反序列化只接受注册表中已登记的类型；恢复前通过当前 `ContentGuard` 重新检查全部历史节点。
- `delete_project(project_id, delete_files=True)` 删除数据库记录（历史 / 导出记录级联删除）并默认删除工程工作目录；`delete_files=False` 只删记录、保留目录。该操作不可恢复。
- 数据库结构版本通过 `PRAGMA user_version` 管理（当前为 1）；打开更高版本数据库会抛 `StorageError`，不会尝试降级写入。

**当前限制**：

- `ProjectManager` 每个实例持有一个 SQLite 连接，不是线程安全的，也不支持多进程并发写；未实现锁 / 冲突合并。
- 数据库未加密；工程目录中原始图片与蒙版是明文件。
- 导出记录保存绝对路径，移动成片文件后记录不会自动更新；不监视外部文件变化。
- 篡改检测覆盖原图文件与蒙版内容摘要、历史 / 审计结构；若有人直接改写 SQLite 中仍然合法的 JSON（例如修改参数或删改审计条目），当前没有签名 / 哈希链可证明其被篡改。
- 没有用户身份、权限或审批流；内容策略由创建 `ProjectManager` / `Editor` 时的 `ContentGuard` 决定，不随工程保存策略配置。

### 6.8 Agent 工具调用协议（第五阶段）

- **工具定义**：`ToolSpec(name, description, parameters, handler, read_only, requires_confirmation, category)`；`parameters` 是顶层为 object 的受控 JSON Schema 子集。注册时校验工具名（`^[a-z][a-z0-9_]{1,63}$`）、描述、schema 与标志；`read_only=True` 与 `requires_confirmation=True` 互斥。schema 使用自研校验器（`validation.py`），支持 object / array / string / number / integer / boolean / null、`properties` / `required` / `additionalProperties(bool)` / `items` / `enum` / 数值范围 / 字符串长度与正则 / 数组长度 / `default`；出现 `$ref` / `anyOf` / `oneOf` 等未支持关键字会在注册时直接拒绝，避免约束被静默忽略。
- **调用载荷**：`parse_tool_calls()` 接受 OpenAI / DeepSeek 的 `tool_calls` 列表、含 `tool_calls` 的聊天消息字典、单个调用字典（`{"name","arguments"}` 或 `{"id","type":"function","function":{...}}`）及空列表；`function.arguments` 支持 JSON 字符串或对象；解析结果做严格 JSON 规范化（元组 → 列表，拒绝 NaN / 无穷大与非 JSON 值）；重复的非空调用 id 会被拒绝。格式损坏在解析阶段抛 `ToolCallError`；工具级错误不抛异常。
- **执行顺序**：按调用出现顺序执行（`execute_calls` / `handle_tool_calls`）；单个失败不会中止后续调用。每个调用依次：查找工具 → 顶层可选 `null` 视为省略 → JSON Schema 校验 → 确认门控 → 调用 handler → 校验返回值可严格 JSON 序列化 → 返回 `ToolResult`。未知工具、参数错误、未确认、内容守卫拒绝或 handler 异常都会变成 `ok=False` 的结构化结果。
- **错误码**：`tool_not_found`、`invalid_arguments`（schema 校验或目录 / 蒙版 / 节点 / 枚举 / 范围错误）、`confirmation_required`、`content_policy_denied`（`ContentPolicyError`）、`execution_error`（其他 handler 异常，含 `SourceOverwriteError` 等）、`invalid_tool_call`（仅解析阶段）、`invalid_tool_definition`（注册阶段）。`ToolResult.error` 携带 `code / type / message`；工具消息 content 是包含 `tool / ok / result / error` 的严格 JSON。
- **确认门控**：`export_image`、`export_project`、`delete_project` 标记 `requires_confirmation=True`。`confirmed=False`（默认）时不调用 handler，返回 `confirmation_required`，不写文件 / 不删工程；`confirmed=True` 只表示宿主 / 用户已授权，工具层不弹窗、不做交互确认。`execute_calls(...)` 的 `confirmed` 是整批开关；若需逐个审批，应逐个 `execute_call`。`export_image` 也不能覆盖原图（由 `Editor.export` 的 `SourceOverwriteError` 保护，错误在工具结果中返回）。
- **编辑工具语义**：`add_adjustment` 省略参数用默认值；`update_adjustment` 只更新给定字段（其余保留当前值），只允许同类型更新；`mask` 用 JSON 描述（矩形 / 线性渐变 / 径向渐变 / 多边形 / 画笔），由 `build_mask_spec` 转为不可变 `Mask`，尺寸自动取原图；`set_enabled` / `remove_adjustment` / `move_adjustment` / `set_mask` / `clear_mask` / `reset_editor` / `undo` / `redo` 直接映射 `Editor` 公开方法。所有编辑仍由 `Editor` 经过内容守卫并写入审计；工具层不绕过守卫，也不直接改像素。
- **返回值约定**：只读工具返回状态 / 分析 / 历史 / 审计；编辑工具返回新节点 id、当前历史位置、审计条数等，便于模型决定下一步；`get_history` 以当前历史位置为中心返回窗口，`get_audit_log` 返回最近 N 条并支持只看被拒尝试；`analyze_image` 可分析 `original` 或 `current`，可选直方图与提供器；`export_image` / `export_project` 返回绝对路径、SHA-256 等；`record_training_sample` 返回样本 id、split、节点类型与数据集索引路径。大型输出（`list_operations`、`analyze_image(include_histograms=True)`、审计 / 历史窗口）由模型按需选择，未做 token 预算裁剪。
- **工具目录与蒙版**：`list_operations` 从已登记操作生成（`operation_catalog()`），包含 18 种操作的参数 schema、范围、默认值、说明与 5 种蒙版 kind 字段；新增已登记操作若未补充工具参数 schema，`list_operations` 会报错而不是静默缺少（测试保证当前 18 种全覆盖）。`build_adjustment` 在 schema 校验后调用 `adjustment_from_dict` 并 `validate()`，因此核心层参数校验仍会执行；曲线 x 重复、曲线缺端点补全等语义与 Python API 一致。
- **安全边界**：工具层是**受信任代码的调用协议**，不是安全沙箱。内置工具只暴露非生成式操作与工程 / 训练记录；`ContentGuard` 是策略层，不做像素级结构取证，直接调用底层 `Pipeline` 或注册任意自定义 handler 仍可绕过。自定义工具由调用方负责审查；`confirmed=True` 的导出 / 删除路径应由宿主在确认前展示给用户；`delete_project` 会删除工程目录（原图副本与蒙版），不会删除成片与训练数据文件。工具返回 / 参数错误可能包含路径与内部错误信息，不应直接暴露给不可信远程用户。
- **风格工具（第六 / 七阶段）**：`list_looks` 返回 8 个预设与偏好字段；`apply_look` 接受 `look` / `strength` / `preference`，在工具内校验后调用风格系统；`apply_look` 先做守卫预检，被拒时返回 `content_policy_denied` 且不留下部分节点；成功时每个展开节点单独写入审计与历史，返回值包含 `node_ids`、`operations`（实际参数）、`preference` 与历史 / 审计位置。`add_adjustment` 支持 `filmic_tone` / `vibrance` 以及 `sunlight` / `sky_tone` / `foliage`；`sky_tone` 建议配蒙版（工具层不强制，但无蒙版会影响整图）。
- **未包含**：LLM 客户端、流式响应、对话管理、自动工具选择、重试 / 回退策略、并行工具执行、token 预算 / 截断、工具调用审批 UI、审计里的工具调用来源（当前只记录编辑动作，不记录哪次 LLM 调用触发）；审美学习与训练也不包含。当前工具调用为单进程、非线程安全；调用期间不要并发修改同一 `Editor` / `ProjectManager`。工具层不提供跨文件 / SQLite 事务：例如 `export_project` 若在成片写出后数据库记录失败，文件可能已存在（工具返回错误）；`save_project` / `create_project` 等写入失败时也可能留下部分状态，需由宿主检查结果并处理。

### 6.9 风格系统与真实感边界（第六阶段）

**目标**：让“大胆但真实、柔和不油腻”的后期可调、可复现、可审计，并让用户的不同偏好（更鲜活 / 更高对比 / 更暖 / 更绿 / 更有阳光感）有明确入口；同时不越过“真实照片、真实后期”的内容边界。

- **风格 = 配方，不是模型生成**：`LookPreset` 只是基础参数表；`apply_look` 将其展开为普通调整 / 效果节点（曝光、白平衡、胶片柔调、自然饱和度、植被、黄金时刻、阳光、柔光）。没有风格向量、没有审美模型、没有图像生成；结果完全由参数与输入决定。
- **力度与偏好**：`value = clamp(base × strength + bias)`；`strength ∈ [0, 1.5]`，六维偏好各 [-0.5, 0.5]。偏好可正可负；接近 0 的节点省略。同一预设 + 同一偏好 + 同一输入在相同版本下可复现。
- **预设（8 个）**：`natural`（克制）、`vivid`（鲜明）、`rich`（浓郁）、`golden`（暖阳）、`cinematic`（电影，偏冷阴影 + 暖光）、`airy`（通透明亮）、`dramatic`（戏剧，大胆但柔和）、`filmic`（胶片柔调，最柔和 / 哑光）。它们是起点，不是审美标准；`dramatic` / `rich` 仍比 `natural` / `filmic` 更有层次与冲击，但都经过抬黑 / 托阴影 / 高光肩部保护；需要按图调节力度或偏好。
- **第七阶段为什么改**：用户反馈旧版“不够柔和、太多死黑、画面过于油腻”。旧版 `rich` / `dramatic` 用硬对比 + 负阴影 + 全局饱和度；新版改为 **胶片柔调 + OKLab 自然饱和度**，并降低黄金时刻 / 阳光 / 柔光强度。完整调研、公式、指标与局限见 [docs/research/perceptual-soft-looks.md](docs/research/perceptual-soft-looks.md)。
- **胶片柔调 `FilmicToneEffect`**：逐像素高光肩部 + 温和中段对比 + 阴影托举 + 黑位抬升 + 高光降彩度 + 柔和色域压缩。**没有空间模糊 / 局部对比**，因此不会像局部 tone mapping 那样产生光晕；纯黑落到黑位（不落 0），纯白落到柔和白（不硬截到 1）。参数：`strength` [0,1]、`black_lift` [0,0.15]、`shadow_lift` [0,1]、`highlight_rolloff` [0,1]、`contrast` [-0.8,0.8]、`highlight_desaturation` [0,1]。
- **自然饱和度 `VibranceAdjustment`**：在 OKLab 感知空间调整彩度；低 / 中彩度提升多、高彩度克制；约 55° 暖色 / 肤色带受保护；保持感知亮度与色相；越界只收缩彩度，不逐通道硬裁剪；`amount` [-1,1]、`warm_protection` [0,1]。它取代预设中的普通饱和度，也用于解释为何高饱和偏好不再容易“油腻 / 荧光橙”。
- **原子预检**：`apply_look` 在添加任何节点前先用 `editor.guard.evaluate` 检查全部操作；任一个被策略拒绝就整体抛 `ContentPolicyError`，不留下半套风格、不写部分审计。预检通过后仍逐个 `Editor.add_adjustment`，每个节点进入历史、审计、工程与训练样本。
- **程序化阳光 `SunlightEffect`**：数学上是在指定归一化中心叠加径向核心亮区 + 宽光晕 + 可选确定性角度光束，用 screen 方式提亮已有像素；不绘制太阳圆盘、云或新增纹理。它可以让“太阳不亮”的画面更有阳光感，但不会真的插入一个太阳实体；新版预设使用更大半径（0.55）与更克制的强度，并降低暖色叠加，避免“发黄 / 油腻”。
- **天空色调 `SkyToneEffect`**：只对已有像素做 HLS 压深、蓝 / 青深蓝化、增饱和与地平线暖色辉光。**不是天空替换**：不会生成新云、改变云层结构或替换天空内容；它需要天空区域蒙版（线性渐变 / 多边形 / 未来训练好的 `MaskProvider` 天空分割）；无蒙版时会作用于整图（相当于整体冷调压暗），仅适合明确的整体调色意图。
- **植被增强 `FoliageEffect`**：按 HLS 色相带 + 饱和度置信度选择性作用于黄绿 / 绿色（中心 100°，35° 内全效、70° 外为 0），向绿色牵引并增饱和、可选压深；橙 / 红 / 蓝 / 灰基本不动。它是颜色增强，不改变叶片 / 树木结构，也不新增植物。预设中使用更温和的 `lushness=0.62` / `deepen=0.28`。
- **“加太阳 / 改天空 / 树更绿”的边界**：实现为**光照叠加、已有天空调色、已有植被增强**，仍然满足“不生成式重绘、不凭空增删或替换物体/内容”的核心原则。真正的天空替换、凭空添加太阳实体、云层生成、局部内容生成等属于**内容编辑 / 生成式**范围，当前 `ContentGuard` 会拒绝，仓库也不提供此类工具；若使用者明确要求放宽核心原则，需要单独讨论并修改原则、守卫、审计与真实感验证，不能伪装成普通效果。
- **训练衔接（Jetson 等）**：新效果都是普通已登记操作，`TrainingSample` / `TrainingDataset` / 工程 / 审计自动记录其节点参数；训练样本中不单独存 look 名称与偏好对象，但节点参数可完整还原实际编辑（需要显式 look / 偏好标签时可在 `Feedback.tags` 中记录，或在确定训练目标后升级 schema）。训练好的天空 / 植被分割模型通过 `MaskProvider` + `MaskManager.from_provider` 生成蒙版；分析 / 建议模型分别通过 `AnalysisProvider` / `AdjustmentRecommender` 接入；**模型训练、权重与审美学习不在本仓库**。
- **当前限制**：预设有意保持为全局配方，不自动生成局部蒙版；自动局部蒙版由第八阶段 `AutoMaskPlanner` 另行提供（见 6.14 与 `docs/auto-masks.md`），预设本身仍不自动选 look / 自动调偏好 / 自动评估审美；没有跨图一致性；强风格仍会提高通道裁切与饱和度，需要按图控制力度；没有真实感检测模型（例如“是否加了不存在的太阳”）；`SunlightEffect` 的高光叠加在极亮图上效果会被压缩（screen 保留高光）；天空调色对非蓝色 / 阴天天空的“变蓝”能力有限（它只调色，不换云）；第七阶段的柔化是**文献 / 实践驱动的工程先验**，不是经过心理物理实验验证的完整 HVS 模型，也没有做跨设备 / 跨人群的审美验证。自动蒙版受启发式 / 模型精度限制（见 6.14 与 `docs/auto-masks.md` §7）。

### 6.10 内容真实性保护（当前阶段做到了哪一步）

- ✅ 不调用任何生成式模型；没有重绘、扩图、物体增删、几何变形、内容感知填充、天空替换等工具。
- ✅ 公开的编辑操作只有明暗 / 色彩 / 曲线 / HSL 调整、自然饱和度与十种传统氛围 / 光照 / 场景色彩 / 影调效果；全部作用在原始像素上。蒙版只是权重；辉光来自图像自身亮部；薄雾是程序噪声权重与颜色叠加；空气透视是纵向代理混合；程序化阳光是径向光照叠加（不绘制太阳 / 云等实体）；天空色调是已有天空像素的压深 / 深蓝化 / 地平线暖光（不换云、不生成天空）；植被增强是已有黄绿 / 绿色的选择性增强（不增删植物）；胶片柔调只是逐像素的亮度曲线与色度压缩（不改结构 / 不增删内容）；自然饱和度只是在 OKLab 中改变已有像素的彩度（不改亮度结构 / 不生成内容）；清晰度只在已有像素的亮度上做局部明暗对比（不是超分 / 恢复失焦 / 背景虚化 / 细节生成）；冷暖分离只在 OKLab 中给已有像素叠加阴影 / 高光色度（不生成光源 / 窗光 / 霓虹 / 夜景 / 亮度结构 / 内容）。
- ✅ 风格系统（8 个预设 + 力度 + 6 维偏好）只是确定性参数配方，展开为普通节点；`apply_look` 先做内容守卫预检，任一节点被拒绝则整体不应用，不留下部分节点；所有节点仍写入历史 / 审计 / 工程 / 训练样本，不绕过内容守卫、不生成或替换内容。
- ✅ 自动蒙版与局部规划（第八阶段）只决定已有非生成式效果作用在哪些已有像素上：启发式 / 外部模型 / `MaskProvider` 只产出蒙版权重，不生成或改写图像内容；`apply_auto_plan` 先做内容守卫预检，失败不留下部分节点 / 审计；自动方案黑白保持黑白、不自动上色、建筑不猜；自动规划是确定性规则，不接 LLM、不学习审美、不自动选风格；用户照片不会被上传或用于训练（除非用户显式记录训练样本并由自己训练）。
- ✅ 第十阶段原语（`ClarityEffect` / `SplitToneEffect`）只是已有像素的明暗 / 色度运算：clarity 不生成细节、不虚化、不超分；split-tone 不新增亮度、不生成光源 / 窗光 / 霓虹 / 夜景，也不改变结构；两者都经过 `Editor` / `ContentGuard` / 审计 / 历史 / 蒙版 / 工程 / 训练样本链路，默认策略未放宽；split-tone 默认会染色单色图，文档明确不要与黑白 / mono 基底组合。
- ✅ 原图对象只读；导出路径不能与原图相同（路径别名与已存在硬链接也受保护）；创建工程只复制 / 保存原图副本，不修改源文件。
- ✅ `ContentGuard` 在 Editor 与 ProjectManager 入口默认拒绝未登记、结构性、生成式操作；被拒尝试不会改变节点 / 历史 / 渲染结果，但会留下 `allowed=False` 审计记录。
- ✅ 只追加审计记录每次操作的动作、节点、操作类型、类别、效果类别、参数、作用区域与允许状态；随工程保存并可恢复；撤销 / 重做不会删除审计。
- ✅ 操作历史记录动作、参数、顺序与蒙版；训练数据记录器只读原图、复制原图字节，不修改原图；工程加载校验原图 / 蒙版摘要与历史 / 审计结构。
- ✅ 分析器与训练记录器显式校验输入 / 输出与 JSON 合法性；不静默吞掉提供器或数据错误。
- ⚠️ 尚未实现：像素级 / 语义级结构变化检测、基于用户身份与授权区域的策略、审批流、防篡改审计账本；当前 `ContentGuard` 是基于注册表与操作元数据的策略层，审计可被数据库写权限修改。详见 6.6 与 6.7 的限制说明。
- ⚠️ **明确不做（当前原则下）**：真正的天空替换 / 云层生成、凭空添加太阳圆盘或物体、生成式重绘 / 扩图 / 内容生成、局部光斑绘制、几何变形等改变原始内容的能力；第六阶段的"阳光 / 天空 / 植被"只是光照与色彩层面的非生成式增强，不改变内容身份。若未来用户明确要求放宽核心原则，必须先修改项目原则、`ContentGuard` 策略、审计与真实感验证，而不是把内容替换伪装成普通效果。

### 6.11 历史记录

- 历史是 `HistoryEntry(action, timestamp, nodes)` 时间线；`nodes` 是完整不可变节点快照（调整 / 效果、参数、enabled、可选蒙版）。
- 撤销 / 重做只移动索引；修改参数、启停、设置 / 替换 / 移除蒙版、重排后都从原图重新渲染，结果可复现。
- 撤销后做新编辑会删除重做分支。
- 历史在 `Editor` 内存中；通过 `ProjectManager.save_editor` / `create_project` 保存到 SQLite 后，可连同重做分支与当前索引完整恢复（`Editor.restore` / `History.from_entries`）。审计日志独立于历史，不随撤销回退。
- 训练数据集记录的是**记录时刻**的编辑状态，不会随后续撤销改变（已成片、已保存的样本不受影响）；完整撤销历史请从工程库读取。

### 6.12 图像 I/O 细节与当前限制

- 读取：OpenCV 解码，转为 float32 sRGB；OpenCV 默认按 JPEG EXIF 方向调整像素方向（开发中实测过 orientation=6 的 JPEG），但**导出不保留 EXIF / ICC / XMP 元数据**。
- 色彩：仅支持 sRGB 编码与 Rec.709 亮度权重，不做 ICC 色彩管理；广色域照片按 sRGB 数值处理。
- 位深：可读取 8 / 16 位；内部 float32；成片导出固定 8 位；蒙版保存 16 位灰度。训练样本与工程的原图在可复制时保留原始文件，成片为 8 位 PNG。
- 格式：成片支持 JPG/JPEG、PNG、TIFF、BMP、WebP；不解析 RAW、HEIF/AVIF、GIF；多页 TIFF 不逐页处理。
- 编辑器、数据集记录器与工程管理器都不是线程安全的，也未做多进程写入协调。
- 高光余量只在单次渲染内部保留，最终裁剪并量化为 8 位；当前不是 HDR / RAW 工作流。
- 分析中的锐度 / 噪声是启发式指标，受分辨率、内容、压缩影响，不应当作绝对质量结论；冷暖 / 主色相 / 饱和度也只是统计描述。
- 训练数据仅提供记录与接口，不包含训练算法、标签质量审核或数据清洗工具；工程存储不包含云同步或数据库加密。
- 内容守卫的判定基于操作类型与声明元数据；直接调用底层 `Pipeline` / `AdjustmentNode` 可绕过守卫（仅应作为内部渲染 / 测试 API）。
- 工具调用层与 `Editor` / `ProjectManager` 同进程、非线程安全；它不是安全沙箱，也不限制自定义 handler 的行为。`list_operations`、`analyze_image(include_histograms=True)`、完整历史 / 审计输出未做 token 预算，接入 LLM 时应按需选择参数或截断；工具错误信息可能包含本地路径与内部异常文本。

### 6.13 算法与性能优化

第三阶段基础功能跑通后做了一轮针对性优化（保持公开 API 与视觉语义不变，全部测试通过）：

1. **直方图 / 分析**：用整数分箱 + `np.bincount` 替代 `np.histogram`；色相直方图同理；通道裁切占比用显式布尔或 + `count_nonzero`；分析数据结构不变。
2. **HSL**：RGB ↔ HLS 改用 OpenCV 向量化转换（输出与优化前最大差异约 3e-7）；权重计算仍用 NumPy。
3. **曲线**：PCHIP 结果缓存为 16385 点查找表，应用时用向量化索引查表，替代逐像素 `np.interp`；高光余量平移逻辑保持不变。
4. **大半径辉光**：`SoftGlowEffect` 的大 sigma 先用面积插值降采样、在低分辨率做高斯模糊、再线性插值放大；半径 0.03 的常规 sigma 直接使用 OpenCV 可分离高斯模糊。
5. **薄雾**：低分辨率随机噪声源按（宽高比, seed）通过 `lru_cache` 缓存，再插值到原图尺寸；渲染重复调用时无需重新生成随机场。
6. **模型 / 数据接口**：分析器与训练记录器只做轻量 JSON 规范化与文件哈希，不引入模型运行时依赖。
7. **第六阶段风格效果**：`SunlightEffect` 为向量化径向光照（无高斯模糊、无随机数）；`SkyToneEffect` / `FoliageEffect` 复用 OpenCV HLS 向量化转换；风格预设展开为 3–8 个普通节点，不引入模型推理。4.2MP 图像在普通 CPU 上为秒级；Jetson / 树莓派需按实机评估，建议批量离线处理。
8. **第七阶段感知柔化**：`FilmicToneEffect` 是纯逐像素亮度曲线（无空间滤波）；`VibranceAdjustment` 的 OKLab 转换把 `(H,W,3)` 摊平为 `(N,3)` 做矩阵乘法，比堆叠矩阵乘法快一倍以上，4.2MP 单次自然饱和度约 2.0 s；`golden` 7 节点在 4.2MP 花照上约 6.2 s，1.2MP 合成风景 `golden` 约 1.3 s（本机 CPU 参考）。无 GPU / 模型推理依赖；仍然建议离线批处理。
9. **第八阶段自动蒙版**：启发式把图像缩到长边 ≤ 720 再计算（HLS / 亮度 / 连通域 / 形态学 / 小半径模糊），再双线性放大；天空 / 植被 / 前景 3 个蒙版合计通常快于渲染本身（未做系统基准）。4.2MP 黑白建筑自动方案实测约 4 s、4.2MP 花照自动方案约 5 s（含读写 / JPEG 导出，本机 CPU）；1.2MP 合成风景自动方案约 2 s。**未做 Jetson / 树莓派基准**；未来模型推理耗时取决于用户模型，不在本仓库。无新增依赖。
10. **第十阶段原语**：`ClarityEffect` 在 `sigma > 24px` 且短边 ≥32 时走“面积降采样 → 小图高斯 → 双线性回采”近似低通，避免 12MP 全分辨率大高斯十几秒到分钟级（规格字面直接高斯 4000×3000、radius 0.02 约 11.6s、radius 0.04 约 35.2s；当前实现 12MP 单节点约 3–6s，1200×800 约 0.1–0.7s；本地验证中 1773×2364 / 2508×1672 / 1200×800 分别在约 0.3–0.7s / 0.3–0.4s / 0.1s 量级）。`SplitToneEffect` 是逐像素 OKLab 加色：1024×768 `strength=1` 约 0.6s，4.2MP 约 1.5–2.0s，12MP 约 20s 量级（本机 CPU 预审记录；本地验证中花照约 1.5–2.0s）。**未做 Jetson / 树莓派基准**；测试中不做时间断言；无新增依赖。

参考测量（同机、1200×800 合成演示图、重复测量取最短时间；不同硬件会不同，测试中**不做时间断言**）：

| 操作 | 优化前参考 | 优化后参考 | 说明 |
| --- | --- | --- | --- |
| 分析（含直方图 + 统计） | 约 247 ms | 约 112 ms | `bincount` 直方图与向量化统计 |
| HSL 全局饱和度 + 明度 | 约 232 ms | 约 53 ms | OpenCV HLS 转换 |
| 曲线（主曲线 + R 通道） | 约 307 ms | 约 42 ms | 16385 点缓存 LUT |
| 7 节点完整渲染（基础 + 第二阶段） | 约 992 ms | 约 613 ms | 上述优化叠加 |
| 大半径柔光辉光（σ≈200 px） | 约 5182 ms（全分辨率高斯基准） | 约 46 ms | 降采样模糊 |
| 黄金时刻 `GoldenHourEffect(0.3)` | — | 约 244 ms | 含线性光转换，仍是较重的单效果，后续可继续优化 |
| 自然饱和度 `VibranceAdjustment(0.35)`（4.2MP 花照） | 约 3670 ms（摊平前） | 约 1970 ms | OKLab 往返 + 逐像素彩度；按 `(N,3)` 矩阵乘法优化 |
| 胶片柔调 `FilmicToneEffect(1.0)`（4.2MP 花照） | — | 约 1300 ms | 纯逐像素曲线；无模糊 / 无局部对比 |
| `golden` 预设 7 节点（4.2MP 花照） | 约 9950 ms（优化前初版） | 约 6230 ms | 含 OKLab、阳光、柔光等；普通 CPU |

> 优化前数字来自优化前同一台机器、同一张合成图的基准记录；仅用于展示相对改善，不是性能保证。

### 6.14 自动蒙版与局部规划（第八阶段）

- **两条路径**：`HeuristicMaskProvider`（无模型：天空 / 植被 / 前景暗部；黑白只用暗部前景）与 `MaskProvider` / `DirectoryMaskProvider`（外部模型 / 手工蒙版）；`AutoMaskPlanner` 优先用模型蒙版，缺类别按开关回退启发式（建筑不猜），黑白不套颜色局部效果。
- **保守规则**：覆盖率阈值（天空 4–80%、植被 2–70%、前景 3–85%、建筑 3–80%）；没有可靠区域就不套蒙版；全局基底先消除死黑 / 硬高光，局部托举只加温和一档（`shadows=+0.24`）；建筑只走模型（`highlights=-0.28`）。
- **计划是一等对象**：`AutoEditPlan` 包含 `regions` / `steps` / `skipped`，可 `describe_lines()`（中文摘要）、`to_dict()`（严格 JSON，不含原始数组）、保存蒙版、`--dry-run` 预览；`apply_auto_plan` 先做内容守卫预检，再逐节点写入历史 / 审计；自动方案就是普通节点 + 蒙版，进入工程与训练样本。
- **真实照片验证**：黑白建筑自动方案 32.35% 死黑 → 0%，P05 0.0084 → 0.0784，建筑 P95 0.4947 → 0.5255（比全局方案 0.5765 更克制）；花照 6.98% → 0%，彩度 0.1111 → 0.1168；合成风景天空 27.7% / 植被 5.8% / 前景 19.1%。详见 [docs/auto-masks.md](docs/auto-masks.md) §6。
- **边界**：自动规划是确定性规则，不是 LLM / 审美模型；启发式不是语义分割（亮山脊可能被并入天空、绿色墙面可能被当植被、暗部前景包含深色背景、建筑 / 人物无启发式）；模型路径未内置真实模型，只经过 stub / 外部蒙版 / 真实 `--mask-dir → --provider-dir` 闭环验证；Stage 11 本地浏览器调色台硬化已在工作区接入自动方案摘要与预览 / 导出（尚未提交 / 交付，仅本机、启发式无模型）；没有 Agent 自动蒙版工具；`mono` 预设未添加。
- **入口**：`main.py auto`、`examples/auto_mask_workflow.py`、`AutoMaskPlanner` / `auto_plan` / `apply_auto_plan`；本地未入库的命令行交互台 `build/console/cli_studio.py` 有 `3) 自动蒙版方案`；交接与进度见 `HANDOFF.md` / `PROGRESS.md`。

### 6.15 参考驱动的子风格与约束（第九阶段）

- **为什么不是“摄影师预设”**：用户明确这些账号是视觉参考库，不是参数标签源。因此
  本阶段先抽取**操作逻辑**（暗部过渡、清晰度分配、冷暖面积、色彩层次 / 硬边 /
  反射）与可测代理量，再按子风格 ID 做本地参考集校准；没有把 Rui Palha / Leiter /
  Webb 等名字写成预设，也没有把参数当作 artist ground truth。
- **参考库**：9 个来源；区分 personal / joint / memorial / foundation / platform；
  `saul_leiter_instagram` 是纪念页，`saul_leiter_foundation` 是官方档案；
  `alex_webb` 是联合账号；`pure_street_photography` 是平台。源链接与版权 / 使用
  注意见 `substyles/references.py` 与 [docs/substyles.md](docs/substyles.md)；
  仓库不保存 / 下载 / 转载作品图像。
- **7 个子风格**：`mono_quiet`、`mono_light_street`、`color_reflective_layers`、
  `clarity_asymmetry`、`night_cold_warm`、`night_cyan_orange`、`complex_color_layers`；
  全部 `constraints_only`，没有执行配方 / 预设 / 新效果。
- **52 个度量**：`StyleProfile` 三组——`ToneProfile`（亮度分位、死黑、暗部 / 高光
  面积与跨度、裁切、熵）、`ClarityProfile`（细 / 粗尺度细节、明度带分布、中央 /
  外围、蒙版内外比）、`ColorProfile`（OKLab 彩度、冷暖面积 / 平衡、暖高光 / 冷阴影、
  色相熵、单色）；`max_side=1024` 归一化；暖 / 冷 / other / neutral 与色相区间是
  工程近似；详见 [docs/substyles.md](docs/substyles.md) §4。
- **校准与检查**：本地参考图目录 → 观测包络 `substyle-calibration/1`（min / max /
  均值 / 总体标准差 / 四分位；布尔一致值；缺蒙版 / 小样本提醒）→ 候选检查
  `pass` / `fail` / `partial` / `unknown`。`clarity_asymmetry` 需要“应更清晰区域”
  蒙版；缺蒙版不会被判通过。校准文件不记录路径 / 图片 / 哈希；保存原子写入、
  读取严格校验；检查要求相同 `max_side`。
- **边界**：Stage 10 已提供可配蒙版的 `ClarityEffect` 与 `SplitToneEffect` 原语（见
  [docs/primitives.md](docs/primitives.md)），但**没有子风格配方 / 自动选参 /
  `recipe_available` / 真实参考集校准结果**，所有子风格仍 `constraints_only`；
  不能用全局 clarity / split-tone 冒充 `clarity_asymmetry` / `night_*` 配方；没有改
  训练 schema；Agent 工具 / 子风格校准 / 检查 UI 未接入（Stage 11 本地浏览器调色台
  硬化已在工作区完成但尚未提交 / 交付，仅本机、预览降分辨率近似、CPU 导出可能数秒至
  数十秒、自动蒙版启发式、无配方 / 校准 / `mono` / Agent）；没有系统性能基准；
  `pass` 不是审美判断。
- **入口**：`main.py substyle`、`examples/substyle_workflow.py`、`substyles/`；测试
  `test_substyles_stage9.py`（15 个）；文档 [docs/substyles.md](docs/substyles.md)。

---

## 7. 扩展点与后续路线图

### 7.1 代码级扩展点（已存在）

1. **新增一个全局调整或效果**
   - 在 `ai_photography/adjustments/` 或 `ai_photography/effects/` 新建模块；
   - 定义冻结 dataclass，继承 `Adjustment`（普通调整）或 `VisualEffect`（`category="effect"`）；
   - 声明 `type_name`、`display_name`、`effect_family`，实现不修改输入的 `apply(pixels)`；
   - 用 `@register_adjustment` 注册，并在对应包的 `__init__.py` 中导入，同时在根 `__init__.py` 导出；
   - 不需要修改 `Pipeline`、`History` 或 `Editor`，自动获得蒙版、局部化、撤销 / 重做、序列化、审计和训练样本支持；
   - 只要 `category` 与 `effect_family` 在默认策略允许集合内（`adjustment/effect`、`tone/color/atmosphere/light`）且通过注册表登记，默认内容守卫会自动允许；结构性 / 生成式操作不应注册，即使注册也会被默认守卫拒绝。

2. **接入未来训练好的分析模型**
   - 实现 `AnalysisProvider`（`name` + `analyze(image) -> Mapping`），通过 `ImageAnalyzer(providers=[...])` 使用；
   - 如需把模型输出写进训练数据，把带提供器的分析器传给 `TrainingDataset(root, analyzer=...)`，或显式传入 `analysis=report`。

3. **接入未来训练好的蒙版 / 分割模型**
   - 实现 `MaskProvider.predict(image, subject) -> Mask`；通过 `MaskManager.from_provider` 获得蒙版；或把模型输出保存为 `sky.png` / `plant.png` / `foreground.png` / `building.png` 等外部蒙版，用 `DirectoryMaskProvider` / `main.py auto --provider-dir` 零代码接入；
   - 交给 `AutoMaskPlanner(provider=...)` 后，它会优先使用模型蒙版，缺失类别按开关回退启发式，并为检测到的区域自动生成局部节点；`--mask-dir` 产出的 16 位 PNG 可直接复用为 `--provider-dir`；
   - 分割结果仅作为蒙版权重，原图内容不被模型改写；建筑 / 人物等无启发式类别必须由模型 / 外部蒙版提供，缺失则跳过（`plan.skipped` 记录原因）；
   - `MaskSubject` 包含 `SKY`、`PLANT`、`PERSON`、`BUILDING`、`FOREGROUND`、`BACKGROUND`、`SUBJECT`；测试 `test_style_stage6.py` 覆盖占位分割器 → 蒙版 → 天空 / 植被效果；`test_auto_masks_stage8.py` 覆盖启发式、stub provider、`DirectoryMaskProvider`、回退与建筑保护。当前没有内置训练好的分割模型。

4. **接入未来训练好的参数建议模型**
   - 实现 `AdjustmentRecommender.recommend(image, analysis=None) -> Sequence[AdjustmentProposal]`；
   - 建议只包含 `Adjustment / VisualEffect` 与可选蒙版；可由调用方校验后在内容守卫和用户授权下应用到 `Editor`（第五阶段提供了工具调用接口，但自动推荐 / 审美学习尚未实现）。

5. **训练数据与工程桥接**
   - `TrainingDataset` 的 JSONL 与文件目录可直接供训练脚本读取；`TrainingSample.to_dict / from_dict` 提供稳定的 `schema_version="1.0"`；
   - 风格预设展开后的节点（含 `filmic_tone` / `vibrance` / `sunlight` / `sky_tone` / `foliage`）与蒙版自动进入训练样本；测试覆盖了 `golden` 预设 → `TrainingDataset` → 重新读取；
   - `ProjectManager.export_training_sample(project_id, dataset, ...)` 可把已保存工程的当前编辑状态导出为训练样本；完整工程历史与审计仍在 SQLite 工程库中；
   - 训练样本不单独记录 look 名称 / 偏好对象；如需显式监督标签，可在 `Feedback.tags` 中记录或确定训练目标后扩展 schema；
   - 训练脚本、模型、训练循环由使用者自行实现；本仓库不包含训练代码或权重。Jetson 上训练完成后，按上面的 `MaskProvider` / `AnalysisProvider` / `AdjustmentRecommender` 接口接回即可。

6. **内容策略与工程存储**
   - `ContentGuard(allowed_categories=..., allowed_effect_families=..., allow_structural_changes=..., allow_generative_edits=...)` 可按产品策略收紧 / 配置；`Editor(image, guard=...)` 与 `ProjectManager(root, guard=...)` 接受自定义策略；
   - 工程的保存 / 加载接口集中在 `ProjectManager`；历史恢复通过 `Editor.restore` + `History.from_entries`。后续若扩展存储后端，应保持 `ProjectInfo / ExportRecord / 训练样本` 的字段兼容。

7. **新增 / 调整风格预设**（`looks/`）
   - 在 `looks/presets.py` 的 `_LOOKS` 中新增 `LookPreset`（基础参数为普通调整 / 效果强度；`strength` 与偏好会自动缩放 / 叠加并裁剪）；或通过 `apply_look(editor, LookPreset(...))` 使用临时预设；
   - 若预设包含新操作类型，必须在 `agent/catalog.py` 补充参数 schema；`looks` CLI、`list_looks` 工具与测试会自动发现新预设；当前 8 个预设的端到端测试在 `test_style_stage6.py`，感知算法 / 预设柔化测试在 `test_perceptual_stage7.py`；
   - 预设是全局配方，不含局部蒙版；天空 / 植被局部处理由蒙版 + 对应效果另行叠加。

8. **扩展自动蒙版规则 / 新类别**（`masks/heuristic.py`、`auto/planner.py`）
   - 新增启发式主体：在 `HeuristicMaskProvider.predict` 中实现并加入对应覆盖率阈值与 `AutoMaskPlanner` 规格；建筑 / 人物等仍建议由模型提供，不要用不可靠启发式冒充语义；
   - 调整自动方案：修改 `AutoMaskPlanner.plan` 中的基底 / 局部强度 / 顺序，并同步 `docs/auto-masks.md`、`test_auto_masks_stage8.py` 与真实照片对照；保持"没有可靠区域就不套蒙版"、黑白不上色、建筑不猜、守卫 / 审计不绕过；
   - 新增模型接入：保持 `MaskProvider` 协议不变；自动规划只消费 `sky` / `plant` / `foreground` / `building`，扩展类别需同时改规划规则与测试；
   - 自动蒙版尚未接入 `AgentToolbox`；如要加 `preview_auto_plan` / `apply_auto_plan` 工具，需同步 `agent/catalog.py`、工具数量测试与 README / CLAUDE；自动规划本身不是 LLM 自主 Agent。

9. **接入 LLM 或自定义 Agent 编排（第五阶段接口已就绪，LLM 本身未接入）**
   - 用 `AgentToolbox(editor, analyzer=..., project_manager=..., dataset=...)` 绑定会话；`openai_tools()` 得到 OpenAI / DeepSeek 兼容 `tools` 数组；把模型返回的 `tool_calls`（或含 `tool_calls` 的消息）交给 `parse_tool_calls()` / `handle_tool_calls()` / `execute_calls()`，再用 `ToolResult.to_openai_tool_message()` 回填下一轮消息；
   - 推荐宿主循环：把 `tool_schemas()` 中 `requires_confirmation=True` 的工具调用展示给用户并取得许可后，再用 `confirmed=True` 单独执行；只读 / 普通编辑工具按模型请求执行即可（编辑仍写入审计、可撤销）；
   - 扩展工具：`toolbox.registry.register_tool(...)` 注册自定义工具（自己负责 handler 的安全性与幂等性）；扩展操作：在 `ai_photography/agent/catalog.py` 为新的已登记操作补充参数 schema，并更新 `tests/test_agent_tools.py` 的目录覆盖断言；
   - **不在本仓库**：LLM 客户端、对话 / 记忆管理、自动工具选择、审美学习、训练循环与权重；是否以及如何调用 LLM、如何提示模型、如何审批确认由未来接入层 / 使用者决定。

10. **扩展子风格 / 度量 / 校准（第九阶段）**
    - 新增参考来源：在 `substyles/references.py` 增加 `ReferenceEntry`（明确 account_type、链接、cautions、context_urls），不要保存作品图像；新增子风格：在 `substyles/catalog.py` 增加 `SubstyleSpec`（必须含四类操作逻辑、有效 `key_metrics`、参考 ID；当前仍应保持 `constraints_only` 直到有真实配方）；同步 `test_substyles_stage9.py`、`docs/substyles.md`、README / CLAUDE；
    - 新增度量：在 `profile.py` 的 `ToneProfile/ClarityProfile/ColorProfile`、`_METRIC_DEFINITIONS` 与 `to_metrics` 中同步添加；校准只使用各子风格 `key_metrics`，添加新指标时需更新测试（`set(profile.to_metrics()) == set(METRIC_INFO)`）；
    - 校准文件 schema 为 `substyle-calibration/1`；改动格式需升级版本、保持旧文件可读 / 给出清晰错误，并更新 `docs/substyles.md`；
    - 子风格配方必须独立设计、测试、真实照片对照与原则评估；Stage 10 的 `ClarityEffect` / `SplitToneEffect` 已作为原语可用，但配方层仍需校准与验证，不得用生成式内容补足参考中的反射 / 雨雾 / 光源 / 遮挡；不得按摄影师名字命名预设或复制具体作品；
    - 训练脚本不加入本仓库；校准 JSON / 子风格标签如何接入训练由使用者决定；如需把 `substyle_id` 加入 `TrainingSample`，须升级 schema 并保持向后兼容。

### 7.2 路线图

| 阶段 | 状态 | 内容 |
| --- | --- | --- |
| 第一阶段 | ✅ 已完成 | 图像 I/O、曝光 / 对比度 / 饱和度、非破坏性流水线、历史、导出、CLI、示例、测试 |
| 第二阶段 | ✅ 已完成 | 蒙版系统、局部调整、白平衡 / 高光阴影 / 曲线 / HSL、`MaskProvider` 预留接口 |
| 第三阶段 | ✅ 已完成 | 基础图像分析、`AnalysisProvider`、非生成式氛围 / 光照效果、统一训练样本与 JSONL 数据集、算法 / 性能优化 |
| 第四阶段 | ✅ 已完成 | `ContentGuard` 非生成式权限与只追加审计、SQLite 工程数据库、项目创建 / 保存 / 加载 / 删除、完整历史与蒙版恢复、导出记录、工程 → 训练样本导出桥 |
| 第五阶段 | ✅ 已完成 | AI 工具调用接口：`AgentToolbox` / `ToolRegistry`、JSON Schema 参数校验、OpenAI-compatible 工具清单与 `tool_calls` 解析、结构化错误与确认门控、工程 / 训练记录工具、`main.py tools` 与模拟工具调用示例（不接 LLM） |
| 第六阶段 | ✅ 已完成 | 大胆但写实的风格系统：7 个风格预设 + 6 维用户偏好 + 力度；`SunlightEffect`（程序化阳光光晕）、`SkyToneEffect`（天空调色，需蒙版）、`FoliageEffect`（植被增强）；`looks/`、`apply_look`、`list_looks`、CLI `looks` / `style`、18 个基础 Agent 工具；训练样本自动记录新节点；`MaskProvider` 接入新效果的测试链路（不训练模型） |
| 第七阶段 | ✅ 已完成 | 感知友好的柔和写实重构：`FilmicToneEffect`（抬黑位 / 托阴影 / 高光肩部 / 高光降彩度，无光晕）、`VibranceAdjustment`（OKLab 自然饱和度 + 暖色保护）、`core/oklab.py`；8 个预设（旧 7 个重构 + 新增 `filmic` 胶片柔调），偏好映射改为自然饱和度 / 胶片柔调；调研文档 `docs/research/perceptual-soft-looks.md` 与新旧指标；269 个测试 |
| 第八阶段 | ✅ 已完成 | 自动蒙版与局部规划：`HeuristicMaskProvider`（无模型：天空 / 植被 / 前景暗部）、`DirectoryMaskProvider`（外部模型 / 手工蒙版）、`AutoMaskPlanner` / `AutoEditPlan` / `apply_auto_plan`；黑白保持中性、只托举前景；`main.py auto`、`examples/auto_mask_workflow.py`；23 个新测试（总 292）；`docs/auto-masks.md`、`HANDOFF.md`、`PROGRESS.md`；真实黑白建筑 / 花照 / 合成风景验证；仍无内置分割模型、正式交互窗口、Agent 自动蒙版工具或 `mono` 预设 |
| 第九阶段 | ✅ 已完成 | 参考驱动的子风格与约束：9 个参考来源（账号类型区分）、7 个子风格 ID + 四类操作逻辑、`StyleProfile` 52 个可解释度量、本地参考集校准 `substyle-calibration/1`、候选检查（pass / fail / partial / unknown）、`main.py substyle`、`examples/substyle_workflow.py`、15 个新测试（总 307）、`docs/substyles.md`；**当时只有参考 + 度量 + 约束，没有执行配方 / 预设**（Stage 10 后才新增 clarity / split-tone 原语，但仍不是子风格配方）；不下载参考作品；未在真实参考集上校准；`HANDOFF` / `PROGRESS` / `NEXT_STEPS` 同步 |
| 第十阶段 | ✅ 工作区完成（待提交） | **非生成式原语**：`ClarityEffect`（局部微对比 / 清晰度分配，支持蒙版；大 sigma 降采样低通近似 + tanh 软限幅 + 影调保护 + 扩展高光连续性修复；不是超分 / 恢复失焦 / 背景虚化）与 `SplitToneEffect`（冷暖分离；OKLab 加色式、保亮度口径、近黑近白保护；不生成光源 / 夜景 / 内容；默认边界见文档）；导出 + Agent catalog（18 操作 / 10 效果）+ 75 新测试 + 真实照片验证 + `docs/primitives.md` / `docs/primitives-validation.md`；**Stage 10 提交只含原语；Studio 文件留在工作区给 Stage 11；不含子风格配方 / 预设 / 训练** |
| 第十一阶段（提议拆分，待用户确认） | ✅ 工作区完成（尚未提交 / 交付） | **本地浏览器调色台硬化**：`ai_photography/studio/` + `main.py studio` + `docs/studio.md`；预览降分辨率近似 / 导出完整分辨率、自动方案完整原图规划一次并缓存、全局 / 每会话并发 429、解码前文件头尺寸上限与解压炸弹 413、会话内存 / 临时字节预算驱逐、Host 白名单 + Origin / Sec-Fetch-Site、无 CORS / OPTIONS 405、契约字段与错误码、前端单飞 / 导出暂停、18 功能 + 13 安全测试、12MP 基准与本地无头 Chrome smoke；**仅本机 loopback、CPU 导出可能数秒至数十秒、预览近似、自动蒙版启发式、无配方 / 校准 / `mono` / Agent**；版本未 bump（仍 0.10.0），评审后建议单独交付 `0.11.0`；**不属于 Stage 10 交付**；详见 `docs/studio.md` / `HANDOFF.md` |
| 第十二阶段（原第十一阶段；提议编号待用户确认） | 计划中（依赖本地参考集） | 用用户本地参考集校准并判断稳定性；在已校准约束下实现子风格配方 / `apply_substyle`；先做 `clarity_asymmetry` / `night_*` 等，只有完成检查 + 真实照片 / 反例验证的子风格才 `recipe_available`；其余保持 `constraints_only`；参考集未到不伪造校准；详见 `NEXT_STEPS.md` §5 |
| 第十三阶段（原第十二阶段；提议编号待用户确认） | 计划中 | **交互窗口增强 + Agent 工具 + `mono` 预设**：在 Stage 11 本地浏览器调色台硬化基础上，做蒙版叠加 / 子风格 profile·校准·check / 历史 / 更多对比方式等体验增强；Agent 工具（自动蒙版 / 子风格，不接 LLM）；`mono` 预设（待用户确认）；详见 `NEXT_STEPS.md` §6 |
| 后续 / 长期 | 计划中 | 用户 Jetson 分割模型接入（`MaskProvider` / `--provider-dir`）；更多真实场景（人像肤色 / 夜景 / 霓虹 / 雪景 / 建筑细边缘）；性能 / 缓存 / Jetson 基准；训练衔接（校准 JSON / `substyle:<id>`；schema 变更需确认）；LLM 实际接入 / 自动 Agent 编排（用户明确要求后）；个人审美学习（按用户安排靠后）；更高级光照 / 内容编辑（**只有用户明确同意放宽核心原则后才考虑，且必须单独设计、验证与审计**）；像素级结构检测、授权区域 / 多用户权限、防篡改审计与工程同步 |

> 第六阶段完成的是**确定性的风格与光照 / 色彩能力**；第七阶段是在此基础上依据摄影 / 调色与视觉感知调研重做的**确定性柔和写实算法与预设**；第八阶段完成的是**确定性的自动蒙版与局部规划**（启发式 + 外部模型蒙版桥接），不是 LLM 自主 Agent、不是语义分割模型、不包含训练代码或权重；第九阶段完成的是**参考驱动的子风格定义、风格度量、本地校准与检查**，不是子风格执行配方、不是训练或审美评分；第十阶段完成的是**两个非生成式原语** `ClarityEffect`（局部明暗对比）与 `SplitToneEffect`（OKLab 加色式冷暖分级），不是超分 / 失焦恢复 / 背景虚化、不是光源 / 夜景生成器，也不等于子风格配方；Stage 11 在此之上硬化**本地浏览器调色台**（工作区完成、尚未提交 / 交付；仅本机 loopback、CPU 导出可能数秒至数十秒、预览降分辨率近似、自动蒙版启发式、无配方 / 校准 / `mono` / Agent）。不包含 LLM 客户端、自动 Agent 编排、审美学习、模型训练或真正的天空替换 / 生成式内容编辑。训练数据、工程与训练样本桥接已经可用；**模型训练本身由使用者在 Jetson 等设备上自行实施**。**仍没有已发布 / 已交付的正式交互窗口或桌面窗口**；本地 `build/console/cli_studio.py` 也只是未入库的临时命令行交互台。
>
> **下一步执行顺序（2026-12-19 起；详见 [NEXT_STEPS.md](NEXT_STEPS.md)，可按用户最新优先级调整）**：Stage 10 原语与 Stage 11 Studio 硬化均已在工作区完成，**均待 commit / push**；按拆分应先提交 Stage 10 原语，再单独评审 / 提交 Stage 11 Studio（建议版本 `0.11.0`）；用户并行准备本地参考集（8–20 张 / 子风格，`clarity_asymmetry` 需“应更清晰区域”蒙版）→ **Stage 12（原 Stage 11）：校准 + 子风格配方**（参考集未到不写配方、不伪造校准，保持 `constraints_only`）→ **Stage 13（原 Stage 12）：交互窗口增强 / Agent 工具 / `mono`**（按用户确认；`mono` 待确认）。没有参考集时不用全局预设或原语冒充 `clarity_asymmetry` / `night_*` 配方；不把未验证配方标成 `recipe_available`。

---

## 8. 测试覆盖

当前工作区测试位于 `ai_photography/tests/`，共 **414 个**（原语及前序 **382 个** +
Stage 11 Studio 功能 18 + Studio 安全 / 资源 13 + 子风格文档文字回归 1；Studio 测试按
拆分不属于 Stage 10 交付范围）：

- `test_colorspace.py`：sRGB 传递函数、扩展高光、往返精度；
- `test_image_io.py`：`ImageData` 不可变性、8/16 位读取、PNG 往返、格式转换、灰度、透明通道、异常路径、禁止覆盖原图；
- `test_adjustments.py`：基础调整、参数范围、注册表、序列化、不变性、曝光线性光往返；
- `test_adjustments_stage2.py`：白平衡、高光与阴影、曲线、HSL 的公式、校验、选择性、扩展高光、JSON 往返；
- `test_analysis.py`：直方图、影调 / 色彩 / 质量统计、边界图像、严格 JSON、分析提供器成功与失败路径；
- `test_effects.py`：空气透视、薄雾、柔光辉光、黄金时刻的公式 / 确定性 / 参数校验 / 蒙版与历史集成 / 降采样路径；
- `test_style_stage6.py`：`SunlightEffect` / `SkyToneEffect` / `FoliageEffect` 的恒等 / 参数校验 / 确定性 / 暖光与天空压深 / 选择性绿色增强 / 局部蒙版；8 个风格预设目录（含 `filmic`）、`StylePreference` 范围与 `from_dict`、力度缩放与偏好叠加 / 抵消（`saturation` → 自然饱和度、`contrast` → 胶片柔调对比）、`apply_look` 守卫预检（拒绝时不留部分节点）、历史 / 审计 / 撤销重做；`MaskProvider` 占位分割器驱动天空 / 植被效果；风格节点记录进训练样本与重新读取；Agent `list_looks` / `apply_look` 与新效果工具（含 `sky_tone` 蒙版）；
- `test_perceptual_stage7.py`：OKLab 往返 / 中性轴 / 色域压缩保持亮度；`FilmicToneEffect` 恒等 / 参数校验 / 抬黑 / 托阴影 / 高光肩部 / 单调性 / 中段对比 / 高光降彩度 / **邻域无关（无光晕）**；`VibranceAdjustment` 恒等 / 低彩多提高彩少提 / 暖色保护 / 亮度与色相保持 / 负值降彩 / 色域安全；8 个预设全部使用 filmic + vibrance、不再使用旧硬对比 / 负阴影 / 普通饱和度、合成测试图无全黑 / 极暗像素；`filmic` 比 `dramatic` 更柔、抬黑更多；Agent 可添加 `filmic_tone` / `vibrance`；
- `test_auto_masks_stage8.py`（**新增 23 个**）：启发式天空 / 植被 / 前景的覆盖率与空间分布、黑白图像不做颜色启发式且只用暗部前景、启发式不支持建筑 / 人物；自动规划彩色 6 节点 / 3 带蒙版、黑白 4 节点 / 1 带蒙版并保持纯黑白、局部托举大于建筑提亮、strength=0 / 非法值 / 配置校验；`StaticProvider` 优先级、建筑高光保护、provider 失败回退启发式 / 关闭回退、黑白语义前景 + 建筑不调用颜色主体；训练样本记录自动蒙版；`DirectoryMaskProvider` 加载 / 自定义映射 / 尺寸错误 / 缺类别回退 / 错误不崩；内容守卫预检失败无部分节点 / 审计、尺寸不匹配、非生成式操作、历史撤销重做与原始保护；CLI `auto` 导出 / `--mask-dir` / `--dataset-dir` / `--dry-run` / `--provider-dir` / 黑白 / 错误不覆盖原图；
- `test_content_guard.py`：默认允许 / 拒绝策略、可配置类别与效果类别、结构性 / 生成式 / 未登记操作拦截、Editor 全操作审计字段（参数 / 区域 / 类型）、被拒尝试、`Editor.restore` 重新校验、审计结构与序号；
- `test_storage_projects.py`：工程创建 / 保存 / 加载完整历史与重做分支、审计与蒙版恢复、原图复制（PNG / JPEG / 内存原图）、蒙版清理、导出记录与状态保存、工程 → 训练样本桥接、原图 / 蒙版 / 历史 / 审计 / 索引篡改检测、内容守卫加载校验、删除与生命周期错误；
- `test_training_dataset.py`：统一格式校验与往返、JSONL 数据集记录、产物哈希与蒙版去重、重复 id / 非法输入、坏索引行、模型接口预留；
- `test_agent_tools.py`：JSON Schema 子集校验与 schema 定义校验、ToolSpec / ToolRegistry 注册与元数据、OpenAI / 简化 `tool_calls` 解析与坏载荷、成功 / 校验失败 / 未知工具 / 异常 / 守卫拒绝 / 不可序列化返回等结构化结果、`ToolResult` 消息格式、确认门控与批处理、**18 种操作目录**（含 `clarity` / `split_tone`）与默认值一致性、5 种蒙版 JSON 构建与错误、18 个基础工具的完整编辑 / 历史 / 审计 / 分析 / 导出流程（含源文件保护）、受限内容策略下的 `content_policy_denied`、工程 / 训练记录工具与确认、自定义工具注册、分析提供器注入；
- `test_pipeline.py`、`test_history.py`、`test_editor.py`：节点顺序 / 启停 / 裁剪、历史、编辑器操作与导出保护；
- `test_masks.py`、`test_local_editing.py`：蒙版创建 / I/O / 提供器适配、局部渲染与蒙版生命周期；
- `test_substyles_stage9.py`（**16 个**，本阶段 15 个 + 1 个 Stage 10 文档文字回归）：参考库 9 个来源 / 账号类型（个人、纪念页、基金会、联合账号、平台）/ 链接 / 无作品图像下载；7 个子风格及四类操作逻辑 / 关键度量 / `constraints_only`；非法参考、子风格、蒙版角色与实现状态拒绝；影调、死黑、暗部 / 高光跨度、单色、冷暖面积 / 平衡 / 高光阴影分布、色相熵、清晰度分配、蒙版内外与中央 / 外围细节比、`max_side` 缩放；校准通过 / 失败 / 布尔混合 unknown、缺蒙版 partial、参考集缺蒙版 coverage partial、目录读取与同名蒙版解析、保存 / 加载 / 篡改检测；`substyle list/profile/calibrate/check` 文本 / JSON / 退出码 / 错误；原语已实现后子风格 / 参考文字不残留“没有 clarity / split-tone 效果”旧表述；
- `test_clarity_stage10.py`（**新增 21 个**）：`ClarityEffect` 元数据 / 注册 / 守卫 / 冻结、`strength=0` 恒等、确定性 / 不修改输入 / 非连续视图、参数校验矩阵与非法输入、序列化往返、纯色 / 纯黑 / 纯白 / 扩展高光、局部细节能量与平均亮度漂移、强度单调、半径尺度、色相 / 彩度关系、饱和高光柔和色域压缩、阶跃边缘过冲 / 下冲 / 远场恢复、暗 / 亮 / 噪点保护、黑 / 中灰 / 白竖条与随机高对比图不新增亮度裁切、`Pipeline` + 蒙版 + `Editor` 审计 / 撤销重做集成；
- `test_clarity_adversarial_stage10.py`（**新增 6 个**）：`golden` 后 extended highlight 的 `strength→0+` 连续性、直接扩展高光余量保留、普通 `[0,1]` 图与微小强度、中高亮 / 高亮平坦噪声 std 增益上界、降采样近似低通 vs 直接高斯误差上界、跨半径阶跃 halo 有界与局部化；
- `test_split_tone_stage10.py`（**新增 19 个**）：`SplitToneEffect` 默认冷阴影 / 暖高光与反向方向、亮度保持、纯黑 / 纯白 / 中间调保护、`balance` 方向、色相角 / tint / 强度缩放、极端参数有界、恒等 / 确定性 / 不修改输入、参数校验、序列化、`Editor` 蒙版 / 审计 / 撤销重做、工程与训练样本集成；
- `test_split_tone_adversarial_stage10.py`（**新增 29 个**）：独立对抗验证（黑盒 API）：全色相扫描、0↔360 等价、亮度漂移 / 不新增亮部、灰阶权重连续性、近黑近白保护、`balance` 振幅副作用、极端 `tint=1` / 色域边界、已有颜色加色语义与 S2 局限、扩展高光余量原样保留、输入不变 / 确定性 / 非连续视图、参数 / NaN / Inf 矩阵、序列化 / 守卫 / 冻结、Editor 蒙版 / 审计 / 撤销重做、工程持久化、训练样本、Agent catalog / 工具集成；
- Stage 11 Studio（工作区完成、尚未提交 / 交付，按拆分不属于 Stage 10 交付范围）：`test_studio_stage10.py` 18 个功能 / 契约 / 预览导出 / CLI 测试 + `test_studio_security_stage10.py` 13 个安全 / 资源 / 并发 / 取消测试；`docs/studio.md`、12MP 基准与本地无头 Chrome smoke 在 `build/`（不入库）；
- `test_cli.py`：`edit`（基础 + 第二阶段 + 第三阶段效果）、`demo`、`analyze`（文本 / JSON / 错误）、`tools`（文本 / 中立 JSON / OpenAI tools JSON）、`looks`（文本 / JSON，8 个预设含 `filmic`）、`style`（新预设 + 偏好 + 天空调色 + 训练样本 + 覆盖原图保护；`rich` 展开为 filmic / vibrance 等节点）、曲线解析、六个阶段示例脚本（含工程工作流、工具调用模拟、风格工作流与训练样本记录）；第八阶段 `auto` 的 CLI 测试在 `test_auto_masks_stage8.py`（`CliAutoTests`）；第九阶段 `substyle` 的 CLI 测试在 `test_substyles_stage9.py`（`SubstyleCliTests`）。

运行：

```bash
python -m unittest discover -s ai_photography/tests -t . -v
```

---

## 9. 部署与训练交接（Jetson / 树莓派 / 普通 CPU）

### 9.1 独立运行条件

- **运行时完全本地**：图像处理、风格预设、分析、工程 SQLite、内容守卫 / 审计、Agent 工具执行都不调用网络、不调用 LLM、不需要模型权重；`numpy` + `opencv-python-headless` + 标准库 `sqlite3` 即可。没有对开发环境或对话服务的运行时依赖。
- **Python / 平台**：当前验证环境为 Python 3.13.3（Windows）；`requirements.txt` 为 `numpy>=2.1,<3.0`、`opencv-python-headless>=4.10,<5.0`，当前 NumPy 2.3 需要 **Python ≥ 3.11**。Jetson（JetPack / Ubuntu aarch64）或树莓派建议使用 64 位系统与 Python 3.11+；**本轮未在 Jetson / 树莓派实机验证**，部署前请先在目标板运行全部测试并用小图验证 OpenCV 编解码（WebP/JPEG 等）。
- **无 GPU 要求**：所有调整 / 效果都是 NumPy / OpenCV 向量化 CPU 运算，不强制 CUDA；Jetson 上训练好的模型推理属于未来接入项，不在本仓库。
- **资源预期**：4.2MP 图像在开发机上渲染约 2–10 s（`natural` 3 节点约 2–3 s；`filmic` 6 节点约 5 s；`golden` 7 节点约 6–7 s；含 OKLab 自然饱和度、胶片柔调、黄金时刻 / 阳光 / 柔光等）；Jetson / 树莓派 CPU 会更慢，建议按批处理 / 离线出片设计，先实测再定并发；建议 4GB 以上内存，1GB 级设备处理 4MP 图像可能吃紧。第七阶段新增的 OKLab 自然饱和度是当前较重的单操作（4.2MP 约 2 s），如只需柔和影调可单独使用 `FilmicToneEffect`，或用较低分辨率预览。第八阶段自动方案在 4.2MP 黑白建筑上约 4 s、4.2MP 花照约 5 s、1.2MP 合成风景约 2 s（含读写 / JPEG 导出）；启发式蒙版本身在长边 ≤ 720 上计算，耗时远小于渲染，但**未做系统基准 / Jetson 基准**；外部模型推理耗时取决于用户模型。第十阶段原语：`ClarityEffect` 12MP 单节点约 3–6 s（大 sigma 降采样近似低通；4.2MP / 2.4MP 约 0.3–0.7 s，1200×800 约 0.1 s 量级；本地验证脚本在 1773×2364 / 2508×1672 上约 0.3–0.7 s）；`SplitToneEffect` 1024×768 `strength=1` 约 0.6 s、4.2MP 约 1.5–2.0 s、12MP 约 20 s 量级（与 `VibranceAdjustment` 同量级，明显慢于逐像素 `FilmicToneEffect`）；**均未做 Jetson / 树莓派基准**。
- **风格预设**不仅增加节点数也增加 CPU 时间（展开 3–8 个节点；`natural` 最轻，`golden` / `dramatic` 较重）；实时交互可降低图像尺寸或使用 `natural` / `filmic`（3 / 6 节点）；需要实时调参时可先对缩小图预览，再用原尺寸导出。自动方案会增加 1–4 个局部节点，同样建议先预览小图 / 用 `--dry-run`。
- **交互窗口现状**：**仍没有已发布 / 已交付的正式交互窗口或桌面窗口**；Stage 10 交付不包含 GUI / Web 前端。工作区中的本地浏览器调色台（`ai_photography/studio/`、`main.py studio` 接线、`docs/studio.md`）已完成 Stage 11 硬化（预览降分辨率近似 / 导出完整分辨率、并发 429、文件头尺寸上限、Host / Origin、安全测试、18 + 13 测试），但**尚未 commit / 交付**；仅本机单用户 loopback（无 TLS / 公网）、CPU 完整分辨率导出可能数秒至数十秒且同步等待、预览是近似、自动蒙版为启发式（无模型 / 建筑人物不猜）、子风格全部 `constraints_only`（无配方 / 校准 / `mono` / Agent）；旧的 `build/console/cli_studio.py` 也只是未入库、未测试的临时交互台，不随仓库交付。

### 9.2 在 Jetson 上训练的衔接方式

本仓库不包含训练循环、模型权重或审美学习；训练由使用者自行实施。训练完成后可按以下接口接回：

1. **天空 / 植被 / 建筑 / 前景等分割模型**：实现 `MaskProvider.predict(image, subject) -> Mask`，或把模型输出保存为 `sky.png` / `plant.png` / `foreground.png` / `building.png` 等外部蒙版并用 `DirectoryMaskProvider` / `main.py auto --provider-dir` 接入；`AutoMaskPlanner` 会优先使用模型蒙版，缺失类别按开关回退启发式（天空 / 植被 / 前景），建筑不猜；得到蒙版后可驱动 `SkyToneEffect` / `FoliageEffect` / 前景托举 / 建筑高光保护（`AutoEditPlan` 自动生成）。`MaskSubject` 包含 `SKY`、`PLANT`、`PERSON`、`BUILDING`、`FOREGROUND`、`BACKGROUND`、`SUBJECT`；`test_style_stage6.py` 用占位分割器验证了基础链路，`test_auto_masks_stage8.py` 验证启发式 / stub provider / `DirectoryMaskProvider` / 回退 / 黑白语义建筑。**真实模型精度 / 速度 / 内存请在你自己的 Jetson 上实测并记录**；仓库不内置权重。
2. **分析 / 审美评分模型**：实现 `AnalysisProvider`（`name` + `analyze(image) -> Mapping`）并传给 `ImageAnalyzer(providers=[...])` 或 `TrainingDataset(root, analyzer=...)`；输出只能作为分析结果，不得重绘图像。
3. **参数 / 风格建议模型**：实现 `AdjustmentRecommender.recommend(image, analysis=None) -> Sequence[AdjustmentProposal]`；建议只包含 `Adjustment / VisualEffect` 与可选蒙版，仍应由 `Editor` 执行并经内容守卫 / 审计。当前没有内置推荐器或自动审美学习。
4. **训练数据**：`TrainingDataset` 的 JSONL + 文件目录、`TrainingSample`（schema 1.0）、`ProjectManager.export_training_sample` 与 `record_training_sample` 均已可用；风格预设展开后的普通节点（含 `filmic_tone` / `vibrance` / `sunlight` / `sky_tone` / `foliage`）与蒙版会完整记录。look 名称 / 偏好对象不单独入样本，需要显式标签时可在 `Feedback.tags` 中记录，或在确定训练目标后扩展 schema。
   Stage 10 新增的 `clarity` / `split_tone` 也是普通已登记节点，节点参数会随训练样本记录（注意 split-tone 会染色黑白图，不要把默认 split-tone 当作黑白保持方案）。
5. **推理部署**：训练好的模型可在 Jetson 或其他设备上以 `MaskProvider` / `AnalysisProvider` 接入本仓库，或由外部推理脚本生成蒙版目录供 `--provider-dir` 使用；图像执行层仍可在任意 CPU 机器 / 树莓派上独立运行（前提是模型与运行时可用）。自动方案可把实际使用的蒙版一起记录进训练样本（`--dataset-dir`），但自动蒙版不是 ground truth，进训练集前建议人工审阅。
6. **自动蒙版接入建议**：先跑 `python main.py auto 输入.jpg --dry-run --mask-dir build/auto_masks` 看启发式区域与计划；再用模型 / 人工修正蒙版（或补充 `building.png` / 更准的 `sky.png`）→ `--provider-dir build/auto_masks` 重新规划；对比前后指标与蒙版叠图。不要默认启发式在所有场景都可靠（亮山脊 / 绿墙 / 深色背景等已知局限见 `docs/auto-masks.md`）。
7. **子风格参考集与训练约束（第九阶段）**：在本地（如 `build/references/<substyle>/`）收集 8–20 张多场景参考图，按 `docs/substyles.md` 的命令校准，检查 `p25/p75`、标准差、布尔一致性与失败案例；`constraints_only` 子风格没有配方，不能直接套用；`clarity_asymmetry` 需准备“应更清晰区域”蒙版（`--mask-dir` 同名主干）；校准 JSON 不含图片 / 路径，可交给外部训练 / 筛选脚本，但 `pass` 不是 ground truth。参考作品版权归原作者，仅本地个人研究用，不入库 / 不转载。

### 9.3 原则提醒

“加太阳 / 改天空 / 树更绿”在当前实现中是**程序化光照、已有天空调色、已有植被增强**，属于非生成式后期；真正的天空替换、凭空添加太阳 / 云层、局部内容生成 / 重绘不在当前原则与 `ContentGuard` 允许范围内。若未来确需这类内容编辑能力，必须先明确修改项目核心原则、策略、审计与真实感验证，并单独设计对应的模型 / 数据 / 合成方式；不要在未确认前把内容替换混入普通风格预设。

**自动蒙版同理**：`AutoMaskPlanner` 只决定已有非生成式效果作用在哪些已有像素上；蒙版本身不生成 / 不替换内容，也不赋予模型改写图像的能力。自动方案不会自动选风格、不会学习审美、不会上传照片或调用网络；外部模型由用户自行提供；黑白自动方案保持黑白（不自动上色）。如用户要"自动换天空 / 自动加物体 / 生成式重绘"，必须明确批准并修改原则、守卫、审计与验证，不能通过给自动规划加一个蒙版 / 新效果来伪装。

---

## 10. 分支与实验工作流

用户明确允许用多个分支做实验，不必把所有尝试都堆在 `main` 上。当前约定：

| 分支 | 用途 | 合并规则 |
| --- | --- | --- |
| `main` | 稳定、已测试、可部署的阶段历史；始终通过全部测试与现行原则 | 禁止强制推送；阶段完成后合入 / 提交并推送 |
| `stage-<n>-<topic>` / `feat/<topic>` | 阶段或较大功能的开发分支；从 `main` 切出，完成后测试、更新文档、推送 | 测试与审查通过后合入 `main` |
| `experiment/<topic>` | 算法 / 风格 / 内容编辑 / 模型接入实验；可大胆尝试当前 `main` 未采纳的方案，实验性质必须在分支文档中写明 | 默认**不合并**；合并前需用户明确同意并完成测试 / 真实感 / 原则评估 |
| `experiment/content-edits` | 保留给"真正替换天空 / 凭空加太阳 / 生成式内容编辑"等涉及放宽内容原则的实验；采用显式 opt-in，不悄悄改默认 `ContentGuard` 或 `main` 原则 | 在用户明确批准前不合并 `main` |

当前分支与实验：

- **`feat/stage-8-auto-masks`**（第八阶段开发分支）：自动蒙版与局部规划（启发式 + 模型 / 外部蒙版 + `AutoMaskPlanner` + CLI + 23 测试 + `HANDOFF.md` / `PROGRESS.md` / `docs/auto-masks.md`）；已 fast-forward 合入 `main` 并推送。按用户"**做好提交一次**"要求，实现 / 测试 / 文档 / 交接与进度文件在同一提交，不拆 feat / docs / merge 多提交；分支保留作为记录；
- **`feat/stage-10-primitives-studio`**（当前工作区分支）：Stage 10 原语（`ClarityEffect` 含连续性修复 + `SplitToneEffect` + 导出 / catalog / 测试 / `docs/primitives*.md` + 根文档同步）与 Stage 11 Studio 硬化（`ai_photography/studio/`、`main.py studio` 接线、`docs/studio.md`、功能 / 安全测试）**均在工作区完成、尚未 commit / push**；按拆分决策先提交 Stage 10 原语，Studio 文件留在工作区、**不随 Stage 10 提交 / 不描述为已交付**，评审后作为 Stage 11 单独交付（建议版本 `0.11.0`）；
- **`feat/stage-7-perceptual-soft`**（第七阶段开发分支，已合入 `main`）：感知柔化（`FilmicToneEffect`、`VibranceAdjustment`、8 个预设、调研文档与测试）；保留作为历史；
- **`experiment/bolder-style`**：第六阶段后的大胆风格 / 参数 / 光照候选实验；其“偏硬”候选在用户反馈后被第七阶段柔和写实方案取代，分支保留作为实验记录，不自动进入 `main`；
- **`experiment/content-edits`**：仅设计 / 原型，等待用户明确确认是否允许在实验分支放宽"不凭空添加 / 替换内容"的原则；不合并 `main`。

> 第七阶段的范围判断：用户反馈属于**现行原则内的影调 / 色彩 / 风格算法**问题（不涉及替换天空、凭空加太阳或生成式重绘），因此按 `feat/*` 开发并合入 `main`，而不是放进 `experiment/*`；内容编辑仍是独立、需明确批准的另一条线。
>
> 第八阶段的范围判断：自动蒙版只限制已有非生成式效果的作用范围，不改内容；启发式 / 外部模型 / 自动规划均属于现行原则内的能力，因此走 `feat/*` 并合入 `main`，不放进 `experiment/*`。训练模型 / 权重 / LLM 仍未加入；`experiment/content-edits` 仍未合并。用户要求的"一次提交"仅适用于第八阶段；后续阶段是否恢复旧的分步提交，以用户最新指示为准。

实验分支的脚本与说明应可复现；不提交 `__pycache__`、临时产物、密钥、个人照片或凭据。涉及放宽原则的实验只能在 `experiment/*` 分支、显式 opt-in 并且不改变 `main` 的默认策略；是否、何时把这些能力带入 `main` 由用户决定。
