# AutoClipping Studio (integrated workspace)

This Studio is added to the existing DigiRG Cloud / AutoClipping project. The original clipping engine and its existing routes remain in place.

## Start

Use the same launch scripts as the original project:

- Windows: `run.ps1`
- macOS/Linux: `./run.sh`

Open `http://127.0.0.1:8770/studio`.

The Studio stores channels, saved style profiles, discovery history, seven-day source-use history, and publishing queue records in `data/studio.sqlite3`. These records persist locally.

## YouTube discovery and public channel statistics

Set `YOUTUBE_API_KEY` in the server environment to enable YouTube Data API search and public channel/video statistics. For example, in PowerShell for the current terminal:

```powershell
$env:YOUTUBE_API_KEY = "YOUR_KEY"
python app.py
```

The discovery process checks live results first. If no eligible live results are found, it searches for videos published at least seven days ago, excludes video IDs selected for the same channel in the previous seven days, and ranks creator results using public subscriber counts when available.

YouTube API quota applies. A public API key does not grant private channel analytics or publishing access.

## Google OAuth / Drive / YouTube publishing

Google Drive storage, private YouTube Analytics, and scheduled YouTube publishing require a Google OAuth client and user consent. The current Studio exposes integration status and setup guidance, but does not pretend these services are connected when credentials are absent. Configure the OAuth client and implement its callback/token storage before enabling uploads or publishing. Never put OAuth secrets or API keys in browser JavaScript or commit them to source control.

## Existing clipping engine

The Clipping Studio page links to the existing video and live clipping interfaces. The existing rendering, captioning, and live-clipping engines are preserved. Applying saved Studio profiles directly to render requests and automating the complete render-to-Drive-to-YouTube handoff is a separate integration stage; it is not falsely marked as active in this build.

## Data and privacy

Channel metadata and workflow records are stored locally in SQLite. Do not expose the local server to the public internet without authentication, CSRF protection, secure deployment configuration, and access controls.
