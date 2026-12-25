#!/usr/bin/env python3
"""The sign-up box: leave an email address, get the ready-made skill files.

Kit (kit.com) keeps the list and sends the emails. The box is a plain form that
goes straight to Kit, so an address never passes through this site, and it also
works without JavaScript. With JavaScript the visitor stays on the page.

What happens next: Kit sends one email with a button. Pressing it confirms the
address and opens /skills/files/ (tools/skill_files.py). That is set in Kit, in
the form's Settings > Confirmation Email > "After confirming redirect to".

KIT_FORM_ID is the number of the form in Kit. While it is empty, no page shows
the box, so nothing half-finished can go live.

The box is on the skills list and under every skill (tools/series.py). On the
home page two buttons open it in a panel on top of the page, because that page is
one moving 3D trip: a text field inside it would ride away. fill_home() puts four
pieces between comments like <!-- signup:row --> and <!-- /signup:row -->: css,
row (the button on the first screen), button (at the free guides) and panel. The
page's own script opens the panel and lets the trip wait. Without JavaScript the
buttons are links to the box on the skills page.

Used by tools/build.py and tools/check_site.py. Standard library only.
"""
from __future__ import annotations

import re
from pathlib import Path

import playbooks as pb
from playbooks import PlaybookError

KIT_FORM_ID = "10380258"
KIT = "https://app.kit.com"
PRIVACY = "/privacy"

SKILLS_BOX = "/skills/#signup"

ANY_MARK_RE = re.compile(r"<!--\s*/?signup:[^>]*-->")
BOX_RE = re.compile(r'<form\b[^>]*\bid="signup"[^>]*>')
OPENER_RE = re.compile(r'<a\b[^>]*\bclass="(?:[^"]* )?su-open"[^>]*>')

HEADING = {
    "list": "Get these skills as ready-made files",
    "skill": "Get this skill as a ready-made file",
    "home": "Get my AI skills as ready-made files",
}
WHAT = {
    "list": "Add them to Claude, ChatGPT or another AI app once. After that you just ask, with no copying and pasting.",
    "skill": "You get all the others too. Add them to Claude, ChatGPT or another AI app once, and after that you just ask.",
    "home": "Small AI jobs, already written. Add them to Claude, ChatGPT or another AI app once, and after that you just ask.",
}


def on() -> bool:
    return bool(KIT_FORM_ID)


def action() -> str:
    return f"{KIT}/forms/{KIT_FORM_ID}/subscriptions"


def box(where: str) -> str:
    """The box for one place: list, skill or home. Nothing while there is no form in Kit."""
    if not on():
        return ""
    tag, name = ("div", "") if where == "home" else ("section", ' aria-labelledby="su-h"')   # at home the panel around it has the name
    return f"""<{tag} class="su su-{where}"{name}>
  <div class="su-say">
    <h2 id="su-h">{HEADING[where]}</h2>
    <p>{WHAT[where]}</p>
  </div>
  <form class="su-form" id="signup" action="{action()}" method="post">
    <label for="su-email">Email address</label>
    <div class="su-row"><input id="su-email" name="email_address" type="email" autocomplete="email" maxlength="254" placeholder="you@example.com" required><button type="submit">Email me the files</button></div>
    <p class="su-msg" role="alert" hidden></p>
    <p class="su-fine">Free. You'll also get one email a week with the AI news and the new skills. Unsubscribe any time. <a href="{PRIVACY}">Privacy</a></p>
  </form>
  <div class="su-done" tabindex="-1" hidden>
    <p class="su-big">Now check your email</p>
    <p>There's a message on its way to <b class="su-to"></b>. Press the button in it and your files open.</p>
    <p class="su-fine">Signed up before? Look for that first email and press its button again.</p>
    <p class="su-fine">Nothing there after a few minutes? Look in your spam folder, <span class="su-keep"><button class="su-back" type="button">use another address</button>,</span> or write to <a href="mailto:hello@dalesai.com?subject=Skill%20files">hello@dalesai.com</a>.</p>
  </div>
</{tag}>"""


ENVELOPE = '<svg viewBox="0 0 16 12" aria-hidden="true"><rect x=".75" y=".75" width="14.5" height="10.5" rx="2"/><path d="m1.600 2.200 6.400 4.700 6.400-4.700"/></svg>'


def home_parts() -> dict[str, str]:
    """What goes between the four pairs of comments on the home page."""
    link = f'href="{SKILLS_BOX}" aria-haspopup="dialog"'
    return {
        "css": f"<style>\n{CSS}\n{HOME_CSS}\n</style>",
        "row": f'<a class="su-open" {link}>{ENVELOPE}Get the skills by email</a>',
        "button": f'<a class="btn su-open" {link}>{ENVELOPE}<span class="lng">Get the skills by email</span><span class="sht">Skills by email</span></a>',
        "panel": f"""<dialog class="su-panel" id="suPanel" aria-labelledby="su-h" data-lenis-prevent><div class="su-card">
<button class="su-x" type="button" aria-label="Close"><svg viewBox="0 0 14 14" aria-hidden="true"><path d="M1 1l12 12M13 1 1 13"/></svg></button>
{box("home")}
</div></dialog>
{JS}""",
    }


CSS = """
.su{display:grid;grid-template-columns:repeat(2,minmax(0,1fr));gap:.875rem 2.75rem;align-items:center;margin:0 0 2.375rem;padding:1.75rem 1.875rem;border:1px solid rgba(226,181,138,.34);border-radius:1.125rem;background:linear-gradient(140deg,rgba(226,181,138,.15),rgba(20,16,12,.72) 58%)}
.su-skill{grid-template-columns:minmax(0,1fr);margin:3.5rem 0 0}
.su-skill+.cta{margin-top:1.625rem}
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
@media(max-width:860px){.su{grid-template-columns:minmax(0,1fr)}}
@media(max-width:560px){.su{padding:1.5rem 1.25rem}.su-row{flex-wrap:wrap}.su-row button{flex:1 1 100%}.su input{flex-basis:100%}}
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
.su-home{grid-template-columns:minmax(0,1fr);gap:1.25rem;margin:0;padding:2rem 2.125rem;border-color:rgba(226,181,138,.42);background:linear-gradient(140deg,#33271C,#15110D 62%);box-shadow:0 1.5rem 5rem rgba(0,0,0,.6)}
.su-home h2{padding-right:2.5rem;outline:none}
.su-x{position:absolute;right:.625rem;top:.625rem;z-index:1;display:flex;align-items:center;justify-content:center;width:2.75rem;height:2.75rem;border:0;border-radius:50%;background:none;color:var(--ink-60);cursor:pointer;transition:color .2s,background .2s}.su-x:hover{color:var(--ink);background:rgba(242,236,228,.1)}.su-x svg{width:.9375rem;height:.9375rem;fill:none;stroke:currentColor;stroke-width:1.75;stroke-linecap:round}
@media(max-width:560px){.su-panel{padding:clamp(.75rem,9vh,5rem) .75rem .75rem}.su-home{padding:1.625rem 1.25rem 1.5rem}}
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


def fill_home(out: Path) -> None:
    """Put the two buttons and the panel between the comments on the finished home page."""
    page = out / "index.html"
    if not on() or not page.is_file():
        return
    text = page.read_text(encoding="utf-8")
    parts = home_parts()
    for name, piece in parts.items():
        pair = re.compile(rf"(<!-- signup:{name} -->).*?(<!-- /signup:{name} -->)", re.S)
        text, n = pair.subn(lambda m: m[1] + piece + m[2], text)
        if n != 1:
            raise PlaybookError(f"index.html: <!-- signup:{name} --> and <!-- /signup:{name} --> must be there once, as a pair")
    if len(ANY_MARK_RE.findall(text)) != 2 * len(parts):
        raise PlaybookError("index.html: there is a signup comment too many")
    page.write_text(text, encoding="utf-8")


# --------------------------------------------------------------------------
# Checking
# --------------------------------------------------------------------------

def box_problems(built: Path, skill_pages: list[str]) -> list[str]:
    """The box is on every page it should be on, once, and _headers lets it reach Kit."""
    pages = {p.relative_to(built).as_posix(): p.read_text(encoding="utf-8") for p in sorted(built.rglob("*.html"))}
    found = {name: len(BOX_RE.findall(text)) for name, text in pages.items() if BOX_RE.search(text)}
    if not on():
        return [f"there is no form number for Kit yet, but {name} shows the box" for name in found]
    probs = []
    if not re.fullmatch(r"\d{4,12}", KIT_FORM_ID):
        probs.append("KIT_FORM_ID must be the form's number in Kit, only digits")
    want = ["index.html", "skills/index.html", *skill_pages]
    probs += [f"{name} has no sign-up box" for name in want if not found.get(name)]
    probs += [f"{name} has {n} sign-up boxes" for name, n in found.items() if n > 1]
    probs += [f"{name} shows the box and shouldn't" for name in found if name not in want]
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
