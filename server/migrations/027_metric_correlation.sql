ALTER TABLE agent_metrics ADD COLUMN IF NOT EXISTS correlation_id VARCHAR(128);
ALTER TABLE agent_metrics ADD COLUMN IF NOT EXISTS trace_id VARCHAR(128);
CREATE INDEX IF NOT EXISTS ix_agent_metrics_correlation_id ON agent_metrics (correlation_id);
