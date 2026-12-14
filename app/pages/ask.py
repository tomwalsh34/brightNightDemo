"""Ask: natural-language Q&A over APPROVED records only. Read-only by construction.

* In Databricks: a Genie space built on the approved_* views only (GENIE_SPACE_ID).
* Locally / fallback: a Claude Agent SDK agent whose ONLY tools are get_approved_records and
  get_taxonomy. It has no write tool of any kind.
"""
import asyncio
import importlib.util
import os

import streamlit as st
from db import header, project_picker

header("Ask (read-only)", "Answers come from human-approved records only. Agents can read the ledger; "
                          "they can never approve, edit or delete.")
pid = project_picker("ask_project")
space = os.environ.get("GENIE_SPACE_ID")
if not space and importlib.util.find_spec("claude_agent_sdk") is None:
    st.info("Ask needs a Genie space in Databricks: create one on the `approved_*` views and add it as the "
            "app's `genie-space` resource (docs/setup.md). The Claude Agent SDK fallback runs locally only.")
    st.stop()
st.caption(f"Engine: {'Databricks Genie space ' + space if space else 'Claude Agent SDK (read-only tools)'}")

examples = ["What are the top three community concerns and are any reflected in agency requirements?",
            "Which objections about wildfire have a developer commitment addressing them?",
            "What has the county said about water use?"]
cols = st.columns(len(examples))
for c, e in zip(cols, examples):
    if c.button(e, use_container_width=True):
        st.session_state["ask_q"] = e
question = st.chat_input("Ask about approved objections, commitments and outcomes") or st.session_state.pop("ask_q", None)


def ask_genie(qtext: str) -> str:
    from databricks.sdk import WorkspaceClient

    w = WorkspaceClient()
    msg = w.genie.start_conversation_and_wait(space, f"Project {pid}: {qtext}")
    parts = []
    for a in msg.attachments or []:
        if a.text:
            parts.append(a.text.content)
        if a.query:
            parts.append(f"```sql\n{a.query.query}\n```")
    return "\n\n".join(parts) or "(no answer)"


async def _ask_claude(qtext: str) -> str:
    from claude_agent_sdk import AssistantMessage, ClaudeAgentOptions, TextBlock, query

    from core.mcp_server import sdk_server

    opts = ClaudeAgentOptions(
        system_prompt=("You answer questions about a project's community feedback ledger using ONLY human-approved "
                       "records from get_approved_records. Cite record claims and their source document titles. "
                       "Never name private individuals. If approved records don't answer it, say so."),
        mcp_servers={"ledger": sdk_server()},
        allowed_tools=["mcp__ledger__get_approved_records", "mcp__ledger__get_taxonomy", "ToolSearch"],
        tools=["ToolSearch"], permission_mode="dontAsk", setting_sources=[], model="sonnet", max_turns=6)
    out = []
    async for m in query(prompt=f"project_id={pid}. Question: {qtext}", options=opts):
        if isinstance(m, AssistantMessage):
            out += [b.text for b in m.content if isinstance(b, TextBlock)]
    return out[-1] if out else "(no answer)"


if question:
    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant"), st.spinner("Reading approved records…"):
        try:
            st.markdown(ask_genie(question) if space else asyncio.run(_ask_claude(question)))
        except Exception as e:  # noqa: BLE001
            st.error(f"{type(e).__name__}: {e}")
