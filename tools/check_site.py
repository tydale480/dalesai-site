#!/usr/bin/env python3
"""Check a copy of the dalesai.com repository before it can go live.

Builds the site with tools/build.py (from the same folder as this script,
never from the copy being checked) into a temporary folder, then tests the
result. Each rule prints PASS or FAIL. Exit code 1 if any rule fails.

One of them (tools/site_links.py) fails if any page links to a dalesai.com
page, file or section that doesn't exist. Three look after the ready-made skill
files (tools/skill_files.py), the sign-up box (tools/signup.py) and the only code
that runs on the live site (functions/mcp.js, the link for AI apps).

Then runs the Playbooks rules (tools/playbooks.py) on playbooks/entries/, and
the Skills and AI news rules (tools/series.py) on skills/ and news/.

Usage:
    python3 tools/check_site.py --site DIR [--base DIR --author LOGIN --branch NAME] [--links]

--base    a copy of main to compare against (the check workflow passes it for
          every pull request). Turns on the pull request rules: which files
          changed, new entry numbering, alternating audience, fresh dates, and
          loading each new source link.
--author  the pull request author's GitHub login. Anyone but the owner may only
          change playbooks/entries/*.md and playbooks/backlog.md, or the skills
          or news files when the branch is claude/skill-... or claude/news-...
--branch  the pull request's branch. claude/ branches get the same limits as
          everyone else, even from the owner's account, because the weekly
          writing routine uses that account.
--links   load every source link even without --base.

Standard library only. Python 3.10 or newer.
"""
from __future__ import annotations

import argparse
import datetime as dt
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import build as site_build  # noqa: E402  (the trusted copy next to this file)
import playbooks  # noqa: E402  (the trusted copy next to this file)
import series  # noqa: E402  (the trusted copy next to this file)
import signup  # noqa: E402  (the trusted copy next to this file)
import site_links  # noqa: E402  (the trusted copy next to this file)
import skill_files  # noqa: E402  (the trusted copy next to this file)

REQUIRED = [
    "index.html",
    "404.html",
    "_headers",
    "robots.txt",
    "sitemap.xml",
    "favicon.png",
    "og-image.png",
    "googleb26551f09554f87b.html",  # Google Search Console ownership. Never remove.
    ".well-known/security.txt",
]

# File names that should never be on a public website.
DENY_NAME = re.compile(r"secret|credential|password|passwd|backup|id_rsa|\.env|\.pem$|\.key$|\.bak$", re.I)

# Text that looks like a real key or token.
SECRET_PATTERNS = {
    "private key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "Stripe key": re.compile(r"\b[sr]k_(live|test)_[A-Za-z0-9]{10,}"),
    "GitHub token": re.compile(r"\b(gh[pousr]_[A-Za-z0-9]{30,}|github_pat_[A-Za-z0-9_]{20,})"),
    "Slack token": re.compile(r"\bxox[abprs]-[A-Za-z0-9-]{10,}"),
    "AWS key": re.compile(r"\bAKIA[0-9A-Z]{16}\b"),
    "Google API key": re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b"),
    "Bearer token": re.compile(r"\bBearer\s+[A-Za-z0-9._~+/-]{20,}"),
    "key in code": re.compile(r"(?i)\b(api[_-]?key|secret|password|access[_-]?token)\s*[:=]\s*['\"][^'\"\s]{12,}['\"]"),
}
TEXT_EXTS = {".html", ".txt", ".xml", ".js", ".css", ".json", ".svg", ".webmanifest", ""}

MAX_FILE_BYTES = 25 * 1024 * 1024  # Cloudflare Pages per-file limit

# Cloudflare runs every file in functions/ as code on the live site, so only these may be there.
FUNCTIONS = ["mcp.js"]


def function_problems(site: Path) -> list[str]:
    folder = site / "functions"
    found = sorted(p.relative_to(folder).as_posix() for p in folder.rglob("*") if not p.is_dir() or p.is_symlink()) if folder.is_dir() else []
    probs = [f"functions/{name} isn't allowed there" for name in found if name not in FUNCTIONS]
    probs += [f"functions/{name} is missing" for name in FUNCTIONS if name not in found]
    for name in set(found) & set(FUNCTIONS):
        path = folder / name
        if path.is_symlink():
            probs.append(f"functions/{name} is a symlink")
            continue
        text = path.read_text(encoding="utf-8", errors="replace")
        probs += [f"functions/{name} has what looks like a {label}" for label, pattern in SECRET_PATTERNS.items() if pattern.search(text)]
    return probs


class Report:
    def __init__(self) -> None:
        self.results: list[tuple[bool, str, str]] = []

    def add(self, ok: bool, rule: str, detail: str) -> None:
        self.results.append((ok, rule, detail))
        print(f"{'PASS' if ok else 'FAIL'}  {rule:<18} {detail}")

    @property
    def passed(self) -> bool:
        return all(ok for ok, _, _ in self.results)


def check(site: Path, today: dt.date | None = None, base: Path | None = None,
          author: str | None = None, branch: str | None = None, links: bool = False) -> Report:
    today = today or dt.date.today()
    report = Report()

    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "dist"
        try:
            files = site_build.build(site, out)
        except site_build.BuildError as exc:
            report.add(False, "build", str(exc))
            # Still run the Playbooks rules, so a bad entry gets a specific reason.
            for ok, rule, detail in playbooks.check_playbooks(
                    site, base=base, author=author, branch=branch, today=today,
                    check_links=links or base is not None, built=None):
                report.add(ok, rule, detail)
            for ok, rule, detail in series.check_series(
                    site, base=base, today=today, check_links=links or base is not None, built=None):
                report.add(ok, rule, detail)
            return report
        report.add(True, "build", f"{len(files)} files")

        published = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}

        missing = [f for f in REQUIRED if f not in published]
        report.add(not missing, "required-files",
                   "all present" if not missing else "missing: " + ", ".join(missing))

        bad_names = sorted(p for p in published if DENY_NAME.search(Path(p).name))
        report.add(not bad_names, "no-private-files",
                   "none" if not bad_names else "would publish: " + ", ".join(bad_names))

        leaks: list[str] = []
        for rel in sorted(published):
            path = out / rel
            if path.suffix.lower() not in TEXT_EXTS:
                continue
            text = path.read_text(encoding="utf-8", errors="replace")
            for label, pattern in SECRET_PATTERNS.items():
                m = pattern.search(text)
                if m:
                    line = text.count("\n", 0, m.start()) + 1
                    leaks.append(f"{rel}:{line} looks like a {label}")
        report.add(not leaks, "no-secrets", "none found" if not leaks else "; ".join(leaks))

        headers = (out / "_headers").read_text(encoding="utf-8") if "_headers" in published else ""
        need = [h for h in ("Content-Security-Policy", "Strict-Transport-Security") if h not in headers]
        report.add(not need, "security-headers",
                   "CSP and HSTS present" if not need else "missing in _headers: " + ", ".join(need))

        sec = (out / ".well-known/security.txt").read_text(encoding="utf-8") if ".well-known/security.txt" in published else ""
        m = re.search(r"^Expires:\s*(\d{4}-\d{2}-\d{2})", sec, re.M)
        if not m:
            report.add(False, "security-txt", "no Expires: date found")
        else:
            expires = dt.date.fromisoformat(m.group(1))
            days = (expires - today).days
            report.add(days > 0, "security-txt",
                       f"expires {expires} ({days} days)" if days > 0 else f"EXPIRED on {expires}, renew it")

        big = sorted(p for p in published if (out / p).stat().st_size > MAX_FILE_BYTES)
        report.add(not big, "file-size", "all under 25 MiB" if not big else "too big: " + ", ".join(big))

        dead, checked = site_links.dead_links(out)
        report.add(not dead, "site-links",
                   f"all {checked} dalesai.com addresses linked to exist" if not dead else "; ".join(dead))

        books, skills = playbooks.load_entries(site), skill_files.load(site)
        probs = skill_files.file_problems(site, out)
        report.add(not probs, "skill-files",
                   f"{len(skills)} skills and {len(books)} playbooks, the same in every file" if not probs else "; ".join(probs))

        guides = [f"playbooks/{e.slug}/index.html" for e in books] + \
                 [f"{s.key}/{e.slug}/index.html" for s in series.ALL for e in series.load(site, s)]
        probs = signup.box_problems(out, guides)
        report.add(not probs, "signup-box", "; ".join(probs) if probs else
                   f"on the home page, /guides, the 3 lists and all {len(guides)} guides" if signup.on() else "off: no form number for Kit yet")

        probs = function_problems(site)
        report.add(not probs, "functions", "only the link for AI apps" if not probs else "; ".join(probs))

        for ok, rule, detail in playbooks.check_playbooks(
                site, base=base, author=author, branch=branch, today=today,
                check_links=links or base is not None, built=out):
            report.add(ok, rule, detail)
        for ok, rule, detail in series.check_series(
                site, base=base, today=today, check_links=links or base is not None, built=out):
            report.add(ok, rule, detail)

    return report


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Check dalesai.com before it goes live.")
    parser.add_argument("--site", type=Path, required=True, help="folder holding the site files to check")
    parser.add_argument("--base", type=Path, help="copy of main to compare a pull request against")
    parser.add_argument("--author", help="GitHub login of the pull request's author")
    parser.add_argument("--branch", help="name of the pull request's branch")
    parser.add_argument("--links", action="store_true", help="load every source link")
    args = parser.parse_args(argv)
    for label, folder in (("site", args.site), ("base", args.base)):
        if folder is not None and not folder.is_dir():
            print(f"FAIL  setup              --{label} {folder} is not a folder")
            return 1
    report = check(args.site, base=args.base, author=args.author or None,
                   branch=args.branch or None, links=args.links)
    total = len(report.results)
    good = sum(ok for ok, _, _ in report.results)
    print(f"RESULT: {'PASS' if report.passed else 'FAIL'} ({good}/{total})")
    return 0 if report.passed else 1


if __name__ == "__main__":
    sys.exit(main())
