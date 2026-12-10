import sqlite3
from pathlib import Path

db_path = Path("contentradar.db")
print("exists", db_path.exists(), db_path.resolve())
if not db_path.exists():
    raise SystemExit(0)
conn = sqlite3.connect(db_path)
tables = [row[0] for row in conn.execute("select name from sqlite_master where type='table' order by 1")]
print("tables", tables)
if "research_runs" in tables:
    rows = conn.execute(
        "select id, status, stage, substr(coalesce(error,''),1,240) from research_runs"
    ).fetchall()
    for row in rows:
        count = conn.execute("select count(*) from research_sources where run_id=?", (row[0],)).fetchone()[0]
        print(row, "sources", count)
if "content_opportunities" in tables:
    print("opp", [row[1] for row in conn.execute("pragma table_info(content_opportunities)")])
