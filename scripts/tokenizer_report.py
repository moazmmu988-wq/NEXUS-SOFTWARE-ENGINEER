"""Measure how the tokenizer handles Arabic and English, and print real numbers.

Run: python3 scripts/tokenizer_report.py
The numbers printed here are the ones quoted in the README.
"""
from __future__ import annotations

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from nexus.tokenizer import Tokenizer  # noqa: E402

ARABIC_SENTENCES = [
    "القائمة في بايثون تسلسل مرتّب قابل للتغيير ويحافظ على ترتيب العناصر.",
    "الدالة كتلة مسمّاة تؤدي عملاً وقد تُرجع قيمة إلى الكود الذي استدعاها.",
    "قاعدة البيانات تحفظ البيانات في جداول وتسمح بالاستعلام والفهرسة والمعاملات.",
    "لا تكتب مفتاح API داخل الكود، اقرأه من متغير بيئة واحفظه خارج المستودع.",
    "التدريب يعدّل أوزان النموذج، وقراءة الملفات لا تعدّل الأوزان أبداً.",
    "الاختبار الجيد سريع ومستقل ولا يعتمد على الشبكة ولا على ترتيب التشغيل.",
    "استخدم استعلامات مُعاملة لمنع حقن SQL في تطبيقات الويب.",
    "أندرويد يوقف العمليات في الخلفية لتوفير البطارية، لذا تحتاج خدمة أمامية.",
    "الفرع في Git مسار تطوير مستقل يمكن دمجه في الفرع الرئيسي لاحقاً.",
    "الترميز UTF-8 هو القياسي ويحمل العربية بلا مشاكل عند تعريفه صراحةً.",
]
ENGLISH_SENTENCES = [
    "A list is an ordered mutable sequence that keeps its items in order.",
    "A function is a named block that does a job and may return a value.",
    "A database stores data in tables and allows querying and indexing.",
    "Never write an API key in code; read it from an environment variable.",
    "Training adjusts model weights; reading files never changes any weight.",
    "A good test is fast, independent and free of network calls.",
    "Use parameterised queries to prevent SQL injection in web applications.",
    "Android stops background work to save battery, so use a foreground service.",
    "A Git branch is an independent line of development you can merge later.",
    "UTF-8 is the standard encoding and carries Arabic without problems.",
]


def build_tokenizer() -> Tokenizer:
    curriculum = ROOT / "curriculum"
    parts = [(curriculum / "dictionary.jsonl").read_text(encoding="utf-8")]
    for path in sorted((curriculum / "corpus").glob("*.md")):
        parts.append(path.read_text(encoding="utf-8"))
    text = "\n\n".join(parts)
    tokenizer = Tokenizer()
    tokenizer.train(text, vocab_size=2048)
    return tokenizer


def main() -> int:
    tokenizer = build_tokenizer()
    print(f"vocabulary: {len(tokenizer)} tokens, merges: {len(tokenizer.merges)}")
    for name, sentences in (("arabic", ARABIC_SENTENCES), ("english", ENGLISH_SENTENCES)):
        plain = tokenizer.measure(sentences, normalize=False)
        normalized = tokenizer.measure(sentences, normalize=True)
        print(f"\n{name}:")
        print(f"  tokens/sentence        {plain['tokens_per_sentence']}")
        print(f"  bytes/sentence         {plain['bytes_per_sentence']}")
        print(f"  bytes per token        {plain['bytes_per_token']}")
        print(f"  tokens/word            {plain['tokens_per_word']}")
        print(f"  with arabic normalise  {normalized['tokens_per_sentence']} tokens/sentence")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
