import json
import sqlite3
import sys
import tempfile
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from automation_engine import (
    AutomationRuleError,
    assign_channel_to_pool,
    connect_drive,
    create_api_pool,
    ensure_channel_drive_tree,
    list_api_pools,
    produce_trio_for_link,
    publish_next_scheduled_slot,
    run_automation_migrations,
    trigger_channel_play,
    trigger_master_play,
)


class AutomationPipelineTests(unittest.TestCase):
    def test_unlimited_api_pools_strict_3_channel_lock(self):
        with tempfile.TemporaryDirectory() as tmp:
            conn = sqlite3.connect(Path(tmp) / 'auto.sqlite3')
            conn.row_factory = sqlite3.Row
            conn.execute("CREATE TABLE channels(id TEXT PRIMARY KEY, url TEXT, name TEXT, keywords TEXT, language TEXT, created REAL, notes TEXT, stagger_offset_min INTEGER DEFAULT 0)")
            run_automation_migrations(conn)

            p1 = create_api_pool(conn, 'API_Pool_01', 'AIza_KEY_01', max_channels=3)['pool']
            p2 = create_api_pool(conn, 'API_Pool_02', 'AIza_KEY_02', max_channels=3)['pool']

            for i in range(1, 6):
                cid = f'ch_{i}'
                conn.execute("INSERT INTO channels VALUES(?,?,?,?,?,?,?,?)", (cid, f'https://youtube.com/@c{i}', f'Channel {i}', '["gta 6"]', 'English', float(i), '', 0))
                assigned = assign_channel_to_pool(conn, cid)
                if i <= 3:
                    self.assertEqual(assigned['pool_id'], p1['id'])
                else:
                    self.assertEqual(assigned['pool_id'], p2['id'])

            conn.execute("INSERT INTO channels VALUES(?,?,?,?,?,?,?,?)", ('ch_6', 'https://youtube.com/@c6', 'Channel 6', '["roblox"]', 'English', 6.0, '', 0))
            with self.assertRaises(AutomationRuleError):
                assign_channel_to_pool(conn, 'ch_6', pool_id=p1['id'])

            pools = list_api_pools(conn)
            self.assertEqual(pools[0]['used_slots'], 3)
            self.assertTrue(pools[0]['is_full'])
            self.assertEqual(pools[1]['used_slots'], 2)
            self.assertFalse(pools[1]['is_full'])
            conn.close()

    def test_7day_round_robin_storage_dual_files_and_ordered_publish_delete(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            conn = sqlite3.connect(data_dir / 'auto.sqlite3')
            conn.row_factory = sqlite3.Row
            conn.execute("CREATE TABLE channels(id TEXT PRIMARY KEY, url TEXT, name TEXT, keywords TEXT, language TEXT, created REAL, notes TEXT, stagger_offset_min INTEGER DEFAULT 0)")
            conn.execute("CREATE TABLE used_sources(video_id TEXT PRIMARY KEY, channel_id TEXT, used_at REAL)")
            run_automation_migrations(conn)

            conn.execute("INSERT INTO channels VALUES(?,?,?,?,?,?,?,?)", ('ch_gta', 'https://youtube.com/@gta', 'Zongi GTA', '["gta 6", "funny moments"]', 'English', 1.0, '', 0))

            with self.assertRaises(AutomationRuleError):
                produce_trio_for_link(conn, data_dir, 'ch_gta', {'video_id': 'v0', 'title': 'Test', 'creator': 'Kai', 'url': 'https://youtu.be/v0', 'kind': 'live'})

            connect_drive(conn, data_dir, account_email='zinki1324@gmail.com', root_folder_name='TestDrive', connected=True)
            tree = ensure_channel_drive_tree(conn, data_dir, 'ch_gta')
            self.assertEqual(len(tree['day_folders']), 7)

            for d in range(1, 9):
                res = produce_trio_for_link(conn, data_dir, 'ch_gta', {
                    'video_id': f'vid_{d}',
                    'title': f'Epic Stream #{d}',
                    'creator': 'IShowSpeed',
                    'url': f'https://youtube.com/watch?v=vid_{d}',
                    'kind': 'live',
                })
                expected_day = ((d - 1) % 7) + 1
                self.assertEqual(res['stored_in_day'], expected_day)
                self.assertEqual([c['slot_name'] for c in res['clips']], ['first', 'second', 'third'])

            day2_dir = Path(tree['day_folders']['day 2'])
            self.assertTrue((day2_dir / 'first.mp4').exists())
            self.assertTrue((day2_dir / 'first.json').exists())
            meta1 = json.loads((day2_dir / 'first.json').read_text(encoding='utf-8'))
            self.assertIn('#Shorts', meta1['title'])
            self.assertGreaterEqual(len(meta1['hashtags']), 2)
            self.assertTrue(len(meta1['keywords']) >= 3)

            pub1 = publish_next_scheduled_slot(conn, 'ch_gta', uploader_fn=lambda p: {'youtube_video_id': 'yt_ok_1'})
            self.assertEqual(pub1['action'], 'published_and_deleted')
            self.assertEqual(pub1['day_number'], 1)
            self.assertEqual(pub1['slot_name'], 'first')
            day1_dir = Path(tree['day_folders']['day 1'])
            self.assertFalse((day1_dir / 'first.mp4').exists())
            self.assertFalse((day1_dir / 'first.json').exists())
            self.assertTrue((day1_dir / 'second.mp4').exists())

            pub2_fail = publish_next_scheduled_slot(conn, 'ch_gta', uploader_fn=lambda p: (_ for _ in ()).throw(RuntimeError('Network down')))
            self.assertEqual(pub2_fail['action'], 'retry_scheduled')
            self.assertTrue(pub2_fail['files_preserved_in_drive'])
            self.assertEqual(pub2_fail['retry_in_minutes'], 15)
            self.assertTrue((day1_dir / 'second.mp4').exists())
            conn.close()

    def test_discovery_recency_live_first_and_duplicate_guard(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            conn = sqlite3.connect(data_dir / 'auto.sqlite3')
            conn.row_factory = sqlite3.Row
            conn.execute("CREATE TABLE channels(id TEXT PRIMARY KEY, url TEXT, name TEXT, keywords TEXT, language TEXT, created REAL, notes TEXT, stagger_offset_min INTEGER DEFAULT 0)")
            conn.execute("CREATE TABLE used_sources(video_id TEXT PRIMARY KEY, channel_id TEXT, used_at REAL)")
            run_automation_migrations(conn)
            conn.execute("INSERT INTO channels VALUES(?,?,?,?,?,?,?,?)", ('ch_1', 'https://youtube.com/@c1', 'Ch 1', '["minecraft"]', 'English', 1.0, '', 0))
            connect_drive(conn, data_dir, connected=True)

            def fake_search(kw, live, after_iso):
                if live and after_iso:
                    return [
                        {'video_id': 'live_recent_1', 'title': 'Live Now', 'creator': 'Dream', 'url': 'https://youtu.be/live_recent_1', 'kind': 'live', 'subscribers': 30_000_000},
                    ]
                if not live and after_iso:
                    return [
                        {'video_id': 'vid_recent_1', 'title': 'Recent Vid', 'creator': 'Techno', 'url': 'https://youtu.be/vid_recent_1', 'kind': 'video', 'subscribers': 15_000_000},
                    ]
                return []

            r1 = trigger_channel_play(conn, data_dir, 'ch_1', link_count=1, search_fn=fake_search)
            self.assertEqual(r1['batches'][0]['source']['video_id'], 'live_recent_1')

            r2 = trigger_channel_play(conn, data_dir, 'ch_1', link_count=1, search_fn=fake_search)
            self.assertEqual(r2['batches'][0]['source']['video_id'], 'vid_recent_1')
            conn.close()

    def test_studio_api_endpoints_end_to_end(self):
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

            pool_res = app.routes[('POST', '/studio-api/api-pools')]({'name': 'Pool_A', 'youtube_api_key': 'AIzaTestKey123', 'max_channels': 3})
            self.assertTrue(pool_res['ok'])
            self.assertEqual(pool_res['pool']['max_channels'], 3)

            drv = app.routes[('POST', '/studio-api/drive/connect')]({'account_email': 'zinki1324@gmail.com', 'root_folder_name': 'ZongiDrive'})
            self.assertTrue(drv['connected'])

            ch = app.routes[('POST', '/studio-api/channels')]({'url': 'https://www.youtube.com/@zongi_play', 'name': 'Zongi Play', 'keywords': ['roblox', 'funny']})
            self.assertTrue(ch['ok'])

            play = app.routes[('POST', '/studio-api/channels/{cid}/play')](ch['id'], {'link_count': 1, 'manual_links': ['https://www.youtube.com/watch?v=abc999xyz']})
            self.assertEqual(play['total_videos_created'], 3)

            days = app.routes[('GET', '/studio-api/channels/{cid}/drive-days')](ch['id'])
            self.assertEqual(days['storage_day_pointer'], 2)
            self.assertEqual(days['days'][0]['count'], 3)


if __name__ == '__main__':
    unittest.main()
