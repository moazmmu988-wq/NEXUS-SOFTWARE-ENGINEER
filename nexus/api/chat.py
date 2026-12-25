"""HTTP-facing chat helper: delegates to the answer path in nexus.answers."""
from __future__ import annotations

import sqlite3
from typing import Dict

from ..answers import Answerer

_ANSWERER: Dict[int, Answerer] = {}


def answer(conn: sqlite3.Connection, question: str, lang: str = "ar") -> Dict:
    answerer = _ANSWERER.get(id(conn))
    if answerer is None:
        answerer = Answerer(conn)
        _ANSWERER[id(conn)] = answerer
    return answerer.answer(question, lang=lang)
