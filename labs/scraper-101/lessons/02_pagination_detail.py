"""Lesson 2: follow "next" pages, open each detail page, store with dedupe.

New ideas:
- PAGINATION: list pages link to the next one ("next" button). Keep following
  it until there is no next link, or until your own limit (--max-pages).
  Always have a limit. A bug in "next" detection can loop forever.
- DETAIL PAGES: a list shows a summary. The full data (UPC, description,
  exact stock) is on each item's own page. That is 1 extra request per item,
  which is why delays and caching matter: 2 list pages = 40 detail pages.
- STORE + DEDUPE: save to SQLite with the URL as the unique key. "Upsert" =
  insert if new, update if the URL already exists. Run it twice: the row count
  stays the same, nothing duplicates. Job Copilot does the same with
  (source, external_id) in apps/api/app/ingest.py.
- CSV: an easy file to open in Excel / Numbers to eyeball the results.

Run:  .venv/bin/python lessons/02_pagination_detail.py --max-pages 2
"""

import argparse
from datetime import UTC, datetime

from scraper101.parsers import parse_book_detail, parse_book_list
from scraper101.polite import PoliteClient
from scraper101.store import connect, write_csv

START = "https://books.toscrape.com/"

SCHEMA = """
CREATE TABLE IF NOT EXISTS books (
    url          TEXT PRIMARY KEY,   -- the dedupe key: one row per book URL
    title        TEXT NOT NULL,
    price        REAL,
    rating       INTEGER,
    upc          TEXT,
    category     TEXT,
    stock_count  INTEGER,
    description  TEXT,
    first_seen   TEXT NOT NULL,
    last_seen    TEXT NOT NULL
)
"""

# ON CONFLICT(url) DO UPDATE = the "upsert". first_seen is kept from the first
# insert; everything else is refreshed.
UPSERT = """
INSERT INTO books (url, title, price, rating, upc, category, stock_count, description, first_seen, last_seen)
VALUES (:url, :title, :price, :rating, :upc, :category, :stock_count, :description, :now, :now)
ON CONFLICT(url) DO UPDATE SET
    title = excluded.title, price = excluded.price, rating = excluded.rating,
    upc = excluded.upc, category = excluded.category, stock_count = excluded.stock_count,
    description = excluded.description, last_seen = excluded.last_seen
"""


def crawl(client: PoliteClient, max_pages: int) -> list[dict]:
    books: list[dict] = []
    url: str | None = START
    pages = 0
    while url and pages < max_pages:
        listing = parse_book_list(client.get(url), url)
        pages += 1
        print(f"page {pages}: {len(listing['books'])} books")
        for b in listing["books"]:
            # Open the detail page. The list gave us the link.
            books.append(parse_book_detail(client.get(b["url"]), b["url"]))
        url = listing["next_url"]
    return books


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--max-pages", type=int, default=3)
    args = ap.parse_args()

    with PoliteClient() as client:
        books = crawl(client, args.max_pages)

    now = datetime.now(UTC).isoformat(timespec="seconds")
    db = connect("books.sqlite")
    db.execute(SCHEMA)
    before = db.execute("SELECT COUNT(*) FROM books").fetchone()[0]
    db.executemany(UPSERT, [{**b, "now": now} for b in books])
    db.commit()
    after = db.execute("SELECT COUNT(*) FROM books").fetchone()[0]
    db.close()

    csv_path = write_csv(books, "books.csv")
    print(f"\nScraped {len(books)} books.")
    print(f"SQLite rows before: {before}, after: {after} (new: {after - before}).")
    print("Run again: 'new' should be 0 because the URL is the unique key.")
    print(f"CSV: {csv_path}")
    sample = books[0] if books else None
    if sample:
        print(f"\nSample: {sample['title']} | {sample['category']} | UPC {sample['upc']} | "
              f"{sample['stock_count']} in stock")


if __name__ == "__main__":
    main()
