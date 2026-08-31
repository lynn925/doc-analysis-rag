// 通用工具函数占位（M8 接入 shadcn 时补上 cn() 等）
export function cn(...classes: Array<string | undefined | false | null>): string {
  return classes.filter(Boolean).join(' ')
}