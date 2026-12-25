#!/usr/bin/env python3
"""Playbooks for dalesai.com: read, build and check the entry files.

Entries live in playbooks/entries/<slug>.md. This module is used by:
  - tools/build.py       to turn entries into /playbooks/ pages and to add
                         them to sitemap.xml and llms.txt
  - tools/check_site.py  to test entries against the house rules

Standard library only. Python 3.10 or newer.
"""
from __future__ import annotations

import datetime as dt
import html
import json
import re
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from pathlib import Path
from typing import NamedTuple
from urllib.parse import quote

SITE_URL = "https://dalesai.com"
OWNER_LOGIN = "tydale480"  # pull requests from this account may change any file...
ROUTINE_BRANCH_PREFIX = "claude/"  # ...except from these branches: the weekly writing routine uses the owner's account
ENTRY_DIR = "playbooks/entries"
# What each writing routine may change: branch prefix -> (new or edited entry files, backlog).
# Any other claude/ branch, and any other account, gets the first lane.
_FILE = r"[a-z0-9]+(?:-[a-z0-9]+)*\.md$"
LANES = {
    "claude/playbook-": (re.compile(r"^playbooks/entries/" + _FILE), "playbooks/backlog.md"),
    "claude/skill-": (re.compile(r"^skills/entries/" + _FILE), "skills/backlog.md"),
    "claude/news-": (re.compile(r"^news/issues/" + _FILE), None),
}
BACKLOG = "playbooks/backlog.md"

FIELDS = ["title", "slug", "number", "audience", "summary", "service", "published", "last_checked"]
AUDIENCES = {"business": "Business", "creator": "Creator"}
SERVICES = {
    "receptionist": ("AI receptionists and lead follow up", "/services"),
    "assistant": ("Private AI assistants", "/services"),
    "automation": ("Automation and integration", "/services"),
    "product-build": ("Full product builds", "/services"),
    "creator-deal": ("Creator partnerships, split 50/50", "/creators"),
}
SECTIONS = ["The problem", "What the AI does", "What you need", "Limits", "How DalesAI can help", "Sources"]

TITLE_MAX = 60
TAB_MAX = 60               # what fits in the tab and in Google's results, see tab_title()
SUMMARY_MIN, SUMMARY_MAX = 70, 155
WORDS_MIN, WORDS_MAX = 350, 900
SOURCES_MIN, SOURCES_MAX = 1, 5
FRESH_DAYS = 14
DUPLICATE_LIMIT = 0.60

# Links allowed in the text of an entry (besides the entry's own sources).
ALLOWED_LINK_HOSTS = {"dalesai.com", "www.dalesai.com"}
# Ty's Whop listing, once there is one. Add the full https:// address here.
WHOP_LISTING_URLS: set[str] = set()

BANNED_PHRASES = ["our clients", "my clients", "case study", "testimonial", "guaranteed", "#1"]

# Files that are never compared (tool output and machine junk).
IGNORE_PARTS = {".git", "dist", "__pycache__", "node_modules", ".wrangler", ".DS_Store"}

SLUG_RE = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
ENTRY_PATH_RE = re.compile(r"^playbooks/entries/[a-z0-9]+(?:-[a-z0-9]+)*\.md$")
LINK_RE = re.compile(r"\[([^\]\n]+)\]\(([^)\s]+)\)")
FOOTNOTE_RE = re.compile(r"\[\^(\d+)\]")
BARE_URL_RE = re.compile(r"(?i)\b(?:https?://|www\.)[^\s)\]>]+")
SOURCE_ITEM_RE = re.compile(r"^\s*[-*]\s+\[([^\]\n]+)\]\((\S+?)\)(.*)$")
HEADING_RE = re.compile(r"^(#{1,6})\s+(.*?)\s*#*\s*$")
LIST_RE = re.compile(r"^\s*(?:([-*])|(\d+)[.)])\s+(.*)$")

PRICE_PATTERNS = [
    re.compile(r"[$€£¥]\s?\d"),
    re.compile(r"(?i)\b\d[\d,.]*\s*(?:dollars?|usd|cents?|bucks)\b"),
    re.compile(r"\bUSD\b"),
]
_NUM = r"(?:\d+(?:[.,]\d+)?|one|two|three|four|five|six|seven|eight|nine|ten|eleven|twelve|twenty|thirty|forty|fifty|sixty|seventy|eighty|ninety|hundred)"
STAT_PATTERNS = [
    re.compile(r"(?i)%|\bper ?cent\b"),
    re.compile(r"(?i)\b" + _NUM + r"\s+(?:in|out of)\s+(?:every\s+)?" + _NUM + r"\b"),
    re.compile(r"(?i)\b\d+(?:\.\d+)?x\b"),
    re.compile(r"(?i)\b(?:" + _NUM + r"\s+times|twice|half)\s+(?:as|more|less|faster|slower|higher|lower|likely)\b"),
    re.compile(r"(?i)\b(?:half|a third|a quarter|majority|most) of (?:all |the )?(?:people|customers|consumers|buyers|businesses|companies|creators|callers|users|shoppers|firms)\b"),
]
STYLE_PATTERNS = {
    "an em dash": re.compile("—"),
    "an HTML tag": re.compile(r"<\s*/?\s*[A-Za-z!]"),
    "a script link": re.compile(r"(?i)\b(?:javascript|vbscript|data)\s*:"),
}
STOPWORDS = set("""a an and are as at be by can do does for from how in into is it its of on or
that the their them they this to up use using what when with without you your yours""".split())


class PlaybookError(Exception):
    pass


@dataclass
class Entry:
    path: Path
    raw: str = ""
    meta: dict[str, str] = field(default_factory=dict)
    body: str = ""
    sections: list[tuple[str, list[str]]] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)  # problems found while reading

    @property
    def name(self) -> str:
        return self.path.name

    @property
    def stem(self) -> str:
        return self.path.stem

    @property
    def slug(self) -> str:
        return self.meta.get("slug", self.stem)

    def section(self, heading: str) -> list[str]:
        for h, lines in self.sections:
            if h == heading:
                return lines
        return []

    def number(self) -> int | None:
        v = self.meta.get("number", "")
        return int(v) if v.isdigit() else None

    def date(self, key: str) -> dt.date | None:
        try:
            return dt.date.fromisoformat(self.meta.get(key, ""))
        except ValueError:
            return None

    def prose_lines(self) -> list[str]:
        """Body lines outside the Sources section, without headings."""
        out: list[str] = []
        for h, lines in self.sections:
            if h != "Sources":
                out.extend(lines)
        return out

    def sources(self) -> list[tuple[str, str]]:
        found = []
        for line in self.section("Sources"):
            m = SOURCE_ITEM_RE.match(line)
            if m:
                found.append((m.group(1).strip(), m.group(2).strip()))
        return found


# --------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------

def parse_entry(path: Path) -> Entry:
    entry = Entry(path=path)
    try:
        entry.raw = path.read_text(encoding="utf-8")
    except UnicodeDecodeError:
        entry.errors.append("is not UTF-8 text")
        return entry
    text = entry.raw.replace("\r\n", "\n")
    if not text.startswith("---\n"):
        entry.errors.append("must start with a --- front matter block")
        entry.body = text
    else:
        end = text.find("\n---\n", 4)
        if end == -1:
            entry.errors.append("front matter has no closing --- line")
            return entry
        for n, line in enumerate(text[4:end].split("\n"), start=2):
            if not line.strip():
                continue
            m = re.match(r"^([a-z_]+):\s*(.*)$", line)
            if not m:
                entry.errors.append(f"front matter line {n} is not 'key: value'")
                continue
            key, value = m.group(1), m.group(2).strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\"'":
                value = value[1:-1].strip()
            if key in entry.meta:
                entry.errors.append(f"front matter has '{key}' twice")
            entry.meta[key] = value
        entry.body = text[end + 5:]

    current: list[str] | None = None
    for line in entry.body.split("\n"):
        m = HEADING_RE.match(line)
        if m and len(m.group(1)) == 2:
            current = []
            entry.sections.append((m.group(2).strip(), current))
        elif current is not None:
            current.append(line)
    return entry


def entry_files(site: Path) -> list[Path]:
    folder = site / ENTRY_DIR
    if not folder.is_dir():
        return []
    return sorted(p for p in folder.iterdir() if p.is_file() and p.suffix == ".md" and not p.name.startswith("."))


def load_entries(site: Path) -> list[Entry]:
    return [parse_entry(p) for p in entry_files(site)]


def field_errors(entry: Entry) -> list[str]:
    """Front matter problems that don't depend on other entries or on a pull request."""
    errs = list(entry.errors)
    meta = entry.meta
    missing = [f for f in FIELDS if not meta.get(f)]
    if missing:
        errs.append("missing " + ", ".join(missing))
    extra = sorted(set(meta) - set(FIELDS))
    if extra:
        errs.append("unknown field " + ", ".join(extra))
    title, summary, slug = meta.get("title", ""), meta.get("summary", ""), meta.get("slug", "")
    if title and len(title) > TITLE_MAX:
        errs.append(f"title is {len(title)} characters (max {TITLE_MAX})")
    if summary and not SUMMARY_MIN <= len(summary) <= SUMMARY_MAX:
        errs.append(f"summary is {len(summary)} characters (needs {SUMMARY_MIN} to {SUMMARY_MAX})")
    if slug:
        if not SLUG_RE.match(slug) or len(slug) > 80:
            errs.append(f"slug '{slug}' must be lowercase letters, numbers and single dashes")
        if slug != entry.stem:
            errs.append(f"slug '{slug}' doesn't match the file name {entry.name}")
    if meta.get("number") and (entry.number() is None or entry.number() < 1):
        errs.append(f"number '{meta['number']}' must be a whole number from 1 up")
    if meta.get("audience") and meta["audience"] not in AUDIENCES:
        errs.append(f"audience '{meta['audience']}' must be business or creator")
    if meta.get("service") and meta["service"] not in SERVICES:
        errs.append(f"service '{meta['service']}' must be one of: " + ", ".join(SERVICES))
    for key in ("published", "last_checked"):
        if meta.get(key) and entry.date(key) is None:
            errs.append(f"{key} '{meta[key]}' must be a date like 2026-12-14")
    pub, chk = entry.date("published"), entry.date("last_checked")
    if pub and chk and chk < pub:
        errs.append("last_checked is before published")
    return errs


def section_errors(entry: Entry) -> list[str]:
    errs = []
    headings = [h for h, _ in entry.sections]
    if headings != SECTIONS:
        errs.append("sections must be exactly: " + " / ".join(SECTIONS) + "; found: " + (" / ".join(headings) or "none"))
    for line in entry.body.split("\n"):
        m = HEADING_RE.match(line)
        if m and len(m.group(1)) in (1, 4, 5, 6):
            errs.append(f"heading '{line.strip()}' (use ## for sections, ### inside them)")
    before = entry.body.split("\n## ", 1)[0] if entry.sections else entry.body
    if entry.sections and before.strip() and not before.lstrip().startswith("## "):
        errs.append("text before the first section heading")
    for h, lines in entry.sections:
        if not "".join(lines).strip():
            errs.append(f"section '{h}' is empty")
    return errs


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------

def _esc(s: str) -> str:
    return html.escape(s, quote=True)


def _emphasis(escaped: str) -> str:
    escaped = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", escaped)
    return re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?![\w*])", r"<em>\1</em>", escaped)


def inline(text: str, nsources: int = 0) -> str:
    """Render one line of entry text: links, footnotes, bold and italic."""
    out, pos = [], 0
    token = re.compile(LINK_RE.pattern + r"|" + FOOTNOTE_RE.pattern)
    for m in token.finditer(text):
        out.append(_emphasis(_esc(text[pos:m.start()])))
        if m.group(3):  # footnote
            n = int(m.group(3))
            if 1 <= n <= nsources:
                out.append(f'<sup class="fn"><a href="#source-{n}" aria-label="Source {n}">{n}</a></sup>')
        else:
            label, url = m.group(1), m.group(2)
            if re.match(r"(?i)(?:https?://|mailto:|/(?!/)|#)", url):
                out.append(f'<a href="{_esc(url)}">{_emphasis(_esc(label))}</a>')
            else:  # never make a link from anything else (javascript:, data: ...)
                out.append(_emphasis(_esc(label)))
        pos = m.end()
    out.append(_emphasis(_esc(text[pos:])))
    return "".join(out)


def render_blocks(lines: list[str], nsources: int) -> str:
    out: list[str] = []
    para: list[str] = []
    items: list[str] = []
    kind = ""

    def flush() -> None:
        nonlocal para, items, kind
        if para:
            out.append("<p>" + inline(" ".join(para), nsources) + "</p>")
            para = []
        if items:
            out.append(f"<{kind}>" + "".join(f"<li>{inline(i, nsources)}</li>" for i in items) + f"</{kind}>")
            items, kind = [], ""

    for line in lines:
        if not line.strip():
            flush()
            continue
        h = HEADING_RE.match(line)
        if h and len(h.group(1)) == 3:
            flush()
            out.append("<h3>" + inline(h.group(2), nsources) + "</h3>")
            continue
        li = LIST_RE.match(line)
        if li:
            new_kind = "ul" if li.group(1) else "ol"
            if para or (items and kind != new_kind):
                flush()
            kind = new_kind
            items.append(li.group(3).strip())
        elif items and line.startswith((" ", "\t")):
            items[-1] += " " + line.strip()
        else:
            if items:
                flush()
            para.append(line.strip())
    flush()
    return "\n".join(out)


def nice_date(d: dt.date) -> str:
    return f"{d:%B} {d.day}, {d.year}"


def word_count(entry: Entry) -> int:
    words = 0
    for line in entry.prose_lines():
        if HEADING_RE.match(line):
            line = HEADING_RE.match(line).group(2)
        line = FOOTNOTE_RE.sub("", LINK_RE.sub(r"\1", line))
        line = LIST_RE.sub(r"\3", line)
        words += len(re.findall(r"[A-Za-z0-9][A-Za-z0-9'’-]*", line))
    return words


CSS = """
:root{--bg:#0A0908;--bg-2:#110E0B;--ink:#F2ECE4;--ink-60:rgba(242,236,228,.66);--ink-35:rgba(242,236,228,.54);
--line:rgba(242,236,228,.14);--line-soft:rgba(242,236,228,.08);--bronze:#B5835A;--bronze-2:#E2B58A;--gold:#E9CFA5}
*{margin:0;padding:0;box-sizing:border-box}
html{scroll-padding-top:84px}
body{background:var(--bg);color:var(--ink);font-family:'Instrument Sans',sans-serif;font-size:17px;line-height:1.7;-webkit-font-smoothing:antialiased;
background-image:radial-gradient(ellipse 70% 420px at 50% -60px,rgba(181,131,90,.16),transparent 70%);background-repeat:no-repeat}
::selection{background:var(--bronze);color:#140E09}
a{color:inherit}
:focus-visible{outline:2px solid var(--bronze);outline-offset:3px}
h1,h2,h3{font-family:'Bricolage Grotesque',sans-serif;font-weight:600;letter-spacing:-.02em;line-height:1.15}
.mono{font-family:'JetBrains Mono',monospace}
.wrap{max-width:1140px;margin:0 auto;padding:0 28px}
.skip{position:absolute;left:-999px;top:8px;background:var(--bronze);color:#140E09;padding:8px 14px;border-radius:6px;z-index:60}
.skip:focus{left:12px}
nav{position:sticky;top:0;z-index:40;border-bottom:1px solid var(--line);background:rgba(10,9,8,.82);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px)}
.nav-inner{display:flex;justify-content:space-between;align-items:center;gap:16px;height:68px;max-width:1560px;margin:0 auto;padding:0 40px}
.logo{font-family:'Bricolage Grotesque',sans-serif;font-weight:700;font-size:1.12rem;letter-spacing:-.02em;text-decoration:none}
.logo span{color:var(--bronze)}
.nav-right{display:flex;gap:30px;align-items:center}
.nav-right a{position:relative;text-decoration:none;font-size:.92rem;font-weight:500;line-height:1.6;color:var(--ink-60);padding:4px 0;transition:color .15s}
.nav-right a::after{content:'';position:absolute;left:0;bottom:-2px;width:0;height:1px;background:var(--bronze-2);transition:width .2s}
.nav-right a:hover,.nav-right a[aria-current]{color:var(--ink)}
.nav-right a:hover::after{width:100%}
.nav-right a.nav-btn{color:#170F09;background:var(--bronze-2);padding:9px 18px;border-radius:99px;font-weight:600;transition:background .15s}
.nav-right a.nav-btn::after{display:none}
.nav-right a.nav-btn:hover{background:#F3D3AC}
.nav-burger{display:none;flex-direction:column;gap:5px;align-items:center;justify-content:center;flex:none;width:46px;height:38px;background:none;border:1px solid var(--line);border-radius:99px;cursor:pointer}
.nav-burger i{display:block;width:16px;height:1.5px;background:var(--ink);border-radius:1px;transition:transform .32s cubic-bezier(.22,.7,.16,1)}
html.menu .nav-burger i:first-child{transform:translateY(3.25px) rotate(45deg)}
html.menu .nav-burger i:last-child{transform:translateY(-3.25px) rotate(-45deg)}
.nav-prog{position:absolute;left:0;bottom:-1px;width:100%;height:2px;background:linear-gradient(90deg,var(--bronze),var(--bronze-2));transform:scaleX(var(--sp,0));transform-origin:left;pointer-events:none}
.mnav{position:fixed;inset:0;z-index:39;background:rgba(9,8,7,.93);backdrop-filter:blur(22px);-webkit-backdrop-filter:blur(22px);overflow-y:auto;opacity:0;visibility:hidden;transition:opacity .35s,visibility 0s .35s}
html.menu .mnav{opacity:1;visibility:visible;transition:opacity .35s}
html.menu{overflow:hidden}
.mnav-in{min-height:100%;display:flex;flex-direction:column;justify-content:center;max-width:640px;margin:0 auto;padding:96px 34px 44px}
.ml{text-decoration:none;font-family:'Bricolage Grotesque',sans-serif;font-size:clamp(1.35rem,5.4vw,2rem);font-weight:650;letter-spacing:-.02em;line-height:1.25;padding:13px 2px;border-bottom:1px solid var(--line-soft);transition:color .2s}
.ml:hover,.ml-sub a:hover{color:var(--bronze-2)}
.ml:has(+.ml-sub){border-bottom:0;padding-bottom:2px}
.ml-sub{display:flex;flex-wrap:wrap;gap:0 22px;padding:0 2px 8px;border-bottom:1px solid var(--line-soft)}
.ml-sub a{padding:6px 0;font-size:1.02rem;font-weight:500;color:var(--ink-60);text-decoration:none}
.ml-sub a[aria-current]{color:var(--gold)}
.mnav-foot{margin-top:30px;display:flex;justify-content:space-between;gap:12px;flex-wrap:wrap;font-size:.95rem;color:var(--ink-60)}
.mnav-foot a{text-decoration:none}
@media(max-width:1080px){.nav-right{gap:18px}.nav-right a:not(.nav-btn){display:none}.js .nav-burger{display:inline-flex}}
@media(max-width:820px){.nav-inner{padding:0 18px;height:60px}.nav-right{gap:8px}}
@media(max-height:700px){.mnav-in{padding:84px 34px 28px}.ml{padding:10px 2px}.mnav-foot{margin-top:22px}}
@media(max-height:560px){.mnav-in{padding:74px 34px 14px}.ml{padding:4px 2px;font-size:1.2rem}.ml-sub a{padding:4px 0;font-size:.95rem}.mnav-foot{margin-top:10px}}
.crumbs{font-size:.92rem;line-height:1.5;color:var(--ink-60);margin-bottom:26px}
.crumbs a{text-decoration:none;color:var(--gold)}
.crumbs a:hover{text-decoration:underline}
.crumbs span{margin:0 8px;color:var(--ink-35)}
.hub-head .crumbs{font-size:.92rem;margin:0 0 26px}
.label{font-size:.95rem;font-weight:500;color:var(--gold)}
em.metal{font-family:'Instrument Serif',Georgia,serif;font-style:italic;font-weight:400;letter-spacing:-.005em;font-size:1.07em;padding:0 .08em .06em 0;background:linear-gradient(100deg,#B07A4E 0%,#E3B68A 22%,#F7DDBB 38%,#CF9A6A 58%,#F0CDA2 82%,#B07A4E 100%);-webkit-background-clip:text;background-clip:text;color:transparent;-webkit-box-decoration-break:clone;box-decoration-break:clone}
/* list page */
.hub-head{padding:84px 0 40px;max-width:780px}
.hub-head h1{font-size:clamp(2.4rem,6vw,4.1rem);font-weight:640;letter-spacing:-.03em;line-height:1.02;margin:18px 0 22px;text-wrap:balance}
.hub-head p{color:var(--ink-60);font-size:1.08rem;max-width:620px;text-wrap:pretty}
.filters{display:flex;gap:10px;flex-wrap:wrap;margin:8px 0 34px}
.fr{position:absolute;opacity:0;width:1px;height:1px;pointer-events:none}
.filters label{cursor:pointer;font-size:.94rem;font-weight:500;line-height:1.5;color:var(--ink-60);border:1px solid var(--line);border-radius:99px;padding:8px 18px;transition:border-color .15s,color .15s,background .15s}
.filters label:hover{color:var(--ink);border-color:rgba(181,131,90,.55)}
#f-all:checked~.filters label[for=f-all],#f-business:checked~.filters label[for=f-business],#f-creator:checked~.filters label[for=f-creator]{color:#170F09;background:var(--bronze-2);border-color:var(--bronze-2)}
#f-all:focus-visible~.filters label[for=f-all],#f-business:focus-visible~.filters label[for=f-business],#f-creator:focus-visible~.filters label[for=f-creator]{outline:2px solid var(--bronze);outline-offset:3px}
#f-business:checked~.cards .card[data-audience=creator],#f-creator:checked~.cards .card[data-audience=business]{display:none}
.cards{display:grid;grid-template-columns:repeat(auto-fill,minmax(310px,1fr));gap:18px;padding-bottom:96px;list-style:none}
.card a{position:relative;overflow:hidden;display:flex;flex-direction:column;height:100%;text-decoration:none;border:1px solid rgba(226,181,138,.14);background:linear-gradient(160deg,rgba(44,33,24,.78),rgba(13,11,9,.92));border-radius:18px;padding:24px 24px 22px;box-shadow:0 24px 60px rgba(0,0,0,.35),inset 0 1px 0 rgba(255,236,212,.07);transition:border-color .25s,transform .35s cubic-bezier(.22,.7,.16,1)}
.card a::before{content:'';position:absolute;inset:0 auto 0 0;width:3px;background:linear-gradient(#F0CDA2,#8A5A36);opacity:.55;transition:opacity .25s,width .25s}
.card a:hover::before,.card a:focus-visible::before{opacity:1;width:4px}
.card a:hover,.card a:focus-visible{border-color:rgba(226,181,138,.5);transform:translateY(-3px)}
.card-top{display:flex;justify-content:space-between;align-items:center;gap:12px;font-size:.88rem;line-height:1.5;color:var(--ink-60);margin-bottom:16px}
.tag{color:var(--gold);font-weight:500;border:1px solid rgba(181,131,90,.4);border-radius:99px;padding:3px 12px}
.card h2{font-size:1.36rem;font-weight:640;line-height:1.18;margin-bottom:10px;text-wrap:balance}
.card p{color:var(--ink-60);font-size:.98rem;line-height:1.5;flex:1;text-wrap:pretty}
.card .go{margin-top:20px;font-size:.95rem;font-weight:600;color:var(--bronze-2)}
.empty{color:var(--ink-60);padding-bottom:96px}
.tabs{display:flex;gap:26px;flex-wrap:wrap;margin-top:34px;border-bottom:1px solid var(--line)}
.hub-head .tabs{max-width:none}
.tabs a{text-decoration:none;font-size:1rem;font-weight:600;line-height:1.5;color:var(--ink-60);padding:11px 0;margin-bottom:-1px;border-bottom:2px solid transparent}
.tabs a:hover{color:var(--ink)}
.tabs a[aria-current]{color:var(--ink);border-color:var(--bronze-2)}
/* entry page */
.entry{max-width:720px;margin:0 auto;padding:72px 0 40px}
.entry h1{font-size:clamp(2.1rem,5.4vw,3.4rem);font-weight:640;letter-spacing:-.03em;line-height:1.06;margin-bottom:22px;text-wrap:balance}
.entry .lead{font-size:1.16rem;color:var(--ink-60);margin-bottom:30px;text-wrap:pretty}
.meta{display:flex;flex-wrap:wrap;gap:4px 22px;font-size:.92rem;line-height:1.6;color:var(--ink-60);padding:14px 0;border-top:1px solid var(--line);border-bottom:1px solid var(--line);margin-bottom:12px}
.meta b{color:var(--gold);font-weight:600}
.body h2{font-size:1.6rem;font-weight:640;margin:52px 0 16px;display:flex;align-items:baseline;gap:12px}
.body h2 .n{font-family:'Instrument Sans',sans-serif;font-size:.92rem;font-weight:500;letter-spacing:0;font-variant-numeric:tabular-nums;color:var(--gold)}
.body h3{font-size:1.15rem;margin:30px 0 10px}
.body p{margin-bottom:18px;color:rgba(242,236,228,.84)}
.body ul,.body ol{margin:0 0 20px 1.25em;color:rgba(242,236,228,.84)}
.body li{margin-bottom:8px;padding-left:4px}
.body li::marker{color:var(--bronze)}
.body a{color:var(--bronze-2);text-decoration-color:rgba(226,181,138,.45);text-underline-offset:3px}
.body a:hover{text-decoration-color:var(--bronze-2)}
.body strong{color:var(--ink);font-weight:600}
sup.fn{font-size:.7em;font-weight:600;margin-left:2px}
sup.fn a{text-decoration:none}
.body ol.sources{font-size:.94rem}
.body ol.sources li{scroll-margin-top:90px}
.body ol.sources li:target{color:var(--ink);background:rgba(181,131,90,.12);border-radius:4px}
.cta{margin:56px 0 0;border:1px solid rgba(181,131,90,.45);border-radius:14px;padding:28px;background:linear-gradient(150deg,rgba(181,131,90,.14),rgba(17,14,11,.6))}
.cta p{color:var(--ink-60);margin:10px 0 20px}
.cta .btns{display:flex;gap:12px;flex-wrap:wrap}
.btn{display:inline-block;text-decoration:none;font-size:.97rem;font-weight:600;line-height:1.5;padding:10px 20px;border-radius:99px;border:1px solid rgba(181,131,90,.55)}
.btn.solid{background:var(--bronze-2);border-color:var(--bronze-2);color:#170F09}
.btn:hover{filter:brightness(1.08)}
.more{max-width:720px;margin:0 auto;padding:40px 0 90px;border-top:1px solid var(--line);display:flex;justify-content:space-between;gap:10px 22px;flex-wrap:wrap;font-size:.97rem;color:var(--ink-60)}
.more a{text-decoration:none;font-weight:600;color:var(--bronze-2)}
.more a:hover{text-decoration:underline}
footer{border-top:1px solid var(--line);padding:28px 0}
.foot{display:flex;justify-content:space-between;gap:12px 16px;flex-wrap:wrap;font-size:.9rem;color:var(--ink-60)}
.foot a{text-decoration:none;color:var(--ink-60)}
.foot a:hover{color:var(--bronze-2)}
@media(max-width:560px){body{font-size:16px}.wrap{padding:0 20px}.entry{padding-top:48px}.hub-head{padding-top:56px}.cards{grid-template-columns:1fr}}
@media(prefers-reduced-motion:reduce){*{transition:none!important}}
""".strip()

FONTS = ('<link rel="preconnect" href="https://fonts.googleapis.com">\n'
         '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>\n'
         '<link href="https://fonts.googleapis.com/css2?family=Bricolage+Grotesque:opsz,wght@12..96,300..800'
         '&amp;family=Instrument+Sans:ital,wght@0,400..700;1,400..700&amp;family=Instrument+Serif:ital@1'
         '&amp;family=JetBrains+Mono:wght@400;500;600&amp;display=swap" rel="stylesheet">')


def _jsonld(data: dict) -> str:
    text = json.dumps(data, ensure_ascii=False, separators=(",", ":"))
    text = text.replace("<", "\\u003c").replace(">", "\\u003e").replace("&", "\\u0026")
    return f'<script type="application/ld+json">{text}</script>'


SECTIONS_NAV = [("playbooks", "Playbooks"), ("skills", "Skills"), ("news", "AI news")]
# The bar, the phone menu and the footer say the same as on the home page and the other pages.
# These three sections sit together under "Free guides"; tools/test_guides.py checks that all pages agree.
GUIDES_URL = "/guides"
BAR = [("/creators", "For creators"), ("/lab", "The lab"), ("/#work", "Work"), ("/services", "For businesses"), (GUIDES_URL, "Free guides")]
FOOTER = [("/", "Home"), ("/creators", "For creators"), ("/lab", "The lab"), ("/services", "For businesses"), (GUIDES_URL, "Free guides")]
FOOTER_END = [("/privacy", "Privacy")]
MENU_JS = """<script>
(function(){var h=document.documentElement,b=document.getElementById('navBurger'),m=document.getElementById('mnav'),n=document.querySelector('nav');
function menu(open){h.classList.toggle('menu',open);b.setAttribute('aria-expanded',open);b.setAttribute('aria-label',open?'Close menu':'Open menu')}
b.addEventListener('click',function(){menu(!h.classList.contains('menu'))});
m.addEventListener('click',function(e){if(e.target.closest('a'))menu(false)});
addEventListener('keydown',function(e){if(e.key==='Escape'&&h.classList.contains('menu')){menu(false);b.focus()}});
addEventListener('pageshow',function(e){if(e.persisted)menu(false)});
var wide=matchMedia('(min-width:1081px)');if(wide.addEventListener)wide.addEventListener('change',function(e){if(e.matches)menu(false)});
function line(){var d=h.scrollHeight-innerHeight;n.style.setProperty('--sp',d>0?Math.min(1,scrollY/d).toFixed(4):0)}
addEventListener('scroll',line,{passive:true});addEventListener('resize',line,{passive:true});line()})();
</script>"""


def tabs_html(current: str) -> str:
    """The Playbooks / Skills / AI news switch under each list page's heading."""
    return '<p class="tabs">' + "".join(
        f'<a href="/{key}/"' + (' aria-current="page"' if key == current else "") + f">{label}</a>"
        for key, label in SECTIONS_NAV) + "</p>"


def filters_html(noun: str) -> str:
    return f"""  <input class="fr" type="radio" name="aud" id="f-all" checked>
  <input class="fr" type="radio" name="aud" id="f-business">
  <input class="fr" type="radio" name="aud" id="f-creator">
  <div class="filters" role="group" aria-label="Show {noun} for">
    <label for="f-all">All</label><label for="f-business">Business</label><label for="f-creator">Creator</label>
  </div>"""


def tab_title(title: str) -> str:
    """The title in the browser tab and in Google's results, where about 60 characters fit. If it's longer, the
    " · DalesAI ..." at the end gets shorter first. A headline with two stories then keeps the first one.
    The page itself and the card people see when they share it always show the whole title."""
    name, _, end = title.partition(" · ")
    first = name.split(", and ")[0]
    return next((t for t in (title, f"{name} · DalesAI", name, f"{first} · {end}", first) if len(t) <= TAB_MAX), name)


def _title(text: str) -> str:
    """For <title>. An apostrophe stays an apostrophe there: as a code it would make the title look longer than it is."""
    return _esc(text).replace("&#x27;", "'")


LETTER = {"business": ("My business:", "What eats my time:"), "creator": ("My channel:", "What people keep asking me:")}


def letter(subject: str, audience: str = "") -> str:
    """A mail link that opens a letter that is already started, so nobody has to invent a beginning.
    The home page and the other pages use the same words."""
    lines = LETTER.get(audience, ("My business or channel:", "What eats my time, or what people keep asking me:"))
    body = "\r\n\r\n".join(["Hi Ty,", *(f"{line} " for line in lines)]) + "\r\n"
    return _esc(f"mailto:hello@dalesai.com?subject={quote(subject, safe='')}&body={quote(body, safe='')}")


def _page(*, title: str, description: str, url: str, og_type: str, jsonld: list[dict], main: str,
          current: str, year: int, extra_css: str = "", script: str = "", noindex: bool = False) -> str:
    t, d, u = _esc(title), _esc(description), _esc(url)
    here = ' aria-current="true"'
    nav_links = "\n".join(f'      <a href="{href}"{here if href == GUIDES_URL and current else ""}>{label}</a>' for href, label in BAR)
    kinds = "".join(f'<a href="/{key}/"{here if key == current else ""}>{label}</a>' for key, label in SECTIONS_NAV)
    menu_links = "\n".join(f'    <a class="ml" href="{href}">{label}</a>' + (f'\n    <p class="ml-sub">{kinds}</p>' if href == GUIDES_URL else "")
                           for href, label in [("/", "Home"), *BAR, ("/#contact", "Contact")])
    foot_links = "\n".join(f'    <a href="{href}">{label}</a>' for href, label in FOOTER + [(f"/{key}/", label) for key, label in SECTIONS_NAV] + FOOTER_END)
    robots = '\n<meta name="robots" content="noindex">' if noindex else ""
    css = CSS + ("\n" + extra_css if extra_css else "")
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="UTF-8">
<script>document.documentElement.classList.add("js")</script>
<meta name="viewport" content="width=device-width, initial-scale=1.0">
<title>{_title(tab_title(title))}</title>
<meta name="description" content="{d}">{robots}
<link rel="canonical" href="{u}">
<link rel="icon" type="image/png" href="/favicon.png">
<link rel="apple-touch-icon" href="/favicon.png">
<meta property="og:type" content="{og_type}">
<meta property="og:site_name" content="DalesAI">
<meta property="og:url" content="{u}">
<meta property="og:title" content="{t}">
<meta property="og:description" content="{d}">
<meta property="og:image" content="{SITE_URL}/img/og-trip.jpg">
<meta property="og:image:width" content="1200">
<meta property="og:image:height" content="630">
<meta name="twitter:card" content="summary_large_image">
<meta name="twitter:title" content="{t}">
<meta name="twitter:description" content="{d}">
<meta name="twitter:image" content="{SITE_URL}/img/og-trip.jpg">
<meta name="theme-color" content="#0A0908">
{FONTS}
<style>
{css}
</style>
{chr(10).join(_jsonld(j) for j in jsonld)}
</head>
<body>
<a class="skip" href="#main">Skip to content</a>
<nav aria-label="Main">
  <div class="nav-inner">
    <a class="logo" href="/">Dales<span>AI</span></a>
    <div class="nav-right">
{nav_links}
      <a class="nav-btn" href="/#contact">Contact</a>
      <button class="nav-burger" id="navBurger" type="button" aria-label="Open menu" aria-expanded="false" aria-controls="mnav"><i></i><i></i></button>
    </div>
  </div>
  <span class="nav-prog" aria-hidden="true"></span>
</nav>
<div class="mnav" id="mnav">
  <div class="mnav-in">
{menu_links}
    <div class="mnav-foot"><a href="mailto:hello@dalesai.com">hello@dalesai.com</a><span>Arizona</span></div>
  </div>
</div>
<main id="main">
{main}
</main>
<footer>
  <div class="wrap foot">
    <span>&copy; {year} DalesAI &middot; Arizona</span>
{foot_links}
    <a href="mailto:hello@dalesai.com">hello@dalesai.com</a>
  </div>
</footer>
{MENU_JS}
{script}
</body>
</html>
"""


def crumbs_html(steps: list[tuple[str, str]], here: str) -> str:
    """The small line above a heading: Home / Free guides / Playbooks / Business."""
    links = [f'<a href="{href}">{label}</a>' for href, label in [("/", "Home"), (GUIDES_URL, "Free guides"), *steps]]
    return '<p class="crumbs">' + "<span>/</span>".join(links + [here]) + "</p>"


def _crumb_ld(items: list[tuple[str, str]]) -> dict:
    """The same line for search engines. items: what comes after Home / Free guides."""
    items = [("Home", SITE_URL + "/"), ("Free guides", SITE_URL + GUIDES_URL), *items]
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i, "name": name, "item": url} for i, (name, url) in enumerate(items, 1)]}


def entry_url(entry: Entry) -> str:
    return f"{SITE_URL}/playbooks/{entry.slug}/"


def render_sources(sources: list[tuple[str, str]]) -> str:
    items = "".join(
        (f'<li id="source-{n}"><a href="{_esc(url)}">{_esc(title)}</a></li>' if url.startswith("https://")
         else f'<li id="source-{n}">{_esc(title)}</li>')
        for n, (title, url) in enumerate(sources, 1))
    return f'<ol class="sources">{items}</ol>'


def article_ld(*, title: str, summary: str, url: str, section: str, published: dt.date, modified: dt.date,
               sources: list[tuple[str, str]]) -> dict:
    article = {
        "@context": "https://schema.org", "@type": "Article",
        "headline": title, "description": summary,
        "datePublished": published.isoformat(), "dateModified": modified.isoformat(),
        "image": f"{SITE_URL}/img/og-trip.jpg", "url": url,
        "mainEntityOfPage": url, "articleSection": section,
        "author": {"@type": "Person", "name": "Ty Dale", "url": SITE_URL + "/"},
        "publisher": {"@type": "Organization", "name": "DalesAI", "url": SITE_URL + "/",
                      "logo": {"@type": "ImageObject", "url": f"{SITE_URL}/favicon.png"}},
    }
    if sources:
        article["citation"] = [u for _, u in sources]
    return article


def _ask(where: str, wide: bool = False) -> tuple[str, str, str, str]:
    """The sign-up box for a page here: the box, its CSS, its script and the link to it. Empty while it's switched off."""
    import signup   # not at the top of the file: signup.py itself needs this file
    return (signup.box(where, wide), "\n" + signup.CSS, signup.JS, signup.hint(where)) if signup.on() else ("", "", "", "")


class Picture(NamedTuple):
    file: str                    # in img/
    size: tuple[int, int]
    alt: str
    under: str                   # the heading it stands next to
    note: str = ""


# A picture next to one part of a playbook. Only where it shows what the words describe.
PICTURES = {
    "missed-call-text-back": Picture("trip-phone.webp", (960, 960), "A phone after a missed call. The AI texts back, the caller picks a time, and the visit is booked.",
                                     "What the AI does", "A demo. The business and the names are made up."),
}
PICTURE_CSS = """
.show{float:right;width:236px;margin:6px 0 22px 30px}
.show img{display:block;width:100%;height:452px;object-fit:cover;object-position:54.5% 50%;-webkit-mask-image:linear-gradient(90deg,transparent,#000 11%,#000 89%,transparent),linear-gradient(transparent,#000 5%,#000 95%,transparent);-webkit-mask-composite:source-in;mask-image:linear-gradient(90deg,transparent,#000 11%,#000 89%,transparent),linear-gradient(transparent,#000 5%,#000 95%,transparent);mask-composite:intersect}
.show figcaption{margin-top:8px;font-size:.88rem;line-height:1.45;color:var(--ink-60);text-align:center;text-wrap:balance}
.show~h2{clear:right}
@media(max-width:640px){.show{float:none;width:auto;margin:4px 0 22px}.show img{width:236px;margin:0 auto}}
""".rstrip()


def _picture(entry: Entry, heading: str) -> str:
    p = PICTURES.get(entry.slug)
    if not p or p.under != heading:
        return ""
    note = f"<figcaption>{_esc(p.note)}</figcaption>" if p.note else ""
    return f'<figure class="show"><img src="/img/{p.file}" width="{p.size[0]}" height="{p.size[1]}" alt="{_esc(p.alt)}" loading="lazy" decoding="async">{note}</figure>'


def render_entry(entry: Entry, year: int) -> str:
    m = entry.meta
    ask, ask_css, ask_js, hint = _ask("playbook")
    sources = entry.sources()
    aud = AUDIENCES[m["audience"]]
    svc_name, svc_link = SERVICES[m["service"]]
    pub, chk = entry.date("published"), entry.date("last_checked")
    minutes = max(1, round(word_count(entry) / 200))
    parts = []
    for i, (heading, lines) in enumerate(entry.sections, 1):
        hid = re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")
        parts.append(f'<h2 id="{hid}"><span class="n">{i:02d}</span>{_esc(heading)}</h2>' + _picture(entry, heading))
        if heading == "Sources":
            parts.append(render_sources(sources))
        else:
            parts.append(render_blocks(lines, len(sources)))
    body = "\n".join(parts)
    main = f"""<article class="wrap"><div class="entry">
  {crumbs_html([("/playbooks/", "Playbooks")], aud)}
  <h1>{_esc(m["title"])}</h1>
  <p class="lead">{_esc(m["summary"])}</p>
  <p class="meta"><span><b>{aud}</b></span><span>No. {entry.number()}</span><span>Checked {nice_date(chk)}</span><span>{minutes} min read</span>{hint}</p>
  <div class="body">
{body}
  </div>
{ask}
  <aside class="cta" aria-label="Related service">
    <p class="label">Related DalesAI service</p>
    <p><strong>{_esc(svc_name)}.</strong> Tell me what you want to automate or build, and I'll reply with an honest read on whether it's worth doing.</p>
    <div class="btns"><a class="btn solid" href="{letter(f'Playbook: {entry.slug}', m['audience'])}">Email hello@dalesai.com</a><a class="btn" href="{svc_link}">See the service</a></div>
  </aside>
</div>
<p class="more"><a href="/playbooks/">&larr; All playbooks</a><a href="{GUIDES_URL}">All free guides</a><span>Sources checked {nice_date(chk)}</span></p>
</article>"""
    article = article_ld(title=m["title"], summary=m["summary"], url=entry_url(entry), section=aud,
                         published=pub, modified=chk, sources=sources)
    crumbs = _crumb_ld([("Playbooks", SITE_URL + "/playbooks/"), (m["title"], entry_url(entry))])
    return _page(title=f"{m['title']} · DalesAI Playbooks", description=m["summary"], url=entry_url(entry),
                 og_type="article", jsonld=[article, crumbs], main=main, current="playbooks", year=year,
                 extra_css=ask_css + (PICTURE_CSS if entry.slug in PICTURES else ""), script=ask_js)


HUB_TITLE = "AI playbooks for small businesses and creators"
HUB_DESC = ("Plain-English playbooks on real jobs AI can do for a small business or a creator: "
            "what it does, what you need, and the honest limits.")


def render_hub(entries: list[Entry], year: int) -> str:
    ask, ask_css, ask_js, _ = _ask("playbooks", wide=True)
    cards = []
    for e in entries:
        m = e.meta
        aud = m["audience"]
        cards.append(f"""  <li class="card" data-audience="{aud}"><a href="/playbooks/{e.slug}/">
    <span class="card-top"><span>No. {e.number()}</span><span class="tag">{AUDIENCES[aud]}</span></span>
    <h2>{_esc(m["title"])}</h2>
    <p>{_esc(m["summary"])}</p>
    <span class="go">Read the playbook &rarr;</span>
  </a></li>""")
    listing = (f'<ul class="cards">\n' + "\n".join(cards) + "\n</ul>") if cards else '<p class="empty">The first playbooks are on the way.</p>'
    main = f"""<div class="wrap">
  <header class="hub-head">
    {crumbs_html([], "Playbooks")}
    <h1>Real jobs AI can do, <em class="metal">explained plainly.</em></h1>
    <p>Each playbook covers one job AI can do for a small business or a creator: what the AI does, what you need, the honest limits, and where to read more. New ones are added as they're written, and every source link is checked before a playbook goes up.</p>
    {tabs_html("playbooks")}
  </header>
{ask}
{filters_html("playbooks")}
{listing}
</div>"""
    item_list = {"@context": "https://schema.org", "@type": "CollectionPage", "name": HUB_TITLE,
                 "description": HUB_DESC, "url": SITE_URL + "/playbooks/",
                 "mainEntity": {"@type": "ItemList", "itemListElement": [
                     {"@type": "ListItem", "position": i, "url": entry_url(e), "name": e.meta["title"]}
                     for i, e in enumerate(entries, 1)]}}
    crumbs = _crumb_ld([("Playbooks", SITE_URL + "/playbooks/")])
    return _page(title=HUB_TITLE + " · DalesAI", description=HUB_DESC, url=SITE_URL + "/playbooks/",
                 og_type="website", jsonld=[item_list, crumbs], main=main, current="playbooks", year=year,
                 extra_css=ask_css, script=ask_js)


def _sitemap(site: Path, entries: list[Entry]) -> str:
    src = site / "sitemap.xml"
    locs = re.findall(r"<loc>\s*(.*?)\s*</loc>", src.read_text(encoding="utf-8")) if src.exists() else [SITE_URL + "/"]
    urls: list[tuple[str, str | None]] = [(u, None) for u in locs if not u.startswith(SITE_URL + "/playbooks/")]
    if entries:
        newest = max(e.date("last_checked") for e in entries)
        urls.append((SITE_URL + "/playbooks/", newest.isoformat()))
        urls += [(entry_url(e), e.date("last_checked").isoformat()) for e in entries]
    rows = []
    for loc, mod in urls:
        rows.append("  <url>\n    <loc>" + _esc(loc) + "</loc>\n" + (f"    <lastmod>{mod}</lastmod>\n" if mod else "") + "  </url>")
    return ('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
            + "\n".join(rows) + "\n</urlset>\n")


def _llms(site: Path, entries: list[Entry]) -> str:
    src = site / "llms.txt"
    head = src.read_text(encoding="utf-8").rstrip() + "\n" if src.exists() else "# DalesAI\n"
    if not entries:
        return head
    lines = ["", "## Playbooks", "",
             f"Plain-English guides to real jobs AI can do for small businesses and creators. Index: {SITE_URL}/playbooks/", ""]
    for e in entries:
        lines.append(f"- [{e.meta['title']}]({entry_url(e)}): {e.meta['summary']} ({AUDIENCES[e.meta['audience']]})")
    return head + "\n".join(lines) + "\n"


def build_playbooks(site: Path, out: Path, today: dt.date | None = None) -> list[Path]:
    """Write /playbooks/ pages and the full sitemap.xml and llms.txt into out.

    Raises PlaybookError if an entry can't be built. Returns the files written,
    relative to out.
    """
    today = today or dt.date.today()
    entries = load_entries(site)
    problems = []
    for e in entries:
        errs = field_errors(e)
        if [h for h, _ in e.sections] != SECTIONS:
            errs.append("sections are missing or out of order")
        if errs:
            problems.append(f"{e.name}: " + "; ".join(errs))
    numbers = [e.number() for e in entries]
    if len(set(numbers)) != len(numbers):
        problems.append("two entries share the same number")
    if problems:
        raise PlaybookError("playbook entries can't be built: " + " | ".join(problems))
    entries.sort(key=lambda e: e.number(), reverse=True)  # newest first

    written: list[Path] = []

    def write(rel: str, text: str) -> None:
        dest = out / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(text, encoding="utf-8")
        written.append(Path(rel))

    if entries:
        write("playbooks/index.html", render_hub(entries, today.year))
        for e in entries:
            write(f"playbooks/{e.slug}/index.html", render_entry(e, today.year))
    write("sitemap.xml", _sitemap(site, entries))
    write("llms.txt", _llms(site, entries))
    return written


# --------------------------------------------------------------------------
# Checking
# --------------------------------------------------------------------------

def _tree(root: Path) -> dict[str, Path]:
    files = {}
    for p in root.rglob("*"):
        rel = p.relative_to(root)
        if p.is_file() and not (set(rel.parts) & IGNORE_PARTS):
            files[rel.as_posix()] = p
    return files


def changed_files(base: Path, site: Path) -> tuple[list[str], list[str], list[str]]:
    """Return (added, modified, deleted) paths between base and site."""
    a, b = _tree(base), _tree(site)
    added = sorted(set(b) - set(a))
    deleted = sorted(set(a) - set(b))
    modified = sorted(k for k in set(a) & set(b) if a[k].read_bytes() != b[k].read_bytes())
    return added, modified, deleted


def _content_words(text: str) -> set[str]:
    words = set()
    for w in re.findall(r"[a-z0-9]+", text.lower()):
        if w in STOPWORDS:
            continue
        if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
            w = w[:-1]
        words.add(w)
    return words


def similarity(a: str, b: str) -> float:
    wa, wb = _content_words(a), _content_words(b)
    if not wa or not wb:
        return 0.0
    return len(wa & wb) / len(wa | wb)


def _sentences(lines: list[str]) -> list[str]:
    out = []
    for line in lines:
        if not line.strip() or HEADING_RE.match(line):
            continue
        line = LIST_RE.sub(r"\3", line)
        out.extend(s for s in re.split(r"(?<=[.!?])\s+", line.strip()) if s)
    return out


def _get(url: str, timeout: int) -> tuple[int | None, str]:
    """Return (HTTP status, note). Status is None when nothing answered."""
    headers = {"User-Agent": "Mozilla/5.0 (compatible; link-check/1.0)", "Accept": "text/html,*/*;q=0.8"}
    try:
        req = urllib.request.Request(url, headers=headers, method="GET")
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            resp.read(2048)
            return resp.status, ""
    except urllib.error.HTTPError as exc:
        return exc.code, ""
    except Exception as exc:  # network errors, timeouts, bad certificates
        return None, type(exc).__name__


def fetch_status(url: str, timeout: int = 20) -> tuple[bool, str]:
    """Load a source link. Dead links (no answer, 404, 410, 5xx) fail.

    401, 403 and 429 mean the site is up but blocks scripts, so they pass.
    Some sites (ftc.gov, for one) answer every script with a fake 404, even for
    their home page. So a 404 or 410 only counts as dead when the site's home
    page loads normally.
    """
    status, note = None, ""
    for _ in range(2):
        status, note = _get(url, timeout)
        if status is not None and status < 500:
            break
    if status is None:
        return False, note or "no answer"
    if status < 400:
        return True, str(status)
    if status in (401, 403, 429):
        return True, f"{status} (site blocks scripts, counted as up)"
    if status in (404, 410):
        root = re.match(r"(https?://[^/?#]+)", url)
        home, _ = _get(root.group(1) + "/", timeout) if root else (None, "")
        if home is not None and home >= 400:
            return True, f"{status}, but the home page also refuses scripts ({home}), counted as up"
    return False, str(status)


def _csp(headers_text: str) -> dict[str, list[str]]:
    m = re.search(r"Content-Security-Policy:\s*(.+)", headers_text)
    out: dict[str, list[str]] = {}
    if m:
        for part in m.group(1).split(";"):
            bits = part.split()
            if bits:
                out[bits[0]] = bits[1:]
    return out


def _allowed_by(csp: dict[str, list[str]], directive: str, url: str) -> bool:
    sources = csp.get(directive, csp.get("default-src", []))
    m = re.match(r"(https?)://([^/:?#]+)", url)
    if not m:
        return False
    origin = f"{m.group(1)}://{m.group(2).lower()}"
    if m.group(2).lower() in ALLOWED_LINK_HOSTS and "'self'" in sources:
        return True
    return origin in sources


def style_problems(e: Entry) -> list[str]:
    probs = []
    for label, pat in STYLE_PATTERNS.items():
        m = pat.search(e.raw)
        if m:
            line = e.raw.count("\n", 0, m.start()) + 1
            probs.append(f"{e.name}:{line} has {label}")
    return probs


def truth_problems(e: Entry, prices_need_source: bool = False, own_numbers: bool = False) -> list[str]:
    """Prices, claims and numbers. With prices_need_source (news), a price is
    allowed when its sentence has a footnote; otherwise any price fails.
    With own_numbers (Mac tests), statistics are our own results and need no footnote."""
    probs = []
    nsrc = len(e.sources())
    text_lines = e.prose_lines() + [e.meta.get("title", ""), e.meta.get("summary", "")]
    plain = "\n".join(BARE_URL_RE.sub(" ", LINK_RE.sub(r"\1", l)) for l in text_lines)
    if not prices_need_source:
        for pat in PRICE_PATTERNS:
            m = pat.search(plain)
            if m:
                probs.append(f"{e.name}: mentions a price ('{m.group(0)}')")
                break
    low = plain.lower()
    for phrase in BANNED_PHRASES:
        if phrase in low:
            probs.append(f"{e.name}: uses '{phrase}'")
    patterns = ([] if own_numbers else STAT_PATTERNS) + (PRICE_PATTERNS if prices_need_source else [])
    for sent in _sentences(e.prose_lines()):
        clean = BARE_URL_RE.sub(" ", LINK_RE.sub(r"\1", sent))
        if any(p.search(FOOTNOTE_RE.sub("", clean)) for p in patterns) and not FOOTNOTE_RE.search(sent):
            kind = "number or price" if prices_need_source else "statistic"
            probs.append(f"{e.name}: {kind} without a footnote: '{sent[:70]}'")
    for n in FOOTNOTE_RE.findall("\n".join(e.prose_lines())):
        if not 1 <= int(n) <= nsrc:
            probs.append(f"{e.name}: footnote [^{n}] has no matching source")
    return probs


def source_problems(e: Entry, low: int, high: int) -> list[str]:
    probs = []
    src = e.sources()
    lines = [l for l in e.section("Sources") if l.strip()]
    if len(lines) != len(src):
        probs.append(f"{e.name}: every Sources line must be '- [Title](https://...)'")
    if not low <= len(src) <= high:
        probs.append(f"{e.name}: {len(src)} sources (needs {low} to {high})")
    urls = [u for _, u in src]
    if len(set(urls)) != len(urls):
        probs.append(f"{e.name}: the same source is listed twice")
    probs += [f"{e.name}: source {u} must start with https://" for u in urls if not u.startswith("https://")]
    return probs


def link_problems(e: Entry) -> list[str]:
    probs = []
    own = {u for _, u in e.sources()}
    for line in e.prose_lines():
        urls = [u for _, u in LINK_RE.findall(line)]
        urls += BARE_URL_RE.findall(LINK_RE.sub(" ", line))
        for u in urls:
            low = u.lower()
            host = re.match(r"https://([^/:?#]+)", low)
            if (u in own or u in WHOP_LISTING_URLS or (host and host.group(1) in ALLOWED_LINK_HOSTS)
                    or low.startswith("mailto:") and low.split("?")[0].endswith("@dalesai.com")
                    or (u.startswith("/") and not u.startswith("//"))):
                continue
            probs.append(f"{e.name}: link to {u} is not dalesai.com or one of its sources")
    return probs


def page_problems(built: Path, folder: str, pages: list[tuple[str, str]]) -> list[str]:
    """Pages exist, are in sitemap.xml and llms.txt, and load only what _headers allows.

    pages: (slug, full address) for each entry.
    """
    need = [f"{folder}/index.html"] + [f"{folder}/{slug}/index.html" for slug, _ in pages]
    probs = [f"missing page {p}" for p in need if not (built / p).is_file()]
    sitemap = (built / "sitemap.xml").read_text(encoding="utf-8") if (built / "sitemap.xml").exists() else ""
    llms = (built / "llms.txt").read_text(encoding="utf-8") if (built / "llms.txt").exists() else ""
    for slug, address in pages:
        if address not in sitemap:
            probs.append(f"{slug} missing from sitemap.xml")
        if address not in llms:
            probs.append(f"{slug} missing from llms.txt")
    csp = _csp((built / "_headers").read_text(encoding="utf-8") if (built / "_headers").exists() else "")
    tag_re = re.compile(r"<(script|img|iframe|link|source|video|audio|embed|object)\b([^>]*)>", re.I)
    for page in sorted((built / folder).rglob("*.html")) if (built / folder).is_dir() else []:
        text = page.read_text(encoding="utf-8")
        for tag, attrs in tag_re.findall(text):
            tag = tag.lower()
            m = re.search(r'\b(?:src|href)="([^"]+)"', attrs)
            if not m or not re.match(r"(?i)https?:|//", m.group(1)):
                continue
            url = html.unescape(m.group(1))
            if tag == "link":
                rel = re.search(r'\brel="([^"]+)"', attrs)
                rel = rel.group(1).lower() if rel else ""
                if rel in ("canonical", "preconnect", "dns-prefetch", "alternate"):
                    continue
                directive = "style-src" if "stylesheet" in rel else "img-src" if "icon" in rel else "default-src"
            else:
                directive = {"script": "script-src", "img": "img-src", "iframe": "frame-src"}.get(tag, "default-src")
            if not _allowed_by(csp, directive, url):
                probs.append(f"{page.relative_to(built).as_posix()} loads {url}, which _headers ({directive}) blocks")
    return probs


def check_playbooks(site: Path, base: Path | None = None, author: str | None = None,
                    branch: str | None = None, today: dt.date | None = None, check_links: bool = False,
                    built: Path | None = None, fetch=None) -> list[tuple[bool, str, str]]:
    """Run the Playbooks rules. Returns (ok, rule, detail) for each rule.

    base:   a copy of main to compare against (pull requests). Without it, the
            rules that are about a pull request are skipped.
    author: the pull request author's GitHub login. Anyone but the owner may
            only touch playbooks/entries/*.md and playbooks/backlog.md.
    branch: the pull request's branch. The weekly writing routine opens pull
            requests from the owner's account on claude/ branches, so those
            get the same limits as everyone else.
    """
    today = today or dt.date.today()
    fetch = fetch or fetch_status
    results: list[tuple[bool, str, str]] = []

    def add(rule: str, problems: list[str], ok_text: str) -> None:
        results.append((not problems, rule, ok_text if not problems else "; ".join(problems)))

    entries = load_entries(site)
    base_entries = load_entries(base) if base else []
    base_by_name = {e.name: e for e in base_entries}
    new_names: set[str] = set()
    touched_names: set[str] = set()

    # 1. Files
    if base is None:
        results.append((True, "pb-files", "skipped (no pull request to compare against)"))
    else:
        added, modified, deleted = changed_files(base, site)
        new_names = {Path(p).name for p in added if ENTRY_PATH_RE.match(p)}
        touched_names = new_names | {Path(p).name for p in modified if ENTRY_PATH_RE.match(p)}
        routine = (branch or "").lower().startswith(ROUTINE_BRANCH_PREFIX)
        if author and author.lower() == OWNER_LOGIN and not routine:
            results.append((True, "pb-files", f"owner's pull request, {len(added) + len(modified) + len(deleted)} files changed"))
        else:
            lane_re, lane_backlog = next(
                (v for k, v in LANES.items() if (branch or "").lower().startswith(k)), LANES["claude/playbook-"])
            probs = [f"not allowed to change {p}" for p in added + modified
                     if not (lane_re.match(p) or p == lane_backlog)]
            probs += [f"not allowed to delete {p}" for p in deleted]
            lane_new = [p for p in added if lane_re.match(p)]
            if len(lane_new) > 1:
                probs.append(f"adds {len(lane_new)} entries (one per pull request)")
            if probs and routine:
                probs.append(f"{ROUTINE_BRANCH_PREFIX} branches are for new entries only; use another branch name for site changes")
            add("pb-files", probs, f"only this series' files changed ({len(added) + len(modified)})")

    if not entries:
        for rule in ("pb-front-matter", "pb-sections", "pb-length", "pb-house-style", "pb-truth",
                     "pb-sources", "pb-links", "pb-duplicates", "pb-pages"):
            results.append((True, rule, "no entries yet"))
        return results

    # 2. Front matter
    probs = []
    for e in entries:
        probs += [f"{e.name}: {x}" for x in field_errors(e)]
    numbers = [e.number() for e in entries if e.number()]
    dup_numbers = sorted({n for n in numbers if numbers.count(n) > 1})
    if dup_numbers:
        probs.append("numbers used twice: " + ", ".join(map(str, dup_numbers)))
    by_number = {e.number(): e for e in entries if e.number()}
    base_max = max((e.number() or 0 for e in base_entries), default=0)
    base_slugs = {e.slug for e in base_entries}
    new_entries = sorted((e for e in entries if e.name in new_names), key=lambda e: e.number() or 0)
    for k, e in enumerate(new_entries, 1):
        if e.slug in base_slugs:
            probs.append(f"{e.name}: slug '{e.slug}' is already taken")
        if e.number() is not None and e.number() != base_max + k:
            probs.append(f"{e.name}: number should be {base_max + k} (next after {base_max + k - 1})")
        prev = by_number.get((e.number() or 0) - 1)
        if prev and prev.meta.get("audience") == e.meta.get("audience"):
            probs.append(f"{e.name}: audience must alternate; entry {prev.number()} is also {e.meta.get('audience')}")
    for e in entries:
        if e.name in touched_names:
            chk = e.date("last_checked")
            if chk and not (today - dt.timedelta(days=FRESH_DAYS) <= chk <= today + dt.timedelta(days=1)):
                probs.append(f"{e.name}: last_checked {chk} must be within the past {FRESH_DAYS} days")
    add("pb-front-matter", probs, f"{len(entries)} entries OK" + (f", {len(new_entries)} new" if base else ""))

    # 3. Sections
    probs = []
    for e in entries:
        probs += [f"{e.name}: {x}" for x in section_errors(e)]
    add("pb-sections", probs, "all six sections, in order")

    # 4. Length
    counts = {e.name: word_count(e) for e in entries}
    probs = [f"{n}: {c} words (needs {WORDS_MIN} to {WORDS_MAX})" for n, c in counts.items()
             if not WORDS_MIN <= c <= WORDS_MAX]
    add("pb-length", probs, f"{min(counts.values())} to {max(counts.values())} words")

    # 5. House style
    add("pb-house-style", [p for e in entries for p in style_problems(e)], "no em dashes, HTML or scripts")

    # 6. Truth rules
    add("pb-truth", [p for e in entries for p in truth_problems(e)], "no prices, claims or unsourced statistics")

    # 7. Sources
    probs, checked = [], 0
    for e in entries:
        probs += source_problems(e, SOURCES_MIN, SOURCES_MAX)
        if check_links and (base is None or e.name in touched_names):
            for _, u in e.sources():
                if u.startswith("https://"):
                    ok, status = fetch(u)
                    checked += 1
                    if not ok:
                        probs.append(f"{e.name}: dead source link {u} ({status})")
    detail = "1 to 5 https sources each" + (f", {checked} links load" if check_links else ", links not loaded (no pull request)")
    add("pb-sources", probs, detail)

    # 8. Links in the text
    add("pb-links", [p for e in entries for p in link_problems(e)], "only dalesai.com and listed sources")

    # 9. Near-duplicates
    probs = []
    for i, a in enumerate(entries):
        for b in entries[i + 1:]:
            for key in ("title", "summary"):
                s = similarity(a.meta.get(key, ""), b.meta.get(key, ""))
                if s > DUPLICATE_LIMIT:
                    probs.append(f"{a.name} and {b.name}: {key}s overlap {s:.0%}")
    add("pb-duplicates", probs, f"no pair overlaps more than {DUPLICATE_LIMIT:.0%}")

    # 10. Pages built, listed and loading only what the CSP allows
    probs = ["site was not built"] if built is None else page_problems(
        built, "playbooks", [(e.slug, entry_url(e)) for e in entries])
    add("pb-pages", probs, f"{len(entries) + 1} pages built, in sitemap and llms.txt, CSP OK")
    return results
