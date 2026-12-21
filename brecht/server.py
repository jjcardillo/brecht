"""Brecht: a screenwriting app. One page, the script, for one project at a time; everything saves into the
project's own folder (00_HUB/script/) and its git history."""

import re
import subprocess
import time
import urllib.parse
import uuid
from pathlib import Path
from xml.etree.ElementTree import ParseError as ET_ERROR

from fastapi import FastAPI, File, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel

from . import auth, forclaude, hub, methods, screenplay, scriptcheck, scriptformat, scriptnotes, scriptpdf

app = FastAPI(title="Brecht")
STATIC = Path(__file__).parent / "static"
app.mount("/static", StaticFiles(directory=STATIC), name="static")


@app.middleware("http")
async def no_stale_pages(request, call_next):
    # Always serve the latest app code after an update.
    response = await call_next(request)
    if request.url.path == "/" or request.url.path.startswith("/static"):
        response.headers["Cache-Control"] = "no-cache"
    return response


# ---------- who's signed in ----------
# Every page and request needs a signed-in user, except signing in and accepting an invite.
OPEN_PATHS = ("/login", "/api/login", "/invite/", "/api/invite", "/favicon.ico", "/static/style.css", "/static/looks.css",
              "/static/vendor/fonts/", "/api/setup")
OWNER_ONLY = ("/api/projects/new", "/api/admin/")
FAILED = {}  # sign-in attempts by address, to slow down guessing


def _project_of(path):
    """The project a request is about: /api/p/<pid>/… -> its folder."""
    parts = path.split("/")
    if len(parts) > 3 and parts[1] == "api" and parts[2] == "p" and parts[3].isdigit():
        try:
            return hub.project_path(int(parts[3]))
        except (IndexError, KeyError):
            return None
    return None


@app.middleware("http")
async def signed_in(request, call_next):
    path = request.url.path
    if not path.startswith(OPEN_PATHS):
        u = auth.session_user(request.cookies.get(auth.COOKIE))
        # On this Mac itself it is always the owner (JJ, 20 Dec 2026): no sign-in. Through a tunnel, sign in as before.
        if not u and on_this_mac(request):
            u = auth.owner()
        if not u:
            if path.startswith("/api/"):
                return JSONResponse({"detail": "Please sign in."}, status_code=401)
            return RedirectResponse("/login")
        project = _project_of(path)
        if project is not None and not auth.may_open(u, project):
            return JSONResponse({"detail": "That script isn't shared with you."}, status_code=403)
        if path.startswith(OWNER_ONLY) and u["role"] != "owner":
            return JSONResponse({"detail": "Only the owner can do that."}, status_code=403)
        request.state.user = u
    return await call_next(request)


@app.get("/login")
def login_page(request: Request):
    # On this Mac there is nothing to sign in to.
    if on_this_mac(request) and auth.owner():
        return RedirectResponse("/")
    return FileResponse(STATIC / "login.html")


@app.get("/invite/{token}")
def invite_page(token: str):
    return FileResponse(STATIC / "login.html")  # the same page, in its "join" mode


class Login(BaseModel):
    name: str
    password: str


def _client(request):
    return request.headers.get("cf-connecting-ip") or (request.client.host if request.client else "?")


@app.post("/api/login")
def do_login(body: Login, request: Request):
    ip = _client(request)
    recent = [t for t in FAILED.get(ip, []) if t > time.time() - 900]
    if len(recent) >= 8:
        raise HTTPException(429, "Too many tries. Wait 15 minutes and try again.")
    if not auth.has_owner():
        raise HTTPException(400, "Brecht has no owner account yet. On the Mac, run: uv run python -m brecht.auth owner <your name>")
    u = auth.login(body.name.strip(), body.password)
    if not u:
        FAILED[ip] = recent + [time.time()]
        raise HTTPException(401, "That name and password don't match.")
    FAILED.pop(ip, None)
    resp = JSONResponse({"name": u["name"], "role": u["role"]})
    secure = request.headers.get("x-forwarded-proto") == "https" or request.url.scheme == "https"
    resp.set_cookie(auth.COOKIE, auth.make_session(u["name"]), max_age=auth.SESSION_DAYS * 86400,
                    httponly=True, samesite="lax", secure=secure)
    return resp


def on_this_mac(request):
    """A request made on this Mac itself, not through a tunnel."""
    host = request.client.host if request.client else ""
    return host in ("127.0.0.1", "::1") and not any(h in request.headers for h in ("cf-connecting-ip", "cf-ray", "x-forwarded-for"))


@app.get("/api/setup")
def setup_status(request: Request):
    return {"needs_owner": not auth.has_owner(), "here": on_this_mac(request)}


@app.post("/api/setup")
def setup_owner(body: Login, request: Request):
    """The very first account, the owner's: only while there is none, and only on this Mac."""
    if auth.has_owner():
        raise HTTPException(400, "The owner account already exists. Sign in instead.")
    if not on_this_mac(request):
        raise HTTPException(403, "The owner account can only be created on the Mac Brecht runs on.")
    if not body.name.strip() or len(body.password) < 10:
        raise HTTPException(400, "Give a name and a password of at least 10 characters.")
    data = auth.load()
    data["users"].insert(0, {"name": body.name.strip(), "role": "owner", "pw": auth.hash_password(body.password),
                             "added": int(time.time())})
    auth.save(data)
    return do_login(body, request)


@app.post("/api/logout")
def do_logout():
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(auth.COOKIE)
    return resp


class Accept(BaseModel):
    token: str
    password: str


@app.post("/api/invite")
def accept_invite(body: Accept):
    try:
        name = auth.accept(body.token, body.password)
    except ValueError as e:
        raise HTTPException(400, str(e))
    return {"name": name}


@app.get("/api/me")
def me(request: Request):
    u = request.state.user
    return {"name": u["name"], "role": u["role"]}


# ---------- the owner: who else may write (collaborators see only the scripts they're given) ----------

@app.get("/api/admin/people")
def people_with_access():
    data = auth.load()
    return {"users": [{k: v for k, v in u.items() if k != "pw"} for u in data["users"]],
            "invites": [{"name": i["name"], "projects": i["projects"], "expires": i["expires"]}
                        for i in data["invites"] if i["expires"] > time.time()]}


class Invite(BaseModel):
    name: str
    projects: list[str]


@app.post("/api/admin/invite")
def make_invite(body: Invite, request: Request):
    known = {p["path"] for p in hub.load_registry()["projects"]}
    if not body.name.strip() or not body.projects or not set(body.projects) <= known:
        raise HTTPException(400, "Give a name and at least one script.")
    token = auth.invite(body.name, body.projects)
    return {"link": f"{str(request.base_url).rstrip('/')}/invite/{token}", "days": auth.INVITE_DAYS}


class Who(BaseModel):
    name: str
    projects: list[str] = []


@app.post("/api/admin/remove")
def remove_person(body: Who):
    auth.remove(body.name)
    return {"ok": True}


@app.post("/api/admin/projects")
def change_access(body: Who):
    auth.set_projects(body.name, body.projects)
    return {"ok": True}


@app.get("/")
def index():
    return FileResponse(STATIC / "index.html")


# ---------- the scripts (each its own folder) ----------

@app.get("/api/projects")
def projects(request: Request):
    out = []
    u = request.state.user
    for i, p in enumerate(hub.load_registry()["projects"]):
        path = Path(p["path"])
        if not auth.may_open(u, path):
            continue
        brief = hub.read_json(path / hub.HUB_DIR / "brief.json", {})
        out.append({"id": i, "path": str(path) if u["role"] == "owner" else "", "name": brief.get("title") or path.name,
                    "exists": path.exists()})
    return out


class CreateProject(BaseModel):
    title: str
    parent: str = "~/Documents/Brecht"
    logline: str = ""  # "What's it about?"


@app.post("/api/projects/new")
def create_project(body: CreateProject):
    """A new script: its own folder (in Documents/Brecht unless told otherwise) with its own git history."""
    title = body.title.strip()
    if not title:
        raise HTTPException(400, "Give the script a title.")
    parent = Path(body.parent or "~/Documents/Brecht").expanduser()
    parent.mkdir(parents=True, exist_ok=True)
    path = parent / re.sub(r'[/:\\]+', "-", title)
    if path.exists() and any(path.iterdir()):
        raise HTTPException(400, f"{path} already exists and isn't empty.")
    if str(path) in [p["path"] for p in hub.load_registry()["projects"]]:
        raise HTTPException(400, "That script is already in Brecht.")
    hub.write_json(path / hub.HUB_DIR / "brief.json", {"title": title, **({"logline": body.logline.strip()[:500]} if body.logline.strip() else {})})
    (path / "README.md").write_text(f"# {title}\n\nA script written in Brecht. Its drafts are in `{hub.HUB_DIR}/script/`.\n")
    (path / ".gitignore").write_text(".DS_Store\n")
    run = lambda *cmd: subprocess.run(cmd, cwd=path, capture_output=True, text=True)
    run("git", "init", "-b", "main")
    run("git", "add", "-A")
    run("git", "commit", "-m", f"New script: {title}")
    reg = hub.load_registry()
    reg["projects"].append({"path": str(path)})
    hub.save_registry(reg)
    return {"id": len(reg["projects"]) - 1, "path": str(path)}


@app.get("/api/p/{pid}/brief")
def get_brief(pid: int):
    return {"brief": hub.load_brief(pid)}


# ---------- the script ----------
# Drafts live in 00_HUB/script/ (screenplay.py). Only the writer's saves write to them.

class ScriptSave(BaseModel):
    draft: str
    doc: dict
    title_page: dict | None = None
    message: str = ""  # a change that says what it did
    checkpoint: bool = False  # the writer pressed Save or Cmd+S: keep a version in the history now
    rev: int | None = None  # the draft's save count when this page read it: a newer save elsewhere refuses this one


class ScriptNew(BaseModel):
    doc: dict | None = None


def _script_state(pid, d):
    return {"draft": d, "drafts": screenplay.drafts(pid), "current": screenplay.current(pid)}


@app.get("/api/p/{pid}/script")
def get_script(pid: int, draft: str = ""):
    try:
        return _script_state(pid, screenplay.load(pid, draft))
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.get("/api/p/{pid}/script/goals")
def get_goals(pid: int):
    return screenplay.goals(pid)


@app.put("/api/p/{pid}/script/goals")
def put_goals(pid: int, body: dict):
    g = screenplay.save_goals(pid, body)
    hub.commit(pid, "Script: writing goals")  # same message, so unpushed goal changes fold into one commit
    return g


@app.get("/api/p/{pid}/script/side")
def get_side(pid: int):
    return screenplay.side(pid)


@app.put("/api/p/{pid}/script/side")
def put_side(pid: int, body: dict):
    if not isinstance(body.get("items"), list):
        raise HTTPException(400, "Expected {items: [...]}")
    screenplay.save_side(pid, body["items"])
    hub.commit(pid, "Script: the drawer")  # same message, so unpushed changes fold into one commit
    return {"ok": True}


@app.post("/api/p/{pid}/script/upload")
async def script_upload(pid: int, file: UploadFile = File(...)):
    """A photo the writer brings into the Drawer, kept in 00_HUB/script/photos/."""
    ext = Path(file.filename or "").suffix.lower()
    if ext not in (".jpg", ".jpeg", ".png", ".gif", ".webp", ".heic"):
        raise HTTPException(400, "That isn't a photo this can keep (JPEG, PNG, GIF, WebP or HEIC).")
    folder = hub.hub(pid) / "script" / "photos"
    folder.mkdir(parents=True, exist_ok=True)
    name = uuid.uuid4().hex[:12] + ext
    (folder / name).write_bytes(await file.read())
    hub.commit(pid, "Script: a photo for the drawer")
    return {"file": name, "caption": Path(file.filename or "").stem}


@app.get("/api/p/{pid}/script/photos/{name}")
def script_photo(pid: int, name: str):
    path = hub.hub(pid) / "script" / "photos" / Path(name).name
    if not path.is_file():
        raise HTTPException(404, "No such photo.")
    return FileResponse(path, headers={"Cache-Control": "max-age=3600"})


@app.post("/api/p/{pid}/script/blank")
def blank_script(pid: int):
    if screenplay.drafts(pid):
        raise HTTPException(409, "The script has already been started.")
    d = screenplay.new_draft(pid, {"type": "doc", "content": [{"type": "scene_heading"}]})
    hub.commit(pid, f"Script: started {d['name']} on a blank page")
    return _script_state(pid, d)


@app.put("/api/p/{pid}/script")
def save_script(pid: int, body: ScriptSave):
    try:
        d = screenplay.save(pid, body.draft, body.doc, body.title_page,
                            why=body.message[:1].upper() + body.message[1:] if body.message else ("You saved" if body.checkpoint else ""),
                            force=bool(body.message or body.checkpoint), base_rev=body.rev)
    except screenplay.Conflict as c:
        return JSONResponse({"detail": "This draft was changed in another window since you opened it.", "conflict": True,
                             "rev": c.data.get("rev", 0), "saved": c.data.get("saved", "")}, status_code=409)
    except ValueError as e:
        raise HTTPException(404, str(e))
    hub.commit(pid, f"Script: {body.message[:120]}" if body.message else f"Script: {d['name']} saved")  # same message, so unpushed saves fold into one commit
    return {"ok": True, "saved": d["saved"], "rev": d.get("rev", 0)}


@app.post("/api/p/{pid}/script/drafts")
def save_as_new_draft(pid: int, body: ScriptNew):
    """Save as a new draft: the old draft stays as it was; the copy becomes current."""
    old = screenplay.current(pid)
    was = screenplay.load(pid) or {}
    doc = body.doc or was.get("doc")
    if not doc:
        raise HTTPException(400, "There is no script to copy yet.")
    d = screenplay.new_draft(pid, doc, started=True)
    if was.get("title_page"):  # the title page comes with the script into the new draft
        d = screenplay.save(pid, d["id"], d["doc"], was["title_page"], why="Title page from the last draft", force=True)
    # Notes kept for the next draft open again in this one, on the same words.
    carried, ids = scriptnotes.carry(pid, old, d["id"]) if old else (0, {})
    if carried:
        d = screenplay.save(pid, d["id"], scriptnotes.rename_marks(d["doc"], ids), why=f"{carried} note(s) carried from the last draft", force=True)
    hub.commit(pid, f"Script: saved as a new draft, {d['name']}" + (f" ({carried} note(s) carried over)" if carried else ""))
    return {**_script_state(pid, d), "carried": carried}


@app.put("/api/p/{pid}/script/current/{draft}")
def open_draft(pid: int, draft: str):
    try:
        screenplay.set_current(pid, draft)
    except ValueError as e:
        raise HTTPException(404, str(e))
    hub.commit(pid, "Script: switched the current draft")
    return _script_state(pid, screenplay.load(pid, draft))


@app.get("/api/p/{pid}/script/history/{draft}")
def script_history(pid: int, draft: str, older: bool = False):
    try:
        if older:
            return {"versions": screenplay.history(pid, draft, older=True)}
        return {"versions": screenplay.history(pid, draft), "older": len(screenplay.history(pid, draft, older=True))}
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.get("/api/p/{pid}/script/history/{draft}/{vid}")
def script_version(pid: int, draft: str, vid: str):
    try:
        return screenplay.version(pid, draft, vid)
    except ValueError as e:
        raise HTTPException(404, str(e))


@app.post("/api/p/{pid}/script/history/{draft}/{vid}/restore")
def script_go_back(pid: int, draft: str, vid: str):
    try:
        d, when = screenplay.go_back(pid, draft, vid)
    except ValueError as e:
        raise HTTPException(404, str(e))
    hub.commit(pid, f"Script: {d['name']} went back to the version of {when}")
    return {"ok": True}


# ---------- the script out and in: PDF, Fountain, Final Draft (scriptpdf.py, scriptformat.py) ----------

def _script_name(pid, d):
    title = ((d.get("title_page") or {}).get("title") or hub.load_brief(pid).get("title") or "Script").strip()
    return re.sub(r'[/:\\"]+', "-", f"{title} - {d.get('name', 'Draft')}")


@app.get("/api/p/{pid}/script/export")
def export_script(pid: int, fmt: str = "pdf", draft: str = "", scene_numbers: str = "", page: str = "", title_page: str = "1"):
    """The draft as a file to keep or send: a PDF laid out to the industry standard, Fountain (Beat, Highland,
    Slugline) or Final Draft (.fdx)."""
    try:
        d = screenplay.load(pid, draft)
    except ValueError as e:
        raise HTTPException(404, str(e))
    if not d:
        raise HTTPException(404, "There's no script yet.")
    st = screenplay.settings(pid)
    name = _script_name(pid, d)
    tp = d.get("title_page") or {}
    quoted = lambda ext, how="attachment": {"Content-Disposition": f"{how}; filename*=UTF-8''{urllib.parse.quote(name + ext)}"}
    if fmt == "fountain":
        return Response(scriptformat.to_fountain(d["doc"], tp), media_type="text/plain; charset=utf-8", headers=quoted(".fountain"))
    if fmt == "fdx":
        return Response(scriptformat.to_fdx(d["doc"], tp), media_type="application/xml", headers=quoted(".fdx"))
    if fmt != "pdf":
        raise HTTPException(400, "Choose PDF, Fountain or Final Draft.")
    opts = {"page": page or st["page"], "scene_numbers": (scene_numbers or str(st["scene_numbers"])).lower() in ("1", "true", "yes"),
            "contd": st["contd"], "title_page": title_page not in ("0", "false")}
    pdf = scriptpdf.make(d["doc"], tp, opts)
    return Response(pdf, media_type="application/pdf", headers=quoted(".pdf", "inline"))


@app.post("/api/p/{pid}/script/import")
async def import_script(pid: int, file: UploadFile = File(...)):
    """A script from another app (Fountain from Beat or Highland, Final Draft .fdx, or plain text) becomes a new draft.
    The drafts already here are left as they are."""
    raw = await file.read()
    if len(raw) > 20_000_000:
        raise HTTPException(400, "That file is too big to be a script.")
    name = (file.filename or "").lower()
    text = raw.decode("utf-8", errors="replace").lstrip("﻿")
    try:
        if name.endswith(".fdx") or text.lstrip().startswith("<?xml") and "<FinalDraft" in text[:500]:
            doc, tp = scriptformat.from_fdx(text)
        elif name.endswith((".fountain", ".spmd", ".txt", ".md")) or not name:
            doc, tp = scriptformat.from_fountain(text)
        else:
            raise HTTPException(400, "Attach a Fountain (.fountain), Final Draft (.fdx) or plain text (.txt) file. From PDF or Word, save as Fountain or text first.")
    except ET_ERROR as e:
        raise HTTPException(400, f"That Final Draft file couldn't be read ({e}).")
    d = screenplay.new_draft(pid, doc, started=True)
    if tp:
        d = screenplay.save(pid, d["id"], doc, tp, why=f"Imported from {file.filename}", force=True)
    hub.commit(pid, f"Script: imported {file.filename} as {d['name']}")
    return {**_script_state(pid, d), "imported": file.filename}


@app.get("/api/p/{pid}/script/stamp")
def script_stamp(pid: int, draft: str = ""):
    """How far a draft has got (its save count and time), and which draft is current: a page checks this every few
    seconds, so two windows on the same script each see what the other has written."""
    cur = screenplay.current(pid)
    try:
        d = screenplay.load(pid, draft or cur)
    except ValueError:
        d = None
    return {"current": cur, "current_name": next((x["name"] for x in screenplay.drafts(pid) if x["id"] == cur), ""),
            "rev": (d or {}).get("rev", 0), "saved": (d or {}).get("saved", ""), "exists": d is not None}


@app.get("/api/p/{pid}/script/summary")
def script_summary(pid: int):
    """What the opening page shows of a script: its title, the current draft, when it was saved, pages."""
    title = hub.load_brief(pid).get("title") or hub.project_path(pid).name
    d = screenplay.load(pid)
    if not d:
        return {"started": False, "title": title}
    return {"started": True, "title": (d.get("title_page") or {}).get("title") or title, "draft": d.get("name", ""),
            "drafts": len(screenplay.drafts(pid)), "saved": d.get("saved", ""), "pages": scriptpdf.page_count(d["doc"]),
            "author": (d.get("title_page") or {}).get("author", "")}


@app.get("/api/p/{pid}/script/settings")
def get_script_settings(pid: int):
    return screenplay.settings(pid)


@app.put("/api/p/{pid}/script/settings")
def put_script_settings(pid: int, body: dict):
    try:
        return screenplay.save_settings(pid, body)
    except ValueError as e:
        raise HTTPException(400, str(e))


@app.get("/api/p/{pid}/script/tips")
def script_tips(pid: int, draft: str = ""):
    """Tips on the draft: the rules a machine can check (scriptcheck.py), the script's numbers, and any notes Claude
    has written on it (asked for with "Ask Claude for notes")."""
    try:
        d = screenplay.load(pid, draft)
    except ValueError as e:
        raise HTTPException(404, str(e))
    if not d:
        return {"tips": [], "stats": {}, "claude": []}
    out = scriptcheck.check(d["doc"], screenplay.settings(pid))
    asks = [r for r in forclaude.load(pid)["requests"] if r.get("kind") == "script_notes"]
    out["claude"] = [{k: r.get(k) for k in ("id", "at", "title", "status", "answer", "answered_at", "target")} for r in reversed(asks)]
    return out


class NotesAsk(BaseModel):
    draft: str = ""
    how: str = "notes"   # "notes": coverage-style notes; "demolish": the toughest problems, one at a time
    focus: str = ""      # the writer's own question or the scenes to look at
    action: str = ""     # with how="method": judge, proceed, compare or explain (methods.py)
    method: str = ""     # a method id from methods.py, or "other" with `other` the name typed in
    other: str = ""
    method2: str = ""    # for compare
    other2: str = ""


@app.get("/api/script/methods")
def script_methods():
    """The storytelling methods and what can be done with them, for the Tips panel's method picker."""
    return methods.listing()


@app.post("/api/p/{pid}/script/ask-notes")
def ask_script_notes(pid: int, body: NotesAsk):
    """Puts a request for notes on the script on the For Claude list (no API key: a Claude Code chat does it)."""
    try:
        d = screenplay.load(pid, body.draft)
    except ValueError as e:
        raise HTTPException(404, str(e))
    if not d:
        raise HTTPException(404, "There's no script yet.")
    brief = hub.load_brief(pid)
    title = ((d.get("title_page") or {}).get("title") or brief.get("title") or "the script")
    st = screenplay.settings(pid)
    focus = (f" The writer asks: {body.focus.strip()}" if body.focus.strip() else "")
    if body.how == "method":
        try:
            label, ask = methods.request(body.action, body.method, body.other, body.method2, body.other2)
        except ValueError as e:
            raise HTTPException(400, str(e))
        request = (f"Read {title}, {d.get('name')} (draft id {d['id']}, saved {d.get('saved', '')[:16]}). {ask}"
                   + f" Read it as: {st['mode']} structure." + focus
                   + " Follow prompts/script_notes.md, section \"Methods\".")
        meta = {"draft": d["id"], "how": "method", "action": body.action, "method": body.method,
                "other": body.other.strip(), "method2": body.method2, "other2": body.other2.strip()}
        return forclaude.add(pid, "script_notes", f"{label}: {title}, {d.get('name')}", request, meta)
    how = "demolish" if body.how == "demolish" else "notes"
    label = "Toughest problems, one at a time" if how == "demolish" else "Notes on the draft"
    request = (f"Read {title}, {d.get('name')} (draft id {d['id']}, saved {d.get('saved', '')[:16]}), and write "
               + ("the toughest problems with it, one at a time, most serious first: state each precisely with its page, say why it matters, "
                  "and do not offer the fix (the writer finds it). At most five." if how == "demolish" else
                  "script notes in the coverage shape: strengths first (specific, with pages), then at most three big notes, then smaller ones; "
                  "a grid (premise, structure, characters, dialogue, pacing, theme, writing) rated Excellent/Good/Fair/Poor, each rating citing two "
                  "findings with pages; 'coverage so far' and no verdict if the draft is unfinished.")
               + f" Read it as: {st['mode']} structure." + focus
               + " Follow prompts/script_notes.md.")
    return forclaude.add(pid, "script_notes", f"{label}: {title}, {d.get('name')}", request, {"draft": d["id"], "how": how})


# ---------- notes on the script (scriptnotes.py) ----------

def _who(request):
    return getattr(request.state, "user", {}).get("name") or "Someone"


@app.get("/api/p/{pid}/script/notes")
def script_notes(pid: int, request: Request, draft: str = ""):
    draft = draft or screenplay.current(pid)
    return {"notes": scriptnotes.for_draft(pid, draft), "me": _who(request), "draft": draft}


class NoteNew(BaseModel):
    draft: str
    text: str = ""
    on: str = "words"
    quote: str = ""
    id: str = ""


@app.post("/api/p/{pid}/script/notes")
def new_script_note(pid: int, body: NoteNew, request: Request):
    try:
        screenplay._check(body.draft)
        if body.id and not re.fullmatch(r"n[0-9a-f]{10}", body.id):
            raise ValueError("No such note.")
        n = scriptnotes.add(pid, body.draft, _who(request), body.text, body.on, body.quote, body.id)
    except ValueError as e:
        raise HTTPException(400, str(e))
    hub.commit(pid, f"Script note by {n['author']}")
    return n


class NoteReply(BaseModel):
    text: str


@app.post("/api/p/{pid}/script/notes/{nid}/reply")
def reply_script_note(pid: int, nid: str, body: NoteReply, request: Request):
    try:
        n = scriptnotes.reply(pid, nid, _who(request), body.text)
    except ValueError as e:
        raise HTTPException(400, str(e))
    hub.commit(pid, f"Script note: reply by {_who(request)}")
    return n


class NoteChange(BaseModel):
    status: str | None = None
    text: str | None = None


@app.put("/api/p/{pid}/script/notes/{nid}")
def change_script_note(pid: int, nid: str, body: NoteChange, request: Request):
    try:
        n = scriptnotes.change(pid, nid, _who(request), body.status, body.text)
    except ValueError as e:
        raise HTTPException(400, str(e))
    hub.commit(pid, f"Script note {body.status or 'changed'} by {_who(request)}")
    return n
