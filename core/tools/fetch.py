"""Polite HTTP fetching: robots.txt aware, per-host throttle, small and boring on purpose."""
from __future__ import annotations

import re
import time
import urllib.robotparser
from functools import lru_cache
from html import unescape
from urllib.parse import urljoin, urlparse

import httpx

UA = "Mozilla/5.0 (compatible; LedgerDemoBot/0.1; public-records research)"
_last_hit: dict[str, float] = {}
MIN_INTERVAL_S = 1.0


@lru_cache(maxsize=64)
def _robots(host_root: str) -> urllib.robotparser.RobotFileParser | None:
    rp = urllib.robotparser.RobotFileParser()
    try:
        r = httpx.get(urljoin(host_root, "/robots.txt"), headers={"User-Agent": UA}, timeout=15, follow_redirects=True)
        if r.status_code >= 400:
            return None
        rp.parse(r.text.splitlines())
        return rp
    except httpx.HTTPError:
        return None


def allowed(url: str) -> bool:
    p = urlparse(url)
    rp = _robots(f"{p.scheme}://{p.netloc}")
    return True if rp is None else rp.can_fetch(UA, url)


def fetch(url: str, timeout: float = 90) -> tuple[bytes, str, str]:
    """Return (content, mime, final_url). Raises on HTTP errors or robots disallow."""
    if not allowed(url):
        raise PermissionError(f"robots.txt disallows {url}")
    host = urlparse(url).netloc
    wait = MIN_INTERVAL_S - (time.time() - _last_hit.get(host, 0))
    if wait > 0:
        time.sleep(wait)
    _last_hit[host] = time.time()
    for attempt in range(3):  # polite retry on rate limiting
        r = httpx.get(url, headers={"User-Agent": UA}, timeout=timeout, follow_redirects=True)
        if r.status_code != 429 or attempt == 2:
            break
        ra = r.headers.get("retry-after", "")
        time.sleep(min(60, int(ra)) if ra.isdigit() else 15 * (attempt + 1))
    r.raise_for_status()
    mime = r.headers.get("content-type", "").split(";")[0].strip().lower()
    if mime == "text/html" and b"Content-Security-Policy" in r.content[:600] and len(r.content) < 8000:
        raise PermissionError(f"{url} returned a bot-challenge page; skipping")
    return r.content, mime, str(r.url)


def discover_links(page_url: str, link_pattern: str, include_pattern: str | None = None) -> list[dict]:
    """List links on a page whose href matches `link_pattern` (and `include_pattern` if given)."""
    content, _, final = fetch(page_url)
    html = content.decode("utf-8", errors="ignore")
    out, seen = [], set()
    for href, label in re.findall(r"""href=['"]([^'"]+)['"][^>]*>(.*?)</a>""", html, flags=re.S | re.I):
        href = unescape(href)
        url = urljoin(final, href)
        if url in seen or not re.search(link_pattern, url, flags=re.I):
            continue
        if include_pattern and not re.search(include_pattern, url, flags=re.I):
            continue
        seen.add(url)
        out.append({"url": url, **_title_date(url, re.sub(r"<[^>]+>|\s+", " ", unescape(label)).strip())})
    return out


def _title_date(url: str, label: str) -> dict:
    """Docket files are often named YYYY-MM-DD-CODE-Title.pdf: use that for title + date."""
    from urllib.parse import unquote

    name = unquote(url.rsplit("/", 1)[-1]).rsplit(".", 1)[0]
    m = re.match(r"(\d{4}-\d{2}-\d{2})-(.+)", name)
    date = m.group(1) if m else None
    bad_label = not label or re.match(r"^[\d/ ]+|^/", label) or len(label) < 4
    title = label if not bad_label else (m.group(2) if m else name).replace("-", " ")
    return {"label": title, "published_at": date}
