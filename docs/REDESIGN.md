# Study workspace — 2.7.1 candidate

Library is the home screen. Navigation has Library, Add lessons, Settings, and Help & About. Hash routes reopen transcripts directly; returning from the reader preserves Library's current filters and page.

## Folders and Library

Each lesson belongs to one folder. The legacy default “My lessons” is displayed as Unfiled. Existing named groups remain available. Create and rename folders with explicit save/cancel controls. Moving lessons preserves processing settings, checkpoints and transcripts; deleting a folder moves its contents into Unfiled. Lesson deletion remains a separate destructive operation.

The paginated `/api/library` query accepts folder, q, status and page. It returns up to ten unique lessons, filtered totals, page counts, primary and additional playlist memberships, continuation labels and a processing count. Existing `/api/jobs` polling remains compatible. A lesson in more than one playlist appears under one primary heading and lists other memberships as metadata. Unavailable source entries are summarized separately and do not count as lessons.

Playlist display names use the additive `playlist_names` table; source refreshes preserve them. Folder operations reuse existing collection APIs and storage. Local uploads now accept the destination collection. Restoring missing finished transcripts puts them into Unfiled; it does not restore organizational metadata or change existing transcripts.

## Imports and reader

Add lessons starts with Save to folder. Model and language are visible before confirmation. The browser remembers the last explicit model choice; otherwise Small is preferred when installed. Installing a model does not silently select it. YouTube Continue only previews; Transcribe N lessons starts processing. Local audio/video files require review before Upload and transcribe. They must contain readable audio and be no larger than 2 GB; PDF and Word files are unsupported.

View everything is the default reader tab. Copy matching passages uses the active text/review filters, with timestamps in transcript order; each passage also has a copy button. Copy entire transcript is separate. Export offers Markdown/plain text, timestamp/speaker options, an explicitly opened preview, Copy export and Download with the same formatting. Review tools and More actions are visible tabs above the text. Edits must be saved or cancelled before switching tabs.

## Validation and reproduction

Backend regression suite: `python -m pytest -q`. Browser tests use disposable data, synthetic text and placeholder models, not personal transcripts or real speech models:

```sh
TRANSCRIBER_DATA=/tmp/lesson-workspace-test python tests/seed_workspace.py
TRANSCRIBER_DATA=/tmp/lesson-workspace-test TRANSCRIBER_PORT=8776 python serve.py
# In another terminal, with Playwright and Chromium installed:
node tests/workspace_browser.cjs
```

Use a fresh data directory for the seed. The browser test covers 35 lessons, pagination, filters, clipboard scope, export parity, unsaved edits, model persistence, folder creation, explicit import review and mobile overflow. Earlier browser audit scripts describe previous UI versions and are not current acceptance scripts.

Mac acceptance remains required: back up the library, install the update through Settings, verify existing lessons/models, process one real lesson into a folder, pause/resume after a saved part, edit/reopen text, copy search matches, export both formats, and restart the app. No real Mac recording, notification delivery, or speech-model benchmark is claimed by the Linux tests.

Library mutations bypass the menu/focus polling guard so deleted rows disappear immediately. In-flight responses predating a mutation are discarded and fetched again. Success notices expire after five seconds (paused while hovered/focused); errors stay until dismissed. `tests/deletion_browser.cjs` exercises menu/bulk/reader deletion, last-page correction and failure retention against a fresh seed.
