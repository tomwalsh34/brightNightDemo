"""Pipeline-side ledger operations exposed to agents as MCP tools.

Agents can: submit candidate records (gates run in code), read candidates, submit judgments,
propose links, rebuild the graph and scores, and write a brief.
Agents CANNOT approve, reject or edit. Those live in core/ledger/review.py, which only the
Databricks App imports.
"""
from __future__ import annotations

import json
import uuid

from pydantic import ValidationError

from core.ledger import graph, outcomes
from core.ledger.gates import run_gates
from core.ledger.schemas import CandidateRecord, Judgment, Link
from core.store import get_store
from core.tools.context import append_event, now
from core.tools.documents import page_for_offset


def submit_records(doc_id: str, records: list[dict], run_id: str | None = None,
                   extractor_model: str | None = None, pipeline: str = "objection_ledger") -> dict:
    s = get_store()
    docs = s.query("SELECT doc_id, text, project_ids, published_at FROM {shared.documents} WHERE doc_id = :d",
                   {"d": doc_id})
    if not docs:
        return {"error": f"unknown doc_id {doc_id}"}
    doc = docs[0]
    pages = s.query("SELECT page_no, char_start, char_end FROM {shared.document_pages} WHERE doc_id = :d",
                    {"d": doc_id})
    # Only records that passed the gates, or that a human has already reviewed, block a resubmission.
    # An unreviewed record that FAILED a gate is replaced by a corrected resubmission of the same quote
    # (same quote_hash -> same record_id -> upsert), so extractors can fix their own mistakes.
    existing = {r["quote_hash"] for r in s.query(
        "SELECT rec.quote_hash FROM {ledger.records} rec WHERE rec.gates_passed = 1 "
        "OR EXISTS (SELECT 1 FROM {ledger.reviews} rv WHERE rv.record_id = rec.record_id)")}
    results, rows, gate_rows = [], [], []
    for i, raw in enumerate(records):
        try:
            cand = CandidateRecord(**raw)
        except ValidationError as e:
            results.append({"index": i, "accepted": False, "error": "schema: " + e.errors()[0]["msg"],
                            "field": ".".join(map(str, e.errors()[0]["loc"]))})
            continue
        rec = cand.model_dump()
        gates, comp = run_gates(rec, doc, existing, pipeline)
        if not next(g for g in gates if g.gate == "not_duplicate").passed:
            results.append({"index": i, "accepted": False, "duplicate": True})
            continue
        existing.add(comp["quote_hash"])
        record_id = "rec_" + comp["quote_hash"][:16]
        failures = [f"{g.gate}: {g.detail}" for g in gates if not g.passed]
        ts = now()
        rows.append({
            **{k: rec[k] for k in ("record_type", "project_id", "theme", "claim", "stance", "sentiment",
                                   "stakeholder_type", "attributed_to", "commitment_kind", "outcome_kind",
                                   "event_date", "milestone_id")},
            "record_id": record_id, "doc_id": doc_id, "quote": comp["quote"], "quote_hash": comp["quote_hash"],
            "char_start": comp["char_start"], "char_end": comp["char_end"],
            "page_no": page_for_offset(pages, comp["char_start"]), "anchor_method": comp["anchor_method"],
            "secondary_themes": ",".join(rec["secondary_themes"]),
            "gates_passed": int(not failures), "evidence_verified": int(comp["char_start"] is not None),
            "gate_failures": "; ".join(failures), "extractor_model": extractor_model, "run_id": run_id,
            "created_at": ts, "updated_at": ts,
        })
        gate_rows += [{"record_id": record_id, "gate": g.gate, "passed": int(g.passed), "detail": g.detail,
                       "run_id": run_id} for g in gates]
        results.append({"index": i, "accepted": True, "record_id": record_id, "gates_passed": not failures,
                        "failures": failures})
    s.upsert("ledger.records", rows)
    s.upsert("ledger.gate_results", gate_rows)
    s.upsert("shared.documents", [{"doc_id": doc_id, "status": "extracted"}])
    n_fail = sum(1 for r in results if r.get("accepted") and not r["gates_passed"])
    return {
        "doc_id": doc_id, "submitted": len(records), "stored": len(rows), "gate_failures": n_fail,
        "results": results,
        "hint": ("Records that failed a gate can be fixed: re-read the document and resubmit the same record "
                 "with the quote copied character-for-character and valid fields. The corrected version "
                 "replaces the failed one.") if n_fail else "",
    }


def documents_needing_extraction(project_id: str | None = None) -> list[dict]:
    sql = ("SELECT doc_id, title, source_type, published_at, n_chars, n_pages, project_ids FROM {shared.documents} "
           "WHERE status = 'ingested'")
    params = {}
    if project_id:
        sql += " AND project_ids LIKE :p"
        params["p"] = f"%{project_id}%"
    return get_store().query(sql + " ORDER BY published_at", params)


def records_for_judging(project_id: str | None = None, limit: int = 25, context_chars: int = 400) -> list[dict]:
    """Gate-passing records with no judgment and no human review yet, with surrounding context."""
    s = get_store()
    sql = ("SELECT q.record_id, q.record_type, q.theme, q.secondary_themes, q.claim, q.stance, q.stakeholder_type, "
           "q.attributed_to, q.commitment_kind, q.outcome_kind, q.quote, q.char_start, q.char_end, q.doc_id, "
           "q.doc_title FROM {ledger.review_queue} q WHERE q.gates_passed = 1 AND q.judge_score IS NULL "
           "AND q.last_action IS NULL")
    params: dict = {}
    if project_id:
        sql += " AND q.project_id = :p"
        params["p"] = project_id
    rows = s.query(sql + f" LIMIT {int(limit)}", params)
    texts: dict[str, str] = {}
    for r in rows:
        if r["doc_id"] not in texts:
            texts[r["doc_id"]] = s.scalar("SELECT text FROM {shared.documents} WHERE doc_id = :d", {"d": r["doc_id"]})
        t = texts[r["doc_id"]] or ""
        a, b = r["char_start"], r["char_end"]
        r["context"] = t[max(0, a - context_chars):a] + "<<QUOTE>>" + t[a:b] + "<</QUOTE>>" + t[b:b + context_chars]
    return rows


def submit_judgments(judgments: list[dict], model: str | None = None, run_id: str | None = None) -> dict:
    rows, errors = [], []
    for j in judgments:
        try:
            jj = Judgment(**j)
        except ValidationError as e:
            errors.append({"record_id": j.get("record_id"), "error": e.errors()[0]["msg"]})
            continue
        rows.append({"judgment_id": uuid.uuid4().hex, "record_id": jj.record_id, "score": jj.score,
                     "verdict": jj.verdict, "supports_claim": int(jj.supports_claim), "theme_ok": int(jj.theme_ok),
                     "type_ok": int(jj.type_ok), "rationale": jj.rationale, "model": model, "run_id": run_id,
                     "ts": now()})
    get_store().upsert("ledger.judge_results", rows)
    return {"stored": len(rows), "errors": errors}


def records_for_linking(project_id: str, theme: str | None = None) -> dict:
    """Compact list of objections, commitments and outcomes (gate-passing, not rejected, not judge-rejected)
    for link proposals. Pass `theme` to work theme by theme on large projects."""
    sql = ("SELECT record_id, record_type, theme, secondary_themes, claim, stance, commitment_kind, outcome_kind, "
           "milestone_id, event_date, published_at FROM {ledger.review_queue} WHERE project_id = :p "
           "AND status != 'rejected' AND gates_passed = 1 AND COALESCE(judge_verdict, '') != 'reject'")
    params = {"p": project_id}
    if theme:
        sql += " AND (theme = :t OR secondary_themes LIKE :tl)"
        params.update(t=theme, tl=f"%{theme}%")
    out: dict[str, list] = {"objection": [], "commitment": [], "permit_outcome": []}
    for r in get_store().query(sql, params):
        r = {k: v for k, v in r.items() if v not in (None, "")}
        r["claim"] = r.get("claim", "")[:180]
        out.setdefault(r.pop("record_type"), []).append(r)
    existing = get_store().query("SELECT from_record_id, to_record_id, link_type FROM {ledger.record_links}")
    themes = sorted({r["theme"] for v in out.values() for r in v})
    return {**out, "themes_present": themes, "existing_links_count": len(existing),
            "existing_links": [f"{l['from_record_id']}>{l['link_type']}>{l['to_record_id']}" for l in existing]}


def regate(project_id: str | None = None) -> dict:
    """Re-run the deterministic gates on records nobody has reviewed yet (after a rule change)."""
    s = get_store()
    sql = "SELECT * FROM {ledger.review_queue} WHERE last_action IS NULL"
    params = {}
    if project_id:
        sql += " AND project_id = :p"
        params["p"] = project_id
    recs = s.query(sql, params)
    docs: dict[str, dict] = {}
    changed = 0
    for r in recs:
        if r["doc_id"] not in docs:
            docs[r["doc_id"]] = s.query("SELECT text, project_ids, published_at FROM {shared.documents} "
                                        "WHERE doc_id = :d", {"d": r["doc_id"]})[0]
        rec = {**r, "secondary_themes": [x for x in (r.get("secondary_themes") or "").split(",") if x]}
        gates, comp = run_gates(rec, docs[r["doc_id"]], set())
        failures = [f"{g.gate}: {g.detail}" for g in gates if not g.passed]
        if int(not failures) != r["gates_passed"]:
            changed += 1
        s.upsert("ledger.gate_results", [{"record_id": r["record_id"], "gate": g.gate, "passed": int(g.passed),
                                          "detail": g.detail, "run_id": r["run_id"]} for g in gates])
        # gate fields only; updated_at untouched (nothing reviewed yet)
        s.upsert("ledger.records", [{"record_id": r["record_id"], "gates_passed": int(not failures),
                                     "gate_failures": "; ".join(failures)}])
    return {"regated": len(recs), "status_changed": changed}


LINK_TYPES = {"ADDRESSED_BY": ("objection", "commitment"), "RESULTED_IN": ("objection", "permit_outcome")}


def propose_links(links: list[dict], run_id: str | None = None, proposed_by: str = "outcome-linker") -> dict:
    s = get_store()
    types = {r["record_id"]: r["record_type"] for r in s.query("SELECT record_id, record_type FROM {ledger.records}")}
    rows, errors = [], []
    for l in links:
        try:
            ll = Link(**l)
        except ValidationError as e:
            errors.append({"link": l, "error": e.errors()[0]["msg"]})
            continue
        if ll.from_record_id not in types or ll.to_record_id not in types:
            errors.append({"link": l, "error": "unknown record id"})
            continue
        want = LINK_TYPES.get(ll.link_type)
        got = (types[ll.from_record_id], types[ll.to_record_id])
        if want and got != want:
            errors.append({"link": l, "error": f"{ll.link_type} must go {want[0]} -> {want[1]}, got {got[0]} -> {got[1]}"})
            continue
        lid = f"{ll.from_record_id}>{ll.link_type}>{ll.to_record_id}"
        rows.append({"link_id": lid, "from_record_id": ll.from_record_id, "to_record_id": ll.to_record_id,
                     "link_type": ll.link_type, "rationale": ll.rationale, "proposed_by": proposed_by,
                     "run_id": run_id, "created_at": now()})
    s.upsert("ledger.record_links", rows)
    return {"stored": len(rows), "errors": errors}


def rebuild(project_id: str) -> dict:
    """Recompute knowledge graph + outcome scores from APPROVED records only."""
    g = graph.rebuild(project_id)
    sc = outcomes.score(project_id)
    return {"graph": g, "scores": sc}


def run_stats(run_id: str) -> dict:
    s = get_store()
    return {
        "documents_ingested": s.scalar("SELECT COUNT(*) FROM {shared.documents} WHERE run_id = :r", {"r": run_id}),
        "records_stored": s.scalar("SELECT COUNT(*) FROM {ledger.records} WHERE run_id = :r", {"r": run_id}),
        "records_gate_failed": s.scalar(
            "SELECT COUNT(*) FROM {ledger.records} WHERE run_id = :r AND gates_passed = 0", {"r": run_id}),
        "judgments": s.scalar("SELECT COUNT(*) FROM {ledger.judge_results} WHERE run_id = :r", {"r": run_id}),
        "links": s.scalar("SELECT COUNT(*) FROM {ledger.record_links} WHERE run_id = :r", {"r": run_id}),
        "pending_review": s.scalar("SELECT COUNT(*) FROM {ledger.review_queue} WHERE status = 'pending_review'"),
    }


def write_brief(project_id: str, run_id: str, brief_md: str, pipeline: str = "objection_ledger") -> dict:
    get_store().upsert("ledger.briefs", [{"run_id": run_id, "project_id": project_id, "ts": now(),
                                          "brief_md": brief_md}])
    first = brief_md.strip().splitlines()[0].lstrip("# ").strip() if brief_md.strip() else "Run brief"
    eid = append_event(project_id, "brief", first[:200], brief_md, source_agent="briefing-writer",
                       pipeline=pipeline, run_id=run_id)
    return {"event_id": eid, "stats": run_stats(run_id)}


def to_json(x) -> str:
    return json.dumps(x, ensure_ascii=False, default=str, indent=1)
