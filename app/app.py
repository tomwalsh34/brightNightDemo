"""Community Objection Ledger: review app (Streamlit).

A demo mockup of the pattern. Here it runs as a Databricks App; in production the data and this
app run on BrightNight's Google Cloud with Postgres.

Turns unstructured community feedback into verified, evidence-backed objection records, tracks
the developer's responses and commitments, and relates both to permitting outcomes.
"""
import streamlit as st

st.set_page_config(page_title="Community Objection Ledger", page_icon="⚖️", layout="wide")

# Hidden for the demo so the app matches the proposal slides: pages/graph.py (Knowledge graph) and
# pages/portfolio.py (Portfolio). The code is kept; add an st.Page line below to bring one back.
pages = {
    "Work": [
        st.Page("pages/review_queue.py", title="Review queue", icon="✅", default=True),
        st.Page("pages/ledger.py", title="Objection ledger", icon="📒"),
        st.Page("pages/commitments.py", title="Commitments", icon="🤝"),
    ],
    "Insight": [
        st.Page("pages/outcomes.py", title="Permitting outcomes", icon="📅"),
        st.Page("pages/ask.py", title="Ask (read-only)", icon="💬"),
    ],
    "Pattern": [
        st.Page("pages/next_agents.py", title="Next agents", icon="🧩"),
        st.Page("pages/runs.py", title="Agent runs & timeline", icon="⚙️"),
    ],
}
nav = st.navigation(pages)
st.sidebar.info("**Demo mockup of the pattern.** Here it runs on Databricks. In production the data and "
                "this app run on BrightNight's Google Cloud with Postgres.")
nav.run()
