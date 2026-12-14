"""Commitments tracker: what the developer committed to, which objections it answers, and status."""
from datetime import date
import streamlit as st
from db import header, project_picker, q, reviewer, write_store

from core.tools.context import now

header("Commitments", "Developer responses and commitments (approved), the objections they address, and delivery status.")
pid = project_picker("com_project")
com = q("SELECT c.*, t.status AS track_status, t.owner, t.due_date, t.notes, t.updated_by "
        "FROM {ledger.approved_commitments} c LEFT JOIN {ledger.commitment_tracking} t ON t.record_id = c.record_id "
        "WHERE c.project_id = :p", {"p": pid})
links = q("SELECT l.from_record_id, l.to_record_id, l.rationale, o.claim AS objection_claim, o.theme AS objection_theme "
          "FROM {ledger.record_links} l JOIN {ledger.approved_objections} o ON o.record_id = l.from_record_id "
          "WHERE l.link_type = 'ADDRESSED_BY'")
open_obj = q("SELECT theme, COUNT(*) AS n FROM {ledger.approved_objections} WHERE project_id = :p "
             "AND stance IN ('oppose','concern','question') GROUP BY theme", {"p": pid})

k1, k2, k3 = st.columns(3)
k1.metric("Approved commitments", len(com))
addressed = set(links["from_record_id"]) if not links.empty else set()
k2.metric("Objections addressed (linked)", len(addressed))
k3.metric("Open objections w/o commitment", int(open_obj["n"].sum()) - len(addressed) if not open_obj.empty else 0)

if com.empty:
    st.info("No approved commitments yet.")
    st.stop()

STATUSES = ["proposed", "in_progress", "delivered", "at_risk", "withdrawn"]
for _, c in com.iterrows():
    linked = links[links["to_record_id"] == c["record_id"]] if not links.empty else links
    with st.container(border=True):
        a, b = st.columns([3, 2])
        a.markdown(f"**{c['claim']}**")
        a.caption(f"{c['commitment_kind']} · theme {c['theme']} · {c['attributed_to'] or 'developer'} · "
                  f"[{c['doc_title']}]({c['doc_url']}) p.{c['page_no'] or '–'}")
        a.markdown(f"> {c['quote'][:500]}")
        if not linked.empty:
            a.markdown("**Addresses:** " + "; ".join(f"_{r.objection_claim}_ ({r.objection_theme})"
                                                     for r in linked.itertuples()))
        with b.form(f"track_{c['record_id']}"):
            cur = c["track_status"] if c["track_status"] in STATUSES else "proposed"
            st_ = st.selectbox("Status", STATUSES, index=STATUSES.index(cur))
            owner = st.text_input("Owner", c["owner"] or "")
            try:
                due0 = date.fromisoformat(str(c["due_date"])[:10]) if c["due_date"] else None
            except ValueError:
                due0 = None
            due = st.date_input("Due", due0, format="YYYY-MM-DD")
            notes = st.text_area("Notes", c["notes"] or "", height=68)
            if st.form_submit_button("Save"):
                write_store().upsert("ledger.commitment_tracking", [{
                    "record_id": c["record_id"], "status": st_, "owner": owner, "due_date": due.isoformat() if due else None,
                    "notes": notes, "updated_by": reviewer(), "updated_at": now()}])
                st.toast("Saved")
                st.rerun()
            if c["updated_by"]:
                st.caption(f"last updated by {c['updated_by']}")
