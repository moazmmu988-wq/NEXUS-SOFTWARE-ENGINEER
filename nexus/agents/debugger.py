"""Debugger: read a failure, name the cause, propose a concrete fix.

The rules below cover the failures generated projects actually hit. The
debugger never edits files by itself: it returns a diagnosis and a patch
suggestion, and the pipeline records both. That keeps every change visible.
"""
from __future__ import annotations

import re
from typing import Any, Dict, List

from .base import Agent, AgentContext, AgentResult

RULES: List[Dict[str, Any]] = [
    {"pattern": r"ModuleNotFoundError: No module named '([^']+)'",
     "cause": "dependency missing", "fix": "install the missing package: pip install {0}"},
    {"pattern": r"ImportError: cannot import name '([^']+)'",
     "cause": "wrong import path", "fix": "check the module exports {0} or fix the import path"},
    {"pattern": r"SyntaxError: (.+)", "cause": "syntax error",
     "fix": "fix the reported line: {0}"},
    {"pattern": r"IndentationError: (.+)", "cause": "indentation",
     "fix": "normalise indentation with spaces: {0}"},
    {"pattern": r"AssertionError", "cause": "behaviour differs from the test",
     "fix": "compare the test expectation with the implementation; fix whichever is wrong"},
    {"pattern": r"FileNotFoundError: .*'([^']+)'", "cause": "missing file",
     "fix": "create {0} or correct the path"},
    {"pattern": r"sqlite3\.OperationalError: (.+)", "cause": "database error",
     "fix": "check the schema/migration: {0}"},
    {"pattern": r"json\.decoder\.JSONDecodeError: (.+)", "cause": "invalid JSON",
     "fix": "guard the JSON read and fix the stored data: {0}"},
    {"pattern": r"KeyError: '([^']+)'", "cause": "missing key",
     "fix": "guard the lookup for key {0}"},
    {"pattern": r"TypeError: (.+)", "cause": "type mismatch", "fix": "fix the argument types: {0}"},
]


class Debugger(Agent):
    name = "debugger"
    role = "debugger"

    def diagnose(self, output: str) -> List[Dict[str, str]]:
        findings: List[Dict[str, str]] = []
        for rule in RULES:
            for match in re.finditer(rule["pattern"], output or ""):
                detail = match.group(1) if match.groups() else ""
                findings.append({
                    "cause": rule["cause"],
                    "detail": detail,
                    "fix": rule["fix"].format(detail) if "{0}" in rule["fix"] else rule["fix"],
                    "evidence": match.group(0)[:200],
                })
                break
        if not findings and output.strip():
            findings.append({"cause": "unclassified failure", "detail": "",
                             "fix": "read the traceback and add a test that reproduces it",
                             "evidence": output.strip().splitlines()[-1][:200]})
        return findings

    def run(self, task: Dict[str, Any], ctx: AgentContext) -> AgentResult:
        output = str(task.get("output") or "")
        findings = self.diagnose(output)
        advice = ""
        if findings:
            advice = ctx.teacher_advice("\n".join(f["evidence"] for f in findings))
        return AgentResult(ok=bool(findings),
                           summary=(f"{len(findings)} سبب محتمل" if findings else "لا أخطاء في المخرجات"),
                           notes=[f"{f['cause']}: {f['fix']}" for f in findings] +
                                 ([f"teacher: {advice[:400]}"] if advice else []),
                           data={"findings": findings, "teacher_advice": advice})
