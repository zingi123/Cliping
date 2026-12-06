#!/usr/bin/env python3
"""USA Schedule & Queue Engine for ZONGI / AutoClipping Studio.
Implements SCHEDULE_FOR_USA.md rules without fake OAuth, upload, or publishing code.
Uses zoneinfo + tzdata for accurate USA Daylight Saving Time conversion.
"""
import datetime as dt
import json
import sqlite3
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

REVIEW_CHECK_KEYS = [
    "title_short_one_emoji_max",
    "description_credit_and_link",
    "hashtags_reviewed",
    "hook_first_3s_no_intro",
    "srt_english_no_bg_box",
    "permission_or_transformative_noted",
    "music_royalty_free_or_muted",
]

DEFAULT_SLOT_TIMES = ["12:00", "17:00", "20:00"]  # UNVERIFIED placeholders per SCHEDULE_FOR_USA.md
SLOT_NAMES = ["First", "Second", "Third", "Fourth", "Fifth"]


class ScheduleRuleError(ValueError):
    """Raised when a scheduling, ordering, volume, or review-gate rule is violated."""


def run_usa_schedule_migrations(conn: sqlite3.Connection, start_version: int = 1) -> int:
    """Applies numbered migrations for channels.stagger_offset_min, studio_settings,
    channel_preferences.volume_unlocked, schedule columns, and audit_events.
    """
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version INTEGER PRIMARY KEY,
            name TEXT NOT NULL,
            applied_at TEXT NOT NULL
        )
        """
    )
    applied = {row[0] for row in cur.execute("SELECT version FROM schema_migrations").fetchall()}

    def _col_exists(table: str, col: str) -> bool:
        cols = [r[1] for r in cur.execute(f"PRAGMA table_info({table})").fetchall()]
        return col in cols

    def _table_exists(table: str) -> bool:
        row = cur.execute(
            "SELECT 1 FROM sqlite_master WHERE type='table' AND name=?", (table,)
        ).fetchone()
        return row is not None

    # Base tables if not already created by host Studio DB
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS channels (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            stagger_offset_min INTEGER NOT NULL DEFAULT 0,
            created_at TEXT NOT NULL DEFAULT ''
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS channel_preferences (
            channel_id TEXT PRIMARY KEY,
            timezone TEXT NOT NULL DEFAULT 'America/New_York',
            volume_unlocked INTEGER NOT NULL DEFAULT 0,
            slots_per_day INTEGER NOT NULL DEFAULT 3,
            slot_times_json TEXT NOT NULL DEFAULT '["12:00","17:00","20:00"]'
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS schedule (
            id TEXT PRIMARY KEY,
            channel_id TEXT NOT NULL,
            day_label TEXT NOT NULL,
            slot_label TEXT NOT NULL,
            slot_date TEXT NOT NULL,
            slot_time TEXT NOT NULL,
            scheduled_local TEXT NOT NULL,
            scheduled_utc TEXT NOT NULL,
            clip_id TEXT NOT NULL,
            source_video_id TEXT NOT NULL,
            title TEXT NOT NULL DEFAULT '',
            description TEXT NOT NULL DEFAULT '',
            hashtags TEXT NOT NULL DEFAULT '',
            srt_lang TEXT NOT NULL DEFAULT 'en',
            srt_background_box INTEGER NOT NULL DEFAULT 0,
            review_state TEXT NOT NULL DEFAULT 'draft',
            review_checks TEXT NOT NULL DEFAULT '{}',
            dry_run INTEGER NOT NULL DEFAULT 1,
            publish_status TEXT NOT NULL DEFAULT 'blocked_needs_setup',
            created_at TEXT NOT NULL DEFAULT ''
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS audit_events (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            entity_type TEXT NOT NULL,
            entity_id TEXT NOT NULL,
            action TEXT NOT NULL,
            details_json TEXT NOT NULL,
            created_at TEXT NOT NULL
        )
        """
    )

    v = start_version

    # Migration v+0: channels.stagger_offset_min
    if v not in applied:
        if _table_exists("channels") and not _col_exists("channels", "stagger_offset_min"):
            cur.execute("ALTER TABLE channels ADD COLUMN stagger_offset_min INTEGER NOT NULL DEFAULT 0")
        cur.execute(
            "INSERT INTO schema_migrations(version, name, applied_at) VALUES (?, ?, ?)",
            (v, "add_channels_stagger_offset_min", dt.datetime.now(dt.timezone.utc).isoformat()),
        )
    v += 1

    # Migration v+1: studio_settings table
    if v not in applied:
        cur.execute(
            """
            CREATE TABLE IF NOT EXISTS studio_settings (
                key TEXT PRIMARY KEY,
                value TEXT NOT NULL
            )
            """
        )
        defaults = {
            "stagger_step_minutes": "10",
            "stagger_max_minutes": "50",
            "wrap_shift_minutes": "0",
            "slots_per_day": "3",
            "default_slot_times": json.dumps(DEFAULT_SLOT_TIMES),
        }
        for k, val in defaults.items():
            cur.execute("INSERT OR IGNORE INTO studio_settings(key, value) VALUES (?, ?)", (k, val))
        cur.execute(
            "INSERT INTO schema_migrations(version, name, applied_at) VALUES (?, ?, ?)",
            (v, "create_studio_settings", dt.datetime.now(dt.timezone.utc).isoformat()),
        )
    v += 1

    # Migration v+2: channel_preferences.volume_unlocked
    if v not in applied:
        if _table_exists("channel_preferences") and not _col_exists("channel_preferences", "volume_unlocked"):
            cur.execute("ALTER TABLE channel_preferences ADD COLUMN volume_unlocked INTEGER NOT NULL DEFAULT 0")
        cur.execute(
            "INSERT INTO schema_migrations(version, name, applied_at) VALUES (?, ?, ?)",
            (v, "add_channel_preferences_volume_unlocked", dt.datetime.now(dt.timezone.utc).isoformat()),
        )
    v += 1

    # Migration v+3: schedule USA columns
    if v not in applied:
        needed_cols = {
            "slot_time": "TEXT NOT NULL DEFAULT '12:00'",
            "scheduled_local": "TEXT NOT NULL DEFAULT ''",
            "scheduled_utc": "TEXT NOT NULL DEFAULT ''",
            "review_state": "TEXT NOT NULL DEFAULT 'draft'",
            "review_checks": "TEXT NOT NULL DEFAULT '{}'",
            "source_video_id": "TEXT NOT NULL DEFAULT ''",
            "dry_run": "INTEGER NOT NULL DEFAULT 1",
        }
        for col, ddl in needed_cols.items():
            if not _col_exists("schedule", col):
                cur.execute(f"ALTER TABLE schedule ADD COLUMN {col} {ddl}")
        cur.execute(
            "INSERT INTO schema_migrations(version, name, applied_at) VALUES (?, ?, ?)",
            (v, "add_schedule_usa_columns", dt.datetime.now(dt.timezone.utc).isoformat()),
        )
    v += 1

    conn.commit()
    return v


def _log_audit(conn: sqlite3.Connection, entity_type: str, entity_id: str, action: str, details: dict) -> None:
    conn.execute(
        "INSERT INTO audit_events(entity_type, entity_id, action, details_json, created_at) VALUES (?, ?, ?, ?, ?)",
        (entity_type, entity_id, action, json.dumps(details), dt.datetime.now(dt.timezone.utc).isoformat()),
    )


def get_schedule_settings(conn: sqlite3.Connection) -> dict:
    rows = dict(conn.execute("SELECT key, value FROM studio_settings").fetchall())
    return {
        "stagger_step_minutes": int(rows.get("stagger_step_minutes", 10)),
        "stagger_max_minutes": int(rows.get("stagger_max_minutes", 50)),
        "wrap_shift_minutes": int(rows.get("wrap_shift_minutes", 0)),
        "slots_per_day": int(rows.get("slots_per_day", 3)),
        "default_slot_times": json.loads(rows.get("default_slot_times", json.dumps(DEFAULT_SLOT_TIMES))),
    }


def update_schedule_settings(conn: sqlite3.Connection, updates: dict) -> dict:
    allowed = {"stagger_step_minutes", "stagger_max_minutes", "wrap_shift_minutes", "slots_per_day", "default_slot_times"}
    for k, v in updates.items():
        if k not in allowed:
            continue
        val_str = json.dumps(v) if k == "default_slot_times" else str(int(v))
        conn.execute(
            "INSERT INTO studio_settings(key, value) VALUES (?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
            (k, val_str),
        )
    _log_audit(conn, "studio_settings", "schedule", "update_settings", updates)
    conn.commit()
    return get_schedule_settings(conn)


def compute_next_channel_offset(conn: sqlite3.Connection) -> tuple[int, str | None]:
    """Assigns lowest unused offset in current lap; wraps with optional wrap_shift_minutes."""
    cfg = get_schedule_settings(conn)
    step = max(1, cfg["stagger_step_minutes"])
    max_off = max(0, cfg["stagger_max_minutes"])
    wrap_shift = max(0, cfg["wrap_shift_minutes"])

    existing_offsets = [r[0] for r in conn.execute("SELECT stagger_offset_min FROM channels").fetchall()]
    used_set = set(existing_offsets)

    lap = 0
    while lap < 100:
        shift = (lap * wrap_shift) % step if wrap_shift > 0 else 0
        candidates = list(range(shift, max_off + 1, step))
        if not candidates:
            candidates = [0]
        for cand in candidates:
            if cand not in used_set:
                warning = None
                if lap > 0 and wrap_shift == 0:
                    warning = f"All {len(candidates)} offsets in lap 1 are used; wrapped to {cand} (two channels now share the same minute)."
                return cand, warning
        # If wrap_shift == 0 and all candidates in lap 0 are already used, wrap back to 0 with warning
        if wrap_shift == 0:
            warning = f"All {len(candidates)} offsets are used; wrapped back to 0 (two channels now share the same minute)."
            return 0, warning
        lap += 1

    return 0, "Wrapped to offset 0 after max laps."


def create_channel(
    conn: sqlite3.Connection,
    channel_id: str,
    name: str,
    timezone: str = "America/New_York",
    volume_unlocked: bool = False,
) -> dict:
    # Validate timezone via zoneinfo / tzdata
    try:
        ZoneInfo(timezone)
    except ZoneInfoNotFoundError as exc:
        raise ScheduleRuleError(f"Unknown IANA timezone '{timezone}': {exc}") from exc

    offset, warning = compute_next_channel_offset(conn)
    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    conn.execute(
        "INSERT INTO channels(id, name, stagger_offset_min, created_at) VALUES (?, ?, ?, ?)",
        (channel_id, name, offset, now_iso),
    )
    conn.execute(
        """
        INSERT INTO channel_preferences(channel_id, timezone, volume_unlocked, slots_per_day, slot_times_json)
        VALUES (?, ?, ?, ?, ?)
        """,
        (channel_id, timezone, 1 if volume_unlocked else 0, 3, json.dumps(DEFAULT_SLOT_TIMES)),
    )
    _log_audit(conn, "channel", channel_id, "create_channel", {"offset": offset, "timezone": timezone, "warning": warning})
    conn.commit()
    return {
        "id": channel_id,
        "name": name,
        "stagger_offset_min": offset,
        "timezone": timezone,
        "volume_unlocked": bool(volume_unlocked),
        "warning": warning,
    }


def set_channel_offset(conn: sqlite3.Connection, channel_id: str, offset_min: int) -> dict:
    cfg = get_schedule_settings(conn)
    if offset_min < 0 or offset_min > cfg["stagger_max_minutes"]:
        raise ScheduleRuleError(f"Offset {offset_min} out of range 0..{cfg['stagger_max_minutes']}")
    cur = conn.execute("UPDATE channels SET stagger_offset_min=? WHERE id=?", (int(offset_min), channel_id))
    if cur.rowcount == 0:
        raise KeyError(f"Channel not found: {channel_id}")
    _log_audit(conn, "channel", channel_id, "set_offset", {"stagger_offset_min": int(offset_min)})
    conn.commit()
    return {"id": channel_id, "stagger_offset_min": int(offset_min)}


def set_channel_volume_unlocked(conn: sqlite3.Connection, channel_id: str, unlocked: bool) -> dict:
    cur = conn.execute(
        "UPDATE channel_preferences SET volume_unlocked=? WHERE channel_id=?",
        (1 if unlocked else 0, channel_id),
    )
    if cur.rowcount == 0:
        raise KeyError(f"Channel preferences not found: {channel_id}")
    _log_audit(conn, "channel", channel_id, "set_volume_unlocked", {"volume_unlocked": bool(unlocked)})
    conn.commit()
    return {"channel_id": channel_id, "volume_unlocked": bool(unlocked)}


def delete_channel(conn: sqlite3.Connection, channel_id: str) -> None:
    """Deletes channel and ONLY its own queue items; does NOT shift other channels' offsets."""
    cur = conn.execute("DELETE FROM channels WHERE id=?", (channel_id,))
    if cur.rowcount == 0:
        raise KeyError(f"Channel not found: {channel_id}")
    conn.execute("DELETE FROM channel_preferences WHERE channel_id=?", (channel_id,))
    conn.execute("DELETE FROM schedule WHERE channel_id=?", (channel_id,))
    _log_audit(conn, "channel", channel_id, "delete_channel", {"deleted": True})
    conn.commit()


def compute_usa_slot_timestamps(
    slot_date_str: str,
    base_slot_time_str: str,
    offset_minutes: int,
    tz_name: str,
) -> tuple[str, str]:
    """Computes (scheduled_local_iso, scheduled_utc_iso) using zoneinfo so DST transitions are accurate."""
    tz = ZoneInfo(tz_name)
    y, m, d = [int(x) for x in slot_date_str.split("-")]
    hh, mm = [int(x) for x in base_slot_time_str.split(":")]
    naive_base = dt.datetime(y, m, d, hh, mm, 0)
    naive_shifted = naive_base + dt.timedelta(minutes=int(offset_minutes))
    aware_local = naive_shifted.replace(tzinfo=tz)
    aware_utc = aware_local.astimezone(dt.timezone.utc)
    return aware_local.isoformat(), aware_utc.isoformat()


def enqueue_clip_slot(
    conn: sqlite3.Connection,
    item_id: str,
    channel_id: str,
    day_index: int,
    slot_index: int,
    slot_date: str,
    clip_id: str,
    source_video_id: str,
    title: str = "",
    description: str = "",
    hashtags: str = "",
    base_slot_time: str | None = None,
) -> dict:
    ch = conn.execute("SELECT id, stagger_offset_min FROM channels WHERE id=?", (channel_id,)).fetchone()
    if not ch:
        raise KeyError(f"Unknown channel: {channel_id}")
    prefs = conn.execute(
        "SELECT timezone, volume_unlocked, slots_per_day, slot_times_json FROM channel_preferences WHERE channel_id=?",
        (channel_id,),
    ).fetchone()
    if not prefs:
        raise KeyError(f"Missing channel_preferences for: {channel_id}")

    offset_min = int(ch[1])
    tz_name = prefs[0]
    volume_unlocked = bool(prefs[1])
    slot_times = json.loads(prefs[3])

    if slot_index < 0 or slot_index >= len(slot_times):
        raise ScheduleRuleError(f"Invalid slot_index {slot_index} (available 0..{len(slot_times)-1})")

    day_label = f"Day_{day_index:02d}"
    slot_name = SLOT_NAMES[slot_index] if slot_index < len(SLOT_NAMES) else f"Slot_{slot_index+1}"
    slot_label = f"{day_label}/{slot_name}"

    # Rule: Never overwrite slot collision silently
    existing_slot = conn.execute(
        "SELECT id FROM schedule WHERE channel_id=? AND slot_date=? AND slot_label=?",
        (channel_id, slot_date, slot_label),
    ).fetchone()
    if existing_slot:
        raise ScheduleRuleError(f"Slot collision on {channel_id} {slot_date} {slot_label} (occupied by {existing_slot[0]})")

    # Rule: Same clip cannot be scheduled on two channels (or duplicated)
    dup_clip = conn.execute(
        "SELECT channel_id, id FROM schedule WHERE clip_id=?",
        (clip_id,),
    ).fetchone()
    if dup_clip:
        raise ScheduleRuleError(f"Duplicate clip '{clip_id}' already scheduled on channel '{dup_clip[0]}' ({dup_clip[1]})")

    # Rule: Volume limit per day per channel (max 2 until volume_unlocked=True, max 5 when unlocked)
    day_count = conn.execute(
        "SELECT COUNT(*) FROM schedule WHERE channel_id=? AND slot_date=?",
        (channel_id, slot_date),
    ).fetchone()[0]
    daily_cap = 5 if volume_unlocked else 2
    if day_count >= daily_cap:
        raise ScheduleRuleError(
            f"Daily volume limit reached ({day_count}/{daily_cap}) for {channel_id} on {slot_date} (volume_unlocked={volume_unlocked})"
        )

    # Rule: Same source_video_id never in two consecutive slots of one channel
    last_item = conn.execute(
        """
        SELECT source_video_id, slot_label FROM schedule
        WHERE channel_id=?
        ORDER BY slot_date DESC, scheduled_utc DESC, rowid DESC
        LIMIT 1
        """,
        (channel_id,),
    ).fetchone()
    if last_item and last_item[0] == source_video_id:
        raise ScheduleRuleError(
            f"Consecutive slot source violation: source_video_id '{source_video_id}' already used in previous slot ({last_item[1]})"
        )

    chosen_base_time = base_slot_time or slot_times[slot_index]
    sched_local, sched_utc = compute_usa_slot_timestamps(slot_date, chosen_base_time, offset_min, tz_name)
    now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
    initial_checks = {k: False for k in REVIEW_CHECK_KEYS}

    sched_cols = {r[1] for r in conn.execute("PRAGMA table_info(schedule)").fetchall()}
    ins_cols = [
        "id", "channel_id", "day_label", "slot_label", "slot_date", "slot_time",
        "scheduled_local", "scheduled_utc", "clip_id", "source_video_id",
        "title", "description", "hashtags", "srt_lang", "srt_background_box",
        "review_state", "review_checks", "dry_run", "publish_status", "created_at",
    ]
    ins_vals = [
        item_id, channel_id, day_label, slot_label, slot_date, chosen_base_time,
        sched_local, sched_utc, clip_id, source_video_id,
        title, description, hashtags, "en", 0,
        "draft", json.dumps(initial_checks), 1, "blocked_needs_setup", now_iso,
    ]
    if "created" in sched_cols:
        ins_cols.append("created")
        ins_vals.append(dt.datetime.now(dt.timezone.utc).timestamp())
    if "day" in sched_cols:
        ins_cols.append("day")
        ins_vals.append(day_index)
    if "slot" in sched_cols:
        ins_cols.append("slot")
        ins_vals.append(slot_index + 1)
    placeholders = ", ".join(["?"] * len(ins_cols))
    conn.execute(
        f"INSERT INTO schedule({', '.join(ins_cols)}) VALUES ({placeholders})",
        tuple(ins_vals),
    )
    _log_audit(conn, "schedule", item_id, "enqueue_draft", {"channel_id": channel_id, "slot_label": slot_label, "scheduled_utc": sched_utc})
    conn.commit()
    return get_queue_item(conn, channel_id, item_id)


def get_queue_item(conn: sqlite3.Connection, channel_id: str, item_id: str) -> dict:
    row = conn.execute(
        """
        SELECT id, channel_id, day_label, slot_label, slot_date, slot_time,
               scheduled_local, scheduled_utc, clip_id, source_video_id,
               title, description, hashtags, srt_lang, srt_background_box,
               review_state, review_checks, dry_run, publish_status
        FROM schedule WHERE channel_id=? AND id=?
        """,
        (channel_id, item_id),
    ).fetchone()
    if not row:
        raise KeyError(f"Queue item '{item_id}' not found on channel '{channel_id}'")
    return {
        "id": row[0],
        "channel_id": row[1],
        "day_label": row[2],
        "slot_label": row[3],
        "slot_date": row[4],
        "slot_time": row[5],
        "scheduled_local": row[6],
        "scheduled_utc": row[7],
        "clip_id": row[8],
        "source_video_id": row[9],
        "title": row[10],
        "description": row[11],
        "hashtags": row[12],
        "srt_lang": row[13],
        "srt_background_box": bool(row[14]),
        "review_state": row[15],
        "review_checks": json.loads(row[16]),
        "dry_run": bool(row[17]),
        "publish_status": row[18],
        "publish_button_label": "Needs setup",
    }


def list_channel_queue(conn: sqlite3.Connection, channel_id: str) -> list[dict]:
    ch = conn.execute("SELECT 1 FROM channels WHERE id=?", (channel_id,)).fetchone()
    if not ch:
        raise KeyError(f"Unknown channel: {channel_id}")
    rows = conn.execute(
        "SELECT id FROM schedule WHERE channel_id=? ORDER BY slot_date ASC, scheduled_utc ASC",
        (channel_id,),
    ).fetchall()
    return [get_queue_item(conn, channel_id, r[0]) for r in rows]


def update_review_checks(conn: sqlite3.Connection, channel_id: str, item_id: str, checks: dict) -> dict:
    item = get_queue_item(conn, channel_id, item_id)
    merged = dict(item["review_checks"])
    for k in REVIEW_CHECK_KEYS:
        if k in checks:
            merged[k] = bool(checks[k])
    next_state = "needs_review" if item["review_state"] == "draft" else item["review_state"]
    conn.execute(
        "UPDATE schedule SET review_checks=?, review_state=? WHERE channel_id=? AND id=?",
        (json.dumps(merged), next_state, channel_id, item_id),
    )
    _log_audit(conn, "schedule", item_id, "review_updated", {"review_state": next_state, "review_checks": merged})
    conn.commit()
    return get_queue_item(conn, channel_id, item_id)


def approve_queue_item(conn: sqlite3.Connection, channel_id: str, item_id: str) -> dict:
    item = get_queue_item(conn, channel_id, item_id)
    checks = item["review_checks"]
    missing = [k for k in REVIEW_CHECK_KEYS if not checks.get(k)]
    if missing:
        raise ScheduleRuleError(f"Cannot approve: incomplete review checks: {missing}")
    conn.execute(
        "UPDATE schedule SET review_state='approved' WHERE channel_id=? AND id=?",
        (channel_id, item_id),
    )
    _log_audit(conn, "schedule", item_id, "approved", {"checks_verified": len(REVIEW_CHECK_KEYS)})
    conn.commit()
    return get_queue_item(conn, channel_id, item_id)


def queue_dry_run(conn: sqlite3.Connection, channel_id: str, item_id: str, manifest_dir: Path) -> dict:
    """Transitions approved -> queued and writes a preview manifest ONLY (no upload)."""
    item = get_queue_item(conn, channel_id, item_id)
    if item["review_state"] != "approved":
        raise ScheduleRuleError(
            f"Cannot transition to 'queued': item is '{item['review_state']}' (must be 'approved' with all 7 checks)"
        )
    manifest_dir = Path(manifest_dir)
    manifest_dir.mkdir(parents=True, exist_ok=True)
    manifest_path = manifest_dir / f"dry_run_{channel_id}_{item_id}.json"

    conn.execute(
        "UPDATE schedule SET review_state='queued', dry_run=1, publish_status='blocked_needs_setup' WHERE channel_id=? AND id=?",
        (channel_id, item_id),
    )
    updated = get_queue_item(conn, channel_id, item_id)
    manifest_payload = {
        "mode": "DRY_RUN_PREVIEW_ONLY",
        "uploaded": False,
        "publish_button_label": "Needs setup",
        "reason": "OAuth 2.0 client credentials and Drive/YouTube upload integration not configured.",
        "item": updated,
    }
    manifest_path.write_text(json.dumps(manifest_payload, indent=2), encoding="utf-8")
    _log_audit(conn, "schedule", item_id, "queued_dry_run", {"manifest_path": str(manifest_path), "uploaded": False})
    conn.commit()
    return {"item": updated, "manifest_path": str(manifest_path), "uploaded": False}
