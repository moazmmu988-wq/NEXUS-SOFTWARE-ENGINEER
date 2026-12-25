"""Language runtime registry: what can actually execute on this phone, and what cannot.

Honesty rules this file enforces:

* A language is listed as runnable only when its executable is present and the
  lab can launch it. Nothing is advertised as supported on the strength of a
  plan to support it.
* Installing anything prints the package and its real size first and refuses to
  proceed without an explicit confirmation. Java alone is a few hundred
  megabytes; storage on a 6 GB phone is not free.
* HTML and CSS are not executed. They are served on a local port and the URL is
  returned, with the plain statement that rendering needs a browser.
* Every run reports the exit code, stdout, stderr and the time it took, from the
  actual process.
"""
from __future__ import annotations

import functools
import http.server
import shutil
import socket
import subprocess
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from ..activity import track
from .runner import LabRunner


@dataclass
class Runtime:
    key: str
    name_ar: str
    name_en: str
    extensions: List[str]
    executable: str
    package: str
    approx_mb: int
    run_template: str
    compile_template: str = ""
    language: str = ""
    note_ar: str = ""
    serves: bool = False

    def to_dict(self, installed: Optional[bool] = None, size_mb: Optional[float] = None) -> Dict:
        return {"key": self.key, "name_ar": self.name_ar, "name_en": self.name_en,
                "extensions": self.extensions, "executable": self.executable,
                "package": self.package, "approx_mb": self.approx_mb,
                "installed": installed, "real_size_mb": size_mb,
                "serves": self.serves, "note_ar": self.note_ar}


RUNTIMES: List[Runtime] = [
    Runtime("python", "بايثون", "Python", [".py"], "python3", "python3", 60,
            "{exe} {file}", language="Python",
            note_ar="مثبت أصلاً في Termux، وهو اللغة الأساسية للمشروع."),
    Runtime("javascript", "جافاسكربت", "JavaScript (Node.js)", [".js", ".mjs"], "node", "nodejs", 55,
            "{exe} {file}", language="JavaScript",
            note_ar="Node.js يشغّل جافاسكربت على الطرفية. المتصفح شيء آخر."),
    Runtime("c", "سي", "C", [".c"], "gcc", "gcc", 90, "./{bin}", "{cc} {file} -o {bin}", "C",
            note_ar="يحتاج مترجم gcc ثم يشغّل الملف الناتج."),
    Runtime("cpp", "سي بلس بلس", "C++", [".cpp", ".cc"], "g++", "g++", 120, "./{bin}",
            "{cc} {file} -o {bin}", "C++", note_ar="نفس gcc لكن مع دعم C++."),
    Runtime("java", "جافا", "Java", [".java"], "javac", "openjdk-17-jdk-headless", 200,
            "java -cp {dir} {class}", "javac {file}", "Java",
            note_ar="الأثقل في القائمة: حوالي 200 ميجا. لن يُثبت إلا بموافقتك."),
    Runtime("go", "جو", "Go", [".go"], "go", "golang", 320, "{exe} run {file}", language="Go",
            note_ar="حزمة golang كبيرة (أكثر من 300 ميجا) وقد تكون ثقيلة على هاتفك."),
    Runtime("ruby", "روبي", "Ruby", [".rb"], "ruby", "ruby", 30, "{exe} {file}", language="Ruby"),
    Runtime("php", "بي إتش بي", "PHP", [".php"], "php", "php", 25, "{exe} {file}", language="PHP"),
    Runtime("shell", "شل", "Shell", [".sh"], "bash", "bash", 5, "{exe} {file}", language="Shell",
            note_ar="باش موجود في Termux. يُشغّل السكربت كما هو."),
    Runtime("html", "HTML", "HTML", [".html", ".htm"], "", "", 0, "", language="HTML",
            serves=True, note_ar="لا يُنفَّذ. يُقدَّم على منفذ محلي، والعرض يحتاج متصفحاً."),
    Runtime("css", "CSS", "CSS", [".css"], "", "", 0, "", language="CSS", serves=True,
            note_ar="لا يُنفَّذ. يُقدَّم مع صفحة HTML ليقرأها المتصفح."),
]

UNSUPPORTED = [
    {"name_en": "Swift", "name_ar": "سويفت", "reason_ar":
     "يحتاج سلسلة أدوات Apple (عدة جيجابايت) ولا يوجد إصدار يعمل على أندرويد في Termux."},
    {"name_en": "C# / .NET", "name_ar": "سي شارب", "reason_ar":
     "حزمة dotnet لأندرويد غير مدعومة رسمياً وتستهلك أكثر من جيجابايت."},
    {"name_en": "Kotlin (Android build)", "name_ar": "كوتلن", "reason_ar":
     "تشغيل Kotlin نفسه ممكن نظرياً، لكن بناء تطبيق أندرويد يحتاج Android SDK (عدة جيجابايت) وهذا خارج قدرة الهاتف."},
    {"name_en": "Rust", "name_ar": "رست", "reason_ar":
     "rustc موجود في مستودعات Debian لكنه يضيف مئات الميجابايت؛ لم يُدرج كخيار افتراضي."},
]

RENDER_NOTE_AR = "هذه الصفحة تُقدَّم على منفذ محلي فقط. عرضها يحتاج متصفحاً؛ NEXUS لا يرسم HTML بنفسه."


def find_by_extension(path: Path) -> Optional[Runtime]:
    suffix = Path(path).suffix.lower()
    for runtime in RUNTIMES:
        if suffix in runtime.extensions:
            return runtime
    return None


def get(key: str) -> Optional[Runtime]:
    for runtime in RUNTIMES:
        if runtime.key == key:
            return runtime
    return None


def _apt_size_mb(lab: LabRunner, package: str) -> Optional[float]:
    """Real installed size from the distro's package metadata, when it is there."""
    try:
        result = subprocess.run(["apt-cache", "--no-all-versions", "show", package],
                                capture_output=True, text=True, timeout=15)
        for line in result.stdout.splitlines():
            if line.lower().startswith("installed-size:"):
                return round(int(line.split(":", 1)[1].strip()) / 1024.0, 1)
    except Exception:
        pass
    if lab.proot_available():
        try:
            result = subprocess.run(
                ["proot-distro", "login", lab.distro, "--", "apt-cache", "show", package],
                capture_output=True, text=True, timeout=30)
            for line in result.stdout.splitlines():
                if line.lower().startswith("installed-size:"):
                    return round(int(line.split(":", 1)[1].strip()) / 1024.0, 1)
        except Exception:
            pass
    return None


def _in_distro(lab: LabRunner, executable: str) -> bool:
    if not lab.proot_available():
        return False
    try:
        result = subprocess.run(
            ["proot-distro", "login", lab.distro, "--", "which", executable],
            capture_output=True, text=True, timeout=30)
        return result.returncode == 0 and bool(result.stdout.strip())
    except Exception:
        return False


def detect(lab: LabRunner) -> List[Dict]:
    listing = []
    for runtime in RUNTIMES:
        if runtime.serves:
            listing.append(runtime.to_dict(installed=True, size_mb=0.0))
            continue
        host = shutil.which(runtime.executable) is not None
        installed = host or _in_distro(lab, runtime.executable)
        listing.append(runtime.to_dict(installed=installed,
                                       size_mb=_apt_size_mb(lab, runtime.package) if installed else None))
    return listing


def install_plan(lab: LabRunner, key: str) -> Dict:
    runtime = get(key)
    if runtime is None:
        return {"ok": False, "reason_ar": f"لا أعرف لغة بهذا الاسم: {key}"}
    if runtime.serves:
        return {"ok": False, "reason_ar": "HTML و CSS لا يحتاجان تثبيتاً."}
    if shutil.which(runtime.executable) or _in_distro(lab, runtime.executable):
        return {"ok": False, "already_installed": True,
                "reason_ar": f"{runtime.name_ar} مثبت بالفعل، لا حاجة لأي تثبيت."}
    size = _apt_size_mb(lab, runtime.package)
    return {
        "ok": True, "runtime": runtime.key, "package": runtime.package,
        "size_mb": size, "size_is_estimate": size is None,
        "estimate_mb": runtime.approx_mb,
        "command": f"apt-get install -y {runtime.package}",
        "note_ar": ("الحجم من بيانات الحزم الفعلية." if size is not None
                    else "الحجم تقديري لأن بيانات الحزم غير متاحة الآن."),
        "needs_confirmation": True,
    }


def install(lab: LabRunner, key: str, confirm: bool = False) -> Dict:
    plan = install_plan(lab, key)
    if not plan.get("ok"):
        return plan
    if not confirm:
        plan["reason_ar"] = "لن أثبت شيئاً بدون موافقتك. راجع الحزمة والحجم، ثم أعد الأمر مع --yes."
        return plan
    command = plan["command"]
    result = (subprocess.run(["proot-distro", "login", lab.distro, "--", "apt-get", "install", "-y",
                              plan["package"]], capture_output=True, text=True, timeout=900)
              if lab.proot_available() else
              subprocess.run(["pkg", "install", "-y", plan["package"]],
                             capture_output=True, text=True, timeout=900))
    plan.update({"exit_code": result.returncode, "stdout": result.stdout[-3000:],
                 "stderr": result.stderr[-3000:],
                 "installed_now": result.returncode == 0})
    return plan


class _QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *_args) -> None:  # keep the terminal readable
        pass


def serve(path: Path, port: int = 0) -> Dict:
    directory = Path(path).resolve().parent if Path(path).is_file() else Path(path).resolve()
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", port))
        chosen = probe.getsockname()[1]
    handler = functools.partial(_QuietHandler, directory=str(directory))
    server = http.server.ThreadingHTTPServer(("127.0.0.1", chosen), handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    name = Path(path).name if Path(path).is_file() else ""
    return {"ok": True, "url": f"http://127.0.0.1:{chosen}/{name}",
            "directory": str(directory), "note_ar": RENDER_NOTE_AR,
            "server": server}


def run_file(lab: LabRunner, file_path: Path, keep_server: bool = False) -> Dict:
    file_path = Path(file_path)
    if not file_path.exists():
        return {"ok": False, "reason_ar": f"الملف غير موجود: {file_path}"}
    runtime = find_by_extension(file_path)
    if runtime is None:
        return {"ok": False, "reason_ar": f"لا أعرف كيف أشغّل امتداد {file_path.suffix}.",
                "supported": sorted({ext for r in RUNTIMES for ext in r.extensions})}
    if runtime.serves:
        served = serve(file_path)
        if not keep_server:
            served.pop("server", None)
        served.update({"runtime": runtime.key, "executed": False})
        return served
    if not (shutil.which(runtime.executable) or _in_distro(lab, runtime.executable)):
        plan = install_plan(lab, runtime.key)
        return {"ok": False, "runtime": runtime.key, "executed": False,
                "reason_ar": f"{runtime.name_ar} غير مثبت. الحزمة {plan.get('package')} "
                             f"بحجم {plan.get('size_mb') or plan.get('estimate_mb')} ميجا تقريباً.",
                "install_plan": plan}

    run_dir = lab.project_dir("runs")
    source = run_dir / file_path.name
    try:
        source.write_bytes(file_path.read_bytes())
    except OSError as exc:
        return {"ok": False, "reason_ar": f"تعذر نسخ الملف إلى مساحة التشغيل: {exc}"}

    exe = shutil.which(runtime.executable) or runtime.executable
    name = source.name
    binary_name = source.with_suffix("").name + ".bin"
    if runtime.compile_template:
        compile_cmd = runtime.compile_template.format(cc=exe, file=name,
                                                      bin=binary_name, dir=".", **{"class": source.stem})
        compiled = lab.run(compile_cmd, cwd=run_dir)
        if not compiled.ok:
            failed = compiled.to_dict()
            failed.update({"ok": False, "stage": "compile", "runtime": runtime.key,
                           "executed": False, "language": runtime.language, "file": str(source)})
            return failed
        command = runtime.run_template.format(exe=exe, file=name, bin=binary_name,
                                              dir=".", **{"class": source.stem})
        allow_path = run_dir / binary_name
    else:
        command = runtime.run_template.format(exe=exe, file=name, bin=binary_name,
                                              dir=".", **{"class": source.stem})
        allow_path = None

    with track("running", source.name):
        result = lab.run(command, cwd=run_dir, allow_path=allow_path).to_dict()
    result.update({"ok": result["exit_code"] == 0 and result["allowed"], "runtime": runtime.key,
                   "language": runtime.language, "file": str(source), "executed": True,
                   "command_used": command})
    return result
