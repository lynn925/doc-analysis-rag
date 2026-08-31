"""M7 smoke test：验证统一错误处理。

测试矩阵：
A. AppException → {code, message, detail} 响应结构
B. ErrCode 常量 + AppException.to_dict()
C. classify_llm_error() 分类：
   - 含 "401" / "auth" / "api key" → LLM_AUTH (401)
   - 含 "429" / "rate" → LLM_RATE_LIMIT (429)
   - 含 "timeout" → LLM_TIMEOUT (504)
   - 含 "503" / "connection" → LLM_UNAVAILABLE (503)
   - 兜底 → LLM_UNAVAILABLE
D. classify_embedding_error() 分类（含 "credentials" → LLM_AUTH）
E. HTTPException 旧路径仍能工作（向后兼容）
F. POST /api/chat 错误路径：mock LLM 抛错，看是否正确分类

不需要 embedding 模型，跳过会很快。

运行：
    cd backend
    .venv/bin/python tests/test_m7_errors.py
"""
import sys
from pathlib import Path

BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))


def run() -> None:
    from app.core.errors import (
        AppException,
        ErrCode,
        classify_embedding_error,
        classify_llm_error,
    )
    from fastapi.testclient import TestClient
    from app.main import create_app

    # === A. AppException → {code, message, detail} ===
    exc = AppException(
        code=ErrCode.LLM_AUTH,
        message="API key 失效",
        status_code=401,
        detail={"provider": "openai"},
    )
    body = exc.to_dict()
    assert body == {
        "code": "llm_auth_failed",
        "message": "API key 失效",
        "detail": {"provider": "openai"},
    }, body
    print("A. AppException.to_dict() 结构 OK")

    # === B. ErrCode 常量 ===
    assert ErrCode.LLM_AUTH == "llm_auth_failed"
    assert ErrCode.UPLOAD_EMPTY == "upload_empty"
    assert ErrCode.EMBEDDING_FAILED == "embedding_failed"
    print("B. ErrCode 常量值 OK")

    # === C. classify_llm_error 分类 ===
    # C1: 401 / auth / api key
    e = classify_llm_error(Exception("401 unauthorized: invalid api key"))
    assert e.code == ErrCode.LLM_AUTH and e.status_code == 401, e.to_dict()
    print("   - C1: '401' + 'api key' → LLM_AUTH(401) OK")

    # C2: 429 / rate
    e = classify_llm_error(Exception("429 too many requests, rate limit exceeded"))
    assert e.code == ErrCode.LLM_RATE_LIMIT and e.status_code == 429, e.to_dict()
    print("   - C2: '429' + 'rate' → LLM_RATE_LIMIT(429) OK")

    # C3: timeout
    e = classify_llm_error(Exception("Request timed out"))
    assert e.code == ErrCode.LLM_TIMEOUT and e.status_code == 504, e.to_dict()
    print("   - C3: 'timed out' → LLM_TIMEOUT(504) OK")

    # C4: 503 / unavailable
    e = classify_llm_error(Exception("503 service unavailable"))
    assert e.code == ErrCode.LLM_UNAVAILABLE and e.status_code == 503, e.to_dict()
    print("   - C4: '503' + 'unavailable' → LLM_UNAVAILABLE(503) OK")

    # C5: 兜底（任何未识别的错误）
    e = classify_llm_error(Exception("Some weird error"))
    assert e.code == ErrCode.LLM_UNAVAILABLE, e.to_dict()
    print("   - C5: 兜底 → LLM_UNAVAILABLE OK")

    # === D. classify_embedding_error 分类 ===
    e = classify_embedding_error(Exception("Missing credentials"))
    assert e.code == ErrCode.LLM_AUTH and e.status_code == 401, e.to_dict()
    print("D. 'credentials' → LLM_AUTH(401) OK")

    e = classify_embedding_error(Exception("Connection refused"))
    assert e.code == ErrCode.EMBEDDING_FAILED and e.status_code == 503, e.to_dict()
    print("   - 其他 → EMBEDDING_FAILED(503) OK")

    # === E. HTTPException 旧路径仍兼容 ===
    client = TestClient(create_app())
    # E1: 不存在的文档 → 404 (走的是 HTTPException 老格式)
    r = client.get("/api/documents/nonexistent-uuid-xxx")
    assert r.status_code == 404, f"应为 404: {r.status_code} {r.text}"
    body = r.json()
    # 老格式有 detail 没 code
    assert "detail" in body or "code" in body
    print(f"E. 404 老格式响应 OK（body={list(body.keys())}）")

    # E2: 上传不支持的扩展名 → 走 AppException 新格式
    r = client.post(
        "/api/upload",
        files={"file": ("bad.txt", b"hello", "text/plain")},
    )
    assert r.status_code == 400, f"应为 400: {r.status_code} {r.text}"
    body = r.json()
    assert body.get("code") == ErrCode.UPLOAD_TYPE, body
    assert "message" in body
    print(f"E2. AppException 新格式 OK（code={body['code']}, message='{body['message'][:40]}...'）")

    # === F. /api/chat 错误路径：mock LLM 抛错 ===
    from app.services import qa_service
    from unittest.mock import patch

    # F1: LLM auth 错误 → 401 + llm_auth_failed
    def fake_raise_auth(*args, **kwargs):
        raise Exception("401 invalid api key")

    # 准备至少一个文档（避免 candidates=空直接短路返回）
    r = client.post(
        "/api/upload",
        files={"file": ("err.md", b"# Test\n\nSome text here.", "text/markdown")},
    )
    assert r.status_code == 200

    with patch.object(qa_service, "answer_question", side_effect=fake_raise_auth):
        r = client.post("/api/chat", json={"query": "test", "top_k": 3})
    assert r.status_code == 401, f"应为 401: {r.status_code} {r.text}"
    body = r.json()
    assert body["code"] == ErrCode.LLM_AUTH, body
    print("F1. chat 401 → {code: llm_auth_failed, message: ...} OK")

    # F2: LLM rate limit → 429
    def fake_raise_rate(*args, **kwargs):
        raise Exception("429 rate limit exceeded")

    with patch.object(qa_service, "answer_question", side_effect=fake_raise_rate):
        r = client.post("/api/chat", json={"query": "test", "top_k": 3})
    assert r.status_code == 429
    assert r.json()["code"] == ErrCode.LLM_RATE_LIMIT
    print("F2. chat 429 → {code: llm_rate_limited, ...} OK")

    print("\nAll M7 error handling smoke tests passed!")


if __name__ == "__main__":
    run()