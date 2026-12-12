"""In-memory SQLite migration comparison. Run at repository root."""
from pathlib import Path
import sqlite3
import time

root = Path("crates/intentosd")
sql = (root / "migrations/0001_init.sql").read_text()
start = sql.index("CREATE TABLE IF NOT EXISTS memories (")
schema = sql[start:sql.index(";", start)]
migration = (root / "migrations/0004_memory_order.sql").read_text()
src = (root / "src/db.rs").read_text()
queries = []
for prefix in ["SELECT id, mem_type, scope_kind, scope_id, subject, value, confidence, created_at, updated_at",
               "SELECT value FROM memories WHERE subject"]:
    start = src.index(prefix)
    query = src[start:src.index('"', start)]
    assert "FROM memories" in query
    queries.append(query)


def benchmark(size, indexed):
    db = sqlite3.connect(":memory:")
    db.execute(schema)
    if indexed:
        db.executescript(migration)
    start = time.perf_counter()
    db.execute("""
        WITH RECURSIVE n(i) AS (VALUES(1) UNION ALL SELECT i+1 FROM n WHERE i < ?)
        INSERT INTO memories (id,mem_type,scope_kind,scope_id,subject,value,source_json,
                              status,created_at,updated_at)
        SELECT printf('%09d',i),'test','local','test',i%1000,i,'{}',
               CASE WHEN i%10=0 THEN 'archived' ELSE 'active' END,
               '0',printf('%09d',i/3) FROM n
    """, (size,))
    db.commit()
    write = (time.perf_counter()-start)*1000
    footprint = db.execute("SELECT page_count * page_size FROM pragma_page_count, pragma_page_size").fetchone()[0]
    print(size, 'indexed' if indexed else 'baseline', f'{write:.1f} ms write, {footprint/1024:.0f} KiB')
    results = []
    for query in queries:
        args = ("13",) if "?1" in query else ()
        plan = [r[3] for r in db.execute("EXPLAIN QUERY PLAN " + query, args)]
        if indexed:
            assert any("idx_active_memories_" in row for row in plan), plan
            assert not any("TEMP B-TREE" in row for row in plan), plan
        results.append(db.execute(query, args).fetchall())
        timings = []
        for _ in range(20):
            start = time.perf_counter()
            db.execute(query, args).fetchall()
            timings.append((time.perf_counter() - start)*1000)
        print(f"  p95 {sorted(timings)[18]:.3f} ms", plan)
    db.close()
    return results


print("SQLite", sqlite3.sqlite_version)
for n in [1000, 10000, 100000]:
    baseline = benchmark(n, False)
    actual = benchmark(n, True)
    assert actual == baseline
