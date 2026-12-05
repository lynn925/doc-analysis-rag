"""应用配置（M0 阶段只读取通用项，后续里程碑逐步扩展）。"""
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    # 显式指定 .env 路径（绝对路径），不依赖进程 cwd
    # __file__ = .../backend/app/core/config.py
    # 需要向上 3 级才能到 backend/：config.py → core → app → backend
    model_config = SettingsConfigDict(
        env_file=str(Path(__file__).resolve().parent.parent.parent / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_env: str = "dev"
    app_host: str = "0.0.0.0"
    #: 8010 而不是 8000 —— 8000 被 agent-tool-assistant 的后端占了
    app_port: int = 8010
    cors_origins: str = "http://localhost:5173"

    # ---- HuggingFace 镜像（国内环境必须）----
    # 默认 huggingface.co 在国内访问不通；HF_ENDPOINT 设为 hf-mirror.com
    # 启动时通过 _setup_hf_env() 写入 os.environ
    hf_endpoint: str | None = "https://hf-mirror.com"

    # ---- M2+ 预留 ----
    openai_api_key: str | None = None
    openai_base_url: str | None = None
    # Embedding 提供方：openai（API 调用）| huggingface（本地 sentence-transformers）
    embedding_provider: str = "huggingface"
    # 对应 provider 的模型名：
    # - openai：text-embedding-3-small / text-embedding-3-large / text-embedding-ada-002
    # - huggingface：BAAI/bge-small-zh-v1.5（中文）/ BAAI/bge-large-en-v1.5（英文）
    embedding_model: str = "BAAI/bge-small-zh-v1.5"
    chat_model: str = "MiniMax-M3"
    chroma_persist_dir: str = "./data/chroma"
    chroma_collection: str = "docs"

    # ---- M1 ----
    # 文本切分参数（与 LangChain RecursiveCharacterTextSplitter 一致）
    chunk_size: int = 800          # 每个分块的最大字符数
    chunk_overlap: int = 120       # 相邻分块的重叠字符数（保证上下文不丢）
    # 上传与持久化目录
    data_dir: str = "./data"               # 运行时数据根目录
    upload_dir_name: str = "uploads"       # 原始文件存放子目录
    meta_dir_name: str = "meta"            # 元数据存放子目录
    # 上传限制
    max_upload_bytes: int = 20 * 1024 * 1024  # 单文件最大 20MB
    allowed_extensions: str = ".pdf,.md,.markdown"  # 允许的扩展名（逗号分隔）

    # ---- M5 Re-ranking ----
    # 检索后用 cross-encoder 对候选重排，挑出真正贴题的 Top-N
    # 默认关闭：模型下载慢（~1GB），打开后才生效
    rerank_enabled: bool = False
    rerank_model: str = "BAAI/bge-reranker-base"
    # 检索阶段先取 Top-K_initial（20），rerank 后保留 Top-N（5）喂给 LLM
    rerank_top_k: int = 20
    rerank_keep_top_n: int = 5


settings = Settings()


def _setup_hf_env() -> None:
    """把 HF_ENDPOINT 等环境变量写入 os.environ（在 Settings 创建后调用）。

    huggingface_hub / sentence-transformers 会读 os.environ["HF_ENDPOINT"] 来切换下载源。
    如果 .env 里设了 hf_endpoint，这里同步到系统环境变量。
    """
    import os

    if settings.hf_endpoint:
        os.environ["HF_ENDPOINT"] = settings.hf_endpoint


_setup_hf_env()