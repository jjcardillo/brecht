"""For Claude: the list of work the app hands to Claude (6 Nov 2026: no API key; the Claude Code route is the main
way). A button that needs Claude adds a request here instead of copying text; a Claude Code chat opened in the
app's folder is told "Do the For Claude list", works through it (prompts/script_notes.md says how) and writes each
answer back here. The list lives in the project (00_HUB/for_claude.json), so a fresh chat can
pick it up whenever the old one gets long.

A request: {id, at, kind, title, request, target, status: "waiting" | "done" | "taken back", own_chat, answer,
answered_at}. `own_chat` marks a job too heavy for the shared chat (reading a whole book): it is listed, not done there."""

import uuid

from . import hub

HEAVY = {"book"}  # kinds that need a chat of their own


def _path(pid):
    return hub.hub(pid) / "for_claude.json"


def load(pid):
    return hub.read_json(_path(pid), {"requests": []})


def add(pid, kind, title, request, target=None):
    data = load(pid)
    item = {"id": "c" + uuid.uuid4().hex[:10], "at": hub.stamp(), "kind": kind, "title": title, "request": request,
            "target": target or {}, "status": "waiting", "own_chat": kind in HEAVY}
    data["requests"].append(item)
    hub.write_json(_path(pid), data)
    hub.commit(pid, f"For Claude: {title}")
    return item


def take_back(pid, rid):
    data = load(pid)
    for r in data["requests"]:
        if r["id"] == rid and r["status"] == "waiting":
            r["status"] = "taken back"
            hub.write_json(_path(pid), data)
            hub.commit(pid, f"For Claude: took back {r['title']}")
            return r
    raise ValueError("No such waiting request.")
