"""Composition: the model answers, the references ground it, a gate decides.

Order of work for one question:

1. Retrieve the entries that matter (authored curriculum first, then the stored
   tier, then the lexicon) and build a grounding context from them.
2. Ask the nucleus to compose an answer *from that context only*.
3. Score the composition against the retrieved reference text.
4. Return the composed answer only if it is not worse than the reference.
   Otherwise return the reference text itself with its citation.

Step 4 is the whole point. A small model that paraphrases worse than the entry
it was given is a downgrade, so the gate keeps the better text. The rule is
stated in the README, and the answer carries which path produced it so nothing
is hidden from the reader.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

STOPWORDS = set("""a an the and or of to in on for with is are was were be been being this that these those
it its as at by from not no you your we our they their he she his her them i me my
ما من في على عن الى إلى مع هو هي هل هذا هذه ذلك تلك التي الذي أن ان أو و ثم لكن قد كان كانت يكون
""".split())

REFUSAL_MARKERS = ("لا أعرف", "لا اعرف", "i don't know", "i do not know", "غير متأكد",
                   "لا توجد معلومات")


@dataclass
class Composition:
    text: str
    origin: str                      # "nucleus" | "reference"
    citations: List[Dict] = field(default_factory=list)
    gate: Dict = field(default_factory=dict)
    grounding: List[Dict] = field(default_factory=list)

    def to_dict(self) -> Dict:
        return {"text": self.text, "origin": self.origin, "citations": self.citations,
                "gate": self.gate, "grounding": self.grounding}


def _terms(text: str) -> List[str]:
    words = re.findall(r"[\w\u0600-\u06ff]+", (text or "").lower())
    return [w for w in words if len(w) > 2 and w not in STOPWORDS]


def _repetition_ratio(text: str, size: int = 4) -> float:
    words = (text or "").split()
    if len(words) < size * 2:
        return 0.0
    grams = [" ".join(words[i:i + size]) for i in range(len(words) - size + 1)]
    if not grams:
        return 0.0
    return 1.0 - (len(set(grams)) / len(grams))


def score_text(text: str, question: str, reference: str) -> Dict:
    """How usable is this text as an answer, compared with the reference?"""
    text = (text or "").strip()
    if not text:
        return {"score": 0.0, "coverage": 0.0, "overlap": 0.0, "length_ratio": 0.0,
                "repetition": 0.0, "reason": "empty"}
    if any(marker in text.lower() for marker in REFUSAL_MARKERS):
        return {"score": 0.0, "coverage": 0.0, "overlap": 0.0, "length_ratio": 0.0,
                "repetition": 0.0, "reason": "refusal"}

    q_terms = _terms(question)
    r_terms = _terms(reference)
    t_terms = set(_terms(text))
    coverage = (sum(1 for term in q_terms if term in t_terms) / len(q_terms)) if q_terms else 0.5
    key_reference = set(r_terms[:60])
    overlap = (len(key_reference & t_terms) / len(key_reference)) if key_reference else 0.5
    length_ratio = len(text) / max(1, len(reference))
    repetition = _repetition_ratio(text)

    length_score = 1.0 if 0.25 <= length_ratio <= 1.6 else (0.4 if length_ratio < 0.25 else 0.6)
    score = (0.34 * coverage + 0.36 * overlap + 0.20 * length_score
             + 0.10 * (1.0 - min(1.0, repetition)))
    reason = "ok"
    if repetition > 0.55:
        reason = "repetitive"
    elif length_ratio < 0.12:
        reason = "too short"
    elif coverage < 0.2:
        reason = "does not address the question"
    return {"score": round(score, 4), "coverage": round(coverage, 4),
            "overlap": round(overlap, 4), "length_ratio": round(length_ratio, 3),
            "repetition": round(repetition, 3), "reason": reason}


def build_grounding_prompt(question: str, entries: List[Dict], context_len: int = 512) -> str:
    """Prompt for the nucleus: answer only from the given entries."""
    blocks = []
    budget = max(200, context_len * 3)
    for entry in entries:
        title = entry.get("title") or entry.get("term_en") or ""
        body = (entry.get("body") or entry.get("content") or "").strip()
        if not body:
            continue
        block = f"[{title}]\n{body}"
        if sum(len(b) for b in blocks) + len(block) > budget:
            break
        blocks.append(block)
    joined = "\n\n".join(blocks)
    return (f"سؤال: {question}\n\n"
            f"المراجع:\n{joined}\n\n"
            "اكتب جواباً من المراجع فقط، بلا إضافة معلومات من خارجها:\n")


class Composer:
    """Composes an answer with the nucleus, and keeps the reference when better."""

    def __init__(self, model=None, tokenizer=None, *, min_score: float = 0.55,
                 max_new_tokens: int = 96):
        self.model = model
        self.tokenizer = tokenizer
        self.min_score = min_score
        self.max_new_tokens = max_new_tokens

    @property
    def available(self) -> bool:
        return self.model is not None and self.tokenizer is not None

    def compose(self, question: str, entries: List[Dict], reference: str,
                citations: List[Dict]) -> Composition:
        reference = (reference or "").strip()
        reference_score = score_text(reference, question, reference) if reference else {"score": 0.0}
        if not self.available:
            return Composition(text=reference, origin="reference", citations=citations,
                               gate={"decision": "reference", "why": "no nucleus loaded",
                                     "reference": reference_score},
                               grounding=entries)
        prompt = build_grounding_prompt(question, entries, self.model.cfg.context_len)
        try:
            import numpy as np
            ids = self.tokenizer.encode(prompt, add_bos=True)[-self.model.cfg.context_len:]
            out = self.model.generate(np.asarray([ids], dtype=np.int64),
                                      max_new_tokens=self.max_new_tokens,
                                      temperature=0.7, top_k=40)
            composed = self.tokenizer.decode(out[0].tolist()[len(ids):]).strip()
        except Exception as exc:  # generation must never break an answer
            return Composition(text=reference, origin="reference", citations=citations,
                               gate={"decision": "reference", "why": f"generation failed: {exc}",
                                     "reference": reference_score}, grounding=entries)

        composed_score = score_text(composed, question, reference)
        better = (composed_score["score"] >= self.min_score
                  and composed_score["score"] >= reference_score["score"])
        if better:
            return Composition(text=composed, origin="nucleus", citations=citations,
                               gate={"decision": "nucleus", "composed": composed_score,
                                     "reference": reference_score,
                                     "why": "composition scored at least as high as the reference"},
                               grounding=entries)
        return Composition(text=reference, origin="reference", citations=citations,
                           gate={"decision": "reference", "composed": composed_score,
                                 "reference": reference_score,
                                 "why": (f"composition scored {composed_score['score']} vs reference "
                                         f"{reference_score['score']} ({composed_score['reason']})")},
                           grounding=entries)
