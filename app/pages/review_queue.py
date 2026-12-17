"""Review queue: the only place a record can be approved. Human action, signed-in identity."""
import math

import streamlit as st
from db import blank, can_review, header, page_no, highlight, pill, project_picker, q, reviewer, store, tax, write_store

from core.ledger import review
from core.schema import BLOCKING_GATES

header("Review queue",
       "Agents propose. Deterministic gates and an LLM judge rank. A person approves. "
       "Only approved records reach the ledger, Ask and other agents.")

pid = project_picker("rq_project")
tx = tax()
status = st.sidebar.selectbox("Status", ["pending_review", "approved", "rejected", "all"], key="rq_status")
rtype = st.sidebar.selectbox("Record type", ["all", "objection", "commitment", "permit_outcome"], key="rq_type")
gate = st.sidebar.selectbox("Gates", ["all", "passed", "failed"], key="rq_gate")
sort = st.sidebar.selectbox("Sort", ["Judge score (high→low)", "Judge score (low→high)", "Newest"], key="rq_sort")
st.sidebar.caption(f"Signed in as **{reviewer()}**")

sql = "SELECT * FROM {ledger.review_queue} WHERE project_id = :p"
params = {"p": pid}
if status != "all":
    sql += " AND status = :s"
    params["s"] = status
if rtype != "all":
    sql += " AND record_type = :t"
    params["t"] = rtype
if gate != "all":
    sql += " AND gates_passed = :g"
    params["g"] = 1 if gate == "passed" else 0
df = q(sql, params)

counts = q("SELECT status, COUNT(*) AS n FROM {ledger.review_queue} WHERE project_id = :p GROUP BY status", {"p": pid})
cm = dict(zip(counts.get("status", []), counts.get("n", []))) if not counts.empty else {}
m1, m2, m3, m4 = st.columns(4)
m1.metric("Pending review", cm.get("pending_review", 0))
m2.metric("Approved", cm.get("approved", 0))
m3.metric("Rejected", cm.get("rejected", 0))
m4.metric("Gate failures (all)", int(q("SELECT COUNT(*) AS n FROM {ledger.records} WHERE project_id = :p AND "
                                       "gates_passed = 0", {"p": pid})["n"][0]))

if df.empty:
    st.info("Nothing here. Run the pipeline (`python run.py`) or change the filters.")
    st.stop()

df["judge_score"] = df["judge_score"].astype(float)
if sort.startswith("Judge score (high"):
    df = df.sort_values(["gates_passed", "judge_score"], ascending=[False, False], na_position="last")
elif sort.startswith("Judge score (low"):
    df = df.sort_values(["gates_passed", "judge_score"], ascending=[False, True], na_position="last")
else:
    df = df.sort_values("created_at", ascending=False)

left, right = st.columns([5, 7], gap="large")
with left:
    view = df[["record_type", "theme", "stance", "claim", "judge_score", "judge_verdict", "gates_passed", "status"]].copy()
    blocked = q("SELECT DISTINCT record_id FROM {ledger.gate_results} WHERE passed = 0 AND gate IN ("
                + ", ".join(f"'{g}'" for g in BLOCKING_GATES) + ")")
    blocked_ids = set(blocked["record_id"]) if not blocked.empty else set()
    # ✅ all gates passed · ⛔ a blocking gate failed (cannot be approved) · ⚠️ only an advisory gate failed
    view["gates_passed"] = [("✅" if int(gp) == 1 else "⛔" if rid in blocked_ids else "⚠️")
                            for gp, rid in zip(df["gates_passed"], df["record_id"])]
    view["stance"] = view["stance"].map(lambda s: "" if blank(s) else s)  # commitments/outcomes have no stance
    sel = st.dataframe(view, hide_index=True, use_container_width=True, height=620, on_select="rerun",
                       selection_mode="single-row",
                       column_config={"claim": st.column_config.TextColumn(width="large"),
                                      "judge_score": st.column_config.ProgressColumn(min_value=0, max_value=1,
                                                                                     format="%.2f"),
                                      "gates_passed": st.column_config.TextColumn("gates", width="small")})
    rows = sel.selection.rows if sel and sel.selection else []
idx = rows[0] if rows else 0
rec = {k: (None if isinstance(v, float) and math.isnan(v) else v) for k, v in df.iloc[idx].to_dict().items()}

with right:
    st.markdown(
        pill(rec["record_type"]) + pill(rec["theme"]) + ("" if blank(rec.get("stance")) else pill(rec["stance"]))
        + pill(rec.get("stakeholder_type") or "unknown")
        + (pill("attributed: " + rec["attributed_to"]) if rec.get("attributed_to") else "")
        + pill(rec["status"], {"approved": "rag-green", "rejected": "rag-red"}.get(rec["status"], "rag-amber")),
        unsafe_allow_html=True)
    if rec.get("source_type") == "owned_channel":
        st.markdown("<div class='synthetic'>Synthetic demo data (mock owned-channel file)</div>", unsafe_allow_html=True)
    st.subheader(rec["claim"])
    st.caption(f"Source: [{rec['doc_title']}]({rec['doc_url']}) · page {page_no(rec.get('page_no'))} · "
               f"{rec.get('source_type')} · {rec.get('published_at') or 'undated'} · record `{rec['record_id']}`")

    tab_ev, tab_gates, tab_judge, tab_hist = st.tabs(["Evidence", "Gates", "Judge", "History"])
    with tab_ev:
        text = store().scalar("SELECT text FROM {shared.documents} WHERE doc_id = :d", {"d": rec["doc_id"]}) or ""
        cs = None if rec.get("char_start") is None else int(rec["char_start"])
        ce = None if cs is None else int(rec["char_end"])
        st.markdown(highlight(text, cs, ce), unsafe_allow_html=True)
        st.caption(f"Anchor method: {rec.get('anchor_method')} · the highlighted span is exactly "
                   "doc_text[char_start:char_end] from the stored document.")
    with tab_gates:
        g = q("SELECT gate, passed, detail FROM {ledger.gate_results} WHERE record_id = :r", {"r": rec["record_id"]})
        for _, r in g.iterrows():
            icon = "✅" if r["passed"] else "⛔" if r["gate"] in BLOCKING_GATES else "⚠️"
            st.markdown(f"{icon} **{r['gate']}** <span style='color:#888'>{r['detail'] or ''}"
                        f"</span>", unsafe_allow_html=True)
    with tab_judge:
        if rec.get("judge_verdict"):
            st.markdown(f"**{rec['judge_verdict'].upper()}** · score {float(rec['judge_score']):.2f} · "
                        f"{rec.get('judge_model') or ''}")
            st.write(rec.get("judge_rationale"))
        else:
            st.write("Not judged yet.")
        st.caption("The judge only orders this queue. It cannot approve.")
    with tab_hist:
        h = q("SELECT ts, action, reviewer, note, before_json, after_json FROM {ledger.reviews} WHERE record_id = :r "
              "ORDER BY ts DESC", {"r": rec["record_id"]})
        if h.empty:
            st.write("No reviews yet.")
        else:
            st.dataframe(h, hide_index=True, use_container_width=True)

    st.divider()
    evidence_ok = int(rec.get("evidence_verified") or 0) == 1
    blocking = review.blocking_failures(store(), rec["record_id"])
    may_review, why_not = can_review()
    can_approve = evidence_ok and not blocking and may_review
    block_reason = ("no verifiable verbatim quote (evidence gate failed)" if not evidence_ok
                    else "blocking gate failed: " + "; ".join(blocking) if blocking
                    else why_not if not may_review else None)
    note = st.text_input("Review note (optional)", key=f"note_{rec['record_id']}")
    b1, b2, b3 = st.columns(3)
    if b1.button("Approve", type="primary", disabled=not can_approve, use_container_width=True,
                 help=None if can_approve else f"Blocked: {block_reason}"):
        try:
            review.approve(write_store(), rec["record_id"], reviewer(), note)
            st.toast("Approved", icon="✅")
            st.rerun()
        except review.ReviewError as e:
            st.error(str(e))
    if b2.button("Reject", use_container_width=True, disabled=not may_review):
        review.reject(write_store(), rec["record_id"], reviewer(), note)
        st.toast("Rejected", icon="🗑️")
        st.rerun()
    if not evidence_ok:
        b3.markdown("⛔ **Evidence gate failed.** This record cannot be approved.")
    elif blocking:
        b3.markdown("⛔ **Blocking gate failed.** Fix it with an edit below, or reject.")
    elif not may_review:
        b3.markdown(f"🔒 {why_not}")
    elif int(rec.get("gates_passed") or 0) == 0:
        b3.markdown("⚠️ **Advisory gate failed** (see Gates). It flags the record for a closer look but does "
                    "not block approval.")

    with st.expander("Edit interpretation (evidence is immutable)"):
        themes = list(tx["themes"])
        stypes = list(tx["stakeholder_types"])
        with st.form(f"edit_{rec['record_id']}"):
            new_theme = st.selectbox("Theme", themes, index=themes.index(rec["theme"]) if rec["theme"] in themes else 0)
            new_claim = st.text_area("Claim", rec["claim"])
            new_stance = st.selectbox("Stance", [None, *tx["stances"]],
                                      index=([None, *tx["stances"]].index(rec.get("stance"))
                                             if rec.get("stance") in tx["stances"] else 0))
            new_st = st.selectbox("Stakeholder type", stypes,
                                  index=stypes.index(rec["stakeholder_type"]) if rec.get("stakeholder_type") in stypes else 0)
            new_attr = st.text_input("Attributed to (public bodies/officials/orgs only)", rec.get("attributed_to") or "")
            if st.form_submit_button("Save edit"):
                changes = {k: v for k, v in {"theme": new_theme, "claim": new_claim, "stance": new_stance,
                                             "stakeholder_type": new_st, "attributed_to": new_attr or None}.items()
                           if v != (rec.get(k) or None if k == "attributed_to" else rec.get(k))}
                if changes:
                    try:
                        review.edit(write_store(), rec["record_id"], changes, reviewer(), note)
                        st.toast("Saved. The record needs approval again.", icon="✏️")
                        st.rerun()
                    except review.ReviewError as e:
                        st.error(str(e))
