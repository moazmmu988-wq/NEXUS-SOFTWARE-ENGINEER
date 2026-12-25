from nexus.answers import Answerer
from nexus.runtime import NexusRuntime


def test_corpus_answer_arabic(seeded):
    result = Answerer(seeded).answer("ما هي القائمة في بايثون؟")
    assert result["route"] == "corpus-entry"
    assert "قائمة" in result["answer"]
    assert result["sources"][0]["tier"] == "stored"


def test_corpus_answer_english(seeded):
    result = Answerer(seeded).answer("what is a list", lang="en")
    assert "Short definition" in result["answer"]
    assert "list" in result["sources"][0]["title"]


def test_cross_language_question(seeded):
    result = Answerer(seeded).answer("اشرح لي git branch")
    assert result["found"] is True
    retrieved = [item["id"] for item in result.get("retrieval", [])]
    assert "git.branch" in retrieved[:3]


def test_unknown_question_is_refused(seeded):
    result = Answerer(seeded).answer("كم عدد أقمار المشتري؟")
    assert result["route"] == "unknown"
    assert result["found"] is False
    assert "لا أعرف" in result["answer"]


def test_learned_vs_known_summaries(seeded):
    answerer = Answerer(seeded)
    known = answerer.answer("ماذا تعرف؟")
    learned = answerer.answer("ماذا تعلمت؟")
    assert known["route"] == "stored-summary"
    assert learned["route"] == "learned-summary"


def test_runtime_reports_retrieved_entries(seeded):
    runtime = NexusRuntime(seeded)
    report = runtime.start()
    assert report.quick_check == "ok"
    result = runtime.ask("what is a function")
    assert result["retrieved"]
    assert result["retrieved"][0]["tier"] == "stored"
