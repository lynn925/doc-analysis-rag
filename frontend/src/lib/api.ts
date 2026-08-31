// Axios 实例 + 类型定义（M7：增强错误处理 + toast 事件总线）

import axios, { AxiosError } from "axios";

// 通过 Vite 代理转发：所有 /api/* 请求都会到后端 http://localhost:8000
// 详见 vite.config.ts 的 server.proxy
export const http = axios.create({
  baseURL: "/api",
  timeout: 60_000, // 60s：上传/解析大文档可能较慢
});

// ====== M7: API 错误事件总线 ======
// 为什么需要事件总线？
// - api.ts 不应直接依赖 Toast 组件（避免循环依赖 + 单元测试不便）
// - 调用方可以选择性 toast / 显示在消息流 / 忽略

export type ApiErrorKind =
  | "network"
  | "auth"
  | "forbidden"
  | "not_found"
  | "rate_limit"
  | "timeout"
  | "validation"
  | "server"
  | "unknown";

export interface ApiErrorEvent {
  kind: ApiErrorKind;
  message: string;
  status?: number;
  code?: string; // 后端 AppException.code
  raw?: unknown;
  /** 该 URL + method，避免重复弹同一个 toast */
  dedupeKey: string;
}

type ApiErrorListener = (e: ApiErrorEvent) => void;
const errorListeners = new Set<ApiErrorListener>();

export function onApiError(fn: ApiErrorListener): () => void {
  errorListeners.add(fn);
  return () => errorListeners.delete(fn);
}

function emitApiError(e: ApiErrorEvent) {
  for (const fn of errorListeners) {
    try {
      fn(e);
    } catch {
      /* listener 异常不影响主流程 */
    }
  }
}

/**
 * 把 axios 错误归一为 {kind, message, code, status}。
 * 兼容：
 * - M7 标准错误：{code, message, detail}
 * - 老 HTTPException 错误：{detail: string | [...]}
 * - 网络错误 / Vite 代理封装的 500
 */
function classifyAxiosError(err: AxiosError): ApiErrorEvent {
  const url = err.config?.url ?? "?";
  const method = (err.config?.method ?? "get").toUpperCase();
  const dedupeKey = `${method} ${url}`;

  // 网络层错误
  if (err.code === "ERR_NETWORK" || err.code === "ECONNABORTED") {
    return {
      kind: err.code === "ECONNABORTED" ? "timeout" : "network",
      message:
        err.code === "ECONNABORTED"
          ? "请求超时，请稍后重试"
          : "无法连接到后端（请确认 http://localhost:8000 正在运行）",
      dedupeKey,
    };
  }

  const status = err.response?.status;
  const data = err.response?.data as any;

  // M7 标准错误结构：{code, message, detail}
  if (data && typeof data === "object" && "code" in data && "message" in data) {
    const code = String(data.code);
    let kind: ApiErrorKind = "server";
    if (code.startsWith("llm_auth") || code.includes("auth")) kind = "auth";
    else if (code.includes("rate") || code.includes("429")) kind = "rate_limit";
    else if (code.includes("timeout")) kind = "timeout";
    else if (code.includes("not_found")) kind = "not_found";
    else if (code.includes("bad_request") || code.startsWith("upload_"))
      kind = "validation";
    return {
      kind,
      message: String(data.message),
      status,
      code,
      raw: data,
      dedupeKey,
    };
  }

  // FastAPI 老格式：{detail: string | [...]}
  if (data && typeof data === "object" && "detail" in data) {
    const d = data.detail;
    let msg = "请求失败";
    if (typeof d === "string") msg = d;
    else if (
      Array.isArray(d) &&
      d.length &&
      typeof d[0] === "object" &&
      "msg" in d[0]
    ) {
      const first = d[0] as { msg: string; loc?: unknown[] };
      msg = `${first.msg}${first.loc ? ` (${(first.loc as string[]).join(".")})` : ""}`;
    }
    return {
      kind:
        status === 404
          ? "not_found"
          : status === 401
            ? "auth"
            : status === 403
              ? "forbidden"
              : status === 429
                ? "rate_limit"
                : status === 422
                  ? "validation"
                  : "server",
      message: msg,
      status,
      raw: data,
      dedupeKey,
    };
  }

  // Vite 代理把"连接被拒"包成 500 + 空 body
  if (
    status === 500 &&
    (!data || (typeof data === "object" && Object.keys(data).length === 0))
  ) {
    return {
      kind: "network",
      message: "后端无响应（请确认后端服务已启动）",
      status,
      dedupeKey,
    };
  }

  // 兜底
  return {
    kind: "unknown",
    message: err.message || `请求失败（HTTP ${status ?? "未知"}）`,
    status,
    dedupeKey,
  };
}

http.interceptors.response.use(
  (resp) => resp,
  (err: AxiosError) => {
    // 请求被主动取消 → 抛原错误，调用方自行决定
    if (axios.isCancel(err)) throw err;

    const apiErr = classifyAxiosError(err);
    emitApiError(apiErr);
    throw new Error(apiErr.message);
  },
);

// ====== 类型定义（与后端 Pydantic 模型保持一致）======

/** 单条文档元数据 */
export interface DocumentMeta {
  doc_id: string;
  name: string;
  ext: string;
  size: number;
  page_count: number;
  chunk_count: number;
  uploaded_at: string;
  storage_path: string;
  chunks_path: string;
}

/** 单个 chunk（带元数据） */
export interface Chunk {
  index: number;
  text: string;
  metadata: { page: number };
}

/** /api/documents 响应 */
export interface DocumentList {
  items: DocumentMeta[];
  total: number;
}

/** /api/documents/{id} 响应 */
export interface DocumentDetail {
  meta: DocumentMeta;
  chunks: Chunk[];
}

/** 单条引用（检索到的 chunk + 相似度） */
export interface Citation {
  doc_id: string;
  chunk_index: number;
  page: number;
  source: string;
  text: string;
  score: number;
  similarity: number;
  /** M5: Re-rank 后的分数（cross-encoder logit）。未启用 rerank 时为 null */
  rerank_score: number | null;
}

/** M4: 单个文档的引用贡献统计 */
export interface DocBreakdown {
  doc_id: string;
  source: string;
  count: number;
  top_similarity: number;
}

/** /api/chat 响应 */
export interface ChatResponse {
  answer: string;
  citations: Citation[];
  has_answer: boolean;
  sources: string[];
  doc_breakdown: DocBreakdown[];
}

// ====== API 函数 ======

/** 健康检查（首页用） */
export async function getHealth(): Promise<{
  status: string;
  service: string;
  stage: string;
}> {
  const { data } = await http.get("/health");
  return data;
}

/** 上传文件 */
export async function uploadFile(file: File): Promise<DocumentMeta> {
  const form = new FormData();
  form.append("file", file);
  const { data } = await http.post<DocumentMeta>("/upload", form, {
    headers: { "Content-Type": "multipart/form-data" },
  });
  return data;
}

/** 列出所有文档 */
export async function listDocuments(): Promise<DocumentList> {
  const { data } = await http.get<DocumentList>("/documents");
  return data;
}

/** 获取单个文档详情（含 chunks 预览） */
export async function getDocument(docId: string): Promise<DocumentDetail> {
  const { data } = await http.get<DocumentDetail>(`/documents/${docId}`);
  return data;
}

/** 删除一个文档 */
export async function deleteDocument(
  docId: string,
): Promise<{ deleted: string }> {
  const { data } = await http.delete<{ deleted: string }>(
    `/documents/${docId}`,
  );
  return data;
}

/** RAG 问答（M3 + M4 跨文档） */
export async function chat(
  query: string,
  topK: number = 5,
  docId?: string,
  docIds?: string[],
): Promise<ChatResponse> {
  const body: Record<string, unknown> = {
    query,
    top_k: topK,
  };
  // 兼容单选/多选：docIds 优先
  if (docIds && docIds.length > 0) {
    body.doc_ids = docIds;
  } else if (docId) {
    body.doc_id = docId;
  }
  const { data } = await http.post<ChatResponse>("/chat", body);
  return data;
}
