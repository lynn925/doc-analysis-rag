// 聊天页（M3 + M4 多文档 + M8 dark）
import { FormEvent, useEffect, useRef, useState } from "react";
import {
  chat,
  Citation,
  DocBreakdown,
  DocumentMeta,
  listDocuments,
} from "@/lib/api";
import { Citations } from "@/components/Citations";

interface ChatPageProps {
  /** M8: 侧边栏点过来的文档，预选 */
  preSelectedDocId?: string | null;
  /** 消费掉 preSelectedDocId（避免下次再预选）*/
  onConsumePreSelect?: () => void;
}

/** 单条聊天消息 */
interface Message {
  role: "user" | "assistant";
  content: string;
  citations?: Citation[];
  has_answer?: boolean;
  sources?: string[];
  /** M4: 文档贡献统计 */
  docBreakdown?: DocBreakdown[];
  /** 加载状态（assistant 在生成时） */
  loading?: boolean;
  /** 错误信息 */
  error?: string;
}

/**
 * 把 LLM 回答文本中的 [1] [2] [3] 等引用标记转成可点击的角标。
 *
 * 解析思路：正则匹配 `[N]`，渲染成 button，点击展开对应 citation。
 */
function renderAnswerWithCitations(
  text: string,
  citations: Citation[],
  onCitationClick: (chunkIndex: number) => void,
): React.ReactNode {
  const parts: React.ReactNode[] = [];
  const regex = /\[(\d+)\]/g;
  let lastIndex = 0;
  let match: RegExpExecArray | null;
  let key = 0;
  while ((match = regex.exec(text)) !== null) {
    if (match.index > lastIndex) {
      parts.push(text.slice(lastIndex, match.index));
    }
    const n = Number(match[1]);
    const c = citations[n - 1];
    if (c) {
      parts.push(
        <button
          key={`cite-${key}`}
          type="button"
          onClick={() => onCitationClick(c.chunk_index)}
          className="inline-flex items-center justify-center w-5 h-5 mx-0.5 text-[10px] font-medium text-blue-600 bg-blue-50 border border-blue-200 rounded hover:bg-blue-100 hover:border-blue-400 align-baseline"
          title={`来源：${c.source} · 第 ${c.page} 页 · 相似度 ${(c.similarity * 100).toFixed(1)}%`}
        >
          {n}
        </button>,
      );
    } else {
      parts.push(match[0]);
    }
    lastIndex = match.index + match[0].length;
    key++;
  }
  if (lastIndex < text.length) {
    parts.push(text.slice(lastIndex));
  }
  return parts;
}

/** 文档选择器：多选 chip 形式 */
function DocPicker({
  docs,
  selected,
  onChange,
}: {
  docs: DocumentMeta[];
  selected: Set<string>;
  onChange: (next: Set<string>) => void;
}) {
  if (docs.length === 0) return null;
  const allSelected = selected.size === docs.length;

  function toggle(id: string) {
    const next = new Set(selected);
    if (next.has(id)) next.delete(id);
    else next.add(id);
    onChange(next);
  }

  function selectAll() {
    onChange(allSelected ? new Set() : new Set(docs.map((d) => d.doc_id)));
  }

  return (
    <div className="flex flex-wrap items-center gap-1.5 pb-2 border-b border-border mb-2">
      <span className="text-[10px] text-muted-foreground uppercase tracking-wide mr-1">
        📚 文档范围
      </span>
      <button
        type="button"
        onClick={selectAll}
        className={`text-[11px] px-2 py-0.5 rounded border transition-colors ${
          allSelected
            ? "bg-primary text-primary-foreground border-primary"
            : "bg-card text-muted-foreground border-border hover:border-primary"
        }`}
      >
        {allSelected ? "已选全部" : "全部"}
      </button>
      {selected.size > 0 && !allSelected && (
        <button
          type="button"
          onClick={() => onChange(new Set())}
          className="text-[11px] px-2 py-0.5 rounded border bg-card text-muted-foreground border-border hover:border-foreground transition-colors"
        >
          清空
        </button>
      )}
      {docs.map((d) => {
        const active = selected.has(d.doc_id);
        return (
          <button
            key={d.doc_id}
            type="button"
            onClick={() => toggle(d.doc_id)}
            className={`text-[11px] px-2 py-0.5 rounded border max-w-[200px] truncate transition-colors ${
              active
                ? "bg-primary/10 text-primary border-primary"
                : "bg-card text-muted-foreground border-border hover:border-primary"
            }`}
            title={d.name}
          >
            {d.name}
          </button>
        );
      })}
      <span className="text-[10px] text-muted-foreground ml-auto">
        {selected.size === 0
          ? "默认检索全部文档"
          : `已选 ${selected.size}/${docs.length}`}
      </span>
    </div>
  );
}

export function ChatPage({
  preSelectedDocId = null,
  onConsumePreSelect,
}: ChatPageProps = {}) {
  const [messages, setMessages] = useState<Message[]>([]);
  const [input, setInput] = useState("");
  const [submitting, setSubmitting] = useState(false);
  const scrollRef = useRef<HTMLDivElement>(null);

  // M4: 文档多选状态
  const [docs, setDocs] = useState<DocumentMeta[]>([]);
  const [selectedDocs, setSelectedDocs] = useState<Set<string>>(new Set());

  // 进入页面时拉一次文档列表
  useEffect(() => {
    listDocuments()
      .then((resp) => setDocs(resp.items))
      .catch(() => setDocs([]));
  }, []);

  // M8: 侧边栏选中 → 预选该文档
  useEffect(() => {
    if (preSelectedDocId) {
      setSelectedDocs(new Set([preSelectedDocId]));
      onConsumePreSelect?.();
    }
  }, [preSelectedDocId, onConsumePreSelect]);

  function scrollToBottom() {
    setTimeout(() => {
      scrollRef.current?.scrollTo({
        top: scrollRef.current.scrollHeight,
        behavior: "smooth",
      });
    }, 50);
  }

  async function onSubmit(e: FormEvent) {
    e.preventDefault();
    const q = input.trim();
    if (!q || submitting) return;

    setMessages((prev) => [...prev, { role: "user", content: q }]);
    setInput("");
    setMessages((prev) => [
      ...prev,
      { role: "assistant", content: "", loading: true },
    ]);
    setSubmitting(true);
    scrollToBottom();

    // M4: 把选中的 doc_ids 传给后端
    const docIds = selectedDocs.size > 0 ? Array.from(selectedDocs) : undefined;

    try {
      const resp = await chat(q, 5, undefined, docIds);
      setMessages((prev) => {
        const copy = [...prev];
        copy[copy.length - 1] = {
          role: "assistant",
          content: resp.answer,
          citations: resp.citations,
          has_answer: resp.has_answer,
          sources: resp.sources,
          docBreakdown: resp.doc_breakdown,
        };
        return copy;
      });
      scrollToBottom();
    } catch (err) {
      const msg = err instanceof Error ? err.message : "请求失败";
      setMessages((prev) => {
        const copy = [...prev];
        copy[copy.length - 1] = {
          role: "assistant",
          content: "",
          error: msg,
        };
        return copy;
      });
      scrollToBottom();
    } finally {
      setSubmitting(false);
    }
  }

  function onCitationClick(
    citations: Citation[] | undefined,
    chunkIndex: number,
  ) {
    if (!citations) return;
    const el = document.getElementById(`citation-${chunkIndex}`);
    if (el) {
      el.scrollIntoView({ behavior: "smooth", block: "center" });
      el.classList.add("ring-2", "ring-blue-400");
      setTimeout(() => el.classList.remove("ring-2", "ring-blue-400"), 1500);
    }
  }

  return (
    <div className="max-w-3xl mx-auto px-6 py-6 h-[calc(100vh-180px)] flex flex-col">
      {/* 对话区 */}
      <div
        ref={scrollRef}
        className="flex-1 overflow-y-auto scrollbar-thin space-y-4 pb-4"
      >
        {messages.length === 0 && (
          <div className="text-center text-muted-foreground py-16">
            <div className="text-5xl mb-3">💬</div>
            <p className="text-sm">向文档提问</p>
            <p className="text-xs mt-1">回答会附带引用来源，方便你追溯</p>
          </div>
        )}
        {messages.map((m, i) => (
          <div
            key={i}
            className={`flex ${m.role === "user" ? "justify-end" : "justify-start"}`}
          >
            <div
              className={`max-w-[85%] rounded-lg px-4 py-2.5 ${
                m.role === "user"
                  ? "bg-primary text-primary-foreground"
                  : "bg-card text-card-foreground border border-border"
              }`}
            >
              {m.loading && (
                <div className="flex items-center gap-2 py-2 text-xs text-muted-foreground">
                  <div className="flex gap-1">
                    <span className="w-2 h-2 bg-primary/70 rounded-full animate-bounce" />
                    <span
                      className="w-2 h-2 bg-primary/70 rounded-full animate-bounce"
                      style={{ animationDelay: "0.15s" }}
                    />
                    <span
                      className="w-2 h-2 bg-primary/70 rounded-full animate-bounce"
                      style={{ animationDelay: "0.3s" }}
                    />
                  </div>
                  <span>🔍 正在检索文档…</span>
                </div>
              )}
              {m.error && (
                <p className="text-sm text-red-600 dark:text-red-400">
                  ✗ {m.error}
                </p>
              )}
              {m.role === "user" && m.content && (
                <p className="text-sm whitespace-pre-wrap">{m.content}</p>
              )}
              {m.role === "assistant" && m.content && (
                <div>
                  {!m.has_answer && (
                    <p className="text-xs text-amber-600 dark:text-amber-400 mb-2">
                      ⚠️ 文档中未找到直接相关内容
                    </p>
                  )}
                  <div className="text-sm whitespace-pre-wrap leading-relaxed text-foreground">
                    {renderAnswerWithCitations(
                      m.content,
                      m.citations ?? [],
                      (chunkIndex) => onCitationClick(m.citations, chunkIndex),
                    )}
                  </div>
                </div>
              )}
              {m.role === "assistant" &&
                m.citations &&
                m.citations.length > 0 && (
                  <Citations
                    items={m.citations}
                    sources={m.sources ?? []}
                    docBreakdown={m.docBreakdown}
                  />
                )}
            </div>
          </div>
        ))}
      </div>

      {/* 输入区 */}
      <div className="pt-3 border-t border-border">
        {/* M4: 文档多选器放在输入框上方 */}
        <DocPicker
          docs={docs}
          selected={selectedDocs}
          onChange={setSelectedDocs}
        />
        <form
          onSubmit={onSubmit}
          className="flex gap-2"
        >
          <input
            type="text"
            value={input}
            onChange={(e) => setInput(e.target.value)}
            placeholder="输入问题，回车提交…"
            disabled={submitting}
            className="flex-1 px-3 py-2 bg-card text-foreground border border-border rounded text-sm focus:outline-none focus:border-primary disabled:opacity-50"
          />
          <button
            type="submit"
            disabled={submitting || !input.trim()}
            className="px-4 py-2 bg-primary text-primary-foreground text-sm rounded hover:opacity-90 disabled:opacity-50 disabled:cursor-not-allowed transition-opacity"
          >
            {submitting ? "生成中…" : "发送"}
          </button>
        </form>
      </div>
    </div>
  );
}
