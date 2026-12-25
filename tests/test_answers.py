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
    assert "ملقيتش" in result["answer"]
    assert "python -m nexus" not in result["answer"]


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


def test_greetings_are_answered_as_talk_not_research(seeded):
    from nexus.answers import Answerer
    answerer = Answerer(seeded)
    for greeting in ("اهلا", "ازيك", "صباح الخير", "شكرا", "hello"):
        result = answerer.answer(greeting)
        assert result["route"] == "conversation", greeting
        assert result["answer"].strip()
        assert "لا أعرف" not in result["answer"]


def test_unknown_never_tells_him_to_run_a_command(seeded, monkeypatch):
    import nexus.config as config
    original = config.get
    monkeypatch.setattr(config, "get", lambda section, key, default=None:
                        False if (section == "research" and key == "web_fallback")
                        else original(section, key, default))
    from nexus.answers import Answerer
    result = Answerer(seeded).answer("اكتب لي قصيدة عن القمر")
    assert result["route"] == "unknown"
    assert "python -m nexus" not in result["answer"]
    assert "شغّل" not in result["answer"]


def test_his_four_messages_no_longer_share_one_answer(seeded):
    from nexus.answers import Answerer
    answerer = Answerer(seeded)
    questions = ["بنتعرف تعمل ايه", "طب انت كويس", "طب ايه اللي تقدر تتعلمه",
                 "الطقس النهارده ايه"]
    answers = [answerer.answer(q)["answer"] for q in questions]
    assert len(set(answers)) == len(questions), "these must not be one repeated paragraph"
    for answer, question in zip(answers, questions):
        assert "بحثت في المصادر المفتوحة" not in answer
        assert len(answer) < 400, question
    routes = [answerer.answer(q)["route"] for q in questions]
    assert routes[0] == "conversation"
    assert routes[1] == "conversation"
    assert routes[2] == "conversation"
    assert routes[3] == "out-of-scope"


def test_unknown_lines_never_repeat_back_to_back(seeded, monkeypatch):
    import nexus.config as config
    original = config.get
    monkeypatch.setattr(config, "get", lambda section, key, default=None:
                        False if (section == "research" and key == "web_fallback")
                        else original(section, key, default))
    from nexus.answers import Answerer
    answerer = Answerer(seeded)
    first = answerer.answer("اكتب لي قصيدة عن القمر")["answer"]
    second = answerer.answer("اكتب لي قصيدة عن القمر")["answer"]
    assert first != second
    assert len(first) < 160
