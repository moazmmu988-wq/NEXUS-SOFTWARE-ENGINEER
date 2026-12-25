"""Retrieval over the dictionaries: match meaning, not the literal string.

The question is normalised, stripped of filler, and its distinctive terms are
expanded with the Arabic/English pairs the corpus already contains plus a small
curated synonym map. Each entry is scored on its term, its short definition, its
long explanation and its example, with field weights and length normalisation.
The result carries the score and which terms matched, so a reader can see why an
entry came back instead of trusting a black box.
"""
from __future__ import annotations

import math
import re
from dataclasses import dataclass, field
from typing import Dict, Iterable, List, Optional, Sequence, Tuple

ARABIC_DIACRITICS = re.compile("[\u064b-\u0652\u0670\u0640]")
NON_WORD = re.compile(r"[^\w\u0600-\u06ff]+")
ARABIC_PUNCT = re.compile(r"[\u061f\u060c\u061b\u066a\u066b\u066c\u06d4\u0640]+")
ARABIC_PREFIXES = ("وال", "بال", "كال", "فال", "لل", "ال", "و", "ف", "ب", "ل", "ك")

FILLER = set("""a an the and or of to in on for with is are was were be been being this that these those
it its as at by from not no you your we our they their he she his her them i me my do does did
can could should would will shall may might must about into over under again then than so such
what how why when where which who whom whose please tell explain give show me some any
ما من في على عن الى إلى مع هو هي هل هذا هذه ذلك تلك التي الذي أن ان أو و ثم لكن قد كان كانت يكون
كيف لماذا متى اين أين ماذا مين ليه إزاي ازاي عايز عاوز اشرح لي عني ممكن لو كان فيه فيا يعني
""".split())

SYNONYMS = {
    "list": {"array", "قائمة", "قائمه", "لستة"},
    "قائمة": {"list", "array", "لستة"},
    "function": {"method", "def", "دالة", "داله", "تابع"},
    "دالة": {"function", "method", "داله"},
    "error": {"exception", "bug", "خطأ", "خطا", "عطل"},
    "خطأ": {"error", "exception", "bug", "خطا"},
    "database": {"sql", "sqlite", "db", "قاعدة", "قاعده", "قواعد"},
    "قاعدة": {"database", "sql", "قواعد"},
    "commit": {"git", "تسجيل", "كوميت"},
    "branch": {"git", "فرع", "برانش"},
    "فرع": {"branch", "git"},
    "loop": {"for", "while", "حلقة", "تكرار"},
    "حلقة": {"loop", "for", "while", "تكرار"},
    "test": {"pytest", "اختبار", "اختبارات", "تجربة"},
    "اختبار": {"test", "pytest", "اختبارات"},
    "token": {"رمز", "tokens", "ترميز"},
    "رمز": {"token", "ترميز"},
    "model": {"نموذج", "training", "تدريب"},
    "نموذج": {"model", "تدريب"},
    "security": {"أمان", "امان", "حماية", "أمن"},
    "أمان": {"security", "حماية", "امان"},
    "regex": {"regular expression", "تعبير نمطي", "نمط"},
    "network": {"شبكة", "networking", "dns", "ip"},
    "شبكة": {"network", "networking", "dns"},
}

FIELD_WEIGHTS = {"term": 5.0, "short": 2.5, "long": 1.2, "example": 0.6, "mistakes": 0.8}


def normalize(text: str) -> str:
    text = ARABIC_DIACRITICS.sub("", (text or "").lower())
    text = ARABIC_PUNCT.sub(" ", text)
    text = (text.replace("أ", "ا").replace("إ", "ا").replace("آ", "ا")
                .replace("ى", "ي").replace("ؤ", "و").replace("ئ", "ي")
                .replace("ة", "ه"))
    return NON_WORD.sub(" ", text)


def strip_prefix(word: str) -> str:
    """Arabic attaches articles and prepositions: لقائمة -> قائمه, والبحث -> بحث."""
    if len(word) > 4:
        for prefix in ARABIC_PREFIXES:
            if word.startswith(prefix) and len(word) - len(prefix) >= 3:
                return word[len(prefix):]
    return word


def stem(word: str) -> str:
    if len(word) > 5 and word.endswith("ing"):
        return word[:-3]
    if len(word) > 4 and word.endswith("ed"):
        return word[:-2]
    if len(word) > 4 and word.endswith("es"):
        return word[:-2]
    if len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
        return word[:-1]
    return word


def terms(text: str) -> List[str]:
    out: List[str] = []
    for word in normalize(text).split():
        if len(word) < 2 or word in FILLER:
            continue
        stripped = strip_prefix(word)
        if stripped in FILLER:
            continue
        out.append(stem(stripped))
    return out


@dataclass
class ScoredEntry:
    entry: Dict
    score: float
    matched: List[str] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {"id": self.entry.get("id"), "title": f"{self.entry.get('term_ar','')} / "
                f"{self.entry.get('term_en','')}", "dictionary": self.entry.get("dictionary"),
                "score": round(self.score, 3), "matched": self.matched[:8]}


class Retriever:
    """Inverted index over curriculum entries with bilingual expansion."""

    def __init__(self, entries: Sequence[Dict]):
        self.entries = list(entries)
        self.docs: List[Dict[str, List[str]]] = []
        self.pairs: Dict[str, set] = {}
        for entry in self.entries:
            ar = normalize(entry.get("term_ar", ""))
            en = normalize(entry.get("term_en", ""))
            for source, target in ((ar, en), (en, ar)):
                if source and target:
                    self.pairs.setdefault(source, set()).add(target)
                    for token in source.split():
                        if len(token) > 2:
                            self.pairs.setdefault(token, set()).add(target)
            self.docs.append({
                "term": terms(f"{entry.get('term_ar','')} {entry.get('term_en','')}"),
                "short": terms(f"{entry.get('definition_short','')} {entry.get('definition_short_en','')}"),
                "long": terms(f"{entry.get('explanation_long','')} {entry.get('explanation_long_en','')}"),
                "example": terms(entry.get("example", "")),
                "mistakes": terms(str(entry.get("common_mistakes", "")) + " " +
                                  str(entry.get("when_to_use", ""))),
            })
        self.df: Dict[str, int] = {}
        for doc in self.docs:
            for token in set(sum(doc.values(), [])):
                self.df[token] = self.df.get(token, 0) + 1
        self.total = max(1, len(self.docs))

    # -- expansion --------------------------------------------------------
    def expand(self, token: str) -> Dict[str, float]:
        out = {token: 1.0}
        for extra in SYNONYMS.get(token, set()):
            for part in normalize(extra).split():
                out.setdefault(stem(part), 0.7)
        for extra in self.pairs.get(token, set()):
            for part in normalize(extra).split():
                out.setdefault(stem(part), 0.6)
        return out

    # -- scoring ----------------------------------------------------------
    def _idf(self, token: str) -> float:
        df = self.df.get(token, 0)
        return math.log(1 + (self.total - df + 0.5) / (df + 0.5))

    def search(self, question: str, limit: int = 5,
               min_score: float = 0.0) -> List[ScoredEntry]:
        query_terms = []
        for token in terms(question):
            if token in self.df:
                query_terms.append(token)
                continue
            stripped = strip_prefix(token)
            query_terms.append(stripped if stripped in self.df else token)
        if not query_terms:
            return []
        phrase = " ".join(normalize(question).split())
        scored: List[ScoredEntry] = []
        for entry, doc in zip(self.entries, self.docs):
            total = 0.0
            matched: List[str] = []
            length_norm = 1.0 + math.log(1 + sum(len(v) for v in doc.values()) / 40.0)
            for token in query_terms:
                for variant, weight in self.expand(token).items():
                    hits = 0.0
                    for field_name, field_weight in FIELD_WEIGHTS.items():
                        count = doc[field_name].count(variant)
                        if count:
                            hits += field_weight * (1 + math.log(count))
                    if hits:
                        total += weight * self._idf(variant) * hits
                        matched.append(variant)
            if total <= 0:
                continue
            # a question is about an entry only if a fair share of its terms land
            matched_query = {t for t in query_terms
                             if any(t == variant or t in variant for variant in matched)}
            if len(matched_query) / len(query_terms) < 0.5:
                continue
            entry_term = " ".join(normalize(f"{entry.get('term_ar','')} {entry.get('term_en','')}").split())
            for token in query_terms:
                if token and token in entry_term:
                    total *= 1.35
                    break
            if phrase and phrase in entry_term:
                total *= 1.5
            term_tokens = set(doc["term"])
            query_set = set(query_terms)
            if term_tokens and term_tokens <= query_set:
                total *= 2.2   # the question names this entry exactly
            # a short term that matches exactly is a stronger signal than a long title
            term_tokens = max(1, len(doc["term"]))
            score = total * (1.0 + 1.0 / term_tokens) / length_norm
            if score > min_score:
                scored.append(ScoredEntry(entry=entry, score=score, matched=sorted(set(matched))))
        scored.sort(key=lambda item: item.score, reverse=True)
        return scored[:limit]

    def explain(self, question: str, limit: int = 5) -> Dict:
        results = self.search(question, limit=limit)
        return {"question": question, "query_terms": terms(question),
                "expanded": sorted({variant for token in terms(question)
                                    for variant in self.expand(token)}),
                "results": [item.to_dict() for item in results]}
