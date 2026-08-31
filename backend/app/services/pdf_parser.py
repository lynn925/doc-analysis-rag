"""PDF 文本解析服务。

使用 pypdf（纯 Python，无系统级依赖），按页提取文本。
返回结构：[{ "page": 1, "text": "..." }, ...]，便于在元数据里保留页码信息（M4 引用功能会用）。
"""
from __future__ import annotations

from pathlib import Path

from pypdf import PdfReader


def parse_pdf(path: Path) -> list[dict]:
    """解析 PDF 文件，按页返回文本列表。

    Args:
        path: PDF 文件绝对路径。

    Returns:
        [{"page": 1, "text": "..."}, {"page": 2, "text": "..."}, ...]
        页面从 1 开始计数。

    Raises:
        FileNotFoundError: 文件不存在。
        ValueError: 文件无法被 pypdf 解析（非 PDF 或损坏）。
    """
    if not path.exists():
        raise FileNotFoundError(f"PDF file not found: {path}")

    try:
        reader = PdfReader(str(path))
    except Exception as exc:
        # pypdf 在文件损坏时会抛出各种异常，统一包成 ValueError 让上层处理
        raise ValueError(f"Failed to read PDF: {exc}") from exc

    pages: list[dict] = []
    for idx, page in enumerate(reader.pages, start=1):
        # extract_text() 可能返回 None（极少见，但 pypdf 文档允许）
        text = page.extract_text() or ""
        # 规范化空白：把 \r\n 统一成 \n，便于后续切分
        text = text.replace("\r\n", "\n").replace("\r", "\n")
        # 去除每行尾部空白
        text = "\n".join(line.rstrip() for line in text.split("\n"))
        # 去除连续空行（保留段落结构）
        while "\n\n\n" in text:
            text = text.replace("\n\n\n", "\n\n")
        # 去掉首尾空白
        text = text.strip()

        pages.append({"page": idx, "text": text})

    return pages