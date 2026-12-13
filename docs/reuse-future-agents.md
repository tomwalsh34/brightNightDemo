# Reuse: from the Objection Ledger to the next agents

The objection ledger is the first pipeline on a shared toolkit. Each new agent is a **new
pipeline config, one or two new subagent prompts and a record type**. It needs no new
infrastructure, store, review UI or audit model.

## The common approach
1. **Ingest once, cite forever.** Every document becomes canonical text plus a page→offset
   map (`core/tools/ingest.py`). Every finding from any agent points at
   `doc_id + char_start/char_end + page_no`.
2. **One record envelope** (`core/ledger/schemas.py`): only the `record_type` and vocabulary
   change.
3. **Deterministic gates before any LLM judgment** (`core/ledger/gates.py`): verbatim
   evidence, taxonomy, type fields, dates, attribution, dedupe.
4. **An independent LLM judge** ranks the queue, using a different model from the extractor.
5. **A human approves in the app**. Agents stay read-only on approved records.
6. **A shared project timeline** (`shared.project_events`) gives every agent situational
   awareness of the others.
7. **Two runtimes, one definition**: a cloud scheduled task (cron, HTTP POST or GitHub event)
   or the Agent SDK embedded in an app or job.

## Reuse matrix

| Component | Objection Ledger (built) | Deadline & Clock Supervisor (stub) | Application Completeness Gate (stub) |
|---|---|---|---|
| Trigger | cron daily + HTTP | **file drop** (SharePoint stand-in) + daily reminder sweep | HTTP, on demand before filing |
| `source-scout` + `ingest_url` / `ingest_file_drop` | ✅ | ✅ (permit docs as they arrive) | ✅ (application exhibits, rules, past incompleteness letters) |
| `entities.resolve` (alias tiers) | ✅ | ✅ (which project a permit belongs to) | ✅ |
| `read_document` / `find_in_document` | ✅ | ✅ | ✅ |
| Record envelope + `submit_records` | objection, commitment, permit_outcome | **deadline** (`event_date` required by the gate) | **completeness_finding** |
| Evidence gate (verbatim + offsets) | ✅ | ✅ the sentence that creates the deadline | ✅ the rule text and the exhibit text (both sides of a mismatch) |
| `ledger-judge` | ✅ | ✅ (is the date computed correctly?) | ✅ (is the finding real?) |
| Human review in the app | ✅ | ✅ the permitting lead sets the **owner** | ✅ the permitting lead accepts the findings |
| `get_project_context` / `append_project_event` | ✅ reads deadlines and completeness status | ✅ writes `deadline_found`, `reminder_sent` | ✅ writes `completeness_status` RED/AMBER/GREEN |
| `notify.send_reminder` | – | ✅ T-14 / T-7 / T-1. **Reminds only, never files** | – |
| Graph / scoring | themes ↔ commitments ↔ outcomes | deadline → milestone (AFFECTS) | finding → exhibit; reads `theme_scorecard` |
| New code needed | – | 1 subagent prompt + taxonomy + reminder schedule | 1 subagent prompt + taxonomy + a jurisdiction rules file (EFSC OAR 345-021 exhibit list) + number-consistency checks |

## How each future agent runs
**Deadline & Clock Supervisor** (`pipelines/deadline_supervisor/`, `.claude/agents/deadline-extractor.md`)
1. A permit document lands in the drop folder. Today that is `data/file_drop/deadline_supervisor`
   or a UC Volume path; in production it is a SharePoint library through a connector. That
   triggers the scheduled task over HTTP.
2. The scout ingests it, and the deadline-extractor submits `deadline` records. Each one
   carries the verbatim sentence, the page and the computed date.
3. The judge checks the date arithmetic. The permitting lead approves and assigns an owner.
4. A daily sweep sends reminders for approved deadlines. Every reminder is logged to the
   timeline. The agent never files or acts.

**Application Completeness Gate** (`pipelines/completeness_gate/`, `.claude/agents/completeness-checker.md`)
1. Before filing, a person triggers it. The scout ingests the application exhibits (for DSB,
   the 18 pASC exhibits on the ODOE page), the jurisdiction rules and past incompleteness letters.
2. The checker emits findings for missing exhibits, cross-document number mismatches (acres, MW,
   MWh, setbacks, water volumes) and unaddressed prior-incompleteness issues, with quotes on both sides.
3. Situational awareness: themes the objection ledger marks red (e.g. water, wildfire) raise
   the bar for the matching exhibits.
4. It returns RED/AMBER/GREEN, appended to the timeline, so the permitting lead fixes gaps
   before the agency finds them.

## Situational awareness in practice
- Real example from this demo: the Wasco County planning department flagged **inconsistent
  water-use projections (20–54 million gallons)**. In the ledger that is a `permit_outcome`
  (advisory finding, theme `water`). The Completeness Gate's number-consistency check should
  then treat water volumes as a priority cross-check, and the Deadline Supervisor would pick
  up the county's comment deadlines from the same docket.
- Any agent can answer "what do we know about this project right now?" with one call to
  `get_project_context`.

## Adding a new agent: checklist
1. `pipelines/<name>/pipeline.yaml` (sources, trigger, record_types, agents) and `taxonomy.yaml`.
2. `.claude/agents/<extractor>.md` with only the tools it needs.
3. If it needs a new type-specific rule, add one branch in `gates.run_gates` (type_fields).
4. Add a page or a filter in the app if the review needs a different view (often the generic
   queue is enough).
5. Create a cloud scheduled task: prompt "Run the `<name>` pipeline per CLAUDE.md", plus a trigger.
