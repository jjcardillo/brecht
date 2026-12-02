"""The script in and out of the app: Fountain (the plain-text screenplay format Beat, Highland and Slugline use) and
Final Draft (.fdx). Our script is the editor's document (scripteditor.js): a list of typed lines (scene_heading,
action, character, parenthetical, dialogue, transition, shot, act, general, note, centered, lyric, section, synopsis,
page_break) and pairs of speeches side by side (dual: speech, speech). Text carries bold, italic and underline marks.

Nothing here writes a file or a draft: these turn one form into another. Importing always makes a new draft
(screenplay.new_draft), so a script already in the app is never overwritten."""

import re
import xml.etree.ElementTree as ET

LINES = ("scene_heading", "action", "character", "parenthetical", "dialogue", "transition", "shot", "act", "general",
         "note", "centered", "lyric", "section", "synopsis", "page_break")
SPEECH = ("character", "parenthetical", "dialogue")
NEVER_PRINTED = ("note", "section", "synopsis")
HEADING_RE = re.compile(r"^(int|ext|est|int\.?/ext|i/e|e/i)[.\s]", re.I)


# ---------- reading the document ----------

def runs(node):
    """A line's text as [(text, {"strong", "em", "underline"})]."""
    out = []
    for t in node.get("content", []) or []:
        if t.get("type") == "text":
            out.append((t.get("text", ""), {m["type"] for m in t.get("marks", []) or []}))
    return out


def plain(node):
    return "".join(t for t, _ in runs(node))


def blocks(doc):
    """The document's lines in order, with a pair side by side as one item: ("dual", [left lines, right lines])."""
    out = []
    for n in (doc or {}).get("content", []) or []:
        if n.get("type") == "dual":
            out.append(("dual", [s.get("content", []) or [] for s in n.get("content", []) or []]))
        else:
            out.append((n.get("type", "action"), n))
    return out


def cue_name(text):
    return re.sub(r"\s*\(.*$", "", text or "").strip().upper()


def with_contd(doc):
    """The speeches as printed, with (CONT'D) added where the same person speaks again in the same scene with only
    action between (the way Final Draft does it). Returns {id(character node): "NAME (CONT'D)"}; the document itself
    is never changed."""
    out, last = {}, None
    for kind, n in blocks(doc):
        if kind in ("scene_heading", "transition", "act", "page_break"):
            last = None
        elif kind == "character":
            text = plain(n).strip()
            name = cue_name(text)
            if name and name == last and "CONT'D" not in text.upper() and "CONT’D" not in text.upper():
                out[id(n)] = f"{text.upper()} (CONT'D)"
            last = name
        elif kind == "dual":
            last = None
    return out


# ---------- Fountain ----------

def _fountain_text(node):
    s = ""
    for text, marks in runs(node):
        t = text.replace("*", r"\*").replace("_", r"\_")
        lead, core, trail = re.match(r"^(\s*)(.*?)(\s*)$", t, re.S).groups()
        if core:
            if "underline" in marks:
                core = f"_{core}_"
            if "strong" in marks and "em" in marks:
                core = f"***{core}***"
            elif "strong" in marks:
                core = f"**{core}**"
            elif "em" in marks:
                core = f"*{core}*"
        s += lead + core + trail
    return s


def _fountain_speech(lines, dual=False):
    out, first = [], True
    for n in lines:
        k, t = n.get("type"), _fountain_text(n)
        if k == "character":
            cue = t.strip().upper()  # names print in capitals whatever was typed
            if not re.search(r"[A-Z]", cue):
                cue = "@" + cue
            out.append(cue + (" ^" if dual and first else ""))
            first = False
        elif k == "parenthetical":
            out.append(f"({t.strip().strip('()')})")
        else:
            out.append(t if t.strip() else "  ")
    return out


def to_fountain(doc, title_page=None):
    """The script as Fountain text, with its title page."""
    tp = title_page or {}
    head = []
    for key, field in (("Title", "title"), ("Credit", "by"), ("Author", "author"), ("Source", "based"), ("Draft date", "draft_date"), ("Contact", "contact")):
        v = (tp.get(field) or "").strip()
        if v:
            parts = v.split("\n")
            head.append(f"{key}: {parts[0]}" if len(parts) == 1 else f"{key}:\n" + "\n".join("    " + p for p in parts))
    out = ["\n".join(head), ""] if head else []
    for kind, n in blocks(doc):
        if kind == "dual":
            left, right = n
            out += _fountain_speech(left) + [""] + _fountain_speech(right, dual=True) + [""]
            continue
        t = _fountain_text(n)
        if kind == "scene_heading":
            line = t.strip().upper()
            if not line:
                continue  # an empty heading is a place to start typing, nothing to print
            num = (n.get("attrs") or {}).get("number")
            out += [(line if HEADING_RE.match(line) else "." + line) + (f" #{num}#" if num else ""), ""]
        elif kind == "character":
            # A speech is the name and every line under it with no blank line between.
            out += _fountain_speech([n])
            continue
        elif kind in ("parenthetical", "dialogue"):
            if out and out[-1] == "":
                out.pop()  # under its name
            out += _fountain_speech([n]) + [""]
            continue
        elif kind == "transition":
            line = t.strip().upper()
            out += [line if line.endswith("TO:") else "> " + line, ""]
        elif kind == "shot":
            out += ["!!" + t.strip().upper(), ""]
        elif kind == "act":
            out += [f"> {t.strip().upper()} <", ""]
        elif kind == "centered":
            out += [f"> {t.strip()} <", ""]
        elif kind == "lyric":
            out += ["~" + t, ""]
        elif kind == "note":
            out += [f"[[{t}]]", ""]
        elif kind == "section":
            level = (n.get("attrs") or {}).get("level") or 1
            out += ["#" * int(level) + " " + t.strip(), ""]
        elif kind == "synopsis":
            out += ["= " + t.strip(), ""]
        elif kind == "page_break":
            out += ["===", ""]
        else:  # action, general
            line = t
            if line.strip() and (line == line.upper() and re.search(r"[A-Z]", line) or HEADING_RE.match(line)):
                line = "!" + line  # an all-capitals action line would otherwise read as a name or a heading
            out += [line, ""]
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() + "\n"


def _marks_from_fountain(text):
    """Fountain emphasis to text runs: ***bold italic***, **bold**, *italic*, _underline_ (escapes with \\)."""
    content, marks, buf, i = [], set(), "", 0

    def flush():
        nonlocal buf
        if buf:
            node = {"type": "text", "text": buf}
            if marks:
                node["marks"] = [{"type": m} for m in sorted(marks)]
            content.append(node)
            buf = ""

    while i < len(text):
        c = text[i]
        if c == "\\" and i + 1 < len(text) and text[i + 1] in "*_":
            buf += text[i + 1]; i += 2; continue
        if c == "*":
            n = len(re.match(r"\*+", text[i:]).group())
            want = {1: {"em"}, 2: {"strong"}, 3: {"em", "strong"}}.get(n)
            closing = want and want <= marks
            opening = want and not closing and ("*" * n) in text[i + n:] and i + n < len(text) and not text[i + n].isspace()
            if closing or opening:
                flush()
                marks = (marks - want) if closing else (marks | want)
                i += n; continue
            buf += "*" * n; i += n; continue
        if c == "_":
            closing = "underline" in marks
            if closing or ("_" in text[i + 1:] and i + 1 < len(text) and not text[i + 1].isspace()):
                flush()
                marks = marks - {"underline"} if closing else marks | {"underline"}
                i += 1; continue
        buf += c
        i += 1
    flush()
    return content


def _line(kind, text, attrs=None):
    node = {"type": kind}
    if attrs:
        node["attrs"] = attrs
    content = _marks_from_fountain(text)
    if content:
        node["content"] = content
    return node


def _title_page(lines):
    keys = {"title": "title", "credit": "by", "author": "author", "authors": "author", "source": "based",
            "draft date": "draft_date", "contact": "contact", "notes": "notes", "copyright": "notes"}
    tp, key = {}, None
    for line in lines:
        m = re.match(r"^([A-Za-z ]+):\s*(.*)$", line)
        if m and not line.startswith((" ", "\t")):
            key = keys.get(m.group(1).strip().lower())
            if key and m.group(2).strip():
                tp[key] = (tp.get(key, "") + "\n" if tp.get(key) else "") + m.group(2).strip()
        elif key and line.strip():
            tp[key] = (tp.get(key, "") + "\n" if tp.get(key) else "") + line.strip()
    for k in tp:
        tp[k] = re.sub(r"[*_]", "", tp[k])
    return tp


def from_fountain(text):
    """Fountain text to (document, title page). Follows the Fountain rules (fountain.io) and Beat's shots (!!)."""
    text = text.replace("\r\n", "\n").replace("\r", "\n").replace("\t", "    ")
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.S)  # the boneyard: left out, as Fountain says
    lines = text.split("\n")
    tp = {}
    if lines and re.match(r"^(title|credit|author|authors|source|draft date|contact|notes|copyright)\s*:", lines[0], re.I):
        end = lines.index("") if "" in lines else len(lines)
        tp = _title_page(lines[:end])
        lines = lines[end + 1:]
    content, i, speech, dual_left = [], 0, None, None
    blank = lambda j: j < 0 or j >= len(lines) or not lines[j].strip()

    def end_speech():
        nonlocal speech
        if speech is not None:
            if speech.get("dual") and dual_left is not None:
                left = content.pop(dual_left)
                content.insert(dual_left, {"type": "dual", "content": [{"type": "speech", "content": left["lines"]},
                                                                        {"type": "speech", "content": speech["lines"]}]})
            elif speech.get("dual"):
                content.extend(speech["lines"])
            else:
                content.append({"type": "_speech", "lines": speech["lines"]})
            speech = None

    note = None
    while i < len(lines):
        raw = lines[i]
        s = raw.strip()
        # notes, possibly over several lines
        if note is not None:
            if "]]" in raw:
                note.append(raw[: raw.index("]]")])
                content.append(_line("note", " ".join(x.strip() for x in note if x.strip())))
                note = None
            else:
                note.append(raw)
            i += 1
            continue
        if s.startswith("[[") and "]]" not in s:
            end_speech(); note = [s[2:]]; i += 1; continue
        if s.startswith("[[") and s.endswith("]]") and s.count("[[") == 1:
            end_speech(); content.append(_line("note", s[2:-2].strip())); i += 1; continue
        if speech is not None:
            if not s and not raw.startswith("  "):
                end_speech(); i += 1; continue
            if s.startswith("(") and s.endswith(")"):
                speech["lines"].append(_line("parenthetical", s[1:-1].strip()))
            else:
                speech["lines"].append(_line("dialogue", s))
            i += 1
            continue
        if not s:
            i += 1; continue
        if re.fullmatch(r"={3,}", s):
            content.append({"type": "page_break"}); i += 1; continue
        if s.startswith("#"):
            level = len(re.match(r"#+", s).group())
            content.append(_line("section", s[level:].strip(), {"level": min(level, 3)})); i += 1; continue
        if s.startswith("=") and not s.startswith("=="):
            content.append(_line("synopsis", s[1:].strip())); i += 1; continue
        if s.startswith("~"):
            content.append(_line("lyric", s[1:])); i += 1; continue
        if s.startswith("!!"):
            content.append(_line("shot", s[2:].strip())); i += 1; continue
        if s.startswith(">") and s.endswith("<"):
            inner = s[1:-1].strip()
            plain_inner = re.sub(r"[*_]", "", inner)
            kind = "act" if re.match(r"^(end of )?(act|part|prologue|epilogue)\b", plain_inner, re.I) else "centered"
            content.append(_line(kind, plain_inner if kind == "act" else inner)); i += 1; continue
        if s.startswith(">"):
            content.append(_line("transition", s[1:].strip())); i += 1; continue
        if s.startswith("!"):
            content.append(_line("action", raw.lstrip()[1:])); i += 1; continue
        forced_heading = s.startswith(".") and len(s) > 1 and s[1].isalnum()
        if (forced_heading or HEADING_RE.match(s)) and blank(i - 1):
            h = s[1:] if forced_heading else s
            m = re.search(r"\s+#([\w.\-]+)#\s*$", h)
            attrs = {"cards": [], "pulled": {}, "sid": ""}
            if m:
                attrs["number"] = m.group(1); h = h[: m.start()]
            content.append(_line("scene_heading", h.strip(), attrs)); i += 1; continue
        if s.endswith("TO:") and s == s.upper() and blank(i - 1) and blank(i + 1):
            content.append(_line("transition", s)); i += 1; continue
        if s in ("FADE IN:", "FADE OUT.", "FADE TO BLACK.", "FADE OUT", "CUT TO BLACK.") and blank(i + 1):
            content.append(_line("transition" if s != "FADE IN:" else "action", s)); i += 1; continue
        # a name: all capitals (or forced with @), a blank line before, words after
        is_cue = s.startswith("@") or (re.search(r"[A-Z]", re.sub(r"\(.*?\)", "", s)) and re.sub(r"\(.*?\)", "", s) == re.sub(r"\(.*?\)", "", s).upper())
        if is_cue and blank(i - 1) and not blank(i + 1):
            name = s[1:] if s.startswith("@") else s
            dual = name.rstrip().endswith("^")
            name = name.rstrip().rstrip("^").strip()
            if dual and content and content[-1].get("type") == "_speech":
                dual_left = len(content) - 1
            else:
                dual_left = None
            speech = {"lines": [_line("character", name)], "dual": dual}
            i += 1
            continue
        # action: every line kept as written
        content.append(_line("action", raw.rstrip()))
        i += 1
    end_speech()
    if note is not None:
        content.append(_line("note", " ".join(note)))
    flat = []
    for n in content:
        if n.get("type") == "_speech":
            flat.extend(n["lines"])
        else:
            flat.append(n)
    return {"type": "doc", "content": flat or [{"type": "scene_heading"}]}, tp


# ---------- Final Draft (.fdx) ----------

FDX_TYPE = {"scene_heading": "Scene Heading", "action": "Action", "character": "Character", "parenthetical": "Parenthetical",
            "dialogue": "Dialogue", "transition": "Transition", "shot": "Shot", "act": "New Act", "general": "General",
            "centered": "General", "lyric": "Lyrics"}


def _fdx_para(parent, kind, node, text_override=None):
    p = ET.SubElement(parent, "Paragraph", Type=FDX_TYPE.get(kind, "General"))
    if kind in ("centered", "act"):
        p.set("Alignment", "Center")
    num = (node.get("attrs") or {}).get("number") if kind == "scene_heading" else None
    if num:
        p.set("Number", str(num))
    items = [(text_override, set())] if text_override is not None else runs(node)
    if kind == "parenthetical" and text_override is None:
        items = [("(", set())] + items + [(")", set())]
    for text, marks in items or [("", set())]:
        t = ET.SubElement(p, "Text")
        style = "+".join(s for s, m in (("Bold", "strong"), ("Italic", "em"), ("Underline", "underline")) if m in marks)
        if style:
            t.set("Style", style)
        t.text = text
    return p


def to_fdx(doc, title_page=None):
    """The script as a Final Draft file (Final Draft 8 and later, and every app that reads .fdx)."""
    root = ET.Element("FinalDraft", DocumentType="Script", Template="No", Version="5")
    body = ET.SubElement(root, "Content")
    for kind, n in blocks(doc):
        if kind == "dual":
            holder = ET.SubElement(body, "Paragraph", Type="Character")
            dd = ET.SubElement(holder, "DualDialogue")
            for side in n:
                for line in side:
                    _fdx_para(dd, line.get("type", "dialogue"), line)
            continue
        if kind in NEVER_PRINTED:
            continue
        if kind == "page_break":
            p = ET.SubElement(body, "Paragraph", Type="Action", StartsNewPage="Yes")
            ET.SubElement(p, "Text").text = ""
            continue
        _fdx_para(body, kind, n)
    tp = title_page or {}
    if any((tp.get(k) or "").strip() for k in ("title", "author", "contact")):
        tpe = ET.SubElement(ET.SubElement(root, "TitlePage"), "Content")
        for _ in range(16):
            ET.SubElement(ET.SubElement(tpe, "Paragraph", Alignment="Center"), "Text").text = ""
        for key in ("title", "by", "author", "based"):
            for part in (tp.get(key) or "").split("\n"):
                if part.strip():
                    p = ET.SubElement(tpe, "Paragraph", Alignment="Center")
                    t = ET.SubElement(p, "Text")
                    if key == "title":
                        t.set("Style", "Bold+Underline")
                    t.text = part.upper() if key == "title" else part
                    ET.SubElement(ET.SubElement(tpe, "Paragraph", Alignment="Center"), "Text").text = ""
        for _ in range(16):
            ET.SubElement(ET.SubElement(tpe, "Paragraph", Alignment="Left"), "Text").text = ""
        for key in ("draft_date", "contact"):
            for part in (tp.get(key) or "").split("\n"):
                if part.strip():
                    ET.SubElement(ET.SubElement(tpe, "Paragraph", Alignment="Left"), "Text").text = part
    ET.indent(root)
    return '<?xml version="1.0" encoding="UTF-8" standalone="no" ?>\n' + ET.tostring(root, encoding="unicode") + "\n"


FDX_BACK = {v: k for k, v in FDX_TYPE.items() if k not in ("centered", "act")}
FDX_BACK.update({"New Act": "act", "End of Act": "act", "Lyrics": "lyric", "Cast List": "general"})


def _fdx_runs(p):
    content = []
    for t in p.findall("Text"):
        text = t.text or ""
        if not text:
            continue
        style = (t.get("Style") or "").split("+")
        node = {"type": "text", "text": text}
        marks = [m for s, m in (("Bold", "strong"), ("Italic", "em"), ("Underline", "underline")) if s in style]
        if marks:
            node["marks"] = [{"type": m} for m in marks]
        content.append(node)
    return content


def _fdx_node(p):
    kind = FDX_BACK.get(p.get("Type", "Action"), "action")
    if kind == "general" and p.get("Alignment") == "Center":
        kind = "centered"
    content = _fdx_runs(p)
    if kind == "parenthetical" and content:
        content[0]["text"] = content[0]["text"].lstrip("(")
        content[-1]["text"] = content[-1]["text"].rstrip(")")
        content = [c for c in content if c["text"]]
    node = {"type": kind}
    if kind == "scene_heading":
        node["attrs"] = {"cards": [], "pulled": {}, "sid": "", **({"number": p.get("Number")} if p.get("Number") else {})}
    if content:
        node["content"] = content
    return node


def from_fdx(text):
    """A Final Draft file to (document, title page)."""
    root = ET.fromstring(text)
    content = []
    body = root.find("Content")
    for p in (body if body is not None else []):
        if p.tag != "Paragraph":
            continue
        dd = p.find("DualDialogue")
        if dd is not None:
            sides, cur = [], None
            for q in dd.findall("Paragraph"):
                n = _fdx_node(q)
                if n["type"] == "character" or cur is None:
                    cur = []; sides.append(cur)
                if n["type"] in SPEECH:
                    cur.append(n)
            if len(sides) >= 2:
                content.append({"type": "dual", "content": [{"type": "speech", "content": s} for s in sides[:2]]})
                for s in sides[2:]:
                    content.extend(s)
            else:
                for s in sides:
                    content.extend(s)
            continue
        if p.get("StartsNewPage") == "Yes":
            content.append({"type": "page_break"})
        n = _fdx_node(p)
        if n.get("content") or n["type"] == "scene_heading":
            content.append(n)
    tp = {}
    tpe = root.find("TitlePage/Content")
    if tpe is not None:
        centre = [("".join(t.text or "" for t in q.findall("Text"))).strip() for q in tpe.findall("Paragraph") if q.get("Alignment") == "Center"]
        left = [("".join(t.text or "" for t in q.findall("Text"))).strip() for q in tpe.findall("Paragraph") if q.get("Alignment") != "Center"]
        centre, left = [x for x in centre if x], [x for x in left if x]
        if centre:
            tp["title"] = centre[0].title() if centre[0].isupper() else centre[0]
            rest = centre[1:]
            if rest and re.match(r"^(written|screenplay|teleplay|story)\b", rest[0], re.I):
                tp["by"] = rest.pop(0)
            if rest:
                tp["author"] = rest.pop(0)
            if rest:
                tp["based"] = "\n".join(rest)
        if left:
            tp["contact"] = "\n".join(left)
    return {"type": "doc", "content": content or [{"type": "scene_heading"}]}, tp


def from_text(text):
    """Plain text (a script typed in any word processor): read as Fountain, which is how plain-text scripts are laid out."""
    return from_fountain(text)
