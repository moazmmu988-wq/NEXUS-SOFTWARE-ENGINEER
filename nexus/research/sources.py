"""The licensed source registry.

Every source carries the licence of its content, an entry point NEXUS may read,
and whether it is allowed for training. Content whose licence is not in
``research.allowed_licenses`` is fetched for reading only and is stored with
``verified=0`` so it never reaches the training corpus.

Licence notes (checked 2026-12, recorded so they can be re-checked):

* Python documentation - PSF licence, documentation may be reproduced with the
  PSF licence notice.
* MDN Web Docs - CC-BY-SA 4.0 (attribution + share-alike).
* Microsoft Learn - CC-BY 4.0 for documentation text.
* Google developer documentation - CC-BY 4.0 unless a page says otherwise.
* GitHub Docs - CC-BY 4.0.
* Hugging Face datasets - licence per dataset; only datasets whose licence is
  listed as allowed are usable for training.
* arXiv - licence per paper (often arXiv non-exclusive); reading only.

Each entry lists ``allowed_for_training`` explicitly. Users can add, disable or
delete sources from the dashboard; the registry here is only the seed.
"""
from __future__ import annotations

import sqlite3
from typing import Dict, List

from .. import db

DEFAULT_SOURCES: List[Dict] = [
    {
        "name": "Python Documentation",
        "base_url": "https://docs.python.org/3/",
        "entry": "https://docs.python.org/3/library/index.html",
        "license": "PSF-2.0",
        "kind": "docs",
        "allowed_for_training": True,
        "notes": "official Python standard library reference",
    },
    {
        "name": "Python Tutorial",
        "base_url": "https://docs.python.org/3/tutorial/",
        "entry": "https://docs.python.org/3/tutorial/index.html",
        "license": "PSF-2.0",
        "kind": "tutorial",
        "allowed_for_training": True,
        "notes": "official Python tutorial",
    },
    {
        "name": "MDN Web Docs",
        "base_url": "https://developer.mozilla.org/",
        "entry": "https://developer.mozilla.org/en-US/docs/Web/JavaScript/Reference",
        "license": "CC-BY-SA-4.0",
        "kind": "docs",
        "allowed_for_training": True,
        "notes": "web platform reference, attribution + share-alike required",
    },
    {
        "name": "Microsoft Learn",
        "base_url": "https://learn.microsoft.com/",
        "entry": "https://learn.microsoft.com/en-us/dotnet/csharp/",
        "license": "CC-BY-4.0",
        "kind": "docs",
        "allowed_for_training": True,
        "notes": "C#/.NET documentation",
    },
    {
        "name": "Google Developers",
        "base_url": "https://developers.google.com/",
        "entry": "https://developers.google.com/edu/python",
        "license": "CC-BY-4.0",
        "kind": "docs",
        "allowed_for_training": True,
        "notes": "Google developer documentation",
    },
    {
        "name": "GitHub Docs",
        "base_url": "https://docs.github.com/",
        "entry": "https://docs.github.com/en/get-started",
        "license": "CC-BY-4.0",
        "kind": "docs",
        "allowed_for_training": True,
        "notes": "Git and GitHub usage documentation",
    },
    {
        "name": "Hugging Face Datasets",
        "base_url": "https://huggingface.co/datasets",
        "entry": "https://huggingface.co/docs/datasets/index",
        "license": "per-dataset",
        "kind": "dataset",
        "allowed_for_training": False,
        "notes": "licence differs per dataset; only allowed licences may train",
    },
    {
        "name": "arXiv",
        "base_url": "https://arxiv.org/",
        "entry": "https://arxiv.org/list/cs.SE/recent",
        "license": "per-paper",
        "kind": "paper",
        "allowed_for_training": False,
        "notes": "reading only; licence differs per paper",
    },
]


def seed_sources(conn: sqlite3.Connection) -> int:
    """Insert the default registry without overwriting user edits."""
    added = 0
    existing = {row["name"] for row in db.list_sources(conn)}
    for src in DEFAULT_SOURCES:
        if src["name"] in existing:
            continue
        db.upsert_source(conn, name=src["name"], base_url=src["base_url"],
                         license=src["license"], kind=src["kind"], enabled=True,
                         notes=src["notes"])
        added += 1
    return added


def allowed_for_training(source_name: str) -> bool:
    for src in DEFAULT_SOURCES:
        if src["name"] == source_name:
            return bool(src["allowed_for_training"])
    return False
