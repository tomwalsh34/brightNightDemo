-- GENERATED from core/schema.py. Do not edit by hand: python -m core.setup_databricks --print
CREATE CATALOG IF NOT EXISTS brightnight_demo;
CREATE SCHEMA IF NOT EXISTS brightnight_demo.ledger;
CREATE SCHEMA IF NOT EXISTS brightnight_demo.shared;
CREATE VOLUME IF NOT EXISTS brightnight_demo.shared.raw;
CREATE TABLE IF NOT EXISTS brightnight_demo.shared.projects (project_id STRING, name STRING, developer STRING, applicant STRING, jurisdiction STRING, county STRING, state STRING, location_label STRING, lat DOUBLE, lon DOUBLE, capacity_mw DOUBLE, storage_mwh DOUBLE, site_acres DOUBLE, zoning STRING) USING DELTA;
CREATE TABLE IF NOT EXISTS brightnight_demo.shared.project_aliases (project_id STRING, alias STRING, strength STRING) USING DELTA;
CREATE TABLE IF NOT EXISTS brightnight_demo.shared.milestones (project_id STRING, milestone_id STRING, name STRING, baseline DATE, actual DATE, seq BIGINT) USING DELTA;
CREATE TABLE IF NOT EXISTS brightnight_demo.shared.documents (doc_id STRING, project_ids STRING, url STRING, source_type STRING, title STRING, published_at DATE, content_hash STRING, raw_path STRING, mime STRING, n_pages BIGINT, n_chars BIGINT, text STRING, matched_aliases STRING, status STRING, ingested_at TIMESTAMP, run_id STRING) USING DELTA;
CREATE TABLE IF NOT EXISTS brightnight_demo.shared.document_pages (doc_id STRING, page_no BIGINT, char_start BIGINT, char_end BIGINT) USING DELTA;
CREATE TABLE IF NOT EXISTS brightnight_demo.shared.agent_runs (run_id STRING, pipeline STRING, runtime STRING, started_at TIMESTAMP, finished_at TIMESTAMP, status STRING, summary STRING, stats_json STRING) USING DELTA;
CREATE TABLE IF NOT EXISTS brightnight_demo.shared.project_events (event_id STRING, project_id STRING, ts TIMESTAMP, event_type STRING, source_agent STRING, pipeline STRING, run_id STRING, title STRING, detail STRING, ref_id STRING) USING DELTA;
CREATE TABLE IF NOT EXISTS brightnight_demo.ledger.records (record_id STRING, record_type STRING, project_id STRING, doc_id STRING, quote STRING, quote_hash STRING, char_start BIGINT, char_end BIGINT, page_no BIGINT, anchor_method STRING, theme STRING, secondary_themes STRING, claim STRING, stance STRING, sentiment DOUBLE, stakeholder_type STRING, attributed_to STRING, commitment_kind STRING, outcome_kind STRING, event_date DATE, milestone_id STRING, gates_passed BIGINT, evidence_verified BIGINT, gate_failures STRING, extractor_model STRING, run_id STRING, created_at TIMESTAMP, updated_at TIMESTAMP) USING DELTA;
CREATE TABLE IF NOT EXISTS brightnight_demo.ledger.gate_results (record_id STRING, gate STRING, passed BIGINT, detail STRING, run_id STRING) USING DELTA;
CREATE TABLE IF NOT EXISTS brightnight_demo.ledger.judge_results (judgment_id STRING, record_id STRING, score DOUBLE, verdict STRING, supports_claim BIGINT, theme_ok BIGINT, type_ok BIGINT, rationale STRING, model STRING, run_id STRING, ts TIMESTAMP) USING DELTA;
CREATE TABLE IF NOT EXISTS brightnight_demo.ledger.reviews (review_id STRING, record_id STRING, action STRING, reviewer STRING, ts TIMESTAMP, note STRING, before_json STRING, after_json STRING) USING DELTA;
ALTER TABLE brightnight_demo.ledger.reviews SET TBLPROPERTIES ('delta.appendOnly' = 'true');
CREATE TABLE IF NOT EXISTS brightnight_demo.ledger.commitment_tracking (record_id STRING, status STRING, owner STRING, due_date DATE, notes STRING, updated_by STRING, updated_at TIMESTAMP) USING DELTA;
CREATE TABLE IF NOT EXISTS brightnight_demo.ledger.record_links (link_id STRING, from_record_id STRING, to_record_id STRING, link_type STRING, rationale STRING, proposed_by STRING, run_id STRING, created_at TIMESTAMP) USING DELTA;
CREATE TABLE IF NOT EXISTS brightnight_demo.ledger.graph_nodes (node_id STRING, node_type STRING, label STRING, project_id STRING, props_json STRING) USING DELTA;
CREATE TABLE IF NOT EXISTS brightnight_demo.ledger.graph_edges (src STRING, dst STRING, edge_type STRING, props_json STRING) USING DELTA;
CREATE TABLE IF NOT EXISTS brightnight_demo.ledger.outcome_scores (project_id STRING, theme STRING, objection_count BIGINT, objection_share DOUBLE, support_count BIGINT, commitment_count BIGINT, addressed_objections BIGINT, outcome_count BIGINT, materialized BIGINT, slip_days BIGINT, permit_risk DOUBLE, rag STRING, computed_at TIMESTAMP) USING DELTA;
CREATE TABLE IF NOT EXISTS brightnight_demo.ledger.briefs (run_id STRING, project_id STRING, ts TIMESTAMP, brief_md STRING) USING DELTA;
CREATE OR REPLACE VIEW brightnight_demo.ledger.latest_review AS 
        SELECT x.* FROM (
            SELECT r.*, ROW_NUMBER() OVER (PARTITION BY r.record_id ORDER BY r.ts DESC, r.review_id DESC) AS rn
            FROM brightnight_demo.ledger.reviews r) x
        WHERE x.rn = 1
    ;
CREATE OR REPLACE VIEW brightnight_demo.ledger.latest_judgment AS 
        SELECT x.* FROM (
            SELECT j.*, ROW_NUMBER() OVER (PARTITION BY j.record_id ORDER BY j.ts DESC, j.judgment_id DESC) AS rn
            FROM brightnight_demo.ledger.judge_results j) x
        WHERE x.rn = 1
    ;
CREATE OR REPLACE VIEW brightnight_demo.ledger.review_queue AS 
        SELECT rec.*, d.title AS doc_title, d.url AS doc_url, d.source_type, d.published_at,
               lj.score AS judge_score, lj.verdict AS judge_verdict, lj.rationale AS judge_rationale,
               lj.model AS judge_model,
               lr.action AS last_action, lr.reviewer AS last_reviewer, lr.ts AS last_review_ts,
               CASE WHEN lr.action = 'approve' AND lr.ts >= rec.updated_at THEN 'approved'
                    WHEN lr.action = 'reject' THEN 'rejected'
                    ELSE 'pending_review' END AS status
        FROM brightnight_demo.ledger.records rec
        JOIN brightnight_demo.shared.documents d ON d.doc_id = rec.doc_id
        LEFT JOIN brightnight_demo.ledger.latest_judgment lj ON lj.record_id = rec.record_id
        LEFT JOIN brightnight_demo.ledger.latest_review lr ON lr.record_id = rec.record_id
    ;
CREATE OR REPLACE VIEW brightnight_demo.ledger.approved_records AS 
        SELECT rec.record_id, rec.record_type, rec.project_id, rec.doc_id, rec.quote, rec.char_start, rec.char_end, rec.page_no, rec.theme, rec.secondary_themes, rec.claim, rec.stance, rec.sentiment, rec.stakeholder_type, rec.attributed_to, rec.commitment_kind, rec.outcome_kind, rec.event_date, rec.milestone_id, d.title AS doc_title, d.url AS doc_url, d.source_type, d.published_at, lr.reviewer AS approved_by, lr.ts AS approved_at
        FROM brightnight_demo.ledger.records rec
        JOIN brightnight_demo.ledger.latest_review lr ON lr.record_id = rec.record_id
        JOIN brightnight_demo.shared.documents d ON d.doc_id = rec.doc_id
        WHERE lr.action = 'approve' AND lr.ts >= rec.updated_at AND rec.evidence_verified = 1
          -- re-verify the evidence on every read: the stored quote must still be the exact slice
          -- of the stored document text at its offsets (catches any later edit to either)
          AND rec.char_start IS NOT NULL
          AND substr(d.text, rec.char_start + 1, rec.char_end - rec.char_start) = rec.quote
          AND NOT EXISTS (SELECT 1 FROM brightnight_demo.ledger.gate_results g
                          WHERE g.record_id = rec.record_id AND g.passed = 0 AND g.gate IN ('evidence_verbatim', 'project_resolved', 'taxonomy', 'type_fields', 'attribution_policy'))
    ;
CREATE OR REPLACE VIEW brightnight_demo.ledger.approved_objections AS SELECT * FROM brightnight_demo.ledger.approved_records WHERE record_type = 'objection';
CREATE OR REPLACE VIEW brightnight_demo.ledger.approved_commitments AS SELECT * FROM brightnight_demo.ledger.approved_records WHERE record_type = 'commitment';
CREATE OR REPLACE VIEW brightnight_demo.ledger.approved_outcomes AS SELECT * FROM brightnight_demo.ledger.approved_records WHERE record_type = 'permit_outcome';
CREATE OR REPLACE VIEW brightnight_demo.ledger.theme_scorecard AS SELECT * FROM brightnight_demo.ledger.outcome_scores;
