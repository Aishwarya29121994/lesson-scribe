# Study workspace redesign — 2.6.0 candidate

Library is the home screen. Navigation has Library, Add lesson, Settings, and Help & About. Hash routes retain local drafts while moving between pages; refreshing a reader URL reopens that transcript.

- Add lesson: choose YouTube video, YouTube playlist or a local recording. Preview links before starting. Model, language and speaker choices live in Advanced options. Playlist mode explicitly extracts the playlist rather than the video embedded in its URL.
- Library: active and failed work comes first. Saved lessons can be grouped by source playlist or shown together. Collections are not exposed. Selection enables bulk export and confirmed deletion. Deleting a lesson removes it from every playlist.
- Reader: full-page transcript, passage search and edits with Save/Cancel. Export contains Markdown/plain-text choices and preview. Review tools and destructive actions are expandable.
- Settings: transcription/models, updates, backups, notifications/activity, troubleshooting and advanced setup. Decode and notification preferences use Save settings; model downloads and maintenance actions have their own explicit buttons.
- Help: local searchable Getting started, How it works, Troubleshooting, Privacy & storage, What's new and About pages. No project license is claimed.

No database migration or transcription engine change is part of this redesign. The existing backend validates updates, deletion and transcript revisions.

## Validation

85 backend tests passed in the Linux workspace. `tests/redesign_browser.cjs` covers source modes, reader routes/export choices, saving settings, Help and narrow-screen navigation against a disposable seeded instance. This is not Mac acceptance testing or a real speech-model benchmark.

Before treating this candidate as stable, install through Settings → Updates on the Mac and check one new lesson, pause/resume after a saved part, edited-text persistence, both exports, a backup, and a full app restart. Test deletion only on a disposable lesson. Confirm the library and model installation survive the update.
