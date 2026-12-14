-- Hard rule: approval is a human action in the app UI only. Agents get READ-ONLY access to
-- APPROVED records. Replace the principal names with your groups / service principals.
--
--   `ledger-pipeline-sp`  service principal used by run.py / the cloud scheduled task (PAT or OAuth M2M)
--   `ledger-app-sp`       the Databricks App's own service principal: reads, and the ONLY writer of reviews
--   `ledger-reviewers`    people who use the app. Read-only in UC: they approve through the app, never in SQL
--   `ledger-agents`       Genie space / MCP / any other agent identity (approved views only)

USE CATALOG brightnight_demo;

-- Everyone involved can see the catalog
GRANT USE CATALOG ON CATALOG brightnight_demo TO `ledger-pipeline-sp`, `ledger-app-sp`, `ledger-reviewers`, `ledger-agents`;
GRANT USE SCHEMA ON SCHEMA shared TO `ledger-pipeline-sp`, `ledger-app-sp`, `ledger-reviewers`;
GRANT USE SCHEMA ON SCHEMA ledger TO `ledger-pipeline-sp`, `ledger-app-sp`, `ledger-reviewers`, `ledger-agents`;

-- Pipeline: writes documents and CANDIDATES, judgments and links. No access to reviews.
GRANT SELECT, MODIFY ON SCHEMA shared TO `ledger-pipeline-sp`;
GRANT READ VOLUME, WRITE VOLUME ON VOLUME shared.raw TO `ledger-pipeline-sp`;
GRANT SELECT, MODIFY ON TABLE ledger.records          TO `ledger-pipeline-sp`;
GRANT SELECT, MODIFY ON TABLE ledger.gate_results     TO `ledger-pipeline-sp`;
GRANT SELECT, MODIFY ON TABLE ledger.judge_results    TO `ledger-pipeline-sp`;
GRANT SELECT, MODIFY ON TABLE ledger.record_links     TO `ledger-pipeline-sp`;
GRANT SELECT, MODIFY ON TABLE ledger.graph_nodes      TO `ledger-pipeline-sp`;
GRANT SELECT, MODIFY ON TABLE ledger.graph_edges      TO `ledger-pipeline-sp`;
GRANT SELECT, MODIFY ON TABLE ledger.outcome_scores   TO `ledger-pipeline-sp`;
GRANT SELECT, MODIFY ON TABLE ledger.briefs           TO `ledger-pipeline-sp`;
GRANT SELECT ON TABLE ledger.reviews                  TO `ledger-pipeline-sp`;   -- read only: views need it
GRANT SELECT ON VIEW ledger.latest_review, ledger.latest_judgment, ledger.review_queue, ledger.approved_records,
                     ledger.approved_objections, ledger.approved_commitments, ledger.approved_outcomes,
                     ledger.theme_scorecard TO `ledger-pipeline-sp`;
-- NOTE: no MODIFY on ledger.reviews or ledger.commitment_tracking for the pipeline. The approved_*
-- views also re-check, on every read, that the quote is still the exact slice of the document text
-- at its offsets and that no blocking gate failed, so a changed quote or document text drops the
-- record out of the approved set. Pipeline code bumps updated_at on any change to a record's
-- interpretation, which also revokes approval until a human re-approves.

-- App service principal: reads everything it displays and is the ONLY identity that can write
-- review actions. The app attributes each action to the signed-in user (x-forwarded-email) and
-- enforces the evidence + blocking-gate rules in code (core/ledger/review.py); the approved_* views
-- re-check the same rules on every read. ledger.reviews is Delta append-only (no UPDATE/DELETE).
GRANT SELECT ON SCHEMA shared TO `ledger-app-sp`;
GRANT SELECT ON SCHEMA ledger TO `ledger-app-sp`;
GRANT MODIFY ON TABLE ledger.reviews              TO `ledger-app-sp`;
GRANT MODIFY ON TABLE ledger.records              TO `ledger-app-sp`;   -- interpretation edits (evidence immutable in app)
GRANT MODIFY ON TABLE ledger.gate_results         TO `ledger-app-sp`;   -- edits re-run the gates
GRANT MODIFY ON TABLE ledger.commitment_tracking  TO `ledger-app-sp`;
GRANT MODIFY ON TABLE ledger.graph_nodes, ledger.graph_edges, ledger.outcome_scores TO `ledger-app-sp`; -- refresh after review

-- Reviewers (people): READ ONLY. No MODIFY anywhere, so nobody can insert an approval from a
-- SQL editor or notebook. Approving means using the app.
GRANT SELECT ON SCHEMA shared TO `ledger-reviewers`;
GRANT SELECT ON SCHEMA ledger TO `ledger-reviewers`;

-- Agents (Genie / MCP / Ask): approved views ONLY. No tables, no writes.
GRANT SELECT ON VIEW ledger.approved_records      TO `ledger-agents`;
GRANT SELECT ON VIEW ledger.approved_objections   TO `ledger-agents`;
GRANT SELECT ON VIEW ledger.approved_commitments  TO `ledger-agents`;
GRANT SELECT ON VIEW ledger.approved_outcomes     TO `ledger-agents`;
GRANT SELECT ON VIEW ledger.theme_scorecard       TO `ledger-agents`;
