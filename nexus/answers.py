"""The answer path: retrieve from the authored corpus first, cite it, or say "I don't know".

Order of work for one question:

1. Summary intents ("ماذا تعلمت؟" / "ماذا تعرف؟") are answered from the store,
   each from its own tier: what was read, versus what is actually known.
2. A term lookup goes to the authored curriculum dictionary, which carries a
   short definition, a long explanation, a plain-language explanation, an
   example and Q&A. The answer names the entry it used.
3. Otherwise full-text search over the stored tier: lessons, concepts, verified
   examples, and knowledge the user validated.
4. Lexicon entries (WordNet, Wiktionary, the seed) are used only as a last
   resort and always labelled as a language definition, never as a programming
   explanation.
5. Nothing matches: NEXUS says it does not know and says how to add material.
   It does not generate an answer from the nucleus and present it as knowledge.
"""
from __future__ import annotations

import re
import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Any, Dict, List, Optional

from . import config, db
from .compose import Composer
from .curriculum import Curriculum
from .logging_setup import get_logger
from .retrieval import Retriever
from .research.engine import query_terms

SUMMARY_KNOW = ("ماذا تعرف", "ما الذي تعرفه", "what do you know", "ماذا تعرف فعلا",
                "ما معرفتك", "what do you actually know")
SUMMARY_LEARN = ("ماذا تعلمت", "من أين تعلمت", "من اي مصدر", "من أي مصدر",
                 "what did you learn", "where did you learn", "ما مصادرك")
log = get_logger("answers")

GREETINGS = {
    "اهلا": "أهلاً بيك. اسألني أي حاجة في البرمجة وأنا أجاوبك من اللي أعرفه، "
            "ولو ما عرفتهاش أبحث وأجيب لك المصدر.",
    "أهلا": "أهلاً بيك. اسألني أي حاجة في البرمجة وأنا أجاوبك من اللي أعرفه، "
            "ولو ما عرفتهاش أبحث وأجيب لك المصدر.",
    "السلام عليكم": "وعليكم السلام. أنا جاهز، اسألني.",
    "سلام": "سلام. اسألني أي حاجة.",
    "ازيك": "أنا تمام، شغال. تحب نتكلم في إيه؟",
    "إزيك": "أنا تمام، شغال. تحب نتكلم في إيه؟",
    "عامل ايه": "تمام والحمد لله. اسألني أي حاجة في البرمجة.",
    "صباح الخير": "صباح النور. جاهز لأي سؤال.",
    "مساء الخير": "مساء النور. جاهز لأي سؤال.",
    "شكرا": "العفو. لو في حاجة تانية أنا هنا.",
    "شكراً": "العفو. لو في حاجة تانية أنا هنا.",
    "تمام": "تمام. أي سؤال تاني؟",
    "هههه": "هههه. اسألني أي حاجة برمجية.",
    "ههههه": "هههه. جاهز لأي سؤال.",
    "هه": "هه. اسألني.",
    "ههه": "هههه. تحب نتكلم في إيه؟",
    "😂": "😂 اسألني أي حاجة برمجية.",
    "😅": "😅 جاهز لأي سؤال.",
    "lol": "lol. Ask me anything about programming.",
    "hello": "Hello. Ask me anything about programming; if I do not know it I will search and show you the source.",
    "hi": "Hi. Ask me anything about programming.",
    "hey": "Hey. What do you want to look at?",
    "thanks": "You are welcome.",
    "thank you": "You are welcome.",
    "good morning": "Good morning. Ready when you are.",
}
THANKS_WORDS = ("شكرا", "شكراً", "thanks", "thank you")
GREETING_PREFIXES = ("اهلا", "أهلا", "هاي", "هلا", "hello", "hi ", "hey", "السلام عليكم",
                     "صباح الخير", "مساء الخير", "ازيك", "إزيك", "عامل ايه", "اخبارك")


SELF_TOPICS = {
    "انت مين": "أنا NEXUS، مساعد برمجة شغال على تليفونك. بعرف أشرح، وأشغّل كود، وأبحث لما ما أعرفش.",
    "مين انت": "أنا NEXUS، مساعد برمجة محلي على تليفونك.",
    "اسمك ايه": "اسمي NEXUS.",
    "اسمك إيه": "اسمي NEXUS.",
    "انت كويس": "تمام، شغال. تحب نبدأ في إيه؟",
    "انت كويس؟": "تمام، شغال. تحب نبدأ في إيه؟",
    "اخبارك": "تمام والحمد لله. أي سؤال برمجي؟",
    "بتعمل ايه": ("بشرح مفاهيم البرمجة، بأشغّل كود في المختبر وأرجّع الناتج الحقيقي، "
                  "وبأبحث في مصادر مفتوحة لما ما أعرفش وأحفظ اللي ألاقيه."),
    "بتعرف تعمل ايه": ("بشرح مفاهيم البرمجة، بأشغّل كود (بايثون، JS، C، C++، Go، شل)، "
                       "وبأبحث في ويكيبيديا وStack Overflow وMDN لما ما أعرفش."),
    "بنتعرف تعمل ايه": ("أهلاً. بعرف أشرح مفاهيم البرمجة، وأشغّل كود وأرجّع الناتج، "
                        "وأبحث في مصادر مفتوحة لما ما أعرفش."),
    "تقدر تعمل ايه": ("بشرح، وبشغّل كود، وببحث وأحفظ اللي ألاقيه عشان أفتكره بعدين."),
    "تقدر تتعلم ايه": ("بتعلم من القواميس اللي عندي، ومن اللي بتسألني عنه، ومن مصادر مفتوحة "
                       "زي Hugging Face وويكيبيديا وStack Overflow."),
    "ايه اللي تقدر تتعلمه": ("بتعلم مفاهيم البرمجة وأكواد ولغات، وبحفظ اللي ببحث عنه. "
                             "مش بتعلم حاجات زي الطقس أو الأخبار."),
    "بتتعلم ازاي": ("من القواميس المكتوبة عندي، ومن بحثي في مصادر مفتوحة، وكل حاجة ببحثها "
                    "بتتخزن وأتدرب عليها."),
    "مين عملك": "اتبنيت لمستخدم واحد: صاحبي اللي على تليفونه أنا شغال.",
}

SMALL_TALK = {"تمام": "تمام. أي سؤال؟", "ماشي": "ماشي. اسأل براحتك.",
              "اوك": "أوك. جاهز.", "أوك": "أوك. جاهز.", "حلو": "الحلو إنك بتسأل.",
              "جميل": "جميل. تحب نكمل في إيه؟", "طيب": "طيب. اسأل."}

FILLERS = ("طب", "طيب", "بقي", "بقى", "يعني", "بس", "يا", "هو", "انت", "إنت")

OFF_TOPIC = {
    "weather": ("الطقس", "الجو", "مطرة", "مطر", "حرارة", "درجة الحرارة", "weather"),
    "news": ("الاخبار", "الأخبار", "news", "مباراة", "الدوري", "نتيجة الماتش"),
    "money": ("سعر الدولار", "سعر الذهب", "البورصة", "price", "أسعار"),
    "health": ("دوا", "علاج", "مرض", "دكتور", "doctor", "medicine"),
    "food": ("اكل ايه", "مطعم", "أكلة"),
}


def _strip_fillers(text: str) -> str:
    words = text.split()
    while words and words[0] in FILLERS:
        words.pop(0)
    return " ".join(words).strip(" .!؟?،,")


def off_topic(question: str) -> Optional[str]:
    text = _norm(question)
    for topic, needles in OFF_TOPIC.items():
        if any(needle in text for needle in needles):
            return topic
    return None


def conversational_reply(question: str) -> Optional[str]:
    """Ordinary talk is answered as talk, never sent to search."""
    raw = question.strip()
    if raw and not any(char.isalnum() for char in raw):
        # emoji or punctuation only: nothing to look up
        return "😂 اسألني أي حاجة برمجية وأنا أجاوبك."
    text = _norm(question).strip(" .!؟?،,")
    if not text:
        return "مش فاهم قصدك. اكتب سؤالك في البرمجة وأنا أجاوبك."
    if text in GREETINGS:
        return GREETINGS[text]
    if text in SMALL_TALK:
        return SMALL_TALK[text]
    stripped = _strip_fillers(text)
    if stripped in GREETINGS:
        return GREETINGS[stripped]
    if stripped in SMALL_TALK:
        return SMALL_TALK[stripped]
    for topic, reply in SELF_TOPICS.items():
        key = _norm(topic)
        if key and (key in text or key in stripped):
            return reply
    words = text.split()
    if len(words) <= 4:
        for greeting in GREETING_PREFIXES:
            if text.startswith(greeting):
                return GREETINGS.get(greeting.strip(), GREETINGS["اهلا"])
        if any(word in text for word in THANKS_WORDS):
            return GREETINGS["شكرا"]
    # laughter and reactions: nothing to search for
    if re.fullmatch(r"(ه{2,}|هه+|😂+|😅+|lol|lmao|haha)+", text.replace(" ", "")):
        return "هههه. اسألني أي حاجة برمجية."
    if len(words) == 1 and len(text) <= 4 and not any(char.isdigit() for char in text):
        return "مش فاهم قصدك. اكتب سؤالك في البرمجة وأنا أجاوبك."
    # short questions about itself, even phrased loosely
    if len(words) <= 6 and any(marker in text for marker in
                               ("انت", "إنت", "بتعرف", "تقدر", "بتعمل", "اسمك", "بتتعلم")):
        return SELF_TOPICS["بتعرف تعمل ايه"]
    return None


IMAGE_EXT = (".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".heic", ".heif", ".tif", ".tiff")
IMAGE_REPLY = ("وصلتني صورة، بس لسه مش بقدر أقرا الصور. أنا بقرا نصوص وكود. "
               "لو فيها كود، الصقه هنا كنص وأنا أشرحه أو أشغّله.")


def _image_only(question: str) -> bool:
    """True when the message is only an attached image file name."""
    words = [w for w in question.replace("،", " ").split() if w]
    if not words:
        return False
    return all(w.lower().strip("()[]<>").endswith(IMAGE_EXT) for w in words)


PROGRAMMING_KINDS = ("lesson", "dictionary", "concept", "verified-example", "user-file", "doc",
                     "ingested", "research-answer", "api-answer")

ARABIC_STOP = {"ما", "هو", "هي", "في", "من", "على", "عن", "الى", "إلى", "كيف", "لماذا",
               "ماذا", "هل", "مع", "أن", "ان", "و", "the", "what", "is", "how", "why",
               "a", "an", "of", "to", "in", "do", "does", "you", "your"}


def _norm(text: str) -> str:
    text = text.lower().strip()
    text = re.sub(r"[^\w\u0600-\u06ff\s-]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


@dataclass
class Hit:
    kind: str
    title: str
    body: str
    source: str
    license: str
    url: str
    file: str
    tier: str
    item_id: Optional[int] = None
    score: float = 0.0

    def citation(self, n: int) -> Dict:
        return {"n": n, "title": self.title, "source": self.source,
                "license": self.license, "url": self.url, "file": self.file,
                "tier": self.tier, "kind": self.kind, "item_id": self.item_id}


class CorpusIndex:
    """In-memory index over the authored curriculum (rebuilt when the file changes)."""

    def __init__(self, root=None):
        self.curriculum = Curriculum(root)
        self._entries: List[Dict] = []
        self._stamp = 0.0
        self._retriever: Optional[Retriever] = None
        self.refresh()

    def refresh(self) -> None:
        path = self.curriculum.root / "dictionary.jsonl"
        try:
            stamp = path.stat().st_mtime
        except OSError:
            stamp = 0.0
        if stamp == self._stamp and self._entries:
            return
        self._entries = self.curriculum.entries()
        self._retriever = Retriever(self._entries)
        self._stamp = stamp

    def search(self, question: str, limit: int = 3):
        """Ranked retrieval with scores and matched terms."""
        self.refresh()
        if self._retriever is None:
            return []
        return self._retriever.search(question, limit=limit)

    def lookup(self, question: str) -> Optional[Dict]:
        ranked = self.search(question, limit=1)
        if ranked and ranked[0].score >= 6.0:
            return ranked[0].entry
        self.refresh()
        q = _norm(question)
        if not q:
            return None
        words = [w for w in q.split() if w not in ARABIC_STOP]
        tokens = set(re.findall(r"[\w\u0600-\u06ff]+", q))
        best: Optional[Dict] = None
        best_score = 0
        for entry in self._entries:
            names = {_norm(entry.get("term_en", "")), _norm(entry.get("term_ar", ""))}
            names = {name for name in names if name}
            score = 0
            if q in names:
                score = 100
            else:
                # whole words only: "validation" must not match inside "invalidation"
                for name in names:
                    if name in tokens or (len(name.split()) > 1 and name in q):
                        score = max(score, 60 + len(name))
                joined = " ".join(words)
                if joined and any(name in joined.split() for name in names if len(name.split()) == 1):
                    score = max(score, 40)
            if score > best_score:
                best, best_score = entry, score
        return best if best_score >= 40 else None


class Answerer:
    def __init__(self, conn: sqlite3.Connection, index: Optional[CorpusIndex] = None,
                 composer: Optional[Composer] = None, api: Optional[Any] = None):
        self.conn = conn
        self.index = index or CorpusIndex()
        self.composer = composer or Composer()
        self.api = api

    # -- public -----------------------------------------------------------
    def answer(self, question: str, limit: int = 4, lang: str = "ar") -> Dict:
        question = (question or "").strip()
        lang = "en" if str(lang).lower().startswith("en") else "ar"
        if not question:
            return self._reply("اكتب سؤالاً أولاً.", [], False, "none")
        if self.api is None:
            from .model_api import ModelAPI
            self.api = ModelAPI()

        if _image_only(question):
            return self._reply(IMAGE_REPLY, [], False, "image")

        chat = conversational_reply(question)
        if chat is not None:
            return self._reply(chat, [], True, "conversation")

        topic = off_topic(question)
        if topic is not None:
            return self._off_topic(topic)

        low = _norm(question)
        if any(_norm(intent) in low for intent in SUMMARY_LEARN):
            return self._learned_summary()
        if any(_norm(intent) in low for intent in SUMMARY_KNOW):
            return self._known_summary()

        entry = self.index.lookup(question)
        if entry is not None:
            return self._from_entry(entry, lang, question)

        hits = self._search(question, limit=limit)
        if hits:
            return self._from_hits(question, hits)

        if not any(len(token) >= 3 and any(c.isalpha() for c in token)
                   for token in question.split()):
            return self._reply("مش فاهم قصدك. اكتب سؤالك بالتفصيل وأنا أجاوبك.",
                               [], False, "unknown")

        # Nothing local passed the bar: ask the model API, and keep its answer so
        # the next time this question is answered from memory.
        api_reply = self._ask_api(question, lang)
        if api_reply is not None:
            return api_reply

        # Nothing known locally: research the open sources, answer from what they
        # actually say, and keep it so the next time is answered from memory.
        researched = self._research(question, lang)
        if researched is not None:
            return researched
        reply = self._unknown(question)
        client = getattr(self, "api", None)
        if client is not None and not client.available():
            reply["answer"] += ("\n\n(مفيش مفتاح API مضبوط، فمقدرتش أسأل موديل خارجي: "
                                "حط المفتاح في config/nexus.json أو في NEXUS_API_KEY.)")
        return reply

    def _ask_api(self, question: str, lang: str = "ar") -> Optional[Dict]:
        client = getattr(self, "api", None)
        if client is None or not client.available():
            return None
        answer = client.ask(question, lang=lang)
        if not answer:
            return None
        self._store_api_answer(question, answer, client.name)
        return self._reply(answer, [{"n": 1, "title": "رد من الـ API",
                                     "source": client.name, "tier": "learned",
                                     "kind": "api-answer", "license": "",
                                     "url": ""}], True, "api")

    def _store_api_answer(self, question: str, answer: str, source: str) -> None:
        """Keep an API answer as a learned row so it answers locally next time."""
        import hashlib
        try:
            db.add_knowledge(
                self.conn, title=question.strip()[:120], content=answer,
                sha256=hashlib.sha256(answer.encode("utf-8")).hexdigest(),
                kind="api-answer", source_name=source, tier="learned",
                summary="رد من الـ API اتعلمته من سؤال سابق",
                fetched_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        except Exception as exc:  # storing must never break the answer
            log.warning("could not store api answer: %s", exc)

    def _research(self, question: str, lang: str) -> Optional[Dict]:
        if not bool(config.get("research", "web_fallback", True)):
            return None
        from .research.websearch import research as run_research

        try:
            found = run_research(self.conn, question, lang=lang)
        except Exception as exc:  # the research layer must never break answering
            log.warning("research failed: %s", exc)
            return None
        if not found.get("found"):
            return None
        note = (f"\n\n— المصدر: بحث في {found.get('winner') or 'مصادر مفتوحة'}، "
                f"وحُفظت المادة في قاعدة المعرفة ليتدرب عليها النموذج.")
        reply = self._reply(found["answer"] + note, found["sources"], True, "research-web")
        reply["research"] = {"winner": found.get("winner"), "tried": found.get("tried"),
                             "training_rows_added": found.get("training_rows_added", 0),
                             "stored": found.get("stored", [])}
        return reply

    # -- summaries --------------------------------------------------------
    def _learned_summary(self) -> Dict:
        stats = db.knowledge_stats(self.conn)
        rows = self.conn.execute(
            """SELECT * FROM knowledge_items WHERE tier='learned'
               ORDER BY id DESC LIMIT 8""").fetchall()
        lines = [f"قرأت وحفظت {stats['tiers'].get('learned', 0)} مادة خام، "
                 f"واستنتجت {stats['tiers'].get('understood', 0)} مفهوماً، "
                 f"و{stats['tiers'].get('stored', 0)} عنصراً صار معرفة مخزّنة معتمدة."]
        sources = []
        for n, row in enumerate(rows, start=1):
            lines.append(f"{n}. {row['title']} — من {row['source_name'] or 'مصدر غير معروف'} "
                         f"({row['license'] or 'بلا ترخيص'})")
            sources.append({"n": n, "title": row["title"], "source": row["source_name"],
                            "license": row["license"], "url": row["url"],
                            "file": row["file_path"], "tier": row["tier"],
                            "kind": row["kind"], "item_id": row["id"]})
        if not rows:
            lines.append("لم أقرأ شيئاً بعد. شغّل بحثاً أو ضع ملفاً في مجلد inbox.")
        return self._reply("\n".join(lines), sources, bool(rows), "learned-summary")

    def _known_summary(self) -> Dict:
        stats = db.knowledge_stats(self.conn)
        rows = self.conn.execute(
            """SELECT * FROM knowledge_items WHERE tier='stored'
               AND kind IN ('lesson','dictionary','concept','verified-example','user-file','doc')
               ORDER BY id DESC LIMIT 8""").fetchall()
        lines = [f"أعرف {stats['tiers'].get('stored', 0)} عنصراً مخزّناً: "
                 f"{stats['tiers'].get('stored', 0) - stats['tiers'].get('learned', 0)} منها معرفة معتمدة، "
                 f"و{stats['rejected_validations']} عنصراً رُفض في التحقق."]
        sources = []
        for n, row in enumerate(rows, start=1):
            lines.append(f"{n}. {row['title']} [{row['kind']}]")
            sources.append({"n": n, "title": row["title"], "source": row["source_name"],
                            "license": row["license"], "url": row["url"],
                            "file": row["file_path"], "tier": row["tier"],
                            "kind": row["kind"], "item_id": row["id"]})
        lexicon = self.conn.execute(
            "SELECT COUNT(*) c FROM knowledge_items WHERE kind='lexicon' AND tier='stored'").fetchone()["c"]
        if lexicon:
            lines.append(f"بالإضافة إلى {lexicon} مدخلاً معجمياً (كلمات ومعانيها) من قواميس مفتوحة.")
        if not rows:
            lines.append("لا أعرف شيئاً بعد من المنهج. ثبّت المنهج: python -m nexus.cli curriculum install")
        return self._reply("\n".join(lines), sources, bool(rows), "stored-summary")

    # -- corpus entry -----------------------------------------------------
    def _from_entry(self, entry: Dict, lang: str = "ar", question: str = "") -> Dict:
        if lang == "en":
            parts = [f"**{entry.get('term_en','')} / {entry.get('term_ar','')}**",
                     f"Short definition: {entry.get('definition_short_en','')}",
                     f"Explanation: {entry.get('explanation_long_en','')}",
                     f"In plain words: {entry.get('explanation_simple_en','')}"]
            if entry.get("example"):
                parts.append("Example:\n" + entry["example"])
        else:
            parts = [f"**{entry.get('term_ar','')} / {entry.get('term_en','')}**",
                     f"تعريف قصير: {entry.get('definition_short','')}",
                     f"شرح: {entry.get('explanation_long','')}",
                     f"ببساطة: {entry.get('explanation_simple','')}"]
            if entry.get("example"):
                parts.append("مثال:\n" + entry["example"])
        qa = entry.get("questions") or []
        if qa:
            parts.append("أسئلة شائعة:" if lang == "ar" else "Common questions (Arabic):")
            parts.extend(f"- {item['q']}\n  {item['a']}" for item in qa[:3])
        if entry.get("exercise"):
            parts.append(("تمرين: " if lang == "ar" else "Exercise: ") + entry["exercise"])
        source = {"n": 1, "title": f"{entry.get('term_en')} / {entry.get('term_ar')} — NEXUS curriculum",
                  "source": entry.get("source", "NEXUS curriculum"),
                  "license": entry.get("license", "CC0-1.0"),
                  "url": f"curriculum://dictionary/{entry.get('id','')}",
                  "file": "curriculum/dictionary.jsonl", "tier": "stored",
                  "kind": "corpus-entry", "item_id": None}
        reference = "\n\n".join(parts)
        composition = self.composer.compose(
            question, [{"title": f"{entry.get('term_en','')} / {entry.get('term_ar','')}",
                        "body": entry.get("explanation_long", "") + "\n" + entry.get("explanation_simple", "")}],
            reference, [source])
        reply = self._reply(composition.text, [source], True, "corpus-entry")
        ranked = self.index.search(question, limit=3)
        reply["retrieval"] = [item.to_dict() for item in ranked]
        reply["composed_by"] = composition.origin
        reply["gate"] = composition.gate
        reply["grounding"] = composition.grounding
        if composition.origin == "reference":
            reply["note"] = ("النواة لم تُنتج صياغة أفضل من المرجع، فالمعروض نص المرجع نفسه"
                             if lang == "ar" else
                             "The nucleus did not beat the reference, so the reference text is shown")
        return reply

    # -- store search -----------------------------------------------------
    def _search(self, question: str, limit: int = 4) -> List[Hit]:
        # Both tiers are searched: `stored` is what was validated, `learned` is
        # what was read or ingested. Searching only `stored` made everything the
        # ingest wrote invisible to the answer path.
        seen = set()
        rows = []
        for tier in ("stored", "learned"):
            for row in db.search_knowledge(self.conn, question, limit=limit * 3, tier=tier):
                if row["id"] in seen:
                    continue
                seen.add(row["id"])
                rows.append(row)
        terms = [t for t in query_terms(question) if len(t) >= 3]
        if not terms:
            terms = [t for t in _norm(question).split() if len(t) >= 3]
        need = 1 if len(terms) <= 2 else 2
        hits: List[Hit] = []
        for row in rows:
            body = _norm((row["title"] or "") + " " + (row["content"] or "")[:6000])
            matched = sum(1 for term in terms if term in body)
            if terms and matched < need:
                continue
            kind = row["kind"] or "doc"
            priority = 2.0 if kind in PROGRAMMING_KINDS else (1.0 if kind == "lexicon" else 1.5)
            if kind == "ingested":
                priority = 1.7            # real, but below the authored dictionaries
            if row["tier"] == "learned":
                priority -= 0.3
            hits.append(Hit(kind=kind, title=row["title"], body=row["content"] or "",
                            source=row["source_name"], license=row["license"],
                            url=row["url"], file=row["file_path"], tier=row["tier"],
                            item_id=row["id"], score=priority))
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:limit]

    def _from_hits(self, question: str, hits: List[Hit]) -> Dict:
        terms = query_terms(question)
        programming = [h for h in hits if h.kind in PROGRAMMING_KINDS]
        if not programming:
            return self._lexicon_only(hits)
        lines, sources = [], []
        for n, hit in enumerate(hits, start=1):
            snippet = self._snippet(hit.body, terms)
            label = "تعريف لغوي" if hit.kind == "lexicon" else hit.kind
            lines.append(f"{snippet} [{n}] ({label})")
            sources.append(hit.citation(n))
        note = ""
        if any(h.kind == "lexicon" for h in hits):
            note = ("\n\nملاحظة: بعض ما سبق تعريف لغوي من قاموس، وليس شرحاً برمجياً. "
                    "شرح البرمجة يأتي من منهج NEXUS.")
        route = "api-learned" if any(h.kind == "api-answer" for h in hits) else "stored-search"
        return self._reply("\n\n".join(lines) + note, sources, True, route)

    def _lexicon_only(self, hits: List[Hit]) -> Dict:
        lines = ["هذه الكلمة موجودة في القاموس المرفق، لكن المنهج البرمجي لا يشرحها بعد:"]
        sources = []
        for n, hit in enumerate(hits, start=1):
            lines.append(f"{self._snippet(hit.body, [])} [{n}]")
            sources.append(hit.citation(n))
        lines.append("\nهذا تعريف لغوي، وليس شرحاً برمجياً.")
        return self._reply("\n".join(lines), sources, True, "lexicon-only")

    def _snippet(self, body: str, terms: List[str]) -> str:
        sentences = [s.strip() for s in re.split(r"(?<=[.!?؟\n])\s+", body) if len(s.strip()) > 20]
        if terms:
            scored = [(sum(1 for t in terms if t in s.lower()), s) for s in sentences]
            scored.sort(key=lambda p: p[0], reverse=True)
            best = [s for score, s in scored[:2] if score > 0]
            if best:
                return " ".join(best)[:600]
        return " ".join(sentences[:2])[:600] or body[:400]

    # -- fallback ---------------------------------------------------------
    UNKNOWN_LINES = (
        "ملقيتش شرح كويس للسؤال ده، ومش هنقل لك كلام ناقص.",
        "دورت في المنهج وفي المصادر ومالقيتش حاجة تستاهل أنقلها.",
        "مفيش عندي إجابة موثوقة للسؤال ده لحد دلوقتي.",
        "السؤال ده لسه مش عندي، ولو نقلت حاجة ناقصة هضللك.",
    )

    def _unknown(self, question: str) -> Dict:
        last = getattr(self, "_last_unknown", None)
        choice = next((line for line in self.UNKNOWN_LINES if line != last),
                      self.UNKNOWN_LINES[0])
        self._last_unknown = choice
        return self._reply(choice, [], False, "unknown")

    def _off_topic(self, topic: str) -> Dict:
        replies = {
            "weather": "الطقس مش من تخصصي. أنا في البرمجة: أشرح مفهوم، أشغّل كود، أو أدور على إجابة وأجيب مصدرها.",
            "news": "الأخبار مش من تخصصي. أنا في البرمجة: أشرح، أشغّل كود، وأبحث في مصادر تقنية.",
            "money": "الأسعار مش من تخصصي. أنا في البرمجة، أقدر أساعدك في كود أو مفهوم.",
            "health": "الحاجات الطبية مش من تخصصي. أنا في البرمجة.",
            "food": "المطاعم مش من تخصصي. أنا في البرمجة.",
        }
        return self._reply(replies.get(topic, replies["weather"]), [], True, "out-of-scope")

    @staticmethod
    def _reply(text: str, sources: List[Dict], found: bool, route: str) -> Dict:
        steps = {
            "corpus-entry": "بحث في قاموس المنهج المرفق",
            "stored-search": "بحث نصي في الطبقة المخزّنة",
            "lexicon-only": "لم يوجد شرح برمجي؛ عرض تعريف لغوي",
            "learned-summary": "عرض ما قُرئ ومصادره",
            "stored-summary": "عرض المعرفة المخزّنة",
            "unknown": "لا نتيجة في أي طبقة",
            "conversation": "كلام عادي، رديت عليه من غير بحث",
            "out-of-scope": "خارج تخصص البرمجة",
            "research-web": "لم أكن أعرفها، فبحثت في مصادر مفتوحة ونقلت منها",
            "api": "مفيش رد محلي، سألت الـ API واتعلمت رده",
            "api-learned": "الرد ده من رد API اتعلمته قبل كده",
        }
        return {"answer": text, "sources": sources, "found": found, "route": route,
                "trace": steps.get(route, route),
                "consulted": [{"title": s.get("title"), "tier": s.get("tier"),
                               "kind": s.get("kind")} for s in sources]}
