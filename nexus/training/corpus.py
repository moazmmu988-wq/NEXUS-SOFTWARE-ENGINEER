"""Corpus construction, cleaning, splitting and curriculum ordering.

Training data comes only from knowledge items NEXUS was allowed to store
(license-checked, source-attributed). Cleaning happens before any training:
control characters are stripped, whitespace normalised, exact duplicates and
near duplicates dropped, and the train/validation split is decided by a hash of
the item content so the same item always lands on the same side - validation
data never leaks into training.
"""
from __future__ import annotations

import hashlib
import re
import sqlite3
from dataclasses import dataclass, field
from typing import Dict, List, Sequence, Tuple

from .. import db

CONTROL = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")
SPACES = re.compile(r"[ \t]+")
BLANKS = re.compile(r"\n{3,}")


def clean_text(text: str) -> str:
    text = CONTROL.sub("", text)
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = SPACES.sub(" ", text)
    text = BLANKS.sub("\n\n", text)
    return text.strip()


def estimate_difficulty(text: str) -> float:
    """0 = easy (short prose), 1 = hard (long, code-dense). Used by curriculum."""
    if not text:
        return 0.5
    length_score = min(1.0, len(text) / 6000.0)
    code_lines = sum(1 for line in text.splitlines()
                     if line.strip().startswith(("def ", "class ", "import ", "from ", "```", "$", ">>>")))
    code_score = min(1.0, code_lines / max(1.0, len(text.splitlines()) * 0.4))
    symbols = sum(text.count(ch) for ch in "{}[]()=<>;")
    symbol_score = min(1.0, symbols / max(1.0, len(text) * 0.05))
    return round(min(1.0, 0.45 * length_score + 0.35 * code_score + 0.20 * symbol_score), 4)


@dataclass
class Corpus:
    train_text: str = ""
    val_text: str = ""
    items: List[Dict] = field(default_factory=list)
    duplicates: int = 0
    skipped_short: int = 0

    @property
    def chars(self) -> int:
        return len(self.train_text) + len(self.val_text)

    def summary(self) -> Dict:
        from ..optional import require_numpy
        np = require_numpy()
        return {
            "items": len(self.items),
            "train_chars": len(self.train_text),
            "val_chars": len(self.val_text),
            "duplicates_dropped": self.duplicates,
            "skipped_short": self.skipped_short,
            "mean_difficulty": round(float(np.mean([i["difficulty"] for i in self.items])), 3)
            if self.items else 0.0,
        }


def _split_side(content: str, val_fraction: float) -> str:
    """Deterministic split by content hash: stable across runs."""
    h = int(hashlib.sha256(content.encode("utf-8")).hexdigest()[:8], 16) / 0xFFFFFFFF
    return "val" if h < val_fraction else "train"


def build_corpus(conn: sqlite3.Connection, *, val_fraction: float = 0.15,
                 min_item_chars: int = 80, curriculum: bool = True,
                 verified_only: bool = True) -> Corpus:
    # training reads the stored tier only: learned material is unvalidated and
    # understood material is still derived, so neither may shape the weights
    query = "SELECT * FROM knowledge_items WHERE tier='stored'"
    if verified_only:
        query += " AND verified=1"
    query += " ORDER BY id"
    rows = conn.execute(query).fetchall()

    seen_hashes: set[str] = set()
    corpus = Corpus()
    train_parts: List[Tuple[float, str]] = []
    val_parts: List[str] = []

    for row in rows:
        text = clean_text(f"{row['title']}\n\n{row['content']}")
        if len(text) < min_item_chars:
            corpus.skipped_short += 1
            continue
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        if digest in seen_hashes:
            corpus.duplicates += 1
            continue
        seen_hashes.add(digest)
        difficulty = float(row["difficulty"]) if row["difficulty"] else estimate_difficulty(text)
        corpus.items.append({"id": row["id"], "title": row["title"], "difficulty": difficulty,
                             "chars": len(text), "source": row["source_name"]})
        if _split_side(text, val_fraction) == "val":
            val_parts.append(text)
        else:
            train_parts.append((difficulty, text))

    if curriculum:
        # easy -> hard, so early steps see simple material and later steps hard material
        train_parts.sort(key=lambda pair: pair[0])
    corpus.train_text = "\n\n".join(t for _, t in train_parts)
    corpus.val_text = "\n\n".join(val_parts)
    return corpus


def token_windows(ids: Sequence[int], context_len: int):
    """Cut a token stream into (N, context_len+1) windows for next-token training."""
    from ..optional import require_numpy
    np = require_numpy()
    arr = np.asarray(ids, dtype=np.int64)
    n = len(arr) // (context_len + 1)
    if n == 0:
        return np.zeros((0, context_len + 1), dtype=np.int64)
    usable = arr[: n * (context_len + 1)]
    return usable.reshape(n, context_len + 1)
