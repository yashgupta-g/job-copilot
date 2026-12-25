"""Lesson 4: pages drawn by JavaScript.

Site: https://quotes.toscrape.com/js/

Many modern sites send an almost empty HTML page, then JavaScript in the
browser builds the content. A plain HTTP scraper only gets the raw HTML, so
it sees no data. Three ways to deal with it, best first:

  A. Find the hidden data. The JS has to get its data from somewhere: either
     a <script> in the same page (this lesson) or a JSON API call (lesson 5).
     Read it directly. Fast, light, no browser.
  B. Call the site's JSON API (lesson 5).
  C. Run a real browser (headless Chrome via Playwright) that executes the
     JS, then read the finished page. Works everywhere, but it is 10 to 100x
     slower and heavier. Use only when A and B fail.

Run:  .venv/bin/python lessons/04_js_rendered.py
      .venv/bin/python lessons/04_js_rendered.py --browser   (needs Playwright, see README)
"""

import argparse

from scraper101.parsers import parse_inline_js_data, parse_quotes
from scraper101.polite import PoliteClient

URL = "https://quotes.toscrape.com/js/"


def with_browser() -> None:
    """Option C: headless Chromium via Playwright (optional extra)."""
    try:
        from playwright.sync_api import sync_playwright
    except ImportError:
        print("\n--browser: Playwright is not installed. Install with:")
        print("  uv pip install -e '.[browser]' && .venv/bin/playwright install chromium")
        return
    from scraper101.polite import USER_AGENT

    with sync_playwright() as p:
        browser = p.chromium.launch()  # headless by default
        page = browser.new_page(user_agent=USER_AGENT)  # still an honest name
        page.goto(URL)
        page.wait_for_selector("div.quote")  # wait until JS has drawn the quotes
        html = page.content()  # the page AFTER JavaScript ran
        browser.close()
    rendered = parse_quotes(html, URL)
    print(f"\n[C] headless browser: {len(rendered['quotes'])} quotes after JS ran "
          f"(first: {rendered['quotes'][0]['author']})")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--browser", action="store_true", help="also render with headless Chromium")
    args = ap.parse_args()

    with PoliteClient() as client:
        html = client.get(URL)

    # Try the lesson-1 way: CSS selectors on the raw HTML.
    naive = parse_quotes(html, URL)
    print(f"\nPlain HTML + CSS selectors: {len(naive['quotes'])} quotes found.")
    print("Zero, because div.quote is written by document.write() in the browser.")

    # Option A: the data sits in <script> var data = [...]; Read it as JSON.
    data = parse_inline_js_data(html)
    print(f"\n[A] hidden <script> data: {len(data)} quotes")
    for item in data[:3]:
        print(f"- {item['author']['name']}: {item['text'][:60]}...")
    print("\nTip: in Chrome, View source and Ctrl+F a word you see on screen. If it")
    print("is inside a <script>, this trick works.")

    if args.browser:
        with_browser()


if __name__ == "__main__":
    main()
