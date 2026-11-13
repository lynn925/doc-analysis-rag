# -*- coding: utf-8 -*-
"""
Agent 链路评测：工具调用轮数 / 端到端耗时 / 重试次数 / 任务成功率

用法：
    python agent_metrics.py

tasks.jsonl 每行一条：
    {"task": "查上海天气，如果超过30度再查北京做对比", "expect_tools": ["weather"]}

expect_tools 可选：用来校验 Agent 是否选对了工具（写错不扣分，只统计）。
"""
import json
import pathlib
import statistics
import time

HERE = pathlib.Path(__file__).parent
TASKS = HERE / "tasks.jsonl"


def load_tasks():
    rows = []
    with TASKS.open(encoding="utf-8") as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#"):
                rows.append(json.loads(line))
    if not rows:
        raise SystemExit("tasks.jsonl 是空的：写 20 条你 Agent 能跑的复合任务")
    return rows


# ============ ADAPTER：改成你 LangGraph 项目的真实调用 ============
def run_task(task_text: str) -> dict:
    """
    调用你的 Agent，返回：
    {
      "answer":   "Agent 最终回答",
      "rounds":   工具调用总轮数（int），
      "retries":  触发自动重试的次数（int），
      "tool_calls": [{"name": "weather", "latency_ms": 830, "ok": True}, ...],
      "success":  任务是否正常完成（bool，无未捕获异常且 answer 非空）
    }

    TODO：换成你的真实调用。如果你的 LangGraph 图没暴露这些轨迹，
    最简单的接法是给图加一个回调（示例）：

        from langgraph.graph import StateGraph
        calls = []
        # 在每个工具节点的函数里开头加：
        #   t0=time.perf_counter(); ...
        #   calls.append({"name":"weather","latency_ms":(time.perf_counter()-t0)*1000,"ok":True})
        # 或用 langgraph 的 stream 模式遍历事件计数：
        for ev in graph.stream(inputs, config, stream_mode="updates"):
            for node, delta in ev.items():
                if node == "tools": calls.append(...)

    5-10 分钟就能接上，别绕开它——面试追问「轮数怎么统计的」时，
    「图节点回调计数」就是标准答案。
    """
    raise NotImplementedError("把 run_task 换成你项目的真实调用")
# =================================================================


def main():
    rows = load_tasks()
    wall_times, rounds, retries, per_tool = [], [], [], {}
    ok_tasks = 0
    for i, row in enumerate(rows, 1):
        t0 = time.perf_counter()
        try:
            out = run_task(row["task"])
            ok = bool(out.get("answer")) and out.get("success", True)
        except Exception as e:
            print(f"[{i}/{len(rows)}] FAILED: {row['task'][:24]}... -> {e}")
            out, ok = {"rounds": 0, "retries": 0, "tool_calls": []}, False
        dt = time.perf_counter() - t0
        wall_times.append(dt)
        rounds.append(out.get("rounds", 0))
        retries.append(out.get("retries", 0))
        for c in out.get("tool_calls", []):
            stat = per_tool.setdefault(c["name"], {"n": 0, "ms": [], "fail": 0})
            stat["n"] += 1
            stat["ms"].append(c.get("latency_ms", 0))
            if not c.get("ok", True):
                stat["fail"] += 1
        ok_tasks += 1 if ok else 0
        print(f"[{i}/{len(rows)}] ok={ok} rounds={out.get('rounds')} "
              f"{dt:.2f}s  {row['task'][:24]}...")

    n = max(len(wall_times), 1)
    print("\n" + "=" * 50)
    print(f"任务数: {len(rows)}   成功率: {ok_tasks / n * 100:.1f}%")
    print(f"平均工具调用轮数: {statistics.mean(rounds):.2f}")
    print(f"平均端到端耗时: {statistics.mean(wall_times):.2f}s   "
          f"最大: {max(wall_times):.2f}s")
    print(f"重试总次数: {sum(retries)}  （简历写法：重试机制拦截 {sum(retries)} 次失败）")
    print("\n分工具统计：")
    for name, s in per_tool.items():
        print(f"  {name}: 调用 {s['n']} 次, 平均 {statistics.mean(s['ms']):.0f}ms, "
              f"失败 {s['fail']} 次")


if __name__ == "__main__":
    main()
