"""The script as a printed PDF, laid out the way the industry lays it out (the Nicholl / Final Draft standard):
US Letter (or A4), 12-pt Courier Prime, 6 lines to the inch, 54 lines a page between 1-inch top and bottom margins;
left margin 1.5 in, right 1 in; every element at its usual place on the line. Pages break the way the writing tools
break them: a scene heading never alone at the foot of a page; a name never parted from its first lines; a long
speech cut at a sentence with (MORE) under it and the name again with (CONT'D) at the top of the next page; an action
paragraph cut only between sentences, two lines at least each side. Notes, sections and synopses never print.

`make(doc, title_page, options)` returns the PDF's bytes. Options: page ("letter" | "a4"), scene_numbers (bool),
contd (bool: add (CONT'D) when the same person speaks again in a scene after action), title_page (bool)."""

import io
import re
from pathlib import Path

from reportlab.lib.pagesizes import A4, letter
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from . import scriptformat as sf

FONTS = Path(__file__).parent / "fonts"
_fonts_ready = False


def _fonts():
    global _fonts_ready
    if _fonts_ready:
        return
    for name, file in (("CP", "CourierPrime"), ("CP-B", "CourierPrimeBold"), ("CP-I", "CourierPrimeItalic"), ("CP-BI", "CourierPrimeBoldItalic")):
        pdfmetrics.registerFont(TTFont(name, str(FONTS / f"{file}.ttf")))
    _fonts_ready = True


IN = 72
LINE = 12          # 6 lines to the inch
BODY = 54          # lines a page
CH = 7.2           # Courier at 12 pt: 10 characters to the inch

# Where each element starts (inches from the page's left edge) and how many characters fit on its line.
PLACE = {
    "scene_heading": (1.5, 60), "action": (1.5, 60), "general": (1.5, 60), "shot": (1.5, 60), "lyric": (1.5, 60),
    "character": (3.7, 38), "parenthetical": (3.1, 25), "dialogue": (2.5, 35), "transition": (1.5, 60),
    "centered": (1.5, 60), "act": (1.5, 60),
}
# Two speeches side by side: each column's left edge, and its lines.
DUAL = {"left": 1.5, "right": 4.6, "character": (1.0, 18), "parenthetical": (0.5, 20), "dialogue": (0.0, 28)}
BLANK_BEFORE = {"scene_heading", "action", "general", "shot", "character", "transition", "centered", "act", "lyric", "dual"}


# ---------- lines ----------

def _chars(runs, upper=False):
    out = []
    for text, marks in runs:
        for c in text:
            out.append((c.upper() if upper else c, frozenset(marks)))
    return out


def wrap(chars, width):
    """Character runs wrapped at spaces into lines of at most `width` characters (a longer word is cut)."""
    text = "".join(c for c, _ in chars)
    lines, start = [], 0
    for para in text.split("\n") if text else [""]:
        end_para = start + len(para)
        i = start
        if not para:
            lines.append([])
        while i < end_para:
            if end_para - i <= width:
                lines.append(chars[i:end_para]); i = end_para; break
            cut = text.rfind(" ", i, i + width + 1)
            if cut <= i:
                cut = i + width
                lines.append(chars[i:cut]); i = cut
            else:
                lines.append(chars[i:cut]); i = cut + 1
        start = end_para + 1
    return lines or [[]]


def _segments(line):
    segs = []
    for c, m in line:
        if segs and segs[-1][1] == m:
            segs[-1][0] += c
        else:
            segs.append([c, m])
    return segs


class Line:
    """One printed line: its character runs and where it goes."""

    def __init__(self, chars, x, align="left", width=60):
        self.chars, self.x, self.align, self.width = chars, x, align, width

    def draw(self, c, y):
        n = len(self.chars)
        x = self.x * IN
        if self.align == "right":
            x = 7.5 * IN - n * CH
        elif self.align == "center":
            x = 4.5 * IN - n * CH / 2
        for text, marks in _segments(self.chars):
            font = "CP-BI" if {"strong", "em"} <= marks else "CP-B" if "strong" in marks else "CP-I" if "em" in marks else "CP"
            c.setFont(font, 12)
            c.drawString(x, y, text)
            w = len(text) * CH
            if "underline" in marks and text.strip():
                c.setLineWidth(0.6)
                c.line(x, y - 1.5, x + w, y - 1.5)
            x += w


def _cont_text(cue):
    """The name again at the top of the next page: always one line, however long the name was written."""
    name = (cue or "").strip()
    room = PLACE["character"][1] - len(" (CONT'D)")
    if len(name) > room:
        name = name[: room - 1].rstrip() + "…"
    return f"{name} (CONT'D)"


def _cont_line(cue):
    return _plain_line(_cont_text(cue).upper(), PLACE["character"][0])


def _plain_line(text, x, align="left"):
    return Line([(ch, frozenset()) for ch in text], x, align)


# ---------- blocks: what has to be kept together, and where it may be cut ----------

class Block:
    """What must be kept together. `parts`: [(kind, x, width, align, chars)], each wrapped into lines; a speech may be
    cut inside a dialogue part and an action paragraph inside itself, between sentences."""

    def __init__(self, kind, parts, before=1, keep_next=False, cut="none", cue="", scene=None):
        self.kind, self.parts, self.before, self.keep_next, self.cut, self.cue, self.scene = kind, parts, before, keep_next, cut, cue, scene
        self.relayout()

    def relayout(self):
        if getattr(self, "fixed", None) is not None:
            self.lines = list(self.fixed)
            return
        self.lines = [Line(l, x, align) for (_, x, w, align, chars) in self.parts for l in wrap(chars, w)]

    def cuts(self):
        """Every place it may be cut, in order down the block: (part index, end of the kept words, start of the rest).
        Cheap: the parts are only made (with split()) for the places that are tried."""
        out = []
        if getattr(self, "fixed", None) is not None:
            return out
        cuttable = ("dialogue",) if self.kind == "speech" else ("action", "general")
        for p, (kind, x, w, align, chars) in enumerate(self.parts):
            if kind not in cuttable:
                continue
            text = "".join(c for c, _ in chars)
            for m in re.finditer(r"[.!?…][)\"'”’]*\s+(?=\S)", text):
                out.append((p, m.start() + len(m.group().rstrip()), m.end()))
        return out

    def split(self, cut):
        p, end, k = cut
        kind, x, w, align, chars = self.parts[p]
        return self.parts[:p] + [(kind, x, w, align, chars[:end])], [(kind, x, w, align, chars[k:])] + self.parts[p + 1:]


def _ends_sentence(line):
    t = "".join(c for c, _ in line).rstrip()
    return bool(re.search(r"[.!?…][)\"'”’]*$", t))


def _part(kind, runs, upper=False, x=None, width=None, align="left"):
    px, pw = PLACE.get(kind, (1.5, 60))
    return (kind, px if x is None else x, pw if width is None else width, align, _chars(runs, upper))


def build(doc, opts):
    contd = sf.with_contd(doc) if opts.get("contd", True) else {}
    out, scene_n = [], 0
    for kind, n in sf.blocks(doc):
        if kind in sf.NEVER_PRINTED:
            continue
        if kind == "page_break":
            out.append(Block("page_break", [], before=0)); continue
        if kind == "dual":
            d = _dual(n, opts)
            if d.rows <= BODY // 2:
                out.append(d); continue
            # Side by side but too long to share a page: printed one under the other, each a speech that can be cut.
            for side in n:
                sp_ = None
                for x in side:
                    k = x.get("type")
                    runs = sf.runs(x)
                    if k == "parenthetical":
                        runs = [("(", set())] + runs + [(")", set())]
                    part = _part(k, runs, k == "character")
                    if k == "character" or sp_ is None:
                        cue = "".join(c for c, _ in part[4]).strip()
                        sp_ = Block("speech", [part] if k == "character" else [_part("character", [("", set())]), part], before=1, cue=sf.cue_name(cue) or cue)
                        out.append(sp_)
                    else:
                        sp_.parts.append(part); sp_.relayout()
                        if k == "dialogue":
                            sp_.cut = "speech"
            continue
        runs = sf.runs(n)
        if kind == "character" and id(n) in contd:
            runs = [(contd[id(n)], set())]
        if kind == "parenthetical":
            runs = [("(", set())] + runs + [(")", set())]
        if kind == "lyric":
            runs = [(t, set(m) | {"em"}) for t, m in runs]
        if kind == "act":
            runs = [(t, set(m) | {"underline"}) for t, m in runs]
        upper = kind in ("scene_heading", "character", "transition", "shot", "act")
        align = "right" if kind == "transition" else "center" if kind in ("centered", "act") else "left"
        part = _part(kind, runs, upper, align=align)
        if kind == "scene_heading":
            scene_n += 1
            out.append(Block(kind, [part], before=1, keep_next=True, scene=(n.get("attrs") or {}).get("number") or str(scene_n)))
        elif kind == "character":
            cue = "".join(c for c, _ in part[4]).strip()
            out.append(Block("speech", [part], before=1, cue=sf.cue_name(cue) or cue))
        elif kind in ("parenthetical", "dialogue") and out and out[-1].kind == "speech":
            sp = out[-1]
            sp.parts.append(part)
            sp.relayout()
            if kind == "dialogue":
                sp.cut = "speech"
        else:
            out.append(Block(kind, [part], before=1 if kind in BLANK_BEFORE else 0, keep_next=kind == "shot",
                             cut="sentence" if kind in ("action", "general") else "none"))
    return out


def _dual(sides, opts):
    cols = []
    for side_i, lines in enumerate(sides[:2]):
        x0 = DUAL["left" if side_i == 0 else "right"]
        col = []
        for n in lines:
            k = n.get("type")
            dx, width = DUAL.get(k, (0.0, 28))
            runs = sf.runs(n)
            if k == "parenthetical":
                runs = [("(", set())] + runs + [(")", set())]
            for l in wrap(_chars(runs, k == "character"), width):
                col.append(Line(l, x0 + dx))
        cols.append(col)
    while len(cols) < 2:
        cols.append([])
    rows = max(len(cols[0]), len(cols[1]))
    b = Block("dual", [], before=1)
    b.cols, b.rows = cols, rows
    b.lines = [None] * rows
    return b


# ---------- pages ----------

def paginate(blocks):
    """Blocks to pages: each page a list of (row, Line). Returns the pages."""
    pages, page, y = [], [], 0

    def new_page():
        nonlocal page, y
        pages.append(page)
        page, y = [], 0

    def put(line, at=None):
        nonlocal y
        page.append((y if at is None else at, line))

    i = 0
    steps = 0
    while i < len(blocks):
        steps += 1
        if steps > 20 * len(blocks) + 100000:
            # A safety net: never loop for ever on a strange script. What's left runs on, page after page.
            for b in blocks[i:]:
                for l in b.lines:
                    if l is None:
                        continue
                    if y >= BODY:
                        new_page()
                    put(l); y += 1
            break
        b = blocks[i]
        if b.kind == "page_break":
            if page:
                new_page()
            i += 1
            continue
        gap = b.before if y > 0 else 0
        h = len(b.lines)
        need = gap + h
        if b.keep_next and i + 1 < len(blocks) and blocks[i + 1].kind != "page_break":
            nxt = blocks[i + 1]
            need += nxt.before + min(len(nxt.lines), 2 if nxt.cut != "none" else len(nxt.lines))
            if nxt.kind == "speech":
                need = gap + h + nxt.before + min(len(nxt.lines), 3)
        room = BODY - y
        whole = gap + h <= room
        if whole and (need <= room or y == 0):
            if True:
                y += gap
                if b.kind == "dual":
                    for side in b.cols:
                        for r, l in enumerate(side):
                            put(l, y + r)
                    y += b.rows
                else:
                    for l in b.lines:
                        put(l); y += 1
                b.scene and page.append(("scene", b.scene, y - h))
                i += 1
                continue
        # It doesn't fit: cut it between sentences if it may be cut (two lines at least each side), else start a
        # new page. A speech cut gets (MORE) under it and the name again, (CONT'D), at the top of the next page.
        room = BODY - y - gap
        if b.cut in ("speech", "sentence"):
            # The latest sentence end whose first part fits (the kept part only grows down the block, so a binary
            # search finds it), then a few steps back if that one leaves too little on either side.
            extra = 1 if b.kind == "speech" else 0
            cands = b.cuts()
            lines_of = lambda parts: sum(len(wrap(pt[4], pt[2])) for pt in parts)
            lo, hi = 0, len(cands) - 1
            while lo <= hi:
                mid = (lo + hi) // 2
                if lines_of(b.split(cands[mid])[0]) + extra <= room:
                    lo = mid + 1
                else:
                    hi = mid - 1
            done = False
            for j in range(hi, max(-1, hi - 40), -1):
                before, after = b.split(cands[j])
                first, rest = Block(b.kind, before), Block(b.kind, after)
                kept_dialogue = sum(len(wrap(pt[4], pt[2])) for pt in before if pt[0] == "dialogue")
                if len(first.lines) >= 2 and len(rest.lines) >= 2 and (b.kind != "speech" or kept_dialogue >= 2):
                    y += gap
                    for l in first.lines:
                        put(l); y += 1
                    if b.kind == "speech":
                        put(_plain_line("(MORE)", PLACE["character"][0])); y += 1
                        after = [_part("character", [(_cont_text(b.cue), set())], True)] + after
                    blocks[i] = Block(b.kind, after, before=0, cut=b.cut, cue=b.cue)
                    new_page()
                    done = True
                    break
            if done:
                continue
        if not page or len(b.lines) > BODY:
            # Taller than a page with no sentence end to cut at (or on a page of its own already): cut between lines,
            # a speech still with (MORE) and (CONT'D).
            room = BODY - y - gap
            keep = room - (1 if b.kind == "speech" else 0)
            if keep >= 2 and len(b.lines) - keep >= 1:
                y += gap
                for l in b.lines[:keep]:
                    put(l); y += 1
                rest = b.lines[keep:]
                if b.kind == "speech":
                    put(_plain_line("(MORE)", PLACE["character"][0])); y += 1
                    rest = [_cont_line(b.cue)] + rest
                nb = Block(b.kind, [], before=0, cut=b.cut, cue=b.cue)
                nb.fixed = rest
                nb.relayout()
                blocks[i] = nb
                new_page()
                continue
            if not page:
                for l in b.lines:
                    if y >= BODY:
                        new_page()
                    put(l); y += 1
                i += 1
                continue
        new_page()
    if page:
        pages.append(page)
    return pages or [[]]


def make(doc, title_page=None, opts=None):
    _fonts()
    opts = {"page": "letter", "scene_numbers": False, "contd": True, "title_page": True, **(opts or {})}
    size = A4 if opts["page"] == "a4" else letter
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=size)
    tp = title_page or {}
    c.setTitle((tp.get("title") or "Screenplay").strip())
    c.setAuthor((tp.get("author") or "").strip())
    c.setCreator("Brecht")
    top = size[1] - 1 * IN  # the first line's top
    if opts["title_page"] and (tp.get("title") or "").strip():
        _title(c, tp, size)
        c.showPage()
    pages = paginate(build(doc, opts))
    for n, page in enumerate(pages, 1):
        if n > 1:
            c.setFont("CP", 12)
            c.drawRightString(7.5 * IN, size[1] - 0.5 * IN - 9, f"{n}.")
        for item in page:
            if item[0] == "scene":
                if opts["scene_numbers"]:
                    _, num, row = item
                    yy = top - row * LINE - 9
                    c.setFont("CP", 12)
                    c.drawString(0.75 * IN, yy, f"{num}")
                    c.drawRightString(7.95 * IN, yy, f"{num}")
                continue
            row, line = item
            line.draw(c, top - row * LINE - 9)
        c.showPage()
    c.save()
    return buf.getvalue()


def _title(c, tp, size):
    c.setFont("CP", 12)
    y = size[1] - 3.5 * IN
    title = (tp.get("title") or "").strip().upper()
    for part in title.split("\n"):
        Line([(ch, frozenset({"underline"})) for ch in part], 1.5, "center").draw(c, y); y -= LINE
    y -= 2 * LINE
    for key in ("by", "author"):
        for part in (tp.get(key) or "").split("\n"):
            if part.strip():
                _plain_line(part.strip(), 1.5, "center").draw(c, y); y -= LINE
        y -= LINE
    for part in (tp.get("based") or "").split("\n"):
        if part.strip():
            _plain_line(part.strip(), 1.5, "center").draw(c, y); y -= LINE
    foot = [p for p in (tp.get("contact") or "").split("\n") if p.strip()]
    y = 1 * IN + LINE * len(foot)
    for part in foot:
        _plain_line(part.strip(), 1.5).draw(c, y); y -= LINE
    if (tp.get("draft_date") or "").strip():
        _plain_line(tp["draft_date"].strip(), 1.5, "right").draw(c, 1 * IN + LINE)


def page_count(doc):
    return len(paginate(build(doc, {})))
