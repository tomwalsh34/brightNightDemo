"""App data access.

Writes (review actions, commitment tracking) go through the app's own service principal, which is
the ONLY identity granted MODIFY on ledger.reviews / ledger.records (databricks/grants.sql). People
hold no table write rights, so nobody can approve from a SQL editor. Each action is attributed to
the signed-in user's email, which the Databricks Apps proxy sets on every request (x-forwarded-email).
Optionally restrict who may review with LEDGER_REVIEWERS (comma-separated emails).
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
from core.store import Store, get_store  # noqa: E402

IS_DATABRICKS_APP = bool(os.environ.get("DATABRICKS_APP_NAME"))


@st.cache_resource
def _read_store() -> Store:
    return get_store()


def store() -> Store:
    return _read_store()


def reviewer() -> str:
    h = st.context.headers
    who = h.get("x-forwarded-email") or h.get("x-forwarded-preferred-username")
    if who:
        return who
    if IS_DATABRICKS_APP:
        return ""  # never fall back to a made-up identity inside Databricks
    return os.environ.get("LEDGER_REVIEWER") or f"{getpass.getuser()} (local)"


def can_review() -> tuple[bool, str]:
    who = reviewer()
    if not who:
        return False, "No signed-in user identity was forwarded to the app."
    allowed = {e.strip().lower() for e in os.environ.get("LEDGER_REVIEWERS", "").split(",") if e.strip()}
    if allowed and who.lower() not in allowed:
        return False, f"{who} is not on this app's reviewer list (LEDGER_REVIEWERS)."
    return True, ""


def write_store() -> Store:
    """Store for human actions. Refuses unless there is a signed-in reviewer allowed to act."""
    ok, why = can_review()
    if not ok:
        st.error(why)
        st.stop()
    return store()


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
           color: #222; background: #fafaf7; border: 1px solid #e5e5e0; border-radius: 8px; padding: 14px; max-height: 420px;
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


def blank(v) -> bool:
    """True for None, NaN, empty strings and a literal 'None' (as some backends return)."""
    return v is None or (isinstance(v, float) and v != v) or str(v).strip() in ("", "None", "nan", "NaT")


def page_no(v) -> str:
    """Page number as an integer label ('18', not '18.0'); '–' when unknown."""
    return "–" if blank(v) else str(int(float(v)))


def pill(text: str, cls: str = "") -> str:
    return f"<span class='pill {cls}'>{html.escape(str(text))}</span>"
