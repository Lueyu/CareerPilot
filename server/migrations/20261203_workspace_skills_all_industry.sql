-- Subproject B: Workspace-Scoped Competency Trees (`workspace_skills`) & Lossless Legacy Clone (Idempotent)

CREATE TABLE IF NOT EXISTS workspace_skills (
    id SERIAL PRIMARY KEY,
    workspace_id INTEGER NOT NULL REFERENCES workspaces(id) ON DELETE CASCADE,
    skill_id INTEGER NOT NULL REFERENCES skills(id),
    key VARCHAR(64) NOT NULL,
    name VARCHAR(120) NOT NULL,
    description TEXT,
    dimensions JSONB,
    weight_pct INTEGER NOT NULL DEFAULT 16,
    target_level DOUBLE PRECISION NOT NULL DEFAULT 3.8,
    sort_order INTEGER NOT NULL DEFAULT 0,
    is_custom BOOLEAN NOT NULL DEFAULT FALSE,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    CONSTRAINT uq_workspace_skills_ws_key UNIQUE (workspace_id, key)
);

CREATE INDEX IF NOT EXISTS ix_workspace_skills_workspace_id ON workspace_skills(workspace_id);
CREATE INDEX IF NOT EXISTS ix_workspace_skills_skill_id ON workspace_skills(skill_id);
CREATE INDEX IF NOT EXISTS ix_workspace_skills_workspace_sort ON workspace_skills(workspace_id, sort_order);

-- Losslessly clone existing legacy 8 AI dimensions into `workspace_skills` for populated/legacy workspaces
INSERT INTO workspace_skills (
    workspace_id,
    skill_id,
    key,
    name,
    description,
    dimensions,
    weight_pct,
    target_level,
    sort_order,
    is_custom
)
SELECT
    w.id AS workspace_id,
    s.id AS skill_id,
    s.key AS key,
    s.name AS name,
    s.description AS description,
    s.dimensions AS dimensions,
    COALESCE(t.weight_pct, 12) AS weight_pct,
    COALESCE(t.target_level, 3.8) AS target_level,
    ROW_NUMBER() OVER (PARTITION BY w.id ORDER BY s.id) - 1 AS sort_order,
    FALSE AS is_custom
FROM workspaces w
CROSS JOIN skills s
LEFT JOIN LATERAL (
    SELECT jst.weight_pct, jst.target_level
    FROM job_standard_targets jst
    JOIN job_standards js ON js.id = jst.standard_id
    WHERE jst.skill_id = s.id AND js.is_seed = TRUE
    ORDER BY js.id DESC
    LIMIT 1
) t ON TRUE
WHERE s.key NOT LIKE 'role-%'
  AND s.key NOT LIKE 'ws-%'
  AND (
      w.is_demo = TRUE
      OR w.slug = 'personal'
      OR EXISTS (SELECT 1 FROM evidence e WHERE e.workspace_id = w.id)
      OR EXISTS (SELECT 1 FROM questions q WHERE q.workspace_id = w.id)
  )
  AND NOT EXISTS (
      SELECT 1 FROM workspace_skills ws WHERE ws.workspace_id = w.id
  )
ON CONFLICT (workspace_id, key) DO NOTHING;
