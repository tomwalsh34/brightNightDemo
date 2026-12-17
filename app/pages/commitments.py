"""Commitments (read-only): what the developer committed to and which objections each one answers."""
import streamlit as st
from db import header, page_no, project_picker, q

header("Commitments", "Developer responses and commitments (approved) and the objections they address.")
pid = project_picker("com_project")
com = q("SELECT * FROM {ledger.approved_commitments} WHERE project_id = :p", {"p": pid})
# Count a link only when both ends are approved and the commitment belongs to this project.
links = q("SELECT l.from_record_id, l.to_record_id, l.rationale, o.claim AS objection_claim, o.theme AS objection_theme "
          "FROM {ledger.record_links} l "
          "JOIN {ledger.approved_objections} o ON o.record_id = l.from_record_id "
          "JOIN {ledger.approved_commitments} c ON c.record_id = l.to_record_id "
          "WHERE l.link_type = 'ADDRESSED_BY' AND c.project_id = :p", {"p": pid})
open_obj = q("SELECT theme, COUNT(*) AS n FROM {ledger.approved_objections} WHERE project_id = :p "
             "AND stance IN ('oppose','concern','question') GROUP BY theme", {"p": pid})

k1, k2, k3 = st.columns(3)
k1.metric("Approved commitments", len(com))
addressed = set(links["from_record_id"]) if not links.empty else set()
k2.metric("Objections addressed (linked)", len(addressed))
k3.metric("Open objections w/o commitment",
          max(0, int(open_obj["n"].sum()) - len(addressed)) if not open_obj.empty else 0)

if com.empty:
    st.info("No approved commitments yet.")
    st.stop()

for _, c in com.iterrows():
    linked = links[links["to_record_id"] == c["record_id"]] if not links.empty else links
    with st.container(border=True):
        st.markdown(f"**{c['claim']}**")
        st.caption(f"{c['commitment_kind']} · theme {c['theme']} · {c['attributed_to'] or 'developer'} · "
                   f"[{c['doc_title']}]({c['doc_url']}) p.{page_no(c['page_no'])}")
        st.markdown(f"> {c['quote'][:500]}")
        if not linked.empty:
            st.markdown("**Addresses:** " + "; ".join(f"_{r.objection_claim}_ ({r.objection_theme})"
                                                      for r in linked.itertuples()))
