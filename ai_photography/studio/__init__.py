"""本地浏览器调色台（Stage 11 硬化）：本机回环、非生成式、非破坏性。

调色台让使用者在浏览器里对**本地照片**做真实后期：上传原图 → 选预设 / 偏好或
自动蒙版方案 → 可选清晰度（ClarityEffect）与冷暖分离（SplitToneEffect）→
查看前后对比、节点摘要、自动蒙版方案摘要与风格度量 → 导出完整分辨率成片。
``/api/render`` 从原图缩到预览尺寸（长边 ≤ ``preview_max_side``，默认 1200，
不放大）后渲染并基于预览结果计算 ``result_profile``；只有 ``/api/export`` 按
完整分辨率渲染。自动蒙版计划在完整原图上规划一次并缓存，预览使用同一计划的
缩小蒙版、导出使用完整蒙版，节点顺序 / 数量 / 摘要一致。它只是本地工具界面，
所有编辑都通过公开的 ``Editor`` / ``apply_look`` / ``apply_auto_plan`` 完成
（内容守卫、审计、历史与导出保护照常生效）。

公开接口::

    from ai_photography.studio import (
        DEFAULT_PORT,
        StudioServer,
        create_studio_server,
        run_studio,
    )

    server = create_studio_server(port=0)          # 随机空闲端口；仅 127.0.0.1
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    print(server.url, server.token)
    # 浏览器访问 server.url；/api/* 请求需带 X-Studio-Token: server.token
    server.shutdown()
    server.server_close()                          # 清理临时会话目录

命令行入口由 ``main.py studio`` 接入（``python main.py studio --open``）。

安全与隐私边界：

* **仅本机**：只允许绑定回环地址（默认 ``127.0.0.1``）；不联网、不上传外部服务、
  不下载参考作品；不设置 CORS 头、不响应跨域预检；Host 白名单 + 写操作
  ``Origin`` / ``Sec-Fetch-Site`` 同源校验；
* **token**：启动时生成随机 URL-safe token，嵌入首页 ``<meta name="studio-token">``；
  所有 ``/api/*`` 请求必须携带 ``X-Studio-Token``，缺失 / 错误 → 401 JSON；
* **静态资源**：只提供包内 ``static/`` 的 ``/``、``/app.js``、``/style.css``
  （``/favicon.ico`` → 204）；未知路径 404；不接受请求路径拼接，杜绝路径穿越；
* **临时文件**：上传图写入系统临时目录（``tempfile.mkdtemp``）的随机会话目录；
  用户原图只读、不覆盖；导出在临时目录生成后返回二进制并删除；删除会话 / 关闭
  服务时清理；不向仓库或 ``build/`` 写入用户照片；
* **资源边界**：解码前从文件头检查像素 / 边长（防解压炸弹）；会话不长期保存完整
  解码 ``ImageData``；会话数量与临时字节预算、全局渲染并发上限（忙返回 429）；
* **错误**：统一 JSON ``{"ok": false, "error": {"code", "message"}}``；不返回
  traceback / 服务器路径；不记录图片内容 / base64；控制台只输出简短诊断。

功能边界（不虚构）：不调用生成式模型、不重绘 / 替换 / 增删内容、不训练、不接
LLM、不提供子风格执行配方（``constraints_only`` 保持）；参考库只展示元数据；
没有内置语义分割模型，自动蒙版使用启发式（建筑等语义区域不会被自动处理，会
在方案摘要与 warnings 中说明）。单用户本地工具，不是多用户 / 公网服务。

更完整的说明见 ``docs/studio.md``；团队契约见 ``build/team/studio_contract.md``。
"""

from .server import (
    DEFAULT_PORT,
    StudioServer,
    create_studio_server,
    run_studio,
)

__all__ = [
    "DEFAULT_PORT",
    "StudioServer",
    "create_studio_server",
    "run_studio",
]
