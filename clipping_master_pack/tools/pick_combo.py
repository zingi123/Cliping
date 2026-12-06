#!/usr/bin/env python3
"""Random recipe picker for the clipping pack.
Usage:  python3 tools/pick_combo.py --n 9 [--preset gaming_clip] [--seed 1] [--lock-layout split_50] [--json]
Reads config/*.json. Pure standard library."""
import json, os, random, argparse
from collections import Counter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
def cfg(name):
    with open(os.path.join(ROOT, "config", name), encoding="utf-8") as f:
        return json.load(f)

def load_all():
    return dict(layouts=cfg("layouts.json"), styles=cfg("subtitle_styles.json"),
                presets=cfg("presets.json"), rules=cfg("random_rules.json"))

def font_ok(style, allow_missing):
    if allow_missing: return True
    return not str(style.get("font_status", "")).startswith(("missing", "partly_missing"))

def wchoice(rng, items, weights):
    tot = sum(weights)
    if tot <= 0: return rng.choice(items)
    r = rng.random() * tot; acc = 0
    for it, w in zip(items, weights):
        acc += w
        if r <= acc: return it
    return items[-1]

def pick_moment(rng, preset):
    m = preset["moment_weights"]
    return wchoice(rng, list(m), list(m.values()))

def make_batch(n, preset_name=None, moments=None, locks=None, seed=None, history=None,
               allow_missing_fonts=False, data=None):
    """Returns (recipes, ok). Tries up to rules['retries'] times to satisfy batch rules."""
    D = data or load_all()
    locks = locks or {}
    preset_name = locks.get("preset") or preset_name or D["presets"]["default_preset"]
    preset = D["presets"]["presets"][preset_name]
    styles = {s["id"]: s for s in D["styles"]["styles"]}
    layouts = [l["id"] for l in D["layouts"]["layouts"]]
    pools = D["layouts"]["moment_pools"]
    retries = D["rules"]["retries"]
    base = random.Random(seed)
    best = None
    usable = [k for k, v in styles.items() if font_ok(v, allow_missing_fonts)]
    min_layouts = min(5, len(layouts))  # relaxed automatically when fewer than 5 layouts exist
    min_styles = min(5, len(usable))   # relaxed automatically when fonts are missing
    for attempt in range(retries):
        rng = random.Random(base.random())
        rec, ok = [], True
        used_l, used_s = Counter(), Counter()
        prev = history or {}
        pl, ps, pa = prev.get("layout"), prev.get("style"), prev.get("animation")
        for i in range(n):
            mom = (moments[i] if moments and i < len(moments) else None) or pick_moment(rng, preset)
            # layout
            if locks.get("layout"): lay = locks["layout"]
            else:
                pool = [x for x in pools.get(mom, layouts) if x != pl] or [x for x in layouts if x != pl]
                lay = wchoice(rng, pool, [1.0 / (1 + used_l[x]) ** 2 for x in pool])
            # style
            if locks.get("style"): sid = locks["style"]
            else:
                cand = []
                for sid_, s in styles.items():
                    if not font_ok(s, allow_missing_fonts): continue
                    if sid_ == ps or s["animation"] == pa: continue
                    if s.get("use_only_for") == "punchline" and mom != "punchline": continue
                    cand.append(sid_)
                if not cand: cand = [k for k in styles if k != ps and font_ok(styles[k], allow_missing_fonts)] or list(styles)
                wts = [preset["style_weights"].get(c, 0.01) / (1 + used_s[c]) ** 1.5 for c in cand]
                sid = wchoice(rng, cand, wts)
            st = styles[sid]
            density = locks.get("sfx_density") or preset["sfx_density_by_moment"][mom]
            music = locks["music"] if "music" in locks else rng.random() < preset["music_probability"]
            fx = list(preset["effects_by_moment"].get(mom, []))
            if mom in ("punchline", "face_reaction") and rng.random() < preset["meme_insert_probability"]:
                fx.append("meme_insert")
            rec.append(dict(index=i + 1, moment=mom, layout=lay, style=sid, font=st["font"],
                            animation=st["animation"], sfx_density=density, music=bool(music), effects=fx))
            used_l[lay] += 1; used_s[sid] += 1; pl, ps, pa = lay, sid, st["animation"]
        ok = check(rec, locks, history, min_styles, min_layouts)
        if ok:
            return rec, True
        best = rec
    return best, False

def check(rec, locks=None, history=None, min_styles=5, min_layouts=5):
    locks = locks or {}
    seq = ([history] if history else []) + rec
    for a, b in zip(seq, seq[1:]):
        if not locks.get("layout") and a["layout"] == b["layout"]: return False
        if not locks.get("style") and a["style"] == b["style"]: return False
        if not locks.get("style") and a["animation"] == b["animation"]: return False
    if len(rec) >= 9 and not locks.get("layout") and len({r["layout"] for r in rec}) < min_layouts: return False
    if len(rec) >= 9 and not locks.get("style") and len({r["style"] for r in rec}) < min_styles: return False
    return True

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=9); ap.add_argument("--preset"); ap.add_argument("--seed", type=int)
    ap.add_argument("--lock-layout"); ap.add_argument("--lock-style"); ap.add_argument("--lock-sfx")
    ap.add_argument("--allow-missing-fonts", action="store_true"); ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    locks = {k: v for k, v in dict(layout=a.lock_layout, style=a.lock_style, sfx_density=a.lock_sfx).items() if v}
    rec, ok = make_batch(a.n, a.preset, locks=locks, seed=a.seed, allow_missing_fonts=a.allow_missing_fonts)
    if a.json: print(json.dumps(rec, indent=2)); return
    print(f"{'#':>2} {'moment':<16}{'layout':<12}{'style':<24}{'animation':<18}{'sfx':<9}music effects")
    for r in rec:
        print(f"{r['index']:>2} {r['moment']:<16}{r['layout']:<12}{r['style']:<24}{r['animation']:<18}{r['sfx_density']:<9}{str(r['music']):<6}{','.join(r['effects'])}")
    print("batch rules satisfied:", ok)
    D = load_all(); n_ok = sum(1 for v in D["styles"]["styles"] if font_ok(v, a.allow_missing_fonts))
    if n_ok < 5: print(f"NOTE: only {n_ok} styles have their font file; the '5 different styles per 9 clips' rule is relaxed to {n_ok}. Add the missing fonts (assets/fonts/README.md).")

if __name__ == "__main__": main()
