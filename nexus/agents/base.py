"""Shared agent plumbing: context, results, nucleus access, external assistants.

Every role implements the same interface (``run(task, ctx) -> AgentResult``) so
the pipeline can drive them uniformly and every step is testable alone.

On honesty: the nucleus is a very small model. Roles use it only to draft short
prose (a README paragraph, a task description) and label that draft as
nucleus-written. Code is produced from the templates in developer.py, which is
real, working code, and every generated file says where it came from. When the
local teacher is available, roles may ask it for a review, and the result is
recorded as teacher advice, never as a verified fact.
"""
from __future__ import annotations

import json
import os
import sqlite3
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .. import config, db
from ..lab.runner import LabRunner
from ..logging_setup import get_logger
from ..teacher import Teacher, TeacherUnavailable

log = get_logger("agents")


@dataclass
class AgentResult:
    ok: bool
    summary: str
    artifacts: List[str] = field(default_factory=list)
    notes: List[str] = field(default_factory=list)
    data: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict:
        return {"ok": self.ok, "summary": self.summary, "artifacts": self.artifacts,
                "notes": self.notes, "data": self.data}


@dataclass
class AgentContext:
    conn: sqlite3.Connection
    cfg: Dict[str, Any]
    project_id: int
    root: Path
    lab: LabRunner
    teacher: Teacher
    model: Any = None
    tokenizer: Any = None

    def write(self, relative: str, content: str) -> Path:
        path = (self.root / relative).resolve()
        if not str(path).startswith(str(self.root.resolve())):
            raise ValueError(f"refusing to write outside the project: {relative}")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
        return path

    def read(self, relative: str) -> str:
        return (self.root / relative).read_text(encoding="utf-8")

    def list_files(self) -> List[str]:
        return sorted(str(p.relative_to(self.root)) for p in self.root.rglob("*")
                      if p.is_file() and "__pycache__" not in str(p))

    def nucleus_draft(self, prompt: str, max_new_tokens: int = 48) -> Optional[str]:
        """Ask the nucleus for text. Returns None when no nucleus is available."""
        if self.model is None or self.tokenizer is None:
            return None
        try:
            import numpy as np
            ids = self.tokenizer.encode(prompt, add_bos=True)[-self.model.cfg.context_len:]
            arr = np.asarray([ids], dtype=np.int64)
            out = self.model.generate(arr, max_new_tokens=max_new_tokens, temperature=0.8, top_k=40)
            return self.tokenizer.decode(out[0].tolist()[len(ids):]).strip()
        except Exception as exc:  # generation must never break a build
            log.warning("nucleus generation failed: %s", exc)
            return None

    def teacher_advice(self, text: str) -> str:
        try:
            return self.teacher.review(text)
        except (TeacherUnavailable, ValueError) as exc:
            return f"(teacher unavailable: {exc})"


class Agent:
    name = "agent"
    role = "agent"

    def run(self, task: Dict[str, Any], ctx: AgentContext) -> AgentResult:  # pragma: no cover
        raise NotImplementedError


class ExternalAssistant:
    """Optional external assistant over an official API, only with user approval.

    Disabled by default. It requires both ``agents.allow_external_apis`` in the
    config and an endpoint + key in the environment (never in code or in the
    repository). It is only used when the user has explicitly enabled it, per
    spec section 9 item 89, and it refuses to send anything that looks secret.
    """

    def __init__(self, cfg: Optional[Dict] = None):
        full = cfg or config.load_config()
        self.enabled = bool(full["agents"].get("allow_external_apis", False))
        self.url = os.environ.get("NEXUS_EXTERNAL_API_URL", "").rstrip("/")
        self.key = os.environ.get("NEXUS_EXTERNAL_API_KEY", "")
        self.model = os.environ.get("NEXUS_EXTERNAL_MODEL", "")
        self.timeout = 60

    def configured(self) -> bool:
        return bool(self.enabled and self.url and self.key)

    def status(self) -> Dict:
        return {"enabled": self.enabled, "configured": self.configured(),
                "model": self.model or "(not set)",
                "note": "external assistants stay off until the user enables them in settings"}

    def complete(self, prompt: str) -> str:
        if not self.configured():
            raise RuntimeError("external assistant is not enabled or not configured")
        from ..teacher import contains_secret
        if contains_secret(prompt):
            raise ValueError("refusing to send content that looks secret to an external service")
        body = json.dumps({"model": self.model or "default",
                           "messages": [{"role": "user", "content": prompt}]}).encode()
        request = urllib.request.Request(
            f"{self.url}/v1/chat/completions", data=body,
            headers={"Content-Type": "application/json",
                     "Authorization": f"Bearer {self.key}"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8", errors="replace"))
            return str(payload["choices"][0]["message"]["content"]).strip()
        except (urllib.error.URLError, OSError, ValueError, KeyError, IndexError) as exc:
            raise RuntimeError(f"external assistant call failed: {exc}") from exc
