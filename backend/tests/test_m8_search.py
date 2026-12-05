"""M8 纯检索接口测试（POST /api/search）。

给 agent-tool-assistant 的 `search_docs` 工具用。

测试矩阵：
A. 请求体校验：query 为空 → 422
B. 正常检索：返回 results / count / sources，字段结构符合契约
C. doc_id / doc_ids 透传给检索层
D. use_reranker 开关：请求级覆盖服务端配置
E. 检索层抛错 → 标准错误结构 {code, message, detail}
F. 空向量库 → 返回空 results（不报错）

不需要真的 embedding 模型 —— 用 mock 打桩 similarity_search / rerank。
跑真实检索的验证在 test_m8_search_live.py（需要 bge 模型 + 已有向量库）。

运行：
    cd backend
    .venv/bin/python tests/test_m8_search.py
"""
import sys
from pathlib import Path
from unittest.mock import patch

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))


def run() -> None:
    from fastapi.testclient import TestClient

    from app.api import search as search_module
    from app.core.errors import ErrCode
    from app.main import create_app

    client = TestClient(create_app())

    # === A. 请求体校验 ===
    r = client.post("/api/search", json={"query": ""})
    assert r.status_code == 422, f"空 query 应为 422: {r.status_code} {r.text}"
    print("A. 空 query → 422 OK")

    # 缺 query 字段也是 422
    r = client.post("/api/search", json={})
    assert r.status_code == 422, f"缺 query 应为 422: {r.status_code} {r.text}"
    print("A2. 缺 query → 422 OK")

    # top_k 越界 → 422（Pydantic 层拦）
    r = client.post("/api/search", json={"query": "x", "top_k": 999})
    assert r.status_code == 422, f"top_k=999 应为 422: {r.status_code} {r.text}"
    print("A3. top_k 越界 → 422 OK")

    # === B. 正常检索 ===
    fake_chunks = [
        {
            "doc_id": "doc-1",
            "chunk_index": 2,
            "page": 1,
            "source": "prd-rules.md",
            "text": "金额字段使用 Decimal 类型",
            "score": 0.92,
            "similarity": 0.5743,
            "rerank_score": None,
        },
        {
            "doc_id": "doc-2",
            "chunk_index": 0,
            "page": 3,
            "source": "spec.md",
            "text": "金额字段长度为 18",
            "score": 1.1,
            "similarity": 0.3948,
            "rerank_score": None,
        },
    ]

    captured: dict = {}

    def fake_search(query, k=5, doc_id=None, doc_ids=None):
        captured.update({"query": query, "k": k, "doc_id": doc_id, "doc_ids": doc_ids})
        return list(fake_chunks)

    with patch.object(search_module, "similarity_search", side_effect=fake_search):
        r = client.post("/api/search", json={"query": "金额字段", "top_k": 3})

    assert r.status_code == 200, f"应为 200: {r.status_code} {r.text}"
    body = r.json()
    assert body["count"] == 2, body
    assert body["sources"] == ["prd-rules.md", "spec.md"], body
    item = body["results"][0]
    # 契约要求的字段都要在
    for key in ("doc_id", "chunk_index", "page", "source", "text", "score", "similarity"):
        assert key in item, f"results[0] 缺字段 {key}: {item}"
    assert item["text"] == "金额字段使用 Decimal 类型"
    assert captured["query"] == "金额字段"
    print("B. 正常检索 → results/count/sources 结构 OK")

    # === C. doc_id / doc_ids 透传 ===
    with patch.object(search_module, "similarity_search", side_effect=fake_search):
        client.post("/api/search", json={"query": "x", "doc_id": "doc-1"})
    assert captured["doc_id"] == "doc-1", captured
    assert captured["doc_ids"] is None, captured

    with patch.object(search_module, "similarity_search", side_effect=fake_search):
        client.post("/api/search", json={"query": "x", "doc_ids": ["a", "b"]})
    assert captured["doc_ids"] == ["a", "b"], captured
    print("C. doc_id / doc_ids 透传 OK")

    # === D. use_reranker 开关 ===
    # D1: 显式 False → 检索层直接拿 top_k（不放大候选池）
    with patch.object(search_module, "similarity_search", side_effect=fake_search):
        client.post("/api/search", json={"query": "x", "top_k": 2, "use_reranker": False})
    assert captured["k"] == 2, captured
    print("D1. use_reranker=False → 候选池不放大 OK")

    # D2: 显式 True → 取 max(top_k, rerank_top_k) 作为候选池
    with patch.object(search_module, "similarity_search", side_effect=fake_search):
        client.post("/api/search", json={"query": "x", "top_k": 2, "use_reranker": True})
    from app.core.config import settings as _settings

    assert captured["k"] == max(2, _settings.rerank_top_k), captured
    print(f"D2. use_reranker=True → 候选池={captured['k']} OK")

    # === E. 检索层抛错 → 标准错误结构 ===
    def fake_boom(*args, **kwargs):
        raise RuntimeError("embedding model load failed")

    with patch.object(search_module, "similarity_search", side_effect=fake_boom):
        r = client.post("/api/search", json={"query": "x"})

    assert r.status_code == 503, f"应为 503: {r.status_code} {r.text}"
    body = r.json()
    assert body["code"] == ErrCode.EMBEDDING_FAILED, body
    assert "message" in body, body
    print(f"E. 检索失败 → {r.status_code} {{code: {body['code']}}} OK")

    # === F. 空向量库 → 空结果，不报错 ===
    with patch.object(search_module, "similarity_search", return_value=[]):
        r = client.post("/api/search", json={"query": "x"})

    assert r.status_code == 200, f"应为 200: {r.status_code} {r.text}"
    body = r.json()
    assert body["results"] == [], body
    assert body["count"] == 0, body
    assert body["sources"] == [], body
    print("F. 空向量库 → 空 results OK")

    print("\nAll M8 /api/search tests passed!")


if __name__ == "__main__":
    run()
