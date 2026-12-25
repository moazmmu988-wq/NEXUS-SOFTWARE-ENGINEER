"""Local git work, and a push that cannot happen without the user's explicit yes.

The boundary, in code:

* NEXUS prepares work locally: it initialises a repository, creates a branch,
  commits, and produces the diff it would push. Nothing leaves the phone here.
* A prepared push becomes a pending request with a short approval code. The
  request records the exact commit hash that was shown.
* ``push`` refuses unless (a) the request exists, (b) it was approved with the
  matching code, (c) the commit on disk is still the same commit that was shown,
  (d) a credential is present in the environment *at that moment*, and
  (e) the target is a new or existing feature branch, never a force push and
  never a ref deletion.
* The credential is never written to disk: it is used inside one command line,
  and the remote is never stored with a token in its URL.
"""
from __future__ import annotations

import json
import os
import re
import secrets
import sqlite3
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from . import config, db
from .logging_setup import get_logger

log = get_logger("gitops")

PROTECTED_BRANCHES = {"main", "master"}
PENDING_KEY = "pending_pushes"


class PushRefused(RuntimeError):
    pass


@dataclass
class PreparedChange:
    request_id: str
    code: str
    project: str
    branch: str
    base_branch: str
    commit: str
    stat: str
    diff: str
    files: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {"request_id": self.request_id, "approval_code": self.code,
                "project": self.project, "branch": self.branch, "base_branch": self.base_branch,
                "commit": self.commit, "stat": self.stat, "diff": self.diff[:20000],
                "files": self.files}


class GitOps:
    def __init__(self, conn: sqlite3.Connection, cfg: Optional[Dict] = None,
                 projects_dir: Optional[Path] = None):
        self.conn = conn
        self.cfg = cfg or config.load_config()
        self.projects_dir = Path(projects_dir) if projects_dir else config.data_dir() / "projects"
        self.projects_dir.mkdir(parents=True, exist_ok=True)

    # -- git plumbing -----------------------------------------------------
    def _git(self, cwd: Path, *args: str, timeout: int = 60) -> subprocess.CompletedProcess:
        return subprocess.run(["git", *args], cwd=str(cwd), capture_output=True, text=True,
                              timeout=timeout, env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"),
                                                    "HOME": str(cwd), "GIT_AUTHOR_NAME": "NEXUS",
                                                    "GIT_AUTHOR_EMAIL": "nexus@localhost",
                                                    "GIT_COMMITTER_NAME": "NEXUS",
                                                    "GIT_COMMITTER_EMAIL": "nexus@localhost",
                                                    "GIT_CONFIG_NOSYSTEM": "1"})

    def _ensure_repo(self, path: Path) -> None:
        if not (path / ".git").exists():
            self._git(path, "init", "-q", "-b", "main")
            self._git(path, "add", "-A")
            self._git(path, "commit", "-q", "-m", "initial commit")

    # -- prepare ----------------------------------------------------------
    def prepare(self, project: str, message: str, branch: Optional[str] = None,
                base_branch: str = "main") -> PreparedChange:
        path = self.projects_dir / project
        if not path.exists():
            raise FileNotFoundError(f"project folder not found: {path}")
        self._ensure_repo(path)
        branch = branch or f"nexus/{time.strftime('%Y%m%d-%H%M%S')}"
        if branch in PROTECTED_BRANCHES:
            raise PushRefused("refusing to prepare a change directly on a protected branch")
        self._git(path, "checkout", "-q", "-B", branch)
        self._git(path, "add", "-A")
        status = self._git(path, "status", "--porcelain").stdout.strip()
        if status:
            self._git(path, "commit", "-q", "-m", message or "NEXUS change")
        commit = self._git(path, "rev-parse", "HEAD").stdout.strip()
        stat = self._git(path, "diff", "--stat", f"{base_branch}..{branch}").stdout.strip()
        if not stat:
            stat = self._git(path, "show", "--stat", "--oneline", "HEAD").stdout.strip()
        diff = self._git(path, "diff", f"{base_branch}..{branch}").stdout
        if not diff:
            diff = self._git(path, "show", "HEAD").stdout
        files = [line.strip() for line in
                 self._git(path, "diff", "--name-only", f"{base_branch}..{branch}").stdout.splitlines()
                 if line.strip()]

        request_id = f"push-{secrets.token_hex(4)}"
        code = f"{secrets.randbelow(900000) + 100000}"
        pending = self._pending()
        pending[request_id] = {"project": project, "branch": branch, "base_branch": base_branch,
                               "commit": commit, "code": code, "approved": False,
                               "created_at": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                               "message": message}
        db.set_setting(self.conn, PENDING_KEY, pending)
        return PreparedChange(request_id=request_id, code=code, project=project, branch=branch,
                              base_branch=base_branch, commit=commit, stat=stat,
                              diff=diff, files=files)

    # -- approval ---------------------------------------------------------
    def _pending(self) -> Dict[str, Dict]:
        return db.get_setting(self.conn, PENDING_KEY, {}) or {}

    def approve(self, request_id: str, code: str) -> Dict:
        pending = self._pending()
        request = pending.get(request_id)
        if request is None:
            raise PushRefused(f"no prepared change with id {request_id}")
        if str(request.get("code")) != str(code).strip():
            raise PushRefused("approval code does not match; nothing was approved")
        request["approved"] = True
        request["approved_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
        db.set_setting(self.conn, PENDING_KEY, pending)
        return {"request_id": request_id, "approved": True, "branch": request["branch"],
                "commit": request["commit"]}

    # -- push -------------------------------------------------------------
    def push(self, request_id: str, remote: str, token_env: str = "NEXUS_GIT_TOKEN") -> Dict:
        pending = self._pending()
        request = pending.get(request_id)
        if request is None:
            raise PushRefused("unknown request; prepare a change first")
        if not request.get("approved"):
            raise PushRefused("this change has not been approved; nothing was pushed")
        branch = request["branch"]
        if branch in PROTECTED_BRANCHES:
            raise PushRefused("refusing to push directly to a protected branch")
        token = os.environ.get(token_env, "")
        if not token:
            raise PushRefused(
                f"no credential in the environment ({token_env}). The token is never stored "
                "on disk; set it for this command only and try again.")
        if not re.match(r"^https://", remote):
            raise PushRefused("remote must be an https URL")

        path = self.projects_dir / request["project"]
        head = self._git(path, "rev-parse", "HEAD").stdout.strip()
        if head != request["commit"]:
            raise PushRefused("the working tree changed after approval; prepare the change again")

        host_path = re.sub(r"^https://", "", remote)
        authenticated = f"https://x-access-token:{token}@{host_path}"
        result = self._git(path, "push", "--porcelain", authenticated,
                           f"HEAD:refs/heads/{branch}", timeout=180)
        pushed = result.returncode == 0
        if pushed:
            request["pushed_at"] = time.strftime("%Y-%m-%dT%H:%M:%S%z")
            request["remote"] = re.sub(r"//[^@]*@", "//", remote)
            db.set_setting(self.conn, PENDING_KEY, pending)
        return {"pushed": pushed, "branch": branch, "commit": request["commit"],
                "remote": re.sub(r"//[^@]*@", "//", remote),
                "output": (result.stdout or result.stderr).strip()[-800:]}

    # -- read-only helpers ------------------------------------------------
    def log(self, project: str, limit: int = 10) -> List[Dict]:
        path = self.projects_dir / project
        if not (path / ".git").exists():
            return []
        out = self._git(path, "log", f"-{limit}", "--pretty=%h|%ad|%s",
                        "--date=short").stdout.strip()
        rows = []
        for line in out.splitlines():
            parts = line.split("|", 2)
            if len(parts) == 3:
                rows.append({"commit": parts[0], "date": parts[1], "message": parts[2]})
        return rows

    def branches(self, project: str) -> List[str]:
        path = self.projects_dir / project
        if not (path / ".git").exists():
            return []
        return [b.strip("* ").strip() for b in
                self._git(path, "branch", "--list").stdout.splitlines() if b.strip()]
