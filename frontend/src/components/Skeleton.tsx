// M8: Skeleton 原子组件（骨架屏）
interface SkeletonProps {
  className?: string;
}

/**
 * 通用骨架屏：用 shimmer 动画表示"加载中"
 *
 * 例子：
 *   <Skeleton className="h-4 w-32" />
 *   <Skeleton className="h-32 w-full rounded-lg" />
 */
export function Skeleton({ className = "" }: SkeletonProps) {
  return (
    <div
      className={`animate-pulse bg-muted rounded ${className}`}
      aria-hidden="true"
    />
  );
}

/** 文档列表骨架（文档卡片占位）*/
export function DocumentCardSkeleton() {
  return (
    <div className="border border-border rounded-lg bg-card p-4 space-y-2">
      <Skeleton className="h-4 w-2/3" />
      <Skeleton className="h-3 w-1/3" />
      <Skeleton className="h-3 w-1/2" />
    </div>
  );
}

/** 文档列表骨架（多个卡片）*/
export function DocumentListSkeleton({ count = 3 }: { count?: number }) {
  return (
    <div className="space-y-3">
      {Array.from({ length: count }).map((_, i) => (
        <DocumentCardSkeleton key={i} />
      ))}
    </div>
  );
}

/** 侧边栏骨架 */
export function SidebarSkeleton() {
  return (
    <div className="space-y-2 p-3">
      {Array.from({ length: 4 }).map((_, i) => (
        <Skeleton key={i} className="h-8 w-full" />
      ))}
    </div>
  );
}