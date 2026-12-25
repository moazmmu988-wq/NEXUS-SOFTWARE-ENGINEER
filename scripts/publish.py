"""Publish the working tree to GitHub through the REST API (no stored remote).

Usage:
    NEXUS_GIT_TOKEN=<token> python3 scripts/publish.py <owner>/<repo> "commit message"

The token is read from the environment for this run only. Nothing is written to
disk and no git remote is configured, so no credential survives the command.
"""
from __future__ import annotations

import base64
import json
import os
import subprocess
import sys
import urllib.error
import urllib.request


def call(token: str, method: str, url: str, payload=None):
    data = json.dumps(payload).encode() if payload is not None else None
    request = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"token {token}", "Accept": "application/vnd.github+json",
        "Content-Type": "application/json", "User-Agent": "nexus-publish"})
    with urllib.request.urlopen(request, timeout=90) as response:
        return json.loads(response.read().decode())


def main() -> int:
    if len(sys.argv) < 3:
        print(__doc__)
        return 2
    repo, message = sys.argv[1], sys.argv[2]
    token = os.environ.get("NEXUS_GIT_TOKEN", "")
    if not token:
        print("NEXUS_GIT_TOKEN is not set; refusing to publish without a credential")
        return 2
    api = f"https://api.github.com/repos/{repo}"
    files = subprocess.check_output(["git", "ls-files"], text=True).split()
    try:
        parent = call(token, "GET", f"{api}/git/ref/heads/main")["object"]["sha"]
        base_tree = call(token, "GET", f"{api}/git/commits/{parent}")["tree"]["sha"]
    except urllib.error.HTTPError as exc:
        if exc.code != 404:
            raise
        parent, base_tree = None, None
    entries = []
    for path in files:
        blob = call(token, "POST", f"{api}/git/blobs", {
            "content": base64.b64encode(open(path, "rb").read()).decode(), "encoding": "base64"})
        entries.append({"path": path, "mode": "100755" if os.access(path, os.X_OK) else "100644",
                        "type": "blob", "sha": blob["sha"]})
    tree_payload = {"tree": entries}
    if base_tree:
        tree_payload["base_tree"] = base_tree
    tree = call(token, "POST", f"{api}/git/trees", tree_payload)
    commit_payload = {"message": message, "tree": tree["sha"]}
    if parent:
        commit_payload["parents"] = [parent]
    commit = call(token, "POST", f"{api}/git/commits", commit_payload)
    if parent:
        call(token, "PATCH", f"{api}/git/refs/heads/main", {"sha": commit["sha"], "force": False})
    else:
        call(token, "POST", f"{api}/git/refs", {"ref": "refs/heads/main", "sha": commit["sha"]})
    print(f"published {len(entries)} files to {repo} at {commit['sha']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
