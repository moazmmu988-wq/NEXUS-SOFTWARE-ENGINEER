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


def test_dashboard_shell_has_sidebar_and_chat(seeded):
    client = TestClient(create_app(seeded))
    page = client.get("/").text
    for needle in ("id=\"sidebar\"", "conversation-list", "id=\"messages\"",
                   "id=\"input\"", "id=\"send\"", "data-nav=\"memory\"",
                   "data-nav=\"settings\"", "app.js"):
        assert needle in page, needle
    script = client.get("/static/app.js").text
    assert "renderMarkdown" in script and "codeBlock" in script
    assert "/api/files?path=" in script
    config = client.get("/api/ui-config").json()
    assert "persist_conversations" in config["ui"]


def test_conversation_flow_persists_messages(seeded):
    client = TestClient(create_app(seeded))
    conversation_id = client.post("/api/conversations", json={}).json()["id"]
    first = client.post(f"/api/conversations/{conversation_id}/messages",
                        json={"content": "ما هي القائمة في بايثون؟", "lang": "ar"}).json()
    assert first["message"]["role"] == "assistant"
    assert first["message"]["content"]
    assert first["message"]["sources"]
    history = client.get(f"/api/conversations/{conversation_id}").json()
    assert len(history["messages"]) == 2
    assert history["conversation"]["title"].startswith("ما هي")


def test_file_download_is_limited_to_data_dir(seeded):
    client = TestClient(create_app(seeded))
    assert client.get("/api/files", params={"path": "/etc/passwd"}).status_code == 403
    row = seeded.execute(
        "SELECT file_path FROM knowledge_items WHERE file_path<>'' LIMIT 1").fetchone()
    response = client.get("/api/files", params={"path": row["file_path"]})
    assert response.status_code == 200
    assert response.text


def test_upload_goes_to_inbox(seeded):
    import base64
    client = TestClient(create_app(seeded))
    payload = base64.b64encode("ملاحظة عن القوائم في بايثون".encode()).decode()
    result = client.post("/api/upload", json={"filename": "note.md", "content_base64": payload}).json()
    assert result["bytes"] > 0
    assert client.get("/api/inbox").json()["files"] == ["note.md"]
