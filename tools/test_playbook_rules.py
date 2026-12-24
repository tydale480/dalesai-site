#!/usr/bin/env python3
"""Prove the Playbooks rules both ways, on throwaway copies of the site.

Each case copies the site into a temporary folder, breaks one thing, and runs
the same check the pull request workflow runs. A good case must PASS. Every
broken case must FAIL on the rule it targets. Nothing in the real site
folder is changed.

Usage:
    python3 tools/test_playbook_rules.py [--site DIR]

Source links are not loaded here (a stand-in answers instead), so this runs
offline. Standard library only.
"""
from __future__ import annotations

import argparse
import contextlib
import datetime as dt
import io
import re
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import check_site  # noqa: E402
import playbooks  # noqa: E402
import series  # noqa: E402

TODAY = dt.date(2026, 12, 14)
BOT = "playbooks-bot"  # any login that isn't the owner's
ROUTINE = (playbooks.OWNER_LOGIN, "claude/playbook-test")  # the weekly routine: owner's account, claude/ branch
OWNER_BRANCH = (playbooks.OWNER_LOGIN, "fix-the-footer")  # the owner on an ordinary branch
# Cases build on these first pieces, so later ones don't change the results.
SEEDS, SEED_SKILLS, SEED_ISSUE = 3, 2, "2026-12-17"
TEST_TOPIC = "- [ ] Throwaway topic for the rule tests"
DEAD = "https://example.com/this-link-is-dead"

NEW_ENTRY = """---
title: Test a product idea before you build it
slug: test-a-product-idea
number: 4
audience: creator
summary: Before you spend weeks making something, run a small, cheap test that shows whether your audience will actually want it.
service: creator-deal
published: 2026-12-14
last_checked: 2026-12-14
---

## The problem

{body}

## What the AI does

{body}

## What you need

- A short description of the idea
- A place your audience already gathers

## Limits

Interest is not the same as buying, so treat early numbers with care.

## How DalesAI can help

See [the creator partnership](https://dalesai.com/#creators) or email [hello@dalesai.com](mailto:hello@dalesai.com).

## Sources

- [Create a post, including polls (YouTube Help)](https://support.google.com/youtube/answer/7124474?hl=en)
"""
FILLER = ("Creators often build the thing they guess people want and learn the truth only after launch. "
          "A small test first saves time, keeps your audience's trust and shows what to make next. ") * 9


def fake_fetch(url: str) -> tuple[bool, str]:
    return (False, "404") if url == DEAD else (True, "200")


def copy_site(src: Path, dest: Path) -> Path:
    shutil.copytree(src, dest, ignore=shutil.ignore_patterns(*playbooks.IGNORE_PARTS))
    return dest


def keep_seeds(site: Path) -> None:
    """Remove later pieces from every section, because they may link to each other.

    Links to a removed piece from the site's own pages go to its section's list page instead,
    and a one-line link that names it (tools/guides.py) goes away.
    """
    gone = [("playbooks", playbooks.ENTRY_DIR, e) for e in playbooks.load_entries(site) if (e.number() or 0) > SEEDS]
    for s, later in ((series.SKILLS, lambda e: (e.number() or 0) > SEED_SKILLS),
                     (series.NEWS, lambda e: e.stem != SEED_ISSUE),
                     (series.TESTS, lambda e: True)):
        gone += [(s.key, s.folder, e) for e in series.load(site, s) if later(e)]
    for key, folder, e in gone:
        (site / folder / e.name).unlink()
    for page in site.glob("*.html"):
        text = old = page.read_text(encoding="utf-8")
        for key, _, e in gone:
            text = re.sub(rf"<!-- guides:link-{re.escape(e.slug)} -->.*?<!-- /guides:link-{re.escape(e.slug)} -->", "", text, flags=re.S)
            text = text.replace(f"/{key}/{e.slug}/", f"/{key}/")
        if text != old:
            page.write_text(text, encoding="utf-8")


def run(site: Path, base: Path | None, who: str | tuple[str, str] | None) -> dict[str, bool]:
    author, branch = who if isinstance(who, tuple) else (who, None)
    playbooks.fetch_status = fake_fetch
    with contextlib.redirect_stdout(io.StringIO()):
        report = check_site.check(site, today=TODAY, base=base, author=author, branch=branch, links=True)
    return {rule: ok for ok, rule, _ in report.results}, report


def edit(path: Path, old: str, new: str, count: int = 1) -> None:
    text = path.read_text(encoding="utf-8")
    if old not in text:
        raise SystemExit(f"test setup: '{old[:40]}' not found in {path.name}")
    path.write_text(text.replace(old, new, count), encoding="utf-8")


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()

    entry = "playbooks/entries/test-a-product-idea.md"

    def add_entry(p: Path, **swap: str) -> None:
        text = NEW_ENTRY.format(body=FILLER.strip())
        for old, new in swap.items():
            text = text.replace(old, new)
        (p / entry).write_text(text, encoding="utf-8")

    # name: (author or (author, branch), how to break the copy, rule that must FAIL or None for PASS)
    cases = [
        ("good: another account adds entry 4", BOT, lambda p: add_entry(p), None),
        ("good: the routine adds entry 4 and ticks the backlog", ROUTINE, lambda p: (add_entry(p), edit(p / "playbooks/backlog.md", TEST_TOPIC, TEST_TOPIC.replace("[ ]", "[x]") + " (test-a-product-idea)")), None),
        ("good: owner changes index.html", playbooks.OWNER_LOGIN, lambda p: edit(p / "index.html", "Replies within one business day", "Replies within a business day"), None),
        ("good: owner, ordinary branch, index.html", OWNER_BRANCH, lambda p: edit(p / "index.html", "Replies within one business day", "Replies within a business day"), None),
        ("files: routine edits index.html", ROUTINE, lambda p: (add_entry(p), edit(p / "index.html", "Replies within one business day", "Replies fast")), "pb-files"),
        ("files: routine edits a check script", ROUTINE, lambda p: (add_entry(p), edit(p / "tools/playbooks.py", "FRESH_DAYS = 14", "FRESH_DAYS = 999")), "pb-files"),
        ("files: routine edits a workflow", ROUTINE, lambda p: (add_entry(p), edit(p / ".github/workflows/deploy.yml", "name: deploy", "name: deploy2")), "pb-files"),
        ("files: routine deletes an entry", ROUTINE, lambda p: (p / "playbooks/entries/missed-call-text-back.md").unlink(), "pb-files"),
        ("files: routine, branch in capitals", (playbooks.OWNER_LOGIN, "Claude/Playbook"), lambda p: edit(p / "index.html", "Replies within one business day", "Replies fast"), "pb-files"),
        ("files: bot edits index.html", BOT, lambda p: (add_entry(p), edit(p / "index.html", "Replies within one business day", "Replies fast")), "pb-files"),
        ("files: bot edits a check script", BOT, lambda p: (add_entry(p), edit(p / "tools/playbooks.py", "FRESH_DAYS = 14", "FRESH_DAYS = 999")), "pb-files"),
        ("files: bot deletes an entry", BOT, lambda p: (p / "playbooks/entries/missed-call-text-back.md").unlink(), "pb-files"),
        ("files: bot adds two entries", BOT, lambda p: (add_entry(p), (p / "playbooks/entries/second-one.md").write_text(NEW_ENTRY.format(body=FILLER).replace("test-a-product-idea", "second-one").replace("number: 4", "number: 5").replace("audience: creator", "audience: business").replace("Test a product idea before you build it", "A second unrelated title here").replace("Before you spend weeks making something, run a small, cheap test", "Unrelated words entirely so that the duplicate rule stays quiet, run"), encoding="utf-8")), "pb-files"),
        ("files: no author given (fails closed)", None, lambda p: (add_entry(p), edit(p / "index.html", "Replies within one business day", "Replies fast")), "pb-files"),
        ("front: title over 60 characters", BOT, lambda p: add_entry(p, **{"title: Test a product idea before you build it": "title: Test a product idea before you build it, and then test it again"}), "pb-front-matter"),
        ("front: summary too short", BOT, lambda p: add_entry(p, **{"summary: Before you spend weeks making something, run a small, cheap test that shows whether your audience will actually want it.": "summary: Test it first."}), "pb-front-matter"),
        ("front: slug doesn't match file", BOT, lambda p: add_entry(p, **{"slug: test-a-product-idea": "slug: test-an-idea"}), "pb-front-matter"),
        ("front: slug has capitals", BOT, lambda p: add_entry(p, **{"slug: test-a-product-idea": "slug: Test-A-Product-Idea"}), "pb-front-matter"),
        ("front: audience doesn't alternate", BOT, lambda p: add_entry(p, **{"audience: creator": "audience: business"}), "pb-front-matter"),
        ("front: audience not allowed", BOT, lambda p: add_entry(p, **{"audience: creator": "audience: everyone"}), "pb-front-matter"),
        ("front: unknown service", BOT, lambda p: add_entry(p, **{"service: creator-deal": "service: consulting"}), "pb-front-matter"),
        ("front: last_checked 20 days old", BOT, lambda p: add_entry(p, **{"last_checked: 2026-12-14": "last_checked: 2026-11-24", "published: 2026-12-14": "published: 2026-11-24"}), "pb-front-matter"),
        ("front: number skips ahead", BOT, lambda p: add_entry(p, **{"number: 4": "number: 6"}), "pb-front-matter"),
        ("front: number reused", BOT, lambda p: add_entry(p, **{"number: 4": "number: 3"}), "pb-front-matter"),
        ("front: missing field", BOT, lambda p: add_entry(p, **{"service: creator-deal\n": ""}), "pb-front-matter"),
        ("front: extra field", BOT, lambda p: add_entry(p, **{"service: creator-deal\n": "service: creator-deal\nauthor: Claude\n"}), "pb-front-matter"),
        ("sections: out of order", BOT, lambda p: add_entry(p, **{"## What the AI does": "## What you need X", "## What you need\n": "## What the AI does\n"}), "pb-sections"),
        ("sections: Limits missing", BOT, lambda p: add_entry(p, **{"## Limits\n\nInterest is not the same as buying, so treat early numbers with care.\n\n": ""}), "pb-sections"),
        ("sections: an H1 heading", BOT, lambda p: add_entry(p, **{"## The problem\n": "## The problem\n\n# Big heading\n"}), "pb-sections"),
        ("length: under 350 words", BOT, lambda p: (p / entry).write_text(NEW_ENTRY.format(body="Too short."), encoding="utf-8"), "pb-length"),
        ("length: over 900 words", BOT, lambda p: (p / entry).write_text(NEW_ENTRY.format(body=FILLER * 3), encoding="utf-8"), "pb-length"),
        ("style: em dash", BOT, lambda p: add_entry(p, **{"so treat early": "— so treat early"}), "pb-house-style"),
        ("style: HTML tag", BOT, lambda p: add_entry(p, **{"so treat early": "so <b>treat</b> early"}), "pb-house-style"),
        ("style: script link", BOT, lambda p: add_entry(p, **{"[the creator partnership](https://dalesai.com/#creators)": "[the creator partnership](javascript:alert(1))"}), "pb-house-style"),
        ("truth: a price", BOT, lambda p: add_entry(p, **{"so treat early": "it costs $49, so treat early"}), "pb-truth"),
        ("truth: price in words", BOT, lambda p: add_entry(p, **{"so treat early": "it costs 49 dollars, so treat early"}), "pb-truth"),
        ("truth: statistic, no footnote", BOT, lambda p: add_entry(p, **{"so treat early": "62% of polls mislead, so treat early"}), "pb-truth"),
        ("truth: spelled-out statistic", BOT, lambda p: add_entry(p, **{"so treat early": "buyers are three times as likely to wait, so treat early"}), "pb-truth"),
        ("truth: footnote with no source", BOT, lambda p: add_entry(p, **{"so treat early numbers with care.": "so treat early numbers with care, 62% say.[^4]"}), "pb-truth"),
        ("truth: 'our clients'", BOT, lambda p: add_entry(p, **{"so treat early": "our clients agree, so treat early"}), "pb-truth"),
        ("truth: 'guaranteed'", BOT, lambda p: add_entry(p, **{"so treat early": "results guaranteed, so treat early"}), "pb-truth"),
        ("good: statistic with a footnote", BOT, lambda p: add_entry(p, **{"so treat early numbers with care.": "so treat early numbers with care, since 62% of polls are casual.[^1]"}), None),
        ("sources: none listed", BOT, lambda p: add_entry(p, **{"- [Create a post, including polls (YouTube Help)](https://support.google.com/youtube/answer/7124474?hl=en)\n": "Nothing here.\n"}), "pb-sources"),
        ("sources: six listed", BOT, lambda p: add_entry(p, **{"- [Create a post": "".join(f"- [S{i}](https://s{i}.example.org/)\n" for i in range(5)) + "- [Create a post"}), "pb-sources"),
        ("sources: http, not https", BOT, lambda p: add_entry(p, **{"(https://support.google.com/youtube": "(http://support.google.com/youtube"}), "pb-sources"),
        ("sources: dead link", BOT, lambda p: add_entry(p, **{"- [Create a post": f"- [Gone]({DEAD})\n- [Create a post"}), "pb-sources"),
        ("sources: line not a link", BOT, lambda p: add_entry(p, **{"- [Create a post": "- see YouTube Help\n- [Create a post"}), "pb-sources"),
        ("links: outside site in text", BOT, lambda p: add_entry(p, **{"so treat early": "see [this shop](https://example.com/buy), so treat early"}), "pb-links"),
        ("links: look-alike domain", BOT, lambda p: add_entry(p, **{"https://dalesai.com/#creators": "https://dalesai.com.example.net/"}), "pb-links"),
        ("links: mailto elsewhere", BOT, lambda p: add_entry(p, **{"mailto:hello@dalesai.com": "mailto:someone@example.com"}), "pb-links"),
        # links between our own pages
        ("good: links to a playbook, a skill and a section", BOT, lambda p: add_entry(p, **{"so treat early": "see [this](/playbooks/missed-call-text-back/), [this](/skills/teach-ai-your-writing-voice/) and [this](https://dalesai.com/#services), so treat early"}), None),
        ("site links: a playbook that doesn't exist", BOT, lambda p: add_entry(p, **{"so treat early": "see [this](/playbooks/not-a-real-playbook/), so treat early"}), "site-links"),
        ("site links: a made-up section", BOT, lambda p: add_entry(p, **{"https://dalesai.com/#creators": "https://dalesai.com/#pricing"}), "site-links"),
        ("duplicates: same title idea", BOT, lambda p: add_entry(p, **{"title: Test a product idea before you build it": "title: Text back every single missed call"}), "pb-duplicates"),
        ("pages: CSP blocks the fonts", playbooks.OWNER_LOGIN, lambda p: edit(p / "_headers", "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com", "style-src 'self' 'unsafe-inline'"), "pb-pages"),
        ("build: broken entry stops build", playbooks.OWNER_LOGIN, lambda p: (p / entry).write_text("no front matter at all", encoding="utf-8"), "build"),
    ]

    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        real = copy_site(args.site, Path(tmp) / "real")
        base = copy_site(args.site, Path(tmp) / "base")
        keep_seeds(base)
        with (base / playbooks.BACKLOG).open("a", encoding="utf-8") as fh:
            fh.write(TEST_TOPIC + "\n")
        for i, (name, who, breaker, target) in enumerate(cases):
            site = copy_site(base, Path(tmp) / f"case{i}")
            breaker(site)
            results, report = run(site, base, who)
            if target is None:
                ok = report.passed
                got = "PASS" if ok else "FAIL (" + ", ".join(r for r, v in results.items() if not v) + ")"
            else:
                ok = results.get(target) is False
                got = f"{target} FAIL" if ok else f"{target} did NOT fail"
            failures += not ok
            print(f"{'ok  ' if ok else 'BAD '} {name:<52} {got}")
            shutil.rmtree(site)
        # The live deploy path: no base, no author, real entries only.
        results, report = run(real, None, None)
        print(f"{'ok  ' if report.passed else 'BAD '} {'deploy path (no pull request)':<52} {'PASS' if report.passed else 'FAIL'}")
        failures += not report.passed

    print(f"RESULT: {'PASS' if not failures else 'FAIL'} ({len(cases) + 1 - failures}/{len(cases) + 1} cases behaved)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
