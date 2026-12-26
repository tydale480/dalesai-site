#!/usr/bin/env python3
"""Prove that a publish tells search engines about the right pages, and only those.

Builds throwaway copies of the site and "publishes" them to a small stand-in on this
computer that plays the live site and IndexNow. Nothing reaches the real ones, and
nothing in the real site folder is changed.

Usage:
    python3 tools/test_indexnow.py [--site DIR]

Standard library only.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import os
import re
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build as site_build  # noqa: E402
import indexnow  # noqa: E402
import series  # noqa: E402
from test_guides import skill  # noqa: E402
from test_playbook_rules import copy_site, edit  # noqa: E402

HOME = "https://dalesai.com/"
ACCOUNT = "0123456789abcdef0123456789abcdef"  # made up


class StandIn(ThreadingHTTPServer):
    """The live site (GET) and IndexNow (POST) in one."""

    daemon_threads = True

    def __init__(self) -> None:
        super().__init__(("127.0.0.1", 0), Handler)
        self.folder: Path | None = None   # what is live now; None answers every address with an error
        self.after: tuple[int, Path] | None = None  # so many more questions, then this folder is live
        self.broken: set[str] = set()     # paths that answer with an error
        self.answers: list[int] = []      # what IndexNow answers, one by one
        self.got: list[tuple[str, dict]] = []  # what was sent to it

    @property
    def address(self) -> str:
        return f"http://127.0.0.1:{self.server_port}"


class Handler(BaseHTTPRequestHandler):
    server: StandIn

    def log_message(self, *args: object) -> None:
        pass

    def answer(self, code: int, body: bytes = b"") -> None:
        self.send_response(code)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self) -> None:
        s = self.server
        if s.after:
            looks, folder = s.after
            s.after = (looks - 1, folder) if looks else None
            if not looks:
                s.folder = folder
        if s.folder is None or self.path in s.broken:
            return self.answer(503)
        rel = self.path.lstrip("/")
        for name in ([rel + "index.html"] if rel.endswith("/") or not rel else [rel, rel + ".html"]):
            if (s.folder / name).is_file():
                return self.answer(200, (s.folder / name).read_bytes())
        self.answer(404, (s.folder / "404.html").read_bytes())

    def do_POST(self) -> None:
        body = self.rfile.read(int(self.headers["Content-Length"]))
        self.server.got.append((self.headers["Content-Type"], json.loads(body)))
        self.answer(self.server.answers.pop(0) if self.server.answers else 200)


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

    stand = StandIn()
    threading.Thread(target=stand.serve_forever, daemon=True).start()
    indexnow.LIVE_URL, indexnow.API_URL = stand.address, stand.address + "/indexnow"
    indexnow.PAUSE, indexnow.ONLINE_WAIT = 0.01, 0.5
    key = indexnow.key_for(ACCOUNT)

    with tempfile.TemporaryDirectory() as tmp:
        plan = Path(tmp) / "plan.json"
        count = 0

        def built(change=lambda site: None) -> Path:
            """A fresh copy of the site with something changed, built. Returns its dist folder."""
            nonlocal count
            count += 1
            site = copy_site(args.site, Path(tmp) / f"site{count}")
            change(site)
            site_build.build(site, site / "dist")
            return site / "dist"

        def half(name: str, dist: Path, **env: str) -> tuple[int, str]:
            old = dict(os.environ)
            for gone in ("CLOUDFLARE_ACCOUNT_ID", "GITHUB_ACTIONS"):
                os.environ.pop(gone, None)
            os.environ.update(env)
            out = io.StringIO()
            try:
                with contextlib.redirect_stdout(out), contextlib.redirect_stderr(out):
                    code = indexnow.main([name, "--dist", str(dist), "--plan", str(plan)])
            finally:
                os.environ.clear()
                os.environ.update(old)
            return code, out.getvalue()

        def publish(live: Path | None, new: Path, answers: tuple[int, ...] = (200,), looks: int = 1, broken: tuple[str, ...] = ()) -> tuple[list[str], str]:
            """Both halves with the upload in between. Returns the addresses IndexNow got, and what was printed."""
            plan.unlink(missing_ok=True)
            stand.folder, stand.after, stand.broken, stand.got, stand.answers = live, None, set(broken), [], list(answers)
            text = half("prepare", new, CLOUDFLARE_ACCOUNT_ID=ACCOUNT)[1]
            stand.after = (looks, new)  # the upload takes a moment to come online
            text += half("send", new)[1]
            return (stand.got[-1][1]["urlList"] if stand.got else []), text

        def with_key(dist: Path) -> Path:
            (dist / f"{key}.txt").write_text(key, encoding="utf-8")
            return dist

        everything = indexnow.addresses((built() / "sitemap.xml").read_bytes())
        pages = lambda *paths: sorted(HOME + p for p in paths)

        # ---- the first publish with it
        now = built()
        got, text = publish(built(), now)
        say(got == everything and len(got) > 20, f"the first time, all {len(everything)} pages are sent", got)
        kind, body = stand.got[0]
        say(kind == "application/json; charset=utf-8" and body == {"host": "dalesai.com", "key": key, "urlList": everything}, "the message has the form IndexNow asks for", (kind, body))
        say((now / f"{key}.txt").read_bytes() == key.encode() and bool(re.fullmatch(r"[0-9a-f]{32}", key)), "the key file has the key as its name and as its only text")
        say(not [a for a in everything if "/skills/files" in a or "404" in a], "the page with the free pack and the 404 page are never sent")

        # ---- later ones: only what says something new
        def changes(name: str, change, want: list[str]) -> None:
            got, text = publish(now, built(change))
            say(sorted(got) == sorted(want), name, got or text)

        changes("nothing changed: nothing is sent", lambda s: None, [])
        say(not stand.got, "and IndexNow isn't even asked", stand.got)
        changes("only a script and the looks changed: nothing is sent",
                lambda s: [edit(s / f, "</style>", ".made-up{color:red}</style>") or edit(s / f, "</body>", "<script>var madeUp=1</script></body>") for f in ("lab.html", "creators.html")], [])
        changes("one new sentence: that page is sent", lambda s: edit(s / "lab.html", "</main>", "<p>One more test.</p></main>"), pages("lab"))
        changes("a new title: that page is sent", lambda s: edit(s / "services.html", "<title>", "<title>New: "), pages("services"))
        changes("a new description: that page is sent", lambda s: edit(s / "creators.html", '<meta name="description" content="', '<meta name="description" content="New: '), pages("creators"))
        changes("new facts for search engines: that page is sent", lambda s: edit(s / "index.html", '"founder":', '"slogan":"Made up","founder":'), pages(""))
        changes("a new picture description: that page is sent", lambda s: edit(s / "creators.html", ' alt="', ' alt="New: '), pages("creators"))
        changes("a link that leads somewhere else: that page is sent", lambda s: edit(s / "guides.html", "</main>", '<a href="/lab"></a></main>'), pages("guides"))

        high = max(e.number() for e in series.load(args.site, series.SKILLS)) + 1
        new_skill = lambda s: skill(s, number=str(high), slug="made-up-skill", title="A made-up skill", audience="business", published="2099-01-06", last_checked="2099-01-06")
        more = built(new_skill)
        got, text = publish(now, more)
        lists = pages("", "guides", "services", "skills/", "skills/made-up-skill/")
        say(set(lists) <= set(got), "a new skill: its page and the pages that list it are sent", got)
        others = [a for a in got if a not in lists]
        say(all(a.startswith(HOME + "skills/") for a in others), "and no page about something else", others)
        got, text = publish(with_key(more), built())
        say(HOME + "skills/made-up-skill/" in got and set(lists) <= set(got) and "1 gone" in text, "a page that was taken down is sent too", got)
        got, _ = publish(now, with_key(built()))
        say(got == [], "after that, the same version again sends nothing", got)

        # ---- the live site is slow, broken or not there
        changed = built(lambda s: edit(s / "lab.html", "</main>", "<p>One more test.</p></main>"))
        got, text = publish(now, changed, looks=5)
        say(got == pages("lab"), "it waits until the new pages are online", text)
        got, text = publish(now, changed, looks=10**6)
        say(got == [] and "nothing sent: the new pages weren't online" in text, "if they never come online, nothing is sent and it says so", text)
        fresh = built()
        got, text = publish(None, fresh)
        say(got == [] and text.count("nothing sent") == 2 and "503" in text, "if the live site can't be read, nothing is sent and it says so", text)
        say((fresh / f"{key}.txt").is_file(), "the key file goes online even then, so the next publish isn't taken for the first one")
        got, text = publish(now, changed, broken=("/creators",))
        say(got == pages("lab") and "sent 1 of 2" in text and f"new version: {HOME}creators" in text, "a page that stays broken is left out and named, the others are sent", text)
        lost = built(lambda s: edit(s / "lab.html", "</main>", "<p>One more test.</p></main>"))
        stand.folder, stand.after, stand.broken, stand.got = now, None, set(), []
        half("prepare", lost, CLOUDFLARE_ACCOUNT_ID=ACCOUNT)
        (lost / f"{key}.txt").unlink()
        stand.folder = lost
        text = half("send", lost)[1]
        say(not stand.got and "nothing sent: the key file isn't online" in text, "if the key file got lost in the upload, nothing is sent and it says so", text)

        # ---- what IndexNow can answer
        for codes, sent, words, tries in (
                ((200,), True, "sent 1 of 1 addresses (answer 200)", 1), ((202,), True, "answer 202, it checks the key next", 1),
                ((429, 200), True, "answer 200", 2), ((503, 500, 202), True, "answer 202", 3),
                ((500, 502, 503), False, "nothing sent: IndexNow answered 503", 3), ((403,), False, "answered 403: it couldn't find the key file", 1),
                ((400,), False, "answered 400", 1), ((422,), False, "answered 422", 1)):
            _, text = publish(now, changed, answers=codes)
            say(words in text and ("nothing sent" not in text) == sent and len(stand.got) == tries, f"IndexNow answers {', then '.join(map(str, codes))}: {'fine' if sent else 'it says what is wrong'}", (text, len(stand.got)))

        # ---- the key
        say(indexnow.key_for(ACCOUNT) == key != indexnow.key_for(ACCOUNT[::-1]), "the key stays the same, and another account gets another one")
        stand.folder, stand.after, stand.broken = now, None, set()
        code, text = half("prepare", changed, CLOUDFLARE_ACCOUNT_ID=ACCOUNT, GITHUB_ACTIONS="true")
        lines = text.splitlines()
        say(code == 0 and lines[0] == f"::add-mask::{key}" and not [x for x in lines[1:] if key in x] and ACCOUNT not in text, "on GitHub the key is hidden before anything else is printed, and the account number never shows", lines[1:])
        text = half("send", changed, GITHUB_ACTIONS="true")[1]
        say(key not in text, "the second half doesn't print it either")
        fresh = built()
        plan.unlink(missing_ok=True)
        code, text = half("prepare", fresh, GITHUB_ACTIONS="true")
        say(code == 1 and text.startswith("::warning::") and not plan.exists() and not list(fresh.glob("*.txt.*")) and {p.name for p in fresh.glob("*.txt")} == {"robots.txt", "llms.txt"}, "without the account number there is no key file, no list and a warning", text)
        say(not [p for p in args.site.rglob("*") if p.is_file() and ".git" not in p.parts and "dist" not in p.parts and key in p.name], "the site folder has no key file")

    # ---- the publish itself
    steps = re.split(r"\n      - ", (args.site / ".github/workflows/deploy.yml").read_text(encoding="utf-8"))
    at = lambda words: next((i for i, s in enumerate(steps) if words in s), -1)
    first, upload, second = at("indexnow.py prepare"), at("pages deploy dist"), at("indexnow.py send")
    say(0 < at("tools/build.py") < first < upload < second, "the publish runs both halves, one before and one after the upload", (first, upload, second))
    say(all("continue-on-error: true" in steps[i] and "timeout-minutes:" in steps[i] for i in (first, second)), "neither of them can stop a publish or hold it up")
    say("continue-on-error" not in steps[upload], "the upload itself is as strict as before")

    print(f"RESULT: {'PASS' if not bad else 'FAIL'} ({total - bad}/{total} cases behaved)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
