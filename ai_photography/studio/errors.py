"""本地 Web 调色台的业务错误与 HTTP 状态码映射。"""

from __future__ import annotations


class StudioError(Exception):
    """调色台请求错误；``status`` 为建议的 HTTP 状态码。"""

    def __init__(self, message: str, *, status: int = 400) -> None:
        super().__init__(message)
        self.status = status


__all__ = ["StudioError"]
