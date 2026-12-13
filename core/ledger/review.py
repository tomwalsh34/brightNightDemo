"""Human review actions. IMPORTED ONLY BY THE DATABRICKS APP (app/). Never exposed as an MCP tool.

* approve: refused unless the evidence gate passed (verbatim quote + offsets verified).
* edit: may change the interpretation (theme, claim, stance, stakeholder type, attribution) but
  never the evidence (quote, offsets, document). Editing bumps updated_at, so any earlier
  approval no longer counts until someone approves again.
* Every action appends a row to ledger.reviews with the reviewer's identity. Rows are never
  updated or deleted.
"""
from __future__ import annotations

import json
import uuid

from core import config
from core.ledger import ops
from core.store import Store
from core.tools.context import now

EDITABLE = ("theme", "secondary_themes", "claim", "stance", "stakeholder_type", "attributed_to",
            "commitment_kind", "outcome_kind", "event_date", "milestone_id")


class ReviewError(Exception):
    pass


def _get(store: Store, record_id: str) -> dict:
    rows = store.query("SELECT * FROM {ledger.records} WHERE record_id = :r", {"r": record_id})
    if not rows:
        raise ReviewError(f"unknown record {record_id}")
    return rows[0]


def _log(store: Store, record_id: str, action: str, reviewer: str, note: str = "",
         before: dict | None = None, after: dict | None = None) -> str:
    if not reviewer:
        raise ReviewError("reviewer identity is required")
    rid = uuid.uuid4().hex
    store.upsert("ledger.reviews", [{
        "review_id": rid, "record_id": record_id, "action": action, "reviewer": reviewer, "ts": now(),
        "note": note, "before_json": json.dumps(before or {}, default=str),
        "after_json": json.dumps(after or {}, default=str)}])
    return rid


def approve(store: Store, record_id: str, reviewer: str, note: str = "") -> str:
    rec = _get(store, record_id)
    if int(rec.get("evidence_verified") or 0) != 1 or rec.get("char_start") is None:
        raise ReviewError("cannot approve: evidence gate failed (no verifiable verbatim quote)")
    doc_text = store.scalar("SELECT text FROM {shared.documents} WHERE doc_id = :d", {"d": rec["doc_id"]}) or ""
    if doc_text[rec["char_start"]:rec["char_end"]] != rec["quote"]:
        raise ReviewError("cannot approve: stored quote no longer matches document text at its offsets")
    rid = _log(store, record_id, "approve", reviewer, note)
    _refresh(store, rec["project_id"])
    return rid


def reject(store: Store, record_id: str, reviewer: str, note: str = "") -> str:
    rec = _get(store, record_id)
    rid = _log(store, record_id, "reject", reviewer, note)
    _refresh(store, rec["project_id"])
    return rid


def edit(store: Store, record_id: str, changes: dict, reviewer: str, note: str = "") -> str:
    rec = _get(store, record_id)
    bad = [k for k in changes if k not in EDITABLE]
    if bad:
        raise ReviewError(f"not editable (evidence is immutable): {bad}")
    tax = config.taxonomy()
    if "theme" in changes and changes["theme"] not in tax["themes"]:
        raise ReviewError(f"unknown theme {changes['theme']}")
    if "stakeholder_type" in changes and changes["stakeholder_type"] not in tax["stakeholder_types"]:
        raise ReviewError(f"unknown stakeholder_type {changes['stakeholder_type']}")
    st = changes.get("stakeholder_type", rec.get("stakeholder_type"))
    if changes.get("attributed_to") and not tax["stakeholder_types"].get(st, {}).get("public"):
        raise ReviewError("named attribution is only allowed for public bodies, officials and organizations")
    before = {k: rec.get(k) for k in changes}
    upd = {"record_id": record_id, **changes, "updated_at": now()}
    store.upsert("ledger.records", [upd])
    rid = _log(store, record_id, "edit", reviewer, note, before, changes)
    _refresh(store, rec["project_id"])
    return rid


def _refresh(store: Store, project_id: str) -> None:
    from core import store as store_mod

    prev = store_mod._store
    store_mod.set_store(store)
    try:
        ops.rebuild(project_id)
    finally:
        store_mod._store = prev
