#!/usr/bin/env python3
import json
import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

TOOLS_DIR = Path(__file__).resolve().parent
sys.path.insert(0, str(TOOLS_DIR))

import usa_schedule_engine as use


class TestUsaScheduleEngine(unittest.TestCase):
    def setUp(self):
        self.conn = sqlite3.connect(":memory:")
        use.run_usa_schedule_migrations(self.conn, start_version=1)
        self.tmp = tempfile.TemporaryDirectory()
        self.manifest_dir = Path(self.tmp.name)

    def tearDown(self):
        self.conn.close()
        self.tmp.cleanup()

    def test_offsets_lap_wrap_and_delete_preservation(self):
        created = []
        for idx in range(1, 8):
            ch = use.create_channel(self.conn, f"ch_{idx}", f"Channel {idx}", timezone="America/New_York")
            created.append(ch)

        # Channels 1..6 get 0, 10, 20, 30, 40, 50; Channel 7 wraps to 0 with warning
        self.assertEqual([c["stagger_offset_min"] for c in created[:6]], [0, 10, 20, 30, 40, 50])
        self.assertEqual(len(set(c["stagger_offset_min"] for c in created[:6])), 6)
        self.assertEqual(created[6]["stagger_offset_min"], 0)
        self.assertIsNotNone(created[6]["warning"])

        # Delete channel 2 (offset 10); other channels must keep their offsets; new channel reclaims 10
        use.delete_channel(self.conn, "ch_2")
        remaining = dict(self.conn.execute("SELECT id, stagger_offset_min FROM channels").fetchall())
        self.assertEqual(remaining["ch_1"], 0)
        self.assertEqual(remaining["ch_3"], 20)
        self.assertEqual(remaining["ch_4"], 30)
        self.assertEqual(remaining["ch_5"], 40)
        self.assertEqual(remaining["ch_6"], 50)

        ch_new = use.create_channel(self.conn, "ch_replacement", "Replacement")
        self.assertEqual(ch_new["stagger_offset_min"], 10)

    def test_wrap_shift_minutes_lap2(self):
        use.update_schedule_settings(self.conn, {"wrap_shift_minutes": 5})
        offsets = []
        for idx in range(1, 10):
            ch = use.create_channel(self.conn, f"c_{idx}", f"Ch {idx}")
            offsets.append(ch["stagger_offset_min"])
        self.assertEqual(offsets[:6], [0, 10, 20, 30, 40, 50])
        self.assertEqual(offsets[6:9], [5, 15, 25])

    def test_dst_utc_conversion_with_zoneinfo_and_tzdata(self):
        # US Eastern DST starts 2027-03-14 (EST -05:00 -> EDT -04:00) and ends 2027-11-07 (EDT -04:00 -> EST -05:00)
        loc_winter, utc_winter = use.compute_usa_slot_timestamps("2027-03-13", "12:00", 10, "America/New_York")
        self.assertTrue(loc_winter.endswith("-05:00"))
        self.assertIn("17:10:00+00:00", utc_winter)

        loc_spring, utc_spring = use.compute_usa_slot_timestamps("2027-03-15", "12:00", 10, "America/New_York")
        self.assertTrue(loc_spring.endswith("-04:00"))
        self.assertIn("16:10:00+00:00", utc_spring)

        loc_fall_before, utc_fall_before = use.compute_usa_slot_timestamps("2027-11-06", "12:00", 20, "America/New_York")
        self.assertTrue(loc_fall_before.endswith("-04:00"))
        self.assertIn("16:20:00+00:00", utc_fall_before)

        loc_fall_after, utc_fall_after = use.compute_usa_slot_timestamps("2027-11-08", "12:00", 20, "America/New_York")
        self.assertTrue(loc_fall_after.endswith("-05:00"))
        self.assertIn("17:20:00+00:00", utc_fall_after)

    def test_ordering_volume_review_gate_dry_run_and_channel_delete(self):
        use.create_channel(self.conn, "main_ch", "Main Gaming", timezone="America/New_York")
        use.create_channel(self.conn, "alt_ch", "Alt Gaming", timezone="America/New_York")

        # Slot 1 on main_ch
        use.enqueue_clip_slot(self.conn, "q1", "main_ch", 1, 0, "2027-04-01", "clip_1", "live_A", title="Insane clutch")

        # Same source in consecutive slot rejected
        with self.assertRaises(use.ScheduleRuleError):
            use.enqueue_clip_slot(self.conn, "q2_bad", "main_ch", 1, 1, "2027-04-01", "clip_2", "live_A")

        # Different source in slot 2 succeeds
        use.enqueue_clip_slot(self.conn, "q2", "main_ch", 1, 1, "2027-04-01", "clip_2", "live_B", title="Funny fail")

        # Same clip on second channel blocked
        with self.assertRaises(use.ScheduleRuleError):
            use.enqueue_clip_slot(self.conn, "q_dup", "alt_ch", 1, 0, "2027-04-01", "clip_1", "live_C")

        # 3rd clip on same day blocked until volume_unlocked=True
        with self.assertRaises(use.ScheduleRuleError):
            use.enqueue_clip_slot(self.conn, "q3_blocked", "main_ch", 1, 2, "2027-04-01", "clip_3", "live_C")

        use.set_channel_volume_unlocked(self.conn, "main_ch", True)
        use.enqueue_clip_slot(self.conn, "q3", "main_ch", 1, 2, "2027-04-01", "clip_3", "live_C")

        # Queued requires approved (all 7 checks)
        with self.assertRaises(use.ScheduleRuleError):
            use.queue_dry_run(self.conn, "main_ch", "q1", self.manifest_dir)

        partial_checks = {k: True for k in use.REVIEW_CHECK_KEYS[:-1]}
        use.update_review_checks(self.conn, "main_ch", "q1", partial_checks)
        with self.assertRaises(use.ScheduleRuleError):
            use.approve_queue_item(self.conn, "main_ch", "q1")

        full_checks = {k: True for k in use.REVIEW_CHECK_KEYS}
        use.update_review_checks(self.conn, "main_ch", "q1", full_checks)
        approved = use.approve_queue_item(self.conn, "main_ch", "q1")
        self.assertEqual(approved["review_state"], "approved")

        res = use.queue_dry_run(self.conn, "main_ch", "q1", self.manifest_dir)
        self.assertEqual(res["item"]["review_state"], "queued")
        self.assertFalse(res["uploaded"])
        self.assertTrue(Path(res["manifest_path"]).exists())

        # Deleting alt_ch removes only alt_ch queue, leaving main_ch intact
        use.enqueue_clip_slot(self.conn, "alt_q1", "alt_ch", 1, 0, "2027-04-01", "clip_99", "live_Z")
        use.delete_channel(self.conn, "alt_ch")
        self.assertEqual(len(use.list_channel_queue(self.conn, "main_ch")), 3)


if __name__ == "__main__":
    unittest.main()
