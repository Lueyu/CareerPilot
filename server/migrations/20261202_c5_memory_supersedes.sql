-- C5: Bidirectional Memory Governance & Conflict Supersede Pointer (idempotent).
ALTER TABLE memory_items
    ADD COLUMN IF NOT EXISTS supersedes_id INTEGER REFERENCES memory_items(id) ON DELETE SET NULL;

CREATE INDEX IF NOT EXISTS ix_memory_items_ws_status_mtype
    ON memory_items (workspace_id, status, mtype);

CREATE INDEX IF NOT EXISTS ix_memory_items_supersedes_id
    ON memory_items (supersedes_id)
    WHERE supersedes_id IS NOT NULL;
