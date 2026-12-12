# Release acceptance — 2.10.0 candidate

## Evidence

- 2.7.1 deletion refresh and automatic notice dismissal: user-confirmed on Mac.
- Earlier user checks: completed long lessons and playlists, local uploads, transcript editing/persistence, both text formats, existing-item backup conflict protection, and saved checkpoint reuse.
- New features are tested with synthetic data in Linux. They are not Mac speech-model benchmarks.
- Run `python -m pytest -q` and `python tests/run_browser_checks.py`. CI runs both backend and current browser suites.

## Still required on the Mac

- [ ] Install the candidate through Settings → Updates; confirm existing library and models remain.
- [ ] Restart the app and verify a paused job resumes from its saved checkpoint.
- [ ] Download a versioned library backup, inspect it, and restore a missing disposable lesson with its folder, playlist name and notes.
- [ ] Confirm an existing edited lesson is skipped by restore.
- [ ] Move a disposable lesson to Trash, undo/restore it, and confirm its notes remain.
- [ ] Permanently delete only a disposable trashed lesson.
- [ ] Create/edit a bookmark and personal note, reopen the app and export them.
- [ ] Review storage usage; clean retained audio only when no longer needed.

Keep the build labeled candidate until these checks pass. A GitHub merge does not imply a stable Mac release. Publish a stable version/tag, updater ZIP and checksum only after recording acceptance evidence. Optional notification delivery needs its own Mac check.
