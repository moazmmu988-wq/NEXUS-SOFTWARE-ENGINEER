"""The lab verification must trust proot-distro's own report, not a guessed path."""

from nexus.lab import verify as lab_verify
from nexus.lab.runner import LabResult


def test_parse_installed_reads_the_distro_list():
    output = """Supported distributions:
  * debian (installed)  Debian stable
  * ubuntu (not installed)
  * alpine (installed)"""
    assert lab_verify.parse_installed(output) == ["debian", "alpine"]


def test_installed_distro_is_not_reported_missing(seeded, monkeypatch):
    """His phone: proot-distro and debian both installed, path lookup missed it."""
    monkeypatch.setattr(lab_verify.LabRunner, "proot_available", lambda self: True)
    monkeypatch.setattr(lab_verify, "installed_distros", lambda lab: ["debian"])
    monkeypatch.setattr(lab_verify, "rootfs_candidates", lambda lab: [])
    info = lab_verify.status(seeded)
    assert info["proot_installed"] is True
    assert info["distro_reported_installed"] is True
    assert info["rootfs_present"] is True


def test_verify_proceeds_into_the_steps_when_the_distro_is_listed(seeded, monkeypatch):
    monkeypatch.setattr(lab_verify.LabRunner, "proot_available", lambda self: True)
    monkeypatch.setattr(lab_verify, "installed_distros", lambda lab: ["debian"])
    monkeypatch.setattr(lab_verify, "rootfs_candidates", lambda lab: [])

    calls = []

    def fake_run(self, command, *, cwd=None, timeout=None, allow_path=None):
        calls.append(command if isinstance(command, str) else " ".join(command))
        if "gcc" in str(command):
            binary = lab_verify.Path(cwd) / "lab_demo"
            binary.write_bytes(b"\x7fELF fake")
            binary.chmod(0o755)
        return LabResult(str(command), 0, stdout="ok", stderr="", duration_ms=5,
                         allowed=True, mode="proot-distro:debian")

    monkeypatch.setattr(lab_verify.LabRunner, "run", fake_run)
    report = lab_verify.verify(seeded)
    steps = [step["step"] for step in report["steps"]]
    assert "os-release" in steps and "kernel" in steps
    assert "compile inside lab" in steps and "run inside lab" in steps
    assert report["ok"] is True
    assert "install_command" not in report or report.get("reason_ar") is None
