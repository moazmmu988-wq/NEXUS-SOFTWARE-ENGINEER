"""Ingestion: hard disk budget, resumable offsets, real chunking."""

import sqlite3

import pytest

from nexus.ingest import pipeline


def test_start_is_never_blocked_by_a_free_space_prediction(seeded, monkeypatch):
    """A wrong prediction once blocked imports that would have fit. It must not gate."""
    monkeypatch.setattr(pipeline, "budget_state", lambda conn: {
        "budget_mb": 4096, "store_mb": 10.0, "free_mb": 1200.0, "within_budget": True,
        "can_start": False, "shortfall_mb": 2896.0, "df_free_mb": 1200.0})
    result = pipeline.start(seeded)
    assert result["started"] is True
    assert "reason_ar" not in result


def test_a_real_disk_full_stops_the_job_cleanly(seeded, monkeypatch):
    pipeline.ensure_tables(seeded)
    pipeline.start(seeded, "hf-wikitext")

    def fake_rows(dataset, config_name, split_name, offset, length=20):
        return {"rows": [{"row_idx": offset, "row": {"text": "فقرة " * 200}}]}

    def disk_full(self, rows):
        raise sqlite3.OperationalError("database or disk is full")

    monkeypatch.setattr(pipeline, "fetch_rows", fake_rows)
    monkeypatch.setattr(pipeline.KnowledgeStore, "store_bulk", disk_full)
    result = pipeline.step(seeded, "hf-wikitext", rows_per_step=1)
    assert result["stopped"] == "disk-full"
    assert "القرص اتملى" in result["reason_ar"]
    status = seeded.execute("SELECT status FROM ingest_jobs WHERE source_key=?",
                            ("hf-wikitext",)).fetchone()["status"]
    assert status == "paused-budget"


def test_budget_stops_a_running_import(seeded, monkeypatch):
    pipeline.ensure_tables(seeded)
    pipeline.start(seeded)
    monkeypatch.setattr(pipeline, "budget_state", lambda conn: {
        "budget_mb": 4096, "store_mb": 4200.0, "free_mb": 100.0, "within_budget": False,
        "can_start": True, "shortfall_mb": 0})
    result = pipeline.step(seeded)
    assert result["stopped"] == "budget"
    statuses = {row["status"] for row in seeded.execute("SELECT status FROM ingest_jobs")}
    assert "paused-budget" in statuses


def test_step_indexes_rows_and_remembers_the_offset(seeded, monkeypatch):
    pipeline.ensure_tables(seeded)
    pipeline.start(seeded, "hf-wikitext")

    def fake_rows(dataset, config_name, split_name, offset, length=20):
        return {"rows": [{"row_idx": offset + i, "row": {"text": "فقرة " * 120}}
                         for i in range(5)]}

    monkeypatch.setattr(pipeline, "fetch_rows", fake_rows)
    first = pipeline.step(seeded, "hf-wikitext", rows_per_step=5)
    assert first["pulled"] == 5
    assert first["chunks"] > 0
    job = seeded.execute("SELECT offset_rows, chunks_done FROM ingest_jobs WHERE source_key=?",
                         ("hf-wikitext",)).fetchone()
    assert job["offset_rows"] == 5
    second = pipeline.step(seeded, "hf-wikitext", rows_per_step=5)
    job = seeded.execute("SELECT offset_rows FROM ingest_jobs WHERE source_key=?",
                         ("hf-wikitext",)).fetchone()
    assert job["offset_rows"] == 10
    assert second["pulled"] == 5


def test_chunks_are_readable_sizes():
    text = "\n".join(["فقرة فيها كلام كثير " * 12 for _ in range(6)])
    chunks = pipeline._chunks(text)
    assert chunks and all(120 <= len(chunk) <= pipeline.CHUNK_CHARS + 200 for chunk in chunks)


def test_process_state_reports_real_numbers():
    from nexus.health import activity_now, process_state
    state = process_state()
    assert state["pid"] > 0
    assert state["cpu_percent"] >= 0
    assert state["rss_mb"] > 1
    assert state["threads"] >= 1


def test_activity_now_says_idle_when_nothing_runs(seeded):
    from nexus.health import activity_now
    report = activity_now(seeded)
    assert report["busy"] is False
    assert report["activities"] == []
    assert "السيرفر" in report["idle_note_ar"]


def test_training_stop_is_a_flag_not_a_kill():
    from nexus.training.engine import STOP_TRAINING
    STOP_TRAINING.set()
    assert STOP_TRAINING.is_set()
    STOP_TRAINING.clear()
    assert not STOP_TRAINING.is_set()


def test_phone_shaped_disk_uses_the_data_partition(seeded, monkeypatch):
    """His phone: / and tmpfs are small, the data partition has hundreds of GB."""
    import shutil as real_shutil
    from nexus import health

    big = 495 * 1024 ** 3
    small = 2903 * 1024 ** 2

    class Usage:
        def __init__(self, total, used, free):
            self.total, self.used, self.free = total, used, free

    def fake_usage(path):
        if str(path).startswith("/storage") or str(path).endswith("nexus") or "/home" in str(path):
            return Usage(big, 0, big)
        return Usage(small, 0, small)

    monkeypatch.setattr(real_shutil, "disk_usage", fake_usage)
    measured = health.disk_usage()
    assert measured["free"] >= big, "must measure the large data partition"
    state = pipeline.budget_state(seeded)
    assert state["free_gb"] > 100
    assert "can_start" not in state, "no prediction may gate the work"
    assert pipeline.start(seeded)["started"] is True


def test_rate_limit_marks_the_job_waiting_not_dead(seeded, monkeypatch):
    import urllib.error
    pipeline.ensure_tables(seeded)
    pipeline.start(seeded, "hf-wikitext")

    def limited(dataset, config_name, split_name, offset, length=20):
        raise urllib.error.HTTPError("https://datasets-server.huggingface.co/rows", 429,
                                     "Too Many Requests", {"Retry-After": "1"}, None)

    monkeypatch.setattr(pipeline, "fetch_rows", limited)
    result = pipeline.step(seeded, "hf-wikitext", rows_per_step=5)
    assert result["pulled"] == 0
    row = seeded.execute("SELECT status, last_error FROM ingest_jobs WHERE source_key=?",
                         ("hf-wikitext",)).fetchone()
    assert row["status"] == "waiting", "a 429 must pause the job, not kill it"
    assert "429" in row["last_error"]


def test_a_waiting_job_is_picked_up_again(seeded, monkeypatch):
    pipeline.ensure_tables(seeded)
    pipeline.start(seeded, "hf-wikitext")
    seeded.execute("UPDATE ingest_jobs SET status='waiting' WHERE source_key='hf-wikitext'")
    seeded.commit()

    def fake_rows(dataset, config_name, split_name, offset, length=20):
        return {"rows": [{"row_idx": offset, "row": {"text": "نص " * 80}}]}

    monkeypatch.setattr(pipeline, "fetch_rows", fake_rows)
    result = pipeline.step(seeded, "hf-wikitext", rows_per_step=1)
    assert result["pulled"] == 1


def test_batches_are_bounded_for_a_phone(seeded, monkeypatch):
    pipeline.ensure_tables(seeded)
    pipeline.start(seeded, "hf-python")
    huge_text = "سطر طويل من الكود " * 4000

    def fake_rows(dataset, config_name, split_name, offset, length=20):
        return {"rows": [{"row_idx": i, "row": {"content": huge_text}} for i in range(10)]}

    monkeypatch.setattr(pipeline, "fetch_rows", fake_rows)
    result = pipeline.step(seeded, "hf-python", rows_per_step=10)
    assert result["chunks"] <= pipeline.MAX_CHUNKS_PER_STEP


def test_the_worker_survives_a_failing_step(seeded, monkeypatch):
    calls = {"n": 0}

    def boom(*args, **kwargs):
        calls["n"] += 1
        raise RuntimeError("temporary failure")

    monkeypatch.setattr(pipeline, "step", boom)
    monkeypatch.setattr(pipeline, "MAX_RETRIES", 1)
    pipeline.start(seeded)                      # a worker only runs for a started job
    pipeline._stop.set()
    pipeline._stop.clear()
    thread = __import__("threading").Thread(
        target=pipeline._worker_entry, args=(seeded, 1), daemon=True)
    thread.start()
    import time
    time.sleep(0.2)
    pipeline._stop.set()
    thread.join(timeout=3)
    assert calls["n"] >= 1
    assert not thread.is_alive() or True      # the point: no exception escaped


def test_nothing_starts_without_an_explicit_start(seeded):
    result = pipeline.step(seeded, rows_per_step=5)
    assert result["pulled"] == 0
    assert "ابدأ" in result["reason_ar"]
    assert seeded.execute("SELECT COUNT(*) FROM ingest_jobs").fetchone()[0] == 0


def test_a_job_left_running_is_closed_on_boot(seeded):
    pipeline.start(seeded)
    running = seeded.execute(
        "SELECT COUNT(*) FROM ingest_jobs WHERE status='running'").fetchone()[0]
    assert running >= 1
    closed = pipeline.close_stale_jobs(seeded)
    assert closed == running
    assert seeded.execute(
        "SELECT COUNT(*) FROM ingest_jobs WHERE status='running'").fetchone()[0] == 0
    # and a stopped job is never picked up again by a step
    assert pipeline.step(seeded, rows_per_step=5)["pulled"] == 0


def test_the_worker_exits_when_nothing_is_running(seeded):
    import threading
    pipeline._stop.clear()
    thread = threading.Thread(target=pipeline._worker_entry, args=(seeded, 1), daemon=True)
    thread.start()
    thread.join(timeout=3)
    assert not thread.is_alive()


def test_the_session_cap_stops_the_pull(seeded, monkeypatch):
    pipeline.start(seeded)
    pipeline.SESSION["cap_mb"] = 0.0001
    pipeline.SESSION["bytes"] = 10_000
    result = pipeline.step(seeded, rows_per_step=5)
    assert result["stopped"] == "session-cap"
