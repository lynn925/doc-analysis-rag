// 上传页面（M1）：拖拽 + 点选 → 上传 → 显示结果
import { useState, type DragEvent, type ChangeEvent } from "react";
import { uploadFile, type DocumentMeta } from "@/lib/api";
import { cn } from "@/lib/utils";

const ACCEPT = ".pdf,.md,.markdown";
const MAX_MB = 20;

interface UploadPageProps {
  onUploaded?: (meta: DocumentMeta) => void;
}

type Status =
  | { kind: "idle" }
  | { kind: "uploading"; name: string }
  | { kind: "success"; meta: DocumentMeta }
  | { kind: "error"; message: string };

/**
 * 文件上传页（M1）
 *
 * 功能：
 * 1. 拖拽 / 点击选择 PDF 或 Markdown
 * 2. 大小校验（>20MB 拒绝）
 * 3. 上传中显示 loading
 * 4. 成功后展示元数据 + 跳转文档列表
 * 5. 失败显示错误（来自后端 detail 字段）
 */
export function UploadPage({ onUploaded }: UploadPageProps) {
  const [status, setStatus] = useState<Status>({ kind: "idle" });
  const [isDragging, setIsDragging] = useState(false);

  // 真正发起上传的逻辑
  async function handleFile(file: File) {
    // 前端兜底校验：大小
    if (file.size > MAX_MB * 1024 * 1024) {
      setStatus({
        kind: "error",
        message: `文件过大（${(file.size / 1024 / 1024).toFixed(1)}MB），最大 ${MAX_MB}MB`,
      });
      return;
    }
    setStatus({ kind: "uploading", name: file.name });
    try {
      const meta = await uploadFile(file);
      setStatus({ kind: "success", meta });
      onUploaded?.(meta);
    } catch (err: unknown) {
      // 拦截器已把 axios 错误归一为 Error，这里直接取 message
      const msg = err instanceof Error ? err.message : "上传失败";
      setStatus({ kind: "error", message: msg });
    }
  }

  // 拖拽事件（label 元素本身，所以类型用 HTMLLabelElement）
  function onDrop(e: DragEvent<HTMLLabelElement>) {
    e.preventDefault();
    setIsDragging(false);
    const file = e.dataTransfer.files?.[0];
    if (file) void handleFile(file);
  }

  // 点击选择
  function onPick(e: ChangeEvent<HTMLInputElement>) {
    const file = e.target.files?.[0];
    if (file) void handleFile(file);
    e.target.value = ""; // 清空，允许重选同一文件
  }

  const isUploading = status.kind === "uploading";

  return (
    <div className="max-w-3xl mx-auto px-6 py-10 space-y-6">
      <div>
        <h2 className="text-xl font-semibold text-foreground">上传文档</h2>
        <p className="text-sm text-muted-foreground mt-1">
          支持 PDF / Markdown 文件（最大 {MAX_MB}MB）。上传后会自动解析并切分为
          chunks。
        </p>
      </div>

      {/* 拖拽区 */}
      <label
        onDragOver={(e) => {
          e.preventDefault();
          setIsDragging(true);
        }}
        onDragLeave={() => setIsDragging(false)}
        onDrop={onDrop}
        className={cn(
          "block border-2 border-dashed rounded-xl p-12 text-center cursor-pointer transition-colors",
          isDragging
            ? "border-primary bg-primary/10"
            : "border-border bg-muted/30 hover:border-primary hover:bg-muted/50",
          isUploading && "pointer-events-none opacity-60",
        )}
      >
        <input
          type="file"
          accept={ACCEPT}
          onChange={onPick}
          disabled={isUploading}
          className="hidden"
        />
        <div className="text-4xl mb-2">📄</div>
        <p className="text-sm text-foreground font-medium">
          {isUploading
            ? `上传中… ${status.name}`
            : "点击选择，或将文件拖拽到这里"}
        </p>
        <p className="text-xs text-muted-foreground mt-1">
          PDF / MD / Markdown · ≤ {MAX_MB}MB
        </p>
      </label>

      {/* 状态展示 */}
      {status.kind === "success" && (
        <div className="border border-green-200 dark:border-green-800 bg-green-50 dark:bg-green-950 rounded-lg p-4">
          <div className="flex items-center justify-between">
            <p className="text-sm font-medium text-green-800 dark:text-green-200">✓ 上传成功</p>
            <button
              onClick={() => setStatus({ kind: "idle" })}
              className="text-xs text-green-700 dark:text-green-300 hover:underline"
            >
              再传一个
            </button>
          </div>
          <dl className="mt-3 grid grid-cols-2 gap-y-1 text-xs text-green-900 dark:text-green-100">
            <dt className="text-green-700 dark:text-green-300">文件名</dt>
            <dd className="font-mono">{status.meta.name}</dd>
            <dt className="text-green-700 dark:text-green-300">大小</dt>
            <dd>{(status.meta.size / 1024).toFixed(1)} KB</dd>
            <dt className="text-green-700 dark:text-green-300">页数</dt>
            <dd>{status.meta.page_count}</dd>
            <dt className="text-green-700 dark:text-green-300">切分块数</dt>
            <dd className="font-semibold">{status.meta.chunk_count}</dd>
            <dt className="text-green-700 dark:text-green-300">doc_id</dt>
            <dd className="font-mono text-[10px]">{status.meta.doc_id}</dd>
          </dl>
        </div>
      )}

      {status.kind === "error" && (
        <div className="border border-red-200 dark:border-red-800 bg-red-50 dark:bg-red-950 rounded-lg p-4 flex items-start justify-between gap-3">
          <p className="text-sm text-red-800 dark:text-red-200">✗ {status.message}</p>
          <button
            onClick={() => setStatus({ kind: "idle" })}
            className="text-xs text-red-700 dark:text-red-300 hover:underline shrink-0"
          >
            重试
          </button>
        </div>
      )}
    </div>
  );
}
