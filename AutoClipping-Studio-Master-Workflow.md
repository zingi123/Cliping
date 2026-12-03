Read AutoClipping-Studio-Master-Workflow.md fully.
Execute phases in order, one phase at a time.
Build ONLY what can be done and tested without external credentials.
For anything you cannot do (OAuth, API keys, real render, upload, publishing),
do NOT write fake code. Instead create or append to NEEDS_SETUP.md in the project root.
For each item write:
- Phase and feature name
- Why it cannot be done by you (what is missing)
- Exact steps I must do manually
- Which file/function will need to be added after that
- How to test it after setup
After each phase: run tests, update NEEDS_SETUP.md, then STOP and wait for me.
Never claim "working" for anything not tested.
# AutoClipping Studio — Master Workflow & Prompt Pack

**Purpose:** a source-grounded, phased plan for extending the existing DigiRG Cloud project without replacing its working clipping engine.

## How to use this pack

1. Give the coding agent `00_MASTER_PROJECT_BRIEF.txt` first.
2. Give one phase prompt at a time, in numerical order.
3. Do not skip the source audit. Require a report and tests after each phase.
4. Keep media rendering and real publishing disabled until you explicitly approve those later phases.
5. Keep a backup of the original ZIP before every major change.

## Existing project baseline (from supplied `cliping(1).zip`)

- README identifies DigiRG Cloud as a local-first AI video clip engine.
- Documented inputs: YouTube, Twitch, Kick, and local MP4.
- Documented pipeline: audio analysis, YouTube captions or Whisper fallback, signal/high-impact scoring, sentence boundary snapping, vertical rendering, animated subtitles.
- Documented UI/engine features: 11 layouts, 5 caption styles, saved clip editing, Creator Radar, live clipping, phone remote.
- Main files visible in archive include `app.py`, `app.js`, `index.html`, `creators.py`, `curation.py`, `captions.py`, `styling.py`, `layouts.py`, `jobs.py`, `live/`, and tests.
- `docs/DEVELOPMENT-HANDOFF.md` explicitly says publishing, durable cloud queues, and some advanced features are separate future work.

> Treat README and handoff as documented claims, then verify current source and tests before implementation. Do not assume every documented feature is fully operational.

## Complete desired user workflow

```text
Add YouTube Channel
  ├─ Enter channel URL (required)
  ├─ Add content keywords/topics (required)
  ├─ Optional: preferred/excluded creators, language, logo, notes
  ├─ Optional: connect YouTube OAuth for private analytics/publishing
  └─ Connect Google Drive (warn; allow skip for now)
       ↓
Open a Channel
  ├─ Dedicated overview and analytics dashboard
  ├─ Views/subscribers/performance graphs from authorized API data
  ├─ Channel-specific keywords and settings
  └─ Channel-specific saved style profile
       ↓
Discover Content
  ├─ Randomly select one saved keyword OR show 5–10 topic options
  ├─ Expand into relevant topic angles
  ├─ Find relevant famous creators and sources
  ├─ Put relevant LIVE sources first when available
  ├─ Otherwise show recent published videos
  ├─ Exclude source IDs used in last 7 days for this channel
  └─ User selects one source and sends it to Clipping Studio
       ↓
Unified Clipping Studio
  ├─ One place with Video and Live source modes
  ├─ Reuse existing engine and correct legacy pipeline
  ├─ Apply the selected channel style profile
  └─ FIRST RELEASE: handoff/UI only; do not render until approved
       ↓
Metadata (later approved phase)
  ├─ Generate title
  ├─ Generate description
  ├─ Generate relevant hashtags
  └─ User reviews and approves
       ↓
Google Drive (later approved phase)
  └─ AutoClipping Studio / Channel / Day_01 / First|Second|Third
       ├─ MP4 video
       ├─ SRT subtitles
       └─ Markdown metadata (title, description, hashtags, source)
       ↓
Ordered Scheduler (later approved phase)
  ├─ User configures First / Second / Third posting times
  ├─ Queue reads assets in day + slot order
  ├─ Upload to the correct authorized YouTube channel
  ├─ Schedule and store video ID/status
  ├─ Retry safely; never duplicate on retry
  └─ Continue to next slot/day; notify when queue is empty
```

## Important product rules

- Each channel has isolated keywords, analytics, source history, style profile, Drive folder, and publishing schedule.
- Entering a channel URL does not authorize channel management. OAuth is separate.
- Google Drive connection is strongly recommended for the requested automated handoff, but can be skipped; show what becomes unavailable.
- “7-day rule” means do not recommend the same source/video ID again within seven days for that channel. It does not mean every video must be seven days old.
- Live-first means show relevant active live streams at the top if found; if none are found, show video results.
- User manually chooses a source. No automatic clipping or publishing without later explicit approval.
- Keep visual style settings separate from engine logic. Save font, animation, captions, logo/watermark and placement.
- AI metadata must describe the actual clip and use a configurable provider. Free API tiers have limits and can change.
- YouTube Analytics and publishing require OAuth and supported API scopes.
- Store Google Drive file IDs and YouTube video IDs; filenames alone are not reliable identifiers.
- Use timezone-aware schedules, idempotent jobs, retries, and audit logs.

## Phase order

1. **00 Master Project Brief** — `00_MASTER_PROJECT_BRIEF.txt`
2. **01 Source Audit And Baseline** — `01_SOURCE_AUDIT_AND_BASELINE.txt`
3. **02 Product Navigation And Ui** — `02_PRODUCT_NAVIGATION_AND_UI.txt`
4. **03 Channel Setup And Data Model** — `03_CHANNEL_SETUP_AND_DATA_MODEL.txt`
5. **04 Channel Analytics** — `04_CHANNEL_ANALYTICS.txt`
6. **05 Keyword Topic And Creator Discovery** — `05_KEYWORD_TOPIC_AND_CREATOR_DISCOVERY.txt`
7. **06 Unified Video And Live Clipping Handoff** — `06_UNIFIED_VIDEO_AND_LIVE_CLIPPING_HANDOFF.txt`
8. **07 Channel Style Profiles** — `07_CHANNEL_STYLE_PROFILES.txt`
9. **08 Ai Title Description And Hashtags** — `08_AI_TITLE_DESCRIPTION_AND_HASHTAGS.txt`
10. **09 Google Drive Folder And File Organization** — `09_GOOGLE_DRIVE_FOLDER_AND_FILE_ORGANIZATION.txt`
11. **10 Scheduled Youtube Auto Publishing** — `10_SCHEDULED_YOUTUBE_AUTO_PUBLISHING.txt`
12. **11 Notifications And Error States** — `11_NOTIFICATIONS_AND_ERROR_STATES.txt`
13. **12 Testing Security And Release** — `12_TESTING_SECURITY_AND_RELEASE.txt`

## Phase prompts

### 00_MASTER_PROJECT_BRIEF.txt

```text
You are the lead product designer and senior full-stack engineer working on my EXISTING DigiRG Cloud / Auto Clipping project. Read the whole repository before changing anything. The supplied project is a local-first Python application whose README describes a FastAPI-style local web app, HTML/CSS/JavaScript frontend, yt-dlp source ingestion, FFmpeg rendering, YouTube captions or Faster-Whisper transcription, highlight scoring, 11 layouts, 5 caption styles, saved clip editing, Creator Radar, and Twitch/YouTube live clipping. Verify the actual files and routes in this checkout; do not assume this brief is more accurate than the code.

PRODUCT GOAL
Evolve the existing app into AutoClipping Studio: multi-YouTube-channel management, per-channel analytics, keyword-based creator/topic discovery, a unified video/live source selection area, reusable per-channel visual style profiles, an organized Google Drive clip library, AI-generated metadata, and scheduled YouTube publishing.

NON-NEGOTIABLE RULES
1. Preserve the existing clipping engine and working features. Do not replace it with a mock implementation or rebuild the app in another framework without a strong technical reason.
2. First inspect architecture, entry points, API routes, database, frontend, tests, and existing clipping/style/live/creator functions. Produce an audit and implementation plan before editing.
3. Work in small phases. After each phase, run relevant tests and report changed files, tests, known gaps, and rollback instructions.
4. Do not claim an API integration works unless it is implemented and tested with valid credentials. Clearly label mock/demo data.
5. Never commit secrets, OAuth tokens, API keys, `.env`, or private credentials. Use environment variables and secure token storage.
6. Respect YouTube API terms, OAuth scopes, quotas, copyright, source access, and platform restrictions. A public channel URL is not authorization to upload or manage that channel.
7. Do not claim a clip is “viral” or that an AI score predicts virality. Describe scores as heuristic relevance/quality signals.
8. IMPORTANT RELEASE GATE: For the first delivery, implement the product structure, UI, channel data model, workflow planning, and safe integration boundaries only. Do NOT automatically download/process/render/export videos, generate final video files, or publish anything until I explicitly approve that later phase.
9. The user prefers clear, beautiful Aurora-inspired dark UI: navy/charcoal surfaces, restrained purple and cyan accents, readable charts, clean spacing, strong hierarchy, responsive layout. Avoid clutter and excessive glow.
10. Keep the current Python backend and frontend stack if feasible. Determine the actual stack from source; do not assume React/Next.js.

DELIVERABLES
A) Source-grounded architecture audit.
B) Phased implementation with separate commits or clearly separated changes.
C) Updated documentation explaining setup, configuration, workflows, and limitations.
D) Tests for each implemented phase.
E) Final ZIP containing the updated project, excluding virtual environments, caches, credentials, and generated large media unless requested.
F) A final report separating implemented, simulated, pending credentials, and intentionally disabled functions.

Before coding, ask only questions that block safe implementation. Otherwise use sensible defaults and document them.
```

### 01_SOURCE_AUDIT_AND_BASELINE.txt

```text
PHASE 1 — SOURCE CODE AUDIT AND BASELINE

Inspect the complete existing repository before modifying it. Start with README, requirements, app entry point, route definitions, frontend files, database/job storage, creator discovery, live clipping, styling/captions/layouts, saved clip editing, and tests.

Tasks:
- Map the current architecture and startup path.
- List every existing user-facing feature and its actual implementation file/API route.
- Identify how standard video clipping currently works, how live clipping works, and whether they share an engine or are separate paths.
- Identify how caption presets, animation, layouts, watermark/logo, and saved edits are currently represented and persisted.
- Identify the existing Creator Radar behavior and its limitations.
- Inspect SQLite schema and migration approach.
- Run existing tests and syntax checks without triggering expensive media downloads.
- Identify missing dependencies, fragile areas, security risks, and any duplicated functionality.
- Do not change product behavior in this phase.

Output:
1. Architecture diagram in Mermaid.
2. Table: feature → current file/module → current API/UI → status.
3. Existing routes and database schema summary.
4. Test baseline with exact pass/fail results.
5. Proposed migration plan that preserves backwards compatibility.
6. Risks and questions that require owner approval.

Do not invent features that are not in the source. Distinguish verified facts from recommendations.
```

### 02_PRODUCT_NAVIGATION_AND_UI.txt

```text
PHASE 2 — AUTCLIPPING STUDIO INFORMATION ARCHITECTURE AND UI

Design a polished responsive web app named AutoClipping Studio using the existing frontend technology. Keep the current app accessible and preserve the existing clipping page while adding the Studio experience.

Visual direction: premium Aurora-inspired dark SaaS UI; deep navy/charcoal background, restrained purple/cyan accents, clean cards, subtle borders, readable typography, accessible contrast, responsive sidebar, clear empty/loading/error states. Use the supplied screenshot as visual inspiration, not as a rigid copy.

Primary navigation:
- Overview
- My Channels
- Discovery
- Clipping Studio
- Clip Library
- Content Calendar
- Analytics
- Style Studio
- Settings / Integrations

Dashboard:
- connected channel count, views, subscribers, clips in library, scheduled posts, recent activity
- cross-channel performance chart and channel comparison
- recent clips and upcoming schedule
- clear quick actions: Add Channel, Discover Content, Open Clipping Studio
- clearly label unavailable metrics as “Connect YouTube to load analytics”; never show invented live numbers as real data.

My Channels:
- channel cards with avatar, title, handle, connection state, keywords, subscriber/view metrics if authorized, last sync
- search/filter/sort
- add/edit/remove channel
- clicking a channel opens its own channel dashboard, not just a generic modal.

Channel workspace tabs:
Overview, Analytics, Discovery, Sources/Clips, Calendar, Style, Settings.
Always show active channel identity in the header to prevent cross-channel mistakes.

Build reusable components, responsive layout, keyboard-accessible controls, and consistent empty/error/loading states. Implement UI only where backend data is not yet available, with explicit demo labels. Do not create fake working buttons.
```

### 03_CHANNEL_SETUP_AND_DATA_MODEL.txt

```text
PHASE 3 — MULTI-CHANNEL SETUP AND DATA MODEL

Implement channel records that are independent from the existing global clipping settings.

Add Channel form:
Required:
- YouTube channel URL or channel ID
- one or more content keywords/topics
Optional and skippable:
- preferred creators
- excluded creators
- content language
- channel logo/avatar override
- notes / niche description
- default timezone and preferred publishing days

When a URL is entered, validate and resolve the channel identity using supported public metadata where possible. Do not imply that URL entry grants owner permissions. Show a clear optional/required connection step for Google OAuth when private analytics or publishing is requested. User can save a discovery-only channel without OAuth if public metadata is sufficient.

Google Drive connection should be shown as a separate integration status. Warn the user during channel setup that Drive is needed for the requested automated file handoff, but allow “Skip for now”. Explain exactly which features remain unavailable until connected.

Data model should support:
- channels
- channel_keywords
- channel_preferences
- oauth_connections (secure token references only; never raw secrets in frontend)
- channel_style_profiles
- discovery_runs
- discovered_sources
- source_usage_history (for 7-day duplicate/reuse cooldown)
- clip_assets / clip_metadata
- drive_folders / drive_file_refs
- publishing_schedule / publishing_jobs
- audit_events

Use migrations, stable IDs, timestamps, foreign keys, and per-channel ownership boundaries. Never store tokens in plain text in browser storage. Provide CRUD API routes with validation and tests. Do not break the existing jobs database; plan a safe migration or separate tables/database if more appropriate.
```

### 04_CHANNEL_ANALYTICS.txt

```text
PHASE 4 — PER-CHANNEL ANALYTICS DASHBOARD

When a user clicks a channel, open its dedicated analytics dashboard.

Metrics to display when authorized data exists:
- total channel views
- subscribers / subscriber changes where API permits
- watch time and other supported YouTube Analytics metrics
- video and Shorts performance
- date range controls: 7 days, 28/30 days, 90 days, custom if supported
- daily trend charts, top videos, recent uploads, engagement/performance summaries
- compare periods and show change percentages only when calculated from real comparable data.

Implementation:
- Use official YouTube Data API and YouTube Analytics API where appropriate.
- OAuth 2.0 must request minimum necessary scopes. Explain why scopes are needed.
- Respect quota, pagination, reporting delays, and API metric availability. Do not fabricate “real-time” values.
- Cache data with a visible last-updated timestamp and provide manual refresh with rate limiting.
- If channel is not authorized, show a beautiful connect prompt and optionally public channel metadata only.
- Handle revoked access, expired tokens, missing permissions, quota errors, and empty channels.

Provide a cross-channel overview but always retain a dedicated channel-level dashboard. Add tests for API adapters using mocked responses; never require a real key in CI.
```

### 05_KEYWORD_TOPIC_AND_CREATOR_DISCOVERY.txt

```text
PHASE 5 — KEYWORD-BASED RANDOM TOPIC AND CREATOR DISCOVERY

Purpose: from a selected channel's saved keywords, help the user discover a relevant topic and famous creators/sources to clip later.

Workflow:
1. User opens a channel and clicks “Discover Content”.
2. System reads only that channel's keywords and preferences.
3. Randomly select one keyword/topic OR optionally show 5–10 topic suggestions for user selection. Make this behavior configurable.
4. Expand the selected keyword into relevant topic angles/subtopics. Show why each suggestion matches the channel niche.
5. Search for well-known/relevant creators and public videos using supported APIs/providers. Show creator name, channel, title, thumbnail, URL, published date, view count if available, and source type.
6. Check live sources first. If a relevant creator is live, place live results in a clearly marked “Live now” section at the top. If no relevant live source is found, show recent published videos.
7. Apply a 7-day cooldown: do not recommend the same source/video ID again within seven days for that channel, unless user explicitly chooses “show again”. Store source IDs and selection timestamps per channel. Clarify that this is a reuse filter, not a guarantee that every upload is at least seven days old.
8. Allow manual selection, refresh, exclude creator, save for later, or send selected source to the Clipping Studio queue.

Discovery ranking can consider keyword relevance, creator relevance, freshness, public popularity signals, and live status. Explain ranking factors; do not claim popularity means permission to reuse.

Important constraints:
- Use official YouTube APIs where practical and respect quota limits.
- Search API cannot guarantee complete discovery of every famous creator.
- Do not scrape or bypass platform restrictions.
- Treat third-party sources as optional adapters with documented terms and availability.
- Do not download or render selected media in this phase. Selecting a source only creates a saved source record / handoff request.
- Clearly distinguish “discovered”, “selected”, “authorized/available”, and “ready for clipping”.

Deliver discovery UI, backend adapter interfaces, cooldown storage, tests, and an honest limitations panel.
```

### 06_UNIFIED_VIDEO_AND_LIVE_CLIPPING_HANDOFF.txt

```text
PHASE 6 — ONE CLIPPING STUDIO FOR VIDEO AND LIVE SOURCES (HANDOFF ONLY)

Create one Clipping Studio with two source modes in the same workspace:
- Video source
- Live source

A selected discovery result should be passed into this workspace with its channel and source metadata prefilled. Users can also paste a supported URL or choose an existing local source through the legacy workflow.

Show source details, destination channel, clip preferences, status, and a clear review step. Reuse the existing DigiRG Cloud clipping engine and its actual API routes/functions. Inspect the current code before wiring; do not guess endpoint names.

Preserve existing capabilities documented in the project where verified: YouTube/Twitch/Kick/local MP4 inputs, audio-first highlight analysis, captions/Whisper fallback, sentence snapping, vertical 9:16 rendering, existing layouts, caption styles, saved clip editing, and live clipping/chat spike detection. Verify which features are present in the current checkout.

RELEASE GATE: For this phase, implement the interface, source handoff, validation, and integration boundary only. Do not execute downloads, clipping, video rendering, or export yet. Keep the final “Start clipping” action disabled or clearly marked as awaiting owner approval until the user authorizes the processing phase.

Do not combine standard video and live processing into one imaginary engine if the source has separate pipelines. Route each source type to the correct existing implementation later. Add tests for source classification and channel association.
```

### 07_CHANNEL_STYLE_PROFILES.txt

```text
PHASE 7 — SAVED STYLE PROFILES PER CHANNEL

Create a Style Studio and persistent style profile for every channel. The user's request is to save only visual style and branding settings, not to duplicate the clipping engine.

Profile fields:
- caption font family, font size, weight
- base text color, active-word/highlight color
- outline, shadow, background/highlight box
- caption position and alignment
- word-by-word animation and animation speed
- caption preset/template
- watermark/logo image reference, size, opacity, position, margins
- intro/outro only if supported by the existing engine and later approved
- selected video layout/aspect options only where compatible with current engine

Requirements:
- Create, rename, duplicate, preview, set default, and delete profiles.
- Each channel has its own default profile and optional per-project override.
- When a channel is selected, its saved profile is automatically selected in the UI; do not render a video in this phase.
- Show a preview using a static sample/mock frame and label it preview-only.
- Reuse existing caption/style/layout code and data structures where possible. Do not create conflicting parallel style engines.
- Validate logo file type/size and store a safe local/Drive reference, not a public arbitrary path.
- Add migration and tests ensuring one channel's style never leaks into another channel.
```

### 08_AI_TITLE_DESCRIPTION_AND_HASHTAGS.txt

```text
PHASE 8 — AI METADATA GENERATION (TEXT ONLY)

For a selected source or later-created clip, generate a metadata package:
- title
- short hook (optional)
- description
- relevant hashtags (small, focused set)
- optional tags/keywords
- source creator attribution note / rights reminder where appropriate
- language

Provider architecture:
- Use a provider adapter so Gemini or another model can be configured without coupling the app to one vendor.
- Prefer a free tier only when its current terms, limits, and data handling are suitable. Do not promise an unlimited free API.
- API keys belong in server-side environment variables or secure settings, never frontend code.
- Include timeout, retry with backoff, quota/error handling, model selection, and a deterministic fallback template if AI is unavailable.
- Do not send private user files or sensitive data to an external model without explicit configuration/consent.

Prompt rules:
- Metadata must match the actual source/clip; do not invent events or claims.
- Avoid keyword stuffing and unrelated hashtags.
- Generate title and description in the channel's configured language.
- Allow edit/regenerate/approve.
- Save approved metadata as structured data and later as a Markdown file alongside the asset.

For this phase, implement text generation and review only. No video render or publishing.
```

### 09_GOOGLE_DRIVE_FOLDER_AND_FILE_ORGANIZATION.txt

```text
PHASE 9 — GOOGLE DRIVE STORAGE AND DAY-BY-DAY QUEUE

Connect Google Drive through OAuth. Explain requested permissions and request the narrowest supported scopes. Allow disconnect/revoke and handle expired/revoked access.

Create a root folder, for example AutoClipping Studio, then a folder per channel, then day folders:
AutoClipping Studio/
  Channel_Name/
    Day_01/
      First.mp4
      First.srt
      First.md
      Second.mp4
      Second.srt
      Second.md
      Third.mp4
      Third.srt
      Third.md
    Day_02/
      First.mp4
      First.srt
      First.md
      ...

Each Markdown file should contain approved title, description, hashtags, source URL, channel, selected style profile, language, and optional publishing notes. Keep SRT as a separate subtitle file. Keep a manifest/metadata record in the app database mapping channel, day, slot order, Drive file IDs, and publishing status.

Ordering:
- Each day has ordered slots: First, Second, Third (configurable count later).
- New assets are assigned to the next available slot for the correct channel/day.
- Never overwrite an existing asset silently. Use stable file IDs and collision-safe naming.
- Use resumable upload for large video files; show upload progress and retry safely.
- Verify upload completion and file IDs before marking an asset “Stored”.
- If Drive is disconnected, keep a local pending state and show a clear reconnect action; do not lose files.

For the first delivery, build connection UX, folder planning, manifest/data model, and mocked adapter tests only. Do not upload actual video files until the owner approves the processing/storage phase.
```

### 10_SCHEDULED_YOUTUBE_AUTO_PUBLISHING.txt

```text
PHASE 10 — ORDERED SCHEDULED PUBLISHING FROM GOOGLE DRIVE

This is a later, explicitly gated feature. Do not enable publishing until the owner approves and YouTube OAuth is connected with the required permissions.

Workflow:
1. User configures channel timezone and posting schedule for slots First, Second, Third (each slot has editable time and optional days of week).
2. Publisher reads that channel's Drive manifest and selects the next ready asset in strict order: Day_01 First → Day_01 Second → Day_01 Third → Day_02 First → ...
3. For each asset, verify MP4 exists, metadata Markdown is approved, SRT exists if required, channel destination matches, and item is not already published.
4. Upload to the correct YouTube channel using official API/OAuth. Use resumable upload for large files.
5. Set title, description, hashtags, privacy status, and scheduled publish time according to supported YouTube API behavior. Do not assume SRT can be attached in the same upload request; implement subtitle upload through the appropriate supported captions API flow and handle it separately.
6. Persist upload ID/video ID, schedule time, status, retry count, and error. Make jobs idempotent so a retry never creates duplicate posts.
7. After success, mark asset published and advance to the next item. On failure, pause or retry according to user settings and notify the user.
8. When all queued files are exhausted, notify user. If repeat mode is later enabled, restart at Day_01 only after explicit user configuration; never loop unexpectedly.

UI:
- per-channel schedule editor
- First/Second/Third slot time controls
- timezone display
- queue order preview
- edit/pause/resume/skip/retry
- calendar view
- publishing history and failure alerts
- clear “Publish now” confirmation

Security and platform compliance:
- OAuth tokens stored securely server-side.
- Respect YouTube API quota, upload limits, privacy requirements, and channel authorization.
- Clearly show if a Google API project has unverified-app limitations or upload restrictions.
- Never publish without explicit user approval of the content and schedule.

Build a dry-run scheduler first. Dry run must show what would publish next without uploading anything.
```

### 11_NOTIFICATIONS_AND_ERROR_STATES.txt

```text
PHASE 11 — ALERTS, NOTIFICATIONS, AND RECOVERY

Provide useful alerts for:
- YouTube channel added but not OAuth-connected (analytics/publishing unavailable)
- Google Drive not connected (automated storage handoff unavailable)
- API quota exhausted / rate limited
- OAuth expired or revoked
- source unavailable or live stream ended
- source already used inside the 7-day cooldown
- AI metadata provider unavailable
- Drive upload failed / storage quota full
- missing MP4, SRT, or Markdown metadata
- scheduled post failed, delayed, or completed
- queue empty

Each alert should explain: what happened, what still works, and one clear next action. Do not block channel creation if optional integrations are skipped. Distinguish required fields from optional connections. Add in-app notification center and per-channel status indicators. Email/push notifications are out of scope unless separately approved.

Implement robust logs without secrets or private tokens. Add tests for each recoverable error state.
```

### 12_TESTING_SECURITY_AND_RELEASE.txt

```text
PHASE 12 — INTEGRATION TESTS, SECURITY REVIEW, AND ZIP RELEASE

Before delivery:
- Run all existing unit and integration tests that do not require external media/API credentials.
- Add tests for channel CRUD, channel isolation, keyword storage, 7-day source cooldown, live-first result ordering, style profile persistence, Drive manifest ordering, dry-run scheduler idempotency, OAuth error handling, and API adapter mocks.
- Check Python compilation and JavaScript syntax.
- Verify existing clipping routes and saved-clip editing remain intact. Do not run a real clip render unless explicitly authorized.
- Check that no secrets, `.env`, OAuth tokens, private keys, virtual environments, `__pycache__`, or huge generated media are included in ZIP.
- Update README with exact setup instructions, environment variable names (without values), OAuth setup steps, API quota caveats, and feature status.
- Create a clean ZIP of the updated source.

Final report must have four separate lists:
1. Implemented and tested.
2. UI-only or mocked.
3. Requires user credentials / external API configuration.
4. Intentionally disabled pending owner approval.

Include exact test commands and outcomes, changed file list, migration/backup instructions, and known limitations. Never say “fully working” if only a UI mockup or adapter stub exists.
```
