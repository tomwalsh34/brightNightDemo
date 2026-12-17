# Demo script (about 20 minutes)

For a technical BrightNight audience: permitting, community relations, development and data teams.

## Before the meeting
- [ ] **Approve 15 to 20 records** in the Review queue, across a few themes (wildfire, farmland,
      battery safety) and record types. Until something is approved, the ledger, commitments
      and outcomes pages are empty. Keep a few records pending so you can approve one live.
- [ ] Keep this record pending to approve live: **"A resident said project water use would draw on
      rivers and affect rural wells"** (`rec_9fddc97940219dcf`, OLIS testimony on HB 4031, judge
      0.88). No name appears in its source context, and it sets up the water example in the close.
- [ ] For "what is blocked", use one of the two **evidence_verbatim** failures: the tribal
      first-foods record (`rec_007d01616d8b4930`) or the fire-district resources record
      (`rec_fe47d95da674ad1f`). Approve is disabled on both. **Avoid the "visual screening such as
      berms or trees" record** (`rec_3aa7e0d7cb8637cc`). It fails only `quote_substantive`, an
      advisory gate (⚠️ in the list), so Approve stays enabled.
- [ ] Use light mode on the demo machine. The evidence box is now readable in dark mode too, but
      light mode is what has been checked.
- [ ] Open these tabs:
  - the app
  - the scheduled task page on claude.ai/code, with the latest run's log
  - the app's Next agents page, for the close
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
- **Approve it live** (the water record above). The approval is recorded with your identity in an
  append-only table.
- Point out that the record is attributed to **"resident"**: the ledger stores a stakeholder type,
  never a person's name. Use the water record for this. Don't open the approved wildfire
  evacuation record in the Review queue: its 600 characters of news-article context name
  residents. (The Objection ledger page shows only a short window around each quote.)
- Open the tribal first-foods or fire-district record and show that Approve is disabled, with
  the evidence gate as the reason. ⛔ means blocking; ⚠️ means an advisory gate flagged it.

## 5. From records to decisions (5 min)
- **Objection ledger:** top themes and who raises them.
- **Commitments:** for example, the Community Investment Fund ($148,060/yr) and the wildfire plan,
  each linked to the objections it answers.
- **Permitting outcomes:** milestone slip against the baseline, and which themes became Project
  Order requirements. Say this is **association, not causation**.
- **Ask:** ask a question in plain English. It answers from approved records only.

## 6. What's next (2 min)
Open the **Next agents** page. The same tools, gates and review app carry the next two agents:
- **Deadline & Clock Supervisor:** permit deadlines as quote-backed records, with reminders at
  14, 7 and 1 days.
- **Application Completeness Gate:** red, amber or green before filing, and it checks harder
  for themes the community cares about.

Open one `pipeline.yaml` expander to show that a new agent is mostly config. End on the Wasco
County water-use callout: one fact, three agents, one shared timeline.

The sidebar banner says this is a mockup. If anyone asks: here it runs on Databricks, and in
production the data and the app run on BrightNight's Google Cloud with Postgres. Storage is one
swappable adapter.

Close by asking which of the two would save their team the most time.

## Likely questions
| Question | Answer |
|---|---|
| Can the AI approve or change records? | No. The agent tools have no approve, edit or delete action (a test enforces it), and the `reviews` table is append-only (Postgres in production). |
| What if the model invents a quote? | The gate fails, because the quote has to exist character for character in the stored document. The approved views check it again on every read. |
| Facebook and Nextdoor? | Left out on purpose: their terms ban automated collection. Owned channels (info line, web form) come in through the file drop. |
| Privacy? | Private commenters appear only as a stakeholder type. Names are allowed only for public bodies, officials, tribes and organizations. |
| Cost per run? | A daily incremental run takes about 6 minutes on Sonnet. A full backfill costs more. |
| Other projects? | Add an entry to `config/projects.yaml` and the sources to the pipeline config. Each one shows up in the app's project picker. |
