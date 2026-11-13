# -*- coding: utf-8 -*-
"""
检索诊断：看后端实际召回了什么切片，和 chunks.json 里存的对不对得上。

背景：评测跑出来有个很怪的规律 —— 单切片文档 100% 命中，多切片文档 0% 命中。
    这不像检索质量问题，更像那批文档的向量没进 Chroma、或者召回的文本和
    chunks.json 里存的不一样。这个脚本就是用来把这两种可能区分开的。

用法：
    backend/.venv/bin/python metrics_toolkit/diagnose_retrieval.py
    backend/.venv/bin/python metrics_toolkit/diagnose_retrieval.py --question "金额类字段推荐用什么数据类型？"
    backend/.venv/bin/python metrics_toolkit/diagnose_retrieval.py --doc prd-rules.md --limit 8
"""
import argparse
import json
import pathlib
import sys

import requests

ROOT = pathlib.Path(__file__).resolve().parent.parent
BACKEND = ROOT / "backend"
META = BACKEND / "data" / "meta"


def load_docs() -> dict[str, str]:
    """原始文件名 -> doc_id。"""
    f = META / "documents.json"
    return {d["name"]: d["doc_id"] for d in json.loads(f.read_text(encoding="utf-8"))}


def load_chunks() -> dict[str, list[str]]:
    """doc_id -> 切片文本列表。

    注意：文件名是 "<doc_id>.chunks.json"，要去掉**两段**后缀，
    pathlib 的 .stem 只去掉最后一段，不能直接用。
    """
    out: dict[str, list[str]] = {}
    for f in META.glob("*.chunks.json"):
        doc_id = f.name.removesuffix(".chunks.json")
        data = json.loads(f.read_text(encoding="utf-8"))
        out[doc_id] = [c.get("text", "") for c in data.get("chunks", [])]
    return out


def load_testset() -> list[dict]:
    rows = []
    p = ROOT / "metrics_toolkit" / "testset.jsonl"
    for line in p.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if line and not line.startswith("#"):
            rows.append(json.loads(line))
    return rows


def ask(base_url: str, question: str, top_k: int) -> dict:
    r = requests.post(
        f"{base_url.rstrip('/')}/api/chat",
        json={"query": question, "top_k": top_k, "use_reranker": False},
        timeout=120,
    )
    r.raise_for_status()
    return r.json()


def main() -> int:
    ap = argparse.ArgumentParser(description="RAG 检索诊断")
    ap.add_argument("--base-url", default="http://127.0.0.1:8000")
    ap.add_argument("--question", default=None, help="只诊断这一个问题")
    ap.add_argument("--doc", default=None, help="只诊断这个文档的题目")
    ap.add_argument("--limit", type=int, default=5, help="最多诊断几条")
    ap.add_argument("--top-k", type=int, default=5)
    args = ap.parse_args()

    name2id = load_docs()
    chunks_by_doc = load_chunks()
    rows = load_testset()

    if args.question:
        rows = [r for r in rows if r["question"] == args.question] or [
            {"question": args.question, "gold_snippet": "", "doc": ""}
        ]
    if args.doc:
        rows = [r for r in rows if r["doc"] == args.doc]
    rows = rows[: args.limit]

    if not rows:
        print("没有匹配的题目")
        return 1

    # 先看 Chroma 里到底有多少向量（通过 /api/chat 间接看）
    print(f"诊断 {len(rows)} 条题目\n" + "=" * 70)

    for i, row in enumerate(rows, 1):
        q = row["question"]
        gold = row.get("gold_snippet", "")
        doc = row.get("doc", "")
        print(f"\n[{i}] {q}")
        print(f"    gold = {gold!r}   doc = {doc}")

        try:
            data = ask(args.base_url, q, args.top_k)
        except Exception as exc:
            print(f"    请求失败: {exc}")
            continue

        cites = data.get("citations") or []
        print(f"    后端返回 {len(cites)} 条引用：")
        for c in cites:
            text = c.get("text", "")
            hit = "✅命中gold" if gold and gold in text else "  "
            print(
                f"      {hit} src={c.get('source','')} "
                f"chunk_index={c.get('chunk_index')} "
                f"sim={c.get('similarity', 0):.4f} "
                f"text={text[:60]!r}"
            )
            if gold and gold not in text:
                # 看看这 90 个字符里有没有 gold 的前半段
                head = gold[:12]
                if head and head in text:
                    print(f"           ↳ gold 前 12 字命中，但完整 gold 不匹配"
                          f"（可能是空白/换行差异）")

        # gold 在该文档**全部**切片里存在吗？（区分「没召回」和「本来就不存在」）
        did = name2id.get(doc)
        if did and gold:
            in_all = [i for i, t in enumerate(chunks_by_doc.get(did, [])) if gold in t]
            print(f"    gold 在 chunks.json 的全部切片中命中于: {in_all or '无'}")
            # 命中的那条 chunk 的前 60 字，和后端召回的是不是同一条？
            for idx in in_all:
                print(f"      chunks.json chunk[{idx}] = "
                      f"{chunks_by_doc[did][idx][:60]!r}")

    print("\n" + "=" * 70)
    print("读法：")
    print("  · gold 在 chunks.json 里能命中，但后端没召回它 → 检索/向量库问题")
    print("  · gold 在 chunks.json 里就找不到              → 测试集 gold 抄错了")
    print("  · 召回的 text 和 chunks.json 的 chunk 不一样  → 入库时文本被改过")
    return 0


if __name__ == "__main__":
    sys.exit(main())
