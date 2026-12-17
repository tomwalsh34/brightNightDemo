"""Approved objection ledger for development leads."""
import altair as alt
import streamlit as st
from db import blank, header, highlight, page_no, project_picker, q, store

header("Objection ledger", "Human-approved, evidence-backed community feedback. Every row links to its verbatim source.")
pid = project_picker("led_project")
df = q("SELECT * FROM {ledger.approved_objections} WHERE project_id = :p", {"p": pid})
if df.empty:
    st.info("No approved objections yet. Approve records in the Review queue.")
    st.stop()

f1, f2, f3 = st.columns(3)
themes = f1.multiselect("Theme", sorted(df["theme"].unique()))
stypes = f2.multiselect("Stakeholder type", sorted(df["stakeholder_type"].fillna("unknown").unique()))
srcs = f3.multiselect("Source type", sorted(df["source_type"].fillna("").unique()))
if themes:
    df = df[df["theme"].isin(themes)]
if stypes:
    df = df[df["stakeholder_type"].isin(stypes)]
if srcs:
    df = df[df["source_type"].isin(srcs)]

k1, k2, k3, k4 = st.columns(4)
k1.metric("Approved feedback", len(df))
k2.metric("Opposing / concerned", int(df["stance"].isin(["oppose", "concern"]).sum()))
k3.metric("Supportive", int((df["stance"] == "support").sum()))
k4.metric("Sources", df["doc_id"].nunique())

stance_colors = alt.Scale(domain=["oppose", "concern", "question", "neutral", "support"],
                          range=["#b4443b", "#e29a4a", "#c9b458", "#a0a7b4", "#3f8f5b"])
chart = alt.Chart(df).mark_bar().encode(
    y=alt.Y("theme:N", sort="-x", title=None), x=alt.X("count():Q", title="records", axis=alt.Axis(tickMinStep=1, format="d")),
    color=alt.Color("stance:N", scale=stance_colors), tooltip=["theme", "stance", "count()"]).properties(height=320)
st.altair_chart(chart, use_container_width=True)

st.subheader("Records")
for _, r in df.sort_values(["theme", "stance"]).iterrows():
    who = r["attributed_to"] or r["stakeholder_type"]
    if r["source_type"] == "owned_channel":
        who += " · SYNTHETIC DEMO DATA"
    with st.expander(f"[{r['theme']} · {r['stance']}] {r['claim']}  ({who})"):
        parts = [f"[{r['doc_title']}]({r['doc_url']})", f"page {page_no(r['page_no'])}",
                 None if blank(r["published_at"]) else str(r["published_at"])[:10],
                 f"approved by {r['approved_by']} at {str(r['approved_at'])[:16]}"]
        st.caption(" · ".join(p for p in parts if p))
        text = store().scalar("SELECT text FROM {shared.documents} WHERE doc_id = :d", {"d": r["doc_id"]}) or ""
        # Tight context: this is a downstream view, and source articles can name private people near the
        # quote. The full source context is in the Review queue.
        st.markdown(highlight(text, int(r["char_start"]), int(r["char_end"]), ctx=80), unsafe_allow_html=True)
