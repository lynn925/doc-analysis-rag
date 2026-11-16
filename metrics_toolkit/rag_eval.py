# -*- coding: utf-8 -*-
"""
RAG 效果评测：引用命中率 / Top-3 命中率 / 平均延迟 / Reranker 开关对比

用法：
    # 1) 先在另一个终端启动后端（脚本会先做健康检查，连不上会直接报错退出）
    #    cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000
    # 2) 跑两遍，对比结果
    python rag_eval.py --reranker off
    python rag_eval.py --reranker on

testset.jsonl 每行一条，两类：
    可回答题（answerable 不写或写 true）：
        question      用户问题
        gold_snippet  关键依据句（答案在文档里的原文片段，30 字以内最准）
        doc           依据所在文件名（可选，用于分文件统计）
    无答案题（answerable=false）：
        question      库里根本没有答案的问题
        gold_snippet  留空（"")
        doc           留空（""）
        —— 考察系统会不会硬答（幻觉），指标是「无答案题拒答准确率」

只算命中判据用「gold_snippet 是否出现在召回切片里」这一种粗判，
不依赖任何 LLM judge，跑得快、口径可复现。
"""
import argparse
import json
import pathlib
import re
import statistics
import time

try:
    import requests
except ImportError:  # pragma: no cover
    raise SystemExit(
        "缺少 requests。装一下：pip install requests\n"
        "（或直接用后端虚拟环境跑：backend/.venv/bin/python rag_eval.py）"
    )

HERE = pathlib.Path(__file__).parent
TESTSET = HERE / "testset.jsonl"

BASE_URL = "http://127.0.0.1:8000"   # 后端地址，与后端默认端口一致
RETRIEVE_K = 5      # 每次请求后端召回多少条切片（= 前端「提问」的默认 top_k）
TOP_K = 3           # 「Top-3 命中率」只统计排在前 3 的切片
MATCH_LEN = 25      # gold_snippet 截断长度：只取前 N 字做匹配（口径粗但可复现）
CITE_RE = re.compile(r"\[\d+\]")      # 引用角标形如 [1] [2]，避免把普通括号误判成引用
ABSTAIN_MARKER = "未在文档中找到相关内容"   # 后端 prompt 里约定的拒答话术


def load_testset():
    rows = []
    with TESTSET.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                rows.append(json.loads(line))
    if not rows:
        raise SystemExit(
            "testset.jsonl 是空的。先从你上传过的文档里出 30 条问答填进去。\n"
            "格式：{\"question\": \"...\", \"gold_snippet\": \"...\", \"doc\": \"xxx.pdf\"}"
        )
    return rows


def check_backend(base_url: str) -> None:
    """跑之前先确认后端活着，连不上就直接退出（否则每条都要等 120s 超时）。"""
    url = f"{base_url.rstrip('/')}/api/health"
    try:
        r = requests.get(url, timeout=5)
        r.raise_for_status()
    except Exception as exc:
        raise SystemExit(
            f"连不上后端 {url}\n  原因：{exc}\n"
            f"请先在另一个终端启动：\n"
            f"  cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000"
        )


# ============ ADAPTER：接 Doc-Analysis 后端真实接口 =============
def run_query(question: str, use_reranker: bool, base_url: str, retrieve_k: int) -> dict:
    """
    调用本项目 FastAPI 后端的问答接口 POST /api/chat。

    请求体（对齐 backend/app/api/chat.py 的 ChatRequest）：
        {
          "query": "用户问题",          # 注意是 query，不是 question
          "top_k": 5,                   # 召回多少条切片
          "use_reranker": true,         # 本次是否启用 Re-ranking（请求级开关）
        }

    响应体（ChatResponse）：
        {
          "answer": "模型回答文本（含 [1][2] 引用角标）",
          "citations": [   # 检索 + 可选 rerank 后的切片，已按相关度降序
              {
                "doc_id": "...", "chunk_index": 3, "page": 2,
                "source": "文件名.pdf", "text": "切片原文",
                "score": 0.21,           # Chroma L2 距离，越小越相似
                "similarity": 0.98,      # 余弦相似度，越大越相似
                "rerank_score": 4.31,    # None 表示本次没走 rerank
              }, ...
          ],
          "has_answer": true,
          "sources": ["文件名.pdf"],
        }

    返回（统一成评测脚本内部口径）：
        {
          "answer": str,
          "chunks": [{"doc":..., "text":..., "score":..., "rerank_score":...}, ...],
        }

    说明：citations 里已经带切片原文和来源文件名，
    所以**不需要**在后端额外加 debug 字段，直接用即可。
    """
    r = requests.post(
        f"{base_url.rstrip('/')}/api/chat",
        json={
            "query": question,
            "top_k": retrieve_k,
            "use_reranker": use_reranker,
        },
        timeout=120,
    )
    r.raise_for_status()
    data = r.json()

    citations = data.get("citations") or []
    return {
        "answer": data.get("answer", ""),
        # has_answer 由后端根据「回答里是否出现拒答话术」判定
        "has_answer": data.get("has_answer", True),
        "chunks": [
            {
                # 后端字段是 source（原始文件名），评测口径里叫 doc
                "doc": c.get("source", ""),
                "text": c.get("text", ""),
                # 用 similarity（越大越相似）当打分，比 L2 距离直观
                "score": c.get("similarity", 0.0),
                # 用于判断本次 rerank 到底有没有生效（降级时为 None）
                "rerank_score": c.get("rerank_score"),
            }
            for c in citations
        ],
    }
# ====================================================================


def _norm(s: str) -> str:
    """归一化空白：PDF 抽出来的文本常有多余空格/换行，直接子串匹配会漏命中。"""
    return re.sub(r"\s+", "", s)


def gold_in_chunks(gold: str, chunks: list, top_n: int) -> bool:
    """gold_snippet 是否出现在前 top_n 条切片里。"""
    g = gold.strip()
    if len(g) > MATCH_LEN:
        g = g[:MATCH_LEN]
    head = chunks[:top_n]
    if any(g in c["text"] for c in head):
        return True
    # 兜底：空白归一化后再比一次
    gn = _norm(g)
    if not gn:
        return False
    return any(gn in _norm(c["text"]) for c in head)


def evaluate(rows: list, use_reranker: bool, base_url: str,
             retrieve_k: int, top_k: int) -> dict:
    """跑评测。

    测试集分两类：
    - answerable=true（默认）：gold_snippet 在切片里，考察**召回来没有**
    - answerable=false：库里根本没有答案，考察系统**有没有乱答**（拒答准确率）
    """
    hits, topk_hits = [], []          # 仅统计可回答题
    latencies = []                    # 延迟统计全部题（用户体感）
    n_with_cite = 0                   # 可回答题里，回答带 [n] 角标的条数
    n_reranked = 0                    # 实际带 rerank_score 的条数（判断 rerank 有没有真生效）
    n_answerable = 0                  # 可回答题的成功条数
    abstain = []                      # 无答案题的拒答判定（1=正确拒答）
    wrong_answers: list[tuple] = []   # 该拒答却答了的题，留给人看

    for i, row in enumerate(rows, 1):
        # 没写 answerable 字段的默认可回答（老测试集兼容）
        answerable = row.get("answerable", True)

        t0 = time.perf_counter()
        try:
            out = run_query(row["question"], use_reranker, base_url, retrieve_k)
        except Exception as e:  # 单条失败不影响整体
            print(f"[{i}/{len(rows)}] FAILED: {row['question'][:20]}... -> {e}")
            continue
        dt = time.perf_counter() - t0
        latencies.append(dt)

        chunks = out["chunks"]
        answer = out.get("answer", "")

        if answerable:
            n_answerable += 1
            # 全量召回命中：gold 出现在召回的全部切片里
            hits.append(1 if gold_in_chunks(row["gold_snippet"], chunks, len(chunks)) else 0)
            # Top-N 命中：gold 出现在排在前 N 的切片里（rerank 前后差异主要体现在这里）
            topk_hits.append(1 if gold_in_chunks(row["gold_snippet"], chunks, top_k) else 0)
            if CITE_RE.search(answer):
                n_with_cite += 1
            print(f"[{i}/{len(rows)}] hit={hits[-1]} top{top_k}={topk_hits[-1]} "
                  f"{dt:.2f}s  {row['question'][:24]}...")
        else:
            # 无答案题：期望系统拒答（has_answer=false 或出现拒答话术）
            refused = (not out.get("has_answer", True)) or (ABSTAIN_MARKER in answer)
            abstain.append(1 if refused else 0)
            if not refused:
                wrong_answers.append((row["question"], answer[:120]))
            print(f"[{i}/{len(rows)}] UNANSWERABLE abstained={abstain[-1]} "
                  f"{dt:.2f}s  {row['question'][:24]}...")

        if any(c.get("rerank_score") is not None for c in chunks):
            n_reranked += 1

    n = len(latencies)
    if n == 0:
        raise SystemExit(
            "所有请求都失败了，没有有效样本。\n"
            "先确认后端在跑、测试集非空、向量库里有已入库的文档。"
        )

    na = len(hits)          # 可回答题的成功数
    nu = len(abstain)       # 无答案题的成功数

    result = {
        "任务数": len(rows),
        "成功执行": n,
        "可回答题(answerable=true)": na,
        "无答案题(answerable=false)": nu,
    }

    if na:
        result[f"引用命中率(recall@{retrieve_k})"] = f"{sum(hits) / na * 100:.1f}%"
        result[f"Top-{top_k}命中率"] = f"{sum(topk_hits) / na * 100:.1f}%"
        result["回答含引用角标占比"] = f"{n_with_cite / na * 100:.1f}%"

    if nu:
        result["无答案题拒答准确率"] = f"{sum(abstain) / nu * 100:.1f}%"
        result["无答案题幻觉率(该拒答却答了)"] = f"{(nu - sum(abstain)) / nu * 100:.1f}%"
        if wrong_answers:
            result["⚠️乱答的题"] = "；".join(
                f"{q[:28]}→{a[:60]!r}" for q, a in wrong_answers
            )

    result.update({
        "平均单条延迟": f"{statistics.mean(latencies):.2f}s",
        "P95延迟": (
            f"{sorted(latencies)[int(n * 0.95) - 1]:.2f}s"
            if n >= 20 else f"{max(latencies):.2f}s(样本不足20取最大)"
        ),
        "reranker": "on" if use_reranker else "off",
        "本次真正走过 rerank 的条数": f"{n_reranked}/{n}",
    })

    # 防呆：rerank 没真正生效时，这组数字不能拿去当「开关对比」的依据
    if use_reranker and n_reranked == 0:
        result["⚠️警告"] = (
            "本次没有任何切片带 rerank_score —— 服务端 rerank 没生效"
            "（RERANK_ENABLED=false，或模型加载失败被静默降级）。"
            "这组数字不能用来做 rerank 开关对比。"
        )
    if not use_reranker and n_reranked > 0:
        result["⚠️警告"] = (
            f"本次明明关了 reranker，却有 {n_reranked} 条带 rerank_score —— "
            "服务端配置可能没生效，请核对 RERANK_ENABLED。"
        )
    return result


def main():
    ap = argparse.ArgumentParser(description="RAG 引用命中率评测")
    ap.add_argument("--reranker", choices=["off", "on"], default="off",
                    help="本次是否启用 Re-ranking（后端按请求切换，不用重启服务）")
    ap.add_argument("--base-url", default=BASE_URL, help="后端地址")
    ap.add_argument("--retrieve-k", type=int, default=RETRIEVE_K,
                    help="每次请求召回的切片数（默认 5，与前端提问一致）")
    ap.add_argument("--top-k", type=int, default=TOP_K,
                    help="Top-N 命中率的 N（默认 3）")
    args = ap.parse_args()

    rows = load_testset()
    check_backend(args.base_url)

    n_ans = sum(1 for r in rows if r.get("answerable", True))
    n_unans = len(rows) - n_ans
    print(f"测试集 {len(rows)} 条（可回答 {n_ans} / 无答案 {n_unans}），"
          f"reranker={args.reranker}，"
          f"retrieve_k={args.retrieve_k}，top_k={args.top_k}，"
          f"后端={args.base_url}\n" + "-" * 50)
    result = evaluate(rows, args.reranker == "on",
                      args.base_url, args.retrieve_k, args.top_k)
    print("-" * 50)
    for k, v in result.items():
        print(f"{k}: {v}")


if __name__ == "__main__":
    main()
