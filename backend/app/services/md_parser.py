"""Markdown 文本解析服务。

策略：先转换为 HTML 再提取文本（保留段落结构）。
为什么不直接读原始文本？
- Markdown 包含大量语法符号（#、*、`、>、[]() 等），直接拿去切分会污染语义
- 转 HTML 后再用 BeautifulSoup 提取 <p>/<h1-6>/<li> 等块元素的纯文本，更干净

依赖说明：
- markdown 是必须依赖（用于解析）
- 优先使用 beautifulsoup4 提取 HTML 文本；若不可用则退化为「去掉标签」方案
"""
from __future__ import annotations

from pathlib import Path

from markdown import markdown as md_to_html

try:
    # 优先用 BS4 解析（更稳健，能保留段落边界）
    from bs4 import BeautifulSoup

    _HAS_BS4 = True
except ImportError:  # pragma: no cover
    _HAS_BS4 = False


def parse_markdown(path: Path) -> list[dict]:
    """解析 Markdown 文件，返回单页文本（Markdown 不分页）。

    Args:
        path: Markdown 文件绝对路径。

    Returns:
        [{"page": 1, "text": "..."}]  # 永远只有一页，page 字段保留是为了与 PDF 结构对齐

    Raises:
        FileNotFoundError: 文件不存在。
        ValueError: 编码错误或内容为空。
    """
    if not path.exists():
        raise FileNotFoundError(f"Markdown file not found: {path}")

    # Markdown 文件可能用 UTF-8/UTF-8-BOM/GBK 等编码，这里尝试常见编码
    raw = _read_with_fallback(path)
    if not raw.strip():
        raise ValueError("Markdown file is empty")

    # 转换为 HTML（启用常用扩展：表格、围栏代码块、删除线）
    html = md_to_html(
        raw,
        extensions=["extra", "fenced_code", "tables", "sane_lists"],
    )

    # 提取纯文本
    text = _html_to_text(html)
    text = text.strip()
    if not text:
        raise ValueError("Markdown parsing produced empty text")

    return [{"page": 1, "text": text}]


def _read_with_fallback(path: Path) -> str:
    """按优先级尝试多种编码读取文件，最大限度兼容用户上传的 MD。

    优先级：UTF-8 > UTF-8-BOM > GBK > Latin-1（兜底，不会真正失败）。
    """
    for enc in ("utf-8-sig", "utf-8", "gbk", "latin-1"):
        try:
            return path.read_text(encoding=enc)
        except UnicodeDecodeError:
            continue
    # 理论不会走到这里（latin-1 永远能解码）
    raise ValueError("Unable to decode Markdown file")


def _html_to_text(html: str) -> str:
    """把 HTML 转为纯文本。

    使用 BS4 时：每个块元素（p/h/li/pre）后插入换行，保留段落结构。
    无 BS4 时：使用简单正则去掉标签（兜底方案）。
    """
    if _HAS_BS4:
        soup = BeautifulSoup(html, "html.parser")
        # 块级元素集合（插入换行以保留结构）
        block_tags = {
            "p", "h1", "h2", "h3", "h4", "h5", "h6",
            "li", "pre", "blockquote", "tr", "div", "br",
        }
        out: list[str] = []
        for elem in soup.descendants:
            if getattr(elem, "name", None) in block_tags:
                out.append("\n")
        # 提取纯文本（保留 <br> 换行符语义）
        text = soup.get_text("\n")
        # 把多余空行压缩
        lines = [ln.rstrip() for ln in text.splitlines()]
        cleaned: list[str] = []
        prev_empty = False
        for ln in lines:
            is_empty = not ln.strip()
            if is_empty and prev_empty:
                continue
            cleaned.append(ln)
            prev_empty = is_empty
        return "\n".join(cleaned).strip()

    # 退化方案：正则去标签（保留基本换行）
    import re

    # 在块元素前加换行
    text = re.sub(r"</?(p|h[1-6]|li|pre|blockquote|div|br)[^>]*>", "\n", html, flags=re.IGNORECASE)
    # 去剩余标签
    text = re.sub(r"<[^>]+>", "", text)
    # 解码常见 HTML 实体
    text = (
        text.replace("&nbsp;", " ")
        .replace("&amp;", "&")
        .replace("&lt;", "<")
        .replace("&gt;", ">")
        .replace("&quot;", '"')
        .replace("&#39;", "'")
    )
    return text.strip()