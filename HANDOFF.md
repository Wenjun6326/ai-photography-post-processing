# 交接文档（HANDOFF）——Stage 10 原语 + Stage 11 Studio 硬化（工作区完成，均待提交）

> 面向接手的编码代理 / 开发者（Codex、Grok Bot 或其他）。**更新于 2026-12-19（终审 / 文档一致性 run 后）**：
> - **Stage 10 原语**（`ClarityEffect` 含扩展高光连续性修复 + `SplitToneEffect` + 导出 / catalog / 测试 / 文档 / 真实照片验证）与 **Stage 11 本地浏览器调色台硬化**（预览 / 导出分离、并发 429、文件头尺寸检查、Host + Origin、契约字段、安全测试、`docs/studio.md`、12MP 基准、无头 Chrome smoke）**均已在当前工作区完成，尚未 commit / push / 合入**；
> - 版本**未 bump（仍 0.10.0）**；按拆分建议 Stage 11 单独交付 `0.11.0`；Stage 11 起编号仍为提议，待用户确认；
> - 当前工作区全套测试 **414 tests OK**（原语及前序 382 + Studio 功能 18 + Studio 安全 / 资源 13 + 子风格文档文字回归 1）；`node --check ai_photography/studio/static/app.js` 通过；无头 Chrome smoke 20 项通过（本地 `build/`，不入库）；
> - **工作规则提醒**：不要丢弃工作区改动（禁止 `git reset` / `checkout -- .` / `clean` / `stash`）；不要 commit / push / 切分支（本 run 明确不做）；不要改 `effects/clarity.py` / `effects/split_tone.py` 行为或默认值；不要把未提交的 Studio 描述为已发布；不要提交用户照片、`build/`、`__pycache__`；文档中不要写入本机专用路径。

## 0. 一分钟看懂现状

- **Stage 10 原语（工作区完成，待提交）**：
  - `ClarityEffect`（`ai_photography/effects/clarity.py`，21 个实现 + 6 个对抗测试）与 `SplitToneEffect`（`ai_photography/effects/split_tone.py`，19 个实现 + 29 个对抗测试）；本轮未改两效果行为 / 默认值；
  - 已导出到根包 / `ai_photography.effects`，已加入 Agent catalog（**18 种操作 / 10 个效果**）；根 `__version__ == "0.10.0"`；
  - `docs/primitives.md` / `docs/primitives-validation.md`；`substyles/catalog.py` / `references.py` 清理过时“没有 clarity”文字，**全部子风格保持 `constraints_only`**；
  - 终审修复：`color_reflective_layers` clarity 文案残留“当前没有专用 clarity 效果”已改为原语已实现但仍 `constraints_only`（新增 `test_substyles_stage9.py` 文字回归测试，子风格测试 15 → 16）。
- **Stage 11 Studio 硬化（工作区完成，未提交 / 未交付）**：
  - `ai_photography/studio/`：`image_probe.py`（PNG / JPEG / WebP / BMP / TIFF 文件头尺寸探测）、`engine.py`（预览降分辨率近似 / 导出完整分辨率、`result_profile_scope="preview"`、自动方案完整原图规划一次并缓存、`scale_auto_plan`、严格字段 / 重复 JSON 键、`auto_plan` 新字段、黑白 + split_tone 非阻塞 warning、`build_meta` 新 limits / notes / `auto_mask_provider="heuristic"`）、`server.py`（全局信号量 + 每会话非阻塞 429 busy、解码前尺寸检查与 413、会话不长期存 `ImageData`、会话 / 临时字节预算驱逐、Host + Origin / Sec-Fetch-Site、无 CORS / OPTIONS 405 / CSP / XFO / CORP、断开取消钩子、错误日志只记类型、静态 503 去路径）、`static/app.js` / `index.html`（预览单飞 / 最新待发 / 导出暂停并补渲染 / 429 提示 / 限制文案）、`__init__.py`；
  - `main.py`：仅 studio docstring / `--port 0` 帮助与 studio 接线；
  - 测试：`test_studio_stage10.py` 12 → 18；`test_studio_security_stage10.py` 12（新建）→ 13（终审新增取消检查测试）；终审在 `test_studio_security_stage10.py` 补 Host 首页 token 保护与文档本机路径静态检查；
  - 文档：`docs/studio.md`（启动 / 功能 / API / 安全 / 错误码 / 性能 / 限制 / 测试），已移除本机专用路径；
  - 终审修复：`studio/engine.py::render_session` 在 `encode_preview` 之后、`result_profile` 计算之前补 `_check_cancel(should_cancel)`（独立取消检查测试锁定）；
  - 本地证据（`build/`，不提交）：`build/team_reports/studio-hardening.md`、`build/team_reports/studio-ui-smoke.log`、`build/studio_bench/perf_stage11.*`、`build/studio_bench/perf_final_review.out.txt` / `perf_final_review_photo_12mp_upscaled_real.json` / `perf_final_review_photo_12mp_arch_upscaled.json`、`build/team_reports/final-review.md`。
- **已同步的根文档**：`README.md`、`CLAUDE.md`、`PROGRESS.md`、`NEXT_STEPS.md`、`HANDOFF.md`（本文件）、`docs/studio.md`、`docs/primitives.md`、`docs/substyles.md`、`docs/auto-masks.md` 均描述 Stage 10 + Stage 11 工作区完成、未提交、414 测试、版本 0.10.0、Studio 限制（仅本机 loopback、CPU 导出可能数秒至数十秒、预览降分辨率近似、自动蒙版启发式、无配方 / 校准 / `mono` / Agent）与全部子风格 `constraints_only`。

## 1. 验证结果（终审独立复测）

- 全套：`python -m unittest discover -s ai_photography/tests -t .` → **Ran 414 tests … OK**（约 4 秒）。
- `node --check ai_photography/studio/static/app.js` → 通过。
- 无头 Chrome smoke（上一轮，本地 `build/team_reports/studio-ui-smoke.log`）：20 项检查通过；终审未重跑浏览器 smoke。
- Stage 11 P0 / B1–B5 独立核对：预览 / 导出分离、自动方案一次规划与一致摘要、并发 429、客户端取消、文件头尺寸检查 + 五格式解压炸弹、会话 / 临时预算驱逐、Host / Origin / Sec-Fetch-Site、OPTIONS / CORS / CSP / XFO / CORP、契约 11 项、错误码映射、`docs/studio.md` / `meta.notes` / 前端文案、黑白 + split_tone warning **均已实现并有真实断言测试**；测试未发现被削弱（原有阶段测试计数断言只做最小同步，新文件为新增测试）。
- 12MP 基准（`build/studio_bench/photo_12mp.jpg`，本容器 Linux CPU）：
  - 上传 0.69 s；预览 natural / combo / auto+clarity+split = 0.78 / 1.04 / 1.36 s；导出 = 7.51 / 11.14 / 12.96 s；
  - 与旧开发机预审记录的约 58 s 完整渲染 / 6 s 预览相比明显更快（硬件 / 平台不同），但与上一轮记录（预览 0.76–1.46 s / 导出 7.28–13.17 s）一致；低功耗 / Windows 机器仍可能数十秒，不写单元测试时间断言；
  - 放大真实照片复测（`build/` 不入库）：4000×3000 花照（由真实花照放大）上传 0.73 s、预览 0.76 / 1.07 / 1.51 s、导出 7.06 / 11.35 / 12.93 s；3000×4000 黑白建筑（由真实建筑照放大）上传 0.41 s、预览 0.73 / 1.09 / 0.90 s、导出 7.50 / 11.51 / 8.14 s。

## 2. 当前工作区改动文件（全部未提交）

### 2.1 Stage 10 原语相关

| 文件 | 状态 / 说明 |
| --- | --- |
| `ai_photography/__init__.py` | 版本 `0.10.0`；导出 `ClarityEffect` / `SplitToneEffect`；docstring 加 Stage 10 原语（本轮未改） |
| `ai_photography/effects/__init__.py` | 导出两个新效果（本轮未改） |
| `ai_photography/effects/clarity.py` | 新建：`ClarityEffect`（**行为 / 默认值未改**） |
| `ai_photography/effects/split_tone.py` | 新建：`SplitToneEffect`（**行为 / 默认值未改**） |
| `ai_photography/agent/catalog.py` | `clarity` / `split_tone` 参数 schema（本轮未改） |
| `ai_photography/substyles/catalog.py` | Stage 10 过时文字更新；**终审修复 `color_reflective_layers` 残留“当前没有专用 clarity 效果”**；全部仍 `constraints_only` |
| `ai_photography/substyles/references.py` | 过时 clarity cautions 文字修正；不改变状态 / 逻辑 |
| `ai_photography/tests/test_adjustments.py` | `available_adjustments()` 16 → 18 |
| `ai_photography/tests/test_agent_tools.py` | catalog / list_operations 16 → 18 等 |
| `ai_photography/tests/test_effects.py` | `available_effects()` 8 → 10 |
| `ai_photography/tests/test_perceptual_stage7.py` | `len(types)` 16 → 18 |
| `ai_photography/tests/test_clarity_stage10.py` / `test_clarity_adversarial_stage10.py` | 新建：21 + 6 测试 |
| `ai_photography/tests/test_split_tone_stage10.py` / `test_split_tone_adversarial_stage10.py` | 新建：19 + 29 测试 |
| `ai_photography/tests/test_substyles_stage9.py` | 原 15 个；**终审新增 1 个文字回归**（原语已实现后 catalog / references 不残留“没有 clarity / split-tone”旧句）→ 16 |
| `docs/primitives.md` / `docs/primitives-validation.md` | 新建原语文档与验证；`docs/primitives.md` 顶部 Studio 状态已同步为 Stage 11 工作区硬化未提交 |
| `docs/substyles.md` | 原语与约束关系、计数与 Stage 11 工作区限制同步；全部仍 `constraints_only` |
| `docs/auto-masks.md` | 自动蒙版与 Stage 11 工作区 Studio 的关系 / 后续体验增强说明同步 |

### 2.2 Stage 11 Studio 相关（不随 Stage 10 提交）

| 路径 | 状态 / 说明 |
| --- | --- |
| `ai_photography/studio/image_probe.py` | **新建**：PNG IHDR / JPEG SOF / WebP VP8X·VP8·VP8L / BMP / TIFF 文件头尺寸解析 |
| `ai_photography/studio/engine.py` | **修改**：预览 / 导出分离、`result_profile_scope="preview"`、`scale_auto_plan`、严格字段 / 重复键、auto_plan 新字段、黑白 + split_tone warning、`build_meta` limits / notes / features、**终审补 encode 后 / profile 前 `_check_cancel`** |
| `ai_photography/studio/server.py` | **修改**：并发上限 + 429 busy、文件头尺寸检查 + 413、会话不长期存 `ImageData`、会话 / 临时预算驱逐、Host + Origin / Sec-Fetch-Site、OPTIONS 405 无 CORS、CSP / XFO / CORP、取消钩子、日志 / 错误清理、安全头 |
| `ai_photography/studio/static/app.js` / `index.html` | 预览单飞 / 最新待发 / 导出暂停并补渲染 / 429 提示 / 限制与否定句文案 |
| `ai_photography/studio/static/style.css` | 沿用 MVP（未改） |
| `ai_photography/studio/__init__.py` | docstring 更新为 Stage 11 硬化 |
| `main.py` | 仅 studio docstring / `--port` 帮助 / studio parser + handler |
| `ai_photography/tests/test_studio_stage10.py` | 12 → **18** 个功能 / 契约 / 预览导出 / 自动方案缓存 / CLI 测试 |
| `ai_photography/tests/test_studio_security_stage10.py` | **新建 → 13 个**安全 / 资源 / 并发 / 取消测试（12 个原有 + 终审取消检查 1 个；另在 Host 测试补首页 token 保护、静态测试补文档本机路径断言） |
| `docs/studio.md` | **新建**：启动 / 功能 / API / 安全 / 错误码 / 性能 / 限制 / 测试；已去除本机路径 |

### 2.3 根文档（同时描述 Stage 10 与 Stage 11 工作区状态）

`README.md`、`CLAUDE.md`、`PROGRESS.md`、`NEXT_STEPS.md`、`HANDOFF.md`：均同步为 Stage 10 + Stage 11 工作区完成、未提交、414 测试、版本 0.10.0、Studio 限制与子风格 `constraints_only`；已清除本机专用路径。

## 3. 建议提交拆分（另一次流程执行）

> 当前工作区把 Stage 10 与 Stage 11 改动放在一起，**尚未 commit**；用户确认拆分后按下面边界分两次提交（不要混在一起）：

1. **Stage 10 提交（版本 0.10.0，原语）**：
   - 代码：`ai_photography/__init__.py`、`ai_photography/effects/__init__.py`、`ai_photography/effects/clarity.py`、`ai_photography/effects/split_tone.py`、`ai_photography/agent/catalog.py`、`ai_photography/substyles/catalog.py`、`ai_photography/substyles/references.py`；
   - 测试：`test_adjustments.py`、`test_agent_tools.py`、`test_effects.py`、`test_perceptual_stage7.py`、`test_clarity_stage10.py`、`test_clarity_adversarial_stage10.py`、`test_split_tone_stage10.py`、`test_split_tone_adversarial_stage10.py`、`test_substyles_stage9.py`（新增文字回归可归 Stage 10；若按严格边界也可放 Stage 11 文字修复提交）；
   - 文档：`docs/primitives.md`（顶部 Studio 状态段落可留 Stage 11 提交时更新）、`docs/primitives-validation.md`、`docs/substyles.md`、`docs/auto-masks.md` 的 Stage 10 相关部分、根文档 Stage 10 部分；
   - **排除**：`ai_photography/studio/**`、`main.py` studio 接线、`test_studio_stage10.py`、`test_studio_security_stage10.py`、`docs/studio.md`、根文档 Stage 11 状态 / 限制段落。
2. **Stage 11 提交（建议版本 0.11.0，Studio 硬化；需用户确认编号与范围）**：
   - 代码：`ai_photography/studio/**`、`main.py`（仅 studio 接线）；
   - 测试：`test_studio_stage10.py`、`test_studio_security_stage10.py`；
   - 文档：`docs/studio.md`、根文档 Stage 11 状态 / 限制 / 路线图更新、`docs/primitives.md` / `docs/substyles.md` / `docs/auto-masks.md` 的 Stage 11 相关状态行（如在 Stage 10 提交时尚未更新）。
3. 两阶段提交后仍不包含 `build/`、用户照片 / 参考作品、`__pycache__`；不要推送 `--force` 到 `main`。

## 4. 仍开放 / 未做事项

- **未 commit / push**：按本 run 规则所有改动留在工作区；需后续按用户指示拆分提交。
- **Stage 11 评审 / 范围确认**：建议 `0.11.0`，Stage 11 起编号仍提议待确认。
- **Studio 已知限制**：仅本机单用户 loopback（无 TLS / 多用户 / 公网）；CPU 完整分辨率导出同步等待、可能数秒至数十秒，无后台进度 / 取消 UI（断开连接只在重操作间尽早停止）；页面预览是降分辨率近似；自动蒙版仅启发式（无真实分割模型，建筑 / 人物不猜）；无蒙版叠加预览 / 节点启停 / 撤销重做 UI；极大图（接近 64MP 上限）仍有较高瞬时内存；自动方案缓存蒙版内存未单独计数；不存在子风格配方 / 真实参考集校准 / `mono` 预设 / Agent 工具。
- **用户决策项**：Stage 11 起拆分编号 / 交付范围 / 是否 `0.11.0`；是否接受同步导出等待 / 是否需要异步导出进度；split-tone 默认色域边界与黑白 + split-tone 仅 warning；本地参考集；`mono` 预设；是否保留 / 如何拆分提交当前工作区。
- **Stage 10 已知边界**（未改，仅文档化）：Clarity 大 sigma 降采样低通近似、无降噪 / coring、高饱和高光裁切比例略升；Split-tone 默认 tint 推高暗冷 `R=0`、降低暖高光彩度、暖暗部可能绿灰 / 橄榄、`balance` 振幅副作用、近白保护较宽、**单色图会被染色**；不是超分 / 恢复失焦 / 背景虚化 / 夜景 / 光源生成。

## 5. 关键命令 / 文件速查

```bash
# 状态 / 测试（当前工作区 414 OK）
git status --short --branch
git diff --stat
python -m unittest discover -s ai_photography/tests -t .
python -m unittest ai_photography.tests.test_clarity_stage10 -v                 # 21
python -m unittest ai_photography.tests.test_clarity_adversarial_stage10 -v     # 6
python -m unittest ai_photography.tests.test_split_tone_stage10 -v              # 19
python -m unittest ai_photography.tests.test_split_tone_adversarial_stage10 -v  # 29
python -m unittest ai_photography.tests.test_studio_stage10 -v                  # 18
python -m unittest ai_photography.tests.test_studio_security_stage10 -v         # 13
python -m unittest ai_photography.tests.test_substyles_stage9 -v               # 16
node --check ai_photography/studio/static/app.js

# 本地基准 / smoke（输出在 build/，不提交）
python build/team/studio_perf_stage11.py
python build/team/validation/stage10_validation.py
python build/team/validation/probe2.py
# 页面 smoke（需要本机 Chrome；上一轮日志 build/team_reports/studio-ui-smoke.log）
node build/team/studio_ui_smoke.mjs

# 本地 Studio（仅本机调试；未提交 / 未交付）
python main.py studio --port 8765 --open
python main.py studio --port 0
```

| 文件 / 资料 | 说明 |
| --- | --- |
| `docs/studio.md` | Stage 11 Studio 用户 / 安全 / 错误码 / 性能 / 限制文档 |
| `docs/primitives.md` / `docs/primitives-validation.md` | Stage 10 原语文档与真实照片验证 |
| `build/team_reports/final-review.md` | 本轮终审报告：发现按严重度、修复、遗留、提交拆分 |
| `build/team_reports/studio-hardening.md` | 上一轮 Stage 11 硬化总报告 |
| `build/team_reports/studio-ui-smoke.log` | 无头 Chrome smoke 日志（20 checks OK） |
| `build/team_reports/principles-design-review.md` | Stage 10 设计预审 B1–B7 |
| `build/studio_bench/perf_final_review.out.txt` 等 | 终审 12MP / 放大真实照片基准输出（`build/` 不入库） |

## 6. 一句话交接

**Stage 10 原语（Clarity 含扩展高光连续性修复 + Split-tone）与 Stage 11 本地浏览器调色台硬化均已在工作区完成、尚未 commit / push；当前 414 tests OK、`node --check` 通过、`clarity.py` / `split_tone.py` 未改行为 / 默认值、版本仍 0.10.0；终审修复了 `color_reflective_layers` 过时文案、`render_session` 取消检查缺口与文档本机路径，并同步所有根文档（Studio 仅本机 loopback、CPU 导出可能数秒至数十秒、预览近似、自动蒙版启发式、子风格全部 `constraints_only`、无配方 / 校准 / mono / Agent）。下一步：先按拆分提交 Stage 10 原语，再评审并单独提交 Stage 11（建议 0.11.0），随后等用户参考集做 Stage 12；不要丢弃工作区改动、不要把未提交 Studio 写成已发布。**

---

*本文件由 lead 在 2026-12-19 终审 run 更新；未 commit / push；本地证据在 `build/`（不提交）。*
