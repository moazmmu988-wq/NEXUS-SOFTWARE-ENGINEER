"""Command line interface, Arabic first with an English switch (``--lang en``).

    python -m nexus.cli init
    python -m nexus.cli serve
    python -m nexus.cli ask "ما هي القائمة في بايثون؟"
    python -m nexus.cli train --steps 400
    python -m nexus.cli lexicon import-wordnet --file ~/english-wordnet-2025.xml.gz
"""
from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

from . import __version__, config, db
from .logging_setup import setup

TEXT = {
    "ar": {
        "ready": "جاهز",
        "items": "عناصر المخزن",
        "tiers": "الطبقات",
        "no_answer": "لا أعرف",
        "sources": "المصادر",
        "startup": "زمن الإقلاع",
        "saved": "تم الحفظ",
        "error": "خطأ",
    },
    "en": {
        "ready": "ready",
        "items": "store items",
        "tiers": "tiers",
        "no_answer": "I don't know",
        "sources": "sources",
        "startup": "startup",
        "saved": "saved",
        "error": "error",
    },
}


def t(lang: str, key: str) -> str:
    return TEXT.get(lang, TEXT["ar"]).get(key, key)


def _print_json(data: Any) -> None:
    print(json.dumps(data, ensure_ascii=False, indent=2))


def cmd_init(args) -> int:
    from .curriculum import Curriculum
    from .lexicon import LexiconImporter
    from .runtime import NexusRuntime

    conn = db.init()
    config.load_config(write_default=True)
    curriculum = Curriculum()
    installed = curriculum.install(conn)
    importer = LexiconImporter(conn)
    seed = importer.import_seed()
    validated = importer.validate_lexicon()
    runtime = NexusRuntime(conn)
    report = runtime.start()
    print(f"NEXUS {__version__} — {t(args.lang, 'ready')}")
    print(f"data dir      : {config.data_dir()}")
    print(f"database      : {db.db_path()}")
    print(f"curriculum    : {installed['lessons']} lessons, {installed['dictionary']} entries")
    print(f"lexicon seed  : {seed.imported} imported, {validated['accepted']} validated")
    print(f"{t(args.lang,'startup')}      : {report.duration_ms} ms, "
          f"{report.items} {t(args.lang,'items')}, {report.tiers}")
    if report.warnings:
        print("warnings      : " + "; ".join(report.warnings))
    return 0


def cmd_status(args) -> int:
    from .runtime import NexusRuntime

    conn = db.init()
    runtime = NexusRuntime(conn)
    runtime.start()
    _print_json(runtime.stats())
    return 0


def cmd_ask(args) -> int:
    from .runtime import NexusRuntime

    conn = db.init()
    runtime = NexusRuntime(conn)
    runtime.start()
    result = runtime.ask(" ".join(args.question), lang=args.lang)
    print(result["answer"])
    if result.get("sources"):
        print(f"\n— {t(args.lang,'sources')}:")
        for source in result["sources"]:
            print(f"  [{source.get('n')}] {source.get('title')} | {source.get('source')} | "
                  f"{source.get('license')} | {source.get('tier')} | {source.get('file') or source.get('url')}")
    else:
        print(f"\n— {t(args.lang,'no_answer')}")
    return 0


def cmd_serve(args) -> int:
    from .api.server import run

    run(host=args.host, port=args.port)
    return 0


def cmd_research(args) -> int:
    from .research.engine import ResearchEngine

    conn = db.init()
    engine = ResearchEngine(conn)
    result = engine.research(" ".join(args.query), max_pages=args.max_pages)
    _print_json(result.to_dict())
    return 0


def cmd_learn(args) -> int:
    from .learning.loop import LearningLoop

    conn = db.init()
    result = LearningLoop(conn).run(trigger="cli")
    _print_json(result.to_dict())
    return 0


def cmd_train(args) -> int:
    from .training.engine import TrainingEngine

    conn = db.init()
    engine = TrainingEngine(conn)
    result = engine.train(max_steps=args.steps, resume=args.resume, promote=not args.no_promote)
    _print_json(result.to_dict())
    return 0


def cmd_models(args) -> int:
    conn = db.init()
    active = db.active_version(conn)
    _print_json({"active": dict(active) if active else None,
                 "versions": [dict(row) for row in db.list_versions(conn)]})
    return 0


def cmd_curriculum(args) -> int:
    from .curriculum import Curriculum

    conn = db.init()
    curriculum = Curriculum()
    if args.action == "stats":
        _print_json(curriculum.stats())
        return 0
    _print_json(curriculum.install(conn))
    return 0


def cmd_lexicon(args) -> int:
    from .lexicon import LexiconImporter, SOURCES

    conn = db.init()
    importer = LexiconImporter(conn)
    if args.action == "stats":
        _print_json(importer.stats())
    elif args.action == "seed":
        result = importer.import_seed()
        _print_json({**result.to_dict(), "validation": importer.validate_lexicon()})
    elif args.action in ("import-wordnet", "import-omw"):
        if not args.file and not args.download:
            print("give --file PATH (already downloaded) or --download to fetch it explicitly")
            return 2
        key = "wordnet-en" if args.action == "import-wordnet" else "omw-ar"
        target = Path(args.file).expanduser() if args.file else Path.home() / "nexus-downloads" / (
            "english-wordnet-2025.xml.gz" if key == "wordnet-en" else "omw-ar.xml.gz")
        from .health import import_guard
        if target.exists():
            guard = import_guard(conn, target, rows_expected=args.limit)
            if not guard["allowed"] and not args.force:
                print(f"مرفوض: {guard['reason']} (الملف {guard['file_mb']}MB، "
                      f"المتوقع {guard['projected_mb']}MB، المتاح {guard['free_mb']}MB). "
                      "استخدم --force للتجاوز.")
                return 3
        if args.download and not target.exists():
            print(f"downloading {SOURCES[key]['url']} -> {target} ({SOURCES[key]['size_note']})")
            importer.download(key, target)
        result = importer.import_lmf(target, key, limit=args.limit,
                                     lang="en" if key == "wordnet-en" else "ar")
        _print_json(result.to_dict())
    elif args.action == "import-wiktextract":
        if not args.file:
            print("give --file PATH to a Wiktextract JSONL (optionally .gz); nothing downloads automatically")
            return 2
        result = importer.import_wiktextract(Path(args.file).expanduser(), limit=args.limit or 20000)
        _print_json(result.to_dict())
    elif args.action == "validate":
        _print_json(importer.validate_lexicon(limit=args.limit or 500))
    else:
        print("unknown action")
        return 2
    return 0


def cmd_inbox(args) -> int:
    from .runtime import NexusRuntime

    conn = db.init()
    runtime = NexusRuntime(conn)
    runtime.start()
    _print_json(runtime.ingest_inbox())
    return 0


def cmd_knowledge(args) -> int:
    from .knowledge_store import KnowledgeStore

    conn = db.init()
    store = KnowledgeStore(conn)
    if args.action == "rebuild":
        _print_json(store.rebuild_index())
    elif args.action == "where":
        _print_json(store.where_from(" ".join(args.query), tier=args.tier))
    else:
        rows = db.search_knowledge(conn, " ".join(args.query), limit=args.limit, tier=args.tier)
        _print_json([{"id": row["id"], "title": row["title"], "tier": row["tier"],
                      "source": row["source_name"], "file": row["file_path"]} for row in rows])
    return 0


def cmd_project(args) -> int:
    from .agents.pipeline import IntakeRequired, ProjectPipeline
    from .testing import INTAKE_QUESTIONS, apply_defaults

    conn = db.init()
    pipeline = ProjectPipeline(conn)
    intake = {"purpose": args.purpose, "platforms": args.platforms, "users": args.users}
    missing = [q for q in INTAKE_QUESTIONS if not str(intake.get(q["id"]) or "").strip()]
    if missing:
        print("قبل البناء، NEXUS يحتاج معرفة:")
        for question in missing:
            print(f"  - {question['question_ar']} (الافتراضي: {question['default']})")
        print("لم تُجب، فسيُستخدم الافتراضي ويُذكر في التقرير.")
    project_id = pipeline.create_project(args.name, " ".join(args.request), intake=intake)
    try:
        _print_json(pipeline.run(project_id))
    except IntakeRequired as exc:
        print("مرفوض: أجب عن الأسئلة أولا: " + ", ".join(q["id"] for q in exc.questions))
        return 2
    return 0


def cmd_probe(args) -> int:
    """Probe every research backend from this device's own network."""
    from .research.providers import probe_all

    conn = db.init()
    results = probe_all(conn)
    for item in results:
        if item.get("provider") == "web":
            print("بحث عام في الويب:")
            for backend in item.get("backends", []):
                state = "بيشتغل" if backend.get("ok") else "مش شغال"
                extra = backend.get("sample") or backend.get("error", "")
                print(f"  - {backend['backend']}: {state} {extra[:60]}")
            continue
        state = "بيشتغل" if item.get("ok") else "مش شغال"
        extra = item.get("sample_url") or item.get("error", "")
        print(f"{item['provider']}: {state} {str(extra)[:70]}")
    return 0


def cmd_process(args) -> int:
    from .health import activity_now

    conn = db.init()
    _print_json(activity_now(conn))
    return 0


def cmd_ingest(args) -> int:
    from .ingest import pipeline

    conn = db.init()
    if args.stop:
        _print_json(pipeline.stop(conn))
    elif args.start:
        _print_json(pipeline.start(conn, args.source))
    elif args.step:
        _print_json(pipeline.step(conn, args.source, rows_per_step=args.rows))
    else:
        _print_json(pipeline.status(conn))
    return 0


def cmd_lab_verify(args) -> int:
    from .lab.verify import verify

    conn = db.init()
    _print_json(verify(conn, allow_apt=args.apt, local=args.local))
    return 0


def cmd_runtimes(args) -> int:
    from .lab.runtimes import UNSUPPORTED, detect, install, install_plan
    from .lab.runner import LabRunner

    conn = db.init()
    lab = LabRunner(conn)
    if args.install:
        plan = install(lab, args.install, confirm=args.yes)
        _print_json(plan)
        return 0 if plan.get("ok") else 1
    _print_json({"runtimes": detect(lab), "unsupported": UNSUPPORTED,
                 "lab_mode": lab.mode(), "proot": lab.proot_available()})
    return 0


def cmd_run(args) -> int:
    from .lab.runner import LabRunner
    from .lab.runtimes import run_file

    conn = db.init()
    lab = LabRunner(conn)
    result = run_file(lab, Path(args.file), keep_server=args.serve)
    keep = result.pop("server", None)
    _print_json(result)
    if keep is not None and args.serve:
        print("الخادم يعمل. أوقفه بـ Ctrl-C.")
        try:
            while True:
                keep.handle_request()
        except KeyboardInterrupt:
            keep.server_close()
    return 0 if result.get("ok") else 1


def cmd_lab(args) -> int:
    from .lab.runner import LabRunner

    conn = db.init()
    lab = LabRunner(conn)
    _print_json(lab.run(" ".join(args.command)).to_dict())
    return 0


def cmd_backup(args) -> int:
    conn = db.init()
    if args.action == "export":
        target = config.path_for("backups", f"nexus-backup-{db.now()[:10]}.json")
        _print_json({"path": str(target), "tables": db.export_backup(conn, target)})
    else:
        _print_json(db.import_backup(conn, Path(args.path).expanduser()))
    return 0


def cmd_git(args) -> int:
    from .gitops import GitOps, PushRefused

    conn = db.init()
    ops = GitOps(conn)
    try:
        if args.action == "prepare":
            change = ops.prepare(args.project, " ".join(args.message) or "NEXUS change",
                                 branch=args.branch)
            print(f"request id : {change.request_id}")
            print(f"branch     : {change.branch} (from {change.base_branch})")
            print(f"commit     : {change.commit}")
            print("\n" + change.stat)
            print("\n--- diff ---\n" + change.diff[:6000])
            print(f"\nللموافقة على الدفع: {change.code}")
            print(f"ثم: NEXUS_GIT_TOKEN=... python -m nexus.cli git push {change.request_id} "
                  f"--remote https://github.com/<user>/<repo>.git")
        elif args.action == "approve":
            _print_json(ops.approve(args.request_id, args.code))
        elif args.action == "push":
            _print_json(ops.push(args.request_id, args.remote))
        elif args.action == "log":
            _print_json(ops.log(args.project))
    except PushRefused as exc:
        print(f"مرفوض: {exc}", file=sys.stderr)
        return 3
    return 0


def cmd_health(args) -> int:
    from .health import report

    conn = db.init()
    _print_json(report(conn))
    return 0


def cmd_lint(args) -> int:
    from .lint import lint

    result = lint(run_examples=not args.no_examples)
    _print_json(result)
    return 0 if result["clean"] else 1


def cmd_tokens(args) -> int:
    import subprocess
    script = Path(__file__).resolve().parent.parent / "scripts" / "tokenizer_report.py"
    return subprocess.call([sys.executable, str(script)])


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="nexus", description="NEXUS SOFTWARE ENGINEER")
    parser.add_argument("--lang", default="ar", choices=["ar", "en"], help="output language")
    parser.add_argument("--version", action="version", version=f"NEXUS {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("init", help="create config, database, curriculum and lexicon seed").set_defaults(func=cmd_init)
    sub.add_parser("status", help="print store, tiers and startup report").set_defaults(func=cmd_status)

    ask = sub.add_parser("ask", help="ask a question; answered from the store with sources")
    ask.add_argument("question", nargs="+")
    ask.set_defaults(func=cmd_ask)

    serve = sub.add_parser("serve", help="run the local dashboard")
    serve.add_argument("--host", default=None)
    serve.add_argument("--port", type=int, default=None)
    serve.set_defaults(func=cmd_serve)

    research = sub.add_parser("research", help="research licensed sources")
    research.add_argument("query", nargs="+")
    research.add_argument("--max-pages", type=int, default=None)
    research.set_defaults(func=cmd_research)

    sub.add_parser("learn", help="run one learning cycle").set_defaults(func=cmd_learn)

    train = sub.add_parser("train", help="train the nucleus")
    train.add_argument("--steps", type=int, default=None)
    train.add_argument("--resume", action="store_true")
    train.add_argument("--no-promote", action="store_true")
    train.set_defaults(func=cmd_train)

    sub.add_parser("models", help="list model versions").set_defaults(func=cmd_models)

    curriculum = sub.add_parser("curriculum", help="install or inspect the bundled curriculum")
    curriculum.add_argument("action", choices=["install", "stats"], nargs="?", default="install")
    curriculum.set_defaults(func=cmd_curriculum)

    lexicon = sub.add_parser("lexicon", help="seed and import open dictionaries")
    lexicon.add_argument("action", choices=["seed", "stats", "import-wordnet", "import-omw",
                                            "import-wiktextract", "validate"])
    lexicon.add_argument("--file", default=None)
    lexicon.add_argument("--download", action="store_true")
    lexicon.add_argument("--limit", type=int, default=None)
    lexicon.add_argument("--force", action="store_true")
    lexicon.set_defaults(func=cmd_lexicon)

    inbox = sub.add_parser("inbox", help="ingest files dropped in the inbox folder")
    inbox.add_argument("action", choices=["ingest"], nargs="?", default="ingest")
    inbox.set_defaults(func=cmd_inbox)

    knowledge = sub.add_parser("knowledge", help="search, rebuild index, show provenance")
    knowledge.add_argument("action", choices=["search", "rebuild", "where"])
    knowledge.add_argument("query", nargs="*")
    knowledge.add_argument("--limit", type=int, default=10)
    knowledge.add_argument("--tier", default=None, choices=[None, "learned", "understood", "stored"])
    knowledge.set_defaults(func=cmd_knowledge)

    project = sub.add_parser("project", help="run the engineering pipeline on a request")
    project.add_argument("name")
    project.add_argument("request", nargs="+")
    project.add_argument("--purpose", default=None)
    project.add_argument("--platforms", default=None)
    project.add_argument("--users", default=None)
    project.set_defaults(func=cmd_project)

    runtimes = sub.add_parser("runtimes", help="list every language runtime, installed or not")
    runtimes.add_argument("--install", metavar="KEY", help="show the package and its size for a runtime")
    runtimes.add_argument("--yes", action="store_true", help="actually install after you have seen the size")
    runtimes.set_defaults(func=cmd_runtimes)

    run = sub.add_parser("run", help="run a file with the runtime its extension points to")
    run.add_argument("file")
    run.add_argument("--serve", action="store_true", help="keep an HTML/CSS server running")
    run.set_defaults(func=cmd_run)

    lab = sub.add_parser("lab", help="run an allowlisted command in the sandbox")
    lab.add_argument("command", nargs="+")
    lab.set_defaults(func=cmd_lab)

    sub.add_parser("process", help="what is running right now, with CPU and memory").set_defaults(func=cmd_process)

    sub.add_parser("probe", help="test every research backend from this device's network").set_defaults(func=cmd_probe)

    ingest = sub.add_parser("ingest", help="progressive ingestion from Hugging Face")
    ingest.add_argument("--status", action="store_true")
    ingest.add_argument("--start", action="store_true")
    ingest.add_argument("--stop", action="store_true")
    ingest.add_argument("--step", action="store_true")
    ingest.add_argument("--source")
    ingest.add_argument("--rows", type=int, default=20)
    ingest.set_defaults(func=cmd_ingest)

    lab_verify = sub.add_parser("lab-verify", help="prove the lab is real Linux, with evidence")
    lab_verify.add_argument("--local", action="store_true",
                            help="run the same steps on the host Linux, clearly labelled as such")
    lab_verify.add_argument("--apt", action="store_true",
                            help="also run apt-get update and install a small package")
    lab_verify.set_defaults(func=cmd_lab_verify)

    backup = sub.add_parser("backup", help="export or import the knowledge database")
    backup.add_argument("action", choices=["export", "import"])
    backup.add_argument("path", nargs="?", default="")
    backup.set_defaults(func=cmd_backup)

    git = sub.add_parser("git", help="prepare a change, approve it, then push")
    git.add_argument("action", choices=["prepare", "approve", "push", "log"])
    git.add_argument("project", nargs="?", default="")
    git.add_argument("message", nargs="*")
    git.add_argument("--branch", default=None)
    git.add_argument("--request-id", default="")
    git.add_argument("--code", default="")
    git.add_argument("--remote", default="")
    git.set_defaults(func=cmd_git)

    sub.add_parser("health", help="one report: databases, indices, disk, numpy, model").set_defaults(func=cmd_health)

    lint = sub.add_parser("lint", help="check the dictionaries for broken examples and gaps")
    lint.add_argument("--no-examples", action="store_true")
    lint.set_defaults(func=cmd_lint)

    sub.add_parser("tokens", help="measure tokenizer behaviour on Arabic and English").set_defaults(func=cmd_tokens)
    return parser


def main(argv: List[str] | None = None) -> int:
    setup()
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except KeyboardInterrupt:
        print("\nstopped")
        return 130
    except Exception as exc:  # a clear message beats a traceback for the user
        print(f"{t(getattr(args,'lang','ar'),'error')}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
