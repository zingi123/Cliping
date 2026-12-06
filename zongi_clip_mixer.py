"""ZONGI Custom 10-SFX Auto-Moment-Cut Clip Planner (Zero Picture Memes).

Uses the user's 10 uploaded sound effects in `clipping_master_pack/assets/sfx/`:
  - gun_reload_shot.mp3
  - love_moment.mp3
  - suspicious_suspense.mp3
  - among_us_ejected.mp3
  - among_us_emergency.mp3
  - among_us_join.mp3
  - among_us_death_stab.mp3
  - apple_pay_ding.mp3
  - gta_mission_complete.mp3
  - fahh_meme.mp3

Auto-Moment-Cut Guarantee:
  Every SFX is trimmed (`silenceremove` + `atrim` + `afade=t=out`) to stop cleanly at
  `next_moment_sec + 0.08s` (or the effect's `max_dur_sec`), ensuring a long SFX
  like `love_moment` or `gta_mission_complete` never bleeds over the next moment.
"""
from __future__ import annotations

import json
import subprocess
from pathlib import Path

from emotion_styler import (
    classify_and_format_segment,
    compute_auto_moment_cut_duration,
    get_available_sfx_files,
    load_sfx_manifest,
)

PACK_ROOT = Path(__file__).resolve().parent / 'clipping_master_pack'


def _load_pack_json(rel_path: str) -> dict:
    p = PACK_ROOT / rel_path
    return json.loads(p.read_text(encoding='utf-8')) if p.exists() else {}


def build_clip_mix_and_effects(
    *,
    work_dir: Path,
    job_id: str,
    src_path: Path | None = None,
    start_sec: float = 0.0,
    duration_sec: float = 34.0,
    words: list[dict] | None = None,
    style_id: str = 'montserrat_pop',
    anim_id: str = 'word_pop',
    sfx_density: str | None = 'smart',
    enable_music: bool | None = False,
    extra_effects: list[str] | None = None,
    seed: int = 42,
    sr: int = 44100,
    peak_offset_sec: float | None = None,
    moment_timestamps: list[float] | None = None,
) -> dict:
    dur = max(2.0, float(duration_sec))
    sfx_lib = get_available_sfx_files()
    manifest = load_sfx_manifest()
    fx_meta_map = manifest.get('effects', {})
    cut_rule = manifest.get('auto_moment_cut_rule', {})
    bleed_allow = float(cut_rule.get('max_overlap_into_next_moment_sec', 0.08))
    min_gap = float(cut_rule.get('min_gap_between_sfx_sec', 1.6))

    styles_cfg = _load_pack_json('config/subtitle_styles.json')
    anims_cfg = _load_pack_json('config/animations.json')
    effects_cfg = _load_pack_json('config/effects.json')

    style_meta = next((s for s in styles_cfg.get('styles', []) if s.get('id') == style_id), {})
    resolved_anim = anim_id if anim_id in anims_cfg.get('animations', {}) else style_meta.get('animation', 'word_pop')

    punchline_sec = (
        round(float(peak_offset_sec), 3)
        if (peak_offset_sec is not None and 0.5 <= float(peak_offset_sec) <= dur - 0.5)
        else round(min(max(3.5, dur * 0.25), max(1.5, dur - 1.0)), 3)
    )

    raw_events: list[dict] = []
    styled_captions: list[dict] = []

    if sfx_density != 'off':
        # 1. Opening hook pop/join chime at 0.15s
        if 'among_us_join' in sfx_lib:
            raw_events.append({'at_sec': 0.15, 'sfx': 'among_us_join', 'path': str(sfx_lib['among_us_join'])})
        # 2. Main Hype Climax SFX at punchline_sec (rotates by seed between fahh_meme, gun_reload_shot, among_us_death_stab, gta_mission_complete)
        climax_pool = [k for k in ('fahh_meme', 'gun_reload_shot', 'among_us_death_stab', 'gta_mission_complete') if k in sfx_lib]
        if climax_pool:
            chosen_climax = climax_pool[abs(int(seed)) % len(climax_pool)]
            raw_events.append({'at_sec': punchline_sec, 'sfx': chosen_climax, 'path': str(sfx_lib[chosen_climax])})

    # Collect spoken cue boundaries so SFX auto-cut cleanly before the next line/moment
    cue_boundaries: list[float] = sorted(
        {round(float(t), 3) for t in (moment_timestamps or []) if 0.2 < float(t) < dur}
        | {round(float(w.get('start', 0.0)), 3) for w in (words or []) if float(w.get('start', 0.0)) > 0.2}
    )

    for w in (words or []):
        t0 = max(0.0, min(dur - 0.1, float(w.get('start', 0.0))))
        res = classify_and_format_segment(str(w.get('text') or ''), peak_db_jump=7.0 if abs(t0 - punchline_sec) < 1.2 else 0.0)
        styled_captions.append({
            'start': t0,
            'end': float(w.get('end', t0 + 0.5)),
            'text': res['formatted_text'],
            'situation': res['situation'],
            'color_hex': res['color_hex'],
        })
        sfx_key = res.get('sfx')
        if sfx_density != 'off' and sfx_key and sfx_key in sfx_lib:
            if not any(abs(ev['at_sec'] - t0) < min_gap for ev in raw_events):
                raw_events.append({'at_sec': round(t0, 3), 'sfx': sfx_key, 'path': str(sfx_lib[sfx_key])})

    raw_events.sort(key=lambda e: e['at_sec'])

    # Apply Auto-Moment-Cut calculation to every scheduled SFX event
    sfx_events: list[dict] = []
    for idx_ev, ev in enumerate(raw_events):
        at_s = ev['at_sec']
        sfx_key = ev['sfx']
        meta = fx_meta_map.get(sfx_key, {})
        default_max = float(meta.get('max_dur_sec', 1.4))
        gain = float(meta.get('gain', 0.80))
        fade_out = float(meta.get('fade_out_sec', cut_rule.get('default_fade_out_sec', 0.14)))

        # Next moment boundary = earliest of (next SFX event, next spoken cue > at_s + 0.35s)
        next_candidates = [raw_events[idx_ev + 1]['at_sec']] if (idx_ev + 1 < len(raw_events)) else []
        next_candidates.extend([cb for cb in cue_boundaries if cb > at_s + 0.35])
        next_moment = min(next_candidates) if next_candidates else None

        cut_dur = compute_auto_moment_cut_duration(
            at_sec=at_s,
            default_max_dur=default_max,
            clip_duration_sec=dur,
            next_moment_sec=next_moment,
            bleed_allowance_sec=bleed_allow,
        )
        sfx_events.append({
            'at_sec': at_s,
            'sfx': sfx_key,
            'path': ev['path'],
            'cut_dur_sec': cut_dur,
            'fade_out_sec': min(fade_out, round(cut_dur * 0.35, 3)),
            'gain': gain,
            'next_moment_boundary_sec': next_moment,
        })

    visual_effects: list[dict] = []
    if resolved_anim in ('zoom_punch', 'blur_drop', 'flicker_subject') or 'zoom_punch' in (extra_effects or []) or peak_offset_sec is not None:
        zp = effects_cfg.get('zoom_punch', {})
        visual_effects.append({
            'type': 'zoom_punch',
            'at_sec': punchline_sec,
            'scale_from': zp.get('scale_from', 1.0),
            'scale_to': zp.get('scale_to', 1.10),
            'dur_sec': zp.get('dur_sec', 0.14),
            'hold_sec': zp.get('hold_sec', 0.35),
        })

    # Render composite Auto-Moment-Cut SFX WAV track at exact timestamps
    wav_path: Path | None = None
    if sfx_events:
        work_dir.mkdir(parents=True, exist_ok=True)
        wav_path = work_dir / f"{job_id}_sfx.wav"
        cmd = ["ffmpeg", "-y", "-v", "error", "-f", "lavfi", "-i", f"anullsrc=r={sr}:cl=mono:d={dur:.3f}"]
        f_parts = []
        mix_labels = ["[0:a]"]
        for i, ev in enumerate(sfx_events, start=1):
            cmd += ["-i", ev["path"]]
            delay_ms = int(round(ev["at_sec"] * 1000))
            cut_d = float(ev["cut_dur_sec"])
            f_out = float(ev["fade_out_sec"])
            fade_start = max(0.02, round(cut_d - f_out, 3))
            gain = float(ev["gain"])
            lbl = f"[s{i}]"
            # Strip dead silence -> auto-cut at exact moment length -> fade out cleanly -> delay to trigger timestamp
            f_parts.append(
                f"[{i}:a]aformat=sample_rates={sr}:channel_layouts=mono,"
                f"silenceremove=start_periods=1:start_silence=0.01:start_threshold=-38dB,"
                f"atrim=0:{cut_d:.3f},asetpts=PTS-STARTPTS,"
                f"afade=t=in:st=0:d=0.012,afade=t=out:st={fade_start:.3f}:d={f_out:.3f},"
                f"volume={gain:.2f},adelay={delay_ms}|{delay_ms}{lbl}"
            )
            mix_labels.append(lbl)
        f_parts.append(f"{''.join(mix_labels)}amix=inputs={len(mix_labels)}:duration=first:normalize=0[out]")
        cmd += ["-filter_complex", ";".join(f_parts), "-map", "[out]", "-ar", str(sr), "-ac", "1", str(wav_path)]
        try:
            subprocess.run(cmd, check=True, capture_output=True, text=True, timeout=30)
        except Exception:
            wav_path = None

    return {
        'cues': {'punchline_sec': punchline_sec},
        'style_id': style_id,
        'animation_id': resolved_anim,
        'styled_captions': styled_captions,
        'phase3': {
            'status': 'CUSTOM_10_SFX_AUTO_MOMENT_CUT',
            'sfx_events': [{k: v for k, v in e.items() if k != 'path'} for e in sfx_events],
            'visual_effects': visual_effects,
            'target_lufs': -14.0,
        },
        'audio': {
            'mode': 'streamer_voice_plus_auto_cut_custom_sfx',
            'target_lufs': -14.0,
            'auto_moment_cut': True,
            'meme_overlays': False,
        },
        'wav_path': str(wav_path) if (wav_path and wav_path.exists()) else None,
    }


def apply_video_effects_filter(
    base_label: str,
    width: int,
    height: int,
    duration_sec: float,
    visual_effects: list[dict] | None,
    meme_inputs: list[tuple[int, Path]] | None = None,
) -> tuple[str, str]:
    cur = base_label
    parts: list[str] = []
    dur = max(1.0, float(duration_sec))
    w, h = int(width), int(height)

    for idx, fx in enumerate(visual_effects or []):
        if fx.get('type') != 'zoom_punch':
            continue
        at = max(0.0, min(dur - 0.1, float(fx.get('at_sec', dur * 0.25))))
        f_dur = max(0.1, float(fx.get('dur_sec', 0.14)))
        hold = max(0.0, float(fx.get('hold_sec', 0.35)))
        t_end = min(dur, at + f_dur + hold)
        scale_to = max(1.02, min(1.25, float(fx.get('scale_to', 1.10))))
        ramp_end = min(t_end, at + f_dur)
        expr = (
            f"if(lt(t,{at:.3f}),1,"
            f"if(lt(t,{ramp_end:.3f}),1+({scale_to:.3f}-1)*(t-{at:.3f})/{max(0.02, ramp_end-at):.3f},"
            f"if(lt(t,{t_end:.3f}),{scale_to:.3f},1)))"
        )
        nxt = f'[vfx{idx}]'
        parts.append(
            f"{cur}scale=w='iw*({expr})':h='ih*({expr})':eval=frame,"
            f"crop={w}:{h}:(iw-{w})/2:(ih-{h})/2,setsar=1{nxt}"
        )
        cur = nxt

    return (';'.join(parts), cur)
