"""Lesson 5: find the JSON API behind an infinite-scroll page.

Site: https://quotes.toscrape.com/scroll

The page loads more quotes as you scroll. Where do they come from? Find out
with Chrome DevTools:
  1. Open the page, press F12 (or Cmd+Option+I), go to the "Network" tab.
  2. Click the "Fetch/XHR" filter, so you only see data calls.
  3. Scroll down. A new row appears: api/quotes?page=2
  4. Click it, open "Response": clean JSON with has_next, page, quotes.

Now skip the HTML completely and call that URL yourself. This is how most
"scraper APIs" really work: they reverse-engineer the site's own JSON calls.
JSON is far easier and steadier to parse than HTML.

Job Copilot does the same with public, documented job APIs: Greenhouse,
Lever, Ashby (apps/api/app/sources/*.py). Documented APIs are the best case:
the site wants you to use them.

Run:  .venv/bin/python lessons/05_hidden_api.py
"""

from scraper101.polite import PoliteClient

API = "https://quotes.toscrape.com/api/quotes?page={n}"
MAX_PAGES = 20  # safety limit, in case has_next never turns false


def main() -> None:
    quotes = []
    n = 1
    with PoliteClient() as client:
        while n <= MAX_PAGES:
            data = client.get_json(API.format(n=n))
            quotes.extend(data["quotes"])
            print(f"page {data['page']}: {len(data['quotes'])} quotes, has_next={data['has_next']}")
            if not data["has_next"]:
                break
            n += 1

    authors = {q["author"]["name"] for q in quotes}
    tags = {t for q in quotes for t in q["tags"]}
    print(f"\nTotal: {len(quotes)} quotes, {len(authors)} authors, {len(tags)} tags, {n} API pages.")
    print("Notice: the API even gives goodreads_link, which the HTML only shows when logged in.")
    print(f"Example: {quotes[0]['author']['name']} -> {quotes[0]['author']['goodreads_link']}")


if __name__ == "__main__":
    main()
