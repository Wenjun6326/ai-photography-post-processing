# 交接文档（HANDOFF）

> 面向接手的编码代理 / 开发者（Codex、Grok Bot 或其他）。先读本文件，再读
> [`CLAUDE.md`](CLAUDE.md)、[`README.md`](README.md)、[`PROGRESS.md`](PROGRESS.md)、
> [`docs/auto-masks.md`](docs/auto-masks.md) 与 [`docs/substyles.md`](docs/substyles.md)。
>
> 交接时间：2026-12-19（Asia/Shanghai）。当前阶段：**第十阶段（高光余量与色彩 / RAW / 16-bit 底座 + 三大非生成式新原语 + `mono` 预设）已完成**。
> 仓库：<https://github.com/Wenjun6326/ai-photography-post-processing>（公开）；默认分支 `main`。

## 0. 接手先做这三件事

```powershell
# 工作目录（Windows 环境；Python 3.13.3 在 A:\py\python.exe，PATH 中可用 python）
cd D:\WriteCould
git status --short --branch
git log --oneline --decorate -8

# 跑全套测试（当前应为 319 个通过）
python -m unittest discover -s ai_photography/tests -t . -v
```

- 当前预期：测试 **319 个全过**，版本 `0.10.0`。
- 第十阶段已完成：包含 `BlackAndWhiteMixAdjustment`、`ClarityEffect`（仅正向）、`SplitToneEffect`（OKLab 高彩保护）、第 9 预设 `mono`、`FilmicToneEffect` 超白高光余量保留、16-bit PNG/TIFF 导出、内嵌 ICC（Display P3 / Adobe RGB → sRGB）转换与 `rawpy` 相机 RAW 直读。
- 开始改动前先确认 `git status` 干净；不要 force push `main`。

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

## 2. 最新用户意图（2026-12-18）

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

**用户尚未确认的偏好 / 待问事项**：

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
- 是否要在下一阶段实现 `clarity`（清晰度分配）、split-tone / 冷暖分区等非生成式
  原语，再做子风格配方；还是先做正式交互窗口。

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

## 8. 下一步（按优先级）

### P0 — 用户最可能马上要的

- [ ] **用户本地收集参考集并校准**：每个子风格 8–20 张多场景参考图（本地、不入库）；
  用 `substyle calibrate` 看 p25/p75、std、布尔一致性、失败案例；决定哪些指标进入
  训练约束；`clarity_asymmetry` 准备“应更清晰区域”蒙版（同名主干）。这比直接写配方
  更符合用户“视觉参考库不是参数标签源 / 看稳定性再决定训练约束”的意图。
- [ ] **与用户确认下一步方向**：是继续子风格（clarity / 冷暖分区原语 + 已校准配方），
  还是先做正式交互窗口 / `mono` 预设 / 自动方案默认值。
- [ ] **正式交互窗口**（用户此前已两次问及）：浏览器本地调色台（推荐，标准库
  `http.server` + 原生 HTML/JS，无新依赖，Jetson 可远程访问）或 Tkinter；可把
  `substyle profile/calibrate/check` 做成预览面板；CPU 预览缩小图、导出用原图；
  需正式模块 + 测试 + 文档。
- [ ] **用户确认黑白建筑偏好 / `mono` 预设**：自动方案 / 旧全局 / 更通透 / 保留对比 /
  微暖；是否将黑白柔调固化为第 9 个预设。

### P1 — 明显增强

- [ ] **实现非生成式原语**（建议单独阶段）：`ClarityEffect`（局部微对比 / 清晰度
  分配，支持蒙版，必须控白边 / 光晕 / 噪点）与 `SplitToneEffect`（高光暖 / 阴影冷
  或颜色分级；不改内容、不生成光源）；更新测试、Agent catalog（新增操作必须同步）、
  README / CLAUDE；真实照片与失败案例验证。
- [ ] **在已校准约束下设计子风格配方**：用普通节点 + 蒙版 + 新原语实现
  `mono_quiet` / `night_cold_warm` / `complex_color_layers` 等；不按摄影师名字命名，
  不复制具体作品；用 `substyle check` + 人工审阅 + 失败案例；`constraints_only` 才能
  改成 `recipe_available`；不要生成反射 / 雨雾 / 光源 / 遮挡。
- [ ] **Agent 工具**：`preview_auto_plan` / `apply_auto_plan`；`substyle profile` /
  `check` 只读工具（校准可能涉及本地路径，确认门控要谨慎）；同步工具数量测试 /
  README / CLAUDE。
- [ ] **交互台正式化**：把自动蒙版方案 / `mono` / 子风格工具 / 参考校准整理为正式入口
  或并入浏览器 UI；不要提交 `build/console/`。
- [ ] **更多真实参考与场景评估**：不同场景 / 失败案例 / 蒙版质量（IoU）/ 人工对照；
  记录稳定区间与反例。

### P2 — 后续 / 研究

- [ ] 子风格与训练衔接：把校准 JSON / `substyle:<id>` 接入用户 Jetson 训练 / 数据
  筛选；如需 `substyle_id` 字段，升级 `TrainingSample` schema 并兼容 1.0；
- [ ] 性能基准与缓存（风格分析、批量校准、Jetson）；`max_side` 对指标影响；
- [ ] 蒙版质量评估（与模型 / 人工蒙版 IoU、边缘误差、失败案例）；置信度 / 不确定
  性；阈值学习；
- [ ] 真实分割模型接入（用户 Jetson）→ `MaskProvider` / `--provider-dir`；
- [ ] LLM 实际接入 / 自动 Agent 编排（用户明确要求后）；个人审美学习（按用户安排靠后）；
- [ ] 高级光照 / 内容编辑（**只有用户明确同意放宽核心原则后才考虑**）；
  `experiment/content-edits` 仍等待批准。

## 9. 给接手者的最短路径

1. 跑测试（期望 307 通过）；确认 `git status` 干净、`main` 与 `origin/main` 同步；
2. 读本文件 §2 / §3 / §6 / §7；读 `docs/substyles.md`；读 `docs/auto-masks.md`；
3. 跑 `python main.py substyle list --json` 与 `substyle profile` 本地一张图，
   理解参考 / 约束 / 度量的边界；
4. 如用户提供本地参考图：按 `docs/substyles.md` §5 校准，记录 p25/p75、std、布尔
   一致性、缺失蒙版、失败案例；**不要**把校准结果直接说成审美标准；
5. 向用户确认 P0：参考集 / 下一步方向（子风格原语 vs 交互窗口 vs `mono`）；
6. 若实现新效果 / 配方：先明确属于现行非生成式原则内，独立阶段、真实照片验证、
   更新测试 / Agent catalog / README / CLAUDE / HANDOFF / PROGRESS；不复制具体作品、
   不生成内容；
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
| `CLAUDE.md` | 长期规则、阶段状态、架构约定、测试 / 版本 |
| `README.md` | 功能、限制、API、CLI、结构、路线图 |
| `PROGRESS.md` | 时间线、验收、待办、已知问题、本地产物 |
| `docs/substyles.md` | 参考库、7 子风格、52 度量口径、校准稳定性、训练衔接、局限 |
| `docs/auto-masks.md` | 第八阶段自动蒙版 / 模型蒙版 / 自动规划 / 验证 / 局限 |
| `docs/research/perceptual-soft-looks.md` | 第七阶段感知柔化研究与局限 |
