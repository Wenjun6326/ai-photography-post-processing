# AI Photography Post-Processing

> 真实照片，真实后期。

一个面向真实照片的非生成式、非破坏性 AI 摄影后期系统的**第一阶段 MVP**。它不是 AI 图片生成器：当前版本只做真实照片的色调与色彩后期，不重绘、不增删物体、不改变结构；原始图片始终只读，所有修改都是可撤销的独立调整节点。

当前版本：`0.1.0`（第一阶段：图像读取、基础调整、非破坏性流水线、操作历史、导出）。

---

## 1. 当前阶段真正实现了什么

| 能力 | 状态 | 说明 |
| --- | --- | --- |
| 图片读取 | 已实现 | 8 位 / 16 位 JPG、JPEG、PNG、TIFF、BMP、WebP；支持非 ASCII 路径；灰度扩展为 RGB；透明通道单独保留 |
| 图片保存 / 格式转换 | 已实现 | 8 位输出，格式由输出后缀决定；JPEG / WebP 支持质量参数；自动创建父目录；临时文件 + 原子替换写入 |
| 分辨率与基础信息 | 已实现 | `width`、`height`、`has_alpha`、来源路径、原格式、原位深 |
| 色彩空间转换 | 已实现（基础） | sRGB 编码值 ↔ 线性光值（IEC 61966-2-1），支持大于 1 的扩展高光 |
| 曝光调整 | 已实现 | 在线性光空间按 EV 缩放，范围 -10 到 +10 EV |
| 对比度调整 | 已实现 | 以 sRGB 中灰 0.5 为支点，`amount ∈ [-1, 1]` |
| 饱和度调整 | 已实现 | Rec.709 亮度权重，`amount ∈ [-1, 1]`，-1 为完全去色 |
| 非破坏性处理流水线 | 已实现 | 原图只读；每次渲染从原图重算；节点可启停、修改参数、删除、重排 |
| 撤销 / 重做 / 恢复原图 | 已实现 | 基于不可变节点快照的时间线；撤销后新编辑会丢弃重做分支 |
| 导出保护 | 已实现 | 禁止把结果写回原始图片路径（`SourceOverwriteError`）；允许覆盖自己之前的导出 |
| 合成演示图与 CLI | 已实现 | `python main.py demo` / `edit`；演示图由程序绘制，不是 AI 生成，也不是真实照片 |
| 自动化测试 | 已实现 | 79 个 `unittest` 测试，覆盖 I/O、调整、流水线、历史、编辑器、CLI |

### 尚未实现（规划中，**没有**用空函数或假接口冒充）

以下内容属于后续阶段，当前代码中**不存在**可调用的占位 API：

- 蒙版系统、局部调整、人物 / 天空 / 建筑 / 植物 / 前景 / 背景 / 主体识别；
- 曲线、HSL、白平衡、色温、色调、高光、阴影等更多调整；
- 薄雾、体积雾、空气透视、夕阳氛围、黄金时刻、局部辉光、轮廓光、光束等氛围与光照效果；
- 直方图、曝光分布、RGB 通道分析、色彩统计、图像质量分析，以及语义分割 / 深度估计 / 光照分析接口；
- AI Agent 工具调用接口、大语言模型接入、审美学习；
- 完整的内容守卫（编辑权限、区域审计、结构性变化检测）——当前只实现了"原图只读 + 禁止覆盖原图 + 仅允许已实现的色调/色彩调整进入公开 API"这一层保护；
- SQLite 工程数据库、项目保存 / 加载、长时间数据收集；
- EXIF / ICC / XMP 元数据保留、RAW 解码、16 位导出、完整色彩管理、GPU 加速。

> 说明：当前阶段没有创建 `masks/`、`analysis/`、`effects/`、`agent/`、`protection/`、`storage/` 等空壳目录，也没有将未实现能力列入公开导出。后续阶段会按真实实现逐步加入，扩展方式见 [第 7 节](#7-扩展点与后续路线图)。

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
| GPU / 专用硬件 | 不依赖，全部在普通 CPU 上运行 |

安装依赖（当前环境已满足）：

```bash
python -m pip install -r requirements.txt
```

---

## 3. 快速开始

以下命令均在项目根目录执行。

### 3.1 一条命令运行合成演示

```bash
python main.py demo
```

会生成并处理一张**程序绘制的合成风景图**（由 NumPy 数学函数绘制，不是 AI 生成图片，也不是真实照片），用于在还没有测试照片时验证完整链路：

- `examples/output/demo_synthetic_source.jpg`：合成演示原图；
- `examples/output/demo_edited.jpg`：经过曝光 +0.35 EV、对比度 +0.12、饱和度 +0.18 后的成片。

| 合成演示原图（程序绘制） | 调整后 |
| --- | --- |
| ![合成演示原图](examples/output/demo_synthetic_source.jpg) | ![调整后](examples/output/demo_edited.jpg) |

### 3.2 编辑你自己的照片

```bash
python main.py edit path/to/your_photo.jpg path/to/your_photo_edited.jpg \
    --exposure 0.35 --contrast 0.12 --saturation 0.18
```

- `--exposure`：曝光补偿 EV；
- `--contrast`：对比度增量，范围 -1 到 1；
- `--saturation`：饱和度增量，范围 -1 到 1；
- `--quality`：JPEG / WebP 质量 1-100，默认 95；
- 输出后缀决定格式，例如输出 `.png` 即转换为 PNG；
- 输出路径**必须与原图不同**，否则命令失败且不会写任何文件；
- 原图不会被写入或修改。

也可以运行示例脚本（同样支持直接 `python examples/basic_adjustments.py ...`）：

```bash
python -m examples.basic_adjustments path/to/your_photo.jpg path/to/your_photo_edited.jpg \
    --exposure 0.35 --contrast 0.12 --saturation 0.18
```

想重新生成合成演示图：

```bash
python -m examples.generate_sample
```

### 3.3 运行测试

```bash
python -m unittest discover -s ai_photography/tests -t . -v
```

本次验证结果：**79 个测试全部通过**。测试只依赖标准库 `unittest` 与运行依赖，不需要 pytest、网络或 GPU。

---

## 4. Python API 示例

```python
from ai_photography import (
    ContrastAdjustment,
    Editor,
    ExposureAdjustment,
    SaturationAdjustment,
    load_image,
)

# 1. 读取原图：原始文件之后只会被读取，永远不会被写入
photo = load_image("input.jpg")
print(photo.width, photo.height, photo.source_format)

# 2. 创建非破坏性编辑器（原始 ImageData 只读）
editor = Editor(photo)

# 3. 添加三个独立调整节点
exposure_id = editor.add_adjustment(ExposureAdjustment(exposure_ev=0.35))
contrast_id = editor.add_adjustment(ContrastAdjustment(amount=0.12))
saturation_id = editor.add_adjustment(SaturationAdjustment(amount=0.18))

# 4. 预览：只在内存中重新渲染，不写文件
preview = editor.render()

# 5. 导出到新文件（不能与原图同路径）
editor.export("output.jpg", quality=95)

# 6. 关闭单个效果、撤销 / 重做、改参数、重排、恢复原图
editor.set_enabled(contrast_id, False)      # 停用对比度（参数仍保留）
editor.set_enabled(contrast_id, True)
editor.undo()                               # 撤销上一步
editor.redo()                               # 重做
editor.set_adjustment(exposure_id, ExposureAdjustment(exposure_ev=0.5))
editor.move_adjustment(saturation_id, 0)    # 移到流水线最前面
editor.reset()                              # 恢复原始外观；该操作也可撤销

# 7. 查看操作历史与当前状态
for entry in editor.history_entries:
    print(entry.action)
print(editor.describe())
```

常用返回值和异常：

- `add_adjustment(...) -> str`：返回节点 id；
- `render() -> ImageData`：返回只读渲染结果；
- `export(path, quality=95) -> Path`：写出新文件；
- 调整参数非法时抛 `AdjustmentError`；
- 节点 id 不存在时抛 `NodeNotFoundError`；
- 导出到原图路径时抛 `SourceOverwriteError`；
- 不支持的格式抛 `UnsupportedImageFormatError`。

---

## 5. 项目结构

```text
.
├── ai_photography/
│   ├── __init__.py              # 公开 API 导出
│   ├── core/
│   │   ├── colorspace.py        # sRGB ↔ 线性光传递函数（含扩展高光）
│   │   ├── image.py             # ImageData、load_image、save_image、I/O 异常与覆盖保护
│   │   ├── pipeline.py          # AdjustmentNode、Pipeline：按顺序执行并最终裁剪
│   │   ├── history.py           # History：不可变节点快照的撤销 / 重做时间线
│   │   └── editor.py            # Editor：面向调用方的稳定编辑 API
│   ├── adjustments/
│   │   ├── base.py              # Adjustment 抽象接口、参数校验、类型注册表、序列化
│   │   ├── exposure.py          # ExposureAdjustment、ContrastAdjustment
│   │   └── color.py             # SaturationAdjustment
│   └── tests/                   # unittest 测试、测试图像辅助函数
├── examples/
│   ├── basic_adjustments.py     # 曝光 / 对比度 / 饱和度示例与命令行
│   ├── generate_sample.py       # 程序绘制的合成风景演示图生成器
│   └── output/                  # 运行 demo 后生成的演示图片
├── main.py                      # 命令行入口：edit / demo
├── requirements.txt
├── README.md
└── .gitignore
```

各模块的职责边界：

- **`core/image.py`**：只关心"文件 ↔ 只读浮点 sRGB 图像"。不包含任何审美或调整逻辑。
- **`adjustments/`**：每个调整是一个冻结的 dataclass，只负责"给定工作缓冲区，返回调整后的缓冲区"，不读写文件、不感知编辑器。
- **`core/pipeline.py`**：只负责按顺序执行启用节点、校验节点输出、最终裁剪到 `[0, 1]` 并生成新的只读图像。它不保存历史。
- **`core/history.py`**：只管理节点快照时间线。它不计算像素，也不直接改动编辑器。
- **`core/editor.py`**：组合以上模块，对外提供稳定 API；每次渲染都用当前节点快照重新创建 `Pipeline`。

---

## 6. 设计说明

### 6.1 非破坏性数据流

```text
原始图片文件（永不写入）
        │  load_image()
        ▼
  ImageData（pixels / alpha 只读，数值 [0, 1]）
        │
        │  Editor 保存的是调整节点与历史快照，不是改过的图片
        ▼
  Pipeline.render()
     └─ 按顺序执行启用的 Adjustment.apply()
        └─ 工作缓冲区：float32、sRGB 编码、允许暂时 > 1 保留高光余量
     └─ 最终裁剪到 [0, 1]
        ▼
  新的只读 ImageData（内存预览）
        │  Editor.export() / save_image()
        ▼
新文件（路径不得与原图相同）
```

关键点：

- **原始像素只读**：`ImageData.pixels`、`alpha` 在构造时复制并设置 `writeable = False`，是独立副本，不是对原文件的内存映射。
- **调整不直接改文件**：调整对象只处理内存数组；导出是唯一写文件的步骤。
- **每次渲染从原图开始**：撤销、重做、关闭效果、改参数、重排之后都重新计算，不依赖累加缓存。
- **高光余量**：曝光等调整在工作缓冲区中允许超过 1.0；所有节点结束后统一裁剪。例如先 +2 EV 再 -2 EV，在没有中间裁剪的情况下可以很大程度上恢复；是否保留以及如何保留，由后续更完整的 HDR 策略继续完善。
- **透明通道不参与调色**：alpha 原样保留，仅能写入 PNG、TIFF、WebP；如果目标格式是 JPEG / BMP 等不支持透明通道的格式会明确报错，而不是静默丢弃。

### 6.2 调整语义

| 调整 | 参数 | 数学行为 | 说明 |
| --- | --- | --- | --- |
| 曝光 `ExposureAdjustment` | `exposure_ev ∈ [-10, 10]` | 线性光乘以 `2 ** exposure_ev`，再编码回扩展 sRGB | +1 EV 线性光翻倍，-1 EV 减半 |
| 对比度 `ContrastAdjustment` | `amount ∈ [-1, 1]` | `(x - 0.5) * (1 + amount) + 0.5`，负值截为 0 | 0 不变；-1 全部变为 0.5 中灰；正值增强对比 |
| 饱和度 `SaturationAdjustment` | `amount ∈ [-1, 1]` | `luma + (x - luma) * (1 + amount)`，负通道截为 0 | `luma = 0.2126R + 0.7152G + 0.0722B`（编码值）；-1 为灰度 |

说明：

- 对比度和饱和度在数学上可交换（都保持灰轴），曝光与它们在 sRGB 编码空间运算，顺序不同可能得到不同结果；`move_adjustment` 可以调整顺序。
- 这些是传统、非生成式的逐像素色调 / 色彩运算：不改变物体身份、结构、形状、位置、纹理，不增删内容。
- 以上是全局调整；局部调整（蒙版）尚未实现。

### 6.3 内容真实性保护（当前阶段做到了哪一步）

- ✅ 不调用任何生成式模型；没有重绘、扩图、物体增删、几何变形、内容感知填充等工具。
- ✅ 公开的调整只有曝光、对比度、饱和度三种色调 / 色彩操作，全部作用在原始像素上。
- ✅ 原图对象只读；导出路径不能与原图相同（包括路径别名和已存在的硬链接，通过 `os.path.samefile` 与规范化路径判断）。
- ✅ 操作历史记录每次操作的动作、参数和节点顺序。
- ⚠️ 尚未实现：基于蒙版的区域授权、结构变化检测、完整的 `ContentGuard` 策略与审计数据库。这些会在后续阶段实现，**当前并没有假装已经存在**。

### 6.4 历史记录

- 历史是 `HistoryEntry(action, timestamp, nodes)` 的列表；`nodes` 是该时刻**完整的不可变节点快照**。
- 撤销 / 重做只移动时间线索引，不重新执行反向操作；因此修改参数、启停节点、重排顺序的撤销都自然成立。
- 在撤销后做新的编辑，会删除当前位置之后的重做分支。
- 历史只保存在当前 `Editor` 内存中；关闭进程后不会保存。SQLite 持久化属于后续阶段。
- 相同的参数修改、相同启停状态、移动到当前位置、空流水线上 `reset()` 都不会产生无意义的历史记录。

### 6.5 图像 I/O 细节与当前限制

- 读取：使用 OpenCV 解码，转换为 float32 sRGB；OpenCV 默认会按 EXIF 方向标记调整像素方向（本次开发中实测过 orientation=6 的 JPEG 行为），但**导出不会保留 EXIF / ICC / XMP 等元数据**。
- 颜色：当前只支持 sRGB 编码与 Rec.709 亮度权重，不做 ICC 色彩管理；Display P3 等广色域照片会按 sRGB 数值直接处理，不保证色彩管理精确。
- 位深：可读取 8 位和 16 位图像，内部统一为 float32；**导出固定为 8 位**。
- 格式：支持 JPG/JPEG、PNG、TIFF、BMP、WebP；不解析或写入 RAW（CR2/CR3/NEF/ARW/DNG 等）、HEIF/AVIF、GIF。
- 多页 TIFF 不会被逐页处理（目前只得到 OpenCV 默认解码的单页结果）。
- 调整参数非法、节点返回错误形状 / 负值 / NaN 时都会显式抛异常，不会静默生成损坏图像。
- 编辑器不是线程安全的，也没有多进程写入协调；当前按单进程、同步调用设计。
- 高光余量只在单次渲染的节点链内部保留，最终输出会被裁剪并量化为 8 位；因此当前不是 HDR 或 RAW 高动态范围工作流。

---

## 7. 扩展点与后续路线图

### 7.1 代码级扩展点（已存在）

1. **新增一个全局调整**
   - 在 `ai_photography/adjustments/` 新建模块；
   - 定义冻结 dataclass 继承 `Adjustment`，声明 `type_name`、`display_name`、`effect_family`；
   - 实现 `apply(pixels)`，不得原地修改输入，不读写文件；
   - 用 `@register_adjustment` 注册，并在 `adjustments/__init__.py` 导入；
   - 参数校验失败抛 `AdjustmentError`。
   - 像白平衡、色温、色调、高光、阴影这类只改变颜色和光照的操作可以走这条路径。结构重绘类操作不应接入。

2. **调整序列化（已存在）**
   - 每个调整的 `to_dict() -> {"type": ..., "params": {...}}` 可 JSON 序列化；
   - `adjustment_from_dict()` 按注册表恢复对象，未知类型会抛 `UnknownAdjustmentError`；
   - 这是后续 SQLite 持久化与工程文件的基础，但当前尚未接入数据库。

3. **AI Agent / 自动化调用（后续）**
   - `Editor` 的公开方法（`add_adjustment`、`set_adjustment`、`set_enabled`、`move_adjustment`、`undo`、`redo`、`render`、`export`、`describe`）已经构成一组稳定、可脚本化的工具原语；
   - 后续 Agent 工具层只需把这些方法包装成受控工具，并在调用前通过内容守卫校验；不需要改动像素算法或历史机制。

4. **渲染流水线（后续接入位置）**
   - 蒙版局部调整应在 `Pipeline.render` 的节点循环中接入：节点携带蒙版权重图，调整结果按蒙版与原图混合（`result = original * (1 - mask) + adjusted * mask`）。当前 `AdjustmentNode` 没有预留不可用的 `mask` 字段，避免给出假 API。
   - 图像分析、氛围与光照效果同样应作为独立模块实现后，再决定是包装成 `Adjustment` 还是渲染前后的独立阶段；注意保持"原图只读、可撤销、可重新渲染"。

### 7.2 路线图（尚未实现）

| 阶段 | 计划内容 | 备注 |
| --- | --- | --- |
| 第二阶段 | 蒙版系统（创建 / 加载 / 保存 / 应用 / 羽化）、局部调整节点、白平衡 / 色温 / 色调 / 高光 / 阴影 / 曲线 / HSL | 先实现基础蒙版（手动矩形 / 渐变 / 画笔）与可替换的 `MaskProvider` 接口 |
| 第三阶段 | 基础图像分析（直方图、曝光分布、RGB / 色彩统计、图像质量）、氛围与光照效果基础版（薄雾、空气透视、局部辉光等） | 只允许传统图像处理与非生成式合成；预留语义分割 / 深度 / 主体识别接口，不急着接大模型 |
| 第四阶段 | `ContentGuard` 统一权限与审计、SQLite 工程数据库与项目保存 / 加载、原图 / 成片 / 编辑工程 / 用户反馈的数据结构 | 记录区域、参数、效果类型与授权范围 |
| 第五阶段 | AI 工具调用接口、Agent 后期编排、个人审美学习、可选语义分析模型接入 | 模型只用于分析 / 建议 / 蒙版等，不得用于重绘原始照片内容 |

---

## 8. 测试覆盖

当前测试位于 `ai_photography/tests/`，共 79 个：

- `test_colorspace.py`：sRGB 传递函数、扩展高光、往返精度；
- `test_image_io.py`：`ImageData` 不可变性、8/16 位读取、PNG 往返、格式转换、灰度、透明通道、异常路径、禁止覆盖原图；
- `test_adjustments.py`：参数范围、序列化、不变性、公式正确性、曝光线性光往返、对比度 / 饱和度语义、错误工作缓冲区；
- `test_pipeline.py`：节点顺序、启停、禁用节点跳过、最终裁剪、alpha / 元数据保留、故障节点报错、输入校验；
- `test_history.py`：时间线、撤销 / 重做、分支丢弃、校验与快照不可变；
- `test_editor.py`：添加 / 修改 / 启停 / 删除 / 重排节点、撤销重做、恢复原图、历史快照、导出、覆盖原图保护、错误条件；
- `test_cli.py`：`main.py edit` / `demo`、示例函数、错误参数、原图保护。

运行：

```bash
python -m unittest discover -s ai_photography/tests -t . -v
```
