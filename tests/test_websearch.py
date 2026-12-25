import json

import pytest

from nexus.research import websearch


@pytest.fixture(autouse=True)
def research_enabled(monkeypatch):
    import nexus.config as config
    original = config.get
    monkeypatch.setattr(config, "get", lambda section, key, default=None:
                        True if (section == "research" and key == "web_fallback")
                        else original(section, key, default))
from nexus.research.providers import Evidence


class FakeProvider:
    key = "fake"
    name_ar = "مزود تجريبي"
    needs_key = False

    def __init__(self, results):
        self.results = results
        self._settings = {}

    def available(self, settings):
        return True

    def search(self, query, lang="ar", limit=3):
        return self.results[:limit]


def test_race_uses_the_first_usable_answer(monkeypatch, seeded):
    good = Evidence(title="Mutex (thread lock)", url="https://example.test/mutex",
                    text=("A mutex is a mutual-exclusion lock: a thread must acquire it before "
                          "entering a critical section and release it afterwards, so only one "
                          "thread at a time runs that code. Unlike a semaphore a mutex also has "
                          "an owner, which lets a runtime detect misuse such as releasing a lock "
                          "the caller never took. Mutexes are used to protect shared state, and "
                          "they are the building block behind most thread-safe containers."),
                    provider="fake")
    winner = FakeProvider([good])
    slow = FakeProvider([])
    monkeypatch.setattr(websearch.providers, "provider_by_key",
                        lambda key: {"wikipedia": winner, "stackexchange": slow,
                                     "gemini": None}.get(key))
    result = websearch.research(seeded, "ما هو mutex؟")
    assert result["found"] is True
    assert result["winner"] == "fake"
    assert "mutex" in result["answer"].lower()
    assert result["sources"][0]["url"] == "https://example.test/mutex"


def test_research_answer_is_written_into_the_knowledge_store(monkeypatch, seeded):
    item = Evidence(title="CAP theorem", url="https://example.test/cap",
                    text=("The CAP theorem states that a distributed data store can guarantee only "
                          "two of three properties at the same time: consistency, availability and "
                          "partition tolerance. Because network partitions do happen, real systems "
                          "choose between consistency and availability during a partition, which is "
                          "why databases are usually described as CP or AP. The theorem is a "
                          "constraint on design, not a rule that forbids one property entirely."),
                    provider="fake")
    monkeypatch.setattr(websearch.providers, "provider_by_key",
                        lambda key: FakeProvider([item]) if key == "wikipedia" else None)
    result = websearch.research(seeded, "ما هو CAP theorem؟")
    assert result["training_rows_added"] == 1
    row = seeded.execute(
        "SELECT tier, url, license, kind FROM knowledge_items WHERE kind='research-answer'"
    ).fetchone()
    assert row["tier"] == "stored"
    assert row["url"] == "https://example.test/cap"
    events = seeded.execute(
        "SELECT verdict, validator FROM validation_events WHERE validator='research'").fetchall()
    assert events and events[0]["verdict"] == "accepted"


def test_irrelevant_results_are_not_used(monkeypatch, seeded):
    noise = Evidence(title="Tomato gardening", url="https://example.test/noise",
                     text=("Tomatoes need six hours of sun a day and steady watering. Basil grows "
                           "well next to them and both dislike cold soil, so plant after the last "
                           "frost and mulch to keep moisture even through the summer months."),
                     provider="fake")
    monkeypatch.setattr(websearch.providers, "provider_by_key",
                        lambda key: FakeProvider([noise]) if key == "wikipedia" else None)
    result = websearch.research(seeded, "ما هو الـ semaphore؟")
    assert result["found"] is False


def test_second_time_the_answer_comes_from_memory(monkeypatch, seeded):
    from nexus.runtime import NexusRuntime
    item = Evidence(title="Kafka exactly-once semantics", url="https://example.test/kafka-eos",
                    text=("Kafka exactly-once semantics means each record is processed exactly once "
                          "even when producers retry or consumers restart. It is built from two "
                          "pieces: idempotent producers, which let the broker drop duplicate writes "
                          "from the same producer session, and transactions, which commit consumer "
                          "offsets together with the produced records. A consumer configured with "
                          "read_committed only sees records from committed transactions, so a failed "
                          "attempt leaves no trace in the output topic."),
                    provider="fake")
    monkeypatch.setattr(websearch.providers, "provider_by_key",
                        lambda key: FakeProvider([item]) if key == "wikipedia" else None)
    runtime = NexusRuntime(seeded)
    runtime.start()
    question = "Kafka exactly-once semantics"
    first = runtime.answerer.answer(question)
    assert first["route"] == "research-web"
    assert first["sources"][0]["url"] == "https://example.test/kafka-eos"

    def no_network(*args, **kwargs):
        raise AssertionError("the second answer must not touch the network")
    monkeypatch.setattr(websearch.providers, "provider_by_key", no_network)
    second = runtime.answerer.answer(question)
    assert second["route"] in ("stored-search", "corpus-entry", "lexicon-only")
    assert second["found"] is True


def test_lab_verify_reports_the_truth_when_proot_is_missing(seeded, monkeypatch):
    from nexus.lab import verify as lab_verify
    monkeypatch.setattr(lab_verify, "status", lambda conn: {
        "proot_installed": False, "distro": "debian", "rootfs_present": False,
        "rootfs_path": "", "mode": "local-subprocess",
        "install_command": lab_verify.INSTALL_COMMAND, "kernel_boundary_ar": ""})
    report = lab_verify.verify(seeded)
    assert report["ok"] is False
    assert "proot-distro" in report["install_command"]
    assert report["steps"] == []
    assert "لن أشغّل" in report["honest_note_ar"]


def test_lab_verify_runs_a_real_compile_on_this_linux(seeded):
    from nexus.lab.verify import verify
    report = verify(seeded, local=True)
    names = [step["step"] for step in report["steps"]]
    assert "compile inside lab" in names
    run_step = [step for step in report["steps"] if step["step"] == "run inside lab"][0]
    assert run_step["exit_code"] == 0
    assert "sum(1..10)=55" in run_step["stdout"]
    assert report["file_on_disk"]["exists"] is True


def test_official_providers_are_in_the_race():
    from nexus.research.providers import ALL_PROVIDERS
    keys = {provider.key for provider in ALL_PROVIDERS}
    assert {"wikipedia", "stackexchange", "mdn"} <= keys
    # nothing from a curated list that was never probed
    for provider in ALL_PROVIDERS:
        assert provider.key != "duckduckgo"
