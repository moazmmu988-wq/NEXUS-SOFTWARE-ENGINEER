"""Live activity registry: what NEXUS is doing right now, from real state.

Components register when they start work and clear when they finish, so the
dashboard shows "building / testing / training / researching" only when that is
actually happening. There is no timer and no fake spinner: if nothing is
running, the registry is empty and the UI says idle.
"""
from __future__ import annotations

import threading
import time
from contextlib import contextmanager
from typing import Dict, Iterator, List, Optional

_LOCK = threading.RLock()
_ACTIVE: Dict[str, Dict] = {}

LABELS = {
    "research": ("بحث في المصادر", "researching sources"),
    "learning": ("دورة تعلّم", "learning cycle"),
    "training": ("تدريب النموذج", "training the model"),
    "planning": ("تخطيط المشروع", "planning the project"),
    "writing": ("كتابة الملفات", "writing files"),
    "testing": ("تشغيل الاختبارات", "running tests"),
    "reviewing": ("مراجعة الكود", "reviewing code"),
    "ingesting": ("استلام ملفات", "ingesting files"),
    "lexicon": ("استيراد معجم", "importing a dictionary"),
    "running": ("تشغيل كود", "running code"),
}


@contextmanager
def track(kind: str, detail: str = "") -> Iterator[None]:
    key = f"{kind}:{threading.get_ident()}"
    with _LOCK:
        _ACTIVE[key] = {"kind": kind, "detail": detail, "started_at": time.time()}
    try:
        yield
    finally:
        with _LOCK:
            _ACTIVE.pop(key, None)


def snapshot(lang: str = "ar") -> Dict:
    with _LOCK:
        items: List[Dict] = []
        for entry in _ACTIVE.values():
            label_ar, label_en = LABELS.get(entry["kind"], (entry["kind"], entry["kind"]))
            items.append({
                "kind": entry["kind"],
                "label": label_ar if lang == "ar" else label_en,
                "detail": entry["detail"],
                "seconds": round(time.time() - entry["started_at"], 1),
            })
    return {"busy": bool(items), "activities": items}


def busy(kind: Optional[str] = None) -> bool:
    with _LOCK:
        if kind is None:
            return bool(_ACTIVE)
        return any(entry["kind"] == kind for entry in _ACTIVE.values())
