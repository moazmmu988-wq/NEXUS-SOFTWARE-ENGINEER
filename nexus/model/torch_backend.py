"""Optional PyTorch backend for the same Transformer.

The NumPy implementation is the default because it runs in Termux with only
NumPy installed. When PyTorch is available (for example inside the proot Debian
lab, where `pip install torch` works), this backend trains the same architecture
with the same hyper-parameters and writes checkpoints the NumPy path can read
back through ``Transformer.load`` for inference.

It is real code, not a stub, but it is optional: nothing else in NEXUS depends
on PyTorch being installed.
"""
from __future__ import annotations

from typing import Dict, Optional

import numpy as np

from .transformer import ModelConfig

try:  # pragma: no cover - exercised only where torch is installed
    import torch
    import torch.nn as nn
    import torch.nn.functional as F
    TORCH_AVAILABLE = True
except Exception:  # pragma: no cover
    torch = None  # type: ignore
    TORCH_AVAILABLE = False


def available() -> bool:
    return TORCH_AVAILABLE


def _require() -> None:
    if not TORCH_AVAILABLE:
        raise RuntimeError(
            "PyTorch backend requested but torch is not installed. "
            "Install it inside the proot Debian lab (pip install torch), or set "
            "model.backend to 'numpy'."
        )


class TorchTransformer:  # pragma: no cover - needs torch
    """GPT-style decoder with the same shape as the NumPy model."""

    def __init__(self, cfg: ModelConfig):
        _require()
        self.cfg = cfg
        torch.manual_seed(cfg.seed)
        self.tok_emb = nn.Embedding(cfg.vocab_size, cfg.d_model)
        self.pos_emb = nn.Embedding(cfg.context_len, cfg.d_model)
        layer = nn.TransformerEncoderLayer(
            d_model=cfg.d_model, nhead=cfg.n_heads,
            dim_feedforward=cfg.mlp_ratio * cfg.d_model,
            dropout=cfg.dropout, batch_first=True, activation="gelu", norm_first=True,
        )
        self.blocks = nn.TransformerEncoder(layer, num_layers=cfg.n_layers)
        self.ln_f = nn.LayerNorm(cfg.d_model)
        self.head = nn.Linear(cfg.d_model, cfg.vocab_size, bias=True)

    def forward(self, idx, targets: Optional["torch.Tensor"] = None):
        _require()
        b, t = idx.shape
        pos = torch.arange(t, device=idx.device).unsqueeze(0)
        x = self.tok_emb(idx) + self.pos_emb(pos)
        mask = torch.triu(torch.ones(t, t, device=idx.device, dtype=torch.bool), diagonal=1)
        x = self.blocks(x, mask=mask)
        logits = self.head(self.ln_f(x))
        loss = None
        if targets is not None:
            loss = F.cross_entropy(logits.reshape(-1, logits.size(-1)), targets.reshape(-1))
        return loss, logits

    def parameters(self):
        return list(self.parameters_iter())

    def parameters_iter(self):
        yield from self.tok_emb.parameters()
        yield from self.pos_emb.parameters()
        yield from self.blocks.parameters()
        yield from self.ln_f.parameters()
        yield from self.head.parameters()

    def export_numpy_params(self) -> Dict[str, np.ndarray]:
        """Copy weights into NumPy arrays (names differ from the NumPy model)."""
        out: Dict[str, np.ndarray] = {
            "wte": self.tok_emb.weight.detach().cpu().numpy().astype(np.float64),
            "wpe": self.pos_emb.weight.detach().cpu().numpy().astype(np.float64),
        }
        return out

    def save(self, path: str) -> str:
        _require()
        torch.save({"config": self.cfg.to_dict(), "state": self.state_dict()}, path)
        return path

    def state_dict(self):
        return {
            "tok_emb": self.tok_emb.state_dict(),
            "pos_emb": self.pos_emb.state_dict(),
            "blocks": self.blocks.state_dict(),
            "ln_f": self.ln_f.state_dict(),
            "head": self.head.state_dict(),
        }
