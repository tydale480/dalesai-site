#!/usr/bin/env python3
"""Tell Bing and other search engines which pages changed, right after a publish.

Uses IndexNow (https://www.indexnow.org), a free way for a website to say "these
pages are new, changed or gone". Bing, Yandex, Naver, Seznam, Yep and Amazon share
the news with each other. Google doesn't take part; it reads sitemap.xml. A search
engine still decides by itself when it comes and what it keeps.

The deploy workflow runs it in two halves:

    prepare   before the upload. Compares the new pages with the live ones, notes
              which addresses changed, and adds the key file to the build.
    send      after the upload. Waits until the new pages are online, then sends
              the list.

Only a change in what a page says counts: its words, title, description, facts for
search engines, links and picture descriptions. A change in looks or scripts doesn't.
Only addresses in sitemap.xml are sent. The first time (no key file on the live site
yet) all of them are.

The key file proves that the list comes from the site itself. IndexNow asks to keep
its name between the site and the search engines, so it isn't in this repository: it
is worked out from the Cloudflare account number that GitHub already keeps secret for
the upload. The number can't be worked out from the key.

Usage:
    CLOUDFLARE_ACCOUNT_ID=... python3 tools/indexnow.py prepare --dist dist --plan FILE
    python3 tools/indexnow.py send --dist dist --plan FILE

Standard library only. Python 3.10 or newer.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from html.parser import HTMLParser
from pathlib import Path

SITE_URL = "https://dalesai.com"
# Cloudflare's own address of the live site. The same pages, exactly as they were built: on
# dalesai.com Cloudflare hides email addresses from robots, so every page would look changed.
LIVE_URL = "https://dalesai.pages.dev"
API_URL = "https://api.indexnow.org/indexnow"
HEADERS = {"User-Agent": "Mozilla/5.0 (compatible; site-publish)"}

TRIES = 3            # for each address that doesn't answer
PAUSE = 3.0          # seconds before trying again, longer each time
ONLINE_WAIT = 90.0   # seconds the new pages may take to come online after the upload

LOC_RE = re.compile(r"<loc>\s*(.*?)\s*</loc>")


class Trouble(Exception):
    """Something went wrong; the message says what, in plain words."""


def key_for(account: str) -> str:
    return hashlib.sha256(f"dalesai.com IndexNow key\n{account}".encode()).hexdigest()[:32]


# ---- reading

def read(url: str) -> bytes | None:
    """What an address answers, or None if there is nothing there."""
    why: object = ""
    for n in range(TRIES):
        if n:
            time.sleep(PAUSE * n)
        try:
            with urllib.request.urlopen(urllib.request.Request(url, headers=HEADERS), timeout=15) as answer:
                return answer.read()
        except urllib.error.HTTPError as exc:
            if exc.code in (404, 410):
                return None
            why = f"answered {exc.code}"
        except OSError as exc:  # no connection, or no answer in time
            why = getattr(exc, "reason", None) or exc
    raise Trouble(f"{url}: {why}")


class _Says(HTMLParser):
    """Collects what a page says to a search engine, and leaves out how it looks and works."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.parts: list[str] = []
        self.code = False  # inside a script or a style sheet

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        a = {name: value or "" for name, value in attrs}
        if tag in ("script", "style"):
            self.code = a.get("type") != "application/ld+json"  # that one holds the facts for search engines
        elif tag == "a":
            self.parts.append(a.get("href", ""))
        elif tag == "img":
            self.parts.append(a.get("alt", ""))
        elif tag == "meta" and a.get("name") in ("description", "robots"):
            self.parts.append(a.get("content", ""))
        elif tag == "link" and a.get("rel") == "canonical":
            self.parts.append(a.get("href", ""))

    def handle_endtag(self, tag: str) -> None:
        if tag in ("script", "style"):
            self.code = False

    def handle_data(self, data: str) -> None:
        if not self.code:
            self.parts.append(data)


def says(page: bytes | None) -> str | None:
    """Everything a page says, on one line. None for a page that isn't there."""
    if page is None:
        return None
    reader = _Says()
    reader.feed(page.decode("utf-8", errors="replace"))
    reader.close()
    return " ".join(" ".join(reader.parts).split())


def built_page(dist: Path, address: str) -> bytes | None:
    """The built file behind an address: /skills/ is skills/index.html, /lab is lab.html."""
    rel = address.removeprefix(SITE_URL).lstrip("/")
    file = dist / (f"{rel}index.html" if rel.endswith("/") or not rel else f"{rel}.html")
    return file.read_bytes() if file.is_file() else None


def live(address: str) -> str:
    return LIVE_URL + address.removeprefix(SITE_URL)


def addresses(sitemap: bytes | None) -> list[str]:
    found = LOC_RE.findall((sitemap or b"").decode("utf-8", errors="replace"))
    return [a for a in dict.fromkeys(found) if a.startswith(SITE_URL + "/")]


# ---- the two halves

def is_new(dist: Path, address: str) -> bool:
    """True if the live site shows this address the way it was just built."""
    return says(read(live(address))) == says(built_page(dist, address))


def what_changed(dist: Path, key: str) -> tuple[list[str], str]:
    """The addresses to send, and a few words that say why these."""
    new = addresses((dist / "sitemap.xml").read_bytes())
    if read(f"{LIVE_URL}/{key}.txt") is None:
        return new, f"first time: all {len(new)} pages"
    old = addresses(read(f"{LIVE_URL}/sitemap.xml"))

    def differs(address: str) -> bool:
        try:
            return not is_new(dist, address)
        except Trouble:
            return True  # can't tell, and one page too many does no harm

    with ThreadPoolExecutor(8) as pool:
        changed = [a for a, yes in zip(new, pool.map(differs, new)) if yes]
    gone = [a for a in old if a not in new]
    return changed + gone, f"{len(changed)} of {len(new)} pages new or changed, {len(gone)} gone"


def prepare(dist: Path, plan: Path) -> None:
    account = os.environ.get("CLOUDFLARE_ACCOUNT_ID", "").strip()
    if not account:
        raise Trouble("CLOUDFLARE_ACCOUNT_ID isn't set, so there is no key")
    key = key_for(account)
    if os.environ.get("GITHUB_ACTIONS") == "true":
        print(f"::add-mask::{key}")  # GitHub then shows *** instead of the key, in every step
    (dist / f"{key}.txt").write_text(key, encoding="utf-8")  # first, so it stays online whatever happens below
    todo, why = what_changed(dist, key)
    plan.write_text(json.dumps({"key": key, "addresses": todo}), encoding="utf-8")
    print(f"IndexNow, {why}.")
    for address in todo:
        print(f"  {address}")


def online(dist: Path, key: str, todo: list[str]) -> list[str]:
    """Wait until the live site shows the new version of these addresses. Returns those that do when the time is up."""
    def shows(address: str) -> bool:
        try:
            return is_new(dist, address)
        except Trouble:
            return False

    end = time.monotonic() + ONLINE_WAIT
    while True:
        with ThreadPoolExecutor(8) as pool:
            ready = [a for a, yes in zip(todo, pool.map(shows, todo)) if yes]
        if ready == todo or time.monotonic() > end:
            break
        time.sleep(PAUSE)
    if not ready:
        raise Trouble(f"the new pages weren't online after {ONLINE_WAIT:.0f} seconds")
    if read(f"{LIVE_URL}/{key}.txt") != key.encode():
        raise Trouble("the key file isn't online")
    return ready


def post(body: dict) -> int:
    """Send the list. Returns the answer's number; tries again when IndexNow is busy or down."""
    ask = urllib.request.Request(API_URL, data=json.dumps(body).encode(), method="POST",
                                 headers={**HEADERS, "Content-Type": "application/json; charset=utf-8"})
    why: object = ""
    for n in range(TRIES):
        if n:
            time.sleep(PAUSE * 4 * n)
        try:
            with urllib.request.urlopen(ask, timeout=20) as answer:
                return answer.status
        except urllib.error.HTTPError as exc:
            if exc.code != 429 and exc.code < 500:
                return exc.code
            why = f"answered {exc.code}"
        except OSError as exc:
            why = getattr(exc, "reason", None) or exc
    raise Trouble(f"IndexNow {why}")


MEANS = {
    400: "the list isn't in the right form",
    403: "it couldn't find the key file or the key in it",
    422: "the addresses or the key don't belong to this site",
}


def send(dist: Path, plan: Path) -> None:
    if not plan.is_file():
        raise Trouble("the step before the upload left no list")
    saved = json.loads(plan.read_text(encoding="utf-8"))
    key, todo = saved["key"], saved["addresses"]
    if not todo:
        print("IndexNow: no page says anything new, so nothing was sent.")
        return
    ready = online(dist, key, todo)
    code = post({"host": SITE_URL.removeprefix("https://"), "key": key, "urlList": ready})
    if code not in (200, 202):
        raise Trouble(f"IndexNow answered {code}: {MEANS.get(code, 'see https://www.indexnow.org/documentation')}")
    print(f"IndexNow: sent {len(ready)} of {len(todo)} addresses (answer {code}{'' if code == 200 else ', it checks the key next'}).")
    for address in todo:
        if address not in ready:
            print(f"  left out, because it doesn't show its new version: {address}")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Tell search engines which pages of dalesai.com changed.")
    parser.add_argument("half", choices=("prepare", "send"))
    parser.add_argument("--dist", type=Path, default=Path("dist"), help="the built site (default: dist)")
    parser.add_argument("--plan", type=Path, required=True, help="file that carries the list from prepare to send, outside the built site")
    args = parser.parse_args(argv)
    try:
        (prepare if args.half == "prepare" else send)(args.dist, args.plan)
    except Trouble as exc:
        # "::warning::" shows it on the summary page of the run. The publish itself goes on.
        print(f"{'::warning::' if os.environ.get('GITHUB_ACTIONS') == 'true' else ''}IndexNow, nothing sent: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
