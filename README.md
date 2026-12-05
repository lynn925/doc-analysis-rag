# 文档智能分析工具 (Doc Analysis RAG)

> 基于 **React + FastAPI + LangChain** 的本地 RAG 应用：上传 PDF / Markdown → 切分 → 向量化 → 检索 → 生成回答 → 引用来源 → 跨文档对比。

支持中文场景，本地 Embedding 模型（无需 OpenAI key），LLM 走 OpenAI 兼容接口（默认 MiniMax-M3，可换任何兼容服务）。

---

## ✨ 已完成功能

| 里程碑 | 能力 |
|---|---|
| **M0** | FastAPI + Vite/React/TS 脚手架，一键启动 |
| **M1** | PDF / Markdown 上传 + 解析 + 切分 + chunks 预览 |
| **M2** | HuggingFace Embedding（BAAI/bge-small-zh-v1.5）+ Chroma 向量库 |
| **M3** | RAG 主链路 + ChatOpenAI 兼容 LLM + 引用角标 `[1][2][3]` |
| **M4** | 多文档联合问答 + 跨文档引用分组展示 |
| **M5** | BGE-Reranker 重排（全局 `RERANK_ENABLED` + 按请求 `use_reranker` 切换）|
| **M7** | 统一错误处理（`{code, message, detail}`）+ Toast + 后端断连横幅 |
| **M8** | 明/暗主题切换 + 侧边栏（文档库常驻）+ Skeleton 骨架屏 |

---

## 🚀 快速开始

### 环境要求

- Python 3.11+
- Node.js 18+
- 可选：Redis（如要做 M10 对话历史）
- 可选：网络可达 `hf-mirror.com`（首次下载 embedding 模型约 100MB）

### 1. 安装

```bash
# 项目根目录
npm run setup
```

自动完成：
- 后端 `backend/.venv` 创建 + 安装 `requirements.txt`
- 前端 `frontend/node_modules` 安装

### 2. 配置 `.env`

```bash
cd backend
cp .env.example .env
```

最小配置（默认已经可用，无需改）：

```env
# ===== LLM（M3+ 必需）=====
OPENAI_API_KEY=your_key_here
OPENAI_BASE_URL=https://api.minimaxi.com/v1
CHAT_MODEL=MiniMax-M3

# ===== Embedding（M2）=====
EMBEDDING_PROVIDER=huggingface
EMBEDDING_MODEL=BAAI/bge-small-zh-v1.5
HF_ENDPOINT=https://hf-mirror.com   # 国内网络用镜像

# ===== Re-rank（M5，可选）=====
RERANK_ENABLED=false                 # 改成 true 启用，下载 ~1GB 模型
RERANK_MODEL=BAAI/bge-reranker-base
```

### 3. 启动

```bash
# 项目根目录（同时跑前后端）
npm run dev
```

- 前端：http://localhost:5173
- 后端：http://localhost:8010
- Swagger API 文档：http://localhost:8010/docs

---

## 📁 目录结构

```
doc-analysis-rag/
├── README.md                 # 本文件
├── PLAN.md                   # 里程碑计划（M0-M8）
├── package.json              # 一键启动（concurrently）
├── backend/
│   ├── .env / .env.example
│   ├── requirements.txt
│   ├── data/                 # 运行时生成（gitignore）
│   │   ├── uploads/          # 原始文件
│   │   ├── chroma/           # 向量库
│   │   └── meta/             # 文档元数据 + chunks
│   ├── app/
│   │   ├── main.py           # FastAPI 入口
│   │   ├── api/              # 路由：health / upload / chat / search
│   │   ├── core/             # config / cors / errors（M7）
│   │   └── services/         # 业务：parser / splitter / vectorstore / qa / rerank
│   ├── scripts/
│   │   └── inspect_vectorstore.py  # 向量库体检 / --rebuild 重建
│   └── tests/                # smoke tests（M2 / M4 / M5 / M7 / M8）
├── metrics_toolkit/          # 效果评测工具（简历数字出处）
│   ├── rag_eval.py           # RAG 引用命中率评测（打真实 /api/chat）
│   ├── verify_testset.py     # 测试集自检：gold_snippet 能否在切片里找到
│   ├── diagnose_retrieval.py # 检索诊断：看后端实际召回了什么
│   └── testset.jsonl         # 75 条中文问答测试集
└── frontend/
    ├── package.json
    ├── vite.config.ts
    ├── tailwind.config.js
    └── src/
        ├── App.tsx           # 根组件
        ├── components/       # Nav / Toast / Sidebar / Citations / Skeleton / ThemeToggle
        ├── hooks/            # useTheme
        ├── lib/              # api.ts（axios 实例 + 错误处理）
        └── pages/            # UploadPage / DocumentsPage / ChatPage
```

---

## 🔌 API 概览

| 方法 | 路径 | 说明 |
|---|---|---|
| GET | `/api/health` | 健康检查 |
| POST | `/api/upload` | 上传 PDF/MD（自动 embedding 索引）|
| GET | `/api/documents` | 文档列表 |
| GET | `/api/documents/{id}` | 文档详情 + chunks |
| DELETE | `/api/documents/{id}` | 删除文档 + 向量 |
| POST | `/api/chat` | RAG 问答（支持多文档过滤 + 按请求切 rerank）|
| POST | `/api/search` | 纯检索（只返原文片段，不生成答案）—— 供外部 Agent 调用 |

### `POST /api/chat` 请求示例

```json
{
  "query": "什么是监督学习？",
  "top_k": 5,
  "doc_ids": ["uuid-1", "uuid-2"],   // 可选，不传=全部文档
  "use_reranker": true              // 可选，不传=跟随服务端 RERANK_ENABLED
}
```

返回：

```json
{
  "answer": "监督学习是机器学习的一类方法 [1]，...",
  "citations": [
    {
      "doc_id": "uuid-1",
      "source": "ml-guide.pdf",
      "chunk_index": 0,
      "page": 1,
      "text": "...",
      "score": 0.32,            // L2 距离
      "similarity": 0.95,       // 余弦相似度
      "rerank_score": 5.67      // M5：cross-encoder 分数（启用时）
    }
  ],
  "has_answer": true,
  "sources": ["ml-guide.pdf"],
  "doc_breakdown": [            // M4：每文档贡献
    { "doc_id": "uuid-1", "source": "ml-guide.pdf", "count": 3, "top_similarity": 0.95 }
  ]
}
```

---

## 🧪 测试

后端 smoke test（不需要 dev server，用 `TestClient` 内存跑）：

```bash
cd backend
.venv/bin/python tests/test_m2_smoke.py      # M2 向量入库
.venv/bin/python tests/test_m4_cross_doc.py  # M4 跨文档
.venv/bin/python tests/test_m5_rerank.py     # M5 重排（默认关闭）
.venv/bin/python tests/test_m7_errors.py     # M7 错误处理
```

前端类型检查 + 构建：

```bash
cd frontend
npm run build       # tsc -b && vite build
```

---

## 🎨 前端 UI

- **明/暗主题**：Header 右上角图标切换，持久化到 `localStorage`
- **侧边栏**：左侧常驻文档库，hover 显示删除按钮
- **三 Tab**：
  - 上传：拖拽 / 点选 PDF / MD（≤ 20MB）
  - 文档列表：展开查看 chunks、长文本可折叠、删除按钮
  - 问答：单文档/多文档选择、引用 `[1]` 可点击跳转

---

## 🔧 关键配置项

### 后端 `.env`

| 变量 | 默认 | 说明 |
|---|---|---|
| `OPENAI_API_KEY` | - | LLM API key（必需）|
| `OPENAI_BASE_URL` | - | 兼容 OpenAI 的 API base |
| `CHAT_MODEL` | `MiniMax-M3` | 对话模型 |
| `EMBEDDING_PROVIDER` | `huggingface` | 也可填 `openai` |
| `EMBEDDING_MODEL` | `BAAI/bge-small-zh-v1.5` | 中文推荐 |
| `HF_ENDPOINT` | `https://hf-mirror.com` | 国内网络加速 |
| `RERANK_ENABLED` | `false` | M5：开启 re-rank |
| `RERANK_MODEL` | `BAAI/bge-reranker-base` | M5 模型 |
| `MAX_UPLOAD_BYTES` | `20971520` | 20MB |

---

## ❓ Troubleshooting

### 1. 上传报 "缺少 API key"
后端 `.env` 没配 `OPENAI_API_KEY`。Embedding 走本地模型不需要，但 LLM 生成回答需要。

### 2. embedding 下载失败 / 超时
- 检查 `.env` 里 `HF_ENDPOINT=https://hf-mirror.com`
- 直接访问 `hf-mirror.com/BAAI/bge-small-zh-v1.5` 试一下

### 3. ChromaDB 启动报错
删除 `backend/data/chroma/` 目录重新初始化（**会丢数据！**）。

### 4. 前端连接不上后端
- 后端是否真的在 8010 端口
- `frontend/vite.config.ts` 里的代理配置
- 浏览器控制台 / Network 看具体错误

### 5. Rerank 启用后变慢
`BAAI/bge-reranker-base` 是 cross-encoder，比 embedding 慢约 10-20 倍。首次加载也会下载 ~1GB。

### 6. 文档在向量库里搜不到（但 `/api/documents` 里能看到）

上传时 embedding 失败会**降级**：文件、元数据、chunks.json 都照常落盘，
但向量没写进 Chroma —— 于是文档列表里有它，检索却永远召不回。
（`.env` 里 `EMBEDDING_PROVIDER` 从 `openai` 切到 `huggingface` 之前上传的文档就会这样。）

体检 + 修复：

```bash
cd backend
.venv/bin/python scripts/inspect_vectorstore.py            # 只读体检
.venv/bin/python scripts/inspect_vectorstore.py --rebuild  # 按 chunks.json 重建
```

---

## 📊 实测指标

测试集：75 条中文问答（`metrics_toolkit/testset.jsonl`，每条的答案依据句取自已入库切片原文），
语料 7 篇文档 / 20 个切片，每条请求召回 5 条。

| 指标 | Reranker 关闭 | Reranker 开启 |
|---|---|---|
| Top-3 引用命中率 | 84.0%（63/75） | **97.3%（73/75）** |
| 引用命中率 recall@5 | 89.3%（67/75） | **100.0%（75/75）** |
| 回答含引用角标占比 | 97.3% | 100.0% |
| 平均单条延迟 | 3.13s | 4.44s |
| P95 延迟 | 6.94s | 10.10s |

BGE-Reranker 把「召回到了但排在第 4/5 位」的切片提到前 3，Top-3 命中率 +13.3pp，
代价是 P95 延迟 +45.5%（多一次 cross-encoder 打分）。

复现方式见 [`metrics_toolkit/README.md`](metrics_toolkit/README.md)。

---

## 🚧 已知限制 / 未实现

| 功能 | 状态 | 说明 |
|---|---|---|
| **多轮对话记忆** | ❌ | 每次提问独立，需要时改 qa_service.py 注入历史 |
| **对话历史列表** | ❌ | 当前刷新页面 messages 清空 |
| **Agent / 工具调用** | ❌ | 单轮 RAG，没用 LangGraph / tools |
| **用户认证** | ❌ | 单用户本地用 |
| **增量更新文档** | ❌ | 改了文件需删除重传 |

---

## 📜 License

MIT

---

## 🙏 致谢

- [LangChain](https://python.langchain.com/) — LLM 编排
- [BAAI/bge](https://github.com/FlagOpen/FlagEmbedding) — 中文 Embedding & Rerank
- [Chroma](https://www.trychroma.com/) — 嵌入式向量库
- [MiniMax](https://api.minimaxi.com/) — 默认 LLM 提供商
- [shadcn/ui](https://ui.shadcn.com/) — 设计参考