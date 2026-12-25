-- Local review queries do not scan all active memories or copy entire values.
CREATE INDEX IF NOT EXISTS idx_scoped_project_memory ON memories(scope_id,updated_at DESC,id DESC)
    WHERE status='active' AND scope_kind='project';
CREATE INDEX IF NOT EXISTS idx_scoped_preference_memory ON memories(updated_at DESC,id DESC)
    WHERE status='active' AND (subject GLOB 'preference.*' OR subject='user.preference');
