# 交接文档（HANDOFF）

> 面向接手的编码代理 / 开发者（Codex、Grok Bot 或其他）。先读本文件，再读
> [`CLAUDE.md`](CLAUDE.md)、[`README.md`](README.md)、[`PROGRESS.md`](PROGRESS.md) 与
> [`docs/auto-masks.md`](docs/auto-masks.md)。
>
> 交接时间：2026-12-18（Asia/Shanghai）。当前阶段：**第八阶段（自动蒙版与局部规划）已完成**。
> 仓库：<https://github.com/Wenjun6326/ai-photography-post-processing>（公开）；默认分支 `main`。

## 0. 接手先做这三件事

```powershell
# 工作目录（Windows 环境；Python 3.13.3 在 A:\py\python.exe，PATH 中可用 python）
cd D:\WriteCould
git status --short --branch
git log --oneline --decorate -6

# 跑全套测试（当前应为 292 个通过，约 10 秒）
python -m unittest discover -s ai_photography/tests -t . -v
```

- 当前预期：`main` 工作区干净，测试 **292 个全过**，版本 `0.8.0`。
- **本次第八阶段按用户要求只做了一次提交**（实现 + 测试 + 文档 + 本文件 + `PROGRESS.md`
  在同一提交；提交标题 `feat(stage-8): add auto masks, local planning, and handoff docs`）。
  具体哈希用 `git log -1 --oneline` 查看；该提交已 fast-forward 合入 `main` 并推送。
  不要为了补记录再拆多个提交，除非用户明确要求后续阶段按旧流程分提交。
- 开始改动前先确认 `git status` 干净；不要 force push `main`。

## 1. 用户要什么 / 不要什么

### 产品目标

"真实照片，真实后期"：像专业后期师一样分析照片、选择非生成式调整并检查结果。
不是 AI 生图 / 生成式重绘工具。

### 不可违背的原则（详细规则见 `CLAUDE.md`）

1. 不改物体身份、结构、形状、位置、纹理；不凭空增删物体；
2. 禁止生成式重绘 / 扩散模型 / 内容感知填充 / 天空替换 / 凭空添加太阳实体；
3. 允许影调、色彩、曝光、白平衡、光照、雾气、辉光、氛围等真实后期；局部效果必须
   经蒙版限制作用范围；
4. 原始照片只读；输出不能覆盖原图；所有编辑可撤销、重做、关闭、改参；
5. 不虚构能力：没实现就明说，不用空函数 / 假接口；
6. 模型训练、权重、审美学习由用户自行实施（Jetson 等设备）；仓库只提供数据格式、
   模型接口、工程 → 训练样本桥；**不要**擅自加入训练循环、LLM 客户端或权重；
7. 不提交用户照片、个人数据、密钥、`build/` 产物、`__pycache__`；只提交可复现的
   合成图与文档。

### 分支约定

- `main`：稳定、全部测试通过；阶段完成后合入并推送；禁止 force push。
- `feat/*` / `stage-*`：阶段开发；阶段完成后合入 `main`。
- `experiment/*`：不自动合并；涉及放宽核心原则（天空替换 / 生成式内容 / 加实体）必须
  用户明确批准并显式 opt-in。现有 `experiment/bolder-style`（历史偏硬候选，不合并）、
  `experiment/content-edits`（仅设计，等待用户明确批准）保持原样，不要动。
- 本次第八阶段分支：`feat/stage-8-auto-masks`（已合入 `main` 并推送；保留分支作为
  备份 / 记录）。

## 2. 最新用户意图（2026-12-18）

按时间顺序：

1. 第七阶段完成后，用户发来一张**黑白建筑照**（`IMG_20261030_150643_677.jpg`，本地
   `build/architecture/`，不提交），只说"试试"。我们做了纯黑白柔调配方并交付。
2. 用户问"这个算法你做交互窗口了吗"。回答：**还没有**，只有 CLI / Python API /
   Agent 工具接口；并建议做浏览器交互调色台或 Tkinter 桌面窗口。
3. 用户说"你打开命令行窗口我看看"。我们在本地写了一个**临时交互台**
   `build/console/cli_studio.py`（未入库），用 Windows Terminal 打开，可选照片 /
   推荐方案 / 自定义风格 / 自动蒙版方案；用户可实际输入编号试用。
4. 用户问"他能不能根据照片，自主使用蒙版"。我们说明当时只能手动 / 半自动，给出
   方案：启发式自动蒙版、接用户训练的分割模型、两者都做。
5. 用户明确："**那你就两者都做吧，做好提交一次，外加请你做一个交接文件跟进度文件，
   我可能会交手给 codex 和 grok bot**"。
   → 本阶段（第八阶段）实现了**无模型启发式自动蒙版 + 模型 / 外部蒙版提供器 + 自动
   局部规划**；新增 `HANDOFF.md`（本文件）与 `PROGRESS.md`；只提交一次。

**用户尚未确认的偏好 / 待问事项**：

- 黑白建筑照更喜欢哪版：全局黑白柔调（旧 `build/architecture/..._soft_mono.jpg`）、
  自动蒙版方案（`build/auto_stage8/arch_auto.jpg`）、还是更通透 / 保留对比 / 微暖？
- 是否要把黑白柔调固化为第 9 个预设 `mono`（目前**没有**做；`looks/` 仍 8 个预设；
  自动规划对黑白有中性黑白基底；交互台有固定 `mono` 配方；可在下一步决定）；
- 交互窗口下一步：浏览器本地调色台（推荐）还是 Tkinter 桌面窗口？目前只有本地
  临时命令行交互台，不是正式产品功能；
- 是否要把自动蒙版接入 `AgentToolbox`（`preview_auto_plan` / `apply_auto_plan`）；
- 用户训练数据 / 模型何时接入（Jetson）；真实分割模型精度尚未验证。

## 3. 本次交付（第八阶段）一览

### 3.1 代码

| 文件 | 内容 |
| --- | --- |
| `ai_photography/masks/heuristic.py` | 单色判定（OKLab 平均彩度 < 0.022）、启发式天空 / 植被 / 暗部前景蒙版、`HeuristicMaskProvider`（实现 `MaskProvider`；无模型、无新依赖） |
| `ai_photography/masks/directory.py` | `DirectoryMaskProvider`：读取外部模型 / 手工蒙版（默认 `sky.png` / `plant.png` / `foreground.png` / `building.png` 等；16 位 PNG/TIFF 或普通图；尺寸校验；缺文件报 `MaskError`） |
| `ai_photography/auto/planner.py` | `AutoMaskRegion`、`AutoPlanStep`、`AutoEditPlan`、`AutoMaskPlanner`、`auto_plan`、`apply_auto_plan` |
| `ai_photography/auto/__init__.py` | 导出 |
| `ai_photography/masks/__init__.py` / `ai_photography/__init__.py` | 导出新 API；版本 `0.8.0`；`masks/providers.py` / `mask_manager.py` 文档更新 |
| `examples/auto_mask_workflow.py` | 自动规划工作流：导出 / `--dry-run` / `--mask-dir` / `--provider-dir` / `--no-heuristic-fallback` / 训练样本 |
| `main.py` | 新子命令 `auto`（`--mask-dir`、`--provider-dir`、`--dry-run`、`--strength`、`--no-heuristic-fallback`、数据集参数） |
| `ai_photography/tests/test_auto_masks_stage8.py` | **23 个新测试**（总测试 269 → **292**） |
| `build/console/cli_studio.py` | **不入库**的本地命令行交互台；本次加了 `3) 自动蒙版方案`。仅用于用户本地试用 Windows Terminal，不是正式功能 |

### 3.2 自动规划行为（最重要，接手先理解）

`AutoMaskPlanner(provider=None)`：

1. **单色判定**：OKLab 平均彩度 < 0.022 → 黑白；黑白照片不调用天空 / 植被颜色启发式
   （即使模型提供也跳过颜色局部效果），只用暗部前景 + 中性黑白基底；
2. **蒙版来源优先级**：
   - 有 `provider`：先调用它（训练模型 / `DirectoryMaskProvider`）；
   - 失败 / 缺失类别且 `fallback_to_heuristic=True`：天空 / 植被 / 前景回退启发式；
     建筑无启发式，直接跳过；`region.note` / `plan.skipped` 记录原因；
   - 没有 `provider`：启发式；建筑跳过；
3. **覆盖率阈值**（默认）：天空 4–80%、植被 2–70%、前景 3–85%、建筑 3–80%；低于 /
   高于都跳过并写原因（"不套蒙版"）；
4. **全局基底**：
   - 彩色：复用 `natural` 预设（`filmic_tone → vibrance → soft_glow`）；
   - 黑白：`saturation(-1)` → `filmic_tone`（strength 0.85×、black .020、shadow .16、
     rolloff .44、contrast .08、highlight_desaturation 0）→ `soft_glow`（0.03×）；
5. **局部节点**（按顺序）：
   - `foreground`: `HighlightsShadowsAdjustment(shadows=+0.24×strength)` + 前景蒙版；
   - `building`（仅模型）：`highlights=-0.28×strength` + 建筑蒙版；
   - `sky`（仅彩色）：`SkyToneEffect(strength=0.55×strength, deepen=.42, blue_depth=.52,
     horizon_warmth=.28, horizon=.58)` + 天空蒙版；
   - `plant`（仅彩色）：`FoliageEffect(strength=0.38×strength, lushness=.55, deepen=.22)`
     + 植被蒙版；
6. **应用**：`apply_auto_plan(editor, plan)` 先对全部节点做 `editor.guard.evaluate`
   预检；任一被拒 → 整体 `ContentPolicyError`，不留部分节点 / 审计；通过后逐节点
   `Editor.add_adjustment(op, mask=mask)` → 历史 / 审计 / 工程 / 训练样本完整。

**不要**把它改成"自动生成内容"或绕过守卫；它只选择"已有非生成式操作作用在已有
像素的哪些区域"。

### 3.3 CLI

```bash
# 自动方案 + 保存 16 位蒙版（蒙版可直接复用为 --provider-dir）
python main.py auto 输入.jpg 成片.jpg --mask-dir build/auto_masks

# 只预览（可保存蒙版），不写成品、不改图
python main.py auto 输入.jpg --dry-run --mask-dir build/auto_masks

# 使用外部模型 / 手工蒙版；缺失天空/植被/前景回退启发式（默认），建筑不猜
python main.py auto 输入.jpg 成片.jpg --provider-dir build/model_masks
python main.py auto 输入.jpg --dry-run --provider-dir build/auto_masks --no-heuristic-fallback

# 记录含蒙版的训练样本（只记录，不训练）
python main.py auto 输入.jpg 成片.jpg --dataset-dir build/auto_training --rating 4 --tags auto-mask --split train
```

输出会中文列出：黑白 / 彩色、蒙版来源、每个区域的覆盖率与来源、计划节点（全局 /
带蒙版）、跳过原因、保存的蒙版、应用节点、蒙版节点数、成片、前后分析。

### 3.4 Python API

```python
from ai_photography import (
    AutoMaskPlanner, DirectoryMaskProvider, Editor, apply_auto_plan,
    auto_plan, load_image,
)

photo = load_image("photo.jpg")
plan = auto_plan(photo)                  # 默认启发式
print("\n".join(plan.describe_lines()))  # 预览
print(plan.to_dict())                    # 严格 JSON 友好字典（无原始数组）

editor = Editor(photo)
apply_auto_plan(editor, plan)            # 守卫预检 + 写历史 / 审计
editor.export("out.jpg")

# 模型 / 外部蒙版
provider = DirectoryMaskProvider("build/model_masks")
plan = AutoMaskPlanner(provider=provider).plan(photo, strength=0.9)
```

- `AutoMaskPlanner(provider=...).detect(image)` → `(regions, skipped, monochrome)`；
- `plan.regions`：`AutoMaskRegion(key, display_name, subject, mask, coverage, method, note)`；
- `plan.steps`：`AutoPlanStep(key, display_name, operation, mask, reason)`；
- `plan.apply(editor)` 等价于 `apply_auto_plan(editor, plan)`；
- `strength ∈ [0, 1.5]`；0 → 只检测、steps 为空；非法 → `AdjustmentError`；
- 外部蒙版 `DirectoryMaskProvider` 默认主体文件：`sky` / `plant` / `foreground` /
  `building` / `person` / `background` / `subject`；自动规划只消费前四类；
  自定义文件名用 `files={MaskSubject.SKY: "my_sky.png"}`；
- `MaskProvider` 失败应抛 `MaskError`；尺寸不匹配由 `MaskManager.from_provider`
  或 `DirectoryMaskProvider` 拒绝；自动规划回退 / 跳过，不中断整张照片。

### 3.5 测试

- 新增 `test_auto_masks_stage8.py`（23 个）：启发式区域与黑白、自动规划（色彩 / 黑白 /
  强弱 / 配置校验）、provider 优先 / 回退 / 建筑跳过、黑白语义建筑 + 前景、训练样本
  蒙版、`DirectoryMaskProvider`（加载 / 自定义映射 / 尺寸错误 / 回退 / 错误不崩）、
  守卫预检、尺寸校验、非生成式操作、历史撤销重做、CLI 导出 / 蒙版 / 训练样本 /
  dry-run / 外部蒙版复用 / 黑白 / 错误不覆盖原图。
- 全套 **292 个**测试通过（命令见第 0 节）。
- 测试图像是确定性合成图（`color_landscape_pixels` 180×140、`monochrome_arch_pixels`
  120×160）；不依赖用户照片。

### 3.6 文档与图片

- [`docs/auto-masks.md`](docs/auto-masks.md)：算法、规则、模型接入、验证结果、局限、
  复现步骤（**接手前必读**）；
- [`docs/images/auto_masks_demo.jpg`](docs/images/auto_masks_demo.jpg)：合成彩色风景
  自动蒙版对照；
- [`docs/images/auto_masks_bw_demo.jpg`](docs/images/auto_masks_bw_demo.jpg)：合成
  黑白建筑自动蒙版对照；
- `README.md` / `CLAUDE.md`：第八阶段说明、API、结构、规则、测试数 292、版本 0.8.0；
- 本地（不提交）真实照片结果：`build/auto_stage8/`（黑白建筑、花照、合成风景自动
  结果 / 蒙版叠图 / 对照 / 工程 / 训练样本）；`build/architecture/`（用户原图与之前
  的纯黑白柔调版本）；`build/console/` 与 `build/console_out/`（交互台与试跑）。

### 3.7 本地工程 / 训练样本（build/，不提交）

| 内容 | ID / 位置 |
| --- | --- |
| 第八阶段黑白建筑自动方案工程 | `prj_8adcc4b80dbd4bce`（`build/auto_stage8/projects`） |
| 对应训练样本 | `db93d6edfa0c45af`（`build/auto_stage8/training`） |
| 之前手工黑白柔调工程 | `prj_6312a473619246cf`（`build/architecture/projects`） |
| 之前手工黑白样本 | `02f31951bbfa4955`（`build/architecture/mono_training`） |
| 花照第七阶段工程 | `prj_be6ad3a74d524cb0`（`build/flower/projects`） |
| 花照训练样本 | `18aa4891587b42b0`（`build/flower/style_training`） |
| 临时命令行交互台 | `build/console/cli_studio.py`、`build/console/start_cli.cmd`、`build/console_out/` |

## 4. 真实照片验证结果（第八阶段）

### 黑白建筑（用户照片；本地，不提交）

`build/architecture/IMG_20261030_150643_677.jpg`（1773×2364）：

| 指标 | 原图 | 自动方案 | 上一版全局黑白柔调（对照） |
| --- | --- | --- | --- |
| 平均亮度 | 0.1815 | 0.2271 | 0.2416 |
| 暗部 P05 | 0.0084 | 0.0784 | 0.0431 |
| 死黑（<0.02） | 32.35% | 0% | 0% |
| 亮部 P95 | 0.4947 | 0.5255 | 0.5765 |
| 最大亮度 | 0.879 | 0.882 | 0.902 |
| 平均 OKLab 彩度 | 0.0054（轻微冷偏） | 0.0（纯黑白） | 0.0 |

- 自动检测：前景 / 暗部 40.4%（`heuristic:dark-region`）；无天空 / 植被；建筑跳过；
- 4 节点：`saturation` → `filmic_tone` → `soft_glow` → `highlights_shadows`（带蒙版）；
- 与全局柔调对比：前景开得更多（P05 .078 vs .043），建筑被推亮更少（P95 .526 vs
  .577），说明蒙版在起局部作用；
- 本地对照：`build/auto_stage8/arch_auto_compare.jpg`（原图 / 自动 / 蒙版 / 全局）；
  `arch_auto.jpg`、`arch_auto_overlay.jpg`。

### 花照（用户照片；本地，不提交）

- 检测：植被 26.3%、前景暗部 28.9%；天空被阈值过滤；建筑跳过；
- 5 节点（2 个带蒙版）；死黑 6.98% → 0%；平均亮度 .3216 → .3636；P05 .0101 → .0793；
  平均彩度 .1111 → .1168；最大 .8319 → .8735；
- 对照：`build/auto_stage8/flower_auto_compare.jpg`。

### 合成彩色风景（可提交）

- 检测：天空 27.7%、植被 5.8%、前景 19.1%；建筑跳过；
- 6 节点（3 个带蒙版）；平均亮度 .3037 → .3257；P05 .1124 → .1758；高光裁切
  .26% → .21%；平均彩度 .0454 → .0538；最大 .9853 → .9517；
- 对照：`docs/images/auto_masks_demo.jpg`。

### 已知失败 / 局限（诚实记录）

- **启发式天空包含亮山脊上缘**（合成风景蒙版可见），因为亮山脊的颜色 / 亮度接近天空；
  天空占画面很大时下部天空会漏掉；**不是语义分割**；
- 植被按色相选择，绿色墙面 / 绿衣可能被当植被；暗部前景包含深色背景 / 深色物体；
- 建筑 / 人物 / 背景无启发式；需模型 / 外部蒙版；没有内置真实分割模型；
- 自动方案会中和黑白片轻微色偏（`saturation -1`），可能消掉用户有意保留的色调；
- 阈值 / 强度在少数照片上人工调参；无大规模 / 跨设备 / 人群验证；
- 未接入 Agent 工具、无浏览器交互窗口；本地命令行交互台未入库；
- `mono` 第 9 个预设尚未添加；
- 训练仍由用户实施；自动蒙版不是 ground truth，进训练集前建议人工审阅；
- 没有进行真实模型（Jetson）推理测试；模型接口与目录桥接只用 stub / 合成蒙版 / 实测
  `--mask-dir → --provider-dir` 闭环验证。

## 5. 关键决策与理由（避免接手后重复踩坑）

1. **天空启发式保守（0.28–0.40 纵向渐隐）**：早期把纵向渐隐设到 0.44–0.58，合成
   风景的山脊被大面积当天空；保守上限牺牲"大天空下部"但显著减少误伤。若要改进，
   用亮度 / 边缘 / 模型，不要只调大覆盖。
2. **前景局部托举用 +0.24 而不是 +0.48**：`+0.48` 会把建筑 P05 从 0.008 抬到 0.128，
   暗部变灰雾；`+0.24` 时 P05 ≈ .078，仍无死黑且有层次。全局基底已负责消除死黑，
   局部蒙版只做"再打开一点"。
3. **建筑只走模型 / 外部蒙版**：没有可靠建筑识别时不猜，避免"亮区域=建筑"的假能力。
4. **黑白不调用颜色主体**：即使模型给出天空 / 植被，黑白自动方案也不套 `sky_tone` /
   `foliage`，防止"自主上色"违背原片；如用户要彩色化，应显式手动。
5. **自动规划是确定性规则，不是 LLM / 审美模型**：没有自动风格选择、偏好学习、
   LLM 编排；`AgentToolbox` 仍 18 基础 + 7 可选工具（未加 auto 工具）。这是有意的
   范围控制；下一步可加 `preview_auto_plan` / `apply_auto_plan`。
6. **不新增 `mono` 预设**：用户本次只确认"两种自动蒙版都做 + 交接/进度文件"；不扩大
   预设数量，避免改动 `looks/` 相关测试与目录。自动方案内部已有黑白基底，交互台有
   `mono` 固定配方；`mono` 预设留待用户确认。
7. **`--mask-dir` 输出直接可作 `--provider-dir`**：方便"启发式先出蒙版 → 模型 / 人工
   修正 → 再自动规划"的闭环；实测闭环可用。
8. **一次提交**：遵循用户"做好提交一次"；不拆 feat/docs/merge 多提交。通过
   fast-forward 合入 `main`。后续阶段是否恢复"每阶段至少一个提交"按 `CLAUDE.md`
   与用户最新指示；用户最新明确要求是"提交一次"，本次遵守。
9. **不提交用户照片**：只放本地 `build/`；`docs/images` 只用合成图（`auto_masks_demo`
   / `auto_masks_bw_demo`）。公开仓库，注意隐私。
10. **`DirectoryMaskProvider` 支持 16 位 PNG**：`MaskManager.save` 输出 16 位；读回
    与启发式蒙版数值误差在测试容差 1e-4 内；`--mask-dir` → `--provider-dir` 走的是
    同一格式。

## 6. 接手后的建议优先级

### P0（用户下一步最可能要求）

- **交互窗口**：用户明确问过两次；目前只有本地未入库命令行交互台。建议做本地
  浏览器调色台（标准库 `http.server` + 原生 HTML/JS，无新依赖；或 Tkinter 桌面），
  带：选图 / 预设 / 力度 / 6 维偏好 / 自动蒙版开关与蒙版预览 / 前后对比 / 导出；
  注意 CPU 渲染慢：预览用缩小图，导出用原图；不要覆盖原图；保留守卫 / 历史 / 审计。
  做成正式功能时新增模块 + 测试 + README/CLAUDE，并按阶段流程提交（除非用户另行
  要求一次提交）。
- **与用户确认黑白建筑偏好**：自动方案 vs 全局柔调 / 更通透 / 保留对比 / 微暖；
  决定是否新增 `mono` 预设（9 个预设）与是否保留自动方案的中性化。
- **真实分割模型接入**：用户训练后实现 `MaskProvider` 或输出 `--provider-dir`；
  用真实照片验证天空 / 建筑 / 前景蒙版；补模型推理适配 / 错误信息；不改训练归属。

### P1

- **Agent 工具**：`preview_auto_plan`（只读：返回 `plan.to_dict()` / 区域 / 跳过原因）、
  `apply_auto_plan`（编辑：写历史 / 审计；建议确认门控或仅允许已预览 plan id），
  更新 `agent/catalog.py` / `editor_tools.py` 与工具数量测试；Agent 目录仍是 16 操作、
  8 预设，不要声称自动选 look。
- **交互台正式化**：把 `build/console/cli_studio.py` 的自动蒙版方案、`mono` 等整理成
  可测试的正式入口（或在浏览器 UI 中实现），不要提交临时脚本。
- **蒙版修正**：自动蒙版 + 手动画笔 / 多边形叠加；阈值可调；预览叠加图；保留在
  历史 / 审计；注意蒙版是节点一部分。
- **更多真实照片验证**：人像肤色、夜景、霓虹、雪景、强逆光、建筑；记录成功 / 失败
  案例到 `PROGRESS.md`；避免只凭花照与建筑照调参，不要把启发式当语义模型。

### P2

- 黑白 / 人像专项局部方案；自动方案与 `natural` / `mono` 预设关系统一；
- 蒙版质量评估（与模型 / 人工蒙版 IoU、边缘误差）；置信度与不确定性；
- 性能优化 / Jetson 基准；缓存启发式；大图预览策略；
- 模型接入适配器（ONNX / 本地进程 / 远程推理）仍需用户明确要求，不要擅自引入新
  运行依赖或大模型。

## 7. 常见陷阱（必须知道）

- **用户照片只在本地**：`build/architecture/`、`build/flower/`、`build/auto_stage8/`、
  `build/console_out/` 都被 gitignore（或不应提交）；不要 `git add -f` 这些文件；
  不要往 README/docs 嵌入用户照片；合成图为 `docs/images/auto_masks_*`。
- **不要改 `ContentGuard` 默认策略 / 核心原则**来让自动蒙版"更强"；自动规划只用
  已登记非生成式节点；如需天空替换 / 生成式内容，必须用户明确批准并单独设计。
- **`apply_auto_plan` 预检失败是整体失败**：不要逐个添加绕过；测试断言无部分节点 /
  审计。
- **黑白判定阈值 0.022**：很低彩的彩色照片可能被判黑白（会去色）；如果用户抱怨
  "彩色被洗成黑白"，调低阈值或改用更稳的单色判定，并补测试；目前仅在建筑 / 花照 /
  合成图上验证。
- **启发式天空的 0.28–0.40 渐隐**：改大容易误伤山脊 / 建筑；天空占比大的照片会漏；
  文档与测试已写明，别把它宣传成"精确天空分割"。
- **`MaskProvider` 错误类型**：应抛 `MaskError`；自动规划只捕获 `MaskError`（含
  `MaskDimensionError` / `MaskIOError`）；其他异常会向上抛。若要让模型异常也回退，
  先明确设计并补测试，别悄悄吞掉。
- **`MaskProvider` 返回零蒙版**：不算错误；覆盖率 0 会被跳过并写原因；`HeuristicMaskProvider`
  在黑白图像上对天空 / 植被正是返回全零。
- **`DirectoryMaskProvider` 默认文件名**：无后缀时自动尝试 `.png .tif .tiff .webp .jpg
  .jpeg .bmp`；`--mask-dir` 写 `sky.png` 等，可直接复用；自定义映射用 `files`。
  `--provider-dir` 缺文件时默认回退启发式（建筑不会），`--no-heuristic-fallback` 可关。
- **训练样本蒙版**：`TrainingDataset.add_sample(editor, ...)` 自动把带蒙版节点写入
  `masks/` 与 `sample.masks`；测试断言 `len(sample.masks) == plan.masked_node_count`。
  自动蒙版不是 ground truth，别在文档里声称可直接训练无需人工审阅。
- **CLI 输出 / 错误**：`auto` 参数错误会先校验输出路径（不读图、不写文件）；缺
  `--provider-dir` 会在读图后、打印计划前报错；错误都通过 `main()` 捕获
  `MaskError` / `ContentPolicyError` / `EditorError` 等输出到 stderr；测试有断言。
- **版本 / 测试数 / README / CLAUDE 同步**：本次 0.8.0 / 292；`README` / `CLAUDE` 中
  第八阶段前的旧段落（如 6.4、6.5、9.2 提到“没有内置提供器 / 均无内置实现”）已更新为
  “启发式 + `DirectoryMaskProvider` + 无训练模型”；若发现遗漏句子，以
  `docs/auto-masks.md` 与代码为准并修正文档，不要反过来改代码去迎合旧句子。
- **交互台窗口**：`build/console/start_cli.cmd` 用 `chcp 65001` + Python 设置标题
  （`SetConsoleTitleW`），避免 cmd 中文标题乱码；启动方式是 `Start-Process cmd.exe
  /k "...start_cli.cmd"`；已打开的旧窗口不会自动加载新脚本，改脚本后要关掉重开。
  这不是产品功能，不要当成交付物提交。
- **Windows 路径**：工作目录 `D:\WriteCould`；Python `A:\py\python.exe`；非 ASCII 路径
  读写已在核心 I/O 测试；命令行输出中文依赖 `PYTHONIOENCODING=utf-8`（PowerShell
  / 交互台已设）；不要用 `cat`/`grep` 取代本仓库工具习惯（对代理而言 read / grep /
  glob 更稳）。
- **Git**：公开仓库；不要提交 `.dsh` / 密钥 / 用户数据；不要 force push；`main` 需
  保持干净且与 `origin/main` 同步；`experiment/*` 不合并。

## 8. 相关文件速查

| 文件 | 说明 |
| --- | --- |
| `CLAUDE.md` | 长期规则、阶段状态、架构约定、当前代码地图（已更新到第八阶段 / 0.8.0 / 292 测试） |
| `README.md` | 用户与开发者总览、命令、API、设计、路线图、测试、部署 |
| `PROGRESS.md` | 进度、用户反馈、待办、已知问题、本地产物清单（与本文互补，持续更新） |
| `docs/auto-masks.md` | 第八阶段设计与使用详述（启发式、模型路径、规则、指标、局限） |
| `docs/research/perceptual-soft-looks.md` | 第七阶段调研（柔化 / OKLab / 自然感） |
| `ai_photography/auto/planner.py` | 自动规划核心 |
| `ai_photography/masks/heuristic.py` | 启发式蒙版 |
| `ai_photography/masks/directory.py` | 外部模型 / 手工蒙版桥 |
| `examples/auto_mask_workflow.py` | 自动规划示例 / CLI 工作流 |
| `ai_photography/tests/test_auto_masks_stage8.py` | 23 个新测试 |
| `build/auto_stage8/` | 本地真实照片验证产物（不提交） |
| `build/console/cli_studio.py` | 本地命令行交互台（不提交） |

## 9. 交接检查清单

- [x] 全部 292 测试通过（含 23 个新测试）
- [x] `README.md` / `CLAUDE.md` / `docs/auto-masks.md` 更新（版本 0.8.0；测试 292）
- [x] 第八阶段实现 + 测试 + 文档 + 本文件 + `PROGRESS.md` 一次提交
- [x] 合入 `main`、推送 `origin/main` 与 `origin/feat/stage-8-auto-masks`
- [x] `main` 工作区干净；用户照片 / `build/` / 临时脚本未入库
- [x] 启发式 + 模型 / 外部蒙版两条路径均真实实现并有测试
- [x] 真实照片验证（黑白建筑 / 花照）与合成图验证；指标与局限已记录
- [x] 交接文档 / 进度文档写入仓库根目录，面向 Codex / Grok Bot
- [ ] 用户确认下一步：浏览器交互窗口 / `mono` 预设 / 自动方案偏好（**待用户**）
- [ ] 真实分割模型接入与更多场景验证（**待用户模型 / 数据**）
- [ ] Agent 自动蒙版工具（**下一步可选**）

> 若你是接手代理：先跑测试 → 读 `PROGRESS.md` 的"待办 / 待确认" → 向用户确认 P0
> 方向；不要擅自修改核心原则、添加生成式能力、训练模型或提交用户照片。
