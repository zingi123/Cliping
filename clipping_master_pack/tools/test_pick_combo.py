#!/usr/bin/env python3
import os
import sys
import unittest

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pick_combo import make_batch, check, load_all


def run_all_batches():
    D = load_all()
    fails = 0
    total = 0

    def required(kw):
        allow = kw.get("allow_missing_fonts", False)
        n = len([
            x for x in D["styles"]["styles"]
            if allow or not str(x.get("font_status", "")).startswith(("missing", "partly_missing"))
        ])
        return min(5, n)

    def required_layouts():
        return min(5, len(D["layouts"]["layouts"]))

    def run(label, **kw):
        nonlocal fails, total
        for seed in range(200):
            total += 1
            rec, ok = make_batch(seed=seed, data=D, **kw)
            if not (ok and check(rec, kw.get("locks"), kw.get("history"), required(kw), required_layouts())):
                fails += 1
                print("FAIL", label, seed)

    run("9 clips default fonts", n=9)
    run("12 clips", n=12)
    run("5 clips", n=5)
    run("9 clips all fonts allowed", n=9, allow_missing_fonts=True)
    run("9 clips general_variety all fonts", n=9, preset_name="general_variety", allow_missing_fonts=True)
    run("9 clips lock sfx", n=9, locks={"sfx_density": "light"})
    run("9 clips lock layout (repeat allowed)", n=9, locks={"layout": "split_50"})
    hist = {"layout": "split_50", "style": "anton_bounce", "animation": "bounce_in"}
    run("9 clips with history", n=9, history=hist)

    a, _ = make_batch(9, seed=42, data=D)
    b, _ = make_batch(9, seed=42, data=D)
    assert a == b, "seed must be reproducible"
    return total, fails


class TestPickCombo(unittest.TestCase):
    def test_1600_batches_and_seed_reproducibility(self):
        total, fails = run_all_batches()
        self.assertEqual(fails, 0, f"{fails}/{total} batches failed")


if __name__ == "__main__":
    total, fails = run_all_batches()
    print(f"{total - fails}/{total} batches passed; reproducible seed OK")
    sys.exit(1 if fails else 0)
