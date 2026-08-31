"""M7 统一错误结构。

设计目标：
1. 业务异常用 `AppException(code, message, status_code)` 抛出，全局 handler 统一转为标准响应
2. 标准响应格式：{"code": "...", "message": "...", "detail": ...}
3. 前端 axios 拦截器根据 `code` 做针对性提示（如 401 → "key 失效"，429 → "限流"，503 → "服务暂不可用"）

向后兼容：
- `HTTPException` 不动，原有 `detail: str` 仍可用
- M0-M6 的所有 `raise HTTPException(...)` 路径不受影响
"""
from __future__ import annotations

from typing import Any

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse


# ====== 错误码常量（前后端约定）======

class ErrCode:
    """业务错误码常量。

    命名规则：<模块>_<原因>，便于前端按模块分流。
    """
    # 通用
    INTERNAL = "internal_error"               # 500 兜底
    NOT_FOUND = "not_found"                   # 404 资源不存在
    BAD_REQUEST = "bad_request"               # 400 参数错误

    # 上传 / 文档
    UPLOAD_EMPTY = "upload_empty"             # 空文件
    UPLOAD_TOO_LARGE = "upload_too_large"     # 超限
    UPLOAD_TYPE = "upload_type_unsupported"   # 扩展名不支持
    UPLOAD_PARSE_FAILED = "upload_parse_failed"  # 解析失败
    UPLOAD_NO_TEXT = "upload_no_text"         # 解析后无文本
    UPLOAD_NO_CHUNKS = "upload_no_chunks"     # 切分后无 chunks

    # 向量库 / Embedding（M2）
    EMBEDDING_FAILED = "embedding_failed"     # 503 向量化失败

    # LLM / Chat（M3）
    LLM_UNAVAILABLE = "llm_unavailable"       # 503 LLM 服务不可用
    LLM_AUTH = "llm_auth_failed"              # 401 key 失效
    LLM_RATE_LIMIT = "llm_rate_limited"       # 429 限流
    LLM_TIMEOUT = "llm_timeout"               # 504 超时


class AppException(Exception):
    """业务异常基类。

    用法：
        raise AppException(
            code=ErrCode.LLM_AUTH,
            message="API key 失效或未配置",
            status_code=401,
            detail={"provider": "openai"},
        )
    """

    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 500,
        detail: Any = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.detail = detail

    def to_dict(self) -> dict:
        """转成 JSON 响应体。"""
        body: dict = {"code": self.code, "message": self.message}
        if self.detail is not None:
            body["detail"] = self.detail
        return body


def register_exception_handlers(app: FastAPI) -> None:
    """注册全局异常 handler（在 create_app() 里调用）。"""

    @app.exception_handler(AppException)
    async def _app_exception_handler(_: Request, exc: AppException) -> JSONResponse:
        """统一 AppException → {code, message, detail}。"""
        return JSONResponse(
            status_code=exc.status_code,
            content=exc.to_dict(),
        )


def classify_llm_error(exc: Exception) -> AppException:
    """把 LLM 调用的异常分类成具体 AppException。

    触发位置：chat.py 的 try/except（包装 ChatOpenAI.invoke 抛的异常）。
    分类规则：
    - 含 "401" / "auth" / "api key" → LLM_AUTH
    - 含 "429" / "rate" → LLM_RATE_LIMIT
    - 含 "timeout" / "timed out" → LLM_TIMEOUT
    - 含 "503" / "unavailable" / "connection" → LLM_UNAVAILABLE
    - 其他 → LLM_UNAVAILABLE（兜底）
    """
    msg = str(exc).lower()
    if any(k in msg for k in ("401", "auth", "api key", "invalid_api_key", "credentials")):
        return AppException(
            code=ErrCode.LLM_AUTH,
            message="LLM API key 失效或未配置",
            status_code=401,
            detail={"raw": str(exc)},
        )
    if any(k in msg for k in ("429", "rate", "too many", "quota")):
        return AppException(
            code=ErrCode.LLM_RATE_LIMIT,
            message="LLM 调用被限流，请稍后重试",
            status_code=429,
            detail={"raw": str(exc)},
        )
    if any(k in msg for k in ("timeout", "timed out", "deadline")):
        return AppException(
            code=ErrCode.LLM_TIMEOUT,
            message="LLM 调用超时",
            status_code=504,
            detail={"raw": str(exc)},
        )
    if any(k in msg for k in ("503", "service unavailable", "connection", "network")):
        return AppException(
            code=ErrCode.LLM_UNAVAILABLE,
            message="LLM 服务暂时不可用，请检查网络或稍后重试",
            status_code=503,
            detail={"raw": str(exc)},
        )
    # 兜底：网络/服务端错误
    return AppException(
        code=ErrCode.LLM_UNAVAILABLE,
        message=f"LLM 调用失败：{exc}",
        status_code=503,
        detail={"raw": str(exc)},
    )


def classify_embedding_error(exc: Exception) -> AppException:
    """把 embedding/向量化的异常分类成 AppException。

    触发位置：upload.py 的 try/except（包装 vectorstore.upsert_document 抛的异常）。
    """
    msg = str(exc).lower()
    if "credentials" in msg or "api key" in msg or "401" in msg:
        return AppException(
            code=ErrCode.LLM_AUTH,
            message="Embedding API key 失效或未配置",
            status_code=401,
            detail={"raw": str(exc)},
        )
    # 兜底：归类为 embedding 服务不可用
    return AppException(
        code=ErrCode.EMBEDDING_FAILED,
        message=f"向量化失败：{exc}",
        status_code=503,
        detail={"raw": str(exc)},
    )