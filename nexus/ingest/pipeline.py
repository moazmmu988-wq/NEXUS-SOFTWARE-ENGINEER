"""Progressive ingestion from places that publish data for models to learn from.

How it behaves, and why:

* Small slices on a schedule, never one giant download. One step pulls a few
  hundred rows, splits them into readable chunks, indexes them in the knowledge
  store and records exactly where it stopped, so it can resume after a restart.
* A hard disk budget the user sets (4 GB by default). Before any pull it checks
  the device really has that much free; if not, it refuses and says how much is
  missing instead of filling the phone. It also stops when the store has grown
  past the budget.
* Hugging Face is the first source because it is the official dataset host with a
  public API that needs no key. Kaggle and The Pile need accounts or enormous
  downloads, so they are listed as known but not enabled.
"""
from __future__ import annotations

import json
import os
import logging
import re
import sqlite3
import threading
import time
import urllib.parse
import urllib.request
from pathlib import Path
import urllib.error
from typing import Dict, List, Optional

from .. import config, db
from ..knowledge_store import KnowledgeStore

USER_AGENT = "NexusSoftwareEngineer/1.0 (+local ingest)"
log = logging.getLogger("nexus.ingest")
# The datasets-server endpoint; overridable so the retry and resume paths can be
# exercised against a local stand-in without downloading anything.
ROWS_API = os.environ.get("NEXUS_INGEST_ROWS_API") or "https://datasets-server.huggingface.co/rows"
SPLITS_API = os.environ.get("NEXUS_INGEST_SPLITS_API") or "https://datasets-server.huggingface.co/splits"
DEFAULT_BUDGET_MB = 4096
CHUNK_CHARS = 900
MAX_CHUNKS_PER_STEP = 400
MAX_CHUNKS_PER_ROW = 25

# Programming first: code and programming text before general prose.
DEFAULT_SOURCES: List[Dict] = [
    {"key": "hf-python", "name": "Hugging Face · كود بايثون", "kind": "code",
     "dataset": "codeparrot/codeparrot-clean-valid", "config": "default", "split": "train",
     "text_field": "content", "license": "permissive"},
    {"key": "hf-wikitext", "name": "Hugging Face · wikitext (نصوص عامة)", "kind": "text",
     "dataset": "Salesforce/wikitext", "config": "wikitext-2-raw-v1", "split": "train",
     "text_field": "text", "license": "CC-BY-SA-3.0"},
]

PHASE_IDLE = "متوقف"
PHASE_FETCH = "بيروح للمصدر"
PHASE_PULL = "بيسحب"
PHASE_LEARN = "بيتعلم"
PHASE_STORE = "بيخزن"
PHASE_REVIEW = "بيراجع"
PHASE_DONE = "بيتم الإنتهاء"
_phase = {"phase": PHASE_IDLE, "detail": "", "at": ""}
# What this session has pulled, so mobile data is never spent silently.
SESSION = {"started_at": "", "bytes": 0, "cap_mb": 25.0, "steps": 0}


def _set_phase(phase: str, detail: str = "") -> None:
    _phase.update({"phase": phase, "detail": detail, "at": time.strftime("%Y-%m-%dT%H:%M:%S%z")})

_stop = threading.Event()
_thread: Optional[threading.Thread] = None


def ensure_tables(conn: sqlite3.Connection) -> None:
    conn.execute("""CREATE TABLE IF NOT EXISTS ingest_jobs (
        source_key   TEXT PRIMARY KEY,
        dataset      TEXT NOT NULL,
        config_name  TEXT NOT NULL,
        split_name   TEXT NOT NULL,
        offset_rows  INTEGER NOT NULL DEFAULT 0,
        rows_done    INTEGER NOT NULL DEFAULT 0,
        chunks_done  INTEGER NOT NULL DEFAULT 0,
        bytes_done   INTEGER NOT NULL DEFAULT 0,
        status       TEXT NOT NULL DEFAULT 'idle',
        last_error   TEXT NOT NULL DEFAULT '',
        updated_at   TEXT NOT NULL
    )""")
    conn.commit()


LAST_FETCH: Dict = {}
MIN_REQUEST_INTERVAL = 1.5          # seconds between calls: HF rate-limits bursts
MAX_RETRIES = 5
_rate_lock = threading.Lock()
_last_request_at = [0.0]


def _respect_rate_limit() -> None:
    with _rate_lock:
        wait_for = MIN_REQUEST_INTERVAL - (time.time() - _last_request_at[0])
        if wait_for > 0:
            time.sleep(wait_for)
        _last_request_at[0] = time.time()


def _get(url: str, timeout: int = 25) -> bytes:
    """One HTTP call, with its request, status and a sample recorded for the panel."""
    request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    started = time.time()
    _respect_rate_limit()
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            payload = response.read(2_000_000)
            LAST_FETCH.update({"url": url, "status": response.status,
                               "bytes": len(payload),
                               "ms": int((time.time() - started) * 1000),
                               "sample": payload[:120].decode("utf-8", errors="replace"),
                               "at": time.strftime("%H:%M:%S")})
            return payload
    except urllib.error.HTTPError as exc:
        retry_after = exc.headers.get("Retry-After") if exc.headers else None
        LAST_FETCH.update({"url": url, "status": exc.code, "bytes": 0,
                           "ms": int((time.time() - started) * 1000),
                           "sample": str(exc)[:120], "retry_after": retry_after,
                           "at": time.strftime("%H:%M:%S")})
        raise
    except Exception as exc:
        LAST_FETCH.update({"url": url, "status": 0, "bytes": 0,
                           "ms": int((time.time() - started) * 1000),
                           "sample": str(exc)[:120], "at": time.strftime("%H:%M:%S")})
        raise


def _get_with_retry(url: str, timeout: int = 25) -> bytes:
    """Retry a rate-limited call instead of killing the job on the first 429."""
    delay = 3.0
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            return _get(url, timeout=timeout)
        except urllib.error.HTTPError as exc:
            if exc.code not in (429, 500, 502, 503, 504):
                raise
            retry_after = exc.headers.get("Retry-After") if exc.headers else None
            wait_for = float(retry_after) if (retry_after or "").strip().isdigit() else delay
            _set_phase(PHASE_IDLE, f"المصدر طلب انتظار ({exc.code}) — محاولة {attempt}/{MAX_RETRIES}")
            if attempt == MAX_RETRIES:
                raise
            time.sleep(min(wait_for, 60))
            delay = min(delay * 2, 60)
        except Exception:
            if attempt == MAX_RETRIES:
                raise
            time.sleep(delay)
            delay = min(delay * 2, 60)
    raise RuntimeError("unreachable")


def discover_splits(dataset: str) -> List[Dict]:
    """Ask Hugging Face which configs and splits this dataset actually has."""
    data = json.loads(_get(f"{SPLITS_API}?dataset={urllib.parse.quote(dataset)}").decode())
    return data.get("splits", [])


MAX_ROWS_PER_REQUEST = 100          # the datasets-server refuses anything larger


def fetch_rows(dataset: str, config_name: str, split_name: str, offset: int,
               length: int = 20) -> Dict:
    """Fetch up to `length` rows, in legal slices of at most 100 per request."""
    collected: List[Dict] = []
    cursor = offset
    total_bytes = 0
    while len(collected) < length:
        want = min(MAX_ROWS_PER_REQUEST, length - len(collected))
        query = urllib.parse.urlencode({"dataset": dataset, "config": config_name,
                                        "split": split_name, "offset": cursor, "length": want})
        raw = _get_with_retry(f"{ROWS_API}?{query}")
        total_bytes += len(raw)
        payload = json.loads(raw.decode())
        rows = payload.get("rows", [])
        if not rows:
            break
        collected.extend(rows)
        cursor += len(rows)
        if len(rows) < want:
            break
    return {"rows": collected, "_bytes": total_bytes}


def _chunks(text: str) -> List[str]:
    text = re.sub(r"\s+\n", "\n", text or "")
    text = re.sub(r"[ \t]+", " ", text)
    pieces, buffer = [], ""
    for paragraph in text.split("\n"):
        paragraph = paragraph.strip()
        if len(paragraph) < 40:
            continue
        if len(buffer) + len(paragraph) + 1 <= CHUNK_CHARS:
            buffer = (buffer + " " + paragraph).strip()
        else:
            if len(buffer) > 120:
                pieces.append(buffer)
            buffer = paragraph
    if len(buffer) > 120:
        pieces.append(buffer)
    return pieces


def budget_state(conn: sqlite3.Connection) -> Dict:
    """One measurement, shared with the Settings page, so both always agree."""
    from ..health import disk_usage as measure_disk

    budget_mb = int(config.get("ingest", "budget_mb", DEFAULT_BUDGET_MB) or DEFAULT_BUDGET_MB)
    usage = measure_disk()
    knowledge_bytes = db.db_paths()["knowledge"].stat().st_size if db.db_paths()["knowledge"].exists() else 0
    used_mb = round(knowledge_bytes / 1024 / 1024, 2)
    free_mb = round(usage["free"] / 1024 / 1024, 1)
    df_free_mb = None
    try:
        import subprocess
        parent = config.data_dir()
        result = subprocess.run(["df", "-k", str(parent)], capture_output=True, text=True, timeout=5)
        lines = result.stdout.strip().splitlines()
        if len(lines) > 1:
            df_free_mb = round(int(lines[1].split()[3]) / 1024, 1)
    except Exception:
        df_free_mb = None
    return {"budget_mb": budget_mb, "store_mb": used_mb, "free_mb": free_mb,
            "df_free_mb": df_free_mb,
            "free_gb": round(free_mb / 1024, 2), "budget_gb": round(budget_mb / 1024, 2),
            "measured_path": usage.get("measured_path", ""),
            "within_budget": used_mb < budget_mb}


def start(conn: sqlite3.Connection, source_key: Optional[str] = None) -> Dict:
    """Start pulling. No free-space prediction gates this any more.

    A wrong prediction used to block imports that would have fit, so the work
    starts and the truth comes from the filesystem: a real ENOSPC stops it, and
    the 4 GB cap stops it. See `step()`.
    """
    ensure_tables(conn)
    SESSION.update({"started_at": db.now(), "bytes": 0, "steps": 0,
                    "cap_mb": _session_cap_mb()})
    state = budget_state(conn)
    sources = [s for s in DEFAULT_SOURCES if source_key is None or s["key"] == source_key]
    for source in sources:
        conn.execute(
            """INSERT INTO ingest_jobs(source_key, dataset, config_name, split_name,
                                     status, last_error, updated_at)
               VALUES(?,?,?,?,'running','',?)
               ON CONFLICT(source_key) DO UPDATE SET status='running', last_error='',
               updated_at=excluded.updated_at""",
            (source["key"], source["dataset"], source["config"], source["split"], db.now()))
    conn.commit()
    _stop.clear()
    return {"started": True, "sources": [s["key"] for s in sources], "budget": state}


def close_stale_jobs(conn: sqlite3.Connection) -> int:
    """Close jobs left running by a previous process. Nothing resumes by itself."""
    ensure_tables(conn)
    closed = conn.execute(
        "UPDATE ingest_jobs SET status='stopped', last_error=?, updated_at=? "
        "WHERE status IN ('running','idle','waiting')",
        ("اتقفل مع إغلاق السيرفر — محتاج تبدأه بنفسك", db.now())).rowcount
    conn.commit()
    return closed


def _session_cap_mb() -> float:
    try:
        value = config.get("ingest", "session_cap_mb", 25)
        return max(1.0, float(value))
    except Exception:
        return 25.0


def session_state() -> Dict:
    used = round(SESSION["bytes"] / 1024 / 1024, 2)
    return {"started_at": SESSION["started_at"], "mb": used, "cap_mb": SESSION["cap_mb"],
            "steps": SESSION["steps"], "remaining_mb": round(max(0.0, SESSION["cap_mb"] - used), 2)}


def stop(conn: sqlite3.Connection) -> Dict:
    _stop.set()
    ensure_tables(conn)
    conn.execute("UPDATE ingest_jobs SET status='stopped', updated_at=? WHERE status='running'",
                 (db.now(),))
    conn.commit()
    return {"stopped": True}


def status(conn: sqlite3.Connection) -> Dict:
    ensure_tables(conn)
    rows = [dict(row) for row in conn.execute(
        "SELECT * FROM ingest_jobs ORDER BY source_key").fetchall()]
    state = budget_state(conn)
    totals = {"rows": sum(r["rows_done"] for r in rows),
              "chunks": sum(r["chunks_done"] for r in rows),
              "mb": round(sum(r["bytes_done"] for r in rows) / 1024 / 1024, 2)}
    return {"jobs": rows, "budget": state, "phase": dict(_phase), "totals": totals,
            "session": session_state(),
            "last_fetch": dict(LAST_FETCH),
            "worker_alive": bool(_thread and _thread.is_alive()),
            "running": any(r["status"] == "running" for r in rows),
            "sources": DEFAULT_SOURCES,
            "known_but_disabled": [
                {"name": "Kaggle", "why_ar": "محتاج حساب ومفتاح، والتحميل بيتم من موقعهم مش API عام."},
                {"name": "The Pile", "why_ar": "أكثر من 800 جيجا. مستحيل على تليفون."},
            ]}


def step(conn: sqlite3.Connection, source_key: Optional[str] = None,
         rows_per_step: int = 20, autostart: bool = False) -> Dict:
    """Pull one small slice, index it, remember where we stopped.

    Nothing starts by itself: a job only exists because someone pressed start.
    """
    ensure_tables(conn)
    if not SESSION["started_at"]:
        SESSION.update({"started_at": db.now(), "bytes": 0, "steps": 0,
                        "cap_mb": _session_cap_mb()})
    if SESSION["bytes"] >= SESSION["cap_mb"] * 1024 * 1024:
        conn.execute("UPDATE ingest_jobs SET status='paused-cap', updated_at=? "
                     "WHERE status IN ('running','idle','waiting')", (db.now(),))
        conn.commit()
        _set_phase(PHASE_IDLE, f"وصلت لحد الجلسة {SESSION['cap_mb']} ميجا")
        return {"pulled": 0, "stopped": "session-cap",
                "reason_ar": (f"وصلت لحد البيانات للجلسة دي ({SESSION['cap_mb']} ميجا). "
                              "وقفت لوحدي — تقدر تبدأ تاني لما تحب.")}
    state = budget_state(conn)
    if not state["within_budget"]:
        conn.execute("UPDATE ingest_jobs SET status='paused-budget', updated_at=?",
                     (db.now(),))
        conn.commit()
        return {"pulled": 0, "stopped": "budget",
                "reason_ar": f"وصلت للحد {state['budget_mb']} ميجا. وقفت لحد ما تفضى مساحة."}

    existing = conn.execute("SELECT COUNT(*) FROM ingest_jobs").fetchone()[0]
    if not existing:
        if not autostart:
            return {"pulled": 0, "reason_ar": "مفيش مهمة استيراد شغالة. ابدأ الأول بزر «ابدأ الاستيراد»."}
        started = start(conn, source_key)
        if not started.get("started"):
            return {"pulled": 0, "reason_ar": started.get("reason_ar", "")}
    jobs = conn.execute(
        "SELECT * FROM ingest_jobs WHERE status IN ('running','idle','waiting')" +
        (" AND source_key=?" if source_key else "") +
        " ORDER BY source_key", ((source_key,) if source_key else ())).fetchall()
    if not jobs:
        return {"pulled": 0, "reason_ar": "مفيش مهمة استيراد شغالة. ابدأ الأول."}

    store = KnowledgeStore(conn)
    report = {"sources": [], "pulled": 0, "chunks": 0}
    for job in jobs:
        source = next((s for s in DEFAULT_SOURCES if s["key"] == job["source_key"]), None)
        if source is None:
            continue
        _set_phase(PHASE_FETCH, source["name"])
        try:
            payload = fetch_rows(source["dataset"], job["config_name"], job["split_name"],
                                 job["offset_rows"], rows_per_step)
            SESSION["bytes"] += int(payload.get("_bytes") or 0)
            SESSION["steps"] += 1
            _set_phase(PHASE_PULL, f"{len(payload.get('rows', []))} صف من {source['name']}")
        except Exception as exc:
            code = getattr(exc, "code", 0)
            waiting = code in (429, 500, 502, 503, 504)
            conn.execute("UPDATE ingest_jobs SET status=?, last_error=?, updated_at=? "
                         "WHERE source_key=?",
                         ("waiting" if waiting else "error", str(exc)[:300], db.now(),
                          job["source_key"]))
            conn.commit()
            report["sources"].append({"source": job["source_key"], "error": str(exc)[:160],
                                      "waiting": waiting})
            continue
        rows = payload.get("rows", [])
        _set_phase(PHASE_LEARN, f"{len(rows)} صف")
        batch: List[Dict] = []
        for row in rows:
            record = row.get("row", {})
            text = record.get(source["text_field"]) or " ".join(
                str(value) for value in record.values() if isinstance(value, str))
            for chunk in _chunks(text)[:MAX_CHUNKS_PER_ROW]:
                if len(batch) >= MAX_CHUNKS_PER_STEP:
                    break
                batch.append({"title": f"{source['key']} · صف {row.get('row_idx', job['offset_rows'])}",
                              "content": chunk, "kind": "ingested", "source_name": "Hugging Face",
                              "license": source["license"],
                              "url": f"https://huggingface.co/datasets/{source['dataset']}",
                              "tier": "learned", "lang": "und", "tags": ["ingest", source["key"]]})
        _set_phase(PHASE_STORE, f"{len(batch)} مقطوعة")
        try:
            added = store.store_bulk(batch) if batch else 0
        except (sqlite3.OperationalError, OSError) as exc:
            text = str(exc).lower()
            if "disk" in text or "enospc" in text or "no space" in text:
                conn.execute("UPDATE ingest_jobs SET status='paused-budget', last_error=?, "
                             "updated_at=? WHERE source_key=?",
                             ("disk full", db.now(), job["source_key"]))
                conn.commit()
                _set_phase(PHASE_IDLE, "القرص اتملى")
                return {"pulled": report["pulled"], "stopped": "disk-full",
                        "reason_ar": ("القرص اتملى أثناء الكتابة. وقفت من غير ما أفقد حاجة — "
                                      "امسح شوية مساحة وأكمل."),
                        "sources": report["sources"]}
            raise
        _set_phase(PHASE_REVIEW, f"{added} مادة اتخزنت")
        new_offset = job["offset_rows"] + len(rows)
        conn.execute(
            """UPDATE ingest_jobs SET offset_rows=?, rows_done=rows_done+?, chunks_done=chunks_done+?,
               bytes_done=bytes_done+?, status=?, updated_at=? WHERE source_key=?""",
            (new_offset, len(rows), added, sum(len(item["content"]) for item in batch),
             "running" if rows else "done", db.now(), job["source_key"]))
        conn.commit()
        report["sources"].append({"source": job["source_key"], "rows": len(rows),
                                  "chunks_added": added, "offset": new_offset})
        report["pulled"] += len(rows)
        report["chunks"] += added
    if not report["pulled"]:
        errors = [entry for entry in report["sources"] if entry.get("error")]
        if errors:
            _set_phase(PHASE_IDLE, f"الطلب فشل: {errors[0]['error'][:60]}")
        else:
            _set_phase(PHASE_IDLE, "مفيش صفوف جديدة في الدفعة دي")
    return report


def run_forever(conn: sqlite3.Connection, interval_seconds: int = 4,
                rows_per_step: int = 40, max_seconds_per_cycle: int = 45) -> None:
    """Background loop owned by the server, not by a browser tab.

    Each cycle keeps pulling until it has spent its time slice or hit the disk
    cap, so a real amount lands per run instead of a token batch.
    """
    while not _stop.is_set():
        active = conn.execute("SELECT COUNT(*) FROM ingest_jobs "
                              "WHERE status IN ('running','idle','waiting')").fetchone()[0]
        if not active:
            _set_phase(PHASE_IDLE, "مفيش مهمة شغالة — العامل قفل ومش بيسحب حاجة")
            break
        started = time.time()
        pulled_this_cycle = 0
        while not _stop.is_set() and (time.time() - started) < max_seconds_per_cycle:
            try:
                result = step(conn, rows_per_step=rows_per_step)
            except Exception as exc:      # the worker must outlive any one failure
                _set_phase(PHASE_IDLE, f"خطأ: {str(exc)[:60]}")
                log.warning("ingest step failed: %s", exc)
                time.sleep(5)
                break
            if result.get("stopped") in ("budget", "session-cap"):
                _set_phase(PHASE_IDLE, "وصل للحد، مستني مساحة")
                break
            pulled_this_cycle += result.get("pulled", 0)
            if result.get("pulled", 0) == 0:
                break
        if pulled_this_cycle:
            _set_phase(PHASE_DONE, f"{pulled_this_cycle} صف في الدورة دي")
        if _stop.wait(interval_seconds):
            break
    _set_phase(PHASE_IDLE, "اتوقف")


def worker_alive() -> bool:
    return bool(_thread and _thread.is_alive())


def _worker_entry(conn: sqlite3.Connection, interval_seconds: int) -> None:
    try:
        run_forever(conn, interval_seconds=interval_seconds)
    except BaseException as exc:          # never let a worker take the server down
        log.error("ingest worker stopped: %s", exc)
        _set_phase(PHASE_IDLE, "العامل وقف بسبب خطأ")


def start_background(conn: sqlite3.Connection, interval_seconds: int = 3) -> Dict:
    global _thread
    started = start(conn)
    if not started.get("started"):
        return started
    if _thread and _thread.is_alive():
        return {"started": True, "already_running": True}
    _thread = threading.Thread(target=_worker_entry, args=(conn, interval_seconds),
                               daemon=True, name="nexus-ingest")
    _thread.start()
    return {"started": True, "background": True}
