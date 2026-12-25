"""The project pipeline: plan -> design -> build -> test -> debug -> review.

Every task is a row in the database with a status, a result and a change log, so
a long build can be stopped, inspected and resumed without losing state. A
project is only marked ``done`` when the reviewer's verdict is ``pass``.
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from .. import config, db
from ..activity import track
from ..lab.runner import LabRunner
from ..targets import resolve
from ..testing import INTAKE_QUESTIONS, apply_defaults, intake_missing, requested_targets, run_suite
from ..logging_setup import get_logger
from ..teacher import Teacher
from .architect import Architect
from .base import AgentContext, AgentResult
from .debugger import Debugger
from .developer import Developer
from .pm import ProjectManager
from .reviewer import Reviewer
from .tester import Tester

log = get_logger("pipeline")

AGENTS = {
    "architect": Architect,
    "developer": Developer,
    "tester": Tester,
    "debugger": Debugger,
    "reviewer": Reviewer,
}


class IntakeRequired(RuntimeError):
    """Raised when a build is asked to start before the intake questions are answered."""

    def __init__(self, questions):
        self.questions = questions
        super().__init__("intake answers are required before building: " +
                         ", ".join(question["id"] for question in questions))


class ProjectPipeline:
    def __init__(self, conn: sqlite3.Connection, cfg: Optional[Dict] = None):
        self.conn = conn
        self.cfg = cfg or config.load_config()
        self.lab = LabRunner(conn, self.cfg)
        self.teacher = Teacher(self.cfg)

    # -- nucleus (optional) ----------------------------------------------
    def _load_nucleus(self):
        active = db.active_version(self.conn)
        if active is None:
            return None, None
        try:
            from ..model.transformer import Transformer
            from ..tokenizer import Tokenizer
            model = Transformer.load(active["path"])
            tok_path = config.data_dir() / "tokenizer.json"
            tokenizer = Tokenizer.load(tok_path) if tok_path.exists() else None
            return (model, tokenizer) if tokenizer else (None, None)
        except (OSError, ValueError, KeyError) as exc:
            log.warning("could not load nucleus: %s", exc)
            return None, None

    # -- public API -------------------------------------------------------
    def create_project(self, name: str, request: str, intake: Optional[Dict[str, str]] = None) -> int:
        root = self.lab.project_dir(name)
        existing = self.conn.execute("SELECT id FROM projects WHERE name=?", (name,)).fetchone()
        project_id = (int(existing["id"]) if existing
                      else db.create_project(self.conn, name, request, str(root)))
        if existing:
            db.set_project_status(self.conn, project_id, "planning")
        if intake:
            resolved, used = apply_defaults(intake)
            db.set_project_intake(self.conn, project_id,
                                  purpose=resolved["purpose"], platforms=resolved["platforms"],
                                  users=resolved["users"], defaults_used=",".join(used))
        return project_id

    def run(self, project_id: int) -> Dict[str, Any]:
        project = db.get_project(self.conn, project_id)
        if project is None:
            raise ValueError(f"project {project_id} not found")
        # the intake gate: no build starts before the purpose and targets are known
        intake = {"purpose": project["purpose"], "platforms": project["platforms"],
                  "users": project["users"]} if "purpose" in project.keys() else {}
        missing = intake_missing(intake)
        if missing:
            raise IntakeRequired(missing)
        intake, defaults_used = apply_defaults(intake)
        root = Path(project["root_path"])
        root.mkdir(parents=True, exist_ok=True)
        model, tokenizer = self._load_nucleus()
        ctx = AgentContext(conn=self.conn, cfg=self.cfg, project_id=project_id, root=root,
                           lab=self.lab, teacher=self.teacher, model=model, tokenizer=tokenizer)

        # 1. plan
        with track("planning", project["name"]):
            pm_result = ProjectManager().run(
                {"name": project["name"], "request": project["request"]}, ctx)
        db.set_project_status(self.conn, project_id, "building")
        existing_tasks = db.list_tasks(self.conn, project_id)
        if not existing_tasks:
            for seq, spec in enumerate(pm_result.data.get("tasks", []), start=1):
                db.add_task(self.conn, project_id, seq, spec["role"], spec["title"],
                            spec.get("spec", ""))
        tasks = db.list_tasks(self.conn, project_id)

        results: List[Dict[str, Any]] = []
        test_output = ""
        tests_failed = False
        index = 0
        while index < len(tasks):
            task = tasks[index]
            index += 1
            if task["status"] == "done":
                results.append({"id": task["id"], "role": task["role"],
                                "status": "already done"})
                continue
            agent_cls = AGENTS.get(task["role"])
            if agent_cls is None:
                db.update_task(self.conn, task["id"], status="skipped",
                               result=f"no agent for role {task['role']}")
                continue
            db.update_task(self.conn, task["id"], status="running", bump_attempt=True)
            db.log_task(self.conn, task["id"], task["role"], "started")
            payload: Dict[str, Any] = {"spec": task["spec"], "title": task["title"]}
            if task["role"] == "debugger":
                payload["output"] = test_output
            started = time.time()
            stage = {"developer": "writing", "tester": "testing", "reviewer": "reviewing",
                     "debugger": "testing", "architect": "planning"}.get(task["role"], "writing")
            try:
                with track(stage, task["title"]):
                    result: AgentResult = agent_cls().run(payload, ctx)
            except Exception as exc:  # a crashing agent must not kill the pipeline
                log.error("agent %s failed: %s", task["role"], exc)
                result = AgentResult(ok=False, summary=f"agent error: {exc}")
            elapsed = round(time.time() - started, 1)
            status = "done" if result.ok else "failed"
            db.update_task(self.conn, task["id"], status=status,
                           result=json.dumps(result.to_dict(), ensure_ascii=False)[:4000])
            db.log_task(self.conn, task["id"], task["role"],
                        f"{status} in {elapsed}s: {result.summary}")
            results.append({"id": task["id"], "role": task["role"], "status": status,
                            "summary": result.summary, "notes": result.notes[:5],
                            "artifacts": result.artifacts, "seconds": elapsed})
            if task["role"] == "tester" and not result.ok:
                tests_failed = True
                test_output = (result.data.get("stdout", "") + "\n"
                               + result.data.get("stderr", ""))
                db.add_task(self.conn, project_id, task["seq"] + 1, "debugger",
                            "تشخيص فشل الاختبارات", "auto")
                tasks = db.list_tasks(self.conn, project_id)

        # per-target testing: linux really runs, the others are honest profile checks
        with track("testing", "per-target suite"):
            test_report = run_suite(root, resolve(requested_targets(intake)), self.lab, intake=intake)
        (root / "docs" / "test-report.json").write_text(
            json.dumps(test_report, ensure_ascii=False, indent=2), encoding="utf-8")
        tests_failed = any(item["status"] == "fail" for item in test_report["targets"])

        reviewer_row = [r for r in results if r["role"] == "reviewer"]
        verdict = "unknown"
        review_path = root / "docs" / "review.json"
        if review_path.exists():
            try:
                verdict = json.loads(review_path.read_text(encoding="utf-8")).get("verdict", "unknown")
            except json.JSONDecodeError:
                verdict = "unknown"
        if tests_failed and verdict == "pass":
            # a green review cannot override a red test run on any target
            verdict = "needs_work"
        status = {"pass": "done", "needs_work": "needs_work", "blocked": "blocked"}.get(verdict, "review_missing")
        db.set_project_status(self.conn, project_id, status)
        summary = {
            "project": project["name"], "project_id": project_id,
            "root": str(root), "status": status, "review_verdict": verdict,
            "tasks": results,
            "files": ctx.list_files(),
            "plan": pm_result.summary,
            "intake": intake,
            "intake_defaults_used": defaults_used,
            "tests": test_report,
        }
        (root / "docs" / "build-summary.json").write_text(
            json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        return summary

    def status(self, project_id: int) -> Dict[str, Any]:
        project = db.get_project(self.conn, project_id)
        if project is None:
            return {}
        return {"project": dict(project),
                "tasks": [dict(t) for t in db.list_tasks(self.conn, project_id)]}
