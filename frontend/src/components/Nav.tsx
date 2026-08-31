// 顶部导航（M3 + M8 dark）
import { cn } from '@/lib/utils'

export type Tab = 'upload' | 'documents' | 'chat'

interface NavProps {
  current: Tab
  onChange: (tab: Tab) => void
  docCount?: number
}

/**
 * 简洁的顶部 tab 导航。
 * M8: 接入 dark mode + 去掉背景硬编码 bg-white
 */
export function Nav({ current, onChange, docCount }: NavProps) {
  const tabs: Array<{ key: Tab; label: string; badge?: number }> = [
    { key: 'upload', label: '上传文档' },
    { key: 'documents', label: '文档列表', badge: docCount },
    { key: 'chat', label: '问答' },
  ]
  return (
    <nav className="border-b border-border bg-card">
      <div className="max-w-5xl mx-auto px-6 flex items-center gap-1">
        {tabs.map((t) => (
          <button
            key={t.key}
            onClick={() => onChange(t.key)}
            className={cn(
              'px-4 py-3 text-sm font-medium transition-colors',
              'border-b-2 -mb-px',
              current === t.key
                ? 'border-primary text-primary'
                : 'border-transparent text-muted-foreground hover:text-foreground',
            )}
          >
            {t.label}
            {typeof t.badge === 'number' && t.badge > 0 && (
              <span className="ml-2 px-1.5 py-0.5 text-xs rounded-full bg-muted text-muted-foreground">
                {t.badge}
              </span>
            )}
          </button>
        ))}
      </div>
    </nav>
  )
}