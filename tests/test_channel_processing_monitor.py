import os
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path

os.environ["AUTOCLIP_DISABLE_BG_THREAD"] = "1"
CG_ROOT = Path(__file__).resolve().parents[1]
if str(CG_ROOT) not in sys.path:
    sys.path.insert(0, str(CG_ROOT))

# Provide minimal fastapi stub if running outside full .venv
try:
    from fastapi import HTTPException, Request  # noqa: F401
except Exception:
    fa_mod = types.ModuleType("fastapi")
    resp_mod = types.ModuleType("fastapi.responses")

    class HTTPException(Exception):
        def __init__(self, status_code: int, detail: str = ""):
            super().__init__(detail)
            self.status_code = status_code
            self.detail = detail

    class Request:
        pass

    class HTMLResponse:
        def __init__(self, content: str = "", status_code: int = 200):
            self.content = content
            self.status_code = status_code

    fa_mod.HTTPException = HTTPException
    fa_mod.Request = Request
    resp_mod.HTMLResponse = HTMLResponse
    sys.modules["fastapi"] = fa_mod
    sys.modules["fastapi.responses"] = resp_mod

from studio_api import attach_studio  # noqa: E402
from automation_engine import (  # noqa: E402
    get_channel_pause_gate,
    report_channel_step_failure,
    pop_due_channel_retries,
)


class MiniRouter:
    def __init__(self):
        self.routes = {}

    def _reg(self, method, path):
        def deco(fn):
            self.routes[(method, path)] = fn
            return fn
        return deco

    def get(self, p): return self._reg("GET", p)
    def post(self, p): return self._reg("POST", p)
    def put(self, p): return self._reg("PUT", p)
    def delete(self, p): return self._reg("DELETE", p)


class TestChannelProcessingMonitor(unittest.TestCase):
    def test_auto_sync_pause_resume_cache_and_max_10_retry(self):
        with tempfile.TemporaryDirectory() as tmp:
            app = MiniRouter()
            attach_studio(app, tmp)

            res0 = app.routes[("GET", "/studio-api/channels/processing")]()
            self.assertTrue(res0["ok"])
            self.assertEqual(len(res0["channels"]), 0)

            ch1 = app.routes[("POST", "/studio-api/channels")](
                {"url": "https://www.youtube.com/@CrimePixel", "name": "CrimePixel", "keywords": ["GTA 6"]}
            )
            ch2 = app.routes[("POST", "/studio-api/channels")](
                {"url": "https://www.youtube.com/@BlockCraftLive", "name": "BlockCraftLive", "keywords": ["Minecraft"]}
            )
            cid1 = ch1["id"]

            res1 = app.routes[("GET", "/studio-api/channels/processing")]()
            self.assertEqual(len(res1["channels"]), 2)
            self.assertEqual(res1["channels"][0]["name"], "CrimePixel")
            self.assertEqual(res1["channels"][1]["name"], "BlockCraftLive")
            self.assertFalse(res1["channels"][0]["has_error"])

            app.routes[("PUT", "/studio-api/channels/{cid}/processing-prefs")](
                cid1, {"layout": "Game big", "publish_mode": "manual_review"}
            )
            res2 = app.routes[("GET", "/studio-api/channels/processing")]()
            self.assertEqual(res2["channels"][0]["layout"], "Game big")
            self.assertEqual(res2["channels"][0]["publish_mode"], "manual_review")

            p_res = app.routes[("POST", "/studio-api/channels/{cid}/pause")](cid1)
            self.assertEqual(p_res["status"], "paused")
            self.assertFalse(get_channel_pause_gate(cid1).is_set())

            r_res = app.routes[("POST", "/studio-api/channels/{cid}/resume")](cid1)
            self.assertIn(r_res["status"], ("ready", "running"))
            self.assertTrue(get_channel_pause_gate(cid1).is_set())

            db_path = Path(tmp) / "studio.sqlite3"
            base_t = 1_700_000_000.0
            for attempt in range(1, 11):
                with sqlite3.connect(db_path) as conn:
                    conn.row_factory = sqlite3.Row
                    info = report_channel_step_failure(
                        conn, cid1, step=3, error_message=f"Drive timeout #{attempt}", now_ts=base_t
                    )
                    self.assertTrue(info["retrying"])
                    self.assertEqual(info["attempt"], attempt)
                    self.assertEqual(info["max_retries"], 10)
                    due = pop_due_channel_retries(conn, now_ts=info["next_retry_at"] + 1)
                    self.assertEqual(due, [(cid1, 3)])

            with sqlite3.connect(db_path) as conn:
                conn.row_factory = sqlite3.Row
                stop_info = report_channel_step_failure(
                    conn, cid1, step=3, error_message="Drive timeout #11", now_ts=base_t + 999
                )
                self.assertFalse(stop_info["retrying"])
                self.assertEqual(stop_info["attempt"], 10)

            res_err = app.routes[("GET", "/studio-api/channels/processing")]()
            row1 = next(r for r in res_err["channels"] if r["id"] == cid1)
            self.assertTrue(row1["has_error"])
            self.assertEqual(row1["status"], "error")
            self.assertEqual(row1["retry_count"], 10)

            ch1_cache = Path(tmp) / "cache" / cid1
            ch1_cache.mkdir(parents=True, exist_ok=True)
            (ch1_cache / "partial.part").write_bytes(b"12345")
            (ch1_cache / "final_clip.mp4").write_bytes(b"abcdef")

            orphan_cache = Path(tmp) / "cache" / "orphan_stuck_channel"
            orphan_cache.mkdir(parents=True, exist_ok=True)
            (orphan_cache / "stuck.tmp").write_bytes(b"999999")

            app.routes[("POST", "/studio-api/channels/{cid}/clear-cache")](cid1, {"mode": "safe"})
            self.assertFalse((ch1_cache / "partial.part").exists())
            self.assertTrue((ch1_cache / "final_clip.mp4").exists())

            app.routes[("POST", "/studio-api/channels/{cid}/clear-cache")](cid1, {"mode": "full"})
            self.assertFalse((ch1_cache / "final_clip.mp4").exists())

            mc = app.routes[("POST", "/studio-api/cache/master-clear")]()
            self.assertTrue(mc["ok"])
            self.assertFalse(orphan_cache.exists())



    def test_random_layout_mode_and_full_screen_no_facecam(self):
        from automation_engine import pick_random_layout_and_mode
        picks = [pick_random_layout_and_mode("ch_test_rand", has_facecam=True, seed=i) for i in range(12)]
        layouts_seen = {p["layout"] for p in picks}
        modes_seen = {p["publish_mode"] for p in picks}
        self.assertGreaterEqual(len(layouts_seen), 2)
        self.assertGreaterEqual(len(modes_seen), 2)
        # Consecutive picks should not repeat immediately
        for a, b in zip(picks, picks[1:]):
            self.assertNotEqual(a["layout"], b["layout"])
            self.assertNotEqual(a["publish_mode"], b["publish_mode"])

        # No facecam must route automatically to full_screen
        no_cam = pick_random_layout_and_mode("ch_test_rand", has_facecam=False)
        self.assertEqual(no_cam["layout"], "full_screen")
        self.assertFalse(no_cam["has_facecam"])


if __name__ == "__main__":
    unittest.main()
