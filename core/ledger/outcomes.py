"""Outcome scoring: the Investment Ledger's 'market price' step, replaced by permit/schedule outcomes.

For each theme (from APPROVED records only):
  objection_share   - share of the project's objections about this theme
  materialized      - did an agency requirement / condition / advisory finding / schedule change cite it?
  coverage          - share of those objections addressed by an approved developer commitment
  slip_days         - schedule slip on milestones that outcomes about this theme are linked to
  permit_risk       - 0.45*share(normalised) + 0.35*materialized + 0.20*(1-coverage), plus up to +0.1 for slip
All of these are ASSOCIATIONS between public feedback and permitting outcomes, not causal claims.
"""
from __future__ import annotations

from collections import defaultdict
from datetime import date

from core import config
from core.store import get_store
from core.tools.context import now

ADVERSE = {"requirement", "condition", "advisory_finding", "schedule_change", "denial"}
OBJECTING = {"oppose", "concern", "question"}


def milestone_slip(project_id: str, today: date | None = None) -> dict[str, int]:
    today = today or date.today()
    out = {}
    for m in config.projects()[project_id].get("milestones", []):
        b = m.get("baseline")
        if not b:
            continue
        b = date.fromisoformat(str(b))
        a = date.fromisoformat(str(m["actual"])) if m.get("actual") else None
        if a:
            out[m["id"]] = (a - b).days
        elif today > b:
            out[m["id"]] = (today - b).days  # overdue, still open
        else:
            out[m["id"]] = 0
    return out


def _themes(r: dict) -> list[str]:
    return [r["theme"], *[x for x in (r.get("secondary_themes") or "").split(",") if x]]


def score(project_id: str, today: date | None = None) -> dict:
    s = get_store()
    recs = s.query("SELECT * FROM {ledger.approved_records} WHERE project_id = :p", {"p": project_id})
    links = s.query("SELECT from_record_id, to_record_id, link_type FROM {ledger.record_links}")
    approved = {r["record_id"]: r for r in recs}
    addressed = {l["from_record_id"] for l in links
                 if l["link_type"] == "ADDRESSED_BY" and l["from_record_id"] in approved and l["to_record_id"] in approved}
    resulted: dict[str, set] = defaultdict(set)  # objection id -> outcome ids
    for l in links:
        if l["link_type"] == "RESULTED_IN" and l["from_record_id"] in approved and l["to_record_id"] in approved:
            resulted[l["from_record_id"]].add(l["to_record_id"])
    slip = milestone_slip(project_id, today)

    agg: dict[str, dict] = defaultdict(lambda: {"obj": 0, "sup": 0, "com": 0, "addr": 0, "out": set(),
                                                "adverse": False, "slip": 0})
    for r in recs:
        if r["record_type"] == "objection":
            t = r["theme"]  # primary theme for counting
            if r.get("stance") in OBJECTING:
                agg[t]["obj"] += 1
                if r["record_id"] in addressed:
                    agg[t]["addr"] += 1
                for oid in resulted.get(r["record_id"], ()):
                    agg[t]["out"].add(oid)
            elif r.get("stance") == "support":
                agg[t]["sup"] += 1
        elif r["record_type"] == "commitment":
            for t in _themes(r):
                agg[t]["com"] += 1
        elif r["record_type"] == "permit_outcome":
            for t in _themes(r):
                agg[t]["out"].add(r["record_id"])
    for t, a in agg.items():
        for oid in a["out"]:
            o = approved.get(oid)
            if not o:
                continue
            if o.get("outcome_kind") in ADVERSE:
                a["adverse"] = True
            if o.get("milestone_id") in slip:
                a["slip"] = max(a["slip"], slip[o["milestone_id"]])

    total_obj = sum(a["obj"] for a in agg.values()) or 1
    max_share = max((a["obj"] / total_obj for a in agg.values()), default=0) or 1
    rows = []
    for t, a in agg.items():
        share = a["obj"] / total_obj
        if a["obj"]:
            coverage = a["addr"] / a["obj"]
            if a["addr"] == 0 and a["com"] > 0:  # theme-level commitment without explicit links
                coverage = 0.5
        else:
            coverage = 1.0
        risk = 0.45 * (share / max_share) + 0.35 * (1 if a["adverse"] else 0) + 0.20 * (1 - coverage)
        risk += min(0.1, max(0, a["slip"]) / 365 * 0.1)
        risk = round(min(1.0, risk), 3) if a["obj"] or a["adverse"] else 0.0
        rows.append({
            "project_id": project_id, "theme": t, "objection_count": a["obj"], "objection_share": round(share, 3),
            "support_count": a["sup"], "commitment_count": a["com"], "addressed_objections": a["addr"],
            "outcome_count": len(a["out"]), "materialized": int(a["adverse"]), "slip_days": a["slip"],
            "permit_risk": risk, "rag": "red" if risk >= 0.6 else "amber" if risk >= 0.35 else "green",
            "computed_at": now(),
        })
    s.execute("DELETE FROM {ledger.outcome_scores} WHERE project_id = :p", {"p": project_id})
    s.upsert("ledger.outcome_scores", rows)
    return {"themes_scored": len(rows), "milestone_slip_days": slip}
