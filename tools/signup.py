#!/usr/bin/env python3
"""The sign-up box: leave an email address, get the free pack and one email a week.

The pack is every playbook in one PDF (tools/booklet.py) and every skill as a
ready-made file (tools/skill_files.py). All of it is also free to read on the site.

Kit (kit.com) keeps the list and sends the emails. The box is a plain form that
goes straight to Kit, so an address never passes through this site, and it also
works without JavaScript. With JavaScript the visitor stays on the page.

What happens next: Kit sends one email with a button. Pressing it confirms the
address and opens /skills/files/ (tools/skill_files.py). That is set in Kit, in
the form's Settings > Confirmation Email > "After confirming redirect to".

KIT_FORM_ID is the number of the form in Kit. While it is empty, no page shows
the box, so nothing half-finished can go live.

The box is on the lists of playbooks, skills and AI news and under every piece
(tools/playbooks.py and tools/series.py), and on /guides. Its words and its picture
depend on where it is: TEXT. The pictures are made in Blender and show the same three
things as the 3D cabinet. A link at the top of every piece leads to the box: hint().

On the home page two buttons open the box in a panel on top of the page, because that
page is one moving 3D trip: a text field inside it would ride away. The page's own
script opens the panel and lets the trip wait. Without JavaScript the buttons are links
to the box on the playbooks page.

The home page and /guides aren't written by the tools, so fill_pages() puts the pieces
between comments there, like <!-- signup:css --> and <!-- /signup:css -->: parts().

Used by tools/build.py and tools/check_site.py. Standard library only.
"""
from __future__ import annotations

import re
from pathlib import Path
from typing import NamedTuple

import playbooks as pb
from playbooks import PlaybookError

KIT_FORM_ID = "10380258"
KIT = "https://app.kit.com"
PRIVACY = "/privacy"

BOX = "/playbooks/#pack"         # where links from other pages go

ANY_MARK_RE = re.compile(r"<!--\s*/?signup:[^>]*-->")
BOX_RE = re.compile(r'<form\b[^>]*\bid="signup"[^>]*>')
OPENER_RE = re.compile(r'<a\b[^>]*\bclass="(?:[^"]* )?su-open"[^>]*>')

WEEKLY = "Free. You'll also get one email a week with the AI news, new playbooks and new skills. Unsubscribe any time."
ALSO = "Free. The email also tells you about new playbooks and new skills. Unsubscribe any time."   # where the words above it already name the email


class Text(NamedTuple):
    heading: str
    what: str
    button: str
    picture: str                 # in img/, with the thing the page is about in front
    size: tuple[int, int]
    fine: str = WEEKLY
    then: str = "Press the button in it and your free pack opens."
    hint: str = ""               # the link at the top of a piece


BOOK, SKILL, NEWS = ("pack-book.webp", (720, 492)), ("pack-skill.webp", (720, 439)), ("pack-news.webp", (720, 457))
PDF = "Read it on your phone, or print it and tick things off. You also get my AI skills as ready-made files for Claude, ChatGPT or another AI app."
TEXT = {
    "playbooks": Text("Get every playbook in one PDF", PDF, "Email me the PDF", *BOOK),
    "playbook": Text("Get this and every other playbook in one PDF", PDF, "Email me the PDF", *BOOK, hint="Get it as a PDF"),
    "skills": Text("Get these skills as ready-made files", "Add them to Claude, ChatGPT or another AI app once. After that you just ask, with no copying and pasting. "
                   "You also get every playbook in one PDF.", "Email me the files", *SKILL),
    "skill": Text("Get this skill as a ready-made file", "You get all the others too. Add them to Claude, ChatGPT or another AI app once, and after that you just ask. "
                  "Every playbook in one PDF comes with them.", "Email me the files", *SKILL, hint="Get it as a file"),
    "news": Text("Get the AI news by email", "One email a week, in plain English. You also get my free pack: every playbook in one PDF, and my AI skills as ready-made files.",
                 "Send me the news", *NEWS, ALSO,
                 "Press the button in it and you're on the list. Your free pack opens too.", "Get it by email"),
    "home": Text("Get them all by email", "Small jobs AI can do for you, like replying to a bad review or sorting messy notes, as ready-made files. Plus every playbook in one PDF.",
                 "Email me the pack", *BOOK),
}
LISTS = ("playbooks", "skills", "news")   # on these pages the box is as wide as the page


def on() -> bool:
    return bool(KIT_FORM_ID)


def action() -> str:
    return f"{KIT}/forms/{KIT_FORM_ID}/subscriptions"


def box(where: str, wide: bool = False, panel: bool = False) -> str:
    """The box with the words of one place in TEXT. wide: on a page with a list. panel: in the panel on the
    home page. Nothing while there is no form in Kit."""
    if not on():
        return ""
    w = TEXT[where]
    tag, name = ("div", "") if panel else ("section", ' aria-labelledby="su-h"')   # the panel around it has the name
    look = "home" if panel else "wide" if wide else "slim"
    return f"""<{tag} class="su su-{look}" id="pack"{name}>
  <img class="su-pic" src="/img/{w.picture}" width="{w.size[0]}" height="{w.size[1]}" alt="" loading="lazy" decoding="async">
  <div class="su-say">
    <h2 id="su-h">{w.heading}</h2>
    <p>{w.what}</p>
  </div>
  <form class="su-form" id="signup" action="{action()}" method="post">
    <label for="su-email">Email address</label>
    <div class="su-row"><input id="su-email" name="email_address" type="email" autocomplete="email" maxlength="254" placeholder="you@example.com" required><button type="submit">{w.button}</button></div>
    <p class="su-msg" role="alert" hidden></p>
    <p class="su-fine">{w.fine} <a href="{PRIVACY}">Privacy</a></p>
  </form>
  <div class="su-done" tabindex="-1" hidden>
    <p class="su-big">Now check your email</p>
    <p>There's a message on its way to <b class="su-to"></b>. {w.then}</p>
    <p class="su-fine">Signed up before? Look for that first email and press its button again.</p>
    <p class="su-fine">Nothing there after a few minutes? Look in your spam folder, <span class="su-keep"><button class="su-back" type="button">use another address</button>,</span> or write to <a href="mailto:hello@dalesai.com?subject=Free%20pack">hello@dalesai.com</a>.</p>
  </div>
</{tag}>"""


def hint(where: str) -> str:
    """The link at the top of a piece that leads to the box below it."""
    return f'<a href="#pack">{TEXT[where].hint}</a>' if on() else ""


ENVELOPE = '<svg viewBox="0 0 16 12" aria-hidden="true"><rect x=".75" y=".75" width="14.5" height="10.5" rx="2"/><path d="m1.600 2.200 6.400 4.700 6.400-4.700"/></svg>'


def parts(page: str) -> dict[str, str]:
    """What goes between the pairs of comments on a page that the tools don't write."""
    if page == "guides.html":
        return {"css": f"<style>\n{CSS}\n</style>",
                "box": f'<section class="section gsec"><div class="wrap">\n{box("home", wide=True)}\n</div></section>\n{JS}'}
    link = f'href="{BOX}" aria-haspopup="dialog"'
    return {
        "css": f"<style>\n{CSS}\n{HOME_CSS}\n</style>",
        "row": f'<a class="su-open" {link}>{ENVELOPE}Get them all by email</a>',
        "button": f'<a class="btn su-open" {link}>{ENVELOPE}<span class="lng">Get them all by email</span><span class="sht">All by email</span></a>',
        "panel": f"""<dialog class="su-panel" id="suPanel" aria-labelledby="su-h" data-lenis-prevent><div class="su-card">
<button class="su-x" type="button" aria-label="Close"><svg viewBox="0 0 14 14" aria-hidden="true"><path d="M1 1l12 12M13 1 1 13"/></svg></button>
{box("home", panel=True)}
</div></dialog>
{JS}""",
    }


CSS = """
.meta a{color:var(--bronze-2);font-weight:600;text-decoration-color:rgba(226,181,138,.45);text-underline-offset:3px;margin-left:auto}.meta a:hover{text-decoration-color:currentColor}
.su{display:grid;grid-template-columns:14.75rem minmax(0,1fr) minmax(0,1.42fr);gap:1rem 2rem;align-items:center;margin:0 0 2.375rem;padding:1.75rem 1.875rem;border:1px solid rgba(226,181,138,.34);border-radius:1.125rem;background:linear-gradient(140deg,rgba(226,181,138,.15),rgba(20,16,12,.72) 58%)}
.su-pic{display:block;width:100%;height:auto;margin:-.375rem 0}
.su-slim{grid-template-columns:12.5rem minmax(0,1fr);margin:3.5rem 0 0}.su-slim .su-form,.su-slim .su-done{grid-column:1/-1}
.su-slim+.cta{margin-top:1.625rem}
.su h2{font-size:1.5rem;font-weight:640;line-height:1.2;margin:0 0 .5rem;text-wrap:balance}
.su p{color:var(--ink-60);line-height:1.55;text-wrap:pretty}
.su label{display:block;margin-bottom:.4375rem;font-size:.94rem;font-weight:500;line-height:1.5}
.su-row{display:flex;gap:.625rem}
.su input{flex:1 1 auto;min-width:0;font:inherit;font-size:max(16px,1rem);line-height:1.5;color:var(--ink);background:rgba(10,9,8,.7);border:1px solid rgba(242,236,228,.44);border-radius:6.1875rem;padding:.6875rem 1.25rem}
.su input::placeholder{color:rgba(242,236,228,.56)}
.su-row button{flex:none;cursor:pointer;font:inherit;font-size:1rem;font-weight:600;line-height:1.5;color:#170F09;background:var(--bronze-2);border:1px solid var(--bronze-2);border-radius:6.1875rem;padding:.6875rem 1.375rem}
.su-row button:hover{filter:brightness(1.08)}
.su-row button:disabled{cursor:default;filter:none;opacity:.72}
.su .su-fine{margin-top:.6875rem;font-size:.9rem;line-height:1.5}
.su-fine a,.su-back{color:var(--bronze-2);text-decoration:underline;text-decoration-color:rgba(226,181,138,.45);text-underline-offset:3px}
.su-keep{white-space:nowrap}.su-back{cursor:pointer;font:inherit;white-space:normal;background:none;border:0;padding:0}
.su .su-msg{margin-top:.6875rem;color:#F5B7A0;font-size:.96rem}
.su-done{outline:none}
.su .su-big{font-family:'Bricolage Grotesque',sans-serif;font-size:1.3rem;font-weight:640;letter-spacing:-.02em;line-height:1.2;color:var(--ink);margin-bottom:.5rem}
.su b{color:var(--ink);font-weight:600;overflow-wrap:anywhere}
.su [hidden]{display:none}
@media(max-width:1180px){.su{grid-template-columns:12.5rem minmax(0,1fr)}.su-form,.su-done{grid-column:1/-1}}
@media(max-width:560px){.su{padding:1.5rem 1.25rem;grid-template-columns:minmax(0,1fr)}.su-pic{width:min(100%,15rem);margin:-.25rem auto .25rem}
.su-wide{grid-template-columns:minmax(0,1fr) 37%;column-gap:1rem}.su-wide .su-say{display:contents}.su-wide h2{order:1;margin:0}.su-wide .su-pic{order:2;width:100%;margin:0}.su-wide .su-say p{order:3;grid-column:1/-1}.su-wide .su-form,.su-wide .su-done{order:4}   /* above a list: smaller, so that the list isn't far away */
.su-row{flex-wrap:wrap}.su-row button{flex:1 1 100%}.su input{flex-basis:100%}}
""".strip()

# Only on the home page: the two buttons that open the box, and the panel it opens in. "nb" is set by the page's script on
# a block of words that would get smaller type because of the button: there the button goes.
HOME_CSS = """
.su-open{gap:.5rem}.su-open svg{flex:none;width:1.0625rem;height:.8125rem;fill:none;stroke:currentColor;stroke-width:1.5;stroke-linecap:round;stroke-linejoin:round}
.read .su-open{color:var(--bronze-2);border-color:rgba(226,181,138,.62)}.su-open .sht,.trip .nb .su-open{display:none}
@media(max-width:820px){.read{row-gap:.625rem}.trip .nb .read{row-gap:.375rem}.btn.su-open .lng{display:none}.btn.su-open .sht{display:inline}}
@media(max-width:385px){.btn.su-open svg{display:none}.go:has(.su-open) .btn{padding-left:.875rem;padding-right:.875rem}}   /* both buttons on one line */
html.asks{overflow:hidden}
.su-panel{position:fixed;inset:0;width:100%;height:100%;max-width:none;max-height:none;padding:clamp(.75rem,14vh,9rem) 1rem 1rem;border:0;background:none;color:inherit;overflow:auto;overscroll-behavior:contain}
.su-panel::backdrop{background:rgba(9,8,7,.74)}
.su-card{position:relative;width:100%;max-width:33rem;margin:0 auto}.su-panel[open] .su-card{animation:su-in .3s cubic-bezier(.22,.7,.16,1)}@keyframes su-in{from{opacity:0;transform:translateY(1rem)}}
.su-home{grid-template-columns:minmax(0,1fr);gap:1.125rem;margin:0;padding:2rem 2.125rem;border-color:rgba(226,181,138,.42);background:linear-gradient(140deg,#33271C,#15110D 62%);box-shadow:0 1.5rem 5rem rgba(0,0,0,.6)}
.su-home .su-pic{width:min(100%,17.5rem);margin:-.5rem auto -.125rem}
.su-home h2{outline:none}
.su-x{position:absolute;right:.625rem;top:.625rem;z-index:1;display:flex;align-items:center;justify-content:center;width:2.75rem;height:2.75rem;border:0;border-radius:50%;background:none;color:var(--ink-60);cursor:pointer;transition:color .2s,background .2s}.su-x:hover{color:var(--ink);background:rgba(242,236,228,.1)}.su-x svg{width:.9375rem;height:.9375rem;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round}
@media(max-width:560px){.su-panel{padding:clamp(.75rem,9vh,5rem) .75rem .75rem}.su-home{padding:1.625rem 1.25rem 1.5rem;grid-template-columns:minmax(0,1fr) 38%;gap:.875rem 1rem}
.su-home .su-say{display:contents}.su-home h2{order:1;align-self:end;margin:0}.su-home .su-pic{order:2;width:100%;margin:1.5rem 0 0}.su-home .su-say p{order:3;grid-column:1/-1}.su-home .su-form,.su-home .su-done{order:4}}   /* a small picture, so that the keyboard doesn't cover the field */
""".strip()

# Kit answers with {status: "success"}, or "quarantined" when it wants to make sure a person sent the form, or with
# errors. For anything we can't settle here, the form is sent the plain way and Kit's own page takes over.
JS = """<script>
(function(){
var f=document.getElementById('signup');if(!f||!window.fetch||!window.FormData)return;
var b=f.querySelector('button'),words=b.textContent,box=f.parentNode,done=box.querySelector('.su-done'),mail=f.elements.email_address;
function busy(on){b.disabled=on;b.textContent=on?'Sending...':words}
function tell(t){var p=f.querySelector('.su-msg');p.textContent=t;p.hidden=!t;busy(false)}
function plain(){f.submit()}
f.addEventListener('submit',function(e){
e.preventDefault();if(b.disabled)return;tell('');
if(navigator.onLine===false){tell("You're offline. Try again when you're back online.");return}
var gone=false,late=setTimeout(function(){gone=true;plain()},12000);busy(true);
fetch(f.action,{method:'POST',body:new FormData(f),headers:{Accept:'application/json'}}).then(function(r){return r.json()}).then(function(a){
if(gone)return;clearTimeout(late);
if(a.status==='success'){busy(false);done.querySelector('.su-to').textContent=mail.value.trim();f.hidden=true;done.hidden=false;done.focus({preventScroll:true})}
else if(a.errors&&(a.errors.fields||[]).indexOf('email_address')>-1){tell("That address doesn't look right. Check it and try again.");mail.focus()}
else plain();
}).catch(function(){if(gone)return;clearTimeout(late);plain()});
});
box.querySelector('.su-back').addEventListener('click',function(){done.hidden=true;f.hidden=false;mail.focus();mail.select()});
addEventListener('pageshow',function(){busy(false)});
})();
</script>"""


def fill_pages(out: Path) -> None:
    """Put the pieces between the comments on the finished home page and on /guides."""
    for name in ("index.html", "guides.html"):
        page = out / name
        if not on() or not page.is_file():
            continue
        text, pieces = page.read_text(encoding="utf-8"), parts(name)
        for key, piece in pieces.items():
            pair = re.compile(rf"(<!-- signup:{key} -->).*?(<!-- /signup:{key} -->)", re.S)
            text, n = pair.subn(lambda m: m[1] + piece + m[2], text)
            if n != 1:
                raise PlaybookError(f"{name}: <!-- signup:{key} --> and <!-- /signup:{key} --> must be there once, as a pair")
        if len(ANY_MARK_RE.findall(text)) != 2 * len(pieces):
            raise PlaybookError(f"{name}: there is a signup comment too many")
        page.write_text(text, encoding="utf-8")


# --------------------------------------------------------------------------
# Checking
# --------------------------------------------------------------------------

def box_problems(built: Path, guide_pages: list[str]) -> list[str]:
    """The box is on every page it should be on, once, with its picture, and _headers lets it reach Kit.
    guide_pages: the pages of all playbooks, skills and news pieces."""
    pages = {p.relative_to(built).as_posix(): p.read_text(encoding="utf-8") for p in sorted(built.rglob("*.html"))}
    found = {name: len(BOX_RE.findall(text)) for name, text in pages.items() if BOX_RE.search(text)}
    if not on():
        return [f"there is no form number for Kit yet, but {name} shows the box" for name in found]
    probs = []
    if not re.fullmatch(r"\d{4,12}", KIT_FORM_ID):
        probs.append("KIT_FORM_ID must be the form's number in Kit, only digits")
    want = ["index.html", "guides.html", *(f"{name}/index.html" for name in LISTS), *guide_pages]
    probs += [f"{name} has no sign-up box" for name in want if not found.get(name)]
    probs += [f"{name} has {n} sign-up boxes" for name, n in found.items() if n > 1]
    probs += [f"{name} shows the box and shouldn't" for name in found if name not in want]
    probs += [f"img/{name} is missing, and the box needs it" for name in sorted({w.picture for w in TEXT.values()}) if not (built / "img" / name).is_file()]
    home = pages.get("index.html", "")
    if len(OPENER_RE.findall(home)) != 2 or home.count('<dialog class="su-panel" id="suPanel"') != 1:
        probs.append("index.html must have two buttons that open the box, and one panel with the box in it")
    if "getElementById('suPanel')" not in home and "$('suPanel')" not in home:
        probs.append("index.html: the page's script doesn't open the panel")
    for name in found:
        if f'action="{action()}"' not in pages[name]:
            probs.append(f"{name}: the box doesn't go to {action()}")
        if "'signup'" not in pages[name].replace('"signup"', ""):
            probs.append(f"{name}: the script for the box is missing")
    for need in (PRIVACY.lstrip("/") + ".html", "skills/files/index.html"):
        if need not in pages:
            probs.append(f"{need} is missing, and the box needs it")
    csp = pb._csp((built / "_headers").read_text(encoding="utf-8") if (built / "_headers").exists() else "")
    probs += [f"_headers ({d}) doesn't allow {KIT}" for d in ("form-action", "connect-src") if KIT not in csp.get(d, [])]
    return probs
