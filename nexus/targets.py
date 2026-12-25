"""Test targets: one real runtime and three honest profiles.

Linux is the only target that actually executes code: the proot Debian lab runs
the project's tests. Android, Windows and iPhone are *profiles*: a viewport, a
device pixel ratio, a user-agent string and a list of compatibility checks that
can be verified without running the app on that platform. They are never called
emulators, and the UI never says the app was run on them.

His phone, for the Android profile: Samsung SM-A075F, 720x1600 physical, DPR 2.0
so the CSS viewport is 360x800.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from typing import Dict, List


@dataclass
class Target:
    id: str
    label_ar: str
    label_en: str
    kind: str                      # "runtime" or "profile"
    viewport: Dict[str, int] = field(default_factory=dict)
    dpr: float = 1.0
    user_agent: str = ""
    checks: List[str] = field(default_factory=list)
    note_ar: str = ""
    note_en: str = ""

    def to_dict(self) -> Dict:
        return {"id": self.id, "label_ar": self.label_ar, "label_en": self.label_en,
                "kind": self.kind, "viewport": self.viewport, "dpr": self.dpr,
                "user_agent": self.user_agent, "checks": self.checks,
                "note_ar": self.note_ar, "note_en": self.note_en}


ANDROID_UA = ("Mozilla/5.0 (Linux; Android 17; SM-A075F) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Mobile Safari/537.36")
WINDOWS_UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
              "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36")
IPHONE_UA = ("Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
             "AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.0 Mobile/15E148 Safari/604.1")

TARGETS: List[Target] = [
    Target("linux", "لينكس (تشغيل فعلي)", "Linux (real runtime)", "runtime",
           checks=["compile", "pytest"],
           note_ar="التشغيل والاختبار الفعلي داخل proot Debian.",
           note_en="Real execution and tests inside proot Debian."),
    Target("android", "أندرويد SM-A075F (فحص توافق)", "Android SM-A075F (profile)", "profile",
           viewport={"width": 360, "height": 800}, dpr=2.0, user_agent=ANDROID_UA,
           checks=["viewport_meta", "touch_targets", "font_stack", "rtl", "no_fixed_overflow"],
           note_ar="فحص تخطيط وقياسات على مقاس شاشتك، لا تشغيل أندرويد.",
           note_en="Layout and metric checks at your screen size, not running Android."),
    Target("windows", "ويندوز (فحص توافق)", "Windows (profile)", "profile",
           viewport={"width": 1366, "height": 768}, dpr=1.0, user_agent=WINDOWS_UA,
           checks=["viewport_meta", "keyboard_focus", "hover_states", "no_fixed_overflow"],
           note_ar="فحص قواعد سطح المكتب على مقاس شاشة ويندوز الشائع، لا تشغيل ويندوز.",
           note_en="Desktop rules at a common Windows size, not running Windows."),
    Target("ios", "آيفون (فحص توافق)", "iPhone (profile)", "profile",
           viewport={"width": 390, "height": 844}, dpr=3.0, user_agent=IPHONE_UA,
           checks=["viewport_meta", "safe_area", "webkit_prefixes", "input_font_size"],
           note_ar="فحص قواعد سفاري آيفون، لا محاكي iOS.",
           note_en="Safari on iPhone rules, not an iOS simulator."),
]

TARGET_INDEX = {target.id: target for target in TARGETS}
ALL_TARGET_IDS = [target.id for target in TARGETS]


def get(target_id: str) -> Target:
    return TARGET_INDEX[target_id]


def resolve(requested: List[str] | None) -> List[Target]:
    """Targets to test: the requested ones, or all of them by default."""
    if not requested:
        return list(TARGETS)
    chosen = [TARGET_INDEX[item] for item in requested if item in TARGET_INDEX]
    return chosen or list(TARGETS)
