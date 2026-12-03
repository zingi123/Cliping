# NEEDS SETUP & KNOWN RISKS (`UNVERIFIED`)

## 1. Manual Setup Checklist (User Action Required)
- [x] Google Cloud project created with **YouTube Data API v3**, **YouTube Analytics API**, and **Drive API** enabled
- [x] `YOUTUBE_API_KEY` generated and restricted to **YouTube Data API v3**
- [x] OAuth consent screen configured as **External** (`Testing` mode) with your Google account added as a **Test user**
- [ ] Save `YOUTUBE_API_KEY=...` in local `.env` (never commit `.env` to git) and restart Studio to verify Analytics loads
- [ ] Create OAuth 2.0 client (`client_id`, `client_secret`) **only after** real OAuth handler code exists (client type depends on code)
- [ ] Configure OAuth scopes:
  - `https://www.googleapis.com/auth/drive.file`
  - `https://www.googleapis.com/auth/youtube.upload`
- [ ] Add `tzdata` to `requirements.txt` on Windows so `zoneinfo` resolves `America/New_York` and DST rules accurately

## 2. Known Risks (`UNVERIFIED` — Verify Against Official Google Documentation)
- **Your computer must be on:** If the desktop/local app itself waits and posts at the scheduled time, nothing is posted while the PC is off. The YouTube Data API may support uploading a video as `private` with a `publishAt` timestamp so YouTube publishes it server-side. Verify this in Google's docs before choosing the upload design.
- **Upload quota is per Google Cloud project:** If multiple channels share one Google Cloud project, daily uploads may exceed the default quota. Check the quota unit cost of `videos.insert` before running 5 channels at 3 clips/day.
- **Testing-mode OAuth tokens can expire quickly:** While the OAuth consent screen is in `Testing` status, refresh tokens may expire after a short period (e.g., 7 days).
- **Copyright & reused content:** Editing a stream clip (layouts, captions, SFX) does **not** automatically make reuse legal. Obtain streamer permission, credit the original channel with a link, and add real transformative commentary/translation/analysis.
- **No guarantee of "viral":** Hook, title, and length notes in `config/channel_rules.json` come from a small descriptive sample of 13 Shorts (`UNVERIFIED`).
