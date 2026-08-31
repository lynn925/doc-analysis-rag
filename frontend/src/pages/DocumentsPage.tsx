// 文档列表页（M1 + M8 dark + skeleton）
import { useEffect, useState } from "react";
import {
  deleteDocument,
  getDocument,
  listDocuments,
  type Chunk,
  type DocumentMeta,
} from "@/lib/api";
import { DocumentListSkeleton } from "@/components/Skeleton";

interface DocumentsPageProps {
  refreshKey: number;
}

/** 长文本阈值（chars）：超过此长度的 chunk 默认折叠 */
const LONG_CHUNK_THRESHOLD = 300;
/** 默认折叠时展示的字符数 */
const COLLAPSED_PREVIEW_CHARS = 300;
/** 默认每个文档展示的 chunk 数量上限（更多时显示「查看全部」按钮） */
const DEFAULT_VISIBLE_CHUNKS = 10;

/**
 * 文档列表（M1）
 *
 * 功能：
 * - 列出所有上传过的文档
 * - 点击展开查看 chunks：默认完整展示前 N 个 + 「查看全部」按钮
 * - 单 chunk：超长文本支持「展开/收起」
 * - 删除按钮（含确认）
 */
export function DocumentsPage({ refreshKey }: DocumentsPageProps) {
  const [items, setItems] = useState<DocumentMeta[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string>("");
  const [openId, setOpenId] = useState<string | null>(null);
  const [chunks, setChunks] = useState<Record<string, Chunk[]>>({});
  const [loadingChunks, setLoadingChunks] = useState<string | null>(null);

  // 每个 chunk 的展开状态：key = `${docId}-${chunkIndex}`
  const [expandedChunks, setExpandedChunks] = useState<Set<string>>(new Set());
  // 每个文档是否展开全部 chunks（超过 DEFAULT_VISIBLE_CHUNKS 时用）
  const [showAllMap, setShowAllMap] = useState<Record<string, boolean>>({});

  // 加载列表
  async function load() {
    setLoading(true);
    setError("");
    try {
      const res = await listDocuments();
      setItems(res.items);
    } catch (e) {
      // 拦截器已统一处理 axios 错误，直接取 message
      setError(e instanceof Error ? e.message : "加载失败");
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, [refreshKey]);

  // 展开文档：按需加载 chunks
  async function toggleExpand(id: string) {
    if (openId === id) {
      setOpenId(null);
      return;
    }
    setOpenId(id);
    if (!chunks[id]) {
      setLoadingChunks(id);
      try {
        const detail = await getDocument(id);
        setChunks((prev) => ({ ...prev, [id]: detail.chunks }));
      } catch (e) {
        setError(e instanceof Error ? e.message : "加载 chunks 失败");
      } finally {
        setLoadingChunks(null);
      }
    }
  }

  // 切换单个 chunk 的展开状态
  function toggleChunkExpand(docId: string, chunkIndex: number) {
    const key = `${docId}-${chunkIndex}`;
    setExpandedChunks((prev) => {
      const next = new Set(prev);
      if (next.has(key)) next.delete(key);
      else next.add(key);
      return next;
    });
  }

  // 切换「查看全部」
  function toggleShowAll(docId: string) {
    setShowAllMap((prev) => ({ ...prev, [docId]: !prev[docId] }));
  }

  // 删除（含确认）
  async function onDelete(id: string, name: string) {
    if (!confirm(`确定删除「${name}」？此操作不可撤销。`)) return;
    try {
      await deleteDocument(id);
      setItems((prev) => prev.filter((it) => it.doc_id !== id));
      if (openId === id) setOpenId(null);
    } catch (e) {
      alert(e instanceof Error ? e.message : "删除失败");
    }
  }

  if (loading) {
    return (
      <div className="max-w-3xl mx-auto px-6 py-10 space-y-3">
        <h2 className="text-xl font-semibold text-foreground">
          文档列表 <span className="text-sm text-muted-foreground">…</span>
        </h2>
        <DocumentListSkeleton count={3} />
      </div>
    );
  }
  if (error) {
    return (
      <div className="max-w-3xl mx-auto px-6 py-10">
        <div className="border border-red-200 dark:border-red-800 bg-red-50 dark:bg-red-950 rounded-lg p-4 text-sm text-red-800 dark:text-red-200">
          ✗ {error}
          <button
            onClick={load}
            className="ml-3 text-xs underline"
          >
            重试
          </button>
        </div>
      </div>
    );
  }
  if (items.length === 0) {
    return (
      <div className="max-w-3xl mx-auto px-6 py-16 text-center text-muted-foreground">
        <div className="text-5xl mb-3">📭</div>
        <p className="text-sm">还没有上传任何文档</p>
        <p className="text-xs mt-1">
          去「上传文档」tab 添加你的第一个 PDF 或 Markdown
        </p>
      </div>
    );
  }

  return (
    <div className="max-w-3xl mx-auto px-6 py-10 space-y-3">
      <div className="flex items-center justify-between">
        <h2 className="text-xl font-semibold text-foreground">
          文档列表{" "}
          <span className="text-sm text-muted-foreground">
            ({items.length})
          </span>
        </h2>
        <button
          onClick={load}
          className="text-xs text-muted-foreground hover:text-foreground transition-colors"
        >
          ↻ 刷新
        </button>
      </div>

      {items.map((doc) => {
        const isOpen = openId === doc.doc_id;
        const docChunks = chunks[doc.doc_id];
        const isLoadingThis = loadingChunks === doc.doc_id;
        const showAll = showAllMap[doc.doc_id] ?? false;
        const visibleCount = showAll
          ? (docChunks?.length ?? 0)
          : DEFAULT_VISIBLE_CHUNKS;
        const hiddenCount = (docChunks?.length ?? 0) - visibleCount;

        return (
          <div
            key={doc.doc_id}
            className="border border-border rounded-lg bg-white overflow-hidden"
          >
            {/* 文档头部 */}
            <div className="p-4 flex items-center gap-3">
              <button
                onClick={() => void toggleExpand(doc.doc_id)}
                className="flex-1 text-left min-w-0"
              >
                <div className="flex items-center gap-2">
                  <span className="text-lg">
                    {doc.ext === ".pdf" ? "📕" : "📘"}
                  </span>
                  <span className="font-medium truncate">{doc.name}</span>
                </div>
                <div className="mt-1 flex gap-3 text-xs text-muted-foreground">
                  <span>{(doc.size / 1024).toFixed(1)} KB</span>
                  <span>{doc.page_count} 页</span>
                  <span>
                    <b className="text-foreground">{doc.chunk_count}</b> chunks
                  </span>
                  <span>{new Date(doc.uploaded_at).toLocaleString()}</span>
                </div>
              </button>
              <button
                onClick={() => void onDelete(doc.doc_id, doc.name)}
                className="text-xs text-red-600 dark:text-red-400 hover:underline shrink-0"
              >
                删除
              </button>
            </div>

            {/* Chunks 列表 */}
            {isOpen && (
              <div className="border-t border-border bg-muted/30 p-4">
                {isLoadingThis && (
                  <p className="text-xs text-muted-foreground">加载 chunks…</p>
                )}
                {docChunks && (
                  <div className="space-y-2">
                    {/* 顶部摘要 + 查看全部按钮 */}
                    <div className="flex items-center justify-between mb-2">
                      <p className="text-xs text-muted-foreground">
                        共 {docChunks.length} 个 chunk
                        {!showAll &&
                          docChunks.length > DEFAULT_VISIBLE_CHUNKS && (
                            <>（默认展示前 {DEFAULT_VISIBLE_CHUNKS} 个）</>
                          )}
                      </p>
                      {docChunks.length > DEFAULT_VISIBLE_CHUNKS && (
                        <button
                          onClick={() => toggleShowAll(doc.doc_id)}
                          className="text-xs text-primary hover:underline"
                        >
                          {showAll
                            ? "收起多余 chunks"
                            : `查看全部 ${docChunks.length} 个 →`}
                        </button>
                      )}
                    </div>

                    {docChunks.slice(0, visibleCount).map((c) => {
                      const key = `${doc.doc_id}-${c.index}`;
                      const isExpanded = expandedChunks.has(key);
                      const isLong = c.text.length > LONG_CHUNK_THRESHOLD;
                      // 折叠时只展示前 N 个字符 + 省略号
                      const displayText =
                        isLong && !isExpanded
                          ? c.text.slice(0, COLLAPSED_PREVIEW_CHARS) + "…"
                          : c.text;

                      return (
                        <div
                          key={c.index}
                          className="bg-card border border-border rounded p-3 text-xs"
                        >
                          <div className="flex items-center justify-between text-muted-foreground mb-1.5">
                            <span>
                              #{c.index} · page {c.metadata.page}
                            </span>
                            <span>{c.text.length} chars</span>
                          </div>
                          {/* whitespace-pre-wrap 保留换行，不强制截断 */}
                          <p className="text-foreground whitespace-pre-wrap leading-relaxed">
                            {displayText}
                          </p>
                          {/* 长文本显示展开/收起按钮 */}
                          {isLong && (
                            <button
                              onClick={() =>
                                toggleChunkExpand(doc.doc_id, c.index)
                              }
                              className="mt-2 text-primary hover:underline"
                            >
                              {isExpanded ? "↑ 收起" : "↓ 展开全文"}
                            </button>
                          )}
                        </div>
                      );
                    })}

                    {hiddenCount > 0 && !showAll && (
                      <p className="text-xs text-muted-foreground text-center pt-2">
                        还有 {hiddenCount} 个 chunk 未展示
                      </p>
                    )}
                  </div>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}
