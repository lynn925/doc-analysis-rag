"""健康检查接口。"""
from fastapi import APIRouter

router = APIRouter(tags=["health"])


@router.get("/health")
async def health() -> dict:
    return {"status": "ok", "service": "doc-analysis-rag", "stage": "M0-scaffold"}