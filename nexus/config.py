"""Central configuration.

Every module reads its settings from here. Values come from, in order of
precedence: environment variables (NEXUS_*), the JSON file given by
NEXUS_CONFIG (default: <repo>/config/nexus.json), then the defaults below.

The file is created on first run by ``load_config(write_default=True)``.
"""
from __future__ import annotations

import copy
import json
import os
import threading
from pathlib import Path
from typing import Any, Dict

_LOCK = threading.RLock()

DEFAULT_CONFIG: Dict[str, Any] = {
    "app": {
        "name": "NEXUS SOFTWARE ENGINEER",
        "data_dir": "~/.nexus",
        "locale": "ar",
        "log_level": "INFO",
        "offline": False,
    },
    "server": {
        "host": "127.0.0.1",
        "port": 8000,
        "workers": 1,
    },
    "ui": {
        "theme": "dark",
        "default_lang": "ar",
        "persist_conversations": True,
        "stream_answers": False,
        "typewriter": True,
        "typewriter_cps": 120,
        "show_sources": True,
        "allow_upload": True,
        "allow_project_download": True,
        "show_retrieval_trace": True,
    },
    "model": {
        "vocab_size": 2048,
        "context_len": 128,
        "d_model": 96,
        "n_heads": 4,
        "n_layers": 2,
        "mlp_ratio": 4,
        "dropout": 0.0,
        "tie_embeddings": True,
        "backend": "numpy",
        "seed": 1337,
    },
    "training": {
        "batch_size": 8,
        "learning_rate": 0.003,
        "weight_decay": 0.01,
        "grad_clip": 1.0,
        "max_steps": 400,
        "eval_interval": 100,
        "val_fraction": 0.15,
        "min_val_loss_improvement": 0.001,
        "curriculum": True,
        "experience_replay": True,
        "replay_ratio": 0.15,
        "active_learning": True,
        "active_learning_ratio": 0.2,
        "distillation": True,
        "checkpoint_dir": "checkpoints",
        "max_checkpoints": 12,
        "min_corpus_chars": 2000,
    },
    "ingest": {
        "enabled": True,
        "session_cap_mb": 25,
    },
    "model_api": {
        "enabled": True,
        "provider": "auto",
        "base_url": "https://api.openai.com/v1",
        "model": "gpt-4o-mini",
        "gemini_model": "gemini-1.5-flash",
        "api_key_env": "NEXUS_API_KEY",
        "gemini_key_env": "GEMINI_API_KEY",
        "timeout_seconds": 30,
        "max_answer_chars": 1200,
    },
    "teacher": {
        "enabled": False,
        "base_url": "http://127.0.0.1:8080",
        "model_path": "",
        "model_name": "local-teacher",
        "timeout_seconds": 120,
        "max_tokens": 512,
        "temperature": 0.3,
        "allow_distillation": False,
        "verify_against_sources": True,
    },
    "research": {
        "enabled": True,
        "user_agent": "NexusSoftwareEngineer/1.0 (+local research; contact: local user)",
        "timeout_seconds": 20,
        "max_bytes": 400000,
        "max_pages_per_cycle": 12,
        "min_delay_seconds": 1.0,
        "respect_robots": True,
        "store_raw_html": False,
        "allowed_licenses": ["PSF-2.0", "CC-BY-4.0", "CC-BY-SA-4.0", "MIT", "Apache-2.0", "CC0-1.0", "public-docs"],
    },
    "learning": {
        "daily_hour": 3,
        "auto_enabled": True,
        "concepts_per_cycle": 8,
        "verify_examples": True,
        "example_timeout_seconds": 15,
    },
    "agents": {
        "max_tasks_per_project": 40,
        "max_files_per_task": 8,
        "allow_external_apis": False,
        "require_review_before_merge": True,
    },
    "lab": {
        "enabled": True,
        "distro": "debian",
        "timeout_seconds": 120,
        "memory_limit_mb": 1024,
        "file_limit_mb": 512,
        "max_processes": 64,
        "allowed_commands": [
            "python", "python3", "pip", "pip3", "git", "curl", "ls", "cat",
            "grep", "find", "mkdir", "pytest", "node", "npm", "sqlite3",
        ],
    },
}

_ENV_MAP = {
    "NEXUS_DATA_DIR": ("app", "data_dir"),
    "NEXUS_OFFLINE": ("app", "offline"),
    "NEXUS_LOG_LEVEL": ("app", "log_level"),
    "NEXUS_HOST": ("server", "host"),
    "NEXUS_PORT": ("server", "port"),
    "NEXUS_MODEL_BACKEND": ("model", "backend"),
    "NEXUS_TEACHER_ENABLED": ("teacher", "enabled"),
    "NEXUS_TEACHER_URL": ("teacher", "base_url"),
    "NEXUS_TEACHER_MODEL_PATH": ("teacher", "model_path"),
}

_cache: Dict[str, Any] | None = None
_cache_path: Path | None = None


def config_path() -> Path:
    raw = os.environ.get("NEXUS_CONFIG")
    if raw:
        return Path(raw).expanduser()
    return Path(__file__).resolve().parent.parent / "config" / "nexus.json"


def _coerce(value: str) -> Any:
    low = value.strip().lower()
    if low in ("true", "1", "yes", "on"):
        return True
    if low in ("false", "0", "no", "off"):
        return False
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        pass
    return value


def _deep_merge(base: Dict[str, Any], override: Dict[str, Any]) -> Dict[str, Any]:
    out = copy.deepcopy(base)
    for key, value in override.items():
        if isinstance(value, dict) and isinstance(out.get(key), dict):
            out[key] = _deep_merge(out[key], value)
        else:
            out[key] = value
    return out


def load_config(write_default: bool = False) -> Dict[str, Any]:
    """Return the merged configuration dictionary."""
    global _cache, _cache_path
    path = config_path()
    with _LOCK:
        if _cache is not None and _cache_path == path:
            return copy.deepcopy(_cache)
        cfg = copy.deepcopy(DEFAULT_CONFIG)
        if path.exists():
            try:
                on_disk = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(on_disk, dict):
                    cfg = _deep_merge(cfg, on_disk)
            except (OSError, json.JSONDecodeError):
                pass
        elif write_default:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(DEFAULT_CONFIG, indent=2, ensure_ascii=False), encoding="utf-8")
        for env, (section, key) in _ENV_MAP.items():
            if env in os.environ:
                cfg[section][key] = _coerce(os.environ[env])
        _cache, _cache_path = cfg, path
        return copy.deepcopy(cfg)


def save_config(cfg: Dict[str, Any]) -> Path:
    """Persist a full configuration dictionary and refresh the cache."""
    global _cache, _cache_path
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    with _LOCK:
        path.write_text(json.dumps(cfg, indent=2, ensure_ascii=False), encoding="utf-8")
        _cache, _cache_path = copy.deepcopy(cfg), path
    return path


def reset_cache() -> None:
    global _cache, _cache_path
    with _LOCK:
        _cache, _cache_path = None, None


def get(section: str, key: str | None = None, default: Any = None) -> Any:
    cfg = load_config()
    if key is None:
        return cfg.get(section, default)
    return cfg.get(section, {}).get(key, default)


def data_dir() -> Path:
    """Absolute data directory, created on demand."""
    path = Path(str(get("app", "data_dir", "~/.nexus"))).expanduser()
    path.mkdir(parents=True, exist_ok=True)
    return path


def path_for(*parts: str) -> Path:
    p = data_dir().joinpath(*parts)
    p.parent.mkdir(parents=True, exist_ok=True)
    return p
