"""App data access. Reads use the app's identity; review WRITES use the signed-in user's own
token (on-behalf-of-user), so every approval is attributable to a person and governed by UC grants.
"""
from __future__ import annotations

import getpass
import html
import os
import sys
from pathlib import Path

import pandas as pd
import streamlit as st

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from core import config  # noqa: E402
from core.store import DatabricksStore, Store, get_store  # noqa: E402

IS_DATABRICKS_APP = bool(os.environ.get("DATABRICKS_APP_NAME"))


@st.cache_resource
def _read_store() -> Store:
    return get_store()


def store() -> Store:
    return _read_store()


def write_store() -> Store:
    """Store for human actions: OBO user token inside Databricks Apps, local store otherwise."""
    if config.backend() == "databricks":
        token = st.context.headers.get("x-forwarded-access-token")
        if not token:
            st.error("No user token forwarded. Enable on-behalf-of-user authorization for this app.")
            st.stop()
        return DatabricksStore(access_token=token)
    return store()


def reviewer() -> str:
    h = st.context.headers
    who = h.get("x-forwarded-email") or h.get("x-forwarded-preferred-username")
    if who:
        return who
    return os.environ.get("LEDGER_REVIEWER") or f"{getpass.getuser()} (local)"


def q(sql: str, params: dict | None = None) -> pd.DataFrame:
    return pd.DataFrame(store().query(sql, params))


def projects() -> dict:
    return config.projects()


def tax() -> dict:
    return config.taxonomy()


def project_picker(key: str = "project", allow_all: bool = False) -> str | None:
    ps = projects()
    opts = (["All"] if allow_all else []) + list(ps)
    choice = st.sidebar.selectbox("Project", opts, key=key,
                                  format_func=lambda p: p if p == "All" else f"{p} · {ps[p]['name']}")
    return None if choice == "All" else choice


def highlight(text: str, start: int | None, end: int | None, ctx: int = 600) -> str:
    """HTML excerpt with the verbatim quote highlighted at its exact offsets."""
    if start is None or end is None:
        return "<i>No verifiable quote location.</i>"
    a, b = max(0, start - ctx), min(len(text), end + ctx)
    pre, mid, post = (html.escape(text[a:start]), html.escape(text[start:end]), html.escape(text[end:b]))
    return (f"<div class='evidence'>{'…' if a else ''}{pre}<mark>{mid}</mark>{post}{'…' if b < len(text) else ''}"
            f"</div><div class='offsets'>chars {start}–{end}</div>")


CSS = """
<style>
.evidence {white-space: pre-wrap; font-family: ui-serif, Georgia, serif; font-size: 0.92rem; line-height: 1.5;
           background: #fafaf7; border: 1px solid #e5e5e0; border-radius: 8px; padding: 14px; max-height: 420px;
           overflow-y: auto;}
.evidence mark {background: #ffe58a; padding: 1px 2px; border-radius: 3px;}
.offsets {color: #888; font-size: 0.75rem; margin-top: 4px;}
.pill {display:inline-block; padding: 2px 9px; border-radius: 999px; font-size: 0.78rem; margin-right: 4px;
       background:#eef1f5; color:#333;}
.rag-red {background:#fde2e1; color:#a1261f;} .rag-amber {background:#fff1d6; color:#8a5a00;}
.rag-green {background:#dff3e4; color:#1d6b35;}
.synthetic {background:#fff4e5; border:1px solid #f0c27b; padding:6px 10px; border-radius:6px;}
</style>
"""


def header(title: str, subtitle: str = "") -> None:
    st.markdown(CSS, unsafe_allow_html=True)
    st.title(title)
    if subtitle:
        st.caption(subtitle)


def pill(text: str, cls: str = "") -> str:
    return f"<span class='pill {cls}'>{html.escape(str(text))}</span>"
