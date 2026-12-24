---
name: ai-photo-post-processing
description: 真实照片后期工程实战手册（ai-photography-post-processing）。用大白话指导调色、修画面硬伤（死黑、油腻、白边光晕、暗部色带、偏色）、RAW/16 位导出、黑白滤镜、清晰度、冷暖分离、7 个子风格配方与双层软校准、TrainingSample 1.1 成对训练数据，以及 Stage 12 本地零构建 Web 调色台（路径加载、快速预览、A/B 打分导出）的使用与排障。不管黑猫白猫，把照片修得真实好看、测试跑通就是好猫。
---

# 真实照片后期实战手册

> 一句话：**真实照片，真实后期**。不重画、不造假；每一步能反悔、能解释；修得好看、测试过、跑得动。
> 完整文档：`README.md`、`docs/studio.md`、`docs/performance.md`、`docs/substyles.md`、`docs/auto-masks.md`。

## 1. 这是什么 / 不是什么

- **是**：面向真实照片的**非生成式、非破坏性**摄影后期系统——调色、蒙版局部、自动蒙版、9 个风格预设、7 个子风格配方、清晰度与冷暖分离、双层软 IQR 校准体检、本地 Web 调色台（Studio）、训练数据导出、Agent 工具接口。
- **不是**：AI 图片生成器；不做生成式重绘、不换天、不造太阳实体、不增删物体、不造假景深；不接 LLM、不含训练循环或模型权重、不内置语义分割模型；不是审美评分器。
- **当前版本**：`0.12.0`。19 种操作/效果（9 调整 + 10 效果）、9 预设、7 个子风格（全部 `recipe_available`）、52 项度量、30 个 Agent 工具、352+ 测试（以最终冻结为准）；依赖只有 `numpy`、`opencv-python-headless`、`rawpy`，普通 CPU 能跑。

## 2. 10 分钟跑起来

```bash
python -m pip install -r requirements.txt
python main.py demo                         # 生成合成演示图，跑通编辑链路
python main.py studio                       # 启动本地调色台，浏览器打开 http://127.0.0.1:8765
python main.py studio examples/output/demo_synthetic_source.jpg --port 8765
python -m ai_photography.studio.launcher    # 一键启动：端口占用自动回退，就绪后打开浏览器
python -m unittest discover -s ai_photography/tests -t .    # 全量测试（以最终数字为准）
```

Studio 是**路径加载**：在左侧输入本机照片路径（或启动时带图片），不是上传服务；默认只监听 `127.0.0.1`。

## 3. Studio 怎么用（Stage 12）

1. 左侧输入**本地图片路径** → “加载图片”；或从“本地工程”选择并加载已有工程。原图只读，不会被改写。
2. 选**风格基底**：7 个子风格（`apply_substyle`，自动按需生成蒙版与节点）、9 个预设（`apply_look`）或自动蒙版（`apply_auto_plan`，可强制黑白 / 选黑白滤镜）。切风格自动替换旧 `style:*` 基底，保留手工节点。
3. 中间看 **Before/After 对比**：拖对比条；可开关蒙版半透明叠图并调透明度。
4. 需要局部时开**画笔模式**：选目标（`defined_region` 应更清晰区域 / 当前选中节点蒙版）、半径（短边比例）与羽化，在图上拖动；归一化 `[0,1]` 坐标套回全尺寸原图不偏；可清除蒙版。
5. 右侧**节点列表**：启停、删除、撤销 / 重做 / 恢复原图；展开节点拖参数滑块——拖动只发`fast`快速预览（低频 320px JPEG，不写历史 / 审计），松手 `commit` 才正式写入一次并回到 1024px 完整预览 + 度量 / 校准面板。
6. **StyleProfile 摘要**（52 项代理量）与**双层软 IQR 检查**：先在左侧加载本地校准 JSON（如 `build/calibrations/mono_quiet.json`），再运行检查；没加载就提示未加载，**不伪造校准**。
7. 底部 **A/B 候选**：保存 2–4 个同原图候选，1–5 星评分并排定名次（`candidate_rank`），导出带 `comparison_group_id` 的 `TrainingSample 1.1`。
8. **导出成片**：8-bit PNG / JPG、16-bit PNG / TIFF，全尺寸原图渲染；默认写到 `build/studio_exports/`（`--export-dir` 可改），默认不覆盖已有文件，永不覆盖原图。
9. 默认只监听 `127.0.0.1`；`--host 0.0.0.0` 才开放局域网（终端打印访问提示）。**Studio 是本地信任工具**：没有登录 / token / 上传，能打开页面的人即可读本机路径、写导出目录；只在可信本机或可信局域网使用。

## 4. 常见任务：照做就行

| 想做什么 | 命令 / 入口 | 备注 |
| --- | --- | --- |
| 基础修图 | `python main.py edit 输入 输出 --exposure 0.35 --contrast 0.12 --saturation 0.18` | 不改原图；`--bit-depth 16` 需 PNG/TIFF |
| 风格预设 | `python main.py style 输入 输出 --look golden`；`python main.py looks` | `natural / vivid / rich / golden / cinematic / airy / dramatic / filmic / mono` |
| 子风格一键成片 | `python main.py substyle apply mono_quiet 输入 输出 --bit-depth 16` | 7 个子风格全部可套用；`clarity_asymmetry` 配 `--mask 应更清晰区.png` |
| 自动蒙版 | `python main.py auto 输入 --dry-run --mask-dir build/masks` | 先看计划；`--provider-dir` 接外部模型 / 手工蒙版；`--monochrome` 走黑白 |
| 照片体检 | `python main.py analyze 输入`；`python main.py substyle profile 输入 --json` | 直方图 / 影调 / 色彩 / 质量；52 项风格度量 |
| 校准与检查 | `python main.py substyle calibrate 子风格 build/references/子风格 --output build/calibrations/子风格.json`；`substyle check 子风格 校准.json 成片` | 参考图 8–20 张、多场景；退出码 0 pass / 2 fail / 3 partial|unknown / 1 错误 |
| 训练数据 | Studio A/B 导出；或 CLI `--dataset-dir` 记录样本 | `TrainingSample 1.1`，成对组带 `comparison_group_id` / `candidate_rank` |
| Agent 工具 | `python main.py tools 输入 --format openai` | 30 个工具；不接 LLM、不联网 |
| 改完代码 | `python -m unittest discover -s ai_photography/tests -t .` | `unittest`，不装 pytest |

## 5. 看到毛病怎么治（排雷速查）

| 毛病 | 大概率原因 | 怎么改最见效 |
| --- | --- | --- |
| 暗部黑成一团没细节 | 对比太硬，或没抬黑位 / 托阴影 | `filmic_tone` 抬 `black_lift` / `shadow_lift`；或用 `auto` / `mono_quiet` 局部托前景 |
| 画面油腻、橙红发荧光 | 全局饱和度太高、阳光/暖调叠太重 | 用 `vibrance` 自然饱和度（低彩多提、保暖色），压低 `golden_hour` / `sunlight` |
| 亮暗交界起白边 | 锐化或微对比在硬边上过猛、蒙版太生硬 | 用 `clarity`（保边 + 软膝）并给蒙版留羽化；别手写高斯锐化 |
| 夜景暗部全是花斑噪点 | 极暗阴影里强加清晰度 | 调高 `clarity.shadow_protection`，或先控暗部提亮 |
| 暗部原本鲜艳的颜色变脏 | 直接往所有暗部盖了蓝/青 | `split_tone` 保持较高 `chroma_protection`（默认 0.70；撞色场景 0.90） |
| 夜景天空 / 大暗部有条纹 | 8 位压缩导出 | 用 PNG/TIFF + `--bit-depth 16` |
| 画面灰蒙蒙、黑不下去 | 连续叠了多个风格基底 | 保持 `replace_existing_style=True`，切换基底自动替换旧 `style:*` |
| Studio 加载报错 | 路径不存在 / 格式不支持 / 没权限 | 用本机绝对路径或项目相对路径；支持 JPG/PNG/WebP/BMP/TIFF 与常见 RAW |
| Studio 显示“尚未加载校准 JSON” | 还没加载本地校准文件 | 先 `substyle calibrate` 生成；左侧输入路径加载；不伪造 |
| Studio 导出 409 / 403 | 目标文件已存在 / 路径越界 / 试图覆盖原图 | 换文件名或 `overwrite=true`；只能写到 `--export-dir` 内；原图永不覆盖 |
| 导出 400（16-bit） | 16-bit 配了 JPG | 16-bit 只支持 PNG / TIFF |
| 拖滑块卡或导出慢 | 全尺寸 CPU 渲染 / 单线程服务 | 拖滑块用快速预览（320px 近似），松手后 1024 完整预览；导出全尺寸较慢；12MP 吃内存 |
| 局域网打不开 / 页面数据不对 | 默认只绑定 `127.0.0.1` | 需局域网：`--host 0.0.0.0`，用本机局域网 IP 访问；仅可信网络 |

## 6. 代码地图（先看这几处）

- `ai_photography/core/`：`Editor`（公开 API）、`Pipeline`、`History`、`ImageData` / `load_image` / `save_image`、`oklab.py`、`proxy.py`（`ProxyPreviewSession`：1024 代理、前缀缓存、`preview_*` 暂态、`commit`、`export`）。
- `adjustments/`（9）、`effects/`（10）：冻结 dataclass + `apply` + 注册；自动进入流水线、蒙版、历史、审计、训练样本。
- `masks/`（几何 / 画笔 / 启发式 / 目录提供器）、`auto/`（`AutoMaskPlanner` → `AutoEditPlan`）、`looks/`（9 预设）、`substyles/`（参考库 / 7 配方 / 52 度量 / 双层校准）。
- `protection/`（`ContentGuard` + 只追加 `AuditLog`）、`storage/`（SQLite 工程）、`training/`（`TrainingSample 1.1`）、`agent/`（30 工具）。
- `ai_photography/studio/`：`state.py`（`StudioState` 状态机 + 导出 / 校准 / 候选 / 工程）、`server.py`（标准库 HTTP 路由）、`static/`（零构建单页）。
- `main.py`（CLI）、`examples/`、`docs/`、`ai_photography/tests/`、`scripts/bench_studio.py`（性能基准）。

## 7. 红线与常见坑

1. **不生成式**：不重绘、不换天、不造太阳实体、不增删物体、不改结构纹理；`clarity` 严格仅正向（不做假景深）；不把内容编辑伪装成普通效果。
2. **原图只读**：永远不覆盖原图；成片另存；Studio 导出不能写回原路径，且限制在 `--export-dir` 内。
3. **所有编辑走 `Editor`**：经 `ContentGuard` 预检与只追加 `AuditLog`，支持撤销 / 重做 / 启停 / 改参数；不要绕过入口偷改像素；预览拖动是暂态，`commit` 才写历史 / 审计。
4. **不虚构能力**：未实现就写“尚未实现”；不伪造校准 JSON、不把启发式当语义分割、不把 `pass` 当审美正确；参考图不入库、作品版权归原作者。
5. **99% 代码注释禁令**：不写叙述性行内注释，不用 `# noqa` / `# pragma: no cover` 遮根因；用清晰命名、类型注解、结构与真实测试表达约束。
6. **不提交私货**：用户照片、参考图、`build/`（含 `studio_training` / `studio_projects` / `studio_exports` / `calibrations`）、临时脚本、`__pycache__`、密钥不进 Git；文档不出现本机绝对路径。
7. **Studio 是本地信任工具**：路径加载 / 校准路径是本地信任输入；没有 token / 上传 / 多用户隔离；默认 loopback，`--host 0.0.0.0` 仅可信局域网；不要在不可信网络暴露。
8. **改事实就同步文档**：新操作 → `agent/catalog.py` + 测试 + README / docs；新子风格 → `docs/substyles.md`；Studio 改动 → `docs/studio.md`；性能数字 → `docs/performance.md`；收尾同步 HANDOFF / NEXT_STEPS / PROGRESS / CLAUDE。
9. **Stage 12 已知边界**：无 LLM / 训练 / 权重 / 内置分割模型；启发式有误判（亮山脊、绿墙、深色背景）；12MP 全尺寸渲染吃内存；CPU 导出秒级到十几秒；无真实参考集校准结果；快速预览是 320px JPEG 近似、只用于拖动，松手与导出走完整质量。

## 8. 交付前检查清单

- [ ] 全量 `unittest` 通过（以最终冻结为准）；没有跳过或遗留失败；`node --check ai_photography/studio/static/app.js`。
- [ ] README / docs / SKILL 里的数字、文件、命令与实际一致；不写“无配方 / 全部 constraints_only”。
- [ ] 新链接全部存在；`git diff --check` 干净；无本机路径、用户照片名、`build/` 产物入库。
- [ ] 限制与未实现项照实写；性能数字注明环境 / 场景 / 口径，不写“所有情况 1000×”。
- [ ] 截图只使用合成演示图，内容无本机路径 / 个人信息。
