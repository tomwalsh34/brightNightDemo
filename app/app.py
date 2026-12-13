"""Community Objection Ledger: Databricks App (Streamlit).

Turns unstructured community feedback into verified, evidence-backed objection records, tracks
the developer's responses and commitments, and relates both to permitting outcomes.
"""
import streamlit as st

st.set_page_config(page_title="Community Objection Ledger", page_icon="⚖️", layout="wide")

pages = {
    "Work": [
        st.Page("pages/review_queue.py", title="Review queue", icon="✅", default=True),
        st.Page("pages/ledger.py", title="Objection ledger", icon="📒"),
        st.Page("pages/commitments.py", title="Commitments", icon="🤝"),
    ],
    "Insight": [
        st.Page("pages/outcomes.py", title="Permitting outcomes", icon="📅"),
        st.Page("pages/graph.py", title="Knowledge graph", icon="🕸️"),
        st.Page("pages/portfolio.py", title="Portfolio", icon="🗺️"),
        st.Page("pages/ask.py", title="Ask (read-only)", icon="💬"),
    ],
    "System": [
        st.Page("pages/runs.py", title="Agent runs & timeline", icon="⚙️"),
    ],
}
st.navigation(pages).run()
