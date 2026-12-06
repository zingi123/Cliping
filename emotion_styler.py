"""Situation-Based Emotion Caption Styler + Custom 10-SFX Auto-Moment-Cut Engine.

Maps every streamer situation to one of the 10 custom viral sound effects + caption symbols:
  1. gun_reload_shot      -> FPS/GTA shooting, headshot, gun reload, action rage (!!!!!, Rage Red)
  2. among_us_death_stab  -> Sudden death, betrayal, wasted, profanity rage (*####*!!!!!, Rage Red)
  3. among_us_emergency   -> Emergency panic, police chase, alarm, run! (!!!!!, Alarm Red/Yellow)
  4. fahh_meme            -> Confusion, shock, WTF, "what?!" (?!?!, Neon Yellow)
  5. apple_pay_ding       -> Money, cash, paid, robux, loot, donations ($$$ ... $$$$, Cash Green)
  6. gta_mission_complete -> Clutch win, mission passed, escaped, GG (!!!!!, Gold)
  7. among_us_ejected     -> Eliminated, voted out, kicked, banned (?!?!, Purple/Red)
  8. suspicious_suspense  -> Sneaking, hiding, sus, quiet, waiting (*text* zzzz, Muted Gray)
  9. love_moment          -> Romantic, cute, kiss, girlfriend/boyfriend ("text", Pink/Purple)
 10. among_us_join        -> Teammate joined, spawned, arrived, hello ("text", Neon Cyan)

Auto-Moment-Cut Rule:
  - Uses FFmpeg `silenceremove` to strip dead silence before/after the SFX sound.
  - Dynamically caps each SFX slice duration to `min(max_dur_sec, next_moment_sec - current_sec + 0.08, clip_end - current_sec)`
    with a smooth fade-out so no long sound effect ever bleeds over the next spoken line or next scene moment!
"""
from __future__ import annotations

import json
import re
import shutil
import subprocess
from pathlib import Path

PACK_ROOT = Path(__file__).resolve().parent / "clipping_master_pack"
SFX_DIR = PACK_ROOT / "assets" / "sfx"

_PROFANITY = {
    "fuck", "fucking", "fucked", "shit", "bitch", "asshole", "bastard",
    "motherfucker", "bullshit", "damn", "dick", "pussy", "cunt",
}

_SITUATION_KEYWORDS: list[tuple[str, set[str]]] = [
    ("money_loot", {"money", "cash", "pay", "paid", "apple", "dollar", "dollars", "rich", "robux", "vbucks", "buy", "bought", "million", "thousand", "loot", "bet", "bank"}),
    ("gun_reload_shot", {"shoot", "shot", "gun", "headshot", "sniped", "bang", "ammo", "reload", "sniper", "rifle", "bullet", "fire"}),
    ("death_betrayal", {"died", "dead", "death", "stab", "stabbed", "betrayed", "backstab", "rip", "wasted", "nooo", "killed"}),
    ("emergency_panic", {"emergency", "alarm", "alert", "panic", "help", "run", "warning", "police", "cops", "wanted", "chase"}),
    ("clutch_win", {"win", "won", "clutch", "complete", "mission", "passed", "respect", "gg", "victory", "escaped", "survived"}),
    ("ejected_fail", {"ejected", "kicked", "banned", "voted", "eliminated", "impostor", "bye"}),
    ("love_moment", {"love", "cute", "kiss", "heart", "girlfriend", "boyfriend", "date", "romance", "sweet", "marry", "baby"}),
    ("suspense_sneak", {"sus", "suspicious", "sneak", "sneaking", "hiding", "behind", "careful", "quiet", "shh", "secret", "afk", "boring", "sleep"}),
    ("join_pop", {"join", "joined", "hello", "arrived", "spawn", "spawned", "entered", "welcome"}),
    ("confusion_shock", {"what", "why", "how", "where", "who", "wait", "huh", "wtf", "omg", "bro", "bruh", "fahh"}),
]


def load_sfx_manifest() -> dict:
    p = SFX_DIR / "sfx_manifest.json"
    if p.exists():
        return json.loads(p.read_text(encoding="utf-8"))
    return {"effects": {}, "auto_moment_cut_rule": {}}


def get_available_sfx_files() -> dict[str, Path]:
    """Returns all available custom SFX files (MP3/WAV) in assets/sfx/."""
    SFX_DIR.mkdir(parents=True, exist_ok=True)
    manifest = load_sfx_manifest()
    out: dict[str, Path] = {}
    for key, info in manifest.get("effects", {}).items():
        fn = info.get("file", "")
        p = SFX_DIR / fn
        if p.is_file():
            out[key] = p
    for p in sorted(SFX_DIR.iterdir()):
        if p.is_file() and p.suffix.lower() in (".mp3", ".wav", ".ogg", ".m4a") and not p.name.startswith("."):
            out.setdefault(p.stem, p)
    return out


def compute_auto_moment_cut_duration(
    at_sec: float,
    default_max_dur: float,
    clip_duration_sec: float,
    next_moment_sec: float | None = None,
    bleed_allowance_sec: float = 0.08,
) -> float:
    """Calculates exact cut length so an SFX never overstays or bleeds into the next moment."""
    remaining_clip = max(0.25, float(clip_duration_sec) - float(at_sec) - 0.05)
    cut_dur = min(float(default_max_dur), remaining_clip)
    if next_moment_sec is not None and float(next_moment_sec) > float(at_sec) + 0.25:
        until_next = (float(next_moment_sec) - float(at_sec)) + float(bleed_allowance_sec)
        cut_dur = min(cut_dur, max(0.28, until_next))
    return round(max(0.25, cut_dur), 3)


def classify_and_format_segment(
    text: str,
    *,
    peak_db_jump: float = 0.0,
    rms_level: float = 0.1,
    has_profanity_flag: bool = False,
) -> dict:
    """Classifies a caption phrase into one of the 10 custom SFX situations + symbol formatting."""
    raw = str(text or "").strip()
    if not raw:
        return {"situation": "default_plain", "formatted_text": "", "sfx": None, "max_dur_sec": 1.2, "zoom_punch": False}

    lower = raw.lower()
    tokens = re.findall(r"[a-zA-Z0-9']+", lower)
    token_set = set(tokens)
    has_profanity = has_profanity_flag or bool(token_set & _PROFANITY)

    masked = raw
    if has_profanity:
        for idx_t, bad in enumerate(sorted(_PROFANITY, key=len, reverse=True)):
            repl = "*####*" if idx_t % 2 == 0 else "*====*"
            masked = re.sub(rf"\b{re.escape(bad)}\b", repl, masked, flags=re.IGNORECASE)

    if has_profanity:
        out_txt = masked.upper()
        if not out_txt.endswith("!"):
            out_txt = f"{out_txt}!!!!!"
        return {
            "situation": "death_betrayal",
            "formatted_text": out_txt,
            "sfx": "among_us_death_stab",
            "max_dur_sec": 1.25,
            "zoom_punch": True,
            "color_hex": "#FF2A4B",
            "ass_color": "&H004B2AFF",
        }

    # Check keyword-driven situations in priority order
    for sit_name, kw_set in _SITUATION_KEYWORDS:
        if token_set & kw_set or ("$" in raw and sit_name == "money_loot") or ("?" in raw and sit_name == "confusion_shock"):
            if sit_name == "money_loot":
                return {
                    "situation": "money_loot",
                    "formatted_text": f"$$$ {masked.upper()} $$$$",
                    "sfx": "apple_pay_ding",
                    "max_dur_sec": 1.10,
                    "zoom_punch": False,
                    "color_hex": "#00E676",
                    "ass_color": "&H0076E600",
                }
            if sit_name == "gun_reload_shot":
                return {
                    "situation": "gun_reload_shot",
                    "formatted_text": f"{masked.upper()}!!!!!",
                    "sfx": "gun_reload_shot",
                    "max_dur_sec": 1.35,
                    "zoom_punch": True,
                    "color_hex": "#FF2A4B",
                    "ass_color": "&H004B2AFF",
                }
            if sit_name == "death_betrayal":
                return {
                    "situation": "death_betrayal",
                    "formatted_text": f"{masked.upper()}!!!!!",
                    "sfx": "among_us_death_stab",
                    "max_dur_sec": 1.25,
                    "zoom_punch": True,
                    "color_hex": "#FF2A4B",
                    "ass_color": "&H004B2AFF",
                }
            if sit_name == "emergency_panic":
                return {
                    "situation": "emergency_panic",
                    "formatted_text": f"{masked.upper()}!!!!!",
                    "sfx": "among_us_emergency",
                    "max_dur_sec": 1.40,
                    "zoom_punch": True,
                    "color_hex": "#FF3B5C",
                    "ass_color": "&H005C3BFF",
                }
            if sit_name == "clutch_win":
                return {
                    "situation": "clutch_win",
                    "formatted_text": f"{masked.upper()}!!!!!",
                    "sfx": "gta_mission_complete",
                    "max_dur_sec": 2.20,
                    "zoom_punch": True,
                    "color_hex": "#FFD700",
                    "ass_color": "&H0000D7FF",
                }
            if sit_name == "ejected_fail":
                return {
                    "situation": "ejected_fail",
                    "formatted_text": f"{masked.rstrip('?!. ').upper()}?!?!",
                    "sfx": "among_us_ejected",
                    "max_dur_sec": 1.60,
                    "zoom_punch": False,
                    "color_hex": "#C084FC",
                    "ass_color": "&H00FC84C0",
                }
            if sit_name == "love_moment":
                return {
                    "situation": "love_moment",
                    "formatted_text": f'"{masked.strip(chr(34)).upper()}"',
                    "sfx": "love_moment",
                    "max_dur_sec": 2.20,
                    "zoom_punch": False,
                    "color_hex": "#EC4899",
                    "ass_color": "&H009948EC",
                }
            if sit_name == "suspense_sneak":
                return {
                    "situation": "suspense_sneak",
                    "formatted_text": f"*{masked.strip('* ').lower()}* zzzz",
                    "sfx": "suspicious_suspense",
                    "max_dur_sec": 1.80,
                    "zoom_punch": False,
                    "color_hex": "#A0AEC0",
                    "ass_color": "&H00C0AEA0",
                }
            if sit_name == "join_pop":
                return {
                    "situation": "join_pop",
                    "formatted_text": f'"{masked.strip(chr(34)).upper()}"',
                    "sfx": "among_us_join",
                    "max_dur_sec": 0.90,
                    "zoom_punch": False,
                    "color_hex": "#22D3EE",
                    "ass_color": "&H00EED322",
                }
            if sit_name == "confusion_shock" and ("?" in raw or peak_db_jump >= 3.0):
                return {
                    "situation": "confusion_shock",
                    "formatted_text": f"{masked.rstrip('?!. ').upper()}?!?!",
                    "sfx": "fahh_meme",
                    "max_dur_sec": 1.15,
                    "zoom_punch": False,
                    "color_hex": "#FFE600",
                    "ass_color": "&H0000E6FF",
                }

    # High volume scream/shout without specific keyword -> fahh_meme / gun_reload_shot punch
    if peak_db_jump >= 6.0:
        return {
            "situation": "confusion_shock",
            "formatted_text": f"{masked.rstrip('?!. ').upper()}!!!!!",
            "sfx": "fahh_meme",
            "max_dur_sec": 1.15,
            "zoom_punch": True,
            "color_hex": "#FF2A4B",
            "ass_color": "&H004B2AFF",
        }

    if rms_level < 0.022:
        return {
            "situation": "suspense_sneak",
            "formatted_text": f"*{masked.strip('* ').lower()}* zzzz",
            "sfx": None,
            "max_dur_sec": 1.20,
            "zoom_punch": False,
            "color_hex": "#A0AEC0",
            "ass_color": "&H00C0AEA0",
        }

    return {
        "situation": "default_plain",
        "formatted_text": masked,
        "sfx": None,
        "max_dur_sec": 1.0,
        "zoom_punch": False,
        "color_hex": "#FFFFFF",
        "ass_color": "&H00FFFFFF",
    }


def extract_yt_sfx(youtube_url: str, start_sec: float, duration_sec: float, sfx_name: str) -> Path:
    """Slices a short 0.5s-3.0s audio sound effect directly from a YouTube URL into assets/sfx/<sfx_name>.wav."""
    from ytdl import YDL

    if not shutil.which("ffmpeg"):
        raise RuntimeError("FFmpeg is required to slice YouTube SFX audio.")

    safe_name = re.sub(r"[^a-zA-Z0-9_-]+", "_", sfx_name.strip().lower()).strip("_") or "custom_sfx"
    SFX_DIR.mkdir(parents=True, exist_ok=True)
    out_wav = SFX_DIR / f"{safe_name}.wav"
    tmp_dl = SFX_DIR / f".tmp_{safe_name}.%(ext)s"

    opts = {
        "format": "bestaudio/best",
        "outtmpl": str(tmp_dl),
        "noplaylist": True,
        "quiet": True,
        "no_warnings": True,
    }
    with YDL(opts) as ydl:
        ydl.download([youtube_url])

    dl_files = list(SFX_DIR.glob(f".tmp_{safe_name}.*"))
    if not dl_files:
        raise RuntimeError(f"Failed to download audio from {youtube_url}")

    src_audio = dl_files[0]
    try:
        dur = max(0.2, min(4.0, float(duration_sec)))
        cmd = [
            "ffmpeg", "-y", "-v", "error",
            "-ss", f"{max(0.0, float(start_sec)):.3f}",
            "-t", f"{dur:.3f}",
            "-i", str(src_audio),
            "-vn", "-ac", "1", "-ar", "44100",
            "-af", "silenceremove=start_periods=1:start_silence=0.02:start_threshold=-38dB,afade=t=in:st=0:d=0.01,afade=t=out:st=" + f"{max(0.05, dur - 0.08):.3f}:d=0.08,loudnorm=I=-14:TP=-1.5",
            str(out_wav),
        ]
        subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=60)
    finally:
        for f in dl_files:
            f.unlink(missing_ok=True)

    return out_wav
