"""Quality & eval (read-only): how well each pipeline task performs, run by run.

Every number on this page comes from a SELECT on tables the pipeline and the app already write
(records, gate_results, judge_results, reviews, agent_runs and the views over them). The page
writes nothing and does not import core/ledger/review.py. Each section shows the SQL behind it.
"""
import json

import pandas as pd
import streamlit as st
from db import blank, header, highlight, page_no, project_picker, q

from core.schema import BLOCKING_GATES

AWAITING = "Awaiting reviews: no record for this project has been approved, rejected or edited in the Review queue yet."

header("Quality & eval", "How each pipeline task is performing, run by run. Read-only, computed from the ledger tables.")
pid = project_picker("quality_project")
P = {"p": pid}


def sql_box(*sqls: str) -> None:
    with st.expander("SQL behind this section"):
        for s in sqls:
            st.code(" ".join(s.split()), language="sql")


def pct(n: float, d: float) -> str:
    return f"{n / d:.0%}" if d else "–"


# ---------------------------------------------------------------------------------------------
# 1. Gate catches (claim extractor + code gates)
# ---------------------------------------------------------------------------------------------
st.subheader("1 · Gate catches")
st.caption("Measures the **claim extractor**, checked by the **code gates** (core/ledger/gates.py): "
           "what the deterministic checks caught before anything reached a person.")

GATES_SQL = """
SELECT g.run_id, g.gate, COUNT(*) AS records_checked,
       SUM(CASE WHEN g.passed = 1 THEN 1 ELSE 0 END) AS passed,
       SUM(CASE WHEN g.passed = 0 THEN 1 ELSE 0 END) AS failed
FROM {ledger.gate_results} g
JOIN {ledger.records} rec ON rec.record_id = g.record_id
WHERE rec.project_id = :p
GROUP BY g.run_id, g.gate
"""
gates = q(GATES_SQL, P)
if gates.empty:
    st.info("No gate results for this project yet.")
else:
    gates["kind"] = gates["gate"].map(lambda g: "blocking" if g in BLOCKING_GATES else "advisory")
    gates["fail_rate"] = gates["failed"] / gates["records_checked"]
    gates = gates.sort_values(["run_id", "kind", "failed", "gate"], ascending=[False, False, False, True])
    st.dataframe(gates[["run_id", "gate", "kind", "records_checked", "passed", "failed", "fail_rate"]],
                 hide_index=True, width="stretch",
                 column_config={"fail_rate": st.column_config.NumberColumn("fail rate", format="percent")})
    st.caption("Blocking gates (" + ", ".join(BLOCKING_GATES) + ") make a record unapprovable. The others are "
               "advisory: a reviewer sees the failure but may still approve. Counts are the current gate results; "
               "a reviewer edit re-runs the gates on that record.")

RUNS_SQL = """
SELECT a.run_id, a.pipeline, a.runtime, a.status, a.started_at, a.stats_json,
       COUNT(rec.record_id) AS records_now,
       SUM(CASE WHEN rec.gates_passed = 0 THEN 1 ELSE 0 END) AS gate_failed_now
FROM {shared.agent_runs} a
JOIN {ledger.records} rec ON rec.run_id = a.run_id
WHERE rec.project_id = :p
GROUP BY a.run_id, a.pipeline, a.runtime, a.status, a.started_at, a.stats_json
ORDER BY a.started_at DESC
"""
runs = q(RUNS_SQL, P)
if not runs.empty:
    stats = runs["stats_json"].map(lambda s: json.loads(s) if isinstance(s, str) and s else {})
    runs["records_gate_failed (run end)"] = stats.map(lambda d: d.get("records_gate_failed"))
    runs["records_stored (run end)"] = stats.map(lambda d: d.get("records_stored"))
    st.markdown("**Per run**")
    st.dataframe(runs[["run_id", "pipeline", "runtime", "status", "started_at", "records_stored (run end)",
                       "records_gate_failed (run end)", "records_now", "gate_failed_now"]],
                 hide_index=True, width="stretch")
    st.caption("“Run end” values are the snapshot stored in shared.agent_runs.stats_json when the run finished. "
               "“Now” values are recounted from ledger.records. They differ when an extractor re-submits a corrected "
               "record (same quote, same record id) or a reviewer edit fixes a failed gate.")
sql_box(GATES_SQL, RUNS_SQL)

# ---------------------------------------------------------------------------------------------
# 2. Judge verdict mix
# ---------------------------------------------------------------------------------------------
st.subheader("2 · Judge verdict mix")
st.caption("Measures the **LLM judge** (ledger-judge agent): how it scored gate-passing records. "
           "Its scores rank the review queue; it never approves anything.")

JUDGE_SQL = """
SELECT j.run_id, j.verdict, COUNT(*) AS judgments, AVG(j.score) AS avg_score
FROM {ledger.judge_results} j
JOIN {ledger.records} rec ON rec.record_id = j.record_id
WHERE rec.project_id = :p
GROUP BY j.run_id, j.verdict
"""
COVERAGE_SQL = """
SELECT SUM(CASE WHEN rec.gates_passed = 1 THEN 1 ELSE 0 END) AS gate_passing,
       SUM(CASE WHEN rec.gates_passed = 1 AND lj.record_id IS NOT NULL THEN 1 ELSE 0 END) AS judged
FROM {ledger.records} rec
LEFT JOIN {ledger.latest_judgment} lj ON lj.record_id = rec.record_id
WHERE rec.project_id = :p
"""
judge = q(JUDGE_SQL, P)
if judge.empty:
    st.info("No judgments for this project yet.")
else:
    order = {"accept": 0, "revise": 1, "reject": 2}
    judge = judge.sort_values(["run_id", "verdict"], key=lambda c: c.map(order) if c.name == "verdict" else c,
                              ascending=[False, True])
    judge["share"] = judge["judgments"] / judge.groupby("run_id")["judgments"].transform("sum")
    cov = q(COVERAGE_SQL, P).iloc[0]
    gp, jd = int(cov["gate_passing"] or 0), int(cov["judged"] or 0)
    cols = st.columns(4)
    totals = judge.groupby("verdict")["judgments"].sum()
    for col, v in zip(cols, ["accept", "revise", "reject"]):
        col.metric(v.capitalize(), int(totals.get(v, 0)))
    cols[3].metric("Gate-passing records judged", f"{jd} / {gp}", pct(jd, gp), delta_color="off")
    left, right = st.columns([3, 2])
    left.dataframe(judge[["run_id", "verdict", "judgments", "share", "avg_score"]], hide_index=True,
                   width="stretch",
                   column_config={"share": st.column_config.NumberColumn(format="percent"),
                                  "avg_score": st.column_config.NumberColumn("avg score", format="%.2f")})
    right.bar_chart(totals.reindex(["accept", "revise", "reject"]).fillna(0), horizontal=True)
sql_box(JUDGE_SQL, COVERAGE_SQL)

# ---------------------------------------------------------------------------------------------
# Shared per-record review facts for sections 3-5 (derived status comes from ledger.review_queue)
# ---------------------------------------------------------------------------------------------
REVIEWED_SQL = """
SELECT rq.record_id, rq.status, rq.judge_verdict, rq.created_at,
       (SELECT MIN(r.ts) FROM {ledger.reviews} r WHERE r.record_id = rq.record_id) AS first_review_ts,
       (SELECT COUNT(*) FROM {ledger.reviews} r WHERE r.record_id = rq.record_id AND r.action = 'edit') AS n_edits
FROM {ledger.review_queue} rq
WHERE rq.project_id = :p
  AND EXISTS (SELECT 1 FROM {ledger.reviews} r WHERE r.record_id = rq.record_id)
"""
reviewed = q(REVIEWED_SQL, P)


def decision(row) -> str:
    if row["status"] == "rejected":
        return "rejected"
    if row["status"] == "approved":
        return "approved after edit" if row["n_edits"] else "approved (no edits)"
    return "edited, awaiting approval" if row["n_edits"] else "reviewed, approval stale"


if not reviewed.empty:
    reviewed["decision"] = reviewed.apply(decision, axis=1)

# ---------------------------------------------------------------------------------------------
# 3. Reviewer decisions (precision)
# ---------------------------------------------------------------------------------------------
st.subheader("3 · Reviewer decisions (precision)")
st.caption("Measures the **claim extractor and judge against human review**: of the records a person has looked at, "
           "how many were right as extracted.")
STATUS_SQL = """
SELECT rq.status, COUNT(*) AS records
FROM {ledger.review_queue} rq
WHERE rq.project_id = :p
GROUP BY rq.status
"""
status = q(STATUS_SQL, P)
n_total = int(status["records"].sum()) if not status.empty else 0
n_unreviewed = n_total - len(reviewed)
if reviewed.empty:
    st.info(f"{AWAITING} {n_total} records are pending review.")
else:
    cats = ["approved (no edits)", "approved after edit", "rejected", "edited, awaiting approval",
            "reviewed, approval stale"]
    counts = reviewed["decision"].value_counts().reindex(cats, fill_value=0)
    n_rev = len(reviewed)
    approved = counts["approved (no edits)"] + counts["approved after edit"]
    decided = approved + counts["rejected"]
    c = st.columns(5)
    c[0].metric("Approved (no edits)", int(counts["approved (no edits)"]), pct(counts["approved (no edits)"], n_rev), delta_color="off")
    c[1].metric("Approved after edit", int(counts["approved after edit"]), pct(counts["approved after edit"], n_rev), delta_color="off")
    c[2].metric("Rejected", int(counts["rejected"]), pct(counts["rejected"], n_rev), delta_color="off")
    pend = counts["edited, awaiting approval"] + counts["reviewed, approval stale"]
    c[3].metric("Reviewed, still pending", int(pend), pct(pend, n_rev), delta_color="off")
    c[4].metric("Not yet reviewed", n_unreviewed, f"of {n_total} records", delta_color="off")
    st.markdown(f"**Precision:** {pct(approved, decided)} of decided records were approved "
                f"({approved} of {decided}); {pct(counts['approved (no edits)'], decided)} were approved "
                f"without any edit.")
    st.dataframe(pd.DataFrame({"records": counts, "share of reviewed": counts / n_rev}).rename_axis("decision"),
                 width="stretch",
                 column_config={"share of reviewed": st.column_config.NumberColumn(format="percent")})
    st.caption(f"Shares are of the {n_rev} reviewed records (any row in ledger.reviews). Status is the derived status "
               "from ledger.review_queue; “approved (no edits)” = approved with no edit row for the record. "
               "“Approval stale” = last approved, then the record changed, so it needs approving again.")
sql_box(REVIEWED_SQL, STATUS_SQL)

# ---------------------------------------------------------------------------------------------
# 4. Judge and reviewer agreement
# ---------------------------------------------------------------------------------------------
st.subheader("4 · Judge and reviewer agreement")
st.caption("Measures the **LLM judge against human review**: does the judge's verdict predict what the reviewer did?")
if reviewed.empty:
    st.info(AWAITING)
else:
    def reviewer_col(d: str) -> str | None:
        if d == "rejected":
            return "rejected"
        if d in ("approved after edit", "edited, awaiting approval"):
            return "edited"
        if d == "approved (no edits)":
            return "approved"
        return None  # stale approval: no current decision

    a = reviewed.assign(reviewer=reviewed["decision"].map(reviewer_col))
    no_judge = int(a["judge_verdict"].isna().sum())
    no_decision = int(a["reviewer"].isna().sum())
    a = a.dropna(subset=["judge_verdict", "reviewer"])
    if a.empty:
        st.info("No reviewed record has both a judge verdict and a current reviewer decision yet.")
    else:
        a["judge"] = a["judge_verdict"].map(lambda v: "accept" if v == "accept" else "revise / reject")
        agree = ((a["judge"] == "accept") & (a["reviewer"] == "approved")) | \
                ((a["judge"] == "revise / reject") & a["reviewer"].isin(["rejected", "edited"]))
        st.metric("Agreement", pct(int(agree.sum()), len(a)), f"{int(agree.sum())} of {len(a)} reviewed records",
                  delta_color="off")
        xt = pd.crosstab(a["judge"], a["reviewer"]).reindex(index=["accept", "revise / reject"],
                                                             columns=["approved", "edited", "rejected"], fill_value=0)
        st.dataframe(xt.rename_axis(index="judge verdict", columns="reviewer decision"), width="stretch")
        with st.expander("By individual judge verdict"):
            st.dataframe(pd.crosstab(a["judge_verdict"], a["reviewer"]).reindex(
                index=["accept", "revise", "reject"], columns=["approved", "edited", "rejected"], fill_value=0),
                width="stretch")
        notes = ["Agreement = judge accept and reviewer approved without edits, or judge revise/reject and reviewer "
                 "rejected or edited. “Edited” includes records edited then approved."]
        if no_judge:
            notes.append(f"{no_judge} reviewed record(s) have no judgment and are left out.")
        if no_decision:
            notes.append(f"{no_decision} record(s) with a stale approval are left out.")
        st.caption(" ".join(notes))
sql_box(REVIEWED_SQL)

# ---------------------------------------------------------------------------------------------
# 5. Queue health
# ---------------------------------------------------------------------------------------------
st.subheader("5 · Queue health")
st.caption("Measures **human review** throughput: how much is waiting and how fast people get to it.")
PENDING_SQL = """
SELECT COUNT(*) AS pending, MIN(rq.created_at) AS oldest_created_at
FROM {ledger.review_queue} rq
WHERE rq.project_id = :p AND rq.status = 'pending_review'
"""
pend_row = q(PENDING_SQL, P).iloc[0]
now = pd.Timestamp.now(tz="UTC")


def ts(v) -> pd.Series | pd.Timestamp:
    return pd.to_datetime(v, utc=True, format="ISO8601")


def human(td: pd.Timedelta) -> str:
    h = td.total_seconds() / 3600
    return f"{h * 60:.0f} min" if h < 1 else f"{h:.1f} h" if h < 48 else f"{h / 24:.1f} days"


c = st.columns(3)
c[0].metric("Pending review", int(pend_row["pending"] or 0))
oldest = pend_row["oldest_created_at"]
c[1].metric("Oldest pending record", "–" if pd.isna(oldest) or oldest is None else human(now - ts(oldest)),
            None if pd.isna(oldest) or oldest is None else f"created {str(oldest)[:16].replace('T', ' ')} UTC",
            delta_color="off")
if reviewed.empty:
    c[2].metric("Median time to first review", "–")
    st.info(AWAITING)
else:
    lag = ts(reviewed["first_review_ts"]) - ts(reviewed["created_at"])
    c[2].metric("Median time to first review", human(lag.median()), f"over {len(lag)} reviewed records",
                delta_color="off")
st.caption("Time to first review = earliest row in ledger.reviews for a record minus the record's created_at.")
sql_box(PENDING_SQL, REVIEWED_SQL)

# ---------------------------------------------------------------------------------------------
# 6. Backtest: did the ledger see it coming?
# ---------------------------------------------------------------------------------------------
st.subheader("6 · Backtest: did the ledger see it coming?")
st.caption("Measures the **whole pipeline** (source scout, claim extractor, code gates) against what agencies did "
           "later: for each agency action, had the community already raised that theme in a document published "
           "before the action date?")

ADVERSE = ("requirement", "condition", "advisory_finding", "schedule_change", "denial")
SCOPES = {
    "Passed the code gates (includes records not yet reviewed)": "rec.gates_passed = 1",
    "Approved by a reviewer only": "rec.record_id IN (SELECT ar.record_id FROM {ledger.approved_records} ar)",
}
scope_label = st.radio("Records counted", list(SCOPES), horizontal=True, key="backtest_scope")
scope = SCOPES[scope_label]  # one of two fixed strings, never user text

BACKTEST_SQL = f"""
WITH actions AS (
  SELECT rec.record_id AS action_id, rec.outcome_kind, rec.theme, rec.claim AS action,
         COALESCE(rec.event_date, d.published_at) AS action_date
  FROM {{ledger.records}} rec JOIN {{shared.documents}} d ON d.doc_id = rec.doc_id
  WHERE rec.project_id = :p AND rec.record_type = 'permit_outcome'
    AND rec.outcome_kind IN ({", ".join(f"'{k}'" for k in ADVERSE)}) AND {scope}
),
community AS (
  SELECT rec.record_id AS objection_id, rec.theme, rec.secondary_themes, rec.stakeholder_type,
         d.source_type, d.published_at AS flagged_on
  FROM {{ledger.records}} rec JOIN {{shared.documents}} d ON d.doc_id = rec.doc_id
  WHERE rec.project_id = :p AND rec.record_type = 'objection'
    AND rec.stance IN ('oppose', 'concern', 'question') AND d.published_at IS NOT NULL AND {scope}
),
matches AS (
  SELECT a.action_id, c.objection_id, c.flagged_on, c.stakeholder_type, c.source_type,
         ROW_NUMBER() OVER (PARTITION BY a.action_id ORDER BY c.flagged_on, c.objection_id) AS rn,
         COUNT(*) OVER (PARTITION BY a.action_id) AS n_prior
  FROM actions a JOIN community c ON c.flagged_on < a.action_date
   AND (c.theme = a.theme OR ',' || COALESCE(c.secondary_themes, '') || ',' LIKE '%,' || a.theme || ',%')
),
any_prior AS (
  SELECT a.action_id, COUNT(c.objection_id) AS n_any
  FROM actions a LEFT JOIN community c ON c.flagged_on < a.action_date
  GROUP BY a.action_id
)
SELECT a.action_date, a.outcome_kind, a.theme,
       CASE WHEN a.action_date IS NULL THEN 'untestable: action has no date'
            WHEN m.n_prior > 0 THEN 'caught'
            WHEN p.n_any = 0 THEN 'missed: no community source before this date'
            ELSE 'missed: sources existed, none raised this theme' END AS result,
       m.flagged_on AS first_flagged_on, m.stakeholder_type AS first_raised_by, m.source_type AS first_source,
       COALESCE(m.n_prior, 0) AS prior_objections, a.action, a.action_id, m.objection_id AS first_objection_id
FROM actions a
LEFT JOIN matches m ON m.action_id = a.action_id AND m.rn = 1
LEFT JOIN any_prior p ON p.action_id = a.action_id
ORDER BY a.action_date, a.theme
"""
UNDATED_SQL = f"""
SELECT COUNT(*) AS undated_objections
FROM {{ledger.records}} rec JOIN {{shared.documents}} d ON d.doc_id = rec.doc_id
WHERE rec.project_id = :p AND rec.record_type = 'objection'
  AND rec.stance IN ('oppose', 'concern', 'question') AND d.published_at IS NULL AND {scope}
"""
bt = q(BACKTEST_SQL, P)
if bt.empty:
    st.info("No agency actions (requirements, conditions, advisory findings, schedule changes or denials) "
            "among the records counted." + (" " + AWAITING if "approved" in scope else ""))
else:
    tested = bt[~bt["result"].str.startswith("untestable")]
    caught = tested[tested["result"] == "caught"]
    lead = (pd.to_datetime(caught["action_date"]) - pd.to_datetime(caught["first_flagged_on"])).dt.days
    bt["lead_days"] = (pd.to_datetime(bt["action_date"]) - pd.to_datetime(bt["first_flagged_on"])).dt.days
    no_source = int((tested["result"] == "missed: no community source before this date").sum())
    not_raised = int((tested["result"] == "missed: sources existed, none raised this theme").sum())
    undated = int(q(UNDATED_SQL, P).iloc[0]["undated_objections"] or 0)

    c = st.columns(4)
    c[0].metric("Caught beforehand", f"{len(caught)} of {len(tested)}", pct(len(caught), len(tested)),
                delta_color="off")
    c[1].metric("Median lead time", f"{lead.median():.0f} days" if len(lead) else "–",
                "first community flag → agency action", delta_color="off")
    c[2].metric("Missed", no_source + not_raised,
                f"{no_source} no source yet · {not_raised} not raised", delta_color="off")
    c[3].metric("Left out (no date)", f"{len(bt) - len(tested)} actions", f"{undated} community objections",
                delta_color="off")

    st.dataframe(bt[["action_date", "outcome_kind", "theme", "result", "first_flagged_on", "lead_days",
                     "first_raised_by", "first_source", "prior_objections", "action"]],
                 hide_index=True, width="stretch",
                 column_config={"lead_days": st.column_config.NumberColumn("lead time (days)"),
                                "first_flagged_on": "first flagged", "action_date": "action date",
                                "outcome_kind": "action type", "prior_objections": "earlier objections"})

    if not caught.empty:
        # Longest lead time first, so the default example is the clearest early warning.
        by_lead = caught.assign(lead=lead).sort_values(["lead", "action_date"], ascending=[False, False])
        labels = {r["action_id"]: f"{r['action_date']} · {r['theme']} · {r['action'][:90]}"
                  for _, r in by_lead.iterrows()}
        pick = st.selectbox("Show the evidence for a caught action", list(labels), format_func=labels.get,
                            key="backtest_pick")
        row = caught[caught["action_id"] == pick].iloc[0]
        EVIDENCE_SQL = """
        SELECT rec.record_id, rec.quote, rec.char_start, rec.char_end, rec.page_no, rec.stakeholder_type,
               d.title, d.published_at, d.text
        FROM {ledger.records} rec JOIN {shared.documents} d ON d.doc_id = rec.doc_id
        WHERE rec.record_id IN (:a, :o)
        """
        ev = q(EVIDENCE_SQL, {"a": row["action_id"], "o": row["first_objection_id"]}).set_index("record_id")
        left, right = st.columns(2)
        for col, rid, label in ((left, row["first_objection_id"], "First community flag"),
                                (right, row["action_id"], "Agency action")):
            e = ev.loc[rid]
            when = "undated" if blank(e["published_at"]) else e["published_at"]
            a, b = (None, None) if blank(e["char_start"]) else (int(e["char_start"]), int(e["char_end"]))
            dated = f"{row['action_date']} (source published {when})" if rid == row["action_id"] else when
            col.markdown(f"**{label}** · {dated} · {e['stakeholder_type']} · {e['title']} · p. {page_no(e['page_no'])}")
            # Quote only (no surrounding text): source documents can list private commenters' names.
            col.markdown(highlight(e["text"] or "", a, b, ctx=0), unsafe_allow_html=True)

    st.caption("Agency action = a permit_outcome record of type requirement, condition, advisory finding, schedule "
               "change or denial, dated by its event date or else its document's publication date. Caught = at least "
               "one community objection (stance oppose, concern or question) on the same theme, primary or secondary, "
               "in a document published before that date. Theme-level match: read the evidence to judge whether it is "
               "the same specific issue. Objections from undated documents can't be placed in time and are left out. "
               "This replays the project's own history, which the theme list was designed around, so it demonstrates "
               "the method rather than testing it independently.")
sql_box(BACKTEST_SQL, UNDATED_SQL)

st.divider()
st.caption("Recall needs a labelled test set and is proposed, not built. An independent backtest on past EFSC cases "
           "with final orders is proposed, not built.")
