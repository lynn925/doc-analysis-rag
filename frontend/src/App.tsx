import { useEffect, useState } from "react";
import {
  getHealth,
  listDocuments,
  onApiError,
  type ApiErrorEvent,
} from "@/lib/api";
import { Nav, type Tab } from "@/components/Nav";
import { ThemeToggle } from "@/components/ThemeToggle";
import { Sidebar } from "@/components/Sidebar";
import { ToastProvider, useToast } from "@/components/Toast";
import { UploadPage } from "@/pages/UploadPage";
import { DocumentsPage } from "@/pages/DocumentsPage";
import { ChatPage } from "@/pages/ChatPage";

/**
 * 应用根组件（M8：侧边栏 + 主题切换 + dark mode）
 *
 * 结构：
 *   ├─ <ToastProvider>
 *   │   └─ 横向布局：
 *   │       ├─ <Sidebar>（常驻，可折叠）
 *   │       └─ 主区（Header + Nav + Tab 内容）
 */
export default function App() {
  return (
    <ToastProvider>
      <AppInner />
    </ToastProvider>
  );
}

function AppInner() {
  const [tab, setTab] = useState<Tab>("upload");
  const [health, setHealth] = useState<string>("checking...");
  const [stage, setStage] = useState<string>("-");
  const [error, setError] = useState<string>("");
  const [refreshKey, setRefreshKey] = useState(0);
  const [docCount, setDocCount] = useState(0);
  const [backendOffline, setBackendOffline] = useState(false);
  // M8: 侧边栏折叠 + 选中文档（点击侧边栏 → 切到 chat 并预选）
  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [selectedDocId, setSelectedDocId] = useState<string | null>(null);

  const toast = useToast();

  useEffect(() => {
    getHealth()
      .then((d) => {
        setHealth(d.status);
        setStage(d.stage);
        setError("");
        setBackendOffline(false);
      })
      .catch((e) => {
        setError(String(e));
        setBackendOffline(true);
      });
  }, []);

  useEffect(() => {
    return onApiError((e: ApiErrorEvent) => {
      if (e.kind === "network") return;
      const toastKind =
        e.kind === "auth" || e.kind === "rate_limit" || e.kind === "forbidden"
          ? "warning"
          : e.kind === "validation"
            ? "warning"
            : "error";
      toast.show(toastKind, e.message, 5000);
    });
  }, [toast]);

  useEffect(() => {
    if (tab !== "documents") return;
    listDocuments()
      .then((d) => setDocCount(d.total))
      .catch(() => {});
  }, [tab, refreshKey]);

  // 侧边栏点击文档 → 跳到 chat 并预选
  function handleSidebarSelectDoc(docId: string) {
    setSelectedDocId(docId);
    setTab("chat");
  }

  return (
    <div className="min-h-screen bg-background text-foreground flex">
      {/* M8: 侧边栏 */}
      <Sidebar
        activeTab={tab}
        refreshKey={refreshKey}
        collapsed={sidebarCollapsed}
        onToggleCollapsed={() => setSidebarCollapsed((c) => !c)}
        onSelectDoc={handleSidebarSelectDoc}
      />

      {/* 主区 */}
      <div className="flex-1 flex flex-col min-w-0">
        {/* 后端断连横幅（M7） */}
        {backendOffline && (
          <div className="bg-red-50 dark:bg-red-950 border-b border-red-200 dark:border-red-800 text-red-800 dark:text-red-200 text-xs px-6 py-2 text-center">
            ⚠️ 后端无响应 — 请确认{" "}
            <code className="font-mono">http://localhost:8010</code> 正在运行
          </div>
        )}

        {/* Header */}
        <header className="bg-card border-b border-border">
          <div className="max-w-5xl mx-auto px-6 py-4 flex items-center justify-between">
            <div>
              <h1 className="text-xl font-semibold text-foreground">
                文档智能分析工具
              </h1>
              <p className="text-xs text-muted-foreground">
                Doc Analysis RAG · M8 UI 美化
              </p>
            </div>
            <div className="flex items-center gap-4">
              {/* M8: 主题切换按钮 */}
              <ThemeToggle />
              <div className="text-right text-xs space-y-0.5">
                <div>
                  <span className="text-muted-foreground mr-2">后端</span>
                  <span
                    className={
                      error
                        ? "text-red-600 font-medium"
                        : "text-green-600 font-medium"
                    }
                  >
                    {error ? `✗ ${error}` : `✓ ${health} · ${stage}`}
                  </span>
                </div>
                <div>
                  <span className="text-muted-foreground mr-2">前端</span>
                  <span className="text-green-600 font-medium">
                    ✓ Vite :{location.port}
                  </span>
                </div>
              </div>
            </div>
          </div>
        </header>

        <Nav
          current={tab}
          onChange={setTab}
          docCount={docCount}
        />

        {/* Tab 内容 */}
        <main className="flex-1">
          {tab === "upload" && (
            <UploadPage
              onUploaded={() => {
                setRefreshKey((k) => k + 1);
                setTab("documents");
              }}
            />
          )}
          {tab === "documents" && <DocumentsPage refreshKey={refreshKey} />}
          {tab === "chat" && (
            <ChatPage
              preSelectedDocId={selectedDocId}
              onConsumePreSelect={() => setSelectedDocId(null)}
            />
          )}
        </main>
      </div>
    </div>
  );
}
