"""存储层：负责「原始文件 + 元数据」持久化（M1）。

目录结构：
    backend/data/
    ├── uploads/                # 用户上传的原始文件（按 doc_id 命名）
    │   └── <doc_id>.<ext>
    └── meta/
        └── documents.json      # 所有文档的元数据列表（数组形式）

为什么用 JSON 而不是 SQLite？
- M1 阶段文档数量小（通常 < 100 个），JSON 完全够用
- 后续 M2 起向量化后真正"工作"的是 Chroma，元数据只承担"展示用"的角色
- 减少依赖、便于调试（直接 cat 就能看）
"""
from __future__ import annotations  # 让本文件中所有类型注解按字符串延迟求值，支持 | 语法

import json
import re
import threading
import uuid
from datetime import datetime
from pathlib import Path
from typing import Any

from app.core.config import settings

# 线程锁：单进程内并发上传同一文件时保证元数据写入原子性
_lock = threading.Lock()

# 文件名清洗：去除非 ASCII / 路径分隔符，限制长度，防止文件名注入
_SAFE_NAME_RE = re.compile(r"[^\w.\-]+", re.UNICODE)


def _project_root() -> Path:
    """获取 backend/ 目录（config.py 在 app/core/ 下，需向上两层解析 data_dir）。

    settings.data_dir 默认为 "./data"，是相对于 backend/ 的路径。
    本函数返回 backend/ 的绝对路径，以便拼接出绝对的数据目录。
    """
    # app/services/storage.py -> app/services/ -> app/ -> backend/
    return Path(__file__).resolve().parents[2]


def upload_dir() -> Path:
    """上传文件目录的绝对路径（自动创建）。"""
    p = _project_root() / settings.data_dir / settings.upload_dir_name
    p.mkdir(parents=True, exist_ok=True)
    return p


def meta_dir() -> Path:
    """元数据目录的绝对路径（自动创建）。"""
    p = _project_root() / settings.data_dir / settings.meta_dir_name
    p.mkdir(parents=True, exist_ok=True)
    return p


def meta_file() -> Path:
    """元数据 JSON 文件路径。"""
    return meta_dir() / "documents.json"


def _read_meta() -> list[dict[str, Any]]:
    """读取元数据列表；不存在则返回空列表。

    使用异常吞咽保证：首次运行时不会因文件缺失而崩溃。
    """
    path = meta_file()
    if not path.exists():
        return []
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except json.JSONDecodeError:
        # 文件损坏时降级为空列表，避免阻塞后续上传；理想情况应配合日志告警（M7 完善）
        return []


def _write_meta(items: list[dict[str, Any]]) -> None:
    """原子写入元数据：先写临时文件再 rename，避免半写状态。"""
    path = meta_file()
    tmp = path.with_suffix(path.suffix + ".tmp")
    tmp.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")
    tmp.replace(path)  # 同分区下 rename 是原子操作


def allowed_exts() -> set[str]:
    """从配置解析允许的扩展名集合（统一小写）。"""
    return {e.strip().lower() for e in settings.allowed_extensions.split(",") if e.strip()}


def safe_filename(name: str) -> str:
    """清洗上传文件名：去掉路径分隔符、特殊字符、过长部分。

    仅用于「存储文件名」（不是给用户展示的原始名）。
    原始名保留在元数据里，前端展示时使用。
    """
    # 取 basename（去掉路径部分）
    base = Path(name).name
    # 替换非安全字符为下划线
    cleaned = _SAFE_NAME_RE.sub("_", base).strip("._")
    if not cleaned:
        cleaned = "file"
    # 截断到 80 字符以内，保留扩展名
    if len(cleaned) > 80:
        stem = cleaned[:80]
        ext = Path(cleaned).suffix
        cleaned = stem + ext if ext else stem
    return cleaned


def new_doc_id() -> str:
    """生成文档唯一 ID（UUID4）。"""
    return str(uuid.uuid4())


def now_iso() -> str:
    """当前时间的 ISO8601 字符串（UTC，统一格式便于比较）。"""
    return datetime.utcnow().isoformat(timespec="seconds") + "Z"


def save_uploaded_file(doc_id: str, original_name: str, content: bytes) -> Path:
    """把上传的文件二进制落地到 uploads 目录。

    Args:
        doc_id: 文档唯一 ID（用于命名）。
        original_name: 原始文件名（仅用于推断扩展名）。
        content: 文件二进制。

    Returns:
        落地后的绝对路径。
    """
    ext = Path(original_name).suffix.lower()  # 保留扩展名（含点号，如 .pdf）
    # 文件名 = doc_id + 原始扩展名，保证唯一性
    target = upload_dir() / f"{doc_id}{ext}"
    target.write_bytes(content)
    return target


def add_document(meta: dict[str, Any]) -> None:
    """向 documents.json 追加一条文档元数据（线程安全）。

    期望字段：doc_id, name, ext, size, uploaded_at, chunk_count, chunks_path
    """
    with _lock:
        items = _read_meta()
        items.append(meta)
        _write_meta(items)


def list_documents() -> list[dict[str, Any]]:
    """列出所有文档元数据（按上传时间倒序）。"""
    items = _read_meta()
    return sorted(items, key=lambda x: x.get("uploaded_at", ""), reverse=True)


def get_document(doc_id: str) -> dict[str, Any] | None:
    """按 ID 查找单条元数据；找不到返回 None。"""
    for item in _read_meta():
        if item.get("doc_id") == doc_id:
            return item
    return None


def save_chunks(doc_id: str, chunks: list[dict[str, Any]]) -> Path:
    """把切分后的 chunks 落地为独立 JSON 文件，便于后续 M2 直接读取入库。

    命名：<doc_id>.chunks.json
    文件结构：{"doc_id": ..., "chunks": [{"index": 0, "text": "...", "metadata": {...}}, ...]}
    """
    path = meta_dir() / f"{doc_id}.chunks.json"
    payload = {"doc_id": doc_id, "chunks": chunks}
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def load_chunks(doc_id: str) -> list[dict[str, Any]] | None:
    """读取指定文档的 chunks；不存在返回 None。"""
    path = meta_dir() / f"{doc_id}.chunks.json"
    if not path.exists():
        return None
    try:
        return json.loads(path.read_text(encoding="utf-8")).get("chunks", [])
    except json.JSONDecodeError:
        return None