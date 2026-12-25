import numpy as np

from nexus.model import nn
from nexus.model.transformer import ModelConfig, Transformer


def tiny_model():
    return Transformer(ModelConfig(vocab_size=32, context_len=8, d_model=16, n_heads=2,
                                   n_layers=1, mlp_ratio=2, seed=0))


def test_forward_shapes_and_loss():
    model = tiny_model()
    idx = np.array([[1, 2, 3, 4, 5]])
    loss, logits, _ = model.forward(idx, np.array([[2, 3, 4, 5, 6]]))
    assert logits.shape == (1, 5, 32)
    assert loss > 0


def test_gradients_match_finite_differences():
    model = tiny_model()
    rng = np.random.default_rng(0)
    idx = rng.integers(0, 32, (2, 5))
    targets = rng.integers(0, 32, (2, 5))
    _, _, cache = model.forward(idx, targets)
    grads = model.backward(cache)
    eps = 1e-6
    for name in ("wte", "wpe", "bout", "l0.wqkv", "l0.wfc", "l0.ln1g", "lnfg"):
        param = model.params[name]
        pos = tuple(int(rng.integers(0, size)) for size in param.shape)
        original = param[pos]
        param[pos] = original + eps
        up, _, _ = model.forward(idx, targets)
        param[pos] = original - eps
        down, _, _ = model.forward(idx, targets)
        param[pos] = original
        numeric = (up - down) / (2 * eps)
        assert abs(numeric - grads[name][pos]) < 1e-4


def test_adam_reduces_loss_on_a_tiny_task():
    model = tiny_model()
    opt = nn.Adam(model.params, lr=0.01)
    idx = np.array([[1, 2, 3, 4]] * 4)
    targets = np.array([[2, 3, 4, 5]] * 4)
    first, _, cache = model.forward(idx, targets)
    opt.step(model.backward(cache))
    last = first
    for _ in range(20):
        last, _, cache = model.forward(idx, targets)
        opt.step(model.backward(cache))
    assert last < first


def test_generation_produces_requested_tokens():
    model = tiny_model()
    out = model.generate(np.array([[1, 2]]), max_new_tokens=3, temperature=1.0, top_k=5)
    assert out.shape == (1, 5)


def test_save_and_load_roundtrip(tmp_path):
    model = tiny_model()
    path = model.save(tmp_path / "m.npz")
    again = Transformer.load(path)
    idx = np.array([[1, 2, 3]])
    _, a, _ = model.forward(idx)
    _, b, _ = again.forward(idx)
    assert np.allclose(a, b)
