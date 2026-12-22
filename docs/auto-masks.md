# 第八阶段：自动蒙版与局部规划（启发式 + 模型 / 外部蒙版）

> 回答的问题：**算法能不能根据照片，自主使用蒙版？**
>
> 可以做到"程序自动看图 → 选择区域与局部效果 → 预览 / 审计 → 应用"，但仍然遵守
> **真实照片、真实后期**：蒙版只决定**已有非生成式效果作用在哪些已有像素上**，
> 不替换天空、不生成或删除物体、不重绘。自动规划是确定性的工程规则，不是 LLM
> 自主 Agent，也不是训练出来的审美模型。

## 1. 两条蒙版路径（用户要求"两者都做"）

| 路径 | 实现 | 适用 | 需要模型 / 权重 |
| --- | --- | --- | --- |
| **无模型启发式** | `HeuristicMaskProvider`（`ai_photography/masks/heuristic.py`） | 彩色照片的天空 / 植被、所有照片的暗部前景；黑白照片只用暗部前景 | 否，仅 NumPy + OpenCV |
| **模型 / 外部蒙版** | `MaskProvider` 协议 + `DirectoryMaskProvider`（`ai_photography/masks/directory.py`） | 任意语义类别；黑白建筑、人物、精确天空 / 植被 | 用户自行训练 / 提供；仓库不内置权重、不执行模型 |

两条路径都只产出**蒙版权重**（与原图等宽高的 `Mask`，float32 [0, 1]）。
`AutoMaskPlanner` 优先使用提供的 `MaskProvider`；缺类别 / 失败时可按配置回退到启发式
（建筑没有启发式，不会猜测）；黑白图像不调用颜色启发式，保持黑白。

```text
照片 ImageData（只读）
   │
   ├─ 单色判定（OKLab 平均彩度 < 0.022）
   │
   ├─ 蒙版来源：用户 MaskProvider / DirectoryMaskProvider（优先）
   │             └─ 缺失或失败 → HeuristicMaskProvider（按开关）
   │
   ├─ 区域：sky / plant / foreground / building
   │     └─ 覆盖率阈值过滤（过小 / 过大都不套蒙版）→ AutoMaskRegion
   │
   ├─ AutoMaskPlanner.plan()：全局柔和基底 + 只作用于对应区域的局部节点
   │     └─ AutoEditPlan（可 describe / to_dict / 保存蒙版 / 预览）
   │
   └─ apply_auto_plan(editor, plan)
         ├─ 内容守卫预检（任一节点被拒 → 整体失败，不留下部分节点 / 审计）
         └─ 逐节点 Editor.add_adjustment(..., mask=...) → 历史 / 审计 / 工程 / 训练样本
```

## 2. 无模型启发式细节

实现位于 `ai_photography/masks/heuristic.py`，输出与输入原图等尺寸的权重图；先缩到
长边 ≤ 720 计算，再双线性放大并柔化（默认，`max_side` 可调）。

### 2.1 单色判定

抽样计算 OKLab 平均彩度；`< 0.022` 视为黑白 / 近黑白。黑白图像：

- 不做天空 / 植被的**颜色**处理（`HeuristicMaskProvider` 返回全零；自动规划直接跳过）；
- 仍用亮度暗部蒙版做前景局部托举；
- 自动规划用**中性黑白基底**（`saturation(-1)` 中和轻微色偏 + 胶片柔调 + 极轻柔光），
  不自动上色；
- 即使传入模型蒙版，默认也不会对黑白图像套 `sky_tone` / `foliage`，避免"自主上色"。

### 2.2 天空 `SKY`（彩色）

- HLS 蓝 / 青色带：Hue 195°–325°，S ≥ 0.28，L ≥ 0.18；
- 明亮低饱和：L ≥ 0.38 且 S ≤ 0.38（云 / 亮雾 / 暖色天际）；
- 只保留**从画面顶部连通**的候选区域，形态学闭 / 开运算清理；
- 保守纵向渐隐：0.28 以上权重 1，0.40 以下为 0（`_SKY_HORIZON_START=0.28`、
  `_SKY_HORIZON_SPAN=0.12`）——**只把画面上部当作可靠天空**，避免把远处亮山脊 /
  亮建筑当天空；代价是天空占画面很大时下部天空不会被调色；
- 启发式覆盖率的默认接受区间：**4%–80%**；超出就跳过，宁可不套。

**已知局限（真实实测）**：合成风景 `examples/output/demo_synthetic_source.jpg` 的
天空蒙版覆盖 27.7%；远处亮山脊的上缘仍被并入天空（蒙版预览里可见红色覆盖到山脊
顶部），因为启发式只靠颜色 / 亮度 / 位置，不能理解"山"；应用 `sky_tone` 后山脊被
轻微加深，视觉上不突兀，但语义不严格。精细场景请用分割模型 / 外部蒙版。

### 2.3 植被 `PLANT`（彩色）

- 与 `FoliageEffect` 相同色相带：中心 100°，35° 内全权重，70° 外为 0；
- 饱和度门限（S ≥ 0.06 渐入）、亮度门限（L ≥ 0.03 渐入）；
- 形态学清理 + 过滤面积 < 0.2% 的零散连通域；
- 默认接受覆盖率 **2%–70%**；黑白图像不计算（返回全零）。

### 2.4 前景 / 暗部 `FOREGROUND`（所有照片）

- 按亮度第 35 百分位自适应阈值，限制在 [0.05, 0.28]，smoothstep 软权重 + 高斯羽化；
- 不依赖颜色，黑白照片可用；
- 它表示**暗部 / 前景候选**，不是语义前景分割：深色背景、阴影、深色物体都会被
  包含；亮色前景不会被包含；
- 默认接受覆盖率 **3%–85%**。

> 在用户黑白建筑照上，暗部启发式把**左侧暗墙 + 底部暗区**（40.4%）与亮建筑
> 分开：蒙版预览中亮建筑、窗框、百叶几乎完全不被覆盖；因此局部托举只作用在前景，
> 建筑不会被一起提亮。

### 2.5 建筑 `BUILDING`（仅模型 / 外部蒙版）

启发式**不支持**建筑语义识别，不会猜。没有 `MaskProvider` / 外部蒙版时，自动规划
在跳过原因中明确写"建筑：未提供分割模型 / 外部蒙版；启发式不支持建筑语义识别"。
接入模型 / 外部蒙版后，建筑蒙版用于**轻微收高光**（`HighlightsShadowsAdjustment`
的 `highlights < 0`，默认 `-0.28 × strength`），保护窗框 / 墙面层次。

## 3. 自动规划规则

`AutoMaskPlanner.plan(image, strength=1.0)`，`strength ∈ [0, 1.5]`；0 表示只检测、
不添加节点。所有操作仍是已登记的非生成式调整 / 效果。

### 3.1 全局基底

| 图像 | 基底节点（先应用） | 参数 |
| --- | --- | --- |
| 彩色 | 复用 `natural` 预设：`filmic_tone` → `vibrance` → `soft_glow` | `natural` 按自然预设 × strength（见 `looks/presets.py`） |
| 黑白 | `saturation(-1)` → `filmic_tone` → `soft_glow` | 中和色偏；`filmic` strength `0.85×`、black_lift 0.020、shadow_lift 0.16、rolloff 0.44、contrast 0.08、highlight_desaturation 0；glow `0.03×` |

规划前会在长边 ≤ 256 的 **16-bit 量化代理**上读取 P05 / P50 / P95、死黑比例、高光裁切和平均 OKLab 彩度。若照片已满足：P05 ≥ 0.08、P95 ≤ 0.90、死黑 < 0.5%、裁切 < 0.2%、平均亮度 0.32–0.58、彩度 0.045–0.14、对比 0.28–0.62，则判定为已较好，降低基底 / 局部力度并跳过柔光，避免把好照片修灰、修雾。欠曝、死黑、高光裁切或寡淡的照片保持原来的修复力度。分析结果写入 `AutoEditPlan.adapt` 与 `to_dict()["adapt"]`。

### 3.2 局部蒙版节点（仅对通过覆盖率阈值的区域）

| 区域 | 节点 | 默认强度（× strength） | 作用 |
| --- | --- | --- | --- |
| `foreground` | `highlights_shadows` | `shadows = +0.24` | 只局部托举前景 / 暗部；不额外提亮其他区域 |
| `building`（仅模型） | `highlights_shadows` | `highlights = -0.28` | 轻微收建筑高光，保护层次 |
| `sky`（仅彩色） | `sky_tone` | `strength = 0.55`，deepen 0.42、blue_depth 0.52、horizon_warmth 0.28、horizon 0.58 | 只对检测天空做柔和色调，不替换云层 |
| `plant`（仅彩色） | `foliage` | `strength = 0.38`，lushness 0.55、deepen 0.22 | 只对检测植被做选择性绿色增强 |

应用顺序：全局基底 → 前景托举 → 建筑保护 → 天空色调 → 植被增强。

设计取舍：

- 基底本身已经消除死黑 / 硬高光；局部托举只加**温和**的一档（`+0.24` 阴影权重，
  线性光最多约 +0.053），避免把暗部整体抬成灰雾（早期试验 `+0.48` 会把黑白建筑
  P05 从 0.008 抬到 0.128，过大）；
- 黑白自动方案先 `saturation(-1)` 中和轻微色偏：这是"保持纯黑白"的有意选择；
  若想保留原片旧色调，可手动改用 `mono` 配方（见 `build/console/cli_studio.py`）
  或自定义节点，不强制自动方案；
- 建筑不猜：没有模型就跳过，不用"亮区域"冒充建筑；
- 没有可靠区域就不套蒙版：覆盖率过低（太小 / 噪声）或过高（定位太宽泛）都跳过，
  并在 `plan.skipped` 说明原因。

## 4. 模型 / 外部蒙版路径

### 4.1 用已训练的模型（Jetson / 本地推理）

用户自行训练 / 运行分割模型（如天空、植被、建筑、前景），在 Python 中实现
`MaskProvider`：

```python
from ai_photography import (
    AutoMaskPlanner, Editor, Mask, MaskError, MaskSubject,
    apply_auto_plan, load_image,
)

class MySegmenter:
    name = "my-jetson-segmenter"

    def predict(self, image, subject: MaskSubject) -> Mask:
        # 运行本地模型（不要生成 / 修改图像内容），返回与原图等宽高的权重 [0,1]。
        if subject not in {MaskSubject.SKY, MaskSubject.PLANT,
                           MaskSubject.FOREGROUND, MaskSubject.BUILDING}:
            raise MaskError(f"暂不支持 {subject.name}")
        weights = run_my_model(image.pixels, subject)  # 你的推理代码
        return Mask(weights.astype("float32"), name=f"model_{subject.name.lower()}")

photo = load_image("photo.jpg")
plan = AutoMaskPlanner(provider=MySegmenter()).plan(photo)
print("\n".join(plan.describe_lines()))          # 先预览检测 / 节点 / 跳过原因
editor = Editor(photo)
apply_auto_plan(editor, plan)
editor.export("out.jpg")
```

约定：

- `predict` 只返回蒙版权重，不得改写原图 / 生成内容；失败抛 `MaskError`；
- 尺寸不匹配会被 `MaskManager.from_provider` 拒绝；自动规划会记录失败原因并按
  `fallback_to_heuristic` 决定是否回退（天空 / 植被 / 前景）；建筑无启发式；
- 模型选择 / 训练 / 权重管理不在本仓库；Jetson 上训练完成后只需实现这个接口，
  自动规划、审计、训练样本、CLI / 交互台无需改动；
- 黑白建筑：模型可提供 `FOREGROUND` 与 `BUILDING`，自动规划会跳过颜色主体，
  只做前景托举 + 建筑高光保护 + 中性黑白基底。

### 4.2 外部蒙版目录（无需写 Python，推荐先用这个对接模型）

`DirectoryMaskProvider` 读取一个目录里的蒙版文件：

```text
masks/
  sky.png          # 16 位 PNG / TIFF 最佳；灰度图按亮度作为权重
  plant.png
  foreground.png
  building.png
  person.png       # 可选；当前自动规划只使用 sky / plant / foreground / building
  background.png
  subject.png
```

```bash
python main.py auto 输入照片.jpg 成片.jpg --provider-dir build/model_masks
```

- 默认文件名固定（`sky` / `plant` / `foreground` / `building` / `person` /
  `background` / `subject`），自动尝试 `.png .tif .tiff .webp .jpg .jpeg .bmp`；
  也可用 `DirectoryMaskProvider(dir, files={MaskSubject.SKY: "my_sky.png"})` 覆盖；
- 蒙版尺寸必须与原图一致（否则 `MaskDimensionError`）；缺失类别按回退开关处理；
- **`--mask-dir` 保存的 16 位 PNG 可直接作为 `--provider-dir` 复用 / 替换**，
  便于"先跑启发式 → 人工修正 / 模型补建筑 → 再自动规划"。

示例：先让启发式生成天空 / 植被 / 前景蒙版并导出；再用模型给 `building.png`（以及
更精确的天空 / 前景）替换，然后：

```bash
python main.py auto 输入照片.jpg --dry-run --mask-dir build/masks_auto
# 此时把模型输出的 building.png 放进 build/masks_auto，或人工修正其他蒙版
python main.py auto 输入照片.jpg 成片.jpg --provider-dir build/masks_auto
```

### 4.3 回退行为

| 情况 | 默认（`fallback_to_heuristic=True`） | `--no-heuristic-fallback` |
| --- | --- | --- |
| 模型 / 目录缺少 `sky` / `plant` / `foreground` | 回退启发式；`region.note` 记录回退原因 | 跳过该类别 |
| 缺少 `building` | 跳过（无启发式） | 跳过 |
| 提供器抛错 / 蒙版尺寸错 | 每一类分别回退；不中断整个计划 | 跳过对应类别 |
| 黑白图像 | 不调用天空 / 植被（无论模型是否提供） | 同左 |

不中断整个计划是有意的：单个类别失败不应让整张照片无法自动处理；所有跳过 /
回退原因都会进入 `plan.skipped` / `region.note` / `plan.to_dict()`，便于审计与调试。

## 5. 预览、审计与安全

- **预览**：`plan.describe_lines()`（中文）/ `plan.to_dict()`（严格 JSON，不含原始
  数组）；`--dry-run` 不写成品、不向 Editor 写入节点；`--mask-dir` 保存 16 位 PNG；
  交互台选 `3) 自动蒙版方案` 会先展示检测结果并保存蒙版，再询问是否导出。
- **守卫预检**：`apply_auto_plan` 先对全部操作调用 `editor.guard.evaluate`，任一被拒
  则整体抛 `ContentPolicyError`，不留下部分节点 / 审计；通过后逐节点走
  `Editor.add_adjustment(..., mask=...)`。
- **历史 / 撤销 / 重做**：每个节点独立；蒙版随节点保存；撤销重做、启停、改参、
  删除、重排均保留 / 恢复蒙版；蒙版在审计中记为 `scope=mask` 摘要。
- **工程 / 训练样本**：自动计划就是普通 Editor 节点；`ProjectManager` 与
  `TrainingDataset` 自动记录蒙版（`sample.masks` / `masks/` 产物）。
- **非生成式**：节点类型仅限 `filmic_tone` / `vibrance` / `soft_glow` /
  `highlights_shadows` / `sky_tone` / `foliage` / `saturation`；没有新模型、
  没有内容生成、没有图像写入；原图只读。
- **不做自动审美**：规划规则不评估"好不好看"，也不学习用户偏好；它只是把已知
  非生成式局部效果保守地限制在检测到的区域上，用户可预览、改参、关闭或替换蒙版。

## 6. 验证结果

### 6.1 用户黑白建筑照（真实照片，仅本地 `build/`，不提交）

`IMG_20261030_150643_677.jpg`（1773×2364，黑白，原图 32.35% 像素亮度 < 0.02）：

| 指标 | 原图 | 自动蒙版方案 | 上一版全局黑白柔调（对照） |
| --- | --- | --- | --- |
| 平均亮度 | 0.1815 | **0.2271** | 0.2416 |
| 暗部 P05 | 0.0084 | **0.0784** | 0.0431 |
| 死黑（< 0.02） | 32.35% | **0%** | 0% |
| 亮部 P95 | 0.4947 | **0.5255** | 0.5765 |
| 最大亮度 | 0.879 | 0.882（未裁切） | 0.902 |
| 平均 OKLab 彩度 | 0.0054（轻微冷偏） | **0.0000（纯黑白）** | 0.0000 |

- 自动检测：`foreground` 覆盖 **40.4%**（`heuristic:dark-region`）；天空 / 植被因
  黑白被跳过；建筑因无模型被跳过（不猜测）；
- 4 个节点：黑白中和 → 胶片柔调 → 柔光辉光 → **局部托举前景 / 暗部（带蒙版）**；
- 与全局柔调相比：前景 P05 更高（0.078 vs 0.043，暗部开得更多），建筑 P95 更低
  （0.526 vs 0.577，没有被一起推亮）——证明蒙版确实在做**局部**而非全局提亮；
- 蒙版预览：亮建筑、窗框、百叶基本不被覆盖；左侧暗墙 / 底部暗区被覆盖；
- 用户原图未修改；输出与附件的叠图在本地 `build/auto_stage8/`；不提交用户照片。

### 6.2 合成彩色风景（程序绘制，非真实照片）

`examples/output/demo_synthetic_source.jpg`（1200×800）：

- 检测：天空 27.7%（`heuristic:sky-color`）、植被 5.8%（`heuristic:foliage-hue`）、
  前景暗部 19.1%（`heuristic:dark-region`）；建筑跳过；
- 6 个节点（3 个带蒙版）：`filmic_tone → vibrance → soft_glow → 局部前景托举 →
  局部天空色调 → 局部植被增强`；
- 前后：平均亮度 0.3037 → 0.3257；P05 0.1124 → 0.1758；高光裁切 0.26% → 0.21%；
  平均 OKLab 彩度 0.0454 → 0.0538；最大亮度 0.9853 → 0.9517；
- 天空蒙版包含远处亮山脊上缘（见 2.2 的已知局限）；蒙版预览与结果见
  [docs/images/auto_masks_demo.jpg](images/auto_masks_demo.jpg)。

### 6.3 花照（真实照片，仅本地 `build/`，不提交）

- 检测：植被 26.3%、前景暗部 28.9%；天空 0% 被阈值过滤；建筑跳过；
- 5 个节点（2 个带蒙版）；死黑 6.98% → 0%；平均亮度 0.3216 → 0.3636；
  P05 0.0101 → 0.0793；平均彩度 0.1111 → 0.1168；最大亮度 0.8319 → 0.8735；
- 对比：自动版背景绿植略更鲜活、暗部打开，但没有整体加灰；见本地
  `build/auto_stage8/flower_auto_compare.jpg`。

### 6.4 黑白合成测试（提交仓库，可复现）

`docs/images/auto_masks_bw_demo.jpg`：合成黑白建筑（非真实照片）展示暗部前景蒙版
只托举暗墙 / 底部、亮建筑不被覆盖，且不做任何彩色处理。

## 7. 已知局限与风险

1. **启发式不是语义分割**：天空靠颜色 / 亮度 / 位置与顶部连通，亮山脊 / 亮建筑
   可能被并入，天空占画面很大时下部天空会漏掉；植被靠色相，绿色墙面 / 绿色衣物
   可能被当作植被；暗部前景只是亮度低分位，深色背景 / 深色物体也会被包含；
   建筑 / 人物 / 背景 / 主体没有启发式；
2. **阈值与强度是手工规则**：在用户花照、黑白建筑照与合成风景上人工调参；未做
   跨设备 / 跨人群 / 心理物理验证，不保证所有照片都好看；不同照片可能需要关闭 /
   调低某项局部效果或换模型蒙版；
3. **模型路径未内置真实模型**：仓库只提供协议、目录提供器与测试用 stub；真实
   分割模型的精度、推理速度、显存 / 内存取决于用户在 Jetson 等设备上的实现；
   模型接口不校验模型本身的语义正确性（只校验尺寸、异常与类型）；
4. **"自主"的边界**：自动规划是确定性规则（蒙版 → 固定局部方案 + 全局基底），
   不是 LLM 自主 Agent，不会自动选风格 / 调参 / 审美评分；`AgentToolbox` 尚未
   新增自动蒙版工具（如需 LLM 调用，下一步可加 `preview_auto_plan` /
   `apply_auto_plan` 工具）；
5. **黑白自动中和**：自动方案会对黑白照片做 `saturation(-1)` 以清除轻微色偏；
   原片若有意图性的暖 / 冷色调，会被中性化；可手动关闭 / 采用自定义 `mono` 配方；
6. **没有通用语义理解 / 内容编辑**：蒙版只限制已有非生成式效果范围；仍不支持
   天空替换、去物体、内容感知填充、生成式重绘；这些需要用户明确批准并修改核心
   原则、守卫与审计；
7. **蒙版精度与边缘**：启发式在低分辨率（长边 ≤ 720）生成后放大并羽化，边缘不是
   像素级抠图；深色建筑边缘 / 细枝叶可能软 / 漏；对精确边缘请用模型蒙版或手工
   蒙版；
8. **性能**：启发式在长边 ≤ 720 的小图上计算，通常明显快于渲染，但**尚未做系统
   基准**；实际耗时主要是 CPU 渲染（例如 `build/flower` 4.2MP 自动方案约 5 秒、
   黑白建筑 4.2MP 约 4 秒，均含读写）；未针对 Jetson 做基准；
9. **自动规划尚未接入 Agent 工具 / 浏览器窗口**：当前入口为 `AutoMaskPlanner` /
   `auto_plan`、`main.py auto`、`examples/auto_mask_workflow.py` 与本地命令行
   交互台（`build/console/cli_studio.py`，未入库）；交互窗口仍是后续工作；
10. **训练数据**：自动方案可作为训练样本记录（含蒙版），但训练本身仍由用户实施；
   自动蒙版不是"ground truth"，用于训练前建议人工审阅。

## 8. 复现与文件位置

```bash
# 自动蒙版导出 + 保存蒙版 + 记录训练样本（合成风景可直接运行）
python main.py auto examples/output/demo_synthetic_source.jpg build/auto_demo.jpg \
    --mask-dir build/auto_demo_masks \
    --dataset-dir build/auto_training --rating 4 --tags auto-mask,sky --split train

# 仅预览（不写成品）；可同时保存蒙版
python main.py auto examples/output/demo_synthetic_source.jpg --dry-run \
    --mask-dir build/auto_demo_masks

# 复用刚保存的蒙版（provider:directory）；缺建筑蒙版则不猜
python main.py auto examples/output/demo_synthetic_source.jpg --dry-run \
    --provider-dir build/auto_demo_masks

# 真实照片（本地；路径按需替换）
python main.py auto build/architecture/IMG_20261030_150643_677.jpg build/auto_arch.jpg
python main.py auto build/flower/DSC09080.webp build/auto_flower.jpg
```

| 文件 | 作用 |
| --- | --- |
| `ai_photography/masks/heuristic.py` | 单色判定、启发式天空 / 植被 / 前景蒙版、`HeuristicMaskProvider` |
| `ai_photography/masks/directory.py` | `DirectoryMaskProvider`：读取外部模型 / 手工蒙版 |
| `ai_photography/auto/planner.py` | `AutoMaskPlanner`、`AutoEditPlan`、`AutoMaskRegion`、`AutoPlanStep`、`auto_plan`、`apply_auto_plan` |
| `examples/auto_mask_workflow.py` | 自动规划完整工作流（导出 / dry-run / 蒙版 / 外部蒙版 / 训练样本） |
| `main.py auto` | CLI 入口 |
| `ai_photography/tests/test_auto_masks_stage8.py` | 23 个测试：启发式、规划、provider、目录、守卫、审计、训练、CLI |
| `docs/images/auto_masks_demo.jpg` | 合成彩色风景自动蒙版对照（可提交） |
| `docs/images/auto_masks_bw_demo.jpg` | 合成黑白建筑自动蒙版对照（可提交） |
| `build/auto_stage8/` | 本地真实照片自动蒙版结果、对照与工程 / 训练样本（不提交） |
| `HANDOFF.md` / `PROGRESS.md` | 交接文档与进度文档（供 Codex / Grok Bot 接手） |

## 9. 下一步建议（优先级）

1. **接入真实分割模型**：用户训练天空 / 植被 / 建筑 / 前景分割器，实现
   `MaskProvider` 或输出到 `--provider-dir`；用真实照片评估蒙版 IoU / 边缘质量；
2. **Agent 工具**：`preview_auto_plan`（只读，返回 `plan.to_dict()` / 蒙版摘要）与
   `apply_auto_plan`（编辑，走确认门控）；让未来 LLM 能"先看计划再应用"；
3. **交互窗口**：把 `auto` 方案接入浏览器交互调色台（当前只有本地命令行交互台），
   支持蒙版叠加预览、人工涂抹修正、逐项开关；
4. **蒙版修正**：允许在自动蒙版基础上叠加 / 减去手动蒙版（多边形 / 画笔），
   或调阈值；保持节点与审计可追溯；
5. **更多类别与场景**：人物肤色保护、建筑 / 夜景 / 雪景 / 霓虹专项评估；
6. **评估**：在更多真实照片上做人工 A/B 与蒙版准确率统计，避免只凭少数样本调参；
   记录失败案例（误检 / 漏检）到 `PROGRESS.md`。
