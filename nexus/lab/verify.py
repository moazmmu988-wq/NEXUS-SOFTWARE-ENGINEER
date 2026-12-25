"""Prove the lab is real Linux, with evidence, or say exactly what is missing.

Every claim in the report comes from a command that actually ran: the kernel and
distribution it reports, the packages apt really installed, the compiler's real
output, and a file that exists on disk after being written inside the lab.

Nothing here touches /system, /vendor, /boot or mounts anything. The commands are
apt-get, the compiler, and writing inside the lab's own directory.
"""
from __future__ import annotations

import os
import sqlite3
import subprocess
import time
from pathlib import Path
from typing import Dict, List

from .. import config
from .runner import LabRunner

INSTALL_COMMAND = "pkg install proot-distro && proot-distro install debian"
SMALL_PACKAGE = "bc"
DEMO_C = r'''
#include <stdio.h>
int main(void) {
    long total = 0;
    for (int i = 1; i <= 10; i++) total += i;
    printf("lab says: sum(1..10)=%ld\n", total);
    return 0;
}
'''


def _step(name: str, result, detail: str = "") -> Dict:
    data = result.to_dict() if hasattr(result, "to_dict") else result
    return {"step": name, "exit_code": data.get("exit_code"), "stdout": (data.get("stdout") or "")[-1500:],
            "stderr": (data.get("stderr") or "")[-800:], "allowed": data.get("allowed"),
            "mode": data.get("mode"), "reason": data.get("reason", ""), "detail": detail,
            "ok": bool(data.get("allowed")) and data.get("exit_code") == 0}


def parse_installed(output: str) -> List[str]:
    """Read `proot-distro list` output. The distro's own report is the source of truth.

    Format varies between versions, so accept every line that names a distro and
    says it is installed, e.g. "  * debian (installed)" or "✔ debian".
    """
    installed: List[str] = []
    for line in (output or "").splitlines():
        low = line.lower()
        if "installed" not in low or "not installed" in low:
            continue
        for token in low.replace("(", " ").replace(")", " ").replace("*", " ").replace("✔", " ").split():
            if token and token not in ("installed", "distro", "distribution", "supported", "the", "-"):
                installed.append(token.strip(":,"))
                break
    return installed


def installed_distros(lab: LabRunner) -> List[str]:
    try:
        result = subprocess.run(["proot-distro", "list"], capture_output=True, text=True,
                                timeout=30)
        return parse_installed(result.stdout)
    except Exception:
        return []


def rootfs_candidates(lab: LabRunner) -> List[Path]:
    prefixes = [os.environ.get("PREFIX", ""), "/data/data/com.termux/files/usr",
                str(Path.home() / ".." / "usr")]
    paths = [Path(prefix) / "var/lib/proot-distro/installed-rootfs" / lab.distro
             for prefix in prefixes if prefix]
    paths.append(Path.home() / ".proot-distro" / lab.distro)
    return paths


def status(conn: sqlite3.Connection) -> Dict:
    lab = LabRunner(conn)
    proot = lab.proot_available()
    reported = installed_distros(lab) if proot else []
    rootfs = next((path for path in rootfs_candidates(lab) if path.exists()), None)
    # The distro's own list is authoritative: a missing directory in an unexpected
    # place must never make an installed distro look absent.
    rootfs_present = lab.distro in reported or rootfs is not None
    return {"proot_installed": proot, "distro": lab.distro,
            "distro_reported_installed": lab.distro in reported,
            "installed_distros": reported,
            "rootfs_present": rootfs_present, "rootfs_path": str(rootfs) if rootfs else "",
            "mode": lab.mode(), "install_command": INSTALL_COMMAND,
            "kernel_boundary_ar": ("proot ليست آلة افتراضية: النواة هي نواة أندرويد نفسها. "
                                   "لذلك لا docker ولا systemd ولا root حقيقي، لكن bash وapt وgcc "
                                   "وpython وnode حقيقية وتعمل على ملفات حقيقية.")}


def verify(conn: sqlite3.Connection, *, allow_apt: bool = False, local: bool = False) -> Dict:
    """Run the real checks. allow_apt is required before apt-get touches the network.

    local=True runs the same steps on the host's own Linux instead of inside the
    distro, and says so in every step. It is never presented as the distro.
    """
    lab = LabRunner(conn)
    info = status(conn)
    report: Dict = {"status": info, "steps": [], "ok": False}
    if local:
        report["mode_note_ar"] = ("هذه الخطوات اشتغلت على لينكس المضيف نفسه، مش داخل توزيعة "
                                  "proot. مفيدة كدليل على أن التنفيذ حقيقي، لكنها ليست دليل "
                                  "على أن التوزيعة مثبتة.")

    if not local and (not info["proot_installed"] or not info["rootfs_present"]):
        missing = []
        if not info["proot_installed"]:
            missing.append("proot-distro غير مثبت")
        if not info["rootfs_present"]:
            missing.append(f"توزيعة {info['distro']} غير مثبتة")
        report["reason_ar"] = ("، ".join(missing) + ". المختبر لا يستطيع تشغيل لينكس حقيقي بدونها. "
                              "شغّل الأمر التالي مرة واحدة:")
        report["install_command"] = INSTALL_COMMAND
        report["honest_note_ar"] = ("لن أشغّل شيئاً وأسمّيه لينكس وهو ليس كذلك. هذه النتيجة "
                                    "تعني أن المختبر غير جاهز، لا أن الاختبار نجح.")
        return report

    report["steps"].append(_step("os-release", lab.run("cat /etc/os-release")))
    report["steps"].append(_step("kernel", lab.run("uname -a")))

    if allow_apt:
        report["steps"].append(_step("apt-get update", lab.run("apt-get update", timeout=300)))
        report["steps"].append(_step(f"apt-get install {SMALL_PACKAGE}",
                                     lab.run(f"apt-get install -y {SMALL_PACKAGE}", timeout=300)))
        report["steps"].append(_step("package works", lab.run(f"echo '2+3' | {SMALL_PACKAGE}")))

    workdir = lab.project_dir("verify")
    source = workdir / "lab_demo.c"
    source.write_text(DEMO_C, encoding="utf-8")
    report["steps"].append(_step("write file in lab", lab.run("ls -l lab_demo.c", cwd=workdir)))
    compiled = lab.run("gcc lab_demo.c -o lab_demo", cwd=workdir)
    report["steps"].append(_step("compile inside lab", compiled))
    binary = workdir / "lab_demo"
    if compiled.exit_code == 0:
        report["steps"].append(_step("run inside lab", lab.run("./lab_demo", cwd=workdir,
                                                               allow_path=binary)))
    report["file_on_disk"] = {"path": str(binary), "exists": binary.exists(),
                              "bytes": binary.stat().st_size if binary.exists() else 0,
                              "written_at": time.strftime("%Y-%m-%dT%H:%M:%S%z")}
    report["ok"] = all(step["ok"] for step in report["steps"]) and report["file_on_disk"]["exists"]
    return report
