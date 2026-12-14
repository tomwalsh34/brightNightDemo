"""Tests for the review-hardening rules: the database re-checks evidence, reviews are append-only,
blocking gates stop approval, edits are re-gated, failed records can be corrected, and cloud runs
cannot reach the shell, arbitrary hosts, arbitrary files or a throwaway local store."""
from __future__ import annotations

import sqlite3

import pytest

from core import config
from core.ledger import ops, review
from core.tools import fetch, files
from core.tools.context import start_run
from tests.test_ledger import _obj, doc_id, store  # noqa: F401  (fixtures)

R = "reviewer@example.com"


def _approved(store):
    return [r["record_id"] for r in store.query("SELECT record_id FROM {ledger.approved_records}")]


def test_view_rechecks_evidence_after_approval(store, doc_id):
    rid = ops.submit_records(doc_id, [_obj()])["results"][0]["record_id"]
    review.approve(store, rid, R)
    assert _approved(store) == [rid]
    # a direct write that changes the quote (bypassing the app) drops it out of the approved set
    store.execute("UPDATE {ledger.records} SET quote = 'FABRICATED QUOTE' WHERE record_id = :r", {"r": rid})
    assert _approved(store) == []


def test_reviews_are_append_only(store, doc_id):
    rid = ops.submit_records(doc_id, [_obj()])["results"][0]["record_id"]
    review.approve(store, rid, R)
    for sql in ("UPDATE {ledger.reviews} SET action = 'approve'", "DELETE FROM {ledger.reviews}"):
        with pytest.raises(sqlite3.DatabaseError, match="append-only"):
            store.execute(sql)


def test_cannot_approve_when_attribution_gate_failed(store, doc_id):
    res = ops.submit_records(doc_id, [_obj(quote="Worked for 15 years with Wasco County and has concerns",
                                           theme="farmland_efu", claim="Elizabeth Turner opposes the Goal 3 exception.")])
    rid = res["results"][0]["record_id"]
    assert review.blocking_failures(store, rid)
    with pytest.raises(review.ReviewError, match="blocking gate"):
        review.approve(store, rid, R)
    # a review row written any other way still does not publish it
    review._log(store, rid, "approve", R)
    assert _approved(store) == []
    # fixing the claim through an edit re-runs the gates, and then it can be approved
    review.edit(store, rid, {"claim": "A former county employee opposes the Goal 3 exception."}, R)
    assert review.blocking_failures(store, rid) == []
    review.approve(store, rid, R)
    assert _approved(store) == [rid]


def test_edit_cannot_introduce_private_name(store, doc_id):
    rid = ops.submit_records(doc_id, [_obj()])["results"][0]["record_id"]
    with pytest.raises(review.ReviewError, match="attribution"):
        review.edit(store, rid, {"claim": "Elizabeth Turner worries about wildfire."}, R)


def test_retype_to_private_clears_name(store, doc_id):
    rid = ops.submit_records(doc_id, [_obj(stakeholder_type="local_government", attributed_to="Wasco County")]
                             )["results"][0]["record_id"]
    review.edit(store, rid, {"stakeholder_type": "resident"}, R)
    assert store.scalar("SELECT attributed_to FROM {ledger.records} WHERE record_id = :r", {"r": rid}) is None


def test_failed_record_can_be_corrected_by_resubmission(store, doc_id):
    first = ops.submit_records(doc_id, [_obj(theme="fire")])["results"][0]
    assert first["gates_passed"] is False
    again = ops.submit_records(doc_id, [_obj(theme="wildfire")])["results"][0]
    assert again.get("duplicate") is not True and again["gates_passed"] is True
    assert again["record_id"] == first["record_id"]
    assert store.scalar("SELECT COUNT(*) FROM {ledger.records}") == 1
    # but a record that passed (or was reviewed) is never overwritten by a resubmission
    assert ops.submit_records(doc_id, [_obj(theme="water")])["results"][0].get("duplicate") is True


def test_tied_review_timestamps_give_one_status(store, doc_id):
    rid = ops.submit_records(doc_id, [_obj()])["results"][0]["record_id"]
    ts = "2026-12-14T12:00:00.000+00:00"
    store.upsert("ledger.reviews", [
        {"review_id": "a", "record_id": rid, "action": "approve", "reviewer": R, "ts": ts},
        {"review_id": "b", "record_id": rid, "action": "reject", "reviewer": R, "ts": ts}])
    rows = store.query("SELECT status FROM {ledger.review_queue} WHERE record_id = :r", {"r": rid})
    assert len(rows) == 1


def test_file_drop_confined_to_drop_root():
    for bad in ("/etc", "/proc/self", "data/../..", "../"):
        with pytest.raises(PermissionError):
            files.list_drop(bad)
    with pytest.raises(PermissionError):
        files.list_drop("/Volumes/some_other_catalog/x/y")
    assert any(p.endswith(".txt") for p in files.list_drop("data/file_drop/objection_ledger"))


def test_fetch_only_configured_hosts():
    with pytest.raises(PermissionError):
        fetch.fetch("http://169.254.169.254/latest/meta-data/")
    with pytest.raises(PermissionError):
        fetch.fetch("https://example.com/")
    assert "www.oregon.gov" in fetch.allowed_hosts()


def test_cloud_run_refuses_local_store(store, monkeypatch):
    with pytest.raises(RuntimeError):
        start_run("objection_ledger", "cloud")
    monkeypatch.setenv("LEDGER_RUNTIME", "cloud")
    with pytest.raises(RuntimeError, match="Databricks"):
        config.backend()
