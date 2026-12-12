# Lesson Scribe

Local lesson transcription for a personal Mac: import public YouTube videos/playlists or upload audio/video, review editable transcripts, and export Markdown or plain text.

**Status: 2.5.0 release candidate.** Automated tests pass on Linux; real-world Mac acceptance testing is still pending. This is a personal desktop service, not a hosted multi-user product.

## Features

- Local whisper.cpp transcription with selectable models and language.
- Queue controls, saved transcription chunks, bounded stall retries and measured stage progress.
- Timestamps, retained playback audio, editable text and manual speaker labels.
- Processing-coverage reports, confidence hints where available, and section retranscription proposals.
- Markdown/plain-text exports for selected lessons, all finished lessons or imported playlists.
- Local audio/video uploads up to 2 GB.
- In-app updates, safe diagnostics, library backups and non-destructive recovery of missing finished transcripts.

Collections are no longer part of the interface. All existing lessons remain accessible in one library.

## Requirements

macOS, Homebrew, Python 3.12, ffmpeg/ffprobe, whisper.cpp and Deno. Setup installs the command-line dependencies through Homebrew. Internet access is needed for installation, models and YouTube retrieval. Audio transcription runs locally. Keep your Mac awake while processing; the app requests protection against idle sleep.

## First installation

1. Obtain the source from this repository. Put the application folder in a permanent location such as `~/Applications/Lesson-Scribe`.
2. Install [Homebrew](https://brew.sh/) if it is not already available.
3. In Terminal, change to that folder and run:

   ```sh
   bash setup.command
   ```

4. Open **Lesson Scribe** from your Applications folder, or visit `http://127.0.0.1:8765`.

Setup installs the small model by default. Additional models can be downloaded inside **Settings → Transcription & models**. Do not move the application folder after installing its background service.

## Updating an existing installation

If **Settings → Updates** is enabled, choose a trusted Lesson Scribe update ZIP and click **Install update**. Do not unzip it or replace application folders. A GitHub source-code ZIP is not an in-app update package.

Older installations may need the one-time update-support migration. See [UPDATES.md](UPDATES.md). Only install executable update packages from a trusted source; checksums detect corruption, not author identity.

## Everyday use

1. Open **Add lessons** and choose an existing folder, create one, or use Unfiled.
2. Choose YouTube videos, a playlist, or an audio/video file (up to 2 GB). Choose the model and language before continuing. PDF and Word files are not supported.
3. **Continue: review lessons** checks YouTube links without starting transcription. Confirm the selection with **Transcribe N lessons**. For local recordings, review the file, then **Upload and transcribe**.
4. Library shows ten lessons per page. Folder, search and status filters combine; **Clear filters** returns to all lessons. Moving lessons preserves transcripts; deleting a folder moves its lessons to Unfiled.
5. Open a Ready lesson. **View everything** reads and copies passages; **Export** previews, copies or downloads Markdown/plain text. Review and More actions are separate tabs.
6. Follow processing details and measured progress. ETA covers transcription only and is not a guaranteed completion time.

**All audio processed** means the measured audio intervals were submitted successfully; it does not mean every word is correct. A transcript is not Ready until saving completes.

## Data, backup and recovery

Data is stored in `~/Library/Application Support/Playlist Transcriber/`, separately from the application code. Transcripts remain until deleted. Working and playback audio are generally retained for seven days; keep your own original uploads.

Download a library backup from **Settings → Backups & recovery**. **Recover transcripts from a backup** previews a SQLite backup (up to 64 MB) and adds missing finished transcripts without replacing existing IDs. Restored transcripts go to Unfiled. It does not restore audio, models, settings, folders, playlists, unfinished jobs or section-proposal history. See [recovery guidance](docs/RECOVERY.md).

## Limitations

- Private-course extraction is not supported; the advanced checker only reports compatibility observations.
- Automatic speaker separation requires optional setup and review; speaker identity is not guaranteed.
- Native Mac notifications, long-course behavior and installation recovery require the pending Mac acceptance checks.
- Watchdog time limits can stop unusually slow work. Saved parts are retained for recovery, subject to audio retention.
- Downloads depend on source availability and supported formats. Use media you are authorized to access.

## Project documentation

- [Development and repository layout](docs/DEVELOPMENT.md)
- [Release acceptance checklist](docs/RELEASE-CHECKLIST.md)
- [Standards audit and remaining gaps](docs/STANDARDS.md)
- [Contributing](CONTRIBUTING.md) and [security reporting](SECURITY.md)
- [Change history](CHANGELOG.md)

## Licensing and dependencies

No project license has been selected yet. Public visibility does not grant an open-source license. Do not describe the project as open source until the owner chooses a license.

Lesson Scribe uses FastAPI, Starlette, SQLite, yt-dlp, ffmpeg, whisper.cpp and optional pyannote tooling. These tools and downloaded models have their own licenses and access conditions. See [third-party notes](docs/THIRD-PARTY.md).

## Redesigned workspace (2.7.0 candidate)

Start in Library. Use Add lessons for a video, playlist or local file. Settings contains updates, backups and model setup; Help & About contains offline usage guides and license status. See [the redesign guide](docs/REDESIGN.md) for behavior and Mac acceptance checks.
