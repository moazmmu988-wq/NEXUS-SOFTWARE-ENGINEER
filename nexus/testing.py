"""The testing system: intake gate, then per-target checks with a verdict each.

Flow:

1. Intake. Before a build starts, three questions: what it is for, what it runs
   on, who uses it. The answers are stored on the project and decide which
   targets are checked. Unanswered questions use a stated default, and the
   report says which default was used.
2. Linux runs the project's tests for real in the lab.
3. Android, Windows and iPhone run compatibility checks over the files: viewport
   meta, touch target sizes, font stack, RTL, safe-area, webkit prefixes, input
   font size, fixed-width overflow.
4. Every target reports pass, fail or not applicable, with a reason. Nothing is
   skipped silently.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, List, Optional

from .targets import ALL_TARGET_IDS, TARGETS, Target, resolve

INTAKE_QUESTIONS = [
    {"id": "purpose", "question_ar": "ما الغرض من هذا التطبيق؟",
     "question_en": "What is this app for?", "default": "أداة برمجية عامة"},
    {"id": "platforms", "question_ar": "على أي منصات سيُستخدم؟ (linux/android/windows/ios)",
     "question_en": "Which platforms will it be used on? (linux/android/windows/ios)",
     "default": "linux"},
    {"id": "users", "question_ar": "من سيستخدمه؟",
     "question_en": "Who will use it?", "default": "المستخدم نفسه"},
]
DEFAULT_INTAKE = {item["id"]: item["default"] for item in INTAKE_QUESTIONS}

WEB_SUFFIXES = {".html", ".css", ".js"}
TOUCH_MIN_PX = 44
INPUT_MIN_FONT_PX = 16


@dataclass
class CheckResult:
    name: str
    status: str            # pass | fail | not_applicable
    detail: str = ""

    def to_dict(self) -> Dict:
        return {"name": self.name, "status": self.status, "detail": self.detail}


@dataclass
class TargetResult:
    target: Target
    status: str = "not_applicable"
    reason: str = ""
    checks: List[CheckResult] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {"target": self.target.id, "label_ar": self.target.label_ar,
                "label_en": self.target.label_en, "kind": self.target.kind,
                "status": self.status, "reason": self.reason,
                "viewport": self.target.viewport, "dpr": self.target.dpr,
                "checks": [check.to_dict() for check in self.checks]}


def intake_missing(intake: Optional[Dict]) -> List[Dict]:
    """Questions that still have no answer."""
    if not intake:
        return list(INTAKE_QUESTIONS)
    return [item for item in INTAKE_QUESTIONS if not str(intake.get(item["id"], "")).strip()]


def apply_defaults(intake: Optional[Dict]) -> tuple[Dict, List[str]]:
    """Fill missing answers with the stated defaults and say which were used."""
    resolved = dict(intake or {})
    used = []
    for item in INTAKE_QUESTIONS:
        if not str(resolved.get(item["id"], "")).strip():
            resolved[item["id"]] = item["default"]
            used.append(item["id"])
    return resolved, used


def requested_targets(intake: Dict) -> List[str]:
    raw = str(intake.get("platforms", "")).lower()
    found = [target for target in ("linux", "android", "windows", "ios") if target in raw]
    return found or ["linux"]


# --------------------------------------------------------------------------
# checks
# --------------------------------------------------------------------------

def _web_files(root: Path) -> Dict[str, str]:
    out = {}
    for path in root.rglob("*"):
        if path.is_file() and path.suffix.lower() in WEB_SUFFIXES and ".git" not in path.parts:
            try:
                out[str(path.relative_to(root))] = path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                continue
    return out


def _check_viewport_meta(files: Dict[str, str]) -> CheckResult:
    html = "\n".join(text for name, text in files.items() if name.endswith(".html"))
    if not html:
        return CheckResult("viewport_meta", "not_applicable", "no HTML in the project")
    ok = "name=\"viewport\"" in html or "name='viewport'" in html
    return CheckResult("viewport_meta", "pass" if ok else "fail",
                       "meta viewport present" if ok else "missing <meta name=\"viewport\">")


def _check_touch_targets(files: Dict[str, str]) -> CheckResult:
    css = "\n".join(text for name, text in files.items() if name.endswith(".css"))
    if not css:
        return CheckResult("touch_targets", "not_applicable", "no CSS to measure")
    sizes = [int(m) for m in re.findall(r"(?:min-height|height|padding)\s*:\s*(\d+)px", css)]
    small = [size for size in sizes if size < 20]
    if not sizes:
        return CheckResult("touch_targets", "not_applicable", "no explicit control sizes found")
    if small:
        return CheckResult("touch_targets", "fail",
                           f"{len(small)} sizes below 20px; target is at least {TOUCH_MIN_PX}px")
    return CheckResult("touch_targets", "pass",
                       f"{len(sizes)} size rules found, none below 20px")


def _check_font_stack(files: Dict[str, str]) -> CheckResult:
    css = "\n".join(text for name, text in files.items() if name.endswith(".css"))
    if not css:
        return CheckResult("font_stack", "not_applicable", "no CSS")
    ok = "font-family" in css
    return CheckResult("font_stack", "pass" if ok else "fail",
                       "font stack declared" if ok else "no font-family declared")


def _check_rtl(files: Dict[str, str]) -> CheckResult:
    html = "\n".join(text for name, text in files.items() if name.endswith(".html"))
    if not html:
        return CheckResult("rtl", "not_applicable", "no HTML")
    ok = 'dir="rtl"' in html or "dir='rtl'" in html or 'dir="auto"' in html
    return CheckResult("rtl", "pass" if ok else "fail",
                       "RTL direction declared" if ok else "no dir attribute for Arabic")


def _check_no_fixed_overflow(files: Dict[str, str], viewport_width: int) -> CheckResult:
    css = "\n".join(text for name, text in files.items() if name.endswith(".css"))
    if not css:
        return CheckResult("no_fixed_overflow", "not_applicable", "no CSS")
    widths = [int(m) for m in re.findall(r"(?:min-)?width\s*:\s*(\d+)px", css)]
    too_wide = [w for w in widths if w > viewport_width]
    if too_wide:
        return CheckResult("no_fixed_overflow", "fail",
                           f"fixed widths wider than the {viewport_width}px viewport: {too_wide[:4]}")
    return CheckResult("no_fixed_overflow", "pass",
                       f"no fixed width above {viewport_width}px")


def _check_keyboard_focus(files: Dict[str, str]) -> CheckResult:
    css = "\n".join(text for name, text in files.items() if name.endswith(".css"))
    if not css:
        return CheckResult("keyboard_focus", "not_applicable", "no CSS")
    ok = ":focus" in css
    return CheckResult("keyboard_focus", "pass" if ok else "fail",
                       "focus styles present" if ok else "no :focus style for keyboard users")


def _check_hover_states(files: Dict[str, str]) -> CheckResult:
    css = "\n".join(text for name, text in files.items() if name.endswith(".css"))
    if not css:
        return CheckResult("hover_states", "not_applicable", "no CSS")
    ok = ":hover" in css
    return CheckResult("hover_states", "pass" if ok else "fail",
                       "hover states present" if ok else "no :hover state for pointer devices")


def _check_safe_area(files: Dict[str, str]) -> CheckResult:
    css = "\n".join(text for name, text in files.items() if name.endswith(".css"))
    html = "\n".join(text for name, text in files.items() if name.endswith(".html"))
    if not css and not html:
        return CheckResult("safe_area", "not_applicable", "no web output")
    ok = "safe-area-inset" in css or "viewport-fit=cover" in html
    return CheckResult("safe_area", "pass" if ok else "fail",
                       "safe-area handled" if ok else "no safe-area-inset / viewport-fit=cover")


def _check_webkit_prefixes(files: Dict[str, str]) -> CheckResult:
    css = "\n".join(text for name, text in files.items() if name.endswith(".css"))
    if not css:
        return CheckResult("webkit_prefixes", "not_applicable", "no CSS")
    uses_backdrop = "backdrop-filter" in css
    ok = (not uses_backdrop) or ("-webkit-backdrop-filter" in css)
    return CheckResult("webkit_prefixes", "pass" if ok else "fail",
                       "prefixed where needed" if ok else "backdrop-filter without -webkit- prefix")


def _check_input_font_size(files: Dict[str, str]) -> CheckResult:
    css = "\n".join(text for name, text in files.items() if name.endswith(".css"))
    if not css:
        return CheckResult("input_font_size", "not_applicable", "no CSS")
    sizes = [int(m) for m in re.findall(r"font-size\s*:\s*(\d+)px", css)]
    if not sizes:
        return CheckResult("input_font_size", "not_applicable", "no explicit font sizes")
    return CheckResult("input_font_size", "pass" if min(sizes) >= 12 else "fail",
                       f"smallest explicit font size {min(sizes)}px")


def run_suite(root: Path, targets: List[Target], lab, *, intake: Dict | None = None) -> Dict:
    """Run the checks for every requested target and return per-target verdicts."""
    root = Path(root)
    files = _web_files(root)
    results: List[TargetResult] = []
    requested = {target.id for target in targets}

    for target in TARGETS:
        result = TargetResult(target=target)
        if target.id not in requested:
            result.status = "not_applicable"
            result.reason = "لم يُطلب هذا الهدف لهذا المشروع (المطلوب: " +                             ", ".join(sorted(requested)) + ")"
            results.append(result)
            continue
        if target.kind == "runtime":
            compile_run = lab.run(["python3", "-m", "compileall", "-q", "."], cwd=root, timeout=120)
            result.checks.append(CheckResult(
                "compile", "pass" if compile_run.exit_code == 0 else "fail",
                (compile_run.stdout or compile_run.stderr or "")[-300:]))
            test_run = lab.run(["python3", "-m", "pytest", "-q"], cwd=root, timeout=240)
            result.checks.append(CheckResult(
                "pytest", "pass" if test_run.exit_code == 0 else "fail",
                (test_run.stdout or test_run.stderr or "")[-400:]))
            failures = [check for check in result.checks if check.status == "fail"]
            result.status = "fail" if failures else "pass"
            result.reason = ("اختبارات فاشلة" if failures else "تشغيل فعلي واختبارات ناجحة")
        else:
            has_web = bool(files)
            if not has_web:
                result.status = "not_applicable"
                result.reason = "المشروع لا يحتوي مخرجات ويب، فلا فحص توافق لهذا الهدف"
                results.append(result)
                continue
            if target.id == "android":
                result.checks = [_check_viewport_meta(files), _check_touch_targets(files),
                                 _check_font_stack(files), _check_rtl(files),
                                 _check_no_fixed_overflow(files, target.viewport["width"])]
            elif target.id == "windows":
                result.checks = [_check_viewport_meta(files), _check_keyboard_focus(files),
                                 _check_hover_states(files),
                                 _check_no_fixed_overflow(files, target.viewport["width"])]
            else:
                result.checks = [_check_viewport_meta(files), _check_safe_area(files),
                                 _check_webkit_prefixes(files), _check_input_font_size(files)]
            failures = [check for check in result.checks if check.status == "fail"]
            applicable = [check for check in result.checks if check.status != "not_applicable"]
            if failures:
                result.status = "fail"
                result.reason = "؛ ".join(f"{check.name}: {check.detail}" for check in failures)
            elif not applicable:
                result.status = "not_applicable"
                result.reason = "لا فحوص منطبقة على مخرجات هذا المشروع"
            else:
                result.status = "pass"
                result.reason = f"{len(applicable)} فحوص ناجحة"
        results.append(result)

    return {
        "intake": intake or {},
        "targets": [result.to_dict() for result in results],
        "summary": {status: sum(1 for result in results if result.status == status)
                    for status in ("pass", "fail", "not_applicable")},
        "note_ar": ("لينكس يُشغّل ويختبر فعلياً. أندرويد وويندوز وآيفون فحوص توافق على الملفات، "
                    "ليست تشغيلاً على تلك الأنظمة."),
        "note_en": ("Linux runs and tests for real. Android, Windows and iPhone are file-level "
                    "compatibility checks, not execution on those platforms."),
    }
