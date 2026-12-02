"""Notes on the script (24 Nov 2026): post-its beside the page, written by the writer and by collaborators. A note
sits on some words (highlighted in its writer's colour), on a whole scene, or on the whole draft. Anyone can reply under
it; it can be marked Done, Dismissed, or kept for the Next draft (it then opens again in the next draft made). Nothing is
ever deleted: Done and Dismissed notes stay, under their own filter.

The words a note sits on carry a mark in the script itself (`comment`, with the note's id), so the highlight moves with
the words as the script is edited. The notes live in 00_HUB/script/notes.json:
  {"notes": [{id, draft, author, at, on: "words" | "scene" | "draft", quote, text, status: "open" | "done" |
              "dismissed" | "next", status_by, status_at, replies: [{author, at, text}], carried_from}]}"""

import uuid

from . import hub

STATUSES = ("open", "done", "dismissed", "next")
ON = ("words", "scene", "draft")


def _path(pid):
    d = hub.hub(pid) / "script"
    d.mkdir(exist_ok=True)
    return d / "notes.json"


def load(pid):
    return hub.read_json(_path(pid), {"notes": []})


def _save(pid, data):
    hub.write_json(_path(pid), data)


def for_draft(pid, draft):
    return [n for n in load(pid)["notes"] if n.get("draft") == draft]


def _find(data, nid):
    for n in data["notes"]:
        if n["id"] == nid:
            return n
    raise ValueError("No such note.")


def add(pid, draft, author, text, on="words", quote="", nid=""):
    text = (text or "").strip()
    if on not in ON:
        raise ValueError("A note sits on some words, a scene or the whole draft.")
    data = load(pid)
    nid = nid or "n" + uuid.uuid4().hex[:10]
    if any(n["id"] == nid for n in data["notes"]):
        raise ValueError("That note is already there.")
    note = {"id": nid, "draft": draft, "author": author, "at": hub.stamp(), "on": on, "quote": (quote or "")[:400],
            "text": text[:5000], "status": "open", "replies": []}
    data["notes"].append(note)
    _save(pid, data)
    return note


def reply(pid, nid, author, text):
    text = (text or "").strip()
    if not text:
        raise ValueError("Write the reply first.")
    data = load(pid)
    n = _find(data, nid)
    n["replies"].append({"author": author, "at": hub.stamp(), "text": text[:5000]})
    _save(pid, data)
    return n


def change(pid, nid, author, status=None, text=None):
    """Mark a note open, done, dismissed or for the next draft; or change its words (its own writer only)."""
    data = load(pid)
    n = _find(data, nid)
    if status is not None:
        if status not in STATUSES:
            raise ValueError("A note is open, done, dismissed or kept for the next draft.")
        n.update(status=status, status_by=author, status_at=hub.stamp())
    if text is not None:
        if n["author"] != author:
            raise ValueError("Only the person who wrote a note can change its words. Reply to it instead.")
        n["text"] = text.strip()[:5000]
        n["edited_at"] = hub.stamp()
    _save(pid, data)
    return n


def carry(pid, old_draft, new_draft):
    """A new draft was made from `old_draft`: its open notes, and those kept for the next draft, come with it, open
    (24 Nov 2026). The old draft keeps them too, marked as carried. Returns how many were carried."""
    data = load(pid)
    moved = 0
    for n in list(data["notes"]):
        if n.get("draft") == old_draft and n.get("status") in ("open", "next") and not n.get("carried_to"):
            copy = {**n, "id": "n" + uuid.uuid4().hex[:10], "draft": new_draft, "status": "open", "carried_from": n["id"],
                    "replies": list(n.get("replies", []))}
            data["notes"].append(copy)
            n["carried_to"] = copy["id"]
            moved += 1
    if moved:
        _save(pid, data)
    return moved, {n["carried_from"]: n["id"] for n in data["notes"] if n.get("draft") == new_draft and n.get("carried_from")}


def rename_marks(doc, ids):
    """The new draft's copy of the script, with each carried note's mark pointing at its new id."""
    def walk(node):
        for m in node.get("marks", []) or []:
            if m.get("type") == "comment" and (m.get("attrs") or {}).get("id") in ids:
                m["attrs"] = {**m["attrs"], "id": ids[m["attrs"]["id"]]}
        for c in node.get("content", []) or []:
            walk(c)
        a = node.get("attrs") or {}
        if node.get("type") == "scene_heading" and a.get("note") in ids:
            a["note"] = ids[a["note"]]
    walk(doc)
    return doc
