"""Optional local teacher over llama.cpp on localhost.

The teacher is a *separate*, ready-made small model that NEXUS may consult. It
is never the mind of NEXUS: the nucleus in nexus/model trains and is evaluated
on its own, and every part of NEXUS keeps working when the teacher is absent
(``Teacher.available()`` returns False and callers fall back).

Rules this module enforces:

* Only ``http://127.0.0.1`` or ``http://localhost`` endpoints are accepted. No
  remote model is ever called, so nothing private leaves the phone.
* Prompts are sanitised first: anything that looks like a key, token or
  password is refused rather than sent.
* Timeouts and maximum answer length come from config.
* Teacher output is stored as *unverified* material and must be checked against
  a licensed source before it is treated as knowledge (see learning/loop.py).
"""
from __future__ import annotations

import json
import re
import urllib.error
import urllib.request
from typing import Dict, List, Optional

from . import config
from .logging_setup import get_logger

log = get_logger("teacher")

SECRET_PATTERNS = [
    re.compile(r"(?i)\b(api[_-]?key|token|secret|password|passwd|bearer)\b\s*[:=]\s*\S+"),
    re.compile(r"\bsk-[A-Za-z0-9]{16,}\b"),
    re.compile(r"\bAIza[0-9A-Za-z_\-]{20,}\b"),
    re.compile(r"\bghp_[A-Za-z0-9]{20,}\b"),
    re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
]


def contains_secret(text: str) -> bool:
    return any(p.search(text or "") for p in SECRET_PATTERNS)


def redact(text: str) -> str:
    out = text or ""
    for pattern in SECRET_PATTERNS:
        out = pattern.sub("[REDACTED]", out)
    return out


class TeacherUnavailable(RuntimeError):
    pass


class Teacher:
    def __init__(self, cfg: Optional[Dict] = None):
        full = cfg or config.load_config()
        t = full["teacher"]
        self.enabled = bool(t["enabled"])
        self.base_url = str(t["base_url"]).rstrip("/")
        self.model_name = str(t["model_name"])
        self.model_path = str(t["model_path"])
        self.timeout = int(t["timeout_seconds"])
        self.max_tokens = int(t["max_tokens"])
        self.temperature = float(t["temperature"])
        self.allow_distillation = bool(t["allow_distillation"])
        self.verify_against_sources = bool(t["verify_against_sources"])
        self._checked: Optional[bool] = None

    # -- guards -----------------------------------------------------------
    def _endpoint_allowed(self) -> bool:
        return self.base_url.startswith("http://127.0.0.1") or self.base_url.startswith("http://localhost")

    def available(self) -> bool:
        """True only if enabled, local, and the llama.cpp server answers."""
        if not self.enabled or not self._endpoint_allowed():
            return False
        if self._checked is not None:
            return self._checked
        try:
            with urllib.request.urlopen(f"{self.base_url}/health", timeout=3) as resp:
                self._checked = resp.status == 200
        except (urllib.error.URLError, OSError, ValueError):
            try:
                with urllib.request.urlopen(f"{self.base_url}/v1/models", timeout=3) as resp:
                    self._checked = resp.status == 200
            except (urllib.error.URLError, OSError, ValueError):
                self._checked = False
        return bool(self._checked)

    def reset_availability_cache(self) -> None:
        self._checked = None

    # -- core call --------------------------------------------------------
    def complete(self, prompt: str, system: str = "", max_tokens: Optional[int] = None) -> str:
        if not self.available():
            raise TeacherUnavailable(
                "teacher is disabled or the local llama.cpp server is not answering "
                f"at {self.base_url}"
            )
        if contains_secret(prompt) or contains_secret(system):
            raise ValueError("refusing to send a prompt that looks like it contains a secret")
        messages: List[Dict[str, str]] = []
        if system:
            messages.append({"role": "system", "content": system})
        messages.append({"role": "user", "content": prompt})
        body = json.dumps({
            "model": self.model_name,
            "messages": messages,
            "max_tokens": int(max_tokens or self.max_tokens),
            "temperature": self.temperature,
            "stream": False,
        }).encode("utf-8")
        request = urllib.request.Request(
            f"{self.base_url}/v1/chat/completions", data=body,
            headers={"Content-Type": "application/json"}, method="POST")
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                payload = json.loads(resp.read().decode("utf-8", errors="replace"))
        except (urllib.error.URLError, OSError, ValueError) as exc:
            self._checked = False
            raise TeacherUnavailable(f"teacher request failed: {exc}") from exc
        try:
            return str(payload["choices"][0]["message"]["content"]).strip()
        except (KeyError, IndexError, TypeError) as exc:
            raise TeacherUnavailable(f"unexpected teacher response shape: {exc}") from exc

    # -- study helpers ----------------------------------------------------
    def explain(self, concept: str, level: str = "beginner") -> str:
        system = ("You are a programming teacher. Explain precisely and briefly in the "
                  "language of the question. No invented APIs.")
        prompt = f"اشرح المفهوم التالي لمستوى {level} مع مثال قصير:\n{concept}"
        return self.complete(prompt, system)

    def quiz(self, concept: str, count: int = 3) -> str:
        prompt = (f"اكتب {count} أسئلة قصيرة مع إجاباتها للتحقق من فهم: {concept}\n"
                  "نسّق كل سؤال ثم الإجابة في السطر التالي.")
        return self.complete(prompt)

    def review(self, text: str) -> str:
        prompt = ("راجع النص البرمجي التالي: هل فيه خطأ؟ اقترح تصحيحاً محدداً فقط إن وجدت خطأ.\n\n"
                  + redact(text)[:4000])
        return self.complete(prompt)

    def status(self) -> Dict:
        return {
            "enabled": self.enabled,
            "local_only": self._endpoint_allowed(),
            "reachable": self.available(),
            "base_url": self.base_url,
            "model_path": self.model_path,
            "allow_distillation": self.allow_distillation,
            "timeout_seconds": self.timeout,
            "max_tokens": self.max_tokens,
        }
