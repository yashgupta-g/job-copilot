"""A small, polite HTTP client shared by every lesson.

"Polite" means the scraper behaves like a good guest on someone else's server:

1. Honest name. The User-Agent header says who we are. We do not pretend to be
   Chrome. A site owner reading their logs can see "scraper-101 learning lab".
2. robots.txt. Before fetching a URL we ask the site's robots.txt whether our
   bot may fetch that path. If the answer is no, we stop (raise an error).
3. Slow down. We wait a fixed delay (default 1 second) between real network
   requests, so we never hammer the server.
4. Back off when told. HTTP 429 means "too many requests". 5xx means the
   server is struggling. We retry a few times and wait longer each time
   (1 s, 2 s, 4 s ...). If the server sends a Retry-After header we obey it.
5. Cache. A GET we already did is saved on disk. Re-running a lesson reads the
   saved copy instead of hitting the site again. That is kinder to the site and
   faster for you while you experiment with parsing code.

Nothing here hides the bot: no proxy rotation, no fake browser fingerprints,
no captcha solving. Those are the tools people use to dodge a site's "no",
and this lab is about doing it the honest way.
"""

from __future__ import annotations

import hashlib
import json
import time
from pathlib import Path
from urllib.parse import urlsplit
from urllib.robotparser import RobotFileParser

import httpx

from scraper101 import LAB_DIR

USER_AGENT = "scraper-101 learning lab (practice sites only)"
RETRY_STATUS = {429, 500, 502, 503, 504}


class RobotsDisallowed(Exception):
    """robots.txt says this bot must not fetch this URL."""


class PoliteClient:
    """Wraps httpx.Client with robots.txt, delay, retries and a disk cache.

    httpx.Client is a "session": it keeps cookies between requests. That is how
    a login works (lesson 3): the server sets a cookie after login and the
    client sends it back on every later request.
    """

    def __init__(
        self,
        delay: float = 1.0,
        max_retries: int = 3,
        cache_dir: Path | None = None,
        cache_ttl: float = 24 * 3600,
        verbose: bool = True,
    ) -> None:
        self.delay = delay
        self.max_retries = max_retries
        self.cache_dir = cache_dir or (LAB_DIR / ".cache")
        self.cache_ttl = cache_ttl
        self.verbose = verbose
        self.network_requests = 0  # how many times we really hit a server
        self.cache_hits = 0
        self._last_request = 0.0
        self._robots: dict[str, RobotFileParser] = {}
        self.http = httpx.Client(
            headers={"User-Agent": USER_AGENT},
            follow_redirects=True,
            timeout=20,
        )

    # ---------- public API ----------

    def get(self, url: str, *, use_cache: bool = True) -> str:
        """GET a URL and return the body text.

        Set use_cache=False for pages that depend on who you are (logged in)
        or when you need fresh data (change tracking, lesson 6).
        """
        if use_cache:
            cached = self._cache_read(url)
            if cached is not None:
                self.cache_hits += 1
                self._log(f"cache  {url}")
                return cached
        self._check_robots(url)
        resp = self._send("GET", url)
        if use_cache and resp.status_code == 200:
            self._cache_write(url, resp.text)
        return resp.text

    def get_json(self, url: str, *, use_cache: bool = True):
        return json.loads(self.get(url, use_cache=use_cache))

    def post(self, url: str, data: dict) -> httpx.Response:
        """POST a form. Never cached (a POST changes something on the server)."""
        self._check_robots(url)
        return self._send("POST", url, data=data)

    def close(self) -> None:
        self.http.close()

    def __enter__(self) -> PoliteClient:
        return self

    def __exit__(self, *exc) -> None:
        self.close()
        self._log(f"done: {self.network_requests} network requests, {self.cache_hits} cache hits")

    # ---------- robots.txt ----------

    def _check_robots(self, url: str) -> None:
        parts = urlsplit(url)
        origin = f"{parts.scheme}://{parts.netloc}"
        parser = self._robots.get(origin)
        if parser is None:
            parser = self._load_robots(origin)
            self._robots[origin] = parser
        if not parser.can_fetch(USER_AGENT, url):
            raise RobotsDisallowed(f"robots.txt of {origin} disallows {url}")

    def _load_robots(self, origin: str) -> RobotFileParser:
        """Fetch and parse /robots.txt once per site.

        Same rules as Python's own RobotFileParser.read():
        - 200: follow the rules in the file
        - 401 / 403: the site hides robots.txt, treat it as "disallow all"
        - other 4xx (like 404): no robots.txt, everything is allowed
        - 5xx or network error: we can't know, so be careful and stop
        """
        robots_url = f"{origin}/robots.txt"
        parser = RobotFileParser(robots_url)
        resp = self._send("GET", robots_url, check=False)
        if resp.status_code == 200:
            parser.parse(resp.text.splitlines())
        elif resp.status_code in (401, 403):
            parser.disallow_all = True
        elif 400 <= resp.status_code < 500:
            parser.allow_all = True
        else:
            raise RobotsDisallowed(f"could not read {robots_url} (HTTP {resp.status_code})")
        self._log(f"robots {robots_url} -> HTTP {resp.status_code}")
        return parser

    # ---------- network with delay + retries ----------

    def _send(self, method: str, url: str, *, check: bool = True, **kw) -> httpx.Response:
        """check=False returns 4xx / 5xx responses instead of raising."""
        attempts = self.max_retries + 1
        for attempt in range(attempts):
            self._wait_turn()
            self.network_requests += 1
            try:
                resp = self.http.request(method, url, **kw)
            except httpx.TransportError as e:  # DNS, timeout, connection reset
                if attempt == attempts - 1:
                    raise
                wait = self._backoff(attempt, None)
                self._log(f"error  {url}: {e!r}, retry in {wait:.0f}s")
                time.sleep(wait)
                continue
            self._log(f"{method:<6} {url} -> {resp.status_code}")
            if resp.status_code in RETRY_STATUS and attempt < attempts - 1:
                wait = self._backoff(attempt, resp.headers.get("Retry-After"))
                self._log(f"         server said {resp.status_code}, waiting {wait:.0f}s")
                time.sleep(wait)
                continue
            if check:
                resp.raise_for_status()
            return resp
        raise RuntimeError("unreachable")

    def _wait_turn(self) -> None:
        """Sleep so two real requests are at least `delay` seconds apart."""
        gap = time.monotonic() - self._last_request
        if gap < self.delay:
            time.sleep(self.delay - gap)
        self._last_request = time.monotonic()

    @staticmethod
    def _backoff(attempt: int, retry_after: str | None) -> float:
        """Exponential backoff: 1, 2, 4, 8 ... seconds, capped at 60.

        Retry-After can be seconds ("30") or a date. We use it when it is a
        number, else fall back to our own schedule.
        """
        if retry_after and retry_after.strip().isdigit():
            return min(float(retry_after), 60.0)
        return min(2.0**attempt, 60.0)

    # ---------- disk cache ----------

    def _cache_path(self, url: str) -> Path:
        return self.cache_dir / (hashlib.sha1(url.encode()).hexdigest() + ".html")

    def _cache_read(self, url: str) -> str | None:
        p = self._cache_path(url)
        if p.exists() and time.time() - p.stat().st_mtime < self.cache_ttl:
            return p.read_text(encoding="utf-8")
        return None

    def _cache_write(self, url: str, body: str) -> None:
        self.cache_dir.mkdir(parents=True, exist_ok=True)
        self._cache_path(url).write_text(body, encoding="utf-8")

    def _log(self, msg: str) -> None:
        if self.verbose:
            print(f"  [http] {msg}")
