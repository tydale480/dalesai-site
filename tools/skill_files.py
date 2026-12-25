#!/usr/bin/env python3
"""The free pack: the skills as ready-made files, and all playbooks in one PDF.

Every skill in skills/entries/ is turned into an Agent Skill, the format Claude
and other AI apps read: one text file with a name, a description that tells the
AI when to use it, and the instructions. On every build this writes:

  /skills/files/                        the page people get after signing up
  /skills/files/dalesai-playbooks.pdf   all playbooks to read or print (tools/booklet.py)
  /skills/files/dalesai-skills.plugin   all skills in one file, for Claude
  /skills/files/dalesai-skills.zip      the same, laid out for ChatGPT and Antigravity
  /skills/files/<slug>.md               one skill, for Hermes and any other AI app
  /skills/files/skills.json             what functions/mcp.js hands out (the link)

A new playbook or skill shows up in all of them by itself. The page and the files are left
out of sitemap.xml and llms.txt, and _headers tells search engines to skip them.

Used by tools/build.py and tools/check_site.py. Standard library only.
"""
from __future__ import annotations

import datetime as dt
import hashlib
import io
import json
import re
import zipfile
from dataclasses import dataclass
from pathlib import Path

import booklet
import playbooks as pb
import series as se
import signup
from playbooks import Entry, PlaybookError, SITE_URL

FOLDER = "skills/files"
PACK = "dalesai-skills"
LINK = f"{SITE_URL}/mcp"          # functions/mcp.js answers here
NAME_MAX, DESC_MAX = 64, 1024     # limits in the Agent Skills format
SKILL_BYTES_MAX = 100_000         # far below what the apps allow; a skill is a page of text
PLUGIN_SCHEMA = "https://agent-plugins.org/schemas/1.0.0/plugin.schema.json"
ABOUT = "Small AI jobs for small businesses and creators, each with clear instructions, an example and what to watch out for."

HOW = """## How to use this skill

1. The prompt below was written for people to copy and fill in. You are running it for them, so don't ask them to paste it. Take what the [square brackets] ask for from this chat and from files the person shared.
2. If something the prompt needs is still missing, ask for it in one short message before you start. Don't fill the gap with a guess.
3. Do what the prompt asks, and keep every rule in it.
4. Compare your result with "Watch out for". If one of those points applies here, tell the person in a sentence.
5. The steps at the end are for the person. Skip the ones about copying and pasting. Mention what is left for them to do, such as checking the facts before they send something."""


# --------------------------------------------------------------------------
# One skill
# --------------------------------------------------------------------------

def _plain(text: str) -> str:
    """One line without links, footnotes or bold marks."""
    text = pb.FOOTNOTE_RE.sub("", pb.LINK_RE.sub(r"\1", text))
    return re.sub(r"\s+", " ", text.replace("**", "").replace("`", "")).strip()


def description(e: Entry) -> str:
    """What the AI reads to decide whether this skill fits: the title, the summary and when to use it."""
    when = _plain(" ".join(e.section("When to use it")))
    first = re.split(r"(?<=[.!?])\s+", when)[0]
    return f"{e.meta['title'].rstrip('.')}. {_plain(e.meta['summary'])} {first}".strip()


def _section(e: Entry, name: str) -> str:
    """A section as it is on the page, without footnote numbers and with full web addresses."""
    out, fenced = [], False
    for line in e.section(name):
        if se.FENCE_RE.match(line):
            fenced = not fenced
        elif not fenced:
            line = re.sub(r"\]\(/", f"]({SITE_URL}/", pb.FOOTNOTE_RE.sub("", line))
        out.append(line.rstrip())
    return "\n".join(out).strip("\n")


def skill_md(e: Entry) -> str:
    """The whole SKILL.md for one entry."""
    checked = pb.nice_date(e.date("last_checked") or e.date("published"))
    parts = [
        "---\nname: " + e.slug + "\ndescription: " + json.dumps(description(e), ensure_ascii=False) + "\n---",
        f"# {e.meta['title']}",
        _plain(e.meta["summary"]),
        HOW,
        "## When to use it\n\n" + _section(e, "When to use it"),
        "## The prompt\n\n" + _section(e, "The prompt"),
        "## Example\n\n" + _section(e, "Example"),
        "## Watch out for\n\n" + _section(e, "Watch out for"),
        "## Steps for the person\n\n" + _section(e, "Steps"),
    ]
    if e.section("Sources"):
        parts.append("## Sources\n\n" + _section(e, "Sources"))
    parts.append(f"From {se.url_of(se.SKILLS, e)}, last checked {checked}.")
    return "\n\n".join(parts) + "\n"


# --------------------------------------------------------------------------
# All skills together
# --------------------------------------------------------------------------

def load(site: Path) -> list[Entry]:
    return se.newest_first(se.SKILLS, se.load(site, se.SKILLS))


def updated(entries: list[Entry]) -> dt.date:
    """The day the newest change was made. The same skills always give the same files."""
    return max(d for e in entries for d in (e.date("published"), e.date("last_checked")) if d)


def version(entries: list[Entry]) -> str:
    """1.<newest skill number>.<day of the last change>, so it only ever goes up."""
    return f"1.{max(e.number() for e in entries)}.{updated(entries):%Y%m%d}"


def _readme(entries: list[Entry]) -> str:
    rows = "\n".join(f"- **{e.meta['title']}** (`{e.slug}`): {_plain(e.meta['summary'])}" for e in entries)
    return f"""# DalesAI skills

{ABOUT} Once they are added to your AI app, just ask for one of these jobs. If the AI answers by itself, say "Use DalesAI" and ask again.

{rows}

## Your data

These files are plain instructions. They don't contain a program and don't send anything to DalesAI. What you type stays between you and the AI app you use.

## New skills

New ones come out every week. Download the file again at {SITE_URL}/{FOLDER}/ to get them, or use the link on that page, which always has the newest ones.

Made by Ty Dale, DalesAI. Questions: hello@dalesai.com
"""


def _manifests(entries: list[Entry]) -> tuple[str, str]:
    """(for Claude, for other apps). The same facts in the two layouts the apps ask for."""
    common = {"name": PACK, "version": version(entries), "description": ABOUT,
              "author": {"name": "Ty Dale, DalesAI", "url": SITE_URL + "/"}, "homepage": f"{SITE_URL}/skills/"}
    claude = {"name": PACK, "displayName": "DalesAI skills", **{k: v for k, v in common.items() if k != "name"}}
    portable = {"$schema": PLUGIN_SCHEMA, **common}
    return tuple(json.dumps(d, ensure_ascii=False, indent=2) + "\n" for d in (claude, portable))


def _pack(files: dict[str, str], day: dt.date) -> bytes:
    """A ZIP that comes out the same on every build: fixed order, fixed date, plain files."""
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for name, text in files.items():
            info = zipfile.ZipInfo(name, date_time=(day.year, day.month, day.day, 12, 0, 0))
            info.compress_type, info.create_system, info.external_attr = zipfile.ZIP_DEFLATED, 3, 0o100644 << 16
            z.writestr(info, text.encode("utf-8"))
    return buf.getvalue()


def _record(e: Entry, text: str) -> dict:
    data = text.encode("utf-8")
    return {"name": e.slug, "title": e.meta["title"], "summary": _plain(e.meta["summary"]), "description": description(e),
            "audience": e.meta["audience"], "minutes": int(e.meta["minutes"]), "page": se.url_of(se.SKILLS, e),
            "updated": (e.date("last_checked") or e.date("published")).isoformat(),
            "size": len(data), "digest": "sha256:" + hashlib.sha256(data).hexdigest(), "text": text}


def make(site: Path) -> dict[str, bytes]:
    """Every file, by its name inside /skills/files/. Empty when there are no skills yet."""
    entries = load(site)
    if not entries:
        return {}
    texts = {e.slug: skill_md(e) for e in entries}
    skills = {f"skills/{slug}/SKILL.md": text for slug, text in texts.items()}
    claude, portable = _manifests(entries)
    day, readme = updated(entries), _readme(entries)
    out = {
        f"{PACK}.plugin": _pack({".claude-plugin/plugin.json": claude, "README.md": readme, **skills}, day),
        f"{PACK}.zip": _pack({"plugin.json": portable, "README.md": readme, **skills}, day),
        "skills.json": (json.dumps({"version": version(entries), "updated": day.isoformat(),
                                    "skills": [_record(e, texts[e.slug]) for e in entries]},
                                   ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8"),
    }
    out.update({f"{slug}.md": text.encode("utf-8") for slug, text in texts.items()})
    playbooks = pb.load_entries(site)
    if playbooks:
        out[booklet.NAME] = booklet.make(playbooks)
    return out


# --------------------------------------------------------------------------
# The page
# --------------------------------------------------------------------------

CLAUDE_LINKS, CLAUDE_PLUGINS = "https://claude.ai/customize/connectors", "https://claude.ai/customize/plugins"
CHATGPT_PLUGINS = "https://chatgpt.com/plugins"
GROK_LINKS = "https://grok.com/connectors"
ANTIGRAVITY_ASK = ("Please add a link to my MCP servers. In ~/.gemini/config/mcp_config.json, add one called dalesai with this "   # tested word for word
                   f"serverUrl: {LINK}. It has no sign-in. Leave everything else in the file as it is.")
TRY = {  # what someone could type to try a skill
    "reply-to-a-bad-review": "Help me reply to a bad review.",
    "messy-notes-to-to-do-list": "Turn my messy notes into a to-do list.",
}


@dataclass(frozen=True)
class App:
    """One button on the page. The drawings are our own (24 x 24, lines in the button's color), not the
    companies' logos. The parts marked "mv" make one small move, named here, when the button is touched."""
    key: str
    name: str
    tint: str
    move: str
    drawing: str


APPS = (
    App("claude", "Claude", "#DD9470", "ink",          # a quill and its line
        '<path d="M19.8 3.9C13.2 4.2 8.5 7.7 7.4 14.8 13.6 14.6 18.9 10.6 19.8 3.9ZM14.4 9.3 4.6 19.4"/><path class="mv" d="M8.8 20.4h9.6" pathLength="1"/>'),
    App("chatgpt", "ChatGPT", "#9CC3A1", "hop",        # someone is typing
        '<path d="M5.6 4.6h12.8a2.2 2.2 0 0 1 2.2 2.2v7.4a2.2 2.2 0 0 1-2.2 2.2h-6.6l-4.4 3.7v-3.7H5.6a2.2 2.2 0 0 1-2.2-2.2V6.8a2.2 2.2 0 0 1 2.2-2.2Z"/>'
        '<g class="fill"><circle class="mv" cx="8.2" cy="10.5" r="1.15"/><circle class="mv" cx="12" cy="10.5" r="1.15"/><circle class="mv" cx="15.8" cy="10.5" r="1.15"/></g>'),
    App("grok", "Grok Bot", "#CDD2D8", "blink",        # a robot
        '<rect x="4.6" y="8.2" width="14.8" height="11.2" rx="3.2"/><path d="M12 8.2V5.4M2.4 12.4v3M21.6 12.4v3M9.8 16.1q2.2 1.2 4.4 0"/>'
        '<g class="fill"><circle cx="12" cy="4" r="1.3"/><circle class="mv" cx="9.1" cy="12.6" r="1.25"/><circle class="mv" cx="14.9" cy="12.6" r="1.25"/></g>'),
    App("antigravity", "Antigravity", "#FF9C90", "rise",   # neon, after one of its models
        '<g class="mv"><rect x="1" y="1" width="22" height="22" rx="3"/><g class="fill"><text x="12.2" y="18.2" text-anchor="middle" font-size="13" letter-spacing="-.3">Ne</text><text x="3.4" y="7.4" font-size="5.6">10</text></g></g>'),
    App("hermes", "Hermes", "#E6C478", "flap",         # a wing, as on the sandals of the messenger
        '<path class="mv" d="M3 20C2.9 10.6 9.2 4 21 3.6c-.3 4-2.7 6.2-6.6 6.6 1.6.6 3 .7 4.6.4-1 3.2-3.4 4.8-7 4.8 1.3.7 2.6.8 4 .5C13.7 18.9 9.6 20 3 20ZM6.2 16.8c1.7-3.2 4.2-5.4 8.2-6.6"/>'),
    App("other", "Another app", "#E2B58A", "clip",     # a paperclip: these are files to attach
        '<path class="mv" d="m19.4 11.4-7.6 7.6a4.6 4.6 0 0 1-6.5-6.5l7.9-7.9a3.1 3.1 0 0 1 4.4 4.4l-7.6 7.6a1.55 1.55 0 0 1-2.2-2.2l6.9-6.9"/>'),
)


def _icon(app: App) -> str:
    return f'<svg class="ic" viewBox="0 0 24 24" aria-hidden="true">{app.drawing}</svg>'


def _tints(app: App) -> str:
    """The button's color, and the same color thinner for its edge and its background."""
    rgb = ",".join(str(int(app.tint[i:i + 2], 16)) for i in (1, 3, 5))
    return f"[for=a-{app.key}],.a-{app.key}{{--tint:{app.tint};--edge:rgba({rgb},.42);--wash:rgba({rgb},.1);--move:{app.move}}}"


def _each(rule: str) -> str:
    """The same selector for every app, with its key in place of the star."""
    return ",".join(rule.replace("*", app.key) for app in APPS)


CSS = "\n".join([*map(_tints, APPS), f"""
{_each("#a-*:checked~.filters label[for=a-*]")}{{color:#170F09;background:var(--tint);border-color:var(--tint);--now:var(--move)}}
{_each("#a-*:checked~.filters label[for=a-*] .ic")}{{color:inherit;filter:none}}
{_each("#a-*:focus-visible~.filters label[for=a-*]")}{{outline:2px solid var(--ink);outline-offset:3px}}
{_each("#a-*:checked~.app:not(.a-*)")}{{display:none}}
@media(forced-colors:active){{{_each("#a-*:checked~.filters label[for=a-*]")}{{border:4px solid Highlight}}}}
""".strip(), """
.filters.apps{max-width:520px}
.filters.apps label{display:inline-flex;align-items:center;gap:9px;min-height:46px;padding:6px 20px 6px 15px;font-size:1.02rem;color:var(--ink);border-color:var(--edge)}
.filters.apps label:hover{border-color:var(--tint);background:var(--wash);--now:var(--move)}
.ic{flex:none;width:22px;height:22px;color:var(--tint);fill:none;stroke:currentColor;stroke-width:1.7;stroke-linecap:round;stroke-linejoin:round;overflow:visible}
.ic .fill{fill:currentColor;stroke:none;font-family:'Instrument Sans',sans-serif;font-weight:700}
[for=a-antigravity] .ic{width:28px;height:28px;margin-left:-2px;stroke-width:1.5}
[for=a-antigravity] .ic,.a-antigravity .ic{filter:drop-shadow(0 0 4px rgba(255,120,100,.75))}
.body h2.top{justify-content:space-between;align-items:center;gap:16px}
.top .ic{width:46px;height:46px;stroke-width:1.3;--now:var(--move)}
@media(prefers-reduced-motion:no-preference){
.mv{transform-box:fill-box;transform-origin:center;animation:var(--now,none) .7s ease-out both}
[for=a-chatgpt] .mv+.mv,.a-chatgpt .mv+.mv{animation-delay:.1s}[for=a-chatgpt] .mv+.mv+.mv,.a-chatgpt .mv+.mv+.mv{animation-delay:.2s}
@keyframes ink{0%{stroke-dasharray:1;stroke-dashoffset:1}100%{stroke-dasharray:1;stroke-dashoffset:0}}
@keyframes hop{40%{transform:translateY(-2.4px)}}
@keyframes blink{30%,70%{transform:none}20%,60%{transform:scaleY(.12)}}
@keyframes rise{45%{transform:translateY(-3px)}}
@keyframes flap{35%{transform:rotate(-16deg)}70%{transform:rotate(5deg)}}
@keyframes clip{40%{transform:rotate(-18deg)}75%{transform:rotate(6deg)}}
}
""".strip(), """
.pdf{display:grid;grid-template-columns:15.5rem minmax(0,1fr);gap:1rem 2rem;align-items:center;margin:0 0 58px;padding:1.75rem 1.875rem;border:1px solid rgba(226,181,138,.34);border-radius:1.125rem;background:linear-gradient(140deg,rgba(226,181,138,.15),rgba(20,16,12,.72) 58%)}
.pdf img{display:block;width:100%;height:auto}
.pdf h2,.part{font-size:1.6rem;font-weight:640;line-height:1.2;margin-bottom:10px;text-wrap:balance}
.pdf p,.part+p{color:var(--ink-60);text-wrap:pretty}
.pdf .btns{display:flex;flex-wrap:wrap;gap:10px;margin:18px 0 14px}
.pdf .btn:not(.solid){color:var(--ink)}
.pdf .small{font-size:.94rem;line-height:1.5}
.part{scroll-margin-top:96px}
.part+p{margin-bottom:26px}
@media(max-width:640px){.pdf{grid-template-columns:minmax(0,1fr);padding:1.5rem 1.25rem;margin-bottom:46px}.pdf img{width:min(100%,15rem);margin:-.25rem auto 0}.pdf .btn{flex:1 1 auto;text-align:center}}
.which{font-weight:600;margin-bottom:12px}
.entry .filters{margin:0 0 6px}
.app .box{margin:12px 0 6px}
.app>.box{margin-bottom:18px}
.ln{display:block;padding-left:1.5em;text-indent:-1.5em}
.app .box pre{padding:16px 24px;font-size:1rem;font-variant-ligatures:none}
.app .btn{color:#170F09;text-decoration:none}
.app .small{font-size:.94rem;color:var(--ink-60)}
.body h2.sub{font-size:1.28rem}
.get{list-style:none;margin:10px 0 22px;border-top:1px solid var(--line)}
.body .get{margin:10px 0 22px}
.body .get li{display:flex;align-items:center;justify-content:space-between;gap:10px 20px;margin:0;padding:14px 0;border-bottom:1px solid var(--line)}
.body .get li>a:first-child{color:var(--ink);font-weight:600;text-decoration:none;line-height:1.35}
.body .get li>a:first-child:hover{color:var(--bronze-2)}
.get .btn{flex:none;padding:7px 18px}
.body code{font-family:'JetBrains Mono',monospace;font-variant-ligatures:none;font-size:.88em;color:var(--gold);overflow-wrap:anywhere}
""".strip()])


def _box(text: str, label: str) -> str:
    return (f'<div class="box prompt"><div class="box-top"><span>{label}</span><button class="copy" type="button" hidden>Copy</button></div>'
            f"<pre>{text}</pre></div>")


def _lines(commands: list[str]) -> str:
    """Several commands for one box. Each starts at the edge and what wraps is indented, so you see where one ends."""
    return "".join(f'<span class="ln">{c}{chr(10) if c != commands[-1] else ""}</span>' for c in commands)


def _link(url: str) -> str:
    return f'<a href="{url}" target="_blank" rel="noopener">{url.removeprefix("https://")}</a>. It opens in a new tab, so these steps stay here.'


def _pdf(playbooks: list[Entry], data: bytes) -> str:
    """The first part of the page: all playbooks in one PDF."""
    if not playbooks:
        return ""
    count = f"{len(playbooks)} playbooks" if len(playbooks) > 1 else "1 playbook"
    book, (wide, high) = signup.BOOK
    return f"""  <section class="pdf" aria-labelledby="pdf">
    <img src="/img/{book}" width="{wide}" height="{high}" alt="">
    <div>
      <h2 id="pdf">Every playbook in one PDF</h2>
      <p>{count} on {booklet.pages(data)} pages. Read it on your phone, or print it and tick things off.</p>
      <p class="btns"><a class="btn solid" href="/{FOLDER}/{booklet.NAME}">Open the PDF</a><a class="btn" href="/{FOLDER}/{booklet.NAME}" download>Download it</a></p>
      <p class="small">To save paper, print two pages per sheet. They're made for that.</p>
    </div>
  </section>
"""


def page(entries: list[Entry], playbooks: list[Entry], files: dict[str, bytes], year: int) -> str:
    """/skills/files/: the PDF, and how to add the skills, one part for each AI app."""
    names = [e.slug for e in entries]
    job = next((t for slug, t in TRY.items() if slug in names), pb._esc(f"{entries[-1].meta['title']}."))
    ask, use = f"&ldquo;{job}&rdquo;", f"&ldquo;Use DalesAI to {job[0].lower()}{job[1:]}&rdquo;"   # with the name, an app opens the skill for sure
    which = "&ldquo;Which DalesAI skills do you have?&rdquo;"
    count = f"{len(entries)} skills" if len(entries) > 1 else "1 skill"
    address = _box(LINK, "Copy this address")
    weekly = (f' They\'re also in the weekly email. Not on the list? <a href="{signup.BOX}">Leave your email address</a>.' if signup.on() else "")
    plugin_size, day = len(files[f"{PACK}.plugin"]), max(updated(entries), *(d for e in playbooks for d in (e.date("last_checked"),) if d), dt.date.min)
    both = f"{len(playbooks)} playbook{'s' * (len(playbooks) != 1)} and {count}" if playbooks else count
    rows = "\n".join(f'  <li><a href="/skills/{e.slug}/">{pb._esc(e.meta["title"])}</a>'
                     f'<a class="btn solid" href="/{FOLDER}/{e.slug}.md" download aria-label="Download {pb._esc(e.meta["title"])}">Download</a></li>' for e in entries)
    top = {app.key: lambda what, app=app: f'<h2 class="top"><span>{app.name}: {what}</span>{_icon(app)}</h2>' for app in APPS}
    parts = {
        "claude": f"""{top["claude"]("add the link")}
<p>The best way. It's one address, and new skills show up by themselves. That can take a few hours.</p>
<ol>
<li>Open {_link(CLAUDE_LINKS)}</li>
<li>Press <strong>Add</strong>, then <strong>Add custom connector</strong>.</li>
<li>Paste this address and press <strong>Continue</strong>. If it asks for a name, type DalesAI skills.
{address}</li>
<li>Leave the settings as they are and press <strong>Add</strong>. There's no sign-in. If you see <strong>Connect</strong>, press that too.</li>
<li>Start a new chat and ask: {which}</li>
</ol>
<p class="small">Claude's free plan has room for one link like this. On a Team or Enterprise plan, an owner of the account adds it for everyone.</p>
<h2>Or: add the file</h2>
<p>All {count} in one file. It stays as it is today, so come back here when you want the new ones.</p>
<ol>
<li><a class="btn solid" href="/{FOLDER}/{PACK}.plugin" download>Download the file</a> <span class="small">({PACK}.plugin, {max(1, round(plugin_size / 1024))} KB)</span></li>
<li>Open {_link(CLAUDE_PLUGINS)}</li>
<li>Press <strong>Add</strong> (or <strong>New</strong>), then <strong>Upload plugin</strong>.</li>
<li>Choose the file and press <strong>Upload</strong>.</li>
<li>Start a new chat and ask: {ask}</li>
</ol>""",
        "chatgpt": f"""{top["chatgpt"]("add the link")}
<p>It's one address that always has the newest skills.</p>
<ol>
<li>In the ChatGPT app on your computer, press <strong>Plugins</strong> on the side. No app? Open {_link(CHATGPT_PLUGINS)}</li>
<li>At the top right, press <strong>Add</strong> (or the plus), then <strong>Add custom MCP server</strong>.</li>
<li>As the <strong>Name</strong>, type DalesAI skills. The description can stay empty.</li>
<li>Paste this as the <strong>Server URL</strong>.
{address}</li>
<li>Under <strong>Authentication</strong>, choose <strong>No authentication</strong>. There's no sign-in.</li>
<li>Read the warning, tick <strong>I understand and want to continue</strong> and press <strong>Create as a plugin</strong>.</li>
<li>In the window that opens, press <strong>Connect DalesAI skills</strong>. It then says it's connected.</li>
<li>Start a new chat and ask: {which}</li>
</ol>
<p class="small">Don't see <strong>Add custom MCP server</strong>? Update the app first. Older versions don't have it, and neither does every ChatGPT account. The text files under &ldquo;Another app&rdquo; work in ChatGPT too. And if yours can add a plugin from a ZIP file, <a href="/{FOLDER}/{PACK}.zip" download>this one has all {count}</a>.</p>""",
        "grok": f"""{top["grok"]("add the link")}
<p>It's one address that always has the newest skills. You add it once for all your Bots.</p>
<ol>
<li>In the Grok Bot app on your computer, look at the bottom left, next to your name. Press the small icon with the squares and the plus. That's <strong>Connect apps</strong>.</li>
<li>At the bottom, press <strong>Add a custom connector</strong>.</li>
<li>As the <strong>Name</strong>, type DalesAI. Leave the <strong>Type</strong> on <strong>Remote HTTPS</strong>.</li>
<li>Paste this as the <strong>Server URL</strong>. There's no sign-in, so leave the rest as it is.
{address}</li>
<li>Press <strong>Add plugin</strong>. DalesAI is now in the list, with the word <strong>Connected</strong>.</li>
<li>Ask your Bot: {which}</li>
</ol>
<h2>Or: let your Bot do it</h2>
<p>This works on your phone too. Send your Bot this message.</p>
{_box(f"Add the MCP server {LINK} and call it DalesAI. It has no sign-in.", "Copy this message")}
<h2>Or: Grok without a Bot</h2>
<ol>
<li>Open {_link(GROK_LINKS)}</li>
<li>Press <strong>New Connector</strong>, then <strong>Custom</strong>.</li>
<li>Paste this address. If it asks for a name, type DalesAI. There's no sign-in.
{address}</li>
<li>Start a new chat and ask: {which}</li>
</ol>
<p class="small">On a company account, someone who runs it may have to allow the link first.</p>""",
        "antigravity": f"""{top["antigravity"]("add the link")}
<p>It's one address that always has the newest skills. Antigravity can add it for you.</p>
<ol>
<li>Open Antigravity. In the Gemini app on a Mac, press <strong>Antigravity</strong> at the top.</li>
<li>Start a new conversation and send this message.
{_box(ANTIGRAVITY_ASK, "Copy this message")}</li>
<li>It asks if it may read one file and then change it. That's its list of links. Both times, choose <strong>Yes, allow this time</strong> and press <strong>Submit</strong>.</li>
<li>When it's done, close the whole app and open it again. On a Mac, press Command and Q to close it. Only then does it know the link.</li>
<li>Start a new conversation and ask: {which} It asks if it may use the link. Say yes and press <strong>Submit</strong>.</li>
</ol>
<h2>Or: add it yourself</h2>
<ol>
<li>Press <strong>Plugins</strong> on the side, then <strong>Installed</strong> at the top right. In some versions it's called <strong>Customizations</strong>.</li>
<li>Press <strong>MCP Servers</strong> so that it opens. Then press the plus button and <strong>+ Custom</strong>.</li>
<li>Paste this as the <strong>Server URL</strong> and press <strong>Continue</strong>.
{address}</li>
<li>As the <strong>Name</strong>, type dalesai. There's no sign-in, so leave the rest as it is and press <strong>Add</strong>.</li>
<li>Start a new conversation and ask: {which} It asks if it may use the link. Say yes.</li>
</ol>
<p class="small">Don't see <strong>+ Custom</strong>? Some versions don't have it, such as the one in the Gemini app. Use the message above. Don't see <strong>MCP Servers</strong>? Open <strong>Settings</strong>, then <strong>General</strong>, and set <strong>Interface Layout</strong> to <strong>Software Engineering</strong>.</p>
<h2>Or: one line in the Terminal</h2>
<p>If you use the <code>agy</code> command, this does the same. If Antigravity is open, close it and open it again after that.</p>
{_box(f"agy mcp add dalesai {LINK}", "Copy this line")}
<p class="small">Prefer files? <a href="/{FOLDER}/{PACK}.zip" download>Download all {count}</a> and unzip them. In the Terminal, type <code>agy plugin install</code> and a space, drag the folder into the window and press Enter.</p>""",
        "hermes": f"""{top["hermes"]("add the skills")}
<p>They're saved on your own computer. If your AI model runs there too, they even work without the internet.</p>
<ol>
<li>Open the window where you start Hermes, usually the Terminal. Paste these lines and press Enter.
{_box(_lines([f"hermes skills install {SITE_URL}/{FOLDER}/{e.slug}.md --yes" for e in entries]), "Copy these lines")}</li>
<li>Hermes checks each file before it adds it. That can take up to a minute per skill. Wait until the last one says <strong>Installed</strong>.</li>
<li>Start a new chat and ask: {ask}</li>
</ol>
<p class="small">Only want one of them? Then only use its line. Later, <code>hermes skills update</code> brings the ones you have up to date. For new skills, come back here.</p>
<h2>Or: add the link</h2>
<p>It always has the newest skills, but it needs the internet.</p>
<ol>
<li>Paste this line into the same window and press Enter.
{_box(f"hermes mcp add dalesai --url {LINK}", "Copy this line")}</li>
<li>It asks about authentication. There's no sign-in, so type n and press Enter. Then press Enter once more to switch on both tools.</li>
<li>Start a new chat and ask: {which}</li>
</ol>""",
        "other": f"""{top["other"]("use the text files")}
<p>This works in every AI app that lets you attach a file to a chat.</p>
<ol>
<li>Download the skill you want.
<ul class="get">
{rows}
</ul></li>
<li>Attach it to a new chat.</li>
<li>Write &ldquo;Use this file to help me&rdquo; and add your own details.</li>
</ol>
<p class="small">Can't attach files? Open the skill's page and copy its prompt instead.</p>
<h2>Or: add the link</h2>
<p>Some apps let you add a link. They call it a connector or an MCP server. This address always has the newest skills, and there's no sign-in.</p>
{address}""",
    }
    radios = "\n".join(f'  <input class="fr" type="radio" name="app" id="a-{app.key}"{" checked" if app is APPS[0] else ""}>' for app in APPS)
    labels = "\n".join(f'    <label for="a-{app.key}">{_icon(app)}{app.name}</label>' for app in APPS)
    steps = "\n\n".join(f'  <div class="body app a-{app.key}">\n{parts[app.key]}\n  </div>' for app in APPS)
    main = f"""<article class="wrap"><div class="entry">
  {pb.crumbs_html([], "Free pack")}
  <h1>Here's your <em class="metal">free pack.</em></h1>
  <p class="lead">Every playbook in one PDF, and my AI skills for the AI app you use. Save this page: it always has the newest version of both.</p>
{_pdf(playbooks, files.get(booklet.NAME, b""))}
  <h2 class="part" id="skills">My AI skills, in your AI app</h2>
  <p>Add them once. It's easiest on a computer. After that you just ask: {use}</p>
  <p class="which" id="which">Which AI app do you use?</p>
{radios}
  <div class="filters apps" role="group" aria-labelledby="which">
{labels}
  </div>

{steps}

  <div class="body">
<h2>Good to know</h2>
<ul>
<li><strong>Say &ldquo;DalesAI&rdquo; when you ask.</strong> Then your app knows it should open a skill. Without the name, it may answer by itself.</li>
<li><strong>What you type stays between you and your AI app.</strong> The files are plain text. The link only gets the name of the skill your app opens, and I don't save it.</li>
<li><strong>Your app may warn you about the link.</strong> It does that for every link you add yourself. This one only hands out the skills. It can't see your files or change anything.</li>
<li><strong>AI makes mistakes.</strong> Read the result before you send it to anyone. Each skill says what to watch out for.</li>
<li><strong>New skills come out every week.</strong>{weekly}</li>
<li><strong>Stuck?</strong> Write to <a href="mailto:hello@dalesai.com?subject=Free%20pack">hello@dalesai.com</a> and tell me which app you use.</li>
</ul>
  </div>
</div>
<p class="more"><a href="{pb.GUIDES_URL}">&larr; All free guides</a><span>{both}, updated {pb.nice_date(day)}</span></p>
</article>"""
    known = ", ".join(app.name for app in APPS[:-1])
    return pb._page(title="Your free pack \u00b7 DalesAI", description=f"Every DalesAI playbook in one PDF, and the AI skills for {known} or another AI app.",
                    url=f"{SITE_URL}/{FOLDER}/", og_type="website", jsonld=[], main=main, current="pack", year=year,
                    extra_css=se.CSS + "\n" + CSS, script=se.COPY_JS, noindex=True)


def build_files(site: Path, out: Path, today: dt.date | None = None) -> list[Path]:
    """Write the files and their page into the finished build. Returns their paths, relative to out."""
    written, files = [], make(site)
    if files:
        files["index.html"] = page(load(site), pb.load_entries(site), files, (today or dt.date.today()).year).encode("utf-8")
    for name, data in files.items():
        rel = Path(FOLDER) / name
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_bytes(data)
        written.append(rel)
    problems = file_problems(site, out)
    if problems:
        raise PlaybookError("the free pack can't be built: " + "; ".join(problems))
    return written


# --------------------------------------------------------------------------
# Checking
# --------------------------------------------------------------------------

FRONT_RE = re.compile(r"\A---\nname: ([a-z0-9-]+)\ndescription: (\".*\")\n---\n\n# ")


def file_problems(site: Path, built: Path) -> list[str]:
    """Open the finished files the way an AI app would, and compare them with the pages of the skills and playbooks."""
    probs: list[str] = []
    entries, playbooks = load(site), pb.load_entries(site)
    if not entries:
        return probs
    folder = built / FOLDER
    names = ["index.html", f"{PACK}.plugin", f"{PACK}.zip", "skills.json"] + [f"{e.slug}.md" for e in entries] + [booklet.NAME] * bool(playbooks)
    missing = [n for n in names if not (folder / n).is_file()]
    if missing:
        return ["missing " + ", ".join(missing)]

    texts = {}
    for e in entries:
        text = texts[e.slug] = (folder / f"{e.slug}.md").read_text(encoding="utf-8")
        m = FRONT_RE.match(text)
        if not m or m.group(1) != e.slug:
            probs.append(f"{e.slug}.md doesn't start with its name and description")
            continue
        if len(e.slug) > NAME_MAX or not pb.SLUG_RE.match(e.slug):
            probs.append(f"{e.slug}: a skill's name can have {NAME_MAX} lowercase letters, numbers and single dashes")
        desc = json.loads(m.group(2))
        if not 60 <= len(desc) <= DESC_MAX:
            probs.append(f"{e.slug}: description is {len(desc)} characters (needs 60 to {DESC_MAX})")
        if len(text.encode("utf-8")) > SKILL_BYTES_MAX:
            probs.append(f"{e.slug}.md is too big")
        if text.count("```") % 2:
            probs.append(f"{e.slug}.md has a ``` block that is never closed")
        left = re.search(r"\[\^\d+\]|\]\(/", text)
        if left:
            probs.append(f"{e.slug}.md still has {left.group(0)}")
        prompt = "\n".join(e.section("The prompt")).strip()
        if prompt not in text:
            probs.append(f"{e.slug}.md doesn't have the prompt from its page")

    for name, manifest in ((f"{PACK}.plugin", ".claude-plugin/plugin.json"), (f"{PACK}.zip", "plugin.json")):
        try:
            with zipfile.ZipFile(folder / name) as z:
                inside = {n: z.read(n).decode("utf-8") for n in z.namelist()}
        except (zipfile.BadZipFile, UnicodeDecodeError) as exc:
            probs.append(f"{name} can't be opened: {exc}")
            continue
        want = {manifest, "README.md"} | {f"skills/{slug}/SKILL.md" for slug in texts}
        if set(inside) != want:
            probs.append(f"{name} holds the wrong files: {', '.join(sorted(set(inside) ^ want))}")
            continue
        if json.loads(inside[manifest]).get("name") != PACK:
            probs.append(f"{name}: the name in {manifest} must stay {PACK}")
        probs += [f"{name}: {slug} differs from {slug}.md" for slug, text in texts.items() if inside[f"skills/{slug}/SKILL.md"] != text]

    listed = json.loads((folder / "skills.json").read_text(encoding="utf-8"))["skills"]
    if [s["name"] for s in listed] != [e.slug for e in entries]:
        probs.append("skills.json doesn't list every skill once, newest first")
    for s in listed:
        data = s["text"].encode("utf-8")
        if s["text"] != texts.get(s["name"]) or s["size"] != len(data) or s["digest"] != "sha256:" + hashlib.sha256(data).hexdigest():
            probs.append(f"skills.json: {s['name']} doesn't match its file")
    return probs + (booklet.problems((folder / booklet.NAME).read_bytes(), playbooks) if playbooks else [])
