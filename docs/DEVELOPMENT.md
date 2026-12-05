# Development

Python 3.12 is the supported runtime. Keep the root Python layout: the installer and updater locate these files relative to the release directory.

```sh
python3.12 -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python -m pip install pytest httpx
.venv/bin/python -m pytest -q
```

Install ffmpeg (including ffprobe) before running the tests. Speech recognition and external downloads are mocked in tests where appropriate; media preparation uses real ffmpeg. Mac LaunchAgents and notification delivery require Mac validation.

## Layout

- `app.py`, `library_api.py`, `transfer_api.py`: local HTTP API
- `engine.py`, `process_guard.py`: processing and process supervision
- `store.py`, `library.py`: SQLite persistence and transcript operations
- `static/`: browser interface and compatibility checker bundle
- `updater_runtime.py`, `update_api.py`: update verification and recovery
- `service.py`, `setup.command`: Mac installation/background service
- `tests/`: unit, integration, and browser checks
- `docs/`: project process and release validation

Some older browser audit scripts describe superseded interfaces or need seeded test data. The pytest suite is the automated CI gate; browser scripts are not a blanket guarantee of coverage.

## Build an update

```sh
mkdir -p dist
.venv/bin/python build_release.py dist/Lesson-Scribe-Update.zip --notes 'Describe this release'
```

Update archives belong in GitHub Releases, not source control. Do not publish test-fixture releases. Keep models, transcripts, credentials, audio and databases out of Git.
