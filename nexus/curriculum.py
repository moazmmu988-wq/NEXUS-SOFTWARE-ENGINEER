"""The bundled teaching material: a versioned dictionary and corpus in the repo.

This replaces any external teacher. Everything the nucleus learns from ships
with the project, is human-readable, and carries its provenance:

    curriculum/dictionary.jsonl   term, definitions, example, exercise, level
    curriculum/corpus/*.md        lessons with a level and a topic
    curriculum/SOURCES.md         where it came from and under which licence

Installation copies the material into the knowledge store as the ``stored``
tier, because it is authored for this project under CC0-1.0 and is therefore
already validated. Nothing here is downloaded at run time.
"""
from __future__ import annotations

import json
import re
import sqlite3
from dataclasses import dataclass
from pathlib import Path
from typing import Dict, List, Optional

from . import config, db
from .knowledge_store import KnowledgeStore

LICENSE = "CC0-1.0"
SOURCE_NAME = "NEXUS curriculum"
FRONT = re.compile(r"^---\n(.*?)\n---\n", re.DOTALL)


DICTIONARIES = [
    ("01-python", "بايثون", "Python"),
    ("02-html", "أساسيات الويب HTML", "HTML"),
    ("03-css", "CSS والتخطيط", "CSS and layout"),
    ("04-javascript", "جافاسكربت", "JavaScript"),
    ("05-git", "Git وإدارة الإصدارات", "Git and version control"),
    ("06-sql", "SQL وقواعد البيانات", "SQL and databases"),
    ("07-linux", "لينكس و Termux", "Linux and Termux"),
    ("08-ai", "الذكاء الاصطناعي والتعلّم الآلي", "AI and machine learning"),
    ("09-security", "الأمن", "Security"),
    ("10-android", "أندرويد", "Android"),
    ("11-algorithms", "الخوارزميات", "Algorithms"),
    ("12-data-structures", "هياكل البيانات", "Data structures"),
    ("13-networking", "الشبكات", "Networking"),
    ("14-http-apis", "HTTP وواجهات البرمجة", "HTTP and APIs"),
    ("15-testing", "الاختبارات", "Testing"),
    ("16-deployment", "النشر والتغليف", "Deployment and packaging"),
    ("17-regex", "التعبيرات النمطية", "Regular expressions"),
    ("18-files-formats", "الملفات والصيغ والإعدادات", "Files, formats and configuration"),
    ("19-cli-tools", "سطر الأوامر وأدوات الصدفة", "Command line and shell tools"),
    ("20-general", "مفاهيم برمجية عامة", "General programming concepts"),
]
DICTIONARY_NAMES = {key: {"ar": ar, "en": en} for key, ar, en in DICTIONARIES}
THIN_THRESHOLD = 5


def default_root() -> Path:
    return Path(__file__).resolve().parent.parent / "curriculum"


@dataclass
class Lesson:
    title: str
    topic: str
    level: int
    body: str
    license: str
    source: str

    def as_text(self) -> str:
        return f"{self.title}\n\n{self.body}"


class Curriculum:
    def __init__(self, root: Optional[Path] = None):
        self.root = Path(root) if root else default_root()

    # -- reading ----------------------------------------------------------
    def dictionary_files(self) -> List[Path]:
        folder = self.root / "dictionaries"
        if folder.exists():
            files = sorted(folder.glob("*.jsonl"))
            if files:
                return files
        legacy = self.root / "dictionary.jsonl"
        return [legacy] if legacy.exists() else []

    def entries(self) -> List[Dict]:
        """Every entry from every dictionary file, tagged with its dictionary."""
        out: List[Dict] = []
        for path in self.dictionary_files():
            dictionary_id = path.stem
            for line in path.read_text(encoding="utf-8").splitlines():
                line = line.strip()
                if not line:
                    continue
                try:
                    entry = json.loads(line)
                except json.JSONDecodeError:
                    continue
                entry.setdefault("dictionary", dictionary_id)
                out.append(entry)
        return out

    def entries_by_dictionary(self) -> Dict[str, List[Dict]]:
        grouped: Dict[str, List[Dict]] = {}
        for entry in self.entries():
            grouped.setdefault(entry.get("dictionary", "legacy"), []).append(entry)
        return grouped

    def lessons(self) -> List[Lesson]:
        lessons: List[Lesson] = []
        folder = self.root / "corpus"
        if not folder.exists():
            return lessons
        for path in sorted(folder.glob("*.md")):
            raw = path.read_text(encoding="utf-8")
            meta: Dict[str, str] = {}
            body = raw
            match = FRONT.match(raw)
            if match:
                for line in match.group(1).splitlines():
                    if ":" in line:
                        key, _, value = line.partition(":")
                        meta[key.strip()] = value.strip()
                body = raw[match.end():]
            lessons.append(Lesson(
                title=meta.get("title") or path.stem,
                topic=meta.get("topic") or "python",
                level=int(meta.get("level") or 1),
                body=body.strip(),
                license=meta.get("license") or LICENSE,
                source=meta.get("source") or SOURCE_NAME,
            ))
        return lessons

    def size_bytes(self) -> int:
        return sum(p.stat().st_size for p in self.root.rglob("*") if p.is_file())

    def stats(self) -> Dict:
        entries = self.entries()
        lessons = self.lessons()
        grouped = self.entries_by_dictionary()
        dictionaries = []
        for key, ar, en in DICTIONARIES:
            items = grouped.get(key, [])
            levels = sorted({int(e.get("level", 1)) for e in items})
            dictionaries.append({
                "id": key, "name_ar": ar, "name_en": en, "entries": len(items),
                "levels": levels, "thin": len(items) < THIN_THRESHOLD,
            })
        for key, items in grouped.items():
            if key not in {d["id"] for d in dictionaries}:
                dictionaries.append({"id": key, "name_ar": key, "name_en": key,
                                     "entries": len(items),
                                     "levels": sorted({int(e.get("level", 1)) for e in items}),
                                     "thin": len(items) < THIN_THRESHOLD})
        levels: Dict[int, int] = {}
        for entry in entries:
            levels[int(entry.get("level", 1))] = levels.get(int(entry.get("level", 1)), 0) + 1
        for lesson in lessons:
            levels[lesson.level] = levels.get(lesson.level, 0) + 1
        return {
            "root": str(self.root),
            "bytes": self.size_bytes(),
            "dictionary_entries": len(entries),
            "dictionaries": dictionaries,
            "thin_dictionaries": [d["id"] for d in dictionaries if d["thin"]],
            "lessons": len(lessons),
            "topics": sorted({e.get("category", "") for e in entries} | {l.topic for l in lessons}),
            "levels": dict(sorted(levels.items())),
            "license": LICENSE,
        }

    # -- installation -----------------------------------------------------
    def install(self, conn: sqlite3.Connection, store: Optional[KnowledgeStore] = None,
                *, force: bool = False) -> Dict:
        store = store or KnowledgeStore(conn)
        installed_lessons = installed_entries = skipped = 0
        for lesson in self.lessons():
            kid = store.store_item(
                title=lesson.title, content=lesson.body, source_name=SOURCE_NAME,
                url=f"curriculum://corpus/{lesson.title}", license=lesson.license,
                kind="lesson", tags=[lesson.topic, f"level-{lesson.level}", "curriculum"],
                verified=True, lang="ar", difficulty=min(1.0, lesson.level / 4.0),
                tier="stored")
            installed_lessons += 1 if kid else 0
            skipped += 0 if kid else 1
        for entry in self.entries():
            term = (entry.get("term_en") or entry.get("term") or "").strip()
            if not term:
                continue
            body = (f"{entry.get('term_ar','')} / {term}\n\n"
                    f"تعريف قصير: {entry.get('definition_short','')}\n"
                    f"Short definition: {entry.get('definition_short_en','')}\n\n"
                    f"شرح: {entry.get('explanation_long','')}\n"
                    f"Explanation: {entry.get('explanation_long_en','')}\n\n"
                    f"ببساطة: {entry.get('explanation_simple','')}\n"
                    f"In plain words: {entry.get('explanation_simple_en','')}\n")
            if entry.get("when_to_use"):
                body += f"\nمتى تستخدمه: {entry['when_to_use']}\n"
            if entry.get("when_not_to_use"):
                body += f"متى لا تستخدمه: {entry['when_not_to_use']}\n"
            if entry.get("common_mistakes"):
                mistakes = entry["common_mistakes"]
                if isinstance(mistakes, (list, tuple)):
                    mistakes = "\n".join(f"- {m}" for m in mistakes)
                body += f"\nأخطاء شائعة:\n{mistakes}\n"
            if entry.get("example"):
                body += f"\nمثال:\n{entry['example']}\n"
            if entry.get("exercise"):
                body += f"\nتمرين: {entry['exercise']}\n"
            dictionary_id = entry.get("dictionary", "legacy")
            dictionary_name = DICTIONARY_NAMES.get(dictionary_id, {}).get("ar", dictionary_id)
            kid = store.store_item(
                title=f"مصطلح: {entry.get('term_ar','')} / {term}", content=body,
                source_name=SOURCE_NAME,
                url=f"curriculum://dictionary/{term}", license=LICENSE, kind="dictionary",
                tags=[entry.get("category", "general"), f"level-{entry.get('level', 1)}",
                      "curriculum", "term"],
                verified=True, lang="ar",
                difficulty=min(1.0, float(entry.get("level", 1)) / 4.0), tier="stored")
            installed_entries += 1 if kid else 0
            skipped += 0 if kid else 1
        db.set_setting(conn, "curriculum_installed_at", __import__("time").strftime("%Y-%m-%dT%H:%M:%S%z"))
        return {"lessons": installed_lessons, "dictionary": installed_entries,
                "skipped_existing": skipped, "bytes": self.size_bytes()}

    # -- study helpers ----------------------------------------------------
    def lessons_for(self, topic: str, level: Optional[int] = None) -> List[Lesson]:
        lessons = self.lessons()
        if topic:
            matched = [l for l in lessons if topic.lower() in (l.topic + " " + l.title).lower()]
            if matched:
                lessons = matched
        if level is not None:
            lessons = [l for l in lessons if l.level <= level]
        return sorted(lessons, key=lambda l: l.level)

    def entries_for(self, topic: str, level: Optional[int] = None) -> List[Dict]:
        entries = self.entries()
        if topic:
            matched = [e for e in entries
                       if topic.lower() in (str(e.get("dictionary", "")) + " " +
                                            str(e.get("category", "")) + " " +
                                            str(e.get("term_en", "")) + " " +
                                            str(e.get("term_ar", ""))).lower()]
            if matched:
                entries = matched
        if level is not None:
            entries = [e for e in entries if int(e.get("level", 1)) <= level]
        return sorted(entries, key=lambda e: int(e.get("level", 1)))

    def exercises(self, topic: str = "", limit: int = 5) -> List[Dict]:
        return [e for e in self.entries_for(topic) if e.get("exercise")][:limit]
