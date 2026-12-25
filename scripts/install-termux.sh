#!/usr/bin/env bash
# NEXUS SOFTWARE ENGINEER - Termux installer.
# Run from inside the cloned repository:  bash scripts/install-termux.sh
set -e

echo "==> updating Termux packages"
pkg update -y && pkg upgrade -y

echo "==> installing base tools"
pkg install -y python python-numpy python-pip git curl proot-distro tmux

echo "==> installing Python packages (pure Python only; NumPy comes from pkg)"
# pip is NOT upgraded: Termux forbids it and it breaks the python-pip package
pip install "pydantic<2" "fastapi<0.100" "httpx<0.28" uvicorn pytest

echo "==> creating the Debian lab (optional, needs ~400 MB)"
if command -v proot-distro >/dev/null 2>&1; then
  proot-distro install debian || echo "Debian already installed or failed; the lab falls back to local mode"
  proot-distro login debian -- bash -lc "apt update && apt install -y python3 python3-pip git curl" \
    || echo "lab setup incomplete; NEXUS still runs, lab commands fall back to local mode"
fi

echo "==> initialising NEXUS"
python -m nexus.cli init

echo
echo "==> done. start the dashboard with:"
echo "    python -m nexus.cli serve"
echo "    then open http://127.0.0.1:8000"
