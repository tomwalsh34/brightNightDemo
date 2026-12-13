"""Generic document ingestion used by every agent: fetch -> raw Volume -> canonical text ->
page map -> entity resolution -> shared.documents / shared.document_pages. Idempotent by content hash.
"""
from __future__ import annotations

import re
from urllib.parse import urlparse

from core.store import get_store
from core.tools import documents, entities, fetch, files
from core.tools.context import now


def _doc_id(content_hash: str) -> str:
    return "doc_" + content_hash[:16]


def ingest_bytes(content: bytes, *, url: str, mime: str, source_type: str, title: str | None = None,
                 published_at: str | None = None, max_pages: int | None = None, run_id: str | None = None) -> dict:
    s = get_store()
    h = documents.sha256(content)
    doc_id = _doc_id(h)
    existing = s.query("SELECT doc_id, title, n_chars, project_ids, status FROM {shared.documents} WHERE doc_id = :d",
                       {"d": doc_id})
    if existing:
        return {**existing[0], "already_ingested": True}

    ext = documents.extract(content, mime, url, max_pages)
    res = entities.resolve(ext.text + " " + (title or ""))
    project_ids = ",".join(p["project_id"] for p in res["projects"])
    host = urlparse(url).netloc or "file_drop"
    suffix = ".pdf" if ext.pages and (mime == "application/pdf" or content[:5] == b"%PDF-") else (
        ".html" if "html" in mime else ".txt")
    raw_path = files.save_raw(content, f"{source_type}/{host}/{doc_id}{suffix}")
    if not title:
        m = re.search(r"<title>(.*?)</title>", content[:400000].decode("utf-8", "ignore"), re.S | re.I)
        title = (re.sub(r"\s+", " ", m.group(1)).strip() if m else url.rsplit("/", 1)[-1])[:300]
    s.upsert("shared.documents", [{
        "doc_id": doc_id, "project_ids": project_ids, "url": url, "source_type": source_type,
        "title": title, "published_at": published_at, "content_hash": h, "raw_path": raw_path,
        "mime": mime, "n_pages": ext.n_pages, "n_chars": len(ext.text), "text": ext.text,
        "matched_aliases": ";".join(f"{a}×{n}" for p in res["projects"] for a, n in p["aliases"].items()),
        "status": "ingested" if project_ids else "no_project_match", "ingested_at": now(), "run_id": run_id,
    }])
    s.upsert("shared.document_pages", [
        {"doc_id": doc_id, "page_no": no, "char_start": a, "char_end": b} for no, a, b in ext.pages])
    return {
        "doc_id": doc_id, "title": title, "n_chars": len(ext.text), "n_pages": ext.n_pages,
        "pages_extracted": len(ext.pages), "truncated": ext.truncated, "project_ids": project_ids,
        "entity_resolution": res, "already_ingested": False,
    }


def ingest_url(url: str, source_type: str, title: str | None = None, published_at: str | None = None,
               max_pages: int | None = None, run_id: str | None = None) -> dict:
    s = get_store()
    seen = s.query("SELECT doc_id, title, n_chars, project_ids, status FROM {shared.documents} WHERE url = :u",
                   {"u": url})
    if seen:
        return {**seen[0], "already_ingested": True}
    try:
        content, mime, _ = fetch.fetch(url)
    except Exception as e:  # noqa: BLE001 - report to the agent, don't crash the run
        return {"url": url, "error": f"{type(e).__name__}: {e}"}
    return ingest_bytes(content, url=url, mime=mime, source_type=source_type, title=title,
                        published_at=published_at, max_pages=max_pages, run_id=run_id)


def ingest_file_drop(folder: str, source_type: str, run_id: str | None = None) -> list[dict]:
    out = []
    for path in files.list_drop(folder):
        name = path.rsplit("/", 1)[-1]
        mime = "application/pdf" if name.lower().endswith(".pdf") else "text/plain"
        out.append(ingest_bytes(files.read_drop(path), url=f"file://{path}", mime=mime,
                                source_type=source_type, title=name, run_id=run_id))
    return out


def read_document(doc_id: str, offset: int = 0, length: int = 12000) -> str:
    rows = get_store().query("SELECT title, text FROM {shared.documents} WHERE doc_id = :d", {"d": doc_id})
    if not rows:
        return f"unknown doc_id {doc_id}"
    return f"# {rows[0]['title']} ({doc_id})\n" + documents.window(rows[0]["text"] or "", offset, min(length, 20000))


def find_in_document(doc_id: str, terms: list[str], window: int = 300, max_hits: int = 20) -> list[dict]:
    """Keyword search inside one long document; returns snippets with absolute offsets so an
    agent can jump straight to the relevant passages with read_document(offset=...)."""
    text = get_store().scalar("SELECT text FROM {shared.documents} WHERE doc_id = :d", {"d": doc_id}) or ""
    hits, last = [], -10**9
    rx = re.compile("|".join(re.escape(t) for t in terms if t), re.I)
    for m in rx.finditer(text):
        if m.start() - last < window:  # merge nearby hits
            continue
        last = m.start()
        a = max(0, m.start() - window)
        hits.append({"offset": a, "match": m.group(0), "snippet": text[a:m.end() + window]})
        if len(hits) >= max_hits:
            break
    return hits
