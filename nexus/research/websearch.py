"""The research fallback: when NEXUS does not know, it goes and reads, then remembers.

The order is fixed and stated in the answer:

1. The model's own knowledge is tried first (the caller does that).
2. Only if nothing is found, this module asks the free keyless providers for
   evidence. Text is copied from the source; nothing is generated here.
3. The answer is composed from that copied text with the URLs shown, so the user
   can check it.
4. The evidence is written into the knowledge store as a stored item carrying
   its source URL and licence, which is what the training corpus reads. Next
   time the same question is answered from the model's own knowledge, and the
   answer says so.
"""
from __future__ import annotations

import re
import sqlite3
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from typing import Dict, List, Optional

from .. import config, db
from . import providers
from .extract import sha256_text
from .providers import Evidence

MAX_CHARS_PER_SOURCE = 1200


def _clean(text: str) -> str:
    text = re.sub(r"\[\d+\]", " ", text)
    text = re.sub(r"\s+", " ", text).strip()
    return text


STOP = {"ما", "هو", "هي", "في", "من", "على", "عن", "إلى", "الى", "كيف", "لماذا", "ماذا",
        "هل", "مع", "أن", "ان", "و", "the", "a", "an", "of", "to", "in", "is", "what",
        "how", "why", "do", "does", "and", "for", "with"}


WORD = re.compile(r"[A-Za-z0-9+#_]+|[\u0621-\u064a]{3,}")


def _clean_words(text: str) -> List[str]:
    text = text.replace("\u0640", "")           # tatweel
    text = re.sub(r"[\u064b-\u0652]", "", text)  # Arabic diacritics
    return WORD.findall(text.lower())


def _terms(text: str) -> set:
    return {word for word in _clean_words(text) if len(word) > 2 and word not in STOP}


def relevance(question: str, evidence: Evidence) -> float:
    """How much of the question's real vocabulary appears in the source."""
    asked = _terms(question)
    if not asked:
        return 0.0
    body = _terms(f"{evidence.title} {evidence.text}")
    hits = asked & body
    return round(len(hits) / len(asked), 3)


def _first_sentences(text: str, limit: int = MAX_CHARS_PER_SOURCE) -> str:
    text = _clean(text)
    if len(text) <= limit:
        return text
    cut = text[:limit]
    end = max(cut.rfind(". "), cut.rfind("؟ "), cut.rfind("! "))
    if end > 200:
        return cut[:end + 1]
    space = cut.rfind(" ")          # never stop mid-word
    return cut[:space] + "…" if space > 200 else cut


def query_variants(question: str) -> List[str]:
    """An Arabic question often names the topic in English, and vice versa.

    Searching the raw question, the cleaned question, and the Latin tokens it
    contains covers both without translating anything.
    """
    variants = [question.strip()]
    cleaned = " ".join(word for word in _clean_words(question) if word not in STOP)
    if cleaned and cleaned != question.strip():
        variants.append(cleaned)
    latin = re.findall(r"[A-Za-z][A-Za-z+#.\-]{2,}", question)
    if latin:
        variants.append(" ".join(latin))
    seen, unique = set(), []
    for variant in variants:
        if variant and variant not in seen:
            seen.add(variant)
            unique.append(variant)
    return unique


def _race(conn: Optional[sqlite3.Connection], question: str, lang: str, limit: int) -> Dict:
    """Ask every live provider at once; the first usable answer wins, the rest are dropped.

    A provider that errors, returns nothing relevant, or is cooling down after
    repeated failures does not win and is recorded as not-ready.
    """
    settings = providers.settings_from_db(conn) if conn is not None else {}
    candidates = [providers.provider_by_key(key) for key in ("wikipedia", "stackexchange", "gemini")]
    tried: List[Dict] = []
    live = []
    for provider in candidates:
        if provider is None:
            continue
        if provider.needs_key and not provider.available(settings):
            tried.append({"provider": provider.key, "skipped": "no key in settings"})
            continue
        if providers.is_cooling_down(conn, provider.key):
            tried.append({"provider": provider.key, "skipped": "cooling down after failures"})
            continue
        provider._settings = settings
        live.append(provider)
    if not live:
        return {"evidence": [], "tried": tried, "winner": None}

    variants = query_variants(question)

    def ask(provider) -> List[Evidence]:
        gathered: List[Evidence] = []
        for variant in variants:
            gathered.extend(provider.search(variant, lang=lang, limit=limit))
            scored = [(relevance(question, item), item) for item in gathered]
            if any(score >= 0.25 for score, _ in scored):
                break
        return gathered

    winner = None
    winner_evidence: List[Evidence] = []
    pool = ThreadPoolExecutor(max_workers=len(live))
    futures = {pool.submit(ask, provider): provider for provider in live}
    pending = set(futures)
    try:
        while pending and winner is None:
            done, pending = wait(pending, return_when=FIRST_COMPLETED, timeout=20)
            for future in done:
                provider = futures[future]
                try:
                    found = future.result()
                except Exception as exc:
                    providers.note_result(conn, provider.key, ok=False, detail=str(exc))
                    tried.append({"provider": provider.key, "error": str(exc)[:160]})
                    continue
                scored = [(relevance(question, item), item) for item in found]
                kept = [item for score, item in scored if score >= 0.25]
                tried.append({"provider": provider.key, "results": len(found),
                              "kept": len(kept), "scores": [s for s, _ in scored]})
                if kept and winner is None:
                    winner, winner_evidence = provider, kept
                    providers.note_result(conn, provider.key, ok=True)
                elif winner is not None:
                    providers.note_result(conn, provider.key, ok=False,
                                          detail="lost the race")
            if not done and winner is None:
                break
    finally:
        for future in pending:
            future.cancel()
        pool.shutdown(wait=False)
    winner_evidence.sort(key=lambda item: relevance(question, item), reverse=True)
    deduped, seen_urls = [], set()
    for item in winner_evidence:
        if item.url in seen_urls:
            continue
        seen_urls.add(item.url)
        deduped.append(item)
    winner_evidence = deduped
    return {"evidence": winner_evidence[:limit], "tried": tried,
            "winner": winner.key if winner else None}


def collect(conn: Optional[sqlite3.Connection], question: str, lang: str = "ar",
            limit: int = 3) -> Dict:
    return _race(conn, question, lang, limit)


def compose(question: str, evidence: List[Evidence], lang: str = "ar") -> str:
    lines = ["لم يكن هذا في معرفتي، فبحثت في المصادر وقرأتها. هذا ما وجدته، "
             "منقول من المصدر لا مُخترع:"] if lang == "ar" else [
             "This was not in my knowledge, so I searched and read the sources. "
             "What follows is copied from them, not invented:"]
    for n, item in enumerate(evidence, start=1):
        lines.append("")
        lines.append(f"{n}. {item.title}")
        lines.append(_first_sentences(item.text))
    lines.append("")
    lines.append("المصادر:" if lang == "ar" else "Sources:")
    for n, item in enumerate(evidence, start=1):
        lines.append(f"[{n}] {item.title} — {item.url} ({item.provider}, {item.license})")
    return "\n".join(lines)


def store_evidence(conn: sqlite3.Connection, question: str, evidence: List[Evidence]) -> List[Dict]:
    """Write the evidence into the knowledge store so it can be trained on."""
    stored: List[Dict] = []
    for item in evidence:
        text = _clean(item.text)
        if len(text) < 80:
            continue
        title = f"{question.strip()[:80]} — {item.title}"[:200]
        item_id = db.add_knowledge(
            conn, title=title, content=text,
            sha256=sha256_text(f"{title}\n{text}"),
            kind="research-answer", url=item.url, source_name=item.provider,
            license=item.license, tier="stored", verified=True, lang="und",
            tags=["research", item.provider], summary=text[:300],
            fetched_at=db.now())
        if item_id:
            db.record_validation(conn, item_id=item_id, verdict="accepted",
                                 reason=f"نص منقول من {item.url} ({item.license}) بلا توليد",
                                 validator="research", from_tier="learned", to_tier="stored")
            stored.append({"id": item_id, "title": title, "url": item.url,
                           "provider": item.provider, "license": item.license})
    return stored


def research(conn: sqlite3.Connection, question: str, lang: str = "ar") -> Dict:
    collected = collect(conn, question, lang=lang)
    evidence: List[Evidence] = collected["evidence"]
    if not evidence:
        return {"found": False, "tried": collected["tried"], "sources": [],
                "winner": collected.get("winner")}
    answer = compose(question, evidence, lang=lang)
    stored = store_evidence(conn, question, evidence)
    sources = [{"n": n, "title": item.title, "url": item.url, "source": item.provider,
                "license": item.license, "tier": "stored", "kind": "research-answer"}
               for n, item in enumerate(evidence, start=1)]
    return {"found": True, "answer": answer, "sources": sources, "tried": collected["tried"],
            "winner": collected.get("winner"),
            "stored": stored,
            "training_rows_added": len(stored)}
