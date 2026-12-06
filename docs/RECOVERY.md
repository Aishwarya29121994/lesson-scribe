# Recovery

Before troubleshooting, note the installed version, current stage and safe diagnostics. Do not delete the application data folder or saved working parts.

## Stopped lesson

Pause/resume or Retry uses validated saved parts where available. Automatic stall recovery stops after two retries. If repeated retries fail, preserve diagnostics and report the stage and elapsed time. An expired or invalid source may require a fresh download; local uploads must be uploaded again.

## Update

A staged update can be cancelled before installation. Dependency preparation and checkpoint waiting expose cancellation controls. Once installation starts, wait for the health check or rollback; do not replace folders during the transaction. If the browser disconnects, open the app again and inspect its installed version and Updates status before retrying. See UPDATES.md for the managed installation layout.

## Transcript backup

Use the in-app backup inspection and explicit Restore button to recover missing finished transcripts. Existing IDs are skipped, including transcripts edited since the backup. A database backup contains private text but not model/audio files. Keep backups separate from this repository.

Full installation restoration, update failure recovery and restart behavior must pass the Mac release checklist before the release is called stable. Never claim this limited transcript import is a full system restore.
