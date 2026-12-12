# Recovery

Before troubleshooting, note the installed version, current stage and safe diagnostics. Do not delete the application data folder or saved working parts.

## Stopped lesson

Pause/resume or Retry uses validated saved parts where available. Automatic stall recovery stops after two retries. If repeated retries fail, preserve diagnostics and report the stage and elapsed time. An expired or invalid source may require a fresh download; local uploads must be uploaded again.

## Update

A staged update can be cancelled before installation. Dependency preparation and checkpoint waiting expose cancellation controls. Once installation starts, wait for the health check or rollback; do not replace folders during the transaction. If the browser disconnects, open the app again and inspect its installed version and Updates status before retrying. See UPDATES.md for the managed installation layout.

## Transcript backup

Use the in-app backup inspection and explicit Restore button to recover missing finished transcripts. Existing IDs are skipped, including transcripts edited since the backup. A database backup contains private text but not model/audio files. Keep backups separate from this repository.

Full installation restoration, update failure recovery and restart behavior must pass the Mac release checklist before the release is called stable. Never claim this limited transcript import is a full system restore.

## Versioned library backup (2.10.0 candidate)

Settings → Library backup & storage downloads JSON containing finished transcripts, edits, folders, playlists/custom names, Trash state for finished lessons, and bookmarks/notes. It excludes audio, model files, machine settings, unfinished jobs and section-proposal history. The 64 MB / 10,000-lesson limits are checked explicitly.

Inspect before restoring. Existing lesson IDs, edits and folder assignments are skipped; newly added lessons recover their organization. Existing folder names match case-insensitively and keep their settings. Existing playlist names win over older backup names. A SQLite safety snapshot is saved in the local `backups` directory before transactional restoration. It is a recovery safeguard, not a second off-device backup. Corrupt or unsupported backups do not modify the library. Legacy SQLite transcript-only recovery remains available separately.

Trash has no automatic transcript expiry. Restore does not restart unfinished processing; such lessons remain paused. Audio follows its independent expiry policy even in Trash. Deleted folders cause restoration into Unfiled. Permanent deletion removes the lesson, associated notes, transcript and retained files. Previously permanently deleted content cannot be recreated unless present in a backup.

Storage reports library, retained audio, working files, models, managed backups and free space. Audio cleanup excludes active, queued and paused jobs and lessons with pending section tasks. Models and transcripts are not removed. Database backups contain private text: keep them outside public repositories.
