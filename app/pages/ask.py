"""Ask: natural-language Q&A over APPROVED records only. Read-only by construction.

* Databricks Genie space built on the approved_* views (GENIE_SPACE_ID), if configured.
* Otherwise Claude via the Anthropic API (ANTHROPIC_API_KEY, an app secret in Databricks).
  Its ONLY tools are get_approved_records and get_taxonomy, taken from the shared MCP tool
  registry. It has no write tool of any kind.
"""
import json
import os

import streamlit as st
from db import header, project_picker

header("Ask (read-only)", "Answers come from human-approved records only. Agents can read the ledger; "
                          "they can never approve, edit or delete.")
pid = project_picker("ask_project")
space = os.environ.get("GENIE_SPACE_ID")
MODEL = os.environ.get("ASK_MODEL", "claude-opus-5-5")
if not space and not os.environ.get("ANTHROPIC_API_KEY"):
    st.info("Ask needs either a Genie space on the `approved_*` views (app resource `genie-space`) or an "
            "Anthropic API key (app secret resource `anthropic-api-key`). See docs/setup.md.")
    st.stop()
st.caption(f"Engine: {'Databricks Genie space ' + space if space else 'Claude ' + MODEL + ' (read-only tools)'}")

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


READ_ONLY_TOOLS = ("get_approved_records", "get_taxonomy")
SYSTEM = ("You answer questions about a renewable project's community feedback ledger using ONLY human-approved "
          "records returned by get_approved_records. Cite each point with the record's claim and its source "
          "document title. Never name private individuals. If the approved records don't answer the question, "
          "say so plainly.")


def ask_claude(qtext: str) -> str:
    import anthropic

    from core.mcp_server import TOOLS

    tools = [{"name": n, "description": TOOLS[n][0], "input_schema": TOOLS[n][1]} for n in READ_ONLY_TOOLS]
    client = anthropic.Anthropic()
    messages = [{"role": "user", "content": f"project_id={pid}. Question: {qtext}"}]
    for _ in range(8):
        resp = client.beta.messages.create(
            model=MODEL, max_tokens=16000, system=SYSTEM, tools=tools, messages=messages,
            output_config={"effort": "medium"},
            betas=["server-side-fallback-2026-07-01"], fallbacks="default")
        if resp.stop_reason == "refusal":
            return "(Claude declined to answer this question.)"
        messages.append({"role": "assistant", "content": resp.content})
        calls = [b for b in resp.content if b.type == "tool_use"]
        if resp.stop_reason != "tool_use" or not calls:
            return "\n\n".join(b.text for b in resp.content if b.type == "text") or "(no answer)"
        results = []
        for c in calls:
            if c.name not in READ_ONLY_TOOLS:  # defence in depth: only read-only tools ever run
                results.append({"type": "tool_result", "tool_use_id": c.id, "is_error": True,
                                "content": "tool not available"})
                continue
            args = dict(c.input)
            if c.name == "get_approved_records":
                args["project_id"] = pid  # pin to the project selected in the app
            try:
                out = json.dumps(TOOLS[c.name][2](args), default=str)
                results.append({"type": "tool_result", "tool_use_id": c.id, "content": out})
            except Exception as e:  # noqa: BLE001
                results.append({"type": "tool_result", "tool_use_id": c.id, "is_error": True,
                                "content": f"{type(e).__name__}: {e}"})
        messages.append({"role": "user", "content": results})
    return "(stopped after too many tool calls)"


if question:
    with st.chat_message("user"):
        st.write(question)
    with st.chat_message("assistant"), st.spinner("Reading approved records…"):
        try:
            st.markdown(ask_genie(question) if space else ask_claude(question))
        except Exception as e:  # noqa: BLE001
            st.error(f"{type(e).__name__}: {e}")
