# -*- coding: utf-8 -*-
"""
测试集自检：确认 testset.jsonl 里每条 gold_snippet 都能在已入库的切片原文里找到。

为什么需要它：
    gold_snippet 如果不是切片原文的连续子串，评测会一律判成「未命中」，
    跑出来的命中率全是 0%，而你以为是检索不准 —— 其实是测试集写错了。
    改完 testset.jsonl 后跑一次这个脚本，30 秒排除掉这个坑。

用法：
    python metrics_toolkit/verify_testset.py
    python metrics_toolkit/verify_testset.py --backend backend
"""
import argparse
import json
import pathlib
import sys


def load_chunks(meta_dir: pathlib.Path) -> dict[str, list[str]]:
    """doc_id -> 该文档的所有切片文本。

    注意：文件名是 "<doc_id>.chunks.json"，要去掉**两段**后缀。
    pathlib 的 .stem 只去掉最后一段（会剩下 "<doc_id>.chunks"），不能直接用。
    """
    out: dict[str, list[str]] = {}
    for f in meta_dir.glob("*.chunks.json"):
        doc_id = f.name.removesuffix(".chunks.json")
        data = json.loads(f.read_text(encoding="utf-8"))
        out[doc_id] = [c.get("text", "") for c in data.get("chunks", [])]
    return out


def load_docs(meta_dir: pathlib.Path) -> dict[str, str]:
    """原始文件名 -> doc_id。"""
    f = meta_dir / "documents.json"
    if not f.exists():
        return {}
    return {
        d["name"]: d["doc_id"]
        for d in json.loads(f.read_text(encoding="utf-8"))
    }


def norm(s: str) -> str:
    """空白归一化（评测脚本里有同样的兜底逻辑）。"""
    import re
    return re.sub(r"\s+", "", s)


def main() -> int:
    ap = argparse.ArgumentParser(description="校验 testset.jsonl 的 gold_snippet")
    ap.add_argument("--backend", default="backend", help="backend 目录")
    ap.add_argument("--testset", default=None, help="testset.jsonl 路径")
    args = ap.parse_args()

    root = pathlib.Path(__file__).resolve().parent.parent
    backend = (root / args.backend).resolve()
    meta_dir = backend / "data" / "meta"
    testset = pathlib.Path(args.testset) if args.testset else (
        root / "metrics_toolkit" / "testset.jsonl"
    )

    if not meta_dir.exists():
        print(f"找不到元数据目录：{meta_dir}")
        print("后端还没上传过文档？先在前端上传几个文档再跑校验。")
        return 1

    chunks_by_doc = load_chunks(meta_dir)
    name2id = load_docs(meta_dir)
    id2name = {v: k for k, v in name2id.items()}

    if not testset.exists():
        print(f"找不到测试集：{testset}")
        return 1

    exact = norm_only = failed = unanswerable = 0
    problems: list[str] = []

    for lineno, line in enumerate(
        testset.read_text(encoding="utf-8").splitlines(), 1
    ):
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        try:
            row = json.loads(line)
        except json.JSONDecodeError as exc:
            problems.append(f"第 {lineno} 行 JSON 格式错误：{exc}")
            failed += 1
            continue

        gold = row.get("gold_snippet", "")
        doc = row.get("doc", "")

        # 无答案题（answerable=false）：gold / doc 本来就该是空的，不做匹配校验
        if row.get("answerable", True) is False:
            unanswerable += 1
            if not row.get("question", "").strip():
                problems.append(f"第 {lineno} 行无答案题缺 question")
                failed += 1
            elif gold or doc:
                problems.append(
                    f"第 {lineno} 行是无答案题，gold_snippet/doc 应该留空"
                    f"（现在 gold={gold!r} doc={doc!r}）"
                )
                failed += 1
            continue

        if not gold:
            problems.append(f"第 {lineno} 行缺 gold_snippet：{row.get('question')}")
            failed += 1
            continue

        did = name2id.get(doc)
        if did is None:
            problems.append(
                f"第 {lineno} 行 doc={doc!r} 在已入库文档里找不到"
                f"（可选值：{', '.join(sorted(name2id)) or '无'}）"
            )
            failed += 1
            continue

        texts = chunks_by_doc.get(did, [])
        if not texts:
            failed += 1
            problems.append(
                f"第 {lineno} 行：文档 {doc!r} 没加载到任何切片（doc_id={did}）"
                f"—— 是元数据/文档不匹配，不是 gold 写错"
            )
            continue

        if any(gold in t for t in texts):
            exact += 1
        elif any(norm(gold) in norm(t) for t in texts):
            norm_only += 1
            problems.append(
                f"第 {lineno} 行只能靠空白归一化才命中（建议直接抄原文）："
                f"gold={gold!r} doc={doc}"
            )
        else:
            failed += 1
            problems.append(
                f"第 {lineno} 行 gold 在切片原文里找不到：gold={gold!r} doc={doc}"
            )

    total = exact + norm_only + failed
    print(f"测试集 {testset}")
    print(f"可回答题 {exact + norm_only} 条（精确命中 {exact}，需空白归一化 {norm_only}），"
          f"无答案题 {unanswerable} 条，失败 {failed}")
    if problems:
        print("\n问题清单：")
        for p in problems:
            print("  - " + p)
    if failed:
        if failed == total:
            print("\n❌ 全部条目都失败 —— 这通常是脚本/环境问题（比如文档没入库、"
                  "元数据路径不对），不是测试集写错")
        else:
            print("\n❌ 有 gold_snippet 匹配不上，这些条目会被判成「未命中」")
            print("   （命中率为 0% 时先查这里，再怀疑检索）")
        return 1
    print("\n✅ 全部 gold_snippet 都能在已入库的切片原文里找到")
    if unanswerable:
        print(f"✅ {unanswerable} 条无答案题格式正确（answerable=false，gold/doc 留空）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
