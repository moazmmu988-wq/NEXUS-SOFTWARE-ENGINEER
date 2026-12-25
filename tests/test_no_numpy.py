"""The knowledge base must start even when NumPy cannot be imported.

This reproduces the device failure (a broken numpy .so) by putting a stub numpy
that raises on import first on PYTHONPATH, then running the CLI in a subprocess.
"""
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def run_cli(args, tmp_path, data_dir):
    stub = tmp_path / "stub"
    stub.mkdir(exist_ok=True)
    (stub / "numpy.py").write_text('raise ImportError("numpy blocked for this test")\n',
                                   encoding="utf-8")
    env = dict(os.environ, PYTHONPATH=f"{stub}{os.pathsep}{ROOT}",
               NEXUS_DATA_DIR=str(data_dir))
    return subprocess.run([sys.executable, "-m", "nexus.cli", *args], capture_output=True,
                          text=True, env=env, cwd=str(ROOT), timeout=180)


def test_init_ask_and_inbox_work_without_numpy(tmp_path):
    data = tmp_path / "data"
    init = run_cli(["init"], tmp_path, data)
    assert init.returncode == 0, init.stderr
    assert "جاهز" in init.stdout
    assert (data / "knowledge.db").exists()

    ask = run_cli(["ask", "ما هي القائمة في بايثون؟"], tmp_path, data)
    assert ask.returncode == 0, ask.stderr
    assert "قائمة" in ask.stdout
    assert "المصادر" in ask.stdout

    inbox = run_cli(["inbox", "ingest"], tmp_path, data)
    assert inbox.returncode == 0, inbox.stderr


def test_training_refuses_with_a_clear_message_without_numpy(tmp_path):
    data = tmp_path / "data"
    run_cli(["init"], tmp_path, data)
    train = run_cli(["train", "--steps", "2"], tmp_path, data)
    assert train.returncode == 1
    assert "numpy is not importable" in (train.stderr + train.stdout)
    assert "pkg reinstall python-numpy" in (train.stderr + train.stdout)
