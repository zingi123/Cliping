#!/usr/bin/env python3
import json
import sys
import tempfile
import unittest
from pathlib import Path
import numpy as np
from scipy.io import wavfile

TOOLS_DIR = Path(__file__).resolve().parent
PACK_ROOT = TOOLS_DIR.parent
sys.path.insert(0, str(TOOLS_DIR))

import phase3_sfx_mix_effects as p3


class TestPhase3SfxMixEffects(unittest.TestCase):
    def setUp(self):
        self.cfg = p3.load_phase3_configs(PACK_ROOT)
        self.tmp = tempfile.TemporaryDirectory()
        self.out_dir = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_asset_resolution_and_missing_laugh_short(self):
        res = p3.resolve_sfx_assets(PACK_ROOT, self.cfg["sfx_manifest"])
        self.assertIn("whoosh", res["by_type"])
        self.assertIn("hit", res["by_type"])
        self.assertIn("bass_drop", res["by_type"])
        self.assertIn("laugh_short", res["by_type"])

    def test_timing_highpass_exemptions_and_silent_tail(self):
        recipe = {
            "index": 1,
            "moment": "punchline",
            "layout": "split_50",
            "style": "anton_bounce",
            "animation": "bounce_in",
            "sfx_density": "standard",
            "music": True,
            "effects": ["zoom_punch", "meme_insert"],
        }
        plan = p3.plan_phase3_clip(
            recipe=recipe,
            clip_duration_sec=30.0,
            punchline_sec=20.0,
            keyword_times_sec=[4.0, 7.0, 10.0],
            key_word_windows_sec=[(6.9, 7.1)],
            move_times_sec=[12.0],
            seed=42,
            configs=self.cfg,
        )
        # Max 8 SFX per 30s respected
        self.assertLessEqual(len(plan["sfx_events"]), 8)

        # Keyword at 7.0s falls inside key_word_windows_sec -> blocked by never_on_key_word
        ev_times = [e["start_sec"] for e in plan["sfx_events"]]
        self.assertFalse(any(abs(t - 7.0) < 0.15 for t in ev_times))

        # Highpass exemption: bass_drop & hit are exempt (None), whoosh/pop/ding get 150 Hz
        exempt_set = set(self.cfg["sfx_plan"]["mix"]["sfx_highpass_exempt"])
        for ev in plan["sfx_events"]:
            if ev["sfx_type"] in exempt_set:
                self.assertIsNone(ev["highpass_hz"])
            else:
                self.assertEqual(ev["highpass_hz"], 150.0)

        # Punchline mute window (-0.4s) and zoom_punch effect present
        self.assertTrue(len(plan["music_plan"]["mute_windows"]) >= 1)
        fx_types = [f["type"] for f in plan["visual_effects"]]
        self.assertIn("zoom_punch", fx_types)
        self.assertIn("meme_insert", fx_types)
        meme_fx = next(f for f in plan["visual_effects"] if f["type"] == "meme_insert")
        self.assertTrue(meme_fx.get("meme_asset") and Path(meme_fx["meme_asset"]).is_file())

        # Render WAV and verify 0.5s silent tail at end
        wav_out = self.out_dir / "clip_30s.wav"
        audio_meta = p3.render_mixed_audio_wav(plan, wav_out, sr=22050)
        self.assertTrue(Path(audio_meta["wav_path"]).exists())
        sr, samples = wavfile.read(str(wav_out))
        tail_samples = int(round(0.5 * sr))
        self.assertEqual(int(np.max(np.abs(samples[-tail_samples:]))), 0)

    def test_deterministic_seed_and_manifest_output(self):
        recipe = {
            "index": 2,
            "moment": "calm_story",
            "layout": "three_stack",
            "style": "montserrat_pop",
            "animation": "word_pop",
            "sfx_density": "minimal",
            "music": False,
            "effects": [],
        }
        p1 = p3.plan_phase3_clip(recipe, clip_duration_sec=25.0, seed=101, configs=self.cfg)
        p2 = p3.plan_phase3_clip(recipe, clip_duration_sec=25.0, seed=101, configs=self.cfg)
        self.assertEqual(p1["sfx_events"], p2["sfx_events"])
        self.assertLessEqual(len(p1["sfx_events"]), 3)

        wav_out = self.out_dir / "calm.wav"
        a_meta = p3.render_mixed_audio_wav(p1, wav_out, sr=22050)
        m_path = p3.write_phase3_manifest(p1, a_meta, self.out_dir / "phase3_manifest.json")
        self.assertTrue(m_path.exists())
        loaded = json.loads(m_path.read_text(encoding="utf-8"))
        self.assertEqual(loaded["plan"]["density"], "minimal")


if __name__ == "__main__":
    unittest.main()
