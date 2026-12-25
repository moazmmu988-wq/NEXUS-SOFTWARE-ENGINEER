"""One health report: storage, indices, disk, numpy, model, lab and teacher.

This is the command to run when something feels wrong, and the first thing to
paste into a bug report. Every line comes from a real check.
"""
from __future__ import annotations

import os
import shutil
import sqlite3
from pathlib import Path
from typing import Dict, List, Optional

from . import __version__, config, db


def _human(size: int) -> str:
    for unit in ("B", "KB", "MB", "GB"):
        if size < 1024 or unit == "GB":
            return f"{size:.1f} {unit}" if unit != "B" else f"{size} B"
        size /= 1024.0
    return f"{size:.1f} GB"


def _candidate_paths() -> list:
    """Paths whose filesystem could be the one the store actually lives on."""
    data = config.data_dir()
    options = [data, Path.home(), Path("/storage/emulated/0"), Path("/data")]
    return [path for path in options if path and str(path)]


def disk_usage(path: Optional[Path] = None) -> Dict:
    """Free space on the filesystem that holds the store, chosen by measurement.

    On Termux the app's home can sit on a small tmpfs while the data partition has
    hundreds of gigabytes. Measuring the wrong one blocks imports that would fit,
    so every candidate is measured and the roomiest real filesystem wins.
    """
    data = Path(path) if path else config.data_dir()
    best = None
    for candidate in ([data] if path else _candidate_paths()):
        try:
            usage = shutil.disk_usage(str(candidate))
        except OSError:
            continue
        if best is None or usage.free > best[1].free:
            best = (candidate, usage)
    if best is None:
        best = (data, shutil.disk_usage(str(data)))
    measured_path, usage = best
    budget_mb = int(config.get("app", "storage_budget_mb", 1500) or 1500)
    return {"total": usage.total, "used": usage.used, "free": usage.free,
            "free_human": _human(usage.free), "budget_mb": budget_mb,
            "budget_free": usage.free >= budget_mb * 1024 * 1024,
            "measured_path": str(measured_path)}


def _unused_disk_usage() -> Dict:
    data = config.data_dir()
    usage = shutil.disk_usage(str(data))
    budget_mb = int(config.get("app", "storage_budget_mb", 1500) or 1500)
    return {"total": usage.total, "used": usage.used, "free": usage.free,
            "free_human": _human(usage.free), "budget_mb": budget_mb,
            "budget_free": usage.free >= budget_mb * 1024 * 1024}


def numpy_state() -> Dict:
    try:
        import numpy
        return {"available": True, "version": numpy.__version__}
    except Exception as exc:
        return {"available": False, "error": str(exc)[:200],
                "fix": "pkg upgrade -y && pkg reinstall python-numpy"}


def process_state() -> Dict:
    """What this process is doing right now, with real CPU and memory numbers."""
    import time as _time

    def sample() -> tuple:
        fields = Path("/proc/self/stat").read_text().split()
        return int(fields[13]) + int(fields[14]), int(fields[23]) * 4096

    cpu_before, _ = sample()
    started = _time.time()
    _time.sleep(0.4)
    cpu_after, rss_bytes = sample()
    elapsed = max(0.001, _time.time() - started)
    ticks = os.sysconf("SC_CLK_TCK") if hasattr(os, "sysconf") else 100
    cpu_percent = round(((cpu_after - cpu_before) / ticks) / elapsed * 100, 1)
    threads = 0
    try:
        threads = len(os.listdir("/proc/self/task"))
    except OSError:
        pass
    return {"pid": os.getpid(), "cpu_percent": cpu_percent,
            "rss_mb": round(rss_bytes / 1024 / 1024, 1), "threads": threads,
            "sampled_seconds": round(elapsed, 2)}


def activity_now(conn: sqlite3.Connection) -> Dict:
    """The honest answer to 'what is it spending the CPU on right now?'"""
    from .activity import snapshot
    from .ingest import pipeline as ingest_pipeline

    state = process_state()
    activity = snapshot("ar")
    try:
        training_rows = conn.execute(
            "SELECT COUNT(*) FROM training_runs WHERE status='running'").fetchone()[0]
    except sqlite3.Error:
        training_rows = 0
    return {
        "process": state,
        "activities": activity["activities"],
        "busy": activity["busy"] or bool(training_rows),
        "training_runs_running": training_rows,
        "ingest": {"worker_alive": ingest_pipeline.worker_alive(),
                   "phase": ingest_pipeline.status(conn)["phase"]},
        "idle_note_ar": ("لو مفيش نشاط مكتوب فوق، فمفيش حاجة شغالة غير السيرفر مستني — "
                         "استهلاكه لازم يكون قريب من صفر."),
    }


def report(conn: sqlite3.Connection) -> Dict:
    warnings: List[str] = []
    files = {}
    for concern, path in db.db_paths().items():
        size = path.stat().st_size if path.exists() else 0
        files[concern] = {"path": str(path), "bytes": size, "human": _human(size)}
        if not path.exists():
            warnings.append(f"{concern} database file is missing")

    integrity = {}
    for concern in db.db_paths():
        try:
            row = conn.conns[concern].execute("PRAGMA quick_check(1)").fetchone() \
                if hasattr(conn, "conns") else conn.execute("PRAGMA quick_check(1)").fetchone()
            integrity[concern] = row[0] if row else "unknown"
        except Exception as exc:
            integrity[concern] = f"error: {exc}"
            warnings.append(f"{concern} integrity check failed")
        if integrity.get(concern) not in ("ok", "unknown"):
            warnings.append(f"{concern} database reports: {integrity[concern]}")

    items = conn.execute("SELECT COUNT(*) FROM knowledge_items").fetchone()[0]
    try:
        fts = conn.execute("SELECT COUNT(*) FROM knowledge_fts").fetchone()[0]
    except sqlite3.Error as exc:
        fts = -1
        warnings.append(f"full-text index unreadable: {exc}")
    if fts != items:
        warnings.append(f"full-text index has {fts} rows for {items} items; run knowledge rebuild")

    tiers = {row["tier"]: row["c"] for row in conn.execute(
        "SELECT tier, COUNT(*) c FROM knowledge_items GROUP BY tier").fetchall()}
    rejected = conn.execute(
        "SELECT COUNT(*) FROM validation_events WHERE verdict='rejected'").fetchone()[0]

    sample = conn.execute(
        "SELECT file_path FROM knowledge_items WHERE file_path<>'' ORDER BY RANDOM() LIMIT 20").fetchall()
    missing_files = sum(1 for row in sample if not Path(row["file_path"]).exists())
    if missing_files:
        warnings.append(f"{missing_files} of {len(sample)} sampled knowledge files are missing")

    active = db.active_version(conn)
    model = {"active": None}
    if active is None:
        model = {"active": None, "note": "no model trained yet; answers come from the references"}
    else:
        exists = Path(active["path"]).exists()
        model = {"active": active["name"], "path": active["path"], "checkpoint_exists": exists,
                 "val_loss": active["val_loss"], "step": active["step"]}
        if not exists:
            warnings.append("the active model checkpoint file is missing")

    usage = disk_usage()
    if not usage["budget_free"]:
        warnings.append(f"free space {usage['free_human']} is below the "
                        f"{usage['budget_mb']} MB budget")

    return {
        "version": __version__,
        "data_dir": str(config.data_dir()),
        "databases": files,
        "integrity": integrity,
        "knowledge": {"items": items, "fts_rows": fts, "tiers": tiers,
                      "rejected_validations": rejected,
                      "files_sampled": len(sample), "files_missing": missing_files},
        "disk": usage,
        "numpy": numpy_state(),
        "model": model,
        "lab": {"mode": "proot-distro" if shutil.which("proot-distro") else "local-subprocess"},
        "warnings": warnings,
        "ok": not warnings,
    }


def import_guard(conn: sqlite3.Connection, path: Path, rows_expected: int | None = None) -> Dict:
    """Will this import fit? Estimate the growth before anything is written."""
    path = Path(path)
    if not path.exists():
        return {"allowed": False, "reason": f"file not found: {path}"}
    size = path.stat().st_size
    items = conn.execute("SELECT COUNT(*) FROM knowledge_items").fetchone()[0] or 1
    knowledge_bytes = db.db_paths()["knowledge"].stat().st_size if db.db_paths()["knowledge"].exists() else 0
    bytes_per_item = max(120, knowledge_bytes // max(1, items))
    rows = rows_expected or max(1, size // 200)  # ~200 compressed bytes per synset
    projected = rows * bytes_per_item
    usage = disk_usage()
    budget_bytes = usage["budget_mb"] * 1024 * 1024
    allowed = usage["free"] - projected > budget_bytes * 0.2
    return {
        "file": str(path), "file_mb": round(size / 1024 / 1024, 1),
        "rows_expected": rows, "projected_mb": round(projected / 1024 / 1024, 1),
        "free_mb": round(usage["free"] / 1024 / 1024, 1),
        "budget_mb": usage["budget_mb"], "allowed": allowed,
        "reason": ("within the storage budget" if allowed else
                   "this import would leave less than 20% of your storage budget free"),
    }
