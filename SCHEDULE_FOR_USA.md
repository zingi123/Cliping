# SCHEDULE FOR USA

Paste this into Gemini CLI after Phase 03 is in the project:

```text
Read SCHEDULE_FOR_USA.md, AutoClipping-Studio-Master-Workflow.md and NEEDS_SETUP.md.
Do this file only. Build only what works without credentials. No fake OAuth, upload or publishing code.
Make few tool calls. Run the tests, list changed files, then STOP.
```

## 0. Rules for the agent
1. Extend `studio_api.py` and `studio.js`. Do not rewrite the Studio. Keep existing data.
2. Add numbered migrations (next version after the last one in `run_migrations`).
3. Anything that needs OAuth, a YouTube upload or Drive: write it in `NEEDS_SETUP.md` and show "Needs setup" in the UI. No fake success.
4. SFX / mix / mastering stays `SKIPPED_FOR_LATER`.
5. Mark anything not verified as `UNVERIFIED`. Never write "working" for untested code.

## 1. Main rule: channels never publish at the same minute
When a channel is added, it gets a time offset. Its videos are scheduled at the slot times below plus that offset. Videos are only really posted after credentials exist; until then the app only computes and stores the times.

Settings (global, editable, stored in a new `studio_settings` table):
- `stagger_step_minutes` = 10
- `stagger_max_minutes` = 50
- Offsets in one lap: 0, 10, 20, 30, 40, 50 (6 offsets).

Assigning an offset when a channel is created:
1. Take the lowest offset not used by an existing channel.
2. If all 6 are used, wrap back to 0 and start a new lap. Show a warning that two channels now share the same minute.
3. Optional setting `wrap_shift_minutes` (default 0). If set to 5, the second lap uses 5, 15, 25 and so on, so no two channels share a minute.
4. Store the offset on the channel (`channels.stagger_offset_min`). Deleting a channel does NOT change other channels' offsets (their scheduled times must not move). The user can change an offset by hand (0 to max).

Example with First slot 12:00 local time:

| Channel | Offset | First slot |
|---|---|---|
| 1 | 0 | 12:00 |
| 2 | +10 | 12:10 |
| 3 | +20 | 12:20 |
| 4 | +30 | 12:30 |
| 5 | +40 | 12:40 (last of 5, so it is the latest) |
| 6 | +50 | 12:50 |
| 7 | wraps to 0 | 12:00 (warning) |

The same offset applies to First, Second and Third every day.

## 2. USA time handling
- Language of titles, descriptions and `.srt`: English. No background box on subtitles.
- Channel timezone: `channel_preferences.timezone` (for example `America/New_York`).
- Slot base times are local wall-clock times the user edits. Defaults 12:00, 17:00, 20:00 are placeholders. They are NOT research results (`UNVERIFIED`). Real timing comes from the channel's own analytics later.
- Compute `local time + offset`, then convert to UTC with `zoneinfo` so daylight saving is correct. Store both `scheduled_local` and `scheduled_utc`.
- Windows has no timezone database by default: add `tzdata` to `requirements.txt` and test it.

## 3. Ordering rules (from `config/channel_rules.json`)
| Rule | Behaviour |
|---|---|
| Start volume | 1 to 2 clips per day per channel |
| Raised volume | 3 to 5 per day only after the user sets `volume_unlocked = true` on the channel |
| Batch | One live gives 8 to 9 clips over about 3 days |
| Spread | Different times of day, never all at once |
| Same source | Never in two consecutive slots of one channel |
| Same clip on two channels | Block it (channel_rules: do not post the same clips on several channels) |
| Slot collision | Never overwrite silently. Stable ids |

Names: `Day_01/First`, `Day_01/Second`, `Day_01/Third`, `Day_02/First`. Slots per day configurable (default 3).

## 4. States and review gate
```
draft -> needs_review -> approved -> queued -> uploading -> published
                                        \-> failed (retry)
any state -> blocked_needs_setup (OAuth or Drive missing)
```
`queued` is reachable only from `approved`. Approval needs all seven checks ticked and stored:
1. Title short, one emoji at most.
2. Description has the credit and link to the original channel.
3. Hashtags reviewed.
4. Hook: setup or payoff in the first 3 seconds, no intro.
5. `.srt` English, no background box.
6. Permission or transformative value noted (commentary, translation, analysis).
7. Music royalty-free or muted.

Dry run: `queued` writes a preview manifest only. Every change goes to `audit_events`.

## 5. Build list
- Migration: `channels.stagger_offset_min`, `studio_settings`, `schedule` columns (`slot_time`, `scheduled_local`, `scheduled_utc`, `review_state`, `review_checks` JSON, `source_video_id`, `dry_run`), `channel_preferences.volume_unlocked`.
- Routes (per channel, validated, 404 for unknown channel): `GET/POST /studio-api/channels/{cid}/queue`, `POST .../queue/{id}/review`, `POST .../queue/{id}/approve`, `POST .../queue/{id}/dry-run`, `GET/PUT /studio-api/settings/schedule`.
- UI: Content Calendar page and channel Calendar tab show the Day_XX grid with each channel's real time (with offset), the review checklist, and a disabled "Publish" button reading "Needs setup".
- Setup checklist panel in Settings / Integrations.

## 6. Tests the agent must add
- Offsets: channels 1 to 5 get 0, 10, 20, 30, 40. Channel 6 gets 50. Channel 7 wraps to 0 with a warning.
- After deleting channel 2, a new channel takes offset 10. Other channels do not change.
- `wrap_shift_minutes = 5` makes lap 2 use 5, 15, 25.
- No two of the first 6 channels share the same minute in the same slot.
- Local time plus offset converts to the right UTC across a daylight saving change (for example around 2027-03-14 and 2027-11-07; check the dates).
- Same source in consecutive slots is rejected. Same clip on two channels is blocked.
- Volume limit holds until `volume_unlocked` is set. `queued` needs a complete review.
- Dry run writes a manifest and uploads nothing. Deleting a channel removes only its queue.

## 7. Manual setup checklist (you do this, the agent only documents it)
- [ ] `YOUTUBE_API_KEY` (YouTube Data API v3)
- [ ] Google Cloud project with YouTube Data API v3, YouTube Analytics API and Drive API enabled
- [ ] OAuth consent screen (External), your Google account as a Test user
- [ ] OAuth 2.0 client (`client_id`, `client_secret`). Create it only when the OAuth code exists, because the client type depends on it
- [ ] Scopes `https://www.googleapis.com/auth/drive.file` and `https://www.googleapis.com/auth/youtube.upload`
- [ ] Secrets only in `.env`, never committed
- [ ] SFX / mix / mastering: `SKIPPED_FOR_LATER`

## 8. Known risks to write into `NEEDS_SETUP.md` (all `UNVERIFIED`, check Google's docs)
- **Your computer must be on.** If the app itself waits and posts at the scheduled time, nothing is posted while the PC is off. The YouTube API may support uploading a video as private with a `publishAt` time so YouTube publishes it. Check this before choosing a design.
- **Upload quota is per Google Cloud project.** If all channels share one project, many uploads per day may exceed the default quota. Check the quota cost of an upload before planning 5 channels with 3 clips a day.
- **Testing-mode OAuth tokens can expire quickly.**
- **Copyright:** editing a clip does not make reuse legal. Get permission and credit the source.
- **No promise of "viral".** The title and hook patterns in `channel_rules.json` come from a small sample of 13 Shorts.

## 9. Finish
Report four lists: implemented and tested, UI only or mocked, needs your credentials, intentionally disabled. Include test commands and results. Then STOP.
