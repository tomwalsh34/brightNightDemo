"""Permitting outcomes: milestones (baseline vs actual), agency outcomes, and theme permit-risk scores."""
from datetime import date

import altair as alt
import pandas as pd
import streamlit as st
from db import header, pill, project_picker, projects, q

from core.ledger.outcomes import milestone_slip

header("Permitting outcomes",
       "The Investment Ledger's market-price step is replaced by permit and schedule outcomes. "
       "Scores show associations between feedback and outcomes, not causation.")
pid = project_picker("out_project")
proj = projects()[pid]

st.subheader("Milestones")
ms = pd.DataFrame(proj.get("milestones", []))
if not ms.empty:
    slip = milestone_slip(pid)
    ms["slip_days"] = ms["id"].map(slip)
    long = []
    for _, m in ms.iterrows():
        for kind in ("baseline", "actual"):
            if m.get(kind):
                long.append({"milestone": m["name"], "kind": kind, "date": pd.to_datetime(m[kind])})
    ld = pd.DataFrame(long)
    order = list(ms["name"])
    pts = alt.Chart(ld).mark_point(size=140, filled=True).encode(
        x=alt.X("date:T", title=None), y=alt.Y("milestone:N", sort=order, title=None),
        color=alt.Color("kind:N", scale=alt.Scale(domain=["baseline", "actual"], range=["#a0a7b4", "#2a6fb0"])),
        shape="kind:N", tooltip=["milestone", "kind", "date"])
    rule = alt.Chart(pd.DataFrame({"d": [pd.Timestamp(date.today())]})).mark_rule(strokeDash=[4, 4], color="#b4443b"
                                                                                  ).encode(x="d:T")
    st.altair_chart((pts + rule).properties(height=280), use_container_width=True)
    st.dataframe(ms.rename(columns={"id": "milestone_id"}), hide_index=True, use_container_width=True)
    st.caption("Baseline dates are illustrative (typical EFSC durations, in config/projects.yaml). "
               "Actual dates come from the ODOE project timeline.")

st.subheader("Theme scorecard")
sc = q("SELECT * FROM {ledger.theme_scorecard} WHERE project_id = :p ORDER BY permit_risk DESC", {"p": pid})
if sc.empty:
    st.info("Scores appear once records are approved.")
else:
    sc["RAG"] = sc["rag"].map(lambda r: {"red": "🔴", "amber": "🟠", "green": "🟢"}.get(r, ""))
    st.dataframe(sc[["RAG", "theme", "permit_risk", "objection_count", "objection_share", "support_count",
                     "commitment_count", "addressed_objections", "outcome_count", "materialized", "slip_days"]],
                 hide_index=True, use_container_width=True,
                 column_config={"permit_risk": st.column_config.ProgressColumn(min_value=0, max_value=1, format="%.2f")})
    with st.expander("How permit_risk is computed"):
        st.markdown("`0.45 × objection share (normalised) + 0.35 × materialized (an agency requirement, condition, "
                    "advisory finding or schedule change cites the theme) + 0.20 × (1 − commitment coverage)`, plus up "
                    "to +0.1 for slip on the linked milestones. Red ≥ 0.6, amber ≥ 0.35.")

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
                    f"[{o['doc_title']}]({o['doc_url']}) p.{o['page_no'] or '–'}</span>", unsafe_allow_html=True)
        st.markdown(f"> {o['quote'][:600]}")
        rel = links[links["to_record_id"] == o["record_id"]] if not links.empty else links
        if not rel.empty:
            st.markdown("**Associated community objections:** " + "; ".join(f"_{r.claim}_" for r in rel.itertuples()))
