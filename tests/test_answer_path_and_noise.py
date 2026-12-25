"""The answer path must read what the ingest wrote, and noise must not search."""
import pytest

from nexus import db
from nexus.answers import Answerer


@pytest.fixture()
def conn(tmp_path, monkeypatch):
    monkeypatch.setenv("NEXUS_DATA_DIR", str(tmp_path))
    from nexus import config
    config.reset_cache()
    return db.init()


def _add(conn, **kw):
    payload = dict(title="t", content="c", sha256="a" * 64, kind="doc",
                   source_name="s", tier="learned")
    payload.update(kw)
    return db.add_knowledge(conn, **payload)


def test_learned_tier_is_searchable(conn):
    _add(conn, title="paginator", content="The Paginator splits a queryset into pages.",
         kind="ingested", source_name="Hugging Face", tier="learned")
    answer = Answerer(conn).answer("what is a paginator")
    assert answer["found"] is True
    assert answer["route"] in ("stored-search", "corpus", "corpus-entry")
    assert any((s.get("tier") or "") == "learned" for s in answer["sources"])


def test_natural_question_matches_by_any_word(conn):
    _add(conn, title="paginator", content="splits a queryset into pages", kind="ingested")
    rows = db.search_knowledge(conn, "what is a paginator", limit=3)
    assert rows and rows[0]["title"] == "paginator"


def test_ingested_is_a_programming_kind():
    from nexus.answers import PROGRAMMING_KINDS
    assert "ingested" in PROGRAMMING_KINDS


@pytest.mark.parametrize("message", ["هههه", "هههههه", "😂", "lol", "هه"])
def test_laughter_is_conversation_not_search(conn, message):
    answer = Answerer(conn).answer(message)
    assert answer["route"] == "conversation"
    assert answer["sources"] == []


def test_image_only_message_says_it_cannot_read_images(conn):
    answer = Answerer(conn).answer("screenshot.png")
    assert answer["route"] == "image"
    assert "مش بقدر أقرا الصور" in answer["answer"]
