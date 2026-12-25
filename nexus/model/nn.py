"""Minimal neural-network primitives in NumPy, with hand-written backward passes.

Every function has a matching backward function and the pair is checked against
numerical gradients in tests/test_nn.py. Nothing here is a placeholder: the
Transformer in transformer.py is trained by backpropagation through these.
"""
from __future__ import annotations

from ..optional import require_numpy

np = require_numpy()

EPS = 1e-5


def softmax(x: np.ndarray, axis: int = -1) -> np.ndarray:
    shifted = x - np.max(x, axis=axis, keepdims=True)
    e = np.exp(shifted)
    return e / np.sum(e, axis=axis, keepdims=True)


def gelu(x: np.ndarray) -> np.ndarray:
    """Tanh approximation of GELU (same as PyTorch's default)."""
    return 0.5 * x * (1.0 + np.tanh(np.sqrt(2.0 / np.pi) * (x + 0.044715 * x ** 3)))


def gelu_grad(x: np.ndarray) -> np.ndarray:
    c = np.sqrt(2.0 / np.pi)
    t = np.tanh(c * (x + 0.044715 * x ** 3))
    inner = c * (1.0 + 3 * 0.044715 * x ** 2)
    return 0.5 * (1.0 + t) + 0.5 * x * (1.0 - t ** 2) * inner


def layernorm_forward(x: np.ndarray, g: np.ndarray, b: np.ndarray):
    mu = x.mean(axis=-1, keepdims=True)
    var = x.var(axis=-1, keepdims=True)
    inv = 1.0 / np.sqrt(var + EPS)
    xhat = (x - mu) * inv
    out = xhat * g + b
    return out, (xhat, inv, g)


def layernorm_backward(dy: np.ndarray, cache):
    xhat, inv, g = cache
    n = dy.shape[-1]
    dxhat = dy * g
    dx = inv / n * (n * dxhat - dxhat.sum(axis=-1, keepdims=True)
                    - xhat * (dxhat * xhat).sum(axis=-1, keepdims=True))
    dg = (dy * xhat).reshape(-1, n).sum(axis=0)
    db = dy.reshape(-1, n).sum(axis=0)
    return dx, dg, db


def cross_entropy(logits: np.ndarray, targets: np.ndarray):
    """Mean cross entropy. ``logits`` is (N,V), ``targets`` is (N,) with -1 = ignore."""
    n, v = logits.shape
    valid = targets >= 0
    if not np.any(valid):
        return 0.0, np.zeros_like(logits)
    lg = logits[valid]
    tg = targets[valid]
    shifted = lg - lg.max(axis=-1, keepdims=True)
    logsumexp = np.log(np.exp(shifted).sum(axis=-1, keepdims=True))
    logprobs = shifted - logsumexp
    loss = -logprobs[np.arange(tg.shape[0]), tg].mean()
    grad = np.zeros_like(logits)
    probs = np.exp(logprobs)
    probs[np.arange(tg.shape[0]), tg] -= 1.0
    grad[valid] = probs / tg.shape[0]
    return float(loss), grad


def dropout_forward(x: np.ndarray, p: float, rng: np.random.Generator):
    if p <= 0.0:
        return x, None
    keep = 1.0 - p
    mask = (rng.random(x.shape) < keep).astype(np.float64) / keep
    return x * mask, mask


def dropout_backward(dy: np.ndarray, mask) -> np.ndarray:
    return dy if mask is None else dy * mask


class Adam:
    """Adam with decoupled weight decay and global-norm clipping."""

    def __init__(self, params: dict, lr: float = 3e-3, betas=(0.9, 0.99),
                 eps: float = 1e-8, weight_decay: float = 0.0, grad_clip: float = 0.0):
        self.params = params
        self.lr, self.b1, self.b2, self.eps = lr, betas[0], betas[1], eps
        self.wd, self.clip = weight_decay, grad_clip
        self.m = {k: np.zeros_like(v) for k, v in params.items()}
        self.v = {k: np.zeros_like(v) for k, v in params.items()}
        self.t = 0
        self.last_grad_norm = 0.0

    def step(self, grads: dict) -> float:
        self.t += 1
        norm = float(np.sqrt(sum(float((g ** 2).sum()) for g in grads.values())))
        self.last_grad_norm = norm
        scale = 1.0
        if self.clip and norm > self.clip:
            scale = self.clip / (norm + 1e-12)
        for k, p in self.params.items():
            g = grads.get(k)
            if g is None:
                continue
            g = g * scale
            if self.wd and p.ndim > 1:
                p -= self.lr * self.wd * p
            self.m[k] = self.b1 * self.m[k] + (1 - self.b1) * g
            self.v[k] = self.b2 * self.v[k] + (1 - self.b2) * (g * g)
            mhat = self.m[k] / (1 - self.b1 ** self.t)
            vhat = self.v[k] / (1 - self.b2 ** self.t)
            p -= self.lr * mhat / (np.sqrt(vhat) + self.eps)
        return norm
