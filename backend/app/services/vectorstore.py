"""Chroma 向量库封装（M2）。

封装 langchain_chroma.Chroma，提供三个核心操作：
- upsert_document：把某个文档的所有 chunks 写入向量库（按 doc_id 分组）
- delete_document：按 doc_id 删除该文档的全部向量
- similarity_search：检索 Top-K 个最相似的 chunks（带分数）

Chroma 的 metadata 约定：
- doc_id：所属文档的 UUID（用于删除联动）
- chunk_index：该 chunk 在原文档中的位置（0-based）
- page：chunk 在原 PDF 中的页码（MD 固定为 1）
- source：原始文件名（展示用）

为什么按 doc_id 而不是按 chunk_id 单独存？
- 删除一个文档需要清掉它的所有向量，where 过滤 doc_id 是最自然的方式
- 避免主键冲突（不同文档可以有相同索引）
"""
from pathlib import Path

from langchain_chroma import Chroma
from langchain_core.documents import Document

from app.core.config import settings
from app.services.embeddings import get_embeddings


# 模块级单例：进程内只构造一次 Chroma 实例（PersistentClient 内部有连接池）
_vectorstore: Chroma | None = None


def _get_vectorstore() -> Chroma:
    """获取全局单例的 Chroma 实例。

    懒加载：第一次访问时才创建。
    persist_directory 自动创建（parents=True, exist_ok=True）。
    """
    global _vectorstore
    if _vectorstore is None:
        # 确保目录存在（Chroma 不会自动创建父目录）
        Path(settings.chroma_persist_dir).mkdir(parents=True, exist_ok=True)
        _vectorstore = Chroma(
            collection_name=settings.chroma_collection,
            embedding_function=get_embeddings(),
            persist_directory=settings.chroma_persist_dir,
        )
    return _vectorstore


def upsert_document(
    doc_id: str,
    source_name: str,
    chunks: list[dict],
) -> int:
    """把一个文档的全部 chunks 写入向量库。

    Args:
        doc_id: 文档 UUID
        source_name: 原始文件名（用于 metadata）
        chunks: M1 产生的 chunks 列表，每项含 index/text/metadata

    Returns:
        实际写入的向量数量
    """
    vs = _get_vectorstore()
    # 转成 langchain Document 列表，每个 Document 对应一个向量
    docs = [
        Document(
            page_content=c["text"],
            metadata={
                "doc_id": doc_id,
                "chunk_index": c["index"],
                "page": c["metadata"].get("page", 1),
                "source": source_name,
            },
        )
        for c in chunks
    ]
    # Chroma 的 add_documents 会自动调 embedding_function 向量化
    vs.add_documents(docs)
    print(f"存入向量库 {len(docs)} 个向量")
    return len(docs)


def delete_document(doc_id: str) -> int:
    """按 doc_id 删除该文档的全部向量。

    Returns:
        实际删除的向量数量（Chroma 不直接返回，从 .get() 前后差估算）
    """
    vs = _get_vectorstore()
    # 先查一下删除前的数量（用于返回 + 日志）
    before = vs.get(where={"doc_id": doc_id}, include=[])
    before_count = len(before.get("ids", []))
    # 按 doc_id 过滤删除
    vs.delete(where={"doc_id": doc_id})
    return before_count


def similarity_search(
    query: str,
    k: int = 5,
    doc_id: str | None = None,
    doc_ids: list[str] | None = None,
) -> list[dict]:
    """向量相似度检索。

    Args:
        query: 用户问题（会被 embedding 模型向量化）
        k: 返回 Top-K
        doc_id: 可选，限定只检索某个文档（单选过滤；M6 对比功能用）
        doc_ids: 可选，限定检索一组文档（M4 跨文档问答用）
                 优先级高于 doc_id（两者都给时以 doc_ids 为准）

    Returns:
        [{doc_id, chunk_index, page, source, text, score, similarity}, ...]
        - score: Chroma L2 距离（越小越相似，0 表示完全相同）
        - similarity: 余弦相似度（越大越相似，1 表示完全相同；归一化向量下与 L2 等价）
    """
    vs = _get_vectorstore()
    # 构造 where 过滤：doc_ids 优先于 doc_id
    where: dict | None = None
    if doc_ids:
        # Chroma 的 where 支持 $in 操作符
        where = {"doc_id": {"$in": list(doc_ids)}}
    elif doc_id:
        where = {"doc_id": doc_id}

    # similarity_search_with_score 返回 (Document, score) 元组列表
    results = vs.similarity_search_with_score(query, k=k, filter=where)

    out = []
    for doc, score in results:
        score_f = float(score)
        out.append(
            {
                "doc_id": doc.metadata.get("doc_id", ""),
                "chunk_index": doc.metadata.get("chunk_index", -1),
                "page": doc.metadata.get("page", 1),
                "source": doc.metadata.get("source", ""),
                "text": doc.page_content,
                "score": score_f,  # Chroma 默认 L2 距离（越小越相似）
                # 归一化向量下 L2 距离 ↔ 余弦相似度 数学等价：
                #   cos(Q, D) = 1 - L2² / 2
                # 范围 [-1, 1]，越大越相似，1 表示完全相同
                "similarity": max(-1.0, min(1.0, 1.0 - score_f ** 2 / 2.0)),
            }
        )
    return out


def count_vectors() -> int:
    """返回向量库中所有 chunk 的数量（用于诊断/UI 状态展示）。"""
    vs = _get_vectorstore()
    data = vs.get(include=[])
    return len(data.get("ids", []))
