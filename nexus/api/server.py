"""FastAPI backend for the NEXUS dashboard.

All endpoints are local-only by default (host 127.0.0.1). Every number the
dashboard shows comes from the database or from a live call - there are no
placeholder statistics anywhere in this file.
"""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path
from typing import Any, Dict, List, Optional

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from .. import __version__, config, db
from ..agents.pipeline import ProjectPipeline
from ..knowledge_store import KnowledgeStore
from ..lab.runner import LabRunner
from ..learning.loop import DailyScheduler, LearningLoop
from ..research.engine import ResearchEngine
from ..teacher import Teacher
from ..runtime import NexusRuntime
from .chat import answer

STATIC_DIR = Path(__file__).parent / "static"


class Question(BaseModel):
    question: str
    lang: str = "ar"


class ResearchRequest(BaseModel):
    query: str
    max_pages: Optional[int] = None


class TrainRequest(BaseModel):
    steps: Optional[int] = None
    resume: bool = False
    promote: bool = True


class LabRequest(BaseModel):
    command: str
    project: Optional[str] = None


class ProjectRequest(BaseModel):
    name: str
    request: str


class SourceRequest(BaseModel):
    name: str
    base_url: str
    license: str
    kind: str = "docs"


def create_app(conn: Optional[sqlite3.Connection] = None, cfg: Optional[Dict] = None) -> FastAPI:
    conn = conn or db.get_conn()
    cfg = cfg or config.load_config()
    app = FastAPI(title="NEXUS SOFTWARE ENGINEER", version=__version__)
    store = KnowledgeStore(conn)
    lab = LabRunner(conn, cfg)
    teacher = Teacher(cfg)
    loop = LearningLoop(conn, cfg, teacher=teacher, store=store, lab=lab)
    scheduler = DailyScheduler(loop, conn)
    pipeline = ProjectPipeline(conn, cfg)

    app.state.conn = conn
    app.state.scheduler = scheduler

    runtime = NexusRuntime(conn, cfg)
    runtime.start()  # validate the store now, so the first request is warm
    app.state.runtime = runtime

    @app.on_event("startup")
    def _startup() -> None:
        runtime.start()
        scheduler.start()

    @app.on_event("shutdown")
    def _shutdown() -> None:
        scheduler.stop()

    # -- status ---------------------------------------------------------
    @app.get("/api/status")
    def status() -> Dict[str, Any]:
        active = db.active_version(conn)
        last_cycle = conn.execute(
            "SELECT * FROM learning_cycles ORDER BY id DESC LIMIT 1").fetchone()
        return {
            "version": __version__,
            "name": cfg["app"]["name"],
            "knowledge": db.knowledge_stats(conn),
            "sources": len(db.list_sources(conn)),
            "nucleus": None if active is None else {
                "name": active["name"], "step": active["step"],
                "val_loss": active["val_loss"], "path": active["path"],
                "created_at": active["created_at"],
            },
            "teacher": teacher.status(),
            "lab": lab.status(),
            "scheduler_running": scheduler.running,
            "last_cycle": None if last_cycle is None else dict(last_cycle),
            "offline": bool(cfg["app"]["offline"]),
        }

    # -- chat -----------------------------------------------------------
    @app.post("/api/chat")
    def chat(payload: Question) -> Dict[str, Any]:
        return runtime.ask(payload.question, lang=payload.lang)

    # -- knowledge ------------------------------------------------------
    @app.get("/api/knowledge")
    def knowledge(q: str = "", limit: int = 25, verified_only: bool = False,
                  tier: Optional[str] = None) -> Dict[str, Any]:
        if q:
            rows = db.search_knowledge(conn, q, limit=limit, verified_only=verified_only, tier=tier)
        else:
            rows = conn.execute(
                "SELECT *, 0.0 AS rank FROM knowledge_items ORDER BY id DESC LIMIT ?",
                (limit,)).fetchall()
        return {"count": len(rows), "items": [{
            "id": r["id"], "title": r["title"], "source": r["source_name"],
            "url": r["url"], "license": r["license"], "file": r["file_path"],
            "verified": bool(r["verified"]), "chars": len(r["content"] or ""),
            "tags": r["tags"], "created_at": r["created_at"],
        } for r in rows]}

    @app.get("/api/knowledge/{knowledge_id}")
    def knowledge_item(knowledge_id: int) -> Dict[str, Any]:
        row = conn.execute("SELECT * FROM knowledge_items WHERE id=?", (knowledge_id,)).fetchone()
        if row is None:
            raise HTTPException(404, "not found")
        item = dict(row)
        item["verified"] = bool(item["verified"])
        return item

    @app.get("/api/knowledge/{knowledge_id}/file")
    def knowledge_file(knowledge_id: int):
        row = conn.execute("SELECT file_path FROM knowledge_items WHERE id=?", (knowledge_id,)).fetchone()
        if row is None or not row["file_path"] or not Path(row["file_path"]).exists():
            raise HTTPException(404, "no file on disk for this item")
        return FileResponse(row["file_path"], media_type="text/markdown")

    # -- inbox ----------------------------------------------------------
    @app.get("/api/inbox")
    def inbox() -> Dict[str, Any]:
        return {"path": str(store.inbox_dir),
                "files": [p.name for p in store.inbox_files()]}

    @app.post("/api/inbox/ingest")
    def inbox_ingest() -> Dict[str, Any]:
        return runtime.ingest_inbox()

    @app.get("/api/runtime")
    def runtime_report() -> Dict[str, Any]:
        return runtime.stats()

    @app.get("/api/curriculum")
    def curriculum_info() -> Dict[str, Any]:
        from ..curriculum import Curriculum
        return Curriculum().stats()

    @app.post("/api/curriculum/install")
    def curriculum_install() -> Dict[str, Any]:
        return runtime.install_curriculum()

    @app.get("/api/lexicon")
    def lexicon_info() -> Dict[str, Any]:
        from ..lexicon import LexiconImporter
        return LexiconImporter(conn, store, cfg).stats()

    @app.post("/api/lexicon/seed")
    def lexicon_seed() -> Dict[str, Any]:
        return runtime.install_lexicon_seed()

    @app.post("/api/lexicon/validate")
    def lexicon_validate(limit: int = 500) -> Dict[str, Any]:
        from ..lexicon import LexiconImporter
        return LexiconImporter(conn, store, cfg).validate_lexicon(limit=limit)

    # -- sources / research --------------------------------------------
    @app.get("/api/sources")
    def sources() -> Dict[str, Any]:
        return {"sources": [dict(row) for row in db.list_sources(conn)]}

    @app.post("/api/sources")
    def add_source(payload: SourceRequest) -> Dict[str, Any]:
        source_id = db.upsert_source(conn, payload.name, payload.base_url, payload.license,
                                     payload.kind)
        return {"id": source_id, "name": payload.name}

    @app.post("/api/sources/{name}/toggle")
    def toggle_source(name: str, enabled: bool) -> Dict[str, Any]:
        if not db.set_source_enabled(conn, name, enabled):
            raise HTTPException(404, "source not found")
        return {"name": name, "enabled": enabled}

    @app.delete("/api/sources/{name}")
    def remove_source(name: str) -> Dict[str, Any]:
        if not db.delete_source(conn, name):
            raise HTTPException(404, "source not found")
        return {"deleted": name}

    @app.post("/api/research")
    def research(payload: ResearchRequest) -> Dict[str, Any]:
        engine = ResearchEngine(conn, cfg, store=store)
        return engine.research(payload.query, payload.max_pages).to_dict()

    # -- learning -------------------------------------------------------
    @app.post("/api/learn")
    def learn() -> Dict[str, Any]:
        return loop.run(trigger="manual").to_dict()

    @app.get("/api/learn/cycles")
    def cycles() -> Dict[str, Any]:
        return {"cycles": [dict(row) for row in db.list_cycles(conn, limit=10)]}

    # -- training -------------------------------------------------------
    @app.post("/api/train")
    def train(payload: TrainRequest) -> Dict[str, Any]:
        try:
            from ..training.engine import TrainingEngine
        except Exception as exc:
            raise HTTPException(503, f"training engine unavailable: {exc}")
        engine = TrainingEngine(conn, cfg)
        try:
            result = engine.train(max_steps=payload.steps, resume=payload.resume,
                                  promote=payload.promote)
        except RuntimeError as exc:
            raise HTTPException(400, str(exc))
        return result.to_dict()

    @app.get("/api/training/runs")
    def runs() -> Dict[str, Any]:
        return {"runs": [dict(row) for row in db.list_runs(conn, limit=20)]}

    @app.get("/api/models")
    def models() -> Dict[str, Any]:
        active = db.active_version(conn)
        return {"active": None if active is None else dict(active),
                "versions": [dict(row) for row in db.list_versions(conn)]}

    @app.post("/api/models/{name}/activate")
    def activate(name: str) -> Dict[str, Any]:
        row = conn.execute("SELECT * FROM model_versions WHERE name=?", (name,)).fetchone()
        if row is None:
            raise HTTPException(404, "version not found")
        active = db.active_version(conn)
        if active is not None and float(row["val_loss"]) >= float(active["val_loss"]):
            raise HTTPException(400, "this version is not better than the active one")
        db.promote_version(conn, name)
        return {"activated": name}

    # -- lab ------------------------------------------------------------
    @app.get("/api/lab")
    def lab_status() -> Dict[str, Any]:
        return {"status": lab.status(),
                "runs": [dict(row) for row in db.list_lab_runs(conn, limit=10)]}

    @app.post("/api/lab/run")
    def lab_run(payload: LabRequest) -> Dict[str, Any]:
        cwd = lab.project_dir(payload.project) if payload.project else lab.projects_dir
        return lab.run(payload.command, cwd=cwd).to_dict()

    # -- projects -------------------------------------------------------
    @app.get("/api/projects")
    def projects() -> Dict[str, Any]:
        rows = conn.execute("SELECT * FROM projects ORDER BY id DESC LIMIT 20").fetchall()
        return {"projects": [dict(row) for row in rows]}

    @app.post("/api/projects")
    def create_project(payload: ProjectRequest) -> Dict[str, Any]:
        project_id = pipeline.create_project(payload.name, payload.request)
        return {"project_id": project_id}

    @app.post("/api/projects/{project_id}/run")
    def run_project(project_id: int) -> Dict[str, Any]:
        try:
            return pipeline.run(project_id)
        except ValueError as exc:
            raise HTTPException(404, str(exc))

    @app.get("/api/projects/{project_id}")
    def project_status(project_id: int) -> Dict[str, Any]:
        data = pipeline.status(project_id)
        if not data:
            raise HTTPException(404, "project not found")
        return data

    # -- backup ---------------------------------------------------------
    @app.get("/api/backup/export")
    def export_backup():
        target = config.path_for("backups", f"nexus-backup-{time.strftime('%Y%m%d-%H%M%S')}.json")
        counts = db.export_backup(conn, target)
        return FileResponse(target, media_type="application/json", filename=target.name,
                            headers={"X-Tables": json.dumps(counts)})

    @app.post("/api/backup/import")
    def import_backup(payload: Dict[str, str]) -> Dict[str, Any]:
        path = payload.get("path", "")
        if not path or not Path(path).exists():
            raise HTTPException(400, "give an absolute path to a backup json file")
        return db.import_backup(conn, Path(path))

    @app.post("/api/knowledge/rebuild-index")
    def rebuild_index() -> Dict[str, Any]:
        return store.rebuild_index()

    # -- dashboard ------------------------------------------------------
    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index() -> Any:
        page = STATIC_DIR / "index.html"
        if not page.exists():
            return JSONResponse({"error": "dashboard files missing"}, status_code=500)
        return HTMLResponse(page.read_text(encoding="utf-8"))

    return app


def run(host: Optional[str] = None, port: Optional[int] = None) -> None:
    import uvicorn
    cfg = config.load_config()
    uvicorn.run(create_app(), host=host or cfg["server"]["host"],
                port=int(port or cfg["server"]["port"]), log_level="info")
