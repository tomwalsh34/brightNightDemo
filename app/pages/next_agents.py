"""Next agents (read-only): the pilot and the two stubbed pipelines, side by side.

Shows that each new agent is a pipeline config, a taxonomy and one or two prompts on the same base.
Reads only the config files in pipelines/, so it works before any record is approved.
"""
import streamlit as st
from db import ROOT, header, pill

from core import config

header("Next agents", "Each new agent is a pipeline config, a taxonomy and one or two prompts on the same base.")

PIPELINES = [
    ("objection_ledger", "Built pilot", "rag-green", "Community Objection Ledger"),
    ("deadline_supervisor", "Next", "", "Deadline & Clock Supervisor"),
    ("completeness_gate", "Next", "", "Application Completeness Gate"),
]


def detail(name: str, p: dict) -> str:
    if name == "deadline_supervisor":
        days = p.get("reminders", {}).get("days_before", [])
        return "**Reminders:** " + ", ".join(f"{d} day{'' if d == 1 else 's'}" for d in days) + " before each deadline. Never files or acts."
    if name == "completeness_gate":
        return "**Checks numbers across documents:** " + ", ".join(f"`{c}`" for c in p.get("consistency_checks", []))
    return "**Runs:** daily at 6 AM ET and on demand."


for col, (name, status, cls, title) in zip(st.columns(len(PIPELINES)), PIPELINES):
    p, tx = config.pipeline(name), config.taxonomy(name)
    with col.container(border=True):
        st.markdown(pill(status, cls), unsafe_allow_html=True)
        st.markdown(f"#### {title}")
        st.write(" ".join(p.get("description", "").split()))
        st.markdown("**Record types:** " + ", ".join(f"`{r}`" for r in p.get("record_types", [])))
        st.markdown("**Agents:** " + " → ".join(p.get("agents", [])))
        st.markdown(detail(name, p))
        themes = tx.get("themes", {})
        st.markdown(f"**Taxonomy:** {len(themes)} themes")
        st.caption(" · ".join(themes))
        with st.expander("pipeline.yaml"):
            st.code((ROOT / "pipelines" / name / "pipeline.yaml").read_text(encoding="utf-8"), language="yaml")

st.subheader("Shared base, reused as is")
BASE = ["Ingest and dedupe", "Project matching", "One record format", "Evidence gates", "Independent judge",
        "Review app and audit log", "Shared project timeline", "Claude runtime and tools"]
st.markdown(" ".join(pill(b) for b in BASE), unsafe_allow_html=True)

st.info("**Agents share one project timeline.** Wasco County flagged water-use projections of 20 to 54 million "
        "gallons: the ledger records it, the Completeness Gate checks water volumes first (`water_gallons`), and "
        "the Deadline Supervisor tracks the county's comment dates.")
