#!/usr/bin/env python3
"""A small PDF writer: pages with text in real fonts, lines, shapes, links and bookmarks.

tools/booklet.py uses it to make the playbooks into one PDF on every build. It
only does what that needs. Fonts are TrueType files; only the letters a PDF uses
go into it. The same input always gives the same file, so a build can be compared
with another one. Headings, paragraphs and lists are marked as such, so screen
readers can move through the text.

Standard library only.
"""
from __future__ import annotations

import hashlib
import re
import struct
import zlib
from pathlib import Path


def _num(v: float) -> str:
    """A number the short way: 12.5, not 12.500000."""
    s = f"{v:.3f}".rstrip("0").rstrip(".")
    return "0" if s in ("-0", "") else s


def _str(text: str) -> bytes:
    """Text for titles and bookmarks."""
    return b"<" + (b"\xfe\xff" + text.encode("utf-16-be")).hex().encode() + b">"


def _ascii(text: str) -> bytes:
    """Text for web addresses."""
    return b"(" + text.encode("ascii", "replace").replace(b"\\", b"\\\\").replace(b"(", b"\\(").replace(b")", b"\\)") + b")"


def rgb(color: str) -> tuple[float, float, float]:
    return tuple(int(color[i:i + 2], 16) / 255 for i in (1, 3, 5))  # type: ignore[return-value]


# --------------------------------------------------------------------------
# Fonts
# --------------------------------------------------------------------------

class Font:
    """One TrueType font: how wide each letter is, which pairs sit closer, and the part of it a PDF needs."""

    def __init__(self, path: Path) -> None:
        data = path.read_bytes()
        self.tab: dict[str, bytes] = {}
        for i in range(struct.unpack(">H", data[4:6])[0]):
            tag, _, off, size = struct.unpack(">4sIII", data[12 + 16 * i:28 + 16 * i])
            self.tab[tag.decode("latin-1")] = data[off:off + size]
        head, hhea, os2 = self.tab["head"], self.tab["hhea"], self.tab["OS/2"]
        self.upm = struct.unpack(">H", head[18:20])[0]
        self.bbox = struct.unpack(">4h", head[36:44])
        self.ascent, self.descent = struct.unpack(">2h", hhea[4:8])
        self.cap = struct.unpack(">h", os2[88:90])[0]
        self.angle = struct.unpack(">i", self.tab["post"][4:8])[0] / 65536
        self.count = struct.unpack(">H", self.tab["maxp"][4:6])[0]
        n, hm = struct.unpack(">H", hhea[34:36])[0], self.tab["hmtx"]
        self.adv = [struct.unpack(">H", hm[4 * min(i, n - 1):4 * min(i, n - 1) + 2])[0] for i in range(self.count)]
        long = struct.unpack(">h", head[50:52])[0]
        loca = self.tab["loca"]
        self.loca = list(struct.unpack(f">{self.count + 1}I", loca[:4 * self.count + 4])) if long else \
            [2 * v for v in struct.unpack(f">{self.count + 1}H", loca[:2 * self.count + 2])]
        self.name = path.stem.replace(" ", "")
        self.map = self._letters()
        self.lookups = self._pairs()
        self._kern: dict[tuple[int, int], int] = {}
        self.used: dict[int, str] = {}

    def _letters(self) -> dict[int, int]:
        t, found = self.tab["cmap"], {}
        for i in range(struct.unpack(">H", t[2:4])[0]):
            platform, _, off = struct.unpack(">HHI", t[4 + 8 * i:12 + 8 * i])
            if platform not in (0, 3) or struct.unpack(">H", t[off:off + 2])[0] != 4:
                continue
            n = struct.unpack(">H", t[off + 6:off + 8])[0] // 2
            col = [struct.unpack(f">{n}H", t[off + 14 + k * 2 * n + (2 if k else 0):off + 14 + (k + 1) * 2 * n + (2 if k else 0)]) for k in range(4)]
            for s, (end, start, delta, jump) in enumerate(zip(*col)):
                for c in range(start, end + 1):
                    if c == 0xFFFF:
                        continue
                    if jump:
                        at = off + 16 + 6 * n + 2 * s + jump + 2 * (c - start)
                        g = struct.unpack(">H", t[at:at + 2])[0]
                        g = (g + delta) & 0xFFFF if g else 0
                    else:
                        g = (c + delta) & 0xFFFF
                    if g:
                        found.setdefault(c, g)
        return found

    # Pairs such as "To" or "AV" are set a little closer. That is in the font's GPOS table.
    def _u(self, o: int) -> int:
        return struct.unpack(">H", self.gpos[o:o + 2])[0]

    def _pairs(self) -> list[list[int]]:
        self.gpos = self.tab.get("GPOS", b"")
        if not self.gpos:
            return []
        u, feats, looks, picked = self._u, self._u(6), self._u(8), set()
        for i in range(u(feats)):
            at = feats + 2 + 6 * i
            if self.gpos[at:at + 4] == b"kern":
                f = feats + u(at + 4)
                picked |= {u(f + 4 + 2 * j) for j in range(u(f + 2))}
        out = []
        for i in sorted(picked):
            at = looks + u(looks + 2 + 2 * i)
            kind, subs = u(at), []
            for j in range(u(at + 4)):
                sub, k = at + u(at + 6 + 2 * j), kind
                if k == 9:
                    k, sub = u(sub + 2), sub + struct.unpack(">I", self.gpos[sub + 4:sub + 8])[0]
                if k == 2:
                    subs.append(sub)
            out.append(subs)
        return out

    def _covered(self, at: int, g: int) -> int | None:
        u, n = self._u, self._u(at + 2)
        if u(at) == 1:
            return next((i for i in range(n) if u(at + 4 + 2 * i) == g), None)
        for i in range(n):
            a, b, first = u(at + 4 + 6 * i), u(at + 6 + 6 * i), u(at + 8 + 6 * i)
            if a <= g <= b:
                return first + g - a
        return None

    def _class(self, at: int, g: int) -> int:
        u = self._u
        if u(at) == 1:
            first, n = u(at + 2), u(at + 4)
            return u(at + 6 + 2 * (g - first)) if first <= g < first + n else 0
        for i in range(u(at + 2)):
            if u(at + 4 + 6 * i) <= g <= u(at + 6 + 6 * i):
                return u(at + 8 + 6 * i)
        return 0

    def _pair(self, subs: list[int], a: int, b: int) -> int:
        u = self._u
        for at in subs:
            i = self._covered(at + u(at + 2), a)
            if i is None:
                continue
            f1, f2 = u(at + 4), u(at + 6)
            size, skip = 2 * (f1.bit_count() + f2.bit_count()), 2 * (f1 & 3).bit_count()
            if u(at) == 1:
                s, rec = at + u(at + 10 + 2 * i), 2 + size
                hit = next((s + 2 + rec * k + 2 for k in range(u(s)) if u(s + 2 + rec * k) == b), None)
                if hit is None:
                    continue
            else:
                c2 = self._class(at + u(at + 10), b)
                hit = at + 16 + (self._class(at + u(at + 8), a) * u(at + 14) + c2) * size
            return struct.unpack(">h", self.gpos[hit + skip:hit + skip + 2])[0] if f1 & 4 else 0
        return 0

    def kern(self, a: int, b: int) -> int:
        if (a, b) not in self._kern:
            self._kern[a, b] = sum(self._pair(subs, a, b) for subs in self.lookups)
        return self._kern[a, b]

    def has(self, ch: str) -> bool:
        return ord(ch) in self.map

    def glyphs(self, text: str) -> list[int]:
        return [self.map[ord(c)] for c in text if ord(c) in self.map]

    def width(self, text: str, size: float, track: float = 0) -> float:
        """How wide a text is, in points. track is extra room after every letter, as a part of the size."""
        g = self.glyphs(text)
        return (sum(self.adv[i] for i in g) + sum(self.kern(a, b) for a, b in zip(g, g[1:]))) * size / self.upm + track * size * len(g)

    def show(self, text: str) -> str:
        """The text as a PDF wants it: numbers of letters, with the pairs pulled together."""
        out, run, last = [], "", None
        for c in text:
            g = self.map.get(ord(c))
            if g is None:
                continue
            self.used.setdefault(g, c)
            k = self.kern(last, g) if last is not None else 0
            if k:
                out.append(f"<{run}>{_num(-k * 1000 / self.upm)}")
                run = ""
            run += f"{g:04x}"
            last = g
        return "[" + "".join(out) + (f"<{run}>" if run else "") + "] TJ"

    def _outline(self, g: int) -> bytes:
        return self.tab["glyf"][self.loca[g]:self.loca[g + 1]]

    def file(self) -> bytes:
        """The font with only the letters that were used. Their numbers stay the same."""
        keep, todo = set(), [0, *self.used]
        while todo:
            g = todo.pop()
            if g in keep:
                continue
            keep.add(g)
            d = self._outline(g)
            if d and struct.unpack(">h", d[:2])[0] < 0:      # built from other letters, such as é
                at, more = 10, True
                while more:
                    flags, part = struct.unpack(">2H", d[at:at + 4])
                    todo.append(part)
                    at += 4 + (4 if flags & 1 else 2) + (2 if flags & 8 else 4 if flags & 64 else 8 if flags & 128 else 0)
                    more = bool(flags & 32)
        glyf, loca = b"", [0]
        for g in range(self.count):
            if g in keep:
                d = self._outline(g)
                glyf += d + b"\0" * (-len(d) % 4)
            loca.append(len(glyf))
        head = self.tab["head"]
        tabs = {"glyf": glyf, "loca": struct.pack(f">{len(loca)}I", *loca),
                "head": head[:8] + b"\0\0\0\0" + head[12:50] + b"\0\1" + head[52:]}
        tabs |= {t: self.tab[t] for t in ("hhea", "hmtx", "maxp", "cvt ", "fpgm", "prep") if t in self.tab}

        def total(b: bytes) -> int:
            b += b"\0" * (-len(b) % 4)
            return sum(struct.unpack(f">{len(b) // 4}I", b)) & 0xFFFFFFFF

        n = len(tabs)
        power = n.bit_length() - 1
        out = struct.pack(">IHHHH", 0x00010000, n, 16 << power, power, 16 * n - (16 << power))
        at, body = 12 + 16 * n, b""
        for tag in sorted(tabs):
            d = tabs[tag]
            out += struct.pack(">4sIII", tag.encode(), total(d), at + len(body), len(d))
            body += d + b"\0" * (-len(d) % 4)
        whole = out + body
        spot = at + sum(len(tabs[t]) + (-len(tabs[t]) % 4) for t in sorted(tabs) if t < "head") + 8
        return whole[:spot] + struct.pack(">I", (0xB1B0AFBA - total(whole)) & 0xFFFFFFFF) + whole[spot + 4:]


# --------------------------------------------------------------------------
# Pages
# --------------------------------------------------------------------------

class Page:
    """One page. Distances are in points (72 to an inch), measured from the top left corner."""

    def __init__(self, pdf: "Pdf") -> None:
        self.pdf, self.ops, self.links, self.marks = pdf, [], [], 0

    def _y(self, y: float) -> str:
        return _num(self.pdf.h - y)

    def text(self, x: float, y: float, words: str, font: Font, size: float, color: str = "#000000", track: float = 0) -> float:
        """One line of text with its baseline at y. Returns where it ends."""
        r, g, b = rgb(color)
        self.ops.append(f"BT /{self.pdf.font_name(font)} {_num(size)} Tf {_num(track * size)} Tc {_num(r)} {_num(g)} {_num(b)} rg "
                        f"1 0 0 1 {_num(x)} {self._y(y)} Tm {font.show(words)} ET")
        return x + font.width(words, size, track)

    def shaded_text(self, x: float, y: float, words: str, font: Font, size: float, shade: str, track: float = 0) -> None:
        """Text filled with a run of colors, like metal."""
        self.ops.append(f"q BT /{self.pdf.font_name(font)} {_num(size)} Tf {_num(track * size)} Tc 7 Tr 1 0 0 1 {_num(x)} {self._y(y)} Tm "
                        f"{font.show(words)} ET /{shade} sh Q")

    def rect(self, x: float, y: float, w: float, h: float, fill: str | None = None, stroke: str | None = None, line: float = 1) -> None:
        paint = []
        if fill:
            paint.append(" ".join(map(_num, rgb(fill))) + " rg")
        if stroke:
            paint.append(" ".join(map(_num, rgb(stroke))) + f" RG {_num(line)} w")
        self.ops.append(f"{' '.join(paint)} {_num(x)} {self._y(y + h)} {_num(w)} {_num(h)} re {'B' if fill and stroke else 'f' if fill else 'S'}")

    def line(self, x1: float, y1: float, x2: float, y2: float, color: str, width: float = .5, dash: str = "") -> None:
        self.ops.append(f"q {' '.join(map(_num, rgb(color)))} RG {_num(width)} w {f'1 J [{dash}] 0 d ' if dash else ''}"
                        f"{_num(x1)} {self._y(y1)} m {_num(x2)} {self._y(y2)} l S Q")

    def _circle(self, x: float, y: float, r: float) -> str:
        k, cy = r * .5522848, self.pdf.h - y
        pts = [(x + r, cy), (x + r, cy + k), (x + k, cy + r), (x, cy + r), (x - k, cy + r), (x - r, cy + k), (x - r, cy),
               (x - r, cy - k), (x - k, cy - r), (x, cy - r), (x + k, cy - r), (x + r, cy - k), (x + r, cy)]
        p = [f"{_num(a)} {_num(b)}" for a, b in pts]
        return f"{p[0]} m " + " ".join(f"{p[i]} {p[i + 1]} {p[i + 2]} c" for i in (1, 4, 7, 10)) + " h"

    def dot(self, x: float, y: float, r: float, color: str) -> None:
        self.ops.append(f"{' '.join(map(_num, rgb(color)))} rg {self._circle(x, y, r)} f")

    def shaded_ring(self, x: float, y: float, r: float, width: float, shade: str) -> None:
        self.ops.append(f"q {self._circle(x, y, r + width / 2)} {self._circle(x, y, r - width / 2)} W* n /{shade} sh Q")

    def shaded_frame(self, x: float, y: float, w: float, h: float, width: float, shade: str) -> None:
        o = f"{_num(x)} {self._y(y + h)} {_num(w)} {_num(h)} re"
        i = f"{_num(x + width)} {self._y(y + h - width)} {_num(w - 2 * width)} {_num(h - 2 * width)} re"
        self.ops.append(f"q {o} {i} W* n /{shade} sh Q")

    def clip(self, x: float, y: float, w: float, h: float) -> None:
        """Everything until unclip() only shows inside this box."""
        self.ops.append(f"q {_num(x)} {self._y(y + h)} {_num(w)} {_num(h)} re W n")

    def unclip(self) -> None:
        self.ops.append("Q")

    def fill(self, shade: str) -> None:
        self.ops.append(f"/{shade} sh")

    def link(self, x: float, y: float, w: float, h: float, to: str) -> None:
        """to: a web address, or #name for a place in this PDF (see Pdf.place)."""
        self.links.append((x, y, w, h, to))

    def tag(self, kind: str) -> None:
        """What follows is a heading (H1, H2), a paragraph (P) or a list item (LI), until end()."""
        self.ops.append(f"/{kind} <</MCID {self.marks}>> BDC")
        self.pdf.tags.append((kind, self, self.marks))
        self.marks += 1

    def decor(self) -> None:
        """What follows is only for the eye, until end(): screen readers skip it."""
        self.ops.append("/Artifact BMC")

    def end(self) -> None:
        self.ops.append("EMC")


class Pdf:
    def __init__(self, width: float, height: float, title: str, author: str, subject: str, day) -> None:
        self.w, self.h, self.title, self.author, self.subject, self.day = width, height, title, author, subject, day
        self.pages: list[Page] = []
        self.fonts: dict[int, tuple[str, Font]] = {}
        self.shades: list[tuple[str, str]] = []
        self.places: dict[str, tuple[Page, float]] = {}
        self.marks: list[tuple[str, str]] = []            # bookmarks: words, name of the place
        self.tags: list[tuple[str, Page, int]] = []

    def page(self) -> Page:
        self.pages.append(Page(self))
        return self.pages[-1]

    def font_name(self, font: Font) -> str:
        return self.fonts.setdefault(id(font), (f"F{len(self.fonts) + 1}", font))[0]

    def shade(self, start: tuple[float, float], end: tuple[float, float], stops: list[tuple[float, str]], radii: tuple[float, float] | None = None) -> str:
        """A run of colors from one point to another, or around a point when radii are given. Returns its name."""
        parts = []
        for (_, a), (_, b) in zip(stops, stops[1:]):
            parts.append(f"<</FunctionType 2 /Domain [0 1] /C0 [{' '.join(map(_num, rgb(a)))}] /C1 [{' '.join(map(_num, rgb(b)))}] /N 1>>")
        fn = (f"<</FunctionType 3 /Domain [0 1] /Functions [{' '.join(parts)}] /Bounds [{' '.join(_num(p) for p, _ in stops[1:-1])}] "
              f"/Encode [{' '.join(['0 1'] * len(parts))}]>>")
        (x1, y1), (x2, y2) = (start[0], self.h - start[1]), (end[0], self.h - end[1])
        spots = [x1, y1, x2, y2] if radii is None else [x1, y1, radii[0], x2, y2, radii[1]]
        self.shades.append((f"S{len(self.shades) + 1}", f"<</ShadingType {2 if radii is None else 3} /ColorSpace /DeviceRGB "
                            f"/Coords [{' '.join(map(_num, spots))}] /Function {fn} /Extend [true true]>>"))
        return self.shades[-1][0]

    def place(self, name: str, page: Page, y: float) -> None:
        self.places[name] = (page, y)

    def bookmark(self, words: str, name: str) -> None:
        self.marks.append((words, name))

    def bytes(self) -> bytes:
        objs: list[bytes] = []

        def add(body: bytes | str = b"") -> int:
            objs.append(body.encode("latin-1") if isinstance(body, str) else body)
            return len(objs)

        def stream(data: bytes, extra: str = "") -> int:
            z = zlib.compress(data, 9)
            return add(f"<</Length {len(z)} /Filter /FlateDecode{extra}>>\nstream\n".encode() + z + b"\nendstream")

        root, tree, info = add(), add(), add()
        fonts = {}
        for name, f in self.fonts.values():
            data = f.file()
            used = sorted(f.used)
            tag = "".join(chr(65 + b % 26) for b in hashlib.sha256(repr(used).encode()).digest()[:6])
            base = f"{tag}+{f.name}"
            k = 1000 / f.upm
            file = stream(data, f" /Length1 {len(data)}")
            box = " ".join(_num(v * k) for v in f.bbox)
            desc = add(f"<</Type /FontDescriptor /FontName /{base} /Flags {4 | (64 if f.angle else 0)} /FontBBox [{box}] /ItalicAngle {_num(f.angle)} "
                       f"/Ascent {_num(f.ascent * k)} /Descent {_num(f.descent * k)} /CapHeight {_num(f.cap * k)} /StemV 80 /FontFile2 {file} 0 R>>")
            wide = " ".join(f"{g} [{_num(f.adv[g] * k)}]" for g in used)
            cid = add(f"<</Type /Font /Subtype /CIDFontType2 /BaseFont /{base} /CIDSystemInfo <</Registry (Adobe) /Ordering (Identity) /Supplement 0>> "
                      f"/FontDescriptor {desc} 0 R /W [{wide}] /CIDToGIDMap /Identity>>")
            rows = [f"<{g:04x}> <{f.used[g].encode('utf-16-be').hex()}>" for g in used]
            blocks = "\n".join(f"{len(rows[i:i + 100])} beginbfchar\n" + "\n".join(rows[i:i + 100]) + "\nendbfchar" for i in range(0, len(rows), 100))
            uni = stream(("/CIDInit /ProcSet findresource begin\n12 dict begin\nbegincmap\n/CIDSystemInfo <</Registry (Adobe) /Ordering (UCS) /Supplement 0>> def\n"
                          "/CMapName /Adobe-Identity-UCS def\n/CMapType 2 def\n1 begincodespacerange\n<0000> <ffff>\nendcodespacerange\n"
                          f"{blocks}\nendcmap\nCMapName currentdict /CMap defineresource pop\nend\nend").encode())
            fonts[name] = add(f"<</Type /Font /Subtype /Type0 /BaseFont /{base} /Encoding /Identity-H /DescendantFonts [{cid} 0 R] /ToUnicode {uni} 0 R>>")
        shades = {name: add(body) for name, body in self.shades}
        res = add("<</Font <<" + " ".join(f"/{n} {o} 0 R" for n, o in fonts.items()) + ">> /Shading <<" + " ".join(f"/{n} {o} 0 R" for n, o in shades.items()) + ">>>>")

        nums = {id(p): add() for p in self.pages}

        def spot(name: str) -> str:
            page, y = self.places[name]
            return f"[{nums[id(page)]} 0 R /XYZ 0 {_num(self.h - y)} null]"

        for i, p in enumerate(self.pages):
            notes = []
            for x, y, w, h, to in p.links:
                goal = f"/Dest {spot(to[1:])}".encode() if to.startswith("#") else b"/A <</S /URI /URI " + _ascii(to) + b">>"
                notes.append(add(f"<</Type /Annot /Subtype /Link /Rect [{_num(x)} {_num(self.h - y - h)} {_num(x + w)} {_num(self.h - y)}] /Border [0 0 0] ".encode() + goal + b">>"))
            body = stream("\n".join(p.ops).encode("latin-1"))
            objs[nums[id(p)] - 1] = (f"<</Type /Page /Parent {tree} 0 R /MediaBox [0 0 {_num(self.w)} {_num(self.h)}] /Resources {res} 0 R /Contents {body} 0 R "
                                     f"/StructParents {i} /Tabs /S" + (f" /Annots [{' '.join(f'{n} 0 R' for n in notes)}]" if notes else "") + ">>").encode()
        objs[tree - 1] = f"<</Type /Pages /Count {len(self.pages)} /Kids [{' '.join(f'{n} 0 R' for n in nums.values())}]>>".encode()

        # What is a heading, a paragraph or a list, in reading order
        top, doc = add(), add()
        kids, by_page, items, holder = [], {id(p): [] for p in self.pages}, [], 0

        def close() -> None:
            nonlocal items, holder
            if items:
                objs[holder - 1] = f"<</Type /StructElem /S /L /P {doc} 0 R /K [{' '.join(f'{n} 0 R' for n in items)}]>>".encode()
            items, holder = [], 0

        last: tuple | None = None
        for kind, page, mark in self.tags:
            more = kind.endswith("+")                       # goes on from the page before
            kind = kind.rstrip("+")
            ref = f"<</Type /MCR /Pg {nums[id(page)]} 0 R /MCID {mark}>>"
            if more and last:
                last[1].append(ref)
                by_page[id(page)].append(last[0])
                continue
            if kind == "LI":
                if not holder:
                    holder = add()
                    kids.append(holder)
                li, body = add(), add()
                items.append(li)
                objs[li - 1] = f"<</Type /StructElem /S /LI /P {holder} 0 R /K {body} 0 R>>".encode()
                last = (body, [ref], "LBody", li)
            else:
                close()
                n = add()
                kids.append(n)
                last = (n, [ref], kind, doc)
            by_page[id(page)].append(last[0])
            objs[last[0] - 1] = last                         # type: ignore[call-overload]   filled in below
        close()
        for i, o in enumerate(objs):
            if isinstance(o, tuple):
                objs[i] = f"<</Type /StructElem /S /{o[2]} /P {o[3]} 0 R /K [{' '.join(o[1])}]>>".encode()
        parents = " ".join(f"{i} [{' '.join(f'{n} 0 R' for n in by_page[id(p)])}]" for i, p in enumerate(self.pages))
        up = add(f"<</Nums [{parents}]>>")
        objs[top - 1] = f"<</Type /StructTreeRoot /K {doc} 0 R /ParentTree {up} 0 R /ParentTreeNextKey {len(self.pages)}>>".encode()
        objs[doc - 1] = f"<</Type /StructElem /S /Document /P {top} 0 R /K [{' '.join(f'{n} 0 R' for n in kids)}]>>".encode()

        lines = ""
        if self.marks:
            first = add()
            marks = [add() for _ in self.marks]
            for i, (words, name) in enumerate(self.marks):
                near = (f" /Prev {marks[i - 1]} 0 R" if i else "") + (f" /Next {marks[i + 1]} 0 R" if i + 1 < len(marks) else "")
                objs[marks[i] - 1] = b"<</Title " + _str(words) + f" /Parent {first} 0 R /Dest {spot(name)}{near}>>".encode()
            objs[first - 1] = f"<</Type /Outlines /First {marks[0]} 0 R /Last {marks[-1]} 0 R /Count {len(marks)}>>".encode()
            lines = f" /Outlines {first} 0 R"
        objs[root - 1] = (f"<</Type /Catalog /Pages {tree} 0 R /Lang (en-US) /MarkInfo <</Marked true>> /StructTreeRoot {top} 0 R "
                          f"/ViewerPreferences <</DisplayDocTitle true>>{lines}>>").encode()
        stamp = f"(D:{self.day:%Y%m%d}120000Z)".encode()
        objs[info - 1] = (b"<</Title " + _str(self.title) + b" /Author " + _str(self.author) + b" /Subject " + _str(self.subject)
                          + b" /Producer (dalesai.com) /CreationDate " + stamp + b" /ModDate " + stamp + b">>")

        out, spots = b"%PDF-1.7\n%\xe2\xe3\xcf\xd3\n", []
        for i, o in enumerate(objs, 1):
            spots.append(len(out))
            out += f"{i} 0 obj\n".encode() + o + b"\nendobj\n"
        at, mark = len(out), hashlib.md5(out).hexdigest()
        out += f"xref\n0 {len(objs) + 1}\n0000000000 65535 f \n".encode() + b"".join(f"{s:010d} 00000 n \n".encode() for s in spots)
        return out + f"trailer\n<</Size {len(objs) + 1} /Root {root} 0 R /Info {info} 0 R /ID [<{mark}> <{mark}>]>>\nstartxref\n{at}\n%%EOF\n".encode()


# --------------------------------------------------------------------------
# Reading one back, to check it
# --------------------------------------------------------------------------

def read(data: bytes) -> list[str]:
    """The words on every page of a PDF made here, the way a screen reader gets them: in order, without page numbers and lines for notes."""
    at = int(data[data.rindex(b"startxref") + 9:].split()[0])
    spots = [int(m) for m in re.findall(rb"(\d{10}) 00000 n ", data[at:data.index(b"trailer", at)])] + [at]
    objs = {}
    for i, (a, b) in enumerate(zip(spots, spots[1:]), 1):
        head, tail = f"{i} 0 obj\n".encode(), b"\nendobj\n"
        if not (data[a:b].startswith(head) and data[a:b].endswith(tail)):
            raise ValueError(f"object {i} isn't where the list says")
        objs[i] = data[a + len(head):b - len(tail)]

    def refs(name: str, body: bytes) -> list[int]:
        m = re.search(rb"/" + name.encode() + rb" (\[[^\]]*\]|\d+ 0 R)", body)
        return [int(n) for n in re.findall(rb"(\d+) 0 R", m.group(1))] if m else []

    def stream(n: int) -> str:
        return zlib.decompress(objs[n].split(b"\nstream\n", 1)[1].removesuffix(b"\nendstream")).decode("latin-1")

    root = int(re.search(rb"/Root (\d+) 0 R", data[at:]).group(1))          # type: ignore[union-attr]
    letters: dict[str, dict[str, str]] = {}
    pages = []
    for n in refs("Kids", objs[refs("Pages", objs[root])[0]]):
        if not letters:
            for name, font in re.findall(rb"/(F\d+) (\d+) 0 R", objs[refs("Resources", objs[n])[0]]):
                rows = re.findall(r"^<(\w{4})> <(\w+)>$", stream(refs("ToUnicode", objs[int(font)])[0]), re.M)
                letters[name.decode()] = {g: bytes.fromhex(c).decode("utf-16-be") for g, c in rows}
        out, inside, line = "", [], None
        for op in stream(refs("Contents", objs[n])[0]).split("\n"):
            if op.endswith(("BMC", "BDC")):
                inside.append(op)
            elif op == "EMC":
                inside.pop()
            m = re.search(r"BT /(F\d+) .* (\S+) Tm \[(.*)\] TJ ET", op)
            if m and not inside:
                raise ValueError(f"page {len(pages) + 1} has words that are neither text nor decoration")
            if m and inside[-1] != "/Artifact BMC":
                out += " " * (line not in (None, m[2])) + "".join(letters[m[1]][run[i:i + 4]] for run in re.findall(r"<(\w*)>", m[3]) for i in range(0, len(run), 4))
                line = m[2]
        pages.append(out)
    return pages
