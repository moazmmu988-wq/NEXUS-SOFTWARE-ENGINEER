"""Tester: write real tests for the generated project and run them in the lab."""
from __future__ import annotations

import json
from typing import Any, Dict, List

from .base import Agent, AgentContext, AgentResult

API_TESTS = '''"""{name} - tests written by NEXUS SOFTWARE ENGINEER."""
import os
import tempfile

os.environ.setdefault("{env_prefix}_DB", os.path.join(tempfile.mkdtemp(), "test.db"))

from fastapi.testclient import TestClient  # noqa: E402
from app.main import app  # noqa: E402

client = TestClient(app)


def test_health():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json()["status"] == "ok"


def test_create_and_list():
    created = client.post("/items", json={{"title": "first", "body": "hello"}})
    assert created.status_code == 200
    assert created.json()["id"] >= 1
    listing = client.get("/items").json()
    assert any(item["title"] == "first" for item in listing)


def test_get_and_delete():
    created = client.post("/items", json={{"title": "temp"}}).json()
    assert client.get(f"/items/{{created['id']}}").status_code == 200
    assert client.delete(f"/items/{{created['id']}}").status_code == 200
    assert client.get(f"/items/{{created['id']}}").status_code == 404


def test_search():
    client.post("/items", json={{"title": "needle", "body": "haystack"}})
    found = client.get("/items", params={{"q": "needle"}}).json()
    assert found and all("needle" in (item["title"] + item["body"]).lower() for item in found)


def test_stats():
    assert "items" in client.get("/stats").json()
'''

CLI_TESTS = '''"""{name} - tests written by NEXUS SOFTWARE ENGINEER."""
import json
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
STORE = ROOT / "test-tasks.json"


def run(*args):
    env = dict(os.environ, {env_prefix}_STORE=str(STORE))
    return subprocess.run([sys.executable, str(ROOT / "cli.py"), *args],
                          capture_output=True, text=True, env=env, cwd=str(ROOT))


def setup_function():
    if STORE.exists():
        STORE.unlink()


def test_add_and_list():
    assert run("add", "مهمة أولى").returncode == 0
    out = run("list").stdout
    assert "مهمة أولى" in out


def test_done():
    run("add", "مهمة")
    assert run("done", "1").returncode == 0
    assert "[x]" in run("list").stdout


def test_delete_missing_returns_error():
    assert run("delete", "999").returncode == 1


def test_stats():
    run("add", "one")
    run("add", "two")
    out = run("stats").stdout
    assert "total=2" in out
'''

WEB_TESTS = '''"""{name} - tests written by NEXUS SOFTWARE ENGINEER."""
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def test_index_has_structure():
    html = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
    for needle in ("add-form", "item-input", "search", "items", "app.js", "styles.css"):
        assert needle in html


def test_script_is_wired():
    js = (ROOT / "site" / "app.js").read_text(encoding="utf-8")
    assert "localStorage" in js
    assert "add-form" in js


def test_styles_exist():
    css = (ROOT / "site" / "styles.css").read_text(encoding="utf-8")
    assert "body" in css and "border-radius" in css
'''

LIB_TESTS = '''"""{name} - tests written by NEXUS SOFTWARE ENGINEER."""
from package.core import (summarise, top_words, unique_preserving_order,
                          word_counts)


def test_word_counts_ignores_case():
    assert word_counts("Hello hello WORLD") == {{"hello": 2, "world": 1}}


def test_top_words_orders_by_count():
    assert top_words("a a b", limit=1)[0][0] == "a"


def test_summarise_truncates():
    text = " ".join(f"w{{i}}" for i in range(30))
    assert summarise(text, max_words=5).endswith("...")


def test_unique_preserving_order():
    assert unique_preserving_order(["b", "a", "b"]) == ["b", "a"]
'''


class Tester(Agent):
    name = "tester"
    role = "tester"

    def run(self, task: Dict[str, Any], ctx: AgentContext) -> AgentResult:
        arch_path = ctx.root / "docs" / "architecture.json"
        arch = json.loads(arch_path.read_text(encoding="utf-8")) if arch_path.exists() else {}
        kind = arch.get("kind", "cli")
        name = ctx.root.name
        env_prefix = "".join(ch if ch.isalnum() else "_" for ch in name).upper()[:16] or "APP"
        template = {"api": API_TESTS, "web": WEB_TESTS, "cli": CLI_TESTS,
                    "library": LIB_TESTS}[kind]
        test_file = {"api": "tests/test_api.py", "web": "tests/test_site.py",
                     "cli": "tests/test_cli.py", "library": "tests/test_core.py"}[kind]
        ctx.write(test_file, template.format(name=name, env_prefix=env_prefix))
        ctx.write("tests/__init__.py", "")
        result = ctx.lab.run(["python3", "-m", "pytest", "-q"], cwd=ctx.root, timeout=180)
        passed = result.exit_code == 0
        summary = ("كل الاختبارات نجحت" if passed
                   else f"فشل الاختبارات (exit={result.exit_code})")
        return AgentResult(ok=passed, summary=summary, artifacts=[test_file],
                           notes=[result.stdout[-1500:], result.stderr[-800:]] if not passed else [],
                           data={"exit_code": result.exit_code,
                                 "stdout": result.stdout[-4000:],
                                 "stderr": result.stderr[-2000:]})
