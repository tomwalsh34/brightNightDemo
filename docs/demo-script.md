# Demo script (about 20 minutes)

For a technical BrightNight audience: permitting, community relations, development and data teams.

## Before the meeting
- [ ] **Approve 15 to 20 records** in the Review queue, across a few themes (wildfire, farmland,
      battery safety) and record types. Until something is approved, the graph, scorecard and
      ledger pages are empty. Keep a few records pending so you can approve one live.
- [ ] Pick one record with a strong quote to approve live. A wildfire objection from the oral
      comment summary works well.
- [ ] Pick one record the judge marked "revise" or that failed a gate, to show what is blocked.
- [ ] Open these tabs:
  - the app
  - the scheduled task page on claude.ai/code, with the latest run's log
  - the Unity Catalog `brightnight_demo` schema in Databricks
  - one source PDF on oregon.gov
- [ ] Optional: start a manual run about 10 minutes before so the run timeline shows something
      from today.

## 1. The problem (2 min)
Concerns about Deschutes Solar are spread across a state docket, meeting summaries, local news
and legislative testimony. You can't count them easily, and you can't tie them to what
BrightNight promised or what EFSC later required.

> "We want every claim on a dashboard to be traceable to a sentence a person can read."

## 2. The pipeline (3 min)
Show the diagram in the README. Make three points:
- Agents do the reading. **Code does the verification**: the quote must exist verbatim in the
  stored document at the stated offsets.
- A second model judges the records, but **only ranks them**.
- **Only a person approves**, and everything downstream uses approved records only.

## 3. It runs every day without supervision (3 min)
Open the cloud scheduled task and the latest run log. Point out:
- It runs daily at 6 AM. Re-runs skip the documents it already has.
- Entity resolution: "Juniper Flat", "DSB" and "DECH bn LLC" are one project. The January 2026
  EFSC minutes mention BrightNight but are about another project, so they are excluded.
- Honest failure: Columbia Gorge News returned a 429 rate limit, and the run reported itself as
  "partial" instead of hiding it.

## 4. Review queue: the trust moment (5 min)
- Open a record and show the quote highlighted inside the source text, then the gate checklist
  and the judge's rationale.
- **Approve it live.** The approval is recorded with your identity in an append-only table.
- Open a gate-failed or "revise" record and show that Approve is disabled, with the reasons.
- Show a resident's record: it says "resident", never a name.

## 5. From records to decisions (5 min)
- **Objection ledger:** top themes and who raises them.
- **Commitments:** for example, the Community Investment Fund ($148,060/yr) and the wildfire plan,
  each linked to the objections it answers.
- **Permitting outcomes:** milestone slip against the baseline, and which themes became Project
  Order requirements. Say this is **association, not causation**.
- **Knowledge graph:** click from a theme to an objection, then to its commitment and its condition.
- **Ask:** ask a question in plain English. It answers from approved records only.

## 6. What's next (2 min)
The same tools, gates and review app carry the next two agents:
- **Deadline & Clock Supervisor:** permit deadlines as quote-backed records, with reminders.
- **Application Completeness Gate:** red, amber or green before filing, and it checks harder
  for themes the community cares about.

Close by asking which of the two would save their team the most time.

## Likely questions
| Question | Answer |
|---|---|
| Can the AI approve or change records? | No. The agent tools have no approve, edit or delete action (a test enforces it), and the `reviews` table is append-only in Delta. |
| What if the model invents a quote? | The gate fails, because the quote has to exist character for character in the stored document. The approved views check it again on every read. |
| Facebook and Nextdoor? | Left out on purpose: their terms ban automated collection. Owned channels (info line, web form) come in through the file drop. |
| Privacy? | Private commenters appear only as a stakeholder type. Names are allowed only for public bodies, officials, tribes and organizations. |
| Cost per run? | A daily incremental run takes about 6 minutes on Sonnet. A full backfill costs more. |
| Other projects? | Add an entry to `config/projects.yaml` and the sources to the pipeline config. The Portfolio page rolls them up. |
