"""Knowledge graph built deterministically from APPROVED records (+ links whose two ends are approved).

Nodes: Project, Theme, StakeholderType, Organization, Objection, Commitment, PermitOutcome,
       Milestone, Document
Edges: CONCERNS, ABOUT, RAISED_BY, CITED_IN, ADDRESSES, ADDRESSED_BY, RESULTED_IN, AFFECTS, RELATES_TO
No private individuals ever become nodes: attribution exists only as stakeholder type, or as an
organization when the stakeholder type is public.
"""
from __future__ import annotations

import json

from core import config
from core.store import get_store

_TYPE_NODE = {"objection": "Objection", "commitment": "Commitment", "permit_outcome": "PermitOutcome",
              "deadline": "Deadline", "completeness_finding": "CompletenessFinding"}


def rebuild(project_id: str) -> dict:
    s = get_store()
    tax = config.taxonomy()
    recs = s.query("SELECT * FROM {ledger.approved_records} WHERE project_id = :p", {"p": project_id})
    approved = {r["record_id"] for r in recs}
    nodes: dict[str, dict] = {}
    edges: set[tuple[str, str, str]] = set()

    def node(nid: str, ntype: str, label: str, **props):
        nodes.setdefault(nid, {"node_id": nid, "node_type": ntype, "label": label[:120],
                               "project_id": project_id, "props_json": json.dumps(props, default=str)})

    proj = config.projects()[project_id]
    pn = f"project:{project_id}"
    node(pn, "Project", proj["name"])
    for m in proj.get("milestones", []):
        node(f"milestone:{project_id}:{m['id']}", "Milestone", m["name"], baseline=m.get("baseline"),
             actual=m.get("actual"))

    for r in recs:
        rid = f"rec:{r['record_id']}"
        node(rid, _TYPE_NODE.get(r["record_type"], "Record"), r["claim"], stance=r.get("stance"),
             quote=r["quote"][:400], doc_url=r.get("doc_url"), page=r.get("page_no"))
        edges.add((rid, pn, "CONCERNS"))
        for t in [r["theme"], *[x for x in (r.get("secondary_themes") or "").split(",") if x]]:
            tn = f"theme:{t}"
            node(tn, "Theme", t, description=tax["themes"].get(t, ""))
            edges.add((rid, tn, "ABOUT" if r["record_type"] != "commitment" else "ADDRESSES"))
        st = r.get("stakeholder_type") or "unknown"
        if r["record_type"] == "objection":
            node(f"stype:{st}", "StakeholderType", st)
            edges.add((rid, f"stype:{st}", "RAISED_BY"))
            if r.get("attributed_to") and tax["stakeholder_types"].get(st, {}).get("public"):
                on = f"org:{r['attributed_to'].lower()}"
                node(on, "Organization", r["attributed_to"], stakeholder_type=st)
                edges.add((rid, on, "RAISED_BY"))
        if r["record_type"] == "permit_outcome" and r.get("milestone_id"):
            edges.add((rid, f"milestone:{project_id}:{r['milestone_id']}", "AFFECTS"))
        dn = f"doc:{r['doc_id']}"
        node(dn, "Document", r.get("doc_title") or r["doc_id"], url=r.get("doc_url"), source_type=r.get("source_type"))
        edges.add((rid, dn, "CITED_IN"))

    for l in s.query("SELECT from_record_id, to_record_id, link_type, rationale FROM {ledger.record_links}"):
        if l["from_record_id"] in approved and l["to_record_id"] in approved:
            edges.add((f"rec:{l['from_record_id']}", f"rec:{l['to_record_id']}", l["link_type"]))

    s.execute("DELETE FROM {ledger.graph_edges} WHERE src IN (SELECT node_id FROM {ledger.graph_nodes} "
              "WHERE project_id = :p)", {"p": project_id})
    s.execute("DELETE FROM {ledger.graph_nodes} WHERE project_id = :p", {"p": project_id})
    s.upsert("ledger.graph_nodes", list(nodes.values()))
    s.upsert("ledger.graph_edges", [{"src": a, "dst": b, "edge_type": t, "props_json": "{}"} for a, b, t in edges])
    return {"nodes": len(nodes), "edges": len(edges)}
