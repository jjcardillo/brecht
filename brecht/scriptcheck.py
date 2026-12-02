"""Tips: what a tough script editor would say about the script so far, from the rules a machine can check (counting
and word patterns). Each tip names the thing, says why a reader cares, gives one fix, and names whose rule it is
(Field, McKee, Snyder, Mamet, Goldman, Wilder…), so the writer can disagree with a person rather than with the app.
The rules come from the screenwriting books and guides (the research behind them is not part of this copy).

Judgement (does a scene turn, who wants what, is the dialogue on the nose) is Claude's job: "Ask Claude for notes"
puts a request on the For Claude list; its answer shows beside these.

`check(doc, settings)` returns {"tips": [...], "stats": {...}}. A tip: {id, rule, area, size ("big" | "small"), page,
scene, at (index of the line in the script), say, why, fix, source}. `settings`: {"mode": "classical" | "art" |
"ensemble" | "nonlinear", "dismissed": [tip ids]}. In any mode but classical, structure warnings become questions."""

import hashlib
import re
from collections import Counter, defaultdict

from . import scriptformat as sf
from . import scriptpdf

AREAS = ["Structure", "Scenes", "Action", "Dialogue", "Characters", "Format"]

CAMERA = r"\b(ANGLE ON|CLOSE ON|CLOSE[- ]UP|CU|ECU|WIDE SHOT|MEDIUM SHOT|TWO[- ]SHOT|PAN(S)? (TO|ACROSS|LEFT|RIGHT|UP|DOWN)|ZOOM(S)? (IN|OUT|TO)|DOLLY|TRACKING SHOT|CRANE|TILT(S)? (UP|DOWN)|POV|REVERSE ANGLE|INSERT|the camera)\b"
UNFILMABLE = r"\b(thinks?|thinking|remembers?|remembering|realizes?|realises?|realizing|wonders?|decides?|knows|feels? (that|like)|recalls?|we learn that|we understand)\b"
INTERPRET = r"\b(clearly|obviously|it'?s as if|we realize|we realise|it is clear|evidently)\b"
CLICHE = r"\b(all hell breaks loose|little (do|did) (they|he|she) know|a beat\b|time stands still|in the nick of time|out of nowhere|a single tear|blood runs cold|heart skips a beat|lets out a breath (she|he|they) didn't know)\b"
GREETING = r"^\s*(hi|hello|hey|good (morning|evening|afternoon)|how are you|how'?s it going|come in|sit down|take a seat|nice to (meet|see) you)\b"
FAREWELL = r"\b(goodbye|bye|see you (tomorrow|later|soon)|good ?night|take care)\b"
ON_NOSE = r"\b(i feel (so )?(angry|sad|happy|afraid|scared|lonely|hurt|betrayed)|i'?m (so )?(angry|sad|afraid|scared|lonely|hurt) because|you don'?t understand me|i love you because|what i'?m trying to say is)\b"
AS_YOU_KNOW = r"\b(as you know|as you'?re aware|remember when|you remember|like i (said|told you)|as i said)\b"
PASSIVE = r"\b(is|are|was|were|been|being) (\w+ed|taken|given|seen|done|made|shot|killed|found|left|held|thrown|written) by\b"
STARTS_TO = r"\b(begins? to|starts? to|proceeds? to|starting to|beginning to)\b"
WE_SEE = r"\bwe (see|hear|watch|notice|find|follow)\b"
PAST = r"\b(he|she|they|it|we|i) (was|were|had|walked|looked|turned|said|went|saw|came|ran|sat|stood|took|got|made|opened|closed|picked|grabbed|stared|smiled|nodded|shrugged|laughed)\b"
AGE = r"(\(\s*\d{1,2}s?\s*\)|\b\d{1,2}s?\b|\b(teen|twenties|thirties|forties|fifties|sixties|seventies|eighties|young|old|elderly|middle-aged|child|kid|baby|boy|girl|man|woman)\b)"
TIME_WORDS = ("DAY", "NIGHT", "MORNING", "EVENING", "AFTERNOON", "DAWN", "DUSK", "CONTINUOUS", "LATER", "MOMENTS LATER",
              "SAME", "SAME TIME", "SUNSET", "SUNRISE", "MIDNIGHT", "NOON", "MAGIC HOUR", "PRE-DAWN")
EXT_NAMES = {"V.O.", "O.S.", "O.C.", "CONT'D", "CONT’D", "PRE-LAP", "FILTERED", "INTO PHONE", "ON PHONE", "ON TV", "ON RADIO", "CONTINUING"}


def heading_parts(heading):
    """A scene heading's place and time: "INT. NORA'S KITCHEN - NIGHT" -> ("NORA'S KITCHEN", "NIGHT")."""
    h = re.sub(r"^\s*(INT\./EXT\.|INT/EXT|I/E\.?|INT\.|EXT\.|EST\.)\s*", "", (heading or "").strip(), flags=re.I)
    parts = [p.strip() for p in re.split(r"\s+[-–—]\s+", h)]
    if len(parts) > 1 and any(t in _norm(parts[-1]) for t in TIME_WORDS):
        return " - ".join(parts[:-1]), parts[-1]
    return h, ""


def _norm(s):
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", s) if unicodedata.category(c) != "Mn").upper()


def _lines_for(kind, text):
    x, w = scriptpdf.PLACE.get(kind, (1.5, 60))
    return len(scriptpdf.wrap([(c, frozenset()) for c in text], w))


def _layout(doc):
    """Each top-level line with its page (as printed, roughly), its scene number, kind and text."""
    rows, y, page, scene = [], 0, 1, 0
    for i, (kind, n) in enumerate(sf.blocks(doc)):
        if kind == "dual":
            text = " / ".join(sf.plain(x) for side in n for x in side)
            h = max(sum(_lines_for(x.get("type"), sf.plain(x)) for x in side) for side in n) + 1
            rows.append({"i": i, "kind": "dual", "text": text, "page": page, "scene": scene, "node": n})
        else:
            text = sf.plain(n)
            if kind == "scene_heading":
                scene += 1
            h = 0 if kind in sf.NEVER_PRINTED else _lines_for(kind, text) + (1 if kind in scriptpdf.BLANK_BEFORE else 0)
            rows.append({"i": i, "kind": kind, "text": text, "page": page, "scene": scene, "node": n, "lines": h})
        y += h
        while y > scriptpdf.BODY:
            y -= scriptpdf.BODY
            page += 1
        rows[-1]["page_end"] = page
    return rows, page


def _tip(out, rule, area, size, row, say, why, fix, source, key=""):
    tid = hashlib.sha1(f"{rule}|{key or (row or {}).get('text', '')[:60]}".encode()).hexdigest()[:10]
    out.append({"id": tid, "rule": rule, "area": area, "size": size, "page": (row or {}).get("page"), "scene": (row or {}).get("scene"),
                "at": (row or {}).get("i"), "say": say, "why": why, "fix": fix, "source": source})


def check(doc, settings=None):
    settings = settings or {}
    mode = settings.get("mode", "classical")
    ask = mode != "classical"
    rows, pages = _layout(doc)
    tips = []
    printed = [r for r in rows if r["kind"] not in sf.NEVER_PRINTED]

    # ---------- the speeches ----------
    speeches, cur = [], None
    for r in rows:
        k = r["kind"]
        if k == "character":
            cur = {"name": sf.cue_name(r["text"]), "cue": r["text"], "row": r, "lines": [], "parens": [], "scene": r["scene"], "page": r["page"]}
            speeches.append(cur)
        elif k == "dialogue" and cur:
            cur["lines"].append(r)
        elif k == "parenthetical" and cur:
            cur["parens"].append(r)
        elif k == "dual":
            for side in r["node"]:
                sp = None
                for x in side:
                    if x.get("type") == "character":
                        sp = {"name": sf.cue_name(sf.plain(x)), "cue": sf.plain(x), "row": r, "lines": [], "parens": [], "scene": r["scene"], "page": r["page"]}
                        speeches.append(sp)
                    elif sp and x.get("type") == "dialogue":
                        sp["lines"].append({**r, "text": sf.plain(x), "kind": "dialogue"})
                    elif sp and x.get("type") == "parenthetical":
                        sp["parens"].append({**r, "text": sf.plain(x)})
            cur = None
        else:
            cur = None
    names = Counter()
    for sp in speeches:
        if sp["name"]:
            names[sp["name"]] += 1
    first_line = {}
    for sp in speeches:
        first_line.setdefault(sp["name"], sp)
    last_line = {}
    for sp in speeches:
        last_line[sp["name"]] = sp

    scenes = [r for r in rows if r["kind"] == "scene_heading"]
    words_total = sum(len(r["text"].split()) for r in printed)

    # ---------- Structure ----------
    if words_total > 1500:
        if pages > 120:
            _tip(tips, "S1", "Structure", "big", None, f"The script runs about {pages} pages.",
                 "Many readers won't open a feature over 120 pages, and one page is roughly one minute on screen.",
                 "Look for the pages that don't turn anything: scenes that repeat a point, long arrivals and departures.",
                 "Industry practice; Syd Field (a page a minute)", key="len-long")
        elif pages >= 60 and pages < 85:
            _tip(tips, "S1", "Structure", "small", None, f"The script runs about {pages} pages.",
                 "Under about 85 pages a feature can read as thin.", "Check that every strand has room to land.",
                 "Coverage practice", key="len-short")
    if speeches and pages >= 15:
        lead, _ = names.most_common(1)[0]
        f = first_line[lead]
        cutoff = max(3, round(pages * 0.1))
        if f["page"] > cutoff:
            _tip(tips, "S3", "Structure", "big" if not ask else "small", f["row"],
                 f"{lead}, who speaks most, first speaks on p. {f['page']}." + (" Is that the plan?" if ask else ""),
                 "Readers attach to whoever we meet first. Field wants the main character on screen in the first ten pages.",
                 "If the late entrance is deliberate (a film about an absent man), make the first pages raise the question of him.",
                 "Syd Field; coverage practice", key=f"lead-{lead}")
    if pages >= 30:
        # Each target as its own book puts it, scaled from that book's page count to this script's.
        targets = [
            ("S2", 12, 110, "Blake Snyder (Save the Cat!) puts the catalyst, the event that knocks the main character's life off course, at p. 12 of a 110-page script",
             "Robert McKee (Story) wants the inciting incident within the first quarter."),
            ("S4", 25, 110, "Blake Snyder puts the break into Act Two, where the main character chooses to go into the new world, at p. 25; Syd Field (Screenplay) puts the first plot point at pp. 25–27 of 120",
             "It's the moment the story commits."),
            ("S5", 55, 110, "Blake Snyder puts the midpoint, a false victory or a false defeat that raises the stakes, at p. 55; Syd Field puts it at p. 60 of 120",
             "Kristin Thompson finds a major turn near the middle of most Hollywood films."),
            ("S6", 75, 110, "Blake Snyder puts All Is Lost, the lowest point, at p. 75 and the break into Act Three at p. 85; Syd Field puts the second plot point at pp. 85–90 of 120",
             "It's where the main character seems beaten."),
        ]
        for rule, at, of, what, more in targets:
            p = max(1, round(at * pages / of))
            if pages >= p:
                _tip(tips, rule, "Structure", "small", None,
                     f"Around p. {p} of your {pages} pages: {what}." + (" Does your film work this way? It needn't." if ask else " What happens on your p. " + str(p) + "?"),
                     more + " Readers feel this shape even when they can't name it.",
                     "Find the scene that does this job and see where it falls. If it falls much later or earlier, ask whether that's what you want.",
                     what.split(" (")[0].split(" puts")[0] + ("; Syd Field" if "Field" in what else ""), key=f"{rule}-{p}")
    if scenes and pages >= 20:
        last_heading = scenes[-1]
        tail = pages - last_heading["page"]
        if tail > max(8, pages * 0.12) and len(scenes) > 5:
            _tip(tips, "S7", "Structure", "small", last_heading, f"Your last scene alone runs {tail} pages ({round(100 * tail / pages)}% of the script).",
                 "Billy Wilder: build to the last event, then stop. An ending that keeps going after its big moment loses the audience.",
                 "Find the moment the story is decided. How much comes after it, and does each page of that change anything?", "Billy Wilder's tips", key="tail")

    # ---------- Scenes ----------
    scene_rows = defaultdict(list)
    for r in rows:
        if r["scene"]:
            scene_rows[r["scene"]].append(r)
    headings_seen = defaultdict(set)
    for s in scenes:
        body = scene_rows[s["scene"]]
        length = sum(r.get("lines", 0) for r in body) / scriptpdf.BODY
        if length > 4:
            eighths = round(length * 8)
            _tip(tips, "SC1", "Scenes", "big" if length > 6 else "small", s,
                 f"Scene {s['scene']} ({s['text'].strip() or 'no heading'}) runs about {eighths // 8} {eighths % 8}/8 pages." if eighths % 8 else f"Scene {s['scene']} runs about {eighths // 8} pages.",
                 "A long scene has to turn more than once, or the reader feels it stall.",
                 "Mark where it turns. If it turns once, cut to that and out.", "General practice; William Goldman (come in late, leave early)", key=f"len-{s['text']}")
        first_speech = next((r for r in body if r["kind"] == "dialogue"), None)
        if first_speech and re.search(GREETING, first_speech["text"], re.I):
            _tip(tips, "SC2", "Scenes", "small", first_speech, f"Scene {s['scene']} opens on a greeting: “{first_speech['text'][:60]}”.",
                 "Hellos, coffee and sitting down use up the scene's first seconds, when the audience is most awake, on nothing.",
                 "Start the scene later, on the first line that matters (“He'll be dead by Friday”). We'll assume they said hello.",
                 "William Goldman (come in late); John August", key=f"greet-{s['scene']}-{first_speech['text'][:30]}")
        dlg = [r for r in body if r["kind"] == "dialogue"]
        if len(dlg) >= 4 and re.search(FAREWELL, dlg[-1]["text"], re.I):
            _tip(tips, "SC3", "Scenes", "small", dlg[-1], f"Scene {s['scene']} ends on a goodbye: “{dlg[-1]['text'][:60]}”.",
                 "After the turn, the rest is wind-down.", "End on the line that turns the scene.", "William Goldman (leave early)", key=f"bye-{s['scene']}")
        # heading hygiene
        h = s["text"].strip()
        up = _norm(h)
        if not h:
            _tip(tips, "F8", "Format", "small", s, f"Scene {s['scene']} has no heading.", "Every scene needs a place and a time.", "Write INT. or EXT., the place, and DAY or NIGHT.", "Format convention", key=f"nohead-{s['scene']}")
            continue
        if not re.match(r"^(INT|EXT|EST|INT\./EXT|INT/EXT|I/E|EXT\./INT)\b", up):
            _tip(tips, "F8", "Format", "small", s, f"“{h}” has no INT. or EXT.", "Readers and schedulers read the heading first.", "Start it with INT., EXT. or INT./EXT. (a montage or series of shots may not need it).", "Format convention", key=f"noint-{h}")
        place = re.sub(r"^(INT\./EXT\.|INT/EXT|I/E\.?|INT\.|EXT\.|EST\.)\s*", "", up)
        parts = [p.strip() for p in re.split(r"\s+[-–—]\s+", place)]
        if len(parts) < 2 or not any(t in parts[-1] for t in TIME_WORDS):
            if not re.search(r"\b(MONTAGE|SERIES OF SHOTS|FLASHBACK|INTERCUT|DREAM)\b", up):
                _tip(tips, "F8", "Format", "small", s, f"“{h}” doesn't say when (DAY, NIGHT, CONTINUOUS, LATER…).", "The time tells the reader the light and the schedule.", "End the heading with “ - DAY”, “ - NIGHT” or similar.", "Format convention", key=f"notime-{h}")
        key = re.sub(r"[^A-Z0-9]", "", parts[0]) if parts else ""
        if key:
            headings_seen[key].add(parts[0])
    for key, spellings in headings_seen.items():
        if len(spellings) > 1:
            sp = sorted(spellings)
            _tip(tips, "SC10", "Scenes", "small", None, f"The same place is spelled more than one way: {', '.join(sp)}.", "Readers (and the schedule) will think they are different places.", "Pick one spelling.", "Format convention", key=f"spell-{key}")

    # ---------- Action ----------
    counts = Counter()
    for r in rows:
        if r["kind"] not in ("action", "general"):
            continue
        t = r["text"]
        if r.get("lines", 0) - 1 >= 5:
            _tip(tips, "A1", "Action", "small", r, f"An action paragraph runs {r['lines'] - 1} lines (p. {r['page']}): “{t[:50]}…”",
                 "Readers skim big blocks and miss what's in them.", "Break it at each new image or beat; keep paragraphs to three or four lines.",
                 "Reader practice; Karl Iglesias (vertical writing)", key=f"para-{t[:40]}")
        for rule, pat, name in (("A4", WE_SEE, "we see"), ("A5", CAMERA, "camera"), ("A8", UNFILMABLE, "unfilmable"), ("A9", STARTS_TO, "starts to"),
                                ("A11", INTERPRET, "interpret"), ("A12", CLICHE, "cliche"), ("A6", PASSIVE, "passive"), ("A3", PAST, "past")):
            for m in re.finditer(pat, t, re.I if rule != "A5" else 0):
                counts[rule] += 1
                if rule in ("A8", "A12", "A11") and counts[rule] <= 6:
                    say = {"A8": f"“{m.group(0)}” on p. {r['page']}: we can't film what someone {m.group(0).split()[0].rstrip('s')}s.",
                           "A12": f"“{m.group(0)}” on p. {r['page']} is a stock phrase.",
                           "A11": f"“{m.group(0)}” on p. {r['page']} tells the reader what to conclude."}[rule]
                    why = {"A8": "Only what can be seen and heard reaches the screen.", "A12": "Stock phrases make readers skim.",
                           "A11": "Let the audience add two and two (Wilder, after Lubitsch)."}[rule]
                    fix = {"A8": "Show it: a gesture, an object, a line someone says.", "A12": "Say the specific thing that happens.",
                           "A11": "Cut the word and trust the picture."}[rule]
                    src = {"A8": "Universal reader note; David Mamet (the silent-film test)", "A12": "Reader practice", "A11": "Billy Wilder; Ernst Lubitsch"}[rule]
                    _tip(tips, rule, "Action", "small", r, say, why, fix, src, key=f"{rule}-{t[:30]}-{m.start()}")
        for m in re.finditer(r"\b\w+ly\b", t):
            if m.group(0).lower() not in ("only", "early", "family", "reply", "rally", "belly", "holy", "ugly", "lonely", "lovely", "friendly", "fly", "july", "italy", "sally", "molly", "billy", "jelly", "bully", "supply", "apply", "daily", "silly", "likely", "elderly", "curly", "hilly", "jolly", "oily", "ally", "rely", "imply", "comply"):
                counts["A7"] += 1
        if "!!" in t:
            counts["F11"] += 1
    if counts["A4"] >= max(3, pages // 10):
        _tip(tips, "A4", "Action", "small", None, f"“We see / we hear” appears {counts['A4']} times.", "It puts a camera between the reader and the scene.", "Just show it: “A truck idles.” A few are fine.", "Reader advice (some professionals use it)", key="wesee")
    if counts["A5"] > max(4, pages // 8):
        _tip(tips, "A5", "Action", "big" if counts["A5"] > 15 else "small", None, f"{counts['A5']} camera directions (ANGLE ON, CLOSE ON, POV…).",
             "On a spec script they read as directing on paper.", "Keep only the ones the story needs; imply the rest by what you describe.", "Spec convention", key="camera")
    if counts["A7"] > max(10, pages // 2):
        _tip(tips, "A7", "Action", "small", None, f"{counts['A7']} words ending in -ly in the action.", "A weak verb plus an adverb (“walks slowly”) is slower than one strong verb.", "“Walks slowly” → “trudges”, “drifts”, “shuffles”.", "Karl Iglesias; style guides", key="adverbs")
    if counts["A9"] > 3:
        _tip(tips, "A9", "Action", "small", None, f"“Begins to / starts to” appears {counts['A9']} times.", "On screen things happen; they rarely start to.", "“She starts to run” → “She runs.”", "Style", key="startsto")
    if counts["A6"] > 3:
        _tip(tips, "A6", "Action", "small", None, f"{counts['A6']} passive sentences (“was taken by…”).", "Passive action drains force.", "Put the doer first.", "Style guides; Karl Iglesias (strong verbs)", key="passive")
    if counts["A3"] >= max(2, pages // 20):
        _tip(tips, "A3", "Action", "small", None, f"About {counts['A3']} past-tense verbs in the action (“she walked”).", "Screenplays happen now.", "“She walked” → “She walks.”", "Convention", key="past")
    if counts["F11"] > 2:
        _tip(tips, "F11", "Format", "small", None, f"“!!” appears {counts['F11']} times in the action.", "Readers find exclamation marks shouty.", "Let the words do it.", "Reader advice", key="bangs")

    # ---------- Dialogue ----------
    wry_total = 0
    for sp in speeches:
        text = " ".join(r["text"] for r in sp["lines"])
        n_lines = sum(_lines_for("dialogue", r["text"]) for r in sp["lines"])
        if n_lines >= 10:
            _tip(tips, "D1", "Dialogue", "big" if n_lines >= 16 else "small", sp["row"],
                 f"{sp['name']}'s speech on p. {sp['page']} runs {n_lines} lines.",
                 "Long speeches stop the scene unless something changes inside them.",
                 "Interrupt it once, or let it turn halfway. If it's an aria, earn it.", "Practice; McKee", key=f"long-{text[:40]}")
        for pat, rule, say, why, fix, src in (
                (ON_NOSE, "D2", "says the feeling out loud", "When people name their feelings, there's nothing left for the audience to read.", "Find the action or the evasion that shows it.", "Robert McKee (subtext)"),
                (AS_YOU_KNOW, "D3", "tells someone what they both know", "“As you know…” is information for the audience dressed as talk.", "Give it to someone who doesn't know, and needs it now; or cut it.", "David Mamet (no information scenes); Blake Snyder")):
            m = re.search(pat, text, re.I)
            if m:
                _tip(tips, rule, "Dialogue", "small", sp["row"], f"On p. {sp['page']}, {sp['name']} {say}: “{m.group(0)}”.", why, fix, src, key=f"{rule}-{text[:40]}")
        for p in sp["parens"]:
            wry_total += 1
            if _lines_for("parenthetical", p["text"]) > 2:
                _tip(tips, "D5", "Dialogue", "small", p, f"A long direction under {sp['name']} on p. {p['page']}: “({p['text'][:50]})”.",
                     "Directions under a name are for how a line is said; long ones are action in the wrong place.", "Move it to an action line.", "Format convention", key=f"wry-{p['text'][:30]}")
    if speeches and wry_total > max(6, pages * 1.2):
        _tip(tips, "D5", "Dialogue", "small", None, f"{wry_total} directions in brackets under names across {pages} pages.", "Readers and actors bristle at being told how to say every line.", "Keep the ones that change the meaning.", "Convention", key="wrylies")
    # names in direct address, per scene
    for scn, body in scene_rows.items():
        speakers = {sf.cue_name(r["text"]) for r in body if r["kind"] == "character"}
        said, speaker = Counter(), ""
        for r in body:
            if r["kind"] == "character":
                speaker = sf.cue_name(r["text"])
            elif r["kind"] == "dialogue":
                for name in speakers:
                    first = name.split()[0] if name else ""
                    if len(first) > 2 and name != speaker:
                        said[first] += len(re.findall(rf"\b{re.escape(_norm(first))}\b", _norm(r["text"])))
        for name, n in said.items():
            if n >= 4:
                row = next(r for r in body if r["kind"] == "scene_heading")
                _tip(tips, "D4", "Dialogue", "small", row, f"In scene {scn}, “{name.title()}” is said {n} times.", "People rarely say the name of the person in front of them.", "Cut most of them.", "Reader advice", key=f"names-{scn}-{name}")
        greet = sum(1 for r in body if r["kind"] == "dialogue" and re.search(GREETING, r["text"], re.I))
    # dialogue against action, in runs of pages
    by_page = defaultdict(lambda: [0, 0])
    for r in rows:
        if r["kind"] == "dialogue":
            by_page[r["page"]][0] += r.get("lines", 0)
        elif r["kind"] in ("action", "general"):
            by_page[r["page"]][1] += r.get("lines", 0)
    run = []
    for p in range(1, pages + 1):
        d, a = by_page[p]
        if d > 25 and a <= 3:
            run.append(p)
        else:
            if len(run) >= 4:
                _tip(tips, "D12", "Dialogue", "small", None, f"Pages {run[0]}–{run[-1]} are almost all talk.", "Pages of talking heads lose a reader's eye.", "Mamet's test: could this be told with the sound off? Add what we see.", "David Mamet", key=f"talk-{run[0]}")
            run = []

    # ---------- Characters ----------
    lowered = {}
    for r in rows:
        if r["kind"] in ("action", "general"):
            for m in re.finditer(r"\b([A-Z][A-Z'’\-]{1,}(?: [A-Z][A-Z'’\-]+)?)\b", r["text"]):
                lowered.setdefault(m.group(1), r)
    seen_names = sorted(names)
    for name in seen_names:
        if names[name] < 3:
            continue
        first_word = name.split()[0]
        intro = lowered.get(name) or lowered.get(first_word)
        fs = first_line[name]
        if not intro or intro["i"] > fs["row"]["i"]:
            _tip(tips, "CH1", "Characters", "small", fs["row"], f"{name} speaks on p. {fs['page']} without being introduced in capitals in the action first.",
                 "Readers use the capitals to log a new person.", f"Introduce {name.title()} in an action line: “{name} (40s), …”.", "Format convention", key=f"intro-{name}")
        elif not re.search(AGE, intro["text"], re.I):
            _tip(tips, "CH2", "Characters", "small", intro, f"{name}'s introduction gives no age or quick handle.",
                 "One line of who they are lets a reader cast them in their head.", "Add an age (or range) and an attitude: “ROSE (40s), forgives nothing.”", "Reader convention", key=f"age-{name}")
    early = [n for n in seen_names if first_line[n]["page"] <= 10]
    if len(early) > 8:
        _tip(tips, "CH3", "Characters", "small", None, f"{len(early)} speaking characters in the first ten pages.", "Readers can hold only a few new names at once.", "Which three must we remember? Give the others job titles.", "Coverage practice", key="early-names")
    if len(names) > 30:
        _tip(tips, "CH3", "Characters", "small", None, f"{len(names)} speaking parts.", "Many speaking parts blur together (and cost money).", "Merge the small ones.", "Coverage practice", key="many-names")
    plain_names = {}
    for name in seen_names:
        plain_names.setdefault(re.sub(r"[^A-Z0-9]", "", _norm(name)), []).append(name)
    for k, vs in plain_names.items():
        if len(vs) > 1:
            _tip(tips, "CH10", "Characters", "small", None, f"One person under two names? {', '.join(vs)}.", "Readers will count two people.", "Pick one spelling for the name above the speech.", "Format convention", key=f"twonames-{k}")
    initials = defaultdict(list)
    for name in seen_names:
        if names[name] >= 5:
            initials[name[:2]].append(name)
    for k, vs in initials.items():
        if len(vs) > 1 and len(k) == 2:
            _tip(tips, "CH4", "Characters", "small", None, f"Names that look alike: {', '.join(vs)}.", "Similar names make readers stop and check who's who.", "Change one so they start differently.", "Reader advice", key=f"alike-{k}")
    if pages >= 30:
        for name in seen_names:
            sp = last_line[name]
            if names[name] >= 8 and sp["page"] < pages * 0.4:
                _tip(tips, "CH5", "Characters", "small", sp["row"], f"{name} has {names[name]} speeches, and the last is on p. {sp['page']}.",
                     "Readers will ask what happened to them.", "Bring them back, or say where they went.", "Linda Seger (paying off subplots)", key=f"gone-{name}")

    # ---------- Format ----------
    transitions = [r for r in rows if r["kind"] == "transition"]
    cuts = [r for r in transitions if re.match(r"^\s*CUT TO:?\s*$", r["text"], re.I)]
    if len(cuts) > max(5, len(scenes) // 4):
        _tip(tips, "F5", "Format", "small", None, f"{len(cuts)} plain “CUT TO:”s.", "Every new scene heading already means a cut.", "Keep only the transitions that mean something (MATCH CUT, SMASH CUT, the last FADE OUT).", "Spec convention", key="cuts")
    for sp in speeches:
        if not sp["lines"] and sp["row"]["kind"] == "character":
            _tip(tips, "F9", "Format", "small", sp["row"], f"“{sp['cue']}” on p. {sp['page']} has no speech under it.", "A name with nothing to say reads as a mistake.", "Write the line, or make the name an action line.", "Format convention", key=f"empty-{sp['row']['i']}")
        cue = sp["cue"].upper()
        for ext in re.findall(r"\(([^)]*)\)", cue):
            e = ext.strip()
            if e and e not in EXT_NAMES and not re.match(r"^(CONT|V\.?O|O\.?S|O\.?C)", e):
                continue
    prev_scene = {}
    for sp in speeches:
        if "CONT'D" in sp["cue"].upper() or "CONT’D" in sp["cue"].upper():
            if prev_scene.get(sp["name"]) != sp["scene"]:
                _tip(tips, "F4", "Format", "small", sp["row"], f"{sp['name']} (CONT'D) on p. {sp['page']} follows no earlier speech of theirs in that scene.",
                     "CONT'D means the same person goes on speaking in the same scene.", "Take the (CONT'D) off; the app adds it for you when it's needed.", "Convention (Final Draft default)", key=f"contd-{sp['row']['i']}")
        prev_scene[sp["name"]] = sp["scene"]

    # ---------- the order: big first, by area; the dismissed ones out; one note for a rule that keeps firing ----------
    dismissed = set(settings.get("dismissed") or [])
    shown = _group([t for t in tips if t["id"] not in dismissed])
    shown.sort(key=lambda t: (t["size"] != "big", AREAS.index(t["area"]), t["page"] or 0))
    stats = _stats(rows, speeches, scenes, pages, words_total)
    return {"tips": shown, "dismissed": len(tips) - len(shown), "stats": stats, "mode": mode}


GROUP_SAY = {
    "F8": "{n} gaps in the scene headings: INT./EXT. or the time of day missing.",
    "A1": "{n} action paragraphs run five lines or more.",
    "A8": "{n} lines describe what can't be filmed (thinks, remembers, realizes…).",
    "SC2": "{n} scenes open on a greeting.",
    "SC3": "{n} scenes end on a goodbye.",
    "D1": "{n} speeches run ten lines or more.",
    "D2": "{n} speeches say the feeling out loud.",
    "D5": "{n} long directions under names.",
    "CH1": "{n} characters speak before they're introduced in capitals.",
    "CH2": "{n} character introductions give no age or handle.",
    "F9": "{n} names have no speech under them.",
    "F4": "{n} (CONT'D)s that don't follow the same person in the same scene.",
    "SC1": "{n} scenes run over four pages.",
}


def _group(tips):
    """A rule that fires more than three times becomes one note listing each place (so a rough draft isn't buried)."""
    by = defaultdict(list)
    for t in tips:
        by[t["rule"]].append(t)
    out = []
    for rule, ts in by.items():
        if len(ts) > 3 and rule in GROUP_SAY:
            first = ts[0]
            out.append({**first, "id": "g-" + rule, "say": GROUP_SAY[rule].format(n=len(ts)), "size": "big" if any(t["size"] == "big" for t in ts) else first["size"],
                        "items": [{"id": t["id"], "page": t["page"], "at": t["at"], "say": t["say"]} for t in ts]})
        else:
            out.extend(ts)
    return out


def _stats(rows, speeches, scenes, pages, words_total):
    per = Counter(sp["name"] for sp in speeches if sp["name"])
    words = Counter()
    for sp in speeches:
        words[sp["name"]] += sum(len(r["text"].split()) for r in sp["lines"])
    ie = Counter()
    dn = Counter()
    for s in scenes:
        up = _norm(s["text"])
        ie["INT./EXT." if re.match(r"^(INT\./EXT|INT/EXT|I/E)", up) else "INT." if up.startswith("INT") else "EXT." if up.startswith("EXT") else "Other"] += 1
        t = re.split(r"\s+[-–—]\s+", up)[-1] if " - " in up or "–" in up or "—" in up else ""
        dn["NIGHT" if "NIGHT" in t else "DAY" if t and any(w in t for w in ("DAY", "MORNING", "AFTERNOON", "DAWN", "NOON")) else "Other"] += 1
    lengths = []
    rows_by_scene = defaultdict(int)
    for r in rows:
        rows_by_scene[r["scene"]] += r.get("lines", 0)
    for s in scenes:
        lengths.append({"n": s["scene"], "heading": s["text"], "eighths": max(1, round(rows_by_scene[s["scene"]] / scriptpdf.BODY * 8)), "at": s["i"]})
    return {
        "pages": pages, "scenes": len(scenes), "words": words_total, "minutes": pages,
        "characters": [{"name": n, "speeches": c, "words": words[n], "first_page": next(sp["page"] for sp in speeches if sp["name"] == n)} for n, c in per.most_common()],
        "int_ext": dict(ie), "day_night": dict(dn),
        "longest": sorted(lengths, key=lambda x: -x["eighths"])[:5],
        "dialogue_share": round(100 * sum(r.get("lines", 0) for r in rows if r["kind"] == "dialogue") / max(1, sum(r.get("lines", 0) for r in rows))),
    }
