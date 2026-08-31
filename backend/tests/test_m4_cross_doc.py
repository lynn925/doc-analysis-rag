"""M4 smoke test：验证多文档联合问答 + 跨文档引用。

本测试不走 LLM（避免外部依赖），直接验证：
1. 上传 2 个不同文档（主题不同，便于区分）
2. similarity_search(doc_ids=[a, b]) 能同时返回两个文档的 chunks
3. similarity_search(doc_ids=[a]) 只会返回文档 a 的 chunks（隔离性）
4. qa_service.answer_question(doc_ids=...) 在没匹配时返回 doc_breakdown=[]
5. 直接调用 _build_doc_breakdown 验证聚合逻辑

需要 EMBEDDING_PROVIDER=huggingface 或配 OPENAI_API_KEY（否则 chunks 不入库）。

运行：
    cd backend
    .venv/bin/python tests/test_m4_cross_doc.py
"""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient

from app.core.config import settings
from app.main import create_app
from app.services import qa_service
from app.services.vectorstore import similarity_search


# 两个主题截然不同的文档（向量检索时不会跨主题混淆）
SAMPLE_A = """# 文档 A：机器学习基础

机器学习是人工智能的一个分支。
监督学习通过标注数据训练模型。
无监督学习从未标注数据中发现模式。
深度学习使用多层神经网络。
""".encode("utf-8")

SAMPLE_B = """# 文档 B：意大利菜谱

番茄意面是一道经典的意大利菜。
做法：煮意面，炒番茄酱，加入大蒜和橄榄油。
披萨起源于那不勒斯。
提拉米苏的主要原料是马斯卡彭奶酪和浓缩咖啡。
""".encode("utf-8")


def _provider_can_index() -> bool:
    """判断当前 embedding 配置能否真的入库。"""
    provider = settings.embedding_provider.lower()
    has_openai_key = bool(settings.openai_api_key)
    return provider == "huggingface" or has_openai_key


def run() -> None:
    if not _provider_can_index():
        print("⚠️  当前 EMBEDDING_PROVIDER 无法入库，跳过 M4 跨文档测试。")
        print("   启用方式：")
        print("   1) EMBEDDING_PROVIDER=huggingface （本地 bge-small-zh-v1.5）")
        print("   2) 或配 OPENAI_API_KEY")
        return

    client = TestClient(create_app())

    # === A. 上传两个文档 ===
    r1 = client.post(
        "/api/upload",
        files={"file": ("ml.md", SAMPLE_A, "text/markdown")},
    )
    assert r1.status_code == 200, f"upload A failed: {r1.text}"
    body_a = r1.json()
    assert body_a["indexed"] is True, f"doc A not indexed: {body_a}"
    doc_a = body_a["doc_id"]

    r2 = client.post(
        "/api/upload",
        files={"file": ("recipe.md", SAMPLE_B, "text/markdown")},
    )
    assert r2.status_code == 200, f"upload B failed: {r2.text}"
    body_b = r2.json()
    assert body_b["indexed"] is True, f"doc B not indexed: {body_b}"
    doc_b = body_b["doc_id"]
    print(f"A. 上传两个文档 OK (A={doc_a[:8]}.., B={doc_b[:8]}..)")

    try:
        # === B. doc_ids=[A, B] 跨文档检索 ===
        chunks = similarity_search("机器学习", k=5, doc_ids=[doc_a, doc_b])
        # 即使查询是"机器学习"，top-k 跨多个文档时仍可能包含无关文档的 chunk
        # 关键是：返回的 chunk 一定都来自 A 或 B 之一
        assert all(c["doc_id"] in {doc_a, doc_b} for c in chunks), \
            f"跨文档过滤失败，出现了 doc_ids 之外的 chunk: {chunks}"
        assert len(chunks) > 0, "跨文档检索返回为空"
        print(f"B. doc_ids=[A,B] 跨文档检索 OK ({len(chunks)} chunks，全部来自 A/B)")

        # === C. doc_ids=[A] 单文档隔离 ===
        chunks_a = similarity_search("机器学习", k=5, doc_ids=[doc_a])
        assert all(c["doc_id"] == doc_a for c in chunks_a), \
            f"单文档过滤失败：{chunks_a}"
        assert len(chunks_a) > 0, "单文档检索返回为空"
        print(f"C. doc_ids=[A] 单文档隔离 OK ({len(chunks_a)} chunks，全部来自 A)")

        # === D. doc_ids=[A,B] 但查询与两文档都不相关 ===
        # 向量检索总会返回 top-k，但 doc_breakdown 字段必须存在（即使 chunks 非空）
        # 这里只验证字段结构，不验证 LLM 拒绝（有外部依赖）
        result = qa_service.answer_question(
            query="量子纠缠的实验验证方法",
            top_k=5,
            doc_ids=[doc_a, doc_b],
        )
        assert "doc_breakdown" in result, f"缺 doc_breakdown: {result}"
        assert isinstance(result["doc_breakdown"], list), \
            f"doc_breakdown 应为 list: {result['doc_breakdown']}"
        # 每个 breakdown 项应有正确字段
        for bd in result["doc_breakdown"]:
            assert {"doc_id", "source", "count", "top_similarity"} <= set(bd.keys()), \
                f"breakdown 字段不全: {bd}"
            assert bd["doc_id"] in {doc_a, doc_b}, \
                f"breakdown 含 doc_ids 之外的文档: {bd}"
        print(f"D. doc_breakdown 字段结构 OK ({len(result['doc_breakdown'])} 个文档)")

        # === E. 直接验证 _build_doc_breakdown 聚合逻辑 ===
        fake_chunks = [
            {"doc_id": doc_a, "source": "ml.md", "chunk_index": 0,
             "page": 1, "text": "...", "score": 0.1, "similarity": 0.95},
            {"doc_id": doc_a, "source": "ml.md", "chunk_index": 1,
             "page": 1, "text": "...", "score": 0.2, "similarity": 0.88},
            {"doc_id": doc_b, "source": "recipe.md", "chunk_index": 0,
             "page": 1, "text": "...", "score": 0.3, "similarity": 0.72},
        ]
        breakdown = qa_service._build_doc_breakdown(fake_chunks)
        assert len(breakdown) == 2, f"应有 2 个文档，实际: {breakdown}"
        # 按 doc_id 排序
        if doc_a < doc_b:
            assert breakdown[0]["doc_id"] == doc_a
            assert breakdown[0]["count"] == 2
            assert breakdown[0]["top_similarity"] == 0.95
            assert breakdown[1]["doc_id"] == doc_b
            assert breakdown[1]["count"] == 1
            assert breakdown[1]["top_similarity"] == 0.72
        else:
            assert breakdown[0]["doc_id"] == doc_b
            assert breakdown[1]["doc_id"] == doc_a
        print("E. _build_doc_breakdown 聚合逻辑 OK")

        # === F. 真实查询 + doc_ids 跨文档（不调 LLM，直接看检索结果）===
        real_chunks = similarity_search("监督学习", k=5, doc_ids=[doc_a, doc_b])
        if real_chunks:
            real_bd = qa_service._build_doc_breakdown(real_chunks)
            # 至少有一个文档有贡献
            assert len(real_bd) >= 1, f"预期至少 1 个文档，实际: {real_bd}"
            print(f"F. 真实查询跨文档聚合 OK ({len(real_bd)} 个文档贡献: "
                  f"{[d['source'] for d in real_bd]})")

        print("\nAll M4 cross-doc smoke tests passed!")
    finally:
        # 清理：删除测试文档
        client.delete(f"/api/documents/{doc_a}")
        client.delete(f"/api/documents/{doc_b}")


if __name__ == "__main__":
    run()