-- D4: Prompt & Tool Schema Registry lineage columns on agent_metrics
ALTER TABLE agent_metrics ADD COLUMN IF NOT EXISTS prompt_bundle_version VARCHAR(80);
ALTER TABLE agent_metrics ADD COLUMN IF NOT EXISTS prompt_sha256 VARCHAR(64);
ALTER TABLE agent_metrics ADD COLUMN IF NOT EXISTS tool_schema_sha256 VARCHAR(64);
CREATE INDEX IF NOT EXISTS ix_agent_metrics_prompt_bundle ON agent_metrics (prompt_bundle_version, created_at);
