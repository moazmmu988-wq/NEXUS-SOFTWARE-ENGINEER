"""Independent evaluation of a model version on a fixed held-out suite.

The suite is deterministic: the same validation text and the same seed always
produce the same windows, so two model versions are always compared on the
identical test. Promotion uses these numbers, never the training loss.
"""
from __future__ import annotations

import hashlib
from typing import Dict, List

import numpy as np

from ..model.transformer import Transformer


def held_out_suite(val_text: str, tokenizer, context_len: int, max_windows: int = 24,
                   seed: int = 20260101) -> List[np.ndarray]:
    """Fixed windows from the validation split. Same input -> same suite."""
    if not val_text:
        return []
    ids = tokenizer.encode(val_text, add_bos=True, add_eos=False)
    stride = context_len + 1
    windows = [np.asarray(ids[i:i + stride], dtype=np.int64)
               for i in range(0, len(ids) - stride, stride)]
    if not windows:
        return []
    rng = np.random.default_rng(seed)
    if len(windows) > max_windows:
        pick = rng.choice(len(windows), size=max_windows, replace=False)
        windows = [windows[i] for i in sorted(pick)]
    return [w.reshape(1, -1) for w in windows]


def suite_fingerprint(val_text: str, tokenizer, context_len: int) -> str:
    ids = tokenizer.encode(val_text or "", add_bos=True)
    payload = f"{context_len}:{len(ids)}:" + ",".join(str(i) for i in ids[:512])
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


def evaluate_model(model: Transformer, tokenizer, val_text: str, *,
                   max_windows: int = 24, seed: int = 20260101) -> Dict:
    """Cross entropy, perplexity and next-token accuracy on the fixed suite."""
    windows = held_out_suite(val_text, tokenizer, model.cfg.context_len, max_windows, seed)
    if not windows:
        return {"windows": 0, "val_loss": float("nan"), "perplexity": float("nan"),
                "next_token_accuracy": 0.0, "fingerprint": suite_fingerprint(val_text, tokenizer,
                                                                             model.cfg.context_len),
                "note": "no validation data"}
    total_loss, total_tokens, correct = 0.0, 0, 0
    for window in windows:
        inputs, targets = window[:, :-1], window[:, 1:]
        loss, logits, _ = model.forward(inputs, targets, training=False)
        total_loss += loss * targets.size
        total_tokens += targets.size
        correct += int((logits.argmax(axis=-1) == targets).sum())
    mean_loss = total_loss / max(1, total_tokens)
    return {
        "windows": len(windows),
        "tokens": total_tokens,
        "val_loss": round(float(mean_loss), 6),
        "perplexity": round(float(np.exp(min(mean_loss, 50.0))), 4),
        "next_token_accuracy": round(correct / max(1, total_tokens), 6),
        "fingerprint": suite_fingerprint(val_text, tokenizer, model.cfg.context_len),
    }
