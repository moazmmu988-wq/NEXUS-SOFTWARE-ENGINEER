"""Optional heavy dependencies.

NumPy is needed only by the model (training and inference). The knowledge base,
the answer path, the dashboard, ingestion, the lexicon and the lab must all work
without it, because a broken NumPy on a phone must never stop NEXUS from
starting. When a path genuinely needs NumPy and it cannot be imported, the error
says what is wrong and how to fix it instead of a dlopen traceback.
"""
from __future__ import annotations

FIX_HINT = (
    "numpy is not importable on this device, so model training and inference are "
    "unavailable. Everything else (knowledge, answers, dashboard, inbox, lexicon, "
    "lab) still works. To fix it: pkg upgrade -y, then pkg reinstall python-numpy, "
    "then check with: python -c \"import numpy; print(numpy.__version__)\". "
    "The numpy package must match the python version Termux ships it for."
)


def require_numpy():
    """Import numpy or raise a RuntimeError that explains the fix."""
    try:
        import numpy as np  # noqa: F401
        return np
    except Exception as exc:  # ImportError, or a dlopen failure surfaced as OSError
        raise RuntimeError(f"{FIX_HINT} (original error: {exc})") from exc


def numpy_available() -> bool:
    try:
        import numpy  # noqa: F401
        return True
    except Exception:
        return False
