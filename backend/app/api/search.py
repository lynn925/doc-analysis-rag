"""纯检索接口（POST /api/search）。

给外部的 Agent 项目（agent-tool-assistant）调用，
让它的 `search_docs` 工具能拿到**原文片段**而不是二手答案。

接口契约：
    POST /api/search
    Content-Type: application/json
    Body: {
        "query": "检索关键词",
        "top_k": 5,                       # 可选，默认 5，1~20
        "doc_id": "uuid"                  # 可选，限定只检索某个文档
        "doc_ids": ["uuid", ...]          # 可选，限定一组文档（优先级高于 doc_id）
        "use_reranker": true              # 可选，本次是否启用 Re-ranking
    }

    成功（200）：
    {
        "results": [
            {
                "doc_id": "9e54...",
                "chunk_index": 2,
                "page": 1,
                "source": "prd-rules.md",
                "text": "...",
                "score": 0.9227,           # Chroma L2 距离（越小越相似）
                "similarity": 0.5743,      # 余弦相似度（越大越相似）
                "rerank_score": null       # 有值说明过了 cross-encoder 重排
            },
            ...
        ],
        "count": 3,
        "sources": ["prd-rules.md", ...]
    }

    失败（M7 标准错误结构 {code, message, detail}）：
    - 400 bad_request：query 为空
    - 503 embedding_failed：向量库 / embedding 模型不可用

为什么单独开一个端点，而不是复用 /api/chat？
    /api/chat 是「检索 + 生成答案」打包的。调用方（Agent）自己会调 LLM 汇总，
    走 /api/chat 等于跑两次 LLM —— 成本翻倍、延迟叠加，
    而且拿到的是已经生成好的答案，没法溯源、也没法让 Agent 自由组织回答。
    所以这里只做检索，把原文片段交出去，答案由调用方自己写。
"""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter
from pydantic import BaseModel, Field

from app.core.config import settings
from app.core.errors import AppException, ErrCode, classify_embedding_error
from app.services.rerank import rerank
from app.services.vectorstore import similarity_search

router = APIRouter(tags=["search"])


class SearchRequest(BaseModel):
    """检索请求体。"""

    query: str = Field(..., min_length=1, max_length=2000, description="检索关键词")
    top_k: int = Field(default=5, ge=1, le=20, description="返回 chunk 数量")
    doc_id: Optional[str] = Field(default=None, description="限定某个文档（单选，可选）")
    doc_ids: Optional[list[str]] = Field(
        default=None,
        description="限定一组文档（多选；优先级高于 doc_id）",
    )
    use_reranker: Optional[bool] = Field(
        default=None,
        description=(
            "本次请求是否启用 Re-ranking；"
            "None = 跟随服务端配置 settings.rerank_enabled。"
        ),
    )


@router.post("/search")
async def search(req: SearchRequest) -> dict:
    """纯检索：返回与 query 最相关的原文片段，不生成答案。

    错误处理：
    - 向量库 / embedding 不可用 → classify_embedding_error() 转成标准错误结构
    """
    # 1) 检索：rerank 开着就先取更大的候选池
    rerank_on = settings.rerank_enabled if req.use_reranker is None else bool(req.use_reranker)
    initial_k = max(req.top_k, settings.rerank_top_k) if rerank_on else req.top_k

    try:
        candidates = similarity_search(
            req.query,
            k=initial_k,
            doc_id=req.doc_id,
            doc_ids=req.doc_ids,
        )
    except Exception as exc:  # noqa: BLE001
        # 向量库不可用（embedding 模型加载失败、Chroma 连接异常等）
        raise classify_embedding_error(exc) from exc

    # 2) Re-ranking（模型不可用时自动降级为「返回前 top_k，rerank_score=None」）
    chunks = rerank(req.query, candidates, top_n=req.top_k, enabled=rerank_on)

    # 3) 来源去重（按文件名排序）
    sources = sorted({c.get("source", "未知") for c in chunks})

    return {
        "results": chunks,
        "count": len(chunks),
        "sources": sources,
    }


__all__ = ["router", "SearchRequest"]
