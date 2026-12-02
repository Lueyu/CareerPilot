-- Wave 4 K3: OpenTelemetry GenAI Semantic Conventions & Hierarchical Span Tree
ALTER TABLE traces ADD COLUMN IF NOT EXISTS otel_trace_id VARCHAR(32);

ALTER TABLE trace_spans ADD COLUMN IF NOT EXISTS otel_trace_id VARCHAR(32);
ALTER TABLE trace_spans ADD COLUMN IF NOT EXISTS otel_span_id VARCHAR(16);
ALTER TABLE trace_spans ADD COLUMN IF NOT EXISTS parent_span_id VARCHAR(16);
ALTER TABLE trace_spans ADD COLUMN IF NOT EXISTS span_kind VARCHAR(24) NOT NULL DEFAULT 'INTERNAL';
ALTER TABLE trace_spans ADD COLUMN IF NOT EXISTS started_at TIMESTAMPTZ;
ALTER TABLE trace_spans ADD COLUMN IF NOT EXISTS ended_at TIMESTAMPTZ;
ALTER TABLE trace_spans ADD COLUMN IF NOT EXISTS attributes JSONB;

CREATE INDEX IF NOT EXISTS ix_traces_otel_trace_id ON traces (otel_trace_id);
CREATE INDEX IF NOT EXISTS ix_trace_spans_trace_parent ON trace_spans (trace_id, parent_span_id, id);
CREATE INDEX IF NOT EXISTS ix_trace_spans_otel_span_id ON trace_spans (otel_span_id);
