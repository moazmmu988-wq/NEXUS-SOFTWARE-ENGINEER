"""The on-disk knowledge store and the inbox drop folder.

Knowledge lives as plain Markdown files with a small front-matter header, so it
can be read, grepped, copied and edited from Termux without any tool:

    ~/.nexus/knowledge/<source-slug>/<sha8>-<slug>.md

The SQLite database is an *index* over those files, not a replacement for them.
If the index is lost, ``rebuild_index`` recreates it from the files.

The inbox is where the user drops his own material:

    ~/.nexus/inbox/           files he copies in from Termux
    ~/.nexus/processed/       files already ingested, kept for reference
    ~/.nexus/reports/         ingestion and learning reports (JSON + Markdown)

Ingesting a file stores its text and records where it came from. It does not
train anything: weights only change when the training engine runs, and the
README says so in as many words.
"""
from __future__ import annotations

import json
import re
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Tuple

from . import config, db
from .logging_setup import get_logger
from .research.extract import detect_lang, parse_html, sha256_text, simhash64
from .training.corpus import clean_text, estimate_difficulty

log = get_logger("knowledge")

TEXT_SUFFIXES = {".md", ".markdown", ".txt", ".py", ".js", ".ts", ".json", ".html",
                 ".htm", ".css", ".sql", ".sh", ".yaml", ".yml", ".csv", ".java",
                 ".kt", ".c", ".cpp", ".h", ".rs", ".go", ".rb", ".php"}
MAX_FILE_BYTES = 2_000_000
FRONT_MATTER = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)


@dataclass
class IngestResult:
    accepted: List[Dict] = field(default_factory=list)
    rejected: List[Dict] = field(default_factory=list)
    duplicates: List[Dict] = field(default_factory=list)
    report_path: str = ""

    def summary(self) -> Dict:
        return {"accepted": len(self.accepted), "rejected": len(self.rejected),
                "duplicates": len(self.duplicates), "report": self.report_path}


def slugify(text: str, max_len: int = 48) -> str:
    slug = re.sub(r"[^\w\u0600-\u06ff-]+", "-", text.strip().lower()).strip("-")
    return (slug or "item")[:max_len]


class KnowledgeStore:
    def __init__(self, conn: sqlite3.Connection, root: Optional[Path] = None):
        self.conn = conn
        self.root = Path(root) if root else config.data_dir()
        self.knowledge_dir = self.root / "knowledge"
        self.inbox_dir = self.root / "inbox"
        self.processed_dir = self.root / "processed"
        self.reports_dir = self.root / "reports"
        for d in (self.knowledge_dir, self.inbox_dir, self.processed_dir, self.reports_dir):
            d.mkdir(parents=True, exist_ok=True)

    # -- writing ----------------------------------------------------------
    def write_item(self, *, title: str, content: str, source_name: str, url: str = "",
                   license: str = "", fetched_at: str = "", kind: str = "doc",
                   tags: Tuple[str, ...] | List[str] = (), verified: bool = False,
                   lang: str = "und", difficulty: Optional[float] = None,
                   tier: str = "learned", parent_id: Optional[int] = None) -> Path:
        digest = sha256_text(f"{title}\n{content}")
        source_slug = slugify(source_name or "manual")
        folder = self.knowledge_dir / source_slug
        folder.mkdir(parents=True, exist_ok=True)
        path = folder / f"{digest[:8]}-{slugify(title)}.md"
        diff = difficulty if difficulty is not None else estimate_difficulty(content)
        front = {
            "title": title,
            "source": source_name,
            "url": url,
            "license": license,
            "fetched_at": fetched_at or time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "sha256": digest,
            "verified": bool(verified),
            "tier": tier,
            "parent_id": parent_id,
            "kind": kind,
            "lang": lang,
            "difficulty": round(float(diff), 4),
            "tags": list(tags),
        }
        lines = ["---"]
        for key, value in front.items():
            lines.append(f"{key}: {json.dumps(value, ensure_ascii=False)}")
        lines.append("---")
        lines.append("")
        lines.append(content)
        path.write_text("\n".join(lines) + "\n", encoding="utf-8")
        return path

    def store_item(self, *, title: str, content: str, source_name: str, url: str = "",
                   license: str = "", fetched_at: str = "", kind: str = "doc",
                   tags: Tuple[str, ...] | List[str] = (), verified: bool = False,
                   lang: str = "und", difficulty: Optional[float] = None,
                   simhash: Optional[int] = None, tier: str = "learned",
                   parent_id: Optional[int] = None) -> Optional[int]:
        """Write the file and index it. Returns the knowledge id or None on duplicate."""
        content = clean_text(content)
        if not content:
            return None
        digest = sha256_text(f"{title}\n{content}")
        existing = db.find_by_sha(self.conn, digest)
        if existing is not None:
            return None
        sim = simhash if simhash is not None else simhash64(content)
        near = db.near_duplicate(self.conn, sim, max_distance=2)
        if near is not None:
            return None
        path = self.write_item(title=title, content=content, source_name=source_name, url=url,
                               license=license, fetched_at=fetched_at, kind=kind, tags=tags,
                               verified=verified, lang=lang or detect_lang(content),
                               difficulty=difficulty, tier=tier, parent_id=parent_id)
        return db.add_knowledge(
            self.conn, title=title, content=content, sha256=digest, simhash=sim, kind=kind,
            url=url, source_name=source_name, license=license, fetched_at=fetched_at,
            lang=lang or detect_lang(content), difficulty=difficulty if difficulty is not None
            else estimate_difficulty(content), verified=verified, tags=tags, file_path=str(path),
            tier=tier, parent_id=parent_id)

    def store_bulk(self, rows: List[Dict]) -> int:
        """Insert many items in one transaction, for large dictionary imports.

        Used only for lexicon bulk loads: exact-duplicate dedupe by sha256, no
        per-item Markdown file (185k files would be worse than useless on a
        phone) and no near-duplicate scan, which would make the import quadratic.
        """
        if not rows:
            return 0
        payload = []
        for row in rows:
            content = clean_text(row["content"])
            if not content:
                continue
            digest = sha256_text(f"{row['title']}\n{content}")
            payload.append((row.get("kind", "lexicon"), row["title"][:200], content,
                            row.get("source_name", ""), row.get("license", ""),
                            row.get("url", ""), ",".join(row.get("tags", [])),
                            row.get("lang", "und"), float(row.get("difficulty", 0.5)),
                            row.get("tier", "learned"), digest, row.get("fetched_at", "")))
        if not payload:
            return 0
        before = self.conn.execute("SELECT COUNT(*) FROM knowledge_items").fetchone()[0]
        self.conn.executemany(
            """INSERT OR IGNORE INTO knowledge_items
               (kind,title,content,source_name,license,url,tags,lang,difficulty,tier,
                sha256,verified,fetched_at,created_at)
               VALUES (?,?,?,?,?,?,?,?,?,?,?,0,?,?)""",
            [row + (time.strftime("%Y-%m-%dT%H:%M:%S%z"),) for row in payload])
        self.conn.commit()
        after = self.conn.execute("SELECT COUNT(*) FROM knowledge_items").fetchone()[0]
        return after - before

    # -- reading ----------------------------------------------------------
    @staticmethod
    def read_item_file(path: Path) -> Dict:
        raw = Path(path).read_text(encoding="utf-8", errors="replace")
        meta: Dict = {}
        body = raw
        match = FRONT_MATTER.match(raw)
        if match:
            for line in match.group(1).splitlines():
                if ":" not in line:
                    continue
                key, _, value = line.partition(":")
                value = value.strip()
                try:
                    meta[key.strip()] = json.loads(value)
                except json.JSONDecodeError:
                    meta[key.strip()] = value
            body = raw[match.end():]
        return {"meta": meta, "body": body.strip()}

    def provenance(self, knowledge_id: int) -> Optional[Dict]:
        row = self.conn.execute("SELECT * FROM knowledge_items WHERE id=?", (knowledge_id,)).fetchone()
        if row is None:
            return None
        return {
            "id": row["id"], "title": row["title"], "source": row["source_name"],
            "url": row["url"], "license": row["license"], "fetched_at": row["fetched_at"],
            "file": row["file_path"], "verified": bool(row["verified"]),
            "sha256": row["sha256"], "tags": [t for t in (row["tags"] or "").split(",") if t],
        }

    def files_on_disk(self) -> List[Path]:
        return sorted(self.knowledge_dir.rglob("*.md"))

    def rebuild_index(self) -> Dict[str, int]:
        """Recreate the SQLite index from the Markdown files on disk."""
        added, skipped = 0, 0
        for path in self.files_on_disk():
            item = self.read_item_file(path)
            meta, body = item["meta"], item["body"]
            if not body:
                skipped += 1
                continue
            digest = meta.get("sha256") or sha256_text(f"{meta.get('title','')}\n{body}")
            if db.find_by_sha(self.conn, digest) is not None:
                skipped += 1
                continue
            db.add_knowledge(
                self.conn, title=str(meta.get("title") or path.stem), content=body,
                sha256=digest, simhash=simhash64(body), kind=str(meta.get("kind") or "doc"),
                url=str(meta.get("url") or ""), source_name=str(meta.get("source") or "disk"),
                license=str(meta.get("license") or ""), fetched_at=str(meta.get("fetched_at") or ""),
                lang=str(meta.get("lang") or detect_lang(body)),
                difficulty=float(meta.get("difficulty") or estimate_difficulty(body)),
                verified=bool(meta.get("verified")), tags=meta.get("tags") or [],
                file_path=str(path), tier=str(meta.get("tier") or "learned"),
                parent_id=meta.get("parent_id"))
            added += 1
        return {"added": added, "skipped": skipped}

    # -- inbox ------------------------------------------------------------
    def inbox_files(self) -> List[Path]:
        return sorted(p for p in self.inbox_dir.iterdir() if p.is_file()) if self.inbox_dir.exists() else []

    def ingest_inbox(self, *, default_license: str = "user-supplied",
                     archive: bool = True) -> IngestResult:
        """Read every file in the inbox, store what is allowed, report what was not."""
        result = IngestResult()
        allowed = set(config.get("research", "allowed_licenses", [])) | {"user-supplied"}
        for path in self.inbox_files():
            try:
                size = path.stat().st_size
            except OSError as exc:
                result.rejected.append({"file": path.name, "reason": f"unreadable: {exc}"})
                continue
            if path.suffix.lower() not in TEXT_SUFFIXES:
                result.rejected.append({"file": path.name,
                                        "reason": f"unsupported extension {path.suffix or '(none)'}"})
                continue
            if size == 0:
                result.rejected.append({"file": path.name, "reason": "empty file"})
                continue
            if size > MAX_FILE_BYTES:
                result.rejected.append({"file": path.name,
                                        "reason": f"too large ({size} bytes > {MAX_FILE_BYTES})"})
                continue
            raw = path.read_text(encoding="utf-8", errors="replace")
            item = self.read_item_file(path) if raw.lstrip().startswith("---") else {"meta": {}, "body": raw}
            meta, body = item["meta"], item["body"]
            if not body.strip():
                result.rejected.append({"file": path.name, "reason": "no text content"})
                continue
            if path.suffix.lower() in {".html", ".htm"}:
                body = parse_html(body)["text"]
            license_name = str(meta.get("license") or default_license)
            if license_name not in allowed:
                result.rejected.append({
                    "file": path.name,
                    "reason": f"licence '{license_name}' is not in research.allowed_licenses"})
                continue
            title = str(meta.get("title") or path.stem.replace("_", " ").replace("-", " ").title())
            tags = meta.get("tags") or ["inbox", path.suffix.lstrip(".")]
            kid = self.store_item(
                title=title, content=body, source_name=str(meta.get("source") or "inbox:user"),
                url=str(meta.get("url") or f"file://{path}"), license=license_name,
                fetched_at=str(meta.get("fetched_at") or time.strftime("%Y-%m-%dT%H:%M:%S%z")),
                kind=str(meta.get("kind") or "user-file"),
                tags=[str(t) for t in tags], verified=False, tier="learned",
                lang=str(meta.get("lang") or detect_lang(body)))
            if kid is None:
                result.duplicates.append({"file": path.name, "reason": "duplicate or near-duplicate content"})
            else:
                prov = self.provenance(kid) or {}
                result.accepted.append({"file": path.name, "id": kid,
                                        "knowledge_file": prov.get("file", ""),
                                        "license": license_name, "chars": len(body)})
            if archive:
                try:
                    path.rename(self.processed_dir / path.name)
                except OSError:
                    pass
        result.report_path = self._write_ingest_report(result)
        return result

    def _write_ingest_report(self, result: IngestResult) -> str:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        path = self.reports_dir / f"ingest-{stamp}.json"
        path.write_text(json.dumps({
            "at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "accepted": result.accepted, "rejected": result.rejected,
            "duplicates": result.duplicates,
        }, ensure_ascii=False, indent=2), encoding="utf-8")
        return str(path)

    # -- attribution ------------------------------------------------------
    def where_from(self, query: str, limit: int = 5, tier: Optional[str] = None) -> List[Dict]:
        """Answer 'where did this come from' with the file, url, licence and tier."""
        rows = db.search_knowledge(self.conn, query, limit=limit, verified_only=False, tier=tier)
        out = []
        for row in rows:
            out.append({
                "id": row["id"], "title": row["title"], "file": row["file_path"],
                "source": row["source_name"], "url": row["url"],
                "license": row["license"], "fetched_at": row["fetched_at"],
                "verified": bool(row["verified"]), "tier": row["tier"],
                "parent_id": row["parent_id"],
                "excerpt": (row["content"] or "")[:280],
            })
        return out
