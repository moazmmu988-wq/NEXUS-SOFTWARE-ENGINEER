"""Software Architect: design the project structure before any code is written."""
from __future__ import annotations

import json
from typing import Any, Dict, List

from .base import Agent, AgentContext, AgentResult

LAYOUTS = {
    "api": ["app/main.py", "app/__init__.py", "requirements.txt", "tests/test_api.py", "README.md"],
    "web": ["site/index.html", "site/styles.css", "site/app.js", "tests/test_site.py", "README.md"],
    "cli": ["cli.py", "nexus_cli/__init__.py", "tests/test_cli.py", "README.md"],
    "library": ["package/__init__.py", "package/core.py", "tests/test_core.py", "README.md"],
}


class Architect(Agent):
    name = "architect"
    role = "software_architect"

    def run(self, task: Dict[str, Any], ctx: AgentContext) -> AgentResult:
        plan_path = ctx.root / "docs" / "plan.json"
        plan = json.loads(plan_path.read_text(encoding="utf-8")) if plan_path.exists() else {}
        kind = plan.get("kind", "cli")
        features: List[str] = plan.get("features", [])
        files = LAYOUTS.get(kind, LAYOUTS["cli"])

        components = {
            "api": ["HTTP layer (FastAPI)", "feature handlers", "tests via TestClient"],
            "web": ["static page", "styles", "browser logic", "structural tests"],
            "cli": ["argument parser", "command handlers", "tests via subprocess"],
            "library": ["core module", "public functions", "unit tests"],
        }[kind]

        architecture = {
            "kind": kind,
            "components": components,
            "files": files,
            "features": features,
            "data_flow": "request -> handler -> response; every handler is covered by a test",
            "constraints": [
                "no secrets in code",
                "no network calls in generated code by default",
                "each module testable on its own",
            ],
        }
        ctx.write("docs/architecture.json", json.dumps(architecture, ensure_ascii=False, indent=2))
        md = [f"# معمارية المشروع: {plan.get('name','project')}", "",
              f"**النوع:** {kind}", "", "## المكوّنات"]
        md += [f"- {c}" for c in components]
        md += ["", "## الملفات المخططة"] + [f"- `{f}`" for f in files]
        md += ["", "## الميزات المطلوبة"] + ([f"- {f}" for f in features] or ["- لا شيء محدد"])
        md += ["", "## القيود"] + [f"- {c}" for c in architecture["constraints"]]
        ctx.write("docs/architecture.md", "\n".join(md) + "\n")
        return AgentResult(ok=True, summary=f"معمارية {kind} بعدد {len(files)} ملف",
                           artifacts=["docs/architecture.json", "docs/architecture.md"],
                           data=architecture)
