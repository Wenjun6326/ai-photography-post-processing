---
name: ai-photo-post-processing
description: 真实照片后期工程实战技能（ai-photography-post-processing）。用大白话指导调色、解决画面硬伤（死黑、油腻、白边光晕、暗部色带、偏色）、用好 RAW/16位导出/黑白滤镜/清晰度/冷暖分离、7 大子风格一键配方与双层校准、TrainingSample 1.1 成对训练数据准备，以及使用 Stage 12 本地零构建 Web 调色台（Before/After、蒙版画笔、实时预览代理、A/B 打分导出）。不管黑猫白猫，把照片修得真实好看、测试跑通就是好猫。
---

# 真实照片后期实战手册（ai-photo-post-processing）

> 一句话原则：**不管黑猫白猫，抓到老鼠就是好猫**。少摆术语，多看成片好不好看、逻辑稳不稳、测试过不过。

---

## 1. 什么时候用这个技能

在 `ai-photography-post-processing` 仓库里干下面任何一件事时，先看这份手册：

- 给照片调色、套用 7 个子风格或 9 个预设，或者修成片不好看的毛病（黑成一团没细节、颜色发油发腻、高反差边缘起白边、暗部天空出现一条条色带、广色域图偏色、切风格越叠越灰）。
- 用 / 改 **Stage 12 本地零构建 Web 调色台**（`main.py studio`）、1024px 实时预览代理缓存与归一化 `[0, 1]` 蒙版。
- 整理导出给 Jetson 训练用的 `TrainingSample 1.1` 数据（参数推荐、多方案 A/B 比好坏、过滤高质量分割蒙版）。

当前仓库基线：版本 **`0.12.0`**（Stage 12 已完成；工作区在 `feat/stage-12-web-studio-and-proxy`，按任务要求未提交），共 **19 种调整/效果、9 个预设、7 个可直接套用的子风格配方、30 个 Agent 工具（23 基础 + 7 工程/训练）、352 个测试全过**。依赖只有 `numpy`、`opencv-python-headless`、`rawpy`；Web 调色台只用 Python 标准库 `http.server` + 原生 HTML/CSS/JS，没有 React/Vite/npm 或新第三方依赖，普通 CPU 就能跑。

---

## 2. 不能碰的红线

这些是底线，什么时候都不能破：

1. **真实照片不造假**：不做 AI 重画，不凭空换天空、加太阳、增删东西，也不把真实纹理抹成假虚化（清晰度严格仅正向）。
2. **原图绝对只读**：永远别把成品盖回原图路径，代码里自带保护（覆盖原图会直接报错拦住）；Web 调色台服务端也只允许写到调色台导出目录，拒绝覆盖原图、路径穿越和目录外任意写盘。
3. **每一步都能反悔**：所有改动都必须走 `Editor` 挂成独立节点，能撤销、重做、开关、改参数、留操作记录，并且经过内容守卫检查——不能绕过入口偷偷改像素；预览拖动是暂态的，不写历史 / 审计，松手 `commit` 才正式记一次。
4. **禁止 99% 的代码注释**：注释容易给 AI 提供“糊弄过关”的借口。别写叙述性行内注释，也别拿 `# noqa` / `# pragma: no cover` 遮掩根因——用清晰代码、严格类型系统、Lint 规则和真实测试直接把错路堵死。
5. **没做就老实说没做**：不写空壳函数，不拿未校准的启发式配方冒充“已通过真实参考集校准”，也不把跑不通测试的代码合进 `main`；Web 调色台只读取用户本地校准 JSON，不伪造校准结果。
6. **不提交私货和垃圾**：用户原图、本地参考图、`build/` 输出（含 `build/studio_training` / `build/studio_projects` / `build/studio_exports` / `build/calibrations`）、临时脚本、缓存文件永远不进 Git。

---

## 3. 已打好的实战工具箱（Stage 10–12，直接拿来用）

### 3.1 读图不偏色、暗部不起条纹、高光能救回来

- **直读相机 RAW**：`load_image` 支持 `.dng` / `.arw` / `.cr2` / `.cr3` / `.nef` / `.raf` / `.orf` / `.rw2`（通过 `rawpy` 按 16 位精度解出），不用先转 JPG 丢信息。
- **自动修广色域偏色**：Display P3、Adobe RGB 照片读进来会自动转成标准 sRGB，不再发灰或偏色。
- **16 位无损导出**：存成 PNG/TIFF 时加 `--bit-depth 16`（代码里 `bit_depth=16`），夜景天空和大面积黑灰渐变不再起断层色带。
- **留住高光余量**：中间节点（含 `filmic_tone`）保留 `>1.0` 超白高光余量，后面局部压暗建筑或亮部高光（`highlights < 0`）真能把细节救回来，到最终渲染再封顶。

### 3.2 真黑白、干净清晰度、不染脏的冷暖分离

- **黑白通道混合器（`bw_mix`）+ 第 9 预设 `mono`**：模拟黑白胶片装有色滤镜（`neutral` / `red_filter` / `orange_filter` / `yellow_filter` / `green_filter`），红/橙滤镜压蓝天、提亮受光面，中性灰保持不变；`auto --monochrome` 可直接把彩照转成局部黑白方案。
- **清晰度（`clarity`，严格仅正向 `0..1`）**：拒绝负数（杜绝假景深）；保边双边滤波 + 软膝防白边光晕 + 暗部抑噪保护（`shadow_protection`），不把夜景暗部噪点放大成脏斑。
- **冷暖分离（`split_tone`，OKLab 高彩保护）**：暗部加冷青/蓝、亮部加暖琥珀/橙，靠 `chroma_protection` 自动避开阴影里原本鲜艳的红黄绿色块，不把好颜色染成泥。

### 3.3 子风格当老板 + 换风格不叠灰（Stage 11 能力）

- **7 个子风格全部可直接套用（`recipe_available`）**：`mono_quiet`、`mono_light_street`、`color_reflective_layers`、`clarity_asymmetry`、`night_cold_warm`、`night_cyan_orange`、`complex_color_layers`。选好子风格后，由它按需向 `AutoMaskPlanner.detect_regions` 要蒙版（前景/天空/植被/建筑/`defined_region`），组装对应的非生成式节点。`clarity_asymmetry` 没给 `defined_region` 蒙版时会老实跳过局部清晰度，绝不对整图乱锐化。
- **切换风格自动替换旧基底（`replace_existing_style=True`）**：通过 `AdjustmentNode.group`（`style:*`）标记风格节点。不管是 `apply_substyle`、`apply_look` 还是 `apply_auto_plan`，切新风格时都会先清掉旧的风格基底、同时原样留住你手工加的节点，彻底治好连套两次 `filmic_tone` 导致画面发灰的毛病。
- **抗 8×8 压缩方块清晰度 + 双层软校准（`substyle-calibration/1.1`）**：清晰度改用中频带通残差，避开 Instagram/网页 JPEG 8×8 压缩方块和平台二次锐化，重点看蒙版内外相对比值（`masked_in_out_ratio`）；校准检查拆成 **① 场景准入** 与 **② 后期可调目标** 两层，除了硬边界 `[min, max]` 还给出分位数软区间与连续偏离度得分 `deviation_score`（核心 IQR 内为 0.0，往外平滑增大），老的 `1.0` 校准文件照样能读。
- **Agent 工具箱共 30 个**：含 `preview_auto_plan`、`apply_auto_plan`、`analyze_style_profile`、`check_substyle`、`apply_substyle`（基础 23 个 + 工程 6 个 + 训练记录 1 个），依然不接 LLM、全部走 `Editor` 与内容守卫。
- **Jetson 训练数据升级到 `TrainingSample 1.1`**（向后兼容 `1.0`）：自带 `substyle_id`、52 项 `style_profile`、`comparison_group_id`、`candidate_rank` 以及蒙版的角色（`sky`/`building`/`defined_region` 等）和来源（`human`/`model`/`heuristic`），可直接用 `TrainingDataset.add_comparison_group` 或 `ProjectManager.export_comparison_group` 一键导出多方案成对打分数据。

### 3.4 拖滑块不卡、蒙版不偏、交互调色台（Stage 12 新能力）

- **1024px 实时预览代理 + 节点前缀缓存（`ProxyPreviewSession`）**：从只读原图生成只读预览图，长边最多 1024px（小图不放大、不动原图）；拖动滑块只重算受影响的节点后缀，前面没改的节点直接复用缓存；`preview_nodes` / `preview_adjustment` 只是暂态预览，**不写 `History` 和 `AuditLog`**，松手 `commit` 才通过 `Editor` 公开 API 正式记一次，避免拖出几百条垃圾历史。
- **导出永远跑全尺寸原图**：`ProxyPreviewSession.export(...)` / 调色台导出按钮都调用 `Editor.export(..., bit_depth=8|16)` 对全尺寸 `Editor.original` 渲染，绝不把 1024px 预览图当成品；支持 8-bit JPG/PNG 与 16-bit PNG/TIFF，拒绝覆盖原图。
- **归一化 `[0, 1]` 蒙版 + 跨分辨率重采样**：`MaskManager` 的矩形、线性渐变、径向渐变、多边形、画笔都支持 `normalized=True`（画笔 / 径向半径按短边比例）；在 1024px 预览画布上画的蒙版套回 4MP/24MP/RAW 不偏移；`MaskManager.resize(mask, width, height)` 可在预览与全尺寸蒙版间平滑重采样。
- **本地零构建 Web 调色台（`python3 main.py studio`）**：默认只绑定 `127.0.0.1`（Jetson 局域网用 `--host 0.0.0.0`，终端会打印访问提示）；左边加载本地图片 / 工程，选择 7 子风格（`apply_substyle`）/ 9 预设（`apply_look`）/ 自动蒙版（`apply_auto_plan`，切换时自动替换旧 `style:*` 基底）；中间 Before/After 滑动对比、蒙版半透明叠图、归一化坐标画笔（`defined_region` 或节点局部蒙版）；右边节点启停 / 编辑 / 删除 / 撤销重做、实时参数滑块（走 1024px 缓存、松手 commit）、实时 `StyleProfile` 摘要与本地校准 JSON 双层软 IQR 检查（场景准入 + 后期可调偏离度 `deviation_score`）；底部保存 2–4 个候选并排对比、1–5 星评分 + 名次（`candidate_rank`），一键导出带 `comparison_group_id` 的 `TrainingSample 1.1`；导出只允许写到调色台导出目录（默认 `build/studio_exports`），拒绝覆盖原图、路径穿越、目录外任意写盘。
- **边界老实说**：Web 调色台是本地单用户工具，没有登录 / 多用户 / HTTPS，不是桌面原生窗口；真实参考集校准 JSON 仍需用户本地收集参考图运行 `substyle calibrate` 生成，调色台只读取本地校准文件、不伪造数据；所有像素修改仍走 `Editor` + `ContentGuard`。

### 3.5 马上能跑的命令

> 注：下面以 `python3` 为例；Windows 环境直接用 `python`。

```bash
# 1. 改完代码必跑：全部 352 个测试（约 5 秒）
python3 -m unittest discover -s ai_photography/tests -t . -v

# 2. 看 9 个预设和 7 个子风格
python3 main.py looks
python3 main.py substyle list

# 3. 直接按子风格出 16 位无损成片（自动调用所需蒙版）
python3 main.py substyle apply mono_quiet 输入照片 输出_mono_quiet.png --bit-depth 16
python3 main.py substyle apply night_cold_warm 输入照片 输出_night.png --bit-depth 16
python3 main.py substyle apply clarity_asymmetry 输入照片 输出_clarity.png --mask 应更清晰区.png --bit-depth 16

# 4. 出黑白柔调或彩照自动局部黑白
python3 main.py style 输入照片 输出_mono.png --look mono --bit-depth 16
python3 main.py auto 输入照片 输出_auto_bw.png --monochrome --bw-filter orange_filter --mask-dir build/masks --bit-depth 16

# 5. 给照片做体检，或用本地参考集做双层软校准与检查
python3 main.py analyze 输入照片
python3 main.py substyle profile 输入照片 [--mask 应更清晰区域.png]
python3 main.py substyle calibrate mono_quiet build/references/mono_quiet --output build/calibrations/mono_quiet.json
python3 main.py substyle check mono_quiet build/calibrations/mono_quiet.json 输出_mono_quiet.png

# 6. 启动本地零构建 Web 调色台（默认 127.0.0.1:8765；--host 0.0.0.0 开放局域网并打印访问提示）
python3 main.py studio
python3 main.py studio 输入照片 --port 8765 --dataset-dir build/studio_training --store build/studio_projects
python3 main.py studio --host 0.0.0.0 --calibration build/calibrations/mono_quiet.json
```

### 3.6 看到毛病怎么治（排雷速查）

| 成片毛病 | 大概率原因 | 怎么改最见效 |
| --- | --- | --- |
| 暗部黑成一团没细节 | 对比太硬，或者没抬黑位 / 没托阴影 | 用 `filmic_tone` 抬一点 `black_lift` 和 `shadow_lift`，或用 `auto` / `mono_quiet` 局部托前景 |
| 画面油腻、橙红发荧光 | 全局饱和度推太高、阳光/暖调叠太重 | 改用自然饱和度 `vibrance`（低彩多提、保暖色），压低 `golden_hour`/`sunlight` |
| 亮暗交界起一圈白边 | 锐化或微对比在硬边上用力过猛，或蒙版太生硬 | 用带保边限幅的 `clarity` 并给蒙版留羽化，不要手写普通高斯锐化 |
| 夜景暗部拉完全是花斑噪点 | 极暗阴影里强行加了清晰度 | 调高 `clarity` 的 `shadow_protection`，或先控暗部提亮幅度 |
| 暗部本来鲜艳的颜色变脏发灰 | 直接往所有暗部盖了一层蓝/青色 | 用 `split_tone` 并保持较高的 `chroma_protection`（默认 0.70，撞色场景用 0.90） |
| 夜景天空/大暗部出现一道道条纹 | 导出用了 8 位压缩 | 输出改 PNG/TIFF 并加 `--bit-depth 16` |
| 照片灰蒙蒙、黑不下去 | 连续叠了两个以上的基底（如多个 `filmic_tone`） | 保持默认 `replace_existing_style=True`，切风格自动替换旧基底 |
| 拖动滑块卡 / 历史里几百条垃圾记录 | 没走 1024px 预览代理或把拖动预览当正式编辑 | 用 `ProxyPreviewSession` / `main.py studio`：拖动只预览，松手 `commit` 一次 |
| 预览上画的蒙版套回原图偏了 | 用像素坐标而不是相对坐标 | 用 `normalized=True` `[0,1]` 蒙版或 `MaskManager.resize` 重采样 |

---

## 4. 下一步怎么推进（Stage 12 已完成，WP0 / WP4 与长期维护）

### 4.1 Stage 12 已实现：本地调色台怎么用

- 启动：`python3 main.py studio [可选图片] [--host 127.0.0.1] [--port 8765] [--dataset-dir build/studio_training] [--store build/studio_projects] [--export-dir build/studio_exports] [--calibration 校准.json]`。
- 拖动滑块已走 1024px 预览代理 + 节点前缀缓存，**拖动过程不写历史 / 审计，松手 commit 才正式记一笔**；导出按钮始终跑全尺寸原图，绝不输出 1024px 预览图；导出拒绝覆盖原图或写到调色台导出目录之外。
- 蒙版用归一化 `[0, 1]` 坐标绘制（`MaskManager` 五类蒙版 `normalized=True` + `MaskManager.resize`），在 1024px 预览画布上涂抹能准确映射回全尺寸原图。
- 右侧可看实时 `StyleProfile` 摘要与本地校准 JSON 双层软 IQR 检查（`scene_admission` / `adjustable_targets` + `deviation_score`）；底部保存 2–4 个候选、打 1–5 星并排定名次后导出 `TrainingSample 1.1` 成对对比组（`comparison_group_id` / `candidate_rank`）。

### 4.2 真实参考集与 Jetson 训练配合

- 仓库不写训练循环、不放模型权重、不抓参考作品；用户自己在本地 `build/references/` 收 8–20 张图运行 `substyle calibrate`，用真实校准数据和失败案例反过来验证或微调 7 个启发式配方的默认参数；把生成的 JSON 在 `main.py studio --calibration ...` 或页面中加载查看双层软检查（不伪造校准数据）。
- 导出给 Jetson 训练时，利用 `TrainingSample 1.1` 的 `source_type` 自动过滤掉粗糙的 `heuristic` 蒙版，只拿 `human`/`model` 蒙版训分割；拿 `comparison_group_id` + `candidate_rank`（可直接来自调色台 A/B 导出）训成对审美排序模型。

### 4.3 发现问题就动手：善用 GitHub Issue 和 PR

- 用户已明确授权：在 `Wenjun6326/ai-photography-post-processing` 里发现 bug、暗病或明显能优化的地方，**直接开 GitHub Issue、切功能分支修完并提 PR**。
- 保持 `main` 永远干净、352+ 测试全过；禁止对 `main` 强推（`--force`）；每个大阶段收尾同步更新 `README.md`、`CLAUDE.md`、`HANDOFF.md`、`PROGRESS.md`、`NEXT_STEPS.md` 与本手册。
