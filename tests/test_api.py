from fastapi.testclient import TestClient

from nexus import db
from nexus.api.server import create_app


def test_dashboard_and_status(seeded):
    client = TestClient(create_app(seeded))
    page = client.get("/")
    assert page.status_code == 200
    assert "NEXUS SOFTWARE ENGINEER" in page.text
    status = client.get("/api/status").json()
    assert status["knowledge"]["tiers"]["stored"] > 0
    runtime = client.get("/api/runtime").json()
    assert runtime["startup"]["quick_check"] == "ok"


def test_chat_endpoint_returns_sources(seeded):
    client = TestClient(create_app(seeded))
    response = client.post("/api/chat", json={"question": "what is a function", "lang": "en"})
    body = response.json()
    assert body["found"] is True
    assert body["sources"]
    assert body["retrieved"]


def test_knowledge_and_lexicon_endpoints(seeded):
    client = TestClient(create_app(seeded))
    assert client.get("/api/knowledge?q=function").json()["count"] >= 1
    lexicon = client.get("/api/lexicon").json()
    assert lexicon["total"] > 0
    assert client.get("/api/curriculum").json()["dictionary_entries"] >= 140


def test_inbox_endpoint(seeded):
    client = TestClient(create_app(seeded))
    from nexus.knowledge_store import KnowledgeStore
    store = KnowledgeStore(seeded)
    (store.inbox_dir / "note.md").write_text("# ملاحظة\n\n" + "القوائم مفيدة في بايثون. " * 12,
                                             encoding="utf-8")
    body = client.post("/api/inbox/ingest").json()
    assert len(body["accepted"]) == 1
