"""Agent SDK entrypoint: run any config-driven pipeline with the shared toolkit + subagents.

    python run.py --pipeline objection_ledger                 # full agentic run
    python run.py --pipeline objection_ledger --ingest-only   # deterministic ingest, no LLM
    python run.py --pipeline objection_ledger --rebuild       # recompute graph + scores only

The same .claude/agents/*.md subagents and the same MCP tools are used by the cloud scheduled
task (Claude Code + .mcp.json). Only the runtime differs.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT))

from core import config  # noqa: E402


def ingest_only(pipeline: str) -> None:
    from core.tools import context, fetch, ingest

    cfg = config.pipeline(pipeline)
    run_id = context.start_run(pipeline, "ingest-only")
    src = cfg.get("sources", {})
    results = []
    for d in src.get("discover", []):
        try:
            links = fetch.discover_links(d["url"], d["link_pattern"], d.get("include_pattern"))
        except Exception as e:  # noqa: BLE001
            results.append({"url": d["url"], "error": str(e)})
            continue
        for l in links:
            results.append(ingest.ingest_url(l["url"], d["source_type"], l["label"] or None,
                                             l.get("published_at"), d.get("max_pages"), run_id))
    for s in src.get("seed", []):
        results.append(ingest.ingest_url(s["url"], s["source_type"], s.get("title"), s.get("published_at"),
                                         s.get("max_pages"), run_id))
    if src.get("file_drop"):
        results += ingest.ingest_file_drop(src["file_drop"]["path"], src["file_drop"]["source_type"], run_id)
    for r in results:
        tag = "ERR " if r.get("error") else ("seen" if r.get("already_ingested") else "NEW ")
        print(f"{tag} {r.get('doc_id', ''):22} {str(r.get('project_ids', '')):6} {r.get('n_chars', '')!s:>7}  "
              f"{(r.get('title') or r.get('url') or '')[:80]}  {r.get('error', '')[:80]}")
    context.finish_run(run_id, "succeeded", f"ingest-only: {len(results)} sources")


async def agentic(pipeline: str, runtime: str, budget: float | None, verbose: bool, only: str | None = None) -> int:
    from claude_agent_sdk import (AssistantMessage, ClaudeAgentOptions, ResultMessage, SystemMessage, TextBlock,
                                  ToolUseBlock, query)

    from core.mcp_server import sdk_server, tool_names

    os.environ["LEDGER_RUNTIME"] = runtime
    orchestrator = (ROOT / "core" / "agents" / "orchestrator.md").read_text()
    models = config.pipeline(pipeline).get("models", {})
    options = ClaudeAgentOptions(
        system_prompt=orchestrator,
        cwd=str(ROOT),
        setting_sources=["project"],            # loads .claude/agents/*.md subagents + CLAUDE.md
        mcp_servers={"ledger": sdk_server()},  # the shared toolkit, in-process
        allowed_tools=[*tool_names(), "Agent", "Task", "ToolSearch"],
        disallowed_tools=["Bash", "Write", "Edit", "NotebookEdit", "WebFetch", "WebSearch"],
        permission_mode="dontAsk",              # anything not allowed above is denied, never prompted
        model=models.get("orchestrator", "opus"),
        max_budget_usd=budget,
    )
    prompt = (f"Run the `{pipeline}` pipeline end to end. runtime={runtime}. "
              f"Follow your procedure exactly and finish with the run report.")
    if only:
        from core.store import get_store

        last = get_store().scalar("SELECT run_id FROM {shared.agent_runs} WHERE pipeline = :p AND runtime != "
                                  "'ingest-only' ORDER BY started_at DESC LIMIT 1", {"p": pipeline})
        pids = ", ".join(config.pipeline(pipeline)["project_ids"])
        prompt = (f"Single-step re-run: delegate ONLY to the `{only}` subagent for project(s) {pids} with "
                  f"run_id={last}. Do not start or finish a run. Report its result.")
    t0, rc = time.time(), 0
    async for msg in query(prompt=prompt, options=options):
        if isinstance(msg, AssistantMessage):
            who = "  [sub]" if getattr(msg, "parent_tool_use_id", None) else ""
            for b in msg.content:
                if isinstance(b, TextBlock) and (verbose or not who):
                    print(f"{who} {b.text.strip()}\n")
                elif isinstance(b, ToolUseBlock):
                    if b.name in ("Agent", "Task"):
                        print(f"→ subagent {b.input.get('subagent_type')}: {b.input.get('description', '')}")
                    elif verbose or not who:
                        print(f"{who}   · {b.name.replace('mcp__ledger__', '')}"
                              f"({json.dumps(b.input, default=str)[:140]})")
        elif isinstance(msg, SystemMessage) and verbose:
            print(f"   [system:{msg.subtype}]")
        elif isinstance(msg, ResultMessage):
            rc = 1 if msg.is_error else 0
            print(f"\n== done in {time.time() - t0:.0f}s · turns={msg.num_turns} · "
                  f"cost=${(msg.total_cost_usd or 0):.2f} · error={msg.is_error}")
    return rc


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--pipeline", default="objection_ledger")
    ap.add_argument("--runtime", default=os.environ.get("LEDGER_RUNTIME", "sdk"))
    ap.add_argument("--ingest-only", action="store_true")
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--regate", action="store_true", help="re-run deterministic gates on unreviewed records")
    ap.add_argument("--only", help="run a single subagent step, e.g. --only outcome-linker")
    ap.add_argument("--budget", type=float, default=None, help="max USD for the agentic run")
    ap.add_argument("-v", "--verbose", action="store_true")
    a = ap.parse_args()
    print(f"backend={config.backend()}  pipeline={a.pipeline}")
    if a.ingest_only:
        ingest_only(a.pipeline)
        return 0
    if a.regate:
        from core.ledger import ops

        for pid in config.pipeline(a.pipeline)["project_ids"]:
            print(pid, ops.regate(pid))
        return 0
    if a.rebuild:
        from core.ledger import ops

        for pid in config.pipeline(a.pipeline)["project_ids"]:
            print(pid, ops.rebuild(pid))
        return 0
    return asyncio.run(agentic(a.pipeline, a.runtime, a.budget, a.verbose, a.only))


if __name__ == "__main__":
    raise SystemExit(main())
