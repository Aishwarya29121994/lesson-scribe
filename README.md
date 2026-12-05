# Lesson Scribe — Personal Mac Edition 2.5.0

**Release candidate:** 2.5.0 is undergoing real-world Mac validation. Automated Linux tests pass; see [release checklist](docs/RELEASE-CHECKLIST.md) and [development guide](docs/DEVELOPMENT.md).

**Existing Mac users:** install update support once with `Install Update Support.command` from the migration bundle. Keep the existing application folder in place. See [UPDATES.md](UPDATES.md) for future in-app updates, recovery, and validation limits.


Your own YouTube study library: local multilingual transcription, visible timestamps, review playback, editable speaker labels, completion reports, and course exports. No subscription or cloud transcription service. This version is for your Mac, not a shared/public website.

For an installation with **App & storage → Updates**, select the new update ZIP there. Do not replace folders. The following steps are only for older installations without update support.

## Legacy installation or migration (before update support)

1. **Stop the old app first.** In the Terminal window showing the old app logs, press **Control-C**. Wait until it says the server has stopped. If you already have v2's background service, use **Stop Background.command** instead.
2. Extract the new ZIP into a permanent folder under your home **Applications** folder (for example, `~/Applications/Lesson-Scribe`). Avoid running a background service from Downloads or Documents, which can be restricted by macOS privacy controls. Keep this source folder where you installed it.
3. Open Terminal. Type `cd `, drag the extracted **Lesson-Scribe** folder onto Terminal, then press Return.
4. Run `bash setup.command`. Setup reuses the existing speech-model download after verifying it, installs dependencies, creates **Lesson Scribe.app** under your home Applications folder, and registers the per-user background service. It opens the app when ready.
5. From then on, open **Lesson Scribe** from Applications, add it to your Dock, or bookmark **http://127.0.0.1:8765**. You can close Terminal. The service starts automatically at login.

**Your existing library stays in `~/Library/Application Support/Playlist Transcriber/`.** The upgrade adds database fields; it does not replace existing transcripts. A database backup named `before-v2-….sqlite3` is made before migration. Do not run the old version against the upgraded database.

Older transcripts show their already-saved start timestamps in the reader. They have no end timestamps, speaker analysis, retained audio, or completion measurements. Those details cannot be reconstructed from text alone. Choose **Create fresh transcript** to generate a separate new version while preserving the original and its edits.

## First installation

Follow steps 2–5 above. Install Homebrew from https://brew.sh first if needed. Setup installs Python 3.12, FFmpeg/ffprobe, Deno, whisper.cpp, yt-dlp, and the multilingual small speech model (about 466 MiB). Allow at least several GB of free disk space, an internet connection, and several minutes for setup.

For the optional medium model, run `bash setup.command medium` from the installed source folder. It downloads about 1.5 GiB and uses more memory and time. This setup operation restarts the app service; active work is saved at chunk boundaries and can be resumed. Small is the default for unknown hardware.

## Everyday use

1. Paste a public YouTube playlist page or one or more video links.
2. Name the collection, choose language/model, and select speaker handling.
3. Preview, select lessons, and start transcription.
4. Read the transcript, click timestamps to listen, correct words or speaker labels, then export into your note-taking tool.

A video URL that includes a playlist parameter imports only that video. Use a playlist page URL to import its course. Previews are capped at 1,000 entries per playlist.

### Language and speakers

- **Detect automatically** is the starting choice for mixed Hindi-English speech. You can also select from Whisper's supported language codes. Support is not a guarantee of equal accuracy; code-switching, names, and technical vocabulary need review. No automatic translation is performed.
- **Label manually / not sure** transcribes speech without assuming how many people spoke. Use **Edit** on a passage to assign `Speaker 1`, `Speaker 2`, or another label.
- **I know there is one speaker** labels every passage `Speaker 1`. This is your declaration, not a model's conclusion.
- **Detect automatically** requires the optional setup below. It predicts speaker turns and assigns labels, not real identities. Rename a speaker from the buttons above the transcript. Segments that span multiple predicted speakers are marked for checking.

### Optional automatic speaker detection

1. Review and accept the model's access conditions at https://huggingface.co/pyannote/speaker-diarization-community-1 using your free Hugging Face account.
2. Create a read token at https://huggingface.co/settings/tokens with access to that model.
3. Run **Setup Speakers.command** from the installed source folder. It installs a separate Python environment and asks for the token using hidden input. The app does not save the token.
4. After the model loads successfully, reload Lesson Scribe. Automatic detection becomes available for new lessons.

This uses the local **pyannote Community-1** model. Runtime model downloads and telemetry are disabled during inference; your audio is not uploaded. CPU execution is the baseline, so it can take significant time and memory on long lessons. Availability depends on compatible PyTorch wheels for your Mac. If installation fails, manual labeling and transcription remain usable. Downloading/accessing the model requires accepting its conditions yourself; setup does not bypass them.

If automatic speaker processing fails for a lesson, the transcript is preserved and the report flags the failure. Speaker assignments are approximate, especially with overlapping voices. They are at transcript-segment granularity, not a guarantee that every word belongs to the displayed speaker.

### What completion means

Each new transcript has a report showing:

- YouTube's reported duration, if available.
- Measured duration of downloaded and decoded audio.
- How many seconds of audio were successfully passed through transcription, using saved five-minute chunk intervals.
- The last recognized speech timestamp and notices requiring review.

Missing downloadable fragments are treated as failures, not silently skipped. Duration comparison uses a tolerance of 2–10 seconds (0.5% of source duration, clamped to that range). A mismatch, missing source duration, empty recognition, or a long unrecognized ending creates **Ready · review notices**.

**100% audio processed is not 100% word accuracy.** It means all measured intervals completed the transcription command with valid output. A final silence/music section may be perfectly normal. Conversely, successful processing can still miss spoken words. Proofread important content against playback.

### Pause, resume, and retention

- Work runs one lesson at a time. Progress shows the current stage and, during transcription, completed chunks. It is not a fabricated remaining-time estimate.
- Pause a lesson to save completed five-minute parts; Resume reuses them. The currently running part is retried. Short overlaps provide context at chunk boundaries, but segmentation near boundaries can still need correction.
- **Pause queue** also stops the current job and keeps it queued. **Resume queue** restarts queued work. Individually paused lessons stay paused until you resume them.
- After a crash or restart, unfinished active jobs are marked interrupted. Resume them explicitly. Other queued lessons continue unless the queue was paused.
- Review audio is kept for seven days after completion. Working files for unfinished lessons are retained for up to seven days from the last run. Cleanup runs on startup and roughly every minute while the worker is idle; active work is never deleted mid-job. If the app is off, cleanup occurs when it next runs.
- Transcripts and corrections remain after audio expiry. Timestamp buttons then open the original YouTube video at the matching time.
- Remove audio early or delete a lesson from the reader. Deleting a lesson also deletes its transcript and edits, with a confirmation.

### Exports and collections

Use TXT for plain words; Markdown for timestamps and speaker labels; SRT/VTT for approximate timed subtitles; JSON for segments, speaker names, and completion reports. Older transcripts without end times cannot produce SRT/VTT until reprocessed.

Filter by collection before **Download collection ZIP** or **Combined Markdown** to keep courses separate. With **All collections** selected, exports include all finished lessons in insertion order. Needs-review transcripts are included. Unfinished/failed jobs are not represented as complete exports. A ZIP includes every available format for each finished lesson.

Search matches titles and saved transcript text. In the reader, passage search filters displayed segments. Corrections preserve timestamps; concurrent edits from another window produce a conflict instead of silently overwriting changes.

## Background operation

Setup installs a LaunchAgent at `~/Library/LaunchAgents/local.lessonscribe.personal.plist`. It runs as your user, listens only on `127.0.0.1`, and starts at login. It does not expose the app on the internet or require administrator rights for service registration.

- **Launch.command** or **Lesson Scribe.app** opens the existing service, starting it if needed.
- **Stop Background.command** stops processing and the local website. Your data remains. Open the app to start it again.
- **Disable Automatic Startup.command** stops the service and removes its login registration. Opening the app afterward starts it only for the current login session. Running setup again re-enables login startup.
- During processing, `caffeinate` prevents idle sleep. Closing the lid, logging out, shutting down, or explicitly sleeping the Mac can still suspend work. The Mac must be awake to process; this is not cloud hosting.

The browser can be closed without stopping the service. Access-request logging is disabled, so repeated `/api/jobs 200 OK` lines no longer fill Terminal logs. The interface shows useful progress instead.

## Storage, backup, and troubleshooting

Data folder: `~/Library/Application Support/Playlist Transcriber/`.

- `jobs.sqlite3`: library, transcripts, edits, reports, queue settings, checkpoints.
- `models/`: reusable speech and optional speaker models.
- `audio/`: compressed audio for seven-day playback.
- `work/`: resumable decoded audio and temporary chunk files.
- `service.log`, `service-error.log`: background service startup/errors.

**Back up library** downloads a consistent SQLite backup. It does not include models/audio. To restore: stop the background service, keep a copy of the current database, replace `jobs.sqlite3` with your backup, then open Lesson Scribe. Restoring an older database cannot restore audio that has expired. A full offline copy of the data folder, taken with the service stopped, also includes retained audio and models.

**Download diagnostics** includes job statuses, errors, completion reports, and dependency availability. It does not include transcript contents, but errors may contain local paths or video identifiers; review it before sharing.

If the app does not open:

1. Confirm the old Terminal-based version is stopped.
2. Check `service-error.log` in the data folder. Another application may occupy port 8765, or macOS may block access if you installed under Downloads/Documents.
3. Keep the source folder in its installation location. If moved, rerun setup from its new location so the service and app shortcut point to the correct files.
4. Check **System Settings → General → Login Items** if macOS disabled the background item.

YouTube can block automated downloads even for public videos. The app shows the failure and preserves other lessons. From the source folder, update the downloader with `.venv/bin/python -m pip install --upgrade 'yt-dlp[default]'`, then retry. No browser cookies or login credentials are imported. Live streams, paid/member-only videos, and login-restricted media are out of scope.

## Development / validation

Python 3.12 recommended. Install `requirements.txt` plus `pytest httpx`. Run `python -m pytest -q`.

Run `python serve.py` for a foreground localhost server. Set `TRANSCRIBER_DATA` to an isolated data folder and `TRANSCRIBER_PORT` to a spare port for tests.

Automated tests cover the v1 migration and backup, retained transcripts, duration mismatch and coverage gaps, Unicode/timed exports, pause/resume checkpoints, real FFmpeg conversion, process cancellation, speaker alignment, edits, local access checks, audio expiry, and LaunchAgent configuration. Speech inference and speaker turns are simulated in orchestration tests. Headless Chromium checks cover reading, timestamps, Hindi text, edits, search, collection exports, and narrow-screen layout.

Real Mac login/startup, speech accuracy, actual YouTube access, and the gated speaker model require a real Mac/sample validation. This Linux development environment does not establish those outcomes. Start with one short lesson before a whole course.

## Third-party acknowledgments

- yt-dlp: https://github.com/yt-dlp/yt-dlp
- FFmpeg: https://ffmpeg.org
- whisper.cpp / Whisper: https://github.com/ggml-org/whisper.cpp
- Optional pyannote Community-1 model (CC-BY-4.0): https://huggingface.co/pyannote/speaker-diarization-community-1 — attribution to the pyannote team and the authors cited on that model card. The model is downloaded separately, not bundled in this archive.

## Progress and time estimates (2.1)

Each active lesson shows a stage progress bar and active processing time, excluding pauses and queue waiting. During transcription, the bar updates from whisper.cpp progress within each five-minute chunk. Approximate audio position is shown separately from the saved, verified chunk coverage in the completion report.

The remaining transcription estimate appears after at least ten seconds of measured speech processing and five seconds of audio progress. It uses this attempt's measured processing speed and can change substantially with speech density, model, and Mac workload. It excludes downloading, audio preparation, speaker detection, and final checks. Those stages are named separately; stages without measurable progress use an indeterminate bar. The UI refreshes every four seconds. Some whisper.cpp builds report progress infrequently; active time still updates while the worker runs. A worker heartbeat confirms the worker is running, not that the speech subprocess is advancing.

Paused or failed work retains active processing time. Resume estimates start from new measurements and the last saved chunk. Time before upgrading to 2.1 was not recorded and cannot be recovered. Only “Ready” or “Ready · review notices” means a transcript is available; inspect its completion report for full-audio coverage.

## Usability update (2.2)

The transcript format selector now displays the exact exported file contents in a preview and labels the download button with its extension. The editable transcript remains below it. Collections have an explicit picker with a New collection option; they group lessons for filtering and exports. Add lessons focuses the link entry field. Transcription estimates include a local clock finish time, retain measured throughput between chunks, and hide estimates after 90 seconds without a new measurement. Times are approximate and cover transcription only. FastAPI and Starlette are pinned to the tested versions to avoid the previously reported telemetry dependency error.

Version 2.2.1 simplifies the reader format selector to Markdown and plain text only. Both show the exact file preview and download the matching format.

## Audio preparation repair (2.3.1)

Install the update ZIP through App & storage → Updates without extracting it. Keep previously stuck lessons paused while updating; after the displayed version is 2.3.1, Resume the lesson. A downloaded source is reused when its measured length matches saved source metadata, and a complete prepared WAV is reused where valid.

The redundant AAC playback conversion has been removed. Prepared mono 16 kHz PCM WAV is used for playback (about 115 MB per hour); seven-day audio retention is unchanged and old M4A files still play. Normalization reports measured audio position, percentage, stage time and a preparation-only remaining estimate. Conversion stops if no media-time advancement occurs for 120 seconds. Speed and estimates remain approximate.

Tool commands now run under a lifetime-pipe supervisor that terminates the tool process group on server exit, including abrupt server termination, with forced termination if normal shutdown is ignored. A file lock inherited by the tool prevents another worker from writing the same lesson concurrently. These safeguards apply to newly launched processes; they do not identify or kill arbitrary legacy processes. The earlier orphan processes must already have been stopped, as in the troubleshooting steps.

Validation: 59 backend tests, including abrupt parent death, a child ignoring SIGTERM, unrelated-process preservation, work locking, long tool output, preparation stalling, WAV/legacy audio, cached-download resume, update compatibility and recovery. Browser checks verify determinate preparation progress and new-collection guidance/confirmation. Real ffmpeg conversion is exercised with synthetic audio; the user's Mac and the original course video are not directly accessible from this environment.


## Personal library update (2.4.0)

Install the update ZIP in **App & storage → Updates → Choose file**, then install it without extracting it. Existing lessons, models and settings remain in place.

- Collections now support explicit save, rename, delete, glossary and moving selected lessons. Deleting a collection moves its lessons to My lessons.
- Playlist dashboards show selected lessons, skipped entries, progress and retry-failed controls.
- Export selected lessons, a collection or a playlist as Markdown or plain text, combined or zipped, with optional timestamps and speaker labels. Preview shows the exported text.
- Completion reports show measured processing coverage and missing intervals. Coverage measures processing, not transcription accuracy.
- Activity is saved in the app. Optional macOS completion notifications work through the background service; enable them in Activity and use the test button. macOS notification settings may affect delivery.
- Low-confidence passages are flagged when the installed Whisper CLI supplies probabilities. These are review hints, not accuracy scores. Collection or lesson glossaries guide compatible models without guaranteeing terminology.
- Retranscribe a selected section, compare the proposal, then explicitly accept it. Undo is available until another edit changes that transcript revision. Expired audio requires explicit permission to download it again.
- Troubleshooting explains common failures and exports diagnostics without transcripts, titles, local paths or credentials.
- Private-course checking downloads a browser checker and imports its report. It does not extract private-course videos. Durgasoft extraction remains pending authenticated compatibility verification.

The changes from your 2.3.4 build are retained: Turbo model downloads with checksum verification, decoding controls, parallel link previews, bounded restart recovery, SQLite WAL and next-lesson preparation. Preparation uses supervised processes and retained WAV audio to avoid the previous AAC encoding stall. Model downloads are optional; installed models continue to work.


## Interface repairs (2.4.1)

Collection Delete becomes available immediately after saving a new collection. Expanded playlist details survive refresh. Deleted lessons leave the selection count. Resume all only resumes library lessons, leaving section proposals under their own controls. Sidebar navigation remains reachable on short windows and narrow screens.

The interface audit used a separate Linux test library. It covered navigation, collections, transcript editing, speaker renaming, copy, notes exports, downloads, diagnostics, compatibility-report validation and queue actions. YouTube preview and model-download requests were mocked for the button audit; native Mac notifications and the user's running installation still need verification on the Mac.


## Simpler library (2.4.2)

Collections are no longer part of the interface. Existing lessons and their database metadata remain intact and all appear in one library. New lessons use the internal default group. Exports no longer include a collection header. Use search, status filters and imported playlists to find lessons; select lessons to export them together.

Duplicate collection-export and diagnostics controls were removed. The unfinished private-course checker is collapsed under Advanced. Duplicate imports, empty passage searches and changed export options now explain what happened. Queue and maintenance status refresh automatically.

Verified with 79 automated tests and a headless browser test for imports, duplicate detection, selected Markdown/plain-text exports, empty search feedback and narrow-screen layout. Mac notification delivery and live external downloads were not part of this interface verification.


## Recovery, files and backup recovery (2.5.0)

- Processing commands have output-activity limits (five minutes for ordinary tools, fifteen minutes for Whisper, one hour for optional speaker processing), plus absolute command limits. Audio preparation and Whisper also detect missing measured progress. A stalled foreground job is retried from validated saved parts twice, then stops with an error instead of retrying forever. These limits are conservative safeguards, not completion-time estimates.
- Progress remains below 100% until the final transcript is saved. Cards distinguish stages, last measured progress, and transcription ETA. Saving/coverage checks do not claim a reliable ETA.
- Update uploads show measured transferred percentage. Validation, dependency preparation, checkpoint waiting and restart remain separate stages; slow preparation/waiting provides cancellation/retry guidance. Existing installation rollback remains in place. No invented dependency-install percentage is shown.
- Upload local audio/video up to 2 GB using the selected model and language. The app measures the file, prepares audio and queues local transcription. Manual speaker labels are available. Uploaded originals are working files, not a permanent archive; retain your own originals. If retained audio expires, upload the original again. No YouTube link is fabricated for local transcripts.
- Inspect SQLite backups up to 64 MB and explicitly restore missing finished transcripts. Existing transcript IDs are skipped, never overwritten. Audio, models, settings, playlists, unfinished jobs and section-proposal history are not restored. This is transcript recovery, not a full installation restore.

Mac-specific notification delivery and private-course extraction remain outside this release's validation. Automatic speaker setup remains optional and unchanged.
