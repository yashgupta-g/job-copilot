"""Lesson 3: log in with a session, then scrape what only members see.

Site: https://quotes.toscrape.com/login. It is a practice site: any username
and password work. We use demo / demo. NEVER point this at a real site with a
real or fake account (see the bottom of this file and the README).

How a login works under the hood:
  1. GET the login page. The form has a hidden field csrf_token (a random
     value). The server also sets a session cookie.
  2. POST username + password + csrf_token back to the form's URL, with the
     same cookie. The server checks the token matches the cookie's session.
  3. The server answers with a redirect and marks the session as logged in.
  4. Every later request sends the cookie, so the server knows it is you.

httpx.Client (inside PoliteClient) is a "cookie jar": it stores cookies from
responses and sends them back automatically. That is all a "session" is.

Logged-in pages depend on who you are, so we fetch them with use_cache=False.

Run:  .venv/bin/python lessons/03_login_session.py
"""

from scraper101.parsers import parse_csrf_token, parse_quotes
from scraper101.polite import PoliteClient

BASE = "https://quotes.toscrape.com"


def main() -> None:
    with PoliteClient() as client:
        # Before login: Goodreads links are hidden.
        before = parse_quotes(client.get(BASE + "/", use_cache=False), BASE + "/")
        with_link = sum(1 for q in before["quotes"] if q["goodreads"])
        print(f"logged out: logged_in={before['logged_in']}, quotes with Goodreads link: {with_link}")

        # Step 1: GET the form and read the hidden token.
        form_html = client.get(BASE + "/login", use_cache=False)
        token = parse_csrf_token(form_html)
        print(f"csrf_token read from form: {token[:12]}... (cookies now: {list(client.http.cookies.keys())})")

        # Step 2 + 3: POST the form. httpx follows the redirect for us.
        resp = client.post(BASE + "/login", {"csrf_token": token, "username": "demo", "password": "demo"})
        print(f"after POST: landed on {resp.url}")

        # Step 4: the cookie jar now carries the logged-in session.
        page = parse_quotes(resp.text, str(resp.url))
        if not page["logged_in"]:
            raise SystemExit("Login failed: no Logout link on the page.")
        with_link = [q for q in page["quotes"] if q["goodreads"]]
        print(f"logged in:  logged_in={page['logged_in']}, quotes with Goodreads link: {len(with_link)}\n")
        for q in with_link[:3]:
            print(f"- {q['author']}: {q['goodreads']}")

        # Page 2 also works: the session cookie goes with every request.
        page2 = parse_quotes(client.get(BASE + "/page/2/", use_cache=False), BASE + "/page/2/")
        print(f"\npage 2 still logged in: {page2['logged_in']} ({len(page2['quotes'])} quotes)")


# Why this does NOT carry over to LinkedIn / Naukri (read before you try):
#
# - Real sites add much more than a CSRF token: 2FA codes, "new device"
#   emails, captchas, browser fingerprint checks, and risk scores based on
#   how fast and how much you browse.
# - A bot session behaves unlike a human: too regular, too fast, too many
#   profiles. Detection flags it and the account gets restricted or banned.
# - LinkedIn's User Agreement bans bots/scrapers AND fake accounts. A "dummy
#   account" is itself a fake account, so it breaks the rules before the first
#   scrape. LinkedIn sued Proxycurl (Jan 2025) over exactly this: fake accounts
#   plus scraping. Proxycurl shut down (July 2025).
# - The same code would also mean storing that account's password, which the
#   Job Copilot project rules forbid.
#
# So the skill you learn here (sessions, cookies, CSRF) is real and useful on
# sites you own or that allow it. The target choice is what makes it OK or not.

if __name__ == "__main__":
    main()
