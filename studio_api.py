"""Persistent local workspace APIs for AutoClipping Studio + USA Schedule Engine.
External Google/YouTube credentials are optional and never faked.
"""
import os, sqlite3, json, time, uuid, urllib.parse, urllib.request
import datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import HTTPException

from clipping_master_pack.tools.usa_schedule_engine import (
    DEFAULT_SLOT_TIMES,
    REVIEW_CHECK_KEYS,
    ScheduleRuleError,
    approve_queue_item,
    compute_next_channel_offset,
    enqueue_clip_slot,
    get_schedule_settings,
    list_channel_queue,
    queue_dry_run,
    run_usa_schedule_migrations,
    set_channel_offset,
    set_channel_volume_unlocked,
    update_review_checks,
    update_schedule_settings,
)


def attach_studio(app, data_dir):
    db = Path(data_dir) / 'studio.sqlite3'
    manifest_dir = Path(data_dir) / 'dry_run_manifests'

    def conn():
        c = sqlite3.connect(db)
        c.row_factory = sqlite3.Row
        return c

    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS channels(id TEXT PRIMARY KEY,url TEXT NOT NULL,name TEXT NOT NULL,keywords TEXT NOT NULL,language TEXT DEFAULT 'English',created REAL NOT NULL,notes TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS styles(id TEXT PRIMARY KEY,channel_id TEXT,name TEXT NOT NULL,config TEXT NOT NULL,created REAL NOT NULL,FOREIGN KEY(channel_id) REFERENCES channels(id));
        CREATE TABLE IF NOT EXISTS discovery(id TEXT PRIMARY KEY,channel_id TEXT,topic TEXT,creator TEXT,video_id TEXT,title TEXT,url TEXT,kind TEXT,created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS used_sources(video_id TEXT PRIMARY KEY,channel_id TEXT,used_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS schedule(id TEXT PRIMARY KEY,channel_id TEXT,day INTEGER DEFAULT 1,slot INTEGER DEFAULT 1,title TEXT DEFAULT '',description TEXT DEFAULT '',status TEXT DEFAULT 'planned',created REAL NOT NULL DEFAULT 0);
        """)
        last_ver = 0
        has_mig = c.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='schema_migrations'").fetchone()
        if has_mig:
            last_ver = c.execute("SELECT COALESCE(MAX(version), 0) FROM schema_migrations").fetchone()[0]
        run_usa_schedule_migrations(c, start_version=last_ver + 1)

        existing_sched_cols = {r[1] for r in c.execute("PRAGMA table_info(schedule)").fetchall()}
        extra_sched_cols = {
            "day_label": "TEXT NOT NULL DEFAULT 'Day_01'",
            "slot_label": "TEXT NOT NULL DEFAULT 'Day_01/First'",
            "slot_date": "TEXT NOT NULL DEFAULT ''",
            "clip_id": "TEXT NOT NULL DEFAULT ''",
            "hashtags": "TEXT NOT NULL DEFAULT ''",
            "srt_lang": "TEXT NOT NULL DEFAULT 'en'",
            "srt_background_box": "INTEGER NOT NULL DEFAULT 0",
            "publish_status": "TEXT NOT NULL DEFAULT 'blocked_needs_setup'",
            "created_at": "TEXT NOT NULL DEFAULT ''",
        }
        for col, ddl in extra_sched_cols.items():
            if col not in existing_sched_cols:
                c.execute(f"ALTER TABLE schedule ADD COLUMN {col} {ddl}")
        c.commit()

    def rows(q, args=()):
        with conn() as c:
            return [dict(x) for x in c.execute(q, args).fetchall()]

    def one(q, args=()):
        with conn() as c:
            r = c.execute(q, args).fetchone()
            return dict(r) if r else None

    def yt_search(query, live=False, max_results=15):
        key = os.getenv('YOUTUBE_API_KEY', '').strip()
        if not key:
            raise HTTPException(424, 'Set YOUTUBE_API_KEY in your environment to enable real YouTube discovery.')
        params = {'part': 'snippet', 'q': query, 'type': 'video', 'maxResults': max_results, 'key': key, 'order': 'viewCount'}
        if live:
            params['eventType'] = 'live'
        url = 'https://www.googleapis.com/youtube/v3/search?' + urllib.parse.urlencode(params)
        try:
            with urllib.request.urlopen(url, timeout=18) as r:
                payload = json.loads(r.read().decode())
        except Exception as e:
            raise HTTPException(502, 'YouTube search failed: ' + str(e)[:180])
        out = []
        channel_ids = []
        for x in payload.get('items', []):
            sn = x.get('snippet', {})
            vid = x.get('id', {}).get('videoId')
            if not vid:
                continue
            channel_id = sn.get('channelId', '')
            if channel_id:
                channel_ids.append(channel_id)
            out.append({
                'video_id': vid,
                'title': sn.get('title', ''),
                'creator': sn.get('channelTitle', ''),
                'channel_id': channel_id,
                'published': sn.get('publishedAt', ''),
                'thumbnail': (sn.get('thumbnails', {}).get('high') or sn.get('thumbnails', {}).get('medium') or {}).get('url', ''),
                'url': 'https://www.youtube.com/watch?v=' + vid,
                'kind': 'live' if live else 'video',
                'subscribers': None,
            })
        if channel_ids:
            try:
                cp = {'part': 'statistics', 'id': ','.join(sorted(set(channel_ids))[:50]), 'key': key}
                with urllib.request.urlopen('https://www.googleapis.com/youtube/v3/channels?' + urllib.parse.urlencode(cp), timeout=15) as r:
                    cdata = json.loads(r.read().decode())
                counts = {x['id']: int(x.get('statistics', {}).get('subscriberCount', 0)) for x in cdata.get('items', [])}
                for item in out:
                    item['subscribers'] = counts.get(item['channel_id'])
                out.sort(key=lambda x: x.get('subscribers') or 0, reverse=True)
            except Exception:
                pass
        return out

    @app.get('/studio-api/config')
    def studio_config():
        has_yt_key = bool(os.getenv('YOUTUBE_API_KEY', '').strip())
        has_oauth = bool(os.getenv('GOOGLE_CLIENT_ID', '').strip() and os.getenv('GOOGLE_CLIENT_SECRET', '').strip())
        return {
            'youtube_search': has_yt_key,
            'google_drive': has_oauth,
            'youtube_oauth': has_oauth,
            'engine': 'existing',
            'review_check_keys': REVIEW_CHECK_KEYS,
            'needs_setup': {
                'youtube_api_key_configured': has_yt_key,
                'oauth_client_configured': has_oauth,
                'publish_enabled': False,
                'publish_button_label': 'Needs setup',
                'scopes': [
                    'https://www.googleapis.com/auth/drive.file',
                    'https://www.googleapis.com/auth/youtube.upload',
                ],
            },
        }

    @app.get('/studio-api/channels')
    def channel_list():
        out = rows('SELECT * FROM channels ORDER BY created DESC')
        for x in out:
            x['keywords'] = json.loads(x['keywords'])
            x['styles_count'] = one('SELECT COUNT(*) n FROM styles WHERE channel_id=?', (x['id'],))['n']
            x['used_count'] = one('SELECT COUNT(*) n FROM used_sources WHERE channel_id=?', (x['id'],))['n']
            prefs = one('SELECT timezone, volume_unlocked, slots_per_day, slot_times_json FROM channel_preferences WHERE channel_id=?', (x['id'],))
            x['timezone'] = prefs['timezone'] if prefs else 'America/New_York'
            x['volume_unlocked'] = bool(prefs['volume_unlocked']) if prefs else False
            x['stagger_offset_min'] = int(x.get('stagger_offset_min') or 0)
        return {'channels': out}

    @app.post('/studio-api/channels')
    def channel_add(b: dict):
        url = str(b.get('url', '')).strip()
        kws = b.get('keywords') or []
        if not ('youtube.com/' in url or 'youtu.be/' in url):
            raise HTTPException(400, 'Enter a valid YouTube channel URL.')
        if isinstance(kws, str):
            kws = [x.strip() for x in kws.split(',') if x.strip()]
        if not kws:
            raise HTTPException(400, 'Add at least one content keyword.')
        tz_name = str(b.get('timezone') or 'America/New_York').strip()
        try:
            ZoneInfo(tz_name)
        except ZoneInfoNotFoundError as exc:
            raise HTTPException(400, f"Unknown IANA timezone '{tz_name}': {exc}")
        cid = uuid.uuid4().hex[:16]
        name = (str(b.get('name') or '').strip() or url.rstrip('/').split('/')[-1])
        with conn() as c:
            offset, warning = compute_next_channel_offset(c)
            c.execute(
                'INSERT INTO channels(id,url,name,keywords,language,created,notes,stagger_offset_min) VALUES(?,?,?,?,?,?,?,?)',
                (cid, url, name, json.dumps(kws), b.get('language', 'English'), time.time(), str(b.get('notes', '')), offset),
            )
            c.execute(
                'INSERT OR REPLACE INTO channel_preferences(channel_id,timezone,volume_unlocked,slots_per_day,slot_times_json) VALUES(?,?,?,?,?)',
                (cid, tz_name, 1 if b.get('volume_unlocked') else 0, 3, json.dumps(DEFAULT_SLOT_TIMES)),
            )
            c.commit()
        return {'id': cid, 'ok': True, 'stagger_offset_min': offset, 'timezone': tz_name, 'warning': warning}

    @app.put('/studio-api/channels/{cid}')
    def channel_update(cid: str, b: dict):
        if not one('SELECT id FROM channels WHERE id=?', (cid,)):
            raise HTTPException(404, 'Channel not found')
        kws = b.get('keywords')
        with conn() as c:
            if kws is not None:
                if isinstance(kws, str):
                    kws = [x.strip() for x in kws.split(',') if x.strip()]
                c.execute('UPDATE channels SET name=?,keywords=?,language=?,notes=? WHERE id=?', (b.get('name', ''), json.dumps(kws), b.get('language', 'English'), b.get('notes', ''), cid))
            else:
                c.execute('UPDATE channels SET name=?,language=?,notes=? WHERE id=?', (b.get('name', ''), b.get('language', 'English'), b.get('notes', ''), cid))
            if 'timezone' in b:
                tz_name = str(b['timezone']).strip()
                try:
                    ZoneInfo(tz_name)
                except ZoneInfoNotFoundError as exc:
                    raise HTTPException(400, f"Unknown IANA timezone '{tz_name}': {exc}")
                c.execute('UPDATE channel_preferences SET timezone=? WHERE channel_id=?', (tz_name, cid))
            if 'volume_unlocked' in b:
                set_channel_volume_unlocked(c, cid, bool(b['volume_unlocked']))
            if 'stagger_offset_min' in b:
                try:
                    set_channel_offset(c, cid, int(b['stagger_offset_min']))
                except ScheduleRuleError as exc:
                    raise HTTPException(400, str(exc))
            c.commit()
        return {'ok': True}

    @app.delete('/studio-api/channels/{cid}')
    def channel_delete(cid: str):
        with conn() as c:
            c.execute('DELETE FROM styles WHERE channel_id=?', (cid,))
            c.execute('DELETE FROM schedule WHERE channel_id=?', (cid,))
            c.execute('DELETE FROM discovery WHERE channel_id=?', (cid,))
            c.execute('DELETE FROM used_sources WHERE channel_id=?', (cid,))
            c.execute('DELETE FROM channel_preferences WHERE channel_id=?', (cid,))
            c.execute('DELETE FROM channels WHERE id=?', (cid,))
            c.commit()
        return {'ok': True}

    @app.get('/studio-api/channels/{cid}/stats')
    def channel_stats(cid: str):
        ch = one('SELECT * FROM channels WHERE id=?', (cid,))
        if not ch:
            raise HTTPException(404, 'Channel not found')
        key = os.getenv('YOUTUBE_API_KEY', '').strip()
        base = {
            'connected': False,
            'message': 'Configure YOUTUBE_API_KEY for public channel statistics. OAuth is required for private Analytics time-series.',
            'views': None,
            'subscribers': None,
            'videos': None,
            'series': [],
            'recent': rows('SELECT * FROM discovery WHERE channel_id=? ORDER BY created DESC LIMIT 8', (cid,)),
        }
        if not key:
            return base
        url = ch['url']
        handle = None
        channel_id = None
        import re
        m = re.search(r'youtube\.com/@([^/?]+)', url)
        if m:
            handle = m.group(1)
        m = re.search(r'youtube\.com/channel/([A-Za-z0-9_-]+)', url)
        if m:
            channel_id = m.group(1)
        params = {'part': 'statistics,snippet,contentDetails', 'key': key}
        if channel_id:
            params['id'] = channel_id
        elif handle:
            params['forHandle'] = handle
        else:
            params['forHandle'] = url.rstrip('/').split('/')[-1].lstrip('@')
        try:
            endpoint = 'https://www.googleapis.com/youtube/v3/channels?' + urllib.parse.urlencode(params)
            with urllib.request.urlopen(endpoint, timeout=15) as r:
                payload = json.loads(r.read().decode())
            item = (payload.get('items') or [None])[0]
            if not item:
                return {**base, 'message': 'YouTube did not return a channel for this URL. Check the channel link.'}
            st = item.get('statistics', {})
            uploads = item.get('contentDetails', {}).get('relatedPlaylists', {}).get('uploads')
            videos = []
            if uploads:
                p = {'part': 'snippet', 'playlistId': uploads, 'maxResults': 12, 'key': key}
                with urllib.request.urlopen('https://www.googleapis.com/youtube/v3/playlistItems?' + urllib.parse.urlencode(p), timeout=15) as r:
                    pl = json.loads(r.read().decode())
                ids = ','.join(x.get('contentDetails', {}).get('videoId', '') for x in pl.get('items', []) if x.get('contentDetails', {}).get('videoId'))
                if ids:
                    with urllib.request.urlopen('https://www.googleapis.com/youtube/v3/videos?' + urllib.parse.urlencode({'part': 'statistics,snippet', 'id': ids, 'key': key}), timeout=15) as r:
                        vd = json.loads(r.read().decode())
                    videos = [{'title': v.get('snippet', {}).get('title', ''), 'views': int(v.get('statistics', {}).get('viewCount', 0)), 'published': v.get('snippet', {}).get('publishedAt', ''), 'id': v.get('id')} for v in vd.get('items', [])]
            videos.sort(key=lambda x: x['views'], reverse=True)
            return {
                'connected': True,
                'message': 'Public YouTube channel statistics loaded. For subscriber growth and historical analytics, connect YouTube OAuth.',
                'views': int(st.get('viewCount', 0)),
                'subscribers': None if st.get('hiddenSubscriberCount') else int(st.get('subscriberCount', 0)),
                'videos': int(st.get('videoCount', 0)),
                'series': videos,
                'recent': base['recent'],
                'channel_title': item.get('snippet', {}).get('title'),
            }
        except Exception as e:
            return {**base, 'message': 'Could not load YouTube statistics: ' + str(e)[:160]}

    @app.get('/studio-api/styles')
    def style_list():
        return {'styles': rows('SELECT * FROM styles ORDER BY created DESC')}

    @app.post('/studio-api/styles')
    def style_save(b: dict):
        sid = uuid.uuid4().hex[:16]
        cfg = b.get('config') or {}
        if b.get('channel_id') and not one('SELECT id FROM channels WHERE id=?', (b['channel_id'],)):
            raise HTTPException(404, 'Channel not found')
        with conn() as c:
            c.execute('INSERT INTO styles VALUES(?,?,?,?,?)', (sid, b.get('channel_id'), str(b.get('name') or 'My Style'), json.dumps(cfg), time.time()))
        return {'id': sid, 'ok': True}

    @app.delete('/studio-api/styles/{sid}')
    def style_delete(sid: str):
        with conn() as c:
            c.execute('DELETE FROM styles WHERE id=?', (sid,))
        return {'ok': True}

    @app.post('/studio-api/discover')
    def discover(b: dict):
        cid = str(b.get('channel_id', ''))
        ch = one('SELECT * FROM channels WHERE id=?', (cid,))
        if not ch:
            raise HTTPException(404, 'Choose a channel first')
        kws = json.loads(ch['keywords'])
        topic = str(b.get('topic') or (kws[int(time.time()) % len(kws)] if kws else '')).strip()
        if not topic:
            raise HTTPException(400, 'This channel has no keywords')
        cutoff = time.time() - 7 * 86400
        used = {x['video_id'] for x in rows('SELECT video_id FROM used_sources WHERE channel_id=? AND used_at>?', (cid, cutoff))}
        live = yt_search(topic, True, 15)
        live = [x for x in live if x['video_id'] not in used]
        kind = 'live'
        results = live
        if not results:
            results = yt_search(topic, False, 50)
            results = [x for x in results if x['video_id'] not in used and x.get('published', '') and dt.datetime.fromisoformat(x['published'].replace('Z', '+00:00')).timestamp() <= cutoff]
            kind = 'video'
        if not results:
            return {'topic': topic, 'kind': kind, 'results': [], 'message': 'No eligible sources found. Try another keyword or check your API quota.'}
        import random
        random.shuffle(results)
        results = results[:12]
        for x in results:
            with conn() as c:
                c.execute('INSERT INTO discovery VALUES(?,?,?,?,?,?,?,?,?)', (uuid.uuid4().hex[:16], cid, topic, x['creator'], x['video_id'], x['title'], x['url'], x['kind'], time.time()))
        return {'topic': topic, 'kind': kind, 'results': results, 'message': 'Live results are prioritized. Previously selected source IDs from the last seven days are excluded.'}

    @app.post('/studio-api/sources/{video_id}/select')
    def source_select(video_id: str, b: dict):
        cid = str(b.get('channel_id', ''))
        if not one('SELECT id FROM channels WHERE id=?', (cid,)):
            raise HTTPException(404, 'Channel not found')
        with conn() as c:
            c.execute('INSERT OR REPLACE INTO used_sources VALUES(?,?,?)', (video_id, cid, time.time()))
        return {'ok': True, 'next': '/', 'source_url': 'https://www.youtube.com/watch?v=' + video_id}

    @app.get('/studio-api/schedule')
    def schedule_list():
        return {'items': rows('SELECT * FROM schedule ORDER BY day, slot, scheduled_utc')}

    @app.post('/studio-api/schedule')
    def schedule_add(b: dict):
        sid = uuid.uuid4().hex[:16]
        with conn() as c:
            c.execute('INSERT INTO schedule(id,channel_id,day,slot,title,description,status,created) VALUES(?,?,?,?,?,?,?,?)', (sid, b.get('channel_id'), int(b.get('day', 1)), int(b.get('slot', 1)), b.get('title', ''), b.get('description', ''), 'planned', time.time()))
        return {'id': sid, 'ok': True}

    @app.delete('/studio-api/schedule/{sid}')
    def schedule_delete(sid: str):
        with conn() as c:
            c.execute('DELETE FROM schedule WHERE id=?', (sid,))
        return {'ok': True}

    @app.get('/studio-api/settings/schedule')
    def api_get_schedule_settings():
        with conn() as c:
            return get_schedule_settings(c)

    @app.put('/studio-api/settings/schedule')
    def api_put_schedule_settings(payload: dict):
        with conn() as c:
            return update_schedule_settings(c, payload)

    @app.get('/studio-api/channels/{cid}/queue')
    def api_get_channel_queue(cid: str):
        try:
            with conn() as c:
                return {'channel_id': cid, 'items': list_channel_queue(c, cid)}
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post('/studio-api/channels/{cid}/queue')
    def api_post_channel_queue(cid: str, payload: dict):
        try:
            item_id = payload.get('id') or uuid.uuid4().hex[:16]
            day_idx = int(payload.get('day_index', 1))
            slot_idx = int(payload.get('slot_index', 0))
            slot_date = str(payload.get('slot_date') or dt.date.today().isoformat())
            clip_id = str(payload.get('clip_id') or ('clip_' + uuid.uuid4().hex[:8]))
            source_video_id = str(payload.get('source_video_id') or ('src_' + uuid.uuid4().hex[:8]))
            with conn() as c:
                created_item = enqueue_clip_slot(
                    c,
                    item_id=item_id,
                    channel_id=cid,
                    day_index=day_idx,
                    slot_index=slot_idx,
                    slot_date=slot_date,
                    clip_id=clip_id,
                    source_video_id=source_video_id,
                    title=payload.get('title', ''),
                    description=payload.get('description', ''),
                    hashtags=payload.get('hashtags', ''),
                    base_slot_time=payload.get('base_slot_time'),
                )
                c.execute('UPDATE schedule SET day=?, slot=?, created=? WHERE id=?', (day_idx, slot_idx + 1, time.time(), item_id))
                c.commit()
                return created_item
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ScheduleRuleError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post('/studio-api/channels/{cid}/queue/{item_id}/review')
    def api_review_queue_item(cid: str, item_id: str, payload: dict):
        try:
            with conn() as c:
                return update_review_checks(c, cid, item_id, payload.get('checks', {}))
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))

    @app.post('/studio-api/channels/{cid}/queue/{item_id}/approve')
    def api_approve_queue_item(cid: str, item_id: str):
        try:
            with conn() as c:
                return approve_queue_item(c, cid, item_id)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ScheduleRuleError as exc:
            raise HTTPException(status_code=400, detail=str(exc))

    @app.post('/studio-api/channels/{cid}/queue/{item_id}/dry-run')
    def api_dry_run_queue_item(cid: str, item_id: str):
        try:
            with conn() as c:
                return queue_dry_run(c, cid, item_id, manifest_dir=manifest_dir)
        except KeyError as exc:
            raise HTTPException(status_code=404, detail=str(exc))
        except ScheduleRuleError as exc:
            raise HTTPException(status_code=400, detail=str(exc))
