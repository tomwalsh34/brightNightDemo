"""Turn raw bytes into canonical document text plus a page -> character-offset map.

The canonical text is what every record's char_start/char_end points into. It is stored once
in shared.documents.text and never rewritten, so offsets stay valid forever.
"""
from __future__ import annotations

import hashlib
import re
from dataclasses import dataclass, field


@dataclass
class Extracted:
    text: str
    pages: list[tuple[int, int, int]] = field(default_factory=list)  # (page_no, start, end)
    n_pages: int = 0
    truncated: bool = False


def sha256(b: bytes | str) -> str:
    if isinstance(b, str):
        b = b.encode("utf-8")
    return hashlib.sha256(b).hexdigest()


def _tidy(s: str) -> str:
    s = s.replace("\r", "")
    s = re.sub(r"[ \t ]+", " ", s)
    s = re.sub(r" *\n *", "\n", s)
    s = re.sub(r"\n{3,}", "\n\n", s)
    return s.strip()


def extract_pdf(content: bytes, max_pages: int | None = None) -> Extracted:
    import pymupdf

    doc = pymupdf.open(stream=content, filetype="pdf")
    n = len(doc)
    limit = min(n, max_pages) if max_pages else n
    parts, pages, pos = [], [], 0
    for i in range(limit):
        t = _tidy(doc[i].get_text())
        if parts:
            parts.append("\n\n")
            pos += 2
        pages.append((i + 1, pos, pos + len(t)))
        parts.append(t)
        pos += len(t)
    return Extracted(text="".join(parts), pages=pages, n_pages=n, truncated=limit < n)


def extract_html(content: bytes) -> Extracted:
    from bs4 import BeautifulSoup

    soup = BeautifulSoup(content.decode("utf-8", errors="ignore"), "html.parser")
    for t in soup(["script", "style", "nav", "footer", "header", "aside", "form", "noscript"]):
        t.decompose()
    root = soup.find("article") or soup.find("main") or soup.body or soup
    blocks = []
    for el in root.find_all(["h1", "h2", "h3", "p", "li", "blockquote"]):
        txt = re.sub(r"\s+", " ", el.get_text(" ", strip=True)).strip()
        if len(txt) >= 40 or el.name in ("h1", "h2", "h3"):
            if not blocks or blocks[-1] != txt:
                blocks.append(txt)
    text = "\n\n".join(blocks)
    return Extracted(text=text, pages=[(1, 0, len(text))], n_pages=1)


def extract(content: bytes, mime: str, url: str = "", max_pages: int | None = None) -> Extracted:
    if mime == "application/pdf" or content[:5] == b"%PDF-" or url.lower().endswith(".pdf"):
        return extract_pdf(content, max_pages)
    if mime.startswith("text/plain") or url.lower().endswith((".txt", ".md")):
        t = _tidy(content.decode("utf-8", errors="ignore"))
        return Extracted(text=t, pages=[(1, 0, len(t))], n_pages=1)
    return extract_html(content)


def page_for_offset(pages: list[tuple[int, int, int]] | list[dict], offset: int | None) -> int | None:
    if offset is None:
        return None
    for p in pages:
        no, s, e = (p["page_no"], p["char_start"], p["char_end"]) if isinstance(p, dict) else p
        if s <= offset <= e:
            return no
    return None


def window(text: str, start: int, length: int) -> str:
    """A slice of document text annotated with its absolute offset, for agents to read."""
    start = max(0, start)
    chunk = text[start : start + length]
    end = start + len(chunk)
    more = f" (more: next offset {end})" if end < len(text) else " (end of document)"
    return f"[chars {start}-{end} of {len(text)}{more}]\n{chunk}"
