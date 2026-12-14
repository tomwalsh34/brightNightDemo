"""The shared toolkit as ONE MCP server, usable two ways:

  * in-process from the Agent SDK:    from core.mcp_server import sdk_server
  * stdio for Claude Code / the cloud scheduled task (.mcp.json):   python -m core.mcp_server

Tools appear to Claude as mcp__ledger__<name>. Each subagent's frontmatter lists only the
tools it needs. Deliberately absent: any approve / reject / edit tool. Human review exists
only in the Databricks App (core/ledger/review.py is never imported here).
"""
from __future__ import annotations

import asyncio
import json
import os
from typing import Any, Callable

from core import config
from core.ledger import ops
from core.store import get_store
from core.tools import context, entities, fetch, ingest, notify

S, I, N, B = {"type": "string"}, {"type": "integer"}, {"type": "number"}, {"type": "boolean"}
NS = {"type": ["string", "null"]}

RECORD_SCHEMA = {
    "type": "object",
    "properties": {
        "record_type": {"type": "string", "enum": ["objection", "commitment", "permit_outcome", "deadline",
                                                   "completeness_finding"]},
        "project_id": S,
        "quote": {"type": "string", "description": "VERBATIM text copied character-for-character from the document"},
        "char_start": {"type": ["integer", "null"], "description": "optional offset hint from read_document"},
        "theme": S,
        "secondary_themes": {"type": "array", "items": S},
        "claim": {"type": "string", "description": "one neutral sentence; no private names"},
        "stance": NS, "sentiment": {"type": ["number", "null"]},
        "stakeholder_type": S, "attributed_to": NS,
        "commitment_kind": NS, "outcome_kind": NS, "event_date": NS, "milestone_id": NS,
    },
    "required": ["record_type", "project_id", "quote", "theme", "claim", "stakeholder_type"],
}


def _obj(props: dict, required: list[str] | None = None) -> dict:
    return {"type": "object", "properties": props, "required": required or []}


def _approved(a: dict) -> list[dict]:
    sql = "SELECT * FROM {ledger.approved_records} WHERE project_id = :p"
    params = {"p": a["project_id"]}
    if a.get("record_type"):
        sql += " AND record_type = :t"
        params["t"] = a["record_type"]
    return get_store().query(sql + " ORDER BY published_at", params)


# name -> (description, input schema, fn(args) -> result)
TOOLS: dict[str, tuple[str, dict, Callable[[dict], Any]]] = {
    "get_pipeline_config": (
        "Load a pipeline's config (sources, agents, models, record types).",
        _obj({"pipeline": S}, ["pipeline"]),
        lambda a: config.pipeline(a["pipeline"]),
    ),
    "get_taxonomy": (
        "Controlled vocabularies: themes, stakeholder types (and which may be named), stances, kinds.",
        _obj({"pipeline": S}),
        lambda a: config.taxonomy(a.get("pipeline") or "objection_ledger"),
    ),
    "get_project_context": (
        "Situational awareness for a project: facts, aliases, milestones, record counts, theme scorecard, "
        "recent timeline events from ALL agents, last brief. Call this first.",
        _obj({"project_id": S}, ["project_id"]),
        lambda a: context.get_project_context(a["project_id"]),
    ),
    "start_run": (
        "Register a pipeline run; returns run_id to pass to every other tool.",
        _obj({"pipeline": S, "runtime": {"type": "string", "description": "sdk | cloud | cli"}}, ["pipeline"]),
        lambda a: {"run_id": context.start_run(a["pipeline"], a.get("runtime") or os.environ.get("LEDGER_RUNTIME", "cli")),
                   "backend": config.backend()},
    ),
    "finish_run": (
        "Close a run with status (succeeded|partial|failed) and a one-paragraph summary.",
        _obj({"run_id": S, "status": S, "summary": S}, ["run_id", "status", "summary"]),
        lambda a: context.finish_run(a["run_id"], a["status"], a["summary"], ops.run_stats(a["run_id"])) or
        {"ok": True, "stats": ops.run_stats(a["run_id"])},
    ),
    "append_project_event": (
        "Append an entry to the shared per-project timeline (situational awareness across agents/phases).",
        _obj({"project_id": S, "event_type": S, "title": S, "detail": S, "source_agent": S, "pipeline": S,
              "run_id": S}, ["project_id", "event_type", "title", "source_agent", "pipeline"]),
        lambda a: {"event_id": context.append_event(a["project_id"], a["event_type"], a["title"], a.get("detail", ""),
                                                    source_agent=a["source_agent"], pipeline=a["pipeline"],
                                                    run_id=a.get("run_id"))},
    ),
    "discover_links": (
        "List links on a web page matching regex patterns (robots.txt respected).",
        _obj({"url": S, "link_pattern": S, "include_pattern": NS}, ["url", "link_pattern"]),
        lambda a: fetch.discover_links(a["url"], a["link_pattern"], a.get("include_pattern")),
    ),
    "ingest_url": (
        "Fetch a public document, store the raw file, extract canonical text with page offsets, resolve "
        "project entities, and register it. Idempotent (dedupe by URL and content hash).",
        _obj({"url": S, "source_type": S, "title": NS, "published_at": NS, "max_pages": {"type": ["integer", "null"]},
              "run_id": NS}, ["url", "source_type"]),
        lambda a: ingest.ingest_url(a["url"], a["source_type"], a.get("title"), a.get("published_at"),
                                    a.get("max_pages"), a.get("run_id")),
    ),
    "ingest_file_drop": (
        "Ingest every file in a drop folder (owned channels / SharePoint stand-in).",
        _obj({"folder": S, "source_type": S, "run_id": NS}, ["folder", "source_type"]),
        lambda a: ingest.ingest_file_drop(a["folder"], a["source_type"], a.get("run_id")),
    ),
    "list_documents_needing_extraction": (
        "Documents ingested for a project that have not had records extracted yet.",
        _obj({"project_id": NS}),
        lambda a: ops.documents_needing_extraction(a.get("project_id")),
    ),
    "read_document": (
        "Read stored canonical document text from a character offset. Quotes must be copied from here.",
        _obj({"doc_id": S, "offset": I, "length": I}, ["doc_id"]),
        lambda a: ingest.read_document(a["doc_id"], a.get("offset") or 0, a.get("length") or 12000),
    ),
    "find_in_document": (
        "Keyword search inside a long document (e.g. 'comment', 'concern', 'shall', 'require', project aliases). "
        "Returns snippets with offsets to read_document from.",
        _obj({"doc_id": S, "terms": {"type": "array", "items": S}, "window": I}, ["doc_id", "terms"]),
        lambda a: ingest.find_in_document(a["doc_id"], a["terms"], a.get("window") or 300),
    ),
    "resolve_entities": (
        "Deterministic project alias resolution for a piece of text (Deschutes Solar / DECH bn / BrightNight / "
        "Juniper Flat ...).",
        _obj({"text": S}, ["text"]),
        lambda a: entities.resolve(a["text"]),
    ),
    "submit_records": (
        "Submit candidate ledger records for ONE document. Deterministic gates run in code (verbatim evidence, "
        "taxonomy, attribution policy, dedupe...). Returns per-record gate results so you can fix and resubmit.",
        _obj({"doc_id": S, "records": {"type": "array", "items": RECORD_SCHEMA}, "run_id": NS,
              "extractor_model": NS, "pipeline": NS}, ["doc_id", "records"]),
        lambda a: ops.submit_records(a["doc_id"], a["records"], a.get("run_id"), a.get("extractor_model"),
                                     a.get("pipeline") or "objection_ledger"),
    ),
    "records_for_judging": (
        "Gate-passing records awaiting the LLM judge (no judgment, no human review), with source context.",
        _obj({"project_id": NS, "limit": I}),
        lambda a: ops.records_for_judging(a.get("project_id"), a.get("limit") or 25),
    ),
    "submit_judgments": (
        "Store judge verdicts. Judgments only rank the human review queue; they never approve anything.",
        _obj({"judgments": {"type": "array", "items": _obj({
            "record_id": S, "supports_claim": B, "theme_ok": B, "type_ok": B, "score": N,
            "verdict": {"type": "string", "enum": ["accept", "revise", "reject"]}, "rationale": S},
            ["record_id", "supports_claim", "theme_ok", "type_ok", "score", "verdict", "rationale"])},
            "model": NS, "run_id": NS}, ["judgments"]),
        lambda a: ops.submit_judgments(a["judgments"], a.get("model"), a.get("run_id")),
    ),
    "records_for_linking": (
        "Compact list of a project's objections, commitments and permit outcomes plus existing links. "
        "Pass `theme` to work one theme at a time (recommended: results stay small).",
        _obj({"project_id": S, "theme": NS}, ["project_id"]),
        lambda a: ops.records_for_linking(a["project_id"], a.get("theme")),
    ),
    "propose_links": (
        "Propose graph links: objection ADDRESSED_BY commitment; objection RESULTED_IN permit_outcome; RELATES_TO. "
        "Links only enter the knowledge graph once both ends are human-approved.",
        _obj({"links": {"type": "array", "items": _obj({
            "from_record_id": S, "to_record_id": S,
            "link_type": {"type": "string", "enum": ["ADDRESSED_BY", "RESULTED_IN", "RELATES_TO"]}, "rationale": S},
            ["from_record_id", "to_record_id", "link_type", "rationale"])}, "run_id": NS}, ["links"]),
        lambda a: ops.propose_links(a["links"], a.get("run_id")),
    ),
    "rebuild_graph_and_scores": (
        "Recompute the knowledge graph and permit-outcome theme scores from APPROVED records.",
        _obj({"project_id": S}, ["project_id"]),
        lambda a: ops.rebuild(a["project_id"]),
    ),
    "get_approved_records": (
        "READ-ONLY: human-approved records for a project (optionally one record_type).",
        _obj({"project_id": S, "record_type": NS}, ["project_id"]),
        _approved,
    ),
    "run_stats": (
        "Counts for a run (documents, records, gate failures, judgments, links, pending review).",
        _obj({"run_id": S}, ["run_id"]),
        lambda a: ops.run_stats(a["run_id"]),
    ),
    "write_brief": (
        "Store the run's 'what changed' brief (markdown) and add it to the project timeline.",
        _obj({"project_id": S, "run_id": S, "brief_md": S}, ["project_id", "run_id", "brief_md"]),
        lambda a: ops.write_brief(a["project_id"], a["run_id"], a["brief_md"]),
    ),
    "send_reminder": (
        "Send/log a reminder (Deadline & Clock Supervisor). Reminds only, never files or acts.",
        _obj({"project_id": S, "to": S, "subject": S, "body": S, "run_id": NS}, ["project_id", "to", "subject", "body"]),
        lambda a: {"event_id": notify.send_reminder(a["project_id"], a["to"], a["subject"], a["body"],
                                                    run_id=a.get("run_id"))},
    ),
}

FORBIDDEN = {"approve", "reject", "edit", "delete"}
assert not any(set(name.split("_")) & FORBIDDEN for name in TOOLS), "agents must never get review tools"


def _text(result: Any) -> str:
    return result if isinstance(result, str) else json.dumps(result, ensure_ascii=False, default=str, indent=1)


def call(name: str, args: dict) -> str:
    _, _, fn = TOOLS[name]
    return _text(fn(args))


# ------------------------------------------------------------------ Agent SDK (in-process)
def sdk_server():
    from claude_agent_sdk import create_sdk_mcp_server, tool

    def make(name: str, desc: str, schema: dict):
        @tool(name, desc, schema)
        async def _t(args: dict) -> dict:
            try:
                out = await asyncio.to_thread(call, name, args)
                return {"content": [{"type": "text", "text": out}]}
            except Exception as e:  # noqa: BLE001
                return {"content": [{"type": "text", "text": f"ERROR {type(e).__name__}: {e}"}], "is_error": True}
        return _t

    return create_sdk_mcp_server("ledger", "0.1.0", [make(n, d, s) for n, (d, s, _) in TOOLS.items()])


def tool_names(prefix: str = "mcp__ledger__") -> list[str]:
    return [prefix + n for n in TOOLS]


# ------------------------------------------------------------------ stdio (Claude Code / scheduled task)
async def _stdio() -> None:
    from claude_agent_sdk import build_tool_server
    from mcp.server.stdio import stdio_server
    from mcp.types import CallToolResult, TextContent, Tool

    tools = [Tool(name=n, description=d, inputSchema=s) for n, (d, s, _) in TOOLS.items()]

    async def run_tool(name: str, args: dict) -> CallToolResult:
        try:
            out = await asyncio.to_thread(call, name, args)
            return CallToolResult(content=[TextContent(type="text", text=out)])
        except Exception as e:  # noqa: BLE001
            return CallToolResult(content=[TextContent(type="text", text=f"ERROR {type(e).__name__}: {e}")],
                                  isError=True)

    server = build_tool_server("ledger", "0.1.0", tools, run_tool)
    async with stdio_server() as (r, w):
        await server.run(r, w, server.create_initialization_options())


if __name__ == "__main__":
    asyncio.run(_stdio())
