# 下一步执行计划（NEXT_STEPS）

> 交接用执行清单。谁接手、先做什么、交付什么、怎么验收，看这一页。
> 与 [`HANDOFF.md`](HANDOFF.md)、[`PROGRESS.md`](PROGRESS.md)、[`CLAUDE.md`](CLAUDE.md)、
> [`docs/substyles.md`](docs/substyles.md) 同步维护；冲突时以用户最新指示为准。
>
> 最近更新：2026-12-19（Asia/Shanghai；Stage 11 Studio 硬化工作区完成 + 终审 / 根文档同步）。
> 当前基线：版本 `0.10.0`（按本轮规则未 bump）；当前工作区测试 **414 个全部通过**
> （原语及前序 382 + Stage 11 Studio 功能 18 + Studio 安全 / 资源 13 + 子风格文字回归 1；
> Studio 测试按拆分不属于 Stage 10 交付范围）。
> `main` 目前仍是 Stage 9 收尾提交（以 `git log` 为准）；**Stage 10 原语与 Stage 11
> Studio 硬化均已在工作区完成，均尚待 commit / push / 合入**（本文件不替代提交记录，详见
> [`HANDOFF.md`](HANDOFF.md)）。
> 当前形态：第九阶段参考库 + 7 个子风格 ID + 52 个风格度量 + 本地参考集校准 / 检查
> **全部保持 `constraints_only`**；Stage 10 新增 `ClarityEffect`（清晰度 / 局部微对比）
> 与 `SplitToneEffect`（冷暖分离）两个非生成式原语（文档见
> [`docs/primitives.md`](docs/primitives.md)、[`docs/primitives-validation.md`](docs/primitives-validation.md)）；
> **没有参考集校准结果、没有子风格配方、没有训练、没有已发布的正式交互窗口 / 桌面窗口**。
> Stage 11 本地浏览器调色台硬化已在工作区完成（`ai_photography/studio/`、`main.py studio`、
> `docs/studio.md`、18 + 13 测试、12MP 基准、本地无头 Chrome smoke），但**尚未 commit /
> push、不属于 Stage 10 交付**；仅本机 loopback、CPU 导出可能数秒至数十秒、预览降分辨率
> 近似、自动蒙版启发式、无配方 / 校准 / `mono` / Agent。

## 0. 一句话计划

**Stage 10 的非生成式原语（清晰度分配 + 冷暖分离）与 Stage 11 本地浏览器调色台硬化
均已在工作区完成实现 / 测试 / 文档，均待 commit / push；同时请用户收集本地参考集。
已拆分的交付顺序（Stage 11 起为提议，待用户确认）：先提交 Stage 10 原语，再评审 /
单独提交 Stage 11（建议 `0.11.0`）；Stage 12 = 参考集校准 + 子风格配方（原 Stage 11）；
Stage 13 = Agent 工具 / 剩余 UI 增强 / `mono` 预设（原 Stage 12）。**

不要反过来做：**没有原语就写 clarity / night 配方**，或**没有真实参考集就拍脑袋写
阈值 / 标记 `recipe_available`**，都会变成“参数标签”或“虚构能力”。

## 1. 当前基线 / 不要破坏的东西

- 版本 `0.10.0`；当前工作区测试 414 全部通过（不含 Studio 测试的原语套件为 382）；
  Stage 10 原语 / 文档与 Stage 11 Studio 硬化均在工作区完成、尚未提交；`main` 仍停在
  Stage 9 收尾（以 `git log` 为准）。
- 核心原则：非生成式、非破坏性、原图只读、不增删物体、不改结构 / 纹理 / 位置；
  允许影调 / 色彩 / 曝光 / 白平衡 / 光照 / 氛围类真实后期；所有编辑经 `Editor` +
  `ContentGuard` + 审计；局部效果经蒙版；不能绕过守卫；不能改默认 `ContentGuard`
  放行内容编辑。
- 当前禁止 / 不存在：图像生成 / 重绘 / 天空替换 / 凭空加太阳 / 物体增删 / 背景虚化；
  训练代码 / 权重 / 审美学习；LLM 客户端 / 自动 Agent 编排；下载 / 转载参考作品；
  摄影师名字预设 / 复制具体作品。
- 第九阶段的 `constraints_only` 必须保持明示；`pass` 只代表落在参考观测包络内，
  不等于审美正确或“像某位摄影师”；Stage 10 原语可用**不等于**子风格配方已实现，
  **不要**改 `implementation_status`。
- Stage 10 原语边界：`ClarityEffect` 是传统局部明暗对比（大半径降采样低通近似 +
  tanh 软限幅 + 影调保护 + 高光余量连续性修复），**不是**超分 / 恢复失焦 / 背景虚化；
  `SplitToneEffect` 是 OKLab 加色式冷暖分级，**不生成光源 / 夜景**；黑白 / 单色图会被
  split-tone 染色，不要与 mono 黑白基底组合；默认值不变，色域边界行为见
  `docs/primitives.md`。
- Stage 11 本地浏览器调色台硬化已在工作区完成（`ai_photography/studio/`、`main.py studio`、
  `test_studio_stage10.py` 18、`test_studio_security_stage10.py` 13、`docs/studio.md`），
  **不是 Stage 10 交付内容、尚未 commit / push、不要描述为已发布 / 已交付产品**；
  **仅本机 loopback、CPU 导出可能数秒至数十秒且同步等待、预览是降分辨率近似、自动蒙版
  仅启发式（无内置分割模型，建筑 / 人物不猜）、子风格仍全部 `constraints_only`（无配方 /
  校准 / `mono` / Agent）**。
- 参考作品不入库；用户照片不入库；`build/` 不入库；参考图只由用户在本地收集。
- 用户偏好：柔和、不油腻、不死黑、尊重黑白；多次要求交互窗口；训练由用户自行实施；
  参考是“视觉参考库”不是“参数标签源”；不能生成反射 / 雨雾 / 霓虹 / 光源 / 遮挡。

## 2. 顺序与依赖

| 顺序 | 工作包 | 谁做 | 依赖 | 产出 | 量级（粗估） |
| --- | --- | --- | --- | --- | --- |
| 0 | **WP0 参考集收集** | 用户 | 无 | 本地参考图 + 蒙版（`build/references/`） | 用户时间；可与 Stage 11 并行 |
| 1 | **WP1 / Stage 10：清晰度 + 冷暖分离原语** | 编码代理 | 无 | `ClarityEffect`、`SplitToneEffect` + 测试 + 真实照片验证 + 文档（**已实现，待提交**） | 已完成（提交待做） |
| 2 | **Stage 11（新拆分）：本地浏览器调色台硬化**（原 Stage 10 的 Studio MVP） | 编码代理 | Stage 10 原语提交；本地 MVP 代码；用户确认范围 | P0 硬化：预览 / 导出分离、并发 429、上传解码像素上限、会话内存 / 临时预算、Host / Origin、契约字段、`test_studio_security_stage10.py`、`docs/studio.md`、无头 UI smoke、12MP 基准（**已实现 / 测试 / 文档，待评审与单独提交**） | 已完成（工作区）；建议 `0.11.0` |
| 3 | **WP2 / Stage 12（原 Stage 11）：参考集校准 + 子风格配方** | 编码代理 + 用户参考 | WP1 + WP0 ≥ 最低样本（＋如用户要求先硬化 Studio） | 校准 JSON、稳定性报告、`apply_substyle` / 配方 + 验收 | L（依赖参考集质量） |
| 4 | **WP3 / Stage 13（原 Stage 12）：Agent 工具 + 剩余 UI 增强 / `mono`** | 编码代理 | 用户确认优先级 / `mono` 偏好；Stage 11 的 UI 基础 | 自动蒙版 / 子风格 Agent 工具、UI 增强、可能的第 9 个预设 | M–L |
| 5 | **WP4：模型 / 更多场景 / 训练衔接** | 用户 + 编码代理 | 用户模型 / 数据 | 分割模型接入、更多真实照片、性能、schema | 长期 |

**决策树（按用户最新指示调整）**：

- 用户没有特别指示 → 先提交 Stage 10 原语，再评审 / 单独提交 Stage 11 Studio（均已在
  工作区完成）；同时请用户收集参考图（WP0）。参考集到位后可做 Stage 12（原 Stage 11）
  校准 / 配方，或按用户优先级并行。
- 用户说“先做参考集 / 配方” → 先准备 / 校准参考集，Stage 12（原 Stage 11）可提前；
  提交顺序仍按拆分处理，不得把未提交 Studio 说成已发布。
- 用户暂时无法提供参考图 → 提交 Stage 10 → 评审 / 提交 Stage 11（Studio 硬化）→ 按用户
  确认做 Stage 13（Agent / mono）；Stage 12（原 Stage 11）保持阻塞，**不伪造校准或配方**；
  `constraints_only` 不动。
- 用户明确同意做内容编辑 / 天空替换等 → 必须单独讨论、修改核心原则与守卫，放
  `experiment/*`，不混进本计划；当前没有授权。

> **编号说明**：原计划是 Stage 10 原语 → Stage 11 校准 / 配方 → Stage 12 UI / Agent /
> mono。因为 Stage 10 工作区同时含未硬化的 Studio MVP，已决定把交付拆开：
> **Stage 11 = 本地浏览器调色台硬化，原 Stage 11 / 12 顺延为 Stage 12 / 13**。
> 此重新编号为**提议，待用户确认**；未确认前按本文件标注的对应关系（Stage 12 =
> 原 Stage 11，Stage 13 = 原 Stage 12）执行，不改变 `constraints_only` 或已实现能力。

## 3. WP0：用户本地参考集（先准备，不阻塞 WP1）

> Owner：用户。编码代理不能代抓 Instagram；不要下载 / 转载 / 入库作品。

**目标**：每个子风格 8–20 张**本地、个人研究用**参考图；多场景、按变体分组；用来
校准约束、判断“稳定性”，而不是给算法抄参数。

- 目录：
  - 参考图：`build/references/<substyle_id>/`（png / jpg / webp / tiff；不递归）；
  - 蒙版（仅 `clarity_asymmetry` 必需）：`build/references/<substyle_id>_masks/<同名 stem>.png`；
  - 校准输出：`build/calibrations/<substyle_id>.json`（不入库；可复现）。
- 取样规则（详见 [`docs/substyles.md`](docs/substyles.md) §5）：
  - 多场景、多光线、多构图；不要同一张照片裁多份凑数；
  - 只收**目标变体**：`color_reflective_layers` 别混入 Leiter 的黑白 / 强抽象作品；
    `night_cold_warm` 可按有窗光 / 少窗光 / 无窗光分组；`mono_light_street` 别把夜景
    硬光和正午硬光混成一个包络；
  - 对“明显不像”的反例也保留几张做对照检查，不要只收完美样本；
  - `clarity_asymmetry`：蒙版标“应更清晰区域”（人物 / 屏幕 / 反射 / 光斑等），
    **不要默认等于人物主体**；没有蒙版时该指标不会被校准。
- 用户 / 编码代理执行的命令：

```powershell
python main.py substyle calibrate mono_quiet build/references/mono_quiet ^
    --output build/calibrations/mono_quiet.json ^
    --source-note "本地个人研究参考集；多场景"
python main.py substyle calibrate clarity_asymmetry build/references/clarity_asymmetry ^
    --mask-dir build/references/clarity_asymmetry_masks ^
    --output build/calibrations/clarity_asymmetry.json
```

- 校准后看什么：
  - 样本量 / 场景覆盖（<8 有警告）；
  - 每个指标的 P25–P75、std 相对中位数；过宽 / 过窄都可能说明不稳定或样本单一；
  - 布尔一致性（`monochrome` 混合 → 参考集混入彩色，先清理）；
  - 缺失蒙版 / 缺失指标；
  - **不是**“数值越小越像”；不通过只表示偏离参考观测范围，可能是场景不同。
- **完成标准**：至少 `mono_quiet`、`clarity_asymmetry`、`night_cold_warm`（或用户指定
  的 2–3 个）有 8+ 张本地参考图；`clarity_asymmetry` 有对应蒙版；校准 JSON 保存；
  稳定性摘要写入 `PROGRESS.md` / 校准记录（不写入图片 / 路径）。
- 注意：参考图版权归原作者；用户只做本地个人研究 / 训练准备；不要放进仓库或公开
  分发；`--source-note` 不要写敏感信息。

## 4. WP1 / Stage 10：非生成式原语（已实现并验证；待提交）

> **状态更新**：`ClarityEffect`（含高光余量连续性修复）与 `SplitToneEffect` 已实现、
> 测试并通过真实照片验证；操作目录 18 种、效果 10 个；文档见
> [`docs/primitives.md`](docs/primitives.md) 与
> [`docs/primitives-validation.md`](docs/primitives-validation.md)。Stage 10 交付**只含
> 原语 + 导出 / catalog / 测试 + 文档同步**；`ai_photography/studio/`、`main.py` 的
> studio 接线、`test_studio_stage10.py` / `test_studio_security_stage10.py` / `docs/studio.md`
> 留在工作区给 Stage 11（已在工作区完成硬化，仍未提交 / 未交付），**不属于 Stage 10
> 交付，也不能描述为已交付**。以下原设计要点保留作验收记录 / 约束参考。

**目标**：补齐子风格配方缺的两个原语。**不做**子风格预设 / 配方 / 自动选参；不做
内容生成；不改 `looks/`、`auto/`、`substyles/` 的 `constraints_only` 状态；不训练。

**分支**：`feat/stage-10-primitives-studio`（工作区分支）；版本 `0.10.0`。

### 4.1 `ClarityEffect`（清晰度 / 局部微对比分配）

- 类型：`VisualEffect`，`effect_family="tone"`；`type_name` 如 `clarity`；可被
  `Editor.add_adjustment(..., mask=...)` 局部化；自动进入历史 / 审计 / 训练样本 /
  Agent 通用编辑工具。
- 目标：通过**亮度局部对比**让已有细节更清楚（或局部更安静），服务于
  `clarity_asymmetry`、`mono_*`、`complex_color_layers` 等；**不是**生成虚化 /
  背景替换 / 内容重绘。
- 建议参数（最终按 `effects/` 约定与测试确定）：
  - `strength`：`[0, 1]`，默认 0 恒等；
  - `radius`：局部对比半径，按短边比例（如 `0.015–0.03`，参考 `SoftGlowEffect` 的
    `radius` 约定），默认约 `0.02`；
  - 建议内部有**软限幅 / 高光阴影保护**，避免白边、黑边、光晕、噪点放大；不改色相
    （亮度变化为主，必要时保持色度比例）。
- 算法方向（供参考，不强制）：亮度 `Y` 的高斯低频 `Y_blur`；细节 `D = Y - Y_blur`；
  对 `D` 做软限幅 / 保护权重；按 `strength` 将 `D` 加回亮度；保持颜色关系；不做
  多尺度锐化堆叠、不做局部 tone mapping 的强光晕。测试必须量化 halo / 裁切，而不是
  只看“看起来更清楚”。
- 必测 / 验收：
  - `strength=0` 恒等；确定性；参数范围 / 非法值；JSON 序列化；
  - 正强度使局部细节能量 / 局部对比上升；全局平均亮度不发生明显漂移；色相 / 彩度
    不大幅改变；不产生大片裁切或超出 `[0,1]`（最终由 Pipeline 裁剪）；
  - 阶跃边缘的过冲 / 下冲有界（halo 测试）；暗部 / 高光保护；噪声不会被夸张放大；
  - 蒙版局部化：蒙版内变化、蒙版外基本不变；历史 / 撤销 / 审计 / 训练样本；
    `ContentGuard` 默认允许；Agent `operation_catalog` 可添加 / 参数校验；
  - 真实照片 sanity：黑白建筑（暗墙 / 窗框 / 百叶）、花照、合成风景；输出本地
    `build/`，不提交用户照片；
  - 用 `substyle profile` 验证 `detail_energy_fine` 与 `mask_detail_ratio` 方向
    正确（仅工具验证，不宣称审美正确）。
- 边界：不得改变结构 / 位置 / 纹理内容；不得生成虚化或替换背景；不得把“清晰度”
  做成生成式超分；负向柔化如需要可后续评估（本阶段可不做，优先正强度 + 蒙版分配）。

### 4.2 `SplitToneEffect`（冷暖分离 / 高光暖 + 阴影冷）

- 类型：`VisualEffect`，`effect_family="color"`；`type_name` 如 `split_tone`；
  可局部化；进入历史 / 审计 / 训练样本；默认守卫允许（family=color）。
- 目标：给已有像素做高光 / 阴影的**色彩分级**，服务于 `night_cold_warm`、
  `night_cyan_orange`、`complex_color_layers` 等；**不生成光源 / 霓虹 / 窗光 / 云彩**；
  不改变亮度结构与内容。
- 建议参数（最终按约定确定）：
  - `strength`：`[0, 1]`，默认 0 恒等；
  - `shadow_hue` / `highlight_hue`：`[0, 360)`，默认冷蓝（如 220°）/ 暖橙（如 45°）；
  - `shadow_tint` / `highlight_tint`：`[0, 1]`，各色彩强度；默认可为 0 或小值，但
    `strength=0` 必须恒等；
  - `balance`：阴影 / 高光权重平衡（`[-1, 1]` 或 `[0, 1]`，实现时定）；
  - 可选 `protect_neutrals` / 明度保护；不要默认把灰阶染满。
- 算法方向（供参考）：在 OKLab / OKLCh 中按亮度平滑权重给阴影 / 高光加色度，保持
  感知亮度 L 尽量不变；用 `oklab_to_rgb` 的柔和色域压缩；高光 / 阴影权重平滑；避免
  在纯黑 / 纯白上硬染色；不做全局白平衡的替代品（它不改变原有色温关系，只加分级）。
- 必测 / 验收：
  - `strength=0` 恒等；确定性；范围校验；序列化；局部蒙版；历史 / 审计 / 训练样本；
    守卫放行；Agent catalog；
  - 冷阴影 / 暖高光（及反向）在 OKLab 上的方向正确；感知亮度变化小；无通道裁切
    / 色域溢出；灰阶不被明显染色（在默认 / 中性设置下）；
  - 色彩不变成整图单色染色；保留中性 / 其他色；强度边界不产生荧光；
  - 真实照片 sanity（夜景 / 黑白 / 花照 / 合成图）；与现有 `WhiteBalance`、
    `FilmicTone`、`Vibrance` 叠加可解释；局部节点 + 蒙版可做“窗光暖 / 环境冷”
    已有区域强化（不生成窗光）；
  - 用 `substyle profile` 检查 `warm_highlight_fraction` / `cool_shadow_fraction` /
    `warm_cool_balance` 方向（仅工具验证）。
- 边界：不生成任何光源 / 窗 / 霓虹 / 雨 / 雾；不替换天空；不改物体颜色身份到
  失真；不把 `SplitToneEffect` 说成“夜景模拟器”；暖窗 / 霓虹需要原图已有的像素。

### 4.3 Stage 10 集成 / 交付

- 注册 / 导出：`@register_adjustment`、`effects/__init__.py`、根 `__init__.py`；
- Agent：`agent/catalog.py` 新增两种操作（操作目录 16 → 18；工具总数仍是 18 + 7，
  除非另加工具）；同步 `test_agent_tools.py` 的目录覆盖 / 默认值测试；
- 文档：`README.md`（功能、操作目录数量、测试数、CLI/API）、`CLAUDE.md`（阶段记录 /
  代码地图 / 当前版本 / 约束）、`docs/substyles.md` §3.2 的“缺口”更新（clarity /
  split-tone 已实现，但配方仍未实现），必要的新 `docs/` 说明（算法、参数、边界、
  真实照片对照、局限）；`HANDOFF.md` / `PROGRESS.md` / `NEXT_STEPS.md` 同步；
- 版本 `0.10.0`；测试数更新；全套测试通过；
- 提交 / 推送按 `CLAUDE.md` 流程（分支 `feat/stage-10-primitives` → 合入 `main`）；
  不提交用户照片 / 参考作品 / `build/`；
- **不做**：子风格预设 / 配方、`recipe_available` 标记、自动选参、交付 Studio / UI、
  自动蒙版工具、训练、参考作品下载。
- **完成标准（Definition of Done）**：两效果在 `Editor` / `Agent` / 历史 / 审计 /
  训练样本 / 蒙版局部化下可用；测试覆盖上述验收；真实照片 sanity 完成且记录在
  docs / 本地（不提交照片）；无新依赖；全套测试通过；文档与下一步同步；没有把
  “效果原语”冒充“子风格配方”。

## 5. WP2 / Stage 12（原 Stage 11）：参考集校准 + 子风格配方

> 编号为拆分后的提议（待用户确认）：原 Stage 11 顺延为 Stage 12。

**前置条件**：WP1 / Stage 10 原语已合入；WP0 至少 2–3 个目标子风格有 8+ 张本地参考图
（`clarity_asymmetry` 有蒙版）。若参考集没就绪 → 不开始配方；先做 Stage 11（Studio
硬化）或等待；保持 `constraints_only`。

**步骤**：

1. **校准**：对每个目标子风格运行 `substyle calibrate`；检查 warnings / coverage /
   缺失蒙版；保存 `build/calibrations/<id>.json`（本地）。
2. **稳定性判断**：输出一份简短表（写入 `PROGRESS.md` 或 `docs/substyles.md`，不含
   图片 / 路径）：子风格、样本数、场景分组、保留的指标、剔除的指标、包络范围、
   缺失项、失败案例。**不要把参考观测包络直接当损失边界**；只保留在场景变化下
   稳定、与操作逻辑一致的指标。
3. **配方设计**：在 `substyles/recipes.py`（或团队选定的模块）新增**确定性配方层**；
   建议接口：
   - `SubstyleRecipe` / `build_substyle_adjustments(substyle_id, strength=1.0, ...)`
     返回普通已登记节点（含必要蒙版）；
   - `apply_substyle(editor, substyle_id, ..., masks=...)`：先 `editor.guard.evaluate`
     全量预检（任一拒绝 → 整体 `ContentPolicyError`，不留部分节点 / 审计），再逐节点
     `Editor.add_adjustment`；风格 / 效果 / 蒙版照常进入历史 / 审计 / 训练样本；
   - `clarity_asymmetry` 必须提供 `defined_region` 蒙版；缺蒙版不能默默退化为全局
     清晰度（明确报错 / 跳过并说明）；不要默认主体 = 人物；
   - 配方只用普通节点 + 蒙版 + 本阶段前的原语；**不生成**反射 / 雨雾 / 霓虹 / 窗光 /
     遮挡；不按摄影师名字命名预设；不复制具体作品；
   - `implementation_status` 只有实际实现、测试、真实照片与检查验证后才改为
     `recipe_available`；未实现的保持 `constraints_only`；不要一次强行做全部 7 个。
4. **优先顺序（建议）**：
   - 先做能体现两个新原语的：`clarity_asymmetry`（需蒙版）、`night_cold_warm`、
     `night_cyan_orange`；
   - 再做 `mono_quiet` / `mono_light_street`（依赖现有 filmic / 黑白基底 + 可选 clarity）；
   - 最后 `color_reflective_layers` / `complex_color_layers`（依赖现有 vibrance /
     filmic / glow + split-tone / clarity；注意不生成反射 / 遮挡）；
   - 每个配方先用 `substyle check` 跑目标 / 反例 / 场景变化样本；记录 pass / partial /
     fail 与人工审阅结论；失败案例留档。
5. **接线**：CLI（如 `main.py substyle apply` 或经用户确认的入口）、`AgentToolbox`
   工具（只读 / 编辑 / 确认门控按规则；不要绕过守卫）、示例、文档、测试；新增
   `apply_substyle` 的测试（预检失败不留节点 / 审计、蒙版必需、历史 / 撤销 / 训练
   样本、配方顺序 / 参数、不生成内容、约束检查）。版本递增，全套测试通过。
6. **完成标准**：至少 2–3 个目标子风格有真实配方 + 校准依据 + `substyle check` 结果
   + 真实照片 / 反例记录；其余明确保持 `constraints_only`；无参考集时不伪造；没有
   用全局预设冒充；没有生成式内容；`pass` 不被宣传为“像某位摄影师”。

**若没有参考集**：不要写“近似配方”；可以做 WP1 或 WP3。可先准备配方框架 /
接口与合成测试，但不得在文档 / UI 中宣称已完成子风格；`implementation_status` 保持
`constraints_only`。

## 6. WP3 / Stage 13（原 Stage 12）：交互窗口增强 + Agent + `mono`（可按用户优先级调整）

> 编号为拆分后的提议（待用户确认）：原 Stage 12 顺延为 Stage 13。**本地浏览器调色台
> 硬化单独作为 Stage 11**（见 §2 与 HANDOFF，已在工作区完成、尚未提交 / 交付）；本节
> 的 UI 工作指硬化完成后的体验增强与接入，不把未提交 Studio 当交付。

### 6.1 交互窗口增强（用户已多次询问；Stage 11 先硬化本地浏览器 MVP）

- 现状：Stage 11 本地浏览器调色台硬化已在工作区完成（`ai_photography/studio/` +
  `main.py studio` + `docs/studio.md` + 18 功能 + 13 安全测试 + 12MP 基准 / 无头 Chrome
  smoke），但**尚未 commit / push、不是已发布产品**；仅本机 loopback、CPU 导出可能数秒
  至数十秒、预览是降分辨率近似、自动蒙版启发式（无模型 / 建筑人物不猜）、子风格全部
  `constraints_only`（无配方 / 校准 / `mono` / Agent）；评审 / 单独提交后再做本节体验增强。
- 硬化后再按本阶段做体验增强（蒙版叠加、子风格面板、撤销重做 / 历史、批量等）；
  仍推荐本地浏览器方案（标准库 + 原生 HTML/JS/CSS，无新依赖；仅监听 `127.0.0.1`；
  Jetson 上可本机 / 局域网访问需用户确认安全边界）。
- 最低功能集：
  - 选图（本地路径 / 拖入；不要做任意远程上传 / 外传）；
  - 预设 / 力度 / 6 维偏好；`mono`（若确认）；自动蒙版方案预览 / 应用；
  - 子风格 `profile`、本地 `calibrate`（只读本地参考目录）、`check` 结果展示；
  - 蒙版叠加预览（自动 / 手动 / “应更清晰区域”）；前后对比；
  - 节点列表 / 启停 / 参数 / 撤销重做 / 历史；导出（**不覆盖原图**）；CPU 预览用
    缩小图，导出用原图；
  - 明确显示 `constraints_only` / 无配方 / 校准状态，不误导。
- 安全 / 工程：本地路径校验、禁止任意写 / 任意读、无网络上传、CSRF / 绑定 loopback、
  不记录用户照片；UI 代码不直接改像素，必须复用 `Editor` / `Pipeline` / `substyle`
  服务层；测试服务端 handler + 核心流程，浏览器端可用手动 smoke / 不引入新依赖的
  轻量测试；文档写清启动方式与限制。
- 验收：用户可实际打开页面选图、看前后、调参、应用自动蒙版 / 检查子风格、导出；
  原图字节不变；无新运行依赖；测试 / 文档 / 交接更新。

### 6.2 `mono` 预设 / 黑白默认值（待用户确认）

- 先问清用户偏好（自动方案 vs 旧全局柔调；中性 / 微暖 / 更通透 / 保留对比）；
- 若确认：`looks/presets.py` 第 9 个预设 `mono`（中性黑白柔调；是否微暖可选）；同步
  Agent 预设目录 8 → 9、测试、文档、示例；不要改变自动方案的黑白行为（除非用户
  明确要求）；不要自动给黑白上色 / 加暖。

### 6.3 Agent 工具（不接 LLM）

- 自动蒙版：`preview_auto_plan`（只读，返回 `to_dict` / 区域 / 跳过原因）、
  `apply_auto_plan`（编辑；确认门控 / 守卫；计划校验）；
- 子风格：`preview_substyle` / `substyle_profile` / `substyle_check`（只读）、
  `apply_substyle`（编辑；与 WP2 一起）；
- 同步 `AgentToolbox` 工具数量 / 测试 / README / CLAUDE / catalog；仍不接 LLM、不做
  自动编排 / 审美学习；不把参考图路径 / 校准文件内容暴露给远程模型（除非用户
  明确授权并做脱敏）；Agent 工具参数 / 结果严格 JSON。

### 6.4 完成标准

- UI 可实际使用、有测试 / 文档、无新依赖 / 不绕过 Editor / 守卫 / 原图保护；
- Agent 工具只通过公开 API，有确认门控 / 结构化错误 / 测试；
- `mono` 仅在用户确认后落地，且与自动方案黑白行为不冲突。

## 7. WP4：长期 / 用户依赖

- 真实分割模型接入（Jetson 训练或外部推理）→ `MaskProvider` / `--provider-dir`；
  评估天空 / 建筑 / 前景 / 人物蒙版质量与失败案例；用于自动方案与 `clarity_asymmetry`
  的“应更清晰区域”来源之一（仍需人工校验）。
- 更多真实场景评估：人像肤色、夜景、霓虹、雪景、强逆光、建筑细边缘；建立成功 /
  失败案例；参考集按场景分组。
- 性能基准：`StyleProfile` / 批量校准 / `ClarityEffect` / `SplitToneEffect` /
  UI 预览；Jetson / 树莓派；记录在 README（不做易波动的时间断言）。
- 训练衔接：把校准 JSON / `substyle:<id>` 接入用户训练 / 筛选；如需
  `TrainingSample.substyle_id`，升级 schema 并保持旧样本兼容（需用户确认）。
- LLM 接入 / 自动 Agent 编排 / 审美学习：只有用户明确要求后另立阶段；审美学习按
  用户安排靠后；不改变非生成式原则。
- 更高级光照 / 内容编辑：**只有用户明确同意放宽核心原则才考虑**，单独设计、
  验证、审计；`experiment/content-edits` 继续等待；不混入 `main` 默认。

## 8. 用户需要确认的问题 / 未回复时的默认

| 问题 | 未回复时的默认 |
| --- | --- |
| 本地参考集：哪些子风格先做、何时能提供？ | 先做 WP1；WP2 保持阻塞；不伪造校准；WP3 可做 |
| 下一步优先级：原语 / Studio / 配方 / Agent？ | Stage 10 原语先提交；再评审 / 单独提交 Stage 11 Studio（工作区已完成、未提交）；Stage 12 配方（若参考集已到可提前）；Stage 13 按用户确认；编号提议待确认 |
| 黑白建筑偏好 / `mono` 预设是否添加？ | 先不添加 `mono`；不改 `looks/` 8 预设；自动方案黑白行为不变 |
| 交互窗口：浏览器还是桌面？ | 浏览器本地调色台（标准库，无新依赖，loopback） |
| 是否允许把参考图从公开页面取来校准？ | 不抓取 / 不下载；由用户本地收集，或用户明确授权具体来源后再评估版权 / ToS |
| 是否把 `substyle_id` 加入 `TrainingSample`？ | 不改 schema；暂用 `Feedback.tags` 的 `substyle:<id>` 或外部 manifest |
| 是否要自动选子风格 / 自动审美？ | 不做；仅显式调用 / 校准检查；审美学习靠后 |
| 是否要真正的天空替换 / 生成式内容？ | 不做；需用户明确批准并单独修改原则 / 守卫 / 审计 / 验证，放 `experiment/*` |

## 9. Definition of Done / 交接检查（每个工作包结束都做）

- [ ] 全套测试通过（`python -m unittest discover -s ai_photography/tests -t . -v`）；
- [ ] 新功能有真实测试，不是空函数 / 假接口；失败路径 / 校验 / 序列化 / 守卫 /
      审计 / 历史 / 蒙版 / 训练样本按需覆盖；
- [ ] 不新增依赖（除非有明确理由并获用户同意）；新操作同步 Agent catalog；
- [ ] 不破坏非生成式 / 非破坏性 / 原图只读 / 不增删内容 / 不绕过守卫；
- [ ] 不把 `constraints_only` 改成 `recipe_available` 除非有真实配方 + 校准 + 检查 +
      真实照片验证；
- [ ] 不提交用户照片、参考作品、`build/`、密钥、`__pycache__`；
- [ ] `README.md` / `CLAUDE.md` / `HANDOFF.md` / `PROGRESS.md` / `NEXT_STEPS.md` /
      `docs/` 同步；版本 / 测试数更新；
- [ ] 阶段提交 / 推送；`git status` 干净；不 force push `main`；
- [ ] 如果模型 / 训练 / LLM / 内容编辑不在范围内，明确写“未做”而不是暗示已做；
- [ ] 交接：更新“下一步”与未决问题；记录真实照片 / 反例 / 失败结果（不提交照片）。

## 10. 接手第一天（10 分钟版）

1. 跑测试（当前工作区期望 414，其中不含 Studio 测试的原语套件为 382）；
   确认 `git status`、`main` 与远程状态（Stage 10 原语 / 文档与 Stage 11 Studio 均在工作区
   完成、均待提交，先按 HANDOFF 处理拆分提交）；
2. 读 [`HANDOFF.md`](HANDOFF.md) §0 / §2 / §3 / §6 / §7 与本文件 §2 / §4；
3. 跑 `python main.py substyle list --json`、`substyle profile` 一张本地图，理解
   `constraints_only` 与“不是审美评分”；
4. 确认用户优先级 / 是否有本地参考图；Stage 10 原语与 Stage 11 Studio 硬化均已在
   工作区完成但未提交，**下一步默认先提交 Stage 10，再评审 / 提交 Stage 11**；参考集
   到位可做 Stage 12（原 Stage 11）校准 / 配方；同时请用户准备 `build/references/`；
5. 不要先做 7 个子风格预设或把 `constraints_only` 改成 `recipe_available`；
6. 完成后按 §9 交付；把真实照片结果 / 失败案例 / 未决问题写进文档，再请用户确认
   下一步（Stage 11 Studio 硬化 / Stage 12 参考集配方 / Stage 13 Agent / `mono`）。

---

**当前一句话交接**：Stage 10 已补齐 `ClarityEffect` / `SplitToneEffect` 两个非生成式
原语，Stage 11 本地浏览器调色台硬化也已在工作区完成（预览降分辨率近似 / 导出完整
分辨率、并发 429、文件头尺寸检查、Host / Origin、`docs/studio.md`、18 + 13 测试、
12MP 基准、无头 Chrome smoke），**两者均尚未 commit / push**；仅本机 loopback、CPU 导出
可能数秒至数十秒、预览近似、自动蒙版启发式、子风格仍全部 `constraints_only`（无配方 /
校准 / `mono` / Agent）。下一步按提议拆分：先提交 Stage 10，再评审 / 单独提交 Stage 11
（建议 `0.11.0`；原 Stage 11 校准配方顺延为 Stage 12，原 Stage 12 Agent / mono 顺延为
Stage 13；编号待用户确认）。参考集未到不写配方、不伪造校准、`constraints_only` 不动。
