# Community Objection Ledger (BrightNight demo)

Claude agents read public feedback about a renewable energy project and turn it into
**verified, evidence-backed records**: community objections, developer commitments and
permitting outcomes. A person approves every record in a **Databricks App** before anything
downstream uses it.

The demo project is **Deschutes Solar and BESS**: DECH bn, LLC, a BrightNight subsidiary,
on about 14,418 acres zoned Exclusive Farm Use in Wasco County, Oregon. Residents call the
area **Juniper Flat**. Every source is a real public record. The file drop holds two
synthetic files, each marked `SYNTHETIC DEMO DATA`.

| Source | Examples |
|---|---|
| State siting docket (ODOE / EFSC) | Notice of Intent, Project Order, Amended Project Order, oral comment summary, pASC exhibits (land use, retirement, public services, wildfire) |
| Local news and blogs | Columbia Gorge News, WyEast Blog |
| Legislature | Oregon Legislature (OLIS) public testimony on HB 4031 |
| Owned channels (mock) | Info-line call log, website feedback form |

## The problem it solves
Community concerns about a project are spread across PDFs, meeting summaries, news stories and
testimony. They are hard to count, and hard to connect to what the developer promised and
what the regulator later required. This ledger answers questions like:

- What are people objecting to, and who is raising it (residents, county, tribes, agencies)?
- Which concerns has BrightNight answered with a commitment, and which are still open?
- Which concerns turned into permit requirements or conditions, and where did the schedule slip?

Every answer links back to the exact sentence in the source document.

## How it works

```
public sources → ingest → LLM extraction → deterministic gates → LLM judge → HUMAN REVIEW → knowledge graph → outcome scoring
```

| Stage | Done by | What it guarantees |
|---|---|---|
| Ingest | `source-scout` agent | Respects robots.txt, skips duplicates by content hash, keeps the raw file in a Unity Catalog Volume and the text in a table |
| Entity resolution | Code (`core/tools/entities.py`) | "Deschutes Solar", "DSB", "DECH bn LLC" and "Juniper Flat" resolve to one project. "BrightNight" alone does not, because BrightNight also runs other projects |
| Extraction | `claim-extractor` agent (Sonnet) | Objection, commitment and permit-outcome records, each with a verbatim quote, theme, stance and stakeholder type |
| Gates | Code (`core/ledger/gates.py`), no LLM | Code finds the quote in the stored text and computes the character offsets. It also checks the project, theme vocabulary, dates and duplicates, and blocks names of private individuals |
| Judge | `ledger-judge` agent (a separate context) | Scores whether the quote supports the claim. It **only ranks the review queue**; it never approves |
| Human review | Databricks App | Approve, reject or edit, recorded with the reviewer's identity in an append-only audit table |
| Graph and scoring | `outcome-linker` agent + code | Links objections to commitments and permit outcomes, and scores permit risk per theme. Built from **approved records only** |
| Brief | `briefing-writer` agent | A "what changed" brief on the project timeline after each run |

## Hard rules, enforced in code
1. **Verbatim evidence.** Every record stores a quote plus character offsets into the stored
   document. The gates, the approve action and the `approved_*` views each re-check that
   `document_text[start:end] == quote`. A record without a verifiable quote can never be approved.
2. **Only people approve.** Approve, reject and edit exist only in the Databricks App. The agents'
   MCP tools have no approve, edit or delete action, and a test enforces that. Genie and the
   Ask page read approved records only. The `reviews` table is append-only at the Delta level.
3. **No profiling of private individuals.** Records name stakeholder types ("resident", "rancher").
   Names are allowed only for public bodies, officials, tribes and organizations.

## Runs every day without supervision
A **Claude cloud scheduled task** runs the pipeline every day at **6:00 AM ET** on the GitHub
repo and writes to Databricks. The same agents and tools also run locally through the
**Claude Agent SDK** (`python run.py`).

Example manual run, 15 Dec 2026 (about 6 minutes from start to finish):

| | |
|---|---|
| Documents | 2 new (file drop), 15 already stored and skipped |
| Records stored | 6 objections, 0 gate failures |
| Judge | 17 scored: 14 accept, 3 revise, 0 reject |
| Links proposed | 16 (objection → commitment, objection → permit outcome) |
| Waiting for human review | 150 records (86 objections, 39 commitments, 25 permit outcomes) |

Cloud runs are locked down. They can use only the ledger MCP tools, and a hook blocks Bash,
file edits and open web access. The fetcher only contacts hosts listed in the pipeline
config. A run refuses to start unless the Databricks backend is configured.

## The app
| Page | For | Shows |
|---|---|---|
| Review queue | Permitting, community relations | Record next to its source with the quote highlighted, gate checklist, judge rationale, Approve / Reject / Edit |
| Objection ledger | Development leads | Approved objections by theme, stakeholder type and source |
| Commitments (read-only) | Community relations | BrightNight commitments and the objections each one addresses |
| Permitting outcomes | Permitting | Milestones (baseline vs. actual), requirements and conditions linked to themes |
| Ask (read-only) | Everyone | Questions over approved records only, answered by Claude |
| Next agents | Everyone | The pilot and the two stubbed pipelines side by side, with their configs |
| Agent runs & timeline | Admins | Every run, document and brief |

The app is a demo mockup of the pattern, and a sidebar banner says so on every page. The Knowledge
graph (`app/pages/graph.py`), Portfolio (`app/pages/portfolio.py`) and the theme scorecard are
hidden from the navigation for the demo. Their code and data are still there.

## Built to be reused
Pipelines are config files (`pipelines/<name>/pipeline.yaml`). The tools, record envelope, gates,
review app and timeline are shared. Two more agents are stubbed on the same base:

- **Deadline & Clock Supervisor**: extracts legal deadlines from permit documents as
  quote-backed records and sends reminders. It never files or acts.
- **Application Completeness Gate**: checks an application against the jurisdiction's
  required exhibits before filing and returns red, amber or green.

See [docs/reuse-future-agents.md](docs/reuse-future-agents.md).

## Repo map
| Path | Contents |
|---|---|
| `.claude/agents/` | Subagent definitions (scout, extractor, judge, linker, brief writer, stubs) |
| `core/agents/orchestrator.md` | Orchestrator instructions |
| `core/mcp_server.py` | All tools as one MCP server |
| `core/ledger/` | Gates, review actions, graph, outcome scoring |
| `pipelines/` | `objection_ledger` plus the two stubs |
| `config/projects.yaml` | Project registry, aliases, milestone baseline |
| `app/` | Streamlit Databricks App |
| `databricks/` | DDL, grants, Genie notes |
| `docs/` | [Architecture](docs/architecture.md) · [Setup](docs/setup.md) · [Demo script](docs/demo-script.md) |

## Quick start
```bash
uv venv .venv && uv pip install -r requirements-pipeline.txt
pytest                         # hard-rule tests
python run.py                  # run the pipeline (Agent SDK)
streamlit run app/app.py       # open the app
```
For Databricks and cloud scheduled-task setup, see [docs/setup.md](docs/setup.md).
