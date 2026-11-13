"""RAG 问答服务（M3 + M4 跨文档 + M5 Re-ranking）。

主链路：
    用户问题 → 向量检索 Top-K_initial → (可选 Re-ranking) Top-N → 拼 prompt → 调 LLM → 返回带引用的回答

Prompt 设计：
- 系统提示：限定 LLM 只能基于提供的文档回答，禁止编造
- 上下文：用 [1] [2] ... 给每个 chunk 编号，方便 LLM 在回答中引用
- 用户提示：直接传用户问题

引用机制：
- citations 数组：检索+rerank 后的 Top-N chunks
  （含 doc_id / chunk_index / page / text / score / similarity / rerank_score）
- LLM 在 answer 中用 [1] [2] ... 引用，前端在 M4 渲染引用链接

M4 跨文档：
- 支持 doc_ids 多选过滤（多个文档联合检索）
- 返回 doc_breakdown：每个文档贡献的引用数 + 最高相似度（用于 UI 分组展示）

M5 Re-ranking：
- 检索阶段先取 Top-K_initial（settings.rerank_top_k，默认 20）候选
- 若 RERANK_ENABLED 且模型可用：用 BGE-Reranker 重排，保留 Top-N（settings.rerank_keep_top_n，默认 5）
- 否则直接保留前 top_k 个候选
- citation 加 rerank_score 字段（None 表示未 rerank）
"""
from __future__ import annotations

from langchain_core.messages import HumanMessage, SystemMessage

from app.core.config import settings
from app.services.llm import get_llm
from app.services.rerank import rerank
from app.services.vectorstore import similarity_search

# 系统提示词：限定 LLM 严格基于文档回答
SYSTEM_PROMPT = """你是文档问答助手，只能根据下面提供的文档内容回答用户问题。

回答规则：
1. 严格基于下方"文档内容"作答，禁止编造任何未出现的信息。
2. 在回答中使用 [1] [2] [3] 等标记引用对应的文档片段，标记位置紧跟相关句子末尾。
3. 如果文档内容与问题无关或不足以回答，直接回复「未在文档中找到相关内容」，不要强行回答。
4. 回答简洁，使用中文。

文档内容：
{context}"""


def _format_context(chunks: list[dict]) -> str:
    """把检索到的 chunks 格式化成 prompt 的一部分。

    每个 chunk 用 [i] 编号，便于 LLM 在回答中引用。
    """
    lines: list[str] = []
    for i, c in enumerate(chunks, start=1):
        # 截断过长的 chunk（避免 prompt 过长）
        text = c["text"]
        if len(text) > 600:
            text = text[:600] + "..."
        source = c.get("source", "未知")
        page = c.get("page", 1)
        lines.append(f"[{i}] （来源：{source} · 第 {page} 页）\n{text}")
    return "\n\n".join(lines)


def _build_doc_breakdown(chunks: list[dict]) -> list[dict]:
    """聚合每个文档的引用统计：贡献数 + 最高相似度。

    按 doc_id 排序（稳定的展示顺序）。每个文档只贡献一行：
        {doc_id, source, count, top_similarity}
    """
    bucket: dict[str, dict] = {}
    for c in chunks:
        did = c.get("doc_id", "")
        cur = bucket.get(did)
        if cur is None:
            cur = {
                "doc_id": did,
                "source": c.get("source", "未知"),
                "count": 0,
                "top_similarity": c.get("similarity", 0.0),
            }
            bucket[did] = cur
        cur["count"] += 1
        sim = c.get("similarity", 0.0)
        if sim > cur["top_similarity"]:
            cur["top_similarity"] = sim
    # 按 doc_id 字典序，便于前端稳定展示
    return [bucket[k] for k in sorted(bucket.keys())]


def answer_question(
    query: str,
    top_k: int = 5,
    doc_id: str | None = None,
    doc_ids: list[str] | None = None,
    use_reranker: bool | None = None,
) -> dict:
    """RAG 问答：检索 + (rerank) + 调 LLM + 引用。

    Args:
        query: 用户问题
        top_k: 检索的 chunk 数量（默认 5，即 rerank 后的最终保留数）
        doc_id: 可选，限定只检索某个文档（M6 对比功能用，单选）
        doc_ids: 可选，限定检索一组文档（M4 跨文档问答用，多选）
                 优先级高于 doc_id
        use_reranker: 可选，本次请求是否启用 Re-ranking。
                      None  = 跟随服务端 .env 的 RERANK_ENABLED（默认行为）
                      True  = 强制启用
                      False = 强制关闭
                      （评测脚本 metrics_toolkit/rag_eval.py 用它做开关对比）

    Returns:
        {
            "answer": str,                  # LLM 生成的回答（含 [1] [2] 引用标记）
            "citations": [                  # 引用列表（前端渲染用）
                {doc_id, chunk_index, page, source, text, score, similarity, rerank_score},
                ...
            ],
            "has_answer": bool,             # 是否真的回答了（False = "未在文档中找到相关内容"）
            "sources": [str],                # 来源文件列表（去重，按文件名排序）
            "doc_breakdown": [               # M4: 每个文档的贡献统计（用于 UI 分组展示）
                {doc_id, source, count, top_similarity},
                ...
            ],
        }

    M5 行为：
    - 若 rerank 可用：先取 max(top_k, rerank_top_k) 候选 → rerank → 保留 top_k
    - 否则：直接取 top_k 候选（每个 citation.rerank_score = None）
    """
    # rerank 开关：请求级 use_reranker 优先，否则跟随服务端 .env 的 RERANK_ENABLED
    rerank_on = settings.rerank_enabled if use_reranker is None else bool(use_reranker)

    # 1) 检索：先取更大候选池（为 rerank 留余量）
    if rerank_on:
        initial_k = max(top_k, settings.rerank_top_k)
    else:
        initial_k = top_k
    candidates = similarity_search(
        query, k=initial_k, doc_id=doc_id, doc_ids=doc_ids
    )

    # 没检索到任何 chunk（向量库为空或所有过滤的文档都没匹配）
    if not candidates:
        return {
            "answer": "未在文档中找到相关内容（向量库为空或未匹配）。",
            "citations": [],
            "has_answer": False,
            "sources": [],
            "doc_breakdown": [],
        }

    # 2) M5: Re-ranking（本次不启用 / 模型不可用时返回前 top_k + rerank_score=None）
    chunks = rerank(query, candidates, top_n=top_k, enabled=rerank_on)

    # 3) 拼 prompt
    context = _format_context(chunks)
    user_msg = f"问题：{query}"
    messages = [
        SystemMessage(content=SYSTEM_PROMPT.format(context=context)),
        HumanMessage(content=user_msg),
    ]

    # 4) 调 LLM
    llm = get_llm()
    resp = llm.invoke(messages)
    answer = resp.content if isinstance(resp.content, str) else str(resp.content)

    # 5) 解析回答里的 [n] 引用标记
    has_answer = "未在文档中找到相关内容" not in answer

    # 6) 来源去重（按文件名）
    sources = sorted({c.get("source", "未知") for c in chunks})

    # 7) M4: 文档贡献聚合（用于 UI 分组）
    doc_breakdown = _build_doc_breakdown(chunks)

    return {
        "answer": answer,
        "citations": chunks,  # 已经是 rerank 后的 Top-N（rerank_score 可能为 None）
        "has_answer": has_answer,
        "sources": sources,
        "doc_breakdown": doc_breakdown,
    }