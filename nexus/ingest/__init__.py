"""Progressive ingestion: pull small slices of public training data while the app runs."""
from .pipeline import (  # noqa: F401
    DEFAULT_SOURCES, budget_state, discover_splits, ensure_tables, fetch_rows,
    start, status, step, stop,
)
