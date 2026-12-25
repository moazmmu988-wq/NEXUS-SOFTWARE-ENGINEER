import json

from nexus.agents.pipeline import ProjectPipeline
from nexus.lab.runner import LabRunner


def test_lab_allowlist_and_shell_operators(conn):
    lab = LabRunner(conn)
    assert lab.validate("rm -rf /")[0] is False
    assert lab.validate("ls; rm -rf /")[0] is False
    ok, _, argv = lab.validate("python3 -c print(1)")
    assert ok and argv[0] == "python3"


def test_lab_runs_and_records(conn):
    lab = LabRunner(conn)
    result = lab.run(["python3", "-c", "print(6*7)"])
    assert result.exit_code == 0
    assert "42" in result.stdout
    assert conn.execute("SELECT COUNT(*) FROM lab_runs").fetchone()[0] == 1


def test_intake_gate_refuses_build_without_answers(conn):
    from nexus.agents.pipeline import IntakeRequired
    pipeline = ProjectPipeline(conn)
    project_id = pipeline.create_project("gate", "أريد أداة cli")
    try:
        pipeline.run(project_id)
        assert False, "the build should have been refused"
    except IntakeRequired as exc:
        assert {question["id"] for question in exc.questions} == {"purpose", "platforms", "users"}


def test_pipeline_builds_tests_and_reviews(conn):
    pipeline = ProjectPipeline(conn)
    project_id = pipeline.create_project("calc", "أريد أداة cli فيها إضافة مهام وعرض قائمة وإحصاءات",
                                         intake={"purpose": "إدارة مهام", "platforms": "linux",
                                                 "users": "المستخدم"})
    result = pipeline.run(project_id)
    assert result["tests"]["summary"]["pass"] >= 1
    targets = {item["target"]: item["status"] for item in result["tests"]["targets"]}
    assert targets["linux"] in ("pass", "fail")
    assert targets["android"] == "not_applicable"  # a CLI has no web output, and says so
    assert result["status"] in ("done", "needs_work")
    assert any(task["role"] == "tester" for task in result["tasks"])
    assert "docs/review.json" in result["files"]
    assert (json.loads((__import__("pathlib").Path(result["root"]) / "docs" / "review.json")
                       .read_text(encoding="utf-8"))["verdict"] in ("pass", "needs_work"))


def test_reviewer_blocks_secrets(tmp_path):
    from nexus.agents.base import AgentContext
    from nexus.agents.reviewer import Reviewer
    from nexus.lab.runner import LabRunner
    from nexus.teacher import Teacher
    from nexus import config
    root = tmp_path / "proj"
    (root / "tests").mkdir(parents=True)
    (root / "README.md").write_text("# p", encoding="utf-8")
    (root / "app.py").write_text('API_KEY = "sk-abcdefghijklmnop1234"\n', encoding="utf-8")
    ctx = AgentContext(conn=None, cfg=config.load_config(), project_id=1, root=root,
                       lab=LabRunner.__new__(LabRunner), teacher=Teacher())
    result = Reviewer().run({}, ctx)
    assert result.data["verdict"] == "blocked"
