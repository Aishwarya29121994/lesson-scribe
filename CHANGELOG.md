# Changelog

## 2.10.0 — library protection candidate

- Versioned text-library backup with folders, playlist names, Trash state and annotations; inspect-before-restore and safety snapshots.
- Measured storage usage and guarded retained-audio cleanup.
- Recoverable Trash, Undo, Restore, explicit permanent deletion, and recovery prompts for trashed YouTube sources.
- Timestamp bookmarks and independent personal notes, optimistic edit checks and Markdown/plain-text export.
- Browser regression suites now run in CI against isolated synthetic libraries.

Development candidates 2.8.0 and 2.9.0 staged backup/storage and Trash respectively; 2.10.0 is the combined acceptance candidate.

## 2.7.1 — library refresh fix

- Refresh lesson cards, totals and page boundaries immediately after successful mutations, even when More is open or focused.
- Retry a pending library refresh instead of dropping it while another request is running.
- Dismiss success notices after five seconds; add a dismiss button and keep errors visible.
- Browser regression coverage for menu, bulk and reader deletion, last-page shrinkage and failed deletions.

## 2.7.0 — workspace candidate

- Add folders, safe moves/deletion, custom playlist names and ten-lesson pagination.
- Put folder, model and language choices before explicit import review and confirmation.
- Separate View everything, Export, Review and More actions in the reader.
- Copy matching passages or one passage with timestamps, separately from full transcript/export copying.
- Preserve source playlist names, checkpoint data and existing transcripts. Recovered transcripts enter Unfiled.

## 2.6.0 — redesign candidate

- Separate Library, Add lesson, Settings and offline Help pages.
- Add explicit video, playlist and local-file source choices.
- Group saved lessons by playlist, with contextual and bulk export/deletion.
- Open transcripts as full pages with collapsible export and review tools.
- Preserve existing data and checkpoint processing; no database migration.

## 2.5.1 — release candidate

- Show saved checkpoint and unfinished-part repetition on pause/resume.
- Initialize resumed progress from the first unsaved part and clear stale ETA.
- Record reused-part count, resume position, audio reuse and saved-part count in safe diagnostics.
- Regression tests exercise pauses before and after the first checkpoint.

## Unreleased

- Correct current-user documentation and remove obsolete collection instructions.
- Use the tested runtime dependency lock during fresh setup.
- Add security, recovery, third-party and standards documentation.
- Add pull-request checklist and CI timeout/concurrency controls.

## 2.5.0 — release candidate

- Bounded processing stall recovery and stage/last-progress feedback.
- Measured update upload progress and slow-step guidance.
- Local media uploads and non-destructive finished-transcript recovery.

## Earlier development

2.4.2 removed collection controls; 2.4.1 repaired interface issues; 2.4.0 added library/review workflows and preserved incoming Turbo-model improvements. These versions were iterative personal builds, not independently certified stable releases.
