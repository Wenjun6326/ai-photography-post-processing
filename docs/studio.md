# 本地浏览器调色台（Studio，Stage 11 硬化）

`ai_photography/studio/` 提供一个**仅本机 loopback、无新依赖、原生前端**的本地浏览器调色台：
上传本地照片 → 选择预设与 6 维偏好或自动蒙版方案 → 可选清晰度（`ClarityEffect`）与
冷暖分离（`SplitToneEffect`）→ 查看节点摘要、自动蒙版方案摘要、前后对比与 52 项风格度量
→ 导出完整分辨率成片。

它只是本地工具界面，所有编辑都通过公开的 `Editor` / `apply_look` / `apply_auto_plan`
完成（内容守卫、审计、历史与导出保护照常生效）。**非生成式、非破坏性、仅本机**；不训练、
不联网上传、不下载参考作品、不接 LLM / Agent、不写回原图。

> 当前状态：Stage 10 原语与 Stage 11 Studio 硬化均已在工作区完成实现 / 测试 / 文档，
> **尚未 commit / push**；版本仍为 `0.10.0`（按本轮规则不 bump）。项目仍按阶段提交，
> 提交 / 推送 / 合入由后续流程按用户指示执行；Stage 11 单独交付时建议版本 `0.11.0`。
> 当前形态是**单用户本地 loopback 工具**（非多用户 / 公网 / 无 TLS）；CPU 上完整分辨率
> 导出可能耗时数秒至数十秒，页面预览是降分辨率近似，自动蒙版是启发式（无模型 / 建筑
> 人物不猜），子风格仍全部 `constraints_only`（无配方 / 校准 / `mono` / Agent）。

## 1. 启动

```bash
# 默认端口 8765；只绑定 127.0.0.1
python main.py studio

# 自动选择空闲端口（0 表示由系统分配；启动后打印实际 URL）
python main.py studio --port 0 --open
```

- 仅绑定回环地址（默认 `127.0.0.1`；`create_studio_server` 也支持 `localhost` / `::1`）；
  非回环 host 直接抛 `ValueError`，没有 `--host` 参数。
- `python main.py studio [--port 0–65535] [--open]`；`--open` 用标准库 `webbrowser.open`；
  端口越界 / 绑定失败返回 1 且不打印 traceback；Ctrl+C 返回 0 并清理临时目录。
- Python API：

```python
from ai_photography.studio import create_studio_server

server = create_studio_server(
    host="127.0.0.1",
    port=0,
    preview_max_side=1200,       # 预览长边上限 64–8192；只缩小不放大
    max_concurrent_renders=2,    # 全局重渲染并发上限 1–32
    max_sessions=32,             # 会话数量预算
    max_temp_bytes=256 * 1024 * 1024,
)
```

- 浏览器打开 `server.url`；页面从 HTML `<meta name="studio-token">` 读取本次随机 token，
  所有 `/api/*` 请求带 `X-Studio-Token`。

## 2. 功能与当前边界

| 功能 | 实现 | 明确不做 / 限制 |
| --- | --- | --- |
| 上传 | JPG / JPEG / PNG / WebP / BMP / TIFF；系统临时目录随机会话目录保存原图副本 | 不支持 SVG / GIF / HEIC；单张 ≤ 64 MiB；≤ 64,000,000 像素、单边 ≤ 16,384（解码前文件头检查） |
| 风格基底 | 8 个既有预设（含 `filmic`）+ 6 维偏好 + 强度 | 无 `mono` 预设；未新增摄影师预设 |
| 自动蒙版 | 内置启发式：天空 / 植被 / 前景暗部；黑白走中性基底 | **无内置语义分割模型**；建筑 / 人物等语义区域不会自动处理，可能被跳过并给出 warning |
| 清晰度 `ClarityEffect` | 传统像素局部微对比（sRGB 亮度大半径差分 + tanh 软限幅 + 阴影 / 高光保护） | **不做超分、不恢复失焦 / 运动模糊、不生成原本不存在的细节、不做背景虚化** |
| 冷暖分离 `SplitToneEffect` | OKLab 中只对已有像素的阴影 / 高光叠加色度（默认冷阴影 / 暖高光） | **不生成光源 / 窗光 / 霓虹 / 夜景、不新增亮部、不改变结构**；黑白图被显式染色时会给出非阻塞 warning |
| 节点 / 方案摘要 | 6 键节点摘要（不含蒙版数组 / 路径）；自动蒙版方案文字摘要 | 不提供蒙版叠加可视化 / 节点启停 / 撤销重做 UI（后续阶段） |
| 风格度量 | `StyleProfile` 52 项工程代理量（源图 vs 预览结果） | 不是审美评分；无蒙版相关项为 `null`；不做校准 / 配方 |
| 子风格 / 参考库 | 只展示元数据与 `constraints_only` 状态 | **全部 `constraints_only`：无执行配方、无参考集校准、无 `mono`、无 Agent 工具**；不下载 / 转载 / 展示参考作品图像 |
| 导出 | JPEG（质量 80–100，默认 95）/ PNG（保留透明）；完整分辨率；不覆盖原图 | 透明原图 JPEG 导出会提示改用 PNG；CPU 上大图导出可能耗时数十秒 |

## 3. HTTP API 摘要

完整字段与错误码见 `build/team/studio_contract.md`（团队文件，不提交）。所有 `/api/*`
需要 `X-Studio-Token`；错误统一为 `{"ok": false, "error": {"code", "message"}}`。

- `GET /api/meta`：版本（当前 `0.10.0`）、8 个 look、偏好字段 / 范围、7 个 `constraints_only`
  子风格、参考库文字元数据（无 URL）、`features`（`auto_mask: true`、`auto_mask_provider:
  "heuristic"`、动态 `clarity` / `split_tone`、`substyle_profile`、`export_formats`）、
  `limits`（上传 / JSON / 像素 / 单边 / 会话 / 临时字节 / 并发 / 预览与导出质量）与 `notes`
  限制声明。
- `POST /api/session`：上传原始字节（`X-Filename` URL 编码文件名）。返回 `session_id`、
  `filename`、完整尺寸、`source_preview`（长边 ≤ `preview_max_side` 的 JPEG data URL）与
  `source_profile`（52 项）。解码前从文件头检查尺寸，超限 413；失败不建会话 / 不遗留目录。
- `POST /api/render`：请求字段严格（`session_id` / `look` / `strength` / `preference` /
  `auto_mask` / `clarity` / `split_tone` / `include_profile`；未知顶层字段 400）。
  **从原图缩到预览尺寸后渲染**，返回预览 JPEG data URL、预览尺寸、原图尺寸、
  `result_profile_scope: "preview"`、精确 6 键 `nodes`、`auto_plan`、源 / 结果度量、`warnings`。
- `POST /api/export`：渲染字段 + `format`（`jpeg` / `png`，默认 `jpeg`，忽略大小写）+ `quality`
  （80–100 整数，默认 95；PNG 也校验但忽略质量值）。返回**完整分辨率**二进制与安全
  `Content-Disposition`；`include_profile` 接受但无意义。
- `DELETE /api/session/<id>`：删除会话并清理临时目录；未知 / 非法 id → 404。

### 3.1 预览 / 导出 / 度量 / 自动方案语义（B1）

- **预览**：`/api/render` 每次从完整原图缩小到长边 ≤ `preview_max_side`（默认 1200，
  可通过 `create_studio_server(preview_max_side=...)` 配置，**不放大**），在预览尺寸上执行同一套
  节点并编码 JPEG 预览。页面预览是**降分辨率近似**。
- **导出**：只有 `/api/export` 按完整分辨率渲染并导出。
- **`result_profile`**：基于**预览渲染结果**计算（`result_profile_scope = "preview"`）；
  `StyleProfileAnalyzer` 本身会缩到长边 1024 再分析，源图与预览结果口径仍可比。不再声称
  “完整分辨率成片分析”；需要完整分辨率数据请导出后离线分析。
- **自动蒙版计划一致性**：`AutoMaskPlanner().plan(full_image)` 在**完整原图**上只规划一次，
  缓存于会话；预览使用同一计划按面积插值缩小的蒙版，导出使用完整原图计划的完整蒙版。
  因此节点顺序 / 数量 / 参数 / `auto_plan` 摘要（`lines`、`node_count`、`skipped_count`、
  `base`、`monochrome`、`provider`）在预览与导出间保持一致。
- **策略语义**：`auto_mask=true` 时忽略 look / strength / preference 的生效值（仍校验合法性，
  非法值仍 400，并在 warnings 说明忽略项）；`look: null` = 默认 `natural`（不是“无基底”）；
  `clarity: {}` / `split_tone: {}`（以及 strength=0）仍添加**恒等节点**；节点摘要精确 6 键
  `index / type / display_name / enabled / has_mask / params`；`source_profile` /
  `result_profile` 允许 `null`（studio 不提供蒙版，`clarity.mask_*` 恒为 `null`；无冷色时
  `color.warm_cool_area_ratio` 为 `null`；无有色像素时 `color.dominant_hue_degrees` 为 `null`）。
- **黑白 + 冷暖分离**：自动方案判定为黑白且用户显式启用 `split_tone` 时给出**非阻塞** warning
  （仍允许导出）；不改变 `SplitToneEffect` 默认值或行为。
- **前端调度**：同一时刻最多一个 in-flight `/api/render`；滑杆 / 配置变更 debounce 350ms，
  只保留最新待发配置，当前请求结束后再补渲染；导出期间暂停预览渲染并锁定参数，导出结束后
  按需补渲染；预览渲染期间导出按钮禁用。

## 4. 安全与隐私边界

- **仅本机 loopback**：拒绝非回环 host；不暴露局域网；单用户工具，无多用户认证、无 TLS。
- **Token**：启动随机 URL-safe token；所有 `/api/*` 必须带 `X-Studio-Token`；缺失 / 空 /
  错误 → 401 JSON；token 只在首页 HTML meta，不写入日志 / 其他响应 / 下载文件名。
- **Host 白名单（防 DNS rebinding）**：只接受 `127.0.0.1` / `localhost` / `::1` / 当前绑定
  host 且端口匹配；恶意 Host / 空 Host → 403 `forbidden_host`。缺失 Host 头的 HTTP/1.0
  原始客户端按契约放行（浏览器始终带 Host）。
- **写操作同源策略**：`POST` / `DELETE` / `PUT` / `PATCH` 若带 `Origin`，必须是当前调色台
  本机同源（`http://<loopback>:<当前端口>`）；若带 `Sec-Fetch-Site`，只接受 `same-origin` /
  `none`；否则 403 `forbidden_origin` 且无副作用。
- **无 CORS / 防 iframe**：不输出任何 `Access-Control-*` 头；`OPTIONS` 一律 405 JSON（无 CORS
  头、无数据、无副作用）；HTML 带严格 CSP（`default-src 'self'; ...; frame-ancestors 'none'`）
  与 `X-Frame-Options: DENY`；所有响应带 `nosniff`、`no-referrer`、`no-store`、
  `Cross-Origin-Resource-Policy: same-origin`；`Server` 头不暴露 Python 版本。
- **静态资源白名单**：只提供包内 `static/` 的 `/`、`/app.js`、`/style.css` 与 `/favicon.ico`
  （204）；未知路径 / 路径穿越 / 编码穿越 / 目录枚举 → 404（或 400/414），不拼接请求路径。
- **上传 / 解码上限**：上传 ≤ 64 MiB、JSON ≤ 1 MiB；仅允许 JPG/JPEG/PNG/WebP/BMP/TIFF；
  解码前从文件头解析 PNG IHDR / JPEG SOF / WebP / BMP / TIFF 尺寸，> 64,000,000 像素或
  单边 > 16,384 → 413 `image_too_large`，不进入 OpenCV 大内存解码（防解压炸弹）；解码后二次
  校验。超限请求只短暂读取最多 64 KiB 后立即 413 并关闭连接；chunked → 411；损坏 / 伪装图片
  → 400。
- **临时目录与隐私**：用户上传图只写入系统临时目录的随机会话目录（随机会话 id / `source<ext>`），
  不写入仓库 / `build/` / 参考库；原图只读、不写回；导出临时文件读完即删；删除会话 / 驱逐 /
  失败上传 / 关闭服务时清理目录；参考库只返回文字元数据（无 URL / 图片）；不联网、不训练、
  不调用 LLM / Agent、不下载 / 转载参考作品。
- **会话 / 内存 / 临时字节**：会话对象不长期保存完整解码 `ImageData`，只保存临时原图路径、
  尺寸、预览、源图度量、临时字节数与缓存自动方案；渲染 / 导出在并发受控下重新解码，请求结束
  即释放。会话数量上限 `max_sessions=32`、临时原图总字节预算 `max_temp_bytes=256 MiB`，超出
  从最旧会话开始驱逐并清理；单文件超过临时预算直接 413。
- **并发 / 忙响应**：全局同时渲染 / 导出上限 `max_concurrent_renders=2` + 每会话独占，均为
  非阻塞获取；同会话已有请求或全局已满时立即返回 429 `busy`（`Retry-After: 1`），不排队、
  不无界堆积线程。客户端断开时在构建 Editor / 渲染 / 编码 / 度量之间检查连接，尽快停止后续
  重操作（单次 `Editor.render()` 内部不可中断）。
- **错误 / 日志 / XSS**：错误响应统一 JSON，不返回 traceback / 服务器路径 / `source_path` /
  临时文件名 / 用户原路径 / token；内部错误控制台只记录异常类型 + 上下文（不打印消息 /
  traceback）；前端全部 `textContent` / DOM API，禁用 `innerHTML` / `eval` / `new Function` /
  外部 URL / inline script / style；`X-Filename` 只取 basename 并去控制字符，导出名仅保留
  `[A-Za-z0-9._-]`。

### 4.1 错误码 → HTTP 映射

| HTTP | code |
| --- | --- |
| 400 | `empty_upload` / `invalid_filename` / `unsupported_format` / `invalid_image` / `invalid_json` / `invalid_request` / `invalid_parameters` / `alpha_not_supported` / `bad_request` |
| 401 | `unauthorized` |
| 403 | `forbidden_host` / `forbidden_origin` / `content_policy_blocked` |
| 404 | `not_found` / `session_not_found` |
| 405 | `method_not_allowed` |
| 408 | `request_timeout` |
| 411 | `length_required` |
| 413 | `payload_too_large` / `image_too_large` |
| 429 | `busy` |
| 500 | `storage_error` / `export_failed` / `internal_error` |
| 503 | `effect_unavailable` / `static_missing` |

JSON 解析严格：拒绝 `NaN` / `Infinity` / 重复键 / 顶层非对象 / > 1 MiB；`look`、`clarity`、
`split_tone`、`preference` 的未知键严格 400。

## 5. 性能与已知限制

- 预览按 `preview_max_side`（默认 1200）降分辨率近似，普通 CPU 上通常 1 秒级到数秒级；
  导出按完整分辨率同步渲染，**12MP 导出可能需要数十秒**（CPU / 节点组合而异），期间页面
  锁定参数并显示导出中，没有后台任务进度。
- 已知慢节点主要在既有全图 OKLab / 逐像素效果（`vibrance`、`filmic_tone` 与新增
  `split_tone`，12MP 上各约数秒到十余秒）；`clarity` 大半径使用降采样低通近似。本次
  Stage 11 未改这些效果的算法 / 默认值，只通过预览降分辨率、并发上限与调度避免阻塞。
- 本机 Linux 容器 12MP 基准（4000×3000 JPEG，合成自本地真实照片的本地 benchmark 副本，
  位于 `build/studio_bench/` 不入库；单线程普通 CPU，仅作量级参考，不作为单元测试断言）：

  | 操作 | 配置 | 耗时 | 说明 |
  | --- | --- | --- | --- |
  | 上传（解码 + 源图预览 + 52 项度量） | 4000×3000 JPEG（约 0.8 MB） | 0.73 s | 输出预览 1200×900 |
  | 预览 `/api/render` | natural（含 `result_profile`） | 0.76 s | 1200×900，3 节点 |
  | 预览 `/api/render` | natural + clarity(0.3) + split_tone(0.45) | 1.00 s | 1200×900，5 节点 |
  | 预览 `/api/render` | auto_mask + clarity(0.3) + split_tone(0.45) | 1.46 s | 1200×900，7 节点（含首次自动方案规划） |
  | 导出 `/api/export` | natural JPEG q92 | 7.28 s | 完整 4000×3000 |
  | 导出 `/api/export` | natural + clarity + split_tone JPEG q92 | 11.53 s | 完整 4000×3000 |
  | 导出 `/api/export` | auto_mask + clarity + split_tone JPEG q92 | 13.17 s | 完整 4000×3000 |

  说明：以上为本容器当前 CPU 实测，仅作量级参考；Windows / 低功耗机器（如开发机）上
  12MP 导出可能达到数十秒甚至更久，页面必须允许“预览降分辨率 + 导出完整分辨率”的取舍。
  独立复测（2026-12-19 final review，同一 12MP 基准）：上传 0.69 s；预览 natural /
  combo / auto+clarity+split 为 0.78 / 1.04 / 1.36 s；导出为 7.51 / 11.14 / 12.96 s，
  与上表同量级。另把两张真实照片放大到 4000×3000 / 3000×4000（本地 `build/`，不入库）
  复测：预览 0.73–1.51 s、导出 7.06–12.93 s（含 auto 方案 8.14–12.93 s）；与旧开发机
  预审记录的“完整渲染约 58 s / 1200 预览约 6 s”相比，本容器显著更快，但低功耗机器 /
  Windows 开发机的数十秒级导出仍属预期，不写入易波动单元测试断言。

- 已知限制：单用户本机工具，无 TLS / 多用户 / 公网；无蒙版叠加预览、节点启停与撤销重做 UI；
  自动蒙版仅启发式、无真实语义分割模型；子风格仍 `constraints_only`，无配方 / 校准 /
  `mono` / Agent；参考作品不下载 / 不入库；`result_profile` 基于预览结果；无后台导出队列 /
  进度条；导入图片解码为完整 float32 后按预览缩小，极大图（接近 64MP 上限）仍可能占较高
  瞬时内存。
- 后续：真实参考集到位后做校准 / 配方（Stage 12）；Agent 工具 / `mono` / UI 增强（Stage 13）；
  可选性能优化与异步导出进度。

## 6. 测试与验证

```bash
# 全套单元 / 集成测试（当前工作区 414 tests，包含 Stage 10 原语 + Studio 功能 / 安全）
python -m unittest discover -s ai_photography/tests -t .

# Studio 专项
python -m unittest ai_photography.tests.test_studio_stage10 -v          # 18
python -m unittest ai_photography.tests.test_studio_security_stage10 -v # 13

# 前端语法
node --check ai_photography/studio/static/app.js
```

- 无头 Chrome UI smoke（上传 → 渲染 → 导出）保存在 `build/`（不入库），见
  `build/team_reports/studio-ui-smoke.log`（如有）与 `build/team_reports/studio-hardening.md`。
- 12MP 预览 / 导出计时脚本与输出在 `build/team/studio_perf_stage11.py` /
  `build/studio_bench/perf_stage11.out.txt`（不入库）；单元测试不包含易波动的耗时断言。
- 真实照片 benchmark 只在本地 `build/` 使用，不入库；测试图片由 `examples.generate_sample`
  在内存 / 系统临时目录合成，不写入仓库或用户路径。
