#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if [[ ! -x .venv/bin/python ]]; then echo 'Run setup.command first.'; exit 1; fi
.venv/bin/python -m venv .speaker-venv
.speaker-venv/bin/python -m pip install 'pyannote.audio>=4,<5'
.speaker-venv/bin/python setup_speakers.py
