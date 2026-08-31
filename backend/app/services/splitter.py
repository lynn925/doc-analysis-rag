"""文本切分服务。

使用 LangChain 的 RecursiveCharacterTextSplitter：
- 优先按段落（\n\n）切分 → 句子（\n）→ 词（空格） → 字符
- 保留 overlap，保证相邻块共享部分上下文（避免一句话被腰斩后失去语境）

为什么「递归」+ 「带 overlap」？
- 段落粒度太粗时自动退到句子级
- overlap 让每个 chunk 都能"看到"前一块末尾的内容，对 LLM 问答尤其重要
"""
from __future__ import annotations

from typing import Iterable

from langchain_text_splitters import RecursiveCharacterTextSplitter

from app.core.config import settings


def build_splitter() -> RecursiveCharacterTextSplitter:
    """构造切分器（每次新建实例，避免内部状态污染）。

    切分优先级分隔符列表（langchain 默认）：
        ["\n\n", "\n", "。", "！", "？", ".", "!", "?", " ", ""]
    中文文档也能在「。」处优雅断开。
    """
    return RecursiveCharacterTextSplitter(
        chunk_size=settings.chunk_size,           # 每块最大字符数（来自 .env）
        chunk_overlap=settings.chunk_overlap,     # 相邻块重叠字符数
        length_function=len,                      # 按字符数计算（英文/中文统一）
        is_separator_regex=False,                 # 分隔符按字面量处理（更快、更可预测）
    )


def split_pages(pages: Iterable[dict]) -> list[dict]:
    """把「按页的文本列表」切分为带元数据的 chunks。

    Args:
        pages: 形如 [{"page": 1, "text": "..."}, ...]

    Returns:
        [{"index": 0, "text": "...", "metadata": {"page": 1}}, ...]
        index 是全局递增序号；metadata 中保留 page（后续 M2 写入向量库时作为 metadata field）。
    """
    splitter = build_splitter()
    chunks: list[dict] = []
    global_index = 0
    for page in pages:
        text = page.get("text", "")
        if not text.strip():
            continue  # 跳过空页
        page_no = page.get("page", 0)
        # create_documents 接受 [{"page_content": str, "metadata": dict}, ...]
        # 我们手动构造，避免引入 Document 依赖
        for piece in splitter.split_text(text):
            chunks.append(
                {
                    "index": global_index,
                    "text": piece,
                    "metadata": {"page": page_no},
                }
            )
            global_index += 1
    return chunks