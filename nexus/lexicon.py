"""Importers for open word dictionaries (vocabulary), kept separate from the corpus.

Two kinds of material live in NEXUS, and they are never mixed up:

* The **authored corpus** (``curriculum/``) explains programming: concepts,
  examples, exercises. It is what answers a question about Python or Git.
* **Lexicon** imports give vocabulary and meanings: Open English WordNet, the
  Open Multilingual WordNet (Arabic), and optionally a Wiktionary extract.
  A dictionary gloss is not a programming explanation, and NEXUS never presents
  one as the other.

Every import lands in the ``learned`` tier with its licence and source recorded.
It becomes ``stored`` only after passing validation (``validate_lexicon``).

Nothing downloads automatically. The big dictionaries are behind one explicit
command, they stream (never loaded whole into memory), and the README states the
size before the user runs it.
"""
from __future__ import annotations

import gzip
import io
import json
import sqlite3
import time
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Iterable, Iterator, List, Optional

from . import config, db
from .knowledge_store import KnowledgeStore
from .logging_setup import get_logger

log = get_logger("lexicon")

SOURCES = {
    "wordnet-en": {
        "name": "Open English WordNet 2025",
        "license": "CC-BY-4.0",
        "url": "https://en-word.net/static/english-wordnet-2025.xml.gz",
        "size_note": "about 12 MB compressed, roughly 128k words / 185k senses",
    },
    "omw-ar": {
        "name": "Open Multilingual WordNet (Arabic)",
        "license": "per-wordnet (check OMW licence for Arabic)",
        "url": "https://github.com/globalwordnet/OMW",
        "size_note": "a few MB; the Arabic wordnet is smaller than the English one",
    },
    "wiktionary": {
        "name": "Wiktionary (Wiktextract extract)",
        "license": "CC-BY-SA-3.0",
        "url": "https://kaikki.org/dictionary/",
        "size_note": "the full English extract is about 2.9 GB compressed; import a trimmed file only",
    },
}

SEED_FILE = Path(__file__).resolve().parent.parent / "curriculum" / "lexicon-seed.jsonl"


@dataclass
class ImportResult:
    source: str
    imported: int = 0
    skipped: int = 0
    bytes_read: int = 0
    duration_s: float = 0.0
    limit: Optional[int] = None
    notes: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {"source": self.source, "imported": self.imported, "skipped": self.skipped,
                "bytes_read": self.bytes_read, "duration_s": round(self.duration_s, 1),
                "limit": self.limit, "notes": self.notes[:10]}


def _iter_lmf_items(stream: io.BufferedIOBase) -> Iterator[Dict]:
    """Stream WordNet-LMF into dictionary items with constant-ish memory.

    In LMF the lemmas live on ``LexicalEntry/Sense`` and point at a ``Synset``
    by id, so the two are joined here: a map of synset id to lemmas is built as
    entries stream past, and each ``Synset`` is emitted as soon as it appears.
    """
    lemmas_by_synset: Dict[str, List[str]] = {}
    pos_by_synset: Dict[str, str] = {}
    for _event, element in ET.iterparse(stream, events=("end",)):
        if element.tag == "LexicalEntry":
            lemma = ""
            pos = ""
            for child in element:
                if child.tag == "Lemma":
                    lemma = child.get("writtenForm", "").strip()
                    pos = child.get("partOfSpeech", "") or pos
                elif child.tag == "Sense":
                    synset_id = child.get("synset", "")
                    if synset_id and lemma:
                        lemmas_by_synset.setdefault(synset_id, []).append(lemma)
                        if pos:
                            pos_by_synset.setdefault(synset_id, pos)
            element.clear()
        elif element.tag == "Synset":
            synset_id = element.get("id", "")
            item = {
                "id": synset_id,
                "ili": element.get("ili", ""),
                "pos": element.get("partOfSpeech", "") or pos_by_synset.get(synset_id, ""),
                "definitions": [], "examples": [],
                "lemmas": lemmas_by_synset.pop(synset_id, []),
            }
            for child in element:
                if child.tag == "Definition":
                    text = (child.text or "").strip()
                    if text:
                        item["definitions"].append(text)
                elif child.tag == "Example":
                    text = (child.text or "").strip()
                    if text:
                        item["examples"].append(text)
            element.clear()
            if item["definitions"]:
                yield item


class LexiconImporter:
    def __init__(self, conn: sqlite3.Connection, store: Optional[KnowledgeStore] = None,
                 cfg: Optional[Dict] = None):
        self.conn = conn
        self.store = store or KnowledgeStore(conn)
        self.cfg = cfg or config.load_config()

    # -- helpers ----------------------------------------------------------
    @staticmethod
    def _open_maybe_gzip(path: Path) -> io.BufferedIOBase:
        raw = open(path, "rb")
        if path.suffix == ".gz":
            return gzip.GzipFile(fileobj=raw, mode="rb")
        return raw

    def _store(self, *, title: str, body: str, source: Dict, kind: str,
               tags: List[str], lang: str) -> Optional[int]:
        return self.store.store_item(
            title=title[:200], content=body, source_name=source["name"],
            url=source["url"], license=source["license"], kind=kind,
            tags=tags, verified=False, lang=lang, tier="learned")

    # -- seed (offline, tiny) --------------------------------------------
    def import_seed(self) -> ImportResult:
        result = ImportResult(source="seed")
        if not SEED_FILE.exists():
            result.notes.append(f"seed file missing: {SEED_FILE}")
            return result
        source = {"name": "NEXUS lexicon seed", "license": "CC0-1.0", "url": "curriculum://lexicon-seed"}
        with SEED_FILE.open("r", encoding="utf-8") as handle:
            for line in handle:
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    result.skipped += 1
                    continue
                body = (f"{entry.get('en','')} / {entry.get('ar','')}\n"
                        f"المعنى: {entry.get('gloss_ar','')}\n"
                        f"Meaning: {entry.get('gloss_en','')}\n")
                kid = self._store(title=f"كلمة: {entry.get('en','')}", body=body, source=source,
                                  kind="lexicon", tags=["lexicon", "seed", entry.get("pos", "noun")],
                                  lang="en")
                result.imported += 1 if kid else 0
                result.skipped += 0 if kid else 1
        return result

    # -- WordNet / OMW ----------------------------------------------------
    def import_lmf(self, path: Path, source_key: str, *, limit: Optional[int] = None,
                   lang: str = "en", write_files: bool = False, batch_size: int = 500) -> ImportResult:
        source = SOURCES[source_key]
        result = ImportResult(source=source["name"], limit=limit)
        started = time.time()
        path = Path(path)
        if not path.exists():
            result.notes.append(f"file not found: {path}")
            return result
        stream = self._open_maybe_gzip(path)
        batch: List[Dict] = []
        try:
            for synset in _iter_lmf_items(stream):
                if limit is not None and result.imported + len(batch) >= limit:
                    break
                lemma = synset["lemmas"][0] if synset["lemmas"] else synset["id"]
                title = f"كلمة: {lemma} ({synset['pos'] or 'unknown'})"
                body = (f"{' / '.join(synset['lemmas'][:6]) or synset['id']}\n"
                        f"pos: {synset['pos']}\n"
                        f"تعريف: {' | '.join(synset['definitions'][:3])}\n")
                if synset["examples"]:
                    body += f"أمثلة: {' | '.join(synset['examples'][:2])}\n"
                if write_files:
                    kid = self._store(title=title, body=body, source=source, kind="lexicon",
                                      tags=["lexicon", synset["pos"] or "unknown", source_key],
                                      lang=lang)
                    result.imported += 1 if kid else 0
                    result.skipped += 0 if kid else 1
                else:
                    batch.append({"title": title, "content": body, "kind": "lexicon",
                                  "source_name": source["name"], "license": source["license"],
                                  "url": source["url"], "tags": ["lexicon", synset["pos"] or "unknown",
                                                                 source_key],
                                  "lang": lang, "tier": "learned"})
                    if len(batch) >= batch_size:
                        inserted = self.store.store_bulk(batch)
                        result.imported += inserted
                        result.skipped += len(batch) - inserted
                        batch = []
                result.bytes_read = stream.tell() if hasattr(stream, "tell") else 0
            if batch:
                inserted = self.store.store_bulk(batch)
                result.imported += inserted
                result.skipped += len(batch) - inserted
        finally:
            stream.close()
        result.duration_s = time.time() - started
        return result

    def download(self, source_key: str, target: Path) -> Path:
        """Explicit, user-initiated download. Never called automatically."""
        source = SOURCES[source_key]
        target.parent.mkdir(parents=True, exist_ok=True)
        request = urllib.request.Request(source["url"], headers={
            "User-Agent": self.cfg["research"]["user_agent"]})
        with urllib.request.urlopen(request, timeout=60) as response, open(target, "wb") as out:
            while True:
                chunk = response.read(1 << 20)
                if not chunk:
                    break
                out.write(chunk)
        return target

    # -- Wiktextract (JSONL) ---------------------------------------------
    def import_wiktextract(self, path: Path, *, limit: int = 20000,
                           max_line_chars: int = 4000) -> ImportResult:
        source = SOURCES["wiktionary"]
        result = ImportResult(source=source["name"], limit=limit)
        started = time.time()
        path = Path(path)
        if not path.exists():
            result.notes.append(f"file not found: {path}")
            return result
        stream = self._open_maybe_gzip(path)
        try:
            for raw in stream:
                if result.imported >= limit:
                    break
                if len(raw) > max_line_chars:
                    result.skipped += 1
                    continue
                try:
                    entry = json.loads(raw.decode("utf-8", errors="replace"))
                except json.JSONDecodeError:
                    result.skipped += 1
                    continue
                word = entry.get("word", "")
                senses = entry.get("senses") or []
                if not word or not senses:
                    result.skipped += 1
                    continue
                glosses = [s.get("glosses", [""])[0] for s in senses if s.get("glosses")]
                if not glosses:
                    result.skipped += 1
                    continue
                body = f"{word} ({entry.get('pos', '')})\n" + "\n".join(f"- {g}" for g in glosses[:3])
                kid = self._store(title=f"كلمة: {word}", body=body, source=source, kind="lexicon",
                                  tags=["lexicon", entry.get("pos", "unknown"), "wiktionary"],
                                  lang=entry.get("lang_code", "en"))
                result.imported += 1 if kid else 0
                result.skipped += 0 if kid else 1
        finally:
            stream.close()
        result.duration_s = time.time() - started
        return result

    # -- validation -------------------------------------------------------
    def validate_lexicon(self, limit: int = 500, min_chars: int = 40) -> Dict:
        """Promote lexicon entries to ``stored`` when they meet the lexicon rules.

        Lexicon rules differ from corpus rules on purpose: a dictionary gloss is
        short, so the length floor is lower, but the licence and the source must
        still be recorded or the entry stays in ``learned``.
        """
        allowed = set(self.cfg["research"].get("allowed_licenses", []))
        rows = self.conn.execute(
            "SELECT * FROM knowledge_items WHERE kind='lexicon' AND tier='learned' LIMIT ?",
            (limit,)).fetchall()
        accepted = rejected = 0
        for row in rows:
            reason = ""
            if not (row["source_name"] or "").strip():
                reason = "no source recorded"
            elif (row["license"] or "") not in allowed:
                reason = f"licence '{row['license']}' not allowed"
            elif len((row["content"] or "").strip()) < min_chars:
                reason = "definition too short"
            if reason:
                db.record_validation(self.conn, item_id=row["id"], verdict="rejected",
                                     reason=reason, validator="lexicon",
                                     from_tier=row["tier"], to_tier=row["tier"])
                rejected += 1
                continue
            db.set_tier(self.conn, row["id"], "stored", verified=True)
            db.record_validation(self.conn, item_id=row["id"], verdict="accepted",
                                 reason="lexicon rules: source and licence recorded",
                                 validator="lexicon", from_tier="learned", to_tier="stored")
            accepted += 1
        return {"checked": len(rows), "accepted": accepted, "rejected": rejected}

    def stats(self) -> Dict:
        rows = self.conn.execute(
            """SELECT source_name, tier, COUNT(*) c FROM knowledge_items
               WHERE kind='lexicon' GROUP BY source_name, tier""").fetchall()
        out: Dict[str, Dict[str, int]] = {}
        for row in rows:
            out.setdefault(row["source_name"] or "unknown", {})[row["tier"]] = row["c"]
        return {"by_source": out,
                "total": sum(sum(v.values()) for v in out.values()),
                "sources": SOURCES}
