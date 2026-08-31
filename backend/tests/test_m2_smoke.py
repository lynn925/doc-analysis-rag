"""M2 smoke test：验证 API 接口基本流程。

兼容两种 Embedding 配置：
1. EMBEDDING_PROVIDER=openai 且没配 key → indexed=false（兜底逻辑）
2. EMBEDDING_PROVIDER=huggingface 或配了 key → indexed=true（真实入库）

运行：
    cd backend
    .venv/bin/python tests/test_m2_smoke.py

预期输出：A/B/C 三行都 OK，最后 "All smoke tests passed!"
"""
import sys
from pathlib import Path

# 把 backend 加到 sys.path（tests/ 是子目录）
BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

from fastapi.testclient import TestClient
from app.main import create_app
from app.core.config import settings


# 准备一个最小可用的 MD 文件（不写入磁盘，用内存字节）
SAMPLE_MD = b"""# M2 Smoke Test

This is a tiny document used to verify the M2 upload + chunk + chroma flow.
The quick brown fox jumps over the lazy dog.
"""


def run() -> None:
    """跑全套 smoke test。"""
    client = TestClient(create_app())

    # === A. 健康检查 ===
    r = client.get("/api/health")
    assert r.status_code == 200, f"health failed: {r.text}"
    print("A. /api/health ............................. OK")

    # === B. 上传 ===
    r = client.post(
        "/api/upload",
        files={"file": ("smoke.md", SAMPLE_MD, "text/markdown")},
    )
    assert r.status_code == 200, f"upload failed: {r.text}"
    data = r.json()
    assert data["chunk_count"] >= 1, f"no chunks: {data}"
    # indexed 状态取决于 EMBEDDING_PROVIDER 和 key 配置，两种都算通过
    provider = settings.embedding_provider.lower()
    has_openai_key = bool(settings.openai_api_key)
    if provider == "huggingface" or has_openai_key:
        # 应该真的入库成功
        assert data["indexed"] is True, f"expected indexed=true ({provider=}, has_key={has_openai_key}): {data}"
        assert data["vector_count"] == data["chunk_count"]
        print(f"B. /api/upload ({provider} → indexed=true, {data['vector_count']} vectors)  OK")
    else:
        # openai 模式但没 key → 兜底生效
        assert data["indexed"] is False, f"expected indexed=false: {data}"
        assert "credentials" in data.get("indexing_error", "").lower()
        print("B. /api/upload (no API key → indexed=false)  OK")
    doc_id = data["doc_id"]

    # === C. 删除 ===
    r = client.delete(f"/api/documents/{doc_id}")
    assert r.status_code == 200, f"delete failed: {r.text}"
    body = r.json()
    assert body.get("deleted") == doc_id
    # 删除时如果有向量，应该返回 vectors_removed
    if data.get("indexed"):
        assert body.get("vectors_removed") == data["chunk_count"], f"vectors not removed: {body}"
    print("C. DELETE /api/documents/{id} ............... OK")

    print("\nAll smoke tests passed!")


if __name__ == "__main__":
    run()
