"""LLM 服务（M3）。

封装 OpenAI 兼容的 Chat 模型客户端。

设计要点：
- 使用 langchain_openai.ChatOpenAI（兼容 OpenAI HTTP 协议）
- 通过 .env 的 OPENAI_BASE_URL 切换不同 provider（OpenAI / MiniMax / 千问 / DeepSeek）
- 懒加载 + 单例：第一次调用时才创建 HTTP 连接
- temperature=0：让答案稳定可复现（不"自由发挥"）
"""
from functools import lru_cache

from langchain_openai import ChatOpenAI

from app.core.config import settings


def _build_llm() -> ChatOpenAI:
    """构造 ChatOpenAI 实例。

    Returns:
        ChatOpenAI 客户端实例
    """
    api_key = settings.openai_api_key or ""
    kwargs: dict = {
        "model": settings.chat_model,
        "api_key": api_key,
        "temperature": 0,  # 让回答更确定，便于评估
        "max_retries": 2,  # 网络错误自动重试 2 次
    }
    # MiniMax / 千问 / DeepSeek 都需要自定义 base_url
    if settings.openai_base_url:
        kwargs["base_url"] = settings.openai_base_url
    return ChatOpenAI(**kwargs)


@lru_cache(maxsize=1)
def get_llm() -> ChatOpenAI:
    """获取全局单例的 LLM 客户端。"""
    return _build_llm()