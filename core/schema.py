"""Single source of truth for tables and views, rendered for SQLite (local) or Databricks (UC).

Logical names are `schema.table`; SQL in this repo writes them as `{schema.table}` and the
store substitutes the physical name (`brightnight_demo.shared.documents` or `shared__documents`).

Hard-rule enforcement lives in the views:
  * a record is approved only if its LATEST review is `approve`, that review happened after the
    record was last modified, and the evidence gate passed (evidence_verified = 1).
  * agents / Genie are granted SELECT on the `approved_*` views only (see databricks/grants.sql).
"""
from __future__ import annotations

# column -> logical type (STR, INT, REAL, TS, DATE)
TABLES: dict[str, dict] = {
    "shared.projects": {
        "pk": ["project_id"],
        "cols": {
            "project_id": "STR", "name": "STR", "developer": "STR", "applicant": "STR",
            "jurisdiction": "STR", "county": "STR", "state": "STR", "location_label": "STR",
            "lat": "REAL", "lon": "REAL", "capacity_mw": "REAL", "storage_mwh": "REAL",
            "site_acres": "REAL", "zoning": "STR",
        },
    },
    "shared.project_aliases": {
        "pk": ["project_id", "alias"],
        "cols": {"project_id": "STR", "alias": "STR", "strength": "STR"},
    },
    "shared.milestones": {
        "pk": ["project_id", "milestone_id"],
        "cols": {"project_id": "STR", "milestone_id": "STR", "name": "STR",
                 "baseline": "DATE", "actual": "DATE", "seq": "INT"},
    },
    "shared.documents": {
        "pk": ["doc_id"],
        "cols": {
            "doc_id": "STR", "project_ids": "STR", "url": "STR", "source_type": "STR",
            "title": "STR", "published_at": "DATE", "content_hash": "STR", "raw_path": "STR",
            "mime": "STR", "n_pages": "INT", "n_chars": "INT", "text": "STR",
            "matched_aliases": "STR", "status": "STR", "ingested_at": "TS", "run_id": "STR",
        },
    },
    "shared.document_pages": {
        "pk": ["doc_id", "page_no"],
        "cols": {"doc_id": "STR", "page_no": "INT", "char_start": "INT", "char_end": "INT"},
    },
    "shared.agent_runs": {
        "pk": ["run_id"],
        "cols": {"run_id": "STR", "pipeline": "STR", "runtime": "STR", "started_at": "TS",
                 "finished_at": "TS", "status": "STR", "summary": "STR", "stats_json": "STR"},
    },
    "shared.project_events": {
        "pk": ["event_id"],
        "cols": {"event_id": "STR", "project_id": "STR", "ts": "TS", "event_type": "STR",
                 "source_agent": "STR", "pipeline": "STR", "run_id": "STR", "title": "STR",
                 "detail": "STR", "ref_id": "STR"},
    },
    "ledger.records": {
        "pk": ["record_id"],
        "cols": {
            "record_id": "STR", "record_type": "STR", "project_id": "STR", "doc_id": "STR",
            "quote": "STR", "quote_hash": "STR", "char_start": "INT", "char_end": "INT",
            "page_no": "INT", "anchor_method": "STR",
            "theme": "STR", "secondary_themes": "STR", "claim": "STR", "stance": "STR",
            "sentiment": "REAL", "stakeholder_type": "STR", "attributed_to": "STR",
            "commitment_kind": "STR", "outcome_kind": "STR", "event_date": "DATE",
            "milestone_id": "STR",
            "gates_passed": "INT", "evidence_verified": "INT", "gate_failures": "STR",
            "extractor_model": "STR", "run_id": "STR", "created_at": "TS", "updated_at": "TS",
        },
    },
    "ledger.gate_results": {
        "pk": ["record_id", "gate"],
        "cols": {"record_id": "STR", "gate": "STR", "passed": "INT", "detail": "STR",
                 "run_id": "STR"},
    },
    "ledger.judge_results": {
        "pk": ["judgment_id"],
        "cols": {"judgment_id": "STR", "record_id": "STR", "score": "REAL", "verdict": "STR",
                 "supports_claim": "INT", "theme_ok": "INT", "type_ok": "INT",
                 "rationale": "STR", "model": "STR", "run_id": "STR", "ts": "TS"},
    },
    # Append-only. Written ONLY by the Databricks App, with the reviewer's own identity.
    "ledger.reviews": {
        "pk": ["review_id"],
        "cols": {"review_id": "STR", "record_id": "STR", "action": "STR", "reviewer": "STR",
                 "ts": "TS", "note": "STR", "before_json": "STR", "after_json": "STR"},
    },
    # Human-maintained tracking of approved commitments (status/owner/due). Written by the app only.
    "ledger.commitment_tracking": {
        "pk": ["record_id"],
        "cols": {"record_id": "STR", "status": "STR", "owner": "STR", "due_date": "DATE",
                 "notes": "STR", "updated_by": "STR", "updated_at": "TS"},
    },
    "ledger.record_links": {
        "pk": ["link_id"],
        "cols": {"link_id": "STR", "from_record_id": "STR", "to_record_id": "STR",
                 "link_type": "STR", "rationale": "STR", "proposed_by": "STR",
                 "run_id": "STR", "created_at": "TS"},
    },
    "ledger.graph_nodes": {
        "pk": ["node_id"],
        "cols": {"node_id": "STR", "node_type": "STR", "label": "STR", "project_id": "STR",
                 "props_json": "STR"},
    },
    "ledger.graph_edges": {
        "pk": ["src", "dst", "edge_type"],
        "cols": {"src": "STR", "dst": "STR", "edge_type": "STR", "props_json": "STR"},
    },
    "ledger.outcome_scores": {
        "pk": ["project_id", "theme"],
        "cols": {"project_id": "STR", "theme": "STR", "objection_count": "INT",
                 "objection_share": "REAL", "support_count": "INT", "commitment_count": "INT",
                 "addressed_objections": "INT", "outcome_count": "INT", "materialized": "INT",
                 "slip_days": "INT", "permit_risk": "REAL", "rag": "STR", "computed_at": "TS"},
    },
    "ledger.briefs": {
        "pk": ["run_id", "project_id"],
        "cols": {"run_id": "STR", "project_id": "STR", "ts": "TS", "brief_md": "STR"},
    },
}

# Tables that may only ever be appended to. Enforced by the database, not just by app code:
# Delta `delta.appendOnly` in Databricks, BEFORE UPDATE/DELETE triggers in SQLite.
APPEND_ONLY = ("ledger.reviews",)

# Gates whose failure blocks approval outright (a human may still approve records that only
# failed quote_substantive / dates_valid / not_duplicate). Checked by review.approve AND by the
# approved_records view, so a review row written any other way still cannot publish such a record.
BLOCKING_GATES = ("evidence_verbatim", "project_resolved", "taxonomy", "type_fields", "attribution_policy")
_BLOCKING_SQL = ", ".join(f"'{g}'" for g in BLOCKING_GATES)

_RECORD_COLS = (
    "rec.record_id, rec.record_type, rec.project_id, rec.doc_id, rec.quote, rec.char_start, "
    "rec.char_end, rec.page_no, rec.theme, rec.secondary_themes, rec.claim, rec.stance, "
    "rec.sentiment, rec.stakeholder_type, rec.attributed_to, rec.commitment_kind, "
    "rec.outcome_kind, rec.event_date, rec.milestone_id, d.title AS doc_title, d.url AS doc_url, "
    "d.source_type, d.published_at, lr.reviewer AS approved_by, lr.ts AS approved_at"
)

VIEWS: dict[str, str] = {
    # Exactly one row per record, even if two reviews share a timestamp.
    "ledger.latest_review": """
        SELECT x.* FROM (
            SELECT r.*, ROW_NUMBER() OVER (PARTITION BY r.record_id ORDER BY r.ts DESC, r.review_id DESC) AS rn
            FROM {ledger.reviews} r) x
        WHERE x.rn = 1
    """,
    "ledger.latest_judgment": """
        SELECT x.* FROM (
            SELECT j.*, ROW_NUMBER() OVER (PARTITION BY j.record_id ORDER BY j.ts DESC, j.judgment_id DESC) AS rn
            FROM {ledger.judge_results} j) x
        WHERE x.rn = 1
    """,
    # Everything a reviewer needs in one row. Status is DERIVED from reviews, never stored.
    "ledger.review_queue": """
        SELECT rec.*, d.title AS doc_title, d.url AS doc_url, d.source_type, d.published_at,
               lj.score AS judge_score, lj.verdict AS judge_verdict, lj.rationale AS judge_rationale,
               lj.model AS judge_model,
               lr.action AS last_action, lr.reviewer AS last_reviewer, lr.ts AS last_review_ts,
               CASE WHEN lr.action = 'approve' AND lr.ts >= rec.updated_at THEN 'approved'
                    WHEN lr.action = 'reject' THEN 'rejected'
                    ELSE 'pending_review' END AS status
        FROM {ledger.records} rec
        JOIN {shared.documents} d ON d.doc_id = rec.doc_id
        LEFT JOIN {ledger.latest_judgment} lj ON lj.record_id = rec.record_id
        LEFT JOIN {ledger.latest_review} lr ON lr.record_id = rec.record_id
    """,
    "ledger.approved_records": f"""
        SELECT {_RECORD_COLS}
        FROM {{ledger.records}} rec
        JOIN {{ledger.latest_review}} lr ON lr.record_id = rec.record_id
        JOIN {{shared.documents}} d ON d.doc_id = rec.doc_id
        WHERE lr.action = 'approve' AND lr.ts >= rec.updated_at AND rec.evidence_verified = 1
          -- re-verify the evidence on every read: the stored quote must still be the exact slice
          -- of the stored document text at its offsets (catches any later edit to either)
          AND rec.char_start IS NOT NULL
          AND substr(d.text, rec.char_start + 1, rec.char_end - rec.char_start) = rec.quote
          AND NOT EXISTS (SELECT 1 FROM {{ledger.gate_results}} g
                          WHERE g.record_id = rec.record_id AND g.passed = 0 AND g.gate IN ({_BLOCKING_SQL}))
    """,
    "ledger.approved_objections": "SELECT * FROM {ledger.approved_records} WHERE record_type = 'objection'",
    "ledger.approved_commitments": "SELECT * FROM {ledger.approved_records} WHERE record_type = 'commitment'",
    "ledger.approved_outcomes": "SELECT * FROM {ledger.approved_records} WHERE record_type = 'permit_outcome'",
    "ledger.theme_scorecard": "SELECT * FROM {ledger.outcome_scores}",
}

_TYPES = {
    "sqlite": {"STR": "TEXT", "INT": "INTEGER", "REAL": "REAL", "TS": "TEXT", "DATE": "TEXT"},
    "databricks": {"STR": "STRING", "INT": "BIGINT", "REAL": "DOUBLE", "TS": "TIMESTAMP", "DATE": "DATE"},
}


def ddl(dialect: str, name_fn) -> list[str]:
    """CREATE statements for every table and view, in dependency order."""
    out: list[str] = []
    if dialect == "databricks":
        cat = name_fn("x.y").split(".")[0]
        out.append(f"CREATE CATALOG IF NOT EXISTS {cat}")
        for s in sorted({t.split(".")[0] for t in TABLES}):
            out.append(f"CREATE SCHEMA IF NOT EXISTS {cat}.{s}")
        out.append(f"CREATE VOLUME IF NOT EXISTS {cat}.shared.raw")
    for t, spec in TABLES.items():
        cols = ", ".join(f"{c} {_TYPES[dialect][ty]}" for c, ty in spec["cols"].items())
        pk = ", ".join(spec["pk"])
        if dialect == "sqlite":
            out.append(f"CREATE TABLE IF NOT EXISTS {name_fn(t)} ({cols}, PRIMARY KEY ({pk}))")
            if t in APPEND_ONLY:
                for op in ("UPDATE", "DELETE"):
                    trig = name_fn(t) + "__no_" + op.lower()
                    out.append(f"CREATE TRIGGER IF NOT EXISTS {trig} BEFORE {op} ON {name_fn(t)} "
                               f"BEGIN SELECT RAISE(ABORT, '{t} is append-only'); END")
        else:
            out.append(f"CREATE TABLE IF NOT EXISTS {name_fn(t)} ({cols}) USING DELTA")
            if t in APPEND_ONLY:
                out.append(f"ALTER TABLE {name_fn(t)} SET TBLPROPERTIES ('delta.appendOnly' = 'true')")
    for v, body in VIEWS.items():
        sql = render(body, name_fn)
        if dialect == "sqlite":
            out.append(f"DROP VIEW IF EXISTS {name_fn(v)}")
            out.append(f"CREATE VIEW {name_fn(v)} AS {sql}")
        else:
            out.append(f"CREATE OR REPLACE VIEW {name_fn(v)} AS {sql}")
    return out


def render(sql: str, name_fn) -> str:
    import re

    return re.sub(r"\{([a-z_]+\.[a-z_]+)\}", lambda m: name_fn(m.group(1)), sql)
