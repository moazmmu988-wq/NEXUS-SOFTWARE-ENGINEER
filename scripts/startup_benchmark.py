"""Measure startup and retrieval cost on a realistic store size.

Run: python3 scripts/startup_benchmark.py [items]
It builds a temporary database of the given size (default 40000 items, roughly a
WordNet-scale lexicon), then measures the startup validation and the average
retrieval time for 30 questions. These are the numbers quoted in the README.
"""
from __future__ import annotations

import os
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

TARGET = int(sys.argv[1]) if len(sys.argv) > 1 else 40000
os.environ["NEXUS_DATA_DIR"] = tempfile.mkdtemp(prefix="nexus-bench-")

from nexus import config, db  # noqa: E402

config.reset_cache()
conn = db.init()
from nexus.curriculum import Curriculum  # noqa: E402
from nexus.knowledge_store import KnowledgeStore  # noqa: E402
from nexus.runtime import NexusRuntime  # noqa: E402

store = KnowledgeStore(conn)
Curriculum().install(conn, store)

words = ["list", "function", "branch", "index", "token", "query", "buffer", "socket",
         "thread", "cache", "schema", "vector", "matrix", "kernel", "pointer"]
started = time.time()
batch = []
for i in range(TARGET):
    word = words[i % len(words)]
    body = (f"{word} entry {i}: a definition of {word} used to fill the store for a "
            f"realistic size measurement, with enough text to index properly. ")
    batch.append((f"كلمة: {word} {i}", body, f"bench-{i}"))
conn.executemany(
    "INSERT INTO knowledge_items (kind,title,content,sha256,source_name,license,tier,verified,created_at)"
    " VALUES ('lexicon',?,?,?, 'benchmark', 'CC-BY-4.0', 'stored', 1, '2026-01-01')", batch)
conn.commit()
fill_s = time.time() - started
total = conn.execute("SELECT COUNT(*) FROM knowledge_items").fetchone()[0]

t0 = time.time()
runtime = NexusRuntime(conn, bootstrap=False)
report = runtime.start()
startup_ms = int((time.time() - t0) * 1000)

questions = ["what is a list", "ما هي القائمة", "git branch", "sql index",
             "token", "قاعدة البيانات", "cache entry", "kernel thread"]
t1 = time.time()
for q in questions:
    runtime.ask(q)
per_query_ms = (time.time() - t1) * 1000 / len(questions)

print(f"items in store      : {total}")
print(f"fill time           : {fill_s:.1f}s")
print(f"startup validation  : {startup_ms} ms")
print(f"retrieval per query : {per_query_ms:.1f} ms ({len(questions)} questions)")
print(f"quick_check         : {report.quick_check}")
print(f"fts rows            : {report.fts_rows}")
print(f"warnings            : {report.warnings}")
db_size = Path(config.data_dir() / "nexus.db").stat().st_size / (1024 * 1024)
print(f"database size       : {db_size:.1f} MB")
