"""Research engine: read licensed official documentation and store what it learned.

Flow for one query:

1. For every enabled source, fetch its entry page and collect links.
2. Score links against the query terms and fetch the best few, one host at a
   time, respecting robots.txt and a minimum delay between requests.
3. Extract readable text, skip exact and near duplicates, and store each page
   as a knowledge item with its URL, title, licence and fetch time.
4. Content whose licence is not allowed for training is stored as unverified
   material: it can be read and cited, it never enters the training corpus.
"""
from __future__ import annotations

import re
import sqlite3
import time
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Sequence

from .. import config, db
from ..knowledge_store import KnowledgeStore
from ..logging_setup import get_logger
from .extract import (absolute_links, detect_lang, keyword_score, parse_html,
                      sha256_text, simhash64)
from .fetcher import Fetcher
from .sources import allowed_for_training, seed_sources

log = get_logger("research")

STOPWORDS = {"the", "and", "for", "with", "from", "into", "this", "that", "what",
             "how", "why", "في", "من", "على", "عن", "الى", "إلى", "مع", "هو", "هي"}


@dataclass
class ResearchResult:
    query: str
    stored: int = 0
    duplicates: int = 0
    skipped_license: int = 0
    errors: List[str] = field(default_factory=list)
    pages: List[Dict] = field(default_factory=list)
    duration_s: float = 0.0

    def to_dict(self) -> Dict:
        return {
            "query": self.query, "stored": self.stored, "duplicates": self.duplicates,
            "skipped_license": self.skipped_license, "errors": self.errors[:20],
            "pages": self.pages[:20], "duration_s": round(self.duration_s, 1),
        }


def query_terms(query: str) -> List[str]:
    words = [w for w in re.findall(r"[\w\u0600-\u06ff]+", query.lower())
             if len(w) > 2 and w not in STOPWORDS]
    return words[:8]


class ResearchEngine:
    def __init__(self, conn: sqlite3.Connection, cfg: Optional[Dict] = None,
                 fetcher: Optional[Fetcher] = None, store: Optional[KnowledgeStore] = None):
        self.conn = conn
        self.cfg = cfg or config.load_config()
        r = self.cfg["research"]
        self.settings = r
        self.fetcher = fetcher or Fetcher(
            user_agent=str(r["user_agent"]), timeout=float(r["timeout_seconds"]),
            max_bytes=int(r["max_bytes"]), min_delay=float(r["min_delay_seconds"]),
            respect_robots=bool(r["respect_robots"]))
        self.store = store or KnowledgeStore(conn)
        seed_sources(self.conn)

    # -- main entry -------------------------------------------------------
    def research(self, query: str, max_pages: Optional[int] = None) -> ResearchResult:
        started = time.time()
        result = ResearchResult(query=query)
        if not self.settings.get("enabled", True):
            result.errors.append("research is disabled in config (research.enabled=false)")
            return result
        if config.get("app", "offline", False):
            result.errors.append("offline mode is on (app.offline=true); no network access")
            return result

        terms = query_terms(query)
        budget = int(max_pages or self.settings["max_pages_per_cycle"])
        allowed_licenses = set(self.settings.get("allowed_licenses", []))
        sources = [s for s in db.list_sources(self.conn) if s["enabled"]]

        for source in sources:
            if budget <= 0:
                break
            entry = self._entry_for(source)
            if not entry:
                continue
            fetched = self.fetcher.get(entry)
            if not fetched.ok:
                result.errors.append(f"{source['name']}: entry fetch failed ({fetched.error or fetched.status})")
                db.record_fetch(self.conn, source_id=source["id"], url=entry,
                                status=fetched.status, size=len(fetched.body), sha256="",
                                error=fetched.error, changed=False)
                continue
            parsed = parse_html(fetched.text())
            candidates = [u for u in absolute_links(parsed["links"], entry)
                          if u.startswith(source["base_url"].rstrip("/")) or
                          source["base_url"].rstrip("/") in u]
            scored = sorted(candidates, key=lambda u: keyword_score(u, "", terms), reverse=True)
            picked = [u for u in scored if keyword_score(u, "", terms) > 0][: min(3, budget)]
            if not picked and candidates:
                picked = candidates[: min(2, budget)]
            if not picked:
                # an entry page with no usable links is still a document worth reading
                picked = [entry]
            for url in picked:
                if budget <= 0:
                    break
                budget -= 1
                self._ingest_page(source, url, allowed_licenses, result)
        result.duration_s = time.time() - started
        return result

    def _entry_for(self, source: sqlite3.Row) -> str:
        from .sources import DEFAULT_SOURCES
        for seed in DEFAULT_SOURCES:
            if seed["name"] == source["name"]:
                return seed["entry"]
        return source["base_url"]

    def _ingest_page(self, source: sqlite3.Row, url: str, allowed_licenses: set,
                     result: ResearchResult) -> None:
        previous = db.last_fetch(self.conn, url)
        etag = previous["etag"] if previous else ""
        last_modified = previous["last_modified"] if previous else ""
        fetched = self.fetcher.get(url, etag=etag, last_modified=last_modified)
        if fetched.status == 304:
            result.pages.append({"url": url, "status": "not modified"})
            db.record_fetch(self.conn, source_id=source["id"], url=url, status=304, size=0,
                            sha256="", etag=etag, last_modified=last_modified, changed=False)
            return
        if not fetched.ok:
            result.errors.append(f"{url}: {fetched.error or fetched.status}")
            db.record_fetch(self.conn, source_id=source["id"], url=url, status=fetched.status,
                            size=0, sha256="", error=fetched.error, changed=False)
            return
        text_html = fetched.text()
        parsed = parse_html(text_html)
        text = parsed["text"]
        if len(text) < 200:
            result.errors.append(f"{url}: too little text ({len(text)} chars)")
            db.record_fetch(self.conn, source_id=source["id"], url=url, status=fetched.status,
                            size=len(fetched.body), sha256=sha256_text(text), changed=True)
            return
        digest = sha256_text(text)
        if previous and previous["sha256"] == digest and previous["status"] == 200:
            result.duplicates += 1
            db.record_fetch(self.conn, source_id=source["id"], url=url, status=fetched.status,
                            size=len(fetched.body), sha256=digest, etag=fetched.etag,
                            last_modified=fetched.last_modified, changed=False)
            return

        trainable = allowed_for_training(source["name"]) and source["license"] in allowed_licenses
        title = parsed["title"] or url.rsplit("/", 1)[-1]
        kid = self.store.store_item(
            title=title[:200], content=text, source_name=source["name"], url=url,
            license=source["license"], fetched_at=time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            kind=source["kind"], tags=query_terms(title) or [source["kind"]],
            verified=False, lang=detect_lang(text), simhash=simhash64(text), tier="learned")
        if kid is None:
            result.duplicates += 1
        else:
            result.stored += 1
            if not trainable:
                result.skipped_license += 1
        result.pages.append({"url": url, "title": title[:120], "chars": len(text),
                             "license": source["license"], "trainable": trainable})
        db.record_fetch(self.conn, source_id=source["id"], url=url, status=fetched.status,
                        size=len(fetched.body), sha256=digest, etag=fetched.etag,
                        last_modified=fetched.last_modified, changed=True)

    # -- source management ------------------------------------------------
    def add_source(self, name: str, base_url: str, license: str, kind: str = "docs") -> int:
        return db.upsert_source(self.conn, name=name, base_url=base_url, license=license, kind=kind)

    def set_enabled(self, name: str, enabled: bool) -> bool:
        return db.set_source_enabled(self.conn, name, enabled)

    def remove_source(self, name: str) -> bool:
        return db.delete_source(self.conn, name)

    def list_sources(self) -> List[Dict]:
        return [dict(row) for row in db.list_sources(self.conn)]
