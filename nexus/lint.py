"""Corpus lint: the checks that keep the dictionaries honest.

Reports broken examples, missing translations, duplicate terms, missing
questions, and entries that are too thin to teach. It never edits anything; it
prints what is wrong so the next authoring pass can fix it.
"""
from __future__ import annotations

import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List

from .curriculum import Curriculum

REQUIRED = ("term_ar", "term_en", "definition_short", "explanation_long",
            "explanation_simple", "definition_short_en", "explanation_long_en",
            "explanation_simple_en")
MIN_LONG_CHARS = 160


@dataclass
class Issue:
    dictionary: str
    entry_id: str
    kind: str
    detail: str

    def to_dict(self) -> Dict:
        return {"dictionary": self.dictionary, "entry": self.entry_id,
                "kind": self.kind, "detail": self.detail}


def _run_python(code: str, timeout: int = 10) -> tuple[bool, str]:
    with tempfile.NamedTemporaryFile("w", suffix=".py", delete=False, encoding="utf-8") as handle:
        handle.write(code)
        path = handle.name
    try:
        result = subprocess.run([sys.executable, path], capture_output=True, text=True,
                                timeout=timeout)
        return result.returncode == 0, (result.stderr or result.stdout)[-200:]
    except subprocess.TimeoutExpired:
        return False, "timed out"
    finally:
        Path(path).unlink(missing_ok=True)


def lint(run_examples: bool = True, limit_examples: int = 40) -> Dict:
    curriculum = Curriculum()
    entries = curriculum.entries()
    issues: List[Issue] = []
    seen_terms: Dict[str, str] = {}
    examples_checked = 0

    for entry in entries:
        dictionary = entry.get("dictionary", "?")
        entry_id = entry.get("id", "?")
        for field_name in REQUIRED:
            if not str(entry.get(field_name, "")).strip():
                issues.append(Issue(dictionary, entry_id, "missing_field", field_name))
        long_ar = str(entry.get("explanation_long", ""))
        if long_ar and len(long_ar) < MIN_LONG_CHARS:
            issues.append(Issue(dictionary, entry_id, "thin_explanation",
                                f"long explanation is {len(long_ar)} chars"))
        if not entry.get("questions"):
            issues.append(Issue(dictionary, entry_id, "no_questions", "no common question"))
        term_key = str(entry.get("term_en", "")).strip().lower()
        if term_key:
            if term_key in seen_terms:
                issues.append(Issue(dictionary, entry_id, "duplicate_term",
                                    f"same English term as {seen_terms[term_key]}"))
            else:
                seen_terms[term_key] = entry_id
        example = str(entry.get("example", ""))
        # `languages` in the entries is the content language (ar/en), not the
        # programming language, so the only reliable test is: does it compile?
        is_python = True
        if example and is_python:
            try:
                compile(example, "<example>", "exec")     # not Python at all: skip, do not fail
            except SyntaxError:
                is_python = False
        if example and is_python and run_examples and examples_checked < limit_examples:
            examples_checked += 1
            ok, output = _run_python(example)
            if not ok:
                issues.append(Issue(dictionary, entry_id, "example_fails", output.strip()))

    by_kind: Dict[str, int] = {}
    for issue in issues:
        by_kind[issue.kind] = by_kind.get(issue.kind, 0) + 1
    per_dictionary: Dict[str, int] = {}
    for issue in issues:
        per_dictionary[issue.dictionary] = per_dictionary.get(issue.dictionary, 0) + 1

    return {"entries": len(entries), "examples_checked": examples_checked,
            "issues": len(issues), "by_kind": by_kind, "by_dictionary": per_dictionary,
            "details": [issue.to_dict() for issue in issues[:200]],
            "clean": not issues}
