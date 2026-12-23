# 精简与可裁剪架构（lean core）

> 本页记录 Stage 12 的“可选功能包裁剪 / 删半仍跑”实验与复现方式。复现脚本：[`scripts/lean_core_check.py`](../scripts/lean_core_check.py)；实验只在复制出的工作树上执行（`build/lean-core-check/`），**不改原工作树、不删原测试 / 功能**。
> 一句话：核心与可选功能包已用惰性导入解耦——删掉 8 个可选切片后，生产代码减少 **64.6%**（含 Studio 静态资源；纯 Python 为 **62.7%**），核心仍可导入、编辑、蒙版、导出，并通过 **200** 项核心测试与 5 个核心 CLI。全功能安装保持全部能力。

## 1. 结论摘要

| 项 | 结果 |
| --- | --- |
| 生产 Python（`ai_photography/**`，不含 tests） | **21,757 → 8,120 行**，删除 **13,637 行 = 62.7%** |
| 生产 Python + Studio 静态资源（html/js/css） | **22,942 → 8,120 行**，删除 **14,822 行 = 64.6%** |
| 生产文件数 | **72 → 41** |
| 示例 Python | 2,112 → 663 行（删 1,449 = 68.6%） |
| 测试 Python | 12,168 → 4,370 行（删 7,798 = 64.1%） |
| cut 核心测试 | **200 项全部通过**（14 个测试模块） |
| cut 核心 CLI | `edit / analyze / looks / style / demo` 全部成功；`tools / auto / substyle / studio` 干净 `invalid choice`（exit 2，无 traceback） |
| 全功能安装 | **361 个测试全部通过** |
| `import ai_photography` 中位耗时 | 全功能 **0.0126 s** / cut **0.0131 s**（惰性导入；对比改动前 eager 基线约 0.25–0.61 s，约一个数量级） |

**这不是“把全功能主仓压缩一半”**：实验按定义**删除了可选功能及其测试**。它证明的是：可选功能包可以按需裁剪，裁剪后核心仍是一个完整可用的真实照片后期引擎；全功能仓库（默认安装）保留全部能力，测试与文档都不受影响。轻量部署 / 嵌入 / 教学 / 只看核心的读者可以按本页的切片理解仓库边界——也欢迎据此做自己的裁剪版。

## 2. 背景：为什么需要解耦

Stage 11 时，`ai_photography/__init__.py` 与 `main.py` 顶层 eager 导入全部包（195 个符号、12 个包），`masks/__init__.py` 也在导入时加载启发式 / 目录提供器；`training` 还反向依赖 `substyles`。结果是：删掉任意可选包，`import ai_photography` 或 `main.py --help` 就直接失败——核心没法独立存在。

Stage 12 的解耦改动：

- `ai_photography/__init__.py`：PEP 562 惰性导出表（`_EXPORTS` + 子模块回退 + `__dir__`）；`available_adjustments` / `available_effects` 等查询在需要时注册全部调整 / 效果，全新进程也返回 **19 / 10**；顶层导出 `ProxyPreviewSession`。
- `ai_photography/masks/__init__.py`：`HeuristicMaskProvider` / `DirectoryMaskProvider` 等仅在访问时加载；`Mask` / `MaskManager` / `MaskProvider` / `MaskSubject` 仍是核心导出。
- `main.py`：可选功能（`tools / auto / substyle / studio`）的导入移入命令处理函数；依赖不可用时命令不注册（`--help` 只剩核心命令），参数校验干净退出；`looks / style / edit / analyze / demo` 保持核心。
- `examples/style_workflow.py`：`TrainingDataset` / `Feedback` 只在 `--dataset-dir` 时导入，无 training 时核心 `style` 仍可用。
- `masks/heuristic.py`、`masks/directory.py` 作为可选提供器切片；`substyles`、`agent`、`storage`、`training`、`auto`、`studio` 整体作为可选包。

**没有变**：`Editor` / `Pipeline` / 调整 / 效果 / 几何与画笔蒙版 / 分析 / I/O / `looks` / 守卫 / 审计 / 历史的行为与公开 API；全功能安装的测试与命令不变。

## 3. 被删除的切片与剩余核心

**被删除的 8 个切片（34 个文件 = 31 个 Python + 3 个静态；生产 Python 文件 72 → 41）**：

| 切片 | 文件数 | 行数 | 说明 |
| --- | ---: | ---: | --- |
| `substyles/` | 7 | 4,427 | 参考库、7 配方、52 度量、双层校准 |
| `agent/` | 8 | 3,648 | 30 个 Agent 工具目录 / 校验 / 执行 |
| `storage/` | 4 | 1,272 | SQLite 工程存储 |
| `training/` | 4 | 1,054 | `TrainingSample 1.1` 与成对导出 |
| `auto/` | 2 | 884 | `AutoMaskPlanner` 自动局部规划 |
| `studio/` | 7 | 3,029 | 本地 Web 调色台 |
| `masks/heuristic.py` | 1 | 341 | 启发式天空 / 植被 / 前景蒙版 |
| `masks/directory.py` | 1 | 167 | 外部模型 / 手工蒙版目录提供器 |
| **合计** | **34** | **14,822** | 同时删除 5 个可选 examples（1,449 行）与 12 个可选测试模块（7,798 行） |

**剩余核心（cut，8,120 行 / 41 文件）**：

| 包 | 行数 / 文件 |
| --- | ---: |
| `core/` | 2,327 / 8 |
| `effects/` | 1,500 / 10 |
| `adjustments/` | 1,353 / 8 |
| `masks/`（不含 heuristic / directory） | 889 / 4 |
| `analysis/` | 667 / 4 |
| `looks/` | 663 / 3 |
| `protection/` | 449 / 3 |
| 根 `__init__.py` | 272 / 1 |
| **合计** | **8,120 / 41** |

**保留的测试（cut，14 模块 / 200 项）**：`test_adjustments`、`test_adjustments_stage2`、`test_analysis`、`test_colorspace`、`test_content_guard`、`test_editor`、`test_effects`、`test_history`、`test_image_io`、`test_local_editing`、`test_masks`、`test_pipeline`（12 个核心模块 183 项）+ `test_stage12_normalized_masks_and_proxy`（12 项）+ `test_stage12_lean_imports`（5 项）。可选功能的测试（Agent、自动蒙版、CLI 全量、存储、训练、子风格、Studio 等）随切片删除。

## 4. 如何复现

```bash
# 完整检查：复制工作树 → full / cut 两份 → 删除可选切片 → 跑全功能与 cut 的检查与测试
python scripts/lean_core_check.py --keep --full-tests

# 快速检查：不跑全功能全量测试（约 10–20 秒级，视机器）
python scripts/lean_core_check.py
```

- 脚本只写 `build/lean-core-check/`（运行副本 + `latest-report.txt` / `latest-result.json`），不修改原工作树；默认清理临时副本，`--keep` 保留，失败时自动保留；退出码 0 = 全部通过，1 = 有失败项。
- 检查内容：full / cut 的 `import ai_photography`、版本 `0.12.0`、顶层 `ProxyPreviewSession`、`--help` 命令集、`studio --help` 参数、`Editor` 编辑 + 渐变蒙版 + 导出（源图 SHA-256 不变）、核心 CLI（`edit / analyze / looks / style / demo`）产物、可选命令干净 `invalid choice`、cut 测试、源图哈希、导入计时、剩余包构成。
- 完整输出：`build/lean-core-check/latest-report.txt`（本地验证产物，不入库）；`--keep` 的运行副本在 `build/lean-core-check/run-<时间戳>/`。
- 本页数字来自一次完整运行（`--full-tests`，2026-12-23 22:28，Asia/Shanghai）；行数以脚本计数为准；不同时间点的数字会随代码变动略有差异，复跑以脚本输出为准。

## 5. 边界与未做

- **不是全功能主仓减半**：全功能仓库不删功能 / 测试；本实验是“可选包按需裁剪”的可行性证明与边界说明。
- **不改变原则 / 安全边界**：裁剪只移除可选功能；核心仍是非生成式、非破坏性、原图只读；Studio 的本地信任模型不因裁剪而改变。
- **cut 没有独立 CLI 测试文件**：`test_cli.py` 依赖工程 / 训练 / 示例等可选包，随切片删除；cut 的 CLI 行为由脚本 smoke 覆盖（`edit/analyze/looks/style/demo` + 4 个被删命令的 `invalid choice`）。若希望 cut 也带自动 CLI 测试，可后续把 `test_cli` 拆成 core / optional 两部分。
- **未验证**：cut 作为独立发行包时的打包 / 文档 / 版本策略；不同裁剪组合（例如只删 `studio` 或只删 `agent`）的逐一测试（脚本固定 8 个切片一起删）；第三方依赖变化（0 新增）。
- 惰性导入是公开行为变化：`import ai_photography` 变快（约 0.013 s），但 `available_adjustments()` / `available_effects()` 在首次调用时会触发效果注册（全新进程仍应为 19 / 10，已有回归测试 `test_stage12_lean_imports.py`）。`main.py --help` 的命令列表取决于可选依赖是否可用（全功能安装仍列出全部 9 个命令）。
