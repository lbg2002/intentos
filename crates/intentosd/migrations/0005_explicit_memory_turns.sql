-- Persistent at-most-once receipts for explicit local memory commands.
-- Store only identifiers and action digest, never duplicate fact text.
CREATE TABLE IF NOT EXISTS explicit_memory_turns (
    turn_id TEXT PRIMARY KEY,
    session_id TEXT NOT NULL,
    action_digest TEXT NOT NULL,
    result_id TEXT,
    result_ok INTEGER NOT NULL,
    created_at TEXT NOT NULL
);
