# 交接文档（HANDOFF）

> 面向接手的编码代理 / 开发者（Codex、Grok Bot 或其他）。先读本文件，再读
> [`NEXT_STEPS.md`](NEXT_STEPS.md)（**后续执行计划，先做哪一步看它**）、
> [`CLAUDE.md`](CLAUDE.md)、[`README.md`](README.md)、[`PROGRESS.md`](PROGRESS.md)、
> [`docs/auto-masks.md`](docs/auto-masks.md) 与 [`docs/substyles.md`](docs/substyles.md)。
>
> 交接时间：2026-12-19（Asia/Shanghai）。当前阶段：**第十一阶段（抗压缩块清晰度 + 双层软 IQR 校准 + 子风格主导配方总控 + `TrainingSample 1.1` + Agent 闭环）已完成**；
> 后续执行计划见 [`NEXT_STEPS.md`](NEXT_STEPS.md)。
> 仓库：<https://github.com/Wenjun6326/ai-photography-post-processing>（公开）；默认分支 `main`。
> 第九阶段基线提交：`974177e`；第十与第十一阶段已合入 `main`，以 `git log` 为准。

## 0. 接手先做这三件事

```powershell
# 工作目录（Windows 环境；Python 3.13.3 在 A:\py\python.exe，PATH 中可用 python）
cd D:\WriteCould
git status --short --branch
git log --oneline --decorate -8

# 跑全套测试（当前应为 330 个通过）
python -m unittest discover -s ai_photography/tests -t . -v
```

- 当前预期：测试 **330 个全过**，版本 `0.11.0`。
- 第十一阶段已完成：包含抗 8×8 JPEG 块伪影中频清晰度、双层软 IQR 校准（`substyle-calibration/1.1` + `deviation_score`）、`AutoMaskPlanner.detect_regions` + 7 个确定性非生成式子风格配方（支持替换旧 `style:*` 基底防重复堆叠）、`TrainingSample 1.1` 成对偏好导出、`AgentToolbox` 5 个新工具（23 基础 + 7 可选）以及 `main.py substyle apply`；真实参考集校准 JSON 仍需用户在本地参考图目录生成。
- 下一阶段（Stage 12）：归一化 `[0, 1]` 蒙版坐标、1024px 实时预览代理管线 + 节点缓存、本地零构建 Web 交互调色台。
- 开始改动前先确认 `git status` 干净；不要 force push `main`。

### 0.1 接下来做什么（先看这里）

**完整执行计划、参数建议、验收标准与默认决策见 [`NEXT_STEPS.md`](NEXT_STEPS.md)。**
摘要如下（默认顺序；用户明确改优先级时以用户为准）：

1. **立即开始：Stage 10 / WP1 —— 两个非生成式原语**（不需要用户参考集）：
   - `ClarityEffect`（清晰度 / 局部微对比分配；支持蒙版；严控光晕 / 裁切 / 噪点）；
   - `SplitToneEffect`（暖高光 / 冷阴影色彩分级；保持亮度；不生成光源 / 内容）；
   - 完成注册、Agent catalog、测试、真实照片 sanity、README / CLAUDE / docs；
     **不做**子风格预设 / 配方、不改 `constraints_only`、不做训练 / UI；
   - 分支建议 `feat/stage-10-primitives`，版本建议 `0.10.0`。
2. **并行（用户做）：WP0 参考集** —— 每目标子风格 8–20 张本地参考图；多场景、按变体
   分组；`clarity_asymmetry` 准备“应更清晰区域”蒙版；放 `build/references/`，**不入库**。
3. **参考集到位后：Stage 11 / WP2 —— 校准 + 子风格配方**：
   - `substyle calibrate` → 看 P25–P75 / std / 布尔一致性 / 缺失蒙版 / 失败案例；
   - 在 `substyles/recipes.py`（或等价模块）实现 `apply_substyle`：普通节点 + 蒙版 +
     两个原语；先 `guard.evaluate` 预检再写入；`clarity_asymmetry` 必须提供
     `defined_region` 蒙版；只有完成校准 + 检查 + 真实照片 / 反例验证的子风格才把
     `implementation_status` 改成 `recipe_available`；其余保持 `constraints_only`；
   - 不按摄影师名字命名，不复制作品，不生成反射 / 雨雾 / 霓虹 / 窗光 / 遮挡。
4. **可并行 / 用户确认后：Stage 12 / WP3 —— 正式交互窗口 + Agent + `mono`**：
   - 优先推荐本地浏览器调色台（标准库 + 原生前端，无新依赖，loopback）；显示预设 /
     自动蒙版 / 子风格 profile / 校准 / check / 蒙版叠加 / 前后对比 / 导出；
   - Agent：`preview_auto_plan` / `apply_auto_plan`、子风格只读 / 应用工具；不接 LLM；
   - `mono` 预设：等用户确认黑白偏好后再加；当前 `looks/` 仍 8 个预设。
5. **长期：WP4** —— 用户 Jetson 分割模型接入、更多真实场景、性能、训练衔接、
   schema 评估；内容编辑 / 天空替换需用户明确批准并另行设计，当前不做。

**默认决策（用户未回复时）**：无特别指示 → 先做 Stage 10；参考集未到 → 不写配方、
不伪造校准，可先做 Stage 12 UI；浏览器优先；不加 `mono`；不改 `TrainingSample`
schema；不抓取 / 下载参考作品；不做自动审美 / LLM。详细表格见
[`NEXT_STEPS.md`](NEXT_STEPS.md) §8。

## 1. 用户要什么 / 不要什么

### 产品目标

“真实照片，真实后期”：像专业后期师一样分析照片、选择非生成式调整并检查结果。
不是 AI 生图 / 生成式重绘工具。当前核心是**可撤销的普通节点 + 蒙版 + 审计 + 风格预设 +
自动局部规划 + 参考驱动的子风格约束**。

### 不可违背的原则（详细规则见 `CLAUDE.md`）

1. 不改物体身份、结构、形状、位置、纹理；不凭空增删物体；
2. 禁止生成式重绘 / 扩散模型 / 内容感知填充 / 天空替换 / 凭空添加太阳实体；
3. 允许影调、色彩、曝光、白平衡、光照、雾气、辉光、氛围等真实后期；局部效果必须
   经蒙版限制作用范围；
4. 原始照片只读；输出不能覆盖原图；所有编辑可撤销、重做、关闭、改参；
5. 不虚构能力：没实现就明说，不用空函数 / 假接口；
6. 模型训练、权重、审美学习由用户自行实施（Jetson 等设备）；仓库只提供数据格式、
   模型接口、工程 → 训练样本桥与训练前的参考集约束工具；**不要**擅自加入训练循环、
   LLM 客户端或权重；
7. 不提交用户照片、个人数据、密钥、参考作品、`build/` 产物、`__pycache__`；只提交
   可复现的合成图、文档与代码。

### 分支约定

- `main`：稳定、全部测试通过；阶段完成后合入并推送；禁止 force push。
- `feat/*` / `stage-*`：阶段开发；阶段完成后合入 `main`，分支保留作为记录。
- `experiment/*`：不自动合并；涉及放宽核心原则（天空替换 / 生成式内容 / 加实体）必须
  用户明确批准并显式 opt-in。现有 `experiment/bolder-style`（历史偏硬候选，不合并）、
  `experiment/content-edits`（仅设计，等待用户明确批准）保持原样，不要动。
- 当前阶段分支：`feat/stage-9-substyles`（已合入 `main` 并推送）。

## 2. 最新用户意图（2026-12-18，2026-12-19 补充）

按时间顺序：

1. 第七阶段完成后，用户发来**黑白建筑照**（本地 `build/architecture/IMG_20261030_150643_677.jpg`，
   不提交），只说“试试”。我们做了纯黑白柔调配方并交付。
2. 用户问“这个算法你做交互窗口了吗”。回答：**还没有**，只有 CLI / API / Agent 工具；
   建议做浏览器调色台或 Tkinter 桌面窗口。
3. 用户说“你打开命令行窗口我看看”。我们在本地写了临时交互台
   `build/console/cli_studio.py`（未入库），用 Windows Terminal 打开，可选照片 /
   推荐方案 / 自定义风格 / 自动蒙版方案。
4. 用户问“他能不能根据照片，自主使用蒙版”。我们说明当时能力边界，提出启发式 /
   模型 / 两者都做。
5. 用户明确：“**那你就两者都做吧，做好提交一次，外加请你做一个交接文件跟进度文件，
   我可能会交手给 codex 和 grok bot**”。→ 第八阶段：启发式自动蒙版 + 模型 / 外部
   蒙版 + 自动规划 + CLI + 测试 + `HANDOFF.md` / `PROGRESS.md`（一次提交）。
6. 用户提供了一批摄影师 / 平台参考：Dimpy Bhalotia（+ Pure Street Photography）、
   Rui Palha、Saul Leiter（纪念页 + 官方基金会）、Dario Bonetto、Todd Hido、
   Lasse Erkola、Alex Webb / Rebecca Norris Webb；并强调这些账号是“**视觉参考库**，
   而非**参数标签源**”，真正需要的是从作品中提取操作逻辑（暗部过渡策略、清晰度
   分配方式、冷暖面积比例），判断效果在不同场景下是否稳定出现，再决定是否纳入某个
   **子风格 ID 的训练约束**。
   → 第九阶段（本次）：参考库 + 7 个子风格 ID + 四类操作逻辑 + 52 个风格度量 +
   本地参考集校准 / 候选检查；**没有**直接做摄影师风格预设、没有下载 / 转载参考
   作品、没有训练模型、没有真实参考集校准结果、没有子风格执行配方。
7. 用户问“**交接文件怎么样了，请你写好后面要干什么**”。
   → 2026-12-19：新增 [`NEXT_STEPS.md`](NEXT_STEPS.md)（WP0 参考集 / Stage 10 原语 /
   Stage 11 校准配方 / Stage 12 UI·Agent·mono / WP4；参数建议、验收、默认决策），
   并在 HANDOFF §0.1 / §8、PROGRESS §5、README 路线图、CLAUDE 后续阶段中同步。
   **默认下一步：Stage 10（`ClarityEffect` + `SplitToneEffect`）立即开始**；参考集由
   用户并行准备；未到参考集不写配方、不伪造校准。

**用户尚未确认的偏好 / 待问事项**（用户未回复时的默认见 [`NEXT_STEPS.md`](NEXT_STEPS.md) §8）：

- 黑白建筑照更喜欢哪一版：全局黑白柔调（旧 `build/architecture/..._soft_mono.jpg`）、
  自动蒙版方案（`build/auto_stage8/arch_auto.jpg`）、还是更通透 / 保留对比 / 微暖？
- 是否把黑白柔调固化为第 9 个预设 `mono`（`looks/` 仍 8 个预设；自动方案内部有中性
  黑白基底；临时交互台有固定配方）；
- 正式交互窗口：浏览器本地调色台（推荐）还是 Tkinter 桌面？目前只有本地临时命令行
  交互台，不是正式产品功能；
- 是否把自动蒙版 / 子风格工具接入 `AgentToolbox`（当前仍 18 + 7 个工具）；
- 用户本地参考图什么时候收集、按什么子风格 / 场景分组；是否愿意先提供一组参考图
  让校准结果更可验证；
- 是否允许把子风格 `substyle_id` 变成 `TrainingSample` 一等字段（需要升级 schema）；
  当前约定是 `Feedback.tags` 的 `substyle:<id>` 或外部 manifest；
- 下一步优先级：默认先做 Stage 10（`clarity` + `split-tone` 原语）→ 参考集校准 /
  Stage 11 配方 → Stage 12 UI；若要先做正式交互窗口 / `mono`，请明确（建议顺序与默认
  见 [`NEXT_STEPS.md`](NEXT_STEPS.md) §2 / §8）。

## 3. 本次交付（第九阶段）一览

### 3.1 代码 / 文档

| 文件 | 内容 |
| --- | --- |
| `ai_photography/substyles/references.py` | 9 个 `ReferenceEntry`：Dimpy Bhalotia、Pure Street Photography、Rui Palha、Saul Leiter 纪念页、Saul Leiter Foundation、Dario Bonetto、Todd Hido、Lasse Erkola、Alex Webb / Rebecca Norris Webb；`account_type`（personal / joint / memorial / foundation / platform）、链接、focus、use_for、cautions、context_urls；不保存作品图像 |
| `ai_photography/substyles/catalog.py` | 7 个 `SubstyleSpec` + 四类 `OperationLogic`（暗部过渡 / 清晰度分配 / 冷暖面积 / 色彩层次 / 硬边 / 反射）+ `key_metrics`；全部 `constraints_only`；`clarity_asymmetry` 需要 `defined_region` 蒙版 |
| `ai_photography/substyles/profile.py` | `StyleProfileAnalyzer`、`StyleProfile`、`ToneProfile`（19）/ `ClarityProfile`（15）/ `ColorProfile`（18）、`METRIC_INFO`（52 项）；`max_side=1024` 归一化；OKLab 色度 / 色相；暖 `[330,360) ∪ [0,110)`、冷 `[170,290)`、`C>=0.03`；清晰度 = 亮度高通残差（σ=1.2 / 6.0）+ 明度带占比 + 中央 / 外围 + 蒙版内外比 |
| `ai_photography/substyles/calibration.py` | 本地参考集校准（`substyle-calibration/1`）、候选检查、`pass` / `fail` / `partial` / `unknown`、边界 / 布尔 / 蒙版 / 小样本警告、原子保存、严格加载校验、目录读取 / 同名蒙版解析；不记录图片 / 路径 / 哈希 |
| `ai_photography/substyles/errors.py` | `SubstyleError` / `StyleProfileError` / `CalibrationError` |
| `ai_photography/substyles/__init__.py` | 导出 |
| `ai_photography/__init__.py` | 版本 `0.9.0`；导出 substyles API |
| `main.py` | 新命令 `substyle`：`list` / `profile` / `calibrate` / `check`；`--json`、`--mask`、`--mask-dir`、`--output`、`--max-side`、`--source-note`；check 退出码 0 pass / 2 fail / 3 partial-or-unknown / 1 错误 |
| `examples/substyle_workflow.py` | 独立可运行的参考库 / 度量 / 校准 / 检查示例，与 `main.py substyle` 共用实现 |
| `ai_photography/tests/test_substyles_stage9.py` | **15 个新测试**（总 307） |
| `docs/substyles.md` | 参考库、7 子风格、操作逻辑、52 度量口径、校准稳定性、训练衔接、局限、下一步 |
| `README.md` / `CLAUDE.md` / `HANDOFF.md` / `PROGRESS.md` | 第九阶段说明、路线图、规则、交接与进度 |

**没有改动**：`Editor` / `Pipeline` / `ContentGuard` / `AuditLog` / `looks/` / `auto/` /
`masks/` / `TrainingSample` schema / `requirements.txt`（仍仅 NumPy + OpenCV；无新依赖）。

### 3.2 第九阶段行为（接手先理解）

```text
参考来源（9 个，仅本地阅读 / 链接）
        │
        ▼
SubstyleSpec（7 个）：四类操作逻辑 + key_metrics
        │                         ▲
        │                         │ 结果只是“参考 + 约束 + 度量”，没有配方
        ▼                         │
StyleProfileAnalyzer（52 个代理度量；max_side=1024；可选 mask）
        │
        ├── style profile：单张图 → 52 个指标
        │
        ├── calibrate：本地参考图目录 → min/max/mean/std/p25/median/p75 → calibration JSON
        │       （观察哪些指标稳定；小样本 / 缺蒙版 / 布尔不一致 → warnings）
        │
        └── check：候选成片 + calibration JSON → pass / fail / partial / unknown
                （缺蒙版 / 未校准 → unknown → partial，不伪装通过）
```

- **参考库**：`substyle list` 可看 9 个来源及类型、链接；纪念页、官方基金会、联合账号、
  平台、个人账号分开；`python main.py substyle list --json` 输出全部元数据。
- **7 个子风格 ID**（不含摄影师名字）：
  - `mono_quiet`（黑白 · 安静孤独）← Rui Palha；
  - `mono_light_street`（黑白 · 光感街头）← Dimpy Bhalotia、Pure Street；
  - `color_reflective_layers`（彩色 · 层次与反射）← Saul Leiter 纪念页 + 基金会；
  - `clarity_asymmetry`（清晰度不对称）← Dario Bonetto；
  - `night_cold_warm`（夜景 · 冷暖分离）← Todd Hido；
  - `night_cyan_orange`（夜景 · 青橙低饱和）← Lasse Erkola；
  - `complex_color_layers`（彩色 · 复杂撞色与硬边分层）← Alex Webb / Rebecca Norris Webb。
- **操作逻辑是待校准假设**：全部来自用户方向 + 公开文字描述 + 摄影常识；**没有**
  下载 / 分析 / 转载参考作品；不是对艺术家的权威解读。`implementation_status` 均为
  `constraints_only`。
- **测量口径**：详见 `docs/substyles.md` §4。要点：
  - 分析前缩到长边 ≤ 1024（不放大）；`max_side` 一致才能比较；保存原始 / 分析尺寸；
  - 亮度为 sRGB Rec.709；暗部 < 0.25、高光 ≥ 0.75、死黑 < 0.02；
  - OKLab 彩度 / 色相；暖 / 冷 / other / neutral 为工程近似；
  - 清晰度是亮度高通残差分布（不是主体识别，也不判断“清晰得是否好看”）；
  - 中央 / 外围只作构图代理；真正“清晰度分配给谁”需要 `--mask`；
  - `color.monochrome` 复用 `HeuristicMaskProvider` 的单色判定（OKLab 平均彩度 < 0.022）。
- **校准 / 检查**：`substyle-calibration/1`；无训练、无分类器；观测包络是
  `[min, max]`；`check_substyle` 强制相同的 `max_side`；缺蒙版 / 缺参考指标 /
  布尔不一致 → `unknown`；有 fail → `fail`；无 fail 且有 unknown → `partial`；
  全 pass → `pass`；退出码见上。
- **为什么不做配方**：① 没有真实参考集校准，阈值只是假设；② 仓库没有 clarity 效果、
  没有 split-tone / 冷暖分区效果，用现有全局预设冒充会违反“不虚构能力”；③ 参考中的
  反射 / 雨雾 / 霓虹 / 遮挡 / 窗光不能生成；④ 用户强调“不是参数标签源”。下一步需先
  校准，再实现非生成式原语与配方。

### 3.3 快速验证

```bash
python main.py substyle list --json
python main.py substyle profile build/architecture/IMG_20261030_150643_677.jpg --json
python -m unittest ai_photography.tests.test_substyles_stage9 -v
# 若已收集本地参考集：
python main.py substyle calibrate mono_quiet build/references/mono_quiet --output build/calibrations/mono_quiet.json
python main.py substyle check mono_quiet build/calibrations/mono_quiet.json 候选成片.jpg
```

本地（不提交）对黑白建筑做了工具可复现性检查（分析长边 1024；**不是** `mono_quiet`
校准）：原图 / 自动方案 / 旧全局柔调 P05 = 0.0084 / 0.0783 / 0.0431；死黑 =
0.3427 / 0 / 0；暗部细节占比 = 0.402 / 0.352 / 0.284；均 `monochrome=true`。证明度量能
反映已有方案变化；详细数值与解释见 `docs/substyles.md` §6。注意 1024 分析得到的
P95 等与第八阶段全分辨率指标略有差异。

## 4. 前八阶段保留能力（接手参考）

- **阶段 1–5**：图像 I/O、非破坏性节点 / 历史 / 导出保护、基础 + 扩展调整、蒙版、
  分析、非生成式氛围 / 光照、训练样本与 `TrainingDataset`、`ContentGuard` + 审计、
  SQLite 工程、`AgentToolbox`（不接 LLM）、`openai_tools` / `tool_calls` 解析、确认门控。
- **阶段 6–7**：8 个预设（`natural` / `vivid` / `rich` / `golden` / `cinematic` / `airy` /
  `dramatic` / `filmic`）、`StylePreference`、`apply_look`；`FilmicToneEffect`（抬黑 /
  托阴影 / 高光肩部 / 高光降彩度，逐像素、无光晕）、`VibranceAdjustment`（OKLab）、
  `SunlightEffect`、`SkyToneEffect`（需天空蒙版，不换云）、`FoliageEffect`。详见
  `docs/research/perceptual-soft-looks.md`。
- **阶段 8**：`HeuristicMaskProvider`（天空 / 植被 / 前景暗部；黑白只用暗部前景）、
  `DirectoryMaskProvider`、`AutoMaskPlanner` / `AutoEditPlan` / `apply_auto_plan`；
  `main.py auto`；`docs/auto-masks.md`；黑白自动方案保持中性、前景托举（+ 模型建筑
  高光保护）；彩色自动方案 `natural` 基底 + 局部节点；建筑不猜；覆盖率阈值过滤；
  没有内置语义分割模型。真实照片结果：黑白建筑死黑 32.35% → 0%、P05 0.0084 →
  0.0784、前景 40.4%；花照死黑 6.98% → 0%、植被 26.3% / 前景 28.9%；合成风景天空
  27.7% / 植被 5.8% / 前景 19.1%。自动方案不自动选风格 / 审美评分。
- **第八阶段产物**：`build/auto_stage8/`（真实照片自动结果、蒙版叠图、对照、工程 /
  训练样本）；`build/architecture/`（用户原图、手工黑白柔调、工程）、`build/flower/`；
  这些均在本地、被 `.gitignore` 忽略。

## 5. 验证与本地产物

### 5.1 测试

- 全套 **307 个**通过；第九阶段 15 个在 `test_substyles_stage9.py`。
- 测试只依赖标准库 `unittest` 与运行依赖（NumPy + OpenCV）；无 pytest / 网络 / GPU。
- 新测试覆盖：参考库 / 账号类型 / 链接 / 无作品图像；7 个子风格与四类操作逻辑 /
  关键度量 / `constraints_only`；非法定义；52 度量与合成图数值（影调、单色、冷暖
  面积、高光 / 暗部、色相熵、清晰度、蒙版内外比、中央 / 外围）；`max_side` 缩放；
  JSON 严格序列化；校准 pass / fail / 混合布尔 unknown / 缺蒙版 partial / 参考集
  缺蒙版 coverage partial；目录读取与同名蒙版；保存 / 加载 / 篡改检测；CLI 文本 /
  JSON / 退出码 / 错误。

### 5.2 本地产物（不提交）

- 用户照片：`build/architecture/IMG_20261030_150643_677.jpg`（黑白建筑）、
  `build/flower/DSC09080.webp`（花照）。**永远不要提交或外传。**
- 第八阶段：`build/auto_stage8/`（`arch_auto.jpg`、`arch_auto_overlay.jpg`、
  `arch_auto_compare.jpg`、`flower_auto*`、`demo_auto*`、蒙版、`projects/`、
  `training/`）；工程 `prj_8adcc4b80dbd4bce`，样本 `db93d6edfa0c45af`；更早手工
  黑白工程 `prj_6312a473619246cf`，样本 `02f31951bbfa4955`；花照工程
  `prj_be6ad3a74d524cb0`，样本 `18aa4891587b42b0`。
- 临时交互台：`build/console/cli_studio.py`、`build/console_out/`（未入库、未测试；
  仍只有菜单 `1` 花照 / `2` 黑白建筑 / `3` 演示 / `4` 自定义照片，方案菜单含
  `3) 自动蒙版方案`；子风格工具**尚未**接入）。
- 参考图集：尚未收集；建议 `build/references/<substyle>/` 与
  `build/references/<substyle>_masks/`（本地，不入库）。

## 6. 关键决策 / 架构约定（不要破坏）

1. **原则边界**：非生成式、非破坏性；不替换天空 / 不凭空加太阳 / 不生成内容；
   局部效果必须经蒙版；原图只读；输出不能覆盖原图；`Editor` 是唯一编辑入口；
   `ContentGuard` 是策略层，`Pipeline` 不执行守卫。
2. **训练归属**：用户自行在 Jetson 等设备训练；仓库不写训练代码 / 权重 / 审美模型。
   第九阶段只提供参考集度量 / 校准 JSON，不是训练；不改 `TrainingSample` schema。
3. **参考库只做链接 / 说明**：不保存参考作品图像；不下载 / 转载；参考图仅本地
   个人研究；子风格 ID 以操作逻辑命名，不以摄影师名字命名预设；不要把校准通过
   说成“像某位摄影师”。
4. **不虚构子风格能力**：`constraints_only` 必须保持明示；无 clarity / split-tone /
   子风格配方 / 自动选参 / 审美评分；缺蒙版 / 未校准 → `partial` / `unknown`；
   不要用 `natural` / `filmic` 冒充 `clarity_asymmetry` 或 `night_*`。
5. **测量的可比性**：参考集与候选成片使用相同 `max_side`（默认 1024）；校准文件保存
   `analyzer.max_side`，检查强制匹配；清晰度代理受分辨率 / 编码 / 锐化影响；不要
   跨数据集直接比较绝对值；建议统一导出 / 压缩方式。
6. **校准是描述统计**：观测包络 ≠ 艺术标准；小样本（<8 有警告）、场景混杂、缺蒙版、
   布尔不一致都要处理；把明显不像的样本纳入对照；不要用校准集自身证明稳定。
7. **蒙版角色**：`clarity_asymmetry` 的蒙版是“应更清晰区域”，不是默认人物主体；
   没有模型 / 人工蒙版时 mask_* 未校准 / unknown；不要用 `center_periphery` 替代
   语义分配。
8. **训练标签**：暂用 `Feedback.tags` 的 `substyle:<id>` 或外部 manifest；不擅自改
   schema。若未来加 `substyle_id` 字段，升级 schema 并保持旧样本可读。
9. **参考账号性质**：纪念页 / 官方基金会 / 联合账号 / 平台 / 个人分开；`alex_webb`
   是联合账号且含展览出版；`saul_leiter_instagram` 不是官方；`pure_street_photography`
   不是单一作者。不要把这些来源混成一个“风格训练集”。
10. **分支 / 提交**：不 force push；用户照片 / 参考作品 / `build/` 不入库；阶段完成
    更新 README / CLAUDE / HANDOFF / PROGRESS 并跑全套测试。

## 7. 已知坑 / 限制（接手请保留在文档里，不要隐藏）

1. **没有真实参考集校准**：目前只有合成测试与工具验证；`mono_quiet` 等没有经过真实
   作品校准，操作逻辑是待验证假设；不得把 `docs/substyles.md` 中的建议范围当成
   已验证阈值。
2. **没有执行配方 / 新效果**：没有 `ClarityEffect`、没有 split-tone / 冷暖分区、
   没有子风格预设 / 自动方案；`looks/` 仍 8 个；不能生成反射 / 雨雾 / 霓虹 / 光源 /
   遮挡；参考图的构图与瞬间无法由算法复现。
3. **度量是代理**：高色相熵 ≠ 高级撞色；高细节 ≠ 清晰好看；低死黑 ≠ 柔和正确；
   暖 / 冷分类把黄归暖、绿归 other、低彩归中性；区分不了肤色 / 棕色 / 灯光类型；
   清晰度对分辨率 / 锐化 / 压缩敏感；中央 / 外围不是主体蒙版。
4. **`clarity_asymmetry` 的语义**：参考是“反射 / 屏幕比人物更清晰”，不是“主体锐、
   背景糊”；当前无法生成虚化；没有 clarity 效果时不能做该配方。蒙版应由用户 / 模型
   指定“应更清晰区”。
5. **参考账号 / 链接时效**：Instagram 未登录核验；纪念页、联合账号、平台内容边界
   可能变化；不要未经核对把页面内容当作艺术家的全部作品；公开 context 链接只是背景。
6. **样本量 / 场景**：小样本警告阈值 8；同一场景多张不等于多场景；`mono_quiet` 的
   暗部 / `night_cold_warm` 的窗光受场景影响大；建议分场景看稳定性；失败案例与
   目标样本一起校准。
7. **性能**：`StyleProfile` 会缩到 1024 后做 OKLab + 两次高斯模糊；未做系统基准；
   4K 图分析不是全分辨率；批量校准时间未测；Jetson 未测。
8. **用户照片**：只在 `build/`，不要提交或上传；公开仓库仅有合成 `docs/images/*`。
9. **临时交互台**：`build/console/cli_studio.py` 未入库、未测试；没有子风格菜单 /
   参考校准 UI；Windows 专用；不要当成交付产品。
10. **Agent**：尚未加 `preview_auto_plan` / `apply_auto_plan` / 子风格工具；仍 18 + 7
    个工具、16 操作、8 预设；第五阶段接口仍不接 LLM。
11. **`mono` 预设**：仍未添加（8 个预设）；自动方案内部黑白基底与临时交互台配方不等
    同正式预设；等待用户确认。
12. **文档历史**：README / CLAUDE 保留旧阶段记录；以最新第九阶段章节 + `docs/substyles.md`
    + 代码为准；发现遗漏请修正并测试。

## 8. 下一步要干什么（执行计划摘要）

> **完整版（含参数建议、API 草案、验收标准、风险、默认决策）见
> [`NEXT_STEPS.md`](NEXT_STEPS.md)。** 本节只保留交接时必须立刻知道的部分。

### 8.1 默认顺序

| 顺序 | 工作包 | 谁做 | 依赖 | 核心交付 |
| --- | --- | --- | --- | --- |
| 1 | **Stage 10 / WP1：非生成式原语** | 编码代理 | 无，**立即开始** | `ClarityEffect` + `SplitToneEffect` + 测试 + 真实照片 sanity |
| 0（并行） | **WP0：本地参考集** | 用户 | 无 | 每目标子风格 8–20 张 + `clarity_asymmetry` 蒙版；`build/references/` |
| 2 | **Stage 11 / WP2：校准 + 子风格配方** | 编码代理 + 用户参考 | WP1 + WP0 | 校准 JSON、稳定性报告、`apply_substyle`、部分子风格 `recipe_available` |
| 3 | **Stage 12 / WP3：交互窗口 + Agent + `mono`** | 编码代理 | 用户确认 / 可在 WP2 前做 UI | 浏览器本地调色台、Agent 工具、可能的第 9 个预设 |
| 4 | **WP4：模型 / 场景 / 性能 / 训练衔接** | 用户 + 编码代理 | 用户模型 / 数据 | 分割模型接入、更多场景、性能、schema 评估 |

**为什么先做 Stage 10**：`clarity_asymmetry` 需要 `ClarityEffect`，`night_cold_warm` /
`night_cyan_orange` 需要 `SplitToneEffect`；没有这两个原语，任何相关配方都会变成
“用现有全局预设冒充”。Stage 10 不依赖用户参考集，可立即做。

**为什么不能跳过参考集写配方**：用户明确这些作品是“视觉参考库”不是“参数标签源”；
`constraints_only` 与 `docs/substyles.md` 的阈值都是待校准假设。没有参考集就写死参数
会违背用户意图，也会把“参考观测包络”当艺术标准。参考集不到位时，保持
`constraints_only`，先做 Stage 10 / Stage 12。

### 8.2 每一阶段的“完成标准”（简版）

- **Stage 10**：两个效果经 `Editor` 可用（蒙版 / 历史 / 审计 / 训练样本 / Agent catalog），
  测试覆盖强度 = 0、确定性、局部细节变化、亮度 / 色相保护、halo / 裁切、蒙版局部化、
  参数校验、真实照片 sanity；**没有**子风格配方 / 预设 / `recipe_available` / 训练；
  不做生成式 / 背景虚化 / 光源生成；全套测试通过；文档同步。
- **WP2 / Stage 11**：至少 2–3 个目标子风格有本地参考集校准 + 稳定性记录；
  `apply_substyle` 守卫预检 / 蒙版必需 / 历史审计 / 训练样本 / 反例验证；只有真正
  实现的子风格才 `recipe_available`；其余保持 `constraints_only`；不复制作品 /
  不生成内容；`substyle check` + 真实照片 + 失败案例记录。
- **Stage 12**：浏览器本地调色台（推荐）可实际选图 / 预设 / 自动蒙版 / 子风格
  profile / 校准 / check / 蒙版叠加 / 前后对比 / 导出；不覆盖原图；无新依赖；不绕过
  Editor / 守卫；Agent 工具（不接 LLM）与 `mono`（用户确认后）按规则落地。
- **WP4**：按用户模型 / 数据推进；内容编辑 / 天空替换需明确批准并另立实验；不默认。

### 8.3 用户未回复时的默认决策

- 先做 **Stage 10**；WP0 参考集由用户并行准备；参考集未到不写配方、不伪造校准；
- 用户要求先看界面 → 先做 **Stage 10**，再做 **Stage 12**（或与 Stage 10 紧接），
  WP2 等参考集；
- 交互窗口默认 **浏览器本地调色台**；`mono` 预设默认**先不加**（等用户确认）；
  `TrainingSample` schema **不改**；不抓取 / 不下载参考作品；不做自动审美 / LLM；
- 明确禁止：把现有 `natural` / `filmic` 冒充 `clarity_asymmetry` / `night_*` 配方；
  为了“显得完整”把未验证配方标成 `recipe_available`；用参考作品训练 / 入库；
  生成反射 / 雨雾 / 霓虹 / 窗光 / 遮挡。

### 8.4 需要立刻向用户确认的问题

1. 是否有本地参考图 / 何时能提供；先做哪些子风格（建议 `mono_quiet`、
   `clarity_asymmetry`、`night_cold_warm` 起步）；
2. 下一步优先级：默认 Stage 10 → 参考集校准 → Stage 11 → UI；若想先看界面请明确；
3. 黑白建筑偏好 / 是否添加 `mono` 预设；
4. 交互窗口浏览器 vs 桌面。

## 9. 给接手者的最短路径

1. 跑测试（期望 307 通过）；确认 `git status` 干净、`main` 与 `origin/main` 同步；
2. 读本文件 §0.1 / §2 / §3 / §6 / §7、[`NEXT_STEPS.md`](NEXT_STEPS.md) 与
   `docs/substyles.md`；读 `docs/auto-masks.md`；
3. 跑 `python main.py substyle list --json` 与 `substyle profile` 本地一张图，
   理解参考 / 约束 / 度量的边界；
4. 向用户确认参考集 / 优先级 / `mono` / 窗口；**没有特别指示 → 立即开始 Stage 10
   （`ClarityEffect` + `SplitToneEffect`，按 `NEXT_STEPS.md` §4）**，同时请用户准备
   `build/references/`；
5. 如用户提供本地参考图：按 `docs/substyles.md` §5 校准，记录 p25/p75、std、布尔
   一致性、缺失蒙版、失败案例；**不要**把校准结果直接说成审美标准；参考集未到 →
   不写配方、不伪造校准，保持 `constraints_only`；
6. 若实现新效果 / 配方：先明确属于现行非生成式原则内，独立阶段、真实照片验证、
   更新测试 / Agent catalog / README / CLAUDE / HANDOFF / PROGRESS / NEXT_STEPS；
   不复制具体作品、不生成内容、不把未验证配方标成 `recipe_available`；
7. 保持 `build/` / 用户照片 / 参考作品不入库；不 force push `main`；阶段完成后
   提交并推送。

## 10. 文档 / 验证命令速查

```bash
python -m unittest discover -s ai_photography/tests -t . -v    # 307
python main.py substyle list --json
python main.py substyle profile examples/output/demo_synthetic_source.jpg --json
python main.py substyle calibrate mono_quiet build/references/mono_quiet --output build/calibrations/mono_quiet.json
python main.py substyle check mono_quiet build/calibrations/mono_quiet.json 候选成片.jpg
python -m examples.substyle_workflow list
python main.py auto build/architecture/IMG_20261030_150643_677.jpg build/auto_arch.jpg
python main.py style build/flower/DSC09080.webp build/flower/DSC09080_soft_golden.jpg --look golden
```

**必读文档**：

| 文档 | 用途 |
| --- | --- |
| **`NEXT_STEPS.md`** | **下一步执行计划：Stage 10 原语 / Stage 11 校准配方 / Stage 12 UI；参数建议、验收、默认决策** |
| `CLAUDE.md` | 长期规则、阶段状态、架构约定、测试 / 版本 |
| `README.md` | 功能、限制、API、CLI、结构、路线图 |
| `PROGRESS.md` | 时间线、验收、待办、已知问题、本地产物 |
| `docs/substyles.md` | 参考库、7 子风格、52 度量口径、校准稳定性、训练衔接、局限 |
| `docs/auto-masks.md` | 第八阶段自动蒙版 / 模型蒙版 / 自动规划 / 验证 / 局限 |
| `docs/research/perceptual-soft-looks.md` | 第七阶段感知柔化研究与局限 |
