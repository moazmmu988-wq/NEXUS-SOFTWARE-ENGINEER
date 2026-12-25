from nexus import db
from nexus.research.engine import ResearchEngine
from nexus.research.extract import parse_html, simhash64, simhash_distance
from nexus.research.fetcher import FetchResult

HTML = ("<html><head><title>Functions</title></head><body><h1>Functions</h1>"
        "<p>" + ("A function groups statements under a name and can return a value. " * 8) + "</p>"
        "<pre><code>```python\ndef add(a, b):\n    return a + b\n```</code></pre></body></html>")


class FakeFetcher:
    def __init__(self, status=200, body=HTML):
        self.status = status
        self.body = body
        self.calls = []

    def get(self, url, etag="", last_modified=""):
        self.calls.append(url)
        return FetchResult(url=url, status=self.status, body=self.body.encode())


def test_parse_html_extracts_text_links_code():
    parsed = parse_html('<a href="/x">link</a><script>bad()</script><p>hello world</p><code>x = 1</code>')
    assert "hello world" in parsed["text"]
    assert "bad()" not in parsed["text"]
    assert "/x" in parsed["links"]
    assert parsed["code_blocks"] == ["x = 1"]


def test_simhash_distance_detects_near_duplicates():
    a = simhash64("the quick brown fox jumps over the lazy dog")
    b = simhash64("the quick brown fox jumps over the lazy dog!")
    c = simhash64("completely different words about databases and indexes")
    assert simhash_distance(a, b) < simhash_distance(a, c)


def test_research_stores_learned_tier_only(conn):
    engine = ResearchEngine(conn, fetcher=FakeFetcher())
    result = engine.research("python functions", max_pages=2)
    assert result.stored >= 1
    row = conn.execute("SELECT tier, verified FROM knowledge_items LIMIT 1").fetchone()
    assert row["tier"] == "learned"
    assert row["verified"] == 0


def test_research_handles_http_failure(conn):
    engine = ResearchEngine(conn, fetcher=FakeFetcher(status=403, body=""))
    result = engine.research("python", max_pages=1)
    assert result.stored == 0
    assert result.errors
