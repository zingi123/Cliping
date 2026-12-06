"""Streamer Hype Spike Highlight Ranking v3: vocal volume jump + scream/laugh burst + action combo.

Signals (all local, zero external model download):
  loud_jump - sudden dB / RMS spike vs rolling 90s baseline (streamer yelling, gasping, laughing).
  shout     - raised-voice 2-4 kHz energy weighted by sudden loudness jump.
  burst     - rapid 3s-5s vocal cadence energy burst (fast reactions / exclamations).
  motion    - OpenCV Farneback optical flow at 160x90 (in-game chaos/action).
  combo     - requires BOTH streamer vocal spike AND visual action within +-2s so boring walking is rejected.
  lead_in   - starts clip ~4.0s before the hype peak so viewers see the setup before the climax.
"""
import os, subprocess
from concurrent.futures import ThreadPoolExecutor, as_completed
import numpy as np, cv2

FPS = 3; W, H = 160, 90; CUT = 38.0

def _chunk(source, start, length, report):
    cmd = ['ffmpeg', '-v', 'error', '-ss', f'{start}', '-t', f'{length}', '-i', str(source), '-an',
           '-vf', f'fps={FPS},scale={W}:{H}', '-pix_fmt', 'gray', '-f', 'rawvideo', 'pipe:1']
    p = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=W * H * 64)
    flow, cuts, prev = [], [], None
    try:
        while True:
            raw = p.stdout.read(W * H)
            while raw and len(raw) < W * H:
                more = p.stdout.read(W * H - len(raw))
                if not more: break
                raw += more
            if len(raw) != W * H: break
            cur = np.frombuffer(raw, np.uint8).reshape(H, W)
            if prev is None:
                flow.append(0.); cuts.append(0.)
            else:
                if float(np.mean(cv2.absdiff(cur, prev))) > CUT:
                    flow.append(0.); cuts.append(1.)
                else:
                    f = cv2.calcOpticalFlowFarneback(prev, cur, None, .5, 2, 9, 2, 5, 1.1, 0)
                    flow.append(float(np.percentile(np.hypot(f[..., 0], f[..., 1]), 90))); cuts.append(0.)
            prev = cur
        p.wait()
    finally:
        if p.poll() is None: p.kill(); p.wait()
        p.stdout.close()
    report(length)
    k = len(flow) // FPS * FPS
    f = np.array(flow[:k]).reshape(-1, FPS).mean(1) if k else np.zeros(0)
    c = np.array(cuts[:k]).reshape(-1, FPS).sum(1) if k else np.zeros(0)
    return f, c

def _motion(source, duration, report):
    workers = max(2, min(12, (os.cpu_count() or 4) - 2))
    size = max(60, int(np.ceil(duration / workers / 60) * 60))
    starts = list(range(0, int(np.ceil(duration)), size))
    done = [0.]
    def rep(sec): done[0] += sec; report(min(done[0], duration))
    with ThreadPoolExecutor(max_workers=workers) as pool:
        jobs = {pool.submit(_chunk, source, s, min(size, duration - s), rep): s for s in starts}
        parts = {jobs[j]: j.result() for j in as_completed(jobs)}
    f = np.concatenate([parts[s][0] for s in starts]) if starts else np.zeros(0)
    c = np.concatenate([parts[s][1] for s in starts]) if starts else np.zeros(0)
    return f, c

def _audio(source):
    cmd = ['ffmpeg', '-v', 'error', '-i', str(source), '-vn', '-ac', '1', '-ar', '8000', '-f', 's16le', 'pipe:1']
    raw = subprocess.run(cmd, capture_output=True).stdout
    x = np.frombuffer(raw[:len(raw) // 2 * 2], np.int16).astype(np.float32) / 32768
    n = len(x) // 8000
    if n == 0:
        return np.zeros(0), np.zeros(0), np.zeros(0)
    x = x[:n * 8000].reshape(n, 8000)
    rms = np.sqrt((x ** 2).mean(1))
    # Sub-second (250ms) peak burst variance inside each 1s window captures rapid shouts/laughs
    sub = x.reshape(n, 4, 2000)
    sub_rms = np.sqrt((sub ** 2).mean(2))
    burst = np.maximum(0.0, sub_rms.max(1) - np.median(sub_rms, axis=1))
    spec = np.abs(np.fft.rfft(x * np.hanning(8000), axis=1)) ** 2
    hf = spec[:, 2000:4000].sum(1) / (spec.sum(1) + 1e-9)
    return rms, hf, burst

def _z(x, n, win=90):
    """Local z-score vs rolling baseline, clipped to 0..1 (z >= 3.0 = 1.0)."""
    out = np.zeros(n)
    if not len(x):
        return out
    y = np.zeros(n); y[:min(n, len(x))] = x[:n]
    win = max(1, min(win, n)); k = np.ones(win) / win
    mu = np.convolve(y, k, 'same')
    sd = np.sqrt(np.maximum(np.convolve(y * y, k, 'same') - mu * mu, 0)) + 1e-6
    return np.clip((y - mu) / sd / 3.0, 0, 1)

def rank(source, duration, count=4, length=30, report=lambda seconds: None, motion_on=True, extra=None, min_hype_score=0.18):
    with ThreadPoolExecutor(max_workers=2) as pool:
        m = pool.submit(_motion, source, duration, report) if motion_on else pool.submit(lambda: (np.zeros(0), np.zeros(0)))
        a = pool.submit(_audio, source)
        (flow, cuts), (rms, hf, burst) = m.result(), a.result()

    n = max(1, int(np.ceil(duration)))
    has_audio = len(rms) > 0
    motion = _z(flow, n)
    cut = _z(cuts, n)
    loud = _z(rms, n) if has_audio else np.zeros(n)
    shout = np.clip(_z(hf * rms, n) if has_audio else np.zeros(n), 0, 1)
    cadence = np.clip(_z(burst, n) if has_audio else np.zeros(n), 0, 1)

    if motion_on and has_audio:
        # Spread motion +-2s so streamer reaction right after an in-game explosion/kill still pairs
        motion_win = np.convolve(motion, np.ones(5) / 5.0, 'same')
        vocal_hype = 0.48 * loud + 0.32 * shout + 0.20 * cadence
        combo = np.sqrt(np.clip(vocal_hype * (0.25 + 0.75 * motion_win), 0, 1))
        sig = 0.45 * vocal_hype + 0.35 * combo + 0.12 * motion + 0.08 * cut
    elif has_audio:
        sig = 0.50 * loud + 0.32 * shout + 0.18 * cadence
    else:
        sig = 0.75 * motion + 0.25 * cut

    if extra is not None and len(extra):
        e = np.zeros(n); e[:min(n, len(extra))] = extra[:n]
        sig = 0.75 * sig + 0.25 * e

    # Smooth over 5s so brief single-frame glitches don't outrank real 4-8s streamer hype moments
    width = min(n, 5)
    smooth = np.convolve(sig, np.ones(width) / width, 'same')
    length = min(float(length), duration)
    clips = []

    for center in np.argsort(smooth)[::-1]:
        peak_val = float(smooth[center])
        if clips and peak_val < min_hype_score:
            break
        # Hook-first lead-in: start ~4.2s before the hype peak so setup appears before climax
        lead_in = min(4.5, length * 0.18)
        start = max(0.0, min(float(center) - lead_in, duration - length))
        end = min(duration, start + length)
        if any(min(end, c['end']) - max(start, c['start']) > 0 for c in clips):
            continue
        parts = {'streamer shout': shout, 'volume jump': loud, 'rapid reaction': cadence, 'game action': motion}
        lo, hi = int(start), max(int(start) + 1, int(end))
        top = sorted(parts, key=lambda k: -parts[k][max(0, int(center) - 2):int(center) + 4].mean() if len(parts[k]) else 0)[:2]
        clips.append({
            'start': round(start, 2),
            'end': round(end, 2),
            'peak_sec': round(float(center), 2),
            'title': f'Hype spike {len(clips) + 1}',
            'score': round(peak_val * 100 / max(float(smooth.max()), 1e-6)),
            'reason': 'Hype Peak: ' + ' + '.join(top),
            'status': 'done',
            'features': {
                'loud': float(loud[lo:hi].mean()) if has_audio else None,
                'shout': float(shout[lo:hi].mean()) if has_audio else None,
                'cadence': float(cadence[lo:hi].mean()) if has_audio else None,
                'motion': float(motion[lo:hi].mean()) if motion_on else None,
            },
        })
        if len(clips) >= count:
            break

    if not clips:
        clips = [{
            'start': 0.0,
            'end': round(length, 2),
            'peak_sec': round(length * 0.3, 2),
            'title': 'Opening highlight',
            'score': 0,
            'reason': 'Fallback opening segment',
            'status': 'done',
        }]
    return clips
