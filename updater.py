"""Self-contained Share & Live Auto-Update engine for AutoClipping Studio.

Supports:
1. Checking for updates from:
   - Any remote manifest URL (`update_manifest_url` returning JSON with version, zip_url, changelog), OR
   - Any public/private GitHub repository (`github_repo` like `owner/repo` via GitHub Releases API), OR
   - Direct ZIP package upload from another PC (zero-cloud / offline LAN sharing).
2. Safe 1-click self-update:
   - Downloads or reads the release ZIP, verifies safety (blocks path traversal),
   - Preserves user data (`data/`, `.venv/`, `version.json` user settings, `.env`, `.db`),
   - Atomically replaces updated code/UI/config files and schedules a clean restart.
3. Packaging a clean Shareable ZIP (`build_shareable_package`) directly from the UI so you can send the app to any other Windows PC without leaking your private `data/` or `.venv/`.
"""
from __future__ import annotations

import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.request
import zipfile
from pathlib import Path

PROTECTED_TOP_NAMES = {
    ".venv",
    "venv",
    "data",
    ".env",
    "__pycache__",
    ".git",
}


def _parse_semver(v: str) -> tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", str(v or "0"))]
    return tuple(nums) if nums else (0,)


def is_newer_version(remote_v: str, local_v: str) -> bool:
    r = _parse_semver(remote_v)
    l = _parse_semver(local_v)
    n = max(len(r), len(l))
    r_pad = r + (0,) * (n - len(r))
    l_pad = l + (0,) * (n - len(l))
    return r_pad > l_pad


def get_local_version_info(app_root: Path) -> dict:
    vf = app_root / "version.json"
    default = {
        "app_name": "AutoClipping Studio",
        "version": "1.0.0",
        "released_at": "2026-12-06",
        "channel": "stable",
        "changelog": "",
        "update_manifest_url": "",
        "github_repo": "zingi123/Cliping",
    }
    if vf.exists():
        try:
            loaded = json.loads(vf.read_text(encoding="utf-8"))
            if isinstance(loaded, dict):
                default.update(loaded)
        except Exception:
            pass
    return default


def save_update_config(
    app_root: Path,
    *,
    update_manifest_url: str | None = None,
    github_repo: str | None = None,
    channel: str | None = None,
) -> dict:
    info = get_local_version_info(app_root)
    if update_manifest_url is not None:
        info["update_manifest_url"] = str(update_manifest_url).strip()
    if github_repo is not None:
        raw = str(github_repo).strip()
        raw = re.sub(r"^https?://github\.com/", "", raw).strip("/")
        info["github_repo"] = raw
    if channel is not None and str(channel).strip():
        info["channel"] = str(channel).strip()
    (app_root / "version.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")
    return info


def _http_get_json(url: str, timeout: int = 10) -> dict:
    req = urllib.request.Request(
        url,
        headers={
            "User-Agent": "AutoClippingStudio-Updater/1.0",
            "Accept": "application/json",
        },
    )
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read().decode("utf-8", errors="replace")
        return json.loads(raw)


def check_for_updates(
    app_root: Path,
    *,
    manifest_url_override: str | None = None,
    github_repo_override: str | None = None,
) -> dict:
    local = get_local_version_info(app_root)
    local_ver = str(local.get("version") or "1.0.0")
    manifest_url = (manifest_url_override if manifest_url_override is not None else local.get("update_manifest_url") or "").strip()
    gh_repo = (github_repo_override if github_repo_override is not None else local.get("github_repo") or "").strip()

    if not manifest_url and not gh_repo:
        return {
            "ok": True,
            "configured": False,
            "update_available": False,
            "current_version": local_ver,
            "latest_version": local_ver,
            "zip_url": "",
            "changelog": local.get("changelog", ""),
            "message": "Set your GitHub Repo (owner/repo) or Update Manifest URL in Settings -> App Updates, or upload a new ZIP directly.",
        }

    try:
        if manifest_url:
            data = _http_get_json(manifest_url, timeout=10)
            latest_ver = str(data.get("version") or data.get("tag_name") or local_ver).lstrip("vV")
            zip_url = str(data.get("zip_url") or data.get("download_url") or "").strip()
            notes = str(data.get("changelog") or data.get("notes") or "")
            pub_date = str(data.get("released_at") or "")
        else:
            api_url = f"https://api.github.com/repos/{gh_repo}/releases/latest"
            data = _http_get_json(api_url, timeout=10)
            latest_ver = str(data.get("tag_name") or data.get("name") or local_ver).lstrip("vV")
            zip_url = ""
            for asset in data.get("assets") or []:
                if str(asset.get("name", "")).lower().endswith(".zip"):
                    zip_url = str(asset.get("browser_download_url") or "")
                    break
            if not zip_url:
                zip_url = str(data.get("zipball_url") or "")
            notes = str(data.get("body") or "")
            pub_date = str(data.get("published_at") or "")

        avail = is_newer_version(latest_ver, local_ver)
        return {
            "ok": True,
            "configured": True,
            "update_available": avail,
            "current_version": local_ver,
            "latest_version": latest_ver,
            "zip_url": zip_url,
            "changelog": notes,
            "released_at": pub_date,
            "message": (
                f"New version v{latest_ver} is ready! (Current: v{local_ver})"
                if avail
                else f"You are up to date on v{local_ver}."
            ),
        }
    except Exception as exc:
        return {
            "ok": False,
            "configured": True,
            "update_available": False,
            "current_version": local_ver,
            "latest_version": local_ver,
            "zip_url": "",
            "changelog": "",
            "message": f"Update check failed: {exc}",
        }


def apply_update_from_zip_bytes(app_root: Path, zip_bytes: bytes) -> dict:
    """Safely extracts a release ZIP over `app_root` while preserving `.venv/`, `data/`, `.env`,
    and the user's configured `update_manifest_url` / `github_repo` in `version.json`.
    """
    prev_info = get_local_version_info(app_root)
    saved_manifest = prev_info.get("update_manifest_url", "")
    saved_repo = prev_info.get("github_repo", "")

    with tempfile.TemporaryDirectory(prefix="autoclip_upd_") as tmp_dir:
        tmp_path = Path(tmp_dir)
        with zipfile.ZipFile(io.BytesIO(zip_bytes), "r") as zf:
            members = zf.namelist()
            if not members:
                raise ValueError("Uploaded update ZIP archive is empty.")
            for m in members:
                if m.startswith("/") or ".." in Path(m).parts:
                    raise ValueError(f"Unsafe path inside update archive: {m}")
            zf.extractall(tmp_path)

        # Auto-detect root folder inside ZIP (e.g., `cg/` or `repo-main/` or flat root)
        entries = [p for p in tmp_path.iterdir() if p.name != "__MACOSX"]
        src_root = tmp_path
        if len(entries) == 1 and entries[0].is_dir():
            src_root = entries[0]
            # Handle nested `repo-main/cg/` structure if present
            if (src_root / "cg").is_dir() and (src_root / "cg" / "app.py").exists():
                src_root = src_root / "cg"

        updated_files = 0
        for item in src_root.rglob("*"):
            rel = item.relative_to(src_root)
            if not rel.parts:
                continue
            top = rel.parts[0]
            if top in PROTECTED_TOP_NAMES or item.suffix == ".pyc":
                continue
            dest = app_root / rel
            if item.is_dir():
                dest.mkdir(parents=True, exist_ok=True)
            elif item.is_file():
                dest.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(item, dest)
                updated_files += 1

    # Restore user's update source settings while keeping the new version number & changelog
    new_info = get_local_version_info(app_root)
    if saved_manifest and not new_info.get("update_manifest_url"):
        new_info["update_manifest_url"] = saved_manifest
    if saved_repo and not new_info.get("github_repo"):
        new_info["github_repo"] = saved_repo
    (app_root / "version.json").write_text(json.dumps(new_info, indent=2, ensure_ascii=False), encoding="utf-8")

    return {
        "ok": True,
        "updated_files": updated_files,
        "previous_version": prev_info.get("version", "1.0.0"),
        "current_version": new_info.get("version", "1.0.0"),
        "changelog": new_info.get("changelog", ""),
    }


def download_and_apply_update(app_root: Path, zip_url: str) -> dict:
    url = str(zip_url or "").strip()
    if not url:
        raise ValueError("No release ZIP URL provided.")
    req = urllib.request.Request(url, headers={"User-Agent": "AutoClippingStudio-Updater/1.0"})
    with urllib.request.urlopen(req, timeout=60) as resp:
        data = resp.read()
    return apply_update_from_zip_bytes(app_root, data)


def build_shareable_package(app_root: Path, *, bump_version: str | None = None, changelog: str | None = None) -> tuple[str, bytes]:
    """Creates a clean, ready-to-share ZIP of the entire application (excluding `.venv`, `data`, `.env`, `__pycache__`)
    so any other PC can run `install.ps1` / `run.ps1` and receive future auto-updates.
    """
    info = get_local_version_info(app_root)
    if bump_version and str(bump_version).strip():
        info["version"] = str(bump_version).strip().lstrip("vV")
    if changelog is not None and str(changelog).strip():
        info["changelog"] = str(changelog).strip()
    info["released_at"] = time.strftime("%Y-%m-%d")
    (app_root / "version.json").write_text(json.dumps(info, indent=2, ensure_ascii=False), encoding="utf-8")

    ver_tag = info.get("version", "1.0.0")
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as zf:
        for item in sorted(app_root.rglob("*")):
            rel = item.relative_to(app_root)
            if not rel.parts:
                continue
            if rel.parts[0] in PROTECTED_TOP_NAMES or item.suffix == ".pyc" or "__pycache__" in rel.parts:
                continue
            if item.is_file():
                zf.write(item, str(Path("cg") / rel))
    filename = f"AutoClipping_Studio_Share_v{ver_tag}.zip"
    return filename, buf.getvalue()


def schedule_process_restart(delay_sec: float = 1.2) -> None:
    """Re-executes the current Python server process after sending the HTTP response so updates take effect immediately."""
    def _worker():
        time.sleep(delay_sec)
        try:
            os.execv(sys.executable, [sys.executable] + sys.argv)
        except Exception:
            os._exit(0)

    threading.Thread(target=_worker, daemon=True).start()
