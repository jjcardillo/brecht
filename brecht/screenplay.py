"""The script. Each draft is one editor document in 00_HUB/script/<draft>.json, and 00_HUB/script/current.json
says which draft is current. Nothing writes to the script except the writer's own saves.

(A scene heading may carry `cards` and `pulled` attributes: links to scene cards made in another app. Brecht keeps
them as they are.)"""

import gzip
import json
import re
import threading
from datetime import datetime, timedelta

from . import hub



def _dir(pid):
    d = hub.hub(pid) / "script"
    d.mkdir(exist_ok=True)
    return d


def drafts(pid):
    out = []
    for f in sorted(_dir(pid).glob("draft-*.json")):  # goals.json, side.json and current.json aren't drafts
        d = hub.read_json(f, {})
        out.append({"id": f.stem, "name": d.get("name", f.stem), "saved": d.get("saved", ""), "made": d.get("made", "")})
    return sorted(out, key=lambda d: d["made"])


def current(pid):
    cur = hub.read_json(_dir(pid) / "current.json", {}).get("current", "")
    ids = [d["id"] for d in drafts(pid)]
    return cur if cur in ids else (ids[-1] if ids else "")


def load(pid, draft=""):
    draft = draft or current(pid)
    if not draft:
        return None
    _check(draft)
    d = hub.read_json(_dir(pid) / f"{draft}.json", None)
    if d is None and draft != current(pid):
        raise ValueError("No such draft.")
    return d and {**d, "id": draft}


def _check(draft):
    if not re.fullmatch(r"draft-\d+", draft):
        raise ValueError("No such draft.")


def new_draft(pid, doc, started=False):
    """A new draft (Draft 1, Draft 2…) holding `doc`; it becomes the current one."""
    n = max([int(d["id"].split("-")[1]) for d in drafts(pid)] or [0]) + 1
    draft = f"draft-{n}"
    data = {"name": f"Draft {n}", "made": hub.stamp(), "saved": hub.stamp(), "started": started, "doc": doc}
    hub.write_json(_dir(pid) / f"{draft}.json", data)
    hub.write_json(_dir(pid) / "current.json", {"current": draft})
    keep_version(pid, draft, doc, None, "The draft began", force=True)
    return {**data, "id": draft}


class Conflict(Exception):
    """The draft was saved from somewhere else (another window) since this copy was read."""

    def __init__(self, data):
        super().__init__("This draft was changed somewhere else.")
        self.data = data


_saving = threading.Lock()


def save(pid, draft, doc, title_page=None, why="", force=False, undo_reorder=None, clear_undo=False, base_rev=None):
    """Save a draft. A version goes into its history too: when `force` (the writer pressed Save, or pulled or moved
    something), or when the last version is 10 minutes old; never twice the same.

    Every save counts up the draft's `rev`. A page sends the rev it read (`base_rev`); if the draft has been saved since
    from another window, the save is refused (Conflict) rather than written over the newer work."""
    with _saving:
        return _save(pid, draft, doc, title_page, why, force, undo_reorder, clear_undo, base_rev)


def _save(pid, draft, doc, title_page, why, force, undo_reorder, clear_undo, base_rev):
    _check(draft)
    path = _dir(pid) / f"{draft}.json"
    data = hub.read_json(path, None)
    if data is None:
        raise ValueError("No such draft.")
    if base_rev is not None and int(base_rev) != int(data.get("rev", 0)):
        raise Conflict(data)
    data["rev"] = int(data.get("rev", 0)) + 1
    keep_version(pid, draft, doc, title_page if title_page is not None else data.get("title_page"), why or "Saved as you wrote", force)
    tidy(pid)
    data.update(doc=doc, saved=hub.stamp())
    if title_page is not None:
        data["title_page"] = title_page
    if undo_reorder is not None:
        data["undo_reorder"] = {"at": hub.stamp(), "doc": undo_reorder}  # survives a reload until undone or replaced
    if clear_undo:
        data.pop("undo_reorder", None)
    hub.write_json(path, data)
    hub.write_json(_dir(pid) / "current.json", {"current": draft})
    return {**data, "id": draft}


def set_current(pid, draft):
    _check(draft)
    if not (_dir(pid) / f"{draft}.json").exists():
        raise ValueError("No such draft.")
    hub.write_json(_dir(pid) / "current.json", {"current": draft})


def _text(node):
    return "".join(x.get("text", "") if x.get("type") == "text" else _text(x) for x in node.get("content", []) or [])


def _lines(doc):
    """The script's lines in order, with two speeches side by side opened up into their lines (left, then right)."""
    for node in (doc or {}).get("content", []) or []:
        if node.get("type") == "dual":
            for speech in node.get("content", []) or []:
                yield from speech.get("content", []) or []
        else:
            yield node


def cue_name(text):
    """A character cue without its extension: "Ana (V.O.)" -> "ANA"."""
    return re.sub(r"\s*\(.*$", "", text).strip().upper()


def scenes_in(doc):
    """The scenes of a script document: heading text, card ids, snapshots, speakers and speech counts."""
    out = []
    for node in _lines(doc):
        t = node.get("type")
        if t == "scene_heading":
            a = node.get("attrs") or {}
            out.append({"n": len(out) + 1, "heading": _text(node), "cards": list(a.get("cards") or []),
                        "pulled": a.get("pulled") or {}, "speakers": {}})
        elif t == "character" and out:
            name = cue_name(_text(node))
            if name:
                out[-1]["speakers"][name] = out[-1]["speakers"].get(name, 0) + 1
    return out


def goals(pid):
    """Writing goals: words a day, a total and a deadline, and the word count each day started with."""
    return hub.read_json(_dir(pid) / "goals.json", {"daily": 1000, "total": 0, "deadline": "", "days": {}})


def save_goals(pid, g):
    out = {**goals(pid), **{k: g[k] for k in ("daily", "total", "deadline", "days") if k in g}}
    hub.write_json(_dir(pid) / "goals.json", out)
    return out


def side(pid):
    """What the writer keeps beside the script: sticky notes, and things brought in from the rest of the project
    (sticky notes and photos). Copies to look at; the script isn't touched."""
    return hub.read_json(_dir(pid) / "side.json", {"items": []})


def save_side(pid, items):
    hub.write_json(_dir(pid) / "side.json", {"items": items})


# ---------- history: past versions of each draft ----------
# 00_HUB/script/history/<draft>/<YYYYMMDD-HHMMSS>.json: {at, why, words, scenes, doc, title_page}. Kept so the writer
# can read any past version and go back to it, the way writing tools keep a history; going back keeps the version
# it replaces first, so it can be undone too.
EVERY = timedelta(minutes=10)


def _hist(pid, draft):
    _check(draft)
    return _dir(pid) / "history" / draft


def words(doc):
    return sum(len(_text(n).split()) for n in _lines(doc) if n.get("type") != "note")


def keep_version(pid, draft, doc, title_page, why, force=False):
    folder = _hist(pid, draft)
    folder.mkdir(parents=True, exist_ok=True)
    files = sorted(folder.glob("*.json"))
    if files:
        last = hub.read_json(files[-1], {})
        if last.get("doc") == doc and last.get("title_page") == title_page:
            return None
        if not force and datetime.now() - datetime.fromisoformat(last.get("at", "2000-01-01T00:00:00")) < EVERY:
            return None
    now = datetime.now()
    name = now.strftime("%Y%m%d-%H%M%S")
    hub.write_json(folder / f"{name}.json", {"at": now.isoformat(timespec="seconds"), "why": why, "words": words(doc),
                                             "scenes": len(scenes_in(doc)), "doc": doc, "title_page": title_page})
    return name


def history(pid, draft, older=False):
    """The draft's versions, newest first: those kept in the app, or (older=True) those moved to the archive."""
    out = []
    if older:
        index = _older_index(pid)
        return [dict(v, id=k) for k, v in sorted(index.get(draft, {}).items(), reverse=True)]
    for f in sorted(_hist(pid, draft).glob("*.json"), reverse=True):
        v = hub.read_json(f, {})
        out.append({"id": f.stem, "at": v.get("at", ""), "why": v.get("why", ""), "words": v.get("words", 0), "scenes": v.get("scenes", 0)})
    return out


def version(pid, draft, vid):
    if not re.fullmatch(r"\d{8}-\d{6}", vid):
        raise ValueError("No such version.")
    v = hub.read_json(_hist(pid, draft) / f"{vid}.json", None)
    if v is None:
        gz = _older_dir(pid) / draft / f"{vid}.json.gz"
        if gz.exists():
            v = json.loads(gzip.decompress(gz.read_bytes()))
    if v is None:
        raise ValueError("No such version.")
    return v


# ---------- older versions: moved out of the app, kept on this Mac ----------
# Versions older than 30 days leave 00_HUB (and so GitHub) for the project's 06_DRAFTS/_SUPERSEDED/script_versions/
# (the project's rule: old generations go to _SUPERSEDED/, nothing is deleted, each archive has a 00_INDEX.md).
# Each is gzipped; the folder ignores itself in git, so it stays on this Mac only. History still lists and opens them.
KEEP_IN_APP = timedelta(days=30)
_last_tidy = {}


def _older_dir(pid):
    return hub.project_path(pid) / "06_DRAFTS" / "_SUPERSEDED" / "script_versions"


def _older_index(pid):
    return hub.read_json(_older_dir(pid) / "index.json", {})


def tidy(pid, force=False):
    """Move versions older than 30 days to the archive. At most once an hour unless forced. Returns how many moved."""
    now = datetime.now()
    if not force and now - _last_tidy.get(pid, datetime.min) < timedelta(hours=1):
        return 0
    _last_tidy[pid] = now
    root, moved = _dir(pid) / "history", 0
    if not root.exists():
        return 0
    out = _older_dir(pid)
    index = _older_index(pid)
    for f in sorted(root.glob("draft-*/*.json")):
        v = hub.read_json(f, {})
        try:
            at = datetime.fromisoformat(v.get("at", ""))
        except ValueError:
            continue
        if now - at < KEEP_IN_APP:
            continue
        draft = f.parent.name
        (out / draft).mkdir(parents=True, exist_ok=True)
        (out / draft / f"{f.stem}.json.gz").write_bytes(gzip.compress(f.read_bytes()))
        index.setdefault(draft, {})[f.stem] = {"at": v.get("at", ""), "why": v.get("why", ""), "words": v.get("words", 0), "scenes": v.get("scenes", 0)}
        f.unlink()
        moved += 1
    if moved:
        names = {d["id"]: d["name"] for d in drafts(pid)}
        (out / ".gitignore").write_text("# Older script versions stay on this Mac only (moved here by Brecht).\n*\n")
        hub.write_json(out / "index.json", index)
        rows = [f"| {datetime.fromisoformat(v['at']):%Y-%m-%d %H:%M} | {names.get(d, d)} | {v['words']} | {v['why']} | {d}/{k}.json.gz |"
                for d, vs in sorted(index.items()) for k, v in sorted(vs.items())]
        (out / "00_INDEX.md").write_text("# Older versions of the script\n\nKept by Brecht: versions more than 30 days old leave the "
                                         "app and wait here, compressed, on this Mac only (not on GitHub). The app's History window still "
                                         "lists them, and can open any of them or go back to it. Nothing here is deleted.\n\n"
                                         "| When | Draft | Words | Why it was kept | File |\n|---|---|---|---|---|\n" + "\n".join(rows) + "\n")
    return moved


def go_back(pid, draft, vid):
    """Make a past version the draft again, keeping what it replaces as a version first."""
    v = version(pid, draft, vid)
    data = hub.read_json(_dir(pid) / f"{draft}.json", {})
    when = datetime.fromisoformat(v["at"]).strftime("%-d %b %H:%M")
    keep_version(pid, draft, data.get("doc"), data.get("title_page"), f"Before going back to {when}", force=True)
    d = save(pid, draft, v["doc"], v.get("title_page") or {}, f"Went back to the version of {when}", force=True)
    return d, when


# ---------- the script's settings: how it prints, how Tips reads it ----------
# 00_HUB/script/settings.json: page ("letter" | "a4"), scene_numbers (print them), contd (add (CONT'D) when the same
# person speaks again in a scene), mode (how Tips reads the structure: "classical" | "art" | "ensemble" | "nonlinear"),
# dismissed (tips marked "noted, intentional"), languages (the language marks offered in the toolbar).
SETTINGS = {"page": "letter", "scene_numbers": False, "contd": True, "mode": "classical", "dismissed": [], "languages": None}


def settings(pid):
    s = {**SETTINGS, **hub.read_json(_dir(pid) / "settings.json", {})}
    if s["languages"] is None:
        # Language marks (a speech "in Spanish", a scene played in Basque) show once the script uses them, or the
        # writer adds them in the settings.
        d = load(pid)
        text = json.dumps((d or {}).get("doc", {})).lower()
        s["languages"] = ["Spanish", "Basque"] if ("in spanish" in text or "in basque" in text) else []
    return s


CHECK = {
    "page": lambda v: v in ("letter", "a4"),
    "scene_numbers": lambda v: isinstance(v, bool),
    "contd": lambda v: isinstance(v, bool),
    "mode": lambda v: v in ("classical", "art", "ensemble", "nonlinear"),
    "dismissed": lambda v: isinstance(v, list) and all(isinstance(x, str) and len(x) < 40 for x in v) and len(v) < 5000,
    "languages": lambda v: isinstance(v, list) and all(isinstance(x, str) and 0 < len(x) < 40 for x in v) and len(v) < 50,
}


def save_settings(pid, changes):
    bad = [k for k, v in changes.items() if k in CHECK and not CHECK[k](v)]
    if bad:
        raise ValueError(f"Not a setting the script knows: {', '.join(bad)}.")
    s = {**hub.read_json(_dir(pid) / "settings.json", {}), **{k: v for k, v in changes.items() if k in SETTINGS}}
    hub.write_json(_dir(pid) / "settings.json", s)
    return settings(pid)
