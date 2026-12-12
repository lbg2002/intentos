"""Run from repository root. All data and indexes live in memory."""
from pathlib import Path
import sqlite3

root = Path("crates/intentosd")
sql = (root / "migrations/0001_init.sql").read_text()
start = sql.index("CREATE TABLE IF NOT EXISTS memories (")
db = sqlite3.connect(":memory:")
db.execute(sql[start:sql.index(";", start)])
src = (root / "src/db.rs").read_text()
print(sqlite3.sqlite_version)
queries = []
for prefix in ["SELECT id, mem_type, scope_kind, scope_id, subject, value, confidence, created_at, updated_at",
               "SELECT value FROM memories WHERE subject"]:
    start = src.index(prefix)
    query = src[start:src.index('"', start)]
    assert "FROM memories" in query
    queries.append(query)
for index in [None, "status, updated_at DESC", "subject, status, updated_at DESC"]:
    if index:
        db.execute(f"CREATE INDEX candidate_{index.split(',')[0]} ON memories({index})")
    print(index)
    for query in queries:
        args = ("sample",) if "?1" in query else ()
        print([r[3] for r in db.execute("EXPLAIN QUERY PLAN " + query, args)])
