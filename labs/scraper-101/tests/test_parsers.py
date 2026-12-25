"""Offline tests: parse saved pages from tests/fixtures. No network.

If the site changes its layout, save a fresh copy of the page into fixtures/
and these tests tell you which field broke.
"""

import json
from pathlib import Path

from scraper101.parsers import (
    parse_book_detail,
    parse_book_list,
    parse_csrf_token,
    parse_inline_js_data,
    parse_quotes,
)
from scraper101.polite import PoliteClient

FX = Path(__file__).parent / "fixtures"


def read(name: str) -> str:
    return (FX / name).read_text(encoding="utf-8")


def test_book_list():
    page = parse_book_list(read("books_list.html"), "https://books.toscrape.com/")
    assert len(page["books"]) == 20
    first = page["books"][0]
    assert first == {
        "title": "A Light in the Attic",  # full title, not the cut "A Light in the ..."
        "url": "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html",
        "price": 51.77,
        "rating": 3,
        "in_stock": True,
    }
    assert page["next_url"] == "https://books.toscrape.com/catalogue/page-2.html"


def test_book_detail():
    url = "https://books.toscrape.com/catalogue/a-light-in-the-attic_1000/index.html"
    book = parse_book_detail(read("book_detail.html"), url)
    assert book["title"] == "A Light in the Attic"
    assert book["upc"] == "a897fe39b1053632"
    assert book["category"] == "Poetry"
    assert book["stock_count"] == 22
    assert book["rating"] == 3
    assert book["description"].startswith("It's hard to imagine")


def test_quotes_logged_out_vs_in():
    out = parse_quotes(read("quotes.html"), "https://quotes.toscrape.com/")
    assert len(out["quotes"]) == 10
    assert out["logged_in"] is False
    assert all(q["goodreads"] is None for q in out["quotes"])
    assert out["quotes"][0]["author"] == "Albert Einstein"
    assert out["quotes"][0]["tags"] == ["change", "deep-thoughts", "thinking", "world"]
    assert out["next_url"] == "https://quotes.toscrape.com/page/2/"

    inn = parse_quotes(read("quotes_logged_in.html"), "https://quotes.toscrape.com/")
    assert inn["logged_in"] is True
    assert inn["quotes"][0]["goodreads"] == "http://goodreads.com/author/show/9810.Albert_Einstein"


def test_csrf_token():
    token = parse_csrf_token(read("login.html"))
    assert len(token) > 20 and token.isalnum()


def test_inline_js_data():
    html = read("quotes_js.html")
    # Plain selectors see nothing: the quotes are drawn by JavaScript.
    assert parse_quotes(html, "https://quotes.toscrape.com/js/")["quotes"] == []
    data = parse_inline_js_data(html)
    assert len(data) == 10
    assert data[0]["author"]["name"] == "Albert Einstein"


def test_api_fixture_shape():
    data = json.loads(read("api_page1.json"))
    assert data["has_next"] is True and data["page"] == 1
    assert len(data["quotes"]) == 10


def test_backoff_honors_retry_after():
    assert PoliteClient._backoff(0, "7") == 7
    assert PoliteClient._backoff(0, None) == 1
    assert PoliteClient._backoff(3, None) == 8
    assert PoliteClient._backoff(10, "999") == 60  # capped
