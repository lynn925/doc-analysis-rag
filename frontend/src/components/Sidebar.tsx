// M8: 侧边栏（文档列表 + 主题切换 + 当前页提示）
import { useEffect, useState } from "react";
import { deleteDocument, DocumentMeta, listDocuments } from "@/lib/api";
import { SidebarSkeleton } from "./Skeleton";
import { useToast } from "./Toast";

interface SidebarProps {
  /** 当前 tab 高亮（侧边栏用 "文档" tab 展开折叠） */
  activeTab: string;
  /** 点击某个文档 → 跳到 chat 页并预选该文档 */
  onSelectDoc?: (docId: string) => void;
  /** 触发刷新（父组件加 refreshKey 后传过来）*/
  refreshKey: number;
  /** 折叠状态 */
  collapsed: boolean;
  onToggleCollapsed: () => void;
}

/**
 * 左侧常驻栏。
 * - 顶部：Logo / 标题
 * - 中部：文档列表（支持点击跳到 Chat 并预选）
 * - 底部：当前页指示
 */
export function Sidebar({
  activeTab,
  onSelectDoc,
  refreshKey,
  collapsed,
  onToggleCollapsed,
}: SidebarProps) {
  const [docs, setDocs] = useState<DocumentMeta[]>([]);
  const [loading, setLoading] = useState(true);
  const toast = useToast();

  async function load() {
    setLoading(true);
    try {
      const res = await listDocuments();
      setDocs(res.items);
    } catch (e) {
      // 拦截器已弹 toast，这里只 log
      console.error("Sidebar load failed:", e);
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, [refreshKey]);

  async function onDelete(e: React.MouseEvent, id: string, name: string) {
    e.stopPropagation();
    if (!confirm(`确定删除「${name}」？`)) return;
    try {
      await deleteDocument(id);
      setDocs((prev) => prev.filter((d) => d.doc_id !== id));
      toast.success(`已删除「${name}」`);
    } catch (err) {
      const msg = err instanceof Error ? err.message : "删除失败";
      toast.error(msg);
    }
  }

  if (collapsed) {
    return (
      <aside className="w-12 border-r border-border bg-card flex flex-col items-center py-3">
        <button
          onClick={onToggleCollapsed}
          className="w-8 h-8 rounded hover:bg-accent text-foreground"
          title="展开侧边栏"
        >
          →
        </button>
        <div className="mt-3 text-xs text-muted-foreground">📚</div>
      </aside>
    );
  }

  return (
    <aside className="w-60 border-r border-border bg-card flex flex-col shrink-0 animate-slide-in-right">
      {/* Header */}
      <div className="flex items-center justify-between px-3 py-2.5 border-b border-border">
        <span className="text-xs font-medium text-muted-foreground tracking-wide">
          📚 文档库
        </span>
        <button
          onClick={onToggleCollapsed}
          className="w-6 h-6 rounded hover:bg-accent text-muted-foreground text-xs"
          title="折叠侧边栏"
        >
          ←
        </button>
      </div>

      {/* 文档列表 */}
      <div className="flex-1 overflow-y-auto scrollbar-thin p-2 space-y-1">
        {loading ? (
          <SidebarSkeleton />
        ) : docs.length === 0 ? (
          <p className="text-xs text-muted-foreground px-2 py-4 text-center">
            暂无文档
          </p>
        ) : (
          docs.map((d) => (
            <div
              key={d.doc_id}
              onClick={() => onSelectDoc?.(d.doc_id)}
              className={`group flex items-center gap-1.5 px-2 py-1.5 rounded cursor-pointer hover:bg-accent ${
                activeTab === "chat" ? "" : ""
              }`}
              title={d.name}
            >
              <span className="text-sm shrink-0">
                {d.ext === ".pdf" ? "📕" : "📘"}
              </span>
              <div className="flex-1 min-w-0">
                <div className="text-xs text-foreground truncate">{d.name}</div>
                <div className="text-[10px] text-muted-foreground">
                  {d.chunk_count} chunks
                </div>
              </div>
              <button
                onClick={(e) => void onDelete(e, d.doc_id, d.name)}
                className="opacity-0 group-hover:opacity-100 text-muted-foreground hover:text-red-600 text-xs shrink-0"
                title="删除"
              >
                ✕
              </button>
            </div>
          ))
        )}
      </div>

      {/* Footer */}
      <div className="px-3 py-2 border-t border-border text-[10px] text-muted-foreground">
        当前页：
        <span className="text-foreground">
          {activeTab === "upload"
            ? "上传"
            : activeTab === "documents"
              ? "文档"
              : "问答"}
        </span>
      </div>
    </aside>
  );
}
