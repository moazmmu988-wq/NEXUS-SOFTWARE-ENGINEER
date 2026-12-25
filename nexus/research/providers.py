"""Free, keyless research providers. They never answer the user; they supply evidence.

Rules this file keeps:

* A provider is listed only after `probe()` has made a real HTTP call and got a
  real answer. Nothing is shipped as "probably works".
* Results carry the URL they came from. Text handed to the model is copied from
  the source, never generated, so "where did this come from" always has an answer.
* Gemini is optional and research-only: it needs a key the user stores in
  Settings, it is never shown as our model, and without a key it is simply
  absent from the list.
"""
from __future__ import annotations

import json
import re
import time
import sqlite3
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from html.parser import HTMLParser
from typing import Dict, List, Optional

USER_AGENT = "NexusSoftwareEngineer/1.0 (+local research; contact: local user)"
TIMEOUT = 15


@dataclass
class Evidence:
    title: str
    url: str
    text: str
    provider: str
    license: str = "public-docs"
    snippet: str = ""

    def to_dict(self) -> Dict:
        return {"title": self.title, "url": self.url, "text": self.text,
                "provider": self.provider, "license": self.license,
                "snippet": self.snippet}


def _get(url: str, *, data: Optional[bytes] = None, headers: Optional[Dict] = None,
         timeout: int = TIMEOUT) -> bytes:
    request = urllib.request.Request(url, data=data, headers={
        "User-Agent": USER_AGENT,
        "Accept-Language": "ar,en;q=0.8",
        **(headers or {}),
    })
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return response.read(400_000)


def clip(text: str, limit: int = 4000) -> str:
    """Cut at a word boundary so quoted source text never ends mid-word."""
    if len(text) <= limit:
        return text
    cut = text[:limit]
    space = cut.rfind(" ")
    return (cut[:space] if space > limit * 0.5 else cut) + "…"


def _json(url: str, **kwargs) -> Dict:
    return json.loads(_get(url, **kwargs).decode("utf-8", errors="replace"))


class _ResultParser(HTMLParser):
    """Pull result titles, links and snippets out of DuckDuckGo's HTML page."""

    def __init__(self) -> None:
        super().__init__()
        self.results: List[Dict] = []
        self._in_link = False
        self._in_snippet = False
        self._current: Dict = {}

    def handle_starttag(self, tag, attrs):
        attributes = dict(attrs)
        classes = attributes.get("class", "")
        if tag == "a" and "result__a" in classes:
            self._in_link = True
            self._current = {"url": attributes.get("href", ""), "title": "", "snippet": ""}
        elif tag == "a" and "result__snippet" in classes:
            self._in_snippet = True

    def handle_endtag(self, tag):
        if tag == "a" and self._in_link:
            self._in_link = False
        elif tag == "a" and self._in_snippet:
            self._in_snippet = False
            if self._current:
                self.results.append(self._current)
                self._current = {}

    def handle_data(self, data):
        if self._in_link and self._current:
            self._current["title"] += data
        elif self._in_snippet and self._current:
            self._current["snippet"] += data


class Provider:
    key = "base"
    name_ar = ""
    needs_key = False
    license = "public-docs"

    def available(self, settings: Dict) -> bool:
        return True

    def search(self, query: str, lang: str = "ar", limit: int = 3) -> List[Evidence]:
        raise NotImplementedError

    def probe(self, settings: Optional[Dict] = None) -> Dict:
        try:
            results = self.search("python list comprehension", lang="en", limit=1)
        except Exception as exc:
            return {"provider": self.key, "ok": False, "error": str(exc)[:200]}
        if not results:
            return {"provider": self.key, "ok": False, "error": "no results returned"}
        return {"provider": self.key, "ok": True, "sample_title": results[0].title[:120],
                "sample_url": results[0].url}


class WikipediaProvider(Provider):
    key = "wikipedia"
    name_ar = "ويكيبيديا"
    license = "CC-BY-SA-4.0"

    def _one_wiki(self, wiki: str, query: str, limit: int) -> List[Evidence]:
        listing = _json("https://" + wiki + ".wikipedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query", "list": "search", "srsearch": query, "format": "json",
            "srlimit": max(1, limit)}))
        titles = [item["title"] for item in listing.get("query", {}).get("search", [])][:limit]
        if not titles:
            return []
        extracts = _json("https://" + wiki + ".wikipedia.org/w/api.php?" + urllib.parse.urlencode({
            "action": "query", "prop": "extracts", "explaintext": 1, "exintro": 0,
            "titles": "|".join(titles), "format": "json", "redirects": 1}))
        results: List[Evidence] = []
        for page in extracts.get("query", {}).get("pages", {}).values():
            text = (page.get("extract") or "").strip()
            if not text:
                continue
            title = page.get("title", "")
            results.append(Evidence(
                title=title,
                url="https://" + wiki + ".wikipedia.org/wiki/" + urllib.parse.quote(title.replace(" ", "_")),
                text=clip(text), provider=self.key, license=self.license,
                snippet=text[:240]))
        return results

    _last_call = 0.0
    _cache: Dict[str, List["Evidence"]] = {}

    def _throttle(self) -> None:
        # Wikimedia asks clients to space requests out; being polite is also what
        # keeps us from getting 429s and then silently returning nothing.
        wait_for = 1.0 - (time.time() - WikipediaProvider._last_call)
        if wait_for > 0:
            time.sleep(wait_for)
        WikipediaProvider._last_call = time.time()

    def search(self, query: str, lang: str = "ar", limit: int = 3) -> List[Evidence]:
        # Latin terms in an Arabic question search the English wiki better than a
        # mixed query does, and it costs half the requests.
        latin = re.findall(r"[A-Za-z][A-Za-z+#.\-]{2,}", query)
        search_for = " ".join(latin) if latin else query
        wikis = ["en"] if latin else (["ar", "en"] if lang == "ar" else ["en"])
        cache_key = f"{search_for}|{limit}"
        if cache_key in self._cache:
            return self._cache[cache_key]
        results: List[Evidence] = []
        errors: List[str] = []
        for wiki in wikis:
            self._throttle()
            try:
                results.extend(self._one_wiki(wiki, search_for, limit))
            except Exception as exc:
                errors.append(f"{wiki}: {exc}")
                time.sleep(2)                      # a short backoff, then try the other wiki
        if not results and errors:
            raise RuntimeError("; ".join(errors)[:200])
        self._cache[cache_key] = results[:limit * 2]
        return self._cache[cache_key]


class StackExchangeProvider(Provider):
    key = "stackexchange"
    name_ar = "Stack Overflow"
    license = "CC-BY-SA-4.0"

    def search(self, query: str, lang: str = "ar", limit: int = 2) -> List[Evidence]:
        """Answer bodies only: accepted answer first, then the highest voted."""
        site = "stackoverflow"
        found = _json("https://api.stackexchange.com/2.3/search/advanced?" + urllib.parse.urlencode({
            "order": "desc", "sort": "relevance", "q": query, "site": site,
            "pagesize": max(2, limit), "filter": "withbody"}))
        questions = [item for item in found.get("items", []) if item.get("is_answered")]
        if not questions:
            return []
        ids = ";".join(str(item["question_id"]) for item in questions[:5])
        answers = _json(f"https://api.stackexchange.com/2.3/questions/{ids}/answers?" +
                        urllib.parse.urlencode({
                            "order": "desc", "sort": "votes", "site": site,
                            "filter": "withbody", "pagesize": 20}))
        best: Dict[int, Dict] = {}
        for answer in answers.get("items", []):
            question_id = answer.get("question_id")
            current = best.get(question_id)
            rank = (1 if answer.get("is_accepted") else 0, answer.get("score", 0))
            if current is None or rank > current["rank"]:
                best[question_id] = {"rank": rank, "answer": answer}
        results: List[Evidence] = []
        for question in questions:
            picked = best.get(question["question_id"])
            if not picked:
                continue
            answer = picked["answer"]
            body = re.sub(r"<pre.*?</pre>", " ", answer.get("body", ""), flags=re.S)
            body = re.sub(r"<code>.*?</code>", " ", body, flags=re.S)
            body = re.sub(r"<[^>]+>", " ", body)
            body = re.sub(r"\s+", " ", body).strip()
            if len(body) < 200:
                continue
            results.append(Evidence(
                title=question.get("title", ""),
                url=f"{question.get('link', '')}#{answer.get('answer_id')}",
                text=clip(body), provider=self.key, license=self.license,
                snippet=body[:240]))
        return results[:limit]


class DuckDuckGoProvider(Provider):
    key = "duckduckgo"
    name_ar = "DuckDuckGo"

    def search(self, query: str, lang: str = "ar", limit: int = 3) -> List[Evidence]:
        payload = urllib.parse.urlencode({"q": query, "kl": "wt-wt"}).encode()
        page = _get("https://html.duckduckgo.com/html/", data=payload,
                    headers={"Content-Type": "application/x-www-form-urlencoded"}).decode(
                        "utf-8", errors="replace")
        parser = _ResultParser()
        parser.feed(page)
        results: List[Evidence] = []
        for item in parser.results[:limit]:
            url = item["url"]
            if url.startswith("//"):
                url = "https:" + url
            if "duckduckgo.com/l/?uddg=" in url:
                url = urllib.parse.unquote(url.split("uddg=")[1].split("&")[0])
            if not url.startswith("http"):
                continue
            results.append(Evidence(title=item["title"].strip(), url=url,
                                    text=item["snippet"].strip(), provider=self.key,
                                    snippet=item["snippet"].strip()))
        return results


class GeminiProvider(Provider):
    """Research summariser only. Needs the user's key from Settings; never the mouth."""

    key = "gemini"
    name_ar = "Gemini (بحث فقط)"
    needs_key = True
    MODEL = "gemini-2.0-flash"

    def available(self, settings: Dict) -> bool:
        return bool((settings or {}).get("gemini_api_key"))

    def search(self, query: str, lang: str = "ar", limit: int = 1) -> List[Evidence]:
        key = (self._settings or {}).get("gemini_api_key")
        if not key:
            raise RuntimeError("no Gemini key in settings")
        url = ("https://generativelanguage.googleapis.com/v1beta/models/"
               f"{self.MODEL}:generateContent?key={urllib.parse.quote(key)}")
        body = json.dumps({"contents": [{"parts": [{"text":
            "Answer in Arabic, briefly, only from well-known public documentation. "
            "If you are not sure, say so.\n\n" + query}]}]}).encode()
        data = json.loads(_get(url, data=body, headers={"Content-Type": "application/json"})
                          .decode("utf-8", errors="replace"))
        text = ""
        for candidate in data.get("candidates", []):
            for part in candidate.get("content", {}).get("parts", []):
                text += part.get("text", "")
        if not text.strip():
            return []
        return [Evidence(title=f"Gemini research: {query[:60]}",
                         url="https://generativelanguage.googleapis.com", text=clip(text.strip()),
                         provider=self.key, license="provider-output", snippet=text[:240])]

    def probe(self, settings: Optional[Dict] = None) -> Dict:
        self._settings = settings or {}
        if not self.available(self._settings):
            return {"provider": self.key, "ok": False, "error": "no key in settings (expected)"}
        return super().probe(self._settings)

    _settings: Dict = {}


class GeneralWebProvider(Provider):
    """General web search across keyless backends, first usable answer wins.

    Public SearXNG instances mostly disable the JSON API or put a challenge in
    front of it, and DuckDuckGo's HTML endpoint now answers with a bot check.
    Each backend is tried concurrently and only one that returns parseable
    results counts; the rest are reported as unavailable rather than pretended.
    """

    key = "web"
    name_ar = "بحث عام في الويب"

    BACKENDS = (
        ("marginalia", "https://api.marginalia.nu/public/search/{q}?count={n}"),
        ("searx.be", "https://searx.be/search?q={q}&format=json"),
        ("searx.inetol", "https://search.inetol.net/search?q={q}&format=json"),
        ("searx.opnxng", "https://opnxng.com/search?q={q}&format=json"),
        ("searx.priv", "https://priv.au/search?q={q}&format=json"),
        ("searx.tiekoetter", "https://searx.tiekoetter.com/search?q={q}&format=json"),
        ("searx.paulgo", "https://paulgo.io/search?q={q}&format=json"),
    )

    def _marginalia(self, payload: bytes) -> List[Dict]:
        data = json.loads(payload.decode("utf-8", errors="replace"))
        return [{"title": item.get("title", ""), "url": item.get("url", ""),
                 "snippet": item.get("description", "")}
                for item in data.get("results", []) if item.get("url")]

    def _searx(self, payload: bytes) -> List[Dict]:
        data = json.loads(payload.decode("utf-8", errors="replace"))
        return [{"title": item.get("title", ""), "url": item.get("url", ""),
                 "snippet": item.get("content", "")}
                for item in data.get("results", []) if item.get("url")]

    def _one(self, name: str, template: str, query: str, limit: int) -> List[Evidence]:
        url = template.format(q=urllib.parse.quote_plus(query), n=max(3, limit))
        payload = _get(url, timeout=8)
        parser = self._marginalia if name == "marginalia" else self._searx
        results: List[Evidence] = []
        for item in parser(payload)[:limit]:
            results.append(Evidence(title=item["title"], url=item["url"],
                                    text=item["snippet"] or item["title"],
                                    provider=self.key, license="web-index",
                                    snippet=item["snippet"]))
        return results

    def probe(self, settings: Optional[Dict] = None) -> Dict:
        """Which general-search backend actually answers, right now, one by one."""
        report = {"provider": self.key, "backends": [], "ok": False}
        for name, template in self.BACKENDS:
            try:
                found = self._one(name, template, "python list comprehension", 2)
            except Exception as exc:
                report["backends"].append({"backend": name, "ok": False,
                                           "error": str(exc)[:120]})
                continue
            report["backends"].append({"backend": name, "ok": bool(found),
                                       "results": len(found),
                                       "sample": found[0].url if found else ""})
            report["ok"] = report["ok"] or bool(found)
        return report

    def search(self, query: str, lang: str = "ar", limit: int = 3) -> List[Evidence]:
        from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED

        errors: List[str] = []
        pool = ThreadPoolExecutor(max_workers=len(self.BACKENDS))
        futures = {pool.submit(self._one, name, template, query, limit): name
                   for name, template in self.BACKENDS}
        pending = set(futures)
        try:
            while pending:
                done, pending = wait(pending, return_when=FIRST_COMPLETED, timeout=9)
                for future in done:
                    name = futures[future]
                    try:
                        found = future.result()
                    except Exception as exc:
                        errors.append(f"{name}: {str(exc)[:80]}")
                        continue
                    if found:
                        return found
                if not done:
                    break
        finally:
            for future in pending:
                future.cancel()
            pool.shutdown(wait=False)
        if errors:
            raise RuntimeError("; ".join(errors)[:200])
        return []


class MDNProvider(Provider):
    """Mozilla's own documentation search: official, keyless, no third party."""

    key = "mdn"
    name_ar = "توثيق MDN (Mozilla)"
    license = "CC-BY-SA-2.5"

    def search(self, query: str, lang: str = "ar", limit: int = 2) -> List[Evidence]:
        data = _json("https://developer.mozilla.org/api/v1/search?" + urllib.parse.urlencode({
            "q": query, "locale": "en-US"}))
        results: List[Evidence] = []
        for document in data.get("documents", [])[:limit]:
            summary = re.sub(r"<[^>]+>", " ", document.get("summary") or "")
            summary = re.sub(r"\s+", " ", summary).strip()
            if len(summary) < 80:
                continue
            results.append(Evidence(title=document.get("title", ""),
                                    url="https://developer.mozilla.org" + document.get("mdn_url", ""),
                                    text=clip(summary), provider=self.key,
                                    license=self.license, snippet=summary[:240]))
        return results


ALL_PROVIDERS: List[Provider] = [WikipediaProvider(), StackExchangeProvider(),
                                 MDNProvider(), GeneralWebProvider(), GeminiProvider()]


def provider_by_key(key: str) -> Optional[Provider]:
    for provider in ALL_PROVIDERS:
        if provider.key == key:
            return provider
    return None


def settings_from_db(conn: sqlite3.Connection) -> Dict:
    try:
        rows = conn.execute("SELECT key, value FROM settings").fetchall()
    except sqlite3.Error:
        return {}
    return {row["key"]: row["value"] for row in rows}


HEALTH_PREFIX = "provider_health:"
COOLDOWN_SECONDS = 600
FAILURES_BEFORE_COOLDOWN = 2


def health(conn: Optional[sqlite3.Connection], key: str) -> Dict:
    if conn is None:
        return {}
    try:
        row = conn.execute("SELECT value FROM settings WHERE key=?", (HEALTH_PREFIX + key,)).fetchone()
    except sqlite3.Error:
        return {}
    if row is None:
        return {}
    try:
        return json.loads(row["value"])
    except (json.JSONDecodeError, TypeError):
        return {}


def _save_health(conn: Optional[sqlite3.Connection], key: str, state: Dict) -> None:
    if conn is None:
        return
    try:
        conn.execute(
            "INSERT INTO settings(key, value) VALUES(?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (HEALTH_PREFIX + key, json.dumps(state)))
        conn.commit()
    except sqlite3.Error:
        pass


def is_cooling_down(conn: Optional[sqlite3.Connection], key: str) -> bool:
    state = health(conn, key)
    failed_at = state.get("failed_at") or 0
    if state.get("failures", 0) < FAILURES_BEFORE_COOLDOWN:
        return False
    return (time.time() - float(failed_at)) < COOLDOWN_SECONDS


def note_result(conn: Optional[sqlite3.Connection], key: str, *, ok: bool, detail: str = "") -> None:
    state = health(conn, key)
    if ok:
        state.update({"failures": 0, "last_ok": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
                      "last_error": ""})
    else:
        state.update({"failures": int(state.get("failures", 0)) + 1,
                      "failed_at": time.time(), "last_error": detail[:200]})
    _save_health(conn, key, state)


def probe_all(conn: Optional[sqlite3.Connection] = None) -> List[Dict]:
    settings = settings_from_db(conn) if conn is not None else {}
    report = []
    for provider in ALL_PROVIDERS:
        provider._settings = settings
        report.append(provider.probe(settings))
    return report
