"""Sandboxed command execution: proot-distro Debian when available, hard limits always.

Honest boundaries, stated here and in the README:

* PRoot is a userspace chroot, not a virtual machine and not a security
  boundary. A determined process can still reach the phone's files through
  proot's own translation. NEXUS therefore never runs unreviewed third-party
  code in it and never puts secrets inside it.
* The command allowlist is enforced on the first word of the command; commands
  are executed without a shell, so `;`, `&&`, `$(...)` and backticks are passed
  as literal arguments instead of being interpreted.
* Every run gets a wall-clock timeout plus CPU, address-space, file-size and
  process limits, and its output is recorded in the database.
"""
from __future__ import annotations

import os
import resource
import site
import sys
import shlex
import shutil
import sqlite3
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional, Sequence

from .. import config, db
from ..logging_setup import get_logger

log = get_logger("lab")

SHELL_META = (";", "&&", "||", "|", "$(", "`", ">", "<")


@dataclass
class LabResult:
    command: str
    exit_code: int
    stdout: str = ""
    stderr: str = ""
    duration_ms: int = 0
    allowed: bool = True
    mode: str = "local"
    reason: str = ""
    run_id: Optional[int] = None

    @property
    def ok(self) -> bool:
        return self.allowed and self.exit_code == 0

    def to_dict(self) -> Dict:
        return {"command": self.command, "exit_code": self.exit_code,
                "stdout": self.stdout[-4000:], "stderr": self.stderr[-4000:],
                "duration_ms": self.duration_ms, "allowed": self.allowed,
                "mode": self.mode, "reason": self.reason, "run_id": self.run_id}


class LabRunner:
    def __init__(self, conn: sqlite3.Connection, cfg: Optional[Dict] = None):
        self.conn = conn
        self.cfg = cfg or config.load_config()
        l = self.cfg["lab"]
        self.enabled = bool(l["enabled"])
        self.distro = str(l["distro"])
        self.timeout = int(l["timeout_seconds"])
        self.memory_mb = int(l["memory_limit_mb"])
        self.file_mb = int(l["file_limit_mb"])
        self.max_procs = int(l["max_processes"])
        self.allowlist = [c.lower() for c in l["allowed_commands"]]
        self.projects_dir = config.data_dir() / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)

    # -- capability detection ---------------------------------------------
    def proot_available(self) -> bool:
        return shutil.which("proot-distro") is not None

    def mode(self) -> str:
        if self.proot_available():
            return f"proot-distro:{self.distro}"
        return "local-subprocess"

    def status(self) -> Dict:
        return {
            "enabled": self.enabled,
            "mode": self.mode(),
            "proot_installed": self.proot_available(),
            "isolation_note": ("PRoot is not a full security boundary and not a virtual machine; "
                               "it is a userspace root filesystem for build/test commands."),
            "timeout_seconds": self.timeout,
            "memory_limit_mb": self.memory_mb,
            "file_limit_mb": self.file_mb,
            "max_processes": self.max_procs,
            "allowed_commands": self.allowlist,
            "projects_dir": str(self.projects_dir),
        }

    # -- validation -------------------------------------------------------
    def validate(self, command: str | Sequence[str], allow_path: Optional[str | Path] = None,
                 cwd: Optional[str | Path] = None) -> tuple[bool, str, List[str]]:
        """allow_path permits exactly one executable the lab produced itself."""
        if isinstance(command, str):
            if any(meta in command for meta in SHELL_META):
                return False, "shell operators are not allowed in lab commands", []
            try:
                argv = shlex.split(command)
            except ValueError as exc:
                return False, f"could not parse command: {exc}", []
        else:
            argv = list(command)
        if not argv:
            return False, "empty command", []
        program = Path(argv[0]).name.lower()
        if program in self.allowlist:
            return True, "", argv
        if allow_path:
            candidate = Path(argv[0])
            if not candidate.is_absolute():
                candidate = Path(cwd or self.projects_dir) / candidate
            try:
                target = Path(allow_path).resolve()
                if candidate.resolve() == target and target.is_file() and os.access(target, os.X_OK) \
                        and config.data_dir().resolve() in target.parents:
                    return True, "", argv
            except OSError:
                pass
        return False, f"'{program}' is not in the lab allowlist", argv

    # -- execution --------------------------------------------------------
    def _limits(self):
        def apply() -> None:
            resource.setrlimit(resource.RLIMIT_AS, (self.memory_mb * 1024 * 1024,) * 2)
            resource.setrlimit(resource.RLIMIT_CPU, (self.timeout, self.timeout + 5))
            resource.setrlimit(resource.RLIMIT_FSIZE, (self.file_mb * 1024 * 1024,) * 2)
            try:
                resource.setrlimit(resource.RLIMIT_NPROC, (self.max_procs, self.max_procs))
            except (ValueError, OSError):
                pass
        return apply

    def run(self, command: str | Sequence[str], *, cwd: Optional[str | Path] = None,
            timeout: Optional[int] = None, allow_path: Optional[str | Path] = None) -> LabResult:
        display = command if isinstance(command, str) else " ".join(shlex.quote(a) for a in command)
        started_at = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        t0 = time.time()
        if not self.enabled:
            return self._record(LabResult(display, -1, allowed=False, reason="lab disabled in config"),
                                started_at, t0)
        ok, reason, argv = self.validate(command, allow_path=allow_path, cwd=cwd)
        if not ok:
            return self._record(LabResult(display, -1, allowed=False, reason=reason), started_at, t0)

        workdir = Path(cwd) if cwd else self.projects_dir
        workdir.mkdir(parents=True, exist_ok=True)
        env = {
            "PATH": "/usr/local/bin:/usr/bin:/bin",
            "HOME": str(workdir),
            "LANG": "C.UTF-8",
            "PYTHONUNBUFFERED": "1",
            "PIP_DISABLE_PIP_VERSION_CHECK": "1",
        }
        # In local mode the sandbox shares the interpreter's packages (pytest,
        # fastapi, ...). Inside proot the distro has its own Python instead.
        pythonpath = [p for p in (os.environ.get("PYTHONPATH", ""),
                                  site.getusersitepackages(),
                                  os.path.dirname(os.path.dirname(sys.executable))) if p]
        if pythonpath:
            env["PYTHONPATH"] = os.pathsep.join(pythonpath)
        if self.proot_available():
            argv = ["proot-distro", "login", self.distro, "--bind",
                    f"{self.projects_dir}:/projects", "--", "bash", "-lc",
                    f"cd /projects/{workdir.name} && " + " ".join(shlex.quote(a) for a in argv)]
            mode = f"proot-distro:{self.distro}"
        else:
            mode = "local-subprocess"
        try:
            proc = subprocess.run(argv, cwd=str(workdir), env=env, capture_output=True,
                                  text=True, timeout=timeout or self.timeout,
                                  stdin=subprocess.DEVNULL,  # no interactive input, ever
                                  preexec_fn=self._limits())
            result = LabResult(display, proc.returncode, proc.stdout or "", proc.stderr or "",
                               int((time.time() - t0) * 1000), True, mode)
        except subprocess.TimeoutExpired:
            result = LabResult(display, 124, "", f"timed out after {timeout or self.timeout}s",
                               int((time.time() - t0) * 1000), True, mode, "timeout")
        except FileNotFoundError:
            result = LabResult(display, 127, "", f"{argv[0]} not found", 0, True, mode,
                               "executable missing")
        except OSError as exc:
            import errno as _errno
            if getattr(exc, "errno", None) == _errno.EAGAIN:
                reason = ("process limit reached: the phone (or this machine) already has too many "
                          "processes for the lab's limit; close other apps and try again")
            else:
                reason = f"os error: {exc}"
            result = LabResult(display, 126, "", str(exc), 0, True, mode, reason)
        return self._record(result, started_at, t0)

    def _record(self, result: LabResult, started_at: str, t0: float) -> LabResult:
        try:
            result.run_id = db.record_lab_run(
                self.conn, command=result.command, cwd=str(self.projects_dir),
                exit_code=result.exit_code, started_at=started_at,
                duration_ms=result.duration_ms or int((time.time() - t0) * 1000),
                allowed=result.allowed, stdout=result.stdout, stderr=result.stderr)
        except sqlite3.Error as exc:  # logging must never break a run
            log.warning("could not record lab run: %s", exc)
        return result

    # -- helpers ----------------------------------------------------------
    def project_dir(self, name: str) -> Path:
        safe = "".join(ch for ch in name if ch.isalnum() or ch in "-_.").strip(".") or "project"
        path = self.projects_dir / safe
        path.mkdir(parents=True, exist_ok=True)
        return path

    def verify_python(self, code: str, *, timeout: Optional[int] = None) -> LabResult:
        """Run a short Python snippet in the sandbox (used to test doc examples)."""
        scratch = self.project_dir("_verify")
        script = scratch / f"snippet-{int(time.time() * 1000)}.py"
        script.write_text(code, encoding="utf-8")
        result = self.run(["python3", script.name], cwd=scratch, timeout=timeout)
        try:
            script.unlink()
        except OSError:
            pass
        return result
