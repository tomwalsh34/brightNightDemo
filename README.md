# Community Objection Ledger (BrightNight demo)

Claude agents turn unstructured public feedback about a renewable project into **verified,
evidence-backed objection records**. They track the developer's **commitments** and relate
both to **permitting outcomes**. People approve every record in a **Databricks App**.

The demo project is **Deschutes Solar and BESS** (DECH bn, LLC, a BrightNight subsidiary;
Wasco County, OR), known locally as **Juniper Flat**. The sources are real public records: the
ODOE/EFSC docket (Notice of Intent, Project Order, Amended Project Order, oral comment summary,
pASC exhibits), Columbia Gorge News, the WyEast Blog and Oregon Legislature testimony.

```
ingest → LLM extraction → deterministic gates → LLM judge → HUMAN REVIEW → knowledge graph → permit-outcome scoring
```

- **Repeatable**: the same subagents and MCP tools run as a cloud scheduled task (cron or
  HTTP trigger) or through the Claude Agent SDK (`run.py`).
- **Reusable**: one toolkit, one record envelope, one review app. The Deadline & Clock
  Supervisor and the Application Completeness Gate are stubbed on top of it
  (see [docs/reuse-future-agents.md](docs/reuse-future-agents.md)).
- **Trustworthy**: verbatim quotes with character offsets are verified in code, approval is
  human-only, agents are read-only on approved records, and there is no profiling of private
  individuals.

Start here: [docs/architecture.md](docs/architecture.md) · [docs/setup.md](docs/setup.md) · [CLAUDE.md](CLAUDE.md)

```bash
uv venv .venv && uv pip install -r requirements-pipeline.txt
pytest && python run.py && streamlit run app/app.py
```
