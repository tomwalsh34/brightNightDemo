"""Permitting outcomes: milestones (baseline vs actual) and approved agency outcomes.

The theme scorecard (ledger.theme_scorecard, permit_risk) is still computed but hidden from the demo.
"""
from datetime import date

import altair as alt
import pandas as pd
import streamlit as st
from db import blank, header, page_no, pill, project_picker, projects, q

from core.ledger.outcomes import milestone_slip

header("Permitting outcomes",
       "Agency requirements and schedule milestones from approved records. Links to community "
       "objections show association, not causation.")
pid = project_picker("out_project")
proj = projects()[pid]

ms = pd.DataFrame(proj.get("milestones", []))
if not ms.empty:
    st.subheader("Milestones")
    slip = milestone_slip(pid)
    ms["slip_days"] = ms["id"].map(slip).astype("Int64")
    today = date.today()

    def _status(m) -> str:
        if not blank(m.get("actual")):
            return "done"
        if blank(m.get("baseline")):
            return "open"
        return "overdue" if pd.Timestamp(m["baseline"]).date() < today else "upcoming"

    ms["status"] = ms.apply(_status, axis=1)
    long = []
    for _, m in ms.iterrows():
        for kind in ("baseline", "actual"):
            if not blank(m.get(kind)):
                long.append({"milestone": m["name"], "kind": kind, "date": pd.to_datetime(m[kind])})
    ld = pd.DataFrame(long)
    order = list(ms["name"])
    pts = alt.Chart(ld).mark_point(size=140, filled=True).encode(
        x=alt.X("date:T", title=None, axis=alt.Axis(format="%b %Y", labelOverlap=True)),
        y=alt.Y("milestone:N", sort=order, title=None, axis=alt.Axis(labelLimit=400)),
        color=alt.Color("kind:N", scale=alt.Scale(domain=["baseline", "actual"], range=["#a0a7b4", "#2a6fb0"])),
        shape="kind:N", tooltip=["milestone", "kind", alt.Tooltip("date:T", format="%b %d, %Y")])
    rule = alt.Chart(pd.DataFrame({"d": [pd.Timestamp(date.today())]})).mark_rule(strokeDash=[4, 4], color="#b4443b"
                                                                                  ).encode(x="d:T")
    st.altair_chart((pts + rule).properties(height=280), use_container_width=True)
    st.dataframe(ms.rename(columns={"id": "milestone_id"})[["milestone_id", "name", "baseline", "actual", "status",
                                                             "slip_days"]],
                 hide_index=True, use_container_width=True)
    st.caption("Baseline dates are illustrative (typical EFSC durations, in config/projects.yaml). "
               "Actual dates come from the ODOE project timeline. For an overdue milestone, slip_days counts "
               "the days since its baseline.")
else:
    st.info("No permitting milestones are configured for this project.")

st.subheader("Agency outcomes (approved)")
oc = q("SELECT * FROM {ledger.approved_outcomes} WHERE project_id = :p ORDER BY event_date", {"p": pid})
links = q("SELECT l.to_record_id, o.claim, o.theme FROM {ledger.record_links} l "
          "JOIN {ledger.approved_objections} o ON o.record_id = l.from_record_id WHERE l.link_type = 'RESULTED_IN'")
if oc.empty:
    st.info("No approved permit outcomes yet.")
for _, o in oc.iterrows():
    with st.container(border=True):
        st.markdown(pill(o["outcome_kind"]) + pill(o["theme"]) + pill(o["milestone_id"] or "no milestone")
                    + pill(o["event_date"] or "undated"), unsafe_allow_html=True)
        st.markdown(f"**{o['claim']}**  \n<span style='color:#666'>{o['attributed_to'] or ''} · "
                    f"[{o['doc_title']}]({o['doc_url']}) p.{page_no(o['page_no'])}</span>", unsafe_allow_html=True)
        st.markdown(f"> {o['quote'][:600]}")
        rel = links[links["to_record_id"] == o["record_id"]] if not links.empty else links
        if not rel.empty:
            st.markdown("**Associated community objections:** " + "; ".join(f"_{r.claim}_" for r in rel.itertuples()))
