"""SQLite storage for knowledge, sources, training history, tasks and lab runs.

Two rules the schema enforces by design:

* Knowledge memory (``knowledge_items``) and model weights (``model_versions``,
  ``checkpoints``) are separate tables with no foreign key between them.
  Storing text never changes a weight; only the training engine writes
  ``training_runs``/``checkpoints``.
* Every knowledge row carries its provenance (source id, url, title, license,
  fetch time) so the chat page can always show where an answer came from.
"""
from __future__ import annotations

import json
import sqlite3
import threading
import time
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

from . import config

SCHEMA = """
PRAGMA journal_mode=WAL;
PRAGMA foreign_keys=ON;

CREATE TABLE IF NOT EXISTS sources (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL UNIQUE,
    base_url      TEXT NOT NULL,
    license       TEXT NOT NULL,
    kind          TEXT NOT NULL DEFAULT 'docs',
    enabled       INTEGER NOT NULL DEFAULT 1,
    notes         TEXT NOT NULL DEFAULT '',
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS fetches (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    source_id     INTEGER REFERENCES sources(id) ON DELETE CASCADE,
    url           TEXT NOT NULL,
    status        INTEGER NOT NULL DEFAULT 0,
    bytes         INTEGER NOT NULL DEFAULT 0,
    sha256        TEXT NOT NULL DEFAULT '',
    etag          TEXT NOT NULL DEFAULT '',
    last_modified TEXT NOT NULL DEFAULT '',
    fetched_at    TEXT NOT NULL,
    changed       INTEGER NOT NULL DEFAULT 1,
    error         TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_fetches_url ON fetches(url);

CREATE TABLE IF NOT EXISTS knowledge_items (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    kind          TEXT NOT NULL DEFAULT 'doc',
    title         TEXT NOT NULL,
    content       TEXT NOT NULL,
    summary       TEXT NOT NULL DEFAULT '',
    url           TEXT NOT NULL DEFAULT '',
    source_name   TEXT NOT NULL DEFAULT '',
    license       TEXT NOT NULL DEFAULT '',
    fetched_at    TEXT NOT NULL DEFAULT '',
    sha256        TEXT NOT NULL,
    simhash       INTEGER NOT NULL DEFAULT 0,
    lang          TEXT NOT NULL DEFAULT 'und',
    difficulty    REAL NOT NULL DEFAULT 0.5,
    verified      INTEGER NOT NULL DEFAULT 0,
    tags          TEXT NOT NULL DEFAULT '',
    file_path     TEXT NOT NULL DEFAULT '',
    tier          TEXT NOT NULL DEFAULT 'learned',
    parent_id     INTEGER,
    created_at    TEXT NOT NULL,
    UNIQUE(sha256)
);
CREATE INDEX IF NOT EXISTS idx_knowledge_verified ON knowledge_items(verified);
CREATE INDEX IF NOT EXISTS idx_knowledge_source ON knowledge_items(source_name);

CREATE TABLE IF NOT EXISTS validation_events (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id       INTEGER NOT NULL,
    at            TEXT NOT NULL,
    verdict       TEXT NOT NULL,
    reason        TEXT NOT NULL DEFAULT '',
    validator     TEXT NOT NULL DEFAULT 'rules',
    from_tier     TEXT NOT NULL DEFAULT '',
    to_tier       TEXT NOT NULL DEFAULT ''
);
CREATE INDEX IF NOT EXISTS idx_validation_item ON validation_events(item_id);

CREATE VIRTUAL TABLE IF NOT EXISTS knowledge_fts USING fts5(
    title, content, tags, content='knowledge_items', content_rowid='id'
);
CREATE TRIGGER IF NOT EXISTS knowledge_ai AFTER INSERT ON knowledge_items BEGIN
    INSERT INTO knowledge_fts(rowid, title, content, tags)
    VALUES (new.id, new.title, new.content, new.tags);
END;
CREATE TRIGGER IF NOT EXISTS knowledge_ad AFTER DELETE ON knowledge_items BEGIN
    INSERT INTO knowledge_fts(knowledge_fts, rowid, title, content, tags)
    VALUES ('delete', old.id, old.title, old.content, old.tags);
END;
CREATE TRIGGER IF NOT EXISTS knowledge_au AFTER UPDATE ON knowledge_items BEGIN
    INSERT INTO knowledge_fts(knowledge_fts, rowid, title, content, tags)
    VALUES ('delete', old.id, old.title, old.content, old.tags);
    INSERT INTO knowledge_fts(rowid, title, content, tags)
    VALUES (new.id, new.title, new.content, new.tags);
END;

CREATE TABLE IF NOT EXISTS training_runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at    TEXT NOT NULL,
    ended_at      TEXT NOT NULL DEFAULT '',
    backend       TEXT NOT NULL DEFAULT 'numpy',
    config_json   TEXT NOT NULL DEFAULT '{}',
    steps         INTEGER NOT NULL DEFAULT 0,
    train_loss    REAL NOT NULL DEFAULT 0,
    val_loss      REAL NOT NULL DEFAULT 0,
    corpus_chars  INTEGER NOT NULL DEFAULT 0,
    checkpoint    TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'running',
    notes         TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS checkpoints (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    run_id        INTEGER REFERENCES training_runs(id) ON DELETE CASCADE,
    path          TEXT NOT NULL,
    step          INTEGER NOT NULL DEFAULT 0,
    val_loss      REAL NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS model_versions (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL UNIQUE,
    path          TEXT NOT NULL,
    step          INTEGER NOT NULL DEFAULT 0,
    val_loss      REAL NOT NULL DEFAULT 0,
    eval_score    REAL NOT NULL DEFAULT 0,
    is_active     INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    notes         TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS evals (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    version_name  TEXT NOT NULL,
    suite         TEXT NOT NULL,
    score         REAL NOT NULL,
    details_json  TEXT NOT NULL DEFAULT '{}',
    created_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS learning_cycles (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    started_at    TEXT NOT NULL,
    ended_at      TEXT NOT NULL DEFAULT '',
    trigger       TEXT NOT NULL DEFAULT 'manual',
    goal          TEXT NOT NULL DEFAULT '',
    weak_areas    TEXT NOT NULL DEFAULT '',
    learned       INTEGER NOT NULL DEFAULT 0,
    failed        INTEGER NOT NULL DEFAULT 0,
    needs_review  TEXT NOT NULL DEFAULT '',
    report_path   TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'running'
);

CREATE TABLE IF NOT EXISTS projects (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    name          TEXT NOT NULL UNIQUE,
    request       TEXT NOT NULL,
    root_path     TEXT NOT NULL,
    status        TEXT NOT NULL DEFAULT 'planning',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    project_id    INTEGER REFERENCES projects(id) ON DELETE CASCADE,
    seq           INTEGER NOT NULL DEFAULT 0,
    role          TEXT NOT NULL,
    title         TEXT NOT NULL,
    spec          TEXT NOT NULL DEFAULT '',
    status        TEXT NOT NULL DEFAULT 'pending',
    result        TEXT NOT NULL DEFAULT '',
    attempts      INTEGER NOT NULL DEFAULT 0,
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_tasks_project ON tasks(project_id);

CREATE TABLE IF NOT EXISTS task_logs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    task_id       INTEGER REFERENCES tasks(id) ON DELETE CASCADE,
    at            TEXT NOT NULL,
    actor         TEXT NOT NULL,
    message       TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS lab_runs (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    command       TEXT NOT NULL,
    cwd           TEXT NOT NULL DEFAULT '',
    exit_code     INTEGER NOT NULL DEFAULT -1,
    started_at    TEXT NOT NULL,
    ended_at      TEXT NOT NULL DEFAULT '',
    duration_ms   INTEGER NOT NULL DEFAULT 0,
    allowed       INTEGER NOT NULL DEFAULT 0,
    stdout        TEXT NOT NULL DEFAULT '',
    stderr        TEXT NOT NULL DEFAULT ''
);

CREATE TABLE IF NOT EXISTS conversations (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    title         TEXT NOT NULL DEFAULT 'محادثة جديدة',
    created_at    TEXT NOT NULL,
    updated_at    TEXT NOT NULL,
    archived      INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS messages (
    id              INTEGER PRIMARY KEY AUTOINCREMENT,
    conversation_id INTEGER REFERENCES conversations(id) ON DELETE CASCADE,
    role            TEXT NOT NULL,
    content         TEXT NOT NULL,
    sources_json    TEXT NOT NULL DEFAULT '[]',
    attachments_json TEXT NOT NULL DEFAULT '[]',
    route           TEXT NOT NULL DEFAULT '',
    created_at      TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS idx_messages_conversation ON messages(conversation_id);

CREATE TABLE IF NOT EXISTS drafts (
    conversation_id INTEGER PRIMARY KEY,
    text            TEXT NOT NULL DEFAULT '',
    updated_at      TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS settings (
    key           TEXT PRIMARY KEY,
    value         TEXT NOT NULL
);
"""


# --------------------------------------------------------------------------
# storage split: one database file per concern
# --------------------------------------------------------------------------
#   knowledge.db  what NEXUS read and knows (items, sources, fetches, validation)
#   training.db   training runs, checkpoints, model versions, evaluations
#   app.db        projects, tasks, lab runs, learning cycles, settings
#
# Splitting keeps each file small enough to query on a phone, lets a backup
# skip the training history, and stops a write during training from locking the
# knowledge index. A single logical connection routes each statement to the
# file that owns its table.

CONCERN_TABLES = {
    "knowledge": {"sources", "fetches", "knowledge_items", "knowledge_fts", "validation_events"},
    "training": {"training_runs", "checkpoints", "model_versions", "evals"},
    "app": {"learning_cycles", "projects", "tasks", "task_logs", "lab_runs", "settings",
            "conversations", "messages", "drafts"},
}
CONCERN_FILES = {"knowledge": "knowledge.db", "training": "training.db", "app": "app.db"}


def _statements(schema: str) -> List[str]:
    """Split a schema into statements, keeping trigger bodies whole."""
    parts: List[str] = []
    buf: List[str] = []
    in_trigger = False
    for line in schema.splitlines():
        stripped = line.strip()
        if not buf and not stripped:
            continue
        buf.append(line)
        upper = stripped.upper()
        if not in_trigger and upper.startswith("CREATE TRIGGER"):
            in_trigger = True
        if in_trigger:
            if upper == "END;":
                parts.append("\n".join(buf).strip())
                buf, in_trigger = [], False
            continue
        if stripped.endswith(";"):
            parts.append("\n".join(buf).strip())
            buf = []
    if buf:
        parts.append("\n".join(buf).strip())
    return [part for part in parts if part]


def _concern_for_sql(sql: str) -> str:
    low = sql.lower()
    best, best_pos = "app", len(low) + 1
    for concern, tables in CONCERN_TABLES.items():
        for table in tables:
            pos = low.find(table)
            if pos != -1 and pos < best_pos:
                best, best_pos = concern, pos
    return best


class RoutedConnection:
    """Looks like one connection, routes each statement to its own database file."""

    def __init__(self, conns: Dict[str, sqlite3.Connection]):
        self.conns = conns
        self.row_factory = sqlite3.Row

    def _conn(self, sql: str) -> sqlite3.Connection:
        return self.conns[_concern_for_sql(sql)]

    def execute(self, sql: str, params: Sequence[Any] = ()):
        return self._conn(sql).execute(sql, params)

    def executemany(self, sql: str, seq):
        return self._conn(sql).executemany(sql, seq)

    def executescript(self, script: str):
        for statement in _statements(script):
            self._conn(statement).execute(statement)
        return None

    def commit(self) -> None:
        for conn in self.conns.values():
            conn.commit()

    def rollback(self) -> None:
        for conn in self.conns.values():
            conn.rollback()

    def close(self) -> None:
        for conn in self.conns.values():
            conn.close()

    def files(self) -> Dict[str, str]:
        return {concern: conn.execute("PRAGMA database_list").fetchone()[2]
                for concern, conn in self.conns.items()}


def init_split(base_dir: Optional[Path] = None) -> RoutedConnection:
    """Open the three database files, create their tables and apply migrations."""
    base = Path(base_dir) if base_dir else config.data_dir()
    base.mkdir(parents=True, exist_ok=True)
    statements = _statements(SCHEMA)
    conns: Dict[str, sqlite3.Connection] = {}
    for concern, filename in CONCERN_FILES.items():
        conn = sqlite3.connect(str(base / filename), timeout=30, check_same_thread=False)
        conn.row_factory = sqlite3.Row
        conn.execute("PRAGMA foreign_keys=ON")
        conn.execute("PRAGMA journal_mode=WAL")
        conns[concern] = conn
    for statement in statements:
        if statement.upper().startswith("PRAGMA"):
            continue
        conns[_concern_for_sql(statement)].execute(statement)
    for conn in conns.values():
        conn.commit()
    routed = RoutedConnection(conns)
    migrate(routed)
    return routed

_local = threading.local()


def now() -> str:
    return time.strftime("%Y-%m-%dT%H:%M:%S%z")


def db_path() -> Path:
    """Knowledge database path (the other two live beside it)."""
    return config.data_dir() / CONCERN_FILES["knowledge"]


def db_paths() -> Dict[str, Path]:
    base = config.data_dir()
    return {concern: base / filename for concern, filename in CONCERN_FILES.items()}


def connect(path: Optional[str | Path] = None) -> sqlite3.Connection:
    """Open (and on first use initialise) the database."""
    target = Path(path) if path else db_path()
    if str(target) != ":memory:":
        target.parent.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(str(target), timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


MIGRATIONS = {
    "knowledge_items": {
        "file_path": "TEXT NOT NULL DEFAULT ''",
        "tier": "TEXT NOT NULL DEFAULT 'learned'",
        "parent_id": "INTEGER",
    },
    "projects": {
        "purpose": "TEXT NOT NULL DEFAULT ''",
        "platforms": "TEXT NOT NULL DEFAULT ''",
        "users": "TEXT NOT NULL DEFAULT ''",
        "intake_defaults": "TEXT NOT NULL DEFAULT ''",
        "review_status": "TEXT NOT NULL DEFAULT 'none'",
        "review_comments": "TEXT NOT NULL DEFAULT ''",
        "reviewed_at": "TEXT NOT NULL DEFAULT ''",
    },
}

TIERS = ("learned", "understood", "stored")


def migrate(conn: sqlite3.Connection) -> List[str]:
    """Add columns that older databases are missing. Returns applied changes."""
    applied: List[str] = []
    for table, columns in MIGRATIONS.items():
        existing = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        for column, decl in columns.items():
            if column not in existing:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {decl}")
                applied.append(f"{table}.{column}")
    conn.commit()
    return applied


def init(path: Optional[str | Path] = None):
    """Open the split storage. ``path`` keeps single-file mode for tests and imports."""
    if path is not None:
        conn = connect(path)
        conn.executescript(SCHEMA)
        migrate(conn)
        conn.commit()
        return conn
    return init_split()


def get_conn(path: Optional[str | Path] = None):
    """Thread-local connection for long-lived services."""
    key = str(path or db_path())
    conn = getattr(_local, "conn", None)
    if conn is not None and getattr(_local, "key", None) == key:
        return conn
    conn = init(path)
    _local.conn, _local.key = conn, key
    return conn


# --------------------------------------------------------------------------
# knowledge
# --------------------------------------------------------------------------

def add_knowledge(conn: sqlite3.Connection, *, title: str, content: str, sha256: str,
                  simhash: int = 0, kind: str = "doc", summary: str = "",
                  url: str = "", source_name: str = "", license: str = "",
                  fetched_at: str = "", lang: str = "und", difficulty: float = 0.5,
                  verified: bool = False, tags: Sequence[str] = (),
                  file_path: str = "", tier: str = "learned",
                  parent_id: Optional[int] = None) -> Optional[int]:
    """Insert a knowledge item. Returns the row id, or None when it is a duplicate."""
    cur = conn.execute(
        """INSERT OR IGNORE INTO knowledge_items
           (kind,title,content,summary,url,source_name,license,fetched_at,sha256,
            simhash,lang,difficulty,verified,tags,file_path,tier,parent_id,created_at)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
        (kind, title, content, summary, url, source_name, license, fetched_at,
         sha256, simhash, lang, difficulty, 1 if verified else 0,
         ",".join(tags), file_path, tier if tier in TIERS else "learned",
         parent_id, now()),
    )
    conn.commit()
    return cur.lastrowid if cur.rowcount else None


def find_by_sha(conn: sqlite3.Connection, sha256: str) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM knowledge_items WHERE sha256=?", (sha256,)).fetchone()


def near_duplicate(conn: sqlite3.Connection, simhash: int, max_distance: int = 3,
                   limit: int = 200) -> Optional[sqlite3.Row]:
    """Return a stored item whose simhash is within ``max_distance`` bits."""
    from .research.extract import simhash_distance
    rows = conn.execute(
        "SELECT * FROM knowledge_items ORDER BY id DESC LIMIT ?", (limit,)).fetchall()
    for row in rows:
        if simhash_distance(row["simhash"], simhash) <= max_distance:
            return row
    return None


def search_knowledge(conn: sqlite3.Connection, query: str, limit: int = 8,
                     verified_only: bool = False, tier: Optional[str] = None) -> List[sqlite3.Row]:
    """Full-text search over knowledge, optionally restricted to one tier.

    ``tier="stored"`` answers "what do I actually know"; ``tier="learned"``
    answers "what did I read and where from".
    """
    tokens = [t for t in "".join(c if c.isalnum() or c.isspace() else " " for c in query).split()
              if len(t) > 1]
    where, args = [], []
    if tier in TIERS:
        where.append("k.tier = ?")
        args.append(tier)
    clause = (" AND " + " AND ".join(where)) if where else ""
    rows: List[sqlite3.Row] = []
    # FTS5 treats space-separated terms as AND, so a natural question ("what is a
    # list") matched nothing unless every word appeared in the row. Ask for any
    # of the words, as prefixes, and let bm25 rank them.
    if tokens:
        match = " OR ".join(f'"{t}"*' for t in tokens[:12])
        try:
            rows = conn.execute(
                f"""SELECT k.*, bm25(knowledge_fts) AS rank
                    FROM knowledge_fts f JOIN knowledge_items k ON k.id = f.rowid
                    WHERE knowledge_fts MATCH ?{clause}
                    ORDER BY rank LIMIT ?""",
                (match, *args, limit),
            ).fetchall()
        except sqlite3.OperationalError:
            rows = []
    if not rows:
        like = f"%{query.strip()}%"
        rows = conn.execute(
            f"""SELECT *, 0.0 AS rank FROM knowledge_items k
                WHERE (k.title LIKE ? OR k.content LIKE ?){clause}
                ORDER BY k.verified DESC, k.id DESC LIMIT ?""",
            (like, like, *args, limit),
        ).fetchall()
    if not rows and tokens:
        longest = sorted(tokens, key=len, reverse=True)[:3]
        like = f"%{longest[0]}%"
        rows = conn.execute(
            f"""SELECT *, 0.0 AS rank FROM knowledge_items k
                WHERE (k.title LIKE ? OR k.content LIKE ?){clause}
                ORDER BY k.verified DESC, k.id DESC LIMIT ?""",
            (like, like, *args, limit),
        ).fetchall()
    if verified_only:
        rows = [r for r in rows if r["verified"]]
    return rows


def knowledge_stats(conn: sqlite3.Connection) -> Dict[str, Any]:
    total = conn.execute("SELECT COUNT(*) c FROM knowledge_items").fetchone()["c"]
    chars = conn.execute("SELECT COALESCE(SUM(LENGTH(content)),0) c FROM knowledge_items").fetchone()["c"]
    tiers = {row["tier"]: row["c"] for row in conn.execute(
        "SELECT tier, COUNT(*) c FROM knowledge_items GROUP BY tier").fetchall()}
    rejected = conn.execute(
        "SELECT COUNT(*) c FROM validation_events WHERE verdict='rejected'").fetchone()["c"]
    by_source = conn.execute(
        """SELECT source_name, tier, COUNT(*) c FROM knowledge_items
           GROUP BY source_name, tier ORDER BY c DESC""").fetchall()
    return {
        "total": total,
        "verified": tiers.get("stored", 0),
        "chars": chars,
        "tiers": {name: tiers.get(name, 0) for name in TIERS},
        "rejected_validations": rejected,
        "by_source": [{"source": r["source_name"] or "unknown", "tier": r["tier"],
                       "count": r["c"]} for r in by_source],
    }


def set_tier(conn: sqlite3.Connection, item_id: int, tier: str, *, verified: bool = False) -> None:
    conn.execute("UPDATE knowledge_items SET tier=?, verified=? WHERE id=?",
                 (tier if tier in TIERS else "learned", 1 if verified else 0, item_id))
    conn.commit()


def record_validation(conn: sqlite3.Connection, *, item_id: int, verdict: str, reason: str,
                      validator: str = "rules", from_tier: str = "", to_tier: str = "") -> int:
    cur = conn.execute(
        """INSERT INTO validation_events (item_id, at, verdict, reason, validator, from_tier, to_tier)
           VALUES (?,?,?,?,?,?,?)""",
        (item_id, now(), verdict, reason[:1000], validator, from_tier, to_tier))
    conn.commit()
    return cur.lastrowid


def validation_history(conn: sqlite3.Connection, item_id: int) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM validation_events WHERE item_id=? ORDER BY id", (item_id,)).fetchall()


def rejections(conn: sqlite3.Connection, limit: int = 50) -> List[sqlite3.Row]:
    return conn.execute(
        """SELECT v.*, k.title, k.source_name FROM validation_events v
           LEFT JOIN knowledge_items k ON k.id = v.item_id
           WHERE v.verdict='rejected' ORDER BY v.id DESC LIMIT ?""", (limit,)).fetchall()


def items_by_tier(conn: sqlite3.Connection, tier: str, limit: int = 50) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM knowledge_items WHERE tier=? ORDER BY id DESC LIMIT ?",
        (tier if tier in TIERS else "learned", limit)).fetchall()


# --------------------------------------------------------------------------
# sources
# --------------------------------------------------------------------------

def upsert_source(conn: sqlite3.Connection, name: str, base_url: str, license: str,
                  kind: str = "docs", enabled: bool = True, notes: str = "") -> int:
    conn.execute(
        """INSERT INTO sources (name, base_url, license, kind, enabled, notes, created_at)
           VALUES (?,?,?,?,?,?,?)
           ON CONFLICT(name) DO UPDATE SET
             base_url=excluded.base_url, license=excluded.license,
             kind=excluded.kind, enabled=excluded.enabled, notes=excluded.notes""",
        (name, base_url, license, kind, 1 if enabled else 0, notes, now()),
    )
    conn.commit()
    return conn.execute("SELECT id FROM sources WHERE name=?", (name,)).fetchone()["id"]


def list_sources(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    return conn.execute("SELECT * FROM sources ORDER BY name").fetchall()


def set_source_enabled(conn: sqlite3.Connection, name: str, enabled: bool) -> bool:
    cur = conn.execute("UPDATE sources SET enabled=? WHERE name=?", (1 if enabled else 0, name))
    conn.commit()
    return cur.rowcount > 0


def delete_source(conn: sqlite3.Connection, name: str) -> bool:
    cur = conn.execute("DELETE FROM sources WHERE name=?", (name,))
    conn.commit()
    return cur.rowcount > 0


def record_fetch(conn: sqlite3.Connection, *, source_id: Optional[int], url: str, status: int,
                 size: int, sha256: str, etag: str = "", last_modified: str = "",
                 changed: bool = True, error: str = "") -> int:
    cur = conn.execute(
        """INSERT INTO fetches (source_id,url,status,bytes,sha256,etag,last_modified,
                                fetched_at,changed,error)
           VALUES (?,?,?,?,?,?,?,?,?,?)""",
        (source_id, url, status, size, sha256, etag, last_modified, now(),
         1 if changed else 0, error),
    )
    conn.commit()
    return cur.lastrowid


def last_fetch(conn: sqlite3.Connection, url: str) -> Optional[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM fetches WHERE url=? ORDER BY id DESC LIMIT 1", (url,)).fetchone()


# --------------------------------------------------------------------------
# training / model versions
# --------------------------------------------------------------------------

def start_run(conn: sqlite3.Connection, config_json: Dict[str, Any], backend: str) -> int:
    cur = conn.execute(
        "INSERT INTO training_runs (started_at, backend, config_json, status) VALUES (?,?,?, 'running')",
        (now(), backend, json.dumps(config_json, ensure_ascii=False)),
    )
    conn.commit()
    return cur.lastrowid


def finish_run(conn: sqlite3.Connection, run_id: int, *, steps: int, train_loss: float,
               val_loss: float, corpus_chars: int, checkpoint: str = "",
               status: str = "ok", notes: str = "") -> None:
    conn.execute(
        """UPDATE training_runs SET ended_at=?, steps=?, train_loss=?, val_loss=?,
           corpus_chars=?, checkpoint=?, status=?, notes=? WHERE id=?""",
        (now(), steps, train_loss, val_loss, corpus_chars, checkpoint, status, notes, run_id),
    )
    conn.commit()


def add_checkpoint(conn: sqlite3.Connection, run_id: int, path: str, step: int, val_loss: float) -> int:
    cur = conn.execute(
        "INSERT INTO checkpoints (run_id, path, step, val_loss, created_at) VALUES (?,?,?,?,?)",
        (run_id, path, step, val_loss, now()),
    )
    conn.commit()
    return cur.lastrowid


def list_runs(conn: sqlite3.Connection, limit: int = 20) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM training_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()


def register_version(conn: sqlite3.Connection, name: str, path: str, step: int,
                     val_loss: float, eval_score: float, notes: str = "") -> int:
    conn.execute(
        """INSERT INTO model_versions (name,path,step,val_loss,eval_score,is_active,created_at,notes)
           VALUES (?,?,?,?,?,0,?,?)""",
        (name, path, step, val_loss, eval_score, now(), notes),
    )
    conn.commit()
    return conn.execute("SELECT id FROM model_versions WHERE name=?", (name,)).fetchone()["id"]


def promote_version(conn: sqlite3.Connection, name: str) -> None:
    conn.execute("UPDATE model_versions SET is_active=0")
    conn.execute("UPDATE model_versions SET is_active=1 WHERE name=?", (name,))
    conn.commit()


def active_version(conn: sqlite3.Connection) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM model_versions WHERE is_active=1 ORDER BY id DESC LIMIT 1").fetchone()


def list_versions(conn: sqlite3.Connection) -> List[sqlite3.Row]:
    return conn.execute("SELECT * FROM model_versions ORDER BY id DESC").fetchall()


def record_eval(conn: sqlite3.Connection, version_name: str, suite: str, score: float,
                details: Dict[str, Any]) -> int:
    cur = conn.execute(
        "INSERT INTO evals (version_name, suite, score, details_json, created_at) VALUES (?,?,?,?,?)",
        (version_name, suite, score, json.dumps(details, ensure_ascii=False), now()),
    )
    conn.commit()
    return cur.lastrowid


# --------------------------------------------------------------------------
# learning cycles
# --------------------------------------------------------------------------

def start_cycle(conn: sqlite3.Connection, trigger: str, goal: str, weak_areas: Sequence[str]) -> int:
    cur = conn.execute(
        """INSERT INTO learning_cycles (started_at, trigger, goal, weak_areas, status)
           VALUES (?,?,?,?, 'running')""",
        (now(), trigger, goal, ",".join(weak_areas)),
    )
    conn.commit()
    return cur.lastrowid


def finish_cycle(conn: sqlite3.Connection, cycle_id: int, *, learned: int, failed: int,
                 needs_review: Sequence[str], report_path: str, status: str = "ok") -> None:
    conn.execute(
        """UPDATE learning_cycles SET ended_at=?, learned=?, failed=?, needs_review=?,
           report_path=?, status=? WHERE id=?""",
        (now(), learned, failed, ",".join(needs_review), report_path, status, cycle_id),
    )
    conn.commit()


def list_cycles(conn: sqlite3.Connection, limit: int = 20) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM learning_cycles ORDER BY id DESC LIMIT ?", (limit,)).fetchall()


# --------------------------------------------------------------------------
# projects / tasks
# --------------------------------------------------------------------------

def create_project(conn: sqlite3.Connection, name: str, request: str, root_path: str) -> int:
    conn.execute(
        "INSERT INTO projects (name, request, root_path, status, created_at, updated_at) VALUES (?,?,?,?,?,?)",
        (name, request, root_path, "planning", now(), now()),
    )
    conn.commit()
    return conn.execute("SELECT id FROM projects WHERE name=?", (name,)).fetchone()["id"]


def get_project(conn: sqlite3.Connection, project_id: int) -> Optional[sqlite3.Row]:
    return conn.execute("SELECT * FROM projects WHERE id=?", (project_id,)).fetchone()


def set_project_status(conn: sqlite3.Connection, project_id: int, status: str) -> None:
    conn.execute("UPDATE projects SET status=?, updated_at=? WHERE id=?", (status, now(), project_id))
    conn.commit()


def add_task(conn: sqlite3.Connection, project_id: int, seq: int, role: str, title: str,
             spec: str = "") -> int:
    conn.execute(
        """INSERT INTO tasks (project_id, seq, role, title, spec, status, created_at, updated_at)
           VALUES (?,?,?,?,?, 'pending', ?, ?)""",
        (project_id, seq, role, title, spec, now(), now()),
    )
    conn.commit()
    return conn.execute(
        "SELECT id FROM tasks WHERE project_id=? ORDER BY id DESC LIMIT 1", (project_id,)).fetchone()["id"]


def update_task(conn: sqlite3.Connection, task_id: int, *, status: Optional[str] = None,
                result: Optional[str] = None, bump_attempt: bool = False) -> None:
    sets, args = ["updated_at=?"], [now()]
    if status is not None:
        sets.append("status=?"); args.append(status)
    if result is not None:
        sets.append("result=?"); args.append(result)
    if bump_attempt:
        sets.append("attempts=attempts+1")
    args.append(task_id)
    conn.execute(f"UPDATE tasks SET {', '.join(sets)} WHERE id=?", args)
    conn.commit()


def list_tasks(conn: sqlite3.Connection, project_id: int) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM tasks WHERE project_id=? ORDER BY seq, id", (project_id,)).fetchall()


def log_task(conn: sqlite3.Connection, task_id: int, actor: str, message: str) -> int:
    cur = conn.execute(
        "INSERT INTO task_logs (task_id, at, actor, message) VALUES (?,?,?,?)",
        (task_id, now(), actor, message),
    )
    conn.commit()
    return cur.lastrowid


def task_logs(conn: sqlite3.Connection, task_id: int, limit: int = 100) -> List[sqlite3.Row]:
    return conn.execute(
        "SELECT * FROM task_logs WHERE task_id=? ORDER BY id DESC LIMIT ?", (task_id, limit)).fetchall()


# --------------------------------------------------------------------------
# lab
# --------------------------------------------------------------------------

def record_lab_run(conn: sqlite3.Connection, *, command: str, cwd: str, exit_code: int,
                   started_at: str, duration_ms: int, allowed: bool,
                   stdout: str, stderr: str) -> int:
    cur = conn.execute(
        """INSERT INTO lab_runs (command,cwd,exit_code,started_at,ended_at,duration_ms,
                                 allowed,stdout,stderr)
           VALUES (?,?,?,?,?,?,?,?,?)""",
        (command, cwd, exit_code, started_at, now(), duration_ms, 1 if allowed else 0,
         stdout[-20000:], stderr[-20000:]),
    )
    conn.commit()
    return cur.lastrowid


def list_lab_runs(conn: sqlite3.Connection, limit: int = 20) -> List[sqlite3.Row]:
    return conn.execute("SELECT * FROM lab_runs ORDER BY id DESC LIMIT ?", (limit,)).fetchall()


def save_draft(conn, conversation_id: int, text: str) -> None:
    conn.execute(
        """INSERT INTO drafts (conversation_id, text, updated_at) VALUES (?,?,?)
           ON CONFLICT(conversation_id) DO UPDATE SET text=excluded.text,
           updated_at=excluded.updated_at""",
        (conversation_id, text, now()))
    conn.commit()


def get_draft(conn, conversation_id: int) -> str:
    row = conn.execute("SELECT text FROM drafts WHERE conversation_id=?",
                       (conversation_id,)).fetchone()
    return row["text"] if row else ""


def delete_knowledge(conn, knowledge_id: int) -> Dict:
    row = conn.execute("SELECT file_path, title FROM knowledge_items WHERE id=?",
                       (knowledge_id,)).fetchone()
    if row is None:
        return {"deleted": False}
    path = row["file_path"]
    conn.execute("DELETE FROM knowledge_items WHERE id=?", (knowledge_id,))
    conn.commit()
    removed_file = False
    if path:
        from pathlib import Path
        try:
            Path(path).unlink()
            removed_file = True
        except OSError:
            removed_file = False
    return {"deleted": True, "title": row["title"], "file_removed": removed_file}


def set_project_intake(conn, project_id: int, *, purpose: str, platforms: str, users: str,
                       defaults_used: str = "") -> None:
    conn.execute("UPDATE projects SET purpose=?, platforms=?, users=?, intake_defaults=?, updated_at=? WHERE id=?",
                 (purpose, platforms, users, defaults_used, now(), project_id))
    conn.commit()


def set_project_review(conn, project_id: int, status: str, comments: str = "") -> None:
    conn.execute("UPDATE projects SET review_status=?, review_comments=?, reviewed_at=?, updated_at=? WHERE id=?",
                 (status, comments, now(), now(), project_id))
    conn.commit()


# --------------------------------------------------------------------------
# settings / backup
# --------------------------------------------------------------------------

def set_setting(conn: sqlite3.Connection, key: str, value: Any) -> None:
    conn.execute(
        "INSERT INTO settings (key, value) VALUES (?,?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
        (key, json.dumps(value, ensure_ascii=False)),
    )
    conn.commit()


def get_setting(conn: sqlite3.Connection, key: str, default: Any = None) -> Any:
    row = conn.execute("SELECT value FROM settings WHERE key=?", (key,)).fetchone()
    if not row:
        return default
    try:
        return json.loads(row["value"])
    except json.JSONDecodeError:
        return default


# --------------------------------------------------------------------------
# conversations
# --------------------------------------------------------------------------

def create_conversation(conn, title: str = "محادثة جديدة") -> int:
    conn.execute("INSERT INTO conversations (title, created_at, updated_at) VALUES (?,?,?)",
                 (title[:120], now(), now()))
    conn.commit()
    return conn.execute("SELECT id FROM conversations ORDER BY id DESC LIMIT 1").fetchone()["id"]


def list_conversations(conn, limit: int = 50):
    return conn.execute(
        """SELECT c.*, (SELECT COUNT(*) FROM messages m WHERE m.conversation_id=c.id) AS message_count
           FROM conversations c WHERE c.archived=0 ORDER BY c.updated_at DESC LIMIT ?""",
        (limit,)).fetchall()


def get_conversation(conn, conversation_id: int):
    return conn.execute("SELECT * FROM conversations WHERE id=?", (conversation_id,)).fetchone()


def rename_conversation(conn, conversation_id: int, title: str) -> bool:
    cur = conn.execute("UPDATE conversations SET title=?, updated_at=? WHERE id=?",
                       (title[:120], now(), conversation_id))
    conn.commit()
    return cur.rowcount > 0


def delete_conversation(conn, conversation_id: int) -> bool:
    conn.execute("DELETE FROM messages WHERE conversation_id=?", (conversation_id,))
    cur = conn.execute("DELETE FROM conversations WHERE id=?", (conversation_id,))
    conn.commit()
    return cur.rowcount > 0


def add_message(conn, conversation_id: int, role: str, content: str, *,
                sources=None, attachments=None, route: str = "") -> int:
    conn.execute(
        """INSERT INTO messages (conversation_id, role, content, sources_json, attachments_json,
                                 route, created_at) VALUES (?,?,?,?,?,?,?)""",
        (conversation_id, role, content, json.dumps(sources or [], ensure_ascii=False),
         json.dumps(attachments or [], ensure_ascii=False), route, now()))
    conn.execute("UPDATE conversations SET updated_at=? WHERE id=?", (now(), conversation_id))
    conn.commit()
    return conn.execute("SELECT id FROM messages ORDER BY id DESC LIMIT 1").fetchone()["id"]


def list_messages(conn, conversation_id: int, limit: int = 200):
    return conn.execute(
        "SELECT * FROM messages WHERE conversation_id=? ORDER BY id LIMIT ?",
        (conversation_id, limit)).fetchall()


BACKUP_TABLES = ("sources", "knowledge_items", "training_runs", "checkpoints",
                 "model_versions", "evals", "learning_cycles", "projects", "tasks", "settings",
                 "conversations", "messages", "drafts")


def export_backup(conn: sqlite3.Connection, path: Path) -> Dict[str, int]:
    """Write a JSON backup of the durable tables. Weights are not included."""
    payload: Dict[str, Any] = {"version": 1, "exported_at": now(), "tables": {}}
    counts: Dict[str, int] = {}
    for table in BACKUP_TABLES:
        rows = conn.execute(f"SELECT * FROM {table}").fetchall()
        payload["tables"][table] = [dict(r) for r in rows]
        counts[table] = len(rows)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
    return counts


def import_backup(conn: sqlite3.Connection, path: Path) -> Dict[str, int]:
    """Merge a JSON backup. Existing primary keys are replaced, knowledge dedupes on sha256."""
    payload = json.loads(Path(path).read_text(encoding="utf-8"))
    tables = payload.get("tables", {})
    imported: Dict[str, int] = {}
    for table in BACKUP_TABLES:
        rows: Iterable[Dict[str, Any]] = tables.get(table, [])
        count = 0
        for row in rows:
            cols = ", ".join(row.keys())
            marks = ", ".join("?" for _ in row)
            try:
                conn.execute(f"INSERT OR REPLACE INTO {table} ({cols}) VALUES ({marks})",
                             tuple(row.values()))
                count += 1
            except sqlite3.Error:
                continue
        imported[table] = count
    conn.commit()
    conn.execute("INSERT INTO knowledge_fts(knowledge_fts) VALUES('rebuild')")
    conn.commit()
    return imported
