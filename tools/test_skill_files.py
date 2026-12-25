#!/usr/bin/env python3
"""Prove the ready-made skill files, the sign-up box and the functions rule.

Builds throwaway copies of the site: as it is, with a new skill, with the box
switched on (a made-up form number, nothing is ever sent), and with one thing
broken at a time. A good copy must PASS every rule. A broken one must stop the
build or FAIL on the rule it targets. Nothing in the real site folder is changed.

Usage:
    python3 tools/test_skill_files.py [--site DIR]

Standard library only.
"""
from __future__ import annotations

import argparse
import contextlib
import io
import json
import re
import sys
import tempfile
import zipfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build as site_build  # noqa: E402
import check_site  # noqa: E402
import playbooks  # noqa: E402
import signup  # noqa: E402
import skill_files  # noqa: E402
from test_guides import skill  # noqa: E402
from test_playbook_rules import copy_site, edit, fake_fetch  # noqa: E402

FORM = "1234567"
PLUGIN, ZIP = f"{skill_files.PACK}.plugin", f"{skill_files.PACK}.zip"
FOLDER = Path(skill_files.FOLDER)


@contextlib.contextmanager
def box_on(number: str = FORM):
    before, signup.KIT_FORM_ID = signup.KIT_FORM_ID, number
    try:
        yield
    finally:
        signup.KIT_FORM_ID = before


def made(site: Path) -> Path:
    site_build.build(site, site / "dist")
    return site / "dist"


def rules(site: Path) -> dict[str, tuple[bool, str]]:
    """Every rule of the check that guards the live site, except loading the source links."""
    playbooks.fetch_status = fake_fetch
    with contextlib.redirect_stdout(io.StringIO()):
        report = check_site.check(site)
    return {rule: (ok, detail) for ok, rule, detail in report.results}


def pages(out: Path) -> dict[str, str]:
    return {p.relative_to(out).as_posix(): p.read_text(encoding="utf-8") for p in sorted(out.rglob("*.html"))}


def inside(path: Path) -> dict[str, str]:
    with zipfile.ZipFile(path) as z:
        if z.testzip():
            raise SystemExit(f"{path.name} is damaged")
        return {n: z.read(n).decode("utf-8") for n in z.namelist()}


def contrast(a: str, b: str) -> float:
    """How well two colors stand apart, 1 to 21 (WCAG). Text needs 4.5, very easy to read is 7."""
    def light(c: str) -> float:
        v = [int(c[i:i + 2], 16) / 255 for i in (1, 3, 5)]
        v = [x / 12.92 if x <= .04045 else ((x + .055) / 1.055) ** 2.4 for x in v]
        return .2126 * v[0] + .7152 * v[1] + .0722 * v[2]
    hi, lo = sorted((light(a), light(b)), reverse=True)
    return (hi + .05) / (lo + .05)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--site", type=Path, default=Path(__file__).resolve().parent.parent)
    args = parser.parse_args()
    bad = total = 0
    signup.KIT_FORM_ID = ""   # every case says for itself whether the box is on

    def say(ok: bool, name: str, got: object = "") -> None:
        nonlocal bad, total
        total += 1
        bad += not ok
        print(f"{'ok  ' if ok else 'BAD '} {name}" + (f"   {str(got)[:400]}" if not ok else ""))

    with tempfile.TemporaryDirectory() as tmp:
        count = iter(range(1000))
        fresh = lambda: copy_site(args.site, Path(tmp) / f"site{next(count)}")
        real = skill_files.load(args.site)
        slugs = [e.slug for e in real]
        first, last = slugs[-1], slugs[0]

        # ---- the files
        site = fresh()
        out = made(site)
        files = out / FOLDER
        names = sorted(p.name for p in files.iterdir())
        each = [f"{s}.md" for s in slugs]
        say(names == sorted(["index.html", PLUGIN, ZIP, "skills.json", *each]), f"files: the page, two packs, the list and {len(slugs)} skills", names)
        before = {n: (files / n).read_bytes() for n in names}
        made(site)
        say(all((files / n).read_bytes() == data for n, data in before.items()), "files: the same skills give the same files, byte for byte")
        plugin, portable = inside(files / PLUGIN), inside(files / ZIP)
        say(json.loads(plugin[".claude-plugin/plugin.json"])["version"] == json.loads(portable["plugin.json"])["version"] == json.loads(before["skills.json"])["version"], "files: one version number everywhere")
        say(all(n.count("/") == 0 or n.startswith(("skills/", ".claude-plugin/")) for n in [*plugin, *portable]) and not any(n.startswith("/") or ".." in n for n in [*plugin, *portable]), "files: nothing in a pack can land outside its own folder")
        listed = {n: (out / n).read_text(encoding="utf-8") for n in ("sitemap.xml", "llms.txt")}
        say(not any("skills/files" in t for t in listed.values()), "files: not in sitemap.xml or llms.txt")
        page = pages(out)[f"{FOLDER}/index.html"]
        say('<meta name="robots" content="noindex">' in page and re.search(r"(?m)^/skills/files/\*\n  X-Robots-Tag: noindex$", (out / "_headers").read_text(encoding="utf-8")) is not None, "files: search engines are told to skip them")
        gets = re.findall(r'href="/skills/files/([^"]+)"[^>]*\bdownload\b', page)
        say(sorted(set(gets)) == sorted([PLUGIN, ZIP, *each]), "files: the page has a download for each of them", gets)
        say("/skills/files/skills.json" not in page and not any("\u2014" in t for t in [page, *plugin.values(), *portable.values()]), "files: no em dash anywhere")

        # ---- the buttons, one for each app, and what each of them shows
        apps = {a.key: a for a in skill_files.APPS}
        cut = re.split(r'<div class="body app a-([a-z]+)">', page.split("<h2>Good to know</h2>")[0])
        parts = dict(zip(cut[1::2], cut[2::2]))
        say(list(parts) == list(apps) == re.findall(r'<input class="fr" type="radio" name="app" id="a-([a-z]+)"', page) == re.findall(r'<label for="a-([a-z]+)">', page), "buttons: one for each app, with its own part, in the same order", list(parts))
        say(len(re.findall(r'<input class="fr"[^>]* checked>', page)) == 1 and f'id="a-{list(apps)[0]}" checked>' in page, "buttons: the first one is chosen when the page opens")
        say(all(f'<h2 class="top"><span>{apps[k].name}: ' in part and skill_files.LINK in part for k, part in parts.items()), "buttons: each part names its app and has the link")
        say(all(f"#a-{k}:checked~.app:not(.a-{k})" in page and f"#a-{k}:focus-visible~" in page for k in apps), "buttons: each one hides the other parts, and shows where the keyboard is")
        say(len({a.drawing for a in apps.values()}) == len({a.tint for a in apps.values()}) == len(apps) and page.count('<svg class="ic" viewBox="0 0 24 24" aria-hidden="true">') == 2 * len(apps), "buttons: each has its own drawing and color, and screen readers skip the drawing")
        say(all(contrast(a.tint, dark) >= 7 for a in apps.values() for dark in ("#170F09", "#0A0908")), "buttons: easy to read, chosen or not", {k: round(contrast(a.tint, "#170F09"), 1) for k, a in apps.items()})
        say(all(f"@keyframes {a.move}{{" in page for a in apps.values()) and 0 < page.find("prefers-reduced-motion:no-preference") < page.find("@keyframes"), "buttons: they only move for people who like movement")
        say(re.findall(r'<span class="ln">(.*)\n?</span>', parts["hermes"]) == [f"hermes skills install {skill_files.SITE_URL}/skills/files/{s}.md --yes" for s in slugs], "buttons: Hermes gets a line for each skill")

        # ---- the steps, as they were when the apps were really tried (2026-12-24)
        def in_order(part: str, *words: str) -> bool:
            at = [part.find(w) for w in words]
            return -1 not in at and at == sorted(at)
        say(in_order(parts["chatgpt"], "<strong>Plugins</strong>", "<strong>Add</strong>", "<strong>Add custom MCP server</strong>", "<strong>Name</strong>", "<strong>Server URL</strong>", skill_files.LINK, "<strong>No authentication</strong>", "<strong>I understand and want to continue</strong>", "<strong>Create as a plugin</strong>", "<strong>Connect DalesAI skills</strong>"), "steps: ChatGPT's buttons, all of them, in the order of the app")
        say(in_order(parts["grok"], "<strong>Connect apps</strong>", "<strong>Add a custom connector</strong>", "<strong>Remote HTTPS</strong>", "<strong>Server URL</strong>", skill_files.LINK, "<strong>Add plugin</strong>", "<strong>Connected</strong>"), "steps: Grok Bot's buttons, in the order of the app")
        say(in_order(parts["antigravity"], f"<pre>{skill_files.ANTIGRAVITY_ASK}</pre>", "<strong>Submit</strong>", "close the whole app and open it again", "<strong>MCP Servers</strong>", "<strong>+ Custom</strong>"), "steps: Antigravity gets the message that was tried, and only then the way by hand")
        say("Use DalesAI to help me reply to a bad review." in page.split("</h1>")[1].split("</p>")[0] and "Say &ldquo;DalesAI&rdquo; when you ask." in page and "own words" not in page, "steps: people are told to say the name, because without it ChatGPT answered by itself")

        # ---- a new skill
        site = fresh()
        skill(site, number=str(max(e.number() for e in real) + 1), slug="made-up-skill", title='A "made-up" skill: with <tags> & more', published="2099-01-06", last_checked="2099-01-06")
        out = made(site)
        files, new = out / FOLDER, json.loads((out / FOLDER / "skills.json").read_text(encoding="utf-8"))
        text = (files / "made-up-skill.md").read_text(encoding="utf-8")
        say(text == inside(files / PLUGIN)["skills/made-up-skill/SKILL.md"] == inside(files / ZIP)["skills/made-up-skill/SKILL.md"] == new["skills"][0]["text"], "new skill: in both packs, in the list and as its own file")
        version = lambda v: [int(x) for x in v.split(".")]
        say(version(new["version"]) > version(json.loads(before["skills.json"])["version"]), "new skill: the version number goes up", new["version"])
        head = re.match(r"---\nname: made-up-skill\ndescription: (\".*\")\n---\n", text)
        say(head is not None and json.loads(head[1]).startswith('A "made-up" skill: with <tags> & more. '), "new skill: quotes and colons in a title don't break the file's header", text[:200])
        page = pages(out)[f"{FOLDER}/index.html"]
        say(all(x in page for x in ('href="/skills/files/made-up-skill.md"', "/skills/files/made-up-skill.md --yes", f"{len(slugs) + 1} skills")) and "<tags>" not in page, "new skill: on the page for every app, and its title isn't read as code")
        site = fresh()
        entry = site / f"skills/entries/{first}.md"
        entry.write_text(re.sub(r"(?m)^last_checked: .*$", "last_checked: 2099-03-04", entry.read_text(encoding="utf-8")), encoding="utf-8")
        again = json.loads((made(site) / FOLDER / "skills.json").read_text(encoding="utf-8"))["version"]
        say(version(again) > version(json.loads(before["skills.json"])["version"]), "checked again: the version number goes up too", again)
        site = fresh()
        skill(site, number=str(max(e.number() for e in real) + 1), slug="files", published="2099-01-06", last_checked="2099-01-06")
        got = rules(site)
        say(got["build"][0] is False and "is taken" in got["build"][1] + got["sk-entries"][1], "a skill can't take the address of the files", got["build"])

        # ---- damaged files are noticed
        site = fresh()
        out = made(site)
        files = out / FOLDER

        def repack(name: str, change) -> bytes:
            texts = inside(files / name)
            change(texts)
            buf = io.BytesIO()
            with zipfile.ZipFile(buf, "w") as z:
                for n, t in texts.items():
                    z.writestr(n, t)
            return buf.getvalue()

        md, js = f"{first}.md", "skills.json"
        for name, target, data, reason in [
            ("a skill's file is missing", md, None, "missing"),
            ("a skill's file was changed", md, lambda b: b + b"One more line.\n", "differs from"),
            ("a footnote is left in a skill", md, lambda b: b.replace(b"## Steps", b"Like this.[^1]\n\n## Steps"), "still has [^1]"),
            ("a link that only works on the site", md, lambda b: b.replace(b"## Steps", b"[This](/skills/)\n\n## Steps"), "still has ](/"),
            ("the prompt differs from the page", md, lambda b: b.replace(b"```\n", b"```\nHello. ", 1), "doesn't have the prompt"),
            ("the header is broken", md, lambda b: b[4:], "doesn't start with its name"),
            ("the description is too long", md, lambda b: re.sub(rb'description: "', b'description: "' + b"Very " * 300, b, count=1), "characters"),
            ("a pack was cut off", PLUGIN, lambda b: b[:len(b) // 2], "can't be opened"),
            ("a pack has a file too many", PLUGIN, lambda b: repack(PLUGIN, lambda t: t.update({"hooks/run.sh": "echo hi"})), "holds the wrong files: hooks/run.sh"),
            ("a pack lacks a skill", ZIP, lambda b: repack(ZIP, lambda t: t.pop(f"skills/{last}/SKILL.md")), "holds the wrong files"),
            ("a pack got another name", ZIP, lambda b: repack(ZIP, lambda t: t.update({"plugin.json": '{"name": "other"}'})), "must stay"),
            ("the list has a wrong fingerprint", js, lambda b: re.sub(rb"sha256:[0-9a-f]{4}", b"sha256:0000", b, count=1), "doesn't match its file"),
            ("the list lacks a skill", js, lambda b: json.dumps({**json.loads(b), "skills": json.loads(b)["skills"][1:]}).encode(), "doesn't list every skill"),
        ]:
            path = files / target
            good = path.read_bytes()
            path.unlink() if data is None else path.write_bytes(data(good))
            probs = skill_files.file_problems(site, out)
            say(any(reason in p for p in probs), f"noticed: {name}", probs)
            path.write_bytes(good)
        say(skill_files.file_problems(site, out) == [], "and with everything put back, all is well")

        # ---- the sign-up box, off
        site = fresh()
        off = pages(made(site))
        got = rules(site)
        say(all(ok for ok, _ in got.values()), f"box off: all {len(got)} rules pass", {r: d for r, (ok, d) in got.items() if not ok})
        say(not any(signup.OPENER_RE.search(t) or any(x in t for x in ('id="signup"', signup.SKILLS_BOX, signup.KIT)) for t in off.values()), "box off: no box, no button and no link to it on any page")
        say(sorted(signup.ANY_MARK_RE.findall(off["index.html"])) == sorted(f"<!-- {s}signup:{n} -->" for n in ("css", "row", "button", "panel") for s in ("", "/")), "box off: its four places on the home page are empty and ready")

        # ---- the sign-up box, on
        with box_on():
            site = fresh()
            skill(site, number=str(max(e.number() for e in real) + 1), slug="made-up-skill", published="2026-12-24", last_checked="2026-12-24", title="A made-up skill with nothing in common")
            on = pages(made(site))
            got = rules(site)
            say(all(ok for ok, _ in got.values()), f"box on: all {len(got)} rules pass", {r: d for r, (ok, d) in got.items() if not ok})
            boxes = {n: re.findall(r'<form class="su-form".*?</form>', t, re.S) for n, t in on.items() if 'id="signup"' in t}
            say(sorted(boxes) == sorted(["index.html", "skills/index.html", *(f"skills/{s}/index.html" for s in [*slugs, "made-up-skill"])]), "box on: on the home page, the list of skills and every skill, also a new one", sorted(boxes))
            say(all(len(b) == 1 for b in boxes.values()), "box on: once on each", {n: len(b) for n, b in boxes.items()})
            one = lambda f, *parts: all(x in f for x in parts)
            say(all(one(b[0], f'action="https://app.kit.com/forms/{FORM}/subscriptions" method="post"', '<label for="su-email">', 'name="email_address" type="email" autocomplete="email"', " required", 'href="/privacy"', "one email a week", "Unsubscribe any time") for b in boxes.values()), "box on: goes to Kit, has a label, and says what people get")
            say(all(len(re.findall(r'\bid="su-(?:h|email)"', t)) == 2 for n, t in on.items() if n in boxes), "box on: no address inside a page is used twice")
            home = on["index.html"]
            say(home.count(f'href="{signup.SKILLS_BOX}" aria-haspopup="dialog"') == 2 and home.count("<dialog ") == 1, "box on: two buttons and one panel on the home page")
            say(f'href="{signup.SKILLS_BOX}"' in on[f"{FOLDER}/index.html"], "box on: the page with the files offers it too")
            same = [n for n in off if n not in boxes and n != f"{FOLDER}/index.html" and off[n] != on[n] and "made-up-skill" not in on[n]]
            say(not same, "box on: every other page stays as it was", same)
            say(not any("\u2014" in b[0] for b in boxes.values()), "box on: no em dash")
            say(all("Signed up before?" in on[n] for n in boxes), "box on: people who signed up before know what to do, because Kit doesn't send the email twice")

            # ---- the box, broken
            csp = "https://app.kit.com"
            for name, change, target, reason in [
                ("the security rules keep the form from Kit", lambda p: edit(p / "_headers", "form-action 'self' " + csp, "form-action 'self'"), "signup-box", "form-action"),
                ("the security rules keep the answer from Kit", lambda p: edit(p / "_headers", " " + csp + "; object-src", "; object-src"), "signup-box", "connect-src"),
                ("one of the places on the home page is gone", lambda p: edit(p / "index.html", "<!-- signup:row -->", ""), "build", "signup:row"),
                ("a place is there twice", lambda p: edit(p / "index.html", "<!-- signup:row -->", "<!-- signup:row --><!-- /signup:row --><!-- signup:row -->"), "build", "signup:row"),
                ("a place nobody knows", lambda p: edit(p / "index.html", "<!-- signup:row -->", "<!-- signup:top --><!-- /signup:top --><!-- signup:row -->"), "build", "a signup comment too many"),
                ("the home page doesn't open the panel", lambda p: edit(p / "index.html", "$('suPanel')", "$('somethingElse')"), "signup-box", "doesn't open the panel"),
                ("the privacy page is gone", lambda p: (p / "privacy.html").unlink(), "signup-box", "privacy.html is missing"),
                ("a second box on another page", lambda p: edit(p / "services.html", "</footer>", '</footer><form id="signup" action="https://example.com"></form>'), "signup-box", "services.html shows the box and shouldn't"),
            ]:
                site = fresh()
                change(site)
                ok, detail = rules(site)[target]
                say(not ok and reason in detail, f"box broken: {name}", detail)
        with box_on("my-form"):
            site = fresh()
            ok, detail = rules(site)["signup-box"]
            say(not ok and "only digits" in detail, "box broken: the form number isn't a number", detail)
        site = fresh()
        edit(site / "services.html", "</footer>", '</footer><form id="signup" action="https://example.com"></form>')
        ok, detail = rules(site)["signup-box"]
        say(not ok, "box broken: someone pastes one in while it's off", detail)

        # ---- the code that runs on the live site
        key = "sk_" + "live_" + "a1B2c3D4e5F6"   # in pieces, so nothing takes this file for a leak
        for name, change, reason in [
            ("another file in functions/", lambda f: (f / "extra.js").write_text("export const onRequest = () => new Response('hi')", encoding="utf-8"), "extra.js isn't allowed"),
            ("a file in a folder in functions/", lambda f: ((f / "api").mkdir(), (f / "api/x.js").write_text("", encoding="utf-8")), "api/x.js isn't allowed"),
            ("a hidden file in functions/", lambda f: (f / ".x.js").write_text("", encoding="utf-8"), ".x.js isn't allowed"),
            ("mcp.js is gone", lambda f: (f / "mcp.js").unlink(), "mcp.js is missing"),
            ("mcp.js points somewhere else", lambda f: ((f / "mcp.js").rename(f.parent / "elsewhere.js"), (f / "mcp.js").symlink_to(f.parent / "elsewhere.js")), "is a symlink"),
            ("mcp.js has a key in it", lambda f: (f / "mcp.js").write_text(f"const k = '{key}';", encoding="utf-8"), "Stripe key"),
        ]:
            site = fresh()
            change(site / "functions")
            ok, detail = rules(site)["functions"]
            say(not ok and reason in detail, f"functions: {name}", detail)

    print(f"RESULT: {'PASS' if not bad else 'FAIL'} ({total - bad}/{total} cases behaved)")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
