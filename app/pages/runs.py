"""Agent runs and the shared project timeline (situational awareness across agents and phases)."""
import json

import streamlit as st
from db import header, project_picker, q

header("Agent runs & timeline", "Every agent writes to one per-project timeline, so all phases share the same picture.")
pid = project_picker("runs_project")
runs = q("SELECT run_id, pipeline, runtime, status, started_at, finished_at, summary, stats_json "
         "FROM {shared.agent_runs} ORDER BY started_at DESC LIMIT 30")
st.subheader("Runs")
if not runs.empty:
    runs["stats"] = runs["stats_json"].map(lambda s: ", ".join(f"{k}={v}" for k, v in (json.loads(s) if isinstance(s, str) and s else {}).items()))
    st.dataframe(runs.drop(columns=["stats_json"]), hide_index=True, use_container_width=True)
st.subheader("Project timeline")
ev = q("SELECT ts, event_type, source_agent, pipeline, title, detail FROM {shared.project_events} "
       "WHERE project_id = :p ORDER BY ts DESC LIMIT 100", {"p": pid})
for _, e in ev.iterrows():
    with st.expander(f"{str(e['ts'])[:16]} · {e['event_type']} · {e['source_agent']} · {e['title']}"):
        st.markdown(e["detail"] or "")
st.subheader("Documents")
st.dataframe(q("SELECT doc_id, title, source_type, published_at, project_ids, matched_aliases, n_pages, n_chars, status, "
               "url FROM {shared.documents} ORDER BY published_at"), hide_index=True, use_container_width=True,
             column_config={"url": st.column_config.LinkColumn()})
