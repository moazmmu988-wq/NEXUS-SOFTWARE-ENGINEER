"""Reviewer: static quality and security review of the generated project.

Checks are concrete and each one returns evidence: leftover TODO/pass bodies,
hard-coded secrets, dangerous calls, oversized files, missing tests and missing
README. The pipeline refuses to mark a project ready while a critical finding
is open, which is how spec item 90 ("never merge unreviewed files") is enforced.
"""
from __future__ import annotations

import json
import re
from typing import Any, Dict, List

from .base import Agent, AgentContext, AgentResult

SECRET_PATTERNS = [
    (r"(?i)(api[_-]?key|secret|password|token)\s*=\s*['\"][^'\"]{8,}['\"]", "hard-coded secret"),
    (r"\bsk-[A-Za-z0-9]{16,}\b", "openai-style key"),
    (r"\bAIza[0-9A-Za-z_\-]{20,}\b", "google api key"),
    (r"\bghp_[A-Za-z0-9]{20,}\b", "github token"),
]
DANGEROUS = [
    (r"\beval\(", "eval() call"),
    (r"\bexec\(", "exec() call"),
    (r"os\.system\(", "os.system call"),
    (r"subprocess\.(?:call|run|Popen)\([^)]*shell\s*=\s*True", "shell=True"),
    (r"pickle\.loads?\(", "pickle deserialization"),
]
PLACEHOLDERS = [
    (r"#\s*TODO", "TODO comment"),
    (r"#\s*FIXME", "FIXME comment"),
    (r"(?m)^\s*pass\s*$", "bare pass"),
    (r"raise NotImplementedError", "NotImplementedError"),
]
MAX_FILE_BYTES = 400_000
TEXT_SUFFIXES = {".py", ".js", ".html", ".css", ".json", ".md", ".txt", ".sh", ".yaml", ".yml"}


class Reviewer(Agent):
    name = "reviewer"
    role = "reviewer"

    def review_file(self, path, root) -> List[Dict[str, str]]:
        findings: List[Dict[str, str]] = []
        if path.suffix.lower() not in TEXT_SUFFIXES:
            return findings
        size = path.stat().st_size
        rel = str(path.relative_to(root))
        if size > MAX_FILE_BYTES:
            findings.append({"severity": "high", "file": rel,
                             "issue": f"file too large ({size} bytes)", "line": ""})
        text = path.read_text(encoding="utf-8", errors="replace")
        for lineno, line in enumerate(text.splitlines(), start=1):
            for pattern, label in SECRET_PATTERNS:
                if re.search(pattern, line):
                    findings.append({"severity": "critical", "file": rel, "line": str(lineno),
                                     "issue": label})
            for pattern, label in DANGEROUS:
                if re.search(pattern, line):
                    findings.append({"severity": "high", "file": rel, "line": str(lineno),
                                     "issue": label})
            for pattern, label in PLACEHOLDERS:
                if re.search(pattern, line):
                    findings.append({"severity": "medium", "file": rel, "line": str(lineno),
                                     "issue": label})
        return findings

    def run(self, task: Dict[str, Any], ctx: AgentContext) -> AgentResult:
        files = ctx.list_files()
        findings: List[Dict[str, str]] = []
        for rel in files:
            findings.extend(self.review_file(ctx.root / rel, ctx.root))
        has_tests = any(f.startswith("tests/") and f.endswith(".py") for f in files)
        has_readme = any(f.lower().endswith("readme.md") for f in files)
        if not has_tests:
            findings.append({"severity": "high", "file": "-", "line": "",
                             "issue": "no tests directory with python tests"})
        if not has_readme:
            findings.append({"severity": "medium", "file": "-", "line": "",
                             "issue": "no README"})
        critical = [f for f in findings if f["severity"] == "critical"]
        high = [f for f in findings if f["severity"] == "high"]
        verdict = "blocked" if critical else ("needs_work" if high else "pass")
        report = {"verdict": verdict, "files_reviewed": len(files),
                  "critical": len(critical), "high": len(high),
                  "findings": findings}
        ctx.write("docs/review.json", json.dumps(report, ensure_ascii=False, indent=2))
        lines = [f"# مراجعة الكود — {verdict}", "", f"ملفات: {len(files)}",
                 f"حرجة: {len(critical)} | عالية: {len(high)}", ""]
        lines += [f"- [{f['severity']}] {f['file']}:{f['line']} — {f['issue']}" for f in findings]
        ctx.write("docs/review.md", "\n".join(lines) + "\n")
        return AgentResult(ok=verdict == "pass",
                           summary=f"مراجعة: {verdict} ({len(critical)} حرجة، {len(high)} عالية)",
                           artifacts=["docs/review.json", "docs/review.md"],
                           notes=[f["issue"] for f in findings[:10]],
                           data=report)
