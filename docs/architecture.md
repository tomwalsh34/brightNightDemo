# Architecture: Community Objection Ledger

## What it does
It turns unstructured public feedback about a project into **verified, evidence-backed
objection records**. It also tracks the developer's **responses and commitments** and
relates both to **permitting outcomes** (requirements, conditions, advisory findings, schedule
changes, approvals).

The demo project is **Deschutes Solar and BESS**: DECH bn, LLC, a BrightNight subsidiary;
about 14,418 acres zoned Exclusive Farm Use (EFU) in Wasco County, OR. Residents call the
area **Juniper Flat**.

## Pipeline pattern
This pattern is reused from the Investment Ledger reference demo, with market-price scoring
replaced by permit and schedule outcomes:

```
 public sources ─► INGEST ─► LLM EXTRACTION ─► DETERMINISTIC GATES ─► LLM JUDGE ─► HUMAN REVIEW ─► KNOWLEDGE GRAPH ─► OUTCOME SCORING
 (ODOE docket,     source-   claim-extractor   core/ledger/gates.py   ledger-judge   Databricks App   graph.py            outcomes.py
  county news,     scout     (Sonnet)          (code, no LLM)         (Opus)         (people only)    (approved only)     (approved only)
  testimony,       + entity
  file drop)       resolution
```

| Stage | Who | Guarantees |
|---|---|---|
| Ingest | `source-scout` + `core/tools/ingest.py` | robots.txt respected, 429 back-off, content-hash dedupe, raw file kept in a UC Volume, canonical text + page→offset map stored once and never rewritten |
| Entity resolution | `core/tools/entities.py` (deterministic) | 3 alias tiers: **project** names resolve on their own; **place** names (Juniper Flat/Flats) need context or a company name; **company** names (BrightNight) never resolve alone, because BrightNight also runs Biglow Solar (the Jan 2026 EFSC minutes are about Biglow and are correctly excluded) |
| Extraction | `claim-extractor` subagent | objection / commitment / permit_outcome records with a quote, theme, stance and stakeholder type |
| Gates | `gates.py` | **verbatim quote located in the stored text, with offsets computed by code**; substantive quote; project resolved in that doc; controlled vocabularies; type-specific fields; sane dates; **no private names**; dedupe |
| Judge | `ledger-judge` subagent (a different model from the extractor) | supports_claim / theme_ok / type_ok, score, verdict, rationale. **Ranks the queue only** |
| Human review | Databricks App, `core/ledger/review.py` | approve, reject, edit, signed in as the reviewer (OBO). Approve is blocked without verified evidence. Evidence is immutable. Editing revokes approval. Append-only audit trail |
| Graph | `graph.py` | nodes and edges from approved records, plus links whose two ends are approved |
| Outcome scoring | `outcome-linker` + `outcomes.py` | per-theme permit risk: objection share, materialized in an agency outcome, commitment coverage, milestone slip. **Associations, not causation** |

## Hard rules and where they are enforced
1. **Verbatim evidence.** In `gates.anchor()`: exact match first, then a typography-only
   normalisation (whitespace, curly quotes, dashes) mapped back to the original offsets. The
   stored quote is always `doc_text[char_start:char_end]`. `review.approve()` re-checks that
   slice before writing the approval.
2. **Human approval only.**
   - No review tool exists in `core/mcp_server.py`, and a test asserts this.
   - Status is derived in the `ledger.review_queue` view from the append-only `ledger.reviews`
     table, which only the app writes, with the reviewer's identity.
   - `approved_*` views require the latest review to be `approve` AND newer than the record's
     `updated_at`, so any later change by an agent revokes approval silently.
   - Agents, Genie and MCP are granted SELECT on the `approved_*` views only (`databricks/grants.sql`).
3. **Privacy.** There are no person fields at all. `attributed_to` is allowed only for public
   stakeholder types, and the attribution gate flags capitalised name patterns in claims.

## Runtimes: one toolkit, two ways to run
```
                    ┌──────────── .claude/agents/*.md (subagents) ────────────┐
                    │ source-scout · claim-extractor · ledger-judge ·         │
                    │ outcome-linker · briefing-writer  (+ 2 future stubs)    │
                    └─────────────────────────────────────────────────────────┘
 Agent SDK (run.py) ──► in-process MCP server (core.mcp_server.sdk_server) ──┐
 Cloud scheduled task ─► Claude Code + .mcp.json (python -m core.mcp_server) ┴─► core/ (tools, ledger, store)
                                                                                    │
                                    SQLite (local) ◄──── core/store.py ────► Databricks SQL warehouse + UC Volume
                                                                                    │
                                                                    Databricks App (Streamlit) ◄── reviewers (OBO)
                                                                    Genie space ◄── approved_* views only
```

- **Cloud scheduled task**: prompt "Run the objection_ledger pipeline per CLAUDE.md", on the
  repo, with a cron trigger (daily) plus an HTTP POST trigger. The orchestrator procedure is
  in `core/agents/orchestrator.md`.
- **Agent SDK**: `run.py` calls `query()` with `allowed_tools` set to the ledger tools plus
  Agent and ToolSearch, Bash/Write/Edit/Web disallowed, and `permission_mode="dontAsk"`, so
  anything not allowed is denied, never prompted.

## Situational awareness across phases
`shared.project_events` is one timeline per project. Every agent reads
`get_project_context()` at start, which returns milestones, record counts, the theme
scorecard, recent events from all agents and the last brief. Agents append events when they
finish. The objection ledger's red themes feed the Completeness Gate's scrutiny, and the
Deadline Supervisor's deadlines show up in everyone's context.

## Data model (Unity Catalog `brightnight_demo`)
- `shared`: `projects`, `project_aliases`, `milestones`, `documents` (canonical text), `document_pages`, `agent_runs`, `project_events`, Volume `raw`
- `ledger`: `records`, `gate_results`, `judge_results`, `reviews` (append-only), `commitment_tracking`, `record_links`, `graph_nodes`, `graph_edges`, `outcome_scores`, `briefs`
- Views: `review_queue`, `approved_records`, `approved_objections`, `approved_commitments`, `approved_outcomes`, `theme_scorecard`

The DDL is generated from `core/schema.py` (`databricks/ddl.sql`).

## App pages
Review queue · Objection ledger · Commitments (status/owner tracking) · Permitting outcomes
(milestones baseline vs. actual, theme scorecard, agency outcomes) · Knowledge graph ·
Portfolio (exec) · Ask (read-only: Genie, or the Agent SDK with only `get_approved_records`)
· Agent runs & timeline.

## Known limits (demo scope)
- Milestone **baselines are illustrative** (typical EFSC durations). Replace them with
  BrightNight's internal schedule.
- Facebook and Nextdoor are excluded: their terms prohibit automated collection.
- Some publishers rate-limit or bot-challenge (Columbia Gorge News sometimes returns 429;
  brightnightpower.com serves a bot challenge). The scout records these and moves on.
- The ODOE online comment docket is a Power Apps portal. Bulk export or a records request
  would be the production route.
- Large PDFs are capped by `max_pages` per source to keep runs cheap.
