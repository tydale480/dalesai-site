#!/usr/bin/env python3
"""Skills and AI news for dalesai.com: read, build and check the entry files.

  skills/entries/<slug>.md   one short how-to lesson each  -> /skills/<slug>/
  news/issues/<date>.md      one weekly news issue each    -> /news/<date>/

Built on tools/playbooks.py (same parser, page shell and link rules). Used by
tools/build.py and tools/check_site.py. Standard library only.
"""
from __future__ import annotations

import datetime as dt
import re
from dataclasses import dataclass
from pathlib import Path

import playbooks as pb
from playbooks import Entry, PlaybookError, SITE_URL, _esc

AUDIENCES = {"business": "Business", "creator": "Creator", "both": "Business + Creator"}
MINUTES_MAX = 30
PROMPT_MIN_WORDS = 25
NEWS_ITEMS_MIN, NEWS_ITEMS_MAX = 3, 6
NEWS_GAP_DAYS = 5      # two issues can't be closer together than this
NEWS_FRESH_DAYS = 4    # a new issue's date must be this recent when it's checked
NEWS_NOTE = ("These issues are drafted with Claude, an AI made by Anthropic, which is one of the companies covered here. "
             "Ty Dale reads and approves each one before it goes up.")
FENCE_RE = re.compile(r"^```\s*$")


@dataclass(frozen=True)
class Series:
    key: str                  # folder and web address: skills -> /skills/
    code: str                 # rule name prefix: sk-entries, sk-format ...
    folder: str
    label: str                # shown in the nav, breadcrumbs and page titles
    fields: tuple[str, ...]
    sections: tuple[str, ...]
    words: tuple[int, int]
    sources: tuple[int, int]
    title_max: int
    hub_title: str
    hub_desc: str
    hub_h1: str
    hub_intro: str
    go: str
    empty: str
    llms_intro: str


SKILLS = Series(
    key="skills", code="sk", folder="skills/entries", label="Skills",
    fields=("title", "slug", "number", "audience", "summary", "minutes", "published", "last_checked"),
    sections=("When to use it", "Steps", "The prompt", "Example", "Watch out for"),
    words=(200, 650), sources=(0, 4), title_max=60,
    hub_title="AI skills: short lessons with a prompt to copy",
    hub_desc="Short, practical AI lessons for small businesses and creators. Each one has the steps, a prompt to copy and an honest list of what to watch out for.",
    hub_h1='Small AI skills, <em class="metal">ready to copy.</em>',
    hub_intro="Each skill is one small job you can do with an AI app today. You get the steps, a prompt to copy, an example, and what to watch out for. They work in any AI chat app, including the free ones.",
    go="Open the skill", empty="The first skills are on the way.",
    llms_intro="Short how-to lessons, each with steps and a prompt to copy.",
)
NEWS = Series(
    key="news", code="nw", folder="news/issues", label="AI news",
    fields=("title", "slug", "summary", "published"),
    sections=("The short version", "What happened", "What it means for you", "Sources"),
    words=(300, 900), sources=(3, 10), title_max=75,
    hub_title="AI news of the week, for small businesses and creators",
    hub_desc="The week's AI news in plain English: a few stories that matter to small businesses and creators, what they mean for you, and a source for each one.",
    hub_h1='AI news of the week, <em class="metal">in plain English.</em>',
    hub_intro="A short weekly read on what changed in AI and whether it matters to a small business or a creator. Every story links to its source.",
    go="Read the issue", empty="The first issue is on the way.",
    llms_intro="A weekly plain-English summary of AI news, with a source for every story.",
)
ALL = (SKILLS, NEWS)


# --------------------------------------------------------------------------
# Reading
# --------------------------------------------------------------------------

def load(site: Path, s: Series) -> list[Entry]:
    folder = site / s.folder
    if not folder.is_dir():
        return []
    return [pb.parse_entry(p) for p in sorted(folder.iterdir())
            if p.is_file() and p.suffix == ".md" and not p.name.startswith(".")]


def url_of(s: Series, e: Entry) -> str:
    return f"{SITE_URL}/{s.key}/{e.slug}/"


def newest_first(s: Series, entries: list[Entry]) -> list[Entry]:
    if s is SKILLS:
        return sorted(entries, key=lambda e: e.number() or 0, reverse=True)
    return sorted(entries, key=lambda e: e.meta.get("published", ""), reverse=True)


def split_fences(lines: list[str]) -> list[tuple[bool, list[str]]]:
    """Split a section into (is_fenced, lines) runs. An unclosed fence raises."""
    runs: list[tuple[bool, list[str]]] = [(False, [])]
    fenced = False
    for line in lines:
        if FENCE_RE.match(line):
            fenced = not fenced
            runs.append((fenced, []))
        else:
            runs[-1][1].append(line)
    if fenced:
        raise ValueError("a ``` block is never closed")
    return [r for r in runs if r[0] or "".join(r[1]).strip()]


def field_errors(s: Series, e: Entry) -> list[str]:
    errs, meta = list(e.errors), e.meta
    missing = [f for f in s.fields if not meta.get(f)]
    if missing:
        errs.append("missing " + ", ".join(missing))
    extra = sorted(set(meta) - set(s.fields))
    if extra:
        errs.append("unknown field " + ", ".join(extra))
    title, summary, slug = meta.get("title", ""), meta.get("summary", ""), meta.get("slug", "")
    if len(title) > s.title_max:
        errs.append(f"title is {len(title)} characters (max {s.title_max})")
    if summary and not pb.SUMMARY_MIN <= len(summary) <= pb.SUMMARY_MAX:
        errs.append(f"summary is {len(summary)} characters (needs {pb.SUMMARY_MIN} to {pb.SUMMARY_MAX})")
    if slug and (not pb.SLUG_RE.match(slug) or len(slug) > 80):
        errs.append(f"slug '{slug}' must be lowercase letters, numbers and single dashes")
    if slug and slug != e.stem:
        errs.append(f"slug '{slug}' doesn't match the file name {e.name}")
    for key in ("published", "last_checked"):
        if meta.get(key) and e.date(key) is None:
            errs.append(f"{key} '{meta[key]}' must be a date like 2026-12-17")
    if s is SKILLS:
        if meta.get("number") and (e.number() is None or e.number() < 1):
            errs.append(f"number '{meta['number']}' must be a whole number from 1 up")
        if meta.get("audience") and meta["audience"] not in AUDIENCES:
            errs.append(f"audience '{meta['audience']}' must be business, creator or both")
        mins = meta.get("minutes", "")
        if mins and not (mins.isdigit() and 1 <= int(mins) <= MINUTES_MAX):
            errs.append(f"minutes '{mins}' must be a whole number from 1 to {MINUTES_MAX}")
        pub, chk = e.date("published"), e.date("last_checked")
        if pub and chk and chk < pub:
            errs.append("last_checked is before published")
    elif slug and meta.get("published") and slug != meta["published"]:
        errs.append(f"slug '{slug}' must be the published date, {meta['published']}")
    return errs


def format_errors(s: Series, e: Entry) -> list[str]:
    errs = []
    headings = [h for h, _ in e.sections]
    allowed = [list(s.sections)]
    if s is SKILLS:
        allowed.append(list(s.sections) + ["Sources"])  # optional for skills
    if headings not in allowed:
        errs.append("sections must be exactly: " + " / ".join(s.sections) + "; found: " + (" / ".join(headings) or "none"))
    if e.sections and not e.body.lstrip().startswith("## "):
        errs.append("text before the first section heading")
    for h, lines in e.sections:
        if not "".join(lines).strip():
            errs.append(f"section '{h}' is empty")
        try:
            runs = split_fences(lines)
        except ValueError as exc:
            errs.append(f"section '{h}': {exc}")
            continue
        for fenced, part in runs:
            for line in part:
                m = None if fenced else pb.HEADING_RE.match(line)
                if m and len(m.group(1)) != 3:
                    errs.append(f"heading '{line.strip()}' (use ## for sections, ### inside them)")
        blocks = [part for fenced, part in runs if fenced]
        if s is NEWS and blocks:
            errs.append(f"section '{h}' has a ``` block (skills only)")
        if s is SKILLS and h == "The prompt":
            words = len(" ".join(blocks[0]).split()) if blocks else 0
            if len(blocks) != 1:
                errs.append(f"'The prompt' needs exactly one ``` block, found {len(blocks)}")
            elif words < PROMPT_MIN_WORDS:
                errs.append(f"the prompt is {words} words (needs at least {PROMPT_MIN_WORDS})")
    if s is SKILLS and not any(re.match(r"^\s*1[.)]\s", l) for l in e.section("Steps")):
        errs.append("'Steps' must be a numbered list")
    if s is NEWS:
        items = news_items(e)
        if not NEWS_ITEMS_MIN <= len(items) <= NEWS_ITEMS_MAX:
            errs.append(f"{len(items)} stories under 'What happened' (needs {NEWS_ITEMS_MIN} to {NEWS_ITEMS_MAX}, each with a ### heading)")
        for title, lines in items:
            if not pb.FOOTNOTE_RE.search("\n".join(lines)):
                errs.append(f"story '{title}' has no footnote to a source")
    return errs


def news_items(e: Entry) -> list[tuple[str, list[str]]]:
    items: list[tuple[str, list[str]]] = []
    for line in e.section("What happened"):
        m = pb.HEADING_RE.match(line)
        if m and len(m.group(1)) == 3:
            items.append((m.group(2), []))
        elif items:
            items[-1][1].append(line)
    return items


# --------------------------------------------------------------------------
# Rendering
# --------------------------------------------------------------------------

CSS = """
.box{position:relative;margin:0 0 22px;border:1px solid var(--line);border-radius:12px;background:var(--bg-2)}
.box pre{white-space:pre-wrap;overflow-wrap:anywhere;font-family:'JetBrains Mono',monospace;font-size:.84rem;line-height:1.7;color:rgba(242,236,228,.9);padding:22px 24px}
.box.prompt{border-color:rgba(181,131,90,.5)}
.box-top{display:flex;justify-content:space-between;align-items:center;gap:12px;border-bottom:1px solid var(--line-soft);padding:10px 12px 10px 24px;font-family:'JetBrains Mono',monospace;font-size:.66rem;letter-spacing:.16em;text-transform:uppercase;color:var(--gold)}
.copy{cursor:pointer;font:inherit;letter-spacing:.12em;text-transform:uppercase;color:#170F09;background:var(--bronze-2);border:0;border-radius:7px;padding:9px 16px}
.copy:hover{filter:brightness(1.08)}
.note{font-size:.88rem;color:var(--ink-60);margin:34px 0 0}
#f-business:checked~.cards .card[data-audience=both],#f-creator:checked~.cards .card[data-audience=both]{display:list-item}
""".strip()

COPY_JS = """<script>
document.querySelectorAll('.copy').forEach(function(b){b.hidden=false;b.addEventListener('click',function(){
var t=b.closest('.box').querySelector('pre').textContent;
function done(m){b.textContent=m;setTimeout(function(){b.textContent='Copy'},1800)}
if(navigator.clipboard){navigator.clipboard.writeText(t).then(function(){done('Copied')},function(){done('Select and copy')})}else{done('Select and copy')}
})});
</script>"""


def _render_section(s: Series, heading: str, lines: list[str], nsources: int) -> str:
    out = []
    for fenced, part in split_fences(lines):
        if not fenced:
            out.append(pb.render_blocks(part, nsources))
            continue
        text = _esc("\n".join(part).strip("\n"))
        if heading == "The prompt":
            out.append('<div class="box prompt"><div class="box-top"><span>Copy this prompt</span>'
                       f'<button class="copy" type="button" hidden>Copy</button></div><pre>{text}</pre></div>')
        else:
            out.append(f'<div class="box"><pre>{text}</pre></div>')
    return "\n".join(out)


def word_count(e: Entry) -> int:
    return pb.word_count(e)


def render_entry(s: Series, e: Entry, year: int) -> str:
    m, sources = e.meta, e.sources()
    pub = e.date("published")
    chk = e.date("last_checked") or pub
    parts = []
    for i, (heading, lines) in enumerate(e.sections, 1):
        hid = re.sub(r"[^a-z0-9]+", "-", heading.lower()).strip("-")
        parts.append(f'<h2 id="{hid}"><span class="n">{i:02d}</span>{_esc(heading)}</h2>')
        if heading == "Sources":
            parts.append(pb.render_sources(sources))
        else:
            parts.append(_render_section(s, heading, lines, len(sources)))
    body = "\n".join(parts)
    if s is SKILLS:
        tag = AUDIENCES[m["audience"]]
        crumb = f"Skill {e.number():02d}"
        facts = [f"<b>{tag}</b>", f"No. {e.number():02d}", f"Takes about {m['minutes']} min", f"Checked {pb.nice_date(chk)}"]
        cta = ("Want this done for you?", "I set up AI that handles jobs like this one automatically, using your own words and rules. Tell me what takes up your time, and I'll reply with an honest read on whether it's worth building.")
        back = "All skills"
    else:
        tag = s.label
        crumb = pb.nice_date(pub)
        minutes = max(1, round(word_count(e) / 200))
        facts = [f"<b>{tag}</b>", pb.nice_date(pub), f"{len(news_items(e))} stories", f"{minutes} min read"]
        cta = ("Not sure what this means for you?", "Tell me what your business or channel does, and I'll reply with an honest read on whether any of this is worth your time.")
        back = "All issues"
    note = f'\n  <p class="note">{NEWS_NOTE}</p>' if s is NEWS else ""
    spans = "".join(f"<span>{f}</span>" for f in facts)
    main = f"""<article class="wrap"><div class="entry">
  <p class="crumbs"><a href="/">Home</a><span>/</span><a href="/{s.key}/">{s.label}</a><span>/</span>{crumb}</p>
  <h1>{_esc(m["title"])}</h1>
  <p class="lead">{_esc(m["summary"])}</p>
  <p class="meta">{spans}</p>
  <div class="body">
{body}
  </div>{note}
  <aside class="cta" aria-label="Work with DalesAI">
    <p class="label">{cta[0]}</p>
    <p>{cta[1]}</p>
    <div class="btns"><a class="btn solid" href="mailto:hello@dalesai.com?subject={_esc(s.key.capitalize())}%3A%20{_esc(e.slug)}">Email hello@dalesai.com</a><a class="btn" href="/#services">See the services</a></div>
  </aside>
</div>
<p class="more"><a href="/{s.key}/">&larr; {back}</a><a href="/playbooks/">Playbooks</a></p>
</article>"""
    article = pb.article_ld(title=m["title"], summary=m["summary"], url=url_of(s, e), section=tag,
                            published=pub, modified=chk, sources=sources)
    crumbs = pb._crumb_ld([("Home", SITE_URL + "/"), (s.label, f"{SITE_URL}/{s.key}/"), (m["title"], url_of(s, e))])
    return pb._page(title=f"{m['title']} · DalesAI {s.label.removeprefix('AI ').capitalize()}", description=m["summary"], url=url_of(s, e),
                    og_type="article", jsonld=[article, crumbs], main=main, current=s.key, year=year,
                    extra_css=CSS, script=COPY_JS if s is SKILLS else "")


def render_hub(s: Series, entries: list[Entry], year: int) -> str:
    cards = []
    for e in entries:
        m = e.meta
        if s is SKILLS:
            attr, left, tag = f' data-audience="{m["audience"]}"', f"No. {e.number():02d} &middot; {m['minutes']} min", AUDIENCES[m["audience"]]
        else:
            attr, left, tag = "", pb.nice_date(e.date("published")), f"{len(news_items(e))} stories"
        cards.append(f"""  <li class="card"{attr}><a href="/{s.key}/{e.slug}/">
    <span class="card-top"><span>{left}</span><span class="tag">{tag}</span></span>
    <h2>{_esc(m["title"])}</h2>
    <p>{_esc(m["summary"])}</p>
    <span class="go">{s.go} &rarr;</span>
  </a></li>""")
    listing = '<ul class="cards">\n' + "\n".join(cards) + "\n</ul>" if cards else f'<p class="empty">{s.empty}</p>'
    filters = pb.filters_html("skills") if s is SKILLS else ""
    main = f"""<div class="wrap">
  <header class="hub-head">
    <p class="crumbs"><a href="/">Home</a><span>/</span>{s.label}</p>
    <h1>{s.hub_h1}</h1>
    <p>{s.hub_intro}</p>
    {pb.tabs_html(s.key)}
  </header>
{filters}
{listing}
</div>"""
    url = f"{SITE_URL}/{s.key}/"
    page_ld = {"@context": "https://schema.org", "@type": "CollectionPage", "name": s.hub_title,
               "description": s.hub_desc, "url": url,
               "mainEntity": {"@type": "ItemList", "itemListElement": [
                   {"@type": "ListItem", "position": i, "url": url_of(s, e), "name": e.meta["title"]}
                   for i, e in enumerate(entries, 1)]}}
    crumbs = pb._crumb_ld([("Home", SITE_URL + "/"), (s.label, url)])
    return pb._page(title=s.hub_title + " · DalesAI", description=s.hub_desc, url=url, og_type="website",
                    jsonld=[page_ld, crumbs], main=main, current=s.key, year=year, extra_css=CSS)


def build_series(site: Path, out: Path, today: dt.date | None = None) -> list[Path]:
    """Write the /skills/ and /news/ pages, and add them to sitemap.xml and llms.txt in out.

    Runs after playbooks.build_playbooks, which writes those two files.
    """
    today = today or dt.date.today()
    written: list[Path] = []
    rows, llms = [], []
    for s in ALL:
        entries = load(site, s)
        problems = []
        for e in entries:
            errs = field_errors(s, e) + format_errors(s, e)
            if errs:
                problems.append(f"{e.name}: " + "; ".join(errs))
        if s is SKILLS and len({e.number() for e in entries}) != len(entries):
            problems.append("two skills share the same number")
        if problems:
            raise PlaybookError(f"{s.key} entries can't be built: " + " | ".join(problems))
        entries = newest_first(s, entries)
        pages = {f"{s.key}/index.html": render_hub(s, entries, today.year)}
        for e in entries:
            pages[f"{s.key}/{e.slug}/index.html"] = render_entry(s, e, today.year)
        for rel, text in pages.items():
            dest = out / rel
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text, encoding="utf-8")
            written.append(Path(rel))

        def changed(e: Entry) -> str:
            return (e.date("last_checked") or e.date("published")).isoformat()

        rows.append((f"{SITE_URL}/{s.key}/", max(map(changed, entries)) if entries else None))
        rows += [(url_of(s, e), changed(e)) for e in entries]
        llms += ["", f"## {s.label}", "", f"{s.llms_intro} Index: {SITE_URL}/{s.key}/", ""]
        llms += [f"- [{e.meta['title']}]({url_of(s, e)}): {e.meta['summary']}" for e in entries]

    sm = out / "sitemap.xml"
    text = sm.read_text(encoding="utf-8")
    new = "".join("  <url>\n    <loc>" + _esc(loc) + "</loc>\n" + (f"    <lastmod>{mod}</lastmod>\n" if mod else "") + "  </url>\n"
                  for loc, mod in rows if f"<loc>{_esc(loc)}</loc>" not in text)
    sm.write_text(text.replace("</urlset>", new + "</urlset>"), encoding="utf-8")
    lt = out / "llms.txt"
    lt.write_text(lt.read_text(encoding="utf-8").rstrip() + "\n" + "\n".join(llms).rstrip() + "\n", encoding="utf-8")
    return written


# --------------------------------------------------------------------------
# Checking
# --------------------------------------------------------------------------

def check_series(site: Path, base: Path | None = None, today: dt.date | None = None,
                 check_links: bool = False, built: Path | None = None, fetch=None) -> list[tuple[bool, str, str]]:
    """Run five rules for each series. Returns (ok, rule, detail) for each rule.

    Which files a pull request may change is checked by pb-files in playbooks.py.
    """
    today = today or dt.date.today()
    fetch = fetch or pb.fetch_status
    results: list[tuple[bool, str, str]] = []
    touched: set[str] = set()
    added: set[str] = set()
    if base is not None:
        a, modified, _ = pb.changed_files(base, site)
        added, touched = set(a), set(a) | set(modified)

    for s in ALL:
        def add(rule: str, problems: list[str], ok_text: str) -> None:
            results.append((not problems, f"{s.code}-{rule}", ok_text if not problems else "; ".join(problems)))

        entries = load(site, s)
        base_entries = load(base, s) if base else []
        rel = {e.name: f"{s.folder}/{e.name}" for e in entries}
        new = [e for e in entries if rel[e.name] in added]
        changed = [e for e in entries if rel[e.name] in touched]

        # Fields, numbering and dates
        probs = [f"{e.name}: {x}" for e in entries for x in field_errors(s, e)]
        if s is SKILLS:
            nums = [e.number() for e in entries if e.number()]
            dup = sorted({n for n in nums if nums.count(n) > 1})
            if dup:
                probs.append("numbers used twice: " + ", ".join(map(str, dup)))
            top = max((e.number() or 0 for e in base_entries), default=0)
            for k, e in enumerate(sorted(new, key=lambda e: e.number() or 0), 1):
                if e.number() is not None and e.number() != top + k:
                    probs.append(f"{e.name}: number should be {top + k}")
            for e in changed:
                chk = e.date("last_checked")
                if chk and not today - dt.timedelta(days=pb.FRESH_DAYS) <= chk <= today + dt.timedelta(days=1):
                    probs.append(f"{e.name}: last_checked {chk} must be within the past {pb.FRESH_DAYS} days")
            others = [(x.name, x.meta) for x in pb.load_entries(site)]
            metas = [(e.name, e.meta) for e in entries]
            for i, (na, ma) in enumerate(metas):
                for nb, mb in metas[i + 1:] + others:
                    for key in ("title", "summary"):
                        score = pb.similarity(ma.get(key, ""), mb.get(key, ""))
                        if score > pb.DUPLICATE_LIMIT:
                            probs.append(f"{na} and {nb}: {key}s overlap {score:.0%}")
        else:
            dates = sorted((e.date("published"), e.name) for e in entries if e.date("published"))
            for (d1, _), (d2, n2) in zip(dates, dates[1:]):
                if (d2 - d1).days < NEWS_GAP_DAYS:
                    probs.append(f"{n2}: only {(d2 - d1).days} days after the issue before it (needs {NEWS_GAP_DAYS})")
            for e in new:
                d = e.date("published")
                if d and not today - dt.timedelta(days=NEWS_FRESH_DAYS) <= d <= today + dt.timedelta(days=1):
                    probs.append(f"{e.name}: published {d} must be within the past {NEWS_FRESH_DAYS} days")
        add("entries", probs, f"{len(entries)} OK" + (f", {len(new)} new" if base else ""))

        # Sections, the prompt block or the stories, and length
        probs = [f"{e.name}: {x}" for e in entries for x in format_errors(s, e)]
        counts = {e.name: word_count(e) for e in entries}
        probs += [f"{n}: {c} words (needs {s.words[0]} to {s.words[1]})" for n, c in counts.items()
                  if not s.words[0] <= c <= s.words[1]]
        add("format", probs, f"sections in order, {min(counts.values())} to {max(counts.values())} words" if counts else "nothing yet")

        # House style and truth. News may quote a price or a number, but only with a source.
        probs = []
        for e in entries:
            probs += pb.style_problems(e)
            probs += pb.truth_problems(e, prices_need_source=s is NEWS)
        add("truth", probs, "no unsourced numbers, claims, em dashes or HTML")

        # Sources and links
        probs, checked = [], 0
        for e in entries:
            probs += pb.source_problems(e, *s.sources)
            probs += pb.link_problems(e)
            if check_links and (base is None or e in changed):
                for _, u in e.sources():
                    if u.startswith("https://"):
                        ok, status = fetch(u)
                        checked += 1
                        if not ok:
                            probs.append(f"{e.name}: dead source link {u} ({status})")
        add("links", probs, f"only dalesai.com and listed sources, {checked} loaded" if check_links
            else "only dalesai.com and listed sources (not loaded, no pull request)")

        # Pages
        add("pages", ["site was not built"] if built is None else
            pb.page_problems(built, s.key, [(e.slug, url_of(s, e)) for e in entries]),
            f"{len(entries) + 1} pages built, in sitemap and llms.txt, CSP OK")
    return results
