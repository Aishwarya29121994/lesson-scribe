#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if [[ "$(uname)" != Darwin ]]; then echo 'This setup script is for macOS.'; exit 1; fi
if ! command -v brew >/dev/null; then
  echo 'Install Homebrew from https://brew.sh, then run this script again.'; exit 1
fi
brew install python@3.12 ffmpeg deno whisper-cpp
"$(brew --prefix python@3.12)/bin/python3.12" -m venv .venv
.venv/bin/python -m pip install -r requirements.lock
.venv/bin/python download_model.py "${1:-small}"
chmod +x ./*.command
.venv/bin/python install_shortcut.py
echo 'Installing the per-user background service. It will start automatically when you log in.'
.venv/bin/python service.py install
.venv/bin/python launch.py
echo 'Ready. Open Lesson Scribe in your Applications folder or bookmark http://127.0.0.1:8765.'
echo 'Keep this extracted application folder in its current location. Your transcripts are stored separately.'
