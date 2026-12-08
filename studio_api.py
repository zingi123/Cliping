import webbrowser
"""Persistent local workspace APIs for AutoClipping Studio + USA Schedule Engine + Hands-Free Automation.
External Google/YouTube credentials are optional and never faked.
"""
import contextlib, os, sqlite3, json, time, uuid, threading, urllib.parse, urllib.request
import datetime as dt
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
from fastapi import HTTPException, Request
from fastapi.responses import HTMLResponse

from automation_engine import (
    AutomationRuleError,
    assign_channel_to_pool,
    connect_drive,
    create_api_pool,
    delete_api_pool,
    ensure_channel_drive_tree,
    get_channel_7day_overview,
    get_channel_api_key,
    get_drive_status,
    get_live_pipeline_status,
    list_api_pools,
    publish_next_scheduled_slot,
    resume_interrupted_jobs,
    run_automation_migrations,
    save_channel_oauth_token,
    trigger_channel_play,
    trigger_master_play,
    ensure_idol_watcher_tables,
    list_idol_watchers,
    add_idol_watcher,
    update_idol_watcher,
    delete_idol_watcher,
    poll_idol_watcher_once,
    run_background_automation_tick,
    list_channel_processing_rows,
    update_channel_processing_prefs,
    pause_channel_processing,
    resume_channel_processing,
    prepare_channel_manual_retry,
    pop_due_channel_retries,
    clear_channel_cache_storage,
    master_clear_cache_storage,
    recover_interrupted_channel_processing,
    get_processing_settings,
    update_processing_settings,
    _sync_channel_pm_row,
    randomize_channel_processing_prefs,
)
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


from google_verify_service import (
    delete_youtube_video,
    ensure_verify_tables,
    fetch_youtube_studio_metrics,
    finish_google_oauth_callback,
    get_verification_status,
    list_verified_youtube_accounts,
    set_verification_status,
    start_google_oauth_popup,
    update_youtube_channel_description,
    update_youtube_video_metadata,
    verify_youtube_api_key_live,
    verify_youtube_channel_url_live,
    get_youtube_cookie_status,
    save_youtube_cookie_content,
    delete_youtube_cookie,
    test_youtube_cookie_live,
)


def attach_studio(app, data_dir):
    db = Path(data_dir) / 'studio.sqlite3'
    manifest_dir = Path(data_dir) / 'dry_run_manifests'

    @contextlib.contextmanager
    def conn():
        c = sqlite3.connect(db, timeout=30.0)
        c.row_factory = sqlite3.Row
        c.execute('PRAGMA busy_timeout=30000')
        try:
            c.execute('PRAGMA journal_mode=WAL')
        except sqlite3.OperationalError:
            pass
        try:
            yield c
            c.commit()
        except Exception:
            c.rollback()
            raise
        finally:
            c.close()

    with conn() as c:
        c.executescript("""
        CREATE TABLE IF NOT EXISTS channels(id TEXT PRIMARY KEY,url TEXT NOT NULL,name TEXT NOT NULL,keywords TEXT NOT NULL,language TEXT DEFAULT 'English',created REAL NOT NULL,notes TEXT DEFAULT '');
        CREATE TABLE IF NOT EXISTS styles(id TEXT PRIMARY KEY,channel_id TEXT,name TEXT NOT NULL,config TEXT NOT NULL,created REAL NOT NULL,FOREIGN KEY(channel_id) REFERENCES channels(id));
        CREATE TABLE IF NOT EXISTS discovery(id TEXT PRIMARY KEY,channel_id TEXT,topic TEXT,creator TEXT,video_id TEXT,title TEXT,url TEXT,kind TEXT,created REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS used_sources(video_id TEXT PRIMARY KEY,channel_id TEXT,used_at REAL NOT NULL);
        CREATE TABLE IF NOT EXISTS schedule(id TEXT PRIMARY KEY,channel_id TEXT,day INTEGER DEFAULT 1,slot INTEGER DEFAULT 1,title TEXT DEFAULT '',description TEXT DEFAULT '',status TEXT DEFAULT 'planned',created REAL NOT NULL DEFAULT 0);
        """)
        run_automation_migrations(c)
        resume_interrupted_jobs(c, Path(data_dir))
        ensure_idol_watcher_tables(c)
        recover_interrupted_channel_processing(c)

    def rows(q, args=()):
        with conn() as c:
            return [dict(x) for x in c.execute(q, args).fetchall()]

    def one(q, args=()):
        with conn() as c:
            r = c.execute(q, args).fetchone()
            return dict(r) if r else None

    def yt_search(query, live=False, max_results=50, channel_id=''):
        with conn() as c:
            key = get_channel_api_key(c, channel_id) if channel_id else os.getenv('YOUTUBE_API_KEY', '').strip()
        if not key:
            raise HTTPException(424, 'Set YOUTUBE_API_KEY or add an API Pool in Studio to enable YouTube discovery.')
        params = {'part': 'snippet', 'q': query, 'type': 'video', 'videoDefinition': 'high', 'maxResults': min(50, max(1, int(max_results))), 'key': key, 'order': 'relevance'}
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
            ch_id = sn.get('channelId', '')
            if ch_id:
                channel_ids.append(ch_id)
            out.append({
                'video_id': vid,
                'title': sn.get('title', ''),
                'creator': sn.get('channelTitle', ''),
                'channel_id': ch_id,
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
        with conn() as c:
            pools = list_api_pools(c)
            drive_st = get_drive_status(c, Path(data_dir))
        has_yt_key = bool(os.getenv('YOUTUBE_API_KEY', '').strip()) or len(pools) > 0
        has_oauth = bool(os.getenv('GOOGLE_CLIENT_ID', '').strip() and os.getenv('GOOGLE_CLIENT_SECRET', '').strip()) or any(p['has_client_secret'] for p in pools)
        return {
            'youtube_search': has_yt_key,
            'google_drive': drive_st['connected'],
            'drive_status': drive_st,
            'youtube_oauth': has_oauth,
            'api_pools_count': len(pools),
            'max_channels_per_api': 3,
            'engine': 'existing',
            'review_check_keys': REVIEW_CHECK_KEYS,
            'needs_setup': {
                'youtube_api_key_configured': has_yt_key,
                'oauth_client_configured': has_oauth,
                'publish_enabled': drive_st['connected'],
                'publish_button_label': 'Ready' if drive_st['connected'] else 'Needs setup',
                'scopes': [
                    'https://www.googleapis.com/auth/drive.file',
                    'https://www.googleapis.com/auth/youtube.upload',
                ],
            },
        }

    @app.get('/studio-api/channels')
    def channel_list():
        out = rows('SELECT * FROM channels ORDER BY created DESC')
        with conn() as c:
            for x in out:
                x['keywords'] = json.loads(x['keywords'])
                x['styles_count'] = one('SELECT COUNT(*) n FROM styles WHERE channel_id=?', (x['id'],))['n']
                x['used_count'] = one('SELECT COUNT(*) n FROM used_sources WHERE channel_id=?', (x['id'],))['n']
                prefs = one('SELECT timezone, volume_unlocked, slots_per_day, slot_times_json FROM channel_preferences WHERE channel_id=?', (x['id'],))
                x['timezone'] = prefs['timezone'] if prefs else 'America/New_York'
                x['volume_unlocked'] = bool(prefs['volume_unlocked']) if prefs else False
                x['stagger_offset_min'] = int(x.get('stagger_offset_min') or 0)
                bind = one(
                    """
                    SELECT b.pool_id, b.oauth_connected, p.name AS pool_name
                    FROM channel_api_bindings b
                    LEFT JOIN api_pools p ON p.id = b.pool_id
                    WHERE b.channel_id=?
                    """,
                    (x['id'],),
                )
                x['api_pool'] = bind
                x['drive_days'] = get_channel_7day_overview(c, x['id'])
                x['channel_verified'] = get_verification_status(c, 'channel', x['id'])['verified']
                x['studio_oauth_verified'] = get_verification_status(c, 'channel_oauth', x['id'])['verified']
                watchers = list_idol_watchers(c, channel_id=x['id'])
                x['idol_watchers'] = watchers
                x['idol_watchers_count'] = len(watchers)
        return {'channels': out}

    @app.post('/studio-api/channels')
    def channel_add(b: dict):
        oauth_account_id = str(b.get('oauth_account_id') or '').strip()
        selected_yt_cid = str(b.get('yt_channel_id') or '').strip()
        url = str(b.get('url', '')).strip()
        kws = b.get('keywords') or []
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
        requested_pool_id = (str(b.get('pool_id') or '').strip() or None)

        with conn() as c:
            ensure_verify_tables(c)
            verified_card = None
            acct_row = None

            if oauth_account_id:
                acct_row = c.execute(
                    'SELECT * FROM verified_google_accounts WHERE id=?',
                    (oauth_account_id,),
                ).fetchone()
                if not acct_row:
                    raise HTTPException(400, 'Verified Gmail session not found. Please sign in with Gmail again.')
                discovered = json.loads(acct_row['channels_json'] or '[]')
                verified_card = next(
                    (ch for ch in discovered if ch.get('yt_channel_id') == selected_yt_cid),
                    discovered[0] if discovered else None,
                )
                if not verified_card:
                    raise HTTPException(400, 'Selected YouTube channel is not linked to that Gmail account.')
                official_name = verified_card['title']
                official_url = verified_card['channel_url']
                yt_cid = verified_card['yt_channel_id']
                handle = verified_card.get('custom_url', '')
                avatar_url = verified_card.get('avatar_url', '')
                description = verified_card.get('description', '')
                owner_email = acct_row['email']
            else:
                if not ('youtube.com/' in url or 'youtu.be/' in url):
                    raise HTTPException(400, 'Sign in with Gmail to select a verified channel (or enter a valid YouTube channel URL).')
                official_url = url
                official_name = (str(b.get('name') or '').strip() or url.rstrip('/').split('/')[-1])
                yt_cid = selected_yt_cid
                handle = str(b.get('handle') or '').strip()
                avatar_url = str(b.get('avatar_url') or '').strip()
                description = str(b.get('description') or '').strip()
                owner_email = str(b.get('owner_email') or '').strip()

            offset, warning = compute_next_channel_offset(c)
            c.execute(
                '''INSERT INTO channels(
                    id, url, name, keywords, language, created, notes, stagger_offset_min,
                    yt_channel_id, handle, avatar_url, description, owner_email
                ) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)''',
                (
                    cid, official_url, official_name, json.dumps(kws),
                    b.get('language', 'English'), time.time(), str(b.get('notes', '')),
                    offset, yt_cid, handle, avatar_url, description, owner_email,
                ),
            )
            c.execute(
                'INSERT OR REPLACE INTO channel_preferences(channel_id,timezone,volume_unlocked,slots_per_day,slot_times_json) VALUES(?,?,?,?,?)',
                (cid, tz_name, 1 if b.get('volume_unlocked') else 0, 3, json.dumps(DEFAULT_SLOT_TIMES)),
            )
            try:
                assigned_pool = assign_channel_to_pool(c, cid, pool_id=requested_pool_id)
            except AutomationRuleError as exc:
                c.rollback()
                raise HTTPException(400, str(exc))
            drive_tree = ensure_channel_drive_tree(c, Path(data_dir), cid)

            if acct_row and verified_card:
                c.execute('UPDATE verified_google_accounts SET confirmed_by_user=1 WHERE id=?', (oauth_account_id,))
                token_data = json.loads(Path(acct_row['token_path']).read_text(encoding='utf-8'))
                save_channel_oauth_token(c, Path(data_dir), cid, token_data)
                set_verification_status(c, 'channel', cid, True, f"Verified via Gmail: {owner_email}", verified_card)
                set_verification_status(c, 'channel_oauth', cid, True, f"Studio OAuth: {owner_email}", {'email': owner_email, 'yt_channel_id': yt_cid})

            created_watcher = None
            idol_url = str(b.get('idol_url') or '').strip()
            if idol_url:
                try:
                    created_watcher = add_idol_watcher(
                        c,
                        channel_id=cid,
                        idol_url=idol_url,
                        watch_mode=str(b.get('idol_watch_mode') or 'live_game_and_recent_uploads'),
                        recency_days=int(b.get('idol_recency_days') or 7),
                        idol_name=str(b.get('idol_name') or ''),
                    )
                except AutomationRuleError as exc:
                    c.rollback()
                    raise HTTPException(400, str(exc))
            _sync_channel_pm_row(c, cid, current_step=1, progress=0, status='ready', status_detail='Ready for automation')
            c.commit()
        return {
            'id': cid,
            'ok': True,
            'name': official_name,
            'handle': handle,
            'url': official_url,
            'yt_channel_id': yt_cid,
            'owner_email': owner_email,
            'stagger_offset_min': offset,
            'timezone': tz_name,
            'warning': warning,
            'assigned_pool': assigned_pool,
            'drive_tree': drive_tree,
            'idol_watcher': created_watcher,
        }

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
            if 'pool_id' in b and b['pool_id']:
                try:
                    assign_channel_to_pool(c, cid, pool_id=str(b['pool_id']))
                except AutomationRuleError as exc:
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
            c.execute('DELETE FROM channel_api_bindings WHERE channel_id=?', (cid,))
            c.execute('DELETE FROM channel_drive_state WHERE channel_id=?', (cid,))
            c.execute('DELETE FROM drive_day_slots WHERE channel_id=?', (cid,))
            c.execute('DELETE FROM processed_links WHERE channel_id=?', (cid,))
            c.execute('DELETE FROM idol_watchers WHERE channel_id=?', (cid,))
            c.execute('DELETE FROM channel_processing_state WHERE channel_id=?', (cid,))
            c.execute('DELETE FROM channels WHERE id=?', (cid,))
            c.commit()
        return {'ok': True}

    @app.get('/studio-api/channels/{cid}/stats')
    def channel_stats(cid: str):
        ch = one('SELECT * FROM channels WHERE id=?', (cid,))
        if not ch:
            raise HTTPException(404, 'Channel not found')
        with conn() as c:
            key = get_channel_api_key(c, cid)
            bind = c.execute('SELECT oauth_connected FROM channel_api_bindings WHERE channel_id=?', (cid,)).fetchone()
            has_oauth = bool(bind and bind['oauth_connected'])
        base = {
            'connected': has_oauth,
            'message': 'Configure YOUTUBE_API_KEY or add an API Pool for public channel statistics.',
            'views': None,
            'subscribers': None,
            'videos': None,
            'studio': {
                'oauth_connected': has_oauth,
                'views_28d': 0 if has_oauth else None,
                'shares_28d': 0 if has_oauth else None,
                'watch_time_hours_28d': 0.0 if has_oauth else None,
                'note': 'Studio OAuth active.' if has_oauth else 'Connect Channel Studio OAuth to unlock 28-day Shares, Watch Time, RPM & Revenue.',
            },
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
                'message': 'Public YouTube channel statistics loaded.',
                'views': int(st.get('viewCount', 0)),
                'subscribers': None if st.get('hiddenSubscriberCount') else int(st.get('subscriberCount', 0)),
                'videos': int(st.get('videoCount', 0)),
                'series': videos,
                'recent': base['recent'],
                'channel_title': item.get('snippet', {}).get('title'),
            }
        except Exception as e:
            return {**base, 'message': 'Could not load YouTube statistics: ' + str(e)[:160]}

    # ---- Unlimited API Pool Manager (1 API = Max 3 Channels Lock) ----
    @app.get('/studio-api/api-pools')
    def api_get_pools():
        with conn() as c:
            pools = list_api_pools(c)
            for p in pools:
                p['verification'] = get_verification_status(c, 'api_pool', p['id'])
            return {'pools': pools, 'max_channels_per_api': 3}

    @app.post('/studio-api/api-pools')
    def api_post_pool(b: dict):
        try:
            with conn() as c:
                return create_api_pool(
                    c,
                    name=str(b.get('name', '')),
                    youtube_api_key=str(b.get('youtube_api_key', '')),
                    client_secret_json=str(b.get('client_secret_json', '')),
                    max_channels=int(b.get('max_channels', 3)),
                    auto_assign_unassigned=bool(b.get('auto_assign_unassigned', True)),
                )
        except AutomationRuleError as exc:
            raise HTTPException(400, str(exc))

    @app.delete('/studio-api/api-pools/{pool_id}')
    def api_del_pool(pool_id: str):
        try:
            with conn() as c:
                return delete_api_pool(c, pool_id)
        except KeyError as exc:
            raise HTTPException(404, str(exc))

    @app.post('/studio-api/channels/{cid}/oauth-token')
    def api_save_channel_oauth(cid: str, b: dict):
        try:
            with conn() as c:
                return save_channel_oauth_token(c, Path(data_dir), cid, b.get('token') or b)
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except AutomationRuleError as exc:
            raise HTTPException(400, str(exc))

    # ---- Google Drive Sync & 7-Day Folder Tree ----
    @app.get('/studio-api/drive/status')
    def api_drive_status():
        with conn() as c:
            return get_drive_status(c, Path(data_dir))

    @app.post('/studio-api/drive/connect')
    def api_drive_connect(b: dict):
        with conn() as c:
            return connect_drive(
                c,
                Path(data_dir),
                account_email=str(b.get('account_email', '')),
                root_folder_name=str(b.get('root_folder_name', 'AutoClipping_Channels')),
                connected=bool(b.get('connected', True)),
            )

    @app.get('/studio-api/channels/{cid}/drive-days')
    def api_channel_drive_days(cid: str):
        try:
            with conn() as c:
                ensure_channel_drive_tree(c, Path(data_dir), cid)
                return get_channel_7day_overview(c, cid)
        except KeyError as exc:
            raise HTTPException(404, str(exc))

    # ---- Per-Channel Play & Master Play Hands-Free Triggers ----
    @app.post('/studio-api/channels/{cid}/play')
    def api_channel_play(cid: str, b: dict):
        try:
            with conn() as c:
                return trigger_channel_play(
                    c,
                    Path(data_dir),
                    cid,
                    link_count=int(b.get('link_count', 1)),
                    manual_links=b.get('manual_links'),
                )
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except AutomationRuleError as exc:
            raise HTTPException(400, str(exc))

    @app.post('/studio-api/master-play')
    def api_master_play(b: dict):
        try:
            with conn() as c:
                return trigger_master_play(
                    c,
                    Path(data_dir),
                    link_count=int(b.get('link_count', 1)),
                    channel_ids=b.get('channel_ids'),
                    run_all=bool(b.get('run_all', False)),
                    manual_links_by_channel=b.get('manual_links_by_channel'),
                )
        except AutomationRuleError as exc:
            raise HTTPException(400, str(exc))

    @app.post('/studio-api/channels/{cid}/publish-next')
    def api_channel_publish_next(cid: str):
        try:
            with conn() as c:
                return publish_next_scheduled_slot(c, cid)
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except AutomationRuleError as exc:
            raise HTTPException(400, str(exc))

    # ---- Live Verification, Real Google OAuth Popup & YouTube Studio Analytics ----
    @app.post('/studio-api/api-pools/verify-key')
    def api_verify_raw_key(b: dict):
        return verify_youtube_api_key_live(str(b.get('youtube_api_key', '')))

    @app.post('/studio-api/api-pools/{pool_id}/verify')
    def api_verify_existing_pool(pool_id: str):
        with conn() as c:
            row = c.execute('SELECT id, youtube_api_key FROM api_pools WHERE id=?', (pool_id,)).fetchone()
            if not row:
                raise HTTPException(404, 'API Pool not found')
            res = verify_youtube_api_key_live(row['youtube_api_key'])
            audit = set_verification_status(c, 'api_pool', pool_id, res['verified'], res['status_text'], res)
            return {**res, 'audit': audit}

    @app.post('/studio-api/channels/verify-url')
    def api_verify_channel_url(b: dict):
        url = str(b.get('url', '')).strip()
        pool_id = str(b.get('pool_id') or '').strip()
        with conn() as c:
            key = ''
            if pool_id:
                prow = c.execute('SELECT youtube_api_key FROM api_pools WHERE id=?', (pool_id,)).fetchone()
                key = prow['youtube_api_key'] if prow else ''
            if not key:
                prow = c.execute("SELECT youtube_api_key FROM api_pools WHERE TRIM(youtube_api_key)!='' LIMIT 1").fetchone()
                key = prow['youtube_api_key'] if prow else os.getenv('YOUTUBE_API_KEY', '')
        try:
            info = verify_youtube_channel_url_live(key, url)
            return {'ok': True, **info}
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.post('/studio-api/channels/{cid}/verify')
    def api_verify_existing_channel(cid: str):
        with conn() as c:
            ch = c.execute('SELECT * FROM channels WHERE id=?', (cid,)).fetchone()
            if not ch:
                raise HTTPException(404, 'Channel not found')
            ch_dict = dict(ch)
            key = get_channel_api_key(c, cid)
            try:
                binding = c.execute('SELECT oauth_connected FROM channel_api_bindings WHERE channel_id=?', (cid,)).fetchone()
                if binding and binding['oauth_connected']:
                    metrics = fetch_youtube_studio_metrics(c, ch_dict, key)
                    info = metrics['channel']
                else:
                    info = verify_youtube_channel_url_live(key, ch_dict['url'])
                c.execute(
                    'UPDATE channels SET name=?, yt_channel_id=?, handle=?, avatar_url=?, description=COALESCE(NULLIF(?, ""), description) WHERE id=?',
                    (
                        info.get('title') or ch_dict['name'],
                        info.get('yt_channel_id') or ch_dict.get('yt_channel_id', ''),
                        info.get('custom_url') or ch_dict.get('handle', ''),
                        info.get('avatar') or ch_dict.get('avatar_url', ''),
                        info.get('description', ''),
                        cid,
                    ),
                )
                audit = set_verification_status(c, 'channel', cid, True, f"Verified: {info['title']}", info)
                c.commit()
                return {'ok': True, 'channel': info, 'audit': audit}
            except Exception as exc:
                audit = set_verification_status(c, 'channel', cid, False, str(exc))
                raise HTTPException(400, str(exc))

    @app.post('/studio-api/channels/{cid}/sync-youtube')
    def api_sync_channel_youtube(cid: str):
        with conn() as c:
            ch = c.execute('SELECT * FROM channels WHERE id=?', (cid,)).fetchone()
            if not ch:
                raise HTTPException(404, 'Channel not found')
            ch_dict = dict(ch)
            key = get_channel_api_key(c, cid)
            try:
                metrics = fetch_youtube_studio_metrics(c, ch_dict, key)
                info = metrics['channel']
                official_url = f"https://www.youtube.com/channel/{info['yt_channel_id']}" if info.get('yt_channel_id') else ch_dict['url']
                c.execute(
                    'UPDATE channels SET name=?, url=?, yt_channel_id=?, handle=?, avatar_url=?, description=? WHERE id=?',
                    (
                        info.get('title') or ch_dict['name'],
                        official_url,
                        info.get('yt_channel_id') or ch_dict.get('yt_channel_id', ''),
                        info.get('custom_url') or ch_dict.get('handle', ''),
                        info.get('avatar') or ch_dict.get('avatar_url', ''),
                        info.get('description', ch_dict.get('description', '')),
                        cid,
                    ),
                )
                set_verification_status(c, 'channel', cid, True, f"Synced: {info.get('title') or ch_dict['name']}", info)
                c.commit()
                return {'ok': True, 'channel': info, 'metrics': metrics}
            except Exception as exc:
                raise HTTPException(400, str(exc))

    @app.put('/studio-api/channels/{cid}/description')
    def api_update_channel_description(cid: str, b: dict):
        desc = str(b.get('description') or '')
        with conn() as c:
            ch = c.execute('SELECT * FROM channels WHERE id=?', (cid,)).fetchone()
            if not ch:
                raise HTTPException(404, 'Channel not found')
            synced_yt = False
            yt_note = 'Saved locally.'
            binding = c.execute('SELECT oauth_connected FROM channel_api_bindings WHERE channel_id=?', (cid,)).fetchone()
            if binding and binding['oauth_connected']:
                try:
                    update_youtube_channel_description(c, cid, desc)
                    synced_yt = True
                    yt_note = 'Synced to YouTube Studio!'
                except Exception as exc:
                    yt_note = f'Saved locally (YouTube sync skipped: {str(exc)[:90]})'
            c.execute('UPDATE channels SET description=? WHERE id=?', (desc, cid))
            c.commit()
            return {'ok': True, 'description': desc, 'synced_youtube': synced_yt, 'message': yt_note}

    @app.get('/studio-api/oauth/google/youtube-accounts')
    def api_google_youtube_accounts():
        with conn() as c:
            return {'accounts': list_verified_youtube_accounts(c)}

    @app.post('/studio-api/oauth/google/start')
    def api_google_oauth_start(b: dict, request: Request):
        import webbrowser
        base = str(request.base_url).rstrip('/')
        redirect_uri = f"{base}/studio-api/oauth/google/callback"
        try:
            with conn() as c:
                res = start_google_oauth_popup(
                    c,
                    Path(data_dir),
                    redirect_uri=redirect_uri,
                    purpose=str(b.get('purpose') or 'drive'),
                    target_channel_id=str(b.get('channel_id') or ''),
                    root_folder_name=str(b.get('root_folder_name') or 'AutoClipping_Channels'),
                )
            if b.get('open_system_browser') and res.get('auth_url'):
                webbrowser.open(res['auth_url'])
                res['opened_in_browser'] = True
            return res
        except Exception as exc:
            raise HTTPException(400, str(exc))

    @app.get('/studio-api/oauth/google/callback')
    def api_google_oauth_callback(state: str = '', code: str = '', error: str = ''):
        import traceback

        def _focus_win():
            try:
                import ctypes
                u32 = ctypes.windll.user32
                hwnd = u32.FindWindowW(None, "DigiRGCloud")
                if hwnd:
                    u32.ShowWindow(hwnd, 9)
                    u32.SetForegroundWindow(hwnd)
            except Exception:
                pass

        if error:
            _focus_win()
            return HTMLResponse(f"<h3>Google OAuth Cancelled: {error}</h3><script>window.close();</script>")
        try:
            with conn() as c:
                result = finish_google_oauth_callback(c, Path(data_dir), state=state, code=code)
                acct_id = result['account_id']
                purpose = result['purpose']
                target_cid = str(result.get('target_channel_id') or '').strip()
                root_folder = str(result.get('root_folder_name') or 'AutoClipping_Channels').strip()
                c.execute('UPDATE verified_google_accounts SET confirmed_by_user=1 WHERE id=?', (acct_id,))
                if purpose == 'drive':
                    connect_drive(c, Path(data_dir), account_email=result['email'], root_folder_name=root_folder, connected=True)
                    set_verification_status(c, 'drive', 'primary', True, f"Verified Drive: {result['email']}", result)
                elif purpose in ('channel', 'discover_channels') and target_cid:
                    row = c.execute('SELECT * FROM verified_google_accounts WHERE id=?', (acct_id,)).fetchone()
                    if row:
                        token_data = json.loads(Path(row['token_path']).read_text(encoding='utf-8'))
                        save_channel_oauth_token(c, Path(data_dir), target_cid, token_data)
                        disc = json.loads(row['channels_json'] or '[]')
                        ch_row = c.execute('SELECT * FROM channels WHERE id=?', (target_cid,)).fetchone()
                        matched = next((x for x in disc if ch_row and x.get('yt_channel_id') == ch_row['yt_channel_id']), disc[0] if disc else None)
                        if matched:
                            c.execute(
                                'UPDATE channels SET name=?, url=?, yt_channel_id=?, handle=?, avatar_url=?, description=?, owner_email=? WHERE id=?',
                                (matched['title'], matched['channel_url'], matched['yt_channel_id'], matched.get('custom_url', ''), matched.get('avatar_url', ''), matched.get('description', ''), row['email'], target_cid),
                            )
                            set_verification_status(c, 'channel', target_cid, True, f"Verified via Gmail: {row['email']}", matched)
                        else:
                            c.execute('UPDATE channels SET owner_email=? WHERE id=?', (row['email'], target_cid))
                        set_verification_status(c, 'channel_oauth', target_cid, True, f"Studio OAuth: {row['email']}", dict(row))
                c.commit()
            result['auto_confirmed'] = True
            _focus_win()
            payload_json = json.dumps(result)
            return HTMLResponse(
                f"""<!doctype html><html><body style="background:#080B16;color:#fff;font-family:sans-serif;padding:36px;text-align:center">
                <h2 style="color:#4ade80">&#10004; Gmail Verified &amp; Auto-Confirmed</h2>
                <p style="font-size:18px;font-weight:bold">{result['email']}</p>
                <p style="color:#94a3b8">Connected to DigiRGCloud automatically. You can close this browser tab now.</p>
                <button onclick="window.close()" style="margin-top:16px;padding:10px 22px;border-radius:8px;border:none;background:#6366f1;color:#fff;font-size:15px;cursor:pointer">Close Tab</button>
                <script>
                  if (window.opener) {{
                    window.opener.postMessage({{ type: 'GOOGLE_OAUTH_VERIFIED', payload: {payload_json} }}, '*');
                  }}
                  setTimeout(() => {{ try {{ window.close(); }} catch(e) {{}} }}, 600);
                </script></body></html>"""
            )
        except Exception as exc:
            traceback.print_exc()
            _focus_win()
            return HTMLResponse(f"<body style='background:#080B16;color:#ff9baa;font-family:sans-serif;padding:24px'><h3>OAuth Error: {exc}</h3></body>")

    @app.get('/studio-api/oauth/google/latest-unconfirmed')
    def api_google_oauth_latest_unconfirmed(since: float = 0):
        with conn() as c:
            ensure_verify_tables(c)
            row = c.execute(
                'SELECT * FROM verified_google_accounts WHERE verified_at > ? ORDER BY verified_at DESC LIMIT 1',
                (since,),
            ).fetchone()
            if not row:
                return {'pending': None}
            d = dict(row)
            try:
                disc = json.loads(d.get('channels_json') or '[]')
            except Exception:
                disc = []
            return {
                'pending': {
                    'account_id': d['id'],
                    'purpose': d['purpose'],
                    'email': d['email'],
                    'display_name': d['display_name'],
                    'yt_channel_id': d['yt_channel_id'],
                    'yt_channel_title': d['yt_channel_title'],
                    'discovered_channels': disc,
                    'auto_confirmed': bool(d.get('confirmed_by_user')),
                }
            }

    @app.post('/studio-api/oauth/google/confirm')
    def api_google_oauth_confirm(b: dict):
        acct_id = str(b.get('account_id') or '').strip()
        purpose = str(b.get('purpose') or 'drive').strip()
        target_cid = str(b.get('target_channel_id') or '').strip()
        root_folder = str(b.get('root_folder_name') or 'AutoClipping_Channels').strip()
        with conn() as c:
            ensure_verify_tables(c)
            row = c.execute('SELECT * FROM verified_google_accounts WHERE id=?', (acct_id,)).fetchone()
            if not row:
                raise HTTPException(404, 'Verified Google account not found. Please sign in again.')
            c.execute('UPDATE verified_google_accounts SET confirmed_by_user=1 WHERE id=?', (acct_id,))
            if purpose == 'drive':
                st = connect_drive(c, Path(data_dir), account_email=row['email'], root_folder_name=root_folder, connected=True)
                set_verification_status(c, 'drive', 'primary', True, f"Verified Drive: {row['email']}", dict(row))
                c.commit()
                return {'ok': True, 'drive_status': st}
            if purpose in ('channel', 'discover_channels') and target_cid:
                token_data = json.loads(Path(row['token_path']).read_text(encoding='utf-8'))
                try:
                    save_channel_oauth_token(c, Path(data_dir), target_cid, token_data)
                except AutomationRuleError as exc:
                    raise HTTPException(400, str(exc))
                disc = json.loads(row['channels_json'] or '[]')
                ch_row = c.execute('SELECT * FROM channels WHERE id=?', (target_cid,)).fetchone()
                matched_card = None
                if ch_row and disc:
                    matched_card = next((x for x in disc if x.get('yt_channel_id') == ch_row['yt_channel_id']), disc[0])
                if matched_card:
                    c.execute(
                        'UPDATE channels SET name=?, url=?, yt_channel_id=?, handle=?, avatar_url=?, description=?, owner_email=? WHERE id=?',
                        (
                            matched_card['title'],
                            matched_card['channel_url'],
                            matched_card['yt_channel_id'],
                            matched_card.get('custom_url', ''),
                            matched_card.get('avatar_url', ''),
                            matched_card.get('description', ''),
                            row['email'],
                            target_cid,
                        ),
                    )
                    set_verification_status(c, 'channel', target_cid, True, f"Verified via Gmail: {row['email']}", matched_card)
                else:
                    c.execute('UPDATE channels SET owner_email=? WHERE id=?', (row['email'], target_cid))
                set_verification_status(c, 'channel_oauth', target_cid, True, f"Studio OAuth: {row['email']}", dict(row))
                c.commit()
                return {'ok': True, 'channel_id': target_cid, 'email': row['email']}
            c.commit()
            return {'ok': True}

    @app.get('/studio-api/channels/{cid}/studio-analytics')
    def api_channel_studio_analytics(cid: str):
        with conn() as c:
            ch = c.execute('SELECT * FROM channels WHERE id=?', (cid,)).fetchone()
            if not ch:
                raise HTTPException(404, 'Channel not found')
            key = get_channel_api_key(c, cid)
            try:
                return fetch_youtube_studio_metrics(c, dict(ch), key)
            except Exception as exc:
                raise HTTPException(400, str(exc))

    @app.put('/studio-api/channels/{cid}/videos/{vid}')
    def api_channel_update_video(cid: str, vid: str, b: dict):
        with conn() as c:
            try:
                return update_youtube_video_metadata(
                    c,
                    channel_id=cid,
                    video_id=vid,
                    title=str(b.get('title', '')),
                    description=str(b.get('description', '')),
                    privacy_status=str(b.get('privacy', 'public')),
                )
            except Exception as exc:
                raise HTTPException(400, str(exc))

    @app.delete('/studio-api/channels/{cid}/videos/{vid}')
    def api_channel_delete_video(cid: str, vid: str):
        with conn() as c:
            try:
                return delete_youtube_video(c, channel_id=cid, video_id=vid)
            except Exception as exc:
                raise HTTPException(400, str(exc))

    @app.get('/studio-api/youtube-cookie')
    def api_get_youtube_cookie():
        with conn() as c:
            return get_youtube_cookie_status(c, Path(data_dir))

    @app.post('/studio-api/youtube-cookie')
    def api_save_youtube_cookie(b: dict):
        with conn() as c:
            try:
                status = save_youtube_cookie_content(c, Path(data_dir), str(b.get('content', '')))
                return {'ok': True, 'cookie': status}
            except Exception as exc:
                raise HTTPException(400, str(exc))

    @app.post('/studio-api/youtube-cookie/test')
    def api_test_youtube_cookie(b: dict | None = None):
        b = b or {}
        with conn() as c:
            try:
                return test_youtube_cookie_live(c, Path(data_dir), test_url=str(b.get('test_url', '')))
            except Exception as exc:
                raise HTTPException(400, str(exc))

    @app.delete('/studio-api/youtube-cookie')
    def api_delete_youtube_cookie():
        with conn() as c:
            return {'ok': True, 'cookie': delete_youtube_cookie(c, Path(data_dir))}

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
        used = {x['video_id'] for x in rows('SELECT video_id FROM used_sources WHERE channel_id=?', (cid,))}
        used.update(x['video_id'] for x in rows('SELECT video_id FROM processed_links WHERE channel_id=?', (cid,)))
        vids = yt_search(topic, False, 50, channel_id=cid)
        live = yt_search(topic, True, 50, channel_id=cid)
        seen = set()
        results = []
        for x in vids + live:
            vid = x.get('video_id')
            if not vid or vid in used or vid in seen:
                continue
            seen.add(vid)
            results.append(x)
        kind = 'hd_all'
        if not results:
            return {'topic': topic, 'kind': kind, 'results': [], 'message': 'No eligible HD sources found. Try another keyword or check your API quota.'}
        for x in results:
            with conn() as c:
                c.execute('INSERT INTO discovery VALUES(?,?,?,?,?,?,?,?,?)', (uuid.uuid4().hex[:16], cid, topic, x['creator'], x['video_id'], x['title'], x['url'], x['kind'], time.time()))
        return {'topic': topic, 'kind': kind, 'results': results, 'message': f'Discovered {len(results)} High-Definition (1080p/4K) videos matching "{topic}".'}

    @app.post('/studio-api/sources/{video_id}/select')
    def source_select(video_id: str, b: dict):
        cid = str(b.get('channel_id', ''))
        if not one('SELECT id FROM channels WHERE id=?', (cid,)):
            raise HTTPException(404, 'Channel not found')
        with conn() as c:
            c.execute('INSERT OR REPLACE INTO used_sources VALUES(?,?,?)', (video_id, cid, time.time()))
        return {'ok': True, 'next': '/', 'source_url': 'https://www.youtube.com/watch?v=' + video_id}



    @app.get('/studio-api/sfx/library')
    def sfx_library_api():
        from emotion_styler import load_sfx_manifest, get_available_sfx_files
        manifest = load_sfx_manifest()
        files = get_available_sfx_files()
        return {
            'ok': True,
            'count': len(files),
            'auto_moment_cut_rule': manifest.get('auto_moment_cut_rule', {}),
            'effects': manifest.get('effects', {}),
        }

    @app.post('/studio-api/sfx/slice-yt')
    def slice_yt_sfx_api(b: dict):
        from emotion_styler import extract_yt_sfx
        url = str(b.get('url') or '').strip()
        name = str(b.get('name') or 'custom_sfx').strip()
        start_sec = float(b.get('start_sec') or 0.0)
        duration_sec = float(b.get('duration_sec') or 1.2)
        if not url:
            raise HTTPException(400, 'Provide a YouTube URL to extract SFX.')
        try:
            wav_p = extract_yt_sfx(url, start_sec, duration_sec, name)
        except Exception as exc:
            raise HTTPException(502, f'YT SFX slice failed: {exc}')
        return {'ok': True, 'sfx_name': wav_p.stem, 'path': str(wav_p)}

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

    # ---- Background Daemon Worker (Continues rendering when browser/VS Code closes) ----
    _stop_event = threading.Event()

    def _background_worker_loop():
        while not _stop_event.is_set():
            try:
                with conn() as c:
                    run_background_automation_tick(c, Path(data_dir))
            except Exception:
                pass
            _stop_event.wait(300)

    if os.environ.get('AUTOCLIP_DISABLE_BG_THREAD') != '1':
        _t = threading.Thread(target=_background_worker_loop, name='autoclip-idol-worker', daemon=True)
        _t.start()

    @app.get('/studio-api/pipeline/live-status')
    def api_pipeline_live_status():
        with conn() as c:
            return get_live_pipeline_status(c)

    @app.get('/studio-api/worker/status')
    def api_worker_status():
        with conn() as c:
            ensure_idol_watcher_tables(c)
            hb = dict(c.execute('SELECT * FROM worker_heartbeat WHERE id=1').fetchone())
            watchers = list_idol_watchers(c)
        return {
            'running': True,
            'poll_interval_sec': hb.get('poll_interval_sec', 300),
            'last_beat_at': hb.get('last_beat_at', 0),
            'last_summary': hb.get('last_summary', 'Active'),
            'active_watchers': sum(1 for w in watchers if w.get('enabled')),
            'total_watchers': len(watchers),
        }

    @app.post('/studio-api/worker/tick')
    def api_worker_tick():
        with conn() as c:
            return run_background_automation_tick(c, Path(data_dir))

    @app.get('/studio-api/idol-watchers')
    def api_get_all_idol_watchers():
        with conn() as c:
            watchers = list_idol_watchers(c)
            ch_map = {r['id']: r['name'] for r in c.execute('SELECT id, name FROM channels').fetchall()}
            for w in watchers:
                w['channel_name'] = ch_map.get(w['channel_id'], w['channel_id'])
            return {'watchers': watchers}

    @app.get('/studio-api/channels/{cid}/idol-watchers')
    def api_get_idol_watchers(cid: str):
        with conn() as c:
            return {'watchers': list_idol_watchers(c, channel_id=cid)}

    @app.post('/studio-api/channels/{cid}/idol-watchers')
    def api_add_idol_watcher(cid: str, b: dict):
        try:
            with conn() as c:
                w = add_idol_watcher(
                    c,
                    channel_id=cid,
                    idol_url=str(b.get('idol_url', '')),
                    watch_mode=str(b.get('watch_mode', 'live_game_and_recent_uploads')),
                    recency_days=int(b.get('recency_days', 7)),
                    idol_name=str(b.get('idol_name', '')),
                )
                return {'ok': True, 'watcher': w}
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except AutomationRuleError as exc:
            raise HTTPException(400, str(exc))

    @app.put('/studio-api/idol-watchers/{wid}')
    def api_update_idol_watcher(wid: str, b: dict):
        try:
            with conn() as c:
                w = update_idol_watcher(
                    c,
                    watcher_id=wid,
                    enabled=b.get('enabled'),
                    watch_mode=b.get('watch_mode'),
                )
                return {'ok': True, 'watcher': w}
        except KeyError as exc:
            raise HTTPException(404, str(exc))

    @app.delete('/studio-api/idol-watchers/{wid}')
    def api_delete_idol_watcher(wid: str):
        with conn() as c:
            return delete_idol_watcher(c, wid)

    @app.post('/studio-api/idol-watchers/{wid}/poll-now')
    def api_poll_idol_watcher_now(wid: str, b: dict | None = None):
        payload = b or {}
        try:
            with conn() as c:
                return poll_idol_watcher_once(
                    c,
                    Path(data_dir),
                    watcher_id=wid,
                    max_new_links=int(payload.get('max_new_links', 1)),
                )
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except AutomationRuleError as exc:
            raise HTTPException(400, str(exc))


    # ---- Channel Processing Monitor, Pause/Resume, Cache & Max-10 Auto-Retry ----
    _pm_dispatch_lock = threading.Lock()
    _pm_active_workers: set[str] = set()

    def _spawn_channel_worker(cid: str, start_step: int = 1) -> bool:
        with conn() as c:
            settings = get_processing_settings(c)
            limit = int(settings.get('max_concurrent_workers', 2))
        with _pm_dispatch_lock:
            if cid in _pm_active_workers:
                return False
            if len(_pm_active_workers) >= limit:
                with conn() as c:
                    _sync_channel_pm_row(
                        c,
                        cid,
                        current_step=start_step,
                        status='queued',
                        status_detail=f'Queued (Active slots {len(_pm_active_workers)}/{limit} busy)',
                    )
                return False
            _pm_active_workers.add(cid)

        def _worker_job():
            try:
                with conn() as c:
                    trigger_channel_play(c, Path(data_dir), cid, link_count=1, start_step=start_step)
            except Exception:
                pass
            finally:
                with _pm_dispatch_lock:
                    _pm_active_workers.discard(cid)

        threading.Thread(target=_worker_job, name=f'pm-ch-{cid[:8]}', daemon=True).start()
        return True

    def _pm_retry_scheduler_loop():
        while not _stop_event.is_set():
            try:
                due_list = []
                with conn() as c:
                    due_list = pop_due_channel_retries(c)
                for cid, step in due_list:
                    _spawn_channel_worker(cid, start_step=step)
            except Exception:
                pass
            _stop_event.wait(2.0)

    if os.environ.get('AUTOCLIP_DISABLE_BG_THREAD') != '1':
        threading.Thread(target=_pm_retry_scheduler_loop, name='autoclip-pm-retry-worker', daemon=True).start()

    @app.get('/studio-api/channels/processing')
    def api_list_channel_processing():
        with conn() as c:
            return list_channel_processing_rows(c, Path(data_dir))

    @app.put('/studio-api/channels/{cid}/processing-prefs')
    def api_update_channel_processing_prefs(cid: str, b: dict):
        try:
            with conn() as c:
                return update_channel_processing_prefs(
                    c,
                    cid,
                    layout=b.get('layout'),
                    publish_mode=b.get('publish_mode'),
                )
        except KeyError as exc:
            raise HTTPException(404, str(exc))
        except AutomationRuleError as exc:
            raise HTTPException(400, str(exc))

    @app.post('/studio-api/channels/{cid}/run-now')
    def api_channel_run_now(cid: str):
        with conn() as c:
            ch = c.execute('SELECT id, name FROM channels WHERE id=?', (cid,)).fetchone()
            if not ch:
                raise HTTPException(404, f"Channel '{cid}' not found.")
            row = c.execute('SELECT current_step FROM channel_processing_state WHERE channel_id=?', (cid,)).fetchone()
            step = int(row['current_step'] or 1) if row else 1
        started = _spawn_channel_worker(cid, start_step=step)
        return {
            'ok': True,
            'started': started,
            'message': f"Started {ch['name']} from Point 0{step}." if started else f"Queued {ch['name']} (waiting for free worker slot).",
        }

    @app.post('/studio-api/channels/{cid}/pause')
    def api_channel_pause(cid: str):
        try:
            with conn() as c:
                return pause_channel_processing(c, cid)
        except KeyError as exc:
            raise HTTPException(404, str(exc))

    @app.post('/studio-api/channels/{cid}/resume')
    def api_channel_resume(cid: str):
        try:
            with conn() as c:
                return resume_channel_processing(c, cid)
        except KeyError as exc:
            raise HTTPException(404, str(exc))

    @app.post('/studio-api/channels/{cid}/retry')
    def api_channel_retry_now(cid: str):
        try:
            with conn() as c:
                res = prepare_channel_manual_retry(c, cid)
            _spawn_channel_worker(cid, start_step=res['step'])
            return res
        except KeyError as exc:
            raise HTTPException(404, str(exc))

    @app.post('/studio-api/channels/{cid}/clear-cache')
    def api_channel_clear_cache(cid: str, b: dict | None = None):
        payload = b or {}
        try:
            with conn() as c:
                return clear_channel_cache_storage(c, Path(data_dir), cid, mode=str(payload.get('mode', 'safe')))
        except KeyError as exc:
            raise HTTPException(404, str(exc))

    @app.post('/studio-api/cache/master-clear')
    def api_master_clear_cache():
        with conn() as c:
            return master_clear_cache_storage(c, Path(data_dir))

    @app.post('/studio-api/settings/processing-options')
    def api_update_processing_options(b: dict):
        with conn() as c:
            st = update_processing_settings(
                c,
                auto_retry_enabled=b.get('auto_retry_enabled'),
                auto_recover_enabled=b.get('auto_recover_enabled'),
                max_concurrent_workers=b.get('max_concurrent_workers'),
            )
        return {'ok': True, 'settings': st, 'message': 'Updated Channel Processing Monitor settings.'}


    @app.post('/studio-api/channels/{cid}/randomize-prefs')
    def api_randomize_channel_prefs(cid: str, b: dict | None = None):
        payload = b or {}
        has_facecam = bool(payload.get('has_facecam', True))
        try:
            with conn() as c:
                return randomize_channel_processing_prefs(c, cid, has_facecam=has_facecam)
        except KeyError as exc:
            raise HTTPException(404, str(exc))

    # --- Memorized Delete Processing & Fast-Resume Cache ---
    def _ensure_memorized_table(c):
        c.execute("""
            CREATE TABLE IF NOT EXISTS memorized_processing_cache (
                channel_id TEXT PRIMARY KEY,
                snapshot_json TEXT NOT NULL,
                saved_at REAL NOT NULL
            )
        """)

    def _memorize_dir() -> Path:
        d = Path(data_dir) / "cache" / "memorized"
        d.mkdir(parents=True, exist_ok=True)
        return d

    def _save_memorized_checkpoint(c, cid: str) -> dict:
        _ensure_memorized_table(c)
        snap = {
            "channel_id": cid,
            "current_step": 1,
            "progress": 0,
            "layout": "splite50",
            "publish_mode": "auto_usa_peak",
            "status_message": "",
            "saved_at": time.time(),
        }
        try:
            row = c.execute("SELECT * FROM channels WHERE id=?", (cid,)).fetchone()
            if row:
                rd = dict(row)
                for k in ("layout", "publish_mode", "keywords", "idol_url", "yt_channel_id", "name"):
                    if k in rd and rd[k] is not None:
                        snap[k] = rd[k]
        except Exception:
            pass
        try:
            st_row = c.execute("SELECT * FROM channel_processing_state WHERE channel_id=?", (cid,)).fetchone()
            if st_row:
                sd = dict(st_row)
                for k in (
                    "current_step",
                    "progress",
                    "layout",
                    "publish_mode",
                    "status_message",
                    "source_url",
                    "source_path",
                    "transcript_path",
                    "facecam_json",
                    "stage_timings_json",
                ):
                    if k in sd and sd[k] is not None:
                        snap[k] = sd[k]
        except Exception:
            pass
        snap["saved_at"] = time.time()
        raw = json.dumps(snap, ensure_ascii=False)
        c.execute(
            "INSERT OR REPLACE INTO memorized_processing_cache(channel_id, snapshot_json, saved_at) VALUES(?,?,?)",
            (cid, raw, snap["saved_at"]),
        )
        (_memorize_dir() / f"{cid}.json").write_text(raw, encoding="utf-8")
        return snap

    def _load_memorized_checkpoint(c, cid: str) -> dict | None:
        _ensure_memorized_table(c)
        row = c.execute("SELECT snapshot_json FROM memorized_processing_cache WHERE channel_id=?", (cid,)).fetchone()
        if row and row[0]:
            try:
                return json.loads(row[0])
            except Exception:
                pass
        fp = _memorize_dir() / f"{cid}.json"
        if fp.is_file():
            try:
                return json.loads(fp.read_text(encoding="utf-8"))
            except Exception:
                pass
        return None

    def _purge_memorized_checkpoint(c, cid: str | None = None) -> int:
        _ensure_memorized_table(c)
        if cid:
            cur = c.execute("DELETE FROM memorized_processing_cache WHERE channel_id=?", (cid,))
            (_memorize_dir() / f"{cid}.json").unlink(missing_ok=True)
            return cur.rowcount or 0
        cur = c.execute("DELETE FROM memorized_processing_cache")
        for f in _memorize_dir().glob("*.json"):
            f.unlink(missing_ok=True)
        return cur.rowcount or 0

    def _reset_channel_to_unstarted_idle(c, cid: str) -> None:
        cols = {r[1] for r in c.execute("PRAGMA table_info(channel_processing_state)").fetchall()}
        defaults = {
            "status": "idle",
            "current_step": 1,
            "progress": 0,
            "elapsed_seconds": 0.0,
            "started_at": None,
            "finished_at": None,
            "has_error": 0,
            "retry_count": 0,
            "next_retry_at": None,
            "error_message": "",
            "last_error": "",
            "status_message": "",
            "stage": "idle",
            "active": 0,
            "is_running": 0,
            "paused": 0,
            "updated_at": time.time(),
        }
        sets, vals = [], []
        for k, v in defaults.items():
            if k in cols:
                sets.append(f"{k}=?")
                vals.append(v)
        if sets:
            vals.append(cid)
            c.execute(f"UPDATE channel_processing_state SET {', '.join(sets)} WHERE channel_id=?", vals)

    @app.post('/studio-api/channels/{cid}/delete-processing')
    def api_channel_delete_processing(cid: str):
        with conn() as c:
            ch = c.execute("SELECT id, name FROM channels WHERE id=?", (cid,)).fetchone()
            if not ch:
                raise HTTPException(404, "Channel not found")
            snap = _save_memorized_checkpoint(c, cid)
            _reset_channel_to_unstarted_idle(c, cid)
            c.commit()
        try:
            api_channel_pause(cid)
        except Exception:
            pass
        with conn() as c:
            _reset_channel_to_unstarted_idle(c, cid)
            c.commit()
        return {
            "ok": True,
            "channel_id": cid,
            "reset_to_idle": True,
            "memorized": snap,
            "message": f"Reset {ch['name']} to unstarted idle state (checkpoint memorized in cache).",
        }
    @app.middleware("http")
    async def _memorized_checkpoint_middleware(request: Request, call_next):
        path = request.url.path
        if request.method == "POST" and path.startswith("/studio-api/channels/"):
            parts = path.split("/")
            if len(parts) == 5 and parts[4] in ("run-now", "resume"):
                cid = parts[3]
                try:
                    with conn() as c:
                        snap = _load_memorized_checkpoint(c, cid)
                        if snap:
                            c.execute(
                                "UPDATE channel_processing_state SET current_step=?, progress=?, layout=COALESCE(?, layout), publish_mode=COALESCE(?, publish_mode), status_message=? WHERE channel_id=?",
                                (
                                    int(snap.get("current_step") or 1),
                                    int(snap.get("progress") or 0),
                                    snap.get("layout"),
                                    snap.get("publish_mode"),
                                    f"⚡ Fast-resuming from memorized Step 0{snap.get('current_step', 1)} ({snap.get('progress', 0)}%)...",
                                    cid,
                                ),
                            )
                            c.commit()
                except Exception:
                    pass
        response = await call_next(request)
        if request.method == "POST":
            if path.startswith("/studio-api/channels/") and path.endswith("/clear-cache"):
                parts = path.split("/")
                if len(parts) == 5:
                    try:
                        with conn() as c:
                            _purge_memorized_checkpoint(c, parts[3])
                            c.commit()
                    except Exception:
                        pass
            elif path == "/studio-api/cache/master-clear":
                try:
                    with conn() as c:
                        _purge_memorized_checkpoint(c, None)
                        c.commit()
                except Exception:
                    pass
        return response
