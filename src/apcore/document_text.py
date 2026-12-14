"""读文档正文：PDF／Word／文本。

**为什么抽成公共模块**：Agent 的只读工具（`read_document`）与工作台右侧的预览面板
要读同一批文件、用同一把尺子——两边各写一套，迟早出现"Agent 读得出、界面读不出"
或者反过来这种事（所有者 2026-12-14 反馈的 PDF 读不出，就是这么来的）。

三条纪律：

1. **只读**：只打开文件读，不改任何东西。
2. **路径带中文也能读**：PDF 用文件对象打开，Word 走 zip 里的 XML，不依赖路径编码。
3. **抽不出文字就说抽不出**：不拿乱码充数，也不把"读不出来"说成"读到了"。
"""
from __future__ import annotations

import re
import zipfile
from pathlib import Path

#: 能当"文档"读的正文格式。
DOCUMENT_SUFFIXES = (".pdf", ".docx", ".doc", ".xlsx", ".xls", ".pptx")
#: 图片格式（预览面板直接摆图，不抽文字）。
IMAGE_SUFFIXES = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg")


def plain_text(target: Path) -> str:
    """按 UTF-8 读文本（读不出就按本机代码页再试一次）。"""
    raw = target.read_bytes()
    for encoding in ("utf-8", "gbk", "mbcs"):
        try:
            return raw.decode(encoding)
        except (UnicodeDecodeError, LookupError):
            continue
    return raw.decode("utf-8", errors="replace")


def pdf_text(target: Path) -> str:
    """抽 PDF 正文（按页分开，页与页之间空一行）。"""
    try:
        from pypdf import PdfReader
    except ImportError as exc:
        raise RuntimeError(
            "本机没装 PDF 解析库（pypdf）。装上它（或用 read_image 对页面图做 OCR）再读。"
        ) from exc
    # 用文件对象打开：路径里有中文时也能打开。
    with open(target, "rb") as handle:
        reader = PdfReader(handle)
        pages = []
        for index, page in enumerate(reader.pages, 1):
            try:
                content = page.extract_text() or ""
            except Exception as exc:  # noqa: BLE001 坏页不该让整份文件读不出来
                content = f"（第 {index} 页抽不出文字：{exc}）"
            pages.append((index, content))
    # 一页字都抽不出来（扫描件／纯图片）：回空串——让调用方知道"没有文字层"，
    # 而不是收到一串只有页码的标记。
    if not any(content.strip() for _index, content in pages):
        return ""
    return "\n\n".join(
        f"--- 第 {index} 页 ---\n{content}" for index, content in pages
    )


def pdf_pages(target: Path) -> int:
    """PDF 一共几页（数不出来就返回 0）。"""
    try:
        from pypdf import PdfReader

        with open(target, "rb") as handle:
            return len(PdfReader(handle).pages)
    except Exception:  # noqa: BLE001 页数只是附注，取不到不影响读正文
        return 0


def docx_text(target: Path) -> str:
    """抽 Word（.docx）正文：docx 就是个 zip，正文在 word/document.xml 里。

    按段落抽（`</w:p>` 就是段落结尾），段落之间空一行——
    不按段落抽的话，整篇会连成一大坨，模型读起来很难受。
    """
    with zipfile.ZipFile(target) as archive:
        try:
            xml = archive.read("word/document.xml").decode("utf-8", errors="replace")
        except KeyError as exc:
            raise RuntimeError("这个 docx 里没有找到正文部分") from exc
    paragraphs: list[str] = []
    for chunk in re.split(r"</w:p>", xml):
        pieces = re.findall(r"<w:t[^>]*>(.*?)</w:t>", chunk, flags=re.S)
        if not pieces:
            continue
        text = "".join(re.sub(r"<[^>]+>", "", piece) for piece in pieces).strip()
        if text:
            paragraphs.append(text)
    return "\n\n".join(paragraphs)


def extract(target: Path) -> tuple[str, str]:
    """抽一份文件的正文，回 ``(这是什么东西, 正文)``。

    只认 PDF／Word／文本；别的格式说清楚"读不了"，不硬解。
    """
    suffix = target.suffix.lower()
    if suffix == ".pdf":
        return "PDF", pdf_text(target)
    if suffix == ".docx":
        return "Word", docx_text(target)
    if suffix == ".doc":
        raise RuntimeError("这是老版 Word（.doc）文件，本机读不了。请另存为 .docx 或 PDF 再读。")
    if suffix in (".xlsx", ".xls", ".pptx"):
        raise RuntimeError("这是表格或演示文稿，本机只读 PDF／Word／文本。")
    return "文本", plain_text(target)


def looks_binary(target: Path) -> bool:
    """这份文件是不是二进制（读文本会读出乱码）。"""
    try:
        with open(target, "rb") as handle:
            return b"\x00" in handle.read(4096)
    except OSError:
        return True


__all__ = [
    "DOCUMENT_SUFFIXES",
    "IMAGE_SUFFIXES",
    "docx_text",
    "extract",
    "looks_binary",
    "pdf_pages",
    "pdf_text",
    "plain_text",
]
