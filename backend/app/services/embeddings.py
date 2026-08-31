"""Embedding 服务（M2 + 本地模型支持）。

根据 settings.embedding_provider 自动选择：
- "openai"：使用 langchain_openai.OpenAIEmbeddings（兼容 OpenAI 协议）
- "huggingface"：使用 sentence-transformers 本地模型（无需 API key）

设计要点：
- 懒加载 + 单例：第一次调用时才下载/加载模型（huggingface 首次需 ~100MB 下载）
- 切换 provider 只需改 .env 的 EMBEDDING_PROVIDER，无需改代码
- 兼容 LangChain Embeddings 接口（embed_documents / embed_query）

HuggingFace 模型选择建议：
- BAAI/bge-small-zh-v1.5  ← 默认（中文，512维，~100MB）
- BAAI/bge-large-zh-v1.5  ← 中文高质量版（1024维，~1.2GB）
- BAAI/bge-small-en-v1.5   ← 英文（384维）
- sentence-transformers/all-MiniLM-L6-v2  ← 多语言轻量（384维，~80MB）
"""
from functools import lru_cache

from langchain_core.embeddings import Embeddings

from app.core.config import settings


def _build_embeddings() -> Embeddings:
    """根据 embedding_provider 配置构造对应的 Embeddings 实例。

    Returns:
        实现 LangChain Embeddings 协议的对象
    """
    provider = settings.embedding_provider.lower().strip()

    if provider == "openai":
        # OpenAI 兼容协议（OpenAI / 千问 / DeepSeek 等）
        from langchain_openai import OpenAIEmbeddings

        api_key = settings.openai_api_key or ""
        kwargs: dict = {
            "model": settings.embedding_model,
            "api_key": api_key,
            "chunk_size": 64,
        }
        if settings.openai_base_url:
            kwargs["base_url"] = settings.openai_base_url
        return OpenAIEmbeddings(**kwargs)

    if provider == "huggingface":
        # 本地 sentence-transformers（无需 API key）
        # 首次调用会下载模型到 ~/.cache/huggingface/
        # 用 langchain-huggingface（langchain_community 的新版替代，0.2.2 后官方推荐）
        from langchain_huggingface import HuggingFaceEmbeddings

        return HuggingFaceEmbeddings(
            model_name=settings.embedding_model,
            model_kwargs={"device": "cpu"},  # CPU 跑；M5 可加 cuda 加速
            encode_kwargs={"normalize_embeddings": True},  # L2 归一化，余弦相似度 = 内积
        )

    raise ValueError(
        f"Unknown EMBEDDING_PROVIDER: {settings.embedding_provider!r}. "
        f"Expected 'openai' or 'huggingface'."
    )


# lru_cache 让同一个进程内只构造一次 Embeddings 客户端
# （HuggingFace 模型加载约 1-3 秒，复用很重要）
@lru_cache(maxsize=1)
def get_embeddings() -> Embeddings:
    """获取全局单例的 Embeddings 客户端。"""
    return _build_embeddings()
