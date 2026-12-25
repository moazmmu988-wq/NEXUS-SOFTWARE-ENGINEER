"""Startup, validation and the per-question retrieval loop.

What happens on every start (and why it is cheap):

1. Open the existing SQLite database. The lexicon is *already imported* into
   that file, so nothing is re-parsed at launch.
2. Validate the index with three cheap queries: row counts per tier, a
   ``PRAGMA quick_check`` and a comparison between the full-text index and the
   item table. Files that back items are sampled, not all re-read.
3. Bootstrap only if the store is empty: install the bundled curriculum and the
   bundled lexicon seed. This is idempotent and skips existing rows.
4. Build the in-memory index over the authored curriculum file (small, and
   re-read only when the file's modification time changes).

Per question, retrieval injects only the entries that match: the whole lexicon
is never pushed into the model's context, because a 128k-word dictionary does
not fit a small context window on a phone. The answer lists what was retrieved.
"""
from __future__ import annotations

import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from . import config, db
from .answers import Answerer, CorpusIndex
from .compose import Composer
from .curriculum import Curriculum
from .knowledge_store import KnowledgeStore
from .lexicon import LexiconImporter
from .logging_setup import get_logger

log = get_logger("runtime")


@dataclass
class StartupReport:
    duration_ms: int = 0
    items: int = 0
    tiers: Dict[str, int] = field(default_factory=dict)
    fts_rows: int = 0
    quick_check: str = ""
    files_sampled: int = 0
    files_missing: int = 0
    bootstrapped: bool = False
    warnings: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {"duration_ms": self.duration_ms, "items": self.items, "tiers": self.tiers,
                "fts_rows": self.fts_rows, "quick_check": self.quick_check,
                "files_sampled": self.files_sampled, "files_missing": self.files_missing,
                "bootstrapped": self.bootstrapped, "warnings": self.warnings}


class NexusRuntime:
    """One long-lived object: the store, the index and the answer path."""

    def __init__(self, conn: Optional[sqlite3.Connection] = None,
                 cfg: Optional[Dict] = None, *, bootstrap: bool = True):
        self.cfg = cfg or config.load_config()
        self.conn = conn or db.get_conn()
        self.store = KnowledgeStore(self.conn)
        self.index = CorpusIndex()
        self.model, self.tokenizer = self._load_nucleus()
        self.answerer = Answerer(self.conn, index=self.index,
                                 composer=Composer(self.model, self.tokenizer))
        self.bootstrap = bootstrap
        self.report = StartupReport()

    def _load_nucleus(self):
        """Load the active model if numpy and a checkpoint are available."""
        active = db.active_version(self.conn)
        if active is None:
            return None, None
        try:
            from .model.transformer import Transformer
            from .tokenizer import Tokenizer
            model = Transformer.load(active["path"])
            tok_path = config.data_dir() / "tokenizer.json"
            tokenizer = Tokenizer.load(tok_path) if tok_path.exists() else None
            return (model, tokenizer) if tokenizer else (None, None)
        except Exception as exc:
            log.info("nucleus not loaded (%s); answers come from the references", exc)
            return None, None

    # -- startup ----------------------------------------------------------
    def start(self) -> StartupReport:
        started = time.time()
        report = StartupReport()
        counts = {row["tier"]: row["c"] for row in self.conn.execute(
            "SELECT tier, COUNT(*) c FROM knowledge_items GROUP BY tier").fetchall()}
        report.tiers = {tier: counts.get(tier, 0) for tier in ("learned", "understood", "stored")}
        report.items = sum(report.tiers.values())

        if report.items == 0 and self.bootstrap:
            curriculum = Curriculum()
            curriculum.install(self.conn, self.store)
            importer = LexiconImporter(self.conn, self.store, self.cfg)
            importer.import_seed()
            importer.validate_lexicon()
            report.bootstrapped = True
            counts = {row["tier"]: row["c"] for row in self.conn.execute(
                "SELECT tier, COUNT(*) c FROM knowledge_items GROUP BY tier").fetchall()}
            report.tiers = {tier: counts.get(tier, 0) for tier in ("learned", "understood", "stored")}
            report.items = sum(report.tiers.values())

        try:
            report.quick_check = str(self.conn.execute("PRAGMA quick_check(1)").fetchone()[0])
        except sqlite3.Error as exc:
            report.warnings.append(f"quick_check failed: {exc}")
            report.quick_check = "error"
        try:
            report.fts_rows = int(self.conn.execute("SELECT COUNT(*) FROM knowledge_fts").fetchone()[0])
        except sqlite3.Error as exc:
            report.warnings.append(f"full-text index unreadable: {exc}")
        if report.fts_rows != report.items:
            report.warnings.append(
                f"full-text index has {report.fts_rows} rows for {report.items} items; "
                "run `python -m nexus.cli knowledge rebuild`")

        sample = self.conn.execute(
            "SELECT file_path FROM knowledge_items WHERE file_path<>'' ORDER BY RANDOM() LIMIT 20").fetchall()
        report.files_sampled = len(sample)
        report.files_missing = sum(1 for row in sample if not Path(row["file_path"]).exists())
        if report.files_missing:
            report.warnings.append(f"{report.files_missing} of {report.files_sampled} sampled "
                                   "knowledge files are missing on disk")

        self.index.refresh()
        report.duration_ms = int((time.time() - started) * 1000)
        self.report = report
        log.info("startup in %d ms: %d items %s", report.duration_ms, report.items, report.tiers)
        return report

    # -- questions --------------------------------------------------------
    def ask(self, question: str, lang: str = "ar") -> Dict:
        import time as _time
        import tracemalloc
        started = _time.perf_counter()
        tracemalloc.start()
        result = self.answerer.answer(question, lang=lang)
        _current, peak = tracemalloc.get_traced_memory()
        tracemalloc.stop()
        result["metrics"] = {"seconds": round(_time.perf_counter() - started, 3),
                             "peak_kb": round(peak / 1024, 1)}
        result["retrieved"] = [
            {"n": source.get("n"), "title": source.get("title"),
             "kind": source.get("kind"), "tier": source.get("tier"),
             "source": source.get("source"), "license": source.get("license")}
            for source in result.get("sources", [])
        ]
        result["runtime"] = {
            "store_items": self.report.items or None,
            "route": result.get("route"),
            "composed_by": result.get("composed_by", "reference"),
            "note": ("الإجابة مبنية على استرجاع من المخزن، لا على توليد من النموذج"
                     if lang == "ar" else
                     "The answer is retrieved from the store, not generated by the model"),
        }
        return result

    # -- housekeeping -----------------------------------------------------
    def ingest_inbox(self) -> Dict:
        result = self.store.ingest_inbox()
        return {**result.summary(), "accepted": result.accepted,
                "rejected": result.rejected, "duplicates": result.duplicates}

    def install_curriculum(self) -> Dict:
        return Curriculum().install(self.conn, self.store)

    def install_lexicon_seed(self) -> Dict:
        importer = LexiconImporter(self.conn, self.store, self.cfg)
        result = importer.import_seed()
        validation = importer.validate_lexicon()
        return {"import": result.to_dict(), "validation": validation}

    def stats(self) -> Dict[str, Any]:
        return {"startup": self.report.to_dict(), "knowledge": db.knowledge_stats(self.conn),
                "curriculum": Curriculum().stats()}
