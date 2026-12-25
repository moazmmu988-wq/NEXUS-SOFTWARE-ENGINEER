from nexus import db
from nexus.curriculum import Curriculum
from nexus.lexicon import LexiconImporter


def test_curriculum_is_bilingual_and_installable(conn):
    curriculum = Curriculum()
    stats = curriculum.stats()
    assert stats["dictionary_entries"] >= 165
    assert stats["lessons"] >= 12
    assert len(stats["dictionaries"]) == 20
    assert sum(d["entries"] for d in stats["dictionaries"]) == stats["dictionary_entries"]
    # every dictionary is its own file and is counted independently
    ids = {d["id"] for d in stats["dictionaries"]}
    assert "01-python" in ids and "20-general" in ids
    assert stats["thin_dictionaries"]  # honest: some domains are still thin
    entries = curriculum.entries()
    for key in ("term_ar", "term_en", "definition_short", "explanation_long",
                "explanation_simple", "definition_short_en", "explanation_long_en",
                "explanation_simple_en"):
        assert entries[0][key], key
    first = curriculum.install(conn)
    second = curriculum.install(conn)
    assert first["dictionary"] > 0
    assert second["dictionary"] == 0  # idempotent


def test_lexicon_seed_lands_in_learned_then_validates(conn):
    importer = LexiconImporter(conn)
    result = importer.import_seed()
    assert result.imported > 50
    tier = conn.execute("SELECT tier FROM knowledge_items WHERE kind='lexicon' LIMIT 1").fetchone()["tier"]
    assert tier == "learned"
    validation = importer.validate_lexicon()
    assert validation["accepted"] > 0
    assert db.knowledge_stats(conn)["tiers"]["stored"] > 0


def test_lexicon_rejects_disallowed_licence(conn):
    importer = LexiconImporter(conn)
    importer._store(title="كلمة: test", body="x" * 100,
                    source={"name": "proprietary", "license": "All-Rights-Reserved", "url": "u"},
                    kind="lexicon", tags=["lexicon"], lang="en")
    result = importer.validate_lexicon()
    assert result["rejected"] == 1
