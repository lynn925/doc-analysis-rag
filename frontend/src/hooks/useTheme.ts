// M8: 主题切换 hook（class 模式 + localStorage 持久化 + 系统偏好）
import { useEffect, useState } from "react";

export type Theme = "light" | "dark";

const STORAGE_KEY = "doc-rag-theme";

/**
 * 读取初始主题：
 * 1. localStorage 已保存 → 用之
 * 2. 否则取系统偏好（prefers-color-scheme: dark）
 * 3. 兜底 light
 */
function readInitialTheme(): Theme {
  if (typeof window === "undefined") return "light";
  try {
    const saved = localStorage.getItem(STORAGE_KEY) as Theme | null;
    if (saved === "light" || saved === "dark") return saved;
  } catch {
    /* localStorage 可能不可用（隐私模式） */
  }
  if (window.matchMedia?.("(prefers-color-scheme: dark)").matches) {
    return "dark";
  }
  return "light";
}

/**
 * 同步把 theme 写到 <html class="dark">，让 Tailwind dark: 生效。
 * 在挂载前执行一次避免 FOUC（首屏闪一下亮色）。
 */
function applyTheme(theme: Theme) {
  const root = document.documentElement;
  if (theme === "dark") root.classList.add("dark");
  else root.classList.remove("dark");
}

/** 在 main.tsx 入口同步执行一次（在 React 挂载前） */
export function bootstrapTheme() {
  applyTheme(readInitialTheme());
}

export function useTheme() {
  const [theme, setThemeState] = useState<Theme>(readInitialTheme);

  useEffect(() => {
    applyTheme(theme);
    try {
      localStorage.setItem(STORAGE_KEY, theme);
    } catch {
      /* 忽略存储错误 */
    }
  }, [theme]);

  function toggle() {
    setThemeState((t) => (t === "dark" ? "light" : "dark"));
  }

  return { theme, setTheme: setThemeState, toggle };
}