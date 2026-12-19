# 进度文档（PROGRESS）

> 活文档：记录项目进度、用户反馈、验收结果、待办与已知问题。接手前请同时读
> [`HANDOFF.md`](HANDOFF.md)、[`CLAUDE.md`](CLAUDE.md)、[`README.md`](README.md)。
>
> 最近更新：2026-12-19（Asia/Shanghai，Stage 11 Studio 硬化工作区完成 + 终审 / 根文档同步）。
> 当前版本：`0.10.0`（按本轮规则未 bump）；当前工作区测试：**414 个全部通过**（原语及
> 前序 382 + Stage 11 Studio 功能 18 + Studio 安全 / 资源 13 + 子风格文档文字回归 1）。
> 当前阶段：**Stage 10 非生成式原语与 Stage 11 本地浏览器调色台硬化均已在工作区完成
> 实现 / 测试 / 文档，均尚未 commit / push / 合入**；交付按拆分分别进行（Stage 11 建议
> 版本 `0.11.0`）。
> 下一步执行计划见 [`NEXT_STEPS.md`](NEXT_STEPS.md)；交接优先读 [`HANDOFF.md`](HANDOFF.md)。

## 1. 一句话状态

在第九阶段“参考驱动的子风格与训练约束层”的基础上，Stage 10 补齐了两个非生成式
原语：`ClarityEffect`（清晰度 / 局部微对比，含扩展高光 `strength→0+` 连续性修复；
大 sigma 用降采样低通近似 + tanh 软限幅 + 影调 / 色域保护）与 `SplitToneEffect`
（OKLab 加色式冷暖分离，逐像素；不生成光源 / 夜景 / 内容）；操作目录 **18 种操作 /
10 个效果**，文档 `docs/primitives.md`、`docs/primitives-validation.md` 已写入。
**Stage 11 本地浏览器调色台硬化也已在工作区完成**：预览降分辨率近似 / 导出完整分辨率、
自动蒙版方案缓存一致、并发 429、文件头尺寸检查、Host + Origin/Sec-Fetch-Site、契约字段、
安全测试、`docs/studio.md`、12MP 基准与本地无头 Chrome smoke；但**尚未 commit / 交付**，
仅本机 loopback、CPU 导出可能数秒至数十秒、预览是近似、自动蒙版是启发式（无模型 /
建筑人物不猜）、子风格仍全部 `constraints_only`（**无配方 / 真实参考集校准 / `mono` /
Agent**）。split-tone 默认值未改变，已知色域边界已文档化；不下载 / 转载参考作品，
不训练模型；第八阶段自动蒙版、第七阶段柔和写实、8 个预设与 18 + 7 个 Agent 工具保持可用。

## 2. 阶段进度

| 阶段 | 状态 | 内容 | 提交 / 备注 |
| --- | --- | --- | --- |
| 第一阶段 | ✅ | 图像 I/O、基础调整、非破坏性流水线、历史、导出、CLI、测试 | `317c0c6` |
| 第二阶段 | ✅ | 蒙版系统、局部调整、白平衡、高光与阴影、曲线、HSL | `2a3e87d` |
| 第三阶段 | ✅ | 图像分析、非生成式氛围 / 光照效果、训练样本格式、性能 | `65de907` |
| 第四阶段 | ✅ | 内容守卫 / 审计、SQLite 工程持久化、工程 → 训练样本桥 | `c3b747f` |
| 第五阶段 | ✅ | Agent 工具调用接口（不接 LLM）、目录 / 校验 / 确认门控 | `82b077e` |
| 第六阶段 | ✅ | 大胆但写实：阳光 / 天空调色 / 植被、预设 + 偏好 | `27710f3`（文档 `56b28f4`） |
| 第七阶段 | ✅ | 感知柔化：`FilmicToneEffect`、OKLab `VibranceAdjustment`、8 预设、调研 | `8e40258` + 文档 `c5be8e1` + 合并 `083a025` + 记录 `36b9a6f`；已推送 |
| 第八阶段 | ✅ | 自动蒙版 + 局部规划（启发式 + 模型 / 外部蒙版）+ CLI + 示例 + 23 测试 + 交接 / 进度 | 一次提交 `ccce900`（`feat(stage-8): add auto masks, local planning, and handoff docs`）；已推送 `main` 与 `feat/stage-8-auto-masks` |
| **第九阶段** | ✅ **本次** | **参考库 + 7 个子风格 ID + 四类操作逻辑 + 52 度量 + 本地参考集校准 / 候选检查 + CLI + 示例 + 15 测试 + 文档** | 提交标题 `feat(stage-9): ...`（哈希见 `git log --oneline -4`）；已合入 `main` 并推送；`docs/substyles.md`、`HANDOFF.md`、`PROGRESS.md` 同步 |
| **第十阶段** | ✅ **原语已实现 / 验证 / 文档（待提交）** | **仅原语交付**：`ClarityEffect`（含连续性修复）+ `SplitToneEffect`、导出 / catalog（18 操作 / 10 效果）、75 个原语测试（当前工作区 414）、`docs/primitives.md`、`docs/primitives-validation.md`；子风格保持 `constraints_only`；Stage 11 Studio 文件不随 Stage 10 交付 | 分支 `feat/stage-10-primitives-studio`；**尚未 commit / push / 合入**；设计 / 验证报告在 `build/`（不提交）；详见 §3.6 |
| **第十一阶段（提议拆分，待用户确认）** | ✅ **Studio 硬化工作区完成（待评审 / 提交）** | 本地浏览器调色台：预览降分辨率近似 / 导出完整分辨率、自动方案完整原图规划一次并缓存、并发 429、解码前文件头尺寸上限 / 解压炸弹 413、会话内存 / 临时字节预算驱逐、Host + Origin / Sec-Fetch-Site、无 CORS / OPTIONS 405 / CSP / XFO / CORP、契约字段 / 错误码、前端单飞 / 导出暂停、`docs/studio.md`、18 功能 + 13 安全测试、12MP 基准、本地无头 Chrome smoke；**仅本机 loopback、CPU 导出可能数秒至数十秒、预览近似、自动蒙版启发式、无配方 / 校准 / `mono` / Agent**；版本仍 `0.10.0` | 工作区完成、**尚未 commit / push**；建议单独交付 `0.11.0`；**不属于 Stage 10 交付**；详见 §3.7 与 `docs/studio.md` |
| 下一阶段 | ⏳ 待确认（提议） | 先提交 Stage 10 原语，再评审 / 提交 Stage 11 Studio；随后 **Stage 12（原 Stage 11）**：参考集校准 + 子风格配方；**Stage 13（原 Stage 12）**：交互窗口增强 / Agent 工具 / `mono` 预设；WP4 长期 | 见第 5 节；Stage 11 起编号为提议，待用户确认 |

## 3. 第九阶段（参考驱动的子风格与训练约束）验收

### 3.1 用户来源与理解

用户发来可直接关注的摄影师 / 平台参考，并强调：

> 这些账号更适合作为“视觉参考库”，而非“参数标签源”。你在训练算法时真正需要的，
> 仍然是从这些作品中提取出的操作逻辑（暗部过渡策略、清晰度分配方式、冷暖面积
> 比例）……判断某种“层次丰富”的效果在不同场景下是否稳定出现，从而决定是否将其
> 纳入某个子风格 ID 的训练约束。

据此判断：本阶段不应直接做“摄影师名字预设”或下载作品训练，而应先做**操作逻辑 +
可测度量 + 参考集校准 + 子风格 ID 约束**；训练本身仍由用户实施。本阶段属于现行
非生成式原则内的风格 / 训练前准备，走 `feat/stage-9-substyles` 合入 `main`。

### 3.2 已实现（真实代码，不是规划）

- [x] 参考库：9 个来源（Dimpy Bhalotia、Pure Street Photography、Rui Palha、
  Saul Leiter 纪念页、Saul Leiter Foundation、Dario Bonetto、Todd Hido、
  Lasse Erkola、Alex Webb / Rebecca Norris Webb）；账号类型区分、focus / use_for /
  cautions / 公开 context 链接；不保存 / 不下载 / 不转载作品；
- [x] 7 个子风格 ID（全部 `constraints_only`）：`mono_quiet`、`mono_light_street`、
  `color_reflective_layers`、`clarity_asymmetry`、`night_cold_warm`、
  `night_cyan_orange`、`complex_color_layers`；每个含暗部过渡 / 清晰度分配 / 冷暖面积 /
  色彩层次四类操作逻辑与 `key_metrics`；ID 不含摄影师名字；
- [x] `StyleProfileAnalyzer` / `StyleProfile`：52 个可解释度量（`ToneProfile` 19 /
  `ClarityProfile` 15 / `ColorProfile` 18）；`max_side=1024`；sRGB luma + OKLab；
  单色判定复用启发式口径；可选 `--mask`（“应更清晰区域”）；
- [x] 校准：`calibrate_substyle` / `calibrate_substyle_directory`；观察包络
  min / max、mean / std（ddof=0）、p25 / median / p75；布尔一致值；缺蒙版 /
  小样本（<8）/ 布尔不一致 / 部分缺失 warnings；`coverage` complete / partial；
  `substyle-calibration/1` 保存原子写入、加载严格校验、不记录路径 / 图片 / 哈希；
- [x] 检查：`check_substyle`；逐项 pass / fail / unknown；整体 pass / fail /
  partial / unknown；强制相同 `max_side`；缺蒙版 / 未校准不伪装通过；退出码
  0 / 2 / 3 / 1；
- [x] CLI `substyle`：`list` / `profile` / `calibrate` / `check` 与 `--json`、
  `--mask`、`--mask-dir`、`--output`、`--max-side`、`--source-note`；
- [x] `examples/substyle_workflow.py`：独立可运行，与 CLI 共用 run 函数；
- [x] 15 个新测试；全套 **307 个**通过；
- [x] `docs/substyles.md`；README / CLAUDE / HANDOFF / PROGRESS 更新；
- [x] 本地工具可复现验证：黑白建筑原图 / 自动方案 / 旧全局柔调的 P05、死黑、暗部
  细节占比、monochrome；详见 `docs/substyles.md` §6（**不是**子风格校准）；
- [x] 未新增运行依赖；未改 `TrainingSample` schema / `Editor` / `ContentGuard` /
  `looks/` / `auto/` / `masks/`。

### 3.3 关键行为与数字

- 参考库：9 个来源；7 个子风格；52 个度量；当前全部 `constraints_only`。
- 合成测试（`test_substyles_stage9.py`）：
  - 灰阶渐变 64×64：P05≈0.0476、P95≈0.9524、死黑≈3.125%、暗部 / 高光各 25%、
    `monochrome=true`、暖 / 冷面积为 0、`warm_cool_area_ratio=None`；
  - 暖 / 冷各半图：暖 0.5 / 冷 0.5、ratio=1.0、balance=0、色相熵≈1.0 bit；
  - 夜景上暖窗（20% 面积）下冷暗部（80%）：暖 / 冷 = 0.2 / 0.8、balance=-0.6、
    暖高光=1.0、冷阴影=1.0、ratio=0.25；
  - 中央细节 / 外围安静：中央 / 外围细节比≈9.2、蒙版内外比≈9.2、蒙版覆盖 25%；
  - 校准：4 张 B&W → coverage complete、monochrome 参考值 True、小样本提醒；
    彩色候选 → fail（至少 monochrome + 亮度）；混合 B&W / 彩色 → monochrome
    required_value=None、检查 partial / unknown；`clarity_asymmetry` 缺蒙版 →
    partial；参考集缺蒙版 → coverage partial / missing mask 指标；保存 / 加载
    往返；篡改（schema / 子风格 / metrics / 边界 / kind / count / 非 key 度量 /
    布尔类型）全部被拒；
  - CLI：list / profile / calibrate / check 的文本 / JSON / 退出码 / 错误路径。
- 本地（不提交、分析长边 1024）黑白建筑原图 / 自动方案 / 旧全局柔调：
  - P05：0.0084 / 0.0783 / 0.0431；死黑：0.3427 / 0 / 0；
  - 暗部细节占比：0.402 / 0.352 / 0.284；中央 / 外围细节比：1.083 / 1.076 / 1.058；
  - 均 `monochrome=true`；P95：0.4911 / 0.5187 / 0.5725；
  - 说明：这些值证明度量与已有方案的变化方向一致；**没有**校准 `mono_quiet`，也
    不能据此说自动方案“通过了 mono_quiet”；建筑照题材与街头参考不同。
- 参考库仍**没有**真实参考集校准；`docs/substyles.md` 中的操作逻辑是待校准假设；
  具体数值需用户本地参考图产生。

### 3.4 验证命令

```powershell
python -m unittest discover -s ai_photography/tests -t . -v   # 当前工作区 414 个通过（第九阶段时 307）
python -m unittest ai_photography.tests.test_substyles_stage9 -v
python main.py substyle list --json
python main.py substyle profile build/architecture/IMG_20261030_150643_677.jpg --json
python main.py substyle calibrate mono_quiet build/references/mono_quiet --output build/calibrations/mono_quiet.json
python main.py substyle check mono_quiet build/calibrations/mono_quiet.json 候选成片.jpg
```

### 3.6 第十阶段（非生成式原语，拆分交付）验收

**用户 / 团队决定**：Stage 10 WIP 同时含原语与本地浏览器调色台 MVP；MVP 有性能 /
安全 / 契约 P0 阻塞，因此**拆分交付**：Stage 10 只交付两个原语 + 导出 / catalog /
测试 + 文档（版本 `0.10.0`）；`ai_photography/studio/`、`main.py` studio 接线、
`test_studio_stage10.py` 留在工作区给 Stage 11，**不描述为已交付**。

**已完成**：

- [x] Step 1 Clarity 连续性缺陷修复：`effects/clarity.py` 对输入已有 `>1` 通道的扩展
  高光余量不再做高侧色域压缩，保留余量至流水线最终裁剪；`strength→0+` 连续；
  `test_clarity_stage10.py` 修正旧错误期望 + `test_clarity_adversarial_stage10.py`
  新增 6 个测试（连续性 / B6 噪声增益上界 / 降采样近似误差 / 跨半径 halo）；
- [x] `SplitToneEffect` 实现 + 19 个实现测试 + 29 个独立对抗测试（0 Blocker /
  4 Should / 7 Nice）；默认参数未改变；S1–S4 与色域边界写入文档；
- [x] 集成：操作目录 18 种 / 效果 10 个；`available_adjustments()` / `available_effects()`
  更新；Agent catalog（`clarity` / `split_tone`）；`__version__ = "0.10.0"`；
- [x] 文档：新建 `docs/primitives.md`（API / 参数 / 默认 / 行为 / 保证 / 局限 / 蒙版 /
  与 look 组合；明确 Clarity 用降采样低通近似而非字面全分辨率高斯 + 连续性修复；
  Split-tone S1–S4、`L` 漂移 ≤约 0.02、暖暗部绿灰 / 抵消、balance 振幅副作用、
  近白保护较宽、暗冷 `R=0` 与暖高光降彩、单色图染色、不要与 mono/黑白预设组合；
  明确不是超分 / 失焦恢复 / 背景虚化、不生成光源 / 夜景）；
- [x] 文档：新建 `docs/primitives-validation.md`（真实照片 / 合成演示图只读验证）：
  细节能量、halo 代理、平均亮度漂移、蒙版 vs 非蒙版、`golden` 组合与连续性案例；
  split-tone 跨强度补充；脚本 / 输出在 `build/team/validation/`（不提交）；
- [x] 根文档同步：README / CLAUDE / PROGRESS / NEXT_STEPS / `docs/substyles.md`
  （版本 0.10.0、18 操作 / 10 效果、子风格全部 `constraints_only`、Stage 11 起拆分
  编号为提议待确认；当时 Studio MVP 仅工作区，现已在工作区完成 Stage 11 硬化但未提交）；
- [x] `substyles/catalog.py` 仅更新过时文字（不再说“没有 clarity / split-tone 效果”），
  **全部子风格保持 `constraints_only`**；
- [x] `HANDOFF.md` 同步为新状态（Step 1 fixed、拆分 chosen、docs done、待提交）。

**关键验证数字（本地只读；详见 `docs/primitives-validation.md`）**：

- Clarity：黑白建筑 / 花照 / 合成图 s=0.3–1.0 细节能量 ×1.17–1.90、中调 ×1.21–1.95；
  平均亮度漂移最大约 +0.0027；`max|ΔY|` ≤0.100；halo 代理 max over/under ≤0.100；
  合成阶跃 over/under 0.09803；蒙版外 max`|ΔY|`=0；`golden` 后花照 32.53% 像素带
  `>1` 余量（合成图 0.628%、黑白建筑 0）；三图 `strength=1e-6` 最大差 <5e-7、
  `B>0.05` 像素 0；
- Split-tone 默认 `strength=0.6`：合成图 `dark&cool` 新 `R≤0.001` 0%→14.09%、
  全图 `R==0` 0%→4.28%；花照 `R==0` 5.80%→17.51%、暖高光 `L≥0.85` C 0.1771→0.1337；
  黑白建筑平均彩度 0.0054→0.0139（1.0 时 0.0205、有色面积 22.87%，仍
  `monochrome=True`）；纯黑 / 纯白保护、Y 均值漂移小；默认值不变。

**测试结果**：`python -m unittest discover -s ai_photography/tests -t .` →
**414 tests OK**（原语及前序 382 + Stage 11 Studio 功能 18 + Studio 安全 / 资源 13 +
子风格文档文字回归 1；Studio 测试不随 Stage 10 交付）。
**尚未提交 / 推送 / 合入**；`main` 仍是 Stage 9 收尾（以 `git log` 为准）。

### 3.7 第十一阶段（本地浏览器调色台硬化，工作区完成、未提交）

**已完成（工作区）**：

- [x] 预览 / 导出分离：`/api/render` 从原图缩到长边 ≤ `preview_max_side`（默认 1200，不放大）
  后渲染并基于预览计算 `result_profile`（`result_profile_scope="preview"`）；只有
  `/api/export` 完整分辨率；自动蒙版计划在完整原图规划一次并缓存，预览用缩小蒙版、
  导出用完整蒙版，节点 / 摘要一致；前端预览单飞 / 最新待发 / 导出暂停并补渲染；
- [x] 资源 / 并发：全局渲染信号量（默认 2）+ 每会话锁非阻塞 429 `busy`；断开客户端
  取消钩子（构建 Editor / render / encode / profile 之间检查；终审补 encode 后 /
  profile 前检查）；解码前文件头尺寸解析（PNG / JPEG / WebP / BMP / TIFF）+ 64MP /
  单边 16384 上限；会话不长期存 `ImageData`，请求内重解码；会话 32 / 临时字节 256MiB
  驱逐；超限上传短暂排空后 413、chunked 411；
- [x] 安全：保留 Host 白名单并拒绝恶意 / 空 Host（缺失 Host 的 HTTP/1.0 按契约放行）；
  写操作 `Origin` / `Sec-Fetch-Site` 同源策略（403 `forbidden_origin`）；OPTIONS 405 无
  CORS；CSP / XFO / CORP / nosniff / no-referrer / no-store；错误只记异常类型、响应不
  泄漏路径 / token / traceback；静态 503 无包内路径；前端无 innerHTML / eval / 外部 URL；
- [x] 契约字段 / 文案：`auto_mask` 忽略 look / strength / preference 仍校验；`look: null`
  = natural；恒等对象仍加节点；`nodes` 精确 6 键；profile null 说明；未知顶层字段 /
  重复 JSON 键 400；错误码映射；导出参数 / alpha；`auto_plan` 新字段；`main.py studio`
  文案与 `--port 0`；`meta.notes` / `features` 边界；黑白 + split_tone 非阻塞 warning；
  `substyles/references.py` 与 `catalog.py` 清理过时“没有 clarity”文字（仍全部
  `constraints_only`）；
- [x] 测试 / 文档 / 证据：`test_studio_stage10.py` 18、`test_studio_security_stage10.py`
  13（终审补取消检查 1 个）、`test_substyles_stage9.py` 16（终审补文字回归 1 个）、
  `docs/studio.md`、根文档同步；本地 `build/`：12MP 基准、无头 Chrome smoke 20 项通过、
  报告；
- [x] 终审修复：`color_reflective_layers` clarity 文案残留；`render_session` 取消检查；
  清理文档本机路径并加静态回归；Host 首页 token 保护测试补强。

**限制（如实记录）**：仅本机单用户 loopback（无 TLS / 多用户 / 公网）；CPU 完整分辨率
导出同步等待、可能数秒至数十秒，无后台进度 / 取消 UI；页面预览是降分辨率近似；
自动蒙版仅启发式（无内置分割模型，建筑 / 人物不猜）；子风格全部 `constraints_only`，
无配方 / 真实参考集校准 / `mono` / Agent；参考库仅文字元数据；未改 `ClarityEffect` /
`SplitToneEffect` 行为 / 默认值；未 bump 版本（仍 `0.10.0`）。本轮终审独立复测 12MP
基准：上传 0.69 s、预览 0.78 / 1.04 / 1.36 s、导出 7.51 / 11.14 / 12.96 s；放大的真实
花照 / 建筑照 12MP 预览 0.73–1.51 s、导出 7.06–12.93 s（本容器 CPU；旧开发机 58 s
全渲染 / 6 s 预览数字来自更慢机器，低功耗 / Windows 仍可能数十秒）。

**尚未 commit / push**；建议单独提交（`0.11.0`），不混进 Stage 10。

## 4. 用户反馈 / 决策时间线

| 日期 | 用户反馈 / 决定 | 我们的处理 |
| --- | --- | --- |
| 2026-12-17 | 第六阶段“大胆版”花照：“不够柔和，有太多死黑，画面过于油腻”；希望算法理解人类大脑接受度，可查论文 / 参考艺术家摄影师 | 第七阶段调研 + 重写影调 / 色彩（胶片柔调、OKLab 自然饱和度、8 预设）；死黑归零、彩度保留 |
| 2026-12-18 | 发来黑白建筑照“试试” | 纯黑白柔调配方；发现现有预设会给黑白片加色调；交付对照 |
| 2026-12-18 | “这个算法你做交互窗口了吗” | 如实回答没有，只有 CLI / API / Agent 工具；建议浏览器或桌面窗口 |
| 2026-12-18 | “你打开命令行窗口我看看” | 写了本地临时命令行交互台并在 Windows Terminal 打开；用户可输入编号试用 |
| 2026-12-18 | “他能不能根据照片，自主使用蒙版” | 说明当时能力边界；提出启发式、模型、两者都做三个方案 |
| 2026-12-18 | “那你就两者都做吧，做好提交一次，外加请你做一个交接文件跟进度文件，我可能会交手给 codex 和 grok bot” | 第八阶段：启发式 + 模型 / 外部蒙版 + 自动规划 + CLI + 测试 + 交接 / 进度；一次提交 |
| 2026-12-18 | 提供 7 位摄影师 / 平台参考（含 Pure Street、Saul Leiter 纪念页 + 基金会等），强调“视觉参考库，而非参数标签源”；要提取暗部过渡 / 清晰度分配 / 冷暖面积等操作逻辑，判断不同场景稳定性，再决定是否纳入子风格 ID 训练约束 | 第九阶段：参考库 + 7 个子风格 ID + 四类操作逻辑 + 52 度量 + 本地参考集校准 / 检查；**不做**摄影师预设 / 下载作品 / 训练 / 生成式；`constraints_only`；详见 `docs/substyles.md` |
| 2026-12-19 | “交接文件怎么样了，请你写好后面要干什么” | 新增 [`NEXT_STEPS.md`](NEXT_STEPS.md)：把后续拆成 WP0 参考集 / Stage 10 原语 / Stage 11 校准配方 / Stage 12 UI·Agent·mono / WP4 长期；HANDOFF / PROGRESS / README / CLAUDE 同步；**默认立即开始 Stage 10**（`ClarityEffect` + `SplitToneEffect`），同时等用户本地参考集 |
| 2026-12-19 | Stage 10 进行中：用户要求暂停并先写交接文件；恢复后要求继续完成原语交付（Clarity 连续性修复 + 文档 / 验证；拆分交付） | 修复 Clarity 扩展高光连续性 + 6 个对抗测试；确定拆分：Stage 10 只交付原语（版本 0.10.0），Studio MVP 留工作区给 Stage 11；新建 `docs/primitives.md` / `docs/primitives-validation.md`；同步 README / CLAUDE / PROGRESS / NEXT_STEPS / `docs/substyles.md` / catalog 文字；子风格仍全部 `constraints_only`；split-tone 默认值不变；尚未 commit / push |
| 2026-12-19 | Stage 11 Studio 硬化 + 独立终审 / 文档一致性 | 工作区完成 Studio 硬化（预览 / 导出分离、并发 429、文件头尺寸检查、Host / Origin、安全测试、`docs/studio.md`、12MP 基准、无头 Chrome smoke）；独立复测 12MP 及放大真实照片耗时；终审修复 `color_reflective_layers` 过时文案、取消检查缺口、文档本机路径；根文档同步为 Stage 10 + Stage 11 均工作区完成待提交（414 tests）；仍未 commit / push，版本仍 0.10.0 |

**用户偏好线索**：

- 喜欢柔和、真实、不油腻、不要死黑；同时接受“大胆一点”但必须写实；
- 关注黑白照片是否被尊重（不要随意上色 / 加色调）；
- 明确想要“根据照片自主使用蒙版”，愿意两种路线都做；
- 计划把基础代码交给 Codex / Grok Bot，并计划在 Jetson 上自行训练模型；
- 多次询问交互窗口，说明**可视化 / 可操作界面是强需求**；
- 现在明确强调参考是“视觉参考库”而非“参数标签源”，要操作逻辑 / 场景稳定性 /
  子风格训练约束；**不能**直接把艺术家名字做成预设或复制具体作品；
- 目前未确认：黑白建筑最终偏好、`mono` 预设、浏览器 vs 桌面、Agent 工具优先级、
  本地参考集分组与规模；Stage 11 起的拆分编号（Stage 11 Studio 硬化 / Stage 12
  校准配方 / Stage 13 Agent·UI·mono）为提议，待用户确认；split-tone 默认色域边界与
  单色图染色只文档化、未改默认值 / 未加自动禁用行为。

## 5. 后续计划（摘要；完整执行清单见 [`NEXT_STEPS.md`](NEXT_STEPS.md)）

> 2026-12-19 更新。详细参数建议、验收标准、风险、默认决策在 `NEXT_STEPS.md`；
> 本节只保留进度视角的摘要，避免两处漂移。**Stage 11 起的编号为拆分提议，待用户确认**
> （原 Stage 11 校准配方 → Stage 12；原 Stage 12 Agent / mono → Stage 13）。

| 顺序 | 工作包 | 谁做 | 依赖 | 交付 / 备注 |
| --- | --- | --- | --- | --- |
| 0（并行） | **WP0 本地参考集** | 用户 | 无 | 每目标子风格 8–20 张；`clarity_asymmetry` 蒙版；放 `build/references/`，不入库 |
| 1 | **Stage 10 / WP1：非生成式原语** | 编码代理 | 无 | **已实现 / 验证 / 文档（待提交）**：`ClarityEffect` + `SplitToneEffect` + 测试 + 真实照片验证；不做配方 / 预设；Studio 文件不随 Stage 10 交付 |
| 2 | **Stage 11（新拆分）：本地浏览器调色台硬化** | 编码代理 | Stage 10 提交；工作区 MVP；用户确认范围 | **工作区完成、尚未提交 / 交付**：预览 / 导出分离、并发 429、文件头尺寸上限、会话内存 / 临时预算、Host / Origin、契约字段、`test_studio_security_stage10.py`、`docs/studio.md`、无头 UI smoke、12MP 基准；仍仅本机 loopback、预览近似、CPU 导出可能数秒至数十秒、自动蒙版启发式、无配方 / 校准 / `mono` / Agent；建议 `0.11.0` |
| 3 | **Stage 12（原 Stage 11）：校准 + 子风格配方** | 编码代理 + 用户参考 | WP1 + WP0；建议先硬化 Studio | 校准 JSON、稳定性记录、`apply_substyle`、部分子风格 `recipe_available` |
| 4 | **Stage 13（原 Stage 12）：交互窗口增强 + Agent + `mono`** | 编码代理 | 用户确认；Stage 11 UI 基础 | 体验增强；Agent 工具；`mono` 待确认 |
| 5 | **WP4：模型 / 场景 / 性能 / 训练衔接** | 用户 + 编码代理 | 用户模型 / 数据 | 分割模型接入、更多场景、性能、schema 评估 |

### 5.1 默认下一步（用户未特别指示时）

- [x] **Stage 10 原语（已实现 / 验证 / 文档；待提交）**：`ClarityEffect`（含扩展高光
  连续性修复）+ `SplitToneEffect`、导出 / catalog（18 操作 / 10 效果）、75 新测试、
  `docs/primitives.md` / `docs/primitives-validation.md`；**不做**子风格配方 / 预设，
  `constraints_only` 未改；**Studio 文件不随 Stage 10 交付**（Stage 11 已在工作区完成硬化、未提交）；
- [x] **Stage 11（提议，待确认）：本地浏览器调色台硬化（工作区完成、尚未提交 / 交付）**：
  `ai_photography/studio/` + `main.py studio` + `docs/studio.md`；预览 / 导出分离、并发 429、
  上传解码像素上限、会话内存 / 临时预算、Host + Origin、契约字段、功能 18 + 安全 13
  测试、无头 UI smoke、12MP 基准均完成；**仍仅本机 loopback、CPU 导出可能数秒至数十秒、
  预览近似、自动蒙版启发式、无配方 / 校准 / `mono` / Agent**；建议单独提交 `0.11.0`
  （待评审 / 用户确认）；
- [ ] **同时请用户准备参考集**：`mono_quiet`、`clarity_asymmetry`、`night_cold_warm`
  等优先；`clarity_asymmetry` 准备“应更清晰区域”蒙版；本地、多场景、不入库。
- [ ] **参考集到位后（Stage 12，原 Stage 11）**：`substyle calibrate` → 稳定性检查 → 已校准约束下
  实现 `apply_substyle`（普通节点 + 蒙版 + 原语；守卫预检；`clarity_asymmetry` 必须
  有蒙版；未验证的保持 `constraints_only`）；不复制作品、不生成内容。
- [ ] **可并行 / 用户确认后（Stage 13，原 Stage 12）**：在 Stage 11 硬化后的本地
  浏览器调色台上做体验增强（自动蒙版 / 子风格 profile·校准·check 面板、蒙版叠加 /
  前后对比 / 历史 / 导出不覆盖原图）；Agent 工具（不接 LLM）；`mono` 预设等用户确认。
- [ ] **WP4**：用户 Jetson 分割模型接入、更多真实场景（人像肤色 / 夜景 / 霓虹 /
  雪景 / 强逆光 / 建筑细边缘）、性能基准、训练衔接 / schema 评估；内容编辑需用户
  明确批准并另立实验。

### 5.2 参考集未到 / 用户优先级变化时

- 参考集未到 → **不写配方、不伪造校准、保持 `constraints_only`**；Stage 10 原语与
  Stage 11 Studio 硬化均在工作区完成待提交；后续 Stage 12 保持阻塞等待参考图。
- 用户要求先看界面 → Stage 11 硬化已在工作区完成但尚未提交 / 交付，不能描述为已发布；
  评审 / 提交后可本地启动（仅 loopback、CPU 导出可能数秒至数十秒、预览近似、自动蒙版
  启发式、无配方 / 校准 / `mono` / Agent）；Stage 12 仍等参考集；UI 不能替代校准 / 配方。
- 用户未确认 `mono` → 不添加（仍 8 预设）；未确认浏览器 / 桌面 → 默认浏览器；
  未确认 schema → 保持 1.0，用 `Feedback.tags` 的 `substyle:<id>` / 外部 manifest。
- 内容编辑 / 天空替换 / 生成式 / 自动审美 / LLM 编排：当前不做；必须用户明确要求
  并另立阶段 / 修改原则；不要偷偷混入。

### 5.3 P2 长期

- [ ] 训练衔接（校准 JSON / `substyle:<id>` → 用户训练 / 筛选；schema 变更需确认）；
- [ ] 蒙版质量评估（IoU / 边缘误差 / 失败案例）、置信度 / 阈值学习；
- [ ] 真实分割模型接入（`MaskProvider` / `--provider-dir`）；模型适配器按需；
- [ ] 性能 / 缓存 / Jetson 实测；批量校准与风格分析基准；
- [ ] LLM 实际接入 / 自动 Agent 编排 / 审美学习（用户明确要求后；审美学习靠后）；
- [ ] 高级光照 / 内容编辑（**只有用户明确同意放宽核心原则后才考虑**）；
  `experiment/content-edits` 仍等待批准。

## 6. 已知问题 / 风险（接手请保留在文档里，不要隐藏）

1. **没有真实参考集校准**：所有子风格都是 `constraints_only`；操作逻辑是待校准假设；
   `docs/substyles.md` 的阈值建议不是已验证艺术标准；没有真实作品上的稳定区间。
2. **没有子风格配方 / 自动选参**：Stage 10 已实现 `ClarityEffect`（清晰度 / 局部
   微对比）与 `SplitToneEffect`（冷暖分离）两个非生成式原语，但没有 `apply_substyle`
   / 自动选参 / 配方 / 真实参考集校准；所有子风格仍 `constraints_only`；不能生成反射 /
   雨雾 / 霓虹 / 光源 / 遮挡；`looks/` 仍 8 个预设。
   - **Clarity 已知限制**：大 sigma 用降采样低通近似（非字面全分辨率高斯）；无降噪 /
     coring（中调噪声增益约 1+strength）；深阴影 / 高光保护会减弱效果；高饱和花照
     最终裁剪高光比例略升；不是超分 / 恢复失焦 / 背景虚化 / 细节生成；
   - **Split-tone 已知边界（默认值未改）**：默认 tint 会推高暗冷像素 `R=0`（合成图
     `dark&cool R≤.001` 0%→14.09% @0.6；花照 `R==0` 5.80%→17.51%）并降低暖高光彩度
     （花照 `L≥.85` C 0.1771→0.1337）；暖暗部加色可能先降彩并变绿灰 / 橄榄；`balance`
     压缩让位一侧峰值；近白保护较宽（峰值 sRGB≈0.85，亮高光几乎不暖）；**单色 / 黑白
     图会被染色**（黑白建筑 C 0.0054→0.0139 @0.6 / 0.0205 @1.0，有色面积 22.87%），
     **不要与 mono / 黑白预设组合**；不是光源 / 夜景生成器；详见 `docs/primitives*.md`；
3. **度量是代理**：高色相熵 ≠ 高级撞色；高细节 ≠ 清晰好看；低死黑 ≠ 柔和正确；
   暖 / 冷分类（暖 `[330,360) ∪ [0,110)`、冷 `[170,290)`、`C>=0.03`）是近似；
   黄色归暖、绿色归 other、低彩归中性；清晰度受分辨率 / 编码 / 锐化 / 噪声影响；
   中央 / 外围不是主体；`--mask` 才能测“分配给谁”。
4. **`clarity_asymmetry` 的蒙版**：需要“应更清晰区域”蒙版，不应默认等于人物主体；
   没有模型 / 人工蒙版时 `mask_*` 未校准或 unknown；不能生成虚化。
5. **小样本 / 场景混杂**：样本 <8 有警告；同一场景多张不等于多场景；建议按场景 /
   变体分组；布尔指标混入彩色 / 黑白会不一致；校准包络可能过拟合拍摄场景。
6. **参考来源 / 版权**：参考作品版权归原作者 / 机构；不下载、不转载、不入库；参考图
   仅本地个人研究；Instagram 未登录核验；纪念页 / 联合账号 / 平台内容边界可能变化；
   操作逻辑基于用户方向 + 公开描述 + 常识，不是对艺术家的权威解读。
7. **不把参考账号当参数标签**：不要按“某位摄影师 = 某组参数”写死，不要按摄影师
   名字命名预设，不要复制具体作品构图 / 反射 / 光束 / 色块。
8. **参考图 / 用户照片**：只在本地 `build/`；公开仓库只有合成 `docs/images/*`；校准
   JSON 不含路径 / 图片 / 哈希；`source_note` 不要写敏感信息。
9. **交互窗口未发布 / 未提交**：Stage 11 工作区已完成本地浏览器调色台硬化
   （`ai_photography/studio/`、`main.py studio`、`docs/studio.md`、18 功能 + 13 安全
   测试），但**尚未 commit / push、不是已发布产品**；**仅本机单用户 loopback**（无 TLS /
   多用户 / 公网）、**CPU 导出可能数秒至数十秒且同步等待**（无后台进度 / 取消 UI）、
   **预览是降分辨率近似**、**自动蒙版是启发式（无内置分割模型，建筑 / 人物不猜）**、
   子风格仍全部 `constraints_only`（无配方 / 校准 / `mono` / Agent）；没有桌面窗口；
   旧的 `build/console/cli_studio.py` 仍未入库、未测试。
10. **Agent**：仍 18 + 7 个工具、操作目录 **18 种**（含 `clarity` / `split_tone`）、
    预设 8 个；未加自动蒙版 / 子风格工具；不接 LLM。
11. **`mono` 预设未添加**：仍 8 个预设；自动方案内部黑白基底 / 临时交互台配方不等同
    正式预设；等待用户确认。
12. **性能**：`StyleProfile` 默认缩到长边 1024 后做 OKLab + 两次高斯模糊；未做系统
    基准 / Jetson 测试；4K 图并非全分辨率分析。`ClarityEffect` 12MP 单节点约 3–6s
    （大 sigma 降采样近似），`SplitToneEffect` 4.2MP 约 1.5–2.0s / 12MP 约 20s 量级
    （本机 CPU）；未做 Jetson / 树莓派基准。
13. **文档历史**：README / CLAUDE 保留旧阶段记录；以 Stage 10 原语章节 + Stage 11
    `docs/studio.md` + `docs/primitives*.md` + `docs/substyles.md` + 代码为准；发现遗漏
    请修正并测试。Stage 11 Studio 尚未提交 / 交付，不得写成已发布。

## 7. 可复现产物 / 命令

### 仓库内（可提交）

- Stage 10：`ai_photography/effects/clarity.py`、`ai_photography/effects/split_tone.py`、
  导出 / `agent/catalog.py`（18 操作 / 10 效果）、
  `test_clarity_stage10.py`（21）、`test_clarity_adversarial_stage10.py`（6）、
  `test_split_tone_stage10.py`（19）、`test_split_tone_adversarial_stage10.py`（29）、
  `docs/primitives.md`、`docs/primitives-validation.md`；根文档同步；
- Stage 11（工作区、未提交、按拆分不属于 Stage 10）：`ai_photography/studio/`
  （`engine.py` / `server.py` / `image_probe.py` / `static/`）、`main.py` studio 接线、
  `test_studio_stage10.py`（18）、`test_studio_security_stage10.py`（13）、`docs/studio.md`；
- `ai_photography/substyles/`（references / catalog / profile / calibration / errors）；
  `test_substyles_stage9.py`（15）；`examples/substyle_workflow.py`、`main.py substyle`；
  `docs/substyles.md`（`catalog.py` 只更新过时文字，全部 `constraints_only`）；
- [`NEXT_STEPS.md`](NEXT_STEPS.md)：后续执行计划（Stage 10 原语已实现 → Stage 11
  Studio 硬化 → Stage 12 校准 / 配方 → Stage 13 Agent / mono；Stage 11 起编号为提议
  待确认）；本文件与 HANDOFF / README / CLAUDE 均链接它；
- 已有合成对照图：`docs/images/auto_masks_demo.jpg`、`auto_masks_bw_demo.jpg`、
  `demo_old_vs_new.jpg`；本阶段**没有**新增图片。

### 本地（不提交）

- 用户照片：`build/architecture/IMG_20261030_150643_677.jpg`（黑白建筑）、
  `build/flower/DSC09080.webp`（花照）；只读，不入库；
- Stage 10 验证：`build/team/validation/stage10_validation.py` /
  `stage10_validation.out.txt`、`probe2.py` / `probe2.out.txt` / `probe2_rerun.out.txt`；
  设计 / 审查 / 修复报告在 `build/team_reports/` 与 `build/team/reports/`（不提交）；
  Stage 11 Studio 基准 / smoke / 报告：`build/studio_bench/photo_12mp.jpg`（合成自本地
  真实照片）、`photo_12mp_upscaled_real.jpg` / `photo_12mp_arch_upscaled.jpg`（终审放大
  真实照片）、`perf_stage11.*` / `perf_final_review.out.txt` / `perf_final_review_*.json`、
  `build/studio_smoke/`、`build/team_reports/studio-hardening.md`、
  `build/team_reports/studio-ui-smoke.log`、`build/team_reports/final-review.md`；
- 第八阶段：`build/auto_stage8/`（真实照片自动结果 / 蒙版叠图 / 对照 / 工程 / 训练
  样本）；`build/architecture/`（手工黑白柔调）；`build/flower/`；
- 工程 / 样本：自动黑白工程 `prj_8adcc4b80dbd4bce`，样本 `db93d6edfa0c45af`；
  手工黑白工程 `prj_6312a473619246cf`，样本 `02f31951bbfa4955`；花照工程
  `prj_be6ad3a74d524cb0`，样本 `18aa4891587b42b0`；
- `build/console/cli_studio.py`、`build/console_out/`：本地临时交互台；未入库、未测试；
- `build/references/`：建议的本地参考图集位置（**尚未收集**；不入库）；
- `build/calibrations/`：建议的本地校准 JSON 输出位置（不入库；可复现）。

### 常用命令

```powershell
git status --short --branch
git log --oneline --decorate -8
python -m unittest discover -s ai_photography/tests -t . -v
python main.py substyle list --json
python main.py substyle profile build/architecture/IMG_20261030_150643_677.jpg --json
python main.py substyle calibrate mono_quiet build/references/mono_quiet --output build/calibrations/mono_quiet.json
python main.py substyle check mono_quiet build/calibrations/mono_quiet.json build/auto_stage8/arch_auto.jpg
python -m examples.substyle_workflow list
python main.py auto examples/output/demo_synthetic_source.jpg --dry-run --mask-dir build/auto_masks
python main.py style build/flower/DSC09080.webp build/flower/DSC09080_soft_golden.jpg --look golden
python build/team/validation/stage10_validation.py > build/team/validation/stage10_validation.out.txt
```

## 8. 交接前检查（每次更新进度时刷新）

- [x] 全部测试通过（当前工作区 **414**：原语及前序 382 + Studio 功能 18 + Studio 安全 13 +
      子风格文字回归 1；Studio 测试不随 Stage 10 交付）
- [ ] Stage 10 原语 / 文档已 commit / push / 合入 `main` — **未做（本次只做文档 / 验证；当前工作区有未提交 WIP，`main` 仍在 Stage 9 收尾）**
- [x] 用户照片 / 参考作品 / 临时脚本 / `build/` 未入库
- [x] 第十阶段连续性问题修复 + 拆分交付；原语测试 / 验证 / 文档同步（版本 0.10.0 /
      当前工作区 414 / 原语 382 / 18 操作 / 10 效果 / `docs/primitives*.md`）
- [ ] 第十阶段 commit / push / 合入 `main` — **本次未做（用户要求只做文档 / 验证）**
- [x] 第十一阶段 Studio 硬化工作区完成（预览 / 导出分离、并发 429、文件头尺寸检查、
      Host / Origin、`docs/studio.md`、18 + 13 测试、12MP 基准、本地无头 Chrome smoke）；
      终审修复并同步根文档；**未 commit / push**（建议单独交付 `0.11.0`）
- [x] 后续执行计划已写清：`NEXT_STEPS.md`（Stage 10 原语 + Stage 11 Studio 硬化均工作区
      完成待提交；Stage 12 校准配方 / Stage 13 Agent / WP4；Stage 11 起编号为提议待确认）
- [x] 未新增运行依赖（仍 NumPy + OpenCV；标准库 + unittest）
- [x] 未加入训练 / 权重 / LLM / 参考作品图像；核心原则与 `ContentGuard` 未放宽
- [x] 未把子风格写成已实现配方 / 预设；`constraints_only` 与“未在真实参考集校准”明示
- [ ] 用户提供本地参考集并校准 — **待用户**（不阻塞 Stage 11，阻塞原 Stage 11 / 现提议 Stage 12）
- [ ] 用户确认 Stage 11 起拆分编号 / 下一步（默认 Stage 11 Studio 硬化；UI / mono /
      split-tone 默认边界是否调整）— **待用户**；未回复按 `NEXT_STEPS.md` 默认
- [ ] 真实模型 / 更多参考场景评估 — **待用户模型 / 数据**

## 9. 给接手者的最短路径

1. 跑测试（当前工作区期望 **414** 通过；不含 Studio 测试的原语套件为 382）；
   确认 `git status`（Stage 10 原语 + Stage 11 Studio 均在工作区完成待提交，先按 HANDOFF 处理拆分提交）；
2. 读 [`NEXT_STEPS.md`](NEXT_STEPS.md)、`HANDOFF.md` 与 `docs/primitives.md` /
   `docs/primitives-validation.md` / `docs/substyles.md`；
3. 跑 `python main.py substyle list --json`、`substyle profile` 本地一张图；原语示例见
   `docs/primitives.md`；
4. Stage 10 原语与 Stage 11 Studio 硬化均已在工作区完成（均未提交）；按拆分先提交
   Stage 10 原语，再评审 / 提交 Stage 11 Studio；同时请用户准备 `build/references/`；
   不要先写 7 个子风格配方；
5. 如用户提供参考图：按 `docs/substyles.md` §5 校准，看稳定性、失败案例与缺失蒙版；
   不要把观测包络当艺术标准；参考集未到 → 不写配方、不伪造校准；
6. 若实现子风格配方 / Stage 11 硬化：独立阶段、非生成式、真实照片与失败案例验证、
   同步测试 / 文档 / NEXT_STEPS；不复制具体作品、不生成内容；不把未验证配方标成
   `recipe_available`；不要改 split-tone 默认值或加新自动行为而未与用户确认；
7. 保持参考作品 / 用户照片 / `build/` 不入库；按 `CLAUDE.md` 与用户最新要求推进，
   更新本文件、`HANDOFF.md` 与 `NEXT_STEPS.md`。
