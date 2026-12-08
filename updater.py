"""Auto-update from GitHub Releases (public repo, no token needed).
Put this file next to app.py. Keeps user data (.venv, data, .env, ffmpeg) untouched."""
import json, os, shutil, subprocess, sys, tempfile, urllib.request, zipfile
from pathlib import Path

REPO = "zingi123/Cliping"                          # <- your GitHub  owner/repo
ROOT = Path(__file__).resolve().parent
KEEP = {"data", ".venv", ".env", "ffmpeg", "__pycache__", ".git"}
UA = {"User-Agent": "DigiRGCloud-Updater"}
RESTART_CODE = 42                                   # launcher restarts app on this code


def local_version() -> str:
    try:
        return (ROOT / "VERSION").read_text(encoding="utf-8").strip().lstrip("v")
    except OSError:
        return "0.0.0"


def _tuple(v: str):
    out = []
    for p in v.lstrip("v").split("."):
        digits = "".join(c for c in p if c.isdigit())
        out.append(int(digits or 0))
    return tuple(out)


def _get(url, timeout=15):
    return urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=timeout)


def check() -> dict:
    cur = local_version()
    try:
        with _get(f"https://api.github.com/repos/{REPO}/releases/latest") as r:
            rel = json.load(r)
        latest = rel["tag_name"].lstrip("v")
        return {"ok": True, "current": cur, "latest": latest,
                "update": _tuple(latest) > _tuple(cur),
                "notes": (rel.get("body") or "")[:1500], "zip": rel["zipball_url"]}
    except Exception as e:                           # offline / rate-limited: never crash the app
        return {"ok": False, "current": cur, "update": False, "error": str(e)[:200]}


def apply_update() -> None:
    info = check()
    if not info.get("update"):
        return
    tmp = Path(tempfile.mkdtemp(prefix="digirg_upd_"))
    zpath = tmp / "new.zip"
    with _get(info["zip"], timeout=120) as r, open(zpath, "wb") as f:
        shutil.copyfileobj(r, f)
    with zipfile.ZipFile(zpath) as z:
        z.extractall(tmp / "x")
    src = next((tmp / "x").iterdir())                # GitHub wraps everything in one folder
    old_req = (ROOT / "requirements.txt").read_text(encoding="utf-8") if (ROOT / "requirements.txt").exists() else ""
    for item in src.rglob("*"):
        rel = item.relative_to(src)
        if rel.parts[0] in KEEP or item.is_dir():
            continue
        dest = ROOT / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(item, dest)
    (ROOT / "VERSION").write_text(info["latest"], encoding="utf-8")
    new_req = (ROOT / "requirements.txt").read_text(encoding="utf-8")
    if new_req != old_req:                           # only reinstall libs when they changed
        subprocess.run([sys.executable, "-m", "pip", "install", "-r", str(ROOT / "requirements.txt")], check=False)
    shutil.rmtree(tmp, ignore_errors=True)


def apply_and_exit() -> None:
    apply_update()
    os._exit(RESTART_CODE)
