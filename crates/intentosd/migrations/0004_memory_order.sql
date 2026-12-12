-- Stable ordering for equally recent memories. Exclude archived rows.
CREATE INDEX IF NOT EXISTS idx_active_memories_recent
    ON memories(updated_at DESC, id DESC) WHERE status = 'active';
CREATE INDEX IF NOT EXISTS idx_active_memories_subject
    ON memories(subject, updated_at DESC, id DESC) WHERE status = 'active';
