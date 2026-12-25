"""Ask a hosted model API when nothing local answers the question.

The local knowledge always answers first. Only when no layer has a relevant
answer does this module ask a configured API (Gemini or any OpenAI-compatible
endpoint), and whatever comes back is stored as a learned row so the same
question is answered locally next time. Keys are read from the environment or
the config file; they are never written into code or logs.
"""
from __future__ import annotations

import json
import os
import urllib.error
import urllib.request
from typing import Any, Dict, Optional

from . import config

PROMPT_AR = ("أجب عن سؤال البرمجة التالي بالعربية باختصار ودقة. "
             "لو مش متأكد قول إنك مش متأكد. السؤال: {q}")
PROMPT_EN = ("Answer this software question briefly and accurately. "
             "If you are not sure, say so. Question: {q}")


class ModelAPI:
    """A thin client over a hosted chat API, with no key ever logged."""

    def __init__(self, settings: Optional[Dict[str, Any]] = None):
        if settings is not None:
            self.settings = settings
        else:
            try:
                self.settings = (config.load_config() or {}).get("model_api") or {}
            except Exception:  # a broken config must never block answering
                self.settings = {}
        self.last_error = ""

    # -- configuration ----------------------------------------------------
    def _value(self, key: str, env_key: str = "") -> str:
        value = str(self.settings.get(key) or "")
        if not value and env_key:
            value = os.environ.get(env_key, "")
        return value.strip()

    def _gemini_key(self) -> str:
        return self._value("gemini_api_key", self.settings.get("gemini_key_env") or "GEMINI_API_KEY")

    def _api_key(self) -> str:
        return self._value("api_key", self.settings.get("api_key_env") or "NEXUS_API_KEY")

    @property
    def provider(self) -> str:
        chosen = str(self.settings.get("provider") or "auto").lower()
        if chosen in ("gemini", "openai"):
            return chosen
        if self._gemini_key():
            return "gemini"
        if self._api_key():
            return "openai"
        return ""

    def available(self) -> bool:
        if not bool(self.settings.get("enabled", True)):
            return False
        return bool(self.provider)

    @property
    def name(self) -> str:
        provider = self.provider
        if provider == "gemini":
            return "gemini:" + str(self.settings.get("gemini_model") or "gemini-1.5-flash")
        if provider == "openai":
            return "api:" + str(self.settings.get("model") or "gpt-4o-mini")
        return "api:unconfigured"

    # -- requests ---------------------------------------------------------
    def _post(self, url: str, payload: Dict[str, Any], headers: Dict[str, str]) -> Dict[str, Any]:
        body = json.dumps(payload).encode("utf-8")
        request = urllib.request.Request(url, data=body, method="POST")
        request.add_header("Content-Type", "application/json")
        for key, value in headers.items():
            request.add_header(key, value)
        timeout = float(self.settings.get("timeout_seconds") or 30)
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return json.loads(response.read().decode("utf-8", "replace"))

    def ask(self, question: str, lang: str = "ar") -> Optional[str]:
        """Return the API's answer text, or None when it could not answer."""
        self.last_error = ""
        provider = self.provider
        if not provider:
            self.last_error = "no API key configured (set NEXUS_API_KEY or GEMINI_API_KEY)"
            return None
        prompt = (PROMPT_EN if str(lang).lower().startswith("en") else PROMPT_AR).format(q=question)
        try:
            if provider == "gemini":
                model = str(self.settings.get("gemini_model") or "gemini-1.5-flash")
                url = ("https://generativelanguage.googleapis.com/v1beta/models/"
                       f"{model}:generateContent?key={self._gemini_key()}")
                data = self._post(url, {"contents": [{"parts": [{"text": prompt}]}]}, {})
                parts = (data.get("candidates") or [{}])[0].get("content", {}).get("parts") or []
                text = "".join(part.get("text", "") for part in parts)
            else:
                base = str(self.settings.get("base_url") or "https://api.openai.com/v1").rstrip("/")
                model = str(self.settings.get("model") or "gpt-4o-mini")
                data = self._post(f"{base}/chat/completions",
                                  {"model": model, "temperature": 0.2,
                                   "messages": [{"role": "user", "content": prompt}]},
                                  {"Authorization": f"Bearer {self._api_key()}"})
                text = ((data.get("choices") or [{}])[0].get("message") or {}).get("content", "")
        except urllib.error.HTTPError as exc:
            self.last_error = f"HTTP {exc.code}"
            return None
        except (urllib.error.URLError, OSError, ValueError) as exc:
            self.last_error = f"{type(exc).__name__}: {exc}"
            return None
        text = (text or "").strip()
        limit = int(self.settings.get("max_answer_chars") or 1200)
        return text[:limit] if text else None
