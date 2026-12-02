"""Project storage. A script lives in its own folder: Brecht keeps everything in plain files under 00_HUB/ inside it
(the drafts in 00_HUB/script/) and commits them to the folder's own git repo as you work."""

import json
import re
import subprocess
from datetime import datetime
from pathlib import Path

APP_ROOT = Path(__file__).resolve().parent.parent
REGISTRY = APP_ROOT / "projects.json"  # local only: which script folders this machine knows
HUB_DIR = "00_HUB"

EMPTY_BRIEF = {"title": "", "logline": ""}


def load_registry():
    if REGISTRY.exists():
        return json.loads(REGISTRY.read_text())
    return {"projects": []}


def save_registry(reg):
    REGISTRY.write_text(json.dumps(reg, indent=2))


def project_path(pid: int) -> Path:
    return Path(load_registry()["projects"][pid]["path"])


def hub(pid: int) -> Path:
    h = project_path(pid) / HUB_DIR
    h.mkdir(parents=True, exist_ok=True)
    return h


def read_json(path: Path, default):
    return json.loads(path.read_text()) if path.exists() else default


def write_json(path: Path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n")


def load_brief(pid: int):
    return {**EMPTY_BRIEF, **read_json(project_path(pid) / HUB_DIR / "brief.json", {})}


def slugify(text: str) -> str:
    """A folder name from a title. Accents become plain letters ("Honoré" -> "honore"), never dropped."""
    import unicodedata

    plain = unicodedata.normalize("NFKD", text).encode("ascii", "ignore").decode()
    return re.sub(r"[^a-z0-9]+", "-", plain.lower()).strip("-")[:60] or "script"


def commit(pid: int, message: str, extra=()):
    """Commit the script's changes to the project's git repo, if it is one. Pushing is a separate step."""
    root = project_path(pid)
    if not (root / ".git").exists():
        return
    extra = [str(e) for e in extra]
    subprocess.run(["git", "add", HUB_DIR, *extra], cwd=root, capture_output=True)
    msg = f"Brecht: {message}"
    # Saves every few seconds must not pile up: if the last commit says the same thing and hasn't been pushed, fold
    # into it.
    last = subprocess.run(["git", "log", "-1", "--format=%s"], cwd=root, capture_output=True, text=True).stdout.strip()
    unpushed = subprocess.run(["git", "rev-list", "@{u}..HEAD"], cwd=root, capture_output=True, text=True)
    amend = last == msg and unpushed.returncode == 0 and unpushed.stdout.strip() != ""
    cmd = ["git", "commit", "-m", msg, "--only", HUB_DIR, *extra] + (["--amend", "--allow-empty"] if amend else [])
    subprocess.run(cmd, cwd=root, capture_output=True)


def stamp():
    return datetime.now().isoformat(timespec="seconds")
