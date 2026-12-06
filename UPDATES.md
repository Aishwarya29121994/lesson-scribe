# Lesson Scribe update support — 2.3.0

## Install once on your Mac

Keep your existing `~/Applications/Lesson-Scribe` folder. Do not delete or move it.

1. Extract **Lesson-Scribe-Update-Support-2.3.0.zip** in Downloads.
2. Open its folder and double-click **Install Update Support.command**. If macOS asks, use right-click → Open. If Terminal reports a permissions error, run `bash ` followed by dragging that command file into Terminal.
3. The installer prepares a new Python environment, stops the old app, saves its database and launcher configuration, and installs the stable update helper. Existing transcripts, models, audio, and the optional speaker environment stay in place. An in-progress legacy transcription can be interrupted during this one-time migration; its previously completed chunks remain available through Resume.
4. When the page opens, check **App & storage → Updates → Installed version: 2.3.0**.

No Homebrew reinstall or model download is needed. The existing Homebrew Python 3.12 installation is required. Internet access is needed to install the pinned Python packages. The app and helper run as your own Mac user; no sudo is used. Existing automatic-login preferences are preserved.

The installer is for an existing working installation in the location above. If preparation fails, the old installation remains untouched. If activation fails, it attempts to restore the previous code/configuration and database. A `before-updater-*` folder is retained inside the installation. Do not remove that backup until you have verified your library. A machine power failure during this one-time bootstrap is not covered by the routine-update recovery journal; retain the backup and installer for recovery.

## Every update afterward

Download the **update ZIP** provided for a newer release. Do not extract it.

Open **App & storage → Updates**, choose the ZIP, read its version and notes, and click **Install update**. Select packages only from a source you trust: they contain executable code. Checksums catch corruption but do not authenticate a publisher. This release does not provide hosted update discovery or digital signatures.

While dependencies are prepared, the current app can keep working. Then changes to the library are temporarily blocked and the worker finishes its current chunk. Download/audio preparation completes as a combined stage; speaker detection finishes before restarting. The page reconnects and reloads automatically. A previously paused queue remains paused. Cancel is available until installation begins.

A separate helper switches releases and checks the new version's API/database readiness before processing resumes. If the new version fails to start, the helper restores the previous release and the pre-update database. Routine-update interruption is recorded in an atomic journal and recovery runs when the helper restarts. If rollback itself fails, maintenance remains active instead of processing uncertain data.

There is no total update ETA: dependency downloads and waiting for a speech chunk vary. The panel shows the current stage. Allow your Mac to remain awake and online through installation.

## Storage and recovery

- Permanent launcher/helper: `~/Applications/Lesson-Scribe`.
- Versioned code/environments: `releases/<version>` inside that folder. Environments are created at their final paths and never moved.
- Library/models/audio: unchanged under `~/Library/Application Support/Playlist Transcriber`.
- Update status, log and latest database backup: `updates` inside the installation. `update.log` contains dependency preparation output. Helper LaunchAgent output is `updater.log` and `updater-error.log` in Application Support.
- After success, the current and immediately previous releases are retained. Older updater-owned release folders and transaction backups are pruned. User-created backups and the one-time migration backup are not pruned.

If the browser cannot reconnect, open Lesson Scribe.app again. This starts the app and helper as needed. If it still fails, retain the installation/data and share the update status and error logs rather than deleting folders.

The stable updater protocol cannot itself be changed by an ordinary release. Incompatible system-dependency, updater-protocol, or destructive database changes require a separate migration installer. Ordinary releases declare additive compatibility with database schema 2.

## Release and test workflow

`requirements.lock` pins runtime dependencies, including transitive packages. Keep it consistent with the tested environment. Build an update with:

```bash
.venv/bin/python build_release.py /path/to/update.zip --notes "What changed"
```

The deterministic ZIP contains code, static assets, requirements and a version/checksum manifest. It excludes models, environments, library files and tests. All releases must set the correct application and static-asset versions before packaging.

Run `.venv/bin/python -m pytest -q` for validation, API, checkpoint, rollback and compatibility tests. With Playwright and Chromium installed, run `.venv/bin/python tests/integration_update.py` and then `node tests/update_browser.cjs` in another terminal. This isolated Linux harness uses temporary data and port 8765, builds an actual environment, and substitutes process start/stop for LaunchAgent operations. It generates an unpublished 2.5.2 fixture solely to test the second-update flow. Do not distribute that fixture.

Verified here: backend tests; real ZIP upload/dependency installation; restart into the new release; browser automatic reload; version display; retained transcript and paused queue; simulated rollback/recovery. Not verified here: actual macOS LaunchAgent registration/bootout, helper survival across logout/login or reboot, macOS filesystem permissions, and Mac-native Python wheels. Those require a Mac acceptance run before claiming full Mac validation.
