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

import base64
import io
import zipfile

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse, JSONResponse, StreamingResponse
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


class MessageIn(BaseModel):
    content: str
    lang: str = "ar"


class ConversationIn(BaseModel):
    title: Optional[str] = None


class UploadIn(BaseModel):
    filename: str
    content_base64: str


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
    purpose: Optional[str] = None
    platforms: Optional[str] = None
    users: Optional[str] = None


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

    # -- ui config ------------------------------------------------------
    @app.get("/api/ui-config")
    def ui_config() -> Dict[str, Any]:
        return {"ui": cfg.get("ui", {}), "version": __version__,
                "name": cfg["app"]["name"]}

    # -- conversations --------------------------------------------------
    def _message_dict(row) -> Dict[str, Any]:
        return {"id": row["id"], "role": row["role"], "content": row["content"],
                "sources": json.loads(row["sources_json"] or "[]"),
                "attachments": json.loads(row["attachments_json"] or "[]"),
                "route": row["route"], "created_at": row["created_at"]}

    @app.get("/api/conversations")
    def conversations() -> Dict[str, Any]:
        return {"conversations": [dict(row) for row in db.list_conversations(conn)]}

    @app.post("/api/conversations")
    def new_conversation(payload: Optional[ConversationIn] = None) -> Dict[str, Any]:
        title = (payload.title if payload and payload.title else "محادثة جديدة")
        return {"id": db.create_conversation(conn, title)}

    @app.get("/api/conversations/{conversation_id}")
    def conversation(conversation_id: int) -> Dict[str, Any]:
        row = db.get_conversation(conn, conversation_id)
        if row is None:
            raise HTTPException(404, "conversation not found")
        return {"conversation": dict(row),
                "messages": [_message_dict(m) for m in db.list_messages(conn, conversation_id)]}

    @app.delete("/api/conversations/{conversation_id}")
    def drop_conversation(conversation_id: int) -> Dict[str, Any]:
        if not db.delete_conversation(conn, conversation_id):
            raise HTTPException(404, "conversation not found")
        return {"deleted": conversation_id}

    @app.post("/api/conversations/{conversation_id}/messages")
    def post_message(conversation_id: int, payload: MessageIn) -> Dict[str, Any]:
        if db.get_conversation(conn, conversation_id) is None:
            raise HTTPException(404, "conversation not found")
        existing = db.list_messages(conn, conversation_id, limit=1)
        db.add_message(conn, conversation_id, "user", payload.content)
        if not existing:
            title = payload.content.strip().splitlines()[0][:60] or "محادثة جديدة"
            db.rename_conversation(conn, conversation_id, title)
        result = runtime.ask(payload.content, lang=payload.lang)
        attachments = [{"name": (source.get("file") or "").split("/")[-1],
                        "path": source.get("file") or "",
                        "kind": source.get("kind") or "", "title": source.get("title") or ""}
                       for source in result.get("sources", []) if source.get("file")]
        message_id = db.add_message(conn, conversation_id, "assistant", result["answer"],
                                    sources=result.get("sources", []),
                                    attachments=attachments, route=result.get("route", ""))
        row = conn.execute("SELECT * FROM messages WHERE id=?", (message_id,)).fetchone()
        return {"message": _message_dict(row), "result": result}

    @app.get("/api/chat/stream")
    def chat_stream(question: str, lang: str = "ar", conversation_id: Optional[int] = None):
        """Server-sent events: the answer is computed, then sent in chunks."""
        result = runtime.ask(question, lang=lang)
        if conversation_id:
            db.add_message(conn, conversation_id, "user", question)
            db.add_message(conn, conversation_id, "assistant", result["answer"],
                           sources=result.get("sources", []), route=result.get("route", ""))
        text = result["answer"]

        def events():
            step = 24
            for start in range(0, len(text), step):
                payload = json.dumps({"delta": text[start:start + step]}, ensure_ascii=False)
                yield f"data: {payload}\n\n"
            yield "data: " + json.dumps({"done": True, "sources": result.get("sources", []),
                                         "route": result.get("route", "")},
                                        ensure_ascii=False) + "\n\n"

        return StreamingResponse(events(), media_type="text/event-stream")

    # -- files ----------------------------------------------------------
    def _safe_path(raw: str) -> Path:
        base = config.data_dir().resolve()
        target = Path(raw).expanduser().resolve()
        if base not in target.parents and target != base:
            raise HTTPException(403, "path is outside the NEXUS data directory")
        if not target.exists() or not target.is_file():
            raise HTTPException(404, "file not found")
        return target

    @app.get("/api/files")
    def download_file(path: str):
        target = _safe_path(path)
        return FileResponse(str(target), filename=target.name)

    @app.get("/api/file-content")
    def file_content(path: str, max_chars: int = 200000) -> Dict[str, Any]:
        """Return a file's content for the viewer, text or binary, safely bounded."""
        target = _safe_path(path)
        size = target.stat().st_size
        raw = target.read_bytes()[: min(size, 2_000_000)]
        try:
            text = raw.decode("utf-8")
            binary = False
        except UnicodeDecodeError:
            text, binary = "", True
        truncated = len(text) > max_chars
        return {"path": str(target), "name": target.name, "size": size,
                "binary": binary, "truncated": truncated,
                "text": text[:max_chars] if not binary else "",
                "suffix": target.suffix.lower(),
                "note": ("binary file: preview is not shown, download it instead"
                         if binary else "")}

    @app.post("/api/upload")
    def upload(payload: UploadIn) -> Dict[str, Any]:
        if not cfg.get("ui", {}).get("allow_upload", True):
            raise HTTPException(403, "upload is disabled in settings")
        name = Path(payload.filename).name
        if not name:
            raise HTTPException(400, "filename is required")
        try:
            raw = base64.b64decode(payload.content_base64, validate=True)
        except Exception:
            raise HTTPException(400, "content_base64 is not valid base64")
        if len(raw) > 2_000_000:
            raise HTTPException(413, "file is larger than 2 MB")
        target = store.inbox_dir / name
        target.write_bytes(raw)
        return {"saved": str(target), "name": name, "bytes": len(raw)}

    @app.get("/api/projects/{project_id}/download")
    def download_project(project_id: int) -> Any:
        if not cfg.get("ui", {}).get("allow_project_download", True):
            raise HTTPException(403, "project download is disabled in settings")
        project = db.get_project(conn, project_id)
        if project is None:
            raise HTTPException(404, "project not found")
        root = Path(project["root_path"])
        if not root.exists():
            raise HTTPException(404, "project files are gone")
        buffer = io.BytesIO()
        with zipfile.ZipFile(buffer, "w", zipfile.ZIP_DEFLATED) as archive:
            for path in root.rglob("*"):
                if path.is_file() and ".git" not in path.parts:
                    archive.write(path, path.relative_to(root))
        buffer.seek(0)
        filename = f"{project['name']}.zip"
        return StreamingResponse(buffer, media_type="application/zip",
                                 headers={"Content-Disposition": f'attachment; filename="{filename}"'})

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

    @app.get("/api/lab/status")
    def lab_status() -> Dict[str, Any]:
        from ..lab.verify import status as lab_status_fn
        return lab_status_fn(conn)

    @app.post("/api/lab/verify")
    def lab_verify(payload: Optional[Dict[str, Any]] = None) -> Dict[str, Any]:
        from ..lab.verify import verify as lab_verify_fn
        return lab_verify_fn(conn, allow_apt=bool((payload or {}).get("apt")))

    @app.get("/api/providers")
    def providers_report() -> Dict[str, Any]:
        from ..research.providers import ALL_PROVIDERS, health, settings_from_db
        settings = settings_from_db(conn)
        return {"providers": [{"key": p.key, "name_ar": p.name_ar, "needs_key": p.needs_key,
                               "available": p.available(settings), "health": health(conn, p.key)}
                              for p in ALL_PROVIDERS]}

    @app.post("/api/providers/probe")
    def providers_probe() -> Dict[str, Any]:
        from ..research.providers import probe_all
        return {"results": probe_all(conn)}

    @app.post("/api/research")
    def research_query(payload: Dict[str, Any]) -> Dict[str, Any]:
        from ..research.websearch import research as run_research
        question = str(payload.get("question", "")).strip()
        if not question:
            raise HTTPException(400, "question is required")
        return run_research(conn, question, lang=str(payload.get("lang", "ar")))

    @app.get("/api/activity")
    def activity_now(lang: str = "ar") -> Dict[str, Any]:
        from ..activity import snapshot
        return snapshot(lang=lang)

    @app.get("/api/runtimes")
    def list_runtimes() -> Dict[str, Any]:
        from ..lab.runner import LabRunner
        from ..lab.runtimes import UNSUPPORTED, detect
        return {"runtimes": detect(LabRunner(conn)), "unsupported": UNSUPPORTED}

    @app.post("/api/run")
    def run_code(payload: Dict[str, Any]) -> Dict[str, Any]:
        from ..lab.runner import LabRunner
        from ..lab.runtimes import run_file
        path = Path(str(payload.get("file", ""))).expanduser()
        return run_file(LabRunner(conn), path)

    @app.get("/api/health")
    def health_report() -> Dict[str, Any]:
        from ..health import report as health_report_fn
        return health_report_fn(conn)

    @app.get("/api/lint")
    def lint_corpus(run_examples: bool = False) -> Dict[str, Any]:
        from ..lint import lint as lint_fn
        return lint_fn(run_examples=run_examples)

    @app.get("/api/targets")
    def targets() -> Dict[str, Any]:
        from ..targets import TARGETS
        from ..testing import INTAKE_QUESTIONS
        return {"targets": [target.to_dict() for target in TARGETS],
                "intake_questions": INTAKE_QUESTIONS}

    @app.post("/api/projects")
    def create_project(payload: ProjectRequest) -> Dict[str, Any]:
        intake = {"purpose": payload.purpose, "platforms": payload.platforms,
                  "users": payload.users}
        project_id = pipeline.create_project(payload.name, payload.request, intake=intake)
        return {"project_id": project_id, "intake": intake}

    @app.post("/api/projects/{project_id}/run")
    def run_project(project_id: int) -> Dict[str, Any]:
        from ..agents.pipeline import IntakeRequired
        try:
            return pipeline.run(project_id)
        except IntakeRequired as exc:
            raise HTTPException(428, {"message": "intake answers required",
                                      "questions": exc.questions})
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
