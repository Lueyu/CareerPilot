-- Add declarative Domain Pack binding (`pack_id`) to workspaces and backfill consulting workspaces (Idempotent).

ALTER TABLE workspaces
    ADD COLUMN IF NOT EXISTS pack_id VARCHAR(64) NOT NULL DEFAULT 'ai-engineering';

UPDATE workspaces
SET pack_id = 'management-consulting'
WHERE pack_id = 'ai-engineering'
  AND LOWER(COALESCE(industry_key, '')) IN (
      'management_consulting',
      'management-consulting',
      'finance_consulting',
      'finance',
      'consulting',
      'product_design',
      'product',
      'marketing_sales',
      'public_education',
      'healthcare_bio',
      'medical',
      'hardware_supply',
      'corporate_functions',
      'law',
      'design'
  );

CREATE INDEX IF NOT EXISTS ix_workspaces_pack_id ON workspaces (pack_id);
