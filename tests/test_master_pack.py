import sqlite3
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

try:
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    HAS_FASTAPI = True
except ImportError:
    HAS_FASTAPI = False

from layouts import MASTER_ACTIVE_IDS, geometry, master_pack_layouts, render_graph
from captions import MASTER_SUBTITLE_STYLES, STYLE_NAMES, STYLES
from styling import plan_phase3_sfx
from clipping_master_pack.tools.validate_pack import validate
from clipping_master_pack.tools.pick_combo import make_batch
from clipping_master_pack.tools.usa_schedule_engine import (
    REVIEW_CHECK_KEYS,
    approve_queue_item,
    create_channel,
    enqueue_clip_slot,
    queue_dry_run,
    run_usa_schedule_migrations,
    update_review_checks,
)


class MasterPackIntegrationTests(unittest.TestCase):
    def test_validate_pack_zero_errors_and_warnings(self):
        errors, warnings = validate(ROOT / 'clipping_master_pack')
        self.assertEqual(errors, [])
        self.assertEqual(warnings, [])

    def test_three_active_layouts_only(self):
        self.assertEqual(MASTER_ACTIVE_IDS, ('split_50', 'game_big', 'cam_bottom'))
        items = master_pack_layouts()
        self.assertEqual([x['id'] for x in items], ['split_50', 'game_big', 'cam_bottom'])
        for lid in MASTER_ACTIVE_IDS:
            spec = geometry(lid)
            self.assertEqual(spec['mode'], 'layers')
            self.assertEqual(len(spec['layers']), 2)
            graph = render_graph(lid, [(10, 10, 200, 200), (300, 100, 800, 600)])
            self.assertIn('[base]', graph)

    def test_eleven_master_subtitle_styles_loaded(self):
        self.assertEqual(len(MASTER_SUBTITLE_STYLES), 11)
        for sid in MASTER_SUBTITLE_STYLES:
            self.assertIn(sid, STYLES)
            self.assertIn(sid, STYLE_NAMES)

    def test_pick_combo_and_phase3_plan(self):
        for seed in range(1, 51):
            recipes, ok = make_batch(3, preset_name='gaming_clip', seed=seed)
            self.assertTrue(ok)
            self.assertEqual(len(recipes), 3)
        p3 = plan_phase3_sfx('gaming_clip', duration_sec=32.0, seed=7)
        self.assertTrue(p3['batch_ok'])
        self.assertEqual(p3['phase3']['loudness']['target_lufs'], -14.0)

    def test_usa_schedule_engine_sqlite_flow(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = sqlite3.connect(Path(tmp) / 'test.sqlite3')
            conn.row_factory = sqlite3.Row
            run_usa_schedule_migrations(conn)
            c1 = create_channel(conn, 'ch1', 'Zongi One')
            c2 = create_channel(conn, 'ch2', 'Zongi Two')
            self.assertEqual(c1['stagger_offset_min'], 0)
            self.assertEqual(c2['stagger_offset_min'], 10)
            q = enqueue_clip_slot(conn, 'q1', 'ch2', 1, 0, '2026-12-04', 'clip1', 'src1', title='GTA 6 Stunt')
            self.assertEqual(q['slot_label'], 'Day_01/First')
            self.assertIn('08:40:00', q['scheduled_local'])
            update_review_checks(conn, 'ch2', 'q1', {k: True for k in REVIEW_CHECK_KEYS})
            app_item = approve_queue_item(conn, 'ch2', 'q1')
            self.assertEqual(app_item['review_state'], 'approved')
            dry = queue_dry_run(conn, 'ch2', 'q1', manifest_dir=Path(tmp) / 'manifests')
            self.assertEqual(dry['publish_status'], 'dry_run_ready')
            conn.close()

    @unittest.skipUnless(HAS_FASTAPI, 'fastapi not installed')
    def test_studio_api_usa_queue_endpoints(self):
        from studio_api import attach_studio
        with tempfile.TemporaryDirectory() as tmp:
            app = FastAPI()
            attach_studio(app, tmp)
            client = TestClient(app)
            c1 = client.post('/studio-api/channels', json={
                'url': 'https://www.youtube.com/@zongi_one',
                'name': 'Zongi One',
                'keywords': ['gta 6', 'roblox'],
            }).json()
            c2 = client.post('/studio-api/channels', json={
                'url': 'https://www.youtube.com/@zongi_two',
                'name': 'Zongi Two',
                'keywords': ['minecraft'],
            }).json()
            self.assertEqual(c1['stagger_offset_min'], 0)
            self.assertEqual(c2['stagger_offset_min'], 10)
            q = client.post(f"/studio-api/channels/{c2['id']}/queue", json={
                'day_index': 1,
                'slot_index': 0,
                'slot_date': '2026-12-04',
                'clip_id': 'clip_001',
                'source_video_id': 'vid_abc123',
                'title': 'GTA 6 Viral Clip',
            }).json()
            self.assertEqual(q['slot_label'], 'Day_01/First')
            self.assertEqual(client.post(f"/studio-api/channels/{c2['id']}/queue/{q['id']}/approve").status_code, 400)
            client.post(f"/studio-api/channels/{c2['id']}/queue/{q['id']}/review", json={'checks': {k: True for k in REVIEW_CHECK_KEYS}})
            self.assertEqual(client.post(f"/studio-api/channels/{c2['id']}/queue/{q['id']}/approve").status_code, 200)
            dry = client.post(f"/studio-api/channels/{c2['id']}/queue/{q['id']}/dry-run").json()
            self.assertEqual(dry['publish_status'], 'dry_run_ready')


if __name__ == '__main__':
    unittest.main()
