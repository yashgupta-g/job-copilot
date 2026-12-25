"""Lesson 6: run on a schedule and detect what changed.

A scraper is rarely run once. It runs every few hours (cron, Celery beat) and
you want to know: what is NEW, what CHANGED, what is GONE since last time.

How:
- Each item has a stable KEY (here: the book URL).
- Each item gets a content HASH: sha1 of the fields you care about (price,
  stock, rating). Same fields = same hash. Any change = different hash.
- Compare this run with the saved state:
    key not saved before         -> new
    key saved, hash different    -> changed
    key saved, missing this run  -> gone
- Save the new state.

Job Copilot does exactly this for jobs: a posting missing from a company's
board is marked closed (apps/api/app/ingest.py, close="missing_from_company"),
and board jobs only close after 3 days unseen (close="stale") so one bad
fetch doesn't close everything.

The practice site never changes, so use --simulate to fake a change: it
bumps one price and hides one book before comparing.

Run:  .venv/bin/python lessons/06_change_tracking.py            (first run: all new)
      .venv/bin/python lessons/06_change_tracking.py            (second run: nothing changed)
      .venv/bin/python lessons/06_change_tracking.py --simulate (1 changed, 1 gone)
      .venv/bin/python lessons/06_change_tracking.py            (hidden book = new, price back = changed)
"""

import argparse
import hashlib
import json
from datetime import UTC, datetime

from scraper101.parsers import parse_book_list
from scraper101.polite import PoliteClient
from scraper101.store import connect

URL = "https://books.toscrape.com/"

SCHEMA = """
CREATE TABLE IF NOT EXISTS seen (
    key        TEXT PRIMARY KEY,
    hash       TEXT NOT NULL,
    data       TEXT NOT NULL,
    first_seen TEXT NOT NULL,
    last_seen  TEXT NOT NULL,
    gone_at    TEXT            -- set when the item disappears, cleared if it returns
)
"""


def content_hash(item: dict) -> str:
    """Hash only the fields that matter. sort_keys keeps the order stable."""
    watched = {k: item[k] for k in ("title", "price", "rating", "in_stock")}
    return hashlib.sha1(json.dumps(watched, sort_keys=True).encode()).hexdigest()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--simulate", action="store_true", help="fake one price change and one removal")
    args = ap.parse_args()

    # use_cache=False: change tracking needs the live page, not a saved copy.
    with PoliteClient() as client:
        items = parse_book_list(client.get(URL, use_cache=False), URL)["books"]

    if args.simulate:
        items[0] = {**items[0], "price": round(items[0]["price"] + 1.0, 2)}
        hidden = items.pop()
        print(f"[simulate] price of '{items[0]['title']}' +1.00, hid '{hidden['title']}'")

    now = datetime.now(UTC).isoformat(timespec="seconds")
    db = connect("tracking.sqlite")
    db.execute(SCHEMA)
    old = {r["key"]: r for r in db.execute("SELECT * FROM seen WHERE gone_at IS NULL")}

    new, changed, same = [], [], 0
    current_keys = set()
    for item in items:
        key, h = item["url"], content_hash(item)
        current_keys.add(key)
        prev = old.get(key)
        if prev is None:
            new.append(item["title"])
        elif prev["hash"] != h:
            before = json.loads(prev["data"])
            changed.append(f"{item['title']}: price {before['price']} -> {item['price']}")
        else:
            same += 1
        db.execute(
            """INSERT INTO seen (key, hash, data, first_seen, last_seen) VALUES (?, ?, ?, ?, ?)
               ON CONFLICT(key) DO UPDATE SET hash = excluded.hash, data = excluded.data,
                   last_seen = excluded.last_seen, gone_at = NULL""",
            (key, h, json.dumps(item), now, now),
        )

    gone = [k for k in old if k not in current_keys]
    # Safety rule (same as Job Copilot): if a run returns nothing, it is more
    # likely a broken fetch than "everything was deleted". Close nothing.
    if items:
        db.executemany("UPDATE seen SET gone_at = ? WHERE key = ?", [(now, k) for k in gone])
    db.commit()
    db.close()

    print(f"\nnew: {len(new)}  changed: {len(changed)}  unchanged: {same}  gone: {len(gone)}")
    for line in changed:
        print(f"  changed: {line}")
    for k in gone:
        print(f"  gone:    {k}")
    if new and len(new) <= 3:
        for t in new:
            print(f"  new:     {t}")


if __name__ == "__main__":
    main()
