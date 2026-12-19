# 进度文档（PROGRESS）

> 活文档：记录项目进度、用户反馈、验收结果、待办与已知问题。接手前请同时读
> [`HANDOFF.md`](HANDOFF.md)、[`CLAUDE.md`](CLAUDE.md)、[`README.md`](README.md)。
>
> 最近更新：2026-12-19（Asia/Shanghai，第十一阶段完成时）。
> 当前版本：`0.11.0`；测试：**330 个全部通过**；当前阶段：**第十一阶段（抗压缩块清晰度 + 双层软 IQR 校准 + 子风格主导配方总控 + `TrainingSample 1.1` + Agent 闭环）已完成**。
> 下一步执行计划见 [`NEXT_STEPS.md`](NEXT_STEPS.md)；交接优先读 [`HANDOFF.md`](HANDOFF.md) §0.1 与 §8。

## 1. 一句话状态

在第十阶段打好色彩 / RAW / 16-bit 与三大非生成式原语底座后，**第十一阶段（`0.11.0`）**完成了子风格主导工作流与训练数据 Schema 闭环：`StyleProfileAnalyzer` 升级为抗 8×8 JPEG 块伪影的中频带通清晰度；7 个子风格全部划分 `scene_admission_metrics`（场景准入）与 `adjustable_metrics`（后期可调目标），`substyle-calibration/1.1`（向后兼容 `1`）新增 `p10`/`p90`、双层 `TierSummary` 与连续 `deviation_score`；拆分 `AutoMaskPlanner.detect_regions` 并新增 `substyles/applier.py` 实现 7 个确定性非生成式子风格配方（通过 `AdjustmentNode.group` 与 `replace_existing_style=True` 替换旧基底防重复堆叠）；`TrainingSample` 升级至向后兼容 Schema `1.1`（`substyle_id`、`style_profile`、`comparison_group_id`、`candidate_rank`、蒙版角色与来源）并支持成对偏好对比组导出；`AgentToolbox` 补齐 5 个 Stage 8–11 工具（23 基础 + 7 可选），CLI 新增 `main.py substyle apply`。下一阶段（Stage 12）将推进归一化 `[0, 1]` 蒙版坐标、1024px 实时预览代理管线与本地零构建 Web 交互调色台。

## 2. 阶段进度

| 阶段 | 状态 | 内容 | 提交 / 备注 |
| --- | --- | --- | --- |
| 第一阶段 | ✅ | 图像 I/O、基础调整、非破坏性流水线、历史、导出、CLI、测试 | `317c0c6` |
| 第二阶段 | ✅ | 蒙版系统、局部调整、白平衡、高光与阴影、曲线、HSL | `2a3e87d` |
| 第三阶段 | ✅ | 图像分析、非生成式氛围 / 光照效果、训练样本格式、性能 | `65de907` |
| 第四阶段 | ✅ | 内容守卫 / 审计、SQLite 工程持久化、工程 → 训练样本桥 | `c3b747f` |
| 第五阶段 | ✅ | Agent 工具调用接口（不接 LLM）、目录 / 校验 / 确认门控 | `82b077e` |
| 第六阶段 | ✅ | 大胆但写实：阳光 / 天空调色 / 植被、预设 + 偏好 | `27710f3`（文档 `56b28f4`） |
| 第七阶段 | ✅ | 感知柔化：`FilmicToneEffect`、OKLab `VibranceAdjustment`、8 预设、调研 | `8e40258` + 文档 `c5be8e1` + 合并 `083a025` + 记录 `36b9a6f`；已推送 |
| 第八阶段 | ✅ | 自动蒙版 + 局部规划（启发式 + 模型 / 外部蒙版）+ CLI + 示例 + 23 测试 + 交接 / 进度 | 一次提交 `ccce900`（`feat(stage-8): add auto masks, local planning, and handoff docs`）；已推送 `main` 与 `feat/stage-8-auto-masks` |
| 第九阶段 | ✅ | 参考库 + 7 个子风格 ID + 四类操作逻辑 + 52 度量 + 本地参考集校准 / 候选检查 + CLI + 示例 + 15 测试 + 文档 | 提交 `974177e`（`feat(stage-9): add reference-driven substyles, style profiles, and calibration`）；已合入 `main` |
| 第十阶段 | ✅ | 高光余量保留 + 16-bit PNG/TIFF 导出 + Display P3/AdobeRGB ICC 转 sRGB + `rawpy` RAW 直读 + `BlackAndWhiteMixAdjustment` + 正向 `ClarityEffect` + OKLab `SplitToneEffect` + 第 9 预设 `mono` + `AutoMaskPlanner(monochrome=True)` + 12 新测试（共 319） | 分支 `feat/stage-10-primitives-and-color-io`；版本 `0.10.0` |
| **第十一阶段** | ✅ **本次** | **抗 8×8 块伪影清晰度 + 场景准入/后期可调双层软 IQR 校准（`substyle-calibration/1.1` + `deviation_score`）+ `AutoMaskPlanner.detect_regions` + 7 个子风格主导非生成式配方（替换基底不堆叠）+ `TrainingSample 1.1` 成对偏好导出 + `AgentToolbox` 5 新工具 + `main.py substyle apply` + 11 新测试（共 330）** | 分支 `feat/stage-11-substyle-driver-and-schema`；版本 `0.11.0` |
| 第十二阶段 | ⏳ 下一阶段 | 归一化 `[0, 1]` 蒙版坐标、1024px 实时预览代理管线 + 节点缓存、本地零构建 Web 交互调色台（含多方案 A/B 对比打分导出） | 见第 5 节 |

## 3. 第九阶段（参考驱动的子风格与训练约束）验收

### 3.1 用户来源与理解

用户发来可直接关注的摄影师 / 平台参考，并强调：

> 这些账号更适合作为“视觉参考库”，而非“参数标签源”。你在训练算法时真正需要的，
> 仍然是从这些作品中提取出的操作逻辑（暗部过渡策略、清晰度分配方式、冷暖面积
> 比例）……判断某种“层次丰富”的效果在不同场景下是否稳定出现，从而决定是否将其
> 纳入某个子风格 ID 的训练约束。

据此判断：本阶段不应直接做“摄影师名字预设”或下载作品训练，而应先做**操作逻辑 +
可测度量 + 参考集校准 + 子风格 ID 约束**；训练本身仍由用户实施。本阶段属于现行
非生成式原则内的风格 / 训练前准备，走 `feat/stage-9-substyles` 合入 `main`。

### 3.2 已实现（真实代码，不是规划）

- [x] 参考库：9 个来源（Dimpy Bhalotia、Pure Street Photography、Rui Palha、
  Saul Leiter 纪念页、Saul Leiter Foundation、Dario Bonetto、Todd Hido、
  Lasse Erkola、Alex Webb / Rebecca Norris Webb）；账号类型区分、focus / use_for /
  cautions / 公开 context 链接；不保存 / 不下载 / 不转载作品；
- [x] 7 个子风格 ID（全部 `constraints_only`）：`mono_quiet`、`mono_light_street`、
  `color_reflective_layers`、`clarity_asymmetry`、`night_cold_warm`、
  `night_cyan_orange`、`complex_color_layers`；每个含暗部过渡 / 清晰度分配 / 冷暖面积 /
  色彩层次四类操作逻辑与 `key_metrics`；ID 不含摄影师名字；
- [x] `StyleProfileAnalyzer` / `StyleProfile`：52 个可解释度量（`ToneProfile` 19 /
  `ClarityProfile` 15 / `ColorProfile` 18）；`max_side=1024`；sRGB luma + OKLab；
  单色判定复用启发式口径；可选 `--mask`（“应更清晰区域”）；
- [x] 校准：`calibrate_substyle` / `calibrate_substyle_directory`；观察包络
  min / max、mean / std（ddof=0）、p25 / median / p75；布尔一致值；缺蒙版 /
  小样本（<8）/ 布尔不一致 / 部分缺失 warnings；`coverage` complete / partial；
  `substyle-calibration/1` 保存原子写入、加载严格校验、不记录路径 / 图片 / 哈希；
- [x] 检查：`check_substyle`；逐项 pass / fail / unknown；整体 pass / fail /
  partial / unknown；强制相同 `max_side`；缺蒙版 / 未校准不伪装通过；退出码
  0 / 2 / 3 / 1；
- [x] CLI `substyle`：`list` / `profile` / `calibrate` / `check` 与 `--json`、
  `--mask`、`--mask-dir`、`--output`、`--max-side`、`--source-note`；
- [x] `examples/substyle_workflow.py`：独立可运行，与 CLI 共用 run 函数；
- [x] 15 个新测试；全套 **307 个**通过；
- [x] `docs/substyles.md`；README / CLAUDE / HANDOFF / PROGRESS 更新；
- [x] 本地工具可复现验证：黑白建筑原图 / 自动方案 / 旧全局柔调的 P05、死黑、暗部
  细节占比、monochrome；详见 `docs/substyles.md` §6（**不是**子风格校准）；
- [x] 未新增运行依赖；未改 `TrainingSample` schema / `Editor` / `ContentGuard` /
  `looks/` / `auto/` / `masks/`。

### 3.3 关键行为与数字

- 参考库：9 个来源；7 个子风格；52 个度量；当前全部 `constraints_only`。
- 合成测试（`test_substyles_stage9.py`）：
  - 灰阶渐变 64×64：P05≈0.0476、P95≈0.9524、死黑≈3.125%、暗部 / 高光各 25%、
    `monochrome=true`、暖 / 冷面积为 0、`warm_cool_area_ratio=None`；
  - 暖 / 冷各半图：暖 0.5 / 冷 0.5、ratio=1.0、balance=0、色相熵≈1.0 bit；
  - 夜景上暖窗（20% 面积）下冷暗部（80%）：暖 / 冷 = 0.2 / 0.8、balance=-0.6、
    暖高光=1.0、冷阴影=1.0、ratio=0.25；
  - 中央细节 / 外围安静：中央 / 外围细节比≈9.2、蒙版内外比≈9.2、蒙版覆盖 25%；
  - 校准：4 张 B&W → coverage complete、monochrome 参考值 True、小样本提醒；
    彩色候选 → fail（至少 monochrome + 亮度）；混合 B&W / 彩色 → monochrome
    required_value=None、检查 partial / unknown；`clarity_asymmetry` 缺蒙版 →
    partial；参考集缺蒙版 → coverage partial / missing mask 指标；保存 / 加载
    往返；篡改（schema / 子风格 / metrics / 边界 / kind / count / 非 key 度量 /
    布尔类型）全部被拒；
  - CLI：list / profile / calibrate / check 的文本 / JSON / 退出码 / 错误路径。
- 本地（不提交、分析长边 1024）黑白建筑原图 / 自动方案 / 旧全局柔调：
  - P05：0.0084 / 0.0783 / 0.0431；死黑：0.3427 / 0 / 0；
  - 暗部细节占比：0.402 / 0.352 / 0.284；中央 / 外围细节比：1.083 / 1.076 / 1.058；
  - 均 `monochrome=true`；P95：0.4911 / 0.5187 / 0.5725；
  - 说明：这些值证明度量与已有方案的变化方向一致；**没有**校准 `mono_quiet`，也
    不能据此说自动方案“通过了 mono_quiet”；建筑照题材与街头参考不同。
- 参考库仍**没有**真实参考集校准；`docs/substyles.md` 中的操作逻辑是待校准假设；
  具体数值需用户本地参考图产生。

### 3.4 验证命令

```powershell
python -m unittest discover -s ai_photography/tests -t . -v   # 307 个通过
python -m unittest ai_photography.tests.test_substyles_stage9 -v
python main.py substyle list --json
python main.py substyle profile build/architecture/IMG_20261030_150643_677.jpg --json
python main.py substyle calibrate mono_quiet build/references/mono_quiet --output build/calibrations/mono_quiet.json
python main.py substyle check mono_quiet build/calibrations/mono_quiet.json 候选成片.jpg
```

## 4. 用户反馈 / 决策时间线

| 日期 | 用户反馈 / 决定 | 我们的处理 |
| --- | --- | --- |
| 2026-12-17 | 第六阶段“大胆版”花照：“不够柔和，有太多死黑，画面过于油腻”；希望算法理解人类大脑接受度，可查论文 / 参考艺术家摄影师 | 第七阶段调研 + 重写影调 / 色彩（胶片柔调、OKLab 自然饱和度、8 预设）；死黑归零、彩度保留 |
| 2026-12-18 | 发来黑白建筑照“试试” | 纯黑白柔调配方；发现现有预设会给黑白片加色调；交付对照 |
| 2026-12-18 | “这个算法你做交互窗口了吗” | 如实回答没有，只有 CLI / API / Agent 工具；建议浏览器或桌面窗口 |
| 2026-12-18 | “你打开命令行窗口我看看” | 写了本地临时命令行交互台并在 Windows Terminal 打开；用户可输入编号试用 |
| 2026-12-18 | “他能不能根据照片，自主使用蒙版” | 说明当时能力边界；提出启发式、模型、两者都做三个方案 |
| 2026-12-18 | “那你就两者都做吧，做好提交一次，外加请你做一个交接文件跟进度文件，我可能会交手给 codex 和 grok bot” | 第八阶段：启发式 + 模型 / 外部蒙版 + 自动规划 + CLI + 测试 + 交接 / 进度；一次提交 |
| 2026-12-18 | 提供 7 位摄影师 / 平台参考（含 Pure Street、Saul Leiter 纪念页 + 基金会等），强调“视觉参考库，而非参数标签源”；要提取暗部过渡 / 清晰度分配 / 冷暖面积等操作逻辑，判断不同场景稳定性，再决定是否纳入子风格 ID 训练约束 | 第九阶段：参考库 + 7 个子风格 ID + 四类操作逻辑 + 52 度量 + 本地参考集校准 / 检查；**不做**摄影师预设 / 下载作品 / 训练 / 生成式；`constraints_only`；详见 `docs/substyles.md` |
| 2026-12-19 | “交接文件怎么样了，请你写好后面要干什么” | 新增 [`NEXT_STEPS.md`](NEXT_STEPS.md)：把后续拆成 WP0 参考集 / Stage 10 原语 / Stage 11 校准配方 / Stage 12 UI·Agent·mono / WP4 长期；HANDOFF / PROGRESS / README / CLAUDE 同步；**默认立即开始 Stage 10**（`ClarityEffect` + `SplitToneEffect`），同时等用户本地参考集 |

**用户偏好线索**：

- 喜欢柔和、真实、不油腻、不要死黑；同时接受“大胆一点”但必须写实；
- 关注黑白照片是否被尊重（不要随意上色 / 加色调）；
- 明确想要“根据照片自主使用蒙版”，愿意两种路线都做；
- 计划把基础代码交给 Codex / Grok Bot，并计划在 Jetson 上自行训练模型；
- 多次询问交互窗口，说明**可视化 / 可操作界面是强需求**；
- 现在明确强调参考是“视觉参考库”而非“参数标签源”，要操作逻辑 / 场景稳定性 /
  子风格训练约束；**不能**直接把艺术家名字做成预设或复制具体作品；
- 目前未确认：黑白建筑最终偏好、`mono` 预设、浏览器 vs 桌面、Agent 工具优先级、
  本地参考集分组与规模、下一步是子风格原语 / 配方还是先做 UI。

## 5. 后续计划（摘要；完整执行清单见 [`NEXT_STEPS.md`](NEXT_STEPS.md)）

> 2026-12-19 更新。详细参数建议、验收标准、风险、默认决策在 `NEXT_STEPS.md`；
> 本节只保留进度视角的摘要，避免两处漂移。

| 顺序 | 工作包 | 谁做 | 依赖 | 交付 / 备注 |
| --- | --- | --- | --- | --- |
| 0（并行） | **WP0 本地参考集** | 用户 | 无 | 每目标子风格 8–20 张；`clarity_asymmetry` 蒙版；放 `build/references/`，不入库 |
| 1 | **Stage 10 / WP1：非生成式原语** | 编码代理 | 无，**默认立即开始** | `ClarityEffect` + `SplitToneEffect` + 测试 + 真实照片 sanity；不做配方 / 预设 |
| 2 | **Stage 11 / WP2：校准 + 子风格配方** | 编码代理 + 用户参考 | WP1 + WP0 | 校准 JSON、稳定性记录、`apply_substyle`、部分子风格 `recipe_available` |
| 3 | **Stage 12 / WP3：正式交互窗口 + Agent + `mono`** | 编码代理 | 用户确认；UI 可在 WP2 前 | 浏览器本地调色台；Agent 工具；`mono` 待确认 |
| 4 | **WP4：模型 / 场景 / 性能 / 训练衔接** | 用户 + 编码代理 | 用户模型 / 数据 | 分割模型接入、更多场景、性能、schema 评估 |

### 5.1 默认下一步（用户未特别指示时）

- [ ] **Stage 10：实现 `ClarityEffect` 与 `SplitToneEffect`**（不依赖参考集，立即开始）：
  - `ClarityEffect`：亮度局部微对比 / 清晰度分配；支持蒙版；严控白边 / 光晕 / 裁切 / 噪点；
    不是背景虚化 / 生成式超分；
  - `SplitToneEffect`：暖高光 / 冷阴影色彩分级；OKLab 保亮度；不生成光源 / 内容；
  - 完成 `Editor` / 蒙版 / 历史 / 审计 / 训练样本 / Agent catalog / 测试 / 真实照片
    sanity / 文档；**不做**子风格配方 / 预设，不改 `constraints_only`；
  - 入口 / 参数 / 验收 / 文件清单见 `NEXT_STEPS.md` §4。
- [ ] **同时请用户准备参考集**：`mono_quiet`、`clarity_asymmetry`、`night_cold_warm`
  等优先；`clarity_asymmetry` 准备“应更清晰区域”蒙版；本地、多场景、不入库。
- [ ] **参考集到位后（Stage 11）**：`substyle calibrate` → 稳定性检查 → 已校准约束下
  实现 `apply_substyle`（普通节点 + 蒙版 + 原语；守卫预检；`clarity_asymmetry` 必须
  有蒙版；未验证的保持 `constraints_only`）；不复制作品、不生成内容。
- [ ] **可并行 / 用户确认后（Stage 12）**：正式浏览器本地调色台（推荐；标准库 +
  原生前端，无新依赖）+ 自动蒙版 / 子风格 profile·校准·check 面板 + 蒙版叠加 /
  前后对比 / 导出（不覆盖原图）；Agent 工具（不接 LLM）；`mono` 预设等用户确认。
- [ ] **WP4**：用户 Jetson 分割模型接入、更多真实场景（人像肤色 / 夜景 / 霓虹 /
  雪景 / 强逆光 / 建筑细边缘）、性能基准、训练衔接 / schema 评估；内容编辑需用户
  明确批准并另立实验。

### 5.2 参考集未到 / 用户优先级变化时

- 参考集未到 → **不写配方、不伪造校准、保持 `constraints_only`**；先做 Stage 10，
  再做 Stage 12；`WP2` 保持阻塞等待参考图。
- 用户要求先看界面 → 先 Stage 10 再 Stage 12（或紧接）；WP2 仍等参考集；UI 不能
  替代校准 / 原语。
- 用户未确认 `mono` → 不添加（仍 8 预设）；未确认浏览器 / 桌面 → 默认浏览器；
  未确认 schema → 保持 1.0，用 `Feedback.tags` 的 `substyle:<id>` / 外部 manifest。
- 内容编辑 / 天空替换 / 生成式 / 自动审美 / LLM 编排：当前不做；必须用户明确要求
  并另立阶段 / 修改原则；不要偷偷混入。

### 5.3 P2 长期

- [ ] 训练衔接（校准 JSON / `substyle:<id>` → 用户训练 / 筛选；schema 变更需确认）；
- [ ] 蒙版质量评估（IoU / 边缘误差 / 失败案例）、置信度 / 阈值学习；
- [ ] 真实分割模型接入（`MaskProvider` / `--provider-dir`）；模型适配器按需；
- [ ] 性能 / 缓存 / Jetson 实测；批量校准与风格分析基准；
- [ ] LLM 实际接入 / 自动 Agent 编排 / 审美学习（用户明确要求后；审美学习靠后）；
- [ ] 高级光照 / 内容编辑（**只有用户明确同意放宽核心原则后才考虑**）；
  `experiment/content-edits` 仍等待批准。

## 6. 已知问题 / 风险（接手请保留在文档里，不要隐藏）

1. **没有真实参考集校准**：所有子风格都是 `constraints_only`；操作逻辑是待校准假设；
   `docs/substyles.md` 的阈值建议不是已验证艺术标准；没有真实作品上的稳定区间。
2. **没有子风格配方 / 新效果**：没有 clarity 效果、没有 split-tone / 冷暖分区；
   没有 `apply_substyle` 或自动选参；不能生成反射 / 雨雾 / 霓虹 / 光源 / 遮挡；
   `looks/` 仍 8 个预设。
3. **度量是代理**：高色相熵 ≠ 高级撞色；高细节 ≠ 清晰好看；低死黑 ≠ 柔和正确；
   暖 / 冷分类（暖 `[330,360) ∪ [0,110)`、冷 `[170,290)`、`C>=0.03`）是近似；
   黄色归暖、绿色归 other、低彩归中性；清晰度受分辨率 / 编码 / 锐化 / 噪声影响；
   中央 / 外围不是主体；`--mask` 才能测“分配给谁”。
4. **`clarity_asymmetry` 的蒙版**：需要“应更清晰区域”蒙版，不应默认等于人物主体；
   没有模型 / 人工蒙版时 `mask_*` 未校准或 unknown；不能生成虚化。
5. **小样本 / 场景混杂**：样本 <8 有警告；同一场景多张不等于多场景；建议按场景 /
   变体分组；布尔指标混入彩色 / 黑白会不一致；校准包络可能过拟合拍摄场景。
6. **参考来源 / 版权**：参考作品版权归原作者 / 机构；不下载、不转载、不入库；参考图
   仅本地个人研究；Instagram 未登录核验；纪念页 / 联合账号 / 平台内容边界可能变化；
   操作逻辑基于用户方向 + 公开描述 + 常识，不是对艺术家的权威解读。
7. **不把参考账号当参数标签**：不要按“某位摄影师 = 某组参数”写死，不要按摄影师
   名字命名预设，不要复制具体作品构图 / 反射 / 光束 / 色块。
8. **参考图 / 用户照片**：只在本地 `build/`；公开仓库只有合成 `docs/images/*`；校准
   JSON 不含路径 / 图片 / 哈希；`source_note` 不要写敏感信息。
9. **交互窗口未正式化**：本地 `build/console/cli_studio.py` 未入库、未测试、无子风格
   菜单；浏览器 / 桌面 UI 仍待做。
10. **Agent**：仍 18 + 7 个工具、16 操作、8 预设；未加自动蒙版 / 子风格工具；不接 LLM。
11. **`mono` 预设未添加**：仍 8 个预设；自动方案内部黑白基底 / 临时交互台配方不等同
    正式预设；等待用户确认。
12. **性能**：`StyleProfile` 默认缩到长边 1024 后做 OKLab + 两次高斯模糊；未做系统
    基准 / Jetson 测试；4K 图并非全分辨率分析。
13. **文档历史**：README / CLAUDE 保留旧阶段记录；以第九阶段章节 + `docs/substyles.md`
    + 代码为准；发现遗漏请修正并测试。

## 7. 可复现产物 / 命令

### 仓库内（可提交）

- `ai_photography/substyles/`（references / catalog / profile / calibration / errors）；
- `ai_photography/tests/test_substyles_stage9.py`：15 个测试；
- `examples/substyle_workflow.py`、`main.py substyle`；
- `docs/substyles.md`；
- [`NEXT_STEPS.md`](NEXT_STEPS.md)：后续执行计划（Stage 10 原语 → Stage 11 校准 / 配方 →
  Stage 12 UI / Agent / mono）；本文件与 HANDOFF / README / CLAUDE 均链接它；
- 已有合成对照图：`docs/images/auto_masks_demo.jpg`、`auto_masks_bw_demo.jpg`、
  `demo_old_vs_new.jpg`；本阶段**没有**新增图片。

### 本地（不提交）

- 用户照片：`build/architecture/IMG_20261030_150643_677.jpg`（黑白建筑）、
  `build/flower/DSC09080.webp`（花照）；
- 第八阶段：`build/auto_stage8/`（真实照片自动结果 / 蒙版叠图 / 对照 / 工程 / 训练
  样本）；`build/architecture/`（手工黑白柔调）；`build/flower/`；
- 工程 / 样本：自动黑白工程 `prj_8adcc4b80dbd4bce`，样本 `db93d6edfa0c45af`；
  手工黑白工程 `prj_6312a473619246cf`，样本 `02f31951bbfa4955`；花照工程
  `prj_be6ad3a74d524cb0`，样本 `18aa4891587b42b0`；
- `build/console/cli_studio.py`、`build/console_out/`：本地临时交互台；未入库、未测试；
- `build/references/`：建议的本地参考图集位置（**尚未收集**；不入库）；
- `build/calibrations/`：建议的本地校准 JSON 输出位置（不入库；可复现）。

### 常用命令

```powershell
git status --short --branch
git log --oneline --decorate -8
python -m unittest discover -s ai_photography/tests -t . -v
python main.py substyle list --json
python main.py substyle profile build/architecture/IMG_20261030_150643_677.jpg --json
python main.py substyle calibrate mono_quiet build/references/mono_quiet --output build/calibrations/mono_quiet.json
python main.py substyle check mono_quiet build/calibrations/mono_quiet.json build/auto_stage8/arch_auto.jpg
python -m examples.substyle_workflow list
python main.py auto examples/output/demo_synthetic_source.jpg --dry-run --mask-dir build/auto_masks
python main.py style build/flower/DSC09080.webp build/flower/DSC09080_soft_golden.jpg --look golden
```

## 8. 交接前检查（每次更新进度时刷新）

- [x] 全部测试通过（307）
- [x] `main` 工作区干净、与 `origin/main` 同步（提交后确认）
- [x] 用户照片 / 参考作品 / 临时脚本 / `build/` 未入库
- [x] README / CLAUDE / docs / HANDOFF / PROGRESS / NEXT_STEPS 同步（版本 0.9.0 / 307 / 第九阶段）
- [x] 第九阶段实现 / 测试 / 文档提交并推送（`feat/stage-9-substyles` 已合入）
- [x] 后续执行计划已写清：`NEXT_STEPS.md`（WP0 / Stage 10 / Stage 11 / Stage 12 / WP4；参数建议、验收、默认决策）；HANDOFF §0.1 / §8 摘要
- [x] 未新增运行依赖（仍 NumPy + OpenCV；标准库 + unittest）
- [x] 未加入训练 / 权重 / LLM / 参考作品图像；核心原则与 `ContentGuard` 未放宽
- [x] 未把子风格写成已实现配方 / 预设；`constraints_only` 与“未在真实参考集校准”明示
- [ ] 用户提供本地参考集并校准 — **待用户**（不阻塞 Stage 10）
- [ ] 用户确认下一步（默认 Stage 10；UI / mono / 自动方案默认值）— **待用户**；未回复按 `NEXT_STEPS.md` 默认
- [ ] 真实模型 / 更多参考场景评估 — **待用户模型 / 数据**

## 9. 给接手者的最短路径

1. 跑测试（期望 307 通过）；确认 `git status` 干净；
2. 读 [`NEXT_STEPS.md`](NEXT_STEPS.md)、`HANDOFF.md` §0.1 / §2 / §3 / §6 / §7 与
   `docs/substyles.md`；
3. 跑 `python main.py substyle list --json`、`substyle profile` 本地一张图；
4. 用户未给特别指示 → **开始 Stage 10（`ClarityEffect` + `SplitToneEffect`）**，
   同时请用户准备 `build/references/`；不要等参考集空转，也不要先写 7 个子风格配方；
5. 如用户提供参考图：按 `docs/substyles.md` §5 校准，看稳定性、失败案例与缺失蒙版；
   不要把观测包络当艺术标准；参考集未到 → 不写配方、不伪造校准；
6. 若实现 clarity / split-tone / 子风格配方：独立阶段、非生成式、真实照片与失败案例
   验证、同步 Agent catalog / 测试 / 文档 / NEXT_STEPS；不复制具体作品、不生成内容；
   不把未验证配方标成 `recipe_available`；
7. 保持参考作品 / 用户照片 / `build/` 不入库；按 `CLAUDE.md` 与用户最新要求推进，
   更新本文件、`HANDOFF.md` 与 `NEXT_STEPS.md`。
