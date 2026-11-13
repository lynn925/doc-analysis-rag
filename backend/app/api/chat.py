"""聊天接口（POST /api/chat）。

接收用户问题 → 调用 qa_service → 返回带引用的回答。

接口契约：
    POST /api/chat
    Content-Type: application/json
    Body: {
        "query": "用户问题",
        "top_k": 5,                       # 可选，默认 5
        "doc_id": "uuid",                 # 可选，限定某个文档（单选）
        "doc_ids": ["uuid", "uuid"],      # 可选，限定一组文档（M4 跨文档用，多选）
        "use_reranker": true,             # 可选，本次是否启用 Re-ranking（默认跟随服务端配置）
    }

    成功（200）：
    {
        "answer": "回答文本（含 [1] [2] 引用标记）",
        "citations": [
            {doc_id, chunk_index, page, source, text, score, similarity},
            ...
        ],
        "has_answer": true,
        "sources": ["文件名.pdf", ...],
        "doc_breakdown": [               # M4 跨文档：每个文档的贡献统计
            {doc_id, source, count, top_similarity},
            ...
        ]
    }

    失败（M7 起走标准错误结构）：
    { "code": "llm_auth_failed", "message": "LLM API key 失效或未配置", "detail": {...} }
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.errors import classify_llm_error
from app.services import qa_service

router = APIRouter(tags=["chat"])


class ChatRequest(BaseModel):
    """聊天请求体。"""
    query: str = Field(..., min_length=1, max_length=2000, description="用户问题")
    top_k: int = Field(default=5, ge=1, le=20, description="检索 chunk 数量")
    doc_id: Optional[str] = Field(default=None, description="限定某个文档（单选，可选）")
    doc_ids: Optional[list[str]] = Field(
        default=None,
        description="限定一组文档（多选；M4 跨文档问答用，优先级高于 doc_id）",
    )
    use_reranker: Optional[bool] = Field(
        default=None,
        description=(
            "本次请求是否启用 Re-ranking；"
            "None = 跟随服务端配置 settings.rerank_enabled。"
            "评测脚本 metrics_toolkit/rag_eval.py 用它做 rerank 开关对比。"
        ),
    )


class ChatResponse(BaseModel):
    """聊天响应体。"""
    answer: str
    citations: list[dict]
    has_answer: bool
    sources: list[str]
    doc_breakdown: list[dict] = Field(
        default_factory=list,
        description="M4: 每文档的引用贡献统计 {doc_id, source, count, top_similarity}",
    )


@router.post("/chat", response_model=ChatResponse)
async def chat(req: ChatRequest) -> dict:
    """RAG 问答：检索 + 调 LLM + 返回带引用的回答。

    错误处理（M7）：
    - LLM 调用失败 → classify_llm_error() 转成带 code/status_code 的 AppException
    - 前端根据 code 分别提示「key 失效 / 限流 / 超时 / 服务不可用」
    """
    try:
        result = qa_service.answer_question(
            query=req.query,
            top_k=req.top_k,
            doc_id=req.doc_id,
            doc_ids=req.doc_ids,
            use_reranker=req.use_reranker,
        )
    except Exception as exc:  # noqa: BLE001
        # 把异常分类（key/限流/超时/网络）抛给全局 handler
        raise classify_llm_error(exc) from exc
    return result