# Setup

## 1. Local (no Databricks needed)
```bash
uv venv .venv && uv pip install -r requirements-pipeline.txt
pytest                                  # hard-rule tests (always local: tests/conftest.py forces SQLite + a temp dir)
python run.py --ingest-only             # pull the real public sources into data/ledger.db
python run.py                           # full agentic run (Agent SDK; uses your Claude login or ANTHROPIC_API_KEY)
streamlit run app/app.py                # review queue + ledger + outcomes + graph
```

## 2. Databricks (workspace https://dbc-dceaeec2-58f6.cloud.databricks.com)
```bash
databricks configure --profile brightnight     # host above, paste a PAT
export DATABRICKS_CONFIG_PROFILE=brightnight
python -m core.setup_databricks --check        # auth, Unity Catalog, warehouses, Apps → prints DATABRICKS_WAREHOUSE_ID
export DATABRICKS_WAREHOUSE_ID=<id>
python -m core.setup_databricks --apply        # catalog brightnight_demo, schemas, Volume, tables, views, registry
python -m core.setup_databricks --migrate-local   # optional: push the local ledger up
```
Then review `databricks/grants.sql`, replace the principal names, and run it in the SQL editor.
For the scheduled task, use a service principal (`ledger-pipeline-sp`) with OAuth M2M
(`DATABRICKS_CLIENT_ID` + `DATABRICKS_CLIENT_SECRET`) rather than a personal PAT: the UC grants
only protect the review tables if the pipeline does not run as an admin.

From now on, `python run.py` writes to Databricks, because the backend switches when
`DATABRICKS_WAREHOUSE_ID` is set.

### Databricks App
```bash
databricks apps create objection-ledger
databricks sync . /Workspace/Users/<you>/objection-ledger --exclude-from .databricksignore
databricks apps deploy objection-ledger --source-code-path /Workspace/Users/<you>/objection-ledger
```
In the app's settings:
- Add a **SQL warehouse** resource (key `sql-warehouse`, CAN USE).
- Optionally add a **Genie space** resource (key `genie-space`).
- Grant the app's service principal the `ledger-app-sp` rights from `grants.sql`. It is the only
  identity that can write reviews; each action is attributed to the signed-in user's email.
- Optionally set `LEDGER_REVIEWERS` (comma-separated emails) to limit who can approve.
- Ask (read-only) uses a Genie space if the `genie-space` resource is set, otherwise Claude via the
  Anthropic API. For Claude, store the key as a secret (`databricks secrets create-scope brightnight`,
  then `databricks secrets put-secret brightnight anthropic-api-key`) and add it to the app as a
  **secret** resource with key `anthropic-api-key` (READ). Claude gets only the read-only
  `get_approved_records` and `get_taxonomy` tools.

### Genie space (read-only "Ask")
Create a Genie space on the views `ledger.approved_objections`, `ledger.approved_commitments`,
`ledger.approved_outcomes` and `ledger.theme_scorecard`. **Use views only, never the base
tables.** Suggested instructions: "Answer only from approved records. Never name private
individuals. Permit-risk scores are associations, not causation." Sample questions are on the
app's Ask page.

## 3. Cloud scheduled task (repeatable, no server)
1. Push this repo to https://github.com/tomwalsh34/brightNightDemo and connect GitHub to Claude
   (https://claude.ai/connect-github).
2. Configure the cloud environment:
   - **Setup script** (required: the ledger MCP server starts before Claude does, and Bash is
     blocked during runs): install the packages by name, because the setup script does not run from the repo folder:
     `PIP_BREAK_SYSTEM_PACKAGES=1 python3 -m pip install "claude-agent-sdk>=0.2.193,<0.3" "mcp>=1.10" "pymupdf>=1.24" "httpx>=0.27" "beautifulsoup4>=4.12" "pyyaml>=6" "pydantic>=2.7" "databricks-sdk>=0.40" "databricks-sql-connector>=3.4"`
   - **Env vars / secrets**: `DATABRICKS_HOST`, `DATABRICKS_TOKEN` (or `DATABRICKS_CLIENT_ID` +
     `DATABRICKS_CLIENT_SECRET`), `DATABRICKS_WAREHOUSE_ID`, `LEDGER_CATALOG=brightnight_demo`,
     `LEDGER_RUNTIME=cloud`. With `LEDGER_RUNTIME=cloud` the run refuses to start unless it can
     write to Databricks, and a hook in `.claude/settings.json` blocks Bash, file edits and web
     tools, so only the `mcp__ledger__*` tools can touch data.
   - **Network access**: allow `www.oregon.gov`, `olis.oregonlegislature.gov`,
     `www.columbiagorgenews.com`, `wyeastblog.org`, the Databricks host, and `pypi.org` +
     `files.pythonhosted.org` for the setup script. The tools themselves only fetch hosts named in
     `pipelines/*/pipeline.yaml` (add others with `LEDGER_EXTRA_HOSTS`).
3. Create the scheduled task (with `/schedule`, or in the Claude web app):
   - Repo: `tomwalsh34/brightNightDemo`
   - Prompt: `Run the objection_ledger pipeline per CLAUDE.md. Use runtime="cloud".`
   - Schedule: `CRON_TZ=America/New_York 0 6 * * *` (06:00 ET all year), plus the HTTP POST
     endpoint for on-demand runs (e.g. called when a new docket document is detected).
4. Each run appears in the app under **Agent runs & timeline** with `runtime=cloud`. A run that
   could not reach its tools ends with a report starting `RUN FAILED:`.
