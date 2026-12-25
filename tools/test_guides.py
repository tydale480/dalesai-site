#!/usr/bin/env python3
"""Prove that new guides show up on the other pages by themselves.

Builds throwaway copies of the site with extra Playbooks, Skills, news and Mac
tests, and reads the finished pages. Also proves that a broken list stops the
build with a clear reason, that the bar and the footer say the same on every
page, and that Cloudflare's visitor counter waits on every page until it has
loaded. Nothing in the real site folder is changed.

Usage:
    python3 tools/test_guides.py [--site DIR]

Standard library only.
"""
from __future__ import annotations

import argparse
import html
import json
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build as site_build  # noqa: E402
import counter  # noqa: E402
import guides  # noqa: E402
import series  # noqa: E402
import test_playbook_rules as plays  # noqa: E402
import test_series_rules as more  # noqa: E402
from test_playbook_rules import copy_site, edit  # noqa: E402

PAGES = {  # every page with a list, and the lists it must have
    "index.html": ("newest", "shelf"),
    "guides.html": ("playbooks", "skills", "news", "shelf"),
    "creators.html": ("creator",),
    "services.html": ("business",),
    "lab.html": ("news",),
}
CARD_RE = re.compile(r'<a class="gcard g-(\w+)" href="([^"]+)">(.*?)</a>', re.S)
TRICKY = 'Is "free" AI <really> free & safe?'


def put(site: Path, folder: str, text: str, **fields: str) -> None:
    """Write one made-up guide, with some of its fields changed."""
    for key, value in fields.items():
        text, n = re.subn(rf"(?m)^{key}: .*$", lambda _: f"{key}: {value}", text, count=1)
        if not n:
            raise SystemExit(f"test setup: no field {key}")
    slug = re.search(r"(?m)^slug: (\S+)$", text).group(1)
    (site / folder / f"{slug}.md").write_text(text, encoding="utf-8")


def playbook(site: Path, **fields: str) -> None:
    put(site, "playbooks/entries", plays.NEW_ENTRY.format(body=plays.FILLER.strip()), **fields)


def skill(site: Path, **fields: str) -> None:
    put(site, series.SKILLS.folder, more.SKILL.format(filler=more.FILLER.strip()), **fields)


def issue(site: Path, **fields: str) -> None:
    put(site, series.NEWS.folder, more.ISSUE.format(filler=more.FILLER.strip()), **fields)


def mac_test(site: Path, **fields: str) -> None:
    put(site, series.TESTS.folder, more.MAC_TEST.format(filler=more.FILLER.strip()), **fields)


class Built:
    """A finished build, read back."""

    def __init__(self, site: Path) -> None:
        self.out = site / "dist"
        site_build.build(site, self.out)

    def text(self, page: str) -> str:
        return (self.out / page).read_text(encoding="utf-8")

    def block(self, page: str, name: str) -> str:
        return next(m.group(2) for m in guides.MARK_RE.finditer(self.text(page)) if m.group(1) == name)

    def cards(self, page: str, name: str) -> list[str]:
        """The addresses on a list of cards, in order."""
        return [url for _, url, _ in CARD_RE.findall(self.block(page, name))]

    def shelf(self, page: str) -> dict[str, list[list[str]]]:
        return json.loads(re.search(r'id="guidedata">(.*?)</script>', self.block(page, "shelf"), re.S).group(1))


def links(text: str, start: str, end: str) -> list[tuple[str, str]]:
    part = text[text.index(start):]
    part = part[:part.index(end)]
    return [(href, " ".join(html.unescape(re.sub(r"<[^>]+>", "", label)).split()))
            for href, label in re.findall(r'<a\b[^>]*?href="([^"]*)"[^>]*>(.*?)</a>', part, re.S)]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()
    bad = total = 0

    def say(ok: bool, name: str, got: object = "") -> None:
        nonlocal bad, total
        total += 1
        bad += not ok
        print(f"{'ok  ' if ok else 'BAD '} {name}" + (f"   {got}" if not ok else ""))

    with tempfile.TemporaryDirectory() as tmp:
        fresh = lambda name: copy_site(args.site, Path(tmp) / name)

        # ---- the site as it is
        now = Built(fresh("now"))
        for page, names in PAGES.items():
            found = [m.group(1) for m in guides.MARK_RE.finditer(now.text(page)) if not m.group(1).startswith("link-")]
            say(sorted(found) == sorted(names), f"{page} has its lists: {', '.join(names)}", found)
        data = guides.collect(args.site)
        everything = [g for kind in data.values() for g in kind]
        say(all((now.out / g.url.strip("/") / "index.html").is_file() for g in everything), "every guide on the lists has a page")
        say(now.cards("guides.html", "playbooks") == [g.url for g in data["playbooks"]][:guides.CARDS_MAX], "/guides lists the playbooks, newest first")

        # ---- four new ones are published
        site = fresh("new")
        top = max(e.number() for e in guides.pb.load_entries(site)) + 1
        high = max(e.number() for e in series.load(site, series.SKILLS)) + 1
        playbook(site, number=str(top), slug="made-up-playbook", title=TRICKY, audience="creator", published="2099-01-05", last_checked="2099-01-05")
        skill(site, number=str(high), slug="made-up-skill", title="A made-up skill", audience="business", published="2099-01-06", last_checked="2099-01-06")
        issue(site, slug="2099-01-07", title="A made-up issue", published="2099-01-07")
        mac_test(site, slug="made-up-test", title="A made-up Mac test", published="2099-01-08")
        new = Built(site)
        P, S, N, T = "/playbooks/made-up-playbook/", "/skills/made-up-skill/", "/news/2099-01-07/", "/news/made-up-test/"
        rows = [href for href, _ in links(new.block("index.html", "newest") + "<end>", "<li", "<end>")]
        say(rows == [P, S, T], "home: the three lines show the newest of each kind", rows)
        for page in ("index.html", "guides.html"):
            shelf = new.shelf(page)
            say([shelf["playbooks"][0][1], shelf["skills"][0][1], [x[1] for x in shelf["news"][:2]]] == [P, S, [T, N]], f"{page}: they stand in front in the 3D cabinet", shelf)
            say(shelf["playbooks"][0][0] == TRICKY, f"{page}: quotes, < and & survive on the cover", shelf["playbooks"][0][0])
            say("<really>" not in new.text(page), f"{page}: none of a title is read as code")
        say([new.cards("guides.html", k)[0] for k in ("playbooks", "skills", "news")] == [P, S, T], "/guides: each list starts with the new one")
        say(new.cards("creators.html", "creator")[0] == P and S not in new.cards("creators.html", "creator"), "/creators: the one for creators, not the one for businesses", new.cards("creators.html", "creator"))
        say(new.cards("services.html", "business")[0] == S and P not in new.cards("services.html", "business"), "/services: the one for businesses, not the one for creators", new.cards("services.html", "business"))
        say(new.cards("lab.html", "news")[:2] == [T, N], "/lab: the test and the news, newest first", new.cards("lab.html", "news"))
        say(all(x in new.text(f) for f in ("sitemap.xml", "llms.txt") for x in (P, S, N, T)), "sitemap.xml and llms.txt have all four")

        # ---- a year of them
        site = fresh("many")
        for i in range(20):
            playbook(site, number=str(top + i), slug=f"many-playbook-{i}", title=f"Playbook {i}", published="2099-01-05", last_checked="2099-01-05")
            skill(site, number=str(high + i), slug=f"many-skill-{i}", title=f"Skill {i}", published="2099-01-06", last_checked="2099-01-06")
            issue(site, slug=f"2099-02-{i + 1:02d}", title=f"Issue {i}", published=f"2099-02-{i + 1:02d}")
        many = Built(site)
        say(all(len(many.cards(p, n)) == guides.CARDS_MAX for p, names in PAGES.items() for n in names if n not in ("newest", "shelf")), f"a long history: every list stops at {guides.CARDS_MAX}")
        say(all(len(v) == guides.SHELF_MAX for v in many.shelf("index.html").values()), f"a long history: the cabinet stops at {guides.SHELF_MAX} of each")

        # ---- a page that is broken stops the build, and says why
        def stops(name: str, change, reason: str) -> None:
            site = fresh("broken-" + re.sub(r"\W+", "-", name))
            change(site)
            try:
                Built(site)
                say(False, f"stops the build: {name}", "it built")
            except site_build.BuildError as exc:
                say(reason in str(exc), f"stops the build: {name}", exc)

        stops("the end of a list is missing", lambda p: edit(p / "services.html", "<!-- /guides:business -->", ""), "services.html: a guides comment is missing its partner")
        stops("the start of a list is missing", lambda p: edit(p / "services.html", "<!-- guides:business -->", ""), "services.html: a guides comment is missing its partner")
        stops("a list nobody knows", lambda p: edit(p / "services.html", "guides:business -->", "guides:plumbers -->", count=2), "services.html: there is no list called guides:plumbers")
        named = sorted({m.group(1)[5:] for m in guides.MARK_RE.finditer((args.site / "index.html").read_text(encoding="utf-8")) if m.group(1).startswith("link-")})
        say(bool(named), "home: scenes link to the guides that match them", named)
        for slug in named:
            stops(f"{slug} is deleted while a scene links to it", lambda p: next(p.rglob(slug + ".md")).unlink(), f"index.html: it links to the guide '{slug}'")

        # ---- one bar, one footer
        inner = ["creators.html", "lab.html", "services.html", "guides.html", "privacy.html"]
        made = [p.relative_to(now.out).as_posix() for k in ("playbooks", "skills", "news") for p in sorted((now.out / k).rglob("index.html"))]
        say(len(made) == len(everything) + 4, "a list page for each kind, a page for each guide and one with the skill files", len(made))
        here = lambda p, x: [(h.replace(f"/{p.removesuffix('.html')}#", "#").replace("/#contact", "#contact"), t) for h, t in x]
        bars = {p: here(p, links(now.text(p), 'class="nav-right"', "</nav>")) for p in inner + made}
        say(len({tuple(b) for b in bars.values()}) == 1, f"the bar is the same on {len(bars)} pages", {p: b for p, b in bars.items() if b != bars["guides.html"]})
        say(("/guides", "Free guides") in links(now.text("index.html"), 'class="nav-right"', "</nav>"), "the bar on the home page has Free guides")
        menus = {p: here(p, links(now.text(p), 'class="mnav-in"', 'class="mnav-foot"')) for p in inner + made}
        say(len({tuple(b) for b in menus.values()}) == 1, f"the phone menu is the same on {len(menus)} pages", {p: b for p, b in menus.items() if b != menus["guides.html"]})
        kinds = [("/playbooks/", "Playbooks"), ("/skills/", "Skills"), ("/news/", "AI news")]
        say(all(k in m for m in [*menus.values(), links(now.text("index.html"), 'class="mnav-in"', 'class="mnav-foot"')] for k in kinds), "every phone menu names all three kinds")
        feet = {p: [x for x in links(now.text(p), "<footer", "</footer>") if x[0].startswith("/")] for p in inner + made}
        say(len({tuple(b) for b in feet.values()}) == 1, f"the footer is the same on {len(feet)} pages", {p: b for p, b in feet.items() if b != feet["guides.html"]})
        say(all('href="/guides" aria-current=' in now.text(p) for p in made + ["guides.html"]), "Free guides is marked as the current part on all of its pages")
        say(all(now.text(p).count(">Free guides</a>") >= 3 for p in made), "each guide page leads back to all free guides from the bar, the line above its title and the footer")
        say(not any("\u2014" in now.text(p) for p in inner + made + ["index.html"]), "no em dash anywhere")

        # ---- nothing waits for Cloudflare's visitor counter
        built = {p.relative_to(now.out).as_posix(): p.read_bytes() for p in sorted(now.out.rglob("*.html"))}
        whole = {n: d for n, d in built.items() if b"</body>" in d}
        piece = counter.SCRIPT.encode()
        say(len(whole) >= len(made) + 7 and not [n for n, d in whole.items() if d.count(piece) != 1 or not d[:d.rfind(b"</body>")].endswith(piece)], f"the script for the visitor counter is the last thing on all {len(whole)} pages", [n for n, d in whole.items() if d.count(piece) != 1])
        say([n for n in built if n not in whole] == [p.name for p in site.glob("google*.html")] and all(built[p.name] == p.read_bytes() for p in site.glob("google*.html")), "the page that proves to Google whose site this is stays as it is", [n for n in built if n not in whole])
        say(not [n for n, d in whole.items() if n not in ("index.html",) and re.search(rb"addEventListener\('load',\s*\(\)\s*=>\s*(?:idle|setTimeout|ScrollTrigger)", d)], "no page keeps its 3D or its moving parts back until the browser's own load signal")

    print(f"RESULT: {'PASS' if not bad else 'FAIL'} ({total - bad}/{total} cases behaved)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
