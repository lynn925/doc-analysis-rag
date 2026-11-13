"""M5 Re-ranking 服务：用 BGE-Reranker（cross-encoder）对向量检索的候选重排。

为什么需要 Re-ranking？
- 向量检索（bi-encoder）速度快，但只看了"段落 vs 问题的浅层语义相似度"
- Re-ranker（cross-encoder）会看"问题 + 段落"的精确关系，准确率高但慢
- 折中方案：检索 Top-K_initial（20） → rerank → 留 Top-N（5）喂给 LLM

模型选择：
- BAAI/bge-reranker-base：本地推理，无 API key，首次启动会从 HF 拉取（~1GB）
- HF_ENDPOINT 已通过 _setup_hf_env() 配置好镜像源

降级策略：
- RERANK_ENABLED=false → 完全跳过该模块（默认行为）
- 模型加载失败 → 静默降级为关闭（warn 一条 log），不影响主流程
"""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from app.core.config import settings

if TYPE_CHECKING:
    from sentence_transformers import CrossEncoder

logger = logging.getLogger(__name__)

# 模块级单例：cross-encoder 模型（首次使用时加载）
_reranker: "CrossEncoder | None" = None
_load_failed: bool = False  # 标记加载失败，避免反复尝试


def _get_reranker() -> "CrossEncoder | None":
    """懒加载 + 单例的 cross-encoder 模型。

    加载失败返回 None（不抛异常），调用方据此降级。
    """
    global _reranker, _load_failed
    if _reranker is not None:
        return _reranker
    if _load_failed:
        return None  # 上次加载失败过，不再尝试
    try:
        # 确保 HF_ENDPOINT 已写入 os.environ（huggingface_hub 读这个切镜像源）
        # _setup_hf_env() 在 config.py 顶层已调用，但子进程 / 测试中可能未生效
        if settings.hf_endpoint:
            import os
            os.environ.setdefault("HF_ENDPOINT", settings.hf_endpoint)

        # 延迟导入：避免没启用 rerank 时也加载 torch / sentence-transformers
        from sentence_transformers import CrossEncoder

        logger.info("加载 rerank 模型: %s", settings.rerank_model)
        _reranker = CrossEncoder(settings.rerank_model)
        logger.info("rerank 模型加载完成")
        return _reranker
    except Exception as exc:  # noqa: BLE001
        _load_failed = True
        logger.warning(
            "rerank 模型加载失败（%s），已降级为关闭状态: %s",
            settings.rerank_model,
            exc,
        )
        return None


def is_model_ready() -> bool:
    """只判断 cross-encoder 模型能不能加载（**不看** RERANK_ENABLED 开关）。

    与 is_rerank_available() 的区别：
    - is_rerank_available()：开关 + 模型都通过才算可用
    - is_model_ready()：只看模型能不能加载

    为什么需要它：请求级开关 use_reranker=true 要能在服务端 .env 里
    RERANK_ENABLED=false 时按请求临时打开 rerank，此时不能被全局开关挡住。

    注意：本函数会触发模型加载（首次约 1GB 下载），所以只在确定要 rerank 时才调用。
    """
    return _get_reranker() is not None


def is_rerank_available() -> bool:
    """检查 rerank 是否可用（开关 + 模型加载都通过）。"""
    if not settings.rerank_enabled:
        return False
    return is_model_ready()


def rerank(
    query: str,
    chunks: list[dict],
    top_n: int,
    enabled: bool | None = None,
) -> list[dict]:
    """对候选 chunks 重排，返回 top_n 个最相关的（M5 核心函数）。

    Args:
        query: 用户问题
        chunks: 向量检索返回的候选列表（每个含 doc_id/text/source/...）
        top_n: 重排后保留的数量
        enabled: 本次调用是否启用 rerank。
            None  = 跟随服务端配置 settings.rerank_enabled（默认行为）
            True  = 强制启用（评测脚本做 rerank 开关对比时用）
            False = 强制关闭

    Returns:
        重排后的 chunks 列表（按 rerank score 从高到低排序）；
        每个 chunk 多了一个 "rerank_score" 字段（cross-encoder 的原始 logit）

    设计要点：
    - 输入 < top_n：直接全部返回（rerank 没意义）
    - 模型加载失败 → 降级返回前 top_n 个原 chunks，不加 rerank_score
    - 失败标记：rerank_score 为 None 表示"未 rerank"
    """
    # 本次是否启用：请求级开关优先于服务端全局开关
    use = settings.rerank_enabled if enabled is None else bool(enabled)

    # 短路 1：本次明确不启用 → 直接返回前 N，且**不碰模型**（避免无谓的 1GB 下载）
    if not use:
        head = chunks[:top_n]
        for c in head:
            c["rerank_score"] = None
        return head

    # 短路 1b：启用但模型加载失败 → 降级返回前 top_n 个原 chunks
    if not is_model_ready():
        head = chunks[:top_n]
        for c in head:
            c["rerank_score"] = None
        return head

    # 短路 2：候选数 < top_n → 无需 rerank
    if len(chunks) <= top_n:
        for c in chunks:
            c["rerank_score"] = None
        return list(chunks)

    reranker = _get_reranker()
    assert reranker is not None  # is_model_ready 已经保证

    # 构造 (query, chunk_text) 对，cross-encoder 一次性打分所有候选
    pairs = [(query, c.get("text", "")) for c in chunks]
    try:
        scores = reranker.predict(pairs, show_progress_bar=False)
    except Exception as exc:  # noqa: BLE001
        logger.warning("rerank.predict 失败，降级返回前 %d 个候选: %s", top_n, exc)
        head = chunks[:top_n]
        for c in head:
            c["rerank_score"] = None
        return head

    # 把分数绑回 chunks，按分数降序排列
    scored = list(zip(chunks, scores))
    scored.sort(key=lambda x: float(x[1]), reverse=True)

    out: list[dict] = []
    for chunk, score in scored[:top_n]:
        # 复制一份避免污染 vectorstore 返回的原 dict
        c = dict(chunk)
        c["rerank_score"] = float(score)
        out.append(c)
    return out