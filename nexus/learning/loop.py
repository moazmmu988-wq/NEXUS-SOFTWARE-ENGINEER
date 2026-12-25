"""Self-directed learning: find weak areas, study licensed sources, verify, report.

One cycle does exactly this and nothing more:

1. Measure weakness - per topic: how little verified knowledge exists, and how
   badly the active nucleus predicts text about it.
2. Study the weakest topics from the licensed source registry.
3. Pull concepts and code examples out of what was fetched.
4. Test the code examples in the lab sandbox before accepting them.
5. Ask the teacher for an explanation when it is available, and mark that text
   unverified unless a licensed source corroborates it.
6. Write a report: what was learned, what failed and why, what needs review.

A cycle never trains the model. Training is a separate engine that reads the
knowledge base afterwards; the report says so.
"""
from __future__ import annotations

import json
import re
import sqlite3
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from .. import config, db
from ..knowledge_store import KnowledgeStore
from ..lab.runner import LabRunner
from ..logging_setup import get_logger
from ..research.engine import ResearchEngine, query_terms
from ..teacher import Teacher, TeacherUnavailable
from ..training.corpus import clean_text, estimate_difficulty
from ..research.extract import detect_lang, sha256_text, simhash64

log = get_logger("learning")

PYTHON_BLOCK = re.compile(r"```(?:python|py)?\n(.*?)```", re.DOTALL)
UNSAFE_CODE = re.compile(
    r"(os\.system|subprocess|socket|requests\.|urllib|shutil\.rmtree|open\(['\"]/|"
    r"eval\(|exec\(|__import__|ctypes|while\s+True|input\()")
MAX_EXAMPLE_CHARS = 1200


@dataclass
class CycleResult:
    cycle_id: int
    goal: str
    weak_areas: List[Dict] = field(default_factory=list)
    learned: int = 0
    failed: int = 0
    needs_review: List[str] = field(default_factory=list)
    report_path: str = ""
    notes: List[str] = field(default_factory=list)
    training_happened: bool = False

    def to_dict(self) -> Dict:
        return {
            "cycle_id": self.cycle_id, "goal": self.goal, "weak_areas": self.weak_areas,
            "learned": self.learned, "failed": self.failed,
            "needs_review": self.needs_review, "report_path": self.report_path,
            "notes": self.notes, "training_happened": self.training_happened,
        }


class LearningLoop:
    def __init__(self, conn: sqlite3.Connection, cfg: Optional[Dict] = None,
                 research: Optional[ResearchEngine] = None,
                 teacher: Optional[Teacher] = None,
                 store: Optional[KnowledgeStore] = None,
                 lab: Optional[LabRunner] = None):
        self.conn = conn
        self.cfg = cfg or config.load_config()
        self.lcfg = self.cfg["learning"]
        self.store = store or KnowledgeStore(conn)
        self.research = research or ResearchEngine(conn, self.cfg, store=self.store)
        self.teacher = teacher or Teacher(self.cfg)
        self.lab = lab or LabRunner(conn, self.cfg)
        self.reports_dir = config.data_dir() / "reports"
        self.reports_dir.mkdir(parents=True, exist_ok=True)

    # -- weakness detection ----------------------------------------------
    def topic_coverage(self) -> List[Dict]:
        rows = self.conn.execute(
            """SELECT tags, COUNT(*) c, SUM(verified) v FROM knowledge_items
               GROUP BY tags""").fetchall()
        coverage: Dict[str, Dict[str, int]] = {}
        for row in rows:
            for tag in (row["tags"] or "").split(","):
                tag = tag.strip()
                if not tag:
                    continue
                entry = coverage.setdefault(tag, {"tag": tag, "items": 0, "verified": 0})
                entry["items"] += row["c"]
                entry["verified"] += row["v"] or 0
        return sorted(coverage.values(), key=lambda e: (e["verified"], e["items"]))

    def _model_loss_by_tag(self, tag: str, tokenizer, model, max_items: int = 3) -> Optional[float]:
        rows = self.conn.execute(
            """SELECT content FROM knowledge_items
               WHERE verified=1 AND tags LIKE ? ORDER BY id DESC LIMIT ?""",
            (f"%{tag}%", max_items)).fetchall()
        if not rows:
            return None
        losses = []
        ctx = model.cfg.context_len
        for row in rows:
            ids = tokenizer.encode(row["content"][:2000], add_bos=True)
            if len(ids) < ctx + 2:
                continue
            window = ids[: ctx + 1]
            import numpy as np
            arr = np.asarray([window], dtype=np.int64)
            loss, _, _ = model.forward(arr[:, :-1], arr[:, 1:], training=False)
            losses.append(float(loss))
        return sum(losses) / len(losses) if losses else None

    def detect_weak_areas(self, limit: int = 3) -> List[Dict]:
        coverage = self.topic_coverage()
        model = tokenizer = None
        active = db.active_version(self.conn)
        if active is not None:
            try:
                from ..model.transformer import Transformer
                from ..tokenizer import Tokenizer
                model = Transformer.load(active["path"])
                tok_path = config.data_dir() / "tokenizer.json"
                tokenizer = Tokenizer.load(tok_path) if tok_path.exists() else None
                if tokenizer is None:
                    model = None
            except (OSError, ValueError, KeyError) as exc:
                log.warning("could not load active nucleus for weakness scoring: %s", exc)
                model = tokenizer = None

        areas: List[Dict] = []
        for entry in coverage:
            loss = self._model_loss_by_tag(entry["tag"], tokenizer, model) if model else None
            scarcity = 1.0 / (1.0 + entry["verified"])
            normalized_loss = min(1.0, (loss or 0.0) / 8.0)
            score = round(0.6 * scarcity + 0.4 * normalized_loss, 4)
            areas.append({**entry, "model_loss": None if loss is None else round(loss, 4),
                          "weakness": score})
        areas.sort(key=lambda e: e["weakness"], reverse=True)
        if not areas:
            areas = [{"tag": "python", "items": 0, "verified": 0, "model_loss": None,
                      "weakness": 1.0}]
        return areas[:limit]

    # -- cycle ------------------------------------------------------------
    def run(self, trigger: str = "manual") -> CycleResult:
        areas = self.detect_weak_areas()
        goal = "تقوية المجالات الأضعف: " + "، ".join(a["tag"] for a in areas)
        cycle_id = db.start_cycle(self.conn, trigger, goal, [a["tag"] for a in areas])
        result = CycleResult(cycle_id=cycle_id, goal=goal, weak_areas=areas)
        details: List[Dict] = []

        for area in areas:
            tag = area["tag"]
            research_result = self.research.research(tag, max_pages=int(self.cfg["research"]["max_pages_per_cycle"]))
            result.notes.append(f"research[{tag}]: stored={research_result.stored} "
                                f"dupes={research_result.duplicates} errors={len(research_result.errors)}")
            fresh = self.conn.execute(
                """SELECT * FROM knowledge_items WHERE tags LIKE ? AND verified=1
                   ORDER BY id DESC LIMIT ?""", (f"%{tag}%", 6)).fetchall()
            for item in fresh:
                concepts = self._extract_concepts(item["content"])
                if not concepts:
                    result.failed += 1
                    details.append({"area": tag, "title": item["title"], "outcome": "no concepts"})
                    continue
                for concept in concepts[:3]:
                    outcome = self._study_concept(concept, tag, item)
                    if outcome["accepted"]:
                        result.learned += 1
                    else:
                        result.failed += 1
                        if outcome.get("needs_review"):
                            result.needs_review.append(outcome["reason"])
                    details.append({"area": tag, **outcome})
            if self.teacher.available():
                try:
                    explanation = self.teacher.explain(tag)
                    corroborated = bool(fresh)
                    self.store.store_item(
                        title=f"شرح المعلّم: {tag}", content=explanation,
                        source_name="local-teacher", url=f"teacher://{tag}",
                        license="teacher-generated",
                        kind="explanation", tags=[tag, "teacher"],
                        verified=corroborated)
                    if not corroborated:
                        result.needs_review.append(f"teacher explanation for {tag} is unverified")
                except (TeacherUnavailable, ValueError) as exc:
                    result.notes.append(f"teacher[{tag}]: {exc}")

        result.report_path = self._write_report(result, details)
        db.finish_cycle(self.conn, cycle_id, learned=result.learned, failed=result.failed,
                        needs_review=result.needs_review, report_path=result.report_path)
        db.set_setting(self.conn, "last_learning_at", time.strftime("%Y-%m-%dT%H:%M:%S%z"))
        return result

    # -- helpers ----------------------------------------------------------
    def _extract_concepts(self, text: str) -> List[Dict]:
        concepts: List[Dict] = []
        blocks = PYTHON_BLOCK.findall(text)
        if not blocks:
            blocks = [b for b in re.findall(r"(?m)^(?:>>> |\.\.\. )(.*)$", text)][:3]
        for block in blocks[:3]:
            code = clean_text(block)
            if not code or len(code) > MAX_EXAMPLE_CHARS:
                continue
            concepts.append({"kind": "example", "code": code})
        paragraphs = [p.strip() for p in re.split(r"\n\s*\n", text) if len(p.strip()) > 120]
        for para in paragraphs[:2]:
            concepts.append({"kind": "explanation", "text": para[:1500]})
        return concepts

    def _study_concept(self, concept: Dict, tag: str, item: sqlite3.Row) -> Dict:
        if concept["kind"] == "example":
            code = concept["code"]
            if UNSAFE_CODE.search(code):
                return {"accepted": False, "reason": f"example for {tag} uses unsafe calls",
                        "needs_review": True, "title": item["title"]}
            if not self.lcfg.get("verify_examples", True):
                return {"accepted": False, "reason": "example verification disabled",
                        "title": item["title"]}
            run = self.lab.verify_python(code, timeout=int(self.lcfg["example_timeout_seconds"]))
            if not run.ok:
                return {"accepted": False,
                        "reason": f"example for {tag} failed in the lab: {run.stderr.strip()[:160]}",
                        "needs_review": True, "title": item["title"]}
            title = f"مثال مُختبَر: {tag}"
            content = f"# مثال تم تشغيله بنجاح\n\n```python\n{code}\n```\n\nالمخرجات:\n{run.stdout.strip()[:500]}"
            kid = self.store.store_item(
                title=title, content=content, source_name=item["source_name"] or "verified-example",
                url=item["url"], license=item["license"], kind="verified-example",
                tags=[tag, "example"], verified=True, lang="und",
                difficulty=estimate_difficulty(code))
            return {"accepted": kid is not None, "title": title,
                    "reason": "" if kid else "duplicate example"}
        # plain explanation paragraph from a licensed page
        kid = self.store.store_item(
            title=f"مفهوم: {item['title'][:80]}", content=concept["text"],
            source_name=item["source_name"], url=item["url"], license=item["license"],
            kind="concept", tags=[tag, "concept"], verified=True,
            lang=detect_lang(concept["text"]))
        return {"accepted": kid is not None, "title": f"concept: {item['title'][:60]}",
                "reason": "" if kid else "duplicate concept"}

    def _write_report(self, result: CycleResult, details: List[Dict]) -> str:
        stamp = time.strftime("%Y%m%d-%H%M%S")
        json_path = self.reports_dir / f"cycle-{stamp}.json"
        json_path.write_text(json.dumps({"result": result.to_dict(), "details": details},
                                        ensure_ascii=False, indent=2), encoding="utf-8")
        md = [f"# تقرير دورة تعلّم — {time.strftime('%Y-%m-%d %H:%M')}", "",
              f"**الهدف:** {result.goal}", "",
              "## المجالات الأضعف"]
        for area in result.weak_areas:
            md.append(f"- {area['tag']}: عناصر موثّقة={area['verified']}، "
                      f"خسارة النواة={area['model_loss']}، درجة الضعف={area['weakness']}")
        md += ["", "## ما تعلّمته", f"- عناصر مقبولة: {result.learned}"]
        md += ["", "## ما فشل", f"- عناصر مرفوضة: {result.failed}"]
        for item in details:
            if not item.get("accepted"):
                md.append(f"- {item.get('title','?')}: {item.get('reason','')}")
        md += ["", "## يحتاج مراجعة"]
        md += [f"- {r}" for r in result.needs_review] or ["- لا شيء"]
        md += ["", "## ملاحظات"]
        md += [f"- {n}" for n in result.notes] or ["- لا شيء"]
        md += ["", "> هذه الدورة لم تدرّب النموذج. التدريب يعمل بشكل منفصل عبر "
                   "`python -m nexus.cli train`."]
        md_path = self.reports_dir / f"cycle-{stamp}.md"
        md_path.write_text("\n".join(md) + "\n", encoding="utf-8")
        return str(md_path)


class DailyScheduler:
    """Runs one learning cycle a day at the configured hour, in a background thread."""

    def __init__(self, loop: LearningLoop, conn: sqlite3.Connection):
        self.loop = loop
        self.conn = conn
        self.cfg = loop.cfg
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    def _due(self) -> bool:
        if not self.cfg["learning"].get("auto_enabled", True):
            return False
        last = db.get_setting(self.conn, "last_learning_at", "")
        today = time.strftime("%Y-%m-%d")
        hour = int(self.cfg["learning"]["daily_hour"])
        if last.startswith(today):
            return False
        return time.localtime().tm_hour >= hour

    def _run_forever(self, interval: int = 600) -> None:
        while not self._stop.is_set():
            try:
                if self._due():
                    self.loop.run(trigger="daily")
            except Exception as exc:  # keep the scheduler alive, log the failure
                log.error("daily learning cycle failed: %s", exc)
            self._stop.wait(interval)

    def start(self, interval: int = 600) -> bool:
        if self._thread and self._thread.is_alive():
            return False
        self._stop.clear()
        self._thread = threading.Thread(target=self._run_forever, args=(interval,),
                                        name="nexus-daily-learning", daemon=True)
        self._thread.start()
        return True

    def stop(self) -> None:
        self._stop.set()
        if self._thread:
            self._thread.join(timeout=2)

    @property
    def running(self) -> bool:
        return bool(self._thread and self._thread.is_alive())
