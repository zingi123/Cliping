# Phase 01 Audit: DigiRG Clipping Free / NeonClipping Studio

## 1. Framework & Application Entrypoint
- **Framework:** FastAPI (Python)
- **Instantiation Quote (`app.py`, lines 1-19):**
  ```python
  from fastapi import FastAPI, UploadFile, File, HTTPException
  from fastapi.responses import HTMLResponse, FileResponse
  import uvicorn
  ...
  app = FastAPI()
  ```
- No Flask is used in this codebase.

---

## 2. Test Execution Status & Notes
- **Unit Tests:** The user manually ran `python -m unittest discover -s tests -v`, executing **156 unit tests** across **21 test files** in the `tests/` directory. (Not run by the AI agent).
- **E2E Tests:** `tests/e2e.py` was **NOT** executed in this session. Pre-existing reports (`tests/report.json`, `tests/REPORT.md`) were read.
- **Known Issues Note:** During unittest execution, `jobs.py` worker threads raised `sqlite3.OperationalError` (unable to open database file). All 156 tests still passed successfully. Cause: **UNVERIFIED**. (Left unfixed per user instructions).

---

## 3. Core Module & Function Inventory (Evidence-Based)

| Module | Key Functions / Classes | Evidence / Status |
|---|---|---|
| `app.py` | `home()`, `native_layouts()`, `upload()`, `media()`, `assets()`, `transcribe()`, `export()`, `make()`, `live_start()`, `status()` | Verified via code inspection and FastAPI routing |
| `standalone.py` | `attach()`, `healthz()`, `preview()`, `analyze()`, `highlights()` | Verified via code inspection |
| `layouts.py` | `CATALOG`, `geometry()`, `render_graph()`, `text_positions()`, `output_settings()` | Verified via unit tests (`test_output_formats.py`) |
| `captions.py` | `transcribe()`, `large_v3()`, `write()`, `ascii_fold()`, `collapse_repeats()` | Verified via unit tests (`test_captions.py`) |
| `jobs.py` | `DurableQueue` (class), `run()`, `claim()`, `paused()` | Verified via unit tests (`test_jobs.py`) |
| `facecam_detect.py` | `detect_facecam()` using YuNet ONNX model | Verified via unit tests (`test_facecam.py`) |
| `curation.py` | Viral moment scoring, transcript indexing | Verified via unit tests (`test_curation.py`) |
| `ytdl.py` | YouTube download ladder & bot-check handling | Verified via unit tests (`test_ytdl.py`) |
| `phone.py` | `PhoneGate`, LAN/PIN authentication logic | Verified via unit tests (`test_phone.py`) |
| Automated Publishing / Channel Analytics | External publishing or analytics adapters | **UNVERIFIED** (File does not exist) |

---

## 4. Real Route List (Method + Path + File)

| Method | Path | File |
|---|---|---|
| `GET` | `/` | `app.py` |
| `GET` | `/layouts` | `app.py` |
| `POST` | `/upload` | `app.py` |
| `GET` | `/media/{id}` | `app.py` |
| `GET` | `/assets/{name}` | `app.py` |
| `GET` | `/text/{id}/{kind}` | `app.py` |
| `GET` | `/library` | `app.py` |
| `POST` | `/transcribe` | `app.py` |
| `POST` | `/export` | `app.py` |
| `POST` | `/make` | `app.py` |
| `POST` | `/live/start` | `app.py` |
| `GET` | `/live-active` | `app.py` |
| `GET` | `/live/{lid}` | `app.py` |
| `POST` | `/live/{lid}/clip-now` | `app.py` |
| `POST` | `/live/{lid}/stop` | `app.py` |
| `GET` | `/donate` | `app.py` |
| `POST` | `/feedback` | `app.py` |
| `GET` | `/feedback/summary` | `app.py` |
| `GET` | `/make/{job}` | `app.py` |
| `GET` | `/status/{id}` | `app.py` |
| `GET` | `/report/info` | `app.py` |
| `GET` | `/report/download` | `app.py` |
| `POST` | `/report/send` | `app.py` |
| `POST` | `/report/log` | `app.py` |
| `GET` | `/runtime` | `app.py` |
| `GET` | `/studio` | `app.py` |
| `GET` | `/studio-assets/{name}` | `app.py` |
| `GET` | `/healthz` | `standalone.py` |
| `POST` | `/link` | `standalone.py` |
| `GET` | `/preview/{job}/{index}` | `standalone.py` |
| `POST` | `/analyze` | `standalone.py` |
| `GET` | `/analysis/{job}` | `standalone.py` |
| `GET` | `/highlights` | `standalone.py` |
| `POST` | `/highlight-source` | `standalone.py` |
| `GET` | `/m` | `phone.py` |
| `POST` | `/m/login` | `phone.py` |
| `GET` | `/phone/status` | `phone.py` |
| `POST` | `/phone/newpin` | `phone.py` |
| `GET` | `/manifest.webmanifest` | `phone.py` |
| `GET` | `/phone-icon.svg` | `phone.py` |
| `GET` | `/brands` | `brands.py` |
| `POST` | `/brands` | `brands.py` |
| `POST` | `/bundles` | `bundles.py` |
| `GET` | `/bundles/{token}` | `bundles.py` |
| `GET` | `/creators` | `creators.py` |
| `POST` | `/creators` | `creators.py` |
| `POST` | `/creators/{cid}/auto` | `creators.py` |
| `POST` | `/creators/{cid}/layout` | `creators.py` |
| `POST` | `/creators/{cid}/check` | `creators.py` |
| `POST` | `/creators/{cid}/remove` | `creators.py` |
| `POST` | `/facecam/detect` | `facecam_detect.py` |
| `POST` | `/hooks/suggest` | `hooks.py` |
| `GET` | `/queue` | `jobs.py` |
| `POST` | `/queue` | `jobs.py` |
| `POST` | `/queue/pause` | `jobs.py` |
| `POST` | `/queue/{job}/{action}` | `jobs.py` |
| `GET` | `/clips/{file}/edit` | `reedit.py` |
| `POST` | `/clips/reedit` | `reedit.py` |
| `GET` | `/studio-api/config` | `studio_api.py` |
| `GET` | `/studio-api/channels` | `studio_api.py` |
| `POST` | `/studio-api/channels` | `studio_api.py` |
| `PUT` | `/studio-api/channels/{cid}` | `studio_api.py` |
| `DELETE` | `/studio-api/channels/{cid}` | `studio_api.py` |
| `GET` | `/studio-api/channels/{cid}/stats` | `studio_api.py` |
| `GET` | `/studio-api/styles` | `studio_api.py` |
| `POST` | `/studio-api/styles` | `studio_api.py` |
| `DELETE` | `/studio-api/styles/{sid}` | `studio_api.py` |
| `POST` | `/studio-api/discover` | `studio_api.py` |
| `POST` | `/studio-api/sources/{video_id}/select` | `studio_api.py` |
| `GET` | `/studio-api/schedule` | `studio_api.py` |
| `POST` | `/studio-api/schedule` | `studio_api.py` |
| `DELETE` | `/studio-api/schedule/{sid}` | `studio_api.py` |
| `POST` | `/upload-asset` | `styling.py` |
| `POST` | `/captions/convert` | `subtitles.py` |
| `POST` | `/captions/parse` | `subtitles.py` |
| `POST` | `/transcripts/import` | `transcripts.py` |
| `POST` | `/transcripts/load` | `transcripts.py` |
| `POST` | `/transcripts/search` | `transcripts.py` |
| `GET` | `/vision/status` | `vision.py` |
| `GET` | `/vision/frame/{key}/{index}` | `vision.py` |
| `POST` | `/vision/review` | `vision.py` |
| `POST` | `/ai/parts` | `aiparts.py` |
| `POST` | `/ai/answers` | `aiparts.py` |

*(Note: All listed decorators are FastAPI route decorators `@app.get`, `@app.post`, `@app.put`, or `@app.delete`. There are no non-route decorators mixed into these route definitions).*

---

## 5. Persistence Architecture
- **Files in `data/`:** `jobs.sqlite3`, `studio.sqlite3`, `transcripts/`, `.ytdlp_checked`.
- **Note:** There are **NO `.json` files** in `data/`.
- **SQLite Database Inspection:**
  - **`data/jobs.sqlite3` tables & columns:**
    - `jobs`: `id`, `kind`, `payload`, `status`, `created`, `updated`, `not_before`, `child`, `result`, `attempts`
    - `settings`: `key`, `value`
  - **`data/studio.sqlite3` tables & columns:**
    - `channels`: `id`, `url`, `name`, `keywords`, `language`, `created`, `notes`
    - `styles`: `id`, `channel_id`, `name`, `config`, `created`
    - `discovery`: `id`, `channel_id`, `topic`, `creator`, `video_id`, `title`, `url`, `kind`, `created`
    - `used_sources`: `video_id`, `channel_id`, `used_at`
    - `schedule`: `id`, `channel_id`, `day`, `slot`, `title`, `description`, `status`, `created`

---

## 6. Gap Table: Current Implementation vs. Phases 03–10 Requirements

| Feature / Phase | Current State in Codebase | What Phases 03–10 Need | Status |
|---|---|---|---|
| **Phase 03: Local Caching & Assets** | SQLite task queue (`jobs.sqlite3`), local file storage in `data/` | Extended caching & asset management | Implemented |
| **Phase 04: Channel Analytics** | Not present | Google Cloud Project, YouTube Analytics API, OAuth 2.0 | **Missing / UNVERIFIED** |
| **Phase 05: Mobile Remote & PIN** | Implemented in `phone.py` with 6-digit PIN & IP gate | Full multi-device sync and push notifications | Partial / Implemented locally |
| **Phase 06: Advanced Rendering** | 11 layouts and 5 caption styles in `layouts.py` / `captions.py` | Cloud GPU rendering clusters | Local GPU / CPU only |
| **Phase 07: Live Stream Clipping** | Implemented in `live_clip.py`, `live_session.py`, `ytdl.py` | Distributed streaming ingress | Local yt-dlp / streamlink |
| **Phase 08: AI Metadata Generation** | Heuristic curation in `curation.py`, fallback parsing in `aiparts.py` | LLM API key (Gemini/OpenAI) or local Ollama instance | **Missing / UNVERIFIED** (Requires external keys) |
| **Phase 09: Google Drive Storage** | Not implemented | OAuth scopes (`https://www.googleapis.com/auth/drive.file`) | **Missing / UNVERIFIED** |
| **Phase 10: YouTube Publishing** | Not implemented | OAuth scopes (`https://www.googleapis.com/auth/youtube.upload`) | **Missing / UNVERIFIED** |
