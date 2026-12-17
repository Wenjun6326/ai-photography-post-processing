# AI Photography Post-Processing

> 真实照片，真实后期。

一个面向真实照片的非生成式、非破坏性 AI 摄影后期系统。它不是 AI 图片生成器：不做生成式重绘、不增删物体、不改变结构；原始图片始终只读，所有修改都是可撤销、可关闭、可重排的独立节点，并可通过蒙版限制作用范围。

当前版本：`0.3.0`（**第三阶段已完成**：基础图像分析、非生成式氛围与光照效果、算法 / 性能优化、未来模型训练的数据与接口预留）。

---

## 1. 当前阶段真正实现了什么

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| 图片读取 | 已实现 | 8 位 / 16 位 JPG、JPEG、PNG、TIFF、BMP、WebP；支持非 ASCII 路径；灰度扩展为 RGB；透明通道保留 |
| 图片保存 / 格式转换 | 已实现 | 8 位成片输出；格式由输出后缀决定；JPEG / WebP 质量参数；自动建父目录；临时文件 + 原子替换 |
| 基础调整 | 已实现 | 曝光、对比度、高光与阴影、白平衡（色温 / 色调）、饱和度、RGB + 通道曲线、HSL（全部颜色或 8 个色相范围） |
| 蒙版系统 | 已实现 | 矩形、线性渐变、径向渐变、多边形、画笔；高斯羽化；16 位 PNG / TIFF 保存；8 / 16 位图片加载 |
| 局部调整 | 已实现 | 调整或效果节点携带蒙版，逐像素按 `原值 × (1 - w) + 结果 × w` 混合；蒙版随节点保存、撤销、重做 |
| 图像分析（无大模型） | 已实现 | 亮度 / RGB 直方图、曝光分布、百分位、动态范围、通道裁切、亮度熵、RGB / 饱和度 / 冷暖 / 主色相、Laplacian 锐度、MAD 噪声估计 |
| 可插拔分析模型接口 | 预留接口 | `AnalysisProvider` 协议 + `ImageAnalyzer(providers=[...])` 适配；**不内置任何模型** |
| 氛围与光照效果 | 已实现（基础版） | 空气透视、薄雾、柔光辉光（可局部化）、黄金时刻；全部传统非生成式运算，支持蒙版 |
| 非破坏性流水线 | 已实现 | 原图只读；每次渲染从原图重算；节点可启停、修改参数、删除、重排；效果与蒙版一起进入历史 |
| 撤销 / 重做 / 恢复原图 | 已实现 | 不可变节点快照时间线（含蒙版）；撤销后新编辑丢弃重做分支 |
| 导出保护 | 已实现 | 禁止覆盖原始图片路径（`SourceOverwriteError`）；允许覆盖自己之前的导出 |
| 自动主体识别接口 | 仅预留接口 | `MaskSubject` + `MaskProvider` 协议与本仓库外的提供器适配；**没有内置任何分割 / 识别模型** |
| 未来模型训练预留 | 数据与接口已就绪，**不做训练** | 统一 `TrainingSample` 格式、`TrainingDataset` JSONL 记录器（原图 / 成片 / 节点 / 蒙版 / 分析快照 / 反馈）；`AnalysisProvider`、`MaskProvider`、`AdjustmentRecommender` 三类模型接口 |
| CLI / 示例 | 已实现 | `python main.py edit` / `demo` / `analyze`；三个阶段示例脚本；合成演示图由程序绘制，并非 AI 生成或真实照片 |
| 自动化测试 | 已实现 | **200 个** `unittest` 测试；无 pytest / 网络 / GPU 依赖 |
| 运行依赖 | 保持精简 | 仍只有 NumPy + `opencv-python-headless`，相较第二阶段**没有新增依赖** |

### 尚未实现（规划中，**没有**用空函数或假接口冒充）

- **模型训练本身**：没有训练循环、优化器、模型权重、预训练模型或推理引擎；当前只提供训练数据结构与模型接口预留；
- 自动人物 / 天空 / 建筑 / 植物 / 前景 / 背景 / 主体识别模型、语义分割、深度估计、光照分析模型（只预留 `MaskProvider` / `AnalysisProvider` / `AdjustmentRecommender` 接口）；
- 轮廓光、光束、物理体积雾模拟、天空替换、局部光斑绘制、基于真实深度图的空气透视等更高级光照效果；当前只有基础版的空气透视、薄雾、柔光辉光和黄金时刻；
- 完整的内容守卫（区域授权、结构变化检测、审计数据库）；
- SQLite 工程数据库、项目保存 / 加载（当前历史在内存中；训练数据以 JSONL + 文件目录记录；尚未做 SQLite 工程持久化）；
- AI Agent 工具调用、大语言模型接入、个人审美学习；
- EXIF / ICC / XMP 元数据保留、RAW 解码、16 位成片导出、完整色彩管理、GPU 加速。

> 当前没有创建 `agent/`、`protection/`、`storage/` 等空壳目录；`analysis/`、`effects/`、`training/` 只包含本 README 所述、经过测试的真实能力。

---

## 2. 验证环境

本次实际检查与运行的环境：

| 项目 | 版本 / 状态 |
| --- | --- |
| 操作系统 | Windows |
| Python | 3.13.3（`A:\py\python.exe`） |
| NumPy | 2.3.3 |
| OpenCV | `opencv-python-headless` 4.13.0.92 |
| Pillow | 12.1.1（环境中已安装，但代码与测试**不依赖** Pillow） |
| pytest | 未安装；测试使用标准库 `unittest`，安装 pytest 后也可直接收集 |
| 运行依赖 | 仅 `numpy`、`opencv-python-headless`（见 `requirements.txt`） |
| GPU / 专用硬件 | 不依赖，全部在普通 CPU 上运行 |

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
```

合成演示图可用 `python -m examples.generate_sample` 重建。

### 3.5 运行测试

```bash
python -m unittest discover -s ai_photography/tests -t . -v
```

本次验证结果：**200 个测试全部通过**。测试只依赖标准库 `unittest` 与运行依赖，不需要 pytest、网络或 GPU。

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

训练脚本可以读取 `samples.jsonl`，把原图 / 成片路径解析到数据集根目录，从 `nodes` 取得调整类型与参数（如曝光 EV、曲线控制点、效果强度）作为监督或条件，从 `masks` 取得分割 / 局部编辑监督，从 `feedback` 取得评分、标签、备注，从 `analysis` 取得原图统计与已接入模型的输出。**本仓库目前不包含读取后训练模型的代码。**

---

## 5. 项目结构

```text
.
├── ai_photography/
│   ├── __init__.py              # 公开 API 导出（版本 0.3.0）
│   ├── core/
│   │   ├── colorspace.py        # sRGB ↔ 线性光传递函数（含扩展高光）
│   │   ├── image.py             # ImageData、load_image、save_image、I/O 异常与覆盖保护
│   │   ├── pipeline.py          # AdjustmentNode（含可选 Mask）、Pipeline（执行 + 蒙版混合 + 最终裁剪）
│   │   ├── history.py           # History：不可变节点快照（含蒙版）的撤销 / 重做时间线
│   │   └── editor.py            # Editor：稳定编辑 API（节点 / 蒙版 / 重排 / 撤销重做 / 渲染导出）
│   ├── adjustments/
│   │   ├── base.py              # Adjustment 抽象、参数校验、注册表、序列化；available_effects()
│   │   ├── exposure.py          # Exposure、Contrast、HighlightsShadows
│   │   ├── color.py             # Saturation、WhiteBalance（色温 / 色调）
│   │   ├── curves.py            # CurvesAdjustment：PCHIP + 16385 点缓存 LUT；RGB / 通道曲线
│   │   └── hsl.py               # HSLAdjustment：OpenCV HLS 转换 + 8 个色相范围
│   ├── masks/
│   │   ├── base.py              # Mask 不可变权重蒙版与异常
│   │   ├── mask_manager.py      # MaskManager、BrushStroke：创建 / 加载 / 保存 / from_provider
│   │   └── providers.py         # MaskSubject、MaskProvider 协议（自动识别预留接口）
│   ├── analysis/
│   │   ├── histogram.py         # Histogram、亮度 / RGB 直方图（bincount 优化）
│   │   ├── providers.py         # AnalysisProvider 协议（分析模型预留接口）
│   │   └── image_analyzer.py    # ImageAnalyzer、ImageAnalysis、各类统计与质量指标
│   ├── effects/
│   │   ├── base.py              # VisualEffect、颜色校验、平滑阶跃
│   │   ├── atmosphere.py        # AerialPerspectiveEffect、MistEffect
│   │   └── lighting.py          # SoftGlowEffect、GoldenHourEffect、降采样高斯辉光
│   ├── training/
│   │   ├── schema.py            # TrainingSample / TrainingNode / Feedback 等统一数据格式
│   │   ├── dataset.py           # TrainingDataset：JSONL + 文件产物记录器
│   │   ├── interfaces.py        # AdjustmentRecommender 协议与 AdjustmentProposal（预留）
│   │   └── __init__.py
│   └── tests/                   # 200 个 unittest 测试
├── examples/
│   ├── basic_adjustments.py     # 第一阶段示例
│   ├── local_adjustments.py     # 第二阶段蒙版示例
│   ├── stage3_workflow.py       # 第三阶段：分析 + 氛围效果 + 可选训练样本记录
│   ├── generate_sample.py       # 程序绘制的合成风景演示图生成器
│   └── output/                  # 运行 demo 后生成的演示图片
├── main.py                      # CLI：edit / demo / analyze
├── requirements.txt
├── CLAUDE.md                    # 项目规则、阶段提交流程与阶段状态
├── README.md
└── .gitignore
```

各模块职责边界：

- **`core/image.py`**：只关心"文件 ↔ 只读浮点 sRGB 图像"，不含审美或调整逻辑。
- **`adjustments/`**：每个调整是冻结 dataclass，只把输入工作缓冲区映射为输出工作缓冲区，不读写文件、不感知编辑器。
- **`effects/`**：与调整共享同一套节点 / 注册 / 历史机制；`VisualEffect.category = "effect"`，只做传统非生成式像素变换。
- **`masks/`**：只负责蒙版数据结构、几何 / 手动蒙版生成、文件读写与外部提供器适配，不生成图像内容。
- **`analysis/`**：只读取 `ImageData` 并输出可序列化统计；不修改输入，不调用生成式模型。
- **`training/`**：把一次编辑会话记录为可复现数据样本；不执行训练，不修改原始图片，不应用生成式模型。
- **`core/pipeline.py`**：顺序执行节点、校验输出、按蒙版混合、最终裁剪；不保存历史。
- **`core/history.py`**：只管理快照时间线。
- **`core/editor.py`**：组合以上模块，对外提供稳定 API；每次渲染用当前节点快照重新创建 `Pipeline`。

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
        └── TrainingDataset.add_sample() → 新训练样本（复制原图 / 保存成片与蒙版 / 追加 JSONL）
```

- 调整 / 效果从不读写原图文件；原始像素始终只读且不会被原地修改。
- 分析器只读取图像，不修改像素，也不写文件。
- 训练样本记录器复制原图字节，不修改原图；蒙版另外保存为 16 位 PNG。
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

说明：

- 上述全部为非生成式逐像素运算：不改变物体身份、结构、形状、位置、纹理，不增删内容。
- 调整 / 效果顺序可能影响结果；`Editor.move_adjustment` 可调整顺序，关闭节点不丢失参数 / 蒙版。
- 效果类已注册到同一个操作表：`available_adjustments()` 返回全部 11 种（7 个调整 + 4 个效果），`available_effects()` 只返回 4 个效果类型名。
- 效果的更精细控制（如雾色、光辉半径、空气透视雾霾色）通过 Python API 设置；命令行只暴露常用强度参数。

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

自动主体识别接口（预留）：

```python
from ai_photography import MaskManager, MaskSubject

class MySkySegmenter:                      # 需要自行实现；仓库不包含此模型
    def predict(self, image, subject):     # image: ImageData, subject: MaskSubject
        ...                                # 运行本地算法 / 模型，返回同尺寸 Mask

mask = MaskManager.from_provider(photo, MySkySegmenter(), MaskSubject.SKY)
editor.add_adjustment(HSLAdjustment(saturation=0.1), mask=mask)
```

`MaskSubject` 预留：`person`、`sky`、`building`、`plant`、`foreground`、`background`、`subject`。`MaskProvider` 是 `typing.Protocol`；`MaskManager.from_provider` 校验返回类型与尺寸。**没有内置提供器，也没有任何分割 / 深度 / 主体检测模型。**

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
- 数据集目前以 JSONL + 文件目录保存，尚未接入 SQLite；未来第四阶段的工程数据库可直接复用这套字段。

模型接口预留（当前均无内置实现）：

| 接口 | 用途 | 位置 |
| --- | --- | --- |
| `AnalysisProvider` | 审美评分、场景 / 光照分类、曝光评估等分析模型 | `ai_photography.analysis.providers` |
| `MaskProvider` | 人物 / 天空 / 建筑 / 植物 / 前景 / 背景 / 主体蒙版模型 | `ai_photography.masks.providers` |
| `AdjustmentRecommender` | 输出 `AdjustmentProposal`（调整 / 效果 + 可选蒙版 + 置信度 + 理由）的参数建议模型 | `ai_photography.training.interfaces` |

`AdjustmentRecommender` 仅定义协议与 `AdjustmentProposal` 数据结构；**没有内置推荐模型、训练循环、自动应用逻辑**。未来 Agent 阶段可在应用建议前增加内容守卫与人工确认。

### 6.6 内容真实性保护（当前阶段做到了哪一步）

- ✅ 不调用任何生成式模型；没有重绘、扩图、物体增删、几何变形、内容感知填充、天空替换等工具。
- ✅ 公开的编辑操作只有明暗 / 色彩 / 曲线 / HSL 调整与四种传统氛围 / 光照效果；全部作用在原始像素上。蒙版只是权重；辉光来自图像自身亮部；薄雾是程序噪声权重与颜色叠加；空气透视是纵向代理混合。
- ✅ 原图对象只读；导出路径不能与原图相同（路径别名与已存在硬链接也受保护）。
- ✅ 操作历史记录动作、参数、顺序与蒙版；训练数据记录器只读原图、复制原图字节，不修改原图。
- ✅ 分析器与训练记录器显式校验输入 / 输出与 JSON 合法性；不静默吞掉提供器或数据错误。
- ⚠️ 尚未实现：基于用户授权的区域策略、结构变化检测、完整 `ContentGuard` 与审计数据库。相关能力计划在第四阶段实现，**当前没有假装已经存在**。

### 6.7 历史记录

- 历史是 `HistoryEntry(action, timestamp, nodes)` 时间线；`nodes` 是完整不可变节点快照（调整 / 效果、参数、enabled、可选蒙版）。
- 撤销 / 重做只移动索引；修改参数、启停、设置 / 替换 / 移除蒙版、重排后都从原图重新渲染，结果可复现。
- 撤销后做新编辑会删除重做分支。
- 历史只保存在当前 `Editor` 内存中；SQLite 工程持久化属于后续阶段。训练数据集记录的是**记录时刻**的编辑状态，不会随后续撤销改变（已成片、已保存的样本不受影响）。

### 6.8 图像 I/O 细节与当前限制

- 读取：OpenCV 解码，转为 float32 sRGB；OpenCV 默认按 JPEG EXIF 方向调整像素方向（开发中实测过 orientation=6 的 JPEG），但**导出不保留 EXIF / ICC / XMP 元数据**。
- 色彩：仅支持 sRGB 编码与 Rec.709 亮度权重，不做 ICC 色彩管理；广色域照片按 sRGB 数值处理。
- 位深：可读取 8 / 16 位；内部 float32；成片导出固定 8 位；蒙版保存 16 位灰度。训练样本的原图在可复制时保留原始文件，成片为 8 位 PNG。
- 格式：成片支持 JPG/JPEG、PNG、TIFF、BMP、WebP；不解析 RAW、HEIF/AVIF、GIF；多页 TIFF 不逐页处理。
- 编辑器和数据集记录器不是线程安全的，也未做多进程写入协调。
- 高光余量只在单次渲染内部保留，最终裁剪并量化为 8 位；当前不是 HDR / RAW 工作流。
- 分析中的锐度 / 噪声是启发式指标，受分辨率、内容、压缩影响，不应当作绝对质量结论；冷暖 / 主色相 / 饱和度也只是统计描述。
- 训练数据仅提供记录与接口，不包含训练算法、标签质量审核或数据清洗工具。

### 6.9 算法与性能优化

第三阶段基础功能跑通后做了一轮针对性优化（保持公开 API 与视觉语义不变，全部测试通过）：

1. **直方图 / 分析**：用整数分箱 + `np.bincount` 替代 `np.histogram`；色相直方图同理；通道裁切占比用显式布尔或 + `count_nonzero`；分析数据结构不变。
2. **HSL**：RGB ↔ HLS 改用 OpenCV 向量化转换（输出与优化前最大差异约 3e-7）；权重计算仍用 NumPy。
3. **曲线**：PCHIP 结果缓存为 16385 点查找表，应用时用向量化索引查表，替代逐像素 `np.interp`；高光余量平移逻辑保持不变。
4. **大半径辉光**：`SoftGlowEffect` 的大 sigma 先用面积插值降采样、在低分辨率做高斯模糊、再线性插值放大；半径 0.03 的常规 sigma 直接使用 OpenCV 可分离高斯模糊。
5. **薄雾**：低分辨率随机噪声源按（宽高比, seed）通过 `lru_cache` 缓存，再插值到原图尺寸；渲染重复调用时无需重新生成随机场。
6. **模型 / 数据接口**：分析器与训练记录器只做轻量 JSON 规范化与文件哈希，不引入模型运行时依赖。

参考测量（同机、1200×800 合成演示图、重复测量取最短时间；不同硬件会不同，测试中**不做时间断言**）：

| 操作 | 优化前参考 | 优化后参考 | 说明 |
| --- | --- | --- | --- |
| 分析（含直方图 + 统计） | 约 247 ms | 约 112 ms | `bincount` 直方图与向量化统计 |
| HSL 全局饱和度 + 明度 | 约 232 ms | 约 53 ms | OpenCV HLS 转换 |
| 曲线（主曲线 + R 通道） | 约 307 ms | 约 42 ms | 16385 点缓存 LUT |
| 7 节点完整渲染（基础 + 第二阶段） | 约 992 ms | 约 613 ms | 上述优化叠加 |
| 大半径柔光辉光（σ≈200 px） | 约 5182 ms（全分辨率高斯基准） | 约 46 ms | 降采样模糊 |
| 黄金时刻 `GoldenHourEffect(0.3)` | — | 约 244 ms | 含线性光转换，仍是较重的单效果，后续可继续优化 |

> 优化前数字来自优化前同一台机器、同一张合成图的基准记录；仅用于展示相对改善，不是性能保证。

---

## 7. 扩展点与后续路线图

### 7.1 代码级扩展点（已存在）

1. **新增一个全局调整或效果**
   - 在 `ai_photography/adjustments/` 或 `ai_photography/effects/` 新建模块；
   - 定义冻结 dataclass，继承 `Adjustment`（普通调整）或 `VisualEffect`（`category="effect"`）；
   - 声明 `type_name`、`display_name`、`effect_family`，实现不修改输入的 `apply(pixels)`；
   - 用 `@register_adjustment` 注册，并在对应包的 `__init__.py` 中导入，同时在根 `__init__.py` 导出；
   - 不需要修改 `Pipeline`、`History` 或 `Editor`，自动获得蒙版、局部化、撤销 / 重做、序列化和训练样本支持。

2. **接入未来训练好的分析模型**
   - 实现 `AnalysisProvider`（`name` + `analyze(image) -> Mapping`），通过 `ImageAnalyzer(providers=[...])` 使用；
   - 如需把模型输出写进训练数据，把带提供器的分析器传给 `TrainingDataset(root, analyzer=...)`，或显式传入 `analysis=report`。

3. **接入未来训练好的蒙版 / 分割模型**
   - 实现 `MaskProvider.predict(image, subject) -> Mask`；通过 `MaskManager.from_provider` 获得蒙版；
   - 分割结果仅作为蒙版权重，原图内容不被模型改写。

4. **接入未来训练好的参数建议模型**
   - 实现 `AdjustmentRecommender.recommend(image, analysis=None) -> Sequence[AdjustmentProposal]`；
   - 建议只包含 `Adjustment / VisualEffect` 与可选蒙版；未来由 Agent 层在内容守卫和用户授权下应用到 `Editor`。

5. **训练数据**
   - `TrainingDataset` 的 JSONL 与文件目录可直接供训练脚本读取；`TrainingSample.to_dict / from_dict` 提供稳定的 `schema_version="1.0"`；
   - 第四阶段计划接入 SQLite 工程库，并保留 JSONL / 目录导出。

### 7.2 路线图（尚未实现）

| 阶段 | 状态 | 计划内容 |
| --- | --- | --- |
| 第一阶段 | ✅ 已完成 | 图像 I/O、曝光 / 对比度 / 饱和度、非破坏性流水线、历史、导出、CLI、示例、测试 |
| 第二阶段 | ✅ 已完成 | 蒙版系统、局部调整、白平衡 / 高光阴影 / 曲线 / HSL、`MaskProvider` 预留接口 |
| 第三阶段 | ✅ 已完成 | 基础图像分析、`AnalysisProvider`、非生成式氛围 / 光照效果、统一训练样本与 JSONL 数据集、算法 / 性能优化 |
| 第四阶段 | 计划中 | `ContentGuard` 权限与审计、SQLite 工程数据库、项目保存 / 加载、数据集管理，以及基于 `TrainingDataset` 的训练脚本准备（仍不一定在本仓库内训练） |
| 第五阶段 | 计划中 | AI 工具调用接口、Agent 后期编排、个人审美学习、可选语义分析模型接入（只分析与建议，不生成重绘） |
| 后续优化 | 计划中 | 继续优化黄金时刻等较重的效果、更多基础氛围效果（轮廓光 / 光束 / 物理体积雾等）、更精细的局部色调映射与色彩管理 |

> 第四阶段及以后的内容当前均未实现，没有对应的公开 API 或占位模块。训练数据虽然已能记录，但**模型训练本身仍是后续工作**。

---

## 8. 测试覆盖

当前测试位于 `ai_photography/tests/`，共 **200 个**：

- `test_colorspace.py`：sRGB 传递函数、扩展高光、往返精度；
- `test_image_io.py`：`ImageData` 不可变性、8/16 位读取、PNG 往返、格式转换、灰度、透明通道、异常路径、禁止覆盖原图；
- `test_adjustments.py`：基础调整、参数范围、注册表、序列化、不变性、曝光线性光往返；
- `test_adjustments_stage2.py`：白平衡、高光与阴影、曲线、HSL 的公式、校验、选择性、扩展高光、JSON 往返；
- `test_analysis.py`：直方图、影调 / 色彩 / 质量统计、边界图像、严格 JSON、分析提供器成功与失败路径；
- `test_effects.py`：空气透视、薄雾、柔光辉光、黄金时刻的公式 / 确定性 / 参数校验 / 蒙版与历史集成 / 降采样路径；
- `test_training_dataset.py`：统一格式校验与往返、JSONL 数据集记录、产物哈希与蒙版去重、重复 id / 非法输入、坏索引行、模型接口预留；
- `test_pipeline.py`、`test_history.py`、`test_editor.py`：节点顺序 / 启停 / 裁剪、历史、编辑器操作与导出保护；
- `test_masks.py`、`test_local_editing.py`：蒙版创建 / I/O / 提供器适配、局部渲染与蒙版生命周期；
- `test_cli.py`：`edit`（基础 + 第二阶段 + 第三阶段效果）、`demo`、`analyze`（文本 / JSON / 错误）、曲线解析、各阶段示例脚本、训练样本记录。

运行：

```bash
python -m unittest discover -s ai_photography/tests -t . -v
```
