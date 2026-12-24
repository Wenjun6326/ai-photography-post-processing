# Studio 本地调色台：用户手册与技术参考

> 适用版本：`0.12.1`（Stage 12）。面向使用者与贡献者：怎么启动、怎么调、接口与信任边界、快速预览与代理缓存、归一化蒙版、已知限制与排障。
> 一句话：**零构建、仅本机、非生成式、非破坏性**的浏览器调色台——路径加载、1024px 代理预览、320px 快速预览、Before/After、归一化画笔、清晰度 / 冷暖、52 项度量与本地校准检查、A/B 候选导出训练数据、工程存取与 8/16-bit 成片导出。

![Studio 总览：路径加载、子风格 / 预设 / 自动蒙版、Before/After、节点与导出（合成演示图）](images/studio-overview.png)

<p align="center"><sub>所有截图均来自内置合成演示图（1200×800 或 1400×900，由 <code>examples.generate_sample</code> 生成），不含真实用户照片、本机路径或个人信息。</sub></p>

---

## 1. 定位与边界

- **形态**：`ai_photography/studio/`（`state.py` + `server.py` + `errors.py` + `static/`）+ `main.py studio`；前端是零构建单页原生 HTML/CSS/JS，无 npm、无框架、无 CDN、无外链、无遥测；HTTP 服务是 Python 标准库 `http.server`。
- **不是**：多用户服务、公网应用、云相册、上传服务或模型推理服务；没有 TLS、没有登录 / token、没有上传 / 会话隔离、没有 LLM / 训练 / 模型权重 / 内置语义分割或审美评分。
- **本地信任模型**：`/api/load` 接受**本地文件路径**；`/api/calibration` 接受本地校准 JSON 路径；`/api/export` 在配置的导出目录内写文件。能访问页面的人即可读本机可读图片、写导出目录——只在可信本机或可信局域网使用（详见 §7）。
- **一切编辑走 `Editor` 公开 API**：内容守卫、只追加审计、历史 / 撤销重做、工程持久化、原图只读与防覆盖保护全部照常生效；Studio 不直接改像素。
- **与旧 cloud Studio 的关系**：旧版是 Stage 10/11 的独立浏览器台（5 个端点、只读渲染 / 导出）；本版是 Stage 12 重建的交互式调色台：47 个 POST 兼容别名映射 25 个动作 + 6 个 GET API + 静态资源；节点编辑、快速预览 + 1024px 代理缓存、归一化蒙版、校准检查、A/B 训练导出、工程、8/16-bit 导出。取舍与代码量见 §13。

## 2. 启动与参数

```bash
# 默认 127.0.0.1:8765；在页面左侧输入本地图片路径加载
python main.py studio

# 启动时预加载一张本地图片（只读；原图不会被改写）
python main.py studio examples/output/demo_synthetic_source.jpg --port 8765

# 显式开放局域网：终端会打印访问提示；Studio 无 token / 无 TLS，仅限可信网络
python main.py studio --host 0.0.0.0 --port 8765

# 自定义数据目录与校准
python main.py studio --store build/studio_projects --dataset-dir build/studio_training \
    --export-dir build/studio_exports --calibration build/calibrations/mono_quiet.json
```

| 参数 | 默认 | 说明 |
| --- | --- | --- |
| `image`（位置参数，可选） | 无 | 启动时加载的本地图片路径；只读载入，原图不写回 |
| `--host` | `127.0.0.1` | 绑定地址；`0.0.0.0` / `::` 打印局域网访问提示；不做来源 / token 校验 |
| `--port` | `8765` | 监听端口；`0` 由系统分配（测试 / 脚本常用） |
| `--dataset-dir` | `build/studio_training` | A/B 成对训练样本输出目录（`TrainingDataset`） |
| `--store` | `build/studio_projects` | 本地工程存储目录（`ProjectManager` SQLite + 工程文件） |
| `--export-dir` | `build/studio_exports` | 成片导出目录；服务端拒绝写到该目录之外或覆盖原图 |
| `--calibration` | 无 | 启动时加载的本地子风格校准 JSON 路径（只读；格式错误会报错） |

- 启动后终端打印 `本地调色台已启动：http://127.0.0.1:8765/` 与数据集 / 工程 / 导出目录；`--host 0.0.0.0` 时打印局域网访问提示。按 `Ctrl+C` 停止并关闭工程数据库。
- 用现代 Chrome / Edge 打开（需要 JavaScript）；无旧浏览器兼容承诺。页面无外部资源请求；CSP / 安全响应头不是本 Studio 的模型（见 §7）。
- `python main.py studio` 在端口被占用时需要手动换端口。一键启动请用 `python -m ai_photography.studio.launcher` 或 Windows 包中的 `WriteCould-Studio.exe`：默认绑定 `127.0.0.1`，`8765` 被占用时自动改用空闲端口，服务就绪后打开默认浏览器，关闭窗口或 `Ctrl+C` 后干净退出。买家说明见 [studio-quickstart-zh.md](studio-quickstart-zh.md)。

## 3. 界面导览

界面为三栏 + 底部工作区（1440×900 设计基准，窄窗口自适应）：

| 区域 | 内容 |
| --- | --- |
| 顶栏 | 品牌与定位标签（“真实照片 · 真实后期 · 非生成式 · 1024px 实时预览代理”）、右侧状态行（就绪 / 快速预览中 / 已提交 / 错误等） |
| 左栏 · 加载 | 本地图片路径输入 + “加载图片”；工程下拉 + 刷新 / 加载 / 新工程名称 + 保存工程；图片信息（文件名、尺寸、来源） |
| 左栏 · 7 个子风格 | 子风格 chips、力度 `0–1.5`、“应用所选子风格”；说明切换自动替换旧 `style:*` 基底、保留手工节点 |
| 左栏 · 9 个预设 | 预设下拉、力度 `0–1.5`、“应用预设” |
| 左栏 · 自动蒙版 | “强制黑白局部方案”开关、黑白滤镜下拉（neutral / red / orange / yellow / green）、“自动检测并应用” |
| 左栏 · 本地校准 JSON | 校准文件路径输入 + “加载校准 JSON”；子风格下拉 + “运行双层软 IQR 检查”；未加载提示 |
| 中栏 · Before/After | 对比条；蒙版半透明叠图开关与不透明度；画笔模式开关；原图 / 结果 / 蒙版叠图三层画布；空画布提示 |
| 中栏 · 画笔工具条 | 画笔目标（`defined_region` 应更清晰区域 / 当前选中节点的局部蒙版）、半径（短边比例 `0.01–0.25`）、羽化（像素 `0–30`）、“清除蒙版” |
| 右栏 · 节点列表 | 撤销 / 重做 / 恢复原图；添加节点（操作类型下拉 + 添加）；节点卡片（启停、参数 schema 滑块、删除）；提示“拖动走快速预览、松手提交” |
| 右栏 · 风格度量 | 实时 `StyleProfile` 摘要（亮度 / P05–P95 / 死黑 / 暗部高光 / 细节能量 / 中心外围 / 平均彩度 / 黑白 / 冷暖面积与平衡等 10 项摘要） |
| 右栏 · 双层软 IQR 检查 | 子风格、整体状态、`deviation_score`；① 场景准入 / ② 后期可调两层进度条与 pass / fail / unknown 计数 |
| 底部 · A/B 候选 | 候选名称、保存当前、清空、数据集划分、导出成对 `TrainingSample 1.1`；候选卡片（预览、评分、名次、删除） |
| 底部 · 导出 | 文件名、格式（8-bit PNG / 16-bit PNG / 8-bit JPG / 16-bit TIFF）、质量、导出按钮、结果行（路径 / 尺寸 / SHA-256 / 错误） |

![子风格 + 双层软 IQR 检查：加载本地校准 JSON 后才显示检查结论（合成演示图）](images/studio-substyle-check.png)

![A/B 候选与训练数据导出（合成演示图）](images/studio-candidates.png)

## 4. 工作流

### 4.1 加载本地图片 / 工程

- 左侧输入**本机图片路径**（绝对路径或相对仓库根目录的路径）→ “加载图片”；或启动时用位置参数预加载。支持 JPG / JPEG / PNG / WebP / BMP / TIFF 与常见相机 RAW（`.dng/.arw/.cr2/.cr3/.nef/.raf/.orf/.rw2`），并自动处理内嵌 Display P3 / Adobe RGB ICC 与 EXIF 方向。
- 加载失败（路径不存在、格式不支持、无法解码）返回 400，页面显示错误；不会进入半加载状态。图片路径直接由服务端 `load_image` 读取——这是**本地信任输入**，不是上传 / 沙箱。
- 载入后：`StudioState` 建立只读 `Editor`、1024px `ProxyPreviewSession` 与 320px 快速会话；页面显示原图、1024px 结果预览、节点列表（空）、52 项度量摘要与当前校准检查（未加载校准则为空提示）。
- 载入新图片会清空候选快照；`/api/reset`（恢复原图）走 `Editor.reset()`，保留当前打开的原图。

### 4.2 风格基底

| 基底 | 行为 |
| --- | --- |
| 子风格（7 个） | `apply_substyle(editor, id, strength, defined_region_mask=当前画笔蒙版, replace_existing_style=True)`；按配方按需调用自动蒙版、清晰度、冷暖分离等普通节点；`clarity_asymmetry` 缺 `defined_region` 时跳过局部清晰度并给出警告 |
| 预设（9 个） | `apply_look(editor, name, strength, preference?, replace_existing_style=True)`；展开为普通节点 |
| 自动蒙版 | `AutoMaskPlanner.plan(original, strength, monochrome, bw_filter)` → `apply_auto_plan(..., replace_existing_style=True)`；启发式天空 / 植被 / 前景 + 局部节点；黑白走中性黑白基底 + 前景托举 |
| 恢复原图 | `/api/reset` 清空全部节点（不是“无基底”切换）；如需只去掉风格基底，可撤销或逐个删除 `style:*` 节点 |

- 切换基底默认 `replace_existing_style=true`：先移除 `style:*`（`style:substyle:<id>` / `style:look:<name>` / `style:auto:<base>`），再添加新节点；手工添加的节点保留。`replace_existing_style=false` 可叠加（不推荐，多个 `filmic_tone` 容易发灰）。
- 力度 `[0, 1.5]`；子风格另支持 `defined_region_mask`（由画笔目标 `defined_region` 提供）、`monochrome` / `bw_filter`（覆盖子风格的黑白判定）；返回 `node_ids`，自动方案还返回 `plan`（区域 / 步骤 / 跳过原因）。
- **重画 `defined_region` 蒙版后**：蒙版已保存、度量 / 检查会使用它，但当前子风格的节点不会自动重建；请重新应用子风格（或先画蒙版、再应用）。节点蒙版（`target: "node"`）则直接生效并写历史。
- 自动蒙版提示：建筑 / 人物无模型、`defined_region` 缺失、覆盖率越界被跳过——来自 `AutoEditPlan.skipped`，不猜、不伪造。

### 4.3 预览与提交：1024px 完整预览 + 320px 快速预览

- **节点参数滑块（input）**：拖动时前端防抖 70ms，向 `/api/preview` 发送 `{node_id, params, fast: true}`；服务端在 **320px 快速会话**上走前缀缓存渲染，返回 JPEG data URL（质量 85），**不带** 52 项度量 / 校准检查，**不写**历史 / 审计；状态行显示“快速预览（未提交）· 松手后生成完整预览”。
- **松手（change）**：向 `/api/commit` 发送 `{node_id, params}`；服务端经 `ProxyPreviewSession.commit` → `Editor.set_adjustment` 提交**一次**历史与审计，然后返回完整 `state`（1024px PNG 结果预览 + 52 项度量 + 当前校准检查）。页面据此刷新全部面板。
- **默认预览**（不带 `fast`）：`/api/preview` 走 1024px 主会话，返回 PNG 预览、`profile`、`summary`、`check` 与历史 / 审计计数；同样不写历史 / 审计，供脚本 / 外部调用做暂态预览。
- **同参数重复请求**：前缀缓存全命中（实测 12MP 场景约 2.6 ms，见 [performance.md](performance.md)）。
- **参数 schema**：`state.nodes[].edit_schema` / `defaults` 来自 `agent/catalog.py` 的操作目录；页面按 schema 生成滑块，提交时经 `build_adjustment` 校验并保持节点类型不变（`preview` / `commit` 的 `params` 可只给要改的字段，其余继承当前节点）。
- **添加节点**：`/api/node/add` `{type, params?}`（可带 `mask` 蒙版描述）→ `Editor.add_adjustment`；类型来自 `state.operations`（19 种）。**节点管理**：`/api/node/enable`、`/api/node/delete`、`/api/undo`、`/api/redo`、`/api/reset` 均走 `Editor` 并返回完整 `state`。
- 快速预览是**近似**：320px JPEG 只用于拖动时看方向 / 力度；细节、蒙版边缘与全尺寸成片不同。松手后的 1024px 完整预览与全尺寸导出才是判断依据。

### 4.4 画笔蒙版（归一化 `[0,1]`）

- 中栏勾选“画笔模式”，选目标：
  - `defined_region`（应更清晰区域）：保存为 `StudioState` 的 `defined_region` 蒙版。它在**下一次应用子风格**（`/api/style` → `apply_substyle(..., defined_region_mask=...)`）时传给配方（`clarity_asymmetry` 等据此决定局部清晰度），并用于 52 项度量 / 校准检查的蒙版内外指标。**它不会自动改写已应用的节点**——画完蒙版后如需按新蒙版重建当前配方，请重新点“应用所选子风格”（或先画蒙版再应用）。
  - 当前选中节点的局部蒙版（`node`）：直接调用 `Editor.set_mask(node_id, mask)` 写入节点（**一次历史 + 一次审计**），下一次预览 / 提交 / 导出即生效；节点卡片可切换选中。
- 在画布上拖动：坐标按预览画布归一化到 `[0,1]`，半径按短边比例（`0.01–0.25`，默认 0.06），羽化为像素（`0–30`，默认 4）。松手后向 `/api/mask` 提交 `{mask: {kind:"brush", strokes:[{points:[[x,y],...], radius}], feather, normalized:true}, target: "defined_region" | "node", node_id?}`；服务端用 `MaskManager.create_brush(原图宽, 原图高, ..., normalized=True)` 按**原图分辨率**生成权重蒙版，套回全尺寸不偏。
- 蒙版描述（`/api/mask` 与 `/api/node/add` 的 `mask` 字段）支持：`brush`（`strokes` 或 `points` + `radius`）、`rect`（`left/top/right/bottom`）、`linear`（`start/end`）、`radial`（`center/radius`）、`polygon`（`points`）；默认 `normalized=true`，支持 `feather` 与 `name`。也可以直接传像素坐标蒙版（`normalized:false`）。
- 叠图：`/api/mask/overlay?target=defined_region` 或 `?node_id=...` 返回半透明 PNG data URL（预览尺寸），页面按不透明度叠加显示；`/api/mask/clear` 清除目标蒙版（`defined_region` 只清状态；`node` 走 `Editor.clear_mask`）。
- 蒙版只是**权重**：限定已有非生成式效果作用于哪些已有像素，不生成 / 替换内容；建筑 / 人物等语义仍需外部模型或手工蒙版。

### 4.5 校准加载与双层软 IQR 检查

- 在左侧输入本地校准 JSON 路径并加载（`POST /api/calibration {path}`），或启动时 `--calibration`。校准 JSON 由使用者在本地用 `main.py substyle calibrate` 生成（`substyle-calibration/1.1`，兼容 `1`）；仓库不内置校准结果、不下载参考作品。可加载多个子风格的校准，按子风格 ID 保存。
- 检查：`POST /api/check {substyle_id?}`（或页面“运行双层软 IQR 检查”）；`substyle_id` 省略时用当前子风格（`style:substyle:<id>` 节点），否则若只加载了 1 个校准则用该子风格。服务端对**当前 1024px 预览结果**运行 `check_substyle`，返回 `check`（`status`、`deviation_score`、`tiers.scene_admission` / `tiers.adjustable_targets` 的计数与软区间、`calibration_path`、`summary` 等）与 `profile` / `summary`。
- 没有对应校准 JSON 时：`/api/check` 返回 400 并提示先加载；页面显示“尚未加载对应子风格的本地校准 JSON…”，**不会伪造通过 / 未通过**。
- `pass` 只表示落在参考观测包络内，不是审美正确；`partial` / `unknown` 表示证据不足；`fail` 可能是风格不合适，也可能是参考集太窄或场景不同。详见 [substyles.md](substyles.md) §5。

### 4.6 A/B 候选与训练数据导出

- 保存当前方案为候选：`POST /api/candidate/save {name?, rating?, rank?}`；同原图最多 4 个；候选保存为独立的 `Editor.restore` 快照（含当前节点与 `substyle_id`）与 1024px 预览图；新候选默认名“候选 N”。加载新图片 / 工程会清空候选。
- 评分与名次：`/api/candidate/rate {candidate_id, rating: 1..5|null}`、`/api/candidate/rank {candidate_id, rank: 正整数}`、`/api/candidate/delete`、`/api/candidates/clear`。
- 导出：`POST /api/comparison/export`，要求 **2–4 个候选**；`ranks` 可显式给出，否则依次用候选已设置的名次 → 按星级降序（同分按保存顺序）→ 按保存顺序；`ratings` 可覆盖各候选评分；`tags` / `notes` 写入反馈；`split` ∈ `train / validation / test / unspecified`（默认 `unspecified`）；`comparison_group_id` 可指定；`include_style_profile` 默认 `true`。
- 服务端调用 `TrainingDataset.add_comparison_group(...)` 写入 `--dataset-dir`，返回 `comparison_group_id`、`dataset_dir`、`samples`（`sample_id`、`candidate_rank`、`substyle_id`、`feedback`、`result`、`has_style_profile`）与 `state`。
- 产出是 `TrainingSample 1.1` 成对训练组：`comparison_group_id` / `candidate_rank` / `substyle_id` / 52 项 `style_profile` / 蒙版角色与来源 / 反馈；**只记录数据，不训练**；候选快照不是 ground truth。

### 4.7 工程保存与加载

- 保存：`POST /api/project/save {name}` 新建（名称必填）或 `{project_id}` 保存到已有工程；`ProjectManager` 把完整历史（含重做分支）、当前索引、审计、蒙版、导出记录写入 SQLite（`projects.db`），原图副本与蒙版文件保存在 `--store` 内；返回 `project`（含 id / 名称 / 时间 / 原图尺寸等）与 `state`。
- 列表：`GET /api/projects` 返回 `{ok, projects:[ProjectInfo...]}`（id、名称、时间、原图尺寸、历史索引等元数据）。加载：`POST /api/project/load {project_id}`（或 `/api/load {project_id}`）；`load_project` 用 `ProjectManager.load_editor` 校验原图 / 蒙版摘要与历史 / 审计结构，再经当前内容守卫复查，替换当前编辑会话（清空候选）。
- 工程列表 / 加载错误返回 400 / 404；工程文件损坏会如实报错，不会半加载。

### 4.8 导出成片

- `POST /api/export`：`{filename?, format?, bit_depth?: 8|16, quality?: 1..100, path?, overwrite?: false}`。
  - 支持后缀：`.jpg/.jpeg`（8-bit）、`.png`（8/16-bit）、`.tif/.tiff`（8/16-bit）；16-bit 仅 PNG / TIFF（JPG 16-bit 返回 400）。
  - 目标解析：`filename` 只能是单个文件名，落在 `--export-dir` 内；相对 `path` 也限定在 `--export-dir` 内（拒绝 `..`）；绝对 `path` 必须仍在该目录内，否则 403；目标不能与原始图片相同（防覆盖原图，403）。
  - 默认 `overwrite=false`：目标已存在返回 409（需换名或显式 `overwrite=true`）；绝不会写回原图。
  - 导出始终由 `Editor.export` 对**全尺寸原图**渲染（8/16-bit 无损 PNG/TIFF 或 JPEG），不使用 1024px 预览图；返回 `path`、`filename`、`width`、`height`、`bit_depth`、`format`、`quality`、`sha256`。
  - 导出不修改节点、历史或审计；但会占用服务端（单线程）——大图导出期间其它请求等待。
- 透明原图导出 JPEG 的背景处理遵循 `save_image` 约定；需要透明请用 PNG。

## 5. HTTP API

### 5.1 约定

- 服务端是单线程 `http.server.HTTPServer`：请求逐个处理（长导出 / 快照会阻塞后续请求）；无并发写入竞争，也没有并发加速。
- 静态资源：`GET /`、`/index.html`、`/static/*`（限定在 `studio/static/` 内，防路径穿越）；`/favicon.ico` 返回 204。其它未知路径 404。
- GET API 使用查询参数；POST API 使用 JSON 请求体（`Content-Type` 不强制，但按 JSON 解析；无 body 视为 `{}`；上限 8 MiB；必须是 JSON 对象）。
- 成功响应：JSON 对象，通常含 `ok: true`；错误响应：`{"ok": false, "error": "<中文消息>", "error_type": "<异常类名>"}`，HTTP 状态码 400 / 403 / 404 / 409 / 500。错误消息可能包含本地路径或异常文本（本地信任工具，不做路径脱敏）。
- **没有 token、没有登录、没有 CORS 头、没有 CSP**：安全边界是“默认仅绑定 `127.0.0.1` + 本地信任”（见 §7）。

### 5.2 路由表

**GET API（6 条）**：`/api/state`（完整快照）、`/api/projects`（工程列表）、`/api/preview`（当前完整预览 + 度量 + 检查）、`/api/profile`（52 项度量）、`/api/check`（校准检查）、`/api/mask/overlay`（蒙版叠图；`?target=defined_region` 或 `?node_id=...`）。其中 `/api/preview`、`/api/profile`、`/api/check` 也支持 POST。

**POST API：47 个兼容别名映射到 25 个动作**（`_POST_ROUTES`）：

| 动作 | 主路径（常用别名） | 作用 |
| --- | --- | --- |
| `load` | `/api/load` | 加载本地图片 `{path}` 或工程 `{project_id}` → `state` |
| `project_load` | `/api/project/load` | 加载工程 `{project_id}` → `state` |
| `project_save` | `/api/project/save`（`/api/projects/save`） | 新建 `{name}` 或保存 `{project_id}` |
| `style` | `/api/style`（`/api/style/apply`、`/api/substyle`、`/api/substyle/apply`、`/api/look`、`/api/look/apply`、`/api/apply_style` 等） | 应用子风格 / 预设 / 自动方案 → `{ok, node_ids, plan?, state}` |
| `auto_style` | `/api/auto`（`/api/auto/apply`） | 等价于 `style` + `kind=auto` |
| `preview` | `/api/preview`（GET / POST） | 暂态预览（`fast` 可选）；不写历史 / 审计 |
| `commit` | `/api/commit` | 提交待提交的预览 / 修改节点参数 / 新增节点（可带蒙版）；写一次历史 + 审计 |
| `node_add` | `/api/node/add`（`/api/adjustment/add`） | 添加节点 `{type, params?, mask?, group?}` |
| `node_enable` | `/api/node/enable`（`/api/node/toggle`） | 启停节点 `{node_id, enabled}` |
| `node_delete` | `/api/node/delete`（`/api/node/remove`） | 删除节点 `{node_id}` |
| `undo` / `redo` / `reset` | `/api/undo`、`/api/redo`、`/api/reset` | 撤销 / 重做 / 恢复原图 → `{ok, state}` |
| `mask` | `/api/mask`（`/api/mask/apply`、`/api/mask/brush`） | 设置画笔 / 几何蒙版（`target`: `defined_region` 或节点） |
| `mask_clear` | `/api/mask/clear`（`/api/mask/delete`） | 清除目标蒙版 |
| `calibration` | `/api/calibration`（`/api/calibration/load`） | 加载本地校准 JSON `{path}`（可多个） |
| `check` | `/api/check`（`/api/calibration/check`） | 双层软 IQR 检查 `{substyle_id?, calibration_path?}` |
| `profile` | `/api/profile` | 52 项度量 `{profile, summary}` |
| `candidate_save` | `/api/candidate/save` | 保存候选 `{name?, rating?, rank?}`（≤4） |
| `candidate_rate` / `candidate_rank` / `candidate_delete` | `/api/candidate/rate`、`/api/candidate/rank`、`/api/candidate/delete` | 评分（1–5 或 null）/ 名次（正整数）/ 删除 |
| `candidates_clear` | `/api/candidates/clear` | 清空候选 |
| `comparison_export` | `/api/comparison/export`（`/api/candidates/export`、`/api/ab/export` 等） | 导出 2–4 候选成对训练组 `{ranks?, ratings?, tags?, notes?, split?, comparison_group_id?, include_style_profile?}` |
| `export` | `/api/export` | 导出全尺寸成片到导出目录 |

> 别名用于兼容脚本 / 旧命名；新代码请使用主路径。实际映射以 `ai_photography/studio/server.py` 的 `_POST_ROUTES` 为准（本表为 25 个动作的主路径；共有 47 个 POST 键）。

### 5.3 关键请求 / 响应示例

```jsonc
// POST /api/load
{"path": "examples/output/demo_synthetic_source.jpg"}          // 或 {"project_id": "..."}

// POST /api/style（子风格 / 预设 / 自动方案）
{"kind": "substyle", "substyle_id": "mono_quiet", "strength": 1.0}
{"kind": "look", "look": "golden", "strength": 1.0, "preference": {"saturation": 0.1}}
{"kind": "auto", "strength": 1.0, "monochrome": false, "bw_filter": "neutral"}
// 响应：{"ok": true, "node_ids": ["adj-..."], "plan": {...}?, "state": {...}}

// POST /api/preview（快速拖动；不写历史 / 审计）
{"node_id": "adj-...", "params": {"shadow_strength": 0.33}, "fast": true}
// 响应（fast）：{"ok": true, "transient": true, "fast": true,
//   "preview": {"width": 320, "height": 240, "max_edge": 320, "data_url": "data:image/jpeg;base64,..."},
//   "history_index": 8, "history_length": 8, "audit_length": 8, "node_id": "adj-..."}
// 不带 fast：{"ok": true, "transient": true, "preview": {... PNG ...}, "profile": {...},
//   "summary": {...}, "check": {...} | null, "history_index": ..., ...}

// POST /api/commit（提交一次）
{"node_id": "adj-...", "params": {"shadow_strength": 0.33}}
// 或 {}（提交最近一次 preview 的待提交修改）；或 {"type": "clarity", "params": {...}, "mask": {...}}（新增节点）
// 响应：{"ok": true, "node_id": "adj-...", "state": {...}}

// POST /api/mask
{"mask": {"kind": "brush", "strokes": [{"points": [[0.2, 0.3], [0.3, 0.35]], "radius": 0.06}],
          "feather": 4, "normalized": true}, "target": "defined_region"}
{"mask": {"kind": "linear", "start": [0.5, 0.0], "end": [0.5, 0.5]}, "target": "node", "node_id": "adj-..."}

// POST /api/check
{"substyle_id": "mono_quiet"}      // 或 {"calibration_path": "build/calibrations/mono_quiet.json"}

// POST /api/comparison/export
{"ranks": [1, 2], "tags": ["best"], "notes": "", "split": "train"}

// POST /api/export
{"filename": "final_edit.png", "bit_depth": 8, "quality": 95}
// 响应：{"ok": true, "path": "<export_dir>/final_edit.png", "width": 4000, "height": 3000,
//   "bit_depth": 8, "format": "png", "quality": 95, "sha256": "..."}
```

### 5.4 状态快照（`GET /api/state`、`state` 字段）

未加载时：`{ok, loaded:false, substyles, looks, calibrations, candidates}`。加载后主要字段：

| 字段 | 说明 |
| --- | --- |
| `loaded` / `original` | `true`；原图 `width/height/source_path/source_name/source_format/source_dtype/color_space` |
| `preview` | 1024 代理 `width/height/max_edge/scale`、`original_data_url`、`data_url`（PNG） |
| `profile` / `summary` | 完整 52 项 `StyleProfile.to_dict()` 与 10 项摘要 |
| `check` | 当前子风格校准检查（无对应校准 / 未加载时为 `null`） |
| `nodes` | `id/type/display_name/effect_family/category/enabled/params/group/mask`（含 `edit_schema`、`defaults`） |
| `history` | `index/length/can_undo/can_redo/undo_action/redo_action/entries` |
| `audit_length` / `policy` | 审计条数；当前内容守卫策略名 |
| `substyles` / `looks` / `operations` | 7 子风格、9 预设、19 操作的目录与默认参数 |
| `calibrations` | 已加载校准的摘要（`substyle_id`、来源路径、schema、样本数、覆盖度、warnings 等） |
| `defined_region_mask` / `current_substyle_id` | 当前 `defined_region` 蒙版摘要；当前子风格 ID（从 `style:substyle:*` 节点推断） |
| `candidates` | 候选摘要（`candidate_id/name/substyle_id/rating/rank/node_count/preview/created_at`） |
| `dataset_dir` / `store_dir` / `export_dir` | 当前服务端配置目录（绝对路径） |

## 6. 核心模块与数据流

```text
浏览器（static/index.html + app.js + style.css）
   │ 同源 fetch（无外链 / 无 CDN）；图片以 data URL 内联
   ▼
StudioRequestHandler（单线程 HTTPServer；静态白名单 + /api 路由 + JSON 错误）
   ▼
StudioState（加载 / 风格 / 节点 / 蒙版 / 校准 / 候选 / 工程 / 导出 / 快速预览）
   ├─ 预览：ProxyPreviewSession（1024 主会话 + 320 快速会话）→ 前缀缓存；fast 返回 JPEG
   ├─ 提交：ProxyPreviewSession.commit → Editor.set_adjustment / add_adjustment
   ├─ 导出：ProxyPreviewSession.export → Editor.export（全尺寸 8/16-bit；导出目录约束）
   ├─ 工程：ProjectManager（SQLite + 原图副本 + 蒙版 + 历史 / 审计）
   └─ 训练：TrainingDataset.add_comparison_group（TrainingSample 1.1 成对组）
```

### 6.1 归一化蒙版（`masks/mask_manager.py`）

- `create_rectangular / create_linear_gradient / create_radial_gradient / create_polygon / create_brush` 支持仅关键字参数 `normalized: bool = False`：`False`（默认）保持原像素坐标行为不变；`True` 接受 `[0,1]` 相对坐标（画笔半径相对短边）。
- `MaskManager.resize(mask, width, height) -> Mask`：跨分辨率重采样（预览 ↔ 全尺寸，蒙版叠图，旧式位图蒙版），保持 `[0,1]` 权重；不修改原蒙版。
- Studio 侧：`_mask_from_spec` 默认 `normalized=true`；`defined_region` 存于 `StudioState`，节点蒙版存于 `Editor` 节点；`_mask_for_image` 在 1024 预览上按需 `resize`；`_mask_overlay` 输出预览尺寸半透明 PNG。

### 6.2 `ProxyPreviewSession`（`core/proxy.py`）

- 构造：从只读原图生成预览副本（长边 ≤ `max_edge`，默认 1024；`FAST_PREVIEW_MAX_EDGE=320` 的快速会话；不放大）；`preview_original` 为原图预览、`preview_width/height`、`scale`。
- **前缀缓存**：按节点前缀签名（`id`、`enabled`、参数对象、蒙版签名 / 内容摘要）缓存中间 float32 缓冲；命中最长公共前缀，只重算后缀；禁用节点恒等跳过；缓存条目上限 64（`_MAX_CACHE_ENTRIES`）。
- **暂态预览**：`preview_nodes(nodes=None)`、`preview_adjustment(node_id, adjustment)`（替换已有节点）或 `preview_adjustment(adjustment)`（临时追加节点）；不写 `History` / `AuditLog`；同时记录 `pending`（待提交修改）。
- **提交**：`commit()` 提交最近一次暂态修改；`commit(node_id, adjustment)` 直接提交已有节点参数；`commit(adjustment)` 新增节点——均走 `Editor` 公开 API，**恰好一次历史 + 一次审计**；`commit(node_id)` 在无待提交修改时报错。
- **导出 / 全尺寸**：`export(path, quality=95, bit_depth=8)` 调 `Editor.export`（全尺寸）；`render_full()` 全尺寸渲染当前已提交节点；`render()` 是别名。
- 不修改 `Editor` 状态；缓存只服务于预览；`cache_entries` / `last_recomputed_nodes` / `last_cache_hits` 可用于观测。Studio 单线程使用，无并发。

### 6.3 `StudioState`（`studio/state.py`）

- 持有 `Editor`、主 / 快 `ProxyPreviewSession`、`defined_region` 蒙版、已加载校准表、候选列表（`candidate_id` 递增，≤4）、`ProjectManager` / `TrainingDataset` 懒实例、导出目录。
- 所有修改经 `Editor`；错误统一 `StudioError(message, status)`；内容守卫拒绝 → 403；节点不存在 → 404；源图覆盖 / 越界导出 → 403；已存在目标 → 409。
- 导出安全：`_safe_same_file`（原图保护，含 `samefile` / 路径归一化）、`_is_within`（导出目录约束）、相对 / 绝对路径规则、`overwrite` 显式开关。

### 6.4 `StudioRequestHandler` / `StudioServer`（`studio/server.py`）

- 标准库 `HTTPServer`（单线程，非 `ThreadingHTTPServer`）；`server_version = "AIStudio/0.12"`；仅 `Cache-Control: no-store` 响应头；无 CORS / CSP / token。
- 静态：仅 `/`、`/index.html`、`/static/*`；`_serve_static` 解析路径并确认位于 `studio/static/` 内；未知文件 404。
- JSON 解析：`Content-Length` 必须合法且 ≤ 8 MiB；非法 JSON / 非对象 → 400；无请求体视为 `{}`。
- 错误映射：`StudioError`（保留 status）、`ContentPolicyError` → 403、`SourceOverwriteError` → 403、节点不存在 → 404、参数 / 调整 / 蒙版 / 子风格 / 图像 / 值类型错误 → 400、其它 → 500（`error_type` 为异常类名）。

### 6.5 静态前端（`studio/static/`）

- `index.html`（186 行）、`app.js`（约 800 行）、`style.css`（约 180 行）；无构建、无依赖；所有请求同源。
- 前端关键行为：70ms 防抖 + `AbortController` 取消旧预览；`fast:true` 快速预览只更新结果图与状态行；`change` 时提交并 `renderState`；`previewSeq` 丢弃过期响应；蒙版叠图按需刷新；候选 / 工程 / 导出结果行；错误统一显示在状态 / 结果行，不静默失败。

## 7. 本地信任模型与安全边界

> **Studio 是单用户本地工具，不是上传服务或多用户 / 公网安全边界。** 以下事实请在使用与部署时明确。

| 方面 | 当前行为 | 含义 / 建议 |
| --- | --- | --- |
| 网络绑定 | 默认 `127.0.0.1`；`--host 0.0.0.0` / `::` 可开放局域网并打印提示 | 默认仅本机；开放局域网后，同网段能访问端口的人即可使用 Studio |
| 认证 | **无 token / 无登录 / 无会话** | 不要暴露到不可信网络或公网；没有 TLS |
| 读取本地文件 | `/api/load` 接受任意本地图片路径（服务进程可读即可）；`/api/calibration` 接受任意本地校准 JSON 路径 | 这是**本地信任输入**：页面使用者可让服务读取本机可读图片 / 校准文件；不要把 Studio 给不可信用户使用 |
| 写入本地文件 | 导出仅允许写到 `--export-dir`（默认 `build/studio_exports`）内；拒绝 `..`、目录外绝对路径、原图路径；默认不覆盖已有文件（409） | 防止误覆盖原图 / 任意写盘；但能访问页面的人可在导出目录内写图片文件（`overwrite=true` 可覆盖该目录内已有文件） |
| 工程存储 | `--store` 内 SQLite + 工程文件；`/api/project/save` / `load` 走 `ProjectManager` 校验 | 工程目录由服务器启动配置决定；不要指向不可信目录 |
| 静态资源 | 限定在 `studio/static/`；`_serve_static` 防穿越；无外部资源 | 页面无外链 / 无遥测；CSP 未设置（本地工具取舍） |
| 请求体 | 上限 8 MiB；仅 JSON 对象；`Content-Length` 校验 | 防误发大请求；不是抗 DoS 边界 |
| 并发 | 单线程 `HTTPServer` | 无竞态；一个慢请求（导出 / 全尺寸渲染）会阻塞其它请求 |
| 错误信息 | 可能包含本地路径 / 异常文本（`error_type` 为异常类名） | 本地信任工具不做脱敏；不要把错误页面公开分享 |
| 进程模型 | 单进程、单用户；`Ctrl+C` 关闭工程 DB；候选 / 已加载校准在内存中 | 不适合多用户 / 并发写入 / 托管服务 |

**局域网使用**：`--host 0.0.0.0` 后，同网段设备可通过 `http://<本机局域网IP>:8765/` 访问并操作（读取本机可读图片路径、写入导出目录）。只在自己可信的局域网使用；用完关闭；不要把端口映射到公网。需要真正的远程 / 多用户服务时，应另行设计认证、授权、TLS、并发与配额——当前不在范围内。

## 8. 隐私、存储与清理

| 位置 | 内容 | 生命周期 |
| --- | --- | --- |
| 原图 | 只读加载；`Editor` 不改写原图；导出禁止写回原图路径 | 永久只读 |
| `--export-dir`（默认 `build/studio_exports`） | 导出成片（8/16-bit PNG/JPG/TIFF）；默认不覆盖已有文件 | 持久；由使用者管理 |
| `--store`（默认 `build/studio_projects`） | SQLite `projects.db` + 工程目录（原图副本、16 位蒙版、导出记录） | 仅“保存工程”时写入；持久 |
| `--dataset-dir`（默认 `build/studio_training`） | 训练样本 JSONL、`originals/`、`results/`、`masks/` 等 | 仅“导出 A/B 数据”时写入；持久；供外部训练 |
| 校准 JSON | 使用者本地文件（`build/calibrations/` 或任意路径）；Studio 只读加载到内存 | 不写入、不复制 |
| 内存 | 候选快照、已加载校准、当前 Editor / 代理缓存 | 关闭服务或加载新图 / 工程后释放；候选不持久化 |
| 仓库 | 无用户照片 / 工程 / 训练数据 / 校准 JSON；`build/` 被 `.gitignore` 忽略 | — |

- 运行时不发起网络请求、不上传照片、不下载参考作品、无遥测 / 无 localStorage / 无 cookie；页面仅加载本机静态资源。
- Studio 不会把原图复制到临时目录（路径直接读取）；工程保存时才复制原图副本；导出直接写导出目录。

## 9. 性能摘要

- **快速预览**（320px，JPEG，不写历史 / 审计，仅拖动）：2026-12-23 本机 12MP 合成图上，改末尾冷暖节点 **16.5 ms**，清晰度后再改冷暖 **25.7 ms**；同参数缓存命中 **2.5 ms**；对比 naive 全尺寸渲染 **27.8 s** 约 **1080–1680×**，对比 1024px 完整预览 **649 / 809 ms** 约 **31–39×**。
- **提交 / 完整预览 / 导出**：松手 `commit` 约 **821 ms**（含 1024px 完整预览 + 度量 / 检查 + 状态快照）；全尺寸导出需重渲染原图，量级与 naive 全尺寸渲染相当（约 **27.8 s** 或更高，16-bit PNG 更慢）；12MP 全尺寸渲染吃内存，16 GB 机器建议一次只跑一个重任务。
- 方法、环境、完整表格、口径与限制见 **[performance.md](performance.md)**；基准脚本 `scripts/bench_studio.py`（测试中不做时间断言）。

## 10. 已知限制与故障排查

### 10.1 已知限制

- 单用户本地工具；无 TLS / 登录 / token / 上传 / 多用户隔离 / 公网加固；路径加载与校准路径是本地信任输入；单线程服务端（导出 / 快照时其它请求等待）；关闭服务后未保存的会话与候选丢失。
- 无模型推理 / 无 LLM / 无训练：自动蒙版是启发式（天空 / 植被 / 前景暗部；建筑 / 人物需外部模型或手绘）；风格 / 子风格 / 清晰度 / 冷暖都是确定性算法。
- 无真实参考集校准结果：未加载校准 JSON 时检查面板为空 / 提示；`pass` 不是审美正确；52 项度量是代理量。
- 快速预览是 320px JPEG 近似（无度量 / 无检查）；1024px 完整预览也是代理，细节与全尺寸成片不同；成片导出始终全尺寸。
- 12MP+ 全尺寸渲染与导出慢且吃内存；16-bit PNG 编码更慢；超大图受内存限制（无固定像素上限，加载 / 渲染会受可用内存约束）。
- 图像：不解析 HEIC / AVIF / GIF；不保留 EXIF / XMP / ICC；透明原图导 JPEG 背景按 `save_image` 约定；不写回原图路径；无几何变换 / 裁剪 / 旋转 UI。
- 画笔为单层累加（`defined_region` 或选中节点）；无多图层 / 节点重排 UI；无参考图浏览 / 校准生成 UI（校准由 CLI 完成）。
- 工程保存不保存候选快照与候选列表；重新打开后可继续编辑，但候选需重新保存。校准只保存在内存（重启后需重新加载或 `--calibration`）。

### 10.2 故障排查

| 现象 | 原因 | 处理 |
| --- | --- | --- |
| 加载图片报“无法加载本地图片” | 路径不存在 / 相对路径不是从仓库根目录解析 / 格式不支持 / 无读取权限 | 用绝对路径或相对仓库根目录的路径；确认格式（JPG/PNG/WebP/BMP/TIFF/RAW）；检查权限 |
| 加载工程报“无法加载工程” | `project_id` 不存在 / 工程文件损坏 / 原图 / 蒙版摘要不一致 | 刷新工程列表；不要手改工程目录；从备份恢复 |
| 页面一直“尚未加载照片” | 未加载图片就点操作 | 先加载本地图片；`/api/*` 会返回 400“尚未加载照片或工程” |
| 校准检查报“尚未加载子风格…校准 JSON” | 未加载对应校准，或当前子风格与已加载校准不匹配 | 左侧加载对应 `build/calibrations/<id>.json`；或启动 `--calibration`；不要伪造 |
| 检查结果 `partial` / `unknown` | 缺蒙版、参考集布尔不一致或指标缺失 | 提供 `defined_region` 蒙版 / 重新校准；见 [substyles.md](substyles.md) §5 |
| 滑块拖动后画面很糊 | 快速预览是 320px JPEG 近似 | 松手提交后看 1024px 完整预览；成片导出看全尺寸 |
| 拖动后状态仍是“快速预览（未提交）” | 未松手 / 提交失败 / 网络错误 | 松手触发 `commit`；看状态行 / 错误提示；重试 |
| 导出 409“目标文件已存在” | 默认 `overwrite=false` | 换文件名，或显式 `overwrite=true`（仅导出目录内） |
| 导出 403“禁止导出到调色台输出目录之外” / “不能与原始图片相同” | 路径越界 / 想覆盖原图 | 用 `filename`（单文件名）或导出目录内的相对路径；原图永不覆盖 |
| 导出 400（16-bit） | 16-bit 配了 JPG | 16-bit 只能 PNG / TIFF |
| 导出 / 提交很慢或页面卡住 | 单线程服务端 + 全尺寸 CPU 渲染；16-bit PNG 更慢 | 等待；预览用快速预览；避免同时开多个标签页；大图预留内存 |
| 局域网打不开 / 只本机能访问 | 默认绑定 `127.0.0.1` | `--host 0.0.0.0` 后使用本机局域网 IP 访问；仅可信网络 |
| 浏览器控制台报错 / 页面样式丢失 | 直接打开 `index.html` 或经非 Studio 服务 | 必须通过 `http://127.0.0.1:8765/` 访问（静态资源走 `/static/*`） |

## 11. Stage 11 配方与校准如何接入 Studio

- **子风格基底**：`/api/style {kind:"substyle", substyle_id}` 走 `substyles/applier.py` 的 `apply_substyle`，传入 `defined_region_mask=当前画笔蒙版`、`replace_existing_style=True`（默认）；7 个配方均 `recipe_available`，内部按需调用 `AutoMaskPlanner.detect_regions`（天空 / 植被 / 前景 / 建筑 / `defined_region`）并组装普通节点（`bw_mix`、`filmic_tone`、`clarity`、`split_tone`、`highlights_shadows` 等）。缺建筑模型 / 缺 `defined_region` 时跳过对应步骤并在 `plan` / 界面提示中说明。
- **风格替换**：`apply_substyle` / `apply_look` / `apply_auto_plan` 默认先移除 `style:*` 再添加新节点，避免多个基底叠加发灰；手工节点保留。
- **校准**：`check_substyle(substyle_id, calibration, image, mask)` 对 1024px 预览结果运行，`StyleProfileAnalyzer(max_side=1024)`；与 `main.py substyle check` 的 `max_side=1024` 一致；`calibration` 来自本地 `substyle-calibration/1.1` JSON（兼容 `1`）；`_check_response` 附带 `available:true`、`calibration_path`、`summary`。
- **训练导出**：候选快照记录当时的 `substyle_id`；`add_comparison_group` 写入 `substyle_id`、`style_profile`、`comparison_group_id`、`candidate_rank`、`Feedback`（星级 / tags / notes）、蒙版角色 / 来源等；`TrainingSample 1.1` 向后兼容 `1.0`。不含训练；训练脚本 / 权重由使用者在外部实施。

## 12. 测试与 smoke 验证

- **自动化测试**：`python -m unittest discover -s ai_photography/tests -t .` → **373 个测试全部通过**（Stage 12 基线 352，自动调色 6 个，快速预览 4 个，惰性导入 5 个，Studio 一键启动 6 个）。Stage 12 相关测试：`test_stage12_normalized_masks_and_proxy.py`（12 个：归一化蒙版与 resize、1024 代理 / 前缀缓存 / 暂态预览 / commit / 全尺寸导出）、`test_stage12_studio_http.py`（10 个：静态页 / 状态、加载与错误、HTTP 预览 / commit、风格切换、校准检查、蒙版、8/16-bit 导出与路径保护、A/B 导出、工程、CLI 默认回环与局域网提示）、`test_stage12_fast_preview.py`（快速预览：`fast` 语义 / 默认不变 / 无历史审计 / 缓存 / commit 一次 / JPEG 320）、`test_stage12_lean_imports.py`（惰性导出与裁剪副本行为）。
- **浏览器 smoke**：2026-12-23 打开 `http://127.0.0.1:8767/`，加载本地黑白建筑照，应用 `mono_quiet`，死黑占比 0.343 → 0.000，导出 1773×2364 PNG；再加载合成演示图并应用 `filmic`。截图见 [images/studio-overview.png](images/studio-overview.png)，画面是合成演示图。
- **复跑**：用浏览器打开 `python main.py studio` 给出的本机地址，按路径加载、套风格、导出。页面元素 id 见 `static/index.html`。本地旧脚本 `build/team/grokbot_smoke.mjs` 在 2026-12-22 跑到 31/33，失败项是子风格与 clarity commit 超时，不能当作通过证明。

## 13. 与旧 cloud Studio 的取舍

当前 `ai_photography/studio/` 为 7 个源文件、3029 行。对照工作树 `cloud/stage-10-11` 的旧 Studio 为 7 个源文件、8437 行。新版补了节点编辑、快速预览、归一化蒙版、校准检查、A/B 训练导出和工程存取。行数下降来自状态机与前端重写，不是删掉这些能力。

完整口径、裁剪实验与复现命令见 [lean-core.md](lean-core.md)；性能见 [performance.md](performance.md)。
