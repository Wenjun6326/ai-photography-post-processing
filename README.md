# AI Photography Post-Processing

**真实照片，真实后期。** · Real photos, real post-processing.

![version](https://img.shields.io/badge/version-0.12.1-2f6f4e?style=flat-square)
![tests](https://img.shields.io/badge/tests-373%20passing-2f6f4e?style=flat-square)
![non-generative](https://img.shields.io/badge/non--generative-no%20diffusion-8a5a2b?style=flat-square)
![cpu](https://img.shields.io/badge/CPU%20only-no%20GPU-44546a?style=flat-square)
![deps](https://img.shields.io/badge/deps-3%20%C2%B7%20numpy%20opencv%20rawpy-44546a?style=flat-square)
![python](https://img.shields.io/badge/python-3.11%2B-3776ab?style=flat-square)

一个**非生成式、非破坏性**的真实照片后期系统：像一位克制、可解释的摄影后期师那样读图、给方案、调整、局部处理、检查结果——而不是让扩散模型把你的照片重画一遍。

没有提示词，没有生成式重绘，没有 LLM，没有训练循环与模型权重。原始照片始终只读；每一次调整都是可撤销、可停用、可检查的节点；所有算法在本地 CPU 上运行。它既是一套可编程的后期引擎、一个本地 Web 调色台（Studio），也是一份诚实的边界声明：**哪些事它不做，写在这里，也写在代码里。**

> 19 种操作 / 效果（9 调整 + 10 效果） · 9 个风格预设 · 7 个子风格配方 · 52 项风格度量 · 30 个 Agent 工具 · 0 个生成式模型

![Studio 本地调色台：Before/After 对比、处理节点与风格度量（合成演示图，非真实照片）](docs/images/studio-overview.png)

<p align="center"><sub>Studio 本地调色台 · 合成演示图（<code>examples/output/demo_synthetic_source.jpg</code>），非真实照片、非用户照片</sub></p>

[快速开始](#快速开始) · [Studio](#studio) · [核心能力](#核心能力) · [真实性与边界](#真实性与边界) · [架构](#架构) · [质量与验证](#质量与验证) · [文档地图](#文档地图) · [路线图](#路线图)

---

## 为什么值得信任

- **真实**：只做曝光、色彩、影调、清晰度、光色与已有区域的局部处理；不换天、不造物、不走样。清晰度严格仅正向——不做假景深、失焦恢复或细节生成。
- **可逆**：原图只读；历史、蒙版、审计与工程可恢复；成片另存，永不覆盖原图；Studio 导出默认不覆盖已有文件、且只能写进配置的导出目录。
- **可解释**：每个节点都是普通参数；风格 / 子风格展开为普通节点或按需生成蒙版；52 项度量只是代理量，`pass` 不是审美判决。
- **本地**：CPU 运行，运行依赖只有 3 个；Studio 零前端构建、无 CDN、无外链、无遥测；照片不出本机。
- **诚实**：未实现的能力不伪造；没有参考集校准 JSON 就显示“未校准”；没有分割模型就不猜建筑 / 人物；快速预览只用于拖动，成片与导出始终走全尺寸。

---

## 快速开始

**环境**：Python ≥ 3.11；普通 CPU 即可，无需 GPU、无需 Node.js / npm。运行依赖只有 `numpy`、`opencv-python-headless`、`rawpy`（相机 RAW）；SQLite 与本地 HTTP 服务使用 Python 标准库。

```bash
git clone https://github.com/Wenjun6326/ai-photography-post-processing.git
cd ai-photography-post-processing

# 1) 安装
python -m pip install -r requirements.txt

# 2) 生成 1200×800 合成演示图并跑通完整编辑链路（写入 examples/output/）
python main.py demo

# 3) 打开本地 Studio 调色台：浏览器访问 http://127.0.0.1:8765，在左侧输入本地图片路径加载
python main.py studio
python main.py studio examples/output/demo_synthetic_source.jpg    # 也可启动时预加载
python -m ai_photography.studio.launcher                           # 一键启动：端口占用时自动换端口，就绪后打开浏览器

# 4) 运行全部测试（无需 pytest / 网络 / GPU）
python -m unittest discover -s ai_photography/tests -t .
```

常用命令（均在仓库根目录执行；具体参数见 `python main.py <命令> --help`）：

```bash
# 基础调整：曝光 / 对比度 / 饱和度（原图只读；--bit-depth 16 需 PNG/TIFF）
python main.py edit 输入.jpg 输出.jpg --exposure 0.35 --contrast 0.12 --saturation 0.18

# 风格预设：9 个（natural / vivid / rich / golden / cinematic / airy / dramatic / filmic / mono）
python main.py looks
python main.py style 输入.jpg 输出_mono.png --look mono --bit-depth 16

# 子风格一键配方：7 个全部可直接套用；自动按需调用蒙版
python main.py substyle list
python main.py substyle apply mono_quiet 输入.jpg 输出_mono_quiet.png --bit-depth 16
python main.py substyle apply clarity_asymmetry 输入.jpg 输出_clarity.png --mask 应更清晰区.png

# 自动蒙版与局部规划：先看计划，再出片
python main.py auto 输入.jpg --dry-run --mask-dir build/auto_masks
python main.py auto 输入.jpg 输出_auto.jpg --mask-dir build/auto_masks

# 分析与体检 / 校准检查
python main.py analyze 输入.jpg
python main.py substyle profile 输入.jpg --json
python main.py substyle calibrate mono_quiet build/references/mono_quiet --output build/calibrations/mono_quiet.json
python main.py substyle check mono_quiet build/calibrations/mono_quiet.json 输出_mono_quiet.png
```

- **参考图与校准 JSON 由使用者本地提供**：仓库不下载、不转载任何参考作品，也不内置“已校准”结果。没有本地校准文件时，Studio 与 CLI 会如实显示未加载 / 未校准，不会伪造通过。
- **成片始终另存**：导出路径不能与原图相同（含路径别名与硬链接检查）；工程只复制原图副本，不修改源文件。
- **本地验证产物不入库**：`build/` 已被 `.gitignore` 忽略；用户照片、参考图、校准 JSON、临时输出都只留在本机。

---

## Studio

`python main.py studio` 启动一个**零构建、单页、仅本机**的本地调色台：Python 标准库 HTTP 服务 + 原生 HTML/CSS/JS，无 npm、无 CDN、无外链、无遥测。照片与工程只在本机处理。

- **路径加载，不是上传服务**：在左侧输入本机照片路径加载（或启动时带图片）。Studio 是**本地信任工具**——没有登录 / token / 多用户隔离；能打开页面的人即可读本机路径、写导出目录。只在可信本机或可信局域网使用。
- **风格基底**：7 个子风格（`apply_substyle`，自动按需生成蒙版与节点）、9 个风格预设（`apply_look`）或自动蒙版（`apply_auto_plan`，可强制黑白 / 选黑白滤镜）。切换基底自动替换旧 `style:*` 节点，保留手工节点。
- **Before / After**：原图 / 结果对比条，可开关半透明蒙版叠图并调透明度；预览是 1024px 长边代理，成片导出始终走全尺寸原图。
- **快速预览 + 正式提交**：拖动节点滑块时走 `fast` 快速预览（320px 短边、JPEG、不含 52 项度量 / 校准检查、不写历史 / 审计）；松手 `commit` 时经 `Editor` 正式写入一次，并回到 1024px 完整预览 + 度量 / 校准面板。
- **归一化画笔蒙版**：在预览画布上拖动绘制，坐标与半径按 `[0,1]` 归一化；目标可选 `defined_region`（应更清晰区域）或当前选中节点；可调羽化、清除。套回全尺寸原图不偏。
- **节点与历史**：启停、删除、添加节点、撤销 / 重做 / 恢复原图；每个节点按参数 schema 渲染滑块，参数修改先预览、松手提交。
- **度量与体检**：实时展示 52 项 `StyleProfile` 代理量摘要；在左侧加载本地校准 JSON（`--calibration` 或页面输入路径）后运行双层软 IQR 检查（场景准入 / 后期可调、`deviation_score`）；未加载时如实提示，不伪造。
- **A/B 候选与训练导出**：保存 2–4 个同原图候选（各带预览快照），1–5 星评分并排定名次，一键导出带 `comparison_group_id` / `candidate_rank` 的 `TrainingSample 1.1` 成对训练组。
- **工程与导出**：工程存入本地 SQLite（完整历史、蒙版、审计、导出记录）；成片支持 8-bit JPG/PNG 与 16-bit PNG/TIFF，全尺寸渲染，默认写到 `build/studio_exports/`（`--export-dir` 可改），默认不覆盖已有文件，永不覆盖原图。
- **仅本机**：默认只绑定 `127.0.0.1`；显式 `--host 0.0.0.0` 才开放局域网并打印访问提示（Studio 无 TLS、无 token；仅限可信网络）。
- **Windows 一键包**：`WriteCould-Studio-Windows.zip` 免装 Python；双击后绑定本机、端口占用时自动换端口、就绪后打开浏览器。买家说明见 [docs/studio-quickstart-zh.md](docs/studio-quickstart-zh.md) / [docs/studio-quickstart-en.md](docs/studio-quickstart-en.md)。WriteCould 是按照片自适应的调色引擎，用来形成个人风格，不是固定滤镜包。

![子风格基底、52 项度量与校准检查（合成演示图，非真实照片）](docs/images/studio-substyle-check.png)

完整用户手册、HTTP API、信任模型与限制见 **[docs/studio.md](docs/studio.md)**；性能方法与实测数字见 **[docs/performance.md](docs/performance.md)**。

---

## 核心能力

| 模块 | 真实能力 |
| --- | --- |
| 非生成式编辑 | 19 种已登记操作 / 效果：9 种调整（曝光、对比度、高光与阴影、白平衡、饱和度、OKLab 自然饱和度、RGB / 通道曲线、HSL、黑白通道混合 `bw_mix`）+ 10 种效果（胶片柔调 `filmic_tone`、仅正向清晰度 `clarity`、OKLab 冷暖分离 `split_tone`、程序化阳光 `sunlight`、已有天空色调 `sky_tone`、植被增强 `foliage`、黄金时刻、柔光辉光、薄雾、空气透视）。全部为传统像素运算，支持蒙版，不生成 / 增删内容。 |
| 真实性与高光 | 中间节点保留 `>1.0` 超白高光余量，仅最终渲染裁剪到 `[0,1]`；高光回收与局部压暗因此真实有效。`clarity` 只做正向保边微对比，不做假景深、失焦恢复或细节生成。 |
| 风格系统 | 9 个确定性预设（`natural / vivid / rich / golden / cinematic / airy / dramatic / filmic / mono`）× 力度 `[0,1.5]` × 6 维偏好，全部展开为普通可撤销节点；第七阶段起以 `FilmicToneEffect` + OKLab `VibranceAdjustment` 为影调与色彩基底，避免死黑、硬截断与油腻高光。 |
| 参考驱动的子风格 | 9 个视觉参考来源 → 7 个子风格 ID（`mono_quiet`、`mono_light_street`、`color_reflective_layers`、`clarity_asymmetry`、`night_cold_warm`、`night_cyan_orange`、`complex_color_layers`）；全部具备确定性非生成式配方（`recipe_available`），按需调用自动蒙版、清晰度与冷暖分离；切换基底时按 `group` 替换旧 `style:*`，不重复堆叠。 |
| 度量与双层校准 | 52 项可解释代理量（影调 19 / 清晰度 15 / 色彩 18）；`substyle-calibration/1.1` 兼容 `1`，区分**场景准入**与**后期可调**两层，给出分位数软区间与连续 `deviation_score`；`pass / fail / partial / unknown` 严格区分，缺蒙版不会伪装通过。**真实参考集校准 JSON 需使用者本地收集参考图后生成；仓库不内置校准结果。** |
| 蒙版与自动规划 | 矩形 / 线性渐变 / 径向渐变 / 多边形 / 画笔蒙版与 16 位 PNG/TIFF 读写；`HeuristicMaskProvider`（无模型：天空 / 植被 / 前景暗部；黑白只用暗部前景）+ `DirectoryMaskProvider`（外部模型 / 手工蒙版）+ `AutoMaskPlanner` / `AutoEditPlan`；建筑 / 人物不猜，缺失即跳过并给出提示。**无内置语义分割模型。** |
| 输入 / 输出 | 8 / 16 位 JPG、PNG、TIFF、WebP、BMP；相机 RAW（`.dng/.arw/.cr2/.cr3/.nef/.raf/.orf/.rw2`，经 `rawpy` 16 位解码）；内嵌 Display P3 / Adobe RGB ICC 自动转 sRGB；16-bit PNG / TIFF 无损成片导出；不写回原图、不保留 EXIF / XMP。 |
| 非破坏性与可追溯 | 不可变节点快照历史（含蒙版）、撤销 / 重做 / 启停 / 改参 / 重排；`ContentGuard` 在编辑入口拒绝未登记 / 结构性 / 生成式操作；只追加 `AuditLog` 记录每次操作（含被拒尝试）；SQLite 工程保存完整历史、蒙版、审计与导出记录，加载时校验原图 / 蒙版摘要与结构。 |
| Agent 工具层 | 30 个 OpenAI-compatible 工具（23 基础 + 6 工程 + 1 训练记录）：编辑、风格、自动蒙版、子风格、度量 / 校准检查、分析、历史、审计、导出、工程与训练记录；自研无依赖 JSON Schema 子集校验；导出 / 删除等破坏性操作需 `confirmed=True`。**不接 LLM、不发网络请求、不做自动编排。** |
| 训练数据 | `TrainingSample 1.1`（向后兼容 `1.0`）：节点、蒙版角色 / 来源、`substyle_id`、52 项 `style_profile`、`comparison_group_id`、`candidate_rank`；`TrainingDataset.add_comparison_group` 与 Studio A/B 候选一键导出成对偏好组。**不含训练循环、模型权重或审美学习。** |
| 本地 Studio | 路径加载、零构建单页；7 子风格 / 9 预设 / 自动蒙版；Before/After；归一化画笔；节点滑块（320px 快速预览 + 1024px 完整预览 + commit）；52 项度量与本地校准检查；A/B 候选训练导出；工程存取；8/16-bit 导出；导出目录限制与防覆盖。 |
| 可裁剪架构 | 可选功能包（子风格、Agent、工程存储、训练数据、自动蒙版、启发式蒙版、Studio）经惰性导入解耦：删掉后核心仍可导入、编辑、导出并跑核心测试；全功能安装保持全部能力。复现脚本 `scripts/lean_core_check.py`，数字与边界见 [docs/lean-core.md](docs/lean-core.md)。 |

---

## 真实性与边界

**它做什么**：在**已有像素**上调整曝光、色彩、影调、对比、白平衡、高光 / 阴影、自然饱和度、曲线、HSL、黑白通道混合；做仅正向的局部清晰度与冷暖分离；用程序化光照 / 已有天空色调 / 已有植被增强改善氛围；用蒙版把上述效果限制在已有区域；用风格与子风格配方组合它们；用度量与校准检查帮助判断结果是否落在参考观测范围内。

**它不做什么**（不是“暂未开放”，而是当前原则下明确不做）：

| 不做 | 说明 |
| --- | --- |
| 生成式重绘 / 扩图 / 内容感知填充 | 没有扩散模型、没有提示词、没有生成内容。 |
| 增删 / 移动 / 替换物体，改变身份、结构、纹理 | 不“把树变好看”为生成新树；不删除路人；不做几何变形。 |
| 换天、造云、凭空添加太阳实体 | 只有对已有天空的色调处理与程序化光照叠加，不绘制太阳圆盘或云层。 |
| 假景深、背景虚化、失焦恢复、超分、细节生成 | 清晰度严格仅正向 `0..1`；不模糊、不恢复不存在的细节。 |
| LLM 对话 / 自动 Agent 编排 / 审美学习 / 模型训练 | 不接 LLM；工具层只做校验、执行、确认门控与结果回填；训练由使用者在外部自行实施。 |
| 内置语义分割 / 主体识别模型或权重 | 启发式只覆盖天空 / 植被 / 前景暗部；建筑 / 人物 / 精细蒙版需外部模型或手绘蒙版。 |

**尚未实现（如实列出，保留在文档里）**：

- **真实参考集校准结果**：仓库不下载 / 不转载参考作品；7 个配方是确定性启发式，`recipe_available` 不等于“已在真实参考集上验证”。请用本地 8–20 张 / 子风格运行 `substyle calibrate` 生成校准 JSON，再据失败案例微调。
- **内置分割模型 / 分析模型 / 参数推荐模型**：`MaskProvider`、`AnalysisProvider`、`AdjustmentRecommender` 是接口；仓库只带启发式与外部蒙版目录路径。`AnalysisProvider` / `AdjustmentRecommender` 无内置实现。
- **LLM 客户端、对话循环、自动工具编排**：`AgentToolbox` 只负责“模型选好工具之后”的校验、执行、确认与回填。
- **训练脚本 / 模型权重 / 审美评分**：`TrainingSample 1.1` 与成对导出只为外部训练准备数据；`pass` / `deviation_score` 是统计代理，不是审美判决。
- **元数据保留 / HDR 合成 / 云同步 / 多用户**：不写回 EXIF / XMP / ICC；不做 HDR 合成、云同步、多用户隔离或防篡改账本（审计可被拥有数据库写权限的人修改）。
- **Studio 的边界**：单用户本地工具（无 TLS、无登录 / token、无上传、无多用户隔离、无公网加固）；路径加载与校准文件路径是**本地信任输入**；服务端是单线程 `HTTPServer`（全尺寸导出时其它请求等待）；预览是 1024px 代理近似，快速预览是 320px JPEG 近似；无模型推理；无自动审美选参；12MP 及以上全尺寸渲染较吃内存与时间。

**隐私与安全**：照片只在本机处理；运行时不发起网络请求、不上传、不下载参考作品；Studio 默认 `127.0.0.1`，显式 `--host 0.0.0.0` 才开放局域网并打印提示；导出只能写到 `--export-dir`（默认 `build/studio_exports`）内，默认不覆盖已有文件，永不覆盖原图；静态资源限定在 `studio/static/`；请求体上限 8 MiB。**它不是多用户 / 公网安全边界**：能访问页面的人可以用 `/api/load` 读取本机可读图片路径、用 `/api/export` 写导出目录——只在可信环境使用。

**参考作品与版权**：`substyles/references.py` 只保存公开账号 / 页面链接、账号类型与使用注意，不保存、不下载、不转载作品图像，也不按摄影师名字命名预设或复制具体作品；参考图版权归原作者，仅供使用者在本地做个人研究 / 训练准备。

---

## 架构

```text
                        入口层
        CLI (main.py)   Studio (main.py studio)   AgentToolbox (OpenAI tools)
              │                    │                         │
              └────────────────────┴─────────────────────────┘
                                   ▼
                          Editor（唯一公开编辑入口）
             ┌─────────────────────┼──────────────────────┐
             ▼                     ▼                      ▼
      ContentGuard           History（不可变快照）    AuditLog（只追加）
      （策略预检）            （含蒙版 / 重做分支）     （含被拒尝试）
             │
             ▼
   Pipeline ── AdjustmentNode(adjustment, mask, enabled, group)
             │
             ├─ adjustments/ (9)     effects/ (10)      core/oklab.py, colorspace.py
             ├─ masks/（几何 / 画笔；HeuristicMaskProvider / DirectoryMaskProvider）
             ├─ auto/（AutoMaskPlanner → AutoEditPlan → apply_auto_plan）
             ├─ looks/（9 预设）      substyles/（9 参考来源 → 7 配方 + 52 度量 + 双层校准）
             └─ ImageData（只读 float32）← load_image（RAW / ICC / 16 位）  → export（8/16 位）
                                   │
                                   ├─ ProjectManager（SQLite 工程：历史 / 蒙版 / 审计 / 导出）
                                   └─ TrainingDataset（TrainingSample 1.1：JSONL + 产物）
```

**Stage 12 的预览、提交与导出路径**：

```text
原图（只读）──► ProxyPreviewSession（长边 ≤1024 的预览副本 + 节点前缀缓存）
                     │  拖动滑块：preview_nodes / preview_adjustment（不写 History / Audit）
                     │  快速拖动：320px 快速会话 → JPEG（无 profile / check）
                     ▼
              松手提交：commit → Editor.set_adjustment / add_adjustment（一次历史 + 一次审计）
                     ▼
               完整预览：1024px PNG + 52 项度量 + 校准检查
                     ▼
               全尺寸导出：Editor.export(bit_depth=8|16)     工程：ProjectManager.save_editor
```

| 层 | 位置 | 职责 |
| --- | --- | --- |
| 编辑内核 | `ai_photography/core/` | `Editor` 公开 API、`Pipeline`、`AdjustmentNode`、`History`、`ImageData`、`proxy.py`、`oklab.py`、色彩空间与 I/O |
| 非生成式原语 | `adjustments/`、`effects/` | 9 调整 + 10 效果；冻结 dataclass + 不修改输入的 `apply` + 注册表；自动获得蒙版、历史、审计、训练记录 |
| 蒙版与规划 | `masks/`、`auto/` | 几何 / 画笔 / 提供器接口 / 启发式 / 外部目录；`AutoMaskPlanner` 按覆盖率阈值生成普通节点 + 蒙版 |
| 风格与约束 | `looks/`、`substyles/` | 9 预设与偏好；参考库、7 配方、52 度量、双层校准与 `check_substyle` |
| 真实性保护 | `protection/` | `ContentGuard` 默认只允许已登记的非生成式调整 / 效果；只追加审计。策略层，不做像素级结构取证 |
| 持久化与数据 | `storage/`、`training/` | SQLite 工程、原图副本、蒙版文件、完整性校验；`TrainingSample 1.1` 与成对组导出 |
| 工具接口 | `agent/` | 30 个工具的 JSON Schema、OpenAI-compatible 清单、`tool_calls` 解析、确认门控；不调用 LLM |
| 本地调色台 | `studio/`、`core/proxy.py` | `state.py` 状态机（加载 / 风格 / 蒙版 / 校准 / 候选 / 工程 / 导出 / 快速预览）；`server.py`（标准库 HTTP 路由）；零构建 `static/` |
| 入口 | `main.py`、`examples/`、`studio/launcher.py` | CLI（`edit / demo / analyze / tools / looks / style / auto / substyle / studio`）、一键启动器与各阶段可运行示例 |
| Windows 打包 | `packaging/`、`scripts/build_windows.ps1` | PyInstaller 独立目录包 `WriteCould-Studio-Windows.zip`（含 LICENSE 与中英快速上手）；`pyinstaller` 只在 `requirements-build.txt` |

**可选功能包与核心的边界**：`substyles/`、`agent/`、`storage/`、`training/`、`auto/`、`studio/`、`masks/heuristic.py + directory.py` 是可裁剪的可选切片；核心（`Editor`、`Pipeline`、调整、效果、几何 / 画笔蒙版、分析、I/O、风格预设、守卫 / 审计 / 历史）可独立运行。仓库已有惰性导入解耦与 `scripts/lean_core_check.py` 验证脚本；删除可选包后核心仍能编辑、导出并通过核心测试。数字、命令与限制见 **[docs/lean-core.md](docs/lean-core.md)**。

---

## 质量与验证

**自动化测试**：`python -m unittest discover -s ai_photography/tests -t .` → **373 个测试全部通过**（Stage 12 基线 352，自动调色 6 个，快速预览 4 个，惰性导入 5 个，Studio 一键启动 6 个）；`unittest` 标准库，无 pytest / 网络 / GPU / 模型依赖。测试不做易波动的时间断言，性能只记录在文档。

**快速预览性能（本机实测，合成 12MP 图）**：2026-12-23 复跑 `python scripts/bench_studio.py --runs 3 --full-runs 1`。改末尾冷暖节点的 320px 快速预览中位数 **16.5 ms**，清晰度后再改冷暖 **25.7 ms**，同参数缓存命中 **2.5 ms**；1024px 完整预览约 **649–809 ms**；松手提交 **821 ms**；全尺寸 9 节点渲染 **27.8 s**。快速预览相对全尺寸约 **1080–1680×**，相对 1024px 完整预览约 **31–39×**。口径与限制见 [docs/performance.md](docs/performance.md)。

**Stage 12 代码量（与旧 cloud Studio 对比）**：当前 `ai_photography/studio/` 共 7 个源文件、**3029** 行。对照工作树 `cloud/stage-10-11` 的旧 Studio 为 7 个源文件、**8437** 行。这是行数对比，不是功能等价声明。

**“剪掉一半还能跑”实验**：2026-12-23 复跑 `python scripts/lean_core_check.py --full-tests` 通过。生产 Python 加 Studio 静态资源从 **22942** 行降到 **8120** 行，删除 **64.6%**。裁剪后核心 **200** 项测试通过，全功能测试以当前套件为准。详见 [docs/lean-core.md](docs/lean-core.md)。

**浏览器 smoke**：2026-12-23 在本机打开 `http://127.0.0.1:8767/`。加载本地黑白建筑照后应用 `mono_quiet`，StyleProfile 死黑占比从 **0.343** 降到 **0.000**，并导出 1773×2364 PNG。随后加载合成演示图并应用 `filmic`。截图见 [docs/images/studio-overview.png](docs/images/studio-overview.png)，画面是合成演示图，不是用户照片。本地花照套 `filmic` 后，任一通道接近 1 的像素占比从 **0.197** 升到 **0.313**，高光比原图更顶。

**验证环境**：Windows 11（开发机）、Python 3.13.3、Intel i7-1360P（12 核 / 16 线程）、16 GB 内存、NumPy 2.3.3、OpenCV 4.13.0.92、rawpy（`opencv-python-headless`）；无 GPU。Linux / macOS / Jetson / 树莓派尚未实机验证，部署前请先跑测试并实测小图与目标格式。

---

## 文档地图

| 文档 | 内容 |
| --- | --- |
| [docs/studio.md](docs/studio.md) | **Studio 用户手册 + 技术参考**：启动 / 参数 / 界面导览 / 工作流 / HTTP API 路由表 / 快速预览与提交 / 归一化蒙版与 `ProxyPreviewSession` / 本地信任模型 / 隐私与存储 / 限制 / 排障 / Stage 11 配方与校准接入 |
| [docs/studio-quickstart-zh.md](docs/studio-quickstart-zh.md) · [docs/studio-quickstart-en.md](docs/studio-quickstart-en.md) | Windows 一键包买家说明：双击启动、自适应自动调色、画笔蒙版、RAW / 16-bit 导出、A/B 打分与风格度量 |
| [docs/performance.md](docs/performance.md) | **性能基准**：方法 / 环境 / 12MP 数据 / 快速预览口径与诚实限制 / 复现命令 / 导出耗时 / 与旧实现对比 |
| [docs/lean-core.md](docs/lean-core.md) | 可选功能包裁剪 / “剪半仍跑”实验：删除比例、剩余核心、核心测试与 CLI、导入时间、复现脚本与限制 |
| [docs/substyles.md](docs/substyles.md) | 参考库（9 来源）、7 个子风格与四类操作逻辑、52 项度量口径、`substyle-calibration/1.1` 双层软 IQR、配方与检查语义、局限 |
| [docs/auto-masks.md](docs/auto-masks.md) | 启发式 / 外部模型两条蒙版路径、`AutoMaskPlanner` 规则、覆盖率阈值、验证结果、已知局限 |
| [docs/research/perceptual-soft-looks.md](docs/research/perceptual-soft-looks.md) | 感知友好柔和写实调色的调研、算法依据、新旧指标与局限 |
| [README.en.md](README.en.md) | English overview（简版；详细文档以中文为准） |
| [HANDOFF.md](HANDOFF.md) · [NEXT_STEPS.md](NEXT_STEPS.md) · [PROGRESS.md](PROGRESS.md) · [CLAUDE.md](CLAUDE.md) | 交接、下一步执行计划、进度与长期工程规则（面向维护者 / 接手的代理） |
| [.cursor/skills/ai-photo-post-processing/SKILL.md](.cursor/skills/ai-photo-post-processing/SKILL.md) | 大白话实战手册：10 分钟上手、Studio 用法、常见任务、排雷、红线与交付清单 |
| [examples/](examples/) | 各阶段可运行示例：基础调整、局部蒙版、分析 / 风格、工程、工具模拟、自动蒙版、子风格 |

---

## 路线图

| 阶段 | 内容 |
| --- | --- |
| 1–3 | 非破坏性流水线、蒙版局部编辑、高光与阴影 / 曲线 / HSL、图像分析、氛围与光照效果、训练样本格式 |
| 4–5 | `ContentGuard` 与只追加审计、SQLite 工程、工程 → 训练桥；Agent 工具调用接口（不接 LLM） |
| 6–7 | 大胆但写实的风格预设与偏好、程序化阳光 / 天空色调 / 植被增强；感知柔化重做（`FilmicToneEffect`、OKLab `VibranceAdjustment`） |
| 8–9 | 自动蒙版与局部规划（启发式 + 外部模型）；9 个参考来源、7 个子风格、52 项度量、本地校准与检查 |
| 10–11 | 高光余量、16-bit 导出、ICC / RAW；`bw_mix`、仅正向 `clarity`、OKLab `split_tone`、`mono`；双层软 IQR 校准、7 个子风格配方 `recipe_available`、`TrainingSample 1.1`、30 个 Agent 工具、`substyle apply` |
| 12 | 归一化 `[0,1]` 蒙版与 `MaskManager.resize`；`ProxyPreviewSession` 1024px 代理 / 前缀缓存 / 暂态预览；本地零构建 Studio（路径加载、Before/After、画笔、节点、快速预览、校准检查、A/B 训练导出、工程、8/16-bit 导出）；可选包惰性解耦与“剪半仍跑”验证；快速预览与热点效果优化 |

**接下来**：

1. **真实参考集校准（使用者）**：每目标子风格收集 8–20 张本地参考图 → `substyle calibrate` → 用 p25 / p75、失败案例与 `deviation_score` 复核默认参数，再决定哪些指标进入训练约束。
2. **模型接入（使用者训练 + 接回）**：分割模型 → 实现 `MaskProvider` 或导出蒙版目录；参数推荐器 → `AdjustmentRecommender`；成对审美排序 → 读取 `TrainingSample 1.1` 的 `comparison_group_id` / `candidate_rank`。训练脚本与权重不在本仓库。
3. **更多实拍场景与基准**：人像肤色、夜景霓虹、雪景、强逆光、建筑细边缘；24MP / RAW 与 Jetson / 树莓派 CPU 基准；Studio 多用户 / 远程部署若要做，需要单独设计认证、TLS、并发与配额。
4. **LLM 编排 / 内容编辑**：`AgentToolbox` 已具备 30 个 OpenAI-compatible 工具，但接入真实 LLM 或放宽内容守卫做生成式内容编辑，都必须先取得维护者 / 使用者明确批准、单独改原则 / 守卫 / 审计 / 验证，不默认开启。

---

## 参与与许可

- **Issue / PR 欢迎**：发现 bug、暗病或明确可优化点，欢迎开 Issue 或提 PR。改动前请先读 [CLAUDE.md](CLAUDE.md) 与 [.cursor/skills/ai-photo-post-processing/SKILL.md](.cursor/skills/ai-photo-post-processing/SKILL.md)；保持 `unittest` 全绿，不破坏“真实、非生成式、非破坏性”的原则。
- **代码风格**：以清晰命名、完整类型注解、结构设计与真实测试表达意图；除必要说明外不写叙述性行内注释，不用 `# noqa` / `# pragma: no cover` 掩盖根因。
- **不提交**：用户照片、参考作品、`build/` 产物、密钥、`__pycache__`、本机路径。
- **许可**：本项目以 [MIT License](LICENSE) 发布（Copyright © 2026 Wenjun6326）。参考库中的账号 / 页面链接与作品版权归原作者所有；仓库不包含、不转载其作品图像。

<p align="center"><sub>真实照片，真实后期。 · Real photos, real post-processing.</sub></p>
