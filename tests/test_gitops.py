import pytest

from nexus.gitops import GitOps, PushRefused


def make_project(tmp_path):
    project = tmp_path / "proj"
    (project / "tests").mkdir(parents=True)
    (project / "app.py").write_text("print('v1')\n", encoding="utf-8")
    (project / "README.md").write_text("# p\n", encoding="utf-8")
    return project


def test_prepare_shows_diff_and_requires_approval(conn, tmp_path):
    make_project(tmp_path)
    ops = GitOps(conn, projects_dir=tmp_path)
    change = ops.prepare("proj", "first change")
    assert change.commit
    assert change.branch.startswith("nexus/")
    assert change.code.isdigit() and len(change.code) == 6
    with pytest.raises(PushRefused):
        ops.push(change.request_id, "https://github.com/u/r.git")


def test_wrong_code_does_not_approve(conn, tmp_path):
    make_project(tmp_path)
    ops = GitOps(conn, projects_dir=tmp_path)
    change = ops.prepare("proj", "change")
    with pytest.raises(PushRefused):
        ops.approve(change.request_id, "000000")
    with pytest.raises(PushRefused):
        ops.push(change.request_id, "https://github.com/u/r.git")


def test_approved_push_without_token_is_refused(conn, tmp_path, monkeypatch):
    make_project(tmp_path)
    ops = GitOps(conn, projects_dir=tmp_path)
    change = ops.prepare("proj", "change")
    ops.approve(change.request_id, change.code)
    monkeypatch.delenv("NEXUS_GIT_TOKEN", raising=False)
    with pytest.raises(PushRefused):
        ops.push(change.request_id, "https://github.com/u/r.git")


def test_protected_branch_cannot_be_prepared(conn, tmp_path):
    make_project(tmp_path)
    ops = GitOps(conn, projects_dir=tmp_path)
    with pytest.raises(PushRefused):
        ops.prepare("proj", "x", branch="main")
