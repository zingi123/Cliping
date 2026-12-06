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
        self.assertEqual(p3['phase3']['target_lufs'], -14.0)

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
            self.assertIn('12:10:00', q['scheduled_local'])
            update_review_checks(conn, 'ch2', 'q1', {k: True for k in REVIEW_CHECK_KEYS})
            app_item = approve_queue_item(conn, 'ch2', 'q1')
            self.assertEqual(app_item['review_state'], 'approved')
            dry = queue_dry_run(conn, 'ch2', 'q1', manifest_dir=Path(tmp) / 'manifests')
            self.assertEqual(dry['item']['publish_status'], 'blocked_needs_setup')
            conn.close()

    @unittest.skipUnless(HAS_FASTAPI, 'fastapi not installed')
    def test_studio_api_usa_queue_endpoints(self):
        import gc
        import os
        from studio_api import attach_studio
        prev_bg = os.environ.get('AUTOCLIP_DISABLE_BG_THREAD')
        os.environ['AUTOCLIP_DISABLE_BG_THREAD'] = '1'
        try:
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
                self.assertEqual(dry['item']['publish_status'], 'blocked_needs_setup')
                self.assertFalse(dry['uploaded'])
                client.close()
                gc.collect()
        finally:
            if prev_bg is None:
                os.environ.pop('AUTOCLIP_DISABLE_BG_THREAD', None)
            else:
                os.environ['AUTOCLIP_DISABLE_BG_THREAD'] = prev_bg



    def test_twenty_six_meme_assets_and_filter_wiring(self):
        from clipping_master_pack.tools.phase3_sfx_mix_effects import resolve_meme_assets
        from zongi_clip_mixer import apply_video_effects_filter
        info = resolve_meme_assets(ROOT / 'clipping_master_pack')
        self.assertEqual(len(info['all']), 26)
        self.assertEqual(info['missing'], [])
        snip, out_lbl = apply_video_effects_filter(
            '[vass]', 1080, 1920, 30.0,
            [{'type': 'meme_insert', 'at_sec': 12.0, 'dur_sec': 0.9, 'meme_asset': str(info['all'][0])}],
        )
        self.assertIn('overlay=', snip)
        self.assertEqual(out_lbl, '[vfx0]')



    def test_legacy_schedule_created_not_null_column_compatibility(self):
        from automation_engine import run_automation_migrations
        with tempfile.TemporaryDirectory() as tmp:
            conn = sqlite3.connect(Path(tmp) / 'legacy.sqlite3')
            conn.row_factory = sqlite3.Row
            conn.executescript("""
                CREATE TABLE channels(id TEXT PRIMARY KEY,url TEXT NOT NULL,name TEXT NOT NULL,keywords TEXT NOT NULL,language TEXT DEFAULT 'English',created REAL NOT NULL,notes TEXT DEFAULT '');
                CREATE TABLE schedule(id TEXT PRIMARY KEY,channel_id TEXT,day INTEGER DEFAULT 1,slot INTEGER DEFAULT 1,title TEXT DEFAULT '',description TEXT DEFAULT '',status TEXT DEFAULT 'planned',created REAL NOT NULL);
            """)
            run_automation_migrations(conn)
            conn.execute("INSERT INTO channels(id,url,name,keywords,created,stagger_offset_min) VALUES('ch_leg','https://youtube.com/@CrimePixel','CrimePixel','[\"GTA6\"]',1.0,0)")
            conn.execute("INSERT INTO channel_preferences(channel_id, timezone) VALUES('ch_leg', 'America/New_York')")
            q = enqueue_clip_slot(conn, 'q_leg_1', 'ch_leg', 1, 0, '2026-12-05', 'clip_leg_1', 'src_leg_1', title='GTA 6 Chaos')
            self.assertEqual(q['slot_label'], 'Day_01/First')
            conn.close()

    def test_live_pipeline_status_points_percent_and_seconds(self):
        import types
        if 'fastapi' not in sys.modules:
            fake_fa = types.ModuleType('fastapi')
            class _HTTPException(Exception):
                def __init__(self, status_code=400, detail=''):
                    self.status_code = status_code
                    self.detail = detail
                    super().__init__(detail)
            fake_fa.HTTPException = _HTTPException
            sys.modules['fastapi'] = fake_fa

        from studio_api import attach_studio

        class MiniRouter:
            def __init__(self):
                self.routes = {}
            def _reg(self, method, path):
                def dec(fn):
                    self.routes[(method, path)] = fn
                    return fn
                return dec
            def get(self, p): return self._reg('GET', p)
            def post(self, p): return self._reg('POST', p)
            def put(self, p): return self._reg('PUT', p)
            def delete(self, p): return self._reg('DELETE', p)

        with tempfile.TemporaryDirectory() as tmp:
            app = MiniRouter()
            attach_studio(app, tmp)

            st_idle = app.routes[('GET', '/studio-api/pipeline/live-status')]()
            self.assertFalse(st_idle['active'])
            self.assertEqual(st_idle['progress_percent'], 0)

            app.routes[('POST', '/studio-api/drive/connect')]({'account_email': 'zinki1324@gmail.com', 'root_folder_name': 'CrimePixelDrive'})
            ch = app.routes[('POST', '/studio-api/channels')]({'url': 'https://www.youtube.com/@CrimePixel', 'name': 'CrimePixel', 'keywords': ['GTA 6']})
            app.routes[('POST', '/studio-api/channels/{cid}/play')](ch['id'], {'link_count': 1, 'manual_links': ['https://www.youtube.com/watch?v=gta6live001']})

            st_done = app.routes[('GET', '/studio-api/pipeline/live-status')]()
            self.assertFalse(st_done['active'])
            self.assertEqual(st_done['stage'], 'completed')
            self.assertEqual(st_done['current_point'], 5)
            self.assertEqual(st_done['progress_percent'], 100)
            self.assertGreaterEqual(st_done['elapsed_seconds'], 0.0)
            self.assertIn('01', st_done['stage_timings'])
            self.assertIn('02', st_done['stage_timings'])
            self.assertIn('05', st_done['stage_timings'])


if __name__ == '__main__':
    unittest.main()
