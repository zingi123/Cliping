"""Real Google OAuth 2.0 (Drive + YouTube Studio Analytics), Live API Key Verification, and Real Drive Uploader."""
from __future__ import annotations

import datetime as dt
import json
import os
import re
import sqlite3
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from typing import Any

try:
    from google.auth.transport.requests import Request
    from google.oauth2.credentials import Credentials
    from google_auth_oauthlib.flow import Flow
    from googleapiclient.discovery import build
    from googleapiclient.http import MediaFileUpload
    GOOGLE_LIBS_AVAILABLE = True
except ImportError:
    GOOGLE_LIBS_AVAILABLE = False

DRIVE_SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    "https://www.googleapis.com/auth/drive.file",
]

YOUTUBE_STUDIO_SCOPES = [
    "openid",
    "https://www.googleapis.com/auth/userinfo.email",
    "https://www.googleapis.com/auth/userinfo.profile",
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/youtube.upload",
    "https://www.googleapis.com/auth/youtube.force-ssl",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
    "https://www.googleapis.com/auth/yt-analytics-monetary.readonly",
]

GOOGLE_SCOPES = DRIVE_SCOPES + [s for s in YOUTUBE_STUDIO_SCOPES if s not in DRIVE_SCOPES]


def _scopes_for_purpose(purpose: str) -> list[str]:
    p = (purpose or "").strip().lower()
    return YOUTUBE_STUDIO_SCOPES if p in ("channel", "discover_channels") else DRIVE_SCOPES


def _extract_youtube_channel_card(item: dict) -> dict:
    sn = item.get("snippet") or {}
    st = item.get("statistics") or {}
    status = item.get("status") or {}
    yt_cid = item.get("id", "")
    custom_url = (sn.get("customUrl") or "").strip()
    thumbs = sn.get("thumbnails") or {}
    avatar = (
        (thumbs.get("high") or {}).get("url")
        or (thumbs.get("medium") or {}).get("url")
        or (thumbs.get("default") or {}).get("url")
        or ""
    )
    return {
        "yt_channel_id": yt_cid,
        "title": (sn.get("title") or "").strip() or yt_cid,
        "custom_url": custom_url,
        "channel_url": f"https://www.youtube.com/channel/{yt_cid}",
        "handle_url": f"https://www.youtube.com/{custom_url}" if custom_url else f"https://www.youtube.com/channel/{yt_cid}",
        "description": (sn.get("description") or "").strip(),
        "avatar_url": avatar,
        "published_at": sn.get("publishedAt", ""),
        "country": sn.get("country", ""),
        "subscribers": None if st.get("hiddenSubscriberCount") else int(st.get("subscriberCount", 0)),
        "views": int(st.get("viewCount", 0)),
        "videos": int(st.get("videoCount", 0)),
        "privacy_status": status.get("privacyStatus", "public"),
    }

_PENDING_OAUTH_FLOWS: dict[str, dict[str, Any]] = {}


def _require_google_libs() -> None:
    if not GOOGLE_LIBS_AVAILABLE:
        raise RuntimeError(
            "Missing Google OAuth libraries. Run: pip install google-auth google-auth-oauthlib google-api-python-client"
        )


def ensure_verify_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS verified_google_accounts (
            id TEXT PRIMARY KEY,
            purpose TEXT NOT NULL,
            email TEXT NOT NULL,
            display_name TEXT NOT NULL DEFAULT '',
            picture_url TEXT NOT NULL DEFAULT '',
            yt_channel_id TEXT NOT NULL DEFAULT '',
            yt_channel_title TEXT NOT NULL DEFAULT '',
            token_path TEXT NOT NULL,
            confirmed_by_user INTEGER NOT NULL DEFAULT 0,
            verified_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS verification_audit (
            entity_type TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            verified INTEGER NOT NULL DEFAULT 0,
            status_text TEXT NOT NULL DEFAULT '',
            details_json TEXT NOT NULL DEFAULT '{}',
            checked_at REAL NOT NULL,
            PRIMARY KEY (entity_type, entity_id)
        );

        CREATE TABLE IF NOT EXISTS pending_oauth_states (
            state TEXT PRIMARY KEY,
            client_cfg_json TEXT NOT NULL,
            redirect_uri TEXT NOT NULL,
            purpose TEXT NOT NULL DEFAULT 'drive',
            target_channel_id TEXT NOT NULL DEFAULT '',
            root_folder_name TEXT NOT NULL DEFAULT 'AutoClipping_Channels',
            code_verifier TEXT NOT NULL DEFAULT '',
            created_at REAL NOT NULL
        );
        """
    )
    vga_cols = {r[1] for r in conn.execute("PRAGMA table_info(verified_google_accounts)").fetchall()}
    if "channels_json" not in vga_cols:
        conn.execute("ALTER TABLE verified_google_accounts ADD COLUMN channels_json TEXT NOT NULL DEFAULT '[]'")
    conn.commit()


def set_verification_status(
    conn: sqlite3.Connection,
    entity_type: str,
    entity_id: str,
    verified: bool,
    status_text: str,
    details: dict | None = None,
) -> dict:
    ensure_verify_tables(conn)
    now = time.time()
    conn.execute(
        """
        INSERT INTO verification_audit(entity_type, entity_id, verified, status_text, details_json, checked_at)
        VALUES(?,?,?,?,?,?)
        ON CONFLICT(entity_type, entity_id) DO UPDATE SET
            verified=excluded.verified,
            status_text=excluded.status_text,
            details_json=excluded.details_json,
            checked_at=excluded.checked_at
        """,
        (entity_type, entity_id, 1 if verified else 0, status_text, json.dumps(details or {}, ensure_ascii=False), now),
    )
    conn.commit()
    return {
        "entity_type": entity_type,
        "entity_id": entity_id,
        "verified": bool(verified),
        "status_text": status_text,
        "details": details or {},
        "checked_at": now,
    }


def get_verification_status(conn: sqlite3.Connection, entity_type: str, entity_id: str) -> dict:
    ensure_verify_tables(conn)
    row = conn.execute(
        "SELECT * FROM verification_audit WHERE entity_type=? AND entity_id=?",
        (entity_type, entity_id),
    ).fetchone()
    if not row:
        return {"entity_type": entity_type, "entity_id": entity_id, "verified": False, "status_text": "Unverified", "details": {}}
    d = dict(row)
    return {
        "entity_type": entity_type,
        "entity_id": entity_id,
        "verified": bool(d["verified"]),
        "status_text": d["status_text"],
        "details": json.loads(d.get("details_json") or "{}"),
        "checked_at": d["checked_at"],
    }


def _resolve_client_config(conn: sqlite3.Connection, data_dir: Path) -> dict:
    row = conn.execute(
        "SELECT client_secret_json FROM api_pools WHERE TRIM(COALESCE(client_secret_json, '')) != '' ORDER BY created ASC LIMIT 1"
    ).fetchone()
    if row and row["client_secret_json"]:
        raw = json.loads(row["client_secret_json"])
        if "installed" in raw or "web" in raw:
            return raw

    secret_file = Path(data_dir) / "client_secret.json"
    if secret_file.is_file():
        return json.loads(secret_file.read_text(encoding="utf-8"))

    cid = os.getenv("GOOGLE_CLIENT_ID", "").strip()
    csec = os.getenv("GOOGLE_CLIENT_SECRET", "").strip()
    if cid and csec:
        return {
            "web": {
                "client_id": cid,
                "client_secret": csec,
                "auth_uri": "https://accounts.google.com/o/oauth2/auth",
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        }
    raise ValueError(
        "Missing Google OAuth client_secret.json! Paste your OAuth Client JSON in API Pool or place client_secret.json in data/."
    )


def verify_youtube_api_key_live(api_key: str) -> dict:
    key = (api_key or "").strip()
    if not key:
        return {"ok": False, "verified": False, "status_text": "API Key is empty."}
    url = "https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode(
        {"part": "id,snippet", "id": "dQw4w9WgXcQ", "key": key}
    )
    try:
        with urllib.request.urlopen(url, timeout=12) as resp:
            data = json.loads(resp.read().decode("utf-8"))
        if "items" in data:
            return {
                "ok": True,
                "verified": True,
                "status_text": "Verified · YouTube Data API v3 Active & Quota Available",
            }
        return {"ok": False, "verified": False, "status_text": "Unexpected response from Google API."}
    except urllib.error.HTTPError as exc:
        body = exc.read().decode("utf-8", errors="replace")
        reason = f"HTTP {exc.code}"
        try:
            err_json = json.loads(body)
            reason = err_json.get("error", {}).get("message", reason)
        except Exception:
            pass
        return {"ok": False, "verified": False, "status_text": f"Failed: {reason[:140]}"}
    except Exception as exc:
        return {"ok": False, "verified": False, "status_text": f"Network Error: {str(exc)[:120]}"}


def verify_youtube_channel_url_live(api_key: str, channel_url: str) -> dict:
    key = (api_key or "").strip()
    if not key:
        raise ValueError("Add and verify a YouTube API Pool key first before verifying a channel.")
    url = (channel_url or "").strip()
    m_handle = re.search(r"youtube\.com/@([^/?#]+)", url)
    m_id = re.search(r"youtube\.com/channel/([A-Za-z0-9_-]+)", url)
    params: dict[str, str] = {"part": "snippet,statistics,contentDetails", "key": key}
    if m_id:
        params["id"] = m_id.group(1)
    elif m_handle:
        params["forHandle"] = m_handle.group(1)
    else:
        slug = url.rstrip("/").split("/")[-1].lstrip("@")
        if not slug:
            raise ValueError("Invalid YouTube channel URL.")
        params["forHandle"] = slug

    endpoint = "https://www.googleapis.com/youtube/v3/channels?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(endpoint, timeout=15) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    items = payload.get("items") or []
    if not items:
        raise ValueError("Channel not found on YouTube. Please check the URL or @handle.")
    item = items[0]
    sn = item.get("snippet", {})
    st = item.get("statistics", {})
    return {
        "verified": True,
        "yt_channel_id": item["id"],
        "title": sn.get("title", ""),
        "custom_url": sn.get("customUrl", ""),
        "avatar": (sn.get("thumbnails", {}).get("default") or {}).get("url", ""),
        "subscribers": None if st.get("hiddenSubscriberCount") else int(st.get("subscriberCount", 0)),
        "views": int(st.get("viewCount", 0)),
        "videos": int(st.get("videoCount", 0)),
    }


def start_google_oauth_popup(
    conn: sqlite3.Connection,
    data_dir: Path,
    redirect_uri: str,
    purpose: str = "drive",
    target_channel_id: str = "",
    root_folder_name: str = "AutoClipping_Channels",
) -> dict:
    _require_google_libs()
    ensure_verify_tables(conn)
    client_cfg = _resolve_client_config(conn, data_dir)
    req_scopes = _scopes_for_purpose(purpose)
    flow = Flow.from_client_config(client_cfg, scopes=req_scopes, redirect_uri=redirect_uri)
    auth_url, state = flow.authorization_url(
        access_type="offline",
        prompt="consent select_account",
    )
    code_verifier = getattr(flow, "code_verifier", None) or ""
    now = time.time()
    conn.execute("DELETE FROM pending_oauth_states WHERE created_at < ?", (now - 1800,))
    conn.execute(
        "INSERT OR REPLACE INTO pending_oauth_states(state, client_cfg_json, redirect_uri, purpose, target_channel_id, root_folder_name, code_verifier, created_at) VALUES(?,?,?,?,?,?,?,?)",
        (
            state,
            json.dumps(client_cfg),
            redirect_uri,
            purpose,
            target_channel_id,
            root_folder_name,
            code_verifier,
            now,
        ),
    )
    conn.commit()
    return {"ok": True, "auth_url": auth_url, "state": state}


def finish_google_oauth_callback(
    conn: sqlite3.Connection,
    data_dir: Path,
    state: str,
    code: str,
) -> dict:
    _require_google_libs()
    ensure_verify_tables(conn)
    row = conn.execute("SELECT * FROM pending_oauth_states WHERE state=?", (state,)).fetchone()
    if not row:
        raise ValueError("OAuth session expired or invalid state. Please click Connect again.")
    pending = dict(row)
    conn.execute("DELETE FROM pending_oauth_states WHERE state=?", (state,))
    conn.commit()

    if time.time() - float(pending.get("created_at") or 0) > 1800:
        raise ValueError("OAuth session expired (>30 min). Please click Connect again.")

    client_cfg = json.loads(pending["client_cfg_json"])
    req_scopes = _scopes_for_purpose(pending["purpose"])
    flow = Flow.from_client_config(
        client_cfg,
        scopes=req_scopes,
        state=state,
        redirect_uri=pending["redirect_uri"],
    )
    if pending.get("code_verifier"):
        flow.code_verifier = pending["code_verifier"]
    flow.fetch_token(code=code)
    creds = flow.credentials

    oauth2_svc = build("oauth2", "v2", credentials=creds, cache_discovery=False)
    user_info = oauth2_svc.userinfo().get().execute()
    email = user_info.get("email", "")
    display_name = user_info.get("name", email)
    picture_url = user_info.get("picture", "")

    yt_channel_id = ""
    yt_channel_title = ""
    discovered_channels: list[dict] = []
    if pending["purpose"] in ("channel", "discover_channels"):
        try:
            yt_svc = build("youtube", "v3", credentials=creds, cache_discovery=False)
            seen_ids: set[str] = set()
            me = yt_svc.channels().list(part="snippet,statistics,brandingSettings,status", mine=True, maxResults=50).execute()
            for item in me.get("items") or []:
                card = _extract_youtube_channel_card(item)
                if card["yt_channel_id"] and card["yt_channel_id"] not in seen_ids:
                    seen_ids.add(card["yt_channel_id"])
                    discovered_channels.append(card)
            try:
                managed = yt_svc.channels().list(part="snippet,statistics,brandingSettings,status", managedByMe=True, maxResults=50).execute()
                for item in managed.get("items") or []:
                    card = _extract_youtube_channel_card(item)
                    if card["yt_channel_id"] and card["yt_channel_id"] not in seen_ids:
                        seen_ids.add(card["yt_channel_id"])
                        discovered_channels.append(card)
            except Exception:
                pass
            if discovered_channels:
                yt_channel_id = discovered_channels[0]["yt_channel_id"]
                yt_channel_title = discovered_channels[0]["title"]
        except Exception:
            pass

    vault_dir = Path(data_dir) / "oauth_vault"
    vault_dir.mkdir(parents=True, exist_ok=True)
    safe_email = re.sub(r"[^a-zA-Z0-9]", "_", email)
    suffix = f"_{yt_channel_id}" if (pending["purpose"] in ("channel", "discover_channels") and yt_channel_id) else ""
    acct_id = f"{pending['purpose']}_{safe_email}{suffix}"
    token_path = vault_dir / f"{acct_id}.json"
    token_path.write_text(creds.to_json(), encoding="utf-8")

    conn.execute(
        """
        INSERT INTO verified_google_accounts(
            id, purpose, email, display_name, picture_url, yt_channel_id, yt_channel_title, channels_json, token_path, confirmed_by_user, verified_at
        ) VALUES(?,?,?,?,?,?,?,?,?,?,?)
        ON CONFLICT(id) DO UPDATE SET
            email=excluded.email,
            display_name=excluded.display_name,
            picture_url=excluded.picture_url,
            yt_channel_id=excluded.yt_channel_id,
            yt_channel_title=excluded.yt_channel_title,
            channels_json=excluded.channels_json,
            token_path=excluded.token_path,
            confirmed_by_user=0,
            verified_at=excluded.verified_at
        """,
        (
            acct_id,
            pending["purpose"],
            email,
            display_name,
            picture_url,
            yt_channel_id,
            yt_channel_title,
            json.dumps(discovered_channels, ensure_ascii=False),
            str(token_path),
            0,
            time.time(),
        ),
    )
    conn.commit()

    return {
        "ok": True,
        "account_id": acct_id,
        "purpose": pending["purpose"],
        "target_channel_id": pending["target_channel_id"],
        "root_folder_name": pending["root_folder_name"],
        "email": email,
        "display_name": display_name,
        "picture_url": picture_url,
        "yt_channel_id": yt_channel_id,
        "yt_channel_title": yt_channel_title,
        "discovered_channels": discovered_channels,
        "requires_confirmation": True,
    }


def list_verified_youtube_accounts(conn: sqlite3.Connection) -> list[dict]:
    ensure_verify_tables(conn)
    rows = conn.execute(
        "SELECT id, purpose, email, display_name, picture_url, yt_channel_id, yt_channel_title, channels_json, confirmed_by_user, verified_at FROM verified_google_accounts WHERE purpose IN ('channel', 'discover_channels') ORDER BY verified_at DESC"
    ).fetchall()
    out = []
    for r in rows:
        d = dict(r)
        try:
            d["discovered_channels"] = json.loads(d.pop("channels_json", "[]") or "[]")
        except Exception:
            d["discovered_channels"] = []
        out.append(d)
    return out


def load_verified_credentials(token_path: str):
    _require_google_libs()
    p = Path(token_path)
    if not p.is_file():
        raise FileNotFoundError("OAuth token file missing. Please re-verify Google connection.")
    raw = json.loads(p.read_text(encoding="utf-8"))
    saved_scopes = raw.get("scopes") or None
    creds = Credentials.from_authorized_user_info(raw, scopes=saved_scopes)
    if creds.expired and creds.refresh_token:
        creds.refresh(Request())
        p.write_text(creds.to_json(), encoding="utf-8")
    return creds


def get_drive_credentials(conn: sqlite3.Connection):
    ensure_verify_tables(conn)
    row = conn.execute(
        "SELECT email, token_path FROM verified_google_accounts WHERE purpose='drive' AND confirmed_by_user=1 ORDER BY verified_at DESC LIMIT 1"
    ).fetchone()
    if not row:
        raise ValueError("Google Drive is NOT OAuth-verified & confirmed! Click 'Connect Google Drive' and approve via Google popup.")
    return load_verified_credentials(row["token_path"]), row["email"]


def ensure_real_drive_folder(drive_svc, name: str, parent_id: str | None = None) -> str:
    safe_q = name.replace("'", "\\'")
    q = f"name='{safe_q}' and mimeType='application/vnd.google-apps.folder' and trashed=false"
    if parent_id:
        q += f" and '{parent_id}' in parents"
    res = drive_svc.files().list(q=q, spaces="drive", fields="files(id, name)", pageSize=5).execute()
    files = res.get("files", [])
    if files:
        return files[0]["id"]
    meta: dict[str, Any] = {"name": name, "mimeType": "application/vnd.google-apps.folder"}
    if parent_id:
        meta["parents"] = [parent_id]
    created = drive_svc.files().create(body=meta, fields="id").execute()
    return created["id"]


def upload_file_to_real_drive(
    conn: sqlite3.Connection,
    local_file: Path,
    root_folder_name: str,
    channel_folder_name: str,
    day_label: str,
    mime_type: str = "video/mp4",
) -> dict:
    _require_google_libs()
    creds, email = get_drive_credentials(conn)
    drive_svc = build("drive", "v3", credentials=creds, cache_discovery=False)
    root_id = ensure_real_drive_folder(drive_svc, root_folder_name)
    ch_id = ensure_real_drive_folder(drive_svc, channel_folder_name, parent_id=root_id)
    day_id = ensure_real_drive_folder(drive_svc, day_label, parent_id=ch_id)

    media = MediaFileUpload(str(local_file), mimetype=mime_type, resumable=True)
    body = {"name": local_file.name, "parents": [day_id]}
    uploaded = drive_svc.files().create(body=body, media_body=media, fields="id, webViewLink").execute()
    return {
        "drive_file_id": uploaded["id"],
        "web_view_link": uploaded.get("webViewLink", f"https://drive.google.com/file/d/{uploaded['id']}/view"),
        "account_email": email,
    }


def fetch_youtube_studio_metrics(
    conn: sqlite3.Connection,
    channel_row: dict,
    api_key: str,
) -> dict:
    ensure_verify_tables(conn)
    cid = channel_row["id"]
    url = channel_row["url"]
    binding = conn.execute("SELECT oauth_token_path, oauth_connected FROM channel_api_bindings WHERE channel_id=?", (cid,)).fetchone()

    yt_oauth_svc = None
    if binding and binding["oauth_connected"] and binding["oauth_token_path"] and GOOGLE_LIBS_AVAILABLE:
        try:
            creds_pub = load_verified_credentials(binding["oauth_token_path"])
            yt_oauth_svc = build("youtube", "v3", credentials=creds_pub, cache_discovery=False)
        except Exception:
            yt_oauth_svc = None

    pub_info: dict[str, Any] = {
        "verified": True,
        "yt_channel_id": channel_row.get("yt_channel_id", ""),
        "title": channel_row.get("name", ""),
        "custom_url": channel_row.get("handle", ""),
        "avatar": channel_row.get("avatar_url", ""),
        "description": channel_row.get("description", ""),
        "subscribers": None,
        "views": 0,
        "videos": 0,
    }
    ch_item: dict[str, Any] = {}

    if yt_oauth_svc is not None:
        try:
            if pub_info["yt_channel_id"]:
                ch_resp = yt_oauth_svc.channels().list(part="snippet,statistics,contentDetails,status", id=pub_info["yt_channel_id"]).execute()
                if ch_resp.get("items"):
                    ch_item = ch_resp["items"][0]
            if not ch_item:
                ch_resp = yt_oauth_svc.channels().list(part="snippet,statistics,contentDetails,status", mine=True).execute()
                if ch_resp.get("items"):
                    ch_item = ch_resp["items"][0]
        except Exception:
            ch_item = {}

    if not ch_item and (api_key or "").strip() and (url or "").strip():
        try:
            pub_info = verify_youtube_channel_url_live(api_key, url)
            yt_cid = pub_info["yt_channel_id"]
            ch_endpoint = "https://www.googleapis.com/youtube/v3/channels?" + urllib.parse.urlencode(
                {"part": "snippet,statistics,contentDetails,status", "id": yt_cid, "key": api_key}
            )
            with urllib.request.urlopen(ch_endpoint, timeout=15) as r:
                ch_data = json.loads(r.read().decode("utf-8"))
            ch_item = (ch_data.get("items") or [{}])[0]
        except Exception:
            ch_item = {}

    if ch_item:
        card = _extract_youtube_channel_card(ch_item)
        pub_info.update({
            "yt_channel_id": card["yt_channel_id"],
            "title": card["title"],
            "custom_url": card["custom_url"],
            "avatar": card["avatar_url"],
            "description": card["description"],
            "subscribers": card["subscribers"],
            "views": card["views"],
            "videos": card["videos"],
        })

    yt_cid = pub_info.get("yt_channel_id", "")
    videos_out = []
    total_likes_recent = 0
    total_comments_recent = 0
    uploads_pl = (ch_item.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads", ""))
    if uploads_pl:
        vids: list[str] = []
        v_items: list[dict] = []
        if yt_oauth_svc is not None:
            try:
                pl_data = yt_oauth_svc.playlistItems().list(part="contentDetails", playlistId=uploads_pl, maxResults=25).execute()
                vids = [x["contentDetails"]["videoId"] for x in pl_data.get("items", []) if x.get("contentDetails", {}).get("videoId")]
                if vids:
                    v_data = yt_oauth_svc.videos().list(part="snippet,statistics,status,contentDetails", id=",".join(vids)).execute()
                    v_items = v_data.get("items", [])
            except Exception:
                v_items = []
        if not v_items and (api_key or "").strip():
            pl_url = "https://www.googleapis.com/youtube/v3/playlistItems?" + urllib.parse.urlencode(
                {"part": "contentDetails", "playlistId": uploads_pl, "maxResults": 25, "key": api_key}
            )
            with urllib.request.urlopen(pl_url, timeout=15) as r:
                pl_data = json.loads(r.read().decode("utf-8"))
            vids = [x["contentDetails"]["videoId"] for x in pl_data.get("items", []) if x.get("contentDetails", {}).get("videoId")]
            if vids:
                v_url = "https://www.googleapis.com/youtube/v3/videos?" + urllib.parse.urlencode(
                    {"part": "snippet,statistics,status,contentDetails", "id": ",".join(vids), "key": api_key}
                )
                with urllib.request.urlopen(v_url, timeout=15) as r:
                    v_data = json.loads(r.read().decode("utf-8"))
                v_items = v_data.get("items", [])

        for v in v_items:
            vst = v.get("statistics", {})
            vsn = v.get("snippet", {})
            vstatus = v.get("status", {})
            vcd = v.get("contentDetails", {})
            lk = int(vst.get("likeCount", 0))
            cm = int(vst.get("commentCount", 0))
            vw = int(vst.get("viewCount", 0))
            total_likes_recent += lk
            total_comments_recent += cm
            vthumbs = vsn.get("thumbnails") or {}
            videos_out.append(
                {
                    "id": v["id"],
                    "title": vsn.get("title", ""),
                    "description": vsn.get("description", ""),
                    "tags": vsn.get("tags") or [],
                    "published": vsn.get("publishedAt", ""),
                    "duration": vcd.get("duration", ""),
                    "thumbnail": (vthumbs.get("high") or vthumbs.get("medium") or vthumbs.get("default") or {}).get("url", ""),
                    "privacy": vstatus.get("privacyStatus", "public"),
                    "views": vw,
                    "likes": lk,
                    "comments": cm,
                }
            )
    has_oauth = bool(binding and binding["oauth_connected"] and binding["oauth_token_path"])
    studio_metrics = {
        "oauth_connected": has_oauth,
        "monetized": False,
        "estimated_revenue": None,
        "rpm": None,
        "cpm": None,
        "views_28d": 0 if has_oauth else None,
        "likes_28d": total_likes_recent,
        "shares_28d": 0 if has_oauth else None,
        "comments_28d": total_comments_recent,
        "watch_time_hours_28d": 0.0 if has_oauth else None,
        "note": (
            "Studio OAuth connected · Loading 28-day YouTube Studio insights..."
            if has_oauth
            else "Connect Channel Studio OAuth to unlock 28-day Shares, Watch Time, RPM & Revenue."
        ),
    }

    if has_oauth and GOOGLE_LIBS_AVAILABLE:
        try:
            creds = load_verified_credentials(binding["oauth_token_path"])
            yta = build("youtubeAnalytics", "v2", credentials=creds, cache_discovery=False)
            end_d = dt.date.today().isoformat()
            start_d = (dt.date.today() - dt.timedelta(days=28)).isoformat()

            rep = yta.reports().query(
                ids="channel==MINE",
                startDate=start_d,
                endDate=end_d,
                metrics="views,likes,shares,comments,estimatedMinutesWatched",
            ).execute()
            rows = rep.get("rows") or []
            if rows:
                v28, l28, s28, c28, mins28 = rows[0]
                studio_metrics.update(
                    {
                        "oauth_connected": True,
                        "views_28d": int(v28),
                        "likes_28d": int(l28),
                        "shares_28d": int(s28),
                        "comments_28d": int(c28),
                        "watch_time_hours_28d": round(float(mins28) / 60.0, 2),
                        "note": "Live 28-day YouTube Studio Analytics loaded.",
                    }
                )
                try:
                    mrep = yta.reports().query(
                        ids="channel==MINE",
                        startDate=start_d,
                        endDate=end_d,
                        metrics="estimatedRevenue,cpm",
                    ).execute()
                    mrows = mrep.get("rows") or []
                    if mrows:
                        rev, cpm = float(mrows[0][0]), float(mrows[0][1])
                        rpm = round((rev / max(1, int(v28))) * 1000.0, 3)
                        studio_metrics.update(
                            {
                                "monetized": True,
                                "estimated_revenue": round(rev, 2),
                                "cpm": round(cpm, 2),
                                "rpm": rpm,
                            }
                        )
                except Exception:
                    studio_metrics["monetized"] = False
                    studio_metrics["note"] = "Studio OAuth active · Not monetized yet (YPP required for RPM/Revenue)."
            else:
                studio_metrics["note"] = "Studio OAuth active · 0 analytics views recorded in the last 28 days."
        except Exception as exc:
            err_txt = str(exc)
            if "accessNotConfigured" in err_txt or "YouTube Analytics API" in err_txt:
                studio_metrics["note"] = "Studio OAuth active · Enable 'YouTube Analytics API' in Google Cloud Console for 28d Watch Time & RPM."
            else:
                studio_metrics["note"] = f"Studio OAuth active (Data API linked) · Analytics notice: {err_txt[:95]}"

    return {
        "connected": True,
        "channel": pub_info,
        "views": pub_info["views"],
        "subscribers": pub_info["subscribers"],
        "videos": pub_info["videos"],
        "studio": studio_metrics,
        "series": videos_out,
    }


def update_youtube_video_metadata(
    conn: sqlite3.Connection,
    channel_id: str,
    video_id: str,
    title: str,
    description: str,
    privacy_status: str = "public",
) -> dict:
    """Edits a video's title, description, or privacy status directly on YouTube via Studio OAuth."""
    _require_google_libs()
    binding = conn.execute(
        "SELECT oauth_token_path, oauth_connected FROM channel_api_bindings WHERE channel_id=?",
        (channel_id,),
    ).fetchone()
    if not binding or not binding["oauth_connected"] or not binding["oauth_token_path"]:
        raise ValueError("Connect Channel Studio OAuth first to edit or manage videos on YouTube.")
    creds = load_verified_credentials(binding["oauth_token_path"])
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    cur = yt.videos().list(part="snippet,status", id=video_id).execute()
    items = cur.get("items") or []
    if not items:
        raise ValueError("Video not found on YouTube.")
    snippet = items[0]["snippet"]
    snippet["title"] = title.strip() or snippet["title"]
    snippet["description"] = description
    status = items[0].get("status", {})
    if privacy_status in ("public", "unlisted", "private"):
        status["privacyStatus"] = privacy_status
    updated = yt.videos().update(
        part="snippet,status",
        body={"id": video_id, "snippet": snippet, "status": status},
    ).execute()
    return {"ok": True, "video": updated}


def delete_youtube_video(conn: sqlite3.Connection, channel_id: str, video_id: str) -> dict:
    """Deletes a video from the connected YouTube channel via Studio OAuth."""
    _require_google_libs()
    binding = conn.execute(
        "SELECT oauth_token_path, oauth_connected FROM channel_api_bindings WHERE channel_id=?",
        (channel_id,),
    ).fetchone()
    if not binding or not binding["oauth_connected"] or not binding["oauth_token_path"]:
        raise ValueError("Connect Channel Studio OAuth first to delete videos on YouTube.")
    creds = load_verified_credentials(binding["oauth_token_path"])
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    yt.videos().delete(id=video_id).execute()
    return {"ok": True, "deleted_video_id": video_id}


def update_youtube_channel_description(conn: sqlite3.Connection, channel_id: str, description: str) -> dict:
    """Updates channel description on YouTube via Studio OAuth while preserving existing brandingSettings."""
    _require_google_libs()
    binding = conn.execute(
        "SELECT oauth_token_path, oauth_connected FROM channel_api_bindings WHERE channel_id=?",
        (channel_id,),
    ).fetchone()
    if not binding or not binding["oauth_connected"] or not binding["oauth_token_path"]:
        raise ValueError("Connect Channel Studio OAuth first to sync channel description to YouTube.")
    ch_row = conn.execute("SELECT yt_channel_id FROM channels WHERE id=?", (channel_id,)).fetchone()
    target_yt_id = (ch_row["yt_channel_id"] if ch_row else "") or ""
    creds = load_verified_credentials(binding["oauth_token_path"])
    yt = build("youtube", "v3", credentials=creds, cache_discovery=False)
    if target_yt_id:
        me = yt.channels().list(part="id,brandingSettings", id=target_yt_id).execute()
    else:
        me = yt.channels().list(part="id,brandingSettings", mine=True).execute()
    items = me.get("items") or []
    if not items:
        raise ValueError("Authenticated YouTube channel not found.")
    yt_cid = items[0]["id"]
    bs = items[0].get("brandingSettings") or {}
    ch_bs = bs.get("channel") or {}
    ch_bs.pop("title", None)
    ch_bs["description"] = description
    bs["channel"] = ch_bs
    yt.channels().update(part="brandingSettings", body={"id": yt_cid, "brandingSettings": bs}).execute()
    return {"ok": True, "yt_channel_id": yt_cid, "description": description}


def get_youtube_cookie_status(conn: sqlite3.Connection, data_dir: Path) -> dict:
    ensure_verify_tables(conn)
    cookie_path = Path(data_dir) / "youtube_cookies.txt"
    audit = get_verification_status(conn, "youtube_cookie", "primary")
    if not cookie_path.is_file() or cookie_path.stat().st_size < 20:
        return {
            "installed": False,
            "verified": False,
            "cookie_count": 0,
            "has_auth_cookies": False,
            "status_text": "No youtube_cookies.txt uploaded yet (Optional anti-bot bypass).",
            "updated_at": None,
        }
    raw = cookie_path.read_text(encoding="utf-8", errors="replace")
    lines = [
        ln.strip()
        for ln in raw.splitlines()
        if ln.strip() and not ln.strip().startswith("#") and ("youtube.com" in ln or "google.com" in ln)
    ]
    auth_names = {"SID", "HSID", "SSID", "APISID", "SAPISID", "__Secure-1PSID", "__Secure-3PSID", "LOGIN_INFO"}
    found_auth = set()
    for ln in lines:
        parts = ln.split("\t")
        if len(parts) >= 6 and parts[5] in auth_names:
            found_auth.add(parts[5])
    return {
        "installed": True,
        "verified": bool(audit.get("verified")),
        "cookie_count": len(lines),
        "has_auth_cookies": len(found_auth) > 0,
        "auth_tokens_detected": sorted(found_auth),
        "status_text": audit.get("status_text") or f"Loaded {len(lines)} cookies — Click 'Test Cookie' to verify live.",
        "updated_at": cookie_path.stat().st_mtime,
    }


def save_youtube_cookie_content(conn: sqlite3.Connection, data_dir: Path, content: str) -> dict:
    ensure_verify_tables(conn)
    txt = (content or "").strip()
    if not txt:
        raise ValueError("Cookie content is empty. Paste Netscape cookies.txt text or upload a .txt file.")
    valid_lines = [
        ln for ln in txt.splitlines()
        if ln.strip() and not ln.strip().startswith("#") and len(ln.split("\t")) >= 6
    ]
    if not valid_lines:
        raise ValueError("Invalid Netscape cookies.txt format! Export using 'Get cookies.txt LOCALLY' extension.")
    yt_lines = [ln for ln in valid_lines if "youtube.com" in ln or "google.com" in ln]
    if not yt_lines:
        raise ValueError("No youtube.com or google.com cookies found in that file.")

    Path(data_dir).mkdir(parents=True, exist_ok=True)
    cookie_path = Path(data_dir) / "youtube_cookies.txt"
    if not txt.startswith("# Netscape HTTP Cookie File"):
        txt = "# Netscape HTTP Cookie File\n" + txt
    cookie_path.write_text(txt + "\n", encoding="utf-8")

    set_verification_status(
        conn,
        "youtube_cookie",
        "primary",
        False,
        f"Saved {len(yt_lines)} YouTube/Google cookies — Click 'Test Cookie' to verify.",
        {"cookie_count": len(yt_lines)},
    )
    return get_youtube_cookie_status(conn, data_dir)


def delete_youtube_cookie(conn: sqlite3.Connection, data_dir: Path) -> dict:
    ensure_verify_tables(conn)
    cookie_path = Path(data_dir) / "youtube_cookies.txt"
    cookie_path.unlink(missing_ok=True)
    conn.execute("DELETE FROM verification_audit WHERE entity_type='youtube_cookie' AND entity_id='primary'")
    conn.commit()
    return get_youtube_cookie_status(conn, data_dir)


def test_youtube_cookie_live(conn: sqlite3.Connection, data_dir: Path, test_url: str = "") -> dict:
    """Tests youtube_cookies.txt directly against YouTube via yt-dlp extract_info(download=False)."""
    ensure_verify_tables(conn)
    cookie_path = Path(data_dir) / "youtube_cookies.txt"
    if not cookie_path.is_file() or cookie_path.stat().st_size < 20:
        raise ValueError("No youtube_cookies.txt saved yet! Input or upload your cookie file first.")

    probe_url = (test_url or "").strip() or "https://www.youtube.com/watch?v=dQw4w9WgXcQ"
    try:
        import yt_dlp
    except ImportError as exc:
        raise RuntimeError("yt-dlp is not installed in this environment.") from exc

    opts = {
        "cookiefile": str(cookie_path),
        "quiet": True,
        "no_warnings": True,
        "skip_download": True,
        "noplaylist": True,
        "extract_flat": False,
        "socket_timeout": 20,
    }
    try:
        with yt_dlp.YoutubeDL(opts) as ydl:
            info = ydl.extract_info(probe_url, download=False)
        if not info or not info.get("id"):
            raise RuntimeError("YouTube returned empty video metadata.")
        title = info.get("title") or info.get("id")
        formats = info.get("formats") or []
        msg = f"Verified Active · Bypassed Bot-Check ({len(formats)} streams accessible · Tested: {title[:42]})"
        audit = set_verification_status(
            conn,
            "youtube_cookie",
            "primary",
            True,
            msg,
            {"tested_url": probe_url, "video_title": title, "formats_count": len(formats)},
        )
        return {"ok": True, "verified": True, "status_text": msg, "video_title": title, "audit": audit}
    except Exception as exc:
        err_s = str(exc).replace("\n", " ")[:180]
        if "Sign in to confirm" in err_s or "bot" in err_s.lower():
            msg = f"Cookie Expired / Bot-Blocked: Export fresh cookies from Gmail #2 ({err_s[:100]})"
        else:
            msg = f"Test Failed: {err_s}"
        audit = set_verification_status(conn, "youtube_cookie", "primary", False, msg, {"error": err_s})
        return {"ok": False, "verified": False, "status_text": msg, "audit": audit}
