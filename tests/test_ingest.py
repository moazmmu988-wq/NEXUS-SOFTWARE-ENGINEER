"""Ingestion: hard disk budget, resumable offsets, real chunking."""

import sqlite3

import pytest

from nexus.ingest import pipeline


def test_budget_refuses_when_space_is_short(seeded, monkeypatch):
    monkeypatch.setattr(pipeline, "budget_state", lambda conn: {
        "budget_mb": 4096, "store_mb": 10.0, "free_mb": 1200.0, "within_budget": True,
        "can_start": False, "shortfall_mb": 2896.0})
    result = pipeline.start(seeded)
    assert result["started"] is False
    assert "2896" in result["reason_ar"]
    assert "مش هبدأ" in result["reason_ar"]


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
