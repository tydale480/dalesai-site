#!/usr/bin/env python3
"""Prove the Skills and AI news rules both ways, on throwaway copies of the site.

Works like tools/test_playbook_rules.py and shares its helpers: a good case must
PASS, and every broken case must FAIL on the rule it targets. Nothing in the
real site folder is changed, and no source links are loaded.

Usage:
    python3 tools/test_series_rules.py [--site DIR]
"""
from __future__ import annotations

import argparse
import datetime as dt
import shutil
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import playbooks  # noqa: E402
import series  # noqa: E402
import test_playbook_rules as helpers  # noqa: E402
from test_playbook_rules import DEAD, OWNER_BRANCH, copy_site, edit, keep_seeds, run  # noqa: E402

helpers.TODAY = dt.date(2026, 12, 24)  # a week after the first news issue
SKILL_WRITER = (playbooks.OWNER_LOGIN, "claude/skill-test")
NEWS_WRITER = (playbooks.OWNER_LOGIN, "claude/news-test")
PLAYBOOK_WRITER = (playbooks.OWNER_LOGIN, "claude/playbook-test")
OTHER_CLAUDE = (playbooks.OWNER_LOGIN, "claude/tidy-up")
TOPIC = "- [ ] Throwaway topic for the rule tests"
HOME = ("Replies within one business day", "Replies within a business day")

SKILL = """---
title: Turn messy notes into a clear to-do list
slug: notes-to-a-to-do-list
number: 3
audience: both
summary: Paste in rough notes from a call or a busy day and get back a short list of tasks, each with an owner and a date where you gave one.
minutes: 5
published: 2026-12-24
last_checked: 2026-12-24
---

## When to use it

{filler}

## Steps

1. Copy your notes as they are.
2. Paste them under the prompt.

## The prompt

```
Read my notes and list every task in them. For each task give the owner and the date, but only if the notes say so. Put anything unclear in a separate list of questions. Don't add tasks I didn't write.
```

## Example

```
Call the supplier. Owner: Sam. Date: not given.
```

## Watch out for

- Check the list against your notes before you act on it.
"""
FILLER = ("Use this after a call or a long day when the notes are all in one pile and nothing has an owner. "
          "It works best while the details are still fresh in your head. ") * 9

ISSUE = """---
title: A quiet week with two changes worth knowing
slug: 2026-12-24
summary: Three short stories for small businesses and creators, with a plain explanation of what each one changes and a source you can open.
published: 2026-12-24
---

## The short version

{filler}

## What happened

### First story

A company changed how its assistant asks for permission.[^1]

### Second story

A video app raised its price to $12 a month.[^2]

### Third story

A platform updated its labels for AI images.[^3]

## What it means for you

- Check the settings you already use before you change tools.

## Sources

- [First source](https://one.example.org/story)
- [Second source](https://two.example.org/story)
- [Third source](https://three.example.org/story)
"""

MAC_TEST = """---
title: Two sample models on one sample Mac
slug: two-sample-models
summary: A made-up test for the rule checks. One sample model is faster, the other makes fewer mistakes, and neither one is real.
published: 2026-12-19
tested_on: a sample Mac
---

## The short version

{filler}

## The results

| Test | First | Second |
|---|---|---|
| Sample puzzles (40) | 38 | **40** |
| Sample wait | **4 seconds** | 21 seconds |

The first one was five times faster and got 38 out of 40 right.

## What it means for your Mac

- Check your memory first.

## How I tested

A script graded every answer.

## Sources

- [First source](https://one.example.org/model)
"""


TABS = [   # the whole title, and what is left of it in the browser tab and in Google's results
    ("Teach an AI to write in your voice · DalesAI Skills", "Teach an AI to write in your voice · DalesAI Skills"),
    ("Reply to a bad review without making it worse · DalesAI Skills", "Reply to a bad review without making it worse · DalesAI"),
    ("Turn your audience's questions into a product idea · DalesAI Playbooks", "Turn your audience's questions into a product idea · DalesAI"),
    ("Qwen4 or Muse Glimmer? I tested two free AI models on my Mac · DalesAI News", "Qwen4 or Muse Glimmer? I tested two free AI models on my Mac"),
    ("Free Claude gets a stronger model, and Google's cheaper Gemini rolls out · DalesAI News", "Free Claude gets a stronger model · DalesAI News"),
    ("One very long headline about a single story that can't be cut anywhere · DalesAI News", "One very long headline about a single story that can't be cut anywhere"),
]


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()

    def put(path: str, template: str, swap: dict[str, str]):
        text = template.format(filler=FILLER.strip())
        for old, new in swap.items():
            if old not in text:
                raise SystemExit(f"test setup: '{old[:40]}' not found in the sample")
            text = text.replace(old, new)
        return lambda p: (p / path).write_text(text, encoding="utf-8")

    def skill(swap: dict[str, str] | None = None, name: str = "notes-to-a-to-do-list"):
        return put(f"skills/entries/{name}.md", SKILL, swap or {})

    def issue(swap: dict[str, str] | None = None, name: str = "2026-12-24"):
        return put(f"news/issues/{name}.md", ISSUE, swap or {})

    def mac_test(swap: dict[str, str] | None = None, name: str = "two-sample-models"):
        write = put(f"news/mac-tests/{name}.md", MAC_TEST, swap or {})
        return lambda p: ((p / "news/mac-tests").mkdir(exist_ok=True), write(p))

    def both(*steps):
        return lambda p: [s(p) for s in steps]

    def home(p: Path) -> None:
        edit(p / "index.html", *HOME)

    def tick(p: Path) -> None:
        edit(p / "skills/backlog.md", TOPIC, TOPIC.replace("[ ]", "[x]") + " (notes-to-a-to-do-list)")

    second = skill({"slug: notes-to-a-to-do-list": "slug: second-one", "number: 3": "number: 4",
                    "title: Turn messy notes into a clear to-do list": "title: Something else entirely here",
                    "Paste in rough notes from a call or a busy day and get back a short list of tasks, each with an owner and a date where you gave one.":
                    "Words that share nothing with the other sample, so only the limit of one per pull request is being tested by this case."}, "second-one")

    # name, (author, branch), how to break the copy, rule that must FAIL or None for PASS
    cases = [
        ("good: skill writer adds skill 3 and ticks the backlog", SKILL_WRITER, both(skill(), tick), None),
        ("good: news writer adds an issue", NEWS_WRITER, issue(), None),
        ("good: owner changes index.html", OWNER_BRANCH, home, None),
        ("good: a skill with a Sources section", SKILL_WRITER, skill({"before you act on it.\n": "before you act on it.[^1]\n\n## Sources\n\n- [A help page](https://one.example.org/help)\n"}), None),
        # one writer, one folder
        ("files: skill writer edits index.html", SKILL_WRITER, both(skill(), home), "pb-files"),
        ("files: skill writer adds a news issue", SKILL_WRITER, issue(), "pb-files"),
        ("files: skill writer edits the playbooks backlog", SKILL_WRITER, both(skill(), lambda p: edit(p / "playbooks/backlog.md", "# Playbooks backlog", "# Playbooks")), "pb-files"),
        ("files: skill writer edits its own rules", SKILL_WRITER, both(skill(), lambda p: edit(p / "tools/series.py", "MINUTES_MAX = 30", "MINUTES_MAX = 300")), "pb-files"),
        ("files: skill writer adds two skills", SKILL_WRITER, both(skill(), second), "pb-files"),
        ("files: skill writer deletes a skill", SKILL_WRITER, lambda p: (p / "skills/entries/reply-to-a-bad-review.md").unlink(), "pb-files"),
        ("files: news writer adds a skill", NEWS_WRITER, skill(), "pb-files"),
        ("files: news writer edits the skills backlog", NEWS_WRITER, both(issue(), tick), "pb-files"),
        ("files: playbook writer adds a skill", PLAYBOOK_WRITER, skill(), "pb-files"),
        ("files: any other claude/ branch adds a skill", OTHER_CLAUDE, skill(), "pb-files"),
        ("files: another account adds a skill", "someone-else", skill(), "pb-files"),
        ("files: skill writer, branch in capitals", (playbooks.OWNER_LOGIN, "Claude/Skill-Test"), both(skill(), home), "pb-files"),
        # skills
        ("skill: number skips ahead", SKILL_WRITER, skill({"number: 3": "number: 5"}), "sk-entries"),
        ("skill: number used twice", SKILL_WRITER, skill({"number: 3": "number: 2"}), "sk-entries"),
        ("skill: slug doesn't match the file", SKILL_WRITER, skill({"slug: notes-to-a-to-do-list": "slug: notes"}), "sk-entries"),
        ("skill: audience not allowed", SKILL_WRITER, skill({"audience: both": "audience: everyone"}), "sk-entries"),
        ("skill: 45 minutes", SKILL_WRITER, skill({"minutes: 5": "minutes: 45"}), "sk-entries"),
        ("skill: missing summary", SKILL_WRITER, skill({"summary: Paste": "note: Paste"}), "sk-entries"),
        ("skill: checked a month ago", SKILL_WRITER, skill({"2026-12-24": "2026-11-20"}), "sk-entries"),
        ("skill: same idea as a live skill", SKILL_WRITER, skill({"title: Turn messy notes into a clear to-do list": "title: Teach an AI to write in your own voice"}), "sk-entries"),
        ("skill: same idea as a playbook", SKILL_WRITER, skill({"title: Turn messy notes into a clear to-do list": "title: Text back every single missed call"}), "sk-entries"),
        ("skill: section missing", SKILL_WRITER, skill({"## Watch out for": "## Limits"}), "sk-format"),
        ("skill: prompt not in a copy box", SKILL_WRITER, skill({"```\nRead my notes": "Read my notes", "I didn't write.\n```": "I didn't write."}), "sk-format"),
        ("skill: prompt box never closed", SKILL_WRITER, skill({"I didn't write.\n```": "I didn't write."}), "sk-format"),
        ("skill: steps aren't numbered", SKILL_WRITER, skill({"1. Copy": "- Copy", "2. Paste": "- Paste"}), "sk-format"),
        ("skill: too long", SKILL_WRITER, skill({"1. Copy your notes": "1. " + "Copy your notes again and again. " * 90 + "Copy your notes"}), "sk-format"),
        ("skill: a price", SKILL_WRITER, skill({"Check the list": "It saves $40 a week. Check the list"}), "sk-truth"),
        ("skill: a statistic with no source", SKILL_WRITER, skill({"Check the list": "It cuts the work by 70%. Check the list"}), "sk-truth"),
        ("skill: implies clients", SKILL_WRITER, skill({"Check the list": "Our clients love this. Check the list"}), "sk-truth"),
        ("skill: em dash", SKILL_WRITER, skill({"Check the list": "Check — twice — the list"}), "sk-truth"),
        ("skill: HTML in the prompt box", SKILL_WRITER, skill({"Read my notes": "<script>alert(1)</script> Read my notes"}), "sk-truth"),
        ("skill: outside link in the text", SKILL_WRITER, skill({"Check the list": "Use [this app](https://example.com/buy). Check the list"}), "sk-links"),
        # news
        ("news: dated a week ahead", NEWS_WRITER, issue({"2026-12-24": "2026-12-31"}, "2026-12-31"), "nw-entries"),
        ("news: three days after the last issue", NEWS_WRITER, issue({"2026-12-24": "2026-12-20"}, "2026-12-20"), "nw-entries"),
        ("news: slug isn't the date", NEWS_WRITER, issue({"slug: 2026-12-24": "slug: big-week"}, "big-week"), "nw-entries"),
        ("news: only two stories", NEWS_WRITER, issue({"### Third story\n\n": ""}), "nw-format"),
        ("news: a story with no source", NEWS_WRITER, issue({"for permission.[^1]": "for permission."}), "nw-format"),
        ("news: section missing", NEWS_WRITER, issue({"## What it means for you": "## Thoughts"}), "nw-format"),
        ("news: a price with no source", NEWS_WRITER, issue({"before you change tools.": "before you change tools. Most cost $20 a month."}), "nw-truth"),
        ("news: footnote to nowhere", NEWS_WRITER, issue({"AI images.[^3]": "AI images.[^9]"}), "nw-truth"),
        ("news: two sources", NEWS_WRITER, issue({"- [Third source](https://three.example.org/story)\n": ""}), "nw-links"),
        ("news: dead source", NEWS_WRITER, issue({"https://three.example.org/story": DEAD}), "nw-links"),
        ("news: http source", NEWS_WRITER, issue({"https://three": "http://three"}), "nw-links"),
        # Mac tests: listed with the news, two days after an issue here, with their own rules
        ("good: owner adds a Mac test", OWNER_BRANCH, mac_test(), None),
        ("good: a Mac test doesn't hold up the weekly issue", OWNER_BRANCH, both(mac_test({"published: 2026-12-19": "published: 2026-12-23"}), issue()), None),
        ("good: the home page links to a Mac test", OWNER_BRANCH, both(mac_test(), lambda p: edit(p / "index.html", 'href="/skills/"', 'href="/news/two-sample-models/"')), None),
        ("files: news writer adds a Mac test", NEWS_WRITER, mac_test(), "pb-files"),
        ("mac test: address is a date", OWNER_BRANCH, mac_test({"slug: two-sample-models": "slug: 2026-12-19"}, "2026-12-19"), "mt-entries"),
        ("mac test: doesn't say which Mac", OWNER_BRANCH, mac_test({"tested_on: a sample Mac\n": ""}), "mt-entries"),
        ("mac test: a month old", OWNER_BRANCH, mac_test({"published: 2026-12-19": "published: 2026-11-19"}), "mt-entries"),
        ("mac test: section missing", OWNER_BRANCH, mac_test({"## How I tested": "## Method"}), "mt-format"),
        ("mac test: no results table", OWNER_BRANCH, mac_test({"| Test | First | Second |\n|---|---|---|\n| Sample puzzles (40) | 38 | **40** |\n| Sample wait | **4 seconds** | 21 seconds |\n": ""}), "mt-format"),
        ("mac test: a table row is missing a cell", OWNER_BRANCH, mac_test({"| 38 | **40** |": "| 38 |"}), "mt-format"),
        ("mac test: table has no |---| row", OWNER_BRANCH, mac_test({"|---|---|---|\n": ""}), "mt-format"),
        ("mac test: a price with no source", OWNER_BRANCH, mac_test({"Check your memory first.": "The Mac costs $3,000."}), "mt-truth"),
        ("mac test: footnote to nowhere", OWNER_BRANCH, mac_test({"Check your memory first.": "Check your memory first.[^4]"}), "mt-truth"),
        ("mac test: HTML in the table", OWNER_BRANCH, mac_test({"Sample puzzles (40)": "<b>Sample puzzles</b>"}), "mt-truth"),
        ("mac test: dead source", OWNER_BRANCH, mac_test({"https://one.example.org/model": DEAD}), "mt-links"),
        # links between our own pages
        ("good: skill links to a skill, a playbook and itself", SKILL_WRITER, skill({"Check the list": "See [this](/skills/reply-to-a-bad-review/), [this](https://dalesai.com/playbooks/missed-call-text-back/) and [this](/skills/notes-to-a-to-do-list/). Check the list"}), None),
        ("good: skill link without the last slash", SKILL_WRITER, skill({"Check the list": "See [this](/skills/reply-to-a-bad-review). Check the list"}), None),
        ("good: news links to a skill", NEWS_WRITER, issue({"before you change tools.": "before you change tools. Start with [this](/skills/teach-ai-your-writing-voice/)."}), None),
        ("good: an address _redirects sends elsewhere", OWNER_BRANCH, both(lambda p: (p / "_redirects").write_text("/old/* /skills/:splat 301\n", encoding="utf-8"), lambda p: edit(p / "404.html", 'href="/"', 'href="/old/page"')), None),
        ("site links: a skill that doesn't exist", SKILL_WRITER, skill({"Check the list": "See [this](/skills/not-a-real-skill/). Check the list"}), "site-links"),
        ("site links: same, as a full address", SKILL_WRITER, skill({"Check the list": "See [this](https://www.dalesai.com/skills/not-a-real-skill/). Check the list"}), "site-links"),
        ("site links: right skill, wrong capitals", SKILL_WRITER, skill({"Check the list": "See [this](/skills/Reply-To-A-Bad-Review/). Check the list"}), "site-links"),
        ("site links: the backlog, which isn't published", SKILL_WRITER, skill({"Check the list": "See [this](/skills/backlog.md). Check the list"}), "site-links"),
        ("site links: news links to a missing issue", NEWS_WRITER, issue({"before you change tools.": "before you change tools. See [last week](/news/2026-12-10/)."}), "site-links"),
        ("site links: dead link on the home page", OWNER_BRANCH, lambda p: edit(p / "index.html", 'href="/skills/"', 'href="/skill/"'), "site-links"),
        ("site links: missing picture on the home page", OWNER_BRANCH, lambda p: (p / "img/boone-shelf.webp").unlink(), "site-links"),
        ("site links: dead address in sitemap.xml", OWNER_BRANCH, lambda p: edit(p / "sitemap.xml", "<loc>https://dalesai.com/</loc>", "<loc>https://dalesai.com/gone/</loc>"), "site-links"),
        ("site links: a linked skill is deleted", OWNER_BRANCH, both(skill({"Check the list": "See [this](/skills/reply-to-a-bad-review/). Check the list"}), lambda p: (p / "skills/entries/reply-to-a-bad-review.md").unlink()), "site-links"),
        # pages
        ("pages: CSP blocks the fonts", OWNER_BRANCH, lambda p: edit(p / "_headers", "style-src 'self' 'unsafe-inline' https://fonts.googleapis.com", "style-src 'self' 'unsafe-inline'"), "sk-pages"),
        ("build: a broken skill stops the build", OWNER_BRANCH, lambda p: (p / "skills/entries/broken.md").write_text("no front matter", encoding="utf-8"), "build"),
    ]

    failures = 0
    with tempfile.TemporaryDirectory() as tmp:
        real = copy_site(args.site, Path(tmp) / "real")
        base = copy_site(args.site, Path(tmp) / "base")
        keep_seeds(base)
        with (base / "skills/backlog.md").open("a", encoding="utf-8") as fh:
            fh.write(TOPIC + "\n")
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
            print(f"{'ok  ' if ok else 'BAD '} {name:<54} {got}")
            shutil.rmtree(site)
        for full, tab in TABS:
            got = playbooks.tab_title(full)
            ok = got == tab and (len(got) <= playbooks.TAB_MAX or got == full.split(" · ")[0])
            failures += not ok
            print(f"{'ok  ' if ok else 'BAD '} {'tab title: ' + full[:40]:<54} {got}")
        results, report = run(real, None, None)
        print(f"{'ok  ' if report.passed else 'BAD '} {'deploy path (no pull request)':<54} {'PASS' if report.passed else 'FAIL'}")
        failures += not report.passed

    total = len(cases) + len(TABS) + 1
    print(f"RESULT: {'PASS' if not failures else 'FAIL'} ({total - failures}/{total} cases behaved)")
    return 1 if failures else 0


if __name__ == "__main__":
    sys.exit(main())
