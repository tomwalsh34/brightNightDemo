"""Unit tests for the hard rules: verbatim evidence, human-only approval, attribution policy, reuse."""
from __future__ import annotations

import pytest

from core.ledger import ops, review
from core.ledger.gates import anchor, run_gates
from core.store import SQLiteStore, get_store, set_store
from core.tools import entities, ingest
from core.tools.context import seed_registry

DOC = (
    "Deschutes Solar and BESS\nNotice of Intent\nPublic Information Meeting\n\n"
    "Resident of Juniper Flat. Expressed concerns about wildfire risk from the facility, and that there\n"
    "isn’t an amount of defensible space that would minimize risk.\n\n"
    "Worked for 15 years with Wasco County and has concerns about the Goal 3 exception.\n"
    "DECH bn, LLC proposes a Community Investment Fund of $148,060 per year for direct impacts."
)


@pytest.fixture()
def store():
    s = SQLiteStore(":memory:")
    set_store(s)
    seed_registry()
    yield s
    set_store(None)  # type: ignore[arg-type]


@pytest.fixture()
def doc_id(store):
    r = ingest.ingest_bytes(DOC.encode(), url="test://doc", mime="text/plain", source_type="public_meeting",
                            title="fixture", published_at="2025-03-27")
    return r["doc_id"]


def _obj(**kw):
    base = dict(record_type="objection", project_id="DSB", theme="wildfire", stance="concern",
                stakeholder_type="resident", claim="A resident worries defensible space cannot minimize wildfire risk.",
                quote="Expressed concerns about wildfire risk from the facility")
    base.update(kw)
    return base


# ---------------------------------------------------------------- entity resolution
@pytest.mark.parametrize("text", [
    "The Deschutes Solar project near Maupin", "DECH bn, LLC filed", "Deschutes Solar and BESS facility",
    "BrightNight's solar project at Juniper Flat", "Stop the solar farm on Juniper Flats near Maupin",
    "Juniper Flat residents oppose the BrightNight solar plan",
])
def test_all_aliases_resolve_to_one_project(text):
    res = entities.resolve(text)
    assert [p["project_id"] for p in res["projects"]] == ["DSB"], res


def test_place_alias_without_context_is_ambiguous():
    res = entities.resolve("We drove through Juniper Flat on the way to the river.")
    assert res["projects"] == [] and res["ambiguous"][0]["project_id"] == "DSB"


def test_company_alone_never_resolves():
    # BrightNight has several Oregon projects; real case: EFSC minutes about Biglow Solar
    res = entities.resolve("BrightNight presented its solar and battery storage plans to EFSC.")
    assert res["projects"] == [] and {a["project_id"] for a in res["ambiguous"]} == {"DSB", "BGL"}
    res = entities.resolve("BrightNight and PGE presented the Biglow Solar project to EFSC.")
    assert [p["project_id"] for p in res["projects"]] == ["BGL"] and res["ambiguous"] == []


# ---------------------------------------------------------------- evidence anchoring
def test_anchor_exact_and_typography():
    s, e, m = anchor(DOC, "Goal 3 exception")
    assert DOC[s:e] == "Goal 3 exception" and m == "exact"
    # straight apostrophe + line break collapsed to a space -> still anchors, slice is the TRUE verbatim text
    q = "that there isn't an amount of defensible space"
    s, e, m = anchor(DOC, q)
    assert m == "normalized_typography" and "’" in DOC[s:e] and "\n" in DOC[s:e]


def test_anchor_rejects_paraphrase():
    assert anchor(DOC, "Expressed worries about wildfire danger") is None


# ---------------------------------------------------------------- gates via submit_records
def test_submit_records_gates(store, doc_id):
    res = ops.submit_records(doc_id, [
        _obj(),                                                               # good
        _obj(quote="The facility will certainly burn down the whole county"),  # fabricated quote
        _obj(quote="Worked for 15 years with Wasco County and has concerns", theme="farmland_efu",
             claim="Elizabeth Turner opposes the Goal 3 exception."),        # private name in claim
        _obj(quote="Community Investment Fund of $148,060 per year", record_type="commitment",
             theme="community_benefit", commitment_kind="community_benefit", stakeholder_type="developer",
             attributed_to="DECH bn, LLC", claim="Developer proposes an annual community investment fund."),
        _obj(theme="not_a_theme"),                                            # duplicate quote of #1
    ])
    r = res["results"]
    assert r[0]["gates_passed"] is True
    assert r[1]["gates_passed"] is False and any("evidence_verbatim" in f for f in r[1]["failures"])
    assert r[2]["gates_passed"] is False and any("attribution_policy" in f for f in r[2]["failures"])
    assert r[3]["gates_passed"] is True
    assert r[4].get("duplicate") is True
    rows = store.query("SELECT record_id, quote, char_start, char_end, evidence_verified FROM {ledger.records}")
    text = store.scalar("SELECT text FROM {shared.documents} WHERE doc_id = :d", {"d": doc_id})
    for row in rows:
        if row["evidence_verified"]:
            assert text[row["char_start"]:row["char_end"]] == row["quote"]


def test_tampered_offsets_fail_gate(store, doc_id):
    doc = {"text": DOC, "project_ids": "DSB", "published_at": "2025-03-27"}
    gates, comp = run_gates(_obj(quote="Goal 3 exception", char_start=0), doc, set())
    assert comp["char_start"] == DOC.index("Goal 3 exception")  # offsets recomputed by code, hint ignored


def test_quote_from_wrong_document_fails(store, doc_id):
    res = ops.submit_records(doc_id, [_obj(quote="The email is unequivocally not a service commitment letter")])
    assert res["results"][0]["gates_passed"] is False


# ---------------------------------------------------------------- human-only approval
def test_approval_rules(store, doc_id):
    res = ops.submit_records(doc_id, [_obj(), _obj(quote="this sentence does not exist in the document at all")])
    good, bad = res["results"][0]["record_id"], res["results"][1]["record_id"]
    assert store.query("SELECT * FROM {ledger.approved_objections}") == []      # nothing auto-approved
    with pytest.raises(review.ReviewError):
        review.approve(store, bad, "reviewer@example.com")                      # no verifiable quote
    with pytest.raises(review.ReviewError):
        review.approve(store, good, "")                                         # identity required
    review.approve(store, good, "reviewer@example.com")
    assert [r["record_id"] for r in store.query("SELECT * FROM {ledger.approved_objections}")] == [good]
    # editing after approval revokes approval until re-approved; evidence is immutable
    with pytest.raises(review.ReviewError):
        review.edit(store, good, {"quote": "x"}, "reviewer@example.com")
    review.edit(store, good, {"theme": "public_safety_services"}, "reviewer@example.com")
    assert store.query("SELECT * FROM {ledger.approved_objections}") == []
    review.approve(store, good, "reviewer@example.com")
    assert len(store.query("SELECT * FROM {ledger.approved_objections}")) == 1
    assert store.scalar("SELECT COUNT(*) FROM {ledger.reviews}") == 3


def test_agents_have_no_review_tools():
    from core import mcp_server

    names = set(mcp_server.TOOLS)
    assert not {n for n in names if set(n.split("_")) & {"approve", "reject", "edit", "delete"}}
    import ast

    tree = ast.parse(open(mcp_server.__file__).read())
    imported = {a.name for n in ast.walk(tree) if isinstance(n, (ast.Import, ast.ImportFrom)) for a in n.names}
    imported |= {n.module or "" for n in ast.walk(tree) if isinstance(n, ast.ImportFrom)}
    assert not any("review" in m for m in imported)  # review module is never imported by the agent surface


def test_scores_and_graph_use_only_approved(store, doc_id):
    res = ops.submit_records(doc_id, [
        _obj(),
        _obj(quote="Community Investment Fund of $148,060 per year", record_type="commitment",
             theme="community_benefit", commitment_kind="community_benefit", stakeholder_type="developer",
             claim="Developer proposes an annual community investment fund."),
    ])
    ops.rebuild("DSB")
    assert store.scalar("SELECT COUNT(*) FROM {ledger.outcome_scores}") == 0
    review.approve(store, res["results"][0]["record_id"], "r@example.com")
    sc = store.query("SELECT * FROM {ledger.outcome_scores} WHERE theme = 'wildfire'")
    assert sc and sc[0]["objection_count"] == 1
    assert store.scalar("SELECT COUNT(*) FROM {ledger.graph_nodes} WHERE node_type = 'Objection'") == 1
    assert store.scalar("SELECT COUNT(*) FROM {ledger.graph_nodes} WHERE node_type = 'Commitment'") == 0


def test_link_direction_enforced(store, doc_id):
    res = ops.submit_records(doc_id, [
        _obj(),
        _obj(quote="Community Investment Fund of $148,060 per year", record_type="commitment",
             theme="community_benefit", commitment_kind="community_benefit", stakeholder_type="developer",
             claim="Developer proposes an annual community investment fund."),
    ])
    o, c = res["results"][0]["record_id"], res["results"][1]["record_id"]
    ok = ops.propose_links([{"from_record_id": o, "to_record_id": c, "link_type": "ADDRESSED_BY", "rationale": "x"}])
    bad = ops.propose_links([{"from_record_id": c, "to_record_id": o, "link_type": "ADDRESSED_BY", "rationale": "x"},
                             {"from_record_id": o, "to_record_id": c, "link_type": "RESULTED_IN", "rationale": "x"}])
    assert ok["stored"] == 1 and bad["stored"] == 0 and len(bad["errors"]) == 2
