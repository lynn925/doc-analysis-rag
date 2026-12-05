"""M8 真实检索联调测试（POST /api/search，打真向量库）。

和 test_m8_search.py 的区别：那个用 mock 打桩，验证契约；
这个打真实的 Chroma 向量库 + 真实的 embedding 模型，验证端到端能跑通。

前置条件：
1. backend/data/chroma/ 里有已索引的向量（先上传过文档）
2. bge-small-zh-v1.5 模型已缓存（首次会下载 ~100MB）

必须先停掉 8010 服务再跑本脚本；或直接用 curl 打运行中的服务。
本脚本用 TestClient 在本进程内再开一份 Chroma 客户端，和运行中的服务进程
同时访问同一个 sqlite 库可能撞写锁，检索接口会返回 503 —— 这不是项目坏了，
是两个进程抢同一份向量库。

如果只是想验证运行中的服务，别跑这个脚本，直接 curl：
    curl -s -X POST http://localhost:8010/api/search \
      -H "Content-Type: application/json" \
      -d '{"query":"金额类字段","top_k":3}'

另外，向量库为空时脚本会给出明确提示（"先上传文档再跑这个测试"），不是 503。

运行：
    cd backend
    .venv/bin/python tests/test_m8_search_live.py
"""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))


def run() -> None:
    from fastapi.testclient import TestClient

    from app.main import create_app

    client = TestClient(create_app())

    # === 1. 真实检索：查一个文档里肯定有的内容 ===
    # prd-rules.md 里有「金额类 → DECIMAL(16,2)」这条规则
    r = client.post(
        "/api/search",
        json={"query": "金额类字段 数据类型", "top_k": 3},
    )

    if r.status_code != 200:
        print(f"检索失败：{r.status_code} {r.text}")
        print("（向量库为空？先上传一个文档再跑这个测试）")
        sys.exit(1)

    body = r.json()
    assert "results" in body, body
    assert "count" in body, body
    assert "sources" in body, body

    if body["count"] == 0:
        print("向量库里没有可召回的内容 —— 先上传文档再跑这个测试")
        sys.exit(1)

    print(f"1. 真实检索 OK：count={body['count']}, sources={body['sources']}")

    # 每条 result 的字段必须完整（agent 侧 rag.py 依赖这些字段）
    for item in body["results"]:
        for key in ("doc_id", "chunk_index", "page", "source", "text", "similarity"):
            assert key in item, f"results 缺字段 {key}: {item}"
        assert isinstance(item["text"], str) and item["text"], item
        assert isinstance(item["similarity"], (int, float)), item
    print("2. results 字段结构 OK")

    # === 2. top_k 生效 ===
    r = client.post("/api/search", json={"query": "金额类字段", "top_k": 1})
    body = r.json()
    assert body["count"] <= 1, body
    print(f"3. top_k=1 生效：count={body['count']}")

    # === 3. doc_id 过滤（用第一条结果的 doc_id）===
    doc_id = body["results"][0]["doc_id"]
    r = client.post(
        "/api/search",
        json={"query": "金额类字段", "top_k": 3, "doc_id": doc_id},
    )
    assert r.status_code == 200, r.text
    filtered = r.json()
    assert all(item["doc_id"] == doc_id for item in filtered["results"]), filtered
    print(f"4. doc_id 过滤 OK（doc_id={doc_id[:8]}...）")

    # === 4. 不存在的 doc_id → 空结果，不报错 ===
    r = client.post(
        "/api/search",
        json={"query": "金额类字段", "doc_id": "00000000-0000-0000-0000-000000000000"},
    )
    assert r.status_code == 200, r.text
    assert r.json()["count"] == 0, r.json()
    print("5. 不存在的 doc_id → 空结果 OK")

    print("\nAll M8 live search tests passed!")


if __name__ == "__main__":
    run()
