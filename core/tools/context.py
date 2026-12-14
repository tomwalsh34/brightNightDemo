"""Situational awareness: one per-project timeline and context shared by every agent and phase.

Every agent calls get_project_context() when it starts and append_event() when it finishes.
That way the community-sentiment agent, the Deadline & Clock Supervisor and the Completeness
Gate all see what the others learned (e.g. "wildfire is the #1 objection theme" or
"comment deadline in 9 days").
"""
from __future__ import annotations

import json
import uuid
from datetime import datetime, timezone

from core import config
from core.store import get_store
from core.tools.entities import alias_rows


_last_ts: datetime | None = None


def now() -> str:
    """Fixed-width ISO (ms precision), strictly increasing within a process so review ordering
    (approve vs. later edit) never ties. String comparison == time comparison in SQLite too."""
    global _last_ts
    from datetime import timedelta

    t = datetime.now(timezone.utc)
    t = t.replace(microsecond=t.microsecond // 1000 * 1000)
    if _last_ts is not None and t <= _last_ts:
        t = _last_ts + timedelta(milliseconds=1)
    _last_ts = t
    return t.isoformat(timespec="milliseconds")


def seed_registry() -> None:
    """Load config/projects.yaml into shared.projects / project_aliases / milestones (idempotent)."""
    s = get_store()
    cols = ["project_id", "name", "developer", "applicant", "jurisdiction", "county", "state",
            "location_label", "lat", "lon", "capacity_mw", "storage_mwh", "site_acres", "zoning"]
    s.upsert("shared.projects", [{c: p.get(c) for c in cols} for p in config.projects().values()])
    s.upsert("shared.project_aliases", alias_rows())
    ms = []
    for pid, p in config.projects().items():
        for i, m in enumerate(p.get("milestones", [])):
            ms.append({"project_id": pid, "milestone_id": m["id"], "name": m["name"],
                       "baseline": m.get("baseline"), "actual": m.get("actual"), "seq": i})
    s.upsert("shared.milestones", ms)


def start_run(pipeline: str, runtime: str) -> str:
    from core import config

    if runtime == "cloud" and config.backend() != "databricks":
        raise RuntimeError("cloud runs must write to Databricks; refusing to start on a local SQLite store")
    seed_registry()
    run_id = f"{pipeline}-{datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S')}-{uuid.uuid4().hex[:6]}"
    get_store().upsert("shared.agent_runs", [{
        "run_id": run_id, "pipeline": pipeline, "runtime": runtime, "started_at": now(), "status": "running",
    }])
    return run_id


def finish_run(run_id: str, status: str, summary: str, stats: dict | None = None) -> None:
    get_store().upsert("shared.agent_runs", [{
        "run_id": run_id, "finished_at": now(), "status": status, "summary": summary,
        "stats_json": json.dumps(stats or {}),
    }])


def append_event(project_id: str, event_type: str, title: str, detail: str = "", *,
                 source_agent: str, pipeline: str, run_id: str | None = None, ref_id: str | None = None) -> str:
    eid = uuid.uuid4().hex
    get_store().upsert("shared.project_events", [{
        "event_id": eid, "project_id": project_id, "ts": now(), "event_type": event_type,
        "source_agent": source_agent, "pipeline": pipeline, "run_id": run_id, "title": title,
        "detail": detail, "ref_id": ref_id,
    }])
    return eid


def get_project_context(project_id: str) -> dict:
    s = get_store()
    proj = config.projects().get(project_id)
    if not proj:
        return {"error": f"unknown project {project_id}"}
    counts = s.query(
        "SELECT record_type, status, COUNT(*) AS n FROM {ledger.review_queue} "
        "WHERE project_id = :p GROUP BY record_type, status", {"p": project_id})
    themes = s.query(
        "SELECT theme, objection_count, commitment_count, outcome_count, slip_days, permit_risk, rag "
        "FROM {ledger.theme_scorecard} WHERE project_id = :p ORDER BY permit_risk DESC", {"p": project_id})
    events = s.query(
        "SELECT ts, event_type, source_agent, title FROM {shared.project_events} "
        "WHERE project_id = :p ORDER BY ts DESC LIMIT 15", {"p": project_id})
    docs = s.scalar("SELECT COUNT(*) FROM {shared.documents} WHERE project_ids LIKE :p", {"p": f"%{project_id}%"})
    brief = s.query("SELECT ts, brief_md FROM {ledger.briefs} WHERE project_id = :p ORDER BY ts DESC LIMIT 1",
                    {"p": project_id})
    return {
        "project": {k: proj.get(k) for k in ("project_id", "name", "developer", "applicant", "jurisdiction",
                                              "location_label", "capacity_mw", "site_acres", "zoning")},
        "aliases": proj["aliases"],
        "milestones": proj.get("milestones", []),
        "documents_ingested": docs,
        "record_counts": counts,
        "theme_scorecard": themes,
        "recent_events": events,
        "last_brief": brief[0] if brief else None,
    }
