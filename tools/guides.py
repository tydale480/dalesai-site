#!/usr/bin/env python3
"""The free guides (Playbooks, Skills, AI news) listed inside other pages.

The home page, /guides, /creators, /services and /lab each name some guides.
Every such list sits between two comments in the page's HTML:

    <!-- guides:creator --> ... <!-- /guides:creator -->

or names one guide, by the last part of its address:

    <!-- guides:link-missed-call-text-back --> ... <!-- /guides:link-missed-call-text-back -->

On every build this module replaces what is between them with the guides that
are published right now, so a new guide shows up on all of those pages by
itself. What the file itself holds is the list from the day the page was last
edited, and it only shows if this step is missing.

Used by tools/build.py. Standard library only. Python 3.10 or newer.
"""
from __future__ import annotations

import json
import re
from dataclasses import dataclass
from pathlib import Path

import playbooks as pb
import series as se
from playbooks import PlaybookError, _esc

MARK_RE = re.compile(r"<!-- guides:([a-z0-9-]+) -->(.*?)<!-- /guides:\1 -->", re.S)
ANY_MARK_RE = re.compile(r"<!--\s*/?guides:[^>]*-->")
CARDS_MAX = 6      # a list on another page shows this many at most, newest first
SHELF_MAX = 12     # the 3D cabinet has room for this many of each kind


@dataclass(frozen=True)
class Guide:
    kind: str       # playbooks, skills or news: the section it belongs to
    what: str       # Playbook, Skill, AI news or Mac test
    title: str
    summary: str
    url: str        # /skills/<slug>/
    audience: str   # business, creator, both, or "" for news
    published: str  # 2026-12-21
    short: str      # what a small label says: "No. 3", "10 min", "Dec 21"
    go: str         # the last line of its card


def collect(site: Path) -> dict[str, list[Guide]]:
    """Every published guide, by section, newest first."""
    day = lambda e: f"{e.date('published'):%b} {e.date('published').day}"
    plays = sorted(pb.load_entries(site), key=lambda e: e.number() or 0, reverse=True)
    skills = se.newest_first(se.SKILLS, se.load(site, se.SKILLS))
    news = [(se.NEWS, e) for e in se.load(site, se.NEWS)] + [(se.TESTS, e) for e in se.load(site, se.TESTS)]
    news.sort(key=lambda x: x[1].meta.get("published", ""), reverse=True)
    make = lambda kind, what, e, short, go: Guide(
        kind, what, e.meta["title"], e.meta["summary"], f"/{kind}/{e.slug}/", e.meta.get("audience", ""), e.meta["published"], short, go)
    try:
        return {
            "playbooks": [make("playbooks", "Playbook", e, f"No. {e.number()}", "Read the playbook") for e in plays],
            "skills": [make("skills", "Skill", e, f"{e.meta['minutes']} min", se.SKILLS.go) for e in skills],
            "news": [make("news", "Mac test" if s is se.TESTS else "AI news", e, day(e), s.go) for s, e in news],
        }
    except (KeyError, TypeError, ValueError) as exc:
        raise PlaybookError(f"a guide is missing something its card needs: {exc}") from exc


# --------------------------------------------------------------------------
# What goes between the comments
# --------------------------------------------------------------------------

WHO = {"business": "For businesses", "creator": "For creators", "both": "For businesses and creators"}


def card(g: Guide, who: bool = False) -> str:
    tag = f'<span class="gcard-who">{WHO[g.audience]}</span>' if who and g.audience in WHO else ""
    return (f'  <li><a class="gcard g-{g.kind}" href="{_esc(g.url)}"><span class="gcard-top"><b>{g.what}</b><span>{_esc(g.short)}</span>{tag}</span>'
            f"<strong>{_esc(g.title)}</strong><span class=\"gcard-p\">{_esc(g.summary)}</span><span class=\"gcard-go\">{g.go}</span></a></li>")


def cards(guides: list[Guide], who: bool = False) -> str:
    return "\n" + "\n".join(card(g, who) for g in guides[:CARDS_MAX]) + "\n"


def row(g: Guide, what: str, about: str) -> str:
    return (f'<li class="gd"><a href="{_esc(g.url)}"><span class="gd-k"><b>{what}</b><span class="gd-a">{about}</span></span>'
            f'<span class="gd-t">{_esc(g.title)}</span></a></li>')


# the kinds of guide, in the order of the shelves, with the few words that say what each one is
ROWS = (("playbooks", "Playbooks", "One problem, and what AI can do about it"),
        ("skills", "Skills", "Steps, and a prompt to copy"),
        ("news", "AI news", "The week in plain English, and Mac tests"))


def newest(data: dict[str, list[Guide]]) -> str:
    """Home page: one line per kind, with its newest guide."""
    return "\n" + "\n".join("        " + row(data[k][0], what, about) for k, what, about in ROWS if data[k]) + "\n        "


def shelf(data: dict[str, list[Guide]]) -> str:
    """Home page and /guides: what stands in the 3D cabinet. Title, address, label."""
    text = json.dumps({k: [[g.title, g.url, g.short, g.what] for g in data[k][:SHELF_MAX]] for k, _, _ in ROWS}, ensure_ascii=False, separators=(",", ":"))
    text = text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return f'<script type="application/json" id="guidedata">{text}</script>'


def for_audience(data: dict[str, list[Guide]], who: str) -> list[Guide]:
    """Playbooks and Skills for one kind of visitor, newest first."""
    mine = [g for k in ("playbooks", "skills") for g in data[k] if g.audience in (who, "both")]
    return sorted(mine, key=lambda g: g.published, reverse=True)


def link(data: dict[str, list[Guide]], slug: str, name: str) -> str:
    """One line in a scene that shows what the guide is about."""
    for g in (g for k, _, _ in ROWS for g in data[k]):
        if g.url.endswith(f"/{slug}/"):
            what = g.what if g.kind == "news" else "Free guide"
            return f'<a href="{_esc(g.url)}"><b>{what}</b> <span>{_esc(g.title)}</span></a>'
    raise PlaybookError(f"{name}: it links to the guide {slug!r}, and that is not published")


BLOCKS = {
    "newest": newest,
    "shelf": shelf,
    "creator": lambda d: cards(for_audience(d, "creator")),
    "business": lambda d: cards(for_audience(d, "business")),
    "playbooks": lambda d: cards(d["playbooks"], who=True),
    "skills": lambda d: cards(d["skills"], who=True),
    "news": lambda d: cards(d["news"]),
}


def fill(text: str, data: dict[str, list[Guide]], name: str = "page") -> str:
    """Replace every list in one page. A comment without its partner, or a list nobody knows, stops the build."""
    def one(m: re.Match) -> str:
        key = m.group(1)
        if key.startswith("link-"):
            return f"<!-- guides:{key} -->{link(data, key[5:], name)}<!-- /guides:{key} -->"
        if key not in BLOCKS:
            raise PlaybookError(f"{name}: there is no list called guides:{key}")
        return f"<!-- guides:{key} -->{BLOCKS[key](data)}<!-- /guides:{key} -->"
    out = MARK_RE.sub(one, text)
    if len(ANY_MARK_RE.findall(out)) != 2 * len(MARK_RE.findall(out)):
        raise PlaybookError(f"{name}: a guides comment is missing its partner")
    return out


def fill_pages(site: Path, out: Path) -> list[Path]:
    """Refresh the lists in every top-level page of the finished build. Returns the pages that have one."""
    data, done = collect(site), []
    for page in sorted(out.glob("*.html")):
        text = page.read_text(encoding="utf-8")
        if not ANY_MARK_RE.search(text):
            continue
        page.write_text(fill(text, data, page.name), encoding="utf-8")
        done.append(page.relative_to(out))
    return done
