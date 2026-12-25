import json

from nexus import db
from nexus.knowledge_store import KnowledgeStore
from nexus.validation import Validator


def test_tiers_are_separate(conn):
    kid = db.add_knowledge(conn, title="raw", content="text " * 60, sha256="s1", tier="learned",
                           source_name="src", license="CC0-1.0")
    db.set_tier(conn, kid, "stored", verified=True)
    stats = db.knowledge_stats(conn)
    assert stats["tiers"]["stored"] == 1
    assert stats["tiers"]["learned"] == 0
    assert db.search_knowledge(conn, "text", tier="learned") == []


def test_inbox_ingest_accepts_and_rejects(conn, tmp_path):
    store = KnowledgeStore(conn)
    (store.inbox_dir / "notes.md").write_text(
        "# قوائم\n\nالقائمة تسلسل مرتّب قابل للتغيير، وتُستخدم لتخزين عدة قيم معاً في بايثون.\n",
        encoding="utf-8")
    (store.inbox_dir / "bad.bin").write_bytes(b"\x00\x01")
    result = store.ingest_inbox()
    assert len(result.accepted) == 1
    assert len(result.rejected) == 1
    assert "extension" in result.rejected[0]["reason"]
    row = conn.execute("SELECT * FROM knowledge_items").fetchone()
    assert row["tier"] == "learned"
    assert row["file_path"].endswith(".md")


def test_validation_rejects_and_records(conn):
    kid = db.add_knowledge(conn, title="no source", content="x" * 300, sha256="s2",
                           tier="understood", source_name="", license="CC0-1.0")
    verdict = Validator(conn).validate(kid)
    assert verdict["verdict"] == "rejected"
    assert db.rejections(conn)[0]["reason"]
    row = conn.execute("SELECT tier FROM knowledge_items WHERE id=?", (kid,)).fetchone()
    assert row["tier"] == "understood"


def test_rebuild_index_from_disk(conn):
    store = KnowledgeStore(conn)
    store.store_item(title="on disk", content="a" * 250, source_name="src",
                     license="CC0-1.0", tier="stored", verified=True)
    conn.execute("DELETE FROM knowledge_items")
    conn.commit()
    result = store.rebuild_index()
    assert result["added"] == 1
    assert db.knowledge_stats(conn)["tiers"]["stored"] == 1


def test_backup_roundtrip(conn, tmp_path):
    db.add_knowledge(conn, title="t", content="c" * 120, sha256="s3", tier="stored",
                     source_name="s", license="CC0-1.0", verified=True)
    path = tmp_path / "backup.json"
    counts = db.export_backup(conn, path)
    assert counts["knowledge_items"] == 1
    conn.execute("DELETE FROM knowledge_items")
    conn.commit()
    db.import_backup(conn, path)
    assert db.knowledge_stats(conn)["total"] == 1
