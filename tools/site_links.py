#!/usr/bin/env python3
"""Find links to dalesai.com pages, files or sections that don't exist.

Reads the built site, so it covers every page the same way: the home page, the
404 page, Playbooks, Skills, AI news, and the addresses in sitemap.xml, llms.txt
and robots.txt. Nothing is loaded from the internet. Links to other websites
are left to the source checks.

Used by tools/check_site.py (rule "site-links"). Standard library only.
"""
from __future__ import annotations

import re
from html.parser import HTMLParser
from pathlib import Path
from urllib.parse import unquote, urljoin, urlsplit

SITE_URL = "https://dalesai.com"
SITE_HOSTS = {"dalesai.com", "www.dalesai.com"}
NOT_PAGES = {"_headers", "_redirects"}  # settings for Cloudflare Pages, never served to visitors
URL_ATTRS = {"href", "src", "poster"}
LIST_FILES = ("sitemap.xml", "llms.txt", "robots.txt")
LIST_URL_RE = re.compile(r"https?://(?:www\.)?dalesai\.com(?![\w.-])[^\s<>\"')\]]*", re.I)


class _Page(HTMLParser):
    """Collects the links on a page and the section names (ids) they can jump to."""

    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.links: list[str] = []
        self.ids: set[str] = set()

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        for name, value in attrs:
            if not value:
                continue
            if name == "id" or (tag == "a" and name == "name"):
                self.ids.add(value)
            elif name in URL_ATTRS:
                self.links.append(value.strip())
            elif name == "srcset":
                self.links += [part.split()[0] for part in value.split(",") if part.strip()]
            elif tag == "meta" and name == "content" and re.match(r"https?://", value, re.I):
                self.links.append(value.strip())


def _page_url(rel: str) -> str:
    """The address a built file is served at: skills/index.html is /skills/."""
    if rel == "index.html" or rel.endswith("/index.html"):
        rel = rel[: -len("index.html")]
    return f"{SITE_URL}/{rel}"


def _find(path: str, files: set[str]) -> str | None:
    """The built file Cloudflare Pages serves for a path, or None for a 404.

    Pages also answers /skills and /404.html by sending visitors on to /skills/
    and /404, so those count as working. Capital letters matter.
    """
    rel = path[1:]
    if rel.endswith("/") or not rel:
        tries = [rel + "index.html"] + ([rel[:-1] + ".html"] if rel else [])
    else:
        tries = [rel, rel + ".html", rel + "/index.html"]
    return next((t for t in tries if t in files), None)


def _redirects(built: Path) -> list[re.Pattern[str]]:
    """Paths that _redirects sends somewhere else (* and :name match anything)."""
    file = built / "_redirects"
    if not file.is_file():
        return []
    rules = []
    for line in file.read_text(encoding="utf-8").splitlines():
        parts = line.split()
        if len(parts) >= 2 and parts[0].startswith("/"):
            pattern = re.escape(parts[0]).replace(r"\*", ".*")
            rules.append(re.compile(re.sub(r":[A-Za-z]\w*", "[^/]+", pattern)))
    return rules


def dead_links(built: Path) -> tuple[list[str], int]:
    """Return (problems, how many different addresses were checked)."""
    files = {p.relative_to(built).as_posix() for p in built.rglob("*") if p.is_file()} - NOT_PAGES
    moved = _redirects(built)

    pages: dict[str, _Page] = {}
    for rel in sorted(f for f in files if f.endswith(".html")):
        pages[rel] = _Page()
        pages[rel].feed((built / rel).read_text(encoding="utf-8", errors="replace"))
        pages[rel].close()
    found = {rel: page.links for rel, page in pages.items()}
    for rel in LIST_FILES:
        if rel in files:
            found[rel] = LIST_URL_RE.findall((built / rel).read_text(encoding="utf-8", errors="replace"))

    problems: list[str] = []
    checked: set[str] = set()
    for rel, links in found.items():
        for link in dict.fromkeys(" ".join(x.split()) for x in links):  # each link once per page, on one line
            try:
                url = urlsplit(urljoin(_page_url(rel), link))
                host = url.hostname
            except ValueError:
                problems.append(f"{rel} has a broken address: {link}")
                continue
            if url.scheme not in ("http", "https") or host not in SITE_HOSTS:
                continue
            path = unquote(url.path) or "/"
            if path.startswith("/cdn-cgi/"):  # made by Cloudflare, not by the build
                continue
            checked.add(f"{path}#{url.fragment}")
            if any(rule.fullmatch(path) for rule in moved):
                continue
            target = _find(path, files)
            if target is None:
                problems.append(f"{rel} links to {link}, which doesn't exist")
            elif target in pages and url.fragment and unquote(url.fragment) not in pages[target].ids | {"top"}:
                problems.append(f"{rel} links to {link}, but {_page_url(target)} has no section #{url.fragment}")
    return problems, len(checked)
