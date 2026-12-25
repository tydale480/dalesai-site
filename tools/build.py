#!/usr/bin/env python3
"""Build dalesai.com into a folder that is safe to publish.

Only files on the allowlist below are copied to the output folder. Everything
else in the repository (tools, workflows, notes, drafts) never reaches the
live site, even by accident. Playbook entries (playbooks/entries/*.md) are not
copied: tools/playbooks.py turns them into /playbooks/ pages and adds them to
sitemap.xml and llms.txt. tools/series.py does the same for skills/entries/*.md
and news/ (issues/*.md and mac-tests/*.md). tools/skill_files.py makes the skills
into files people can add to their AI app. tools/guides.py then puts the newest
guides into the lists on the home page, /guides, /creators, /services and /lab,
and tools/signup.py puts the sign-up box on the home page and on /guides. Last,
tools/counter.py lets Cloudflare's visitor counter wait until a page has loaded.

Usage:
    python3 tools/build.py [--site DIR] [--out DIR]

Standard library only. Python 3.10 or newer.
"""
from __future__ import annotations

import argparse
import shutil
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import counter  # noqa: E402  (the copy next to this file)
import guides  # noqa: E402  (the copy next to this file)
import playbooks  # noqa: E402  (the copy next to this file)
import series  # noqa: E402  (the copy next to this file)
import signup  # noqa: E402  (the copy next to this file)
import skill_files  # noqa: E402  (the copy next to this file)

# Top-level files published by exact name.
TOP_LEVEL_NAMES = {
    "_headers",       # Cloudflare Pages security headers (CSP, HSTS)
    "_redirects",     # Cloudflare Pages redirects, if one is ever added
    "robots.txt",
    "sitemap.xml",
    "llms.txt",
    "favicon.png",
    "og-image.png",
}
# Any top-level .html file is a page and is published (index, 404, the
# Google Search Console ownership file, future pages).
TOP_LEVEL_EXTS = {".html"}

# Folders published with their contents, limited to these file types.
IMAGE_EXTS = {".png", ".jpg", ".jpeg", ".webp", ".svg", ".gif", ".avif", ".ico"}
PUBLISH_DIRS: dict[str, set[str]] = {
    "img": IMAGE_EXTS,
    ".well-known": {".txt"},
}


class BuildError(Exception):
    pass


def _is_hidden(path: Path, root: Path) -> bool:
    """True if any part of the path below root starts with a dot.

    The top-level ".well-known" folder is the one allowed exception.
    """
    parts = path.relative_to(root).parts
    for i, part in enumerate(parts):
        if part.startswith(".") and not (i == 0 and part == ".well-known"):
            return True
    return False


def collect(site: Path) -> list[Path]:
    """Return the site files to publish, as paths relative to site."""
    site = site.resolve()
    picked: list[Path] = []

    for item in sorted(site.iterdir()):
        if item.is_symlink():
            raise BuildError(f"symlinks are not allowed in the site: {item.name}")
        if item.is_file():
            if item.name in TOP_LEVEL_NAMES or item.suffix.lower() in TOP_LEVEL_EXTS:
                picked.append(item.relative_to(site))

    for folder, exts in PUBLISH_DIRS.items():
        base = site / folder
        if not base.exists():
            continue
        if base.is_symlink() or not base.is_dir():
            raise BuildError(f"{folder}/ must be a real folder")
        for item in sorted(base.rglob("*")):
            if item.is_symlink():
                raise BuildError(f"symlinks are not allowed in the site: {item.relative_to(site)}")
            if not item.is_file() or _is_hidden(item, site):
                continue
            if item.suffix.lower() in exts:
                picked.append(item.relative_to(site))

    return picked


def build(site: Path, out: Path) -> list[Path]:
    """Copy the allowlisted site files from site into a fresh out folder."""
    site = site.resolve()
    out = out.resolve()
    # The output folder is wiped on every build, so be strict about it.
    if out == site or out in site.parents:
        raise BuildError("the output folder can't be the site folder or a folder above it")
    if out.name != "dist":
        raise BuildError("the output folder must be named dist")
    files = collect(site)
    if not files:
        raise BuildError(f"no publishable files found in {site}")
    if out.exists():
        shutil.rmtree(out)
    for rel in files:
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(site / rel, dest)
    # Playbooks, Skills and AI news pages, sitemap.xml and llms.txt listing them all, the skills
    # as files, and the lists of guides and the sign-up box inside the other pages.
    try:
        made = playbooks.build_playbooks(site, out) + series.build_series(site, out) + skill_files.build_files(site, out)
        guides.fill_pages(site, out)
        signup.fill_pages(out)
        counter.fill_pages(out)
    except playbooks.PlaybookError as exc:
        raise BuildError(str(exc)) from exc
    return sorted(set(files) | set(made))


def main(argv: list[str] | None = None) -> int:
    here = Path(__file__).resolve().parent.parent
    parser = argparse.ArgumentParser(description="Build dalesai.com into a publishable folder.")
    parser.add_argument("--site", type=Path, default=here, help="folder holding the site files (default: repo root)")
    parser.add_argument("--out", type=Path, default=here / "dist", help="output folder (default: dist/)")
    args = parser.parse_args(argv)
    try:
        files = build(args.site, args.out)
    except BuildError as exc:
        print(f"BUILD FAILED: {exc}", file=sys.stderr)
        return 1
    print(f"Built {len(files)} files into {args.out}")
    for rel in files:
        print(f"  {rel.as_posix()}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
