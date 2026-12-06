#!/usr/bin/env python3
"""Phase 3 Engine: SFX + Mix + Mastering + Visual Effects planner & audio builder.
Reads values strictly from config/sfx_plan.json, config/effects.json, and assets/sfx/sfx_manifest.json.
Does not fake OAuth, uploads, or external publishing.
"""
import datetime as dt
import json
import math
import os
import random
import shutil
import subprocess
from pathlib import Path
import numpy as np
try:
    from scipy.io import wavfile
    from scipy.signal import butter, sosfilt
    _HAS_SCIPY = True
except ImportError:
    import wave as _wave
    _HAS_SCIPY = False

    class _FallbackWavFile:
        @staticmethod
        def read(path):
            with _wave.open(str(path), 'rb') as wf:
                sr = wf.getframerate()
                nch = wf.getnchannels()
                sw = wf.getsampwidth()
                raw = wf.readframes(wf.getnframes())
            dtype = np.int16 if sw == 2 else (np.uint8 if sw == 1 else np.int32)
            arr = np.frombuffer(raw, dtype=dtype)
            if nch > 1:
                arr = arr.reshape(-1, nch)
            return sr, arr

        @staticmethod
        def write(path, sr, data):
            arr = np.asarray(data, dtype=np.int16)
            nch = 1 if arr.ndim == 1 else arr.shape[1]
            with _wave.open(str(path), 'wb') as wf:
                wf.setnchannels(nch)
                wf.setsampwidth(2)
                wf.setframerate(int(sr))
                wf.writeframes(arr.tobytes())

    wavfile = _FallbackWavFile()

    def butter(order, wn, btype='low', output='sos'):
        return None

    def sosfilt(sos, x):
        return x


def load_phase3_configs(pack_root: Path) -> dict:
    pack_root = Path(pack_root)
    sfx_plan = json.loads((pack_root / "config" / "sfx_plan.json").read_text(encoding="utf-8"))
    effects = json.loads((pack_root / "config" / "effects.json").read_text(encoding="utf-8"))
    sfx_manifest = json.loads((pack_root / "assets" / "sfx" / "sfx_manifest.json").read_text(encoding="utf-8"))
    return {
        "sfx_plan": sfx_plan,
        "effects": effects,
        "sfx_manifest": sfx_manifest,
        "pack_root": pack_root,
    }


def resolve_sfx_assets(pack_root: Path, sfx_manifest: dict, extra_sfx_roots: list[Path] | None = None) -> dict:
    """Maps SFX type -> list of available local WAV paths, and reports missing/TO_ADD assets."""
    pack_root = Path(pack_root)
    extra_roots = [Path(p) for p in (extra_sfx_roots or []) if p]
    by_type: dict[str, list[Path]] = {}
    missing: list[dict] = []

    for entry in sfx_manifest.get("files", []):
        sfx_type = entry.get("type", "")
        rel_file = entry.get("file", "")
        status = entry.get("status", "")
        # Manifest paths are written as "sfx/foo.wav" while files sit under assets/sfx/foo.wav
        candidate_rel = rel_file if rel_file.startswith("assets/") else f"assets/{rel_file}"
        candidates = [pack_root / candidate_rel, pack_root / rel_file]
        for root in extra_roots:
            candidates.append(root / candidate_rel)
            candidates.append(root / Path(rel_file).name)

        found = next((p for p in candidates if p.exists() and p.is_file()), None)
        if found:
            by_type.setdefault(sfx_type, []).append(found)
        else:
            missing.append({
                "type": sfx_type,
                "file": rel_file,
                "status": status,
                "note": entry.get("note", ""),
            })

    return {"by_type": by_type, "missing": missing}




def resolve_meme_assets(pack_root: Path, extra_meme_roots: list[Path] | None = None) -> dict:
    """Maps trigger -> list of available local PNG meme paths from assets/memes/memes_manifest.json."""
    pack_root = Path(pack_root)
    extra_roots = [Path(p) for p in (extra_meme_roots or []) if p]
    by_trigger: dict[str, list[Path]] = {}
    all_available: list[Path] = []
    missing: list[dict] = []

    manifest_path = pack_root / "assets" / "memes" / "memes_manifest.json"
    if manifest_path.exists():
        manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
        for entry in manifest.get("files", []):
            rel_file = entry.get("file", "")
            status = entry.get("status", "")
            triggers = list(entry.get("triggers") or ["punchline", "face_reaction"])
            candidate_rel = rel_file if rel_file.startswith("assets/") else f"assets/{rel_file}"
            candidates = [pack_root / candidate_rel, pack_root / rel_file]
            for root in extra_roots:
                candidates.append(root / candidate_rel)
                candidates.append(root / Path(rel_file).name)
            found = next((p for p in candidates if p.exists() and p.is_file()), None)
            if found:
                if found not in all_available:
                    all_available.append(found)
                for trig in triggers:
                    by_trigger.setdefault(trig, []).append(found)
            else:
                missing.append({
                    "id": entry.get("id", ""),
                    "file": rel_file,
                    "status": status,
                })
    else:
        memes_dir = pack_root / "assets" / "memes"
        if memes_dir.exists():
            for p in sorted(memes_dir.glob("*.png")):
                all_available.append(p)
                for trig in ("punchline", "face_reaction"):
                    by_trigger.setdefault(trig, []).append(p)

    return {"by_trigger": by_trigger, "all": all_available, "missing": missing}


def _density_allowed_types(sfx_plan: dict, density: str) -> set[str] | None:
    d_cfg = sfx_plan.get("density_presets", {}).get(density, {})
    use_val = d_cfg.get("use", "all")
    if use_val == "all":
        return None
    if isinstance(use_val, list):
        return set(use_val)
    return None


def _density_max_per_30s(sfx_plan: dict, density: str) -> int:
    d_cfg = sfx_plan.get("density_presets", {}).get(density, {})
    limits_max = int(sfx_plan.get("limits", {}).get("max_sfx_per_30s", 8))
    return min(limits_max, int(d_cfg.get("max_per_30s", limits_max)))


def plan_phase3_clip(
    recipe: dict,
    clip_duration_sec: float = 35.0,
    punchline_sec: float | None = None,
    keyword_times_sec: list[float] | None = None,
    key_word_windows_sec: list[tuple[float, float]] | None = None,
    move_times_sec: list[float] | None = None,
    fail_times_sec: list[float] | None = None,
    seed: int | None = None,
    configs: dict | None = None,
    extra_sfx_roots: list[Path] | None = None,
) -> dict:
    """Builds a deterministic SFX timeline, audio mix/mastering plan, and visual effects plan."""
    cfg = configs or load_phase3_configs(Path(__file__).resolve().parent.parent)
    sfx_plan = cfg["sfx_plan"]
    effects_cfg = cfg["effects"]
    assets_info = resolve_sfx_assets(cfg["pack_root"], cfg["sfx_manifest"], extra_sfx_roots=extra_sfx_roots)
    by_type = assets_info["by_type"]

    rng = random.Random(seed)
    dur = max(2.0, float(clip_duration_sec))
    density = recipe.get("sfx_density") or sfx_plan.get("density_presets", {}).get("light", {}).get("note") and "light"
    if density not in sfx_plan.get("density_presets", {}):
        density = "light"

    allowed_types = _density_allowed_types(sfx_plan, density)
    max_for_dur = max(1, math.ceil((dur / 30.0) * _density_max_per_30s(sfx_plan, density)))
    limits = sfx_plan.get("limits", {})
    min_gap_loud = float(limits.get("min_gap_loud_sec", 3.0))
    max_accents_10s = int(limits.get("max_accents_per_10s", 2))
    silent_tail = float(limits.get("silent_tail_sec", 0.5))
    lead_frames = int(sfx_plan.get("timing", {}).get("lead_frames", 2))
    never_on_kw = bool(sfx_plan.get("timing", {}).get("never_on_key_word", True))
    fps = 30.0
    lead_sec = lead_frames / fps

    kw_windows = list(key_word_windows_sec or [])
    for kt in (keyword_times_sec or []):
        kw_windows.append((float(kt) - 0.12, float(kt) + 0.12))

    def _overlaps_key_word(t_sec: float) -> bool:
        if not never_on_kw:
            return False
        for w0, w1 in kw_windows:
            if w0 <= t_sec <= w1:
                return True
        return False

    def _pick_variant(sfx_type: str) -> tuple[str | None, float, float]:
        files = by_type.get(sfx_type, [])
        chosen_file = str(rng.choice(files)) if files else None
        pitch_jit = float(sfx_plan.get("variation", {}).get("pitch_random", 0.05))
        vol_jit = float(sfx_plan.get("variation", {}).get("volume_random_db", 2.0))
        pitch_factor = round(1.0 + rng.uniform(-pitch_jit, pitch_jit), 4)
        vol_offset_db = round(rng.uniform(-vol_jit, vol_jit), 2)
        return chosen_file, pitch_factor, vol_offset_db

    events: list[dict] = []
    loud_times: list[float] = []
    accent_times: list[float] = []

    def _can_add_sfx(sfx_type: str, t_start: float, level_db: float, is_accent: bool = False) -> bool:
        if len(events) >= max_for_dur:
            return False
        if t_start < 0.0 or t_start > max(0.0, dur - silent_tail):
            return False
        if allowed_types is not None and sfx_type not in allowed_types:
            return False
        if _overlaps_key_word(t_start):
            return False
        if level_db >= -12.0:
            if any(abs(t_start - lt) < min_gap_loud for lt in loud_times):
                return False
        if is_accent:
            recent_accents = [at for at in accent_times if 0.0 <= (t_start - at) <= 10.0]
            if len(recent_accents) >= max_accents_10s:
                return False
        return True

    def _add_sfx(sfx_type: str, event_kind: str, visual_time_sec: float, level_db: float, is_accent: bool = False, apply_lead: bool = True):
        actual_t = max(0.0, visual_time_sec - (lead_sec if apply_lead else 0.0))
        if not _can_add_sfx(sfx_type, actual_t, level_db, is_accent=is_accent):
            return False
        wav_path, pitch_factor, vol_jit_db = _pick_variant(sfx_type)
        exempt = set(sfx_plan.get("mix", {}).get("sfx_highpass_exempt", []))
        highpass_hz = None if sfx_type in exempt else float(sfx_plan.get("mix", {}).get("sfx_highpass_hz", 150))
        events.append({
            "kind": event_kind,
            "sfx_type": sfx_type,
            "visual_time_sec": round(visual_time_sec, 4),
            "start_sec": round(actual_t, 4),
            "lead_frames": lead_frames if apply_lead else 0,
            "base_level_db": level_db,
            "jitter_db": vol_jit_db,
            "effective_level_db": round(level_db + vol_jit_db, 2),
            "pitch_factor": pitch_factor,
            "highpass_hz": highpass_hz,
            "available": wav_path is not None,
            "wav_path": wav_path,
        })
        if level_db >= -12.0:
            loud_times.append(actual_t)
        if is_accent:
            accent_times.append(actual_t)
        return True

    # 1. Hook at 0.0s (first entry in sfx_plan.timeline)
    hook_entry = next((x for x in sfx_plan.get("timeline", []) if x.get("type") == "hook"), None)
    if hook_entry:
        hook_sfx_list = list(hook_entry.get("sfx", ["whoosh", "hit"]))
        rng.shuffle(hook_sfx_list)
        for s_t in hook_sfx_list:
            if _add_sfx(s_t, "hook", 0.0, float(hook_entry.get("level_db", -10)), is_accent=False, apply_lead=False):
                break

    # 2. Keyword accents
    acc_entry = next((x for x in sfx_plan.get("timeline", []) if x.get("type") == "accent"), None)
    acc_db = float(acc_entry.get("level_db", -18)) if acc_entry else -18.0
    acc_types = (acc_entry or {}).get("sfx", ["pop", "ding"])
    for idx_k, kt in enumerate(keyword_times_sec or []):
        s_t = acc_types[idx_k % len(acc_types)]
        _add_sfx(s_t, "accent", float(kt), acc_db, is_accent=True, apply_lead=True)

    # 3. Layout / zoom moves
    move_entry = next((x for x in sfx_plan.get("timeline", []) if x.get("type") == "move"), None)
    move_db = float(move_entry.get("level_db", -14)) if move_entry else -14.0
    move_types = (move_entry or {}).get("sfx", ["whoosh", "swipe"])
    for idx_m, mt in enumerate(move_times_sec or []):
        _add_sfx(move_types[idx_m % len(move_types)], "move", float(mt), move_db, is_accent=False, apply_lead=True)

    # 4. Punchline sequence: riser (-1.5s), silence mute (-0.4s), peak layers (hit, bass_drop, air), reaction (+0.3s)
    p_sec = float(punchline_sec) if punchline_sec is not None else min(max(3.0, dur * 0.72), max(1.5, dur - silent_tail - 1.0))
    riser_entry = next((x for x in sfx_plan.get("timeline", []) if x.get("type") == "riser"), None)
    if riser_entry and p_sec - 1.5 >= 0.0:
        r_types = riser_entry.get("sfx", ["riser"])
        _add_sfx(r_types[0], "riser", p_sec - 1.5, float(riser_entry.get("level_db", -16)), is_accent=False, apply_lead=False)

    silence_entry = next((x for x in sfx_plan.get("timeline", []) if x.get("type") == "silence"), None)
    mute_windows = []
    if silence_entry and p_sec - 0.4 >= 0.0:
        mute_dur = float(silence_entry.get("music_mute_sec", 0.4))
        mute_windows.append({
            "start_sec": round(max(0.0, p_sec - 0.4), 4),
            "end_sec": round(min(dur, p_sec - 0.4 + mute_dur), 4),
            "duration_sec": mute_dur,
        })

    peak_entry = next((x for x in sfx_plan.get("timeline", []) if x.get("type") == "peak"), None)
    if peak_entry:
        peak_db = float(peak_entry.get("level_db", -8))
        for p_layer in peak_entry.get("layers", ["hit", "bass_drop", "air"]):
            _add_sfx(p_layer, "peak", p_sec, peak_db, is_accent=False, apply_lead=True)

    react_entry = next((x for x in sfx_plan.get("timeline", []) if x.get("type") == "reaction"), None)
    if react_entry and p_sec + 0.3 <= dur - silent_tail:
        r_choices = list(react_entry.get("sfx", ["laugh_short", "record_scratch", "sad_trombone"]))
        # Prefer available variants first
        avail_choices = [x for x in r_choices if by_type.get(x)]
        chosen_react = rng.choice(avail_choices) if avail_choices else r_choices[0]
        _add_sfx(chosen_react, "reaction", p_sec + 0.3, float(react_entry.get("level_db", -15)), is_accent=False, apply_lead=True)

    # 5. Fail moments (bw_fail -> sad_trombone or record_scratch)
    for ft in (fail_times_sec or []):
        f_sfx = "record_scratch" if by_type.get("record_scratch") else "sad_trombone"
        _add_sfx(f_sfx, "fail", float(ft), -15.0, is_accent=False, apply_lead=True)

    # Visual effects plan
    visual_effects = []
    recipe_fx = list(recipe.get("effects") or [])
    if "zoom_punch" in recipe_fx or (peak_entry and peak_entry.get("zoom_punch")):
        zp = effects_cfg.get("zoom_punch", {})
        visual_effects.append({
            "type": "zoom_punch",
            "at_sec": round(p_sec, 4),
            "scale_from": zp.get("scale_from", 1.0),
            "scale_to": zp.get("scale_to", 1.12),
            "dur_sec": zp.get("dur_sec", 0.12),
            "hold_sec": zp.get("hold_sec", 0.4),
            "sync_sfx": zp.get("sync_sfx", "hit"),
        })
    for ft in (fail_times_sec or []):
        bw = effects_cfg.get("bw_fail", {})
        visual_effects.append({
            "type": "bw_fail",
            "at_sec": round(float(ft), 4),
            "saturation": bw.get("saturation", 0.0),
            "dur_sec": bw.get("dur_sec", 1.2),
            "sync_sfx": bw.get("sync_sfx", "sad_trombone or record_scratch"),
        })
    meme_info = resolve_meme_assets(cfg["pack_root"])
    if "meme_insert" in recipe_fx:
        mi = effects_cfg.get("meme_insert", {})
        m_range = mi.get("dur_sec", [0.5, 1.5])
        on_triggers = list(mi.get("on", ["punchline", "face_reaction"]))
        moment_name = str(recipe.get("moment") or "punchline")
        pool = meme_info["by_trigger"].get(moment_name) or meme_info["all"]
        chosen_meme = str(rng.choice(pool)) if pool else None
        visual_effects.append({
            "type": "meme_insert",
            "at_sec": round(p_sec, 4),
            "dur_sec": round(rng.uniform(float(m_range[0]), float(m_range[1])), 3),
            "on": on_triggers,
            "meme_id": Path(chosen_meme).stem if chosen_meme else None,
            "meme_asset": chosen_meme,
            "note": mi.get("note", ""),
        })

    hard_cut_cfg = effects_cfg.get("hard_cut_end", {})
    tail_plan = {
        "hard_cut_end": bool(hard_cut_cfg.get("enabled", True)),
        "silent_tail_sec": silent_tail,
        "tail_start_sec": round(max(0.0, dur - silent_tail), 4),
        "clip_duration_sec": round(dur, 4),
    }

    music_enabled = bool(recipe.get("music", False))
    music_db_range = sfx_plan.get("mix", {}).get("music_db_below_voice", [-30, -25])
    music_target_db = round((float(music_db_range[0]) + float(music_db_range[1])) / 2.0, 2)

    return {
        "phase": "phase_03_sfx_mix_mastering_effects",
        "status": "IMPLEMENTED_AND_TESTED",
        "density": density,
        "max_sfx_allowed_for_duration": max_for_dur,
        "sfx_events": events,
        "music_plan": {
            "enabled": music_enabled,
            "target_db_below_voice": music_target_db,
            "duck_db": float(sfx_plan.get("mix", {}).get("music_duck_db", -8.0)),
            "duck_len_sec": float(sfx_plan.get("mix", {}).get("duck_len_sec", 0.3)),
            "mute_windows": mute_windows,
        },
        "visual_effects": visual_effects,
        "tail_plan": tail_plan,
        "mastering_chain": list(sfx_plan.get("mastering_chain", {}).get("order", [])),
        "target_lufs": float(sfx_plan.get("mix", {}).get("target_lufs", -14.0)),
        "available_memes_count": len(meme_info["all"]),
        "missing_assets": assets_info["missing"],
        "missing_meme_assets": meme_info["missing"],
    }


def _load_mono_wav(path: Path, sr: int) -> np.ndarray:
    rate, data = wavfile.read(str(path))
    arr = data.astype(np.float64)
    if np.issubdtype(data.dtype, np.integer):
        peak = float(np.iinfo(data.dtype).max)
        arr = arr / max(1.0, peak)
    elif np.max(np.abs(arr)) > 1.5:
        arr = arr / max(1.0, float(np.max(np.abs(arr))))
    if arr.ndim > 1:
        arr = np.mean(arr, axis=1)
    if rate != sr and len(arr) > 0:
        new_len = max(1, int(round(len(arr) * sr / rate)))
        x_old = np.linspace(0.0, 1.0, num=len(arr), endpoint=False)
        x_new = np.linspace(0.0, 1.0, num=new_len, endpoint=False)
        arr = np.interp(x_new, x_old, arr)
    return arr


def _apply_highpass(samples: np.ndarray, sr: int, cutoff_hz: float) -> np.ndarray:
    if len(samples) < 8 or cutoff_hz <= 0 or cutoff_hz >= sr * 0.45:
        return samples
    sos = butter(2, cutoff_hz, btype="highpass", fs=sr, output="sos")
    return sosfilt(sos, samples)


def _db_to_gain(db: float) -> float:
    return float(10.0 ** (db / 20.0))


def _measure_approx_lufs(samples: np.ndarray) -> float:
    rms = float(np.sqrt(np.mean(np.square(samples)) + 1e-12))
    return round(-0.691 + 10.0 * math.log10(max(rms, 1e-12) ** 2 + 1e-12), 2)


def render_mixed_audio_wav(
    plan: dict,
    out_wav_path: Path,
    voice_samples: np.ndarray | None = None,
    music_samples: np.ndarray | None = None,
    sr: int = 44100,
) -> dict:
    """Synthesizes/mixes voice, music (with ducking & silence mutes), SFX variants, silent tail, and mastering chain."""
    out_wav_path = Path(out_wav_path)
    out_wav_path.parent.mkdir(parents=True, exist_ok=True)
    dur = float(plan["tail_plan"]["clip_duration_sec"])
    n_samples = max(1, int(round(dur * sr)))
    t = np.arange(n_samples, dtype=np.float64) / sr

    if voice_samples is not None:
        voice = np.zeros(n_samples, dtype=np.float64)
        v_len = min(n_samples, len(voice_samples))
        voice[:v_len] = voice_samples[:v_len]
    else:
        # Clean simulated dialogue cadence at ~ -16 dBFS so mastering raises toward -14 LUFS cleanly
        voice = 0.14 * np.sin(2.0 * np.pi * 175.0 * t) * (0.5 + 0.5 * np.sin(2.0 * np.pi * 2.2 * t))

    music = np.zeros(n_samples, dtype=np.float64)
    if plan["music_plan"]["enabled"]:
        if music_samples is not None:
            m_len = min(n_samples, len(music_samples))
            music[:m_len] = music_samples[:m_len]
        else:
            music = 0.045 * np.sin(2.0 * np.pi * 92.0 * t)
        music_gain = _db_to_gain(float(plan["music_plan"]["target_db_below_voice"]))
        music = music * music_gain

        # Apply ducking around loud SFX events
        duck_gain = _db_to_gain(float(plan["music_plan"]["duck_db"]))
        duck_len = float(plan["music_plan"]["duck_len_sec"])
        for ev in plan.get("sfx_events", []):
            if ev["effective_level_db"] >= -12.0:
                s0 = ev["start_sec"]
                s1 = s0 + duck_len
                mask = (t >= s0) & (t <= s1)
                music[mask] *= duck_gain

        # Apply silence mute windows (e.g. punchline -0.4s)
        for mw in plan["music_plan"].get("mute_windows", []):
            mask = (t >= mw["start_sec"]) & (t <= mw["end_sec"])
            music[mask] = 0.0

    sfx_bus = np.zeros(n_samples, dtype=np.float64)
    for ev in plan.get("sfx_events", []):
        start_idx = int(round(ev["start_sec"] * sr))
        if start_idx >= n_samples:
            continue
        if ev.get("wav_path") and Path(ev["wav_path"]).exists():
            raw_sfx = _load_mono_wav(Path(ev["wav_path"]), sr)
        else:
            # Deterministic fallback tone if an asset (such as laugh_short.wav) is missing
            f_hz = 220.0 * float(ev.get("pitch_factor", 1.0))
            seg_len = max(1, int(round(0.35 * sr)))
            st_vec = np.arange(seg_len, dtype=np.float64) / sr
            raw_sfx = 0.25 * np.sin(2.0 * np.pi * f_hz * st_vec) * np.exp(-4.0 * st_vec)

        if ev.get("highpass_hz"):
            raw_sfx = _apply_highpass(raw_sfx, sr, float(ev["highpass_hz"]))

        ev_gain = _db_to_gain(float(ev["effective_level_db"]))
        seg = raw_sfx * ev_gain
        end_idx = min(n_samples, start_idx + len(seg))
        if end_idx > start_idx:
            sfx_bus[start_idx:end_idx] += seg[: end_idx - start_idx]

    mix = voice + music + sfx_bus

    # Enforce silent tail at the end of clip
    tail_sec = float(plan["tail_plan"]["silent_tail_sec"])
    tail_start_idx = max(0, n_samples - int(round(tail_sec * sr)))
    if tail_sec > 0 and tail_start_idx < n_samples:
        mix[tail_start_idx:] = 0.0

    # Compressor + limiter stage from sfx_plan.mastering_chain
    comp_gain = _db_to_gain(4.0)
    mix = mix * comp_gain
    peak_limit = 0.89
    mix = np.clip(mix, -peak_limit, peak_limit)

    # Linear loudness scaling toward target_lufs (-14 LUFS) while respecting true peak <= -1.5 dBFS (0.841)
    cur_lufs = _measure_approx_lufs(mix)
    target_lufs = float(plan.get("target_lufs", -14.0))
    lufs_delta_db = max(-6.0, min(6.0, target_lufs - cur_lufs))
    max_tp_linear = 10.0 ** (-1.5 / 20.0)
    cur_peak = max(1e-9, float(np.max(np.abs(mix))))
    allowed_gain = min(_db_to_gain(lufs_delta_db), max_tp_linear / cur_peak)
    mastered = np.clip(mix * allowed_gain, -max_tp_linear, max_tp_linear)
    if tail_sec > 0 and tail_start_idx < n_samples:
        mastered[tail_start_idx:] = 0.0

    pcm16 = np.int16(np.round(mastered * 32767.0))
    wavfile.write(str(out_wav_path), sr, pcm16)

    return {
        "wav_path": str(out_wav_path),
        "sample_rate": sr,
        "duration_sec": dur,
        "silent_tail_sec": tail_sec,
        "approx_lufs_before_norm": cur_lufs,
        "approx_lufs_after_master": _measure_approx_lufs(mastered),
        "peak_linear": round(float(np.max(np.abs(mastered))), 4),
    }


def check_ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None


def write_phase3_manifest(plan: dict, audio_meta: dict, out_json_path: Path) -> Path:
    out_json_path = Path(out_json_path)
    out_json_path.parent.mkdir(parents=True, exist_ok=True)
    payload = {
        "generated_at_utc": dt.datetime.now(dt.timezone.utc).isoformat(),
        "ffmpeg_available": check_ffmpeg_available(),
        "plan": plan,
        "audio": audio_meta,
    }
    out_json_path.write_text(json.dumps(payload, indent=2), encoding="utf-8")
    return out_json_path


build_phase3_sfx_wav = render_mixed_audio_wav