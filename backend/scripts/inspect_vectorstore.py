# -*- coding: utf-8 -*-
"""
向量库体检 / 重建。

为什么需要它：
    评测跑出来有个规律 —— 单切片文档 100% 命中，多切片文档 0% 命中。
    最可能的原因是 Chroma 里残留着**旧文档的向量**（doc_id 变了但向量没删）：
      · 单切片文档的 chunk 文本 = 整个文件，切分参数怎么变都一样 → 旧向量文本也对得上 → 命中
      · 多切片文档的切分边界随 CHUNK_SIZE 变 → 旧向量文本和新 chunks.json 对不上 → 匹配失败
    删文档（DELETE /api/documents/{id}）本该连带删向量，但一旦失败/漏删就会留下孤儿向量。

用法：
    # 1) 先体检（只读，不改任何东西）
    cd backend && .venv/bin/python scripts/inspect_vectorstore.py

    # 2) 确认有问题后重建（会清空集合并按 chunks.json 重新写入全部文档）
    cd backend && .venv/bin/python scripts/inspect_vectorstore.py --rebuild

    # 3) 重建完再体检一次
    cd backend && .venv/bin/python scripts/inspect_vectorstore.py
"""
from __future__ import annotations

import sys
from collections import Counter
from pathlib import Path

# 必须以 backend/ 为工作目录运行：CHROMA_PERSIST_DIR 是相对路径（./data/chroma）
BACKEND = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(BACKEND))

import os  # noqa: E402

os.chdir(BACKEND)

from app.core.config import settings  # noqa: E402
from app.services import storage, vectorstore  # noqa: E402


def inspect() -> dict:
    """返回 Chroma 里的实际向量分布 + 与元数据的差异。"""
    vs = vectorstore._get_vectorstore()  # noqa: SLF001
    data = vs.get(include=["metadatas"])

    by_source = Counter()
    by_doc = Counter()
    for m in data.get("metadatas") or []:
        by_source[m.get("source", "?")] += 1
        by_doc[m.get("doc_id", "?")] += 1

    docs = storage.list_documents()
    expected = {d["doc_id"]: d for d in docs}

    print("=" * 70)
    print(f"Chroma 集合：{settings.chroma_collection}")
    print(f"持久化目录：{settings.chroma_persist_dir}")
    print(f"Chroma 实际向量数：{len(data.get('ids') or [])}")
    print(f"documents.json 里的文档数：{len(docs)}")
    print("=" * 70)

    print("\n【按文件名统计】Chroma 实际 vs 元数据声明")
    all_sources = sorted(set(by_source) | {d["name"] for d in docs})
    for name in all_sources:
        doc_id = next((d["doc_id"] for d in docs if d["name"] == name), None)
        want = next((d["chunk_count"] for d in docs if d["name"] == name), None)
        got = by_source.get(name, 0)
        flag = "" if want is None or got == want else "   ←❌ 不一致"
        print(f"  {name}: 实际 {got} / 声明 {want}{flag}")

    print("\n【按 doc_id 统计】")
    for doc_id, n in by_doc.items():
        known = doc_id in expected
        name = expected[doc_id]["name"] if known else "❓ 未知（孤儿向量）"
        print(f"  {doc_id}  {n:>3} 条   {name}")
    for doc_id, d in expected.items():
        if doc_id not in by_doc:
            print(f"  {doc_id}    0 条   {d['name']}  ←❌ 根本没进向量库")

    orphans = [doc_id for doc_id in by_doc if doc_id not in expected]
    mismatch = [
        d["name"] for d in docs
        if by_doc.get(d["doc_id"], 0) != d["chunk_count"]
    ]
    missing = [d["name"] for d in docs if by_doc.get(d["doc_id"], 0) == 0]

    print("\n" + "=" * 70)
    print(f"孤儿向量（Chroma 有、元数据没有）：{len(orphans)} 个")
    print(f"数量不一致的文档：{mismatch or '无'}")
    print(f"完全没进向量库的文档：{missing or '无'}")

    if orphans or mismatch or missing:
        print("\n❌ 向量库和元数据对不上 —— 这就是评测大量未命中的原因")
        print("   修复：加 --rebuild 重建（会清空集合后按 chunks.json 重写全部文档）")
    else:
        print("\n✅ 向量库和元数据一致")
    print("=" * 70)

    return {"orphans": orphans, "mismatch": mismatch, "missing": missing}


def rebuild() -> None:
    """清空集合，按 documents.json + chunks.json 重新写入全部文档。"""
    vs = vectorstore._get_vectorstore()  # noqa: SLF001
    docs = storage.list_documents()

    # 按 id 删，而不是 delete(where={})——空 where 在不同 Chroma 版本里
    # 可能静默无效，导致重建变成「追加」，出现重复向量。
    old_ids = vs.get(include=[]).get("ids", [])
    if old_ids:
        print(f"清空集合 {settings.chroma_collection}（{len(old_ids)} 个旧向量）…")
        vs.delete(ids=list(old_ids))
    else:
        print(f"集合 {settings.chroma_collection} 本来就是空的")

    for d in docs:
        chunks = storage.load_chunks(d["doc_id"])
        if not chunks:
            print(f"  ⚠️  {d['name']}: chunks.json 不存在，跳过")
            continue
        n = vectorstore.upsert_document(
            doc_id=d["doc_id"], source_name=d["name"], chunks=chunks
        )
        mark = "✅" if n == d["chunk_count"] else "⚠️"
        print(f"  {mark} {d['name']}: 写入 {n} 个向量（声明 {d['chunk_count']}）")

    print("\n重建完成，下面是重建后的体检结果：")


if __name__ == "__main__":
    if "--rebuild" in sys.argv:
        rebuild()
    inspect()
