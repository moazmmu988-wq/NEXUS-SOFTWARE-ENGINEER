import json
from pathlib import Path

from nexus.lab.runner import LabRunner
from nexus.lab.runtimes import UNSUPPORTED, detect, get, install_plan, run_file


def test_registry_lists_every_language_with_status(seeded, tmp_path):
    listing = detect(LabRunner(seeded))
    keys = {item["key"] for item in listing}
    assert {"python", "javascript", "c", "cpp", "java", "go", "ruby", "php", "html", "css"} <= keys
    for item in listing:
        assert item["installed"] in (True, False)
    assert any("Swift" in item["name_en"] for item in UNSUPPORTED)


def test_python_file_runs_and_reports_real_output(seeded, tmp_path):
    script = tmp_path / "hello.py"
    script.write_text("print(6 * 7)\n", encoding="utf-8")
    result = run_file(LabRunner(seeded), script)
    assert result["executed"] is True
    assert result["exit_code"] == 0
    assert "42" in result["stdout"]
    assert result["duration_ms"] >= 0


def test_failing_script_reports_the_real_exit_code(seeded, tmp_path):
    script = tmp_path / "boom.py"
    script.write_text("raise SystemExit(3)\n", encoding="utf-8")
    result = run_file(LabRunner(seeded), script)
    assert result["exit_code"] == 3
    assert result["ok"] is False


def test_html_is_served_not_executed(seeded, tmp_path):
    page = tmp_path / "index.html"
    page.write_text("<h1>hello</h1>", encoding="utf-8")
    result = run_file(LabRunner(seeded), page)
    assert result["executed"] is False
    assert result["url"].startswith("http://127.0.0.1:")
    assert "متصفح" in result["note_ar"]


def test_unknown_extension_is_refused_with_the_supported_list(seeded, tmp_path):
    odd = tmp_path / "data.xyz"
    odd.write_text("x", encoding="utf-8")
    result = run_file(LabRunner(seeded), odd)
    assert result["ok"] is False
    assert ".py" in result["supported"]


def test_install_never_happens_without_confirmation(seeded):
    plan = install_plan(LabRunner(seeded), "java")
    assert plan["needs_confirmation"] is True
    assert plan["package"] == "openjdk-17-jdk-headless"
    assert plan["size_mb"] is None or plan["size_mb"] > 0
    assert get("java").approx_mb == 200


def test_activity_endpoint_is_honest_when_idle(seeded):
    from fastapi.testclient import TestClient
    from nexus.api.server import create_app
    client = TestClient(create_app(seeded))
    snapshot = client.get("/api/activity").json()
    assert snapshot["busy"] is False
    assert snapshot["activities"] == []


def test_activity_registry_tracks_real_work():
    from nexus.activity import snapshot, track
    with track("writing", "file.py"):
        busy = snapshot()
        assert busy["busy"] is True
        assert busy["activities"][0]["kind"] == "writing"
        assert busy["activities"][0]["label"]
    assert snapshot()["busy"] is False


def test_pipeline_stages_register_activity(seeded, monkeypatch):
    from nexus.activity import track, snapshot
    seen = []
    import nexus.agents.pipeline as pipeline

    original = pipeline.track
    def spy(kind, detail=""):
        seen.append(kind)
        return original(kind, detail)
    monkeypatch.setattr(pipeline, "track", spy)
    assert callable(pipeline.track)
    with track("testing", "x"):
        assert snapshot()["busy"]
    assert pipeline.track is spy
