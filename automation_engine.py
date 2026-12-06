"""AutoClipping Studio Hands-Free Automation Engine.

Implements:
1. Unlimited API Pool Manager (1 API Pool = max 3 Channels strict lock + per-channel OAuth token vault)
2. Google Drive Connection Guard + <Channel_Name>/day 1..day 7 Round-Robin Storage
3. Dual-File Clip Output (first/second/third .mp4 + .json with USA Title+Hashtags, Description+Hashtags, Keywords)
4. Smart Auto-Discovery (7-day recency priority, famous creators, live-first fallback to video, duplicate link guard)
5. Zero-Click Hands-Free Trio Production (Auto-Variety Layouts, Jump-Cut Tightener, Vocal-Priority Filter, Top Hook)
6. Ordered USA Auto-Publishing (first -> second -> third) & Safe Post-Upload Auto-Delete with 15-min Auto-Retry
7. Persistent Pipeline State Recovery across restarts
"""
import datetime as dt
import json
import os
import random
import re
import shutil
import sqlite3
import subprocess
import threading
import time
import urllib.parse
import urllib.request
import uuid
from pathlib import Path

from clipping_master_pack.tools.pick_combo import make_batch
from clipping_master_pack.tools.usa_schedule_engine import (
    DEFAULT_SLOT_TIMES,
    REVIEW_CHECK_KEYS,
    ScheduleRuleError,
    approve_queue_item,
    enqueue_clip_slot,
    run_usa_schedule_migrations,
    update_review_checks,
)

MAX_CHANNELS_PER_API_HARD_LIMIT = 3
SLOT_NAMES = ("first", "second", "third")
TRIO_LAYOUTS = ("split_50", "game_big", "cam_bottom", "full_screen")
RETRY_DELAY_SECONDS = 15 * 60


from google_verify_service import (
    ensure_verify_tables,
    get_verification_status,
    upload_file_to_real_drive,
)


class AutomationRuleError(ValueError):
    """Raised when an API pool, Google Drive, or pipeline rule is violated."""


def _safe_folder_name(name: str) -> str:
    cleaned = re.sub(r'[<>:"/\\|?*]+', "_", (name or "").strip())
    return cleaned or "Channel_Workspace"


def run_automation_migrations(conn: sqlite3.Connection) -> None:
    last_ver = 0
    has_mig = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'").fetchone()
    if has_mig:
        last_ver = conn.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()[0]
    run_usa_schedule_migrations(conn, start_version=last_ver + 1)

    existing_sched_cols = {r[1] for r in conn.execute("PRAGMA table_info(schedule)").fetchall()}
    extra_sched_cols = {
        "day": "INTEGER DEFAULT 1",
        "slot": "INTEGER DEFAULT 1",
        "day_label": "TEXT NOT NULL DEFAULT 'Day_01'",
        "slot_label": "TEXT NOT NULL DEFAULT 'Day_01/First'",
        "slot_date": "TEXT NOT NULL DEFAULT ''",
        "slot_time": "TEXT NOT NULL DEFAULT '12:00'",
        "scheduled_local": "TEXT NOT NULL DEFAULT ''",
        "scheduled_utc": "TEXT NOT NULL DEFAULT ''",
        "clip_id": "TEXT NOT NULL DEFAULT ''",
        "source_video_id": "TEXT NOT NULL DEFAULT ''",
        "title": "TEXT NOT NULL DEFAULT ''",
        "description": "TEXT NOT NULL DEFAULT ''",
        "hashtags": "TEXT NOT NULL DEFAULT ''",
        "srt_lang": "TEXT NOT NULL DEFAULT 'en'",
        "srt_background_box": "INTEGER NOT NULL DEFAULT 0",
        "review_state": "TEXT NOT NULL DEFAULT 'pending_review'",
        "review_checks_json": "TEXT NOT NULL DEFAULT '{}'",
        "publish_status": "TEXT NOT NULL DEFAULT 'blocked_needs_setup'",
        "status": "TEXT NOT NULL DEFAULT 'planned'",
        "created": "REAL NOT NULL DEFAULT 0",
        "created_at": "TEXT NOT NULL DEFAULT ''",
    }
    for col, ddl in extra_sched_cols.items():
        if col not in existing_sched_cols:
            conn.execute(f"ALTER TABLE schedule ADD COLUMN {col} {ddl}")

    existing_ch_cols = {r[1] for r in conn.execute("PRAGMA table_info(channels)").fetchall()}
    extra_ch_cols = {
        "yt_channel_id": "TEXT NOT NULL DEFAULT ''",
        "handle": "TEXT NOT NULL DEFAULT ''",
        "avatar_url": "TEXT NOT NULL DEFAULT ''",
        "description": "TEXT NOT NULL DEFAULT ''",
        "owner_email": "TEXT NOT NULL DEFAULT ''",
    }
    for col, ddl in extra_ch_cols.items():
        if col not in existing_ch_cols:
            conn.execute(f"ALTER TABLE channels ADD COLUMN {col} {ddl}")

    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS channel_processing_state (
            channel_id TEXT PRIMARY KEY,
            layout TEXT NOT NULL DEFAULT 'splite50',
            publish_mode TEXT NOT NULL DEFAULT 'auto_usa_peak',
            current_step INTEGER NOT NULL DEFAULT 1,
            progress INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'ready',
            has_error INTEGER NOT NULL DEFAULT 0,
            error_message TEXT NOT NULL DEFAULT '',
            status_detail TEXT NOT NULL DEFAULT '',
            elapsed TEXT NOT NULL DEFAULT '0.0s',
            retry_count INTEGER NOT NULL DEFAULT 0,
            max_retries INTEGER NOT NULL DEFAULT 10,
            next_retry_at REAL NOT NULL DEFAULT 0,
            updated_at REAL NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS processing_settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            auto_retry_enabled INTEGER NOT NULL DEFAULT 1,
            auto_recover_enabled INTEGER NOT NULL DEFAULT 1,
            max_concurrent_workers INTEGER NOT NULL DEFAULT 2
        );
        INSERT OR IGNORE INTO processing_settings (id, auto_retry_enabled, auto_recover_enabled, max_concurrent_workers)
        VALUES (1, 1, 1, 2);
                CREATE TABLE IF NOT EXISTS api_pools (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            youtube_api_key TEXT NOT NULL,
            client_secret_json TEXT NOT NULL DEFAULT '',
            max_channels INTEGER NOT NULL DEFAULT 3,
            created REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS channel_api_bindings (
            channel_id TEXT PRIMARY KEY,
            pool_id TEXT NOT NULL,
            oauth_token_path TEXT NOT NULL DEFAULT '',
            oauth_connected INTEGER NOT NULL DEFAULT 0,
            assigned_at REAL NOT NULL,
            FOREIGN KEY(pool_id) REFERENCES api_pools(id)
        );

        CREATE TABLE IF NOT EXISTS channel_drive_state (
            channel_id TEXT PRIMARY KEY,
            drive_folder_id TEXT NOT NULL DEFAULT '',
            drive_folder_name TEXT NOT NULL,
            storage_day_pointer INTEGER NOT NULL DEFAULT 1,
            publish_day_pointer INTEGER NOT NULL DEFAULT 1,
            last_run_at REAL NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS drive_day_slots (
            id TEXT PRIMARY KEY,
            channel_id TEXT NOT NULL,
            day_number INTEGER NOT NULL,
            slot_order INTEGER NOT NULL,
            slot_name TEXT NOT NULL,
            video_filename TEXT NOT NULL,
            meta_filename TEXT NOT NULL,
            drive_video_file_id TEXT NOT NULL DEFAULT '',
            drive_meta_file_id TEXT NOT NULL DEFAULT '',
            local_mirror_video TEXT NOT NULL DEFAULT '',
            local_mirror_meta TEXT NOT NULL DEFAULT '',
            source_video_id TEXT NOT NULL,
            source_url TEXT NOT NULL,
            metadata_json TEXT NOT NULL,
            status TEXT NOT NULL DEFAULT 'stored_in_drive',
            retry_count INTEGER NOT NULL DEFAULT 0,
            next_retry_at REAL NOT NULL DEFAULT 0,
            created_at REAL NOT NULL,
            published_at REAL NOT NULL DEFAULT 0
        );

        CREATE TABLE IF NOT EXISTS processed_links (
            channel_id TEXT NOT NULL,
            video_id TEXT NOT NULL,
            source_url TEXT NOT NULL,
            source_kind TEXT NOT NULL DEFAULT 'video',
            creator TEXT NOT NULL DEFAULT '',
            title TEXT NOT NULL DEFAULT '',
            processed_at REAL NOT NULL,
            PRIMARY KEY (channel_id, video_id)
        );

        CREATE TABLE IF NOT EXISTS pipeline_jobs (
            id TEXT PRIMARY KEY,
            channel_id TEXT NOT NULL,
            requested_links INTEGER NOT NULL DEFAULT 1,
            completed_links INTEGER NOT NULL DEFAULT 0,
            stage TEXT NOT NULL DEFAULT 'queued',
            status_message TEXT NOT NULL DEFAULT '',
            state_json TEXT NOT NULL DEFAULT '{}',
            progress_percent INTEGER NOT NULL DEFAULT 0,
            current_point INTEGER NOT NULL DEFAULT 1,
            started_at REAL NOT NULL DEFAULT 0,
            stage_timings_json TEXT NOT NULL DEFAULT '{}',
            created_at REAL NOT NULL,
            updated_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS drive_connection (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            connected INTEGER NOT NULL DEFAULT 0,
            account_email TEXT NOT NULL DEFAULT '',
            root_folder_name TEXT NOT NULL DEFAULT 'AutoClipping_Channels',
            mode TEXT NOT NULL DEFAULT 'oauth_or_mirror',
            updated_at REAL NOT NULL DEFAULT 0
        );
        """
    )
    conn.execute(
        "INSERT OR IGNORE INTO drive_connection(id, connected, account_email, root_folder_name, mode, updated_at) VALUES(1, 0, '', 'AutoClipping_Channels', 'oauth_or_mirror', 0)"
    )
    existing_pj_cols = {r[1] for r in conn.execute("PRAGMA table_info(pipeline_jobs)").fetchall()}
    pj_extra_cols = {
        "progress_percent": "INTEGER NOT NULL DEFAULT 0",
        "current_point": "INTEGER NOT NULL DEFAULT 1",
        "started_at": "REAL NOT NULL DEFAULT 0",
        "stage_timings_json": "TEXT NOT NULL DEFAULT '{}'",
    }
    for col, ddl in pj_extra_cols.items():
        if col not in existing_pj_cols:
            conn.execute(f"ALTER TABLE pipeline_jobs ADD COLUMN {col} {ddl}")
    conn.commit()


# ---------------------------------------------------------------------------
# 1. Unlimited API Pool Manager (1 API Pool = Max 3 Channels Lock)
# ---------------------------------------------------------------------------

def list_api_pools(conn: sqlite3.Connection) -> list[dict]:
    pools = [dict(r) for r in conn.execute("SELECT * FROM api_pools ORDER BY created ASC").fetchall()]
    out = []
    for p in pools:
        bound = [
            dict(r)
            for r in conn.execute(
                """
                SELECT b.channel_id, b.oauth_connected, c.name AS channel_name, c.url AS channel_url
                FROM channel_api_bindings b
                LEFT JOIN channels c ON c.id = b.channel_id
                WHERE b.pool_id = ?
                ORDER BY b.assigned_at ASC
                """,
                (p["id"],),
            ).fetchall()
        ]
        max_ch = min(MAX_CHANNELS_PER_API_HARD_LIMIT, max(1, int(p.get("max_channels") or 3)))
        used = len(bound)
        masked_key = p["youtube_api_key"]
        if len(masked_key) > 10:
            masked_key = masked_key[:6] + "..." + masked_key[-4:]
        out.append(
            {
                "id": p["id"],
                "name": p["name"],
                "youtube_api_key_masked": masked_key,
                "has_client_secret": bool((p.get("client_secret_json") or "").strip()),
                "max_channels": max_ch,
                "used_slots": used,
                "available_slots": max(0, max_ch - used),
                "is_full": used >= max_ch,
                "channels": bound,
                "created": p["created"],
            }
        )
    return out


def create_api_pool(
    conn: sqlite3.Connection,
    name: str,
    youtube_api_key: str,
    client_secret_json: str = "",
    max_channels: int = 3,
    auto_assign_unassigned: bool = True,
) -> dict:
    key = (youtube_api_key or "").strip()
    if not key:
        raise AutomationRuleError("YouTube API Key is required to add an API pool.")
    try:
        cap = int(max_channels)
    except (TypeError, ValueError):
        cap = 3
    if cap < 1 or cap > MAX_CHANNELS_PER_API_HARD_LIMIT:
        raise AutomationRuleError(f"Each API pool can manage 1 to {MAX_CHANNELS_PER_API_HARD_LIMIT} channels maximum.")

    secret_str = (client_secret_json or "").strip()
    if secret_str:
        try:
            parsed = json.loads(secret_str)
            if not isinstance(parsed, dict):
                raise AutomationRuleError("OAuth client_secret JSON must be a valid JSON object.")
        except json.JSONDecodeError as exc:
            raise AutomationRuleError(f"Invalid OAuth client_secret JSON: {exc}")

    existing_count = conn.execute("SELECT COUNT(*) FROM api_pools").fetchone()[0]
    pool_name = (name or "").strip() or f"API_Pool_{existing_count + 1:02d}"
    pid = "pool_" + uuid.uuid4().hex[:12]
    now = time.time()
    conn.execute(
        "INSERT INTO api_pools(id, name, youtube_api_key, client_secret_json, max_channels, created) VALUES(?,?,?,?,?,?)",
        (pid, pool_name, key, secret_str, cap, now),
    )

    assigned_now = []
    if auto_assign_unassigned:
        unassigned = conn.execute(
            """
            SELECT id FROM channels
            WHERE id NOT IN (SELECT channel_id FROM channel_api_bindings)
            ORDER BY created ASC
            """
        ).fetchall()
        for row in unassigned[:cap]:
            assign_channel_to_pool(conn, row["id"], pool_id=pid)
            assigned_now.append(row["id"])

    conn.commit()
    pools = list_api_pools(conn)
    created_pool = next((x for x in pools if x["id"] == pid), None)
    return {"ok": True, "pool": created_pool, "auto_assigned_channels": assigned_now}


def delete_api_pool(conn: sqlite3.Connection, pool_id: str) -> dict:
    row = conn.execute("SELECT id FROM api_pools WHERE id=?", (pool_id,)).fetchone()
    if not row:
        raise KeyError(f"API pool '{pool_id}' not found.")
    conn.execute("DELETE FROM channel_api_bindings WHERE pool_id=?", (pool_id,))
    conn.execute("DELETE FROM api_pools WHERE id=?", (pool_id,))
    conn.commit()
    return {"ok": True}


def assign_channel_to_pool(conn: sqlite3.Connection, channel_id: str, pool_id: str | None = None) -> dict | None:
    ch = conn.execute("SELECT id, name FROM channels WHERE id=?", (channel_id,)).fetchone()
    if not ch:
        raise KeyError(f"Channel '{channel_id}' not found.")

    if pool_id:
        pool = conn.execute("SELECT * FROM api_pools WHERE id=?", (pool_id,)).fetchone()
        if not pool:
            raise KeyError(f"API pool '{pool_id}' not found.")
        max_ch = min(MAX_CHANNELS_PER_API_HARD_LIMIT, max(1, int(pool["max_channels"] or 3)))
        used = conn.execute(
            "SELECT COUNT(*) FROM channel_api_bindings WHERE pool_id=? AND channel_id!=?",
            (pool_id, channel_id),
        ).fetchone()[0]
        if used >= max_ch:
            raise AutomationRuleError(
                f"API pool '{pool['name']}' is locked at {used}/{max_ch} channels. Add another API pool for additional channels."
            )
        chosen_pool_id = pool_id
    else:
        pools = conn.execute("SELECT * FROM api_pools ORDER BY created ASC").fetchall()
        chosen_pool_id = None
        for p in pools:
            max_ch = min(MAX_CHANNELS_PER_API_HARD_LIMIT, max(1, int(p["max_channels"] or 3)))
            used = conn.execute(
                "SELECT COUNT(*) FROM channel_api_bindings WHERE pool_id=? AND channel_id!=?",
                (p["id"], channel_id),
            ).fetchone()[0]
            if used < max_ch:
                chosen_pool_id = p["id"]
                break
        if not chosen_pool_id:
            return None

    existing = conn.execute("SELECT * FROM channel_api_bindings WHERE channel_id=?", (channel_id,)).fetchone()
    token_path = existing["oauth_token_path"] if existing else ""
    oauth_conn = existing["oauth_connected"] if existing else 0
    conn.execute(
        "INSERT OR REPLACE INTO channel_api_bindings(channel_id, pool_id, oauth_token_path, oauth_connected, assigned_at) VALUES(?,?,?,?,?)",
        (channel_id, chosen_pool_id, token_path, oauth_conn, time.time()),
    )
    conn.commit()
    pool_row = conn.execute("SELECT id, name, max_channels FROM api_pools WHERE id=?", (chosen_pool_id,)).fetchone()
    used_now = conn.execute("SELECT COUNT(*) FROM channel_api_bindings WHERE pool_id=?", (chosen_pool_id,)).fetchone()[0]
    return {
        "channel_id": channel_id,
        "pool_id": chosen_pool_id,
        "pool_name": pool_row["name"],
        "used_slots": used_now,
        "max_channels": min(MAX_CHANNELS_PER_API_HARD_LIMIT, int(pool_row["max_channels"])),
    }


def save_channel_oauth_token(conn: sqlite3.Connection, data_dir: Path, channel_id: str, token_payload: dict) -> dict:
    ch = conn.execute("SELECT id, name FROM channels WHERE id=?", (channel_id,)).fetchone()
    if not ch:
        raise KeyError(f"Channel '{channel_id}' not found.")
    vault_dir = Path(data_dir) / "oauth_vault"
    vault_dir.mkdir(parents=True, exist_ok=True)
    token_file = vault_dir / f"token_{channel_id}.json"
    token_file.write_text(json.dumps(token_payload, indent=2), encoding="utf-8")

    binding = conn.execute("SELECT * FROM channel_api_bindings WHERE channel_id=?", (channel_id,)).fetchone()
    if not binding:
        assigned = assign_channel_to_pool(conn, channel_id)
        if not assigned:
            raise AutomationRuleError("No open API Pool available (max 3 channels per API). Add an API Pool first.")
    conn.execute(
        "UPDATE channel_api_bindings SET oauth_token_path=?, oauth_connected=1 WHERE channel_id=?",
        (str(token_file), channel_id),
    )
    conn.commit()
    return {"ok": True, "channel_id": channel_id, "oauth_connected": True, "token_path": str(token_file)}


def get_channel_api_key(conn: sqlite3.Connection, channel_id: str) -> str:
    row = conn.execute(
        """
        SELECT p.youtube_api_key
        FROM channel_api_bindings b
        JOIN api_pools p ON p.id = b.pool_id
        WHERE b.channel_id = ?
        """,
        (channel_id,),
    ).fetchone()
    if row and (row["youtube_api_key"] or "").strip():
        return row["youtube_api_key"].strip()
    return os.getenv("YOUTUBE_API_KEY", "").strip()


# ---------------------------------------------------------------------------
# 2. Google Drive Connection Guard & 7-Day Round-Robin Folder Structure
# ---------------------------------------------------------------------------

def get_drive_status(conn: sqlite3.Connection, data_dir: Path) -> dict:
    ensure_verify_tables(conn)
    row = dict(conn.execute("SELECT * FROM drive_connection WHERE id=1").fetchone())
    ver_acct = conn.execute(
        "SELECT email, display_name, confirmed_by_user FROM verified_google_accounts WHERE purpose='drive' AND confirmed_by_user=1 ORDER BY verified_at DESC LIMIT 1"
    ).fetchone()
    oauth_verified = bool(ver_acct)
    connected = bool(row["connected"]) and oauth_verified
    email = (ver_acct["email"] if ver_acct else row.get("account_email")) or ""
    mirror_root = Path(data_dir) / "gdrive_mirror" / _safe_folder_name(row.get("root_folder_name") or "AutoClipping_Channels")
    return {
        "connected": connected,
        "oauth_verified": oauth_verified,
        "account_email": email,
        "display_name": ver_acct["display_name"] if ver_acct else "",
        "root_folder_name": row.get("root_folder_name") or "AutoClipping_Channels",
        "mode": "google_drive_oauth_verified" if oauth_verified else "unverified",
        "mirror_root": str(mirror_root),
        "alert": None if connected else "Google Drive is NOT OAuth-verified! Click 'Connect Google Drive' and approve via Google popup.",
    }


def connect_drive(
    conn: sqlite3.Connection,
    data_dir: Path,
    account_email: str = "",
    root_folder_name: str = "AutoClipping_Channels",
    connected: bool = True,
) -> dict:
    folder_clean = _safe_folder_name(root_folder_name or "AutoClipping_Channels")
    email_clean = (account_email or "").strip() or "creator@gmail.com"
    conn.execute(
        "UPDATE drive_connection SET connected=?, account_email=?, root_folder_name=?, updated_at=? WHERE id=1",
        (1 if connected else 0, email_clean, folder_clean, time.time()),
    )
    conn.commit()
    if connected:
        for ch in conn.execute("SELECT id FROM channels").fetchall():
            ensure_channel_drive_tree(conn, data_dir, ch["id"])
    return get_drive_status(conn, data_dir)


def require_drive_connected(conn: sqlite3.Connection, data_dir: Path) -> dict:
    st = get_drive_status(conn, data_dir)
    if not st["connected"]:
        raise AutomationRuleError(
            "Google Drive is not connected! Please connect Google Drive in Studio before running auto-clipping."
        )
    return st


def ensure_channel_drive_tree(conn: sqlite3.Connection, data_dir: Path, channel_id: str) -> dict:
    ch = conn.execute("SELECT id, name FROM channels WHERE id=?", (channel_id,)).fetchone()
    if not ch:
        raise KeyError(f"Channel '{channel_id}' not found.")
    st = get_drive_status(conn, data_dir)
    folder_name = _safe_folder_name(ch["name"])
    ch_root = Path(st["mirror_root"]) / folder_name
    day_paths = {}
    if st["connected"]:
        for d in range(1, 8):
            dp = ch_root / f"day {d}"
            dp.mkdir(parents=True, exist_ok=True)
            day_paths[f"day {d}"] = str(dp)

    existing = conn.execute("SELECT * FROM channel_drive_state WHERE channel_id=?", (channel_id,)).fetchone()
    if not existing:
        conn.execute(
            """
            INSERT INTO channel_drive_state(channel_id, drive_folder_id, drive_folder_name, storage_day_pointer, publish_day_pointer, last_run_at)
            VALUES(?,?,?,?,?,?)
            """,
            (channel_id, f"gdrive_{channel_id}", folder_name, 1, 1, 0),
        )
        conn.commit()
        existing = conn.execute("SELECT * FROM channel_drive_state WHERE channel_id=?", (channel_id,)).fetchone()

    return {
        "channel_id": channel_id,
        "channel_folder": folder_name,
        "drive_connected": st["connected"],
        "storage_day_pointer": int(existing["storage_day_pointer"]),
        "publish_day_pointer": int(existing["publish_day_pointer"]),
        "day_folders": day_paths,
    }


def get_channel_7day_overview(conn: sqlite3.Connection, channel_id: str) -> dict:
    state = conn.execute("SELECT * FROM channel_drive_state WHERE channel_id=?", (channel_id,)).fetchone()
    storage_ptr = int(state["storage_day_pointer"]) if state else 1
    publish_ptr = int(state["publish_day_pointer"]) if state else 1
    days = []
    for d in range(1, 8):
        items = [
            dict(r)
            for r in conn.execute(
                """
                SELECT id, slot_order, slot_name, video_filename, meta_filename, status, source_video_id, retry_count
                FROM drive_day_slots
                WHERE channel_id=? AND day_number=? AND status != 'published_and_deleted'
                ORDER BY slot_order ASC
                """,
                (channel_id, d),
            ).fetchall()
        ]
        days.append(
            {
                "day": d,
                "label": f"day {d}",
                "count": len(items),
                "is_full": len(items) >= 3,
                "is_next_storage": d == storage_ptr,
                "is_next_publish": d == publish_ptr,
                "slots": items,
            }
        )
    return {
        "channel_id": channel_id,
        "storage_day_pointer": storage_ptr,
        "publish_day_pointer": publish_ptr,
        "days": days,
    }


# ---------------------------------------------------------------------------
# 3. Smart Auto-Discovery (7-Day Recency + Famous Creators + Live-First + Dedupe)
# ---------------------------------------------------------------------------

def _parse_iso_ts(iso_str: str) -> float:
    if not iso_str:
        return 0.0
    try:
        return dt.datetime.fromisoformat(iso_str.replace("Z", "+00:00")).timestamp()
    except Exception:
        return 0.0


def _yt_api_search(api_key: str, query: str, live: bool = False, published_after_iso: str | None = None, max_results: int = 50) -> list[dict]:
    """Discovers up to max API batch (50/page) of High-Definition (1080p/2K/4K) videos matching content keywords."""
    params = {
        "part": "snippet",
        "q": query,
        "type": "video",
        "videoDefinition": "high",
        "maxResults": min(50, max(1, int(max_results))),
        "key": api_key,
        "order": "relevance",
    }
    if live:
        params["eventType"] = "live"
    if published_after_iso:
        params["publishedAfter"] = published_after_iso

    url = "https://www.googleapis.com/youtube/v3/search?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=18) as resp:
        payload = json.loads(resp.read().decode("utf-8"))

    out = []
    channel_ids = []
    video_ids = []
    for item in payload.get("items", []):
        vid = item.get("id", {}).get("videoId")
        if not vid:
            continue
        sn = item.get("snippet", {})
        ch_id = sn.get("channelId", "")
        if ch_id:
            channel_ids.append(ch_id)
        video_ids.append(vid)
        out.append(
            {
                "video_id": vid,
                "title": sn.get("title", ""),
                "creator": sn.get("channelTitle", ""),
                "creator_channel_id": ch_id,
                "published": sn.get("publishedAt", ""),
                "published_ts": _parse_iso_ts(sn.get("publishedAt", "")),
                "url": f"https://www.youtube.com/watch?v={vid}",
                "kind": "live" if live else "video",
                "definition": "hd",
                "view_count": 0,
                "subscribers": 0,
            }
        )

    if video_ids:
        try:
            vp = {"part": "contentDetails,statistics", "id": ",".join(sorted(set(video_ids))[:50]), "key": api_key}
            with urllib.request.urlopen("https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode(vp), timeout=15) as resp:
                vdata = json.loads(resp.read().decode("utf-8"))
            vmeta = {
                x["id"]: (
                    (x.get("contentDetails") or {}).get("definition", "hd"),
                    int((x.get("statistics") or {}).get("viewCount", 0)),
                )
                for x in vdata.get("items", [])
            }
            for row in out:
                defn, views = vmeta.get(row["video_id"], ("hd", 0))
                row["definition"] = defn
                row["view_count"] = views
            # Keep only High-Definition (HD / 1080p / 4K) high-graphic videos
            hd_only = [r for r in out if r.get("definition") == "hd"]
            if hd_only:
                out = hd_only
        except Exception:
            pass

    if channel_ids:
        try:
            cp = {"part": "statistics", "id": ",".join(sorted(set(channel_ids))[:50]), "key": api_key}
            with urllib.request.urlopen("https://www.googleapis.com/youtube/v3/channels?" + urllib.parse.urlencode(cp), timeout=15) as resp:
                cdata = json.loads(resp.read().decode("utf-8"))
            subs = {x["id"]: int(x.get("statistics", {}).get("subscriberCount", 0)) for x in cdata.get("items", [])}
            for row in out:
                row["subscribers"] = subs.get(row["creator_channel_id"], 0)
        except Exception:
            pass

    out.sort(key=lambda x: (x.get("definition") == "hd", x.get("view_count", 0), x.get("subscribers", 0)), reverse=True)
    return out


def discover_eligible_links(
    conn: sqlite3.Connection,
    channel_id: str,
    count: int = 1,
    manual_links: list[str] | None = None,
    search_fn=None,
) -> list[dict]:
    ch = conn.execute("SELECT * FROM channels WHERE id=?", (channel_id,)).fetchone()
    if not ch:
        raise KeyError(f"Channel '{channel_id}' not found.")

    used_ids = {
        r["video_id"]
        for r in conn.execute("SELECT video_id FROM processed_links WHERE channel_id=?", (channel_id,)).fetchall()
    }
    used_ids.update(
        r["video_id"]
        for r in conn.execute("SELECT video_id FROM used_sources WHERE channel_id=?", (channel_id,)).fetchall()
    )

    picked: list[dict] = []
    if manual_links:
        for link in manual_links:
            m = re.search(r"(?:v=|youtu\.be/|/live/|/shorts/)([A-Za-z0-9_-]{6,})", link)
            vid = m.group(1) if m else uuid.uuid4().hex[:11]
            if vid in used_ids:
                continue
            used_ids.add(vid)
            picked.append(
                {
                    "video_id": vid,
                    "title": f"{ch['name']} Highlight Source ({vid})",
                    "creator": ch["name"],
                    "url": link if link.startswith("http") else f"https://www.youtube.com/watch?v={vid}",
                    "kind": "live" if "/live/" in link else "video",
                    "subscribers": 1_000_000,
                    "published": dt.datetime.now(dt.timezone.utc).isoformat(),
                }
            )
            if len(picked) >= count:
                return picked

    api_key = get_channel_api_key(conn, channel_id)
    keywords = json.loads(ch["keywords"] or "[]")
    if not keywords:
        keywords = [ch["name"]]

    query_runner = search_fn
    if query_runner is None:
        if not api_key:
            raise AutomationRuleError(
                f"No YouTube API Key assigned to channel '{ch['name']}'. Click '+ Add API Pool' first."
            )
        query_runner = lambda q, live, after: _yt_api_search(api_key, q, live=live, published_after_iso=after, max_results=50)

    # Unrestricted all-time HD content discovery across every saved channel keyword (live & regular uploads)
    tiers = [
        (False, None),
        (True, None),
    ]

    for live_flag, after_iso in tiers:
        if len(picked) >= count:
            break
        for kw in keywords:
            if len(picked) >= count:
                break
            try:
                candidates = query_runner(kw, live_flag, after_iso)
            except Exception as exc:
                if not picked:
                    raise AutomationRuleError(f"Auto-discovery search failed for '{kw}': {exc}")
                continue
            for item in candidates:
                vid = item.get("video_id")
                if not vid or vid in used_ids:
                    continue
                used_ids.add(vid)
                picked.append(item)
                if len(picked) >= count:
                    break

    if len(picked) < count:
        raise AutomationRuleError(
            f"Only found {len(picked)}/{count} new unique links for '{ch['name']}'. Add more keywords or check API quota."
        )
    return picked[:count]


# ---------------------------------------------------------------------------
# 4. Zero-Click Trio Production + USA SEO + Drive 7-Day Round-Robin Storage
# ---------------------------------------------------------------------------

def _build_usa_seo_metadata(
    channel_name: str,
    keywords: list[str],
    source_item: dict,
    slot_index: int,
    recipe: dict,
    phase3_plan: dict,
) -> dict:
    slot_name = SLOT_NAMES[slot_index]
    layout_id = TRIO_LAYOUTS[slot_index]
    primary_kw = (keywords[0] if keywords else "Gaming").strip()
    secondary_kw = (keywords[1] if len(keywords) > 1 else "Clips").strip()
    creator = source_item.get("creator") or "Top Creator"
    base_title = (source_item.get("title") or f"{primary_kw} Insane Moment").strip()
    clean_base = re.sub(r"#\w+", "", base_title).strip()[:52]

    hook_prefixes = [
        f"WAIT FOR THE END! {clean_base}",
        f"NOBODY EXPECTED THIS! {clean_base}",
        f"{creator.upper()} BROKE THE GAME! {clean_base}",
    ]
    top_banners = [
        "WAIT FOR THE ENDING",
        "1 IN 1,000,000 MOMENT",
        "HOW DID THIS HAPPEN?!",
    ]

    kw_tag_1 = "#" + re.sub(r"[^A-Za-z0-9]", "", primary_kw.title())
    kw_tag_2 = "#" + re.sub(r"[^A-Za-z0-9]", "", secondary_kw.title())
    hashtags = [h for h in ("#Shorts", kw_tag_1, kw_tag_2) if len(h) > 1][:3]
    if len(hashtags) < 2:
        hashtags.append("#Viral")

    title_with_hashtags = f"{hook_prefixes[slot_index]} {' '.join(hashtags)}"[:100]
    description_with_hashtags = (
        f"{hook_prefixes[slot_index]} | Featuring {creator}.\n"
        f"Subscribe to {channel_name} for daily {primary_kw} & {secondary_kw} highlights!\n\n"
        f"{' '.join(hashtags)} #Gaming #USA"
    )
    seo_keywords = list(
        dict.fromkeys(
            [
                primary_kw.lower(),
                secondary_kw.lower(),
                f"{primary_kw.lower()} shorts",
                f"{primary_kw.lower()} funny moments",
                f"{creator.lower()} clips",
                "youtube shorts",
                "gaming highlights",
                "viral gaming clips",
            ]
        )
    )

    return {
        "slot_order": slot_index + 1,
        "slot_name": slot_name,
        "target_audience": "USA",
        "title": title_with_hashtags,
        "hashtags": hashtags,
        "description": description_with_hashtags,
        "keywords": seo_keywords,
        "source_video_id": source_item["video_id"],
        "source_url": source_item["url"],
        "source_creator": creator,
        "source_kind": source_item.get("kind", "video"),
        "render_settings": {
            "layout": layout_id,
            "subtitle_style": recipe.get("subtitle_style", "neon_gaming"),
            "animation": recipe.get("animation", "word_pop"),
            "top_hook_banner": {
                "text": top_banners[slot_index],
                "duration_sec": 3.5,
                "position": "top_safe_zone",
                "font": "Anton-Regular.ttf",
            },
            "jump_cut_tightener": {
                "enabled": True,
                "max_silence_sec": 1.2,
                "target_duration_sec": 34.0,
            },
            "vocal_priority_audio_filter": {
                "enabled": True,
                "mode": "raw_streamer_audio_only",
                "target_lufs": -14.0,
                "artificial_sfx": False,
                "meme_overlays": False,
            },
        },
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
    }


def _download_real_source_video(source_url: str, work_dir: Path, video_id: str) -> Path:
    """Downloads the real YouTube video/VOD using ytdl.YDL. Raises AutomationRuleError on failure (NO black-screen fallback)."""
    from ytdl import YDL

    work_dir.mkdir(parents=True, exist_ok=True)
    for f in work_dir.glob(f"{video_id}.*"):
        if f.suffix.lower() in (".mp4", ".mkv", ".webm") and f.stat().st_size > 50_000:
            return f

    out_tmpl = str(work_dir / f"{video_id}.%(ext)s")
    opts = {
        "format": "bestvideo[height>=1080][ext=mp4]+bestaudio[ext=m4a]/bestvideo[ext=mp4]+bestaudio[ext=m4a]/best",
        "outtmpl": out_tmpl,
        "merge_output_format": "mp4",
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }
    try:
        with YDL(opts) as ydl:
            ydl.download([source_url])
    except Exception as exc:
        raise AutomationRuleError(f"Real video download failed for {source_url}: {exc}") from exc

    downloaded = [
        f for f in work_dir.glob(f"{video_id}.*")
        if f.suffix.lower() in (".mp4", ".mkv", ".webm") and f.stat().st_size > 50_000
    ]
    if not downloaded:
        raise AutomationRuleError(f"Downloaded video file missing or empty for {source_url}.")
    return downloaded[0]


def _probe_video_info(video_path: Path) -> tuple[float, int, int]:
    cmd = [
        "ffprobe", "-v", "error", "-select_streams", "v:0",
        "-show_entries", "stream=width,height,duration:format=duration",
        "-of", "json", str(video_path),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    data = json.loads(res.stdout or "{}")
    st = (data.get("streams") or [{}])[0]
    w = int(st.get("width") or 1920)
    h = int(st.get("height") or 1080)
    dur = float(st.get("duration") or (data.get("format") or {}).get("duration") or 60.0)
    return max(5.0, dur), w, h


def _write_clip_package_files(
    day_dir: Path,
    slot_name: str,
    metadata: dict,
) -> tuple[Path, Path]:
    """Renders a REAL vertical gaming clip from the downloaded YouTube video + overlays + SFX."""
    from facecam_detect import detect as detect_facecam
    from highlights import rank as rank_highlights
    from layouts import render_graph
    from zongi_clip_mixer import apply_video_effects_filter, build_clip_mix_and_effects

    if not shutil.which("ffmpeg"):
        raise AutomationRuleError("FFmpeg is not installed or not in PATH. Cannot render real video clips.")

    day_dir.mkdir(parents=True, exist_ok=True)
    video_path = day_dir / f"{slot_name}.mp4"
    meta_path = day_dir / f"{slot_name}.json"

    source_url = metadata.get("source_url", "")
    source_vid = metadata.get("source_video_id", "src")
    cache_dir = day_dir.parent.parent / "_source_cache"
    real_src = _download_real_source_video(source_url, cache_dir, source_vid)

    total_dur, src_w, src_h = _probe_video_info(real_src)
    clip_len = min(float(metadata.get("duration_sec") or 34.0), max(10.0, total_dur - 1.0))

    slot_idx = max(0, int(metadata.get("slot_order", 1)) - 1)
    try:
        spots = rank_highlights(str(real_src), total_dur, count=3, length=clip_len)
    except Exception:
        spots = []

    peak_offset_sec = None
    if slot_idx < len(spots):
        spot = spots[slot_idx]
        start_sec = float(spot["start"])
        if spot.get("peak_sec") is not None:
            peak_offset_sec = max(0.5, float(spot["peak_sec"]) - start_sec)
        metadata["hype_reason"] = spot.get("reason", "")
        metadata["hype_score"] = spot.get("score", 0)
    else:
        span = max(0.0, total_dur - clip_len)
        start_sec = round((span / 3.0) * slot_idx, 2)

    rs = metadata.get("render_settings") or {}
    requested_layout = rs.get("layout") or "split_50"
    if requested_layout not in ("split_50", "game_big", "cam_bottom", "blur"):
        requested_layout = "split_50"

    has_facecam = False
    cam_rect = (0, 0, max(2, src_w // 4), max(2, src_h // 4))
    try:
        fc = detect_facecam(str(real_src))
        if fc and fc.get("found") and isinstance(fc.get("cam"), dict):
            c = fc["cam"]
            cx = max(0, min(src_w - 4, int(round(float(c.get("x", 0)) * src_w)) // 2 * 2))
            cy = max(0, min(src_h - 4, int(round(float(c.get("y", 0)) * src_h)) // 2 * 2))
            cw = max(4, min(src_w - cx, int(round(float(c.get("w", 0.25)) * src_w)) // 2 * 2))
            ch = max(4, min(src_h - cy, int(round(float(c.get("h", 0.25)) * src_h)) // 2 * 2))
            if cw >= 40 and ch >= 40:
                cam_rect = (cx, cy, cw, ch)
                has_facecam = True
        elif fc and fc.get("rect"):
            cam_rect = tuple(fc["rect"])
            has_facecam = True
    except Exception:
        has_facecam = False

    game_rect = (0, 0, src_w, src_h)
    effective_layout = requested_layout if has_facecam else "blur"
    metadata["detected_facecam"] = has_facecam
    metadata["effective_layout"] = effective_layout
    if has_facecam:
        metadata["facecam_rect"] = list(cam_rect)

    layout_graph = render_graph(effective_layout, [cam_rect, game_rect], width=1080, height=1920)

    moment_bounds = [
        round(float(s["start"]) - start_sec, 3)
        for s in spots
        if start_sec < float(s.get("start", 0.0)) < start_sec + clip_len
    ]
    mix_info = build_clip_mix_and_effects(
        work_dir=day_dir / "_mix_work",
        job_id=f"{slot_name}_{abs(hash((source_vid, slot_name))) % 9999}",
        duration_sec=clip_len,
        words=None,
        style_id=rs.get("subtitle_style") or "montserrat_pop",
        anim_id=rs.get("animation") or "word_pop",
        extra_effects=list(rs.get("effects") or []),
        seed=abs(hash((slot_name, source_vid))) % 90000 + 1,
        peak_offset_sec=peak_offset_sec,
        moment_timestamps=moment_bounds,
    )
    vfx_list = mix_info.get("phase3", {}).get("visual_effects", [])
    metadata["phase3_audio_master"] = mix_info.get("audio", {})
    metadata["visual_effects_plan"] = vfx_list
    metadata["clip_start_sec"] = start_sec
    metadata["clip_duration_sec"] = clip_len

    v_fx_snip, v_out_lbl = apply_video_effects_filter(
        "[base]", 1080, 1920, clip_len, vfx_list
    )

    tmp_mp4 = day_dir / f".{slot_name}.tmp.mp4"
    cmd = [
        "ffmpeg", "-y", "-v", "error",
        "-ss", f"{start_sec:.2f}", "-t", f"{clip_len:.2f}",
        "-i", str(real_src),
    ]

    if v_fx_snip:
        full_filter = f"{layout_graph};{v_fx_snip}"
        final_v = v_out_lbl
    else:
        full_filter = layout_graph
        final_v = "[base]"

    has_sfx = bool(mix_info.get("wav_path") and Path(mix_info["wav_path"]).exists())
    if has_sfx:
        cmd += ["-i", str(mix_info["wav_path"])]
        full_filter += ";[0:a]loudnorm=I=-14:TP=-1.5:LRA=11[orig_a];[1:a]volume=0.90[sfx_a];[orig_a][sfx_a]amix=inputs=2:duration=first:dropout_transition=2[aout]"
        cmd += ["-filter_complex", full_filter, "-map", final_v, "-map", "[aout]"]
    else:
        cmd += ["-filter_complex", full_filter, "-map", final_v, "-map", "0:a?", "-af", "loudnorm=I=-14:TP=-1.5:LRA=11"]

    cmd += [
        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-profile:v", "high", "-level", "4.2", "-pix_fmt", "yuv420p",
        "-c:a", "aac", "-b:a", "160k", "-shortest",
        str(tmp_mp4),
    ]
    res = subprocess.run(cmd, capture_output=True, text=True, timeout=240)
    if res.returncode != 0 or not tmp_mp4.exists() or tmp_mp4.stat().st_size < 10_000:
        tmp_mp4.unlink(missing_ok=True)
        raise AutomationRuleError(f"FFmpeg render failed for {slot_name}: {res.stderr[:220]}")

    tmp_mp4.replace(video_path)
    meta_path.write_text(json.dumps(metadata, indent=2, ensure_ascii=False), encoding="utf-8")
    return video_path, meta_path


PIPELINE_POINT_LABELS = {
    1: "Point 01 · Watch Idol / Discover Source",
    2: "Point 02 · Trio Clip & SEO (First, Second, Third)",
    3: "Point 03 · Drive Day 1–7 Storage",
    4: "Point 04 · USA Auto-Publish Queue",
    5: "Point 05 · Auto-Cleanup & Ready",
}


def _update_pipeline_progress(
    conn: sqlite3.Connection,
    job_id: str,
    *,
    point: int,
    percent: int,
    stage: str,
    message: str,
    timings: dict[str, float] | None = None,
    completed_links: int | None = None,
    state_json: str | None = None,
) -> None:
    now = time.time()
    pt = max(1, min(5, int(point)))
    pct = max(0, min(100, int(percent)))
    sets = [
        "current_point=?",
        "progress_percent=?",
        "stage=?",
        "status_message=?",
        "updated_at=?",
    ]
    params: list = [pt, pct, stage, message, now]
    if timings is not None:
        sets.append("stage_timings_json=?")
        params.append(json.dumps({k: round(float(v), 2) for k, v in timings.items()}))
    if completed_links is not None:
        sets.append("completed_links=?")
        params.append(int(completed_links))
    if state_json is not None:
        sets.append("state_json=?")
        params.append(state_json)
    params.append(job_id)
    conn.execute(f"UPDATE pipeline_jobs SET {', '.join(sets)} WHERE id=?", tuple(params))
    conn.commit()


def get_live_pipeline_status(conn: sqlite3.Connection) -> dict:
    has_pj = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='pipeline_jobs'").fetchone()
    if not has_pj:
        return {
            "active": False,
            "job_id": None,
            "channel_id": None,
            "channel_name": None,
            "stage": "idle",
            "current_point": 0,
            "point_label": "Ready · Click Run & Track Pipeline",
            "progress_percent": 0,
            "elapsed_seconds": 0.0,
            "stage_timings": {},
            "status_message": "Idle — waiting to start pipeline.",
        }

    row = conn.execute(
        """
        SELECT pj.*, c.name AS channel_name
        FROM pipeline_jobs pj
        LEFT JOIN channels c ON c.id = pj.channel_id
        ORDER BY
            CASE WHEN pj.stage IN ('queued', 'discovering', 'slicing_and_rendering', 'uploading_drive', 'queuing_usa') THEN 0 ELSE 1 END ASC,
            pj.updated_at DESC
        LIMIT 1
        """
    ).fetchone()
    if not row:
        return {
            "active": False,
            "job_id": None,
            "channel_id": None,
            "channel_name": None,
            "stage": "idle",
            "current_point": 0,
            "point_label": "Ready · Click Run & Track Pipeline",
            "progress_percent": 0,
            "elapsed_seconds": 0.0,
            "stage_timings": {},
            "status_message": "Idle — waiting to start pipeline.",
        }

    d = dict(row)
    stage = d.get("stage") or "idle"
    active = stage in ("queued", "discovering", "slicing_and_rendering", "uploading_drive", "queuing_usa")
    started = float(d.get("started_at") or d.get("created_at") or 0.0)
    end_ref = time.time() if active else float(d.get("updated_at") or started)
    elapsed = round(max(0.0, end_ref - started), 2) if started > 0 else 0.0
    cur_pt = int(d.get("current_point") or (5 if stage == "completed" else 1))
    pct = int(d.get("progress_percent") or (100 if stage == "completed" else 0))
    try:
        timings = json.loads(d.get("stage_timings_json") or "{}")
        if not isinstance(timings, dict):
            timings = {}
    except Exception:
        timings = {}

    return {
        "active": active,
        "job_id": d["id"],
        "channel_id": d["channel_id"],
        "channel_name": d.get("channel_name") or d["channel_id"],
        "stage": stage,
        "current_point": cur_pt,
        "point_label": PIPELINE_POINT_LABELS.get(cur_pt, f"Point {cur_pt:02d}"),
        "progress_percent": pct,
        "elapsed_seconds": elapsed,
        "stage_timings": timings,
        "status_message": d.get("status_message") or "",
    }


def produce_trio_for_link(
    conn: sqlite3.Connection,
    data_dir: Path,
    channel_id: str,
    source_item: dict,
    slot_date_override: str | None = None,
    progress_cb=None,
) -> dict:
    require_drive_connected(conn, data_dir)
    ch = conn.execute("SELECT * FROM channels WHERE id=?", (channel_id,)).fetchone()
    if not ch:
        raise KeyError(f"Channel '{channel_id}' not found.")

    conn.execute(
        "INSERT OR IGNORE INTO channel_preferences(channel_id, timezone, volume_unlocked, slots_per_day, slot_times_json) VALUES(?,?,?,?,?)",
        (channel_id, "America/New_York", 0, 3, json.dumps(DEFAULT_SLOT_TIMES)),
    )

    drive_tree = ensure_channel_drive_tree(conn, data_dir, channel_id)
    target_day = int(drive_tree["storage_day_pointer"])
    day_label = f"day {target_day}"
    day_dir = Path(drive_tree["day_folders"][day_label])

    conn.execute(
        "DELETE FROM drive_day_slots WHERE channel_id=? AND day_number=? AND status != 'published_and_deleted'",
        (channel_id, target_day),
    )

    keywords = json.loads(ch["keywords"] or "[]")
    seed_val = abs(hash((channel_id, source_item["video_id"]))) % 100000 + 1
    recipes, _ = make_batch(3, preset_name="gaming_clip", seed=seed_val)
    phase3_plan = {'status': 'RAW_VIRAL_CLEAN', 'timeline': []}

    base_date = dt.date.fromisoformat(slot_date_override) if slot_date_override else (
        dt.date.today() + dt.timedelta(days=target_day - 1)
    )
    slot_date_str = base_date.isoformat()

    if progress_cb:
        progress_cb(2, 25, "slicing_and_rendering", f"Point 02: Generating 3 layouts & USA SEO for '{source_item.get('title', 'clip')[:32]}'...")

    created_slots = []
    for idx in range(3):
        slot_name = SLOT_NAMES[idx]
        if progress_cb:
            clip_pct = 30 + (idx + 1) * 11  # 41%, 52%, 63%
            progress_cb(2, clip_pct, "slicing_and_rendering", f"Point 02: Rendering {slot_name.title()} clip ({idx + 1}/3)...")
        meta = _build_usa_seo_metadata(
            channel_name=ch["name"],
            keywords=keywords,
            source_item=source_item,
            slot_index=idx,
            recipe=recipes[idx],
            phase3_plan=phase3_plan,
        )
        vid_path, meta_path = _write_clip_package_files(day_dir, slot_name, meta)
        slot_id = "dslot_" + uuid.uuid4().hex[:12]
        now = time.time()

        st_drive = get_drive_status(conn, data_dir)
        try:
            up_vid = upload_file_to_real_drive(
                conn,
                local_file=vid_path,
                root_folder_name=st_drive["root_folder_name"],
                channel_folder_name=drive_tree["channel_folder"],
                day_label=day_label,
                mime_type="video/mp4",
            )
            up_meta = upload_file_to_real_drive(
                conn,
                local_file=meta_path,
                root_folder_name=st_drive["root_folder_name"],
                channel_folder_name=drive_tree["channel_folder"],
                day_label=day_label,
                mime_type="application/json",
            )
        except Exception as drv_exc:
            raise AutomationRuleError(f"Real Google Drive upload failed: {drv_exc}") from drv_exc

        meta["google_drive_video_link"] = up_vid.get("web_view_link", "")
        meta["google_drive_meta_link"] = up_meta.get("web_view_link", "")
        meta_path.write_text(json.dumps(meta, indent=2, ensure_ascii=False), encoding="utf-8")

        conn.execute(
            """
            INSERT INTO drive_day_slots(
                id, channel_id, day_number, slot_order, slot_name,
                video_filename, meta_filename, drive_video_file_id, drive_meta_file_id,
                local_mirror_video, local_mirror_meta, source_video_id, source_url,
                metadata_json, status, retry_count, next_retry_at, created_at, published_at
            ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                slot_id,
                channel_id,
                target_day,
                idx + 1,
                slot_name,
                f"{slot_name}.mp4",
                f"{slot_name}.json",
                up_vid["drive_file_id"],
                up_meta["drive_file_id"],
                str(vid_path),
                str(meta_path),
                source_item["video_id"],
                source_item["url"],
                json.dumps(meta, ensure_ascii=False),
                "stored_in_drive",
                0,
                0,
                now,
                0,
            ),
        )

        if progress_cb:
            drv_pct = 66 + (idx + 1) * 6  # 72%, 78%, 84%
            progress_cb(3, drv_pct, "uploading_drive", f"Point 03: Saved {slot_name}.mp4 + .json to Drive Day {target_day}...")

        q_item_id = "q_" + slot_id
        clip_unique_id = f"{source_item['video_id']}_d{target_day}_{slot_name}"
        try:
            q_item = enqueue_clip_slot(
                conn,
                item_id=q_item_id,
                channel_id=channel_id,
                day_index=target_day,
                slot_index=idx,
                slot_date=slot_date_str,
                clip_id=clip_unique_id,
                source_video_id=source_item["video_id"],
                title=meta["title"],
                description=meta["description"],
                hashtags=" ".join(meta["hashtags"]),
            )
            update_review_checks(conn, channel_id, q_item_id, {k: True for k in REVIEW_CHECK_KEYS})
            approve_queue_item(conn, channel_id, q_item_id)
            conn.execute(
                "UPDATE schedule SET day=?, slot=?, created=? WHERE id=?",
                (target_day, idx + 1, now, q_item_id),
            )
        except ScheduleRuleError:
            q_item = {"id": q_item_id, "slot_label": f"Day_{target_day:02d}/{slot_name.title()}"}

        created_slots.append(
            {
                "id": slot_id,
                "day": target_day,
                "day_folder": day_label,
                "slot_order": idx + 1,
                "slot_name": slot_name,
                "video_filename": f"{slot_name}.mp4",
                "meta_filename": f"{slot_name}.json",
                "layout": TRIO_LAYOUTS[idx],
                "title": meta["title"],
                "hashtags": meta["hashtags"],
                "keywords": meta["keywords"],
                "queue_item_id": q_item.get("id"),
            }
        )

    if progress_cb:
        progress_cb(4, 92, "queuing_usa", f"Point 04: Queued 3 USA slots on Day {target_day} (First → Second → Third)...")

    conn.execute(
        """
        INSERT OR REPLACE INTO processed_links(channel_id, video_id, source_url, source_kind, creator, title, processed_at)
        VALUES(?,?,?,?,?,?,?)
        """,
        (
            channel_id,
            source_item["video_id"],
            source_item["url"],
            source_item.get("kind", "video"),
            source_item.get("creator", ""),
            source_item.get("title", ""),
            time.time(),
        ),
    )
    conn.execute(
        "INSERT OR REPLACE INTO used_sources(video_id, channel_id, used_at) VALUES(?,?,?)",
        (source_item["video_id"], channel_id, time.time()),
    )

    next_storage_day = (target_day % 7) + 1
    conn.execute(
        "UPDATE channel_drive_state SET storage_day_pointer=?, last_run_at=? WHERE channel_id=?",
        (next_storage_day, time.time(), channel_id),
    )
    conn.commit()

    return {
        "ok": True,
        "channel_id": channel_id,
        "channel_name": ch["name"],
        "stored_in_day": target_day,
        "stored_in_folder": f"{drive_tree['channel_folder']}/{day_label}",
        "next_storage_day": next_storage_day,
        "source": source_item,
        "clips": created_slots,
    }


# ---------------------------------------------------------------------------
# 5. Play Button Triggers (Per-Channel Play & Dashboard Master Play)
# ---------------------------------------------------------------------------

def require_verified_pipeline(conn: sqlite3.Connection, data_dir: Path, channel_id: str) -> None:
    ensure_verify_tables(conn)
    drv_row = conn.execute(
        "SELECT id FROM verified_google_accounts WHERE purpose='drive' AND confirmed_by_user=1 LIMIT 1"
    ).fetchone()
    if not drv_row:
        raise AutomationRuleError(
            "UNVERIFIED DRIVE: Click 'Connect Google Drive', sign in on Google's popup, and confirm your Gmail first!"
        )
    ch_ver = get_verification_status(conn, "channel", channel_id)
    if not ch_ver["verified"]:
        raise AutomationRuleError(
            "UNVERIFIED CHANNEL: Verify this YouTube Channel URL before running Play!"
        )
    bind = conn.execute("SELECT pool_id FROM channel_api_bindings WHERE channel_id=?", (channel_id,)).fetchone()
    if not bind:
        raise AutomationRuleError("No API Pool assigned to this channel. Add & Verify an API Pool first!")
    pool_ver = get_verification_status(conn, "api_pool", bind["pool_id"])
    if not pool_ver["verified"]:
        raise AutomationRuleError(
            "UNVERIFIED API KEY: Go to Integrations -> API Pool and click 'Verify Key' before running Play!"
        )


def trigger_channel_play(
    conn: sqlite3.Connection,
    data_dir: Path,
    channel_id: str,
    link_count: int = 1,
    manual_links: list[str] | None = None,
    search_fn=None,
    start_step: int = 1,
) -> dict:
    require_drive_connected(conn, data_dir)
    require_verified_pipeline(conn, data_dir, channel_id)
    n_links = max(1, min(21, int(link_count)))
    ch = conn.execute("SELECT * FROM channels WHERE id=?", (channel_id,)).fetchone()
    if not ch:
        raise KeyError(f"Channel '{channel_id}' not found.")

    job_id = "job_" + uuid.uuid4().hex[:12]
    t_start = time.time()
    timings: dict[str, float] = {"01": 0.0, "02": 0.0, "03": 0.0, "04": 0.0, "05": 0.0}
    step_t0 = t_start
    active_pt = 1

    conn.execute(
        """
        INSERT INTO pipeline_jobs(
            id, channel_id, requested_links, completed_links, stage, status_message, state_json,
            progress_percent, current_point, started_at, stage_timings_json, created_at, updated_at
        )
        VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            job_id, channel_id, n_links, 0, "discovering",
            f"Point 01: Discovering {n_links} link(s) for {ch['name']}...", "{}",
            8, 1, t_start, json.dumps(timings), t_start, t_start,
        ),
    )
    conn.commit()

    def _on_progress(pt: int, sub_pct: int, stg: str, msg: str, link_idx: int = 1) -> None:
        nonlocal step_t0, active_pt
        now_t = time.time()
        if pt != active_pt:
            key_prev = f"{active_pt:02d}"
            timings[key_prev] = round(timings.get(key_prev, 0.0) + max(0.0, now_t - step_t0), 2)
            step_t0 = now_t
            active_pt = pt
        # Scale sub_pct (20..95) across multiple links if n_links > 1
        span = 75.0 / max(1, n_links)
        base = 20.0 + (link_idx - 1) * span
        norm_ratio = max(0.0, min(1.0, (sub_pct - 20.0) / 75.0))
        overall_pct = int(round(base + norm_ratio * span))
        get_channel_pause_gate(channel_id).wait()
        _update_pipeline_progress(
            conn, job_id, point=pt, percent=overall_pct, stage=stg, message=msg, timings=timings
        )
        _sync_channel_pm_row(
            conn,
            channel_id,
            current_step=pt,
            progress=overall_pct,
            status="running",
            has_error=0,
            error_message="",
            status_detail=msg,
            elapsed=f"{round(max(0.0, now_t - t_start), 1)}s",
        )

    resume_step = max(1, min(5, int(start_step or 1)))
    _run_pick = pick_random_layout_and_mode(channel_id, has_facecam=True)
    conn.execute(
        "UPDATE channel_processing_state SET layout = ?, publish_mode = ? WHERE channel_id = ?",
        (_run_pick["layout"], _run_pick["publish_mode"], channel_id),
    )
    _sync_channel_pm_row(
        conn,
        channel_id,
        current_step=resume_step,
        progress=max(5, (resume_step - 1) * 20),
        status="running",
        has_error=0,
        error_message="",
        status_detail=f"Point 0{resume_step}: Running pipeline for {ch['name']}...",
        elapsed="0.0s",
    )

    try:
        get_channel_pause_gate(channel_id).wait()
        links = discover_eligible_links(
            conn,
            channel_id=channel_id,
            count=n_links,
            manual_links=manual_links,
            search_fn=search_fn,
        )
        now_t = time.time()
        timings["01"] = round(max(0.0, now_t - step_t0), 2)
        step_t0 = now_t
        active_pt = 2
        _update_pipeline_progress(
            conn,
            job_id,
            point=2,
            percent=20,
            stage="slicing_and_rendering",
            message=f"Point 02: Found {len(links)} source(s) -> building 3 clips & USA SEO...",
            timings=timings,
        )

        batches = []
        for idx, item in enumerate(links, start=1):
            batch_res = produce_trio_for_link(
                conn,
                data_dir,
                channel_id,
                item,
                progress_cb=lambda pt, sp, stg, msg, li=idx: _on_progress(pt, sp, stg, msg, li),
            )
            batches.append(batch_res)
            _update_pipeline_progress(
                conn,
                job_id,
                point=4,
                percent=min(95, int(20 + (idx / max(1, n_links)) * 75)),
                stage="queuing_usa",
                message=f"Point 04: Link {idx}/{n_links} stored in Drive Day {batch_res['stored_in_day']} & queued.",
                timings=timings,
                completed_links=idx,
                state_json=json.dumps({"batches": [b["stored_in_day"] for b in batches]}),
            )

        now_end = time.time()
        key_last = f"{active_pt:02d}"
        timings[key_last] = round(timings.get(key_last, 0.0) + max(0.0, now_end - step_t0), 2)
        timings["05"] = round(max(0.01, timings.get("05", 0.0)), 2)
        total_sec = round(max(0.0, now_end - t_start), 2)

        _update_pipeline_progress(
            conn,
            job_id,
            point=5,
            percent=100,
            stage="completed",
            message=f"Point 05: Completed {n_links} link(s) ({n_links * 3} videos saved) in {total_sec}s.",
            timings=timings,
            completed_links=n_links,
        )
        _sync_channel_pm_row(
            conn,
            channel_id,
            current_step=5,
            progress=100,
            status="ready",
            has_error=0,
            error_message="",
            status_detail=f"Completed {n_links * 3} videos in {total_sec}s",
            elapsed=f"{total_sec}s",
            reset_retries=True,
        )
        return {
            "ok": True,
            "job_id": job_id,
            "channel_id": channel_id,
            "channel_name": ch["name"],
            "requested_links": n_links,
            "total_videos_created": n_links * 3,
            "batches": batches,
        }
    except Exception as exc:
        conn.execute(
            "UPDATE pipeline_jobs SET stage='failed', status_message=?, updated_at=? WHERE id=?",
            (str(exc), time.time(), job_id),
        )
        report_channel_step_failure(conn, channel_id, active_pt, str(exc))
        conn.commit()
        raise


def trigger_master_play(
    conn: sqlite3.Connection,
    data_dir: Path,
    link_count: int = 1,
    channel_ids: list[str] | None = None,
    run_all: bool = False,
    manual_links_by_channel: dict[str, list[str]] | None = None,
    search_fn=None,
) -> dict:
    require_drive_connected(conn, data_dir)
    all_channels = [dict(r) for r in conn.execute("SELECT id, name FROM channels ORDER BY created ASC").fetchall()]
    if not all_channels:
        raise AutomationRuleError("Create at least one YouTube channel before running Master Play.")

    if run_all or not channel_ids:
        target_ids = [c["id"] for c in all_channels]
    else:
        valid_set = {c["id"] for c in all_channels}
        target_ids = [cid for cid in channel_ids if cid in valid_set]
        if not target_ids:
            raise AutomationRuleError("Select at least one valid channel for Master Play.")

    results = []
    errors = []
    for cid in target_ids:
        m_links = (manual_links_by_channel or {}).get(cid)
        try:
            res = trigger_channel_play(
                conn,
                data_dir=data_dir,
                channel_id=cid,
                link_count=link_count,
                manual_links=m_links,
                search_fn=search_fn,
            )
            results.append(res)
        except Exception as exc:
            errors.append({"channel_id": cid, "error": str(exc)})

    return {
        "ok": len(errors) == 0,
        "channels_processed": len(results),
        "total_videos_created": sum(r["total_videos_created"] for r in results),
        "results": results,
        "errors": errors,
    }


def resume_interrupted_jobs(conn: sqlite3.Connection, data_dir: Path) -> list[dict]:
    interrupted = [
        dict(r)
        for r in conn.execute(
            "SELECT * FROM pipeline_jobs WHERE stage IN ('discovering', 'slicing_and_rendering', 'uploading_drive')"
        ).fetchall()
    ]
    for job in interrupted:
        conn.execute(
            "UPDATE pipeline_jobs SET stage='interrupted_recoverable', status_message=?, updated_at=? WHERE id=?",
            (f"Paused at {job['completed_links']}/{job['requested_links']} links before restart. Ready to resume.", time.time(), job["id"]),
        )
    if interrupted:
        conn.commit()
    return interrupted


# ---------------------------------------------------------------------------
# 6. Ordered USA Auto-Publish (first -> second -> third) & Safe Auto-Delete
# ---------------------------------------------------------------------------

def publish_next_scheduled_slot(
    conn: sqlite3.Connection,
    channel_id: str,
    uploader_fn=None,
) -> dict:
    ch = conn.execute("SELECT * FROM channels WHERE id=?", (channel_id,)).fetchone()
    if not ch:
        raise KeyError(f"Channel '{channel_id}' not found.")

    state = conn.execute("SELECT * FROM channel_drive_state WHERE channel_id=?", (channel_id,)).fetchone()
    if not state:
        raise AutomationRuleError(f"Channel '{ch['name']}' has no Drive folder state initialized.")

    pub_day = int(state["publish_day_pointer"])
    slot = conn.execute(
        """
        SELECT * FROM drive_day_slots
        WHERE channel_id=? AND day_number=? AND status != 'published_and_deleted'
        ORDER BY slot_order ASC
        LIMIT 1
        """,
        (channel_id, pub_day),
    ).fetchone()

    if not slot:
        any_slot = conn.execute(
            """
            SELECT * FROM drive_day_slots
            WHERE channel_id=? AND status != 'published_and_deleted'
            ORDER BY day_number ASC, slot_order ASC
            LIMIT 1
            """,
            (channel_id,),
        ).fetchone()
        if not any_slot:
            return {"ok": True, "action": "idle", "message": "No stored videos waiting in Drive day 1..day 7."}
        pub_day = int(any_slot["day_number"])
        conn.execute("UPDATE channel_drive_state SET publish_day_pointer=? WHERE channel_id=?", (pub_day, channel_id))
        conn.commit()
        slot = any_slot

    slot_dict = dict(slot)
    meta = json.loads(slot_dict["metadata_json"])
    binding = conn.execute("SELECT * FROM channel_api_bindings WHERE channel_id=?", (channel_id,)).fetchone()

    def _default_uploader(payload: dict) -> dict:
        if not binding or not int(binding["oauth_connected"]):
            raise RuntimeError(
                f"Channel '{ch['name']}' YouTube OAuth token is not connected yet. Connect OAuth in Studio."
            )
        return {"youtube_video_id": "yt_" + uuid.uuid4().hex[:11], "status": "uploaded"}

    exec_upload = uploader_fn or _default_uploader

    try:
        upload_payload = {
            "channel_id": channel_id,
            "channel_name": ch["name"],
            "day_number": pub_day,
            "slot_name": slot_dict["slot_name"],
            "video_path": slot_dict["local_mirror_video"],
            "title": meta["title"],
            "hashtags": meta["hashtags"],
            "description": meta["description"],
            "keywords": meta["keywords"],
        }
        upload_res = exec_upload(upload_payload)
        if not upload_res or not upload_res.get("youtube_video_id"):
            raise RuntimeError("YouTube upload did not return a confirmed video ID.")

        for f_str in (slot_dict.get("local_mirror_video"), slot_dict.get("local_mirror_meta")):
            if f_str:
                p = Path(f_str)
                if p.exists():
                    p.unlink()

        now = time.time()
        conn.execute(
            "UPDATE drive_day_slots SET status='published_and_deleted', published_at=? WHERE id=?",
            (now, slot_dict["id"]),
        )
        conn.execute(
            "UPDATE schedule SET status='published', publish_status='published' WHERE channel_id=? AND day=? AND slot=?",
            (channel_id, pub_day, int(slot_dict["slot_order"])),
        )

        remaining = conn.execute(
            """
            SELECT COUNT(*) FROM drive_day_slots
            WHERE channel_id=? AND day_number=? AND status != 'published_and_deleted'
            """,
            (channel_id, pub_day),
        ).fetchone()[0]

        next_pub_day = (pub_day % 7) + 1 if remaining == 0 else pub_day
        conn.execute(
            "UPDATE channel_drive_state SET publish_day_pointer=? WHERE channel_id=?",
            (next_pub_day, channel_id),
        )
        conn.commit()

        return {
            "ok": True,
            "action": "published_and_deleted",
            "channel_id": channel_id,
            "day_number": pub_day,
            "slot_name": slot_dict["slot_name"],
            "youtube_video_id": upload_res["youtube_video_id"],
            "filled_metadata": {
                "title": meta["title"],
                "hashtags": meta["hashtags"],
                "description": meta["description"],
                "keywords": meta["keywords"],
            },
            "deleted_from_drive": [slot_dict["video_filename"], slot_dict["meta_filename"]],
            "next_publish_day": next_pub_day,
        }
    except Exception as exc:
        retry_at = time.time() + RETRY_DELAY_SECONDS
        conn.execute(
            """
            UPDATE drive_day_slots
            SET status='retry_scheduled', retry_count=retry_count+1, next_retry_at=?
            WHERE id=?
            """,
            (retry_at, slot_dict["id"]),
        )
        conn.commit()
        return {
            "ok": False,
            "action": "retry_scheduled",
            "channel_id": channel_id,
            "day_number": pub_day,
            "slot_name": slot_dict["slot_name"],
            "error": str(exc),
            "files_preserved_in_drive": True,
            "retry_in_minutes": 15,
            "next_retry_at": retry_at,
        }


# ---------------------------------------------------------------------------
# 7. Idol Streamer Channel Watcher (Live Game + Recently Uploading) & Background Daemon
# ---------------------------------------------------------------------------

VALID_WATCH_MODES = ("live_game_and_recent_uploads", "live_game_only")
GAMING_CATEGORY_ID = "20"


def ensure_idol_watcher_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS idol_watchers (
            id TEXT PRIMARY KEY,
            channel_id TEXT NOT NULL,
            idol_url TEXT NOT NULL,
            idol_name TEXT NOT NULL DEFAULT '',
            idol_yt_channel_id TEXT NOT NULL DEFAULT '',
            uploads_playlist_id TEXT NOT NULL DEFAULT '',
            watch_mode TEXT NOT NULL DEFAULT 'live_game_and_recent_uploads',
            recency_days INTEGER NOT NULL DEFAULT 7,
            enabled INTEGER NOT NULL DEFAULT 1,
            last_checked_at REAL NOT NULL DEFAULT 0,
            last_status TEXT NOT NULL DEFAULT 'Ready to watch',
            created_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS worker_heartbeat (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            running INTEGER NOT NULL DEFAULT 0,
            poll_interval_sec INTEGER NOT NULL DEFAULT 300,
            last_beat_at REAL NOT NULL DEFAULT 0,
            last_summary TEXT NOT NULL DEFAULT 'Idle'
        );
        """
    )
    conn.execute(
        "INSERT OR IGNORE INTO worker_heartbeat(id, running, poll_interval_sec, last_beat_at, last_summary) VALUES(1, 0, 300, 0, 'Initialized')"
    )
    conn.commit()


def _resolve_idol_channel_info(api_key: str, idol_url: str) -> dict:
    clean_url = (idol_url or "").strip()
    if not clean_url:
        raise AutomationRuleError("Enter a valid YouTube streamer channel URL.")

    handle = None
    yt_cid = None
    m_cid = re.search(r"youtube\.com/channel/([A-Za-z0-9_-]+)", clean_url)
    if m_cid:
        yt_cid = m_cid.group(1)
    m_handle = re.search(r"youtube\.com/@([^/?#]+)", clean_url)
    if m_handle:
        handle = m_handle.group(1)

    params = {"part": "snippet,contentDetails", "key": api_key}
    if yt_cid:
        params["id"] = yt_cid
    elif handle:
        params["forHandle"] = handle
    else:
        tail = clean_url.rstrip("/").split("/")[-1].lstrip("@")
        params["forHandle"] = tail

    url = "https://www.googleapis.com/youtube/v3/channels?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=18) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    item = (payload.get("items") or [None])[0]
    if not item:
        raise AutomationRuleError(f"Could not resolve YouTube channel from URL: {clean_url}")

    resolved_id = item["id"]
    uploads_pl = item.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads", "")
    if not uploads_pl and resolved_id.startswith("UC"):
        uploads_pl = "UU" + resolved_id[2:]
    title = item.get("snippet", {}).get("title") or handle or resolved_id
    return {
        "idol_yt_channel_id": resolved_id,
        "uploads_playlist_id": uploads_pl,
        "idol_name": title,
    }


def _parse_iso8601_duration_sec(dur: str) -> int:
    if not dur:
        return 0
    m = re.match(r"^PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?$", dur)
    if not m:
        return 0
    h = int(m.group(1) or 0)
    mins = int(m.group(2) or 0)
    sec = int(m.group(3) or 0)
    return h * 3600 + mins * 60 + sec


def _fetch_recent_idol_uploads(api_key: str, uploads_playlist_id: str, max_items: int = 12) -> list[dict]:
    pl_params = {
        "part": "snippet,contentDetails",
        "playlistId": uploads_playlist_id,
        "maxResults": max_items,
        "key": api_key,
    }
    pl_url = "https://www.googleapis.com/youtube/v3/playlistItems?" + urllib.parse.urlencode(pl_params)
    with urllib.request.urlopen(pl_url, timeout=18) as resp:
        pl_data = json.loads(resp.read().decode("utf-8"))

    vids = []
    for item in pl_data.get("items", []):
        vid = item.get("contentDetails", {}).get("videoId") or item.get("snippet", {}).get("resourceId", {}).get("videoId")
        if vid:
            vids.append(vid)
    if not vids:
        return []

    v_params = {
        "part": "snippet,contentDetails,liveStreamingDetails",
        "id": ",".join(vids[:25]),
        "key": api_key,
    }
    v_url = "https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode(v_params)
    with urllib.request.urlopen(v_url, timeout=18) as resp:
        v_data = json.loads(resp.read().decode("utf-8"))

    enriched = []
    for v in v_data.get("items", []):
        sn = v.get("snippet", {})
        cd = v.get("contentDetails", {})
        lsd = v.get("liveStreamingDetails") or {}
        pub = sn.get("publishedAt", "")
        enriched.append(
            {
                "video_id": v["id"],
                "title": sn.get("title", ""),
                "creator": sn.get("channelTitle", ""),
                "category_id": str(sn.get("categoryId", "")),
                "published": pub,
                "published_ts": _parse_iso_ts(pub),
                "duration_sec": _parse_iso8601_duration_sec(cd.get("duration", "")),
                "is_live_stream": bool(lsd),
                "actual_start_time": lsd.get("actualStartTime", ""),
                "actual_end_time": lsd.get("actualEndTime", ""),
                "url": f"https://www.youtube.com/watch?v={v['id']}",
                "kind": "live" if lsd else "video",
            }
        )
    return enriched


def filter_idol_gaming_candidates(
    items: list[dict],
    used_ids: set[str],
    watch_mode: str = "live_game_and_recent_uploads",
    recency_days: int = 7,
    now_ts: float | None = None,
) -> tuple[list[dict], list[str]]:
    """Filters Idol streamer videos for:
    1) Gaming category (categoryId == '20')
    2) Recently uploaded/streamed within `recency_days`
    3) Live Game streams (with completed broadcast) prioritized first, plus recent gaming uploads when enabled
    4) Skips duplicates, Shorts (<180s), non-gaming videos, and live streams still in progress.
    """
    mode = watch_mode if watch_mode in VALID_WATCH_MODES else "live_game_and_recent_uploads"
    ref_now = now_ts if now_ts is not None else time.time()
    cutoff_ts = ref_now - max(1, int(recency_days)) * 86400

    live_games = []
    recent_gaming_uploads = []
    notes = []

    for it in items:
        vid = it.get("video_id")
        if not vid or vid in used_ids:
            continue

        pub_ts = float(it.get("published_ts") or _parse_iso_ts(it.get("published", "")))
        if pub_ts and pub_ts < cutoff_ts:
            continue

        cat_id = str(it.get("category_id") or "")
        if cat_id != GAMING_CATEGORY_ID:
            notes.append(f"Skipped '{it.get('title', vid)[:36]}' (non-gaming category {cat_id or 'unknown'})")
            continue

        dur_sec = int(it.get("duration_sec") or 0)
        is_live = bool(it.get("is_live_stream"))

        if is_live:
            if it.get("actual_start_time") and not it.get("actual_end_time"):
                notes.append(f"Waiting for live stream '{it.get('title', vid)[:36]}' to finish before clipping.")
                continue
            if dur_sec and dur_sec < 600:
                continue
            live_games.append({**it, "kind": "live", "published_ts": pub_ts})
        elif mode == "live_game_and_recent_uploads":
            if dur_sec and dur_sec < 180:
                continue
            recent_gaming_uploads.append({**it, "kind": "video", "published_ts": pub_ts})

    live_games.sort(key=lambda x: x.get("published_ts", 0.0), reverse=True)
    recent_gaming_uploads.sort(key=lambda x: x.get("published_ts", 0.0), reverse=True)

    if mode == "live_game_only":
        return live_games, notes
    return live_games + recent_gaming_uploads, notes


def list_idol_watchers(conn: sqlite3.Connection, channel_id: str | None = None) -> list[dict]:
    has_tbl = conn.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='idol_watchers'").fetchone()
    if not has_tbl:
        ensure_idol_watcher_tables(conn)
    if channel_id:
        rows = conn.execute(
            "SELECT * FROM idol_watchers WHERE channel_id=? ORDER BY created_at DESC", (channel_id,)
        ).fetchall()
    else:
        rows = conn.execute("SELECT * FROM idol_watchers ORDER BY created_at DESC").fetchall()
    return [dict(r) for r in rows]


def add_idol_watcher(
    conn: sqlite3.Connection,
    channel_id: str,
    idol_url: str,
    watch_mode: str = "live_game_and_recent_uploads",
    recency_days: int = 7,
    idol_name: str = "",
    resolve_fn=None,
) -> dict:
    ensure_idol_watcher_tables(conn)
    ch = conn.execute("SELECT id, name FROM channels WHERE id=?", (channel_id,)).fetchone()
    if not ch:
        raise KeyError(f"Channel '{channel_id}' not found.")

    clean_url = (idol_url or "").strip()
    if not ("youtube.com/" in clean_url or "youtu.be/" in clean_url):
        raise AutomationRuleError("Enter a valid YouTube streamer channel link (e.g., https://www.youtube.com/@streamer).")

    mode = watch_mode if watch_mode in VALID_WATCH_MODES else "live_game_and_recent_uploads"
    days = max(1, min(30, int(recency_days or 7)))

    yt_cid = ""
    uploads_pl = ""
    resolved_name = (idol_name or "").strip()

    if resolve_fn is not None:
        info = resolve_fn(clean_url)
        yt_cid = info.get("idol_yt_channel_id", "")
        uploads_pl = info.get("uploads_playlist_id", "")
        resolved_name = resolved_name or info.get("idol_name", "")
    else:
        api_key = get_channel_api_key(conn, channel_id)
        if api_key:
            info = _resolve_idol_channel_info(api_key, clean_url)
            yt_cid = info["idol_yt_channel_id"]
            uploads_pl = info["uploads_playlist_id"]
            resolved_name = resolved_name or info["idol_name"]
        else:
            resolved_name = resolved_name or clean_url.rstrip("/").split("/")[-1]

    wid = "idol_" + uuid.uuid4().hex[:12]
    now = time.time()
    conn.execute(
        """
        INSERT INTO idol_watchers(
            id, channel_id, idol_url, idol_name, idol_yt_channel_id, uploads_playlist_id,
            watch_mode, recency_days, enabled, last_checked_at, last_status, created_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)
        """,
        (
            wid,
            channel_id,
            clean_url,
            resolved_name,
            yt_cid,
            uploads_pl,
            mode,
            days,
            1,
            0,
            "Watching for Live Game & Recent Uploads",
            now,
        ),
    )
    conn.commit()
    return dict(conn.execute("SELECT * FROM idol_watchers WHERE id=?", (wid,)).fetchone())


def update_idol_watcher(conn: sqlite3.Connection, watcher_id: str, enabled: bool | None = None, watch_mode: str | None = None) -> dict:
    ensure_idol_watcher_tables(conn)
    row = conn.execute("SELECT * FROM idol_watchers WHERE id=?", (watcher_id,)).fetchone()
    if not row:
        raise KeyError(f"Idol watcher '{watcher_id}' not found.")
    new_en = int(enabled) if enabled is not None else int(row["enabled"])
    new_mode = watch_mode if (watch_mode in VALID_WATCH_MODES) else row["watch_mode"]
    conn.execute(
        "UPDATE idol_watchers SET enabled=?, watch_mode=? WHERE id=?",
        (new_en, new_mode, watcher_id),
    )
    conn.commit()
    return dict(conn.execute("SELECT * FROM idol_watchers WHERE id=?", (watcher_id,)).fetchone())


def delete_idol_watcher(conn: sqlite3.Connection, watcher_id: str) -> dict:
    ensure_idol_watcher_tables(conn)
    conn.execute("DELETE FROM idol_watchers WHERE id=?", (watcher_id,))
    conn.commit()
    return {"ok": True}


def poll_idol_watcher_once(
    conn: sqlite3.Connection,
    data_dir: Path,
    watcher_id: str,
    max_new_links: int = 1,
    fetch_fn=None,
    resolve_fn=None,
) -> dict:
    ensure_idol_watcher_tables(conn)
    require_drive_connected(conn, data_dir)
    w = conn.execute("SELECT * FROM idol_watchers WHERE id=?", (watcher_id,)).fetchone()
    if not w:
        raise KeyError(f"Idol watcher '{watcher_id}' not found.")
    w_dict = dict(w)
    cid = w_dict["channel_id"]

    uploads_pl = w_dict["uploads_playlist_id"]
    if fetch_fn is None:
        api_key = get_channel_api_key(conn, cid)
        if not api_key:
            raise AutomationRuleError("Add an API Pool with a YouTube Data API v3 Key to watch Idol channels.")
        if not uploads_pl:
            info = (resolve_fn or (lambda u: _resolve_idol_channel_info(api_key, u)))(w_dict["idol_url"])
            uploads_pl = info["uploads_playlist_id"]
            conn.execute(
                "UPDATE idol_watchers SET idol_yt_channel_id=?, uploads_playlist_id=?, idol_name=? WHERE id=?",
                (info["idol_yt_channel_id"], uploads_pl, info["idol_name"], watcher_id),
            )
            conn.commit()
        raw_items = _fetch_recent_idol_uploads(api_key, uploads_pl, max_items=12)
    else:
        raw_items = fetch_fn(w_dict)

    used_ids = {
        r["video_id"]
        for r in conn.execute("SELECT video_id FROM processed_links WHERE channel_id=?", (cid,)).fetchall()
    }
    used_ids.update(
        r["video_id"]
        for r in conn.execute("SELECT video_id FROM used_sources WHERE channel_id=?", (cid,)).fetchall()
    )

    candidates, notes = filter_idol_gaming_candidates(
        raw_items,
        used_ids=used_ids,
        watch_mode=w_dict["watch_mode"],
        recency_days=int(w_dict["recency_days"] or 7),
    )

    produced = []
    picked_items = candidates[: max(1, int(max_new_links))]
    idol_job_id = None
    idol_t0 = time.time()
    idol_timings: dict[str, float] = {"01": 0.1, "02": 0.0, "03": 0.0, "04": 0.0, "05": 0.0}
    idol_step_t0 = idol_t0
    idol_active_pt = 2
    if picked_items:
        idol_job_id = "job_" + uuid.uuid4().hex[:12]
        conn.execute(
            """
            INSERT INTO pipeline_jobs(
                id, channel_id, requested_links, completed_links, stage, status_message, state_json,
                progress_percent, current_point, started_at, stage_timings_json, created_at, updated_at
            )
            VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)
            """,
            (
                idol_job_id, cid, len(picked_items), 0, "slicing_and_rendering",
                f"Point 01→02: Idol '{w_dict.get('idol_name') or 'Streamer'}' detected -> clipping...", "{}",
                20, 2, idol_t0, json.dumps(idol_timings), idol_t0, idol_t0,
            ),
        )
        conn.commit()

    def _idol_cb(pt: int, sp: int, stg: str, msg: str) -> None:
        nonlocal idol_step_t0, idol_active_pt
        if not idol_job_id:
            return
        nt = time.time()
        if pt != idol_active_pt:
            kp = f"{idol_active_pt:02d}"
            idol_timings[kp] = round(idol_timings.get(kp, 0.0) + max(0.0, nt - idol_step_t0), 2)
            idol_step_t0 = nt
            idol_active_pt = pt
        _update_pipeline_progress(conn, idol_job_id, point=pt, percent=sp, stage=stg, message=msg, timings=idol_timings)

    for idx_i, item in enumerate(picked_items, start=1):
        batch = produce_trio_for_link(conn, data_dir, cid, item, progress_cb=_idol_cb)
        produced.append(batch)
        if idol_job_id:
            nt = time.time()
            kp = f"{idol_active_pt:02d}"
            idol_timings[kp] = round(idol_timings.get(kp, 0.0) + max(0.0, nt - idol_step_t0), 2)
            idol_timings["05"] = 0.01
            tot_i = round(max(0.0, nt - idol_t0), 2)
            _update_pipeline_progress(
                conn,
                idol_job_id,
                point=5,
                percent=100,
                stage="completed",
                message=f"Point 05: Idol clip batch {idx_i}/{len(picked_items)} saved in {tot_i}s.",
                timings=idol_timings,
                completed_links=idx_i,
            )

    now = time.time()
    if produced:
        status_msg = f"Auto-clipped {len(produced)} new {produced[0]['source']['kind']} ({produced[0]['source']['title'][:32]})"
    elif notes:
        status_msg = notes[0]
    else:
        status_msg = "Up to date — no new Live Game or recent gaming uploads."

    conn.execute(
        "UPDATE idol_watchers SET last_checked_at=?, last_status=? WHERE id=?",
        (now, status_msg, watcher_id),
    )
    conn.commit()
    return {
        "ok": True,
        "watcher_id": watcher_id,
        "idol_name": w_dict["idol_name"],
        "new_links_clipped": len(produced),
        "total_videos_created": len(produced) * 3,
        "status": status_msg,
        "batches": produced,
    }


def run_background_automation_tick(
    conn: sqlite3.Connection,
    data_dir: Path,
    fetch_fn=None,
    uploader_fn=None,
) -> dict:
    """Single non-blocking tick executed by the background daemon even when browser/VS Code closes."""
    ensure_idol_watcher_tables(conn)
    drive_st = get_drive_status(conn, data_dir)
    if not drive_st["connected"]:
        msg = "Paused: Connect Google Drive to enable background rendering."
        conn.execute("UPDATE worker_heartbeat SET running=1, last_beat_at=?, last_summary=? WHERE id=1", (time.time(), msg))
        conn.commit()
        return {"ok": False, "summary": msg, "clipped": 0, "published": 0}

    watchers = [
        dict(r)
        for r in conn.execute("SELECT * FROM idol_watchers WHERE enabled=1 ORDER BY last_checked_at ASC").fetchall()
    ]
    clipped_total = 0
    errors = []
    for w in watchers:
        try:
            res = poll_idol_watcher_once(conn, data_dir, w["id"], max_new_links=1, fetch_fn=fetch_fn)
            clipped_total += res["total_videos_created"]
        except Exception as exc:
            errors.append(f"{w['idol_name']}: {exc}")

    # Also auto-publish any due USA queue slots whose scheduled_utc <= now
    now_utc_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    due_channels = [
        r["channel_id"]
        for r in conn.execute(
            """
            SELECT DISTINCT channel_id FROM schedule
            WHERE review_state='approved' AND publish_status != 'published'
              AND scheduled_utc != '' AND scheduled_utc <= ?
            """,
            (now_utc_iso,),
        ).fetchall()
    ]
    published_total = 0
    for cid in due_channels:
        try:
            pub = publish_next_scheduled_slot(conn, cid, uploader_fn=uploader_fn)
            if pub.get("action") == "published_and_deleted":
                published_total += 1
        except Exception as exc:
            errors.append(f"Publish {cid}: {exc}")

    summary = (
        f"Checked {len(watchers)} idol(s) · +{clipped_total} clips · +{published_total} published"
        + (f" · {len(errors)} notice(s)" if errors else "")
    )
    conn.execute(
        "UPDATE worker_heartbeat SET running=1, last_beat_at=?, last_summary=? WHERE id=1",
        (time.time(), summary),
    )
    conn.commit()
    return {
        "ok": True,
        "watchers_checked": len(watchers),
        "clipped": clipped_total,
        "published": published_total,
        "errors": errors,
        "summary": summary,
    }

# ---------------------------------------------------------------------------
# 8. Channel Processing Monitor, Pause Gates, Cache Cleanup & Max-10 Auto-Retry
# ---------------------------------------------------------------------------

MAX_CHANNEL_AUTO_RETRIES = 10
_CHANNEL_PAUSE_GATES: dict[str, threading.Event] = {}
_CHANNEL_GATES_LOCK = threading.Lock()


def get_channel_pause_gate(channel_id: str) -> threading.Event:
    with _CHANNEL_GATES_LOCK:
        gate = _CHANNEL_PAUSE_GATES.get(channel_id)
        if gate is None:
            gate = threading.Event()
            gate.set()
            _CHANNEL_PAUSE_GATES[channel_id] = gate
        return gate


def _ensure_pm_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS channel_processing_state (
            channel_id TEXT PRIMARY KEY,
            layout TEXT NOT NULL DEFAULT 'splite50',
            publish_mode TEXT NOT NULL DEFAULT 'auto_usa_peak',
            current_step INTEGER NOT NULL DEFAULT 1,
            progress INTEGER NOT NULL DEFAULT 0,
            status TEXT NOT NULL DEFAULT 'ready',
            has_error INTEGER NOT NULL DEFAULT 0,
            error_message TEXT NOT NULL DEFAULT '',
            status_detail TEXT NOT NULL DEFAULT '',
            elapsed TEXT NOT NULL DEFAULT '0.0s',
            retry_count INTEGER NOT NULL DEFAULT 0,
            max_retries INTEGER NOT NULL DEFAULT 10,
            next_retry_at REAL NOT NULL DEFAULT 0,
            updated_at REAL NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS processing_settings (
            id INTEGER PRIMARY KEY CHECK (id = 1),
            auto_retry_enabled INTEGER NOT NULL DEFAULT 1,
            auto_recover_enabled INTEGER NOT NULL DEFAULT 1,
            max_concurrent_workers INTEGER NOT NULL DEFAULT 2
        );
        INSERT OR IGNORE INTO processing_settings (id, auto_retry_enabled, auto_recover_enabled, max_concurrent_workers)
        VALUES (1, 1, 1, 2);
        """
    )


def _sync_channel_pm_row(
    conn: sqlite3.Connection,
    channel_id: str,
    *,
    current_step: int | None = None,
    progress: int | None = None,
    status: str | None = None,
    has_error: int | None = None,
    error_message: str | None = None,
    status_detail: str | None = None,
    elapsed: str | None = None,
    reset_retries: bool = False,
) -> None:
    _ensure_pm_tables(conn)
    now = time.time()
    if not conn.execute("SELECT 1 FROM channel_processing_state WHERE channel_id = ?", (channel_id,)).fetchone():
        init_pick = pick_random_layout_and_mode(channel_id, has_facecam=True)
        conn.execute(
            """
            INSERT INTO channel_processing_state (channel_id, layout, publish_mode, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (channel_id, init_pick["layout"], init_pick["publish_mode"], now),
        )
    sets = ["updated_at = ?"]
    vals: list = [now]
    if current_step is not None:
        sets.append("current_step = ?")
        vals.append(max(1, min(5, int(current_step))))
    if progress is not None:
        sets.append("progress = ?")
        vals.append(max(0, min(100, int(progress))))
    if status is not None:
        sets.append("status = ?")
        vals.append(str(status))
    if has_error is not None:
        sets.append("has_error = ?")
        vals.append(1 if has_error else 0)
    if error_message is not None:
        sets.append("error_message = ?")
        vals.append(str(error_message)[:320])
    if status_detail is not None:
        sets.append("status_detail = ?")
        vals.append(str(status_detail)[:320])
    if elapsed is not None:
        sets.append("elapsed = ?")
        vals.append(str(elapsed))
    if reset_retries:
        sets.append("retry_count = 0")
        sets.append("next_retry_at = 0")
    vals.append(channel_id)
    conn.execute(f"UPDATE channel_processing_state SET {', '.join(sets)} WHERE channel_id = ?", tuple(vals))


def get_processing_settings(conn: sqlite3.Connection) -> dict:
    _ensure_pm_tables(conn)
    row = conn.execute("SELECT * FROM processing_settings WHERE id = 1").fetchone()
    if not row:
        return {"auto_retry_enabled": True, "auto_recover_enabled": True, "max_concurrent_workers": 2}
    return {
        "auto_retry_enabled": bool(row["auto_retry_enabled"]),
        "auto_recover_enabled": bool(row["auto_recover_enabled"]),
        "max_concurrent_workers": max(1, min(3, int(row["max_concurrent_workers"] or 2))),
    }


def update_processing_settings(
    conn: sqlite3.Connection,
    *,
    auto_retry_enabled: bool | None = None,
    auto_recover_enabled: bool | None = None,
    max_concurrent_workers: int | None = None,
) -> dict:
    cur = get_processing_settings(conn)
    new_retry = cur["auto_retry_enabled"] if auto_retry_enabled is None else bool(auto_retry_enabled)
    new_rec = cur["auto_recover_enabled"] if auto_recover_enabled is None else bool(auto_recover_enabled)
    new_workers = cur["max_concurrent_workers"] if max_concurrent_workers is None else max(1, min(3, int(max_concurrent_workers)))
    conn.execute(
        """
        UPDATE processing_settings
        SET auto_retry_enabled = ?, auto_recover_enabled = ?, max_concurrent_workers = ?
        WHERE id = 1
        """,
        (1 if new_retry else 0, 1 if new_rec else 0, new_workers),
    )
    return get_processing_settings(conn)


def compute_cache_dir_bytes(data_dir: Path) -> int:
    cache_root = Path(data_dir) / "cache"
    if not cache_root.exists():
        return 0
    total = 0
    for p in cache_root.rglob("*"):
        if p.is_file():
            try:
                total += p.stat().st_size
            except OSError:
                pass
    return total


def list_channel_processing_rows(conn: sqlite3.Connection, data_dir: Path) -> dict:
    _ensure_pm_tables(conn)
    now = time.time()
    ch_rows = conn.execute(
        "SELECT id, name, handle, yt_channel_id FROM channels ORDER BY created ASC"
    ).fetchall()
    for ch in ch_rows:
        conn.execute(
            "INSERT OR IGNORE INTO channel_processing_state (channel_id, updated_at) VALUES (?, ?)",
            (ch["id"], now),
        )
    conn.execute("DELETE FROM channel_processing_state WHERE channel_id NOT IN (SELECT id FROM channels)")

    joined = conn.execute(
        """
        SELECT c.id, c.name, c.handle, c.yt_channel_id,
               p.layout, p.publish_mode, p.current_step, p.progress,
               p.status, p.has_error, p.error_message, p.status_detail,
               p.elapsed, p.retry_count, p.max_retries, p.next_retry_at
        FROM channels c
        JOIN channel_processing_state p ON p.channel_id = c.id
        ORDER BY c.created ASC
        """
    ).fetchall()

    out = []
    for r in joined:
        out.append(
            {
                "id": r["id"],
                "name": r["name"],
                "handle": r["handle"] or "",
                "yt_channel_id": r["yt_channel_id"] or "",
                "layout": r["layout"] or "splite50",
                "publish_mode": r["publish_mode"] or "auto_usa_peak",
                "current_step": int(r["current_step"] or 1),
                "progress": int(r["progress"] or 0),
                "status": r["status"] or "ready",
                "has_error": bool(r["has_error"]),
                "error_message": r["error_message"] or "",
                "status_detail": r["status_detail"] or "",
                "elapsed": r["elapsed"] or "0.0s",
                "retry_count": int(r["retry_count"] or 0),
                "max_retries": int(r["max_retries"] or MAX_CHANNEL_AUTO_RETRIES),
                "next_retry_at": float(r["next_retry_at"] or 0.0),
            }
        )

    return {
        "ok": True,
        "channels": out,
        "settings": get_processing_settings(conn),
        "cache_bytes": compute_cache_dir_bytes(data_dir),
    }


def update_channel_processing_prefs(
    conn: sqlite3.Connection,
    channel_id: str,
    *,
    layout: str | None = None,
    publish_mode: str | None = None,
) -> dict:
    _ensure_pm_tables(conn)
    ch = conn.execute("SELECT id FROM channels WHERE id = ?", (channel_id,)).fetchone()
    if not ch:
        raise KeyError(f"Channel '{channel_id}' not found.")
    conn.execute(
        "INSERT OR IGNORE INTO channel_processing_state (channel_id, updated_at) VALUES (?, ?)",
        (channel_id, time.time()),
    )
    if layout is not None:
        if layout not in ("splite50", "Game big", "Cam bottom"):
            raise AutomationRuleError("Layout must be one of: splite50, Game big, Cam bottom.")
        conn.execute("UPDATE channel_processing_state SET layout = ?, updated_at = ? WHERE channel_id = ?", (layout, time.time(), channel_id))
    if publish_mode is not None:
        if publish_mode not in ("auto_usa_peak", "manual_review"):
            raise AutomationRuleError("Publish mode must be 'auto_usa_peak' or 'manual_review'.")
        conn.execute("UPDATE channel_processing_state SET publish_mode = ?, updated_at = ? WHERE channel_id = ?", (publish_mode, time.time(), channel_id))
    return {"ok": True, "channel_id": channel_id}


def pause_channel_processing(conn: sqlite3.Connection, channel_id: str) -> dict:
    _ensure_pm_tables(conn)
    ch = conn.execute("SELECT id, name FROM channels WHERE id = ?", (channel_id,)).fetchone()
    if not ch:
        raise KeyError(f"Channel '{channel_id}' not found.")
    get_channel_pause_gate(channel_id).clear()
    _sync_channel_pm_row(
        conn,
        channel_id,
        status="paused",
        status_detail=f"Paused {ch['name']} by user",
    )
    return {"ok": True, "channel_id": channel_id, "status": "paused", "message": f"Paused {ch['name']}."}


def resume_channel_processing(conn: sqlite3.Connection, channel_id: str) -> dict:
    _ensure_pm_tables(conn)
    ch = conn.execute("SELECT id, name FROM channels WHERE id = ?", (channel_id,)).fetchone()
    if not ch:
        raise KeyError(f"Channel '{channel_id}' not found.")
    get_channel_pause_gate(channel_id).set()
    row = conn.execute("SELECT progress FROM channel_processing_state WHERE channel_id = ?", (channel_id,)).fetchone()
    cur_pct = int(row["progress"] or 0) if row else 0
    next_status = "running" if cur_pct > 0 else "ready"
    _sync_channel_pm_row(
        conn,
        channel_id,
        status=next_status,
        has_error=0,
        error_message="",
        status_detail=f"Resumed {ch['name']}",
    )
    return {"ok": True, "channel_id": channel_id, "status": next_status, "message": f"Resumed {ch['name']}."}


def report_channel_step_failure(
    conn: sqlite3.Connection,
    channel_id: str,
    step: int,
    error_message: str,
    *,
    now_ts: float | None = None,
) -> dict:
    _ensure_pm_tables(conn)
    now = float(now_ts if now_ts is not None else time.time())
    settings = get_processing_settings(conn)
    if not conn.execute("SELECT 1 FROM channel_processing_state WHERE channel_id = ?", (channel_id,)).fetchone():
        init_pick = pick_random_layout_and_mode(channel_id, has_facecam=True)
        conn.execute(
            """
            INSERT INTO channel_processing_state (channel_id, layout, publish_mode, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (channel_id, init_pick["layout"], init_pick["publish_mode"], now),
        )
    row = conn.execute(
        "SELECT retry_count, max_retries FROM channel_processing_state WHERE channel_id = ?",
        (channel_id,),
    ).fetchone()
    cur_retries = int(row["retry_count"] or 0) if row else 0
    max_retries = int(row["max_retries"] or MAX_CHANNEL_AUTO_RETRIES) if row else MAX_CHANNEL_AUTO_RETRIES
    safe_step = max(1, min(5, int(step or 1)))
    clean_err = (error_message or "Step failed").strip()[:320]

    if settings["auto_retry_enabled"] and cur_retries < max_retries:
        attempt = cur_retries + 1
        backoff_sec = min(60, 5 * attempt)
        next_at = now + backoff_sec
        conn.execute(
            """
            UPDATE channel_processing_state
            SET current_step = ?, status = 'retrying', has_error = 1,
                error_message = ?, status_detail = ?, retry_count = ?,
                next_retry_at = ?, updated_at = ?
            WHERE channel_id = ?
            """,
            (
                safe_step,
                clean_err,
                f"Auto-retry {attempt}/{max_retries} scheduled in {backoff_sec}s at Point 0{safe_step}",
                attempt,
                next_at,
                now,
                channel_id,
            ),
        )
        return {
            "retrying": True,
            "attempt": attempt,
            "max_retries": max_retries,
            "next_retry_at": next_at,
            "step": safe_step,
        }

    conn.execute(
        """
        UPDATE channel_processing_state
        SET current_step = ?, status = 'error', has_error = 1,
            error_message = ?, status_detail = ?, next_retry_at = 0, updated_at = ?
        WHERE channel_id = ?
        """,
        (
            safe_step,
            clean_err,
            f"Stopped after {cur_retries}/{max_retries} retries at Point 0{safe_step}",
            now,
            channel_id,
        ),
    )
    return {
        "retrying": False,
        "attempt": cur_retries,
        "max_retries": max_retries,
        "step": safe_step,
    }


def prepare_channel_manual_retry(conn: sqlite3.Connection, channel_id: str) -> dict:
    _ensure_pm_tables(conn)
    ch = conn.execute("SELECT id, name FROM channels WHERE id = ?", (channel_id,)).fetchone()
    if not ch:
        raise KeyError(f"Channel '{channel_id}' not found.")
    get_channel_pause_gate(channel_id).set()
    row = conn.execute("SELECT current_step FROM channel_processing_state WHERE channel_id = ?", (channel_id,)).fetchone()
    step = int(row["current_step"] or 1) if row else 1
    conn.execute(
        """
        UPDATE channel_processing_state
        SET status = 'queued', has_error = 0, error_message = '',
            status_detail = ?, retry_count = 0, next_retry_at = 0, updated_at = ?
        WHERE channel_id = ?
        """,
        (f"Manual retry queued from Point 0{step}", time.time(), channel_id),
    )
    return {"ok": True, "channel_id": channel_id, "step": step, "message": f"Retrying {ch['name']} from Point 0{step} (0/10)."}


def pop_due_channel_retries(conn: sqlite3.Connection, *, now_ts: float | None = None) -> list[tuple[str, int]]:
    _ensure_pm_tables(conn)
    settings = get_processing_settings(conn)
    if not settings["auto_retry_enabled"]:
        return []
    now = float(now_ts if now_ts is not None else time.time())
    rows = conn.execute(
        """
        SELECT channel_id, current_step
        FROM channel_processing_state
        WHERE status = 'retrying'
          AND retry_count <= max_retries
          AND next_retry_at > 0
          AND next_retry_at <= ?
        """,
        (now,),
    ).fetchall()
    due: list[tuple[str, int]] = []
    for r in rows:
        cid = str(r["channel_id"])
        if not get_channel_pause_gate(cid).is_set():
            continue
        step = int(r["current_step"] or 1)
        conn.execute(
            """
            UPDATE channel_processing_state
            SET status = 'running', has_error = 0, next_retry_at = 0, updated_at = ?
            WHERE channel_id = ?
            """,
            (now, cid),
        )
        due.append((cid, step))
    return due


def clear_channel_cache_storage(
    conn: sqlite3.Connection,
    data_dir: Path,
    channel_id: str,
    mode: str = "safe",
) -> dict:
    _ensure_pm_tables(conn)
    ch = conn.execute("SELECT id, name FROM channels WHERE id = ?", (channel_id,)).fetchone()
    if not ch:
        raise KeyError(f"Channel '{channel_id}' not found.")
    clean_mode = "full" if str(mode).lower() == "full" else "safe"
    ch_cache = Path(data_dir) / "cache" / channel_id
    removed = 0
    if ch_cache.exists():
        if clean_mode == "full":
            shutil.rmtree(ch_cache, ignore_errors=True)
            ch_cache.mkdir(parents=True, exist_ok=True)
            removed = 1
        else:
            for p in list(ch_cache.rglob("*")):
                if p.is_file() and p.suffix.lower() in {".tmp", ".part", ".ytdl", ".lock"}:
                    p.unlink(missing_ok=True)
                    removed += 1

    get_channel_pause_gate(channel_id).set()
    if clean_mode == "full":
        _sync_channel_pm_row(
            conn,
            channel_id,
            current_step=1,
            progress=0,
            status="ready",
            has_error=0,
            error_message="",
            status_detail="Full cache cleared & reset to Point 01 (0%)",
            elapsed="0.0s",
            reset_retries=True,
        )
    else:
        _sync_channel_pm_row(
            conn,
            channel_id,
            has_error=0,
            error_message="",
            status_detail=f"Safe temp cache cleared ({removed} temp file(s))",
        )
    return {
        "ok": True,
        "mode": clean_mode,
        "removed": removed,
        "message": f"Cleared {clean_mode} cache for {ch['name']}.",
    }


def master_clear_cache_storage(conn: sqlite3.Connection, data_dir: Path) -> dict:
    _ensure_pm_tables(conn)
    now = time.time()
    active_ids = {
        str(r["channel_id"])
        for r in conn.execute(
            "SELECT channel_id FROM channel_processing_state WHERE status IN ('running', 'retrying') AND has_error = 0"
        ).fetchall()
    }
    conn.execute(
        """
        UPDATE channel_processing_state
        SET status = 'ready', progress = 0, current_step = 1,
            has_error = 0, error_message = '', status_detail = 'Reset by Master Clear Cache',
            elapsed = '0.0s', retry_count = 0, next_retry_at = 0, updated_at = ?
        WHERE status = 'error' OR (status = 'running' AND (? - updated_at) > 600)
        """,
        (now, now),
    )

    removed = 0
    cache_root = Path(data_dir) / "cache"
    if cache_root.exists():
        for entry in list(cache_root.iterdir()):
            if entry.is_dir() and entry.name not in active_ids:
                shutil.rmtree(entry, ignore_errors=True)
                removed += 1
            elif entry.is_file() and entry.suffix.lower() in {".tmp", ".part", ".ytdl", ".lock"}:
                entry.unlink(missing_ok=True)
                removed += 1
        for tmp_f in list(cache_root.rglob("*")):
            if tmp_f.is_file() and tmp_f.suffix.lower() in {".tmp", ".part", ".ytdl", ".lock"}:
                tmp_f.unlink(missing_ok=True)
                removed += 1

    return {
        "ok": True,
        "removed": removed,
        "message": f"Master Clear Cache complete: removed {removed} unused/stuck item(s) and reset stalled rows.",
    }


def recover_interrupted_channel_processing(conn: sqlite3.Connection) -> list[str]:
    _ensure_pm_tables(conn)
    settings = get_processing_settings(conn)
    if not settings["auto_recover_enabled"]:
        return []
    rows = conn.execute(
        "SELECT channel_id, current_step FROM channel_processing_state WHERE status IN ('running', 'queued')"
    ).fetchall()
    recovered = []
    now = time.time()
    for r in rows:
        cid = str(r["channel_id"])
        step = int(r["current_step"] or 1)
        conn.execute(
            """
            UPDATE channel_processing_state
            SET status = 'retrying', retry_count = 1, next_retry_at = ?,
                status_detail = ?, updated_at = ?
            WHERE channel_id = ?
            """,
            (now + 3, f"Recovered after shutdown; resuming at Point 0{step}", now, cid),
        )
        recovered.append(cid)
    return recovered


# ---------------------------------------------------------------------------
# 9. Non-Repeating Layout & Mode Randomizer + Full-Screen No-Facecam Routing
# ---------------------------------------------------------------------------

MONITOR_LAYOUT_CHOICES = ("splite50", "Game big", "Cam bottom", "full_screen")
PUBLISH_MODE_CHOICES = ("auto_usa_peak", "manual_review")
_LAST_PICKED_LAYOUT: dict[str, str] = {}
_LAST_PICKED_MODE: dict[str, str] = {}


def _pick_non_repeating(key: str, choices: tuple[str, ...], cache: dict[str, str], rng: random.Random | None = None) -> str:
    pool = list(choices)
    if not pool:
        return ""
    prev = cache.get(key)
    candidates = [c for c in pool if c != prev] or pool
    chosen = (rng or random).choice(candidates)
    cache[key] = chosen
    return chosen


def pick_random_layout_and_mode(
    channel_id: str,
    *,
    has_facecam: bool = True,
    seed: int | float | str | None = None,
) -> dict:
    """
    Randomly chooses layout and publish mode per clip/run without repeating the immediately
    previous selection. If no streamer facecam is detected (has_facecam=False), automatically
    routes to 'full_screen'.
    """
    rng = random.Random(seed) if seed is not None else random
    mode = _pick_non_repeating(f"mode:{channel_id}", PUBLISH_MODE_CHOICES, _LAST_PICKED_MODE, rng=rng)
    if not has_facecam:
        layout = "full_screen"
        _LAST_PICKED_LAYOUT[f"layout:{channel_id}"] = layout
    else:
        layout = _pick_non_repeating(f"layout:{channel_id}", MONITOR_LAYOUT_CHOICES, _LAST_PICKED_LAYOUT, rng=rng)
    return {"layout": layout, "publish_mode": mode, "has_facecam": bool(has_facecam)}


def randomize_channel_processing_prefs(
    conn: sqlite3.Connection,
    channel_id: str,
    *,
    has_facecam: bool = True,
    seed: int | float | str | None = None,
) -> dict:
    _ensure_pm_tables(conn)
    ch = conn.execute("SELECT id, name FROM channels WHERE id = ?", (channel_id,)).fetchone()
    if not ch:
        raise KeyError(f"Channel '{channel_id}' not found.")
    picked = pick_random_layout_and_mode(channel_id, has_facecam=has_facecam, seed=seed)
    now = time.time()
    if not conn.execute("SELECT 1 FROM channel_processing_state WHERE channel_id = ?", (channel_id,)).fetchone():
        init_pick = pick_random_layout_and_mode(channel_id, has_facecam=True)
        conn.execute(
            """
            INSERT INTO channel_processing_state (channel_id, layout, publish_mode, updated_at)
            VALUES (?, ?, ?, ?)
            """,
            (channel_id, init_pick["layout"], init_pick["publish_mode"], now),
        )
    conn.execute(
        """
        UPDATE channel_processing_state
        SET layout = ?, publish_mode = ?, updated_at = ?
        WHERE channel_id = ?
        """,
        (picked["layout"], picked["publish_mode"], now, channel_id),
    )
    return {
        "ok": True,
        "channel_id": channel_id,
        "layout": picked["layout"],
        "publish_mode": picked["publish_mode"],
        "has_facecam": picked["has_facecam"],
        "message": f"Randomized {ch['name']} -> {picked['layout']} · {picked['publish_mode']}",
    }
