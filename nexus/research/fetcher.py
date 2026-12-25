"""HTTP fetching that respects robots.txt, rate limits and size limits.

Only public pages are fetched. There is no login, no cookie jar, no attempt to
get past a paywall or a protection system: if a page answers 401/403, NEXUS
records the refusal and moves on.
"""
from __future__ import annotations

import time
import urllib.error
import urllib.request
from dataclasses import dataclass
from typing import Dict, Optional
from urllib.parse import urlparse
from urllib.robotparser import RobotFileParser

from ..logging_setup import get_logger

log = get_logger("research.fetcher")


@dataclass
class FetchResult:
    url: str
    status: int
    body: bytes
    content_type: str = ""
    etag: str = ""
    last_modified: str = ""
    error: str = ""

    @property
    def ok(self) -> bool:
        return 200 <= self.status < 300 and not self.error

    def text(self, encoding: str = "utf-8") -> str:
        return self.body.decode(encoding, errors="replace")


class Fetcher:
    def __init__(self, *, user_agent: str, timeout: float = 20.0, max_bytes: int = 400_000,
                 min_delay: float = 1.0, respect_robots: bool = True):
        self.user_agent = user_agent
        self.timeout = timeout
        self.max_bytes = max_bytes
        self.min_delay = min_delay
        self.respect_robots = respect_robots
        self._robots: Dict[str, Optional[RobotFileParser]] = {}
        self._last_hit: Dict[str, float] = {}

    # -- robots -----------------------------------------------------------
    def robots_for(self, url: str) -> Optional[RobotFileParser]:
        parsed = urlparse(url)
        host = f"{parsed.scheme}://{parsed.netloc}"
        if host in self._robots:
            return self._robots[host]
        parser = RobotFileParser()
        parser.set_url(f"{host}/robots.txt")
        try:
            parser.read()
            self._robots[host] = parser
        except (urllib.error.URLError, OSError, ValueError) as exc:
            log.warning("robots.txt unavailable for %s (%s); treating as allowed", host, exc)
            self._robots[host] = None
        return self._robots[host]

    def allowed(self, url: str) -> bool:
        if not self.respect_robots:
            return True
        parser = self.robots_for(url)
        if parser is None:
            return True
        try:
            return parser.can_fetch(self.user_agent, url)
        except Exception:
            return True

    # -- rate limiting ----------------------------------------------------
    def _throttle(self, url: str) -> None:
        host = urlparse(url).netloc
        last = self._last_hit.get(host, 0.0)
        wait = self.min_delay - (time.time() - last)
        if wait > 0:
            time.sleep(wait)
        self._last_hit[host] = time.time()

    # -- fetch ------------------------------------------------------------
    def get(self, url: str, *, etag: str = "", last_modified: str = "") -> FetchResult:
        if not self.allowed(url):
            return FetchResult(url=url, status=0, body=b"", error="disallowed by robots.txt")
        self._throttle(url)
        headers = {"User-Agent": self.user_agent, "Accept": "text/html,application/xhtml+xml,text/plain"}
        if etag:
            headers["If-None-Match"] = etag
        if last_modified:
            headers["If-Modified-Since"] = last_modified
        request = urllib.request.Request(url, headers=headers)
        try:
            with urllib.request.urlopen(request, timeout=self.timeout) as resp:
                raw = resp.read(self.max_bytes + 1)
                truncated = len(raw) > self.max_bytes
                return FetchResult(
                    url=url, status=resp.status, body=raw[: self.max_bytes],
                    content_type=resp.headers.get("Content-Type", ""),
                    etag=resp.headers.get("ETag", ""),
                    last_modified=resp.headers.get("Last-Modified", ""),
                    error="truncated" if truncated else "",
                )
        except urllib.error.HTTPError as exc:
            if exc.code == 304:
                return FetchResult(url=url, status=304, body=b"", etag=etag,
                                   last_modified=last_modified, error="not modified")
            return FetchResult(url=url, status=exc.code, body=b"",
                               error=f"http {exc.code}")
        except (urllib.error.URLError, OSError, ValueError) as exc:
            return FetchResult(url=url, status=0, body=b"", error=str(exc)[:200])
