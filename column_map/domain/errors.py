"""Column Map 领域异常与公共小工具。"""

from __future__ import annotations


class DomainError(ValueError):
    """可展示给用户的业务错误；页面按 400 处理。"""


class TransformError(ValueError):
    """单个单元格无法转换；带稳定错误码，进入行问题表。"""

    def __init__(self, code: str, message: str) -> None:
        super().__init__(message)
        self.code = code
        self.message = message


def short(text: str, limit: int = 120) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= limit else text[: limit - 1] + "…"


__all__ = ["DomainError", "TransformError", "short"]
