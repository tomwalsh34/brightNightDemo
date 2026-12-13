"""Exec portfolio view across projects."""
import pandas as pd
import streamlit as st
from db import header, projects, q

from core.ledger.outcomes import milestone_slip

header("Portfolio", "Where community opposition is concentrated, whether it is showing up in permitting, "
                    "and how we are responding.")
rows = []
for pid, p in projects().items():
    counts = q("SELECT status, COUNT(*) AS n FROM {ledger.review_queue} WHERE project_id = :p GROUP BY status", {"p": pid})
    cm = dict(zip(counts.get("status", []), counts.get("n", []))) if not counts.empty else {}
    sc = q("SELECT theme, permit_risk, rag FROM {ledger.theme_scorecard} WHERE project_id = :p ORDER BY permit_risk DESC",
           {"p": pid})
    appr = q("SELECT record_type, stance FROM {ledger.approved_records} WHERE project_id = :p", {"p": pid})
    slip = milestone_slip(pid) if p.get("milestones") else {}
    rows.append({
        "project": f"{pid} · {p['name']}", "location": p.get("location_label"), "lat": p.get("lat"), "lon": p.get("lon"),
        "approved_objections": int(((appr.get("record_type") == "objection") &
                                    appr.get("stance", pd.Series(dtype=str)).isin(["oppose", "concern", "question"])).sum())
        if not appr.empty else 0,
        "commitments": int((appr.get("record_type") == "commitment").sum()) if not appr.empty else 0,
        "pending_review": cm.get("pending_review", 0),
        "red_themes": ", ".join(sc[sc["rag"] == "red"]["theme"]) if not sc.empty else "",
        "top_theme": sc.iloc[0]["theme"] if not sc.empty else "",
        "max_slip_days": max(slip.values()) if slip else None,
    })
df = pd.DataFrame(rows)
k1, k2, k3, k4 = st.columns(4)
k1.metric("Projects", len(df))
k2.metric("Approved objections", int(df["approved_objections"].sum()))
k3.metric("Commitments", int(df["commitments"].sum()))
k4.metric("Awaiting review", int(df["pending_review"].sum()))
st.dataframe(df.drop(columns=["lat", "lon"]), hide_index=True, use_container_width=True)
geo = df.dropna(subset=["lat", "lon"])
if not geo.empty:
    st.map(geo, latitude="lat", longitude="lon", size=4000, zoom=6)

st.subheader("Latest briefs")
b = q("SELECT project_id, ts, brief_md FROM {ledger.briefs} ORDER BY ts DESC LIMIT 3")
for _, r in b.iterrows():
    with st.expander(f"{r['project_id']} · {str(r['ts'])[:16]}", expanded=_ == 0):
        st.markdown(r["brief_md"])
