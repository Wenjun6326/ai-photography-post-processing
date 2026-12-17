# AI Photography Post-Processing

> 真实照片，真实后期。

一个面向真实照片的非生成式、非破坏性 AI 摄影后期系统。它不是 AI 图片生成器：不做生成式重绘、不增删物体、不改变结构；原始图片始终只读，所有修改都是可撤销、可关闭、可重排的独立调整节点，并且可以通过蒙版限制作用范围。

当前版本：`0.2.0`（**第二阶段已完成**：蒙版系统、局部调整、白平衡 / 高光阴影 / 曲线 / HSL）。

---

## 1. 当前阶段真正实现了什么

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| 图片读取 | 已实现 | 8 位 / 16 位 JPG、JPEG、PNG、TIFF、BMP、WebP；支持非 ASCII 路径；灰度扩展为 RGB；透明通道单独保留 |
| 图片保存 / 格式转换 | 已实现 | 8 位输出，格式由输出后缀决定；JPEG / WebP 支持质量参数；自动创建父目录；临时文件 + 原子替换写入 |
| 分辨率与基础信息 | 已实现 | `width`、`height`、`has_alpha`、来源路径、原格式、原位深 |
| 色彩空间转换 | 已实现（基础） | sRGB 编码值 ↔ 线性光值（IEC 61966-2-1），支持大于 1 的扩展高光 |
| 曝光 | 已实现 | 在线性光空间按 EV 缩放，范围 -10 到 +10 EV |
| 对比度 | 已实现 | 以 sRGB 中灰 0.5 为支点，`amount ∈ [-1, 1]` |
| 高光与阴影 | 已实现 | 按平滑亮度权重分别调整亮部与暗部，`highlights / shadows ∈ [-1, 1]` |
| 白平衡（色温 / 色调） | 已实现 | 线性光空间 RGB 增益并按 Rec.709 亮度归一化；`temperature / tint ∈ [-1, 1]` |
| 饱和度 | 已实现 | Rec.709 亮度权重，`amount ∈ [-1, 1]`，-1 为完全去色 |
| 曲线 | 已实现 | RGB 主曲线 + 独立 R / G / B 通道曲线；保形 PCHIP 三次插值，控制点 x、y 均在 [0, 1] |
| HSL | 已实现 | 色相 / 饱和度 / 明度；支持全部颜色或 8 个色相范围（红 / 橙 / 黄 / 绿 / 青 / 蓝 / 紫 / 洋红） |
| 蒙版创建 | 已实现 | 矩形、线性渐变、径向渐变、多边形、画笔笔触；可选高斯羽化 |
| 蒙版保存 / 加载 | 已实现 | 保存为 16 位灰度 PNG / TIFF；加载 8 位 / 16 位 PNG、TIFF、BMP、JPEG、WebP（彩色图按亮度转换） |
| 局部调整 | 已实现 | 调整节点可携带蒙版，逐像素按 `原值 × (1 - 权重) + 调整值 × 权重` 混合；完全不动蒙版外区域 |
| 非破坏性处理流水线 | 已实现 | 原图只读；每次渲染从原图重算；节点可启停、修改参数、删除、重排；蒙版随节点一起保存和撤销 |
| 撤销 / 重做 / 恢复原图 | 已实现 | 基于不可变节点快照的时间线，蒙版也包含在快照中；撤销后新编辑会丢弃重做分支 |
| 导出保护 | 已实现 | 禁止把结果写回原始图片路径（`SourceOverwriteError`）；允许覆盖自己之前的导出 |
| 自动主体识别接口 | 仅预留接口 | 定义 `MaskSubject` 与 `MaskProvider` 协议及适配方法 `MaskManager.from_provider`；**当前不内置任何识别 / 分割模型** |
| 合成演示图与 CLI / 示例 | 已实现 | `python main.py demo` / `edit`；两阶段示例脚本；演示图由程序绘制，不是 AI 生成，也不是真实照片 |
| 自动化测试 | 已实现 | 144 个 `unittest` 测试，覆盖 I/O、七种调整、曲线 / HSL 数学、蒙版创建与 I/O、蒙版局部渲染、编辑器、CLI |

### 尚未实现（规划中，**没有**用空函数或假接口冒充）

- 自动人物 / 天空 / 建筑 / 植物 / 前景 / 背景 / 主体识别，语义分割、深度估计、光照分析模型接入（只预留了 `MaskProvider` 接口，**没有**内置任何提供器）；
- 直方图、曝光分布、RGB 通道分析、色彩统计、图像质量分析；
- 薄雾、体积雾、空气透视、夕阳氛围、黄金时刻、局部辉光、轮廓光、光束等氛围与光照效果；
- 完整的内容守卫（区域授权、结构变化检测、审计数据库）——当前保护仍限于"原图只读、禁止覆盖原图、仅提供非生成式色调 / 色彩 / 蒙版调整、历史记录"；
- SQLite 工程数据库、项目保存 / 加载（当前历史只在内存中，蒙版可单独存为 PNG / TIFF，调整可通过 `to_dict` / `adjustment_from_dict` 序列化，但尚未持久化整个工程）；
- AI Agent 工具调用接口、大语言模型接入、审美学习；
- EXIF / ICC / XMP 元数据保留、RAW 解码、16 位成片导出、完整色彩管理、GPU 加速。

> 当前阶段没有创建 `analysis/`、`effects/`、`protection/`、`storage/`、`agent/` 等空壳目录，也没有把未实现能力列入公开 API。后续阶段按真实实现逐步加入。

---

## 2. 验证环境

本次实际检查与运行的环境：

| 项目 | 版本 / 状态 |
| --- | --- |
| 操作系统 | Windows |
| Python | 3.13.3（`A:\py\python.exe`） |
| NumPy | 2.3.3 |
| OpenCV | `opencv-python-headless` 4.13.0.92 |
| Pillow | 12.1.1（环境中已安装，但当前阶段代码与测试均**不依赖** Pillow） |
| pytest | 未安装；测试使用标准库 `unittest`，安装 pytest 后也可直接收集 |
| 新增运行依赖 | 第二阶段**没有**新增依赖，仍为 NumPy + OpenCV |
| GPU / 专用硬件 | 不依赖，全部在普通 CPU 上运行 |

安装依赖：

```bash
python -m pip install -r requirements.txt
```

---

## 3. 快速开始

以下命令均在项目根目录执行。

### 3.1 一条命令运行第二阶段演示

```bash
python main.py demo
```

会生成并处理一张**程序绘制的合成风景图**（由 NumPy 数学函数绘制，不是 AI 生成图片，也不是真实照片），用于验证完整链路：

- `examples/output/demo_synthetic_source.jpg`：合成演示原图；
- `examples/output/demo_edited.jpg`：成片。

`demo` 的固定处理流程：

1. 曝光 +0.35 EV、对比度 +0.12、饱和度 +0.18；
2. 白平衡（色温 +0.08、色调 +0.02）；
3. 高光与阴影（高光 -0.25、阴影 +0.18）；
4. RGB 曲线（轻微 S 曲线）；
5. **带"天空渐变"蒙版的局部 HSL**：只对天空上部（权重从画面顶部 1 衰减到地平线附近 0）做蓝色范围饱和度 +0.20、明度 -0.03 的调整。

| 合成演示原图（程序绘制） | 第二阶段处理后的成片 |
| --- | --- |
| ![合成演示原图](examples/output/demo_synthetic_source.jpg) | ![第二阶段成片](examples/output/demo_edited.jpg) |

也可以给 `demo` 传入 `--exposure`、`--temperature`、`--hsl-saturation` 等选项；显式传入的第二阶段选项会作为额外节点，与演示固定步骤叠加。

### 3.2 编辑你自己的照片

```bash
# 基础三件套
python main.py edit path/to/your_photo.jpg path/to/your_photo_edited.jpg \
    --exposure 0.35 --contrast 0.12 --saturation 0.18

# 第二阶段扩展调整（所有新选项默认 0 / all，仅非中性时才会添加节点）
python main.py edit path/to/your_photo.jpg path/to/your_photo_edited.jpg \
    --exposure 0.25 --contrast 0.10 --saturation 0.05 \
    --temperature 0.12 --tint 0.02 \
    --highlights -0.25 --shadows 0.18 \
    --hsl-hue 0 --hsl-saturation 0.12 --hsl-lightness -0.04 --hsl-range blue \
    --curve "0:0,0.25:0.23,0.5:0.5,0.75:0.79,1:1"
```

选项说明：

| 选项 | 含义 |
| --- | --- |
| `--exposure` | 曝光补偿 EV |
| `--contrast` / `--saturation` | 全局对比度 / 饱和度增量，[-1, 1] |
| `--temperature` / `--tint` | 白平衡色温 / 色调，[-1, 1]；任一非零时添加"白平衡"节点 |
| `--highlights` / `--shadows` | 高光 / 阴影增量，[-1, 1]；任一非零时添加"高光与阴影"节点 |
| `--hsl-hue` / `--hsl-saturation` / `--hsl-lightness` / `--hsl-range` | HSL 色相旋转（度）、饱和度、明度与作用颜色范围 |
| `--curve "x:y,x:y,..."` | RGB 主曲线控制点；缺失端点自动补 (0,0) / (1,1) |
| `--quality` | JPEG / WebP 质量 1-100，默认 95 |

注意：

- 输出后缀决定格式（例如 `.png` 即转换为 PNG）；
- 输出路径**必须与原图不同**，否则命令失败且不会写任何文件；
- 命令行只暴露 **RGB 主曲线**；R / G / B 独立通道曲线与**空间蒙版局部调整**请使用 Python API / 示例脚本；
- 原图不会被写入或修改。

### 3.3 示例脚本

第一阶段基础示例（曝光 / 对比度 / 饱和度）：

```bash
python -m examples.basic_adjustments examples/output/demo_synthetic_source.jpg \
    build/basic_edited.jpg --exposure 0.35 --contrast 0.12 --saturation 0.18
```

第二阶段蒙版示例（白平衡 + 高光阴影 + 曲线 + 天空渐变蒙版局部 HSL，并保存蒙版）：

```bash
python -m examples.local_adjustments examples/output/demo_synthetic_source.jpg \
    build/local_edited.jpg --mask-output build/sky_mask.png
```

合成演示图可用以下命令重建：

```bash
python -m examples.generate_sample
```

### 3.4 运行测试

```bash
python -m unittest discover -s ai_photography/tests -t . -v
```

本次验证结果：**144 个测试全部通过**。测试只依赖标准库 `unittest` 与运行依赖，不需要 pytest、网络或 GPU。

---

## 4. Python API 示例

### 4.1 第二阶段：蒙版局部调整与扩展调整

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

# 全局扩展调整
editor.add_adjustment(WhiteBalanceAdjustment(temperature=0.12, tint=0.02))
editor.add_adjustment(HighlightsShadowsAdjustment(highlights=-0.25, shadows=0.18))
editor.add_adjustment(
    CurvesAdjustment(
        master=((0.0, 0.0), (0.25, 0.23), (0.5, 0.5), (0.75, 0.79), (1.0, 1.0)),
        red=((0.0, 0.0), (0.5, 0.48), (1.0, 1.0)),  # R 通道曲线（可选）
    )
)

# 创建"顶部为 1、地平线附近为 0"的线性渐变蒙版：
# start 权重为 0，end 权重为 1；投影超出线段两端时分别保持 0 和 1。
horizon = int(photo.height * 0.57)
sky_mask = MaskManager.create_linear_gradient(
    photo.width,
    photo.height,
    start=(photo.width // 2, horizon),
    end=(photo.width // 2, 0),
    name="天空渐变",
)

# 局部 HSL：只调整蓝色范围、且只作用于天空蒙版覆盖的区域
hsl_node = editor.add_adjustment(
    HSLAdjustment(saturation=0.20, lightness=-0.03, color_range="blue"),
    mask=sky_mask,
)

# 预览与导出（导出到新文件）
preview = editor.render()
editor.export("output.jpg", quality=95)
```

### 4.2 蒙版的保存、加载、替换与移除

```python
# 保存为 16 位灰度 PNG / TIFF（精度 1/65535，无损）
MaskManager.save(sky_mask, "sky_mask.png")
loaded_mask = MaskManager.load("sky_mask.png")   # 名称默认为文件名主干 "sky_mask"

# 其他几何 / 手动蒙版
rect = MaskManager.create_rectangular(photo.width, photo.height, 100, 80, 600, 500, feather=20)
radial = MaskManager.create_radial_gradient(photo.width, photo.height, center=(900, 300), radius=260)
polygon = MaskManager.create_polygon(photo.width, photo.height, [(100, 100), (500, 120), (300, 400)], feather=8)

from ai_photography import BrushStroke
brush = MaskManager.create_brush(
    photo.width, photo.height,
    [BrushStroke([(200, 500), (450, 620), (700, 580)], radius=40)],
    feather=10,
    name="手绘笔触",
)

# 节点上的蒙版操作（全部可撤销 / 重做）
editor.set_mask(hsl_node, loaded_mask)   # 替换蒙版
editor.clear_mask(hsl_node)              # 移除蒙版，恢复为全局调整
editor.undo()                            # 撤销移除
editor.redo()                            # 重做
```

### 4.3 常用返回值和异常

- `add_adjustment(adjustment, mask=None) -> str`：返回节点 id；`mask` 是可选局部蒙版；
- `set_mask(node_id, mask)` / `clear_mask(node_id)`：修改 / 移除节点蒙版；
- `render() -> ImageData`：返回只读渲染结果；
- `export(path, quality=95) -> Path`：写出新文件；
- 调整参数非法时抛 `AdjustmentError`；
- 节点 id 不存在时抛 `NodeNotFoundError`；
- 蒙版尺寸与原图不一致时抛 `MaskDimensionError`；
- 蒙版创建 / 加载 / 保存失败抛 `MaskError` 的子类（`MaskIOError` 等）；
- 导出到原图路径时抛 `SourceOverwriteError`；
- 不支持的格式抛 `UnsupportedImageFormatError`。

---

## 5. 项目结构

```text
.
├── ai_photography/
│   ├── __init__.py              # 公开 API 导出（版本 0.2.0）
│   ├── core/
│   │   ├── colorspace.py        # sRGB ↔ 线性光传递函数（含扩展高光）
│   │   ├── image.py             # ImageData、load_image、save_image、I/O 异常与覆盖保护
│   │   ├── pipeline.py          # AdjustmentNode（含可选 Mask）、Pipeline（执行 + 蒙版混合 + 最终裁剪）
│   │   ├── history.py           # History：不可变节点快照（含蒙版）的撤销 / 重做时间线
│   │   └── editor.py            # Editor：稳定编辑 API（添加 / 改参 / 启停 / 蒙版 / 重排 / 撤销重做 / 渲染导出）
│   ├── adjustments/
│   │   ├── base.py              # Adjustment 抽象接口、参数校验、类型注册表、序列化
│   │   ├── exposure.py          # ExposureAdjustment、ContrastAdjustment、HighlightsShadowsAdjustment
│   │   ├── color.py             # SaturationAdjustment、WhiteBalanceAdjustment（色温 / 色调）
│   │   ├── curves.py            # CurvesAdjustment：PCHIP 曲线、RGB / R / G / B 通道曲线
│   │   └── hsl.py               # HSLAdjustment：色相 / 饱和度 / 明度，支持色相范围
│   ├── masks/
│   │   ├── base.py              # Mask 不可变权重蒙版、MaskError 及子类
│   │   ├── mask_manager.py      # MaskManager、BrushStroke：创建 / 加载 / 保存 / 外部识别适配
│   │   └── providers.py         # MaskSubject、MaskProvider 协议（自动识别预留接口）
│   └── tests/                   # unittest 测试、测试图像辅助函数
├── examples/
│   ├── basic_adjustments.py     # 第一阶段示例：曝光 / 对比度 / 饱和度
│   ├── local_adjustments.py     # 第二阶段示例：扩展调整 + 天空渐变蒙版局部 HSL
│   ├── generate_sample.py       # 程序绘制的合成风景演示图生成器
│   └── output/                  # 运行 demo 后生成的演示图片
├── main.py                      # 命令行入口：edit / demo
├── requirements.txt
├── CLAUDE.md                    # 项目规则、阶段提交流程与阶段状态
├── README.md
└── .gitignore
```

各模块的职责边界：

- **`core/image.py`**：只关心"文件 ↔ 只读浮点 sRGB 图像"，不含审美或调整逻辑。
- **`adjustments/`**：每个调整是一个冻结的 dataclass，只负责"给定工作缓冲区，返回调整后的缓冲区"，不读写文件、不感知编辑器。
- **`masks/`**：只负责蒙版数据结构、几何 / 手动蒙版生成、蒙版文件读写与外部提供器适配；不生成图像内容。
- **`core/pipeline.py`**：按顺序执行启用节点、校验输出、按节点蒙版权重混合、最终裁剪并生成新的只读图像；不保存历史。
- **`core/history.py`**：只管理节点快照时间线（节点里包含 adjustment、enabled、mask）；不计算像素。
- **`core/editor.py`**：组合以上模块，对外提供稳定 API；每次渲染都用当前节点快照重新创建 `Pipeline`。

---

## 6. 设计说明

### 6.1 非破坏性数据流（含蒙版）

```text
原始图片文件（永不写入）
        │  load_image()
        ▼
  ImageData（pixels / alpha 只读，数值 [0, 1]）
        │
        │  Editor 保存的是节点 + 参数 + 可选蒙版 + 历史快照，不是改过的图片
        ▼
  Pipeline.render()
     └─ working = 原图工作缓冲区
     └─ 对每个启用节点：
          result   = adjustment.apply(working)         # 全局计算
          if mask: working = working*(1-w) + result*w  # 按蒙版权重混合
          else:    working = result
     └─ 所有节点完成后统一裁剪到 [0, 1]
        ▼
  新的只读 ImageData（内存预览）
        │  Editor.export() / save_image()
        ▼
新文件（路径不得与原图相同）
```

- **原始像素只读**：`ImageData.pixels`、`alpha` 在构造时复制并设置 `writeable = False`。
- **调整不直接改文件**：调整对象只处理内存数组；导出是唯一写文件的步骤。
- **每次渲染从原图开始**：撤销、重做、关闭效果、改参数、设置 / 移除蒙版、重排后都重新计算。
- **蒙版不重新计算调整**：调整先在全局缓冲区计算，再按蒙版权重和进入该节点前的像素混合；权重为 0 的像素严格保持原值（不受该节点影响），权重为 1 的像素完全采用调整结果，中间值平滑过渡。混合后仍保留高光余量，最终统一裁剪。
- **透明通道不参与调色**：alpha 原样保留，仅能写入 PNG、TIFF、WebP；不支持的格式会明确报错。

### 6.2 调整语义

| 调整 | 参数 | 数学行为 | 说明 |
| --- | --- | --- | --- |
| 曝光 `ExposureAdjustment` | `exposure_ev ∈ [-10, 10]` | 线性光乘以 `2 ** exposure_ev`，再编码回扩展 sRGB | +1 EV 线性光翻倍，-1 EV 减半 |
| 对比度 `ContrastAdjustment` | `amount ∈ [-1, 1]` | `(x - 0.5) * (1 + amount) + 0.5`，负值截为 0 | 0 不变；-1 全部变为中灰 0.5 |
| 高光与阴影 `HighlightsShadowsAdjustment` | `highlights, shadows ∈ [-1, 1]` | 高光权重：亮度 0.55→1.0 平滑升至 1，乘性系数 `1 + highlights × 0.45 × w_h`；阴影权重：亮度 0→0.5 平滑衰减到 0，加性偏移 `shadows × 0.22 × w_s`；负值截为 0 | 高光 - 回收，阴影 + 提亮；高光可作用于大于 1 的高光余量 |
| 白平衡 `WhiteBalanceAdjustment` | `temperature, tint ∈ [-1, 1]` | 线性光增益：`R=(1+0.25T)(1+0.10U)`、`G=1-0.20U`、`B=(1-0.25T)(1+0.10U)`，按 Rec.709 亮度权重归一化 | T>0 偏暖，T<0 偏冷；U>0 偏洋红，U<0 偏绿 |
| 饱和度 `SaturationAdjustment` | `amount ∈ [-1, 1]` | `luma + (x - luma) * (1 + amount)`，负通道截为 0 | `luma = 0.2126R + 0.7152G + 0.0722B`（sRGB 编码值）；-1 为灰度 |
| 曲线 `CurvesAdjustment` | `master / red / green / blue` 控制点序列 | 每条曲线用 PCHIP 保形三次插值采样为 4097 点查找表；先应用 R/G/B 通道曲线，再应用主曲线 | 点坐标 x、y ∈ [0,1]，x 严格递增；缺失端点自动补 (0,0)/(1,1)；对 >1 的输入使用 `曲线(1)+(输入-1)` 保留高光余量 |
| HSL `HSLAdjustment` | `hue_shift ∈ [-180,180]`、`saturation, lightness ∈ [-1,1]`、`color_range` | 转 HSL：色相旋转、饱和度乘 `1+amount` 并裁剪到 [0,1]、明度按正负分别向白 / 向黑移动；`color_range` 指定色相范围 ±15° 内完全生效、±45° 平滑衰减到 0，低饱和度（<0.02 起衰减，0.12 完全排除）的中性色不受定向影响 | 对 >1 的部分先裁剪到 [0,1] 做 HSL，再原样加回超出 1 的部分以保留高光余量 |

说明：

- 全部为传统、非生成式的逐像素色调 / 色彩 / 局部权重运算：不改变物体身份、结构、形状、位置、纹理，不增删内容。
- 对比度和饱和度在数学上可交换（都保持灰轴），曝光与它们在 sRGB 编码空间运算，顺序不同可能得到不同结果；`move_adjustment` 可以调整顺序。
- 高光阴影、白平衡的强度常数是为了让 [-1,1] 参数产生明显但不过分的效果；它们不是物理量（白平衡不解析 RAW 的真实开尔文色温）。
- 曲线和 HSL 的具体细节见 `adjustments/curves.py` 与 `adjustments/hsl.py` 的文档字符串。

### 6.3 蒙版语义与 API

- 蒙版是与图像等宽高的**单通道 float32 权重图**，数值 `[0, 1]`，只读；`0` 不调整，`1` 完全调整。
- `Mask` 构造时复制数组并设为只读；`summary()` 只包含名称、宽高和平均权重（coverage），不包含像素，可用于日志和历史描述。
- `MaskManager` 提供：
  - `create_rectangular(width, height, left, top, right, bottom, *, feather=0.0, name="")`：区域 `[left,right) × [top,bottom)`；
  - `create_linear_gradient(width, height, start, end, *, name="")`：`start` 权重 0，`end` 权重 1；
  - `create_radial_gradient(width, height, center, radius, *, name="")`：中心 1，按平滑阶跃衰减，到 `radius` 为 0；
  - `create_polygon(width, height, points, *, feather=0.0, name="")`：至少 3 个顶点，顶点需在图像范围内；
  - `create_brush(width, height, strokes, *, feather=0.0, name="")`：`BrushStroke(points, radius)` 折线笔触，多条笔触取并集；
  - `save(mask, path)` / `load(path)`：16 位灰度 PNG / TIFF 无损保存；加载 8 位 / 16 位 PNG、TIFF、BMP、JPEG、WebP，彩色图按亮度转为权重，忽略 alpha；加载后的名称默认为文件名主干；
  - `from_provider(image, provider, subject, *, name="")`：调用外部 `MaskProvider` 并校验输出。
- 羽化是标准差为 `feather` 像素的高斯模糊；坐标均使用像素坐标；矩形的 `right/bottom` 不含在区域内。
- 每个节点至多一个蒙版；蒙版是节点的一部分，保存在历史快照中，可撤销 / 重做；关闭节点时蒙版保留但不生效；修改参数、启停、移动节点不会丢失蒙版。
- 删除节点会连同它的蒙版从当前节点中移除，但撤销可恢复（快照保留）。

### 6.4 自动主体识别：预留接口（尚无内置模型）

```python
from ai_photography import MaskManager, MaskSubject

class MySkySegmenter:                      # 需要自行实现；仓库不包含此模型
    def predict(self, image, subject):     # image: ImageData, subject: MaskSubject
        ...                                # 运行本地算法 / 模型，返回同尺寸 Mask

mask = MaskManager.from_provider(photo, MySkySegmenter(), MaskSubject.SKY)
editor.add_adjustment(HSLAdjustment(saturation=0.1), mask=mask)
```

- `MaskSubject` 已预留：`person`、`sky`、`building`、`plant`、`foreground`、`background`、`subject`。
- `MaskProvider` 是 `typing.Protocol`，定义 `predict(image, subject) -> Mask`；`MaskManager.from_provider` 会校验返回值类型与尺寸。
- **当前没有内置任何 `MaskProvider` 实现**，也没有语义分割、深度估计或主体检测模型。接口只规定"如何把未来识别结果变成蒙版"，不假装已经具备自动识别能力。
- 即使未来接入模型，识别器也只应输出权重蒙版；禁止用生成式模型重绘原始照片内容。

### 6.5 内容真实性保护（当前阶段做到了哪一步）

- ✅ 不调用任何生成式模型；没有重绘、扩图、物体增删、几何变形、内容感知填充等工具。
- ✅ 公开的调整只有传统的明暗、色彩、曲线、HSL 操作，全部作用在原始像素上；蒙版只是权重，不携带图像内容。
- ✅ 原图对象只读；导出路径不能与原图相同（包括路径别名与已存在硬链接，通过 `os.path.samefile` 与规范化路径判断）。
- ✅ 操作历史记录每次操作的动作、参数、节点顺序与蒙版摘要；修改节点不会改写历史快照。
- ✅ 本地蒙版创建、读写、Provider 适配均有参数 / 结果校验；非法尺寸或类型不会静默生效。
- ⚠️ 尚未实现：基于授权的区域策略、结构变化检测、完整 `ContentGuard` 与审计数据库。相关内容会在后续阶段实现，**当前没有假装已经存在**。

### 6.6 历史记录

- 历史是 `HistoryEntry(action, timestamp, nodes)` 的列表；`nodes` 是该时刻完整的不可变节点快照（包含 adjustment、enabled、可选 mask）。
- 撤销 / 重做只移动时间线索引；蒙版是节点的一部分，因此设置 / 替换 / 移除蒙版、修改参数、启停、调整顺序都能自然撤销。
- 在撤销后做新的编辑，会删除当前位置之后的重做分支。
- 历史只保存在当前 `Editor` 内存中；关闭进程后不会保存。SQLite 持久化属于后续阶段。
- 相同参数、相同启停状态、移动到当前位置、设置完全相同的蒙版、移除本来不存在的蒙版、空流水线上 `reset()` 都不会产生无意义的历史记录。

### 6.7 图像 I/O 细节与当前限制

- 读取：OpenCV 解码，转换为 float32 sRGB；OpenCV 默认会按 EXIF 方向标记调整像素方向（本次开发中实测过 orientation=6 的 JPEG 行为），但**导出不会保留 EXIF / ICC / XMP 等元数据**。
- 颜色：当前只支持 sRGB 编码与 Rec.709 亮度权重，不做 ICC 色彩管理；Display P3 等广色域照片会按 sRGB 数值直接处理，不保证色彩管理精确。
- 位深：可读取 8 位和 16 位图像，内部统一为 float32；**成片导出固定为 8 位**；蒙版保存支持 16 位灰度。
- 格式：成片支持 JPG/JPEG、PNG、TIFF、BMP、WebP；不解析或写入 RAW（CR2/CR3/NEF/ARW/DNG 等）、HEIF/AVIF、GIF。
- 多页 TIFF 不会被逐页处理（目前只得到 OpenCV 默认解码的单页结果）。
- 调整参数非法、节点返回错误形状 / 负值 / NaN 时都会显式抛异常，不会静默生成损坏图像。
- 蒙版数量没有单独上限，但每个蒙版都是完整尺寸 float32 数组；大图 + 大量不同蒙版会增加内存占用（同一蒙版在多个节点 / 历史快照间共享不可变对象）。
- 编辑器不是线程安全的，也没有多进程写入协调；当前按单进程、同步调用设计。
- 高光余量只在单次渲染的节点链内部保留，最终输出会被裁剪并量化为 8 位；当前不是 HDR 或 RAW 高动态范围工作流。
- 视觉质量说明：高光阴影、HSL 与曲线为当前阶段的传统算法版本，适合作为可解释的基础实现；后续可替换为更精细的局部色调映射或色彩管理，而不改变公开 API。

---

## 7. 扩展点与后续路线图

### 7.1 代码级扩展点（已存在）

1. **新增一个全局调整**
   - 在 `ai_photography/adjustments/` 新建模块；
   - 定义冻结 dataclass 继承 `Adjustment`，声明 `type_name`、`display_name`、`effect_family`；
   - 实现 `apply(pixels)`，不得原地修改输入，不读写文件；
   - 用 `@register_adjustment` 注册，并在 `adjustments/__init__.py` 导入；
   - 参数校验失败抛 `AdjustmentError`；
   - 不需要修改 `Pipeline`、`History` 或 `Editor` 即可用于全局与局部（带蒙版）调整。

2. **新增蒙版来源 / 接入分割模型**
   - 手动 / 几何蒙版由 `MaskManager` 扩展；自动识别实现 `MaskProvider.predict(image, subject) -> Mask`，再通过 `MaskManager.from_provider` 使用；
   - 识别结果必须是同尺寸 `Mask`；未来语义分割、深度、主体检测等模型只作为"分析 / 蒙版"工具接入，不得重绘图像。

3. **调整序列化（已存在）**
   - 每个调整的 `to_dict() -> {"type": ..., "params": {...}}` 可 JSON 序列化（包括曲线控制点）；
   - `adjustment_from_dict()` 按注册表恢复对象，未知类型会抛 `UnknownAdjustmentError`；
   - 这是后续 SQLite 持久化的基础，但当前尚未接入数据库。

4. **AI Agent / 自动化调用（后续）**
   - `Editor` 的公开方法（`add_adjustment`、`set_adjustment`、`set_enabled`、`set_mask`、`clear_mask`、`move_adjustment`、`remove_adjustment`、`undo`、`redo`、`reset`、`render`、`export`、`describe`）已经构成一组稳定、可脚本化的工具原语；
   - 后续 Agent 工具层只需包装这些方法，并在调用前后通过内容守卫和审计系统校验；不需要改像素算法或历史机制。

### 7.2 路线图（尚未实现）

| 阶段 | 状态 | 计划内容 |
| --- | --- | --- |
| 第一阶段 | ✅ 已完成 | 图像 I/O、曝光 / 对比度 / 饱和度、非破坏性流水线、历史、导出、CLI、示例、测试 |
| 第二阶段 | ✅ 已完成 | 蒙版系统、局部调整、白平衡 / 高光阴影 / 曲线 / HSL、`MaskProvider` 预留接口 |
| 第三阶段 | 计划中 | 基础图像分析（直方图、曝光分布、RGB / 色彩统计、图像质量）、氛围与光照效果基础版（薄雾、空气透视、局部辉光等；仅传统图像处理，不重绘） |
| 第四阶段 | 计划中 | `ContentGuard` 统一权限与审计、SQLite 工程数据库、项目保存 / 加载、原图 / 成片 / 编辑工程 / 用户反馈数据结构 |
| 第五阶段 | 计划中 | AI 工具调用接口、Agent 后期编排、个人审美学习、可选语义分析模型接入（只分析与建议，不生成重绘） |

> 第三阶段及以后的内容当前均未实现，没有对应的公开 API 或占位模块。

---

## 8. 测试覆盖

当前测试位于 `ai_photography/tests/`，共 **144 个**：

- `test_colorspace.py`：sRGB 传递函数、扩展高光、往返精度；
- `test_image_io.py`：`ImageData` 不可变性、8/16 位读取、PNG 往返、格式转换、灰度、透明通道、异常路径、禁止覆盖原图；
- `test_adjustments.py`：基础调整参数范围、注册表、序列化、不变性、公式、曝光线性光往返；
- `test_adjustments_stage2.py`：白平衡、高光与阴影、曲线、HSL 的公式、参数校验、通道 / 颜色范围选择性、扩展高光、JSON 往返；
- `test_pipeline.py`：节点顺序、启停、禁用节点跳过、最终裁剪、alpha / 元数据保留、故障节点报错、输入校验；
- `test_history.py`：时间线、撤销 / 重做、分支丢弃、校验与快照不可变；
- `test_editor.py`：添加 / 修改 / 启停 / 删除 / 重排节点、撤销重做、恢复原图、历史快照、导出、覆盖原图保护、错误条件；
- `test_masks.py`：`Mask` 不可变、矩形 / 线性 / 径向 / 多边形 / 画笔蒙版与羽化、`MaskProvider` 适配与错误、16 位蒙版 PNG / TIFF 往返、彩色图转蒙版、I/O 错误；
- `test_local_editing.py`：蒙版局部渲染混合、零 / 满 / 分数权重、多节点局部组合、尺寸错误、蒙版增删改与撤销重做、修改参数 / 启停 / 移动时保留蒙版；
- `test_cli.py`：`main.py edit`（基础 + 第二阶段选项）/ `demo`、曲线参数解析、蒙版示例、错误参数、原图保护。

运行：

```bash
python -m unittest discover -s ai_photography/tests -t . -v
```
