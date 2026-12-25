"""A small GPT-style Transformer written from scratch in NumPy.

Architecture (pre-LayerNorm, causal, weight-tied output):

    token embedding + learned positional embedding
    N x [ LayerNorm -> causal multi-head self-attention -> residual
          LayerNorm -> MLP(GELU) -> residual ]
    LayerNorm -> linear projection to vocabulary

The model is trained from random weights by nexus.training. It is deliberately
small: the defaults (d_model 96, 2 layers, context 128) fit comfortably in a
few hundred MB of RAM on a phone. It is not, and will not become, a
general-purpose language model - see README section "حدود النواة".
"""
from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Dict, Optional, Tuple

from ..optional import require_numpy

np = require_numpy()

from . import nn  # noqa: E402


@dataclass
class ModelConfig:
    vocab_size: int = 2048
    context_len: int = 128
    d_model: int = 96
    n_heads: int = 4
    n_layers: int = 2
    mlp_ratio: int = 4
    dropout: float = 0.0
    tie_embeddings: bool = True
    seed: int = 1337

    def to_dict(self) -> Dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: Dict) -> "ModelConfig":
        fields = {f: data[f] for f in cls.__dataclass_fields__ if f in data}
        return cls(**fields)


class Transformer:
    def __init__(self, cfg: ModelConfig):
        if cfg.d_model % cfg.n_heads:
            raise ValueError("d_model must be divisible by n_heads")
        self.cfg = cfg
        self.rng = np.random.default_rng(cfg.seed)
        self.params: Dict[str, np.ndarray] = {}
        self._init_params()

    # -- construction -----------------------------------------------------
    def _init_params(self) -> None:
        c = self.cfg
        std = 0.02
        p = self.params
        p["wte"] = self.rng.normal(0, std, (c.vocab_size, c.d_model))
        p["wpe"] = self.rng.normal(0, std, (c.context_len, c.d_model))
        for i in range(c.n_layers):
            p[f"l{i}.ln1g"] = np.ones(c.d_model)
            p[f"l{i}.ln1b"] = np.zeros(c.d_model)
            p[f"l{i}.wqkv"] = self.rng.normal(0, std, (c.d_model, 3 * c.d_model))
            p[f"l{i}.bqkv"] = np.zeros(3 * c.d_model)
            p[f"l{i}.wo"] = self.rng.normal(0, std, (c.d_model, c.d_model))
            p[f"l{i}.bo"] = np.zeros(c.d_model)
            p[f"l{i}.ln2g"] = np.ones(c.d_model)
            p[f"l{i}.ln2b"] = np.zeros(c.d_model)
            hidden = c.mlp_ratio * c.d_model
            p[f"l{i}.wfc"] = self.rng.normal(0, std, (c.d_model, hidden))
            p[f"l{i}.bfc"] = np.zeros(hidden)
            p[f"l{i}.wproj"] = self.rng.normal(0, std, (hidden, c.d_model))
            p[f"l{i}.bproj"] = np.zeros(c.d_model)
        p["lnfg"] = np.ones(c.d_model)
        p["lnfb"] = np.zeros(c.d_model)
        if not c.tie_embeddings:
            p["wout"] = self.rng.normal(0, std, (c.d_model, c.vocab_size))
        p["bout"] = np.zeros(c.vocab_size)

    @property
    def num_params(self) -> int:
        return int(sum(v.size for v in self.params.values()))

    # -- forward ----------------------------------------------------------
    def forward(self, idx: np.ndarray, targets: Optional[np.ndarray] = None,
                training: bool = False) -> Tuple[Optional[float], np.ndarray, Dict]:
        c = self.cfg
        B, T = idx.shape
        if T > c.context_len:
            raise ValueError(f"sequence length {T} exceeds context {c.context_len}")
        p = self.params
        cache: Dict[str, object] = {"idx": idx, "T": T, "blocks": []}

        h = p["wte"][idx] + p["wpe"][:T][None, :, :]
        h, cache["drop_emb"] = nn.dropout_forward(h, c.dropout if training else 0.0, self.rng)
        nh, dm = c.n_heads, c.d_model
        hd = dm // nh
        scale = 1.0 / np.sqrt(hd)
        mask = np.triu(np.ones((T, T), dtype=bool), k=1)

        for i in range(c.n_layers):
            a, ln1c = nn.layernorm_forward(h, p[f"l{i}.ln1g"], p[f"l{i}.ln1b"])
            qkv = a @ p[f"l{i}.wqkv"] + p[f"l{i}.bqkv"]
            q, k, v = np.split(qkv, 3, axis=-1)
            q = q.reshape(B, T, nh, hd).transpose(0, 2, 1, 3)
            k = k.reshape(B, T, nh, hd).transpose(0, 2, 1, 3)
            v = v.reshape(B, T, nh, hd).transpose(0, 2, 1, 3)
            logits = (q @ k.transpose(0, 1, 3, 2)) * scale
            logits = np.where(mask[None, None], -1e30, logits)
            att = nn.softmax(logits, axis=-1)
            o = att @ v
            o_flat = o.transpose(0, 2, 1, 3).reshape(B, T, dm)
            attn_out = o_flat @ p[f"l{i}.wo"] + p[f"l{i}.bo"]
            attn_out, drop1 = nn.dropout_forward(attn_out, c.dropout if training else 0.0, self.rng)
            h = h + attn_out

            m, ln2c = nn.layernorm_forward(h, p[f"l{i}.ln2g"], p[f"l{i}.ln2b"])
            pre = m @ p[f"l{i}.wfc"] + p[f"l{i}.bfc"]
            f = nn.gelu(pre)
            f_drop, drop2 = nn.dropout_forward(f, c.dropout if training else 0.0, self.rng)
            mlp_out = f_drop @ p[f"l{i}.wproj"] + p[f"l{i}.bproj"]
            mlp_out, drop3 = nn.dropout_forward(mlp_out, c.dropout if training else 0.0, self.rng)
            h = h + mlp_out

            cache["blocks"].append({
                "a": a, "ln1c": ln1c, "q": q, "k": k, "v": v, "att": att,
                "o_flat": o_flat, "ln2c": ln2c, "m": m, "pre": pre, "f_drop": f_drop,
                "drop1": drop1, "drop2": drop2, "drop3": drop3,
            })

        hf, lnfc = nn.layernorm_forward(h, p["lnfg"], p["lnfb"])
        hf, cache["drop_out"] = nn.dropout_forward(hf, c.dropout if training else 0.0, self.rng)
        if c.tie_embeddings:
            logits_out = hf @ p["wte"].T + p["bout"]
        else:
            logits_out = hf @ p["wout"] + p["bout"]
        cache["hf"], cache["lnfc"], cache["h_last"] = hf, lnfc, h

        loss = None
        if targets is not None:
            flat_logits = logits_out.reshape(-1, c.vocab_size)
            flat_targets = targets.reshape(-1)
            loss, dlogits = nn.cross_entropy(flat_logits, flat_targets)
            cache["dlogits"] = dlogits.reshape(B, T, c.vocab_size)
        return loss, logits_out, cache

    # -- backward ---------------------------------------------------------
    def backward(self, cache: Dict) -> Dict[str, np.ndarray]:
        c = self.cfg
        p = self.params
        grads = {k: np.zeros_like(v) for k, v in p.items()}
        idx, T = cache["idx"], cache["T"]
        B = idx.shape[0]
        nh, dm = c.n_heads, c.d_model
        hd = dm // nh
        scale = 1.0 / np.sqrt(hd)

        dlogits = cache["dlogits"]
        dlogits = nn.dropout_backward(dlogits, cache.get("drop_out"))
        hf = cache["hf"]
        grads["bout"] += dlogits.reshape(-1, c.vocab_size).sum(axis=0)
        if c.tie_embeddings:
            dhf = dlogits @ p["wte"]
            grads["wte"] += dlogits.reshape(-1, c.vocab_size).T @ hf.reshape(-1, dm)
        else:
            dhf = dlogits @ p["wout"].T
            grads["wout"] += hf.reshape(-1, dm).T @ dlogits.reshape(-1, c.vocab_size)
        dh, dlnfg, dlnfb = nn.layernorm_backward(dhf, cache["lnfc"])
        grads["lnfg"] += dlnfg
        grads["lnfb"] += dlnfb

        for i in reversed(range(c.n_layers)):
            b = cache["blocks"][i]
            # MLP branch
            dmlp = nn.dropout_backward(dh, b["drop3"])
            grads[f"l{i}.wproj"] += b["f_drop"].reshape(-1, b["f_drop"].shape[-1]).T @ dmlp.reshape(-1, dm)
            grads[f"l{i}.bproj"] += dmlp.reshape(-1, dm).sum(axis=0)
            df = dmlp @ p[f"l{i}.wproj"].T
            df = nn.dropout_backward(df, b["drop2"])
            dpre = df * nn.gelu_grad(b["pre"])
            grads[f"l{i}.wfc"] += b["m"].reshape(-1, dm).T @ dpre.reshape(-1, dpre.shape[-1])
            grads[f"l{i}.bfc"] += dpre.reshape(-1, dpre.shape[-1]).sum(axis=0)
            dm_ = dpre @ p[f"l{i}.wfc"].T
            dm_res, dg2, db2 = nn.layernorm_backward(dm_, b["ln2c"])
            grads[f"l{i}.ln2g"] += dg2
            grads[f"l{i}.ln2b"] += db2
            dh = dh + dm_res  # residual from MLP branch

            # attention branch
            dattn = nn.dropout_backward(dh, b["drop1"])
            grads[f"l{i}.wo"] += b["o_flat"].reshape(-1, dm).T @ dattn.reshape(-1, dm)
            grads[f"l{i}.bo"] += dattn.reshape(-1, dm).sum(axis=0)
            do = dattn @ p[f"l{i}.wo"].T
            do = do.reshape(B, T, nh, hd).transpose(0, 2, 1, 3)
            datt = do @ b["v"].transpose(0, 1, 3, 2)
            dv = b["att"].transpose(0, 1, 3, 2) @ do
            dlogits_att = b["att"] * (datt - (datt * b["att"]).sum(axis=-1, keepdims=True))
            dq = (dlogits_att @ b["k"]) * scale
            dk = (dlogits_att.transpose(0, 1, 3, 2) @ b["q"]) * scale
            dq = dq.transpose(0, 2, 1, 3).reshape(B, T, dm)
            dk = dk.transpose(0, 2, 1, 3).reshape(B, T, dm)
            dv = dv.transpose(0, 2, 1, 3).reshape(B, T, dm)
            dqkv = np.concatenate([dq, dk, dv], axis=-1)
            grads[f"l{i}.wqkv"] += b["a"].reshape(-1, dm).T @ dqkv.reshape(-1, 3 * dm)
            grads[f"l{i}.bqkv"] += dqkv.reshape(-1, 3 * dm).sum(axis=0)
            da = dqkv @ p[f"l{i}.wqkv"].T
            da_res, dg1, db1 = nn.layernorm_backward(da, b["ln1c"])
            grads[f"l{i}.ln1g"] += dg1
            grads[f"l{i}.ln1b"] += db1
            dh = dh + da_res

        dh = nn.dropout_backward(dh, cache.get("drop_emb"))
        grads["wpe"][:T] += dh.sum(axis=0)
        np.add.at(grads["wte"], idx.reshape(-1), dh.reshape(-1, dm))
        return grads

    # -- generation -------------------------------------------------------
    def generate(self, idx: np.ndarray, max_new_tokens: int = 32, temperature: float = 0.8,
                 top_k: int = 40, stop_token: Optional[int] = None) -> np.ndarray:
        out = idx.copy()
        for _ in range(max_new_tokens):
            window = out[:, -self.cfg.context_len:]
            _, logits, _ = self.forward(window, training=False)
            next_logits = logits[:, -1, :] / max(temperature, 1e-6)
            if top_k and top_k < next_logits.shape[-1]:
                kth = np.sort(next_logits, axis=-1)[:, -top_k][:, None]
                next_logits = np.where(next_logits < kth, -np.inf, next_logits)
            probs = nn.softmax(next_logits, axis=-1)
            nxt = np.array([[self.rng.choice(probs.shape[-1], p=probs[b])]
                            for b in range(out.shape[0])])
            out = np.concatenate([out, nxt], axis=1)
            if stop_token is not None and np.all(nxt[:, 0] == stop_token):
                break
        return out

    # -- persistence ------------------------------------------------------
    def save(self, path: str | Path) -> Path:
        p = Path(path)
        p.parent.mkdir(parents=True, exist_ok=True)
        np.savez_compressed(p, __config__=np.array(json.dumps(self.cfg.to_dict())),
                            **self.params)
        return p

    @classmethod
    def load(cls, path: str | Path) -> "Transformer":
        data = np.load(Path(path), allow_pickle=False)
        cfg = ModelConfig.from_dict(json.loads(str(data["__config__"])))
        model = cls(cfg)
        for key in data.files:
            if key == "__config__":
                continue
            if key in model.params and model.params[key].shape == data[key].shape:
                model.params[key] = data[key].astype(np.float64)
        return model
