"""Who may use the app, once it's reachable from outside this Mac.

Accounts live outside every repo, in ~/Library/Application Support/Brecht/users.json:
an owner (everything) and collaborators (only the projects they're given, and nothing that reads
or writes arbitrary places on this Mac). Passwords are stored only as salted PBKDF2 hashes. A
collaborator joins through a one-time invite link and sets their own password, so nobody else ever
handles it.

    uv run python -m brecht.auth owner <name>  # create or reset the owner (asks for the password)
    uv run python -m brecht.auth list
"""

import argparse
import getpass
import hashlib
import hmac
import json
import os
import secrets
import time
from pathlib import Path

STORE = Path(os.environ.get("BRECHT_USERS", "~/Library/Application Support/Brecht/users.json")).expanduser()
COOKIE = "brecht_session"
SESSION_DAYS = 30
INVITE_DAYS = 7


def load():
    try:
        data = json.loads(STORE.read_text())
    except (OSError, ValueError):
        data = {}
    data.setdefault("users", [])
    data.setdefault("invites", [])
    if not data.get("secret"):
        data["secret"] = secrets.token_hex(32)
        save(data)
    return data


def save(data):
    STORE.parent.mkdir(parents=True, exist_ok=True)
    STORE.write_text(json.dumps(data, indent=1))
    STORE.chmod(0o600)  # readable by this Mac's user only


def hash_password(pw, salt=None):
    salt = salt or secrets.token_hex(16)
    digest = hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 310_000).hex()
    return f"pbkdf2${salt}${digest}"


def check_password(pw, stored):
    try:
        _, salt, _ = stored.split("$")
    except ValueError:
        return False
    return hmac.compare_digest(hash_password(pw, salt), stored)


def user(name):
    return next((u for u in load()["users"] if u["name"].lower() == (name or "").lower()), None)


def owner():
    """The owner's account (the first one), or None while there is none yet."""
    return next((u for u in load()["users"] if u["role"] == "owner"), None)


def has_owner():
    return any(u["role"] == "owner" for u in load()["users"])


def login(name, pw):
    u = user(name)
    return u if u and check_password(pw, u.get("pw", "")) else None


def make_session(name):
    data = load()
    expires = int(time.time()) + SESSION_DAYS * 86400
    body = f"{name}|{expires}"
    sig = hmac.new(data["secret"].encode(), body.encode(), "sha256").hexdigest()
    return f"{body}|{sig}"


def session_user(cookie):
    """The signed-in user for a session cookie, or None (unsigned, expired, or user removed)."""
    try:
        name, expires, sig = (cookie or "").split("|")
    except ValueError:
        return None
    data = load()
    good = hmac.new(data["secret"].encode(), f"{name}|{expires}".encode(), "sha256").hexdigest()
    if not hmac.compare_digest(good, sig) or int(expires) < time.time():
        return None
    return user(name)


def may_open(u, project_path):
    """Owner: every project. Collaborator: the projects they were given."""
    return bool(u) and (u["role"] == "owner" or str(project_path) in u.get("projects", []))


def invite(name, projects):
    data = load()
    token = secrets.token_urlsafe(24)
    data["invites"] = [i for i in data["invites"] if i["expires"] > time.time()]
    data["invites"].append({"token": token, "name": name.strip(), "projects": projects,
                            "expires": int(time.time()) + INVITE_DAYS * 86400})
    save(data)
    return token


def accept(token, pw):
    data = load()
    inv = next((i for i in data["invites"] if hmac.compare_digest(i["token"], token or "")), None)
    if not inv or inv["expires"] < time.time():
        raise ValueError("This invite link has expired or was already used. Ask for a new one.")
    if len(pw) < 10:
        raise ValueError("Use a password of at least 10 characters.")
    data["users"] = [u for u in data["users"] if u["name"].lower() != inv["name"].lower() or u["role"] == "owner"]
    if any(u["name"].lower() == inv["name"].lower() for u in data["users"]):
        raise ValueError("That name belongs to the owner. Ask for an invite under another name.")
    data["users"].append({"name": inv["name"], "role": "collaborator", "projects": inv["projects"],
                          "pw": hash_password(pw), "added": int(time.time())})
    data["invites"] = [i for i in data["invites"] if i["token"] != inv["token"]]
    save(data)
    return inv["name"]


def remove(name):
    data = load()
    data["users"] = [u for u in data["users"] if u["name"].lower() != name.lower() or u["role"] == "owner"]
    save(data)


def set_projects(name, projects):
    data = load()
    for u in data["users"]:
        if u["name"].lower() == name.lower() and u["role"] != "owner":
            u["projects"] = projects
    save(data)


if __name__ == "__main__":
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    o = sub.add_parser("owner", help="create or reset the owner account")
    o.add_argument("name")
    sub.add_parser("list")
    a = ap.parse_args()
    if a.cmd == "owner":
        pw = getpass.getpass(f"Password for {a.name} (10+ characters): ")
        if len(pw) < 10 or pw != getpass.getpass("Same again: "):
            raise SystemExit("Passwords didn't match or were too short. Nothing changed.")
        data = load()
        data["users"] = [u for u in data["users"] if u["role"] != "owner" and u["name"].lower() != a.name.lower()]
        data["users"].insert(0, {"name": a.name, "role": "owner", "pw": hash_password(pw), "added": int(time.time())})
        save(data)
        print(f"Owner account ready: {a.name}")
    else:
        for u in load()["users"]:
            print(u["name"], "·", u["role"], "·", ", ".join(Path(p).name for p in u.get("projects", [])) or "all projects")
