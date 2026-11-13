# 简历数字补齐工具包

给三个 AI 项目补「可量化指标」用。每个脚本都是**适配器模式**：我已经写好了统计逻辑，
你只需要在标了 `TODO` 的地方，把调用接成你自己项目的真实入口，然后跑一遍就能出数。

测完把输出贴给我，我把数字写进简历。

## 一、rag_eval.py — RAG 项目评测

**产出 3 个数字**：引用命中率（Top-3 命中率）/ 平均检索延迟 / Reranker 开关前后对比。

步骤：
1. 先准备测试集：从你上传过的 PDF/Markdown 里挑 30 条左右「答案能在文档里找到依据」的问题，
   填进 `testset.jsonl`（每行一条，字段见文件内示例）。答案不要求全文抄，给一句关键依据句即可。
   > 当前 `testset.jsonl` 已经按你库里的 7 个文档填好了 74 条，
   > `gold_snippet` 全部取自实际入库的切片原文。
2. **适配器已经接好了**（`run_query()` 调的是本项目后端真实的 `POST /api/chat`），
   直接跑就行，不用改代码。
3. **先自检测试集**（30 秒，排除掉「gold 写错导致命中率全是 0%」这个坑）：
   ```
   backend/.venv/bin/python metrics_toolkit/verify_testset.py
   ```
   报「✅ 全部 gold_snippet 都能找到」再往下走。
4. 先把后端起起来（脚本会先做 `/api/health` 健康检查，连不上会直接报错退出）：
   ```
   cd backend && .venv/bin/uvicorn app.main:app --reload --port 8000
   ```
5. 跑两遍（**后端不用重启**，rerank 开关是按请求传的）：
   ```
   python rag_eval.py --reranker off
   python rag_eval.py --reranker on
   ```
   > 用后端虚拟环境跑更稳：`backend/.venv/bin/python rag_eval.py --reranker on`
6. 两份结果对比，就是简历里「BGE-Reranker 重排使引用命中率从 X% 提升到 Y%」的出处。

几个要注意的口径问题：

- **`--reranker on` 必须真的生效**。后端 rerank 模型加载失败时会**静默降级**成不 rerank，
  这时 off/on 两组数字会几乎一样。脚本会检查返回的 `rerank_score`，
  没生效时会在结果里打 `⚠️警告`，**这种数字不能拿去写简历**。
- **两个命中率指标不一样**：
  `引用命中率(recall@5)` = gold 出现在召回的全部 5 条里；
  `Top-3命中率` = gold 出现在排在前 3 条里。rerank 的收益主要体现在后者。
- **`testset.jsonl` 已按实际文档填好**（75 条：prd-rules.md 37 / 隐患分级分类标准…md 13 /
  ml-guide.md 7 / 三方施工需求.pdf 7 / 三方施工统计分析…md 6 / 维护说明.md 5）。
  改完记得跑 `verify_testset.py` 自检。
- 依赖：`pip install requests`（或直接用后端 venv，里面已经装了）。

## 二、agent_metrics.py — Agent 项目评测

**产出 4 个数字**：单任务平均工具调用轮数 / 端到端耗时（均值+最大）/ 重试率 / 任务成功率。

步骤：
1. 把 `tasks.jsonl` 里换成你 Agent 真实能跑的复合任务（20 条左右，
   每条应触发多步：如「查上海天气，超过 30 度就对比北京」）。
2. 在 `agent_metrics.py` 的 `run_task()` 里接你的 LangGraph 调用，
   记录方式文件里已写好——如果你的项目没暴露工具调用轨迹，就先在图里加个简单的回调计数（示例代码在注释里）。
3. 跑 `python agent_metrics.py`，输出即为简历数字。

## 三、first_token_latency.py — 聊天应用首字延迟

**产出 2 个数字**：首字延迟 TTFT（均值/P95）/ 生成速度（tokens/s）。

这个脚本**不用接你的项目**——它直接调 OpenAI 兼容接口测流式响应，
跟你聊天应用走的是同一条链路，测出来的就是用户体感数字。

```
export OPENAI_BASE_URL="https://api.minimax.chat/v1"   # 换成你实际用的
export OPENAI_API_KEY="sk-..."
export OPENAI_MODEL="MiniMax-M3"                        # 换成你实际用的
python first_token_latency.py
```

依赖：`pip install requests`

## 实测结果（2026-11-13）

环境：后端本地运行，Embedding = `BAAI/bge-small-zh-v1.5`，Reranker = `BAAI/bge-reranker-base`，
语料 = 7 个文档 / 20 个切片，测试集 75 条，每条请求召回 5 条（`retrieve_k=5`）。

| 指标 | reranker=off | reranker=on | 变化 |
|---|---|---|---|
| Top-3 命中率 | 84.0%（63/75） | **97.3%（73/75）** | +13.3pp |
| 引用命中率 recall@5 | 89.3%（67/75） | **100.0%（75/75）** | +10.7pp |
| 回答含引用角标占比 | 97.3% | 100.0% | +2.7pp |
| 平均单条延迟 | 3.13s | 4.44s | +41.9% |
| P95 延迟 | 6.94s | 10.10s | +45.5% |

**结论**：BGE-Reranker 把正确切片从「召回到了但排在第 4/5 位」提到前 3，
Top-3 命中率 +13.3pp；代价是 P95 延迟 +45.5%（多一次 cross-encoder 打分）。

### 已知局限（面试可能被问到，答得出来是加分项）

1. **语料偏小**：只有 7 篇文档 / 20 个切片，从 20 条里选 Top-5 天然容易，
   所以绝对命中率（84%~100%）比真实规模语料上的乐观。
   但 off→on 的**相对提升**是在同一语料同一测试集上测的，这部分是可信的。
2. **测试集与语料同源**：题目是照着已入库切片写的（gold_snippet 是切片原文的连续子串），
   属于「检索评测」的标准做法，但不是端到端的无标注评测。
3. **单次运行**：LLM 侧有随机性，纯检索侧的指标（命中率）是确定性的。

---

## 数字怎么进简历

| 脚本 | 简历对应位置 | 写法示例（数字换成你的实测值） |
|---|---|---|
| rag_eval | 文档智能分析 RAG | 「自建 75 条中文问答测试集，Top-3 引用命中率 84.0% → 97.3%（开启 BGE-Reranker），P95 延迟 6.9s → 10.1s」 |
| agent_metrics | AI Agent 工具调用助手 | 「20 个多步任务实测：平均 3.2 轮工具调用、端到端 8.4s，重试机制使成功率 85% → 95%」 |
| first_token_latency | AI 聊天应用 | 「流式首字延迟均值 0.6s / P95 1.2s，生成速度 38 tokens/s」 |

**别凑整、别编造**——跑出来多少写多少，保留一位小数；测试集条数写实际条数。

> ⚠️ 上表 rag_eval 一行的 75 是**实际条数**，别写 30（模板里的 30 只是个占位示例）。
面试官追问「这数怎么来的」时，你的回答就是：自建测试集 + 该脚本实测，口径完全可复现。
