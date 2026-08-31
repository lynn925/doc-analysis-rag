// Toast 组件（M7）：轻量级通知，无第三方依赖
// 用法：在 App.tsx 顶层包 <ToastProvider>，子组件里调 useToast().show("error", "...")
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useRef,
  useState,
  type ReactNode,
} from "react";

export type ToastKind = "success" | "error" | "info" | "warning";

interface ToastItem {
  id: number;
  kind: ToastKind;
  message: string;
  /** 自动消失时间（ms），0 表示不自动消失 */
  duration?: number;
}

interface ToastContextValue {
  /** 弹出一条 toast（默认 4s 自动消失） */
  show: (kind: ToastKind, message: string, duration?: number) => void;
  /** 便捷方法 */
  success: (msg: string) => void;
  error: (msg: string) => void;
  info: (msg: string) => void;
  warning: (msg: string) => void;
}

const ToastContext = createContext<ToastContextValue | null>(null);

const KIND_STYLES: Record<
  ToastKind,
  { bar: string; bg: string; icon: string }
> = {
  success: { bar: "bg-green-500", bg: "bg-card", icon: "✓" },
  error: { bar: "bg-red-500", bg: "bg-card", icon: "✗" },
  info: { bar: "bg-blue-500", bg: "bg-card", icon: "ℹ" },
  warning: { bar: "bg-amber-500", bg: "bg-card", icon: "⚠" },
};

export function ToastProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<ToastItem[]>([]);
  const idRef = useRef(0);

  const dismiss = useCallback((id: number) => {
    setItems((prev) => prev.filter((it) => it.id !== id));
  }, []);

  const show = useCallback(
    (kind: ToastKind, message: string, duration: number = 4000) => {
      const id = ++idRef.current;
      setItems((prev) => [...prev, { id, kind, message, duration }]);
      if (duration > 0) {
        setTimeout(() => dismiss(id), duration);
      }
    },
    [dismiss],
  );

  const value: ToastContextValue = {
    show,
    success: (m) => show("success", m),
    error: (m) => show("error", m),
    info: (m) => show("info", m),
    warning: (m) => show("warning", m),
  };

  return (
    <ToastContext.Provider value={value}>
      {children}
      <ToastViewport
        items={items}
        onDismiss={dismiss}
      />
    </ToastContext.Provider>
  );
}

function ToastViewport({
  items,
  onDismiss,
}: {
  items: ToastItem[];
  onDismiss: (id: number) => void;
}) {
  return (
    <div className="fixed top-4 right-4 z-50 space-y-2 max-w-sm pointer-events-none">
      {items.map((it) => (
        <ToastCard
          key={it.id}
          item={it}
          onDismiss={onDismiss}
        />
      ))}
    </div>
  );
}

function ToastCard({
  item,
  onDismiss,
}: {
  item: ToastItem;
  onDismiss: (id: number) => void;
}) {
  // 进入动画：右侧滑入
  const [entered, setEntered] = useState(false);
  useEffect(() => {
    // 下一帧再加 class，触发 transition
    requestAnimationFrame(() => setEntered(true));
  }, []);

  const style = KIND_STYLES[item.kind];
  return (
    <div
      onClick={() => onDismiss(item.id)}
      className={`pointer-events-auto flex items-start gap-2 px-3 py-2 ${style.bg} border border-border rounded shadow-md cursor-pointer transition-all duration-200 ${
        entered ? "translate-x-0 opacity-100" : "translate-x-4 opacity-0"
      }`}
      role="alert"
    >
      <span
        className={`shrink-0 w-5 h-5 flex items-center justify-center rounded-full text-white text-xs ${style.bar}`}
      >
        {style.icon}
      </span>
      <span className="text-sm text-card-foreground flex-1 whitespace-pre-wrap">
        {item.message}
      </span>
    </div>
  );
}

/** 在子组件中获取 toast API。需要在 ToastProvider 内使用。 */
export function useToast(): ToastContextValue {
  const ctx = useContext(ToastContext);
  if (!ctx) {
    // 兜底：没 Provider 时用 console，不抛错（避免单页挂掉）
    return {
      show: () => {},
      success: () => {},
      error: (m) => console.error("[toast]", m),
      info: (m) => console.info("[toast]", m),
      warning: (m) => console.warn("[toast]", m),
    };
  }
  return ctx;
}
