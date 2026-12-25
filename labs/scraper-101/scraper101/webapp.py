"""Web UI for the lab: run lessons, watch output live, read code, see saved data.

Built on Python's own http.server, so no extra installs. Listens on
127.0.0.1 only (your machine), never on the network.

Run:  .venv/bin/python -m scraper101.webapp      then open http://localhost:3020

Safety: the UI can only run the 6 lesson files with fixed options, and the
selector playground only fetches the two practice sites, through the same
PoliteClient (robots.txt, 1 s delay, cache) the lessons use.
"""

from __future__ import annotations

import argparse
import ast
import json
import shutil
import sqlite3
import subprocess
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

import httpx
from bs4 import BeautifulSoup

from scraper101 import LAB_DIR, OUT_DIR
from scraper101.polite import PoliteClient, RobotsDisallowed

STATIC_DIR = LAB_DIR / "scraper101" / "static"
PRACTICE_HOSTS = {"books.toscrape.com", "quotes.toscrape.com"}
MAX_MATCHES = 50

# Each lesson: file, short name, options the UI may pass, and things to try.
LESSONS = [
    {
        "id": 1,
        "file": "lessons/01_static_list.py",
        "short": "Static page",
        "site": "https://books.toscrape.com/",
        "options": [],
        "try": [
            "Run it. You get 20 books from 1 request.",
            "Run it again. The [http] lines now say cache: no request went to the site.",
            "Open the Playground, paste the site URL and try the selector article.product_pod h3 a.",
        ],
    },
    {
        "id": 2,
        "file": "lessons/02_pagination_detail.py",
        "short": "Pages + detail + save",
        "site": "https://books.toscrape.com/",
        "options": [
            {"name": "max_pages", "flag": "--max-pages", "type": "number", "min": 1, "max": 5,
             "default": 2, "label": "List pages to follow (each = 20 detail pages)"},
        ],
        "try": [
            "Run with 2 pages: 2 list pages + 40 detail pages, about 45 s with the 1 s delay.",
            "Run again: 0 network requests (cache) and 0 new rows (the URL is the unique key).",
            "Open the Saved data tab to see the rows in books.sqlite.",
        ],
    },
    {
        "id": 3,
        "file": "lessons/03_login_session.py",
        "short": "Login + session",
        "site": "https://quotes.toscrape.com/login",
        "options": [],
        "try": [
            "Watch the order: GET form, read csrf_token, POST, land on / logged in.",
            "Compare Goodreads links: 0 logged out, 10 logged in.",
            "Read the comment at the bottom of the code: why this does not carry over to LinkedIn.",
        ],
    },
    {
        "id": 4,
        "file": "lessons/04_js_rendered.py",
        "short": "JavaScript pages",
        "site": "https://quotes.toscrape.com/js/",
        "options": [
            {"name": "browser", "flag": "--browser", "type": "bool", "default": False,
             "label": "Also render with headless Chrome (needs Playwright installed)"},
        ],
        "try": [
            "Plain selectors find 0 quotes, the hidden <script> data gives 10.",
            "In the Playground, fetch https://quotes.toscrape.com/js/ and try div.quote (0), then script (the data).",
        ],
    },
    {
        "id": 5,
        "file": "lessons/05_hidden_api.py",
        "short": "Hidden JSON API",
        "site": "https://quotes.toscrape.com/scroll",
        "options": [],
        "try": [
            "Open the site in Chrome, F12, Network tab, Fetch/XHR, then scroll: see api/quotes?page=2.",
            "Run it: 100 quotes from 10 API pages, no HTML parsing at all.",
        ],
    },
    {
        "id": 6,
        "file": "lessons/06_change_tracking.py",
        "short": "Change tracking",
        "site": "https://books.toscrape.com/",
        "options": [
            {"name": "simulate", "flag": "--simulate", "type": "bool", "default": False,
             "label": "Simulate a change (bump 1 price, hide 1 book)"},
        ],
        "try": [
            "Run 1: 20 new. Run 2: nothing changed.",
            "Tick Simulate and run: 1 changed, 1 gone.",
            "Untick and run: the hidden book comes back as new, the price goes back = changed.",
            "Reset tracking (Saved data tab) to start over.",
        ],
    },
]
LESSON_BY_ID = {item["id"]: item for item in LESSONS}

# Files the Code view may show. Nothing else on disk is readable.
SOURCE_FILES = [item["file"] for item in LESSONS] + [
    "scraper101/polite.py",
    "scraper101/parsers.py",
    "scraper101/store.py",
]

_run_lock = threading.Lock()  # one lesson run at a time
_fetch_lock = threading.Lock()  # one playground fetch at a time
_client: PoliteClient | None = None


def lesson_info(item: dict) -> dict:
    """Title + explanation come from the lesson file's own docstring."""
    src = (LAB_DIR / item["file"]).read_text(encoding="utf-8")
    doc = ast.get_docstring(ast.parse(src)) or ""
    lines = doc.splitlines()
    title = lines[0] if lines else item["file"]
    body = "\n".join(lines[1:]).strip()
    # The "Run:" block is for the terminal; the UI has its own Run button.
    if "\nRun:" in "\n" + body:
        body = body[: ("\n" + body).index("\nRun:")].rstrip()
    return {**item, "title": title, "doc": body}


def build_command(item: dict, query: dict[str, list[str]]) -> list[str]:
    """Turn UI options into a fixed argv. Unknown options are ignored."""
    cmd = [sys.executable, "-u", str(LAB_DIR / item["file"])]
    for opt in item["options"]:
        raw = (query.get(opt["name"]) or [""])[0]
        if opt["type"] == "bool" and raw in ("1", "true", "on"):
            cmd.append(opt["flag"])
        elif opt["type"] == "number" and raw:
            try:
                n = int(raw)
            except ValueError:
                continue
            n = max(opt["min"], min(opt["max"], n))
            cmd += [opt["flag"], str(n)]
    return cmd


def read_table(db_name: str, sql: str) -> dict:
    p = OUT_DIR / db_name
    if not p.exists():
        return {"exists": False, "rows": []}
    db = sqlite3.connect(p)
    db.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in db.execute(sql)]
    except sqlite3.OperationalError:  # table not created yet
        rows = []
    finally:
        db.close()
    return {"exists": True, "rows": rows}


def saved_data() -> dict:
    books = read_table(
        "books.sqlite",
        "SELECT title, price, rating, category, stock_count, upc, url, first_seen, last_seen "
        "FROM books ORDER BY title",
    )
    tracking = read_table(
        "tracking.sqlite",
        "SELECT key, data, first_seen, last_seen, gone_at FROM seen ORDER BY gone_at IS NULL, last_seen DESC",
    )
    for r in tracking["rows"]:
        data = json.loads(r.pop("data"))
        r["title"] = data.get("title")
        r["price"] = data.get("price")
    cache_dir = LAB_DIR / ".cache"
    cache_files = list(cache_dir.glob("*.html")) if cache_dir.exists() else []
    return {
        "books": books,
        "tracking": tracking,
        "cache": {"pages": len(cache_files), "bytes": sum(f.stat().st_size for f in cache_files)},
    }


def reset(what: str) -> str:
    if what == "cache":
        shutil.rmtree(LAB_DIR / ".cache", ignore_errors=True)
        return "Cache cleared. The next run fetches every page again."
    if what in ("books", "tracking"):
        (OUT_DIR / f"{what}.sqlite").unlink(missing_ok=True)
        if what == "books":
            (OUT_DIR / "books.csv").unlink(missing_ok=True)
        return f"{what}.sqlite deleted."
    raise ValueError("unknown reset target")


def try_selector(url: str, selector: str, attr: str) -> dict:
    """Playground: fetch a practice page (cached) and run a CSS selector on it."""
    global _client
    parts = urlsplit(url)
    if parts.scheme not in ("http", "https") or parts.hostname not in PRACTICE_HOSTS:
        raise ValueError("Only books.toscrape.com and quotes.toscrape.com are allowed here.")
    with _fetch_lock:
        if _client is None:
            _client = PoliteClient(verbose=False)
        before_net = _client.network_requests
        html = _client.get(url)
        from_cache = _client.network_requests == before_net
    soup = BeautifulSoup(html, "html.parser")
    try:
        found = soup.select(selector) if selector.strip() else []
    except Exception as e:  # soupsieve raises on bad selector syntax
        raise ValueError(f"Bad selector: {e}") from e
    matches = []
    for tag in found[:MAX_MATCHES]:
        outer = str(tag)
        matches.append({
            "text": " ".join(tag.get_text(" ").split())[:300],
            "attr": tag.get(attr) if attr else None,
            "html": outer[:600] + (" ..." if len(outer) > 600 else ""),
        })
    return {
        "url": url,
        "from_cache": from_cache,
        "html_bytes": len(html.encode()),
        "count": len(found),
        "shown": len(matches),
        "matches": matches,
    }


class Handler(BaseHTTPRequestHandler):
    server_version = "scraper101"

    def log_message(self, fmt, *args):  # quieter terminal: only errors
        if args and str(args[1]).startswith(("4", "5")):
            super().log_message(fmt, *args)

    # ---------- helpers ----------

    def send_json(self, data, status: int = 200) -> None:
        body = json.dumps(data).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def send_error_json(self, status: int, message: str) -> None:
        self.send_json({"error": message}, status)

    def read_json(self) -> dict:
        n = int(self.headers.get("Content-Length") or 0)
        if n > 100_000:
            raise ValueError("body too large")
        return json.loads(self.rfile.read(n) or b"{}")

    def send_static(self, name: str) -> None:
        types = {".html": "text/html", ".css": "text/css", ".js": "text/javascript"}
        p = (STATIC_DIR / name).resolve()
        if p.parent != STATIC_DIR.resolve() or not p.is_file() or p.suffix not in types:
            self.send_error_json(404, "not found")
            return
        body = p.read_bytes()
        self.send_response(200)
        self.send_header("Content-Type", types[p.suffix] + "; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(body)

    # ---------- routes ----------

    def do_GET(self) -> None:
        parts = urlsplit(self.path)
        query = parse_qs(parts.query)
        route = parts.path
        if route == "/":
            self.send_static("index.html")
        elif route.startswith("/static/"):
            self.send_static(route.removeprefix("/static/"))
        elif route == "/api/lessons":
            self.send_json([lesson_info(item) for item in LESSONS])
        elif route == "/api/source":
            name = (query.get("file") or [""])[0]
            if name not in SOURCE_FILES:
                self.send_error_json(404, "not a lab file")
                return
            self.send_json({"file": name, "code": (LAB_DIR / name).read_text(encoding="utf-8")})
        elif route == "/api/data":
            self.send_json(saved_data())
        elif route == "/api/run":
            self.stream_run(query)
        else:
            self.send_error_json(404, "not found")

    def do_POST(self) -> None:
        route = urlsplit(self.path).path
        try:
            body = self.read_json()
            if route == "/api/reset":
                self.send_json({"message": reset(str(body.get("what", "")))})
            elif route == "/api/try":
                self.send_json(try_selector(
                    str(body.get("url", "")).strip(),
                    str(body.get("selector", "")),
                    str(body.get("attr", "")).strip(),
                ))
            else:
                self.send_error_json(404, "not found")
        except RobotsDisallowed as e:
            self.send_error_json(403, str(e))
        except (ValueError, json.JSONDecodeError) as e:
            self.send_error_json(400, str(e))
        except httpx.HTTPError as e:  # network errors in the playground
            self.send_error_json(502, f"{type(e).__name__}: {e}")

    # ---------- live lesson output (Server-Sent Events) ----------

    def stream_run(self, query: dict[str, list[str]]) -> None:
        try:
            item = LESSON_BY_ID[int((query.get("lesson") or ["0"])[0])]
        except (ValueError, KeyError):
            self.send_error_json(404, "unknown lesson")
            return
        if not _run_lock.acquire(blocking=False):
            self.send_error_json(409, "Another lesson is running. Wait for it or stop it.")
            return
        proc = None
        try:
            cmd = build_command(item, query)
            self.send_response(200)
            self.send_header("Content-Type", "text/event-stream")
            self.send_header("Cache-Control", "no-store")
            self.end_headers()

            def event(name: str, data) -> None:
                self.wfile.write(f"event: {name}\ndata: {json.dumps(data)}\n\n".encode())
                self.wfile.flush()

            shown = ["python", item["file"], *cmd[3:]]
            event("start", {"command": " ".join(shown)})
            started = time.monotonic()
            proc = subprocess.Popen(
                cmd, cwd=LAB_DIR, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                text=True, bufsize=1,
            )
            assert proc.stdout is not None
            for line in proc.stdout:
                event("line", line.rstrip("\n"))
            code = proc.wait()
            event("done", {"code": code, "seconds": round(time.monotonic() - started, 1)})
        except (BrokenPipeError, ConnectionResetError):
            pass  # the browser closed the stream (Stop button): kill the lesson below
        finally:
            if proc and proc.poll() is None:
                proc.kill()
                proc.wait()
            _run_lock.release()


def main() -> None:
    ap = argparse.ArgumentParser(description="Scraper 101 web UI")
    ap.add_argument("--port", type=int, default=3020)
    args = ap.parse_args()
    server = ThreadingHTTPServer(("127.0.0.1", args.port), Handler)
    server.daemon_threads = True
    print(f"Scraper 101 lab: http://localhost:{args.port}  (Ctrl+C to stop)")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
        if _client:
            _client.close()


if __name__ == "__main__":
    main()
