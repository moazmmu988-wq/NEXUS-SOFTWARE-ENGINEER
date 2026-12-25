"""Training engine: separate from the memory store, with checkpointing and gated promotion.

Responsibilities, in order of execution:

1. Build a cleaned corpus from stored knowledge (never from raw chat text).
2. Train the tokenizer if this is the first run.
3. Train the Transformer from random weights (or resume from a checkpoint).
4. Evaluate on the fixed held-out suite.
5. Register the result as a model version and promote it only if it beats the
   active version by the configured margin.

Curriculum ordering, experience replay, active-learning sampling and
text-level distillation are all optional and controlled by config. Nothing in
this module writes knowledge: training reads knowledge, it does not create it.
"""
from __future__ import annotations

import threading

# A deliberate stop, set from the UI or the CLI. Checked every step so a run
# ends cleanly instead of being killed.
STOP_TRAINING = threading.Event()

import json
import sqlite3
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from .. import config, db
from ..model import nn
from ..model.transformer import ModelConfig, Transformer
from ..tokenizer import Tokenizer
from ..optional import require_numpy
from .corpus import build_corpus, token_windows
from .evaluate import evaluate_model, suite_fingerprint


@dataclass
class RunResult:
    run_id: int
    steps: int
    train_loss: float
    val_loss: float
    eval_details: Dict
    checkpoint: str
    promoted: bool
    version: str
    corpus: Dict = field(default_factory=dict)
    duration_s: float = 0.0
    notes: str = ""

    def to_dict(self) -> Dict:
        return {
            "run_id": self.run_id, "steps": self.steps,
            "train_loss": round(self.train_loss, 6),
            "val_loss": round(self.val_loss, 6),
            "eval": self.eval_details, "checkpoint": self.checkpoint,
            "promoted": self.promoted, "version": self.version,
            "corpus": self.corpus, "duration_s": round(self.duration_s, 1),
            "notes": self.notes,
        }


class TrainingEngine:
    def __init__(self, conn: sqlite3.Connection, cfg: Optional[Dict] = None):
        self.conn = conn
        self.cfg = cfg or config.load_config()
        self.tcfg = self.cfg["training"]
        self.mcfg = self.cfg["model"]
        self.dir = config.data_dir()
        self.ckpt_dir = self.dir / self.tcfg["checkpoint_dir"]
        self.ckpt_dir.mkdir(parents=True, exist_ok=True)
        self.tok_path = self.dir / "tokenizer.json"

    # -- tokenizer --------------------------------------------------------
    def _tokenizer_for(self, text: str) -> Tokenizer:
        vocab_size = int(self.mcfg["vocab_size"])
        if self.tok_path.exists():
            tok = Tokenizer.load(self.tok_path)
            if tok.vocab_size <= vocab_size:
                return tok
        tok = Tokenizer()
        tok.train(text, vocab_size=vocab_size)
        tok.save(self.tok_path)
        return tok

    def _model_config(self, tokenizer: Tokenizer) -> ModelConfig:
        return ModelConfig(
            vocab_size=max(int(self.mcfg["vocab_size"]), tokenizer.vocab_size),
            context_len=int(self.mcfg["context_len"]),
            d_model=int(self.mcfg["d_model"]),
            n_heads=int(self.mcfg["n_heads"]),
            n_layers=int(self.mcfg["n_layers"]),
            mlp_ratio=int(self.mcfg["mlp_ratio"]),
            dropout=float(self.mcfg["dropout"]),
            tie_embeddings=bool(self.mcfg["tie_embeddings"]),
            seed=int(self.mcfg["seed"]),
        )

    # -- checkpoints ------------------------------------------------------
    def _save_checkpoint(self, model: Transformer, opt: nn.Adam, step: int, val_loss: float) -> Path:
        path = self.ckpt_dir / f"step-{step:06d}.npz"
        payload = {f"p::{k}": v for k, v in model.params.items()}
        payload.update({f"m::{k}": v for k, v in opt.m.items()})
        payload.update({f"v::{k}": v for k, v in opt.v.items()})
        payload["__config__"] = np.array(json.dumps(model.cfg.to_dict()))
        payload["__meta__"] = np.array(json.dumps({"step": step, "val_loss": val_loss,
                                                  "adam_t": opt.t, "lr": opt.lr}))
        np.savez_compressed(path, **payload)
        return path

    def _load_checkpoint(self, path: Path, model: Transformer, opt: Optional[nn.Adam]) -> Dict:
        data = np.load(path, allow_pickle=False)
        for key in data.files:
            if key.startswith("p::"):
                name = key[3:]
                if name in model.params and model.params[name].shape == data[key].shape:
                    model.params[name] = data[key].astype(np.float64)
        if opt is not None:
            for key in data.files:
                if key.startswith("m::") and key[3:] in opt.m:
                    opt.m[key[3:]] = data[key].astype(np.float64)
                elif key.startswith("v::") and key[3:] in opt.v:
                    opt.v[key[3:]] = data[key].astype(np.float64)
        meta = json.loads(str(data["__meta__"])) if "__meta__" in data.files else {}
        if opt is not None and "adam_t" in meta:
            opt.t = int(meta["adam_t"])
        return meta

    def latest_checkpoint(self) -> Optional[Path]:
        ckpts = sorted(self.ckpt_dir.glob("step-*.npz"))
        return ckpts[-1] if ckpts else None

    def _prune_checkpoints(self) -> None:
        ckpts = sorted(self.ckpt_dir.glob("step-*.npz"))
        keep = int(self.tcfg.get("max_checkpoints", 12))
        for old in ckpts[:-keep]:
            try:
                old.unlink()
            except OSError:
                pass

    # -- sampling helpers -------------------------------------------------
    def _sample_batch(self, windows: np.ndarray, size: int, progress: float,
                      rng: np.random.Generator, replay: List[np.ndarray],
                      active: List[np.ndarray]) -> np.ndarray:
        batch: List[np.ndarray] = []
        replay_ratio = float(self.tcfg.get("replay_ratio", 0.0)) if self.tcfg.get("experience_replay") else 0.0
        active_ratio = float(self.tcfg.get("active_learning_ratio", 0.0)) if self.tcfg.get("active_learning") else 0.0
        n_replay = int(size * replay_ratio) if replay else 0
        n_active = int(size * active_ratio) if active else 0
        n_fresh = max(1, size - n_replay - n_active)

        # curriculum: the corpus is already easy -> hard, so grow the window of
        # visible rows with training progress
        limit = max(1, int(len(windows) * (0.25 + 0.75 * min(1.0, progress))))
        picks = rng.integers(0, limit, size=n_fresh)
        batch.extend(windows[picks])
        if n_replay:
            batch.extend(replay[i] for i in rng.integers(0, len(replay), size=n_replay))
        if n_active:
            batch.extend(active[i] for i in rng.integers(0, len(active), size=n_active))
        expected = windows.shape[1]
        batch = [row for row in batch if getattr(row, "shape", None) == (expected,)]
        while len(batch) < size:
            batch.append(windows[int(rng.integers(0, len(windows)))])
        return np.stack(batch[:size]).astype(np.int64)

    def _score_candidates(self, model: Transformer, windows: np.ndarray,
                          rng: np.random.Generator, pool: int = 64) -> List[np.ndarray]:
        """Active learning: keep the windows the model currently gets most wrong."""
        if not len(windows):
            return []
        idx = rng.integers(0, len(windows), size=min(pool, len(windows)))
        scored = []
        for i in idx:
            window = windows[i:i + 1]
            loss, _, _ = model.forward(window[:, :-1], window[:, 1:], training=False)
            scored.append((loss, window))
        scored.sort(key=lambda pair: pair[0], reverse=True)
        return [w[0] for _, w in scored[: max(4, len(scored) // 4)]]

    # -- main entry point -------------------------------------------------
    def train(self, *, max_steps: Optional[int] = None, resume: bool = False,
              extra_text: Optional[List[str]] = None, notes: str = "",
              promote: bool = True) -> RunResult:
        np = require_numpy()  # clear message when numpy is broken, not a dlopen traceback
        started = time.time()
        val_fraction = float(self.tcfg["val_fraction"])
        corpus = build_corpus(self.conn, val_fraction=val_fraction,
                              curriculum=bool(self.tcfg.get("curriculum", True)))
        if extra_text:
            # text-level distillation: teacher text is stored as knowledge first,
            # this only appends already-stored, already-cleaned material
            corpus.train_text = corpus.train_text + "\n\n" + "\n\n".join(extra_text)
        if len(corpus.train_text) < int(self.tcfg.get("min_corpus_chars", 2000)):
            raise RuntimeError(
                f"corpus too small to train: {len(corpus.train_text)} chars, "
                f"need {self.tcfg['min_corpus_chars']}. Run a research or learning cycle first."
            )

        tokenizer = self._tokenizer_for(corpus.train_text)
        model_cfg = self._model_config(tokenizer)
        steps_target = int(max_steps or self.tcfg["max_steps"])
        batch_size = int(self.tcfg["batch_size"])
        eval_interval = max(1, int(self.tcfg["eval_interval"]))

        run_id = db.start_run(self.conn, {
            "model": model_cfg.to_dict(), "training": {k: v for k, v in self.tcfg.items()
                                                       if isinstance(v, (int, float, bool, str))},
            "corpus": corpus.summary(), "resume": resume,
        }, backend=str(self.mcfg.get("backend", "numpy")))

        model = Transformer(model_cfg)
        opt = nn.Adam(model.params, lr=float(self.tcfg["learning_rate"]),
                      weight_decay=float(self.tcfg["weight_decay"]),
                      grad_clip=float(self.tcfg["grad_clip"]))
        start_step = 0
        if resume:
            ckpt = self.latest_checkpoint()
            if ckpt is not None:
                meta = self._load_checkpoint(ckpt, model, opt)
                start_step = int(meta.get("step", 0))
            else:
                notes = (notes + " | resume requested but no checkpoint found, started fresh").strip(" |")

        train_ids = tokenizer.encode(corpus.train_text, add_bos=True)
        windows = token_windows(train_ids, model_cfg.context_len)
        if not len(windows):
            db.finish_run(self.conn, run_id, steps=0, train_loss=0.0, val_loss=0.0,
                          corpus_chars=corpus.chars, status="failed",
                          notes="corpus produced no training windows")
            raise RuntimeError("corpus produced no training windows")

        rng = np.random.default_rng(int(self.mcfg["seed"]) + start_step)
        replay: List[np.ndarray] = []
        active: List[np.ndarray] = []
        running_loss, loss_count = 0.0, 0
        last_val = float("nan")
        last_ckpt: Optional[Path] = None

        for step in range(start_step + 1, steps_target + 1):
            if STOP_TRAINING.is_set():
                STOP_TRAINING.clear()
                log.warning("training stopped on request at step %s", step - 1)
                break
            progress = step / max(1, steps_target)
            batch = self._sample_batch(windows, batch_size, progress, rng, replay, active)
            inputs, targets = batch[:, :-1], batch[:, 1:]
            loss, _, cache = model.forward(inputs, targets, training=True)
            grads = model.backward(cache)
            opt.step(grads)
            running_loss += loss
            loss_count += 1

            if step % eval_interval == 0 or step == steps_target:
                last_val = evaluate_model(model, tokenizer, corpus.val_text)["val_loss"]
                last_ckpt = self._save_checkpoint(model, opt, step, float(last_val))
                db.add_checkpoint(self.conn, run_id, str(last_ckpt), step, float(last_val))
                self._prune_checkpoints()
                if self.tcfg.get("active_learning") and len(windows) > batch_size:
                    active = self._score_candidates(model, windows, rng)
                if self.tcfg.get("experience_replay"):
                    replay.extend(list(batch[: max(1, batch_size // 2)]))
                    replay = replay[-200:]
                # keep the last frames of training in the replay buffer
                if len(replay) > 400:
                    replay = replay[-400:]

        mean_train_loss = running_loss / max(1, loss_count)
        eval_details = evaluate_model(model, tokenizer, corpus.val_text)
        eval_details["suite_fingerprint"] = suite_fingerprint(
            corpus.val_text, tokenizer, model_cfg.context_len)

        version = f"nucleus-{time.strftime('%Y%m%d-%H%M%S')}"
        ckpt_path = str(last_ckpt) if last_ckpt else ""
        if not ckpt_path:
            ckpt_path = str(self._save_checkpoint(model, opt, steps_target, float(eval_details["val_loss"])))

        db.finish_run(self.conn, run_id, steps=steps_target, train_loss=float(mean_train_loss),
                      val_loss=float(eval_details["val_loss"]), corpus_chars=corpus.chars,
                      checkpoint=ckpt_path, status="ok", notes=notes)
        db.register_version(self.conn, version, ckpt_path, steps_target,
                            float(eval_details["val_loss"]), -float(eval_details["val_loss"]),
                            notes=f"corpus={corpus.chars} chars; train_loss={mean_train_loss:.4f}")
        db.record_eval(self.conn, version, "heldout-fixed", -float(eval_details["val_loss"]),
                       eval_details)

        promoted = False
        if promote:
            promoted = self._promote_if_better(version, float(eval_details["val_loss"]))

        return RunResult(
            run_id=run_id, steps=steps_target, train_loss=float(mean_train_loss),
            val_loss=float(eval_details["val_loss"]), eval_details=eval_details,
            checkpoint=ckpt_path, promoted=promoted, version=version,
            corpus=corpus.summary(), duration_s=time.time() - started, notes=notes,
        )

    # -- promotion --------------------------------------------------------
    def _promote_if_better(self, version: str, val_loss: float) -> bool:
        """A new version replaces the active one only if it improves the held-out loss."""
        active = db.active_version(self.conn)
        margin = float(self.tcfg.get("min_val_loss_improvement", 0.001))
        if active is None:
            db.promote_version(self.conn, version)
            return True
        prev = float(active["val_loss"])
        if val_loss < prev - margin:
            db.promote_version(self.conn, version)
            return True
        return False
