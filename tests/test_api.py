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


def test_ui_switches_match_his_answers(seeded):
    client = TestClient(create_app(seeded))
    ui = client.get("/api/ui-config").json()["ui"]
    assert ui["persist_conversations"] is True
    assert ui["stream_answers"] is False      # typewriter reveal, not SSE
    assert ui["typewriter"] is True
    assert ui["show_sources"] is True
    assert ui["show_retrieval_trace"] is True
    assert ui["allow_upload"] is True
    script = client.get("/static/app.js").text
    assert "revealInto" in script and "openViewer" in script


def test_file_content_viewer(seeded, tmp_path):
    client = TestClient(create_app(seeded))
    row = seeded.execute(
        "SELECT file_path FROM knowledge_items WHERE file_path<>'' LIMIT 1").fetchone()
    text = client.get("/api/file-content", params={"path": row["file_path"]}).json()
    assert text["binary"] is False
    assert text["text"]
    assert text["size"] > 0

    binary_path = tmp_path / "blob.bin"
    binary_path.write_bytes(b"\x00\x01\xff\xfe")
    # outside the data dir is refused, the same guard as /api/files
    assert client.get("/api/file-content", params={"path": str(binary_path)}).status_code == 403


def test_health_and_lint_endpoints(seeded):
    client = TestClient(create_app(seeded))
    health = client.get("/api/health").json()
    assert health["knowledge"]["items"] > 0
    assert health["integrity"]["knowledge"] == "ok"
    assert "warnings" in health
    lint = client.get("/api/lint").json()
    assert lint["entries"] > 100
    assert "by_kind" in lint


def test_answer_carries_a_load_meter(seeded):
    from nexus.runtime import NexusRuntime
    runtime = NexusRuntime(seeded)
    runtime.start()
    result = runtime.ask("ما هي القائمة في بايثون؟")
    assert result["metrics"]["seconds"] >= 0
    assert result["metrics"]["peak_kb"] > 0
    assert result["retrieval"]
