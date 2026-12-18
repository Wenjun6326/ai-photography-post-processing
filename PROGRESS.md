# 进度文档（PROGRESS）

> 活文档：记录项目进度、用户反馈、验收结果、待办与已知问题。接手前请同时读
> [`HANDOFF.md`](HANDOFF.md)、[`CLAUDE.md`](CLAUDE.md)、[`README.md`](README.md)。
>
> 最近更新：2026-12-18（Asia/Shanghai，第八阶段完成时）。
> 当前版本：`0.8.0`；测试：**292 个全部通过**；当前阶段：**第八阶段（自动蒙版与局部规划）已完成**。

## 1. 一句话状态

已从"手动调色 + 固定预设"推进到"**根据照片自动检测区域并只对相应区域做非生成式局部调整**"：
无模型启发式（天空 / 植被 / 前景暗部）与模型 / 外部蒙版（`MaskProvider` /
`DirectoryMaskProvider`）两条路径都已真实实现、测试、接入 CLI / 示例，并留下交接与
进度文档；仍不做生成式重绘、天空替换、物体增删、LLM 接入、审美学习或模型训练。
交互窗口目前只有**本地未入库的命令行交互台**，浏览器 / 桌面正式窗口仍待做。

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
| **第八阶段** | ✅ **本次** | **自动蒙版 + 局部规划（启发式 + 模型 / 外部蒙版）+ CLI + 示例 + 23 测试 + 交接 / 进度文档** | **一次提交**：`feat(stage-8): add auto masks, local planning, and handoff docs`（`git log -1` 查哈希）；fast-forward 合入 `main`，已推送 `main` 与 `feat/stage-8-auto-masks` |
| 下一阶段 | ⏳ 待确认 | 交互窗口（浏览器 / 桌面）、`mono` 预设、Agent 自动蒙版工具、真实分割模型、更多场景验证 | 见第 5 节待办 |

> 说明：第八阶段用户明确要求"**做好提交一次**"，所以实现、测试、README / CLAUDE /
> docs / 交接文件 / 进度文件放在同一提交，没有像第七阶段拆 feat / docs / merge / hash
> 记录。后续阶段是否恢复拆分提交，按 `CLAUDE.md` 与用户最新指示。

## 3. 第八阶段（自动蒙版与局部规划）验收

### 3.1 用户问题与选择

- 用户先发来黑白建筑照（本地 `build/architecture/IMG_20261030_150643_677.jpg`），
  让"试试"第七阶段柔化算法；
- 用户问"这个算法你做交互窗口了吗" → 当时没有；我们打开了本地命令行交互台；
- 用户问"他能不能根据照片，自主使用蒙版" → 我们说明当时只有手动 / 半自动，提出
  三种方案；用户选择"**两者都做**"（无模型启发式 + 模型 / 外部蒙版），并要求
  **提交一次 + 交接文件 + 进度文件**，可能会交给 Codex / Grok Bot。

### 3.2 已实现（真实代码，不是规划）

- [x] `HeuristicMaskProvider`：OKLab 单色判定；天空（HLS 蓝 / 青 / 亮低饱和、顶部
  连通、保守 0.28–0.40 纵向渐隐）；植被（色相带 + 饱和 / 亮度 + 连通域）；前景 /
  暗部（亮度低分位，不依赖颜色）；
- [x] `MaskProvider` 模型路径：用户模型实现 `predict(image, subject) -> Mask` 即可；
  自动规划优先使用，失败 / 缺失按开关回退启发式；建筑无启发式，不猜；
- [x] `DirectoryMaskProvider`：外部模型 / 手工蒙版目录（`sky.png` / `plant.png` /
  `foreground.png` / `building.png` 等）；默认文件 / 自定义映射；尺寸校验；缺文件
  报 `MaskError`；`--mask-dir` 导出的 16 位 PNG 可直接 `--provider-dir` 复用；
- [x] `AutoMaskPlanner` + `AutoEditPlan`：先检测 → 覆盖率阈值过滤 → 全局柔和基底 +
  局部蒙版节点 → 可 `describe_lines()` / `to_dict()` / 保存蒙版 / 预检后应用；
- [x] 规则：彩色 `natural` 基底 + 前景托举 / 建筑高光保护 / 天空色调 / 植被增强；
  黑白中性基底 + 前景托举（+ 模型建筑保护），**不自动上色**；
- [x] `apply_auto_plan`：内容守卫预检（失败不留部分节点 / 审计）→ 逐节点写历史 /
  审计；蒙版随节点进入工程 / 训练样本；撤销重做保留蒙版；
- [x] CLI `auto`：导出、`--dry-run`、`--mask-dir`、`--provider-dir`、
  `--no-heuristic-fallback`、`--strength`、`--dataset-dir`、错误处理；
- [x] `examples/auto_mask_workflow.py`：等价工作流 / 可复现示例；
- [x] 本地命令行交互台加 `3) 自动蒙版方案`，支持先展示检测 / 保存蒙版 / 确认导出
  （**本地 `build/console/`，未入库**）；
- [x] 23 个新测试；全套 **292 个**通过；
- [x] 文档：`docs/auto-masks.md`、README / CLAUDE 更新、合成对照图
  `docs/images/auto_masks_demo.jpg`、`docs/images/auto_masks_bw_demo.jpg`；
- [x] `HANDOFF.md`、`PROGRESS.md`（本文件）；
- [x] 一次提交、fast-forward 合入 `main`、推送 `main` 与 `feat/stage-8-auto-masks`；
- [x] 真实照片验证：黑白建筑自动方案（前景局部托举，保住建筑）、花照自动方案；
  合成风景自动方案；指标见 `docs/auto-masks.md` §6 与 `HANDOFF.md` §4。

### 3.3 关键指标（真实照片；本地，不提交）

**黑白建筑** `IMG_20261030_150643_677.jpg`：

| 指标 | 原图 | 自动方案 | 旧全局黑白柔调 |
| --- | --- | --- | --- |
| 死黑（<0.02） | 32.35% | **0%** | 0% |
| 暗部 P05 | 0.0084 | **0.0784** | 0.0431 |
| 亮部 P95 | 0.4947 | **0.5255** | 0.5765 |
| 平均亮度 | 0.1815 | 0.2271 | 0.2416 |
| 最大亮度 | 0.879 | 0.882 | 0.902 |
| 平均 OKLab 彩度 | 0.0054 | 0.0 | 0.0 |

- 蒙版：前景 / 暗部 40.4%；无天空 / 植被；建筑跳过；
- 局部效果：前景 P05 更开，建筑 P95 更克制 → 蒙版确实在局部起作用；
- 产物：`build/auto_stage8/arch_auto.jpg`、`arch_auto_overlay.jpg`、
  `arch_auto_compare.jpg`；工程 `prj_8adcc4b80dbd4bce`；样本
  `db93d6edfa0c45af`。

**花照** `build/flower/DSC09080.webp`：

- 植被 26.3%、前景 28.9%；天空 0% 被过滤；建筑跳过；
- 死黑 6.98% → 0%；平均亮度 0.3216 → 0.3636；P05 0.0101 → 0.0793；
  彩度 0.1111 → 0.1168；最大亮度 0.8319 → 0.8735；
- 产物：`build/auto_stage8/flower_auto.jpg`、`flower_auto_compare.jpg`。

**合成风景**：

- 天空 27.7%、植被 5.8%、前景 19.1%；6 节点 / 3 带蒙版；
- 平均亮度 0.3037 → 0.3257；P05 0.1124 → 0.1758；高光裁切 0.26% → 0.21%；
  彩度 0.0454 → 0.0538；最大亮度 0.9853 → 0.9517；
- 产物：`build/auto_stage8/demo_auto*.jpg`、`docs/images/auto_masks_demo.jpg`。

### 3.4 验证项（测试命令）

```powershell
python -m unittest discover -s ai_photography/tests -t . -v   # 292 个通过
python main.py auto examples/output/demo_synthetic_source.jpg build/auto_demo.jpg \
    --mask-dir build/auto_masks --dataset-dir build/auto_training --rating 4 --tags auto-mask --split train
python main.py auto examples/output/demo_synthetic_source.jpg --dry-run \
    --provider-dir build/auto_masks
```

## 4. 用户反馈 / 决策时间线（重要背景）

| 日期 | 用户反馈 / 决定 | 我们的处理 |
| --- | --- | --- |
| 2026-12-17 | 第六阶段"大胆版"花照："不够柔和，有太多死黑，画面过于油腻"；希望算法理解人类大脑接受度，可查论文 / 参考艺术家摄影师 | 第七阶段调研 + 重写影调 / 色彩（胶片柔调、OKLab 自然饱和度、8 预设）；死黑归零、彩度保留 |
| 2026-12-18 | 发来黑白建筑照"试试" | 纯黑白柔调配方；发现现有预设会给黑白片加色调；交付对照 |
| 2026-12-18 | "这个算法你做交互窗口了吗" | 如实回答没有，只有 CLI / API / Agent 工具；建议浏览器或桌面窗口 |
| 2026-12-18 | "你打开命令行窗口我看看" | 写了本地临时命令行交互台并在 Windows Terminal 打开；用户可输入编号试用 |
| 2026-12-18 | "他能不能根据照片，自主使用蒙版" | 说明当时能力边界；提出启发式、模型、两者都做三个方案 |
| 2026-12-18 | "那你就两者都做吧，做好提交一次，外加请你做一个交接文件跟进度文件，我可能会交手给 codex 和 grok bot" | 第八阶段：启发式 + 模型 / 外部蒙版 + 自动规划 + CLI + 测试 + 交接 / 进度；一次提交 |

**用户偏好线索**：

- 喜欢柔和、真实、不油腻、不要死黑；同时接受"大胆一点"但必须写实；
- 关注黑白照片是否被尊重（不要随意上色 / 加色调）；
- 明确想要"根据照片自主使用蒙版"，愿意两种路线都做；
- 计划把基础代码交给 Codex / Grok Bot，并计划在 Jetson 上自行训练模型；
- 多次询问交互窗口，说明**可视化 / 可操作界面是强需求**；
- 目前未确认：黑白建筑最终偏好、`mono` 预设、浏览器 vs 桌面、Agent 工具优先级。

## 5. 待办 / 下一步（按优先级）

### P0 — 用户最可能马上要的

- [ ] **正式交互窗口**（用户已两次问及）：本地浏览器调色台（推荐，标准库
  `http.server` + 原生 HTML/JS，无新依赖，Jetson 可远程浏览器访问）或 Tkinter 桌面；
  建议功能：选图 / 预设 / 力度 / 6 维偏好 / 自动蒙版开关 + 蒙版叠加预览 / 前后
  对比 / 节点与参数 / 撤销重做 / 导出（不覆盖原图）；CPU 预览用缩小图、导出用原图；
  做成正式模块 + 测试 + 文档，按阶段流程提交（或按用户要求一次提交）。
- [ ] **与用户确认黑白建筑偏好**：自动蒙版版 / 旧全局柔调 / 更通透 / 保留对比 / 微暖；
  决定是否把 `mono` 黑白柔调固化为第 9 个预设（中性 + 微暖两档）。
- [ ] **真实分割模型接入**：用户 Jetson 训练 / 外部推理输出蒙版，实现 `MaskProvider`
  或 `--provider-dir`；用真实照片评估天空 / 建筑 / 前景；记录失败案例与精度。
- [ ] **自动方案默认值是否合适**：前景托举 +0.24、黑白基底各值、天空 0.55 等；
  用户看片后确认 / 调整。

### P1 — 明显增强

- [ ] **Agent 工具**：`preview_auto_plan`（只读，返回 `to_dict()` / 区域 / 跳过原因 /
  蒙版摘要）、`apply_auto_plan`（编辑，确认门控 + 计划校验）；更新工具数量 / 测试 /
  README / CLAUDE；Agent 目录仍 16 操作、8 预设。
- [ ] **交互台正式化**：把自动蒙版方案 / `mono` / 自定义方案整理为正式入口或并入
  浏览器 UI；不要提交 `build/console/` 临时脚本。
- [ ] **蒙版修正**：自动蒙版 + 手动画笔 / 多边形叠加 / 阈值调整；预览叠加；保持
  节点 / 审计可追溯。
- [ ] **更多真实照片评估**：人像肤色、夜景、霓虹、雪景、强逆光、建筑细边缘；建立
  成功 / 失败案例清单；避免只凭少数样本调参。
- [ ] **自动蒙版与预设关系**：是否让自动方案可选基底（natural / filmic / mono），
  是否把黑白中性化做成开关；保持保守默认。

### P2 — 后续 / 研究

- [ ] 蒙版质量评估（与模型 / 人工蒙版 IoU、边缘误差、失败案例）；置信度 / 不确定
  性；阈值学习（不要凭空宣称"自主"）。
- [ ] 性能基准与缓存（启发式、大图预览、Jetson）；CPU 渲染时间实测记录。
- [ ] 模型接入适配器（ONNX / 本地进程 / 远程）——需用户明确要求，不擅自加依赖。
- [ ] 高级光照 / 物理氛围（真实深度、体积雾、局部光斑）与内容编辑——后者必须用户
  明确批准并修改核心原则；`experiment/content-edits` 仍等待批准。
- [ ] 训练数据治理：自动蒙版作为训练样本前的人工审阅 / 标注规范；`TrainingSample`
  是否需要记录 plan / provider 信息（当前未记录，需升级 schema 并保持兼容）。

## 6. 已知问题 / 风险（接手请保留在文档里，不要隐藏）

1. 启发式不是语义分割：天空会吃亮山脊上缘、忽略 0.40 以下的天空；植被按色相；
   前景按亮度低分位（包含深色背景 / 物体）；建筑 / 人物无启发式。
2. 阈值 / 强度手工调参，样本有限；无人群 / 跨设备 / 心理物理验证。
3. 无内置真实分割模型；模型路径只经过 stub / 外部蒙版 / 真实 `--mask-dir →
   --provider-dir` 闭环验证；真实模型精度 / 速度未测。
4. 自动规划是确定性规则，不是 LLM / 审美模型；不能自动选风格 / 调参 / 审美评分。
5. 黑白自动方案会 `saturation(-1)` 中和轻微色偏；可能消掉有意保留的色调；可在
   后续加开关。
6. 交互窗口未正式化；本地命令行交互台未入库、未测试；浏览器 / 桌面 UI 待做。
7. `mono` 预设未添加（仍 8 预设）；自动方案内部有黑白基底；交互台有固定 mono 配方。
8. Agent 工具未加自动蒙版工具（仍 18 / 25）；`ToolRegistry` 目录仍 16 操作 / 8 预设。
9. 用户照片只存本地；公开仓库仅有合成图；`build/` 不提交。
10. 一次提交偏离旧"每阶段至少一个提交"细则，是遵循用户本次明确要求；后续按用户
    最新要求执行。
11. 文档仍有历史段落描述第七阶段及之前；已更新第八阶段相关总数 / 提供器说明；
    发现遗漏以代码与 `docs/auto-masks.md` 为准并修正。
12. `docs/images/auto_masks_bw_demo.jpg` 是合成几何图（非真实照片），仅用于展示
    蒙版作用；真实黑白建筑验证在本地 `build/auto_stage8/`，未提交。

## 7. 可复现产物 / 命令

### 仓库内（可提交）

- `docs/images/auto_masks_demo.jpg`：合成彩色风景 原图 / 自动 / 蒙版；
- `docs/images/auto_masks_bw_demo.jpg`：合成黑白建筑 原图 / 自动 / 蒙版；
- `docs/auto-masks.md`：设计、规则、验证、局限；
- `ai_photography/tests/test_auto_masks_stage8.py`：23 个测试；
- `examples/auto_mask_workflow.py`、`main.py auto`。

### 本地（不提交）

- `build/auto_stage8/`：真实黑白建筑 / 花照 / 合成风景自动结果、蒙版叠图、对照、
  工程 / 训练样本；
- `build/architecture/`：用户黑白原图、之前手工黑白柔调、对照；工程 / 样本；
- `build/flower/`：用户花照、第七阶段输出、旧版对照、工程 / 样本；
- `build/console/`：本地命令行交互台脚本、启动脚本、截图；`build/console_out/`：
  交互台输出 / 蒙版 / 自动方案结果；
- `build/experiments/`、`build/comparisons/`：历史实验结果。

### 常用命令

```powershell
git status --short --branch
git log --oneline --decorate -6
python -m unittest discover -s ai_photography/tests -t . -v
python main.py looks
python main.py auto examples/output/demo_synthetic_source.jpg build/auto_demo.jpg --mask-dir build/auto_masks
python main.py auto examples/output/demo_synthetic_source.jpg --dry-run --provider-dir build/auto_masks
python main.py auto build/architecture/IMG_20261030_150643_677.jpg build/auto_arch.jpg
python main.py style build/flower/DSC09080.webp build/flower/DSC09080_soft_golden.jpg --look golden --saturation-bias 0.12 --contrast-bias 0.10
```

## 8. 交接前检查（每次更新进度时刷新）

- [x] 全部测试通过（292）
- [x] `main` 工作区干净、与 `origin/main` 同步
- [x] 用户照片 / 临时脚本 / `build/` 未入库
- [x] README / CLAUDE / docs / HANDOFF / PROGRESS 同步（版本 0.8.0 / 292 / 第八阶段）
- [x] 第八阶段一次提交并推送（`feat/stage-8-auto-masks` 已合入）
- [x] 未新增运行依赖（仍 NumPy + OpenCV；标准库 + unittest）
- [x] 未加入训练 / 权重 / LLM；核心原则与 `ContentGuard` 未放宽
- [ ] 用户确认下一步（交互窗口 / mono / 自动方案默认值）— **待用户**
- [ ] 真实模型接入与更多场景评估 — **待用户模型 / 数据**

## 9. 给接手者的最短路径

1. 跑测试（期望 292 通过）；
2. 读 `HANDOFF.md` 第 0 / 3 / 5 / 7 节；
3. 读 `docs/auto-masks.md` §2–§4 理解启发式与模型路径；
4. 看 `build/auto_stage8/arch_auto_compare.jpg`、`docs/images/auto_masks_demo.jpg`、
   `docs/images/auto_masks_bw_demo.jpg` 直观理解自动蒙版；
5. 向用户确认 P0：交互窗口 / 黑白建筑偏好 / mono 预设 / 自动方案默认值；
6. 按 `CLAUDE.md` 原则与用户最新要求推进，更新本文件与 `HANDOFF.md`。
