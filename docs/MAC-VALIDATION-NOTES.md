# Mac validation notes

## 2026-12-06 — version 2.5.0

User reports previously stuck/paused lessons and a new lesson completed; transcripts readable and exported as Markdown and plain text. Backup downloaded. Supplied safe diagnostics show all seven listed jobs completed, including the approximately 16:28 test lesson with 988.903063 processed seconds and 100% progress. This establishes completion, not transcription accuracy.

### Open: pause/resume evidence and progress display

After pausing and refreshing, Resume was available. User reports resumed transcription appeared to begin at zero. Display showed Transcribing, 0.0%, 00:00:00 / 00:16:28 and 00:01:55 active time. Pre-pause processed position is unknown. Do not classify this as confirmed checkpoint loss or a passed resume-efficiency test.

Diagnostics omit saved-part count, resume start, cached-source reuse and recovery history. Add these non-content fields and clearer resume messaging, then reproduce pauses both within the first five-minute chunk and after one completed chunk. Confirm completed chunks are skipped and only unfinished work repeats. Include restart recovery separately.

No personal backup, transcripts or raw diagnostic attachments are to be committed or published. Next acceptance check: a small playlist, selecting two or three previously unprocessed short lessons, checking totals, per-lesson completion and export.

### Playlist and combined plain-text export — passed

User reports selecting four playlist lessons, all completing with readable transcripts. Inspected supplied lesson-notes.txt locally: four separate titled sections, each with one source header and nonempty timestamped transcript (237, 333, 299 and 285 timestamp entries respectively). Confirms combined export contains four lessons; does not independently verify recognition accuracy or full source coverage. No transcript content or original attachment published. Next check: a short local audio upload with known spoken content.

### Resume regression verification (development)

Added tests before and after the first saved part. These simulate speech recognition with real audio preparation and verify no redownload and that saved parts are skipped. Version 2.5.1 adds explicit resume position, reused parts and cache reuse diagnostics. The original user's zero-progress report remains consistent with an unfinished first part; no evidence of actual saved-part loss has been established. Mac retest remains pending.

Additional user-reported passes: local Tamil media produced text; English media and editing worked; edits survived refresh. Backup recovery reported zero restored/three existing and preserved an edited sentence. Recognition accuracy and restoring missing transcripts remain unverified.
