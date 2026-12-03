#!/usr/bin/env python3
"""Checks that the pack is internally consistent. Run: python3 tools/validate_pack.py"""
import json, os
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
j = lambda p: json.load(open(os.path.join(ROOT, p), encoding="utf-8"))
err, warn = [], []
Lc = j("config/layouts.json"); W, H = Lc["canvas"]["w"], Lc["canvas"]["h"]
ids = [l["id"] for l in Lc["layouts"]]
for l in Lc["layouts"]:
    for k in ("game", "cam", "sub_zone"):
        if k in l:
            x, y, w, h = l[k]
            if x < 0 or y < 0 or x + w > W or y + h > H: err.append(f"layout {l['id']}.{k} outside canvas")
for m, pool in Lc["moment_pools"].items():
    for p in pool:
        if p not in ids: err.append(f"moment_pool {m} unknown layout {p}")
A = j("config/animations.json")["animations"]
S = j("config/subtitle_styles.json")["styles"]
for s in S:
    if s["animation"] not in A: err.append(f"style {s['id']} unknown animation {s['animation']}")
    f = s.get("font_file")
    if f and not os.path.exists(os.path.join(ROOT, f)): warn.append(f"font file missing for style {s['id']}: {f}")
P = j("config/presets.json")["presets"]
sid = {s["id"] for s in S}
for n, p in P.items():
    for k in p["style_weights"]:
        if k not in sid: err.append(f"preset {n} unknown style {k}")
    if abs(sum(p["style_weights"].values()) - 1) > 0.02: warn.append(f"preset {n} style weights sum != 1")
man = j("assets/sfx/sfx_manifest.json")["files"]
for e in man:
    if e["status"] != "TO_ADD" and not os.path.exists(os.path.join(ROOT, "assets", e["file"])): err.append("sfx file missing " + e["file"])
for e in man:
    if e["status"] == "TO_ADD": warn.append("sfx still to add: " + e["file"])
print("ERRORS:", *err, sep="\n  " if err else " none\n")
print("WARNINGS:", *warn, sep="\n  " if warn else " none\n")
raise SystemExit(1 if err else 0)
