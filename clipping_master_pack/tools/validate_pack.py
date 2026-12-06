#!/usr/bin/env python3
"""Checks that the pack is internally consistent. Run: python3 tools/validate_pack.py"""
import json, os

DEFAULT_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def validate(root=None):
    ROOT = os.fspath(root) if root is not None else DEFAULT_ROOT
    def j(p):
        with open(os.path.join(ROOT, p), encoding="utf-8") as f:
            return json.load(f)
    err, warn = [], []
    Lc = j("config/layouts.json"); W, H = Lc["canvas"]["w"], Lc["canvas"]["h"]
    ids = [l["id"] for l in Lc["layouts"]]
    for l in Lc["layouts"]:
        for k in ("game", "cam", "sub_zone"):
            if k in l:
                x, y, w, h = l[k]
                if x < 0 or y < 0 or x + w > W or y + h > H:
                    err.append(f"layout {l['id']}.{k} outside canvas")
    for m, pool in Lc["moment_pools"].items():
        for p in pool:
            if p not in ids:
                err.append(f"moment_pool {m} unknown layout {p}")
    A = j("config/animations.json")["animations"]
    S = j("config/subtitle_styles.json")["styles"]
    for s in S:
        if s["animation"] not in A:
            err.append(f"style {s['id']} unknown animation {s['animation']}")
        f = s.get("font_file")
        if f and not os.path.exists(os.path.join(ROOT, f)):
            warn.append(f"font file missing for style {s['id']}: {f}")
    P = j("config/presets.json")["presets"]
    sid = {s["id"] for s in S}
    for n, p in P.items():
        for k in p["style_weights"]:
            if k not in sid:
                err.append(f"preset {n} unknown style {k}")
        if abs(sum(p["style_weights"].values()) - 1) > 0.02:
            warn.append(f"preset {n} style weights sum != 1")
    man = j("assets/sfx/sfx_manifest.json")["files"]
    for e in man:
        if e["status"] != "TO_ADD" and not os.path.exists(os.path.join(ROOT, "assets", e["file"])):
            err.append("sfx file missing " + e["file"])
    for e in man:
        if e["status"] == "TO_ADD":
            warn.append("sfx still to add: " + e["file"])
    meme_man_path = os.path.join(ROOT, "assets", "memes", "memes_manifest.json")
    if os.path.exists(meme_man_path):
        eff_triggers = set(j("config/effects.json").get("meme_insert", {}).get("on", ["punchline", "face_reaction"]))
        m_files = j("assets/memes/memes_manifest.json").get("files", [])
        for me in m_files:
            if me.get("status") != "TO_ADD" and not os.path.exists(os.path.join(ROOT, "assets", me["file"])):
                err.append("meme file missing " + me["file"])
            elif me.get("status") == "TO_ADD":
                warn.append("meme still to add: " + me["file"])
            for trig in me.get("triggers", []):
                if eff_triggers and trig not in eff_triggers:
                    err.append(f"meme {me.get('id')} unknown trigger {trig}")
    return err, warn


def main():
    err, warn = validate(DEFAULT_ROOT)
    print("ERRORS:", *err, sep="\n  " if err else " none\n")
    print("WARNINGS:", *warn, sep="\n  " if warn else " none\n")
    raise SystemExit(1 if err else 0)


if __name__ == "__main__":
    main()
