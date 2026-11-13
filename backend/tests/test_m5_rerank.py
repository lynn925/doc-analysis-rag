"""M5 smoke test：验证 Re-ranking 开关 / 降级 / 排序行为。

测试矩阵：
A. RERANK_ENABLED=false（显式关闭）→ is_rerank_available()=False，rerank() 返回原顺序
B. RERANK_ENABLED=true + 模型加载失败 → is_rerank_available()=False（降级）
C. RERANK_ENABLED=true + 模型可用 → rerank() 按分数排序（高分在前）
   C1: candidates 数量 < top_n → 直接返回 + rerank_score=None
   C2: candidates 数量 >= top_n → rerank 后保留前 top_n，且 rerank_score 非空

C 用例需要下载 ~1GB 的 BGE-Reranker 模型，首次运行会比较慢。
本测试**不调用 LLM**（避免外部依赖 + token 成本）。

运行：
    cd backend
    .venv/bin/python tests/test_m5_rerank.py
"""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))


def run() -> None:
    from app.core.config import settings
    from app.services import rerank

    # === A. RERANK_ENABLED=false ===
    # 显式设为 false 来测（不能依赖 .env 的默认值——开发环境 .env 里常是 true）
    # 即使 _reranker 没加载，is_rerank_available() 也应该返回 False（不尝试加载）
    saved_enabled = settings.rerank_enabled
    try:
        settings.rerank_enabled = False
        assert rerank.is_rerank_available() is False, "关闭时不应可用"
        print("A. RERANK_ENABLED=false → is_rerank_available()=False OK")

        # 关闭状态下 rerank() 返回前 top_n 个原顺序
        fake_chunks = [
            {"doc_id": "a", "chunk_index": i, "text": f"chunk {i}",
             "source": "x.md", "page": 1, "score": 0.1, "similarity": 0.9 - i * 0.1}
            for i in range(10)
        ]
        out = rerank.rerank("test query", fake_chunks, top_n=3)
        assert len(out) == 3
        assert [c["chunk_index"] for c in out] == [0, 1, 2]  # 原顺序
        for c in out:
            assert c["rerank_score"] is None, f"rerank_score 应为 None: {c}"
        print("   - rerank() 返回前 N + rerank_score=None OK")
    finally:
        settings.rerank_enabled = saved_enabled

    # === B. 强制开启但用假模型名（加载必然失败）→ 降级 ===
    saved_enabled = settings.rerank_enabled
    saved_model = settings.rerank_model
    try:
        settings.rerank_enabled = True
        settings.rerank_model = "nonexistent-model-for-test-zzz"
        # 重置模块级状态
        rerank._reranker = None
        rerank._load_failed = False

        assert rerank.is_rerank_available() is False, "假模型应加载失败→不可用"
        out = rerank.rerank("q", fake_chunks, top_n=3)
        for c in out:
            assert c["rerank_score"] is None
        print("B. 加载失败 → 降级关闭，rerank_score=None OK")

        # 二次调用应直接复用 _load_failed 标记，不再重试加载
        assert rerank._load_failed is True
        out2 = rerank.rerank("q", fake_chunks, top_n=3)
        assert len(out2) == 3
        print("   - _load_failed 标记复用，避免反复尝试 OK")
    finally:
        settings.rerank_enabled = saved_enabled
        settings.rerank_model = saved_model
        rerank._reranker = None
        rerank._load_failed = False

    # === C. 开启 + 模型可用 ===
    # 默认 settings.rerank_model = "BAAI/bge-reranker-base"
    # 这一步会下载模型（~1GB），慢但只下 1 次
    print("\nC. 加载真实 BGE-Reranker 模型...")
    saved_enabled = settings.rerank_enabled
    try:
        settings.rerank_enabled = True
        rerank._reranker = None
        rerank._load_failed = False

        assert rerank.is_rerank_available() is True, "真实模型应可用"
        print("   - is_rerank_available()=True OK")

        # C1: candidates < top_n → 直接返回 + rerank_score=None
        small = [
            {"doc_id": "a", "chunk_index": i, "text": f"text {i}",
             "source": "x.md", "page": 1, "score": 0.1, "similarity": 0.5}
            for i in range(2)
        ]
        out = rerank.rerank("q", small, top_n=5)
        assert len(out) == 2
        for c in out:
            assert c["rerank_score"] is None, "<top_n 应跳过 rerank"
        print("   - C1: candidates<top_n 跳过 rerank OK")

        # C2: candidates >= top_n → rerank 后保留前 top_n
        big = [
            {"doc_id": "a", "chunk_index": i, "text": text,
             "source": "x.md", "page": 1, "score": 0.1, "similarity": 0.5}
            for i, text in enumerate([
                "机器学习是人工智能的分支",  # 0: 强相关
                "今天天气真好适合出门散步",  # 1: 无关
                "监督学习通过标注数据训练模型",  # 2: 强相关
                "披萨起源于意大利那不勒斯",  # 3: 无关
                "深度学习使用多层神经网络",  # 4: 强相关
                "咖啡的味道很苦需要加糖",  # 5: 无关
            ])
        ]
        out = rerank.rerank("什么是监督学习？", big, top_n=3)
        assert len(out) == 3
        for c in out:
            assert c["rerank_score"] is not None, "rerank_score 应有值"
            assert isinstance(c["rerank_score"], float)
        # 验证 0/2/4（机器学习相关）至少 2 个在结果里
        kept_idx = sorted(c["chunk_index"] for c in out)
        ml_related = {0, 2, 4}
        overlap = len(set(kept_idx) & ml_related)
        assert overlap >= 2, (
            f"rerank 应优先保留机器学习相关 chunks，实际保留: {kept_idx}"
        )
        print(f"   - C2: rerank 后保留 {kept_idx}（含 {overlap}/3 个机器学习相关）OK")
        print(f"     rerank scores: {[(c['chunk_index'], c['rerank_score']) for c in out]}")

        # 验证排序：rerank_score 必须降序
        scores = [c["rerank_score"] for c in out]
        assert scores == sorted(scores, reverse=True), f"未按 rerank 分数降序: {scores}"
        print("   - C3: rerank_score 降序排列 OK")

        # === D. 集成：answer_question() 在 rerank 启用时返回 rerank_score ===
        from app.services.qa_service import answer_question
        from app.services.vectorstore import similarity_search

        # 先看候选池有多少（rerank 只有在 candidates >= top_n 时才真的打分）
        pool = similarity_search("什么是机器学习", k=20)
        if not pool:
            print("D. answer_question() 无候选（向量库为空），跳过")
        else:
            # top_k 取 1（确保 candidates > top_k → 真的走 rerank）
            result = answer_question(query="什么是机器学习", top_k=1)
            assert len(result["citations"]) == 1, f"应保留 1 个: {result}"
            c = result["citations"][0]
            assert c.get("rerank_score") is not None, (
                f"candidates({len(pool)}) > top_k(1) 时 rerank_score 应有值: {c}"
            )
            print(
                f"D. answer_question() 集成 rerank OK "
                f"(candidates={len(pool)} → top_k=1, rerank_score={c['rerank_score']:.4f})"
            )
    finally:
        settings.rerank_enabled = saved_enabled
        rerank._reranker = None
        rerank._load_failed = False

    print("\nAll M5 rerank smoke tests passed!")


if __name__ == "__main__":
    run()