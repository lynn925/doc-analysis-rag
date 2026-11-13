# -*- coding: utf-8 -*-
"""
流式首字延迟（TTFT）与生成速度测量 —— 直接调 OpenAI 兼容接口，无需接项目。

用法：
    export OPENAI_BASE_URL="https://api.minimax.chat/v1"   # 换成你实际用的
    export OPENAI_API_KEY="sk-..."
    export OPENAI_MODEL="MiniMax-M3"
    python first_token_latency.py

依赖：pip install requests
"""
import os
import statistics
import time

import requests

BASE_URL = os.environ.get("OPENAI_BASE_URL", "https://api.openai.com/v1").rstrip("/")
API_KEY = os.environ.get("OPENAI_API_KEY", "")
MODEL = os.environ.get("OPENAI_MODEL", "gpt-4o-mini")
N_RUNS = 10          # 每个提示词跑几遍
PROMPTS = [
    "用一句话解释什么是 RAG。",
    "把这段话改写得更口语化：本系统采用微服务架构实现服务解耦。",
    "列出 Python 列表去重的三种方法。",
    "帮我写一句周末去公园野餐的朋友圈文案。",
]

if not API_KEY:
    raise SystemExit("先 export OPENAI_API_KEY=...")

url = f"{BASE_URL}/chat/completions"
headers = {"Authorization": f"Bearer {API_KEY}", "Content-Type": "application/json"}


def one_run(prompt: str) -> dict:
    body = {
        "model": MODEL,
        "stream": True,
        "messages": [{"role": "user", "content": prompt}],
    }
    t0 = time.perf_counter()
    ttft = None
    chars = 0
    with requests.post(url, headers=headers, json=body,
                       stream=True, timeout=120) as resp:
        resp.raise_for_status()
        for line in resp.iter_lines(decode_unicode=True):
            if not line or not line.startswith("data:"):
                continue
            payload = line[5:].strip()
            if payload == "[DONE]":
                break
            import json
            delta = json.loads(payload)["choices"][0].get("delta", {})
            piece = delta.get("content", "")
            if piece:
                if ttft is None:
                    ttft = time.perf_counter() - t0
                chars += len(piece)
    total = time.perf_counter() - t0
    return {"ttft": ttft, "total": total, "chars": chars}


def main():
    ttfts, speeds = [], []
    for p in PROMPTS:
        for i in range(N_RUNS):
            try:
                r = one_run(p)
            except Exception as e:
                print(f"FAILED: {p[:16]}... -> {e}")
                continue
            ttfts.append(r["ttft"])
            gen_time = r["total"] - r["ttft"]
            if gen_time > 0.05:
                speeds.append(r["chars"] / gen_time)  # 近似 chars/s，中文≈token 数量级
            print(f"{p[:14]}... #{i + 1}: TTFT={r['ttft'] * 1000:.0f}ms  "
                  f"total={r['total']:.2f}s  {r['chars']}字")
    ttfts.sort()
    print("\n" + "=" * 50)
    print(f"样本数: {len(ttfts)}")
    print(f"首字延迟 TTFT  均值: {statistics.mean(ttfts) * 1000:.0f}ms   "
          f"P95: {ttfts[int(len(ttfts) * 0.95) - 1] * 1000:.0f}ms   "
          f"最快: {ttfts[0] * 1000:.0f}ms")
    print(f"生成速度(近似) 均值: {statistics.mean(speeds):.1f} 字/s")
    print("\n简历写法示例：流式首字延迟均值 {:.1f}s / P95 {:.1f}s（{} 次实测均值）"
          .format(statistics.mean(ttfts), ttfts[int(len(ttfts) * 0.95) - 1], len(ttfts)))


if __name__ == "__main__":
    main()
