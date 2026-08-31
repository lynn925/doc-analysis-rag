"""上传接口（POST /api/upload）。

接收 multipart/form-data 文件 → 保存到磁盘 → 解析 → 切分 → 落地 chunks 与元数据 → 写入向量库。

接口契约：
    POST /api/upload
    Content-Type: multipart/form-data
    Body: file=@/path/to/file.{pdf|md|markdown}

    成功（200）：
    {
        "doc_id": "uuid",
        "name": "原始文件名.pdf",
        "ext": ".pdf",
        "size": 123456,
        "page_count": 10,
        "chunk_count": 47,
        "uploaded_at": "2026-08-14T10:00:00Z",
        "storage_path": ".../data/uploads/<uuid>.pdf",
        "indexed": true,            # M2 起：是否成功写入向量库
        "vector_count": 47          # M2 起：实际写入的向量数
    }

    失败（M7 起走标准错误结构 {code, message, detail}）：
    - upload_empty / upload_too_large / upload_type_unsupported
    - upload_parse_failed / upload_no_text / upload_no_chunks
    - embedding_failed（向量化失败）
"""
from __future__ import annotations

from pathlib import Path

from fastapi import APIRouter, File, HTTPException, UploadFile, status

from app.core.config import settings
from app.core.errors import AppException, ErrCode, classify_embedding_error
from app.services import md_parser, pdf_parser, splitter, storage, vectorstore

router = APIRouter(tags=["upload"])


@router.post("/upload", status_code=status.HTTP_200_OK)
async def upload_file(file: UploadFile = File(...)) -> dict:
    """处理一个上传文件：保存 → 解析 → 切分 → 落元数据 → 写入向量库。

    错误码约定（M7 统一为 AppException）：
    - 400 bad_request 系列：upload_empty / upload_too_large / upload_type_unsupported
    - 400 upload_parse_failed / upload_no_text / upload_no_chunks
    - 503 embedding_failed：向量化失败（已存在降级，仍返回 200 + indexed=false）
    """
    # 1) 基础校验
    if not file.filename:
        raise AppException(
            code=ErrCode.UPLOAD_EMPTY,
            message="Missing filename",
            status_code=400,
        )

    original_name = file.filename
    ext = Path(original_name).suffix.lower()
    if ext not in storage.allowed_exts():
        raise AppException(
            code=ErrCode.UPLOAD_TYPE,
            message=f"Unsupported file type: {ext}. Allowed: {sorted(storage.allowed_exts())}",
            status_code=400,
        )

    # 2) 读取文件二进制（同时校验大小）
    content = await file.read()
    if not content:
        raise AppException(
            code=ErrCode.UPLOAD_EMPTY,
            message="Empty file",
            status_code=400,
        )
    if len(content) > settings.max_upload_bytes:
        size_mb = len(content) / (1024 * 1024)
        limit_mb = settings.max_upload_bytes / (1024 * 1024)
        raise AppException(
            code=ErrCode.UPLOAD_TOO_LARGE,
            message=f"File too large: {size_mb:.1f}MB > {limit_mb:.1f}MB",
            status_code=400,
        )

    # 3) 落地原始文件 + 生成 doc_id
    doc_id = storage.new_doc_id()
    stored_path = storage.save_uploaded_file(doc_id, original_name, content)

    # 4) 解析文本
    try:
        if ext in {".pdf"}:
            pages = pdf_parser.parse_pdf(stored_path)
        elif ext in {".md", ".markdown"}:
            pages = md_parser.parse_markdown(stored_path)
        else:
            # 理论上已被前面的扩展名校验拦截，这里是兜底
            raise AppException(
                code=ErrCode.UPLOAD_TYPE,
                message=f"Unsupported file type: {ext}",
                status_code=400,
            )
    except FileNotFoundError as exc:
        raise AppException(
            code=ErrCode.INTERNAL,
            message=str(exc),
            status_code=500,
        ) from exc
    except ValueError as exc:
        # 解析失败（如 PDF 损坏、MD 为空）→ 清理已上传文件，返回 400
        stored_path.unlink(missing_ok=True)
        raise AppException(
            code=ErrCode.UPLOAD_PARSE_FAILED,
            message=f"Parse failed: {exc}",
            status_code=400,
        ) from exc

    if not pages or not any(p.get("text", "").strip() for p in pages):
        # 解析结果全空（如扫描版 PDF 无 OCR）→ 拒绝并清理
        stored_path.unlink(missing_ok=True)
        raise AppException(
            code=ErrCode.UPLOAD_NO_TEXT,
            message="No extractable text found (PDF may be scanned/image-only)",
            status_code=400,
        )

    # 5) 切分
    chunks = splitter.split_pages(pages)
    if not chunks:
        stored_path.unlink(missing_ok=True)
        raise AppException(
            code=ErrCode.UPLOAD_NO_CHUNKS,
            message="Text produced no chunks (file too short?)",
            status_code=400,
        )

    # 6) 落地 chunks JSON + 追加元数据
    chunks_path = storage.save_chunks(doc_id, chunks)
    page_count = len(pages)
    chunk_count = len(chunks)

    meta = {
        "doc_id": doc_id,
        "name": original_name,
        "ext": ext,
        "size": len(content),
        "page_count": page_count,
        "chunk_count": chunk_count,
        "uploaded_at": storage.now_iso(),
        "storage_path": str(stored_path),
        "chunks_path": str(chunks_path),
    }
    storage.add_document(meta)

    # 7) M2：写入向量库
    # 如果未配 OPENAI_API_KEY，向量化会失败 → 把"未索引"信息返回给前端，但不阻塞上传
    indexed = False
    vector_count = 0
    indexing_error: str | None = None
    indexing_code: str | None = None
    try:
        vector_count = vectorstore.upsert_document(
            doc_id=doc_id,
            source_name=original_name,
            chunks=chunks,
        )
        indexed = True
    except Exception as exc:  # noqa: BLE001 - 任何 embedding API 错误都吞掉并返回状态
        # M7: 分类异常但**仍降级返回 200**（文件已上传成功，只是向量化失败）
        # 把 code 也带回去，前端可针对性提示
        classified = classify_embedding_error(exc)
        indexing_error = classified.message
        indexing_code = classified.code
        # 注意：此处不删除已落盘的元数据，方便用户后续手动重试
        # M7 会加"重新索引"按钮

    result = dict(meta)
    result["indexed"] = indexed
    result["vector_count"] = vector_count
    if indexing_error:
        result["indexing_error"] = indexing_error
        result["indexing_code"] = indexing_code
    return result


@router.get("/documents")
async def list_documents() -> dict:
    """列出所有已上传文档的元数据（按上传时间倒序）。

    返回结构：
        {
          "items": [
            {"doc_id": "...", "name": "...", "page_count": 10, "chunk_count": 47, ...},
            ...
          ],
          "total": 3
        }
    """
    items = storage.list_documents()
    return {"items": items, "total": len(items)}


@router.get("/documents/{doc_id}")
async def get_document(doc_id: str) -> dict:
    """获取单个文档的元数据 + chunks 预览。

    返回结构：
        {
          "meta": {...},
          "chunks": [{"index": 0, "text": "...", "metadata": {"page": 1}}, ...]
        }

    chunks 完整返回，前端做"预览"用；chunks 已写入向量库（M2 起）。
    """
    meta = storage.get_document(doc_id)
    if meta is None:
        raise HTTPException(status_code=404, detail=f"Document not found: {doc_id}")
    chunks = storage.load_chunks(doc_id) or []
    return {"meta": meta, "chunks": chunks}


@router.delete("/documents/{doc_id}", status_code=status.HTTP_200_OK)
async def delete_document(doc_id: str) -> dict:
    """删除一个文档：移除原始文件 + chunks 文件 + 元数据条目 + Chroma 向量。

    用于前端"删除文档"按钮。
    """
    meta = storage.get_document(doc_id)
    if meta is None:
        raise HTTPException(status_code=404, detail=f"Document not found: {doc_id}")

    # 删除原始文件
    if meta.get("storage_path"):
        Path(meta["storage_path"]).unlink(missing_ok=True)
    # 删除 chunks 文件
    if meta.get("chunks_path"):
        Path(meta["chunks_path"]).unlink(missing_ok=True)
    # 从元数据中移除
    with storage._lock:  # noqa: SLF001 - 同模块内复用锁
        items = storage._read_meta()  # noqa: SLF001
        items = [it for it in items if it.get("doc_id") != doc_id]
        storage._write_meta(items)  # noqa: SLF001

    # M2：清理 Chroma 向量库中的该文档向量
    # 与上面文件删除解耦：即使 Chroma 删失败（如未配置），磁盘文件也已清理
    vectors_removed = 0
    chroma_error: str | None = None
    try:
        vectors_removed = vectorstore.delete_document(doc_id)
    except Exception as exc:  # noqa: BLE001
        chroma_error = str(exc)

    result: dict = {"deleted": doc_id}
    if vectors_removed:
        result["vectors_removed"] = vectors_removed
    if chroma_error:
        result["chroma_error"] = chroma_error
    return result
