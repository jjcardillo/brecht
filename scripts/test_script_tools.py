"""Stress test for the script's export, import and Tips (scriptformat.py, scriptpdf.py, scriptcheck.py).
Run after changing any of them:  uv run --with pypdf python scripts/test_script_tools.py [rounds, default 300]
Builds odd and random scripts and checks that nothing crashes, that Fountain and Final Draft round-trip, and that the
PDF keeps to the page (54 lines a page, nothing past the margins, (MORE) and (CONT'D) paired). Prints failures."""

import io
import json
import pathlib
import random
import sys
import time
import traceback

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))

from pypdf import PdfReader

from brecht import methods, scriptcheck, scriptformat as sf, scriptpdf as sp

FAIL = []
KINDS = ["scene_heading", "action", "character", "parenthetical", "dialogue", "transition", "shot", "act", "general",
         "note", "centered", "lyric", "section", "synopsis", "page_break"]
WORDS = ("the a she he ROSE Nora Tomás café über naïve señor año Bilbao Gernika door gun letter sea fog why not yes no "
         "remembers thinks walks slowly we see CLOSE ON 1977 — … “quoted” it's O'Brien 'single' * _ ** \\ [[ ]] /* */ > < ~ ^ @ # = !").split()


def check(name, fn):
    try:
        fn()
    except Exception:
        FAIL.append((name, traceback.format_exc(limit=4)))


def text(rng, n):
    return " ".join(rng.choice(WORDS) for _ in range(n))


def node(kind, t="", marks=None):
    n = {"type": kind}
    if kind == "scene_heading":
        n["attrs"] = {"cards": [], "pulled": {}, "sid": ""}
    if t:
        n["content"] = [{"type": "text", "text": t, **({"marks": [{"type": m} for m in marks]} if marks else {})}]
    return n


def random_doc(rng):
    out = []
    for _ in range(rng.randint(0, 120)):
        r = rng.random()
        if r < 0.1:
            out.append(node("scene_heading", rng.choice(["INT. ", "EXT. ", "", "int./ext. "]) + text(rng, rng.randint(0, 6)) + rng.choice(["", " - DAY", " - NIGHT"])))
        elif r < 0.45:
            out.append(node("character", rng.choice(["ROSE", "NORA", "TOMÁS", "rose (V.O.)", "JACK (O.S.) (CONT'D)", ""])))
            for _ in range(rng.randint(0, 3)):
                if rng.random() < 0.3:
                    out.append(node("parenthetical", text(rng, rng.randint(0, 12))))
                out.append(node("dialogue", text(rng, rng.choice([0, 3, 20, 120, 900])), rng.choice([None, ["em"], ["strong", "underline"]])))
        elif r < 0.5:
            sides = [{"type": "speech", "content": [node("character", "A"), node("dialogue", text(rng, rng.randint(1, 80)))]},
                     {"type": "speech", "content": [node("character", "B"), node("parenthetical", "softly"), node("dialogue", text(rng, rng.randint(1, 80)))]}]
            out.append({"type": "dual", "content": sides})
        else:
            k = rng.choice(KINDS)
            out.append(node(k, "" if k == "page_break" else text(rng, rng.choice([0, 1, 8, 60, 400, 2000])), rng.choice([None, ["em"]])))
    return {"type": "doc", "content": out}


def pdf_lines(pdf):
    """Each page's text lines with their heights, from the PDF itself."""
    r = PdfReader(io.BytesIO(pdf))
    pages = []
    for p in r.pages:
        ys = []
        p.extract_text(visitor_text=lambda t, cm, tm, fd, fs: ys.append((tm[5], tm[4], t)) if t.strip() else None)
        pages.append(ys)
    return pages


def pdf_invariants(name, doc, opts=None):
    pdf = sp.make(doc, {"title": "Stress", "author": "Test"}, opts or {})
    pages = sp.paginate(sp.build(doc, opts or {}))
    for i, page in enumerate(pages):
        rows = [it[0] for it in page if it[0] != "scene"]
        if rows and max(rows) >= sp.BODY:
            FAIL.append((name, f"page {i + 1} runs past the foot: row {max(rows)}"))
        for it in page:
            if it[0] == "scene":
                continue
            line = it[1]
            n = len(line.chars)
            if line.align == "left" and line.x * 72 + n * sp.CH > 7.6 * 72 and n > 1:
                FAIL.append((name, f"page {i + 1}: a line runs past the right margin ({n} characters at {line.x} in)"))
                break
        texts = ["".join(c for c, _ in it[1].chars) for it in page if it[0] != "scene"]
        if texts and texts[-1] != "(MORE)" and "(MORE)" in texts[:-1]:
            pass
        if i + 1 < len(pages) and texts and texts[-1].strip() == "(MORE)":
            nxt = ["".join(c for c, _ in it[1].chars) for it in pages[i + 1] if it[0] != "scene"]
            if not nxt or "(CONT'D)" not in nxt[0]:
                FAIL.append((name, f"page {i + 1} ends (MORE) but page {i + 2} doesn't start with the name (CONT'D)"))
    if not pdf.startswith(b"%PDF"):
        FAIL.append((name, "not a PDF"))
    return pdf, pages


def norm(doc):
    """What must survive a round trip: each printed line's kind and words (capitals and spacing aside)."""
    out = []
    for kind, n in sf.blocks(doc):
        if kind == "dual":
            out.append(("dual", tuple((x.get("type"), " ".join(sf.plain(x).split()).upper()) for side in n for x in side)))
        elif kind == "page_break":
            out.append((kind, ""))
        else:
            t = " ".join(sf.plain(n).split()).upper()
            if t:
                out.append((kind, t))
    return out


def main():
    rounds = int(sys.argv[1]) if len(sys.argv) > 1 else 300
    rng = random.Random(1977)

    # ---------- edge cases by hand ----------
    edge = {
        "empty": {"type": "doc", "content": []},
        "one empty heading": {"type": "doc", "content": [node("scene_heading")]},
        "only notes": {"type": "doc", "content": [node("note", "x"), node("section", "Act one"), node("synopsis", "s")]},
        "page break first": {"type": "doc", "content": [node("page_break"), node("action", "a")]},
        "two page breaks": {"type": "doc", "content": [node("action", "a"), node("page_break"), node("page_break"), node("action", "b")]},
        "name, no speech": {"type": "doc", "content": [node("character", "ROSE"), node("action", "x")]},
        "speech longer than three pages": {"type": "doc", "content": [node("character", "ROSE"), node("dialogue", "Word. " * 3000)]},
        "speech with no sentence ends": {"type": "doc", "content": [node("character", "ROSE"), node("dialogue", "word " * 3000)]},
        "action longer than a page": {"type": "doc", "content": [node("action", "He walks. " * 2000)]},
        "one enormous word": {"type": "doc", "content": [node("action", "x" * 5000), node("character", "Y" * 200), node("dialogue", "z" * 900)]},
        "fifty headings in a row": {"type": "doc", "content": [node("scene_heading", f"INT. ROOM {i} - DAY") for i in range(50)]},
        "heading at the end": {"type": "doc", "content": [node("action", "a\n" * 53), node("scene_heading", "INT. END - DAY")]},
        "newlines inside": {"type": "doc", "content": [node("action", "line one\nline two\n\nline four"), node("dialogue", "a\nb")]},
        "dual with empty side": {"type": "doc", "content": [{"type": "dual", "content": [{"type": "speech", "content": [node("character", "A")]}, {"type": "speech", "content": [node("character")]}]}]},
        "marks everywhere": {"type": "doc", "content": [node("action", "*star* _under_ **bold** \\ ***", ["strong", "em", "underline"])]},
        "side by side, longer than a page": {"type": "doc", "content": [{"type": "dual", "content": [{"type": "speech", "content": [node("character", "A"), node("dialogue", "Go now. " * 800)]}, {"type": "speech", "content": [node("character", "B"), node("parenthetical", "x"), node("dialogue", "No. " * 900)]}]}]},
        "a name thousands of words long": {"type": "doc", "content": [node("character", "NAME " * 2000), node("dialogue", "word " * 3000)]},
        "speech of only directions": {"type": "doc", "content": [node("character", "A")] + [node("parenthetical", "beat") for _ in range(200)]},
        "unicode": {"type": "doc", "content": [node("scene_heading", "EXT. GERNIKAKO ARBOLA — EGUNA"), node("character", "IÑAKI"), node("dialogue", "Kaixo, zer moduz? ¿Qué tal? 日本語 🙂")]},
    }
    for name, doc in edge.items():
        check(f"pdf: {name}", lambda d=doc, n=name: pdf_invariants(n, d))
        check(f"pdf scene numbers a4: {name}", lambda d=doc, n=name: pdf_invariants(n, d, {"scene_numbers": True, "page": "a4"}))
        check(f"tips: {name}", lambda d=doc: scriptcheck.check(d, {"mode": "art"}))
        check(f"fountain: {name}", lambda d=doc: sf.from_fountain(sf.to_fountain(d)))
        check(f"fdx: {name}", lambda d=doc: sf.from_fdx(sf.to_fdx(d, {"title": "T", "author": "A", "contact": "c\nd"})))

    # ---------- odd input files ----------
    odd = ["", "\n\n\n", "Title: Only a title page", "Title: T\n\n", "[[unclosed note", "/* unclosed boneyard", "INT. HOUSE",
           "ROSE\n", "ROSE\n(\n)\n", ">\n<", "><", "~", "!!", "===", "#", "=", ".", "@", "^", "> <", "ROSE ^\nhi",
           "﻿Title: BOM\n\nINT. A - DAY\n\nx", "\r\nINT. A - DAY\r\n\r\nWindows line ends.\r\n"]
    for t in odd:
        check(f"fountain in: {t[:20]!r}", lambda t=t: sp.make(sf.from_fountain(t)[0]))
    for t in ["<FinalDraft/>", "<?xml version='1.0'?><FinalDraft><Content><Paragraph/></Content></FinalDraft>",
              "<FinalDraft><Content><Paragraph Type='Character'><DualDialogue/></Paragraph></Content></FinalDraft>",
              "<FinalDraft><Content><Paragraph Type='Weird'><Text>x</Text></Paragraph></Content><TitlePage/></FinalDraft>"]:
        check(f"fdx in: {t[:30]!r}", lambda t=t: sp.make(sf.from_fdx(t)[0]))

    # ---------- Beat's own files ----------
    beat = pathlib.Path("/Applications/Beat.app/Contents/Frameworks/BeatCore.framework/Versions/A/Resources")
    for f in sorted(beat.glob("*.fountain")) if beat.exists() else []:
        def one(f=f):
            doc, tp = sf.from_fountain(f.read_text())
            pdf_invariants(f.name, doc)
            back, tp2 = sf.from_fountain(sf.to_fountain(doc, tp))
            if norm(back) != norm(doc):
                a, b = norm(doc), norm(back)
                i = next((k for k, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
                FAIL.append((f"fountain round trip: {f.name}", f"line {i}: {a[i] if i < len(a) else None} became {b[i] if i < len(b) else None}"))
            scriptcheck.check(doc)
        check(f"beat file: {f.name}", one)

    # ---------- random scripts ----------
    t0 = time.time()
    for k in range(rounds):
        doc = random_doc(rng)
        def one(doc=doc, k=k):
            pdf_invariants(f"random {k}", doc, {"contd": rng.random() < 0.5, "scene_numbers": rng.random() < 0.5})
            scriptcheck.check(doc, {"mode": rng.choice(["classical", "art"]), "dismissed": []})
            fd, _ = sf.from_fdx(sf.to_fdx(doc, {}))
            if norm(fd) != [x for x in norm(doc) if x[0] not in ("note", "section", "synopsis")]:
                a, b = [x for x in norm(doc) if x[0] not in ("note", "section", "synopsis")], norm(fd)
                i = next((j for j, (x, y) in enumerate(zip(a, b)) if x != y), min(len(a), len(b)))
                FAIL.append((f"fdx round trip random {k}", f"line {i}: {a[i] if i < len(a) else None} became {b[i] if i < len(b) else None}"))
            sf.from_fountain(sf.to_fountain(doc, {"title": "x", "contact": "a\nb"}))
        check(f"random {k}", one)
    took = time.time() - t0

    # ---------- a long script: speed ----------
    big = {"type": "doc", "content": []}
    for i in range(240):
        big["content"] += [node("scene_heading", f"INT. ROOM {i} - NIGHT"), node("action", text(rng, 60)), node("character", "ROSE"),
                           node("dialogue", text(rng, 40)), node("character", "NORA"), node("parenthetical", "quietly"), node("dialogue", text(rng, 25))]
    t1 = time.time(); pdf, pages = pdf_invariants("long script", big); t_pdf = time.time() - t1
    t1 = time.time(); scriptcheck.check(big); t_tips = time.time() - t1
    print(f"{rounds} random scripts in {took:.1f} s; a {len(pages)}-page script: PDF {t_pdf:.2f} s, Tips {t_tips:.2f} s")
    if t_pdf > 8 or t_tips > 3:
        FAIL.append(("speed", f"too slow for {len(pages)} pages: PDF {t_pdf:.1f} s, Tips {t_tips:.1f} s"))

    seen = set()
    # ---------- the method picker (methods.py): every method readable, every action asks, bad input refused ----------
    def method_checks():
        root = pathlib.Path(__file__).resolve().parent.parent
        ids = [m[0] for m in methods.METHODS]
        assert len(ids) == len(set(ids)), "two methods share an id"
        for i, g, n, src, where in methods.METHODS:
            assert where.startswith("the published") or (root / where.split(",")[0]).exists(), f"{n}: {where} is missing"
        for a in methods.ACTIONS:
            for i in ids:
                label, ask = methods.request(a[0], i, method2="other" if i != "other" else "", other2="Chantal Akerman")
                assert label and "Read " in ask and "{" not in ask, (a[0], i, ask)
        assert "McKee" in methods.request("judge", "mckee")[1]
        for bad in [("judge", "nope"), ("nope", "mckee"), ("judge", "other", "  "), ("compare", "mckee", "", "mckee")]:
            try:
                methods.request(*bad)
            except ValueError:
                continue
            raise AssertionError(f"accepted {bad}")
    check("method picker", method_checks)

    for name, why in FAIL:
        key = why.strip().splitlines()[-1][:160]
        if key in seen:
            continue
        seen.add(key)
        print(f"FAIL {name}\n  {why.strip()[-700:]}\n")
    print(f"{len(FAIL)} failures ({len(seen)} different)." if FAIL else "All passed.")


if __name__ == "__main__":
    main()
