"""Project Manager: turn a user request into an ordered list of small tasks."""
from __future__ import annotations

import re
from typing import Any, Dict, List

from .base import Agent, AgentContext, AgentResult

KIND_KEYWORDS = {
    "api": ("api", "backend", "rest", "fastapi", "server", "خادم", "واجهة خلفية", "خدمة"),
    "web": ("website", "web app", "html", "frontend", "صفحة", "موقع", "واجهة"),
    "cli": ("cli", "command line", "terminal", "أداة", "سطر الأوامر", "اوامر", "أوامر"),
    "library": ("library", "package", "module", "مكتبة", "حزمة", "وحدة"),
}
FEATURE_MARKERS = re.compile(r"^\s*(?:[-*•]|\d+[.)])\s+(.+)$", re.MULTILINE)


class ProjectManager(Agent):
    name = "pm"
    role = "project_manager"

    def classify(self, request: str) -> str:
        low = request.lower()
        scores = {kind: sum(1 for kw in kws if kw in low) for kind, kws in KIND_KEYWORDS.items()}
        best = max(scores, key=lambda k: scores[k])
        return best if scores[best] > 0 else "cli"

    def features(self, request: str) -> List[str]:
        found = [m.group(1).strip() for m in FEATURE_MARKERS.finditer(request)]
        if not found:
            parts = [p.strip() for p in re.split(r"[،.\n؛;]", request) if len(p.strip()) > 8]
            found = parts[:6]
        seen, out = set(), []
        for item in found:
            key = item.lower()
            if key not in seen:
                seen.add(key)
                out.append(item[:160])
        return out[:12]

    def run(self, task: Dict[str, Any], ctx: AgentContext) -> AgentResult:
        request = str(task.get("request") or task.get("spec") or "")
        kind = self.classify(request)
        features = self.features(request)
        project_name = str(task.get("name") or "project")
        plan = {
            "kind": kind,
            "name": project_name,
            "features": features,
            "tasks": [],
        }
        plan["tasks"].append({"role": "architect", "title": "تصميم المعمارية",
                              "spec": f"نوع المشروع: {kind}\nالميزات: {features}"})
        plan["tasks"].append({"role": "developer", "title": "إنشاء الهيكل والملفات الأساسية",
                              "spec": f"kind={kind}"})
        for i, feature in enumerate(features[:6], start=1):
            plan["tasks"].append({"role": "developer", "title": f"تنفيذ: {feature[:60]}",
                                  "spec": f"feature={feature}"})
        plan["tasks"].append({"role": "tester", "title": "كتابة وتشغيل الاختبارات", "spec": ""})
        plan["tasks"].append({"role": "reviewer", "title": "مراجعة الكود والجودة والأمان", "spec": ""})

        ctx.write("docs/plan.json", __import__("json").dumps(plan, ensure_ascii=False, indent=2))
        summary = f"خطة من {len(plan['tasks'])} مهمة لنوع '{kind}' مع {len(features)} ميزة"
        return AgentResult(ok=True, summary=summary, artifacts=["docs/plan.json"], data=plan)
