-- Existing rows have unknown role/deployment until an upgraded worker reports.
ALTER TABLE project_worker_heartbeats
    ADD COLUMN IF NOT EXISTS role varchar(48) NOT NULL DEFAULT 'legacy',
    ADD COLUMN IF NOT EXISTS deployment varchar(48) NOT NULL DEFAULT 'legacy';
