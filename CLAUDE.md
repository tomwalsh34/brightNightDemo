# BrightNight demo: Community Objection Ledger

Agents turn public community feedback about a project (Deschutes Solar and BESS, Wasco County,
OR, also known as "Juniper Flat") into verified, evidence-backed objection records. They also
track developer commitments and relate both to permitting outcomes. Humans approve every
record in a Databricks App.

## Running a pipeline (this is what the cloud scheduled task does)
When asked to "run the <name> pipeline":
1. Act as the orchestrator described in `core/agents/orchestrator.md`, as the MAIN agent
   (subagents cannot spawn subagents).
2. Use the `ledger` MCP server tools (`mcp__ledger__*`, see `.mcp.json`) and the subagents in
   `.claude/agents/`. Pass `runtime="cloud"` to `start_run` when running as a scheduled task.
3. Do not edit repository files during a run, and do not use Bash/WebFetch to collect data. All
   data access goes through the MCP tools, which enforce robots.txt, the gates and the storage rules.

Programmatic equivalent (Agent SDK): `python run.py --pipeline objection_ledger`.

## Hard rules
- Every record carries a verbatim quote plus character offsets into the stored document text.
  `core/ledger/gates.py` verifies this in code. A record without a verifiable quote can never
  be approved.
- Approval, rejection and edits happen ONLY in the Databricks App (`app/`, via
  `core/ledger/review.py`). No MCP tool may approve, reject, edit or delete. A test enforces this.
- No profiling of private individuals: attribution is by stakeholder type. Names are allowed
  only for public bodies, officials, tribes and organizations.

## Layout
- `core/tools/`: reusable tools (fetch, documents, entities, ingest, files, context, notify)
- `core/ledger/`: the generic ledger pattern (schemas, gates, ops, review, graph, outcomes)
- `core/mcp_server.py`: all tools as one MCP server (in-process for the SDK, stdio for Claude Code)
- `core/store.py` + `core/schema.py`: SQLite locally, Databricks SQL warehouse when
  `DATABRICKS_WAREHOUSE_ID` is set
- `pipelines/<name>/`: config-only pipelines (objection_ledger; stubs: deadline_supervisor, completeness_gate)
- `config/projects.yaml`: project registry, alias tiers, milestones
- `app/`: Streamlit Databricks App. `databricks/`: DDL, grants, Genie notes

## Dev commands
- `pytest`: hard-rule tests
- `python run.py --ingest-only`: deterministic ingest, no LLM
- `python run.py --rebuild`: recompute the graph and scores
- `streamlit run app/app.py`: the app (locally against SQLite)
- `python -m core.setup_databricks --check | --apply | --migrate-local`
