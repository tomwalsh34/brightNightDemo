-- Hard rule: approval is a human action in the app UI only. Agents get READ-ONLY access to
-- APPROVED records. Replace the principal names with your groups / service principals.
--
--   `ledger-pipeline-sp`  service principal used by run.py / the cloud scheduled task (PAT or OAuth M2M)
--   `ledger-app-sp`       the Databricks App's own service principal (reads)
--   `ledger-reviewers`    group of people allowed to approve (writes via on-behalf-of-user)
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
-- NOTE: no MODIFY on ledger.reviews or ledger.commitment_tracking for the pipeline. Even if the
-- pipeline rewrote a record, approved_* views require the approval to be newer than the record's
-- updated_at, so any agent change silently revokes approval until a human re-approves.

-- App service principal: reads everything it displays
GRANT SELECT ON SCHEMA shared TO `ledger-app-sp`;
GRANT SELECT ON SCHEMA ledger TO `ledger-app-sp`;

-- Reviewers (people, via on-behalf-of-user tokens from the app): append reviews + edit interpretation
GRANT SELECT ON SCHEMA shared TO `ledger-reviewers`;
GRANT SELECT ON SCHEMA ledger TO `ledger-reviewers`;
GRANT MODIFY ON TABLE ledger.reviews              TO `ledger-reviewers`;
GRANT MODIFY ON TABLE ledger.records              TO `ledger-reviewers`;   -- interpretation edits (evidence immutable in app)
GRANT MODIFY ON TABLE ledger.commitment_tracking  TO `ledger-reviewers`;
GRANT MODIFY ON TABLE ledger.graph_nodes, ledger.graph_edges, ledger.outcome_scores TO `ledger-reviewers`; -- refresh after review

-- Agents (Genie / MCP / Ask): approved views ONLY. No tables, no writes.
GRANT SELECT ON VIEW ledger.approved_records      TO `ledger-agents`;
GRANT SELECT ON VIEW ledger.approved_objections   TO `ledger-agents`;
GRANT SELECT ON VIEW ledger.approved_commitments  TO `ledger-agents`;
GRANT SELECT ON VIEW ledger.approved_outcomes     TO `ledger-agents`;
GRANT SELECT ON VIEW ledger.theme_scorecard       TO `ledger-agents`;
