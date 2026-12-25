"""Parse functions: HTML or JSON text in, plain Python dicts out.

Why keep parsing separate from fetching?
- You can test parsing offline on saved pages (see tests/). No network needed.
- When the site changes its layout, only these functions break, and a failing
  test on a fresh saved page tells you exactly which field broke.
  (Commercial scrapers spend most of their time here: fixing selectors.)

How to find a selector: open the page in Chrome, right click the thing you
want, "Inspect". Look for a stable class or id near it, then write a CSS
selector like "article.product_pod h3 a".
"""

from __future__ import annotations

import json
import re
from urllib.parse import urljoin

from bs4 import BeautifulSoup

# books.toscrape.com writes ratings as a CSS class: <p class="star-rating Three">
RATING_WORDS = {"One": 1, "Two": 2, "Three": 3, "Four": 4, "Five": 5}


def _clean(text: str | None) -> str:
    """Collapse runs of spaces and newlines into one space."""
    return " ".join((text or "").split())


def _price(text: str) -> float:
    """'£51.77' -> 51.77 (keep only digits and the dot)."""
    return float(re.sub(r"[^\d.]", "", text))


def _rating(tag) -> int | None:
    if tag is None:
        return None
    for cls in tag.get("class", []):
        if cls in RATING_WORDS:
            return RATING_WORDS[cls]
    return None


# ---------------------------------------------------------------- books


def parse_book_list(html: str, page_url: str) -> dict:
    """A books.toscrape.com list page -> {"books": [...], "next_url": str|None}.

    page_url is needed because links on the page are relative
    ("catalogue/page-2.html"). urljoin turns them into full URLs.
    """
    soup = BeautifulSoup(html, "html.parser")
    books = []
    for card in soup.select("article.product_pod"):
        link = card.select_one("h3 a")
        books.append(
            {
                # The visible text is cut ("A Light in the ..."); the title
                # attribute has the full name. Always look for the full value.
                "title": link["title"],
                "url": urljoin(page_url, link["href"]),
                "price": _price(card.select_one("p.price_color").get_text()),
                "rating": _rating(card.select_one("p.star-rating")),
                "in_stock": "in stock" in _clean(card.select_one("p.availability").get_text()).lower(),
            }
        )
    nxt = soup.select_one("li.next a")
    return {"books": books, "next_url": urljoin(page_url, nxt["href"]) if nxt else None}


def parse_book_detail(html: str, page_url: str) -> dict:
    """A single book page -> more fields than the list shows."""
    soup = BeautifulSoup(html, "html.parser")
    main = soup.select_one("div.product_main")

    # The info table: <tr><th>UPC</th><td>a897...</td></tr>. Turn it into a dict.
    table = {_clean(tr.th.get_text()): _clean(tr.td.get_text()) for tr in soup.select("table.table tr")}

    # The description has no class of its own. It is the <p> right after
    # <div id="product_description">. "find_next_sibling" walks to it.
    desc_anchor = soup.select_one("#product_description")
    desc = desc_anchor.find_next_sibling("p") if desc_anchor else None

    # Breadcrumb: Home > Books > Poetry > A Light in the Attic. Category = 3rd item.
    crumbs = [_clean(a.get_text()) for a in soup.select("ul.breadcrumb li a")]

    stock_text = table.get("Availability", "")
    m = re.search(r"(\d+) available", stock_text)
    return {
        "url": page_url,
        "title": _clean(main.h1.get_text()),
        "price": _price(main.select_one("p.price_color").get_text()),
        "rating": _rating(main.select_one("p.star-rating")),
        "upc": table.get("UPC"),
        "category": crumbs[2] if len(crumbs) > 2 else None,
        "stock_count": int(m.group(1)) if m else 0,
        "description": _clean(desc.get_text()) if desc else "",
    }


# ---------------------------------------------------------------- quotes


def parse_quotes(html: str, page_url: str) -> dict:
    """A quotes.toscrape.com page -> {"quotes": [...], "next_url", "logged_in"}.

    When logged in, each quote also has a "(Goodreads page)" link. Logged-out
    pages do not have it, so goodreads is None there.
    """
    soup = BeautifulSoup(html, "html.parser")
    quotes = []
    for q in soup.select("div.quote"):
        goodreads = q.find("a", string=re.compile("Goodreads"))
        quotes.append(
            {
                "text": _clean(q.select_one("span.text").get_text()),
                "author": _clean(q.select_one("small.author").get_text()),
                "tags": [_clean(t.get_text()) for t in q.select("a.tag")],
                "goodreads": goodreads["href"] if goodreads else None,
            }
        )
    nxt = soup.select_one("li.next a")
    return {
        "quotes": quotes,
        "next_url": urljoin(page_url, nxt["href"]) if nxt else None,
        # A "Logout" link only shows when the session cookie is valid.
        "logged_in": soup.find("a", href="/logout") is not None,
    }


def parse_csrf_token(html: str) -> str:
    """Read the hidden <input name="csrf_token"> from the login form.

    CSRF token = a random value the server puts in the form and checks on POST.
    It proves the POST came from a form the server just served. A scraper must
    read it from the page and send it back, or the login fails.
    """
    soup = BeautifulSoup(html, "html.parser")
    field = soup.select_one("input[name=csrf_token]")
    if field is None:
        raise ValueError("no csrf_token field on the page")
    return field["value"]


def parse_inline_js_data(html: str) -> list[dict]:
    """quotes.toscrape.com/js hides its data in a <script>: `var data = [...];`

    The browser runs that script to draw the quotes. We don't need a browser:
    find the script text, cut out the [...] part with a regex, and parse it as
    JSON. Many real sites do the same (Next.js puts data in
    <script id="__NEXT_DATA__">, others in window.__INITIAL_STATE__).
    """
    soup = BeautifulSoup(html, "html.parser")
    for script in soup.find_all("script"):
        code = script.string or ""
        m = re.search(r"var\s+data\s*=\s*(\[.*?\]);\s*\n", code, re.S)
        if m:
            return json.loads(m.group(1))
    raise ValueError("no `var data = [...]` script found")
