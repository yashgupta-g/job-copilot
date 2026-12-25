"""Lesson 1: scrape one static list page.

Site: https://books.toscrape.com (a fake book shop made for scraping practice).

What a scraper does at its core, in 3 steps:
  1. FETCH: send an HTTP GET, get back the HTML text (same text you see with
     "View page source" in Chrome).
  2. PARSE: load the HTML into a tree (BeautifulSoup) and pick out the parts
     you want with CSS selectors, e.g. "article.product_pod h3 a".
  3. OUTPUT: turn it into plain data (dicts) you can print or save.

"Static" means the data is already inside the HTML the server sends. No
JavaScript needed. Check this first on any site: View source, Ctrl+F for a
value you see on screen. If it is there, plain HTTP is enough.

Run:  .venv/bin/python lessons/01_static_list.py
"""

from scraper101.parsers import parse_book_list
from scraper101.polite import PoliteClient

URL = "https://books.toscrape.com/"


def main() -> None:
    with PoliteClient() as client:
        # Step 1: fetch. PoliteClient checks robots.txt first, waits its turn,
        # and caches the page so a re-run does not hit the site again.
        html = client.get(URL)

        # Step 2: parse. See scraper101/parsers.py: parse_book_list for the
        # selectors and why each one was picked.
        page = parse_book_list(html, URL)

    # Step 3: output.
    books = page["books"]
    print(f"\nFound {len(books)} books on the first page:\n")
    print(f"{'Title':<45} {'Price':>7}  Stars  Stock")
    for b in books:
        stock = "yes" if b["in_stock"] else "no"
        print(f"{b['title'][:45]:<45} {b['price']:>7.2f}  {b['rating']}      {stock}")
    print(f"\nNext page link: {page['next_url']}")
    print("Lesson 2 follows that link and opens each book's own page.")


if __name__ == "__main__":
    main()
