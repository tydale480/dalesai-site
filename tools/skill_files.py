#!/usr/bin/env python3
"""The skills as ready-made files, for people who don't want to copy and paste.

Every skill in skills/entries/ is turned into an Agent Skill, the format Claude
and other AI apps read: one text file with a name, a description that tells the
AI when to use it, and the instructions. On every build this writes:

  /skills/files/                        the page people get after signing up
  /skills/files/dalesai-skills.plugin   all skills in one file, for Claude
  /skills/files/dalesai-skills.zip      the same, laid out for ChatGPT
  /skills/files/<slug>.md               one skill, for any AI app
  /skills/files/skills.json             what functions/mcp.js hands out (the link)

A new skill shows up in all of them by itself. The page and the files are left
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
from pathlib import Path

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

{ABOUT} Once they are added to your AI app, ask for one of these jobs in your own words and the AI uses the right skill by itself.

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
    return out


# --------------------------------------------------------------------------
# The page
# --------------------------------------------------------------------------

CLAUDE_LINKS, CLAUDE_PLUGINS = "https://claude.ai/customize/connectors", "https://claude.ai/customize/plugins"
CHATGPT_PLUGINS = "https://chatgpt.com/plugins"
TRY = {  # what someone could type to try a skill
    "reply-to-a-bad-review": "Help me reply to a bad review.",
    "messy-notes-to-to-do-list": "Turn my messy notes into a to-do list.",
}

CSS = """
#a-claude:checked~.filters label[for=a-claude],#a-chatgpt:checked~.filters label[for=a-chatgpt],#a-other:checked~.filters label[for=a-other]{color:#170F09;background:var(--bronze-2);border-color:var(--bronze-2)}
#a-claude:focus-visible~.filters label[for=a-claude],#a-chatgpt:focus-visible~.filters label[for=a-chatgpt],#a-other:focus-visible~.filters label[for=a-other]{outline:2px solid var(--bronze);outline-offset:3px}
#a-claude:checked~.app:not(.a-claude),#a-chatgpt:checked~.app:not(.a-chatgpt),#a-other:checked~.app:not(.a-other){display:none}
.which{font-weight:600;margin-bottom:12px}
.entry .filters{margin:0 0 6px}
.filters label{font-size:1.02rem;padding:10px 24px}
.app .box{margin:12px 0 6px}
.app .box pre{padding:16px 24px;font-size:1rem}
.app .btn{color:#170F09;text-decoration:none}
.app .small{font-size:.94rem;color:var(--ink-60)}
.body h2.sub{font-size:1.28rem}
.get{list-style:none;margin:0 0 22px;border-top:1px solid var(--line)}
.body .get{margin-left:0}
.body .get li{display:flex;align-items:center;justify-content:space-between;gap:10px 20px;margin:0;padding:14px 0;border-bottom:1px solid var(--line)}
.body .get li>a:first-child{color:var(--ink);font-weight:600;text-decoration:none;line-height:1.35}
.body .get li>a:first-child:hover{color:var(--bronze-2)}
.get .btn{flex:none;padding:7px 18px}
""".strip()


def _box(text: str, label: str) -> str:
    return (f'<div class="box prompt"><div class="box-top"><span>{label}</span><button class="copy" type="button" hidden>Copy</button></div>'
            f"<pre>{text}</pre></div>")


def _link(url: str) -> str:
    return f'<a href="{url}" target="_blank" rel="noopener">{url.removeprefix("https://")}</a>. It opens in a new tab, so these steps stay here.'


def page(entries: list[Entry], plugin_size: int, year: int) -> str:
    """/skills/files/: how to add the skills, one part for each kind of AI app."""
    names = [e.slug for e in entries]
    ask = next((t for slug, t in TRY.items() if slug in names), f"{entries[-1].meta['title']}.")
    count = f"{len(entries)} skills" if len(entries) > 1 else "1 skill"
    address = _box(LINK, "Copy this address")
    rows = "\n".join(f'  <li><a href="/skills/{e.slug}/">{pb._esc(e.meta["title"])}</a>'
                     f'<a class="btn solid" href="/{FOLDER}/{e.slug}.md" download aria-label="Download {pb._esc(e.meta["title"])}">Download</a></li>' for e in entries)
    weekly = (' They\'re also in the weekly email. Not on the list? <a href="/skills/#signup">Leave your email address</a>.' if signup.on() else "")
    main = f"""<article class="wrap"><div class="entry">
  {pb.crumbs_html([("/skills/", "Skills")], "Ready-made files")}
  <h1>My AI skills, <em class="metal">ready to use.</em></h1>
  <p class="lead">Add them to your AI app once. After that you just ask in your own words, and it follows the right skill. This is easiest on a computer.</p>
  <p class="which" id="which">Which AI app do you use?</p>
  <input class="fr" type="radio" name="app" id="a-claude" checked>
  <input class="fr" type="radio" name="app" id="a-chatgpt">
  <input class="fr" type="radio" name="app" id="a-other">
  <div class="filters" role="group" aria-labelledby="which">
    <label for="a-claude">Claude</label><label for="a-chatgpt">ChatGPT</label><label for="a-other">Another app</label>
  </div>

  <div class="body app a-claude">
<h2>Claude: add the link</h2>
<p>The best way. It's one address, and new skills show up by themselves. That can take a few hours.</p>
<ol>
<li>Open {_link(CLAUDE_LINKS)}</li>
<li>Press <strong>Add</strong>, then <strong>Add custom connector</strong>.</li>
<li>Paste this address and press <strong>Continue</strong>. If it asks for a name, type DalesAI skills.
{address}</li>
<li>Leave the settings as they are and press <strong>Add</strong>. There's no sign-in. If you see <strong>Connect</strong>, press that too.</li>
<li>Start a new chat and ask: &ldquo;Which DalesAI skills do you have?&rdquo;</li>
</ol>
<p class="small">Claude's free plan has room for one link like this. On a Team or Enterprise plan, an owner of the account adds it for everyone.</p>
<h2>Or: add the file</h2>
<p>All {count} in one file. It stays as it is today, so come back here when you want the new ones.</p>
<ol>
<li><a class="btn solid" href="/{FOLDER}/{PACK}.plugin" download>Download the file</a> <span class="small">({PACK}.plugin, {max(1, round(plugin_size / 1024))} KB)</span></li>
<li>Open {_link(CLAUDE_PLUGINS)}</li>
<li>Press <strong>Add</strong> (or <strong>New</strong>), then <strong>Upload plugin</strong>.</li>
<li>Choose the file and press <strong>Upload</strong>.</li>
<li>Start a new chat and ask: &ldquo;{ask}&rdquo;</li>
</ol>
  </div>

  <div class="body app a-chatgpt">
<h2>ChatGPT: add the link</h2>
<p>It's one address that always has the newest skills.</p>
<ol>
<li>Open {_link(CHATGPT_PLUGINS)}</li>
<li>Press the plus button, then <strong>Add custom MCP server</strong>.</li>
<li>As the name, type DalesAI skills. As the description, type Small AI jobs with ready-made instructions.</li>
<li>Paste this as the server address. There's no sign-in, so choose no authentication.
{address}</li>
<li>Read the warning and press <strong>I understand and want to continue</strong>, then <strong>Create as a plugin</strong>.</li>
<li>Start a new chat, type @ and pick DalesAI skills. Then ask: &ldquo;{ask}&rdquo;</li>
</ol>
<p class="small">Don't see <strong>Add custom MCP server</strong>? Not every ChatGPT account has it. The text files under &ldquo;Another app&rdquo; work in ChatGPT too. And if yours can add a plugin from a ZIP file, <a href="/{FOLDER}/{PACK}.zip" download>this one has all {count}</a>.</p>
  </div>

  <div class="body app a-other">
<h2>Any other AI app: use the text files</h2>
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
  </div>

  <div class="body">
<h2>Good to know</h2>
<ul>
<li><strong>What you type stays between you and your AI app.</strong> The files are plain text. The link only gets the name of the skill your app opens, and I don't save it.</li>
<li><strong>Your app may warn you about the link.</strong> It does that for every link you add yourself. This one only hands out the skills. It can't see your files or change anything.</li>
<li><strong>AI makes mistakes.</strong> Read the result before you send it to anyone. Each skill says what to watch out for.</li>
<li><strong>New skills come out every week.</strong>{weekly}</li>
<li><strong>Stuck?</strong> Write to <a href="mailto:hello@dalesai.com?subject=Skill%20files">hello@dalesai.com</a> and tell me which app you use.</li>
</ul>
  </div>
</div>
<p class="more"><a href="/skills/">&larr; All skills</a><span>{count}, updated {pb.nice_date(updated(entries))}</span></p>
</article>"""
    return pb._page(title="My AI skills as ready-made files \u00b7 DalesAI", description="How to add DalesAI's skills to Claude, ChatGPT or another AI app.",
                    url=f"{SITE_URL}/{FOLDER}/", og_type="website", jsonld=[], main=main, current="skills", year=year,
                    extra_css=se.CSS + "\n" + CSS, script=se.COPY_JS, noindex=True)


def build_files(site: Path, out: Path, today: dt.date | None = None) -> list[Path]:
    """Write the files and their page into the finished build. Returns their paths, relative to out."""
    written, files = [], make(site)
    if files:
        files["index.html"] = page(load(site), len(files[f"{PACK}.plugin"]), (today or dt.date.today()).year).encode("utf-8")
    for name, data in files.items():
        rel = Path(FOLDER) / name
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_bytes(data)
        written.append(rel)
    problems = file_problems(site, out)
    if problems:
        raise PlaybookError("the skill files can't be built: " + "; ".join(problems))
    return written


# --------------------------------------------------------------------------
# Checking
# --------------------------------------------------------------------------

FRONT_RE = re.compile(r"\A---\nname: ([a-z0-9-]+)\ndescription: (\".*\")\n---\n\n# ")


def file_problems(site: Path, built: Path) -> list[str]:
    """Open the finished files the way an AI app would, and compare them with the skill pages."""
    probs: list[str] = []
    entries = load(site)
    if not entries:
        return probs
    folder = built / FOLDER
    names = ["index.html", f"{PACK}.plugin", f"{PACK}.zip", "skills.json"] + [f"{e.slug}.md" for e in entries]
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
    return probs
