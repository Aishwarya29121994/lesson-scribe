#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
if [[ ! -x .venv/bin/python ]]; then echo 'Run bash setup.command first.'; read -r -p 'Press Return to close.'; exit 1; fi
.venv/bin/python launch.py
