#!/usr/bin/env python3
"""All playbooks in one PDF, to print or to keep on a phone.

It is the gift for people who sign up (tools/signup.py), next to the skill files,
and it's on the same page: /skills/files/. Every build makes it anew from
playbooks/entries/, so a new playbook gets in by itself. Same words as on the
website, plus three things paper is good for: boxes to tick under "What you
need", the address of every source, and lines for notes.

The pages are half a letter page (5.5 by 8.5 inches): big enough to read on a
phone without zooming, and two fit next to each other on a sheet.

Used by tools/skill_files.py. tools/pdf.py writes the file. Standard library only.
"""
from __future__ import annotations

import datetime as dt
import html
import re
from html.parser import HTMLParser
from pathlib import Path
from typing import NamedTuple

import playbooks as pb
from pdf import Font, Page, Pdf, read
from playbooks import Entry, SITE_URL

NAME = "dalesai-playbooks.pdf"
TITLE = "Real jobs AI can do, explained plainly"

W, H = 396, 612                                   # half a letter page
LEFT, WIDE, TOP, BOTTOM = 40, W - 80, 50, H - 58  # where the text goes
INK, SOFT, BRONZE, RULE = "#1F1813", "#5E5249", "#8A5730", "#D8C6B4"
METAL = [(0, "#C98F5E"), (.3, "#F4D3A6"), (.55, "#D9A172"), (.8, "#F0C898"), (1, "#C48A58")]   # as on the books in the 3D cabinet

FONTS = Path(__file__).resolve().parent / "fonts"


class Style(NamedTuple):
    bold: bool = False
    italic: bool = False
    link: str = ""
    note: bool = False                            # the small raised number of a source


Run = tuple[str, Style]


# --------------------------------------------------------------------------
# From a page's HTML to pieces of text
# --------------------------------------------------------------------------

class _Blocks(HTMLParser):
    """Reads what tools/playbooks.py makes of a section: paragraphs, lists and small headings."""

    def __init__(self, slug: str) -> None:
        super().__init__(convert_charrefs=True)
        self.slug, self.out, self.runs = slug, [], None
        self.style, self.kind, self.n = [Style()], "", 0

    def handle_starttag(self, tag: str, attrs) -> None:
        a, now = dict(attrs), self.style[-1]
        if tag in ("ul", "ol"):
            self.kind, self.n = tag, 0
        elif tag in ("p", "h3", "li"):
            self.n += tag == "li"
            self.runs = []
            self.out.append((tag if tag != "li" else self.kind, self.n, self.runs))
        elif tag == "strong":
            self.style.append(now._replace(bold=True))
        elif tag == "em":
            self.style.append(now._replace(italic=True))
        elif tag == "sup":
            self.style.append(now._replace(note=True))
        elif tag == "a":
            to = a.get("href", "")
            to = f"#{self.slug}-{to[1:]}" if to.startswith("#source-") else SITE_URL + to if to.startswith("/") else to
            self.style.append(now._replace(link=to))

    def handle_endtag(self, tag: str) -> None:
        if tag in ("strong", "em", "sup", "a"):
            self.style.pop()
        elif tag in ("p", "h3", "li"):
            self.runs = None

    def handle_data(self, data: str) -> None:
        if self.runs is not None:
            self.runs.append((data, self.style[-1]))


def curly(runs: list[Run]) -> list[Run]:
    """Straight quotes become the ones a book uses. One letter for one letter, so the pieces keep their length."""
    text = "".join(t for t, _ in runs)
    new = re.sub(r"(^|[\s(\[/])\"", "\\1\u201c", text).replace('"', "\u201d")
    new = re.sub(r"(^|[\s(\[/\u201c])'(?!\d\ds)", "\\1\u2018", new).replace("'", "\u2019")
    out, at = [], 0
    for t, s in runs:
        out.append((new[at:at + len(t)], s))
        at += len(t)
    return out


def short(url: str) -> str:
    """A web address the way it's printed."""
    return re.sub(r"^https?://(www\.)?", "", url).rstrip("/")


def newest(e: Entry) -> list[Run]:
    """The last line of a playbook."""
    return curly([(f"Sources checked {pb.nice_date(e.date('last_checked'))}. You'll find the newest version of this playbook at ", Style()),
                  (short(pb.entry_url(e)), Style(link=pb.entry_url(e)))])


def blocks(lines: list[str], e: Entry) -> list[tuple[str, int, list[Run]]]:
    p = _Blocks(e.slug)
    p.feed(pb.render_blocks(lines, len(e.sources())))
    return [(kind, n, curly(runs)) for kind, n, runs in p.out]


# --------------------------------------------------------------------------
# Lines and pages
# --------------------------------------------------------------------------

class Look(NamedTuple):
    size: float = 10.2
    lead: float = 15.2
    color: str = INK
    title: bool = False                           # the heading font
    track: float = 0
    balance: bool = False                         # lines of about the same length


class Booklet:
    def __init__(self, entries: list[Entry], numbers: dict[str, int]) -> None:
        self.entries, self.numbers, self.found = entries, numbers, {}
        self.checked = max(e.date("last_checked") for e in entries)
        self.head = Font(FONTS / "BricolageGrotesque-Bold.ttf")
        self.text = {(b, i): Font(FONTS / f"InstrumentSans-{n}.ttf") for (b, i), n in
                     {(False, False): "Regular", (True, False): "Bold", (False, True): "Italic", (True, True): "BoldItalic"}.items()}
        self.pdf = Pdf(W, H, f"DalesAI playbooks: {TITLE}", "Ty Dale, DalesAI", "Playbooks for small businesses and creators, from dalesai.com", self.checked)
        self.cover()
        self.inside()
        for e in entries:
            self.playbook(e)
        self.more()

    # Lines ---------------------------------------------------------------

    def font(self, s: Style, look: Look) -> Font:
        return self.head if look.title else self.text[s.bold, s.italic]

    def wide(self, t: str, s: Style, look: Look) -> float:
        return self.font(s, look).width(t, look.size * (.66 if s.note else 1), look.track)

    def wrap(self, runs: list[Run], width: float, look: Look) -> list[list[Run]]:
        """Break a paragraph into lines."""
        words: list[list[Run]] = [[]]
        for t, s in runs:
            for i, part in enumerate(re.split(r"\s+", t)):
                if i:
                    words.append([])
                if part:
                    words[-1].append((part, s))
        words = [w for w in words if w]
        if look.balance and len(words) > 2:
            most, low, high = len(self._fill(words, width, look)), width * .4, width
            while high - low > 1:
                mid = (low + high) / 2
                low, high = (low, mid) if len(self._fill(words, mid, look)) <= most else (mid, high)
            width = high
        return self._fill(words, width, look)

    def _fill(self, words: list[list[Run]], width: float, look: Look) -> list[list[Run]]:
        lines, line, used = [], [], 0.0
        for w in words:
            size = sum(self.wide(t, s, look) for t, s in w)
            if size > width:                       # a web address
                w, size = self._chop(w, width - used if line else width, width, look, lines, line)
                line, used = [], 0.0
            gap = self.wide(" ", line[-1][1]._replace(note=False), look) if line else 0
            if line and used + gap + size > width + .01:
                lines.append(line)
                line, used, gap = [], 0.0, 0
            if line:
                same = line[-1][1] == w[0][1]      # the space belongs to a link only inside that link
                line.append((" ", w[0][1] if same else Style()))
            line = line + w
            used += gap + size
        return lines + [line] if line else lines

    def _chop(self, w: list[Run], room: float, width: float, look: Look, lines: list, line: list[Run]) -> tuple[list[Run], float]:
        """A word wider than a line goes on in the next one after a sign such as / or -, and anywhere when there is none."""
        parts: list[list[Run]] = [[]]
        for c, s in ((c, s) for t, s in w for c in t):
            parts[-1].append((c, s))
            if c in "/-_?&=":
                parts.append([])
        now, used = (line + [(" ", Style())] if line else []), 0.0
        if line:
            room -= self.wide(" ", Style(), look)
        for part in parts:
            whole = sum(self.wide(c, s, look) for c, s in part)
            for piece in [part] if whole <= width else [[letter] for letter in part]:
                size = sum(self.wide(c, s, look) for c, s in piece)
                if used + size > room and now:
                    lines.append(self._join(now))
                    now, used, room = [], 0.0, width
                now, used = now + piece, used + size
        return self._join(now), used

    @staticmethod
    def _join(pieces: list[Run]) -> list[Run]:
        out: list[Run] = []
        for t, s in pieces:
            if out and out[-1][1] == s:
                out[-1] = (out[-1][0] + t, s)
            else:
                out.append((t, s))
        return out

    def draw(self, line: list[Run], x: float, y: float, look: Look) -> None:
        """One line, its baseline at y."""
        for t, s in self._join(line):
            f, size = self.font(s, look), look.size * (.66 if s.note else 1)
            color = BRONZE if s.link else look.color
            end = self.page.text(x, y - (look.size * .34 if s.note else 0), t, f, size, color, look.track)
            if s.link:
                if not s.note:
                    self.page.line(x, y + 1.9, end, y + 1.9, "#C9A584", .5)
                pad = 3 if s.note else 0
                self.page.link(x - pad, y - look.size - pad, end - x + 2 * pad, look.size * 1.35 + 2 * pad, s.link)
            x = end

    # Pages ---------------------------------------------------------------

    def base(self, look: Look) -> float:
        """Where the letters of the next line stand."""
        f = self.head if look.title else self.text[False, False]
        return self.y + (look.lead + (f.ascent + f.descent) * look.size / f.upm) / 2

    def new(self) -> None:
        self.page, self.y = self.pdf.page(), float(TOP)
        p, y, small = self.page, H - 30, Look(7.8, 10, SOFT)
        p.decor()
        p.line(LEFT, H - 43, LEFT + WIDE, H - 43, RULE, .5)
        self.draw([("DalesAI playbooks", Style())], LEFT, y, small)
        n = str(len(self.pdf.pages))
        self.draw([(n, Style(bold=True))], LEFT + WIDE - self.wide(n, Style(bold=True), small), y, small)
        p.end()

    def para(self, runs: list[Run], look: Look = Look(), kind: str = "P", x: float = LEFT, width: float | None = None, after: float = 0, keep: float = 0) -> None:
        """A paragraph that goes on to the next page when it has to, never with a single line on either side."""
        lines, i = self.wrap(runs, width or LEFT + WIDE - x, look), 0
        if keep and self.y + len(lines) * look.lead + keep > BOTTOM:
            self.new()
        while i < len(lines):
            fit, left = int((BOTTOM - self.y + .01) // look.lead), len(lines) - i
            n = left if fit >= left else min(fit, left - 2)
            if n < min(2, left):
                self.new()
                continue
            self.page.tag(kind + ("+" if i else ""))
            for k in range(n):
                self.draw(lines[i + k], x, self.base(look), look)
                self.y += look.lead
            self.page.end()
            i += n
        self.y += after

    def heading(self, n: int, words: str) -> None:
        self.y += 12 if self.y > TOP else 0
        look = Look(13.6, 18, title=True, track=-.012)
        if self.y + look.lead + 2.6 * Look().lead > BOTTOM:
            self.new()
        num, base = Look(8.6, 18, BRONZE), self.base(look)
        self.page.tag("H2")
        self.draw([(f"{n:02d}", Style())], LEFT, base, num)
        self.draw([(words, Style())], LEFT + 18, base, look)
        self.page.end()
        self.y += look.lead + 4

    def body(self, lines: list[str], e: Entry, tick: bool) -> None:
        last = ""
        for kind, n, runs in blocks(lines, e):
            self.y += 5 if kind == "p" and last in ("ul", "ol") else 0
            last = kind
            if kind == "p":
                self.para(runs, after=7)
            elif kind == "h3":
                self.y += 3
                self.para([(t, s._replace(bold=True)) for t, s in runs], Look(10.6, 15.2), "H3", after=3, keep=32)
            else:
                self._item(runs, "box" if tick else f"{n}." if kind == "ol" else "dot", 13 if kind == "ul" and not tick else 17)
        self.y += 2

    def _item(self, runs: list[Run], mark: str, indent: float, look: Look = Look()) -> None:
        """A list item with a box to tick, a dot or its number. Only the number is read out by a screen reader."""
        lines = self.wrap(runs, WIDE - indent, look)
        fit = int((BOTTOM - self.y + .01) // look.lead)
        if (len(lines) if fit >= len(lines) else min(fit, len(lines) - 2)) < min(2, len(lines)):
            self.new()
        p, y, number = self.page, self.base(look), mark not in ("box", "dot")
        p.tag("LI") if number else p.decor()
        if number:
            self.draw([(mark, Style(bold=True))], LEFT, y, look._replace(color=BRONZE))
        elif mark == "box":
            p.rect(LEFT + .5, y - 7.6, 8, 8, stroke=BRONZE, line=.8)
        else:
            p.dot(LEFT + 3, y - 3.4, 1.7, "#B5835A")
        p.end()
        self.para(runs, look, "LI+" if number else "LI", LEFT + indent, after=4)

    # The parts -----------------------------------------------------------

    def cover(self) -> None:
        p = self.page = self.pdf.page()
        metal = self.pdf.shade((0, 0), (W, H), METAL)
        glow = self.pdf.shade((W * .3, H * .3), (W * .3, H * .3), [(0, "#35241A"), (.55, "#1D1410"), (1, "#120D0A")], (0, 470))
        p.decor()
        p.fill(glow)
        p.shaded_frame(15, 15, W - 30, H - 30, 1.7, metal)
        p.shaded_frame(20.5, 20.5, W - 41, H - 41, .6, metal)
        p.clip(21, 21, W - 42, H - 42)
        for r, line in ((34, 5), (51, 1), (68, 1), (70.5, 3.4), (97, 1), (117, 1), (119.5, 4.4), (149, 1)):
            p.shaded_ring(W - 47, H - 54, r, line, metal)
        p.unclip()
        p.rect(37, 66, W - 74, 1, fill="#D9A172")
        p.end()
        i, b = self.text[True, False], self.head
        p.tag("P")
        p.shaded_text(37, 55, "PLAYBOOKS", i, 10.4, metal, .24)
        p.end()
        p.tag("Title")
        look = Look(44, 45, title=True, track=-.025)
        for k, line in enumerate(self.wrap([(TITLE + ".", Style())], W - 82, look)):
            p.shaded_text(36, 116 + 45 * k, "".join(t for t, _ in line), b, 44, metal, -.025)
        p.end()
        p.tag("P")
        for k, line in enumerate(self.wrap([("For small businesses and creators: what the AI does, what you need, and the honest limits.", Style())], 220, Look(13, 19))):
            p.text(37, 318 + 19 * k, "".join(t for t, _ in curly(line)), self.text[False, False], 13, "#E9DCCB")
        p.end()
        p.tag("P")
        p.shaded_text(37, H - 38, "DalesAI", b, 15, metal, -.02)
        p.end()
        p.link(30, H - 58, 80, 30, SITE_URL)
        self.pdf.place("cover", p, 0)

    def inside(self) -> None:
        self.new()
        self.pdf.place("inside", self.page, 0)
        self.pdf.bookmark("What's inside", "inside")
        self.para([("What\u2019s inside", Style())], Look(25, 28, title=True, track=-.022), "H1", after=6)
        count = f"{len(self.entries)} playbook" + ("s" if len(self.entries) != 1 else "")
        self.para(curly([(f"{count}, updated {pb.nice_date(self.checked)}. Each one covers a job AI can do: the problem, what the AI does, what you need, and the honest limits. "
                          "Tick off what you have, and use the empty lines for your own notes.", Style())]), Look(10.2, 15.2, SOFT), after=8)
        short = len(self.entries) > 12                    # later, when there are many: titles only
        for key, label in pb.AUDIENCES.items():
            group = [e for e in self.entries if e.meta["audience"] == key]
            if not group:
                continue
            self.y += 8
            self.para([({"business": "For businesses", "creator": "For creators"}.get(key, label), Style())], Look(12.4, 18, BRONZE, title=True), "H2", after=2, keep=50)
            for e in group:
                self.row(e, short)

    def row(self, e: Entry, short: bool) -> None:
        """One line of the contents: number, title, page."""
        name, page = Look(10.6, 15, title=False), str(self.numbers.get(e.slug, 0) or "")
        lines = len(self.wrap(curly([(e.meta["title"], Style(bold=True))]), WIDE - 62, name))
        small = Look(8.8, 12.6, SOFT)
        text = [] if short else curly([(e.meta["summary"], Style())])
        high = 7 + lines * name.lead + (len(self.wrap(text, WIDE - 62, small)) * small.lead + 2 if text else 0) + 6
        if self.y + high > BOTTOM:
            self.new()
        top = self.y
        self.page.decor()
        self.page.line(LEFT, top, LEFT + WIDE, top, RULE, .5)
        self.page.end()
        self.y += 7
        base = self.base(name)
        self.page.tag("P")
        self.draw([(f"No. {e.number()}", Style())], LEFT, base, Look(8.8, 15, SOFT))
        self.page.end()
        self.para(curly([(e.meta["title"], Style(bold=True))]), name, x=LEFT + 36, width=WIDE - 62)
        if text:
            self.y += 2
            self.para(text, small, x=LEFT + 36, width=WIDE - 62)
        self.page.tag("P")
        num = Look(10.6, 15, BRONZE)
        self.draw([(page, Style(bold=True))], LEFT + WIDE - self.wide(page, Style(bold=True), num), base, num)
        self.page.end()
        self.page.link(LEFT, top, WIDE, self.y + 6 - top, f"#{e.slug}")
        self.y += 6

    def playbook(self, e: Entry) -> None:
        self.new()
        self.found[e.slug] = len(self.pdf.pages)
        self.pdf.place(e.slug, self.page, 0)
        self.pdf.bookmark(e.meta["title"], e.slug)
        small, p = Look(9, 13, BRONZE), self.page
        who, no = {"business": "For businesses", "creator": "For creators"}.get(e.meta["audience"], ""), f"No. {e.number()}"
        p.tag("P")
        self.draw([(who, Style(bold=True))], LEFT, self.y, small)
        self.draw([(no, Style())], LEFT + WIDE - self.wide(no, Style(), small), self.y, small)
        p.end()
        p.decor()
        p.clip(LEFT, self.y + 8, WIDE, 1.6)
        p.fill(self.pdf.shade((LEFT, 0), (LEFT + WIDE, 0), METAL))
        p.unclip()
        p.end()
        self.y += 22
        self.para(curly([(e.meta["title"], Style())]), Look(24, 26.5, title=True, track=-.022, balance=True), "H1", after=8)
        self.para(curly([(e.meta["summary"], Style())]), Look(11.4, 16.8, SOFT), after=4)
        n = 0
        for name, lines in e.sections:
            n += 1
            self.heading(n, name)
            if name == "Sources":
                self.sources(e)
            else:
                self.body(lines, e, tick=name == "What you need")
        self.notes()

    def sources(self, e: Entry) -> None:
        look, small, last = Look(8.8, 12.4), Look(7.8, 11, BRONZE), Look(8.8, 12.6, SOFT)
        checked = newest(e)
        for n, (title, url) in enumerate(e.sources(), 1):
            shown = short(url)
            high = (len(self.wrap(curly([(title, Style())]), WIDE - 15, look)) * look.lead + len(self.wrap([(shown, Style(link=url))], WIDE - 15, small)) * small.lead)
            if n == len(e.sources()):                  # the line below stays with the last source
                high += 9 + len(self.wrap(checked, WIDE, last)) * last.lead
            if self.y + high > BOTTOM:
                self.new()
            self.pdf.place(f"{e.slug}-source-{n}", self.page, max(0, self.y - 40))
            base = self.base(look)
            self.page.tag("LI")
            self.draw([(f"{n}.", Style(bold=True))], LEFT, base, look._replace(color=BRONZE))
            self.page.end()
            self.para(curly([(title, Style())]), look, "LI+", LEFT + 15)
            self.para([(shown, Style(link=url))], small, "LI+", LEFT + 15, after=5)
        self.y += 4
        self.para(checked, last)

    def notes(self) -> None:
        """What is left of the last page: lines to write on."""
        y = self.y + 24
        if BOTTOM - y < 78:
            return
        p = self.page
        p.decor()
        self.draw([("Your notes", Style(bold=True))], LEFT, y, Look(9, 13, BRONZE))
        y += 25
        while y <= BOTTOM - 2:
            p.line(LEFT, y, LEFT + WIDE, y, "#BFA68F", .7, "0 3.2")
            y += 23
        p.end()

    def more(self) -> None:
        self.new()
        self.pdf.place("more", self.page, 0)
        self.pdf.bookmark("More from DalesAI", "more")
        self.para([("More from DalesAI", Style())], Look(25, 28, title=True, track=-.022), "H1", after=8)
        b = Style(bold=True)

        def link(words: str, to: str) -> Run:
            return (words, Style(link=SITE_URL + to if to.startswith("/") else to))

        for runs in (
            [("Got this from someone else?", b), (" Get the newest version by email, along with one email a week with the AI news, new playbooks and new skills. It's free: ", Style()), link("dalesai.com/playbooks", "/playbooks/")],
            [("Skills.", b), (" Small AI jobs with a prompt to copy, or as ready-made files for your AI app: ", Style()), link("dalesai.com/skills", "/skills/")],
            [("AI news.", b), (" What changed, in plain English and with sources: ", Style()), link("dalesai.com/news", "/news/")],
            [("Want one of these set up for you?", b), (" Tell me what you want to automate or build, and I'll reply with an honest read on whether it's worth doing: ", Style()), link("hello@dalesai.com", "mailto:hello@dalesai.com?subject=Playbooks%20PDF")],
        ):
            self.para(curly(runs), Look(10.8, 16.4), after=11)
        self.y += 6
        self.para(curly([("AI apps change quickly. Before you spend money, check the source or the newest version of a playbook. "
                          f"\u00a9 {self.checked.year} DalesAI, Arizona.", Style())]), Look(8.8, 12.6, SOFT))


def order(entries: list[Entry]) -> list[Entry]:
    """Businesses first, then creators, each in the order they were written: the same as in the contents."""
    who = list(pb.AUDIENCES)
    return sorted(entries, key=lambda e: (who.index(e.meta["audience"]), e.number()))


def make(entries: list[Entry]) -> bytes:
    """The PDF. Laid out twice: the first time tells on which page each playbook starts."""
    entries = order(entries)
    first = Booklet(entries, {})
    return Booklet(entries, first.found).pdf.bytes()


def pages(data: bytes) -> int:
    """How many pages a finished PDF has."""
    return data.count(b"<</Type /Page /Parent ")


# --------------------------------------------------------------------------
# Checking
# --------------------------------------------------------------------------

def words(e: Entry) -> list[str]:
    """Everything a playbook says, piece by piece, in the order of the PDF."""
    out = [curly([(e.meta["title"], Style())]), curly([(e.meta["summary"], Style())])]
    for name, lines in e.sections:
        out.append([(name, Style())])
        if name == "Sources":
            out += [runs for title, url in e.sources() for runs in (curly([(title, Style())]), [(short(url), Style())])] + [newest(e)]
        else:
            out += [runs for _, _, runs in blocks(lines, e)]
    return ["".join(t for t, _ in runs) for runs in out]


def problems(data: bytes, entries: list[Entry]) -> list[str]:
    """Read the finished PDF and compare it with the playbooks: every word has to be there, in the right order, and nothing else."""
    probs, font = [], Font(FONTS / "InstrumentSans-Regular.ttf")
    try:
        text = "".join("".join(page.split()) for page in read(data))
    except (ValueError, KeyError, IndexError) as exc:
        return [f"{NAME} can't be read: {exc}"]
    at = 0
    for e in order(entries):
        said = words(e)
        odd = sorted({c for piece in said for c in piece if not c.isspace() and not font.has(c)})
        if odd:
            probs.append(f"{e.name}: the letters in {NAME} have no " + ", ".join(f"{c} (U+{ord(c):04X})" for c in odd) + ". Use a plain character or a word instead")
            continue
        start = "".join(said[0].split() + said[1].split())
        at = max(at, text.find(start + "01", at)) + len(start)          # the page itself, not its line in the contents
        for piece in said[2:]:
            m = re.compile(r"\d{0,3}\.?" + re.escape("".join(piece.split()))).match(text, at)   # only the number of a section, a step or a source in between
            if not m:
                probs.append(f"{NAME} doesn't have {e.name} the way it is on the site: \u201c{piece[:60]}\u201d is missing or in the wrong place")
                break
            at = m.end()
    return probs
