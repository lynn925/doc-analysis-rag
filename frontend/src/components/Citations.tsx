// 引用列表组件（M3 + M4 跨文档分组）
import { useState } from "react";
import { Citation, DocBreakdown } from "@/lib/api";

interface CitationsProps {
  items: Citation[];
  sources: string[];
  /** M4: 每个文档的贡献统计（用于分组展示，可选） */
  docBreakdown?: DocBreakdown[];
}

/**
 * 把 L2 距离归一化为"相似度百分比"展示：
 * similarity 已经计算好（= 1 - L2²/2），范围 [-1, 1]。
 * 显示时 clamp 到 [0, 1]，乘 100 当百分比。
 */
function similarityPercent(s: number): number {
  return Math.max(0, Math.min(1, s)) * 100;
}

/**
 * M5: rerank_score 转显示字符串。
 * - null / undefined → "未 rerank"
 * - 其余 → 保留 2 位小数（cross-encoder logit 不需要百分号）
 */
function rerankScoreText(s: number | null | undefined): string {
  if (s === null || s === undefined) return "—";
  return s.toFixed(2);
}

/**
 * 引用卡片：根据 chunk_index 自动用 [1] [2] 编号（与回答里的角标对应）
 */
function CitationCard({ idx, item }: { idx: number; item: Citation }) {
  const [expanded, setExpanded] = useState(false);
  const isLong = item.text.length > 200;
  const displayText =
    isLong && !expanded ? item.text.slice(0, 200) + "…" : item.text;
  // 相似度 < 5% 的视为噪音，不显示百分比（只显示"低相关"）
  const pct = similarityPercent(item.similarity);
  const showPct = pct >= 5;
  const pctStr = pct.toFixed(1);

  return (
    <div
      id={`citation-${item.chunk_index}`}
      className="bg-muted/50 border border-border rounded p-2.5 text-xs transition-all"
    >
      <div className="flex items-center justify-between mb-1.5">
        <span className="flex items-center gap-1.5">
          <span className="inline-flex items-center justify-center w-5 h-5 text-[10px] font-medium text-primary bg-card border border-primary/30 rounded">
            {idx}
          </span>
          <span
            className="text-foreground font-medium truncate max-w-[180px]"
            title={item.source}
          >
            {item.source}
          </span>
          <span className="text-muted-foreground">· p{item.page}</span>
        </span>
        <span className="flex items-center gap-2">
          {/* M5: rerank 分数（启用时显示） */}
          {item.rerank_score !== null && item.rerank_score !== undefined && (
            <span
              className="text-[10px] text-purple-600 dark:text-purple-400 font-medium"
              title="M5 Re-rank 分数（cross-encoder logit）"
            >
              🎯 {rerankScoreText(item.rerank_score)}
            </span>
          )}
          <span
            className={`font-medium ${
              pct >= 70
                ? "text-green-600 dark:text-green-400"
                : pct >= 50
                  ? "text-amber-600 dark:text-amber-400"
                  : "text-muted-foreground"
            }`}
          >
            {showPct ? `${pctStr}%` : "—"}
          </span>
        </span>
      </div>
      <p className="text-foreground/90 whitespace-pre-wrap leading-relaxed">
        {displayText}
      </p>
      {isLong && (
        <button
          onClick={() => setExpanded(!expanded)}
          className="mt-1.5 text-primary hover:underline"
        >
          {expanded ? "↑ 收起" : "↓ 展开全文"}
        </button>
      )}
    </div>
  );
}

/**
 * M4: 按 doc_id 分组 citations，组内顺序保持原引用顺序。
 * 返回 [{ doc_id, source, items: Citation[] }, ...]
 */
function groupByDoc(items: Citation[]): Array<{
  doc_id: string;
  source: string;
  items: Citation[];
}> {
  const order: string[] = [];
  const map = new Map<string, { source: string; items: Citation[] }>();
  for (const c of items) {
    const did = c.doc_id || "_";
    if (!map.has(did)) {
      order.push(did);
      map.set(did, { source: c.source || "未知", items: [] });
    }
    map.get(did)!.items.push(c);
  }
  return order.map((did) => ({ doc_id: did, ...map.get(did)! }));
}

/**
 * M4: 从 docBreakdown 取某个文档的贡献信息。
 * 没传 breakdown 时回退到 "?" 占位。
 */
function getBreakdownFor(
  docBreakdown: DocBreakdown[] | undefined,
  docId: string,
): DocBreakdown | undefined {
  return docBreakdown?.find((d) => d.doc_id === docId);
}

export function Citations({ items, sources, docBreakdown }: CitationsProps) {
  if (items.length === 0) return null;
  const groups = groupByDoc(items);
  const multipleDocs = groups.length > 1;

  return (
    <div className="mt-3 pt-3 border-t border-border">
      <div className="flex items-center gap-2 mb-2 flex-wrap">
        <span className="text-[10px] font-medium text-muted-foreground uppercase tracking-wide">
          📎 参考来源
        </span>
        {sources.length > 0 && (
          <span className="text-[10px] text-muted-foreground">
            {multipleDocs
              ? `跨 ${sources.length} 个文档：${sources.join("、")}`
              : `来自 ${sources.join("、")}`}
          </span>
        )}
      </div>

      {multipleDocs ? (
        // M4 跨文档：按文档分组展示
        <div className="space-y-3">
          {groups.map((g) => {
            const bd = getBreakdownFor(docBreakdown, g.doc_id);
            const topPct = bd ? similarityPercent(bd.top_similarity) : 0;
            return (
              <div
                key={g.doc_id}
                className="space-y-1.5"
              >
                <div className="flex items-center justify-between text-[10px] text-muted-foreground">
                  <span
                    className="font-medium truncate max-w-[220px]"
                    title={g.source}
                  >
                    📄 {g.source}
                  </span>
                  <span className="text-muted-foreground">
                    {bd
                      ? `${bd.count} 处引用 · 最高 ${topPct.toFixed(1)}%`
                      : `${g.items.length} 处引用`}
                  </span>
                </div>
                <div className="space-y-2 pl-2 border-l-2 border-primary/30">
                  {g.items.map((c) => {
                    // 全局 idx：拼接 citations 数组中的位置（与 LLM [n] 标记一致）
                    const globalIdx = items.indexOf(c) + 1;
                    return (
                      <CitationCard
                        key={c.chunk_index}
                        idx={globalIdx}
                        item={c}
                      />
                    );
                  })}
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        // 单文档：保持原来的扁平列表
        <div className="space-y-2">
          {items.map((c, i) => (
            <CitationCard
              key={c.chunk_index}
              idx={i + 1}
              item={c}
            />
          ))}
        </div>
      )}
    </div>
  );
}
