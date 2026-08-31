# 文档智能分析工具（RAG）项目计划

> 一个面向本地运行的「文档智能分析」Web 应用，支持上传 PDF/Markdown，构建向量库，基于 RAG 进行问答、引用展示、Re-ranking 重排序、多文档对比分析。

---

## 1. 项目目标

- 上传 PDF / Markdown 文档，自动切分并存入向量库
- 基于 RAG 的问答：检索 → 拼接上下文 → 调用 LLM 生成回答
- 答案附带「引用来源」：明示出自哪个文档/哪一段
- 通过 Re-ranking 提升 Top-K 检索的准确率
- 支持多文档对比分析（同一问题对多个文档分别检索后合并回答）
- 完善的错误处理、加载状态、空结果提示
- 使用 shadcn/ui + Tailwind 打造清爽 UI

> 本计划 M1~M8 的能力将按里程碑顺序实现，本次仅先交付**项目脚手架**（可启动的最小骨架）。

---

## 2. 技术选型

### 2.1 前端

- **框架**：React 18 + TypeScript + Vite
- **样式**：Tailwind CSS + shadcn/ui（基于 Radix UI）
- **路由**：React Router v6
- **状态管理**：React Query（请求/缓存）+ Zustand（轻量全局）
- **HTTP**：Axios（统一 baseURL、拦截器）
- **Markdown 渲染**：react-markdown + remark-gfm（M3+ 展示答案）

### 2.2 后端

- **语言/框架**：Python 3.11 + FastAPI（异步、高性能、自带 OpenAPI 文档）
- **ASGI 服务器**：Uvicorn
- **文档解析**：
  - PDF：`pypdf`（轻量、纯 Python，无系统依赖）
  - Markdown：`markdown` + 自定义文本提取
- **文本分割**：`LangChain` 的 `RecursiveCharacterTextSplitter`
- **Embedding**：OpenAI 兼容接口（默认 `text-embedding-3-small`，可通过环境变量切换）
- **向量库**：Chroma（嵌入式模式，持久化到本地目录 `data/chroma`）
- **Re-ranking**（M5）：BGE-Reranker（`BAAI/bge-reranker-base`，本地 `sentence-transformers` 推理）或 Cohere Rerank（API 二选一，默认本地）
- **LLM**：OpenAI 兼容 Chat Completions（默认 `gpt-4o-mini`，可配置为 DeepSeek / 智谱 / Ollama 等）
- **配置管理**：`pydantic-settings` + `.env`

### 2.3 工程化

- **前后端单体仓库**：根目录 `doc-analysis-rag/`
  - `frontend/`：Vite + React
  - `backend/`：FastAPI
- **一键启动**：根目录 `package.json` 提供 `npm run dev`，用 `concurrently` 同时启动前后端
- **依赖管理**：`frontend` 用 npm；`backend` 用 pip + `requirements.txt`（脚手架阶段，后续补 `pyproject.toml`）
- **CORS**：后端开启 `http://localhost:5173`

### 2.4 目录结构（目标态）

```
doc-analysis-rag/
├── PLAN.md
├── README.md
├── package.json              # 一键启动
├── .gitignore
├── frontend/
│   ├── package.json
│   ├── vite.config.ts
│   ├── tailwind.config.js
│   ├── postcss.config.js
│   ├── tsconfig.json
│   ├── index.html
│   └── src/
│       ├── main.tsx
│       ├── App.tsx
│       ├── index.css
│       ├── lib/
│       │   ├── api.ts
│       │   └── utils.ts
│       ├── components/
│       │   └── ui/            # shadcn/ui 生成位置
│       ├── pages/
│       │   ├── Home.tsx
│       │   ├── Upload.tsx
│       │   └── Chat.tsx
│       └── routes.tsx
└── backend/
    ├── requirements.txt
    ├── .env.example
    └── app/
        ├── main.py           # FastAPI 入口
        ├── api/
        │   └── health.py
        ├── core/
        │   ├── config.py
        │   └── cors.py
        └── services/         # M2+ 填充
```

---

## 3. 里程碑拆分（与需求 M1~M8 一一对应）

| 里程碑 | 名称               | 关键交付                                                                |
| ------ | ------------------ | ----------------------------------------------------------------------- |
| M0     | 项目脚手架         | 前端 Vite + React + TS + Tailwind；后端 FastAPI + /health；一键启动     |
| M1     | 文件上传 + 切分    | `/api/upload` 支持 PDF/MD；解析为文本；`RecursiveCharacterTextSplitter` |
| M2     | Embedding + Chroma | `/api/ingest` 调用 Embedding；写入 Chroma 持久化目录；`/api/documents`  |
| M3     | RAG 主链路         | `/api/chat` 检索 Top-K → 拼 Prompt → LLM → 流式/非流式返回              |
| M4     | 引用来源           | 检索结果附带 `source`/`chunk_id`/`page`/`score`；前端可点击跳转高亮     |
| M5     | Re-ranking 提准    | 检索后用 BGE-Reranker 重排；保留 Top-N；记录 rerank 前后分数            |
| M6     | 多文档对比         | 前端多选文档 → `/api/compare` 并行检索各库 → LLM 横向对比输出           |
| M7     | 错误/加载/空态     | 前端：spinner、skeleton、empty state；后端：统一异常结构 + 友好提示     |
| M8     | UI 美化            | 接入 shadcn/ui；主题（亮/暗）；侧边栏文档列表；问答区卡片化             |

---

## 4. 运行方式（脚手架阶段已可用，后续里程碑持续补齐）

### 4.1 一次性准备

```bash
# 进入项目
cd /Users/xinao/Desktop/ai-project/doc-analysis-rag

# 后端依赖
cd backend
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
cd ..

# 前端依赖
cd frontend
npm install
cd ..
```

> 根目录已提供 `npm run setup`，可一键完成上述两步。

### 4.2 启动开发环境

```bash
# 在项目根目录
npm run dev
```

该命令会：

- 启动后端 FastAPI：`http://localhost:8000`（提供 `/health`、`/docs`）
- 启动前端 Vite：`http://localhost:5173`
- 前端通过 Vite 代理 `/api/*` → `http://localhost:8000`

### 4.3 验证

- 浏览器访问 `http://localhost:5173` 看到首页
- 浏览器访问 `http://localhost:8000/health` 返回 `{"status":"ok"}`
- 浏览器访问 `http://localhost:8000/docs` 看到 OpenAPI 文档

---

## 5. 后续里程碑的关键设计要点（预览）

### 5.1 M1 上传与切分

- 接口：`POST /api/upload`（multipart）
- 切分参数：`chunk_size=800`，`chunk_overlap=120`
- 文件落地：`data/uploads/<doc_id>.<ext>`；元数据存 `data/meta/documents.json`

### 5.2 M2 向量库

- Chroma 集合：`docs`（持久化 `data/chroma`）
- Embedding 维度由模型决定；元数据字段：`source`、`doc_id`、`chunk_index`、`page`

### 5.3 M3 RAG 主链路

- Prompt 模板：系统提示 + 上下文（带编号）+ 用户问题
- 要求模型**只基于上下文**作答，必要时回答「未找到相关信息」

### 5.4 M4 引用

- 后端返回 `answer` + `citations: [{doc_id, source, chunk_index, score, snippet}]`
- 前端在每条引用上展示文件名 + 片段，点击可滚动定位

### 5.5 M5 Re-ranking

- 检索阶段取 Top-20，rerank 后保留 Top-5
- 启用开关：`RERANK_ENABLED=true`（默认本地模型，必要时降级为关闭）

### 5.6 M6 多文档对比

- `/api/compare`：body 包含 `doc_ids[]` + `question`
- 对每个 doc 独立检索 → 汇总成对照表 → LLM 输出对比结论

### 5.7 M7 容错

- 后端：统一异常处理器（`AppException` + `code/message`）
- 前端：Axios 拦截器 → toast；React Query `isLoading` / `isError`；空结果专属组件

### 5.8 M8 UI

- shadcn 初始化 → 选 `button/card/input/dialog/toast/tabs/skeleton`
- 主题：`class="dark"` 切换；侧边栏文档列表 + 主区聊天面板

---

## 6. 当前阶段交付（M0 脚手架）

本次只落地 M0：

1. 根目录一键启动脚本
2. 前端可访问（Vite 默认首页 + 一个健康检查按钮演示前后端联通）
3. 后端 `/health` 可访问；`/docs` 可访问
4. 目录结构与占位文件就位，便于 M1 直接填充

> M1 起，每完成一个里程碑再走一轮「计划 → 实现 → 自检 → 提交」。
