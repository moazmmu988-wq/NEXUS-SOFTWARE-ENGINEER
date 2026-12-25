"""Validation gate between the three knowledge tiers.

    learned     raw material as it arrived (page, file, note). Untrusted.
    understood  what NEXUS derived from it (concept, summary, example).
    stored      what passed this gate; the only tier training may read.

Nothing moves to ``stored`` without a recorded verdict. A rejection is written
to ``validation_events`` with its reason, so nothing is ever dropped silently.
"""
from __future__ import annotations

import re
import sqlite3
from typing import Any, Dict, Optional

from . import config, db
from .lab.runner import LabRunner
from .teacher import contains_secret

PLACEHOLDER_MARKERS = ("TODO", "FIXME", "NotImplementedError")
PYTHON_BLOCK = re.compile(r"```(?:python|py)?\n(.*?)```", re.DOTALL)
UNSAFE_CODE = re.compile(r"(os\.system|subprocess|socket|shutil\.rmtree|eval\(|exec\(|__import__|ctypes)")
MIN_CONTENT_CHARS = 200


class Validator:
    def __init__(self, conn: sqlite3.Connection, cfg: Optional[Dict] = None,
                 lab: Optional[LabRunner] = None):
        self.conn = conn
        self.cfg = cfg or config.load_config()
        self.lab = lab or LabRunner(conn, self.cfg)
        self.allowed = set(self.cfg["research"].get("allowed_licenses", [])) | {"user-supplied"}

    def _reject(self, item: sqlite3.Row, reason: str) -> Dict[str, Any]:
        db.record_validation(self.conn, item_id=item["id"], verdict="rejected", reason=reason,
                             from_tier=item["tier"], to_tier=item["tier"])
        return {"item_id": item["id"], "title": item["title"], "verdict": "rejected",
                "reason": reason, "tier": item["tier"]}

    def validate(self, item_id: int) -> Dict[str, Any]:
        item = self.conn.execute("SELECT * FROM knowledge_items WHERE id=?", (item_id,)).fetchone()
        if item is None:
            return {"item_id": item_id, "verdict": "rejected", "reason": "item not found"}
        content = item["content"] or ""
        license_name = item["license"] or ""

        if license_name not in self.allowed:
            return self._reject(item, f"licence '{license_name or 'none'}' is not allowed for stored knowledge")
        if not (item["source_name"] or "").strip():
            return self._reject(item, "no source recorded; unattributable knowledge cannot be stored")
        code_blocks = PYTHON_BLOCK.findall(content)
        if len(content.strip()) < MIN_CONTENT_CHARS and not code_blocks:
            return self._reject(item, f"content too short ({len(content.strip())} chars) to be knowledge")
        if contains_secret(content):
            return self._reject(item, "content looks like it contains a secret")
        for marker in PLACEHOLDER_MARKERS:
            if marker in content:
                return self._reject(item, f"content contains a placeholder marker ({marker})")
        duplicate = self.conn.execute(
            "SELECT id FROM knowledge_items WHERE sha256=? AND tier='stored' AND id<>?",
            (item["sha256"], item["id"])).fetchone()
        if duplicate is not None:
            return self._reject(item, f"duplicate of stored item {duplicate['id']}")

        if code_blocks and self.cfg["learning"].get("verify_examples", True):
            for code in code_blocks[:2]:
                if UNSAFE_CODE.search(code):
                    return self._reject(item, "example uses unsafe calls and cannot be verified")
                run = self.lab.verify_python(code, timeout=int(self.cfg["learning"]["example_timeout_seconds"]))
                if not run.ok:
                    return self._reject(item, f"example failed when run: {run.stderr.strip()[:160]}")

        db.set_tier(self.conn, item_id, "stored", verified=True)
        db.record_validation(self.conn, item_id=item_id, verdict="accepted",
                             reason="licence allowed, source recorded, content sufficient, examples ran",
                             from_tier=item["tier"], to_tier="stored")
        return {"item_id": item_id, "title": item["title"], "verdict": "accepted",
                "reason": "promoted to stored", "tier": "stored"}

    def validate_tier(self, tier: str = "understood", limit: int = 50) -> Dict[str, Any]:
        results = []
        for row in db.items_by_tier(self.conn, tier, limit=limit):
            results.append(self.validate(row["id"]))
        accepted = sum(1 for r in results if r["verdict"] == "accepted")
        return {"checked": len(results), "accepted": accepted,
                "rejected": len(results) - accepted, "results": results}
