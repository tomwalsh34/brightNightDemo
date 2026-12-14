"""Polite HTTP fetching: robots.txt aware, per-host throttle, small and boring on purpose."""
from __future__ import annotations

import os
import re
import threading
import time
import urllib.robotparser
from functools import lru_cache
from html import unescape
from urllib.parse import urljoin, urlparse

import httpx

UA = "Mozilla/5.0 (compatible; LedgerDemoBot/0.1; public-records research)"
_last_hit: dict[str, float] = {}
_hit_lock = threading.Lock()
MIN_INTERVAL_S = 1.0


@lru_cache(maxsize=1)
def allowed_hosts() -> frozenset[str]:
    """Hosts named in any pipeline's sources (plus LEDGER_EXTRA_HOSTS, comma-separated).

    Agents choose which URLs to fetch, so a fetched page could try to steer them elsewhere
    (internal metadata endpoints, arbitrary sites). Only configured public sources are reachable.
    """
    from core import config

    hosts: set[str] = set()

    def walk(x):
        if isinstance(x, dict):
            for k, v in x.items():
                if k == "url" and isinstance(v, str):
                    hosts.add(urlparse(v).hostname or "")
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)

    for d in (config.ROOT / "pipelines").iterdir():
        if (d / "pipeline.yaml").exists():
            walk(config.pipeline(d.name).get("sources"))
    hosts |= {h.strip().lower() for h in os.environ.get("LEDGER_EXTRA_HOSTS", "").split(",") if h.strip()}
    return frozenset(h.lower() for h in hosts if h)


def _check_host(url: str) -> None:
    p = urlparse(url)
    if p.scheme not in ("http", "https") or (p.hostname or "").lower() not in allowed_hosts():
        raise PermissionError(f"{p.hostname} is not a configured source host (see pipelines/*/pipeline.yaml); "
                              f"refused {url}")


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
    _check_host(url)
    if not allowed(url):
        raise PermissionError(f"robots.txt disallows {url}")
    host = urlparse(url).netloc
    with _hit_lock:
        wait = MIN_INTERVAL_S - (time.time() - _last_hit.get(host, 0))
        _last_hit[host] = time.time() + max(0.0, wait)
    if wait > 0:
        time.sleep(wait)
    for attempt in range(3):  # polite retry on rate limiting
        r = httpx.get(url, headers={"User-Agent": UA}, timeout=timeout, follow_redirects=True)
        if r.status_code != 429 or attempt == 2:
            break
        ra = r.headers.get("retry-after", "")
        time.sleep(min(60, int(ra)) if ra.isdigit() else 15 * (attempt + 1))
    r.raise_for_status()
    final = str(r.url)
    if final != url:  # a redirect must land on a configured host that robots.txt allows too
        _check_host(final)
        if not allowed(final):
            raise PermissionError(f"robots.txt disallows {final} (redirected from {url})")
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
