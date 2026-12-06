"""ZONGI Aurora Pro Queue, Pause/Resume Gate, Scoped Cache Cleanup & WAL SQLite Manager."""
from __future__ import annotations

import contextlib
import json
import os
import shutil
import sqlite3
import threading
import time
import uuid
from pathlib import Path

VALID_PRO_LAYOUTS = ("splite50", "Game big", "Cam bottom")
VALID_UPLOAD_MODES = ("auto_usa_peak", "manual_review")

_LOCK = threading.RLock()
_GLOBAL_PAUSE_EVENT = threading.Event()
_GLOBAL_PAUSE_EVENT.set()  # set = running, cleared = paused
_GLOBAL_PAUSE_MODE = "immediate"  # "immediate" | "after_clip"

_CHANNEL_EVENTS: dict[str, threading.Event] = {}
_CHANNEL_PAUSE_MODE: dict[str, str] = {}
_WORKER_SEMAPHORE = threading.Semaphore(2)
_MAX_WORKERS = 2


def get_pro_db_path(data_dir: Path) -> Path:
    env_p = os.getenv("AUTOCLIP_DB_PATH", "").strip()
    if env_p:
        p = Path(env_p)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p
    p = Path(data_dir) / "autoclipping.db"
    p.parent.mkdir(parents=True, exist_ok=True)
    return p


@contextlib.contextmanager
def open_pro_db(data_dir: Path):
    db_path = get_pro_db_path(data_dir)
    conn = sqlite3.connect(db_path, timeout=30.0)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA busy_timeout=30000")
    conn.execute("PRAGMA journal_mode=WAL")
    conn.execute("PRAGMA synchronous=NORMAL")
    try:
        yield conn
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.close()


def init_pro_tables(conn: sqlite3.Connection) -> None:
    conn.executescript(
        """
        CREATE TABLE IF NOT EXISTS pro_settings (
            key TEXT PRIMARY KEY,
            value TEXT NOT NULL
        );

        CREATE TABLE IF NOT EXISTS pro_channels (
            id TEXT PRIMARY KEY,
            name TEXT NOT NULL,
            url TEXT NOT NULL,
            layout_mode TEXT NOT NULL DEFAULT 'splite50',
            upload_mode TEXT NOT NULL DEFAULT 'auto_usa_peak',
            stage TEXT NOT NULL DEFAULT 'idle',
            detail TEXT NOT NULL DEFAULT 'Stored and ready',
            progress_percent INTEGER NOT NULL DEFAULT 0,
            active INTEGER NOT NULL DEFAULT 0,
            paused INTEGER NOT NULL DEFAULT 0,
            pause_mode TEXT NOT NULL DEFAULT 'immediate',
            started_at REAL NOT NULL DEFAULT 0,
            updated_at REAL NOT NULL DEFAULT 0,
            checkpoint_json TEXT NOT NULL DEFAULT '{}',
            created_at REAL NOT NULL
        );

        CREATE TABLE IF NOT EXISTS pro_locks (
            channel_id TEXT PRIMARY KEY,
            lock_token TEXT NOT NULL,
            acquired_at REAL NOT NULL
        );
        """
    )
    conn.execute("INSERT OR IGNORE INTO pro_settings(key, value) VALUES('max_concurrent_workers', '2')")
    conn.execute("INSERT OR IGNORE INTO pro_settings(key, value) VALUES('usa_peak_window_lock', '1')")
    conn.execute("INSERT OR IGNORE INTO pro_settings(key, value) VALUES('global_paused', '0')")
    conn.execute("INSERT OR IGNORE INTO pro_settings(key, value) VALUES('global_pause_mode', 'immediate')")


def _get_channel_event(cid: str) -> threading.Event:
    with _LOCK:
        ev = _CHANNEL_EVENTS.get(cid)
        if ev is None:
            ev = threading.Event()
            ev.set()
            _CHANNEL_EVENTS[cid] = ev
        return ev


def check_worker_gate(cid: str, boundary: str = "step") -> None:
    """Blocks worker threads cleanly at step boundaries ('step') or clip boundaries ('clip')."""
    with _LOCK:
        g_mode = _GLOBAL_PAUSE_MODE
        c_mode = _CHANNEL_PAUSE_MODE.get(cid, "immediate")

    if not _GLOBAL_PAUSE_EVENT.is_set():
        if g_mode == "immediate" or boundary == "clip":
            _GLOBAL_PAUSE_EVENT.wait()

    ev = _get_channel_event(cid)
    if not ev.is_set():
        if c_mode == "immediate" or boundary == "clip":
            ev.wait()


def get_pro_state(conn: sqlite3.Connection) -> dict:
    init_pro_tables(conn)
    settings = {r["key"]: r["value"] for r in conn.execute("SELECT key, value FROM pro_settings").fetchall()}
    rows_raw = conn.execute("SELECT * FROM pro_channels ORDER BY created_at ASC").fetchall()
    now_t = time.time()
    rows = []
    for idx, r in enumerate(rows_raw, start=1):
        d = dict(r)
        started = float(d.get("started_at") or 0.0)
        is_act = bool(d.get("active"))
        is_paused = bool(d.get("paused"))
        end_ref = now_t if (is_act and not is_paused) else float(d.get("updated_at") or started)
        elapsed = round(max(0.0, end_ref - started), 1) if started > 0 else 0.0
        rows.append({
            "no": idx,
            "id": d["id"],
            "name": d["name"],
            "url": d["url"],
            "layout_mode": d["layout_mode"] if d["layout_mode"] in VALID_PRO_LAYOUTS else "splite50",
            "upload_mode": d["upload_mode"] if d["upload_mode"] in VALID_UPLOAD_MODES else "auto_usa_peak",
            "stage": d["stage"],
            "detail": d["detail"],
            "progress_percent": int(d["progress_percent"] or 0),
            "elapsed_seconds": elapsed,
            "active": is_act,
            "paused": is_paused,
            "pause_mode": d.get("pause_mode") or "immediate",
        })
    return {
        "ok": True,
        "global_paused": settings.get("global_paused") == "1",
        "global_pause_mode": settings.get("global_pause_mode", "immediate"),
        "max_concurrent_workers": int(settings.get("max_concurrent_workers", "2")),
        "usa_peak_window_lock": settings.get("usa_peak_window_lock", "1") == "1",
        "rows": rows,
    }


def store_pro_channel(
    conn: sqlite3.Connection,
    name: str,
    url: str,
    layout_mode: str = "splite50",
    upload_mode: str = "auto_usa_peak",
) -> dict:
    init_pro_tables(conn)
    clean_name = (name or "").strip()
    clean_url = (url or "").strip()
    if not clean_name or not clean_url:
        raise ValueError("Channel name and URL/ID are required.")
    if layout_mode not in VALID_PRO_LAYOUTS:
        raise ValueError(f"Layout must be one of: {', '.join(VALID_PRO_LAYOUTS)}")
    if upload_mode not in VALID_UPLOAD_MODES:
        raise ValueError("Upload mode must be 'auto_usa_peak' or 'manual_review'.")

    cid = "ch_" + uuid.uuid4().hex[:10]
    now_t = time.time()
    conn.execute(
        """
        INSERT INTO pro_channels(
            id, name, url, layout_mode, upload_mode, stage, detail,
            progress_percent, active, paused, pause_mode, started_at, updated_at, checkpoint_json, created_at
        ) VALUES(?,?,?,?,?,'idle','Stored in SQLite WAL queue',0,0,0,'immediate',0,?,?,?)
        """,
        (cid, clean_name, clean_url, layout_mode, upload_mode, now_t, "{}", now_t),
    )
    _get_channel_event(cid).set()
    return get_pro_state(conn)


def update_pro_channel_prefs(
    conn: sqlite3.Connection,
    cid: str,
    layout_mode: str | None = None,
    upload_mode: str | None = None,
) -> dict:
    init_pro_tables(conn)
    if layout_mode is not None:
        if layout_mode not in VALID_PRO_LAYOUTS:
            raise ValueError(f"Invalid layout: {layout_mode}")
        conn.execute("UPDATE pro_channels SET layout_mode=?, updated_at=? WHERE id=?", (layout_mode, time.time(), cid))
    if upload_mode is not None:
        if upload_mode not in VALID_UPLOAD_MODES:
            raise ValueError(f"Invalid upload mode: {upload_mode}")
        conn.execute("UPDATE pro_channels SET upload_mode=?, updated_at=? WHERE id=?", (upload_mode, time.time(), cid))
    return get_pro_state(conn)


def set_global_pause(conn: sqlite3.Connection, paused: bool, mode: str = "immediate") -> dict:
    global _GLOBAL_PAUSE_MODE
    init_pro_tables(conn)
    mode = "after_clip" if mode == "after_clip" else "immediate"
    with _LOCK:
        _GLOBAL_PAUSE_MODE = mode
        if paused:
            _GLOBAL_PAUSE_EVENT.clear()
        else:
            _GLOBAL_PAUSE_EVENT.set()

    now_t = time.time()
    conn.execute("INSERT OR REPLACE INTO pro_settings(key, value) VALUES('global_paused', ?)", ("1" if paused else "0",))
    conn.execute("INSERT OR REPLACE INTO pro_settings(key, value) VALUES('global_pause_mode', ?)", (mode,))
    if paused:
        label = "Paused immediately via Event gate" if mode == "immediate" else "Will pause after current clip finishes"
        conn.execute(
            "UPDATE pro_channels SET paused=1, pause_mode=?, detail=?, updated_at=? WHERE active=1",
            (mode, label, now_t),
        )
    else:
        conn.execute(
            "UPDATE pro_channels SET paused=0, detail='Resumed worker execution', updated_at=? WHERE paused=1",
            (now_t,),
        )
    return get_pro_state(conn)


def set_channel_pause(conn: sqlite3.Connection, cid: str, paused: bool, mode: str = "immediate") -> dict:
    init_pro_tables(conn)
    mode = "after_clip" if mode == "after_clip" else "immediate"
    ev = _get_channel_event(cid)
    with _LOCK:
        _CHANNEL_PAUSE_MODE[cid] = mode
        if paused:
            ev.clear()
        else:
            ev.set()

    now_t = time.time()
    if paused:
        msg = "Paused immediately via Event gate" if mode == "immediate" else "Will pause after current clip finishes"
        conn.execute(
            "UPDATE pro_channels SET paused=1, pause_mode=?, detail=?, updated_at=? WHERE id=?",
            (mode, msg, now_t, cid),
        )
    else:
        conn.execute(
            "UPDATE pro_channels SET paused=0, detail='Resumed', updated_at=? WHERE id=?",
            (now_t, cid),
        )
    return get_pro_state(conn)


def run_pro_channel_job(data_dir: Path, cid: str) -> dict:
    """Starts or retries a simulated/tracked pipeline run governed by semaphore and threading.Event gates."""
    with open_pro_db(data_dir) as conn:
        init_pro_tables(conn)
        row = conn.execute("SELECT * FROM pro_channels WHERE id=?", (cid,)).fetchone()
        if not row:
            raise ValueError(f"Channel {cid} not found.")
        now_t = time.time()
        _get_channel_event(cid).set()
        conn.execute(
            """
            UPDATE pro_channels
            SET active=1, paused=0, stage='discovering', detail='Queued in Pro worker pool...',
                progress_percent=5, started_at=?, updated_at=?
            WHERE id=?
            """,
            (now_t, now_t, cid),
        )
        state = get_pro_state(conn)

    def _worker():
        with _WORKER_SEMAPHORE:
            stages = [
                (15, "discovering", "Scanning Idol live stream & recent uploads", "step"),
                (42, "clipping", "Slicing viral peaks & applying layout", "clip"),
                (74, "rendering", "Rendering 1080x1920 vertical Shorts + captions", "clip"),
                (92, "queuing_usa", "Scheduling for USA Peak Window", "step"),
                (100, "completed", "Completed & saved to Drive Day 1-7", "clip"),
            ]
            for pct, stg, detail, boundary in stages:
                check_worker_gate(cid, boundary=boundary)
                time.sleep(0.35)
                check_worker_gate(cid, boundary="step")
                with open_pro_db(data_dir) as c:
                    cur = c.execute("SELECT active FROM pro_channels WHERE id=?", (cid,)).fetchone()
                    if not cur or not cur["active"]:
                        return
                    is_done = pct >= 100
                    c.execute(
                        """
                        UPDATE pro_channels
                        SET progress_percent=?, stage=?, detail=?, active=?,
                            checkpoint_json=?, updated_at=?
                        WHERE id=?
                        """,
                        (
                            pct,
                            stg,
                            detail,
                            0 if is_done else 1,
                            json.dumps({"stage": stg, "progress_percent": pct, "ts": time.time()}),
                            time.time(),
                            cid,
                        ),
                    )

    threading.Thread(target=_worker, name=f"pro-worker-{cid[:8]}", daemon=True).start()
    return state


def update_pro_settings(conn: sqlite3.Connection, max_workers: int | None = None, usa_peak_lock: bool | None = None) -> dict:
    global _WORKER_SEMAPHORE, _MAX_WORKERS
    init_pro_tables(conn)
    if max_workers is not None:
        w = max(1, min(3, int(max_workers)))
        with _LOCK:
            _MAX_WORKERS = w
            _WORKER_SEMAPHORE = threading.Semaphore(w)
        conn.execute("INSERT OR REPLACE INTO pro_settings(key, value) VALUES('max_concurrent_workers', ?)", (str(w),))
    if usa_peak_lock is not None:
        conn.execute(
            "INSERT OR REPLACE INTO pro_settings(key, value) VALUES('usa_peak_window_lock', ?)",
            ("1" if usa_peak_lock else "0",),
        )
    return get_pro_state(conn)


def scoped_cache_cleanup(conn: sqlite3.Connection, data_dir: Path, channel_ids: list[str] | None = None, depth: str = "safe") -> dict:
    """depth='safe': temp & partial renders only; depth='full': all channel cache, scratch dirs & SQLite locks."""
    init_pro_tables(conn)
    depth = "full" if depth == "full" else "safe"
    removed = 0
    safe_patterns = ("*.tmp.mp4", ".*.tmp.*", "*.part", "*.ytdl", "*_sfx.wav")

    targets = [data_dir / "cache" / cid for cid in channel_ids] if channel_ids else [data_dir]
    for base in targets:
        if not base.exists():
            continue
        for pat in safe_patterns:
            for f in base.rglob(pat):
                if f.is_file():
                    f.unlink(missing_ok=True)
                    removed += 1
        if depth == "full":
            for sub_name in ("_mix_work", "raw_downloads", "tmp_cache", "cache"):
                for d in list(base.rglob(sub_name)):
                    if d.is_dir():
                        shutil.rmtree(d, ignore_errors=True)
                        removed += 1

    if depth == "full":
        if channel_ids:
            for cid in channel_ids:
                conn.execute("DELETE FROM pro_locks WHERE channel_id=?", (cid,))
                conn.execute(
                    "UPDATE pro_channels SET active=0, paused=0, progress_percent=0, stage='idle', detail='Full cache & locks cleared', checkpoint_json='{}', updated_at=? WHERE id=?",
                    (time.time(), cid),
                )
        else:
            conn.execute("DELETE FROM pro_locks")
            conn.execute(
                "UPDATE pro_channels SET active=0, paused=0, progress_percent=0, stage='idle', detail='All cache & locks cleared', checkpoint_json='{}', updated_at=?",
                (time.time(),),
            )
    return {"ok": True, "depth": depth, "removed_items": removed, "state": get_pro_state(conn)}


def recover_interrupted_checkpoints(conn: sqlite3.Connection) -> dict:
    """Detects jobs left active=1 after battery/power loss and marks them ready to resume from last checkpoint."""
    init_pro_tables(conn)
    now_t = time.time()
    interrupted = conn.execute("SELECT id, name, progress_percent, checkpoint_json FROM pro_channels WHERE active=1").fetchall()
    recovered = []
    for r in interrupted:
        pct = int(r["progress_percent"] or 0)
        conn.execute(
            """
            UPDATE pro_channels
            SET active=0, paused=1, stage='interrupted_checkpoint',
                detail=?, updated_at=?
            WHERE id=?
            """,
            (f"Recovered checkpoint at {pct}% after power/battery loss — click Resume", now_t, r["id"]),
        )
        recovered.append({"id": r["id"], "name": r["name"], "progress_percent": pct})
    conn.execute("DELETE FROM pro_locks")
    return {"ok": True, "recovered_count": len(recovered), "recovered": recovered, "state": get_pro_state(conn)}
