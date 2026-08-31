"""CORS 配置。"""
from fastapi.middleware.cors import CORSMiddleware

from app.core.config import settings


def setup_cors(app):
    origins = [o.strip() for o in settings.cors_origins.split(",") if o.strip()]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=origins or ["http://localhost:5173"],
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )