# AI Photography Post-Processing

> 真实照片，真实后期。

一个面向真实照片的非生成式、非破坏性 AI 摄影后期系统。它不是 AI 图片生成器：不做生成式重绘、不增删物体、不改变结构；原始图片始终只读，所有修改都是可撤销、可关闭、可重排的独立节点，并可通过蒙版限制作用范围。内容守卫在编辑入口拒绝结构性 / 生成式操作，审计日志记录每次操作的类型、参数与作用区域；工程可持久化到 SQLite 并完整恢复历史、蒙版、审计与导出记录；第五阶段提供**不接入 LLM 的 AI 工具调用接口**：工具清单（OpenAI / DeepSeek 兼容）、JSON Schema 参数校验、`tool_calls` 解析、结构化错误、确认门控与结果回填。

当前版本：`0.5.0`（**第五阶段已完成**：AI 工具调用接口与 `AgentToolbox`、OpenAI-compatible 工具清单 / `tool_calls` 解析、结构化结果与确认门控、`python main.py tools` 工具发现命令、模拟工具调用示例。**不接入 LLM、不做审美学习**；模型训练仍由使用者自行实施）。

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
| 内容守卫 | 已实现（策略层） | `ContentGuard` 在 Editor / ProjectManager 入口检查操作：默认允许全部已登记的非生成式调整 / 效果，拒绝未登记、结构性、生成式重绘操作；基于注册表与操作元数据，**不是像素级结构检测** |
| 只追加审计日志 | 已实现 | 每次编辑（含被拒绝尝试）记录动作、节点、类型、显示名、类别、效果类别、参数、作用区域（整图 / 蒙版摘要）、允许状态、策略与原因；随工程持久化；**不是防篡改账本** |
| SQLite 工程持久化 | 已实现 | `ProjectManager` + `ProjectDatabase`：项目创建 / 保存 / 加载 / 列表 / 删除；完整撤销重做历史、审计、原图副本、16 位蒙版文件、导出记录；加载时校验原图摘要、蒙版摘要、历史与审计结构 |
| 工程 → 训练数据桥 | 已实现（只记录） | `ProjectManager.export_training_sample` 从工程加载编辑器并写入 `TrainingDataset`；训练本身不实现 |
| AI 工具调用接口（不接 LLM） | 已实现 | `AgentToolbox` + `ToolRegistry`：16 个编辑器 / 分析 / 历史 / 导出工具；配置可选 `ProjectManager` / `TrainingDataset` 后增加 6 个工程工具与 1 个训练样本记录工具；不调用任何 LLM 或网络 |
| 工具参数校验与目录 | 已实现 | 自研无依赖 JSON Schema 子集校验器（object / array / string / number / integer / boolean / null、范围、枚举、必填、额外字段）；11 种操作的参数 schema / 范围 / 默认值目录与 5 种蒙版 JSON 描述 |
| LLM 工具协议适配 | 已实现（接口层） | `openai_tools()` 输出 OpenAI / DeepSeek 兼容 `tools`；`parse_tool_calls()` 解析 `tool_calls` 载荷；`ToolResult.to_openai_tool_message()` 回填 `role="tool"` 消息；支持单个调用 / 消息字典 / 空列表 |
| 工具错误与确认门控 | 已实现 | 结构化错误码（`tool_not_found` / `invalid_arguments` / `confirmation_required` / `content_policy_denied` / `execution_error` 等）；导出成片、导出工程、删除工程必须显式 `confirmed=True`；编辑仍经过 `ContentGuard` 与只追加审计 |
| 工具发现命令 | 已实现 | `python main.py tools 输入照片`（文本摘要）/ `--format json`（中立 schema）/ `--format openai`（OpenAI-compatible tools JSON）；只读，不调用 LLM |
| 未来模型训练预留 | 数据与接口已就绪，**不做训练** | 统一 `TrainingSample` 格式、`TrainingDataset` JSONL 记录器（原图 / 成片 / 节点 / 蒙版 / 分析快照 / 反馈）；`AnalysisProvider`、`MaskProvider`、`AdjustmentRecommender` 三类模型接口 |
| CLI / 示例 | 已实现 | `python main.py edit` / `demo` / `analyze` / `tools`；五个阶段示例脚本（含工具调用模拟、工程持久化与训练样本导出）；合成演示图由程序绘制，并非 AI 生成或真实照片 |
| 自动化测试 | 已实现 | **247 个** `unittest` 测试；无 pytest / 网络 / GPU 依赖 |
| 运行依赖 | 保持精简 | 仍只有 NumPy + `opencv-python-headless`；SQLite 使用 Python 标准库 `sqlite3`，未新增运行依赖 |

### 尚未实现（规划中，**没有**用空函数或假接口冒充）

- **模型训练本身**：没有训练循环、优化器、模型权重、预训练模型或推理引擎；当前只提供训练数据结构、模型接口与“工程 → 训练样本”导出桥；训练由使用者自行完成；
- 自动人物 / 天空 / 建筑 / 植物 / 前景 / 背景 / 主体识别模型、语义分割、深度估计、光照分析模型（只预留 `MaskProvider` / `AnalysisProvider` / `AdjustmentRecommender` 接口）；
- 轮廓光、光束、物理体积雾模拟、天空替换、局部光斑绘制、基于真实深度图的空气透视等更高级光照效果；当前只有基础版的空气透视、薄雾、柔光辉光和黄金时刻；
- 像素级 / 语义级结构变化检测、基于用户身份与授权区域的权限策略、审批流、多用户隔离、防篡改审计账本（当前 `ContentGuard` 是策略层，审计可被拥有数据库写权限的人改写）；
- **LLM 接入与自动 Agent 编排**：没有 LLM 客户端、对话循环、自动工具选择、多步规划 / 重试编排或提示词模板；`AgentToolbox` 只负责“模型选好工具后”的校验、执行、确认门控与结果回填，`tool_calls` 载荷由调用方 / 测试模拟；
- **个人审美学习**：没有审美评分模型、偏好学习、排序学习、用户画像或自动推荐策略；当前只有可插拔 `AnalysisProvider` 与工具调用接口；
- EXIF / ICC / XMP 元数据保留、RAW 解码、16 位成片导出、完整色彩管理、GPU 加速；
- 工程云同步、跨机迁移、并发写入协调、数据库加密、导出文件移动后的自动重定位。

> `agent/` 已真实实现第五阶段的工具调用协议与编辑器 / 工程 / 训练记录工具；其中**不包含 LLM 客户端、网络请求、审美学习或训练代码**。`protection/`、`storage/`、`analysis/`、`effects/`、`training/` 只包含本 README 所述、经过测试的真实能力；没有用空函数或假接口冒充未实现功能。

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
| SQLite | Python 标准库 `sqlite3`（第四阶段工程存储使用，无额外依赖） |
| JSON Schema / LLM SDK | 工具层使用自研 JSON Schema 子集校验器；**不依赖** `jsonschema`、OpenAI / DeepSeek SDK 或任何 LLM 客户端，工具调用不发起网络请求 |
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

# 第四阶段：内容守卫审计 + SQLite 工程保存/加载/导出 + 可选工程 → 训练样本导出
python -m examples.project_workflow examples/output/demo_synthetic_source.jpg \
    build/project_edited.jpg \
    --store build/projects_demo --name "演示工程" \
    --dataset-dir build/training_from_project \
    --rating 4 --tags warm,glow --notes "工程导出示例" --split train

# 第五阶段：模拟 LLM 工具调用（不接真实 LLM）+ 工程 / 训练样本工具
python -m examples.agent_tool_workflow examples/output/demo_synthetic_source.jpg \
    build/agent_tool_edited.jpg \
    --store build/agent_projects --name "工具调用示例" \
    --dataset-dir build/agent_training \
    --rating 4 --tags warm,glow --notes "工具调用示例" --split train
```

合成演示图可用 `python -m examples.generate_sample` 重建。

### 3.5 保存工程、重新加载与导出训练样本

第四阶段的工程管理通过 Python API 和 [examples/project_workflow.py](examples/project_workflow.py) 使用；`main.py` 的 `edit / demo / analyze / tools` 中，`edit / demo / analyze` 是无状态命令行工具，`tools` 只列出绑定到照片的 Agent 工具定义。运行示例：

```bash
python -m examples.project_workflow examples/output/demo_synthetic_source.jpg \
    build/project_edited.jpg \
    --store build/projects_demo --name "演示工程" \
    --dataset-dir build/training_from_project \
    --rating 4 --tags warm,glow --notes "工程导出示例" --split train
```

示例会：

1. 在默认非生成式内容守卫下创建编辑器，做局部 HSL / 黄金时刻 / 柔光辉光调整；
2. 创建工程，将原图副本、完整历史、蒙版与审计写入 `build/projects_demo/projects.db` 与工程目录；
3. 继续编辑、保存、导出成片，并在 SQLite 中记录导出结果；
4. 重新加载工程，验证节点、撤销 / 重做历史、审计与蒙版恢复；
5. 可选通过 `ProjectManager.export_training_sample` 将工程当前状态写入 `TrainingDataset`（只记录数据，不训练模型）。

工程目录结构：

```text
<store>/
├── projects.db                       # SQLite：工程元数据、历史快照、审计、导出记录
└── projects/<project_id>/
    ├── original.<ext>                # 原图副本（原图文件不被修改）
    └── masks/<digest>.png            # 16 位蒙版文件（按内容寻址去重）
```

工程保存的是**工程副本**：创建工程时会把原图复制 / 保存进工程目录；删除工程默认同时删除该副本与蒙版文件，但用户导出的成片和训练数据集文件不受影响。

### 3.6 AI 工具调用接口（不接 LLM）

第五阶段提供了给未来 LLM / Agent 使用的**工具调用接口**，但本仓库**不调用任何 LLM**。查看绑定到某张照片的工具清单：

```bash
# 文本摘要（工具名、类别、只读 / 需确认、用途）
python main.py tools examples/output/demo_synthetic_source.jpg

# 提供商中立的 tool schemas（含 read_only / requires_confirmation / category）
python main.py tools examples/output/demo_synthetic_source.jpg --format json

# 可直接传给 OpenAI / DeepSeek 兼容函数调用 API 的 tools 数组
python main.py tools examples/output/demo_synthetic_source.jpg --format openai
```

`tools` 命令只加载照片用于绑定编辑器，**不修改照片、不执行编辑、不调用 LLM**；它列出编辑器 / 分析 / 历史 / 导出共 16 个工具。工程与训练工具在 Python 中为 `AgentToolbox` 配置 `ProjectManager` / `TrainingDataset` 后自动加入（见 4.7 与 [examples/agent_tool_workflow.py](examples/agent_tool_workflow.py)）。

模拟 LLM 工具调用的端到端示例（不接真实 LLM，`tool_calls` 载荷写死在脚本里）：

```bash
python -m examples.agent_tool_workflow examples/output/demo_synthetic_source.jpg \
    build/agent_tool_edited.jpg \
    --store build/agent_projects --name "工具调用示例" \
    --dataset-dir build/agent_training \
    --rating 4 --tags warm,glow --notes "工具调用示例" --split train
```

示例会依次演示：只读工具（状态 / 操作目录 / 分析）→ 一个故意参数非法的 `add_adjustment`（返回 `invalid_arguments`，状态不变）→ 正确的曝光 / 带天空渐变蒙版的 HSL / 黄金时刻 / 柔光辉光 → `update_adjustment` 局部更新 → 创建并保存工程 → 未确认的 `export_project` 被 `confirmation_required` 拦截 → 宿主确认后导出 → 记录训练样本。示例末尾会打印工具调用总数与成功 / 失败统计；它不训练模型，也不做审美学习。

### 3.7 运行测试

```bash
python -m unittest discover -s ai_photography/tests -t . -v
```

本次验证结果：**247 个测试全部通过**。测试只依赖标准库 `unittest` 与运行依赖，不需要 pytest、网络或 GPU。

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

训练脚本可以读取 `samples.jsonl`，把原图 / 成片路径解析到数据集根目录，从 `nodes` 取得调整类型与参数（如曝光 EV、曲线控制点、效果强度）作为监督或条件，从 `masks` 取得分割 / 局部编辑监督，从 `feedback` 取得评分、标签、备注，从 `analysis` 取得原图统计与已接入模型的输出。**本仓库目前不包含读取后训练模型的代码。** 第四阶段起也可以从已保存的工程直接导出训练样本，见 4.6；完整工程（含全部撤销 / 重做历史与审计）保存在 SQLite 工程库中，训练样本记录的是当前状态。

### 4.5 第四阶段：内容守卫与审计日志

```python
from ai_photography import (
    ContentGuard,
    ContentPolicyError,
    Editor,
    GoldenHourEffect,
    SaturationAdjustment,
    load_image,
)

photo = load_image("input.jpg")

# 自定义策略：只允许明暗（tone）与色彩（color）类操作，不允许氛围 / 光照效果
guard = ContentGuard(allowed_effect_families=("tone", "color"))
editor = Editor(photo, guard=guard)

editor.add_adjustment(SaturationAdjustment(0.15))       # color：允许，写入审计
try:
    editor.add_adjustment(GoldenHourEffect(0.2))        # light：被拒绝
except ContentPolicyError as exc:
    print(exc.decision.to_dict())
    # {'allowed': False, 'reason': "...效果类别 'light' 不在允许的策略范围内...", 'policy': 'non-generative-photo-editing'}

for entry in editor.audit_entries:
    print(
        entry.sequence,
        entry.action,            # add_adjustment / set_mask / undo / ...
        entry.allowed,           # 被拒绝的尝试也会记录，allowed=False
        entry.operation_type,    # exposure / hsl / mist / ...
        entry.category,          # adjustment 或 effect
        entry.effect_family,     # tone / color / atmosphere / light
        entry.params,            # 当时的参数（JSON 对象）
        entry.region,            # full_image 或蒙版摘要
    )
```

- 默认 `ContentGuard()` 允许全部 7 个已登记调整 + 4 个已登记效果；拒绝未登记操作、结构性 / 几何 / 物体增删类操作，以及生成式重绘 / 内容生成类操作（即使它们伪装成 `Adjustment` 子类，只要未通过注册表登记或声明了对应效果类别 / 标志）。
- 守卫在 `Editor` 入口执行（`add_adjustment` / `set_adjustment`）并在 `ProjectManager` 创建、保存、加载工程时重新校验历史；直接调用底层 `Pipeline` 属于渲染 API，不经过内容守卫，不应作为对外编辑入口。
- 被拒绝的尝试不会改变节点、历史或渲染结果，但会生成 `allowed=False` 的审计记录；审计只追加，撤销 / 重做不会删除它。审计也会随工程写入 SQLite，并在加载时恢复。
- 当前守卫是**策略层**（注册表 + 操作元数据），不是像素级结构取证；不做用户身份、审批流、区域授权数据库。详见 6.6 与限制说明。

### 4.6 第四阶段：SQLite 工程持久化与训练样本导出

```python
from ai_photography import (
    ContentGuard,
    Editor,
    ExposureAdjustment,
    Feedback,
    GoldenHourEffect,
    MaskManager,
    ProjectManager,
    TrainingDataset,
    load_image,
)

photo = load_image("input.jpg")
editor = Editor(photo, guard=ContentGuard())
editor.add_adjustment(ExposureAdjustment(0.25))

sun_mask = MaskManager.create_radial_gradient(
    photo.width,
    photo.height,
    center=(photo.width * 0.70, photo.height * 0.35),
    radius=min(photo.width, photo.height) * 0.35,
    name="太阳附近",
)
editor.add_adjustment(GoldenHourEffect(0.2), mask=sun_mask)

with ProjectManager("projects_store") as manager:
    project = manager.create_project("第一张成片", editor)

    # 继续编辑，保存并导出成片；导出路径 / SHA-256 / 尺寸 / 质量写入 SQLite
    editor.add_adjustment(GoldenHourEffect(0.1))
    manager.save_editor(project.id, editor)
    export = manager.export_project(project.id, editor, "output.jpg", quality=95)

    # 从 SQLite + 工程目录恢复：节点、完整撤销/重做历史、审计、蒙版
    loaded = manager.load_editor(project.id)
    print(project.id, export.sha256)
    print(len(loaded.nodes), len(loaded.history_entries), loaded.history_index)
    print(len(loaded.audit_entries), [item.output_path for item in manager.list_exports(project.id)])

    # 预留的“工程 → 训练样本”桥接：只记录数据，不训练模型
    dataset = TrainingDataset("build/training_from_projects")
    sample = manager.export_training_sample(
        project.id,
        dataset,
        feedback=Feedback(rating=4, tags=("warm", "glow"), notes="工程导出示例"),
        split="train",
    )
    print(sample.sample_id, sample.source.path, sample.result.path)
```

- `ProjectManager(root)` 在 `root/projects.db` 创建 SQLite 数据库，在 `root/projects/<project_id>/` 保存原图副本（`original.<ext>`）与内容寻址蒙版（`masks/<digest>.png`）；完整历史、审计、导出记录在 SQLite 中。
- 一个工程绑定一张原图：创建时把原图复制 / 保存进工程目录，之后 `save_editor` / `export_project` 校验编辑器原图与工程记录是否一致；加载时校验原图文件 SHA-256、8 位量化像素摘要、尺寸与蒙版内容摘要。
- `export_project` 默认先保存当前状态再导出并记录；若目标路径是原图（源文件或工程原图副本），会被 `SourceOverwriteError` 拒绝且不新增导出记录。
- 完整工程历史与审计保存在工程库；`export_training_sample` 只把工程当前状态的节点 / 蒙版 / 原图 / 成片与反馈写入 `TrainingDataset`。若训练需要全过程轨迹，可读取工程库或在后续版本扩展训练样本 schema（当前 `schema_version="1.0"`）。
- `ProjectManager` 不是线程安全的，也不提供多用户 / 防篡改保证；`delete_project` 是破坏性操作。详见 6.7 与限制说明。

### 4.7 第五阶段：Agent 工具调用接口（不调用 LLM）

`AgentToolbox` 把一个 `Editor`（可选 `ProjectManager`、`TrainingDataset`、`ImageAnalyzer`）包装成工具集：既导出 OpenAI / DeepSeek 兼容的工具清单，也解析并执行模型返回的 `tool_calls`。下例中的 `llm_tool_calls` 是模拟的模型响应，**没有**调用任何 LLM：

```python
import json

from ai_photography import (
    AgentToolbox,
    ContentGuard,
    Editor,
    ProjectManager,
    TrainingDataset,
    load_image,
    parse_tool_calls,
)

photo = load_image("input.jpg")
editor = Editor(photo, guard=ContentGuard())
dataset = TrainingDataset("build/agent_training")

with ProjectManager("build/agent_projects") as manager:
    toolbox = AgentToolbox(editor, project_manager=manager, dataset=dataset)

    # 1) 传给 OpenAI / DeepSeek 兼容函数调用 API 的 tools 数组（示例不发起请求）
    tools = toolbox.openai_tools()
    # response = client.chat.completions.create(
    #     model="...", messages=[...], tools=tools, tool_choice="auto"
    # )

    # 2) 假设这是模型返回的 tool_calls（标准 OpenAI / DeepSeek 结构）
    llm_tool_calls = [
        {
            "id": "call_1",
            "type": "function",
            "function": {
                "name": "add_adjustment",
                "arguments": json.dumps(
                    {
                        "type": "hsl",
                        "params": {"saturation": 0.18, "color_range": "blue"},
                        "mask": {
                            "kind": "linear_gradient",
                            "start": [photo.width / 2, photo.height * 0.57],
                            "end": [photo.width / 2, 0],
                            "name": "天空渐变",
                        },
                    }
                ),
            },
        },
        {
            "id": "call_2",
            "type": "function",
            "function": {"name": "get_editor_state", "arguments": "{}"},
        },
    ]

    calls = parse_tool_calls(llm_tool_calls)
    results = toolbox.execute_calls(calls)
    for result in results:
        if result.ok:
            print(result.tool, "OK", result.result)
        else:
            print(result.tool, "FAILED", result.error.code, result.error.message)

    # 3) 回填给下一轮模型消息（role="tool"）；内容为严格 JSON
    tool_messages = [result.to_openai_tool_message() for result in results]
    # messages += tool_messages

    # 4) 也可以直接解析消息字典 / 单个调用，一次完成：
    add_result = toolbox.execute(
        "add_adjustment",
        {"type": "exposure", "params": {"exposure_ev": 0.25}},
        call_id="call_3",
    )
    print(add_result.to_dict())

    # 5) 需要宿主确认的工具：未确认时返回 confirmation_required；确认后才写文件
    blocked = toolbox.execute("export_image", {"output_path": "build/out.jpg"})
    print(blocked.ok, blocked.error.code)  # False confirmation_required
    exported = toolbox.execute(
        "export_image", {"output_path": "build/out.jpg"}, confirmed=True
    )
    print(exported.result["output_path"], exported.result["sha256"])

    # 6) 工程与训练工具：配置 ProjectManager / TrainingDataset 后自动注册
    created = toolbox.execute("create_project", {"name": "工具工程"})
    project_id = created.result["id"]
    toolbox.execute("save_project", {"project_id": project_id})
    toolbox.execute(
        "record_training_sample",
        {"rating": 4, "tags": ["warm", "glow"], "split": "train"},
    )
```

工具与约定：

- **基础工具（16 个）**：`get_editor_state`、`get_history`、`get_audit_log`、`list_operations`、`analyze_image`、`add_adjustment`、`update_adjustment`、`set_enabled`、`remove_adjustment`、`move_adjustment`、`set_mask`、`clear_mask`、`reset_editor`、`undo`、`redo`、`export_image`。
- **可选工程工具（6 个，配置 `ProjectManager` 时）**：`list_projects`、`create_project`、`save_project`、`export_project`、`list_exports`、`delete_project`。
- **可选训练工具（1 个，配置 `TrainingDataset` 时）**：`record_training_sample`，只记录当前状态与反馈，不训练、不做审美学习。
- **工具参数**：`openai_tools()` / `tool_schemas()` 给出 JSON Schema；`add_adjustment` / `update_adjustment` 的 `params` 与 `mask` 在工具内按目录进一步严格校验：先用 `list_operations` 获取 11 种操作的参数 schema / 范围 / 默认值与 5 种蒙版 kind。
- **结构约定**：`add_adjustment` 的省略参数使用默认值；`update_adjustment` 只更新给定字段（其余保留当前值）。`set_enabled` / `move_adjustment` / `set_mask` / `clear_mask` / `undo` / `redo` 等都不直接改像素，执行结果带有当前历史位置 / 审计条数，便于模型判断下一步。
- **确认门控**：`export_image`、`export_project`、`delete_project` 标记 `requires_confirmation=True`，只有宿主传入 `confirmed=True` 才执行；否则返回 `confirmation_required` 错误结果，不写 / 不删文件。宿主应在向用户展示目标路径并取得许可后再确认。编辑操作不需要逐次确认（非破坏、可撤销、受内容守卫约束），但都会写入审计。
- **结构化错误**：`ToolResult(ok=False, error=ToolErrorInfo(code, type, message))`；常见 `code` 为 `tool_not_found`、`invalid_arguments`、`confirmation_required`、`content_policy_denied`、`execution_error`、`invalid_tool_call`（解析阶段抛 `ToolCallError`）。参数错误不会改变节点 / 历史 / 状态，LLM 循环可以把错误作为工具消息回填并自我修正。
- **内容守卫**：编辑工具仍调用 `Editor.add_adjustment` / `set_adjustment`，因此默认策略与自定义 `ContentGuard` 照常生效；被拒时返回 `content_policy_denied`，并留下 `allowed=False` 审计（可经 `get_audit_log(only_denied=True)` 查看）。工具目录只暴露已登记的非生成式操作，无法通过工具调用构造结构性 / 生成式操作。
- **自定义工具**：`toolbox.registry.register_tool(name, description, parameters, handler, read_only=..., requires_confirmation=..., category=...)` 可登记额外工具；`ToolRegistry` 会校验 schema、参数与返回值 JSON 合法性。
- **绑定关系**：`AgentToolbox` 绑定构造时的 `Editor`（以及可选的 `ProjectManager` / `TrainingDataset`）；若用 `ProjectManager.load_editor` 加载了另一个工程，请用新 Editor 重新创建 `AgentToolbox`，工具箱不会自动切换编辑器。
- **不包含**：LLM 客户端 / 对话循环 / 自动工具选择 / 多步编排 / 重试策略、审美学习或任何训练代码。`handle_tool_calls()` 只做“解析载荷 → 执行 → 返回结果”；是否重试、如何提示模型、何时请求用户确认由未来接入层决定。

---

## 5. 项目结构

```text
.
├── ai_photography/
│   ├── __init__.py              # 公开 API 导出（版本 0.5.0）
│   ├── core/
│   │   ├── colorspace.py        # sRGB ↔ 线性光传递函数（含扩展高光）
│   │   ├── image.py             # ImageData、load_image、save_image、I/O 异常与覆盖保护
│   │   ├── pipeline.py          # AdjustmentNode（含可选 Mask）、Pipeline（执行 + 蒙版混合 + 最终裁剪）
│   │   ├── history.py           # History：不可变节点快照（含蒙版）的撤销 / 重做时间线；from_entries 恢复
│   │   └── editor.py            # Editor：稳定编辑 API（节点 / 蒙版 / 重排 / 撤销重做 / 渲染导出 / 守卫审计 / restore）
│   ├── adjustments/
│   │   ├── base.py              # Adjustment 抽象、参数校验、注册表、序列化；is_registered_operation()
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
│   │   ├── schema.py            # TrainingSample / TrainingNode / Feedback 等统一数据格式（1.0）
│   │   ├── dataset.py           # TrainingDataset：JSONL + 文件产物记录器
│   │   ├── interfaces.py        # AdjustmentRecommender 协议与 AdjustmentProposal（预留）
│   │   └── __init__.py
│   ├── protection/
│   │   ├── content_guard.py     # ContentGuard、GuardDecision、ContentPolicyError：非生成式权限策略
│   │   ├── audit.py             # AuditEntry、AuditLog：只追加编辑审计（JSON 可序列化）
│   │   └── __init__.py
│   ├── storage/
│   │   ├── base.py              # StorageError / ProjectNotFoundError / ProjectDataError
│   │   ├── database.py          # ProjectDatabase：SQLite projects / history_entries / exports 表与事务
│   │   ├── project_manager.py   # ProjectManager：原图副本、蒙版、历史 / 审计 / 导出、完整性校验、训练桥接
│   │   └── __init__.py
│   ├── agent/
│   │   ├── errors.py            # AgentError / ToolError 层级与结构化 ToolErrorInfo
│   │   ├── validation.py        # 无依赖 JSON Schema 子集校验（schema 定义校验 + 实例校验）
│   │   ├── registry.py          # ToolSpec / ToolCall / ToolResult / ToolRegistry / parse_tool_calls
│   │   ├── catalog.py           # 11 种操作参数目录与 5 种蒙版 JSON 描述构造
│   │   ├── editor_tools.py      # 绑定 Editor / ImageAnalyzer 的 16 个工具（分析 / 编辑 / 历史 / 导出）
│   │   ├── project_tools.py     # 工程工具（6 个）与训练样本记录工具（1 个）
│   │   ├── toolbox.py           # AgentToolbox：工具清单、OpenAI tools、调用执行与消息回填
│   │   └── __init__.py
│   └── tests/                   # 247 个 unittest 测试
├── examples/
│   ├── basic_adjustments.py     # 第一阶段示例
│   ├── local_adjustments.py     # 第二阶段蒙版示例
│   ├── stage3_workflow.py       # 第三阶段：分析 + 氛围效果 + 可选训练样本记录
│   ├── project_workflow.py      # 第四阶段：内容守卫审计 + SQLite 工程 + 可选训练样本导出
│   ├── agent_tool_workflow.py   # 第五阶段：模拟 LLM 工具调用（不接 LLM）+ 工程 / 训练样本工具
│   ├── generate_sample.py       # 程序绘制的合成风景演示图生成器
│   └── output/                  # 运行 demo 后生成的演示图片
├── main.py                      # CLI：edit / demo / analyze / tools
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
- **`protection/`**：内容守卫与审计策略、记录结构；不读写像素文件；守卫基于注册表与操作元数据，不做像素级结构检测。
- **`storage/`**：SQLite 工程库与工程目录（原图副本 / 蒙版 / 历史 / 审计 / 导出记录）；只持久化，不执行生成式操作；加载时重新经过内容守卫。
- **`agent/`**：只负责工具定义 / 校验 / 调用协议 / 结果回填 / 确认门控；编辑动作通过公开 `Editor` API 执行并照常经过内容守卫与审计；不调用 LLM、不发网络请求、不做审美学习或训练。
- **`core/pipeline.py`**：顺序执行节点、校验输出、按蒙版混合、最终裁剪；不保存历史，也不执行内容守卫（底层渲染 API）。
- **`core/history.py`**：只管理快照时间线；`from_entries` 供工程恢复。
- **`core/editor.py`**：组合以上模块，对外提供稳定 API；每次渲染用当前节点快照重新创建 `Pipeline`；所有编辑动作经过内容守卫并写入审计；`restore` 供工程加载恢复历史与审计。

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
        ├── TrainingDataset.add_sample() → 新训练样本（复制原图 / 保存成片与蒙版 / 追加 JSONL）
        └── ProjectManager.create/save_editor() → SQLite 工程库 + 工程目录（原图副本 / 蒙版 / 历史 / 审计）
```

- 调整 / 效果从不读写原图文件；原始像素始终只读且不会被原地修改。
- 编辑入口：`Editor` 在添加 / 修改调整前调用 `ContentGuard`，并把每次动作（含被拒尝试）写入只追加 `AuditLog`；被拒操作不改变节点 / 历史。
- 分析器只读取图像，不修改像素，也不写文件。
- 训练样本记录器复制原图字节，不修改原图；蒙版另外保存为 16 位 PNG。
- 工程管理器在创建时把原图复制 / 保存为工程副本，之后只写工程目录与 SQLite；加载时校验摘要并用 `Editor.restore` 恢复完整历史与审计。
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
- 数据集以 JSONL + 文件目录保存（`schema_version="1.0"`）；工程数据库使用独立的 SQLite 存储完整工程 / 历史 / 审计。两者通过 `ProjectManager.export_training_sample` 桥接：从工程加载当前编辑器并生成训练样本，不复制完整撤销历史到样本中（完整历史留在工程库；如训练需要全过程轨迹，可在后续版本扩展 schema）。

模型接口预留（当前均无内置实现）：

| 接口 | 用途 | 位置 |
| --- | --- | --- |
| `AnalysisProvider` | 审美评分、场景 / 光照分类、曝光评估等分析模型 | `ai_photography.analysis.providers` |
| `MaskProvider` | 人物 / 天空 / 建筑 / 植物 / 前景 / 背景 / 主体蒙版模型 | `ai_photography.masks.providers` |
| `AdjustmentRecommender` | 输出 `AdjustmentProposal`（调整 / 效果 + 可选蒙版 + 置信度 + 理由）的参数建议模型 | `ai_photography.training.interfaces` |

`AdjustmentRecommender` 仅定义协议与 `AdjustmentProposal` 数据结构；**没有内置推荐模型、训练循环、自动应用逻辑**。未来 Agent 阶段可在应用建议前增加内容守卫与人工确认。

### 6.6 内容守卫与审计

**策略模型**（`ai_photography.protection.ContentGuard`）：

- 默认 `allowed_categories = {"adjustment", "effect"}`，默认 `allowed_effect_families = {"tone", "color", "atmosphere", "light"}`；因此当前 7 个已登记调整和 4 个已登记效果全部允许（不会错误地禁止真实后期所需的像素变化）。
- 拒绝顺序：先检查结构性 / 生成式（操作声明 `effect_family` 属于 `structural / geometry / warp / object_edit / content_edit` 或 `generative / repaint / inpainting / outpainting / content_generation / synthesis`，或实例带有 `modifies_structure` / `generative` / `uses_generative_model` 标志）；再检查 `category` 与 `effect_family` 是否在允许集合；最后检查对象是否为**已登记**的调整 / 效果实例（`is_registered_operation`）。
- 未通过 `@register_adjustment` 登记的自定义 `Adjustment` 子类默认被拒绝，即使它声明 `effect_family="tone"`。`allow_structural_changes` / `allow_generative_edits` 默认 False；即使显式打开，也必须同时放开对应类别并通过注册表登记，才可能被放行（当前没有任何此类登记）。
- 守卫是**策略层**：它依据注册表与操作自报元数据执行拒绝，不做像素级 / 语义级内容鉴定，也不识别"某个已登记调整被恶意改写为生成式实现"的情况；可信的编辑工具集合由代码审查与注册表保证。

**执行位置**：

- `Editor.add_adjustment` / `Editor.set_adjustment` 在改变状态前调用守卫；被拒时写一条 `allowed=False` 审计记录并抛 `ContentPolicyError`（`decision` 字段带原因与策略名），节点、历史与渲染结果保持不变。
- `ProjectManager.create_project` / `save_editor` 对全部历史节点按当前守卫重新检查；`load_editor` 通过 `Editor.restore` 再次检查历史节点。对已保存工程换用更严格策略加载时，包含不允许操作的工程会被拒绝。
- 底层 `Pipeline` 是纯渲染 API，不执行守卫；直接构造 `Pipeline` / `AdjustmentNode` 可绕过策略，因此不应作为对外编辑入口。

**审计日志**（`AuditEntry` / `AuditLog`）：

| 字段 | 说明 |
| --- | --- |
| `sequence` | 当前编辑器内从 1 递增；恢复工程时保留原序号，后续追加继续递增 |
| `timestamp` | UTC 时间（ISO 字符串存储） |
| `action` | `add_adjustment` / `set_adjustment` / `set_enabled` / `set_mask` / `clear_mask` / `remove_adjustment` / `move_adjustment` / `reset` / `undo` / `redo` |
| `allowed` / `policy` / `detail` | 是否允许、策略名、操作说明或被拒原因 |
| `node_id` / `operation_type` / `display_name` / `category` / `effect_family` | 相关节点与操作元数据；重置 / 撤销 / 重做等无单一操作时可为 None |
| `params` | 操作参数（严格 JSON 对象）；无参数 / 无法序列化的自定义操作回退 None |
| `region` | `{"scope": "full_image", "mask": None}`、`{"scope": "mask", "mask": {"name", "width", "height", "coverage"}}`，以及生命周期动作的 `history` / `full_image` 作用域 |

- 每次成功的状态变更（含启停、设置 / 移除蒙版、移动、重置、撤销、重做）都会追加一条 `allowed=True` 记录；被拒绝的添加 / 修改尝试也会留下 `allowed=False` 记录。
- 审计是只追加的：撤销 / 重做不会删除或回滚记录；`Editor.audit_entries` 返回只读元组。`describe()` 返回 `policy` 与 `audit_length`。
- 审计只记录元数据、参数与区域摘要，不保存像素；不记录蒙版权重本身（工程中另有 16 位 PNG 文件）。
- 审计随工程保存到 SQLite `projects.audit_json`，加载时恢复并继续追加。它不是独立的审计库，也没有签名 / 哈希链等防篡改机制；拥有数据库写权限的人可以修改审计内容。多用户身份、审批流、区域授权数据库属于后续规划。

### 6.7 SQLite 工程持久化

**目录与数据库**：

```text
<root>/
├── projects.db                       # SQLite（PRAGMA user_version = 1）
└── projects/<project_id>/
    ├── original.<ext>                # 原图副本（.jpg/.jpeg/.png/.tif/.tiff/.bmp/.webp）
    └── masks/<digest>.png            # 16 位蒙版，按内容摘要寻址去重
```

SQLite 表：

| 表 | 内容 |
| --- | --- |
| `projects` | id、名称、创建 / 更新时间、生成时应用版本、原图相对路径与 SHA-256、原图像素摘要、宽高 / 格式 / 位深、当前历史索引、审计 JSON |
| `history_entries` | `project_id`、`position`、动作说明、时间戳、节点快照 JSON（`nodes_json`，含节点 id、enabled、调整 / 效果参数与蒙版摘要引用） |
| `exports` | 自增 id、`project_id`、成片绝对路径、SHA-256、宽高、质量、导出时间 |

**保存内容**：

- **原图副本**：创建工程时若源文件存在且后缀受支持，按原始字节复制（保留 16 位 / 编码）；否则把内存 `ImageData` 保存为 8 位 PNG。原图文件本身不被修改。工程只保存原图副本，不依赖外部源文件路径即可重新加载。
- **完整历史**：保存 `HistoryEntry` 的全部时间线（包括当前失效的重做分支）与当前索引；加载后节点、可撤销 / 可重做状态、时间戳均恢复，接着可以继续编辑或重做。
- **蒙版**：对历史中每个带蒙版的节点，把蒙版保存为 16 位 PNG（文件名是 16 位量化权重的 SHA-256 摘要）；节点快照记录 `{"digest", "name"}`。同一内容只存一份文件；保存后清理不再被任何历史状态引用的旧蒙版（尽力而为）。
- **审计**：完整 `AuditLog`（含被拒记录与序号）存入 `projects.audit_json`，加载后恢复并继续递增序号。
- **导出记录**：`export_project` 默认先保存当前状态，再通过 `Editor.export` 导出成片，并在 `exports` 表记录绝对路径、SHA-256、尺寸、质量、时间；成片文件本身留在用户指定路径，不会复制进工程目录。删除工程不会删除成片文件或训练数据集文件。

**完整性校验与恢复**：

- 加载时校验：原图文件 SHA-256（精确字节）、8 位量化像素摘要与尺寸（检测同尺寸不同图 / 位深量化差异）、每份蒙版文件的 16 位量化内容摘要与尺寸、历史位置连续性与 JSON 结构、审计 JSON 与序号、历史索引范围。任一校验失败抛 `ProjectDataError`，不会返回半加载编辑器。
- 保存 / 导出 / 加载时校验编辑器原图与工程记录一致（尺寸 + 8 位量化像素摘要）；一个工程只能保存同一张原始照片的编辑，不能用不同照片的编辑器覆盖工程。
- 节点反序列化只接受注册表中已登记的类型；恢复前通过当前 `ContentGuard` 重新检查全部历史节点。
- `delete_project(project_id, delete_files=True)` 删除数据库记录（历史 / 导出记录级联删除）并默认删除工程工作目录；`delete_files=False` 只删记录、保留目录。该操作不可恢复。
- 数据库结构版本通过 `PRAGMA user_version` 管理（当前为 1）；打开更高版本数据库会抛 `StorageError`，不会尝试降级写入。

**当前限制**：

- `ProjectManager` 每个实例持有一个 SQLite 连接，不是线程安全的，也不支持多进程并发写；未实现锁 / 冲突合并。
- 数据库未加密；工程目录中原始图片与蒙版是明文件。
- 导出记录保存绝对路径，移动成片文件后记录不会自动更新；不监视外部文件变化。
- 篡改检测覆盖原图文件与蒙版内容摘要、历史 / 审计结构；若有人直接改写 SQLite 中仍然合法的 JSON（例如修改参数或删改审计条目），当前没有签名 / 哈希链可证明其被篡改。
- 没有用户身份、权限或审批流；内容策略由创建 `ProjectManager` / `Editor` 时的 `ContentGuard` 决定，不随工程保存策略配置。

### 6.8 Agent 工具调用协议（第五阶段）

- **工具定义**：`ToolSpec(name, description, parameters, handler, read_only, requires_confirmation, category)`；`parameters` 是顶层为 object 的受控 JSON Schema 子集。注册时校验工具名（`^[a-z][a-z0-9_]{1,63}$`）、描述、schema 与标志；`read_only=True` 与 `requires_confirmation=True` 互斥。schema 使用自研校验器（`validation.py`），支持 object / array / string / number / integer / boolean / null、`properties` / `required` / `additionalProperties(bool)` / `items` / `enum` / 数值范围 / 字符串长度与正则 / 数组长度 / `default`；出现 `$ref` / `anyOf` / `oneOf` 等未支持关键字会在注册时直接拒绝，避免约束被静默忽略。
- **调用载荷**：`parse_tool_calls()` 接受 OpenAI / DeepSeek 的 `tool_calls` 列表、含 `tool_calls` 的聊天消息字典、单个调用字典（`{"name","arguments"}` 或 `{"id","type":"function","function":{...}}`）及空列表；`function.arguments` 支持 JSON 字符串或对象；解析结果做严格 JSON 规范化（元组 → 列表，拒绝 NaN / 无穷大与非 JSON 值）；重复的非空调用 id 会被拒绝。格式损坏在解析阶段抛 `ToolCallError`；工具级错误不抛异常。
- **执行顺序**：按调用出现顺序执行（`execute_calls` / `handle_tool_calls`）；单个失败不会中止后续调用。每个调用依次：查找工具 → 顶层可选 `null` 视为省略 → JSON Schema 校验 → 确认门控 → 调用 handler → 校验返回值可严格 JSON 序列化 → 返回 `ToolResult`。未知工具、参数错误、未确认、内容守卫拒绝或 handler 异常都会变成 `ok=False` 的结构化结果。
- **错误码**：`tool_not_found`、`invalid_arguments`（schema 校验或目录 / 蒙版 / 节点 / 枚举 / 范围错误）、`confirmation_required`、`content_policy_denied`（`ContentPolicyError`）、`execution_error`（其他 handler 异常，含 `SourceOverwriteError` 等）、`invalid_tool_call`（仅解析阶段）、`invalid_tool_definition`（注册阶段）。`ToolResult.error` 携带 `code / type / message`；工具消息 content 是包含 `tool / ok / result / error` 的严格 JSON。
- **确认门控**：`export_image`、`export_project`、`delete_project` 标记 `requires_confirmation=True`。`confirmed=False`（默认）时不调用 handler，返回 `confirmation_required`，不写文件 / 不删工程；`confirmed=True` 只表示宿主 / 用户已授权，工具层不弹窗、不做交互确认。`execute_calls(...)` 的 `confirmed` 是整批开关；若需逐个审批，应逐个 `execute_call`。`export_image` 也不能覆盖原图（由 `Editor.export` 的 `SourceOverwriteError` 保护，错误在工具结果中返回）。
- **编辑工具语义**：`add_adjustment` 省略参数用默认值；`update_adjustment` 只更新给定字段（其余保留当前值），只允许同类型更新；`mask` 用 JSON 描述（矩形 / 线性渐变 / 径向渐变 / 多边形 / 画笔），由 `build_mask_spec` 转为不可变 `Mask`，尺寸自动取原图；`set_enabled` / `remove_adjustment` / `move_adjustment` / `set_mask` / `clear_mask` / `reset_editor` / `undo` / `redo` 直接映射 `Editor` 公开方法。所有编辑仍由 `Editor` 经过内容守卫并写入审计；工具层不绕过守卫，也不直接改像素。
- **返回值约定**：只读工具返回状态 / 分析 / 历史 / 审计；编辑工具返回新节点 id、当前历史位置、审计条数等，便于模型决定下一步；`get_history` 以当前历史位置为中心返回窗口，`get_audit_log` 返回最近 N 条并支持只看被拒尝试；`analyze_image` 可分析 `original` 或 `current`，可选直方图与提供器；`export_image` / `export_project` 返回绝对路径、SHA-256 等；`record_training_sample` 返回样本 id、split、节点类型与数据集索引路径。大型输出（`list_operations`、`analyze_image(include_histograms=True)`、审计 / 历史窗口）由模型按需选择，未做 token 预算裁剪。
- **工具目录与蒙版**：`list_operations` 从已登记操作生成（`operation_catalog()`），包含 11 种操作的参数 schema、范围、默认值、说明与 5 种蒙版 kind 字段；新增已登记操作若未补充工具参数 schema，`list_operations` 会报错而不是静默缺少（测试保证当前 11 种全覆盖）。`build_adjustment` 在 schema 校验后调用 `adjustment_from_dict` 并 `validate()`，因此核心层参数校验仍会执行；曲线 x 重复、曲线缺端点补全等语义与 Python API 一致。
- **安全边界**：工具层是**受信任代码的调用协议**，不是安全沙箱。内置工具只暴露非生成式操作与工程 / 训练记录；`ContentGuard` 是策略层，不做像素级结构取证，直接调用底层 `Pipeline` 或注册任意自定义 handler 仍可绕过。自定义工具由调用方负责审查；`confirmed=True` 的导出 / 删除路径应由宿主在确认前展示给用户；`delete_project` 会删除工程目录（原图副本与蒙版），不会删除成片与训练数据文件。工具返回 / 参数错误可能包含路径与内部错误信息，不应直接暴露给不可信远程用户。
- **未包含**：LLM 客户端、流式响应、对话管理、自动工具选择、重试 / 回退策略、并行工具执行、token 预算 / 截断、工具调用审批 UI、审计里的工具调用来源（当前只记录编辑动作，不记录哪次 LLM 调用触发）；审美学习与训练也不包含。当前工具调用为单进程、非线程安全；调用期间不要并发修改同一 `Editor` / `ProjectManager`。工具层不提供跨文件 / SQLite 事务：例如 `export_project` 若在成片写出后数据库记录失败，文件可能已存在（工具返回错误）；`save_project` / `create_project` 等写入失败时也可能留下部分状态，需由宿主检查结果并处理。

### 6.9 内容真实性保护（当前阶段做到了哪一步）

- ✅ 不调用任何生成式模型；没有重绘、扩图、物体增删、几何变形、内容感知填充、天空替换等工具。
- ✅ 公开的编辑操作只有明暗 / 色彩 / 曲线 / HSL 调整与四种传统氛围 / 光照效果；全部作用在原始像素上。蒙版只是权重；辉光来自图像自身亮部；薄雾是程序噪声权重与颜色叠加；空气透视是纵向代理混合。
- ✅ 原图对象只读；导出路径不能与原图相同（路径别名与已存在硬链接也受保护）；创建工程只复制 / 保存原图副本，不修改源文件。
- ✅ `ContentGuard` 在 Editor 与 ProjectManager 入口默认拒绝未登记、结构性、生成式操作；被拒尝试不会改变节点 / 历史 / 渲染结果，但会留下 `allowed=False` 审计记录。
- ✅ 只追加审计记录每次操作的动作、节点、操作类型、类别、效果类别、参数、作用区域与允许状态；随工程保存并可恢复；撤销 / 重做不会删除审计。
- ✅ 操作历史记录动作、参数、顺序与蒙版；训练数据记录器只读原图、复制原图字节，不修改原图；工程加载校验原图 / 蒙版摘要与历史 / 审计结构。
- ✅ 分析器与训练记录器显式校验输入 / 输出与 JSON 合法性；不静默吞掉提供器或数据错误。
- ⚠️ 尚未实现：像素级 / 语义级结构变化检测、基于用户身份与授权区域的策略、审批流、防篡改审计账本；当前 `ContentGuard` 是基于注册表与操作元数据的策略层，审计可被数据库写权限修改。详见 6.6 与 6.7 的限制说明。

### 6.10 历史记录

- 历史是 `HistoryEntry(action, timestamp, nodes)` 时间线；`nodes` 是完整不可变节点快照（调整 / 效果、参数、enabled、可选蒙版）。
- 撤销 / 重做只移动索引；修改参数、启停、设置 / 替换 / 移除蒙版、重排后都从原图重新渲染，结果可复现。
- 撤销后做新编辑会删除重做分支。
- 历史在 `Editor` 内存中；通过 `ProjectManager.save_editor` / `create_project` 保存到 SQLite 后，可连同重做分支与当前索引完整恢复（`Editor.restore` / `History.from_entries`）。审计日志独立于历史，不随撤销回退。
- 训练数据集记录的是**记录时刻**的编辑状态，不会随后续撤销改变（已成片、已保存的样本不受影响）；完整撤销历史请从工程库读取。

### 6.11 图像 I/O 细节与当前限制

- 读取：OpenCV 解码，转为 float32 sRGB；OpenCV 默认按 JPEG EXIF 方向调整像素方向（开发中实测过 orientation=6 的 JPEG），但**导出不保留 EXIF / ICC / XMP 元数据**。
- 色彩：仅支持 sRGB 编码与 Rec.709 亮度权重，不做 ICC 色彩管理；广色域照片按 sRGB 数值处理。
- 位深：可读取 8 / 16 位；内部 float32；成片导出固定 8 位；蒙版保存 16 位灰度。训练样本与工程的原图在可复制时保留原始文件，成片为 8 位 PNG。
- 格式：成片支持 JPG/JPEG、PNG、TIFF、BMP、WebP；不解析 RAW、HEIF/AVIF、GIF；多页 TIFF 不逐页处理。
- 编辑器、数据集记录器与工程管理器都不是线程安全的，也未做多进程写入协调。
- 高光余量只在单次渲染内部保留，最终裁剪并量化为 8 位；当前不是 HDR / RAW 工作流。
- 分析中的锐度 / 噪声是启发式指标，受分辨率、内容、压缩影响，不应当作绝对质量结论；冷暖 / 主色相 / 饱和度也只是统计描述。
- 训练数据仅提供记录与接口，不包含训练算法、标签质量审核或数据清洗工具；工程存储不包含云同步或数据库加密。
- 内容守卫的判定基于操作类型与声明元数据；直接调用底层 `Pipeline` / `AdjustmentNode` 可绕过守卫（仅应作为内部渲染 / 测试 API）。
- 工具调用层与 `Editor` / `ProjectManager` 同进程、非线程安全；它不是安全沙箱，也不限制自定义 handler 的行为。`list_operations`、`analyze_image(include_histograms=True)`、完整历史 / 审计输出未做 token 预算，接入 LLM 时应按需选择参数或截断；工具错误信息可能包含本地路径与内部异常文本。

### 6.12 算法与性能优化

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
   - 不需要修改 `Pipeline`、`History` 或 `Editor`，自动获得蒙版、局部化、撤销 / 重做、序列化、审计和训练样本支持；
   - 只要 `category` 与 `effect_family` 在默认策略允许集合内（`adjustment/effect`、`tone/color/atmosphere/light`）且通过注册表登记，默认内容守卫会自动允许；结构性 / 生成式操作不应注册，即使注册也会被默认守卫拒绝。

2. **接入未来训练好的分析模型**
   - 实现 `AnalysisProvider`（`name` + `analyze(image) -> Mapping`），通过 `ImageAnalyzer(providers=[...])` 使用；
   - 如需把模型输出写进训练数据，把带提供器的分析器传给 `TrainingDataset(root, analyzer=...)`，或显式传入 `analysis=report`。

3. **接入未来训练好的蒙版 / 分割模型**
   - 实现 `MaskProvider.predict(image, subject) -> Mask`；通过 `MaskManager.from_provider` 获得蒙版；
   - 分割结果仅作为蒙版权重，原图内容不被模型改写。

4. **接入未来训练好的参数建议模型**
   - 实现 `AdjustmentRecommender.recommend(image, analysis=None) -> Sequence[AdjustmentProposal]`；
   - 建议只包含 `Adjustment / VisualEffect` 与可选蒙版；可由调用方校验后在内容守卫和用户授权下应用到 `Editor`（第五阶段提供了工具调用接口，但自动推荐 / 审美学习尚未实现）。

5. **训练数据与工程桥接**
   - `TrainingDataset` 的 JSONL 与文件目录可直接供训练脚本读取；`TrainingSample.to_dict / from_dict` 提供稳定的 `schema_version="1.0"`；
   - `ProjectManager.export_training_sample(project_id, dataset, ...)` 可把已保存工程的当前编辑状态导出为训练样本；完整工程历史与审计仍在 SQLite 工程库中；
   - 训练脚本、模型、训练循环由使用者自行实现；本仓库不包含训练代码或权重。

6. **内容策略与工程存储**
   - `ContentGuard(allowed_categories=..., allowed_effect_families=..., allow_structural_changes=..., allow_generative_edits=...)` 可按产品策略收紧 / 配置；`Editor(image, guard=...)` 与 `ProjectManager(root, guard=...)` 接受自定义策略；
   - 工程的保存 / 加载接口集中在 `ProjectManager`；历史恢复通过 `Editor.restore` + `History.from_entries`。后续若扩展存储后端，应保持 `ProjectInfo / ExportRecord / 训练样本` 的字段兼容。

7. **接入 LLM 或自定义 Agent 编排（第五阶段接口已就绪，LLM 本身未接入）**
   - 用 `AgentToolbox(editor, analyzer=..., project_manager=..., dataset=...)` 绑定会话；`openai_tools()` 得到 OpenAI / DeepSeek 兼容 `tools` 数组；把模型返回的 `tool_calls`（或含 `tool_calls` 的消息）交给 `parse_tool_calls()` / `handle_tool_calls()` / `execute_calls()`，再用 `ToolResult.to_openai_tool_message()` 回填下一轮消息；
   - 推荐宿主循环：把 `tool_schemas()` 中 `requires_confirmation=True` 的工具调用展示给用户并取得许可后，再用 `confirmed=True` 单独执行；只读 / 普通编辑工具按模型请求执行即可（编辑仍写入审计、可撤销）；
   - 扩展工具：`toolbox.registry.register_tool(...)` 注册自定义工具（自己负责 handler 的安全性与幂等性）；扩展操作：在 `ai_photography/agent/catalog.py` 为新的已登记操作补充参数 schema，并更新 `tests/test_agent_tools.py` 的目录覆盖断言；
   - **不在本仓库**：LLM 客户端、对话 / 记忆管理、自动工具选择、审美学习、训练循环与权重；是否以及如何调用 LLM、如何提示模型、如何审批确认由未来接入层 / 使用者决定。

### 7.2 路线图

| 阶段 | 状态 | 内容 |
| --- | --- | --- |
| 第一阶段 | ✅ 已完成 | 图像 I/O、曝光 / 对比度 / 饱和度、非破坏性流水线、历史、导出、CLI、示例、测试 |
| 第二阶段 | ✅ 已完成 | 蒙版系统、局部调整、白平衡 / 高光阴影 / 曲线 / HSL、`MaskProvider` 预留接口 |
| 第三阶段 | ✅ 已完成 | 基础图像分析、`AnalysisProvider`、非生成式氛围 / 光照效果、统一训练样本与 JSONL 数据集、算法 / 性能优化 |
| 第四阶段 | ✅ 已完成 | `ContentGuard` 非生成式权限与只追加审计、SQLite 工程数据库、项目创建 / 保存 / 加载 / 删除、完整历史与蒙版恢复、导出记录、工程 → 训练样本导出桥 |
| 第五阶段 | ✅ 已完成 | AI 工具调用接口：`AgentToolbox` / `ToolRegistry`、JSON Schema 参数校验、OpenAI-compatible 工具清单与 `tool_calls` 解析、结构化错误与确认门控、工程 / 训练记录工具、`main.py tools` 与模拟工具调用示例（不接 LLM） |
| 后续阶段 | 计划中 | LLM 实际接入与自动 Agent 编排（可选）、个人审美学习（**按用户安排靠后**）、可选语义分析 / 蒙版 / 参数建议模型接入（只分析与建议，不生成重绘）；继续优化黄金时刻等较重的效果、更多基础氛围效果（轮廓光 / 光束 / 物理体积雾等）、更精细的局部色调映射与色彩管理；像素级结构检测、授权区域 / 多用户权限、防篡改审计与工程同步 |

> 第五阶段完成的是**工具调用接口**，不包含 LLM 客户端、自动编排或审美学习；这些与模型训练一样，当前没有对应公开 API 或占位模块。训练数据、工程与训练样本桥接已经可用；**模型训练本身由使用者自行实施**，本仓库不包含训练脚本、训练循环或模型权重。

---

## 8. 测试覆盖

当前测试位于 `ai_photography/tests/`，共 **247 个**：

- `test_colorspace.py`：sRGB 传递函数、扩展高光、往返精度；
- `test_image_io.py`：`ImageData` 不可变性、8/16 位读取、PNG 往返、格式转换、灰度、透明通道、异常路径、禁止覆盖原图；
- `test_adjustments.py`：基础调整、参数范围、注册表、序列化、不变性、曝光线性光往返；
- `test_adjustments_stage2.py`：白平衡、高光与阴影、曲线、HSL 的公式、校验、选择性、扩展高光、JSON 往返；
- `test_analysis.py`：直方图、影调 / 色彩 / 质量统计、边界图像、严格 JSON、分析提供器成功与失败路径；
- `test_effects.py`：空气透视、薄雾、柔光辉光、黄金时刻的公式 / 确定性 / 参数校验 / 蒙版与历史集成 / 降采样路径；
- `test_content_guard.py`：默认允许 / 拒绝策略、可配置类别与效果类别、结构性 / 生成式 / 未登记操作拦截、Editor 全操作审计字段（参数 / 区域 / 类型）、被拒尝试、`Editor.restore` 重新校验、审计结构与序号；
- `test_storage_projects.py`：工程创建 / 保存 / 加载完整历史与重做分支、审计与蒙版恢复、原图复制（PNG / JPEG / 内存原图）、蒙版清理、导出记录与状态保存、工程 → 训练样本桥接、原图 / 蒙版 / 历史 / 审计 / 索引篡改检测、内容守卫加载校验、删除与生命周期错误；
- `test_training_dataset.py`：统一格式校验与往返、JSONL 数据集记录、产物哈希与蒙版去重、重复 id / 非法输入、坏索引行、模型接口预留；
- `test_agent_tools.py`：JSON Schema 子集校验与 schema 定义校验、ToolSpec / ToolRegistry 注册与元数据、OpenAI / 简化 `tool_calls` 解析与坏载荷、成功 / 校验失败 / 未知工具 / 异常 / 守卫拒绝 / 不可序列化返回等结构化结果、`ToolResult` 消息格式、确认门控与批处理、11 种操作目录与默认值一致性、5 种蒙版 JSON 构建与错误、16 个基础工具的完整编辑 / 历史 / 审计 / 分析 / 导出流程（含源文件保护）、受限内容策略下的 `content_policy_denied`、工程 / 训练记录工具与确认、自定义工具注册、分析提供器注入；
- `test_pipeline.py`、`test_history.py`、`test_editor.py`：节点顺序 / 启停 / 裁剪、历史、编辑器操作与导出保护；
- `test_masks.py`、`test_local_editing.py`：蒙版创建 / I/O / 提供器适配、局部渲染与蒙版生命周期；
- `test_cli.py`：`edit`（基础 + 第二阶段 + 第三阶段效果）、`demo`、`analyze`（文本 / JSON / 错误）、`tools`（文本 / 中立 JSON / OpenAI tools JSON）、曲线解析、五个阶段示例脚本（含工程工作流、工具调用模拟与训练样本记录）。

运行：

```bash
python -m unittest discover -s ai_photography/tests -t . -v
```
