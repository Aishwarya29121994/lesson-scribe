# 2.5.0 release candidate

No new features until the Mac acceptance checks below pass. Record Mac model, macOS version, app version, model used, duration, elapsed time and result. Attach only redacted diagnostics.

## Automated evidence

- 83 pytest tests passed in the development environment.
- Browser upload and transcript-recovery checks passed.
- Isolated updater installation/restart preserved a saved transcript.

## Mac acceptance — pending

- [ ] Short public video reaches Ready and exports correctly.
- [ ] 60–90 minute lecture completes, including final saving.
- [ ] Small playlist accounts for every selected lesson.
- [ ] Pause/resume and app restart reuse saved parts.
- [ ] Local media upload completes transcription.
- [ ] Update preserves existing library and models.
- [ ] Backup recovery adds missing transcripts without overwriting edits.
- [ ] Optional Mac notifications deliver correctly.

## Known limits

Private-course extraction is not supported. Speaker separation needs optional setup. Recovery imports finished transcripts only, excluding settings, audio, playlists, unfinished work and proposal history. Coverage is a processing measure, not an accuracy score. Watchdog limits can require manual retry on unusually slow hardware.

Do not call the release stable until these checks have evidence.
