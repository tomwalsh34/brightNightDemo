"""Knowledge graph of approved records: themes, stakeholder types, organizations, commitments, outcomes, milestones."""
import json

import streamlit as st
from db import header, project_picker, q
from streamlit_agraph import Config, Edge, Node, agraph

header("Knowledge graph", "Built only from human-approved records. Private individuals never appear as nodes.")
pid = project_picker("g_project")
nodes = q("SELECT * FROM {ledger.graph_nodes} WHERE project_id = :p", {"p": pid})
if nodes.empty:
    st.info("The graph is built from approved records. Approve some in the Review queue.")
    st.stop()
edges = q("SELECT * FROM {ledger.graph_edges}")

COLORS = {"Project": "#1f3b57", "Theme": "#e29a4a", "StakeholderType": "#7a8ca5", "Organization": "#5b7db1",
          "Objection": "#b4443b", "Commitment": "#3f8f5b", "PermitOutcome": "#6b4fa0", "Milestone": "#2a6fb0",
          "Document": "#c9c9c9"}
types = st.multiselect("Node types", list(COLORS), default=[t for t in COLORS if t != "Document"])
show = nodes[nodes["node_type"].isin(types)]
ids = set(show["node_id"])
size = {"Project": 34, "Theme": 24, "Milestone": 20, "Organization": 18, "StakeholderType": 18}
ns = [Node(id=r.node_id, label=(r.label if r.node_type not in ("Objection", "Commitment", "PermitOutcome")
                                else r.label[:38] + "…"),
           title=f"{r.node_type}: {r.label}\n{json.loads(r.props_json or '{}').get('quote', '')[:300]}",
           color=COLORS.get(r.node_type, "#999"), size=size.get(r.node_type, 12)) for r in show.itertuples()]
es = [Edge(source=e.src, target=e.dst, label=e.edge_type if e.edge_type in ("ADDRESSED_BY", "RESULTED_IN") else "",
           color="#3f8f5b" if e.edge_type == "ADDRESSED_BY" else "#6b4fa0" if e.edge_type == "RESULTED_IN" else "#d0d0d0")
      for e in edges.itertuples() if e.src in ids and e.dst in ids]
st.caption(" · ".join(f"<span style='color:{c}'>●</span> {t}" for t, c in COLORS.items()), unsafe_allow_html=True)
agraph(nodes=ns, edges=es, config=Config(width=1200, height=720, directed=True, physics=True, hierarchical=False))
st.caption(f"{len(ns)} nodes · {len(es)} edges")
