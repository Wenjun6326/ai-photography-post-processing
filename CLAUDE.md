# CLAUDE.md

本文件是 AI 编程代理与开发者在本仓库长期工作的规则。开始工作前先阅读本文件和 `README.md`。

## 项目定位

**AI Photography Post-Processing** —— 核心理念是 **"真实照片，真实后期"**。

这不是 AI 图片生成器，而是像专业摄影后期师一样分析照片、制定后期方案、调用非生成式图像编辑工具并检查结果的系统。

- 仓库：`https://github.com/Wenjun6326/ai-photography-post-processing`
- 默认分支：`main`
- 远程：`origin`

## 不可违背的核心原则

1. **尊重原始照片的真实性**：不得擅自改变原始照片中物体的身份、结构、形状、位置和纹理；不得凭空添加或删除物体。
2. **禁止生成式重绘**：不得使用生成式 AI / 扩散模型 / 内容感知填充来重绘原始照片内容，也不得把它作为默认处理方式。
3. **允许真实的后期操作**：在授权范围内调整色彩、曝光、对比度、白平衡、光照、雾气、辉光和氛围是允许的；不要错误地禁止所有像素变化。
4. **尽可能保留原始信息**：调色/光照类操作应在合理工作空间内进行，保留高光余量，最终输出时再裁剪。
5. **非破坏性**：原始图片始终只读；所有修改通过独立调整、蒙版、图层或处理节点表达，支持撤销、重做、启停、改参数、恢复原图；不得把结果写回原图路径。
6. **不虚构能力**：未实现的功能不得用空函数或假接口伪装；必须明确标记为规划中，并说明未来如何接入。

## Git 与阶段提交流程（必须遵守）

本项目**按阶段迭代**。**每完成一个阶段，就立即提交一次并推送到 GitHub**，不要攒到以后再提交。

每个阶段完成时必须依次执行：

1. 确认该阶段实现完整，运行全部测试并通过：
   ```bash
   python -m unittest discover -s ai_photography/tests -t . -v
   ```
2. 同步更新 `README.md`：实现了什么、没实现什么、当前限制、路线图状态、测试数量；必要时同步更新示例与 `CLAUDE.md` 的本阶段记录。
3. 运行 `git status` / `git diff --stat` 检查改动，确保不包含 `__pycache__`、临时文件、密钥、个人凭据或与阶段无关的内容。
4. 每个阶段至少一个独立 Git 提交，不要把多个阶段混进同一个提交，也不要提交未通过测试的代码。提交信息使用 Conventional Commits 风格，并在标题或正文中写明阶段，例如：
   - `feat(stage-2): add masks, local adjustments, and extended color controls`
   - `docs: record stage-2 completion and roadmap`
5. 推送当前分支：
   ```bash
   git push origin main
   ```
6. 推送完成后，更新本文件的"阶段状态"表（如需），并确认 `git status` 干净、本地与远程一致。

补充规则：

- 开始一个新阶段前，先确认上一阶段的提交已经推送到 `origin/main`，工作区没有未说明的改动。
- 禁止对 `main` 使用强制推送（`--force` / `--force-with-lease`）；推送失败先查明原因，修复后再推送。
- 不要跳过测试或把失败测试留在提交里。若测试暴露出实现问题，先修实现或测试，再提交。
- 演示图片、文档中引用的资源可以随阶段提交更新，但不要提交体积大且无法由脚本重新生成的临时产物。
- 如果用户要求"开始下一阶段"，默认从 `README.md` 的路线图中取下一个未完成阶段，完成后按上述流程提交并推送。

### 阶段状态

| 阶段 | 内容 | 状态 | 记录 |
| --- | --- | --- | --- |
| 第一阶段 | 图像 I/O、曝光/对比度/饱和度、非破坏性流水线、历史、导出、CLI、示例、测试 | 已完成并提交 | 初始提交 `317c0c6` |
| 第二阶段 | 蒙版系统（矩形 / 渐变 / 多边形 / 画笔，保存加载，`MaskProvider` 预留接口）与局部调整、白平衡（色温/色调）、高光与阴影、曲线、HSL | 已完成并提交 | 本阶段提交 `feat(stage-2): add masks, local adjustments, and extended color controls` |
| 第三阶段 | 基础图像分析、氛围与光照效果基础版 | 未开始 | 见 README 路线图 |
| 第四阶段 | 内容守卫与审计、SQLite 工程持久化 | 未开始 | 见 README 路线图 |
| 第五阶段 | AI Agent 工具调用、审美学习、可选语义分析接口 | 未开始 | 见 README 路线图 |

> 阶段完成后请更新本表（状态与提交信息/哈希）。阶段划分以 `README.md` 路线图为准。

## 技术约束

- Python 3.13.3 已验证；面向普通 CPU 环境，不依赖 CUDA、Jetson 或专业 GPU。
- 运行依赖保持精简：当前为 `numpy` 与 `opencv-python-headless`；测试只使用标准库 `unittest`，不把 pytest 作为必需依赖。
- 不要求用户训练大型模型；不下载或依赖大型模型权重。引入新运行依赖前必须有明确理由。
- 模块化：职责清晰，输入输出与接口明确，便于替换底层算法；不要把功能堆进一个文件。
- 关键函数必须有类型注解、中文文档说明（Args / Returns / Raises）和必要的异常处理。
- 新增调整的步骤：在 `ai_photography/adjustments/` 定义冻结 dataclass 继承 `Adjustment`，实现 `apply`（不得原地修改输入），用 `@register_adjustment` 注册，并在 `adjustments/__init__.py` 导入；参数校验失败抛 `AdjustmentError`。
- 任何调整 / 效果都不得读取或写入原始图片文件；渲染必须从原始只读 `ImageData` 开始。
- 图像约定：内部工作缓冲区为 float32、sRGB 编码 RGB、允许暂时超出 `[0, 1]` 保留高光；最终渲染裁剪到 `[0, 1]`；`ImageData` 始终只读；alpha 不参与调色。
- 新增旧功能的行为变化必须补测试，并检查对已有测试的影响。

## 常用命令

```bash
# 安装依赖
python -m pip install -r requirements.txt

# 运行全部测试（第二阶段完成后共 144 个）
python -m unittest discover -s ai_photography/tests -t . -v

# 运行合成演示（第二阶段含白平衡、高光阴影、曲线与天空蒙版局部 HSL；合成图不是 AI 生成，也不是真实照片）
python main.py demo

# 编辑照片（基础三件套；更多第二阶段选项见 README / `python main.py edit --help`）
python main.py edit 输入照片 输出照片 --exposure 0.35 --contrast 0.12 --saturation 0.18

# 第二阶段示例：扩展调整 + 天空渐变蒙版局部 HSL
python -m examples.local_adjustments 输入照片 输出照片 --mask-output 蒙版.png

# 查看 Git 状态与远程
git status
git remote -v
git log --oneline --decorate -5
```

## 当前代码地图（第二阶段完成时，版本 0.2.0）

```text
ai_photography/
  core/image.py         # ImageData、load_image、save_image、覆盖原图保护
  core/colorspace.py    # sRGB <-> 线性光
  core/pipeline.py      # AdjustmentNode（含可选 Mask）、Pipeline（渲染 + 蒙版混合 + 最终裁剪）
  core/history.py       # History 不可变节点快照时间线（含蒙版）
  core/editor.py        # Editor 稳定公开 API（含 add_adjustment(mask=...)、set_mask、clear_mask）
  adjustments/base.py   # Adjustment 抽象、参数校验、注册表、序列化
  adjustments/exposure.py  # ExposureAdjustment、ContrastAdjustment、HighlightsShadowsAdjustment
  adjustments/color.py     # SaturationAdjustment、WhiteBalanceAdjustment
  adjustments/curves.py    # CurvesAdjustment（RGB 主曲线 + R/G/B 通道曲线，PCHIP）
  adjustments/hsl.py       # HSLAdjustment（色相 / 饱和度 / 明度，8 个颜色范围）
  masks/base.py            # Mask 不可变权重蒙版与异常
  masks/mask_manager.py    # MaskManager、BrushStroke（创建 / 加载 / 保存 / from_provider）
  masks/providers.py       # MaskSubject、MaskProvider 协议（自动识别预留接口，无内置实现）
  tests/                # unittest 测试（144 个）
examples/
  basic_adjustments.py  # 第一阶段示例
  local_adjustments.py  # 第二阶段蒙版与扩展调整示例
  generate_sample.py    # 程序绘制的合成演示图生成器
main.py                 # CLI：edit / demo（第二阶段扩展选项）
README.md               # 项目说明、限制、路线图
CLAUDE.md               # 本文件：长期规则与阶段状态
```

后续阶段可能新增 `ai_photography/analysis/`、`ai_photography/effects/`、`ai_photography/protection/`、`ai_photography/storage/`、`ai_photography/agent/` 等目录；只有功能真实实现并测试通过后才创建对应公开 API。

## 第二阶段已确立的架构约定（后续阶段必须保持）

- **蒙版**是节点的一部分（`AdjustmentNode.mask: Mask | None`），与图像等宽高的 float32 只读权重图（[0,1]）；历史快照因此自动包含蒙版，撤销 / 重做、启停、改参数、重排都不会丢失蒙版。
- **局部渲染**：先全局执行 `adjustment.apply(working)`，再按 `working*(1-w) + result*w` 混合，所有节点结束后才统一裁剪；不要在调整内部直接读写蒙版或原图。
- **蒙版来源**：`MaskManager` 负责几何 / 手动蒙版与 16 位 PNG/TIFF 读写；`MaskProvider.predict(image, subject) -> Mask` 是自动识别预留接口，当前**没有内置提供器**；未来模型只能产出蒙版 / 分析结果，不得生成式重绘。
- **新增全局调整**沿用注册表：冻结 dataclass + `apply` + `@register_adjustment`；自动局部能力不需要改 Pipeline。
- **版本**：`ai_photography.__version__ == "0.2.0"`；第三阶段完成后应升级版本号并同步 README / 本文件 / 测试数量。
- **测试**：仍使用标准库 `unittest`，不新增测试框架依赖；当前 144 个测试全部通过。
