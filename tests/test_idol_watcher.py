import datetime as dt
import sqlite3
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from automation_engine import (
    add_idol_watcher,
    connect_drive,
    filter_idol_gaming_candidates,
    poll_idol_watcher_once,
    run_automation_migrations,
    run_background_automation_tick,
)


class IdolWatcherTests(unittest.TestCase):
    def test_live_game_and_recently_uploading_filter(self):
        now = time.time()
        recent_iso = dt.datetime.fromtimestamp(now - 3600 * 5, tz=dt.timezone.utc).isoformat()
        recent_iso_2 = dt.datetime.fromtimestamp(now - 3600 * 12, tz=dt.timezone.utc).isoformat()
        old_iso = dt.datetime.fromtimestamp(now - 86400 * 14, tz=dt.timezone.utc).isoformat()

        items = [
            # 1. Active unfinished live stream -> must wait until stream finishes
            {
                'video_id': 'live_ongoing',
                'title': 'Live Now GTA 6',
                'category_id': '20',
                'published': recent_iso,
                'is_live_stream': True,
                'actual_start_time': recent_iso,
                'actual_end_time': '',
                'duration_sec': 0,
            },
            # 2. Finished recent Live Game -> priority #1
            {
                'video_id': 'live_game_done',
                'title': '3 Hour GTA 6 RP Stream',
                'category_id': '20',
                'published': recent_iso_2,
                'is_live_stream': True,
                'actual_start_time': recent_iso_2,
                'actual_end_time': recent_iso,
                'duration_sec': 10800,
            },
            # 3. Recent regular Gaming upload -> priority #2
            {
                'video_id': 'recent_game_vid',
                'title': 'Insane Roblox Clutch',
                'category_id': '20',
                'published': recent_iso,
                'is_live_stream': False,
                'duration_sec': 720,
            },
            # 4. Non-gaming Just Chatting live stream -> rejected
            {
                'video_id': 'irl_stream',
                'title': 'IRL Podcast Talk',
                'category_id': '22',
                'published': recent_iso,
                'is_live_stream': True,
                'actual_start_time': recent_iso_2,
                'actual_end_time': recent_iso,
                'duration_sec': 5400,
            },
            # 5. Old 14-day archive stream -> rejected by 7-day recency filter
            {
                'video_id': 'old_archive_stream',
                'title': 'Old Minecraft Stream',
                'category_id': '20',
                'published': old_iso,
                'is_live_stream': True,
                'actual_start_time': old_iso,
                'actual_end_time': old_iso,
                'duration_sec': 7200,
            },
            # 6. Short < 180s -> rejected
            {
                'video_id': 'short_clip',
                'title': 'Quick Clip #Shorts',
                'category_id': '20',
                'published': recent_iso,
                'is_live_stream': False,
                'duration_sec': 45,
            },
        ]

        picked_both, notes = filter_idol_gaming_candidates(
            items, used_ids=set(), watch_mode='live_game_and_recent_uploads', recency_days=7, now_ts=now
        )
        self.assertEqual([x['video_id'] for x in picked_both], ['live_game_done', 'recent_game_vid'])
        self.assertTrue(any('Waiting for live stream' in n for n in notes))

        picked_live_only, _ = filter_idol_gaming_candidates(
            items, used_ids=set(), watch_mode='live_game_only', recency_days=7, now_ts=now
        )
        self.assertEqual([x['video_id'] for x in picked_live_only], ['live_game_done'])

    def test_background_tick_clips_new_idol_streams_and_skips_duplicates(self):
        with tempfile.TemporaryDirectory() as tmp:
            data_dir = Path(tmp)
            conn = sqlite3.connect(data_dir / 'auto.sqlite3')
            conn.row_factory = sqlite3.Row
            conn.execute("CREATE TABLE channels(id TEXT PRIMARY KEY, url TEXT, name TEXT, keywords TEXT, language TEXT, created REAL, notes TEXT, stagger_offset_min INTEGER DEFAULT 0)")
            conn.execute("CREATE TABLE used_sources(video_id TEXT PRIMARY KEY, channel_id TEXT, used_at REAL)")
            run_automation_migrations(conn)
            conn.execute("INSERT INTO channels VALUES(?,?,?,?,?,?,?,?)", ('ch_main', 'https://youtube.com/@main', 'Main Gaming', '["gta 6"]', 'English', 1.0, '', 0))
            connect_drive(conn, data_dir, connected=True)

            w = add_idol_watcher(
                conn,
                channel_id='ch_main',
                idol_url='https://www.youtube.com/@IShowSpeed',
                watch_mode='live_game_and_recent_uploads',
                recency_days=7,
                resolve_fn=lambda u: {'idol_yt_channel_id': 'UC_SPEED', 'uploads_playlist_id': 'UU_SPEED', 'idol_name': 'IShowSpeed'},
            )

            now_iso = dt.datetime.now(dt.timezone.utc).isoformat()
            fake_feed = [
                {
                    'video_id': 'speed_live_01',
                    'title': 'IShowSpeed Live Gaming',
                    'creator': 'IShowSpeed',
                    'category_id': '20',
                    'published': now_iso,
                    'is_live_stream': True,
                    'actual_start_time': now_iso,
                    'actual_end_time': now_iso,
                    'duration_sec': 5400,
                    'url': 'https://www.youtube.com/watch?v=speed_live_01',
                }
            ]

            tick1 = run_background_automation_tick(conn, data_dir, fetch_fn=lambda _: fake_feed)
            self.assertEqual(tick1['clipped'], 3)

            # Second background tick sees the same stream -> 0 new clips (no duplicates)
            tick2 = run_background_automation_tick(conn, data_dir, fetch_fn=lambda _: fake_feed)
            self.assertEqual(tick2['clipped'], 0)
            conn.close()



    def test_studio_api_idol_watcher_routes_and_channel_add_with_idol(self):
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

            # Create channel with idol_url directly
            ch = app.routes[('POST', '/studio-api/channels')]({
                'url': 'https://www.youtube.com/@my_gaming_clips',
                'name': 'My Gaming Clips',
                'keywords': ['gta 6', 'roblox'],
                'idol_url': 'https://www.youtube.com/@IShowSpeed',
                'idol_watch_mode': 'live_game_and_recent_uploads',
            })
            self.assertTrue(ch['ok'])
            self.assertIsNotNone(ch['idol_watcher'])
            self.assertEqual(ch['idol_watcher']['idol_url'], 'https://www.youtube.com/@IShowSpeed')

            # Add second idol watcher via dedicated POST endpoint
            w2 = app.routes[('POST', '/studio-api/channels/{cid}/idol-watchers')](ch['id'], {
                'idol_url': 'https://www.youtube.com/@KaiCenat',
                'watch_mode': 'live_game_only',
                'recency_days': 3,
            })
            self.assertTrue(w2['ok'])

            # Global GET /studio-api/idol-watchers returns both watchers with channel_name
            all_w = app.routes[('GET', '/studio-api/idol-watchers')]()
            self.assertEqual(len(all_w['watchers']), 2)
            self.assertEqual(all_w['watchers'][0]['channel_name'], 'My Gaming Clips')

            # Channel list reflects idol_watchers_count == 2
            ch_list = app.routes[('GET', '/studio-api/channels')]()
            self.assertEqual(ch_list['channels'][0]['idol_watchers_count'], 2)


if __name__ == '__main__':
    unittest.main()
