#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
python_path="$(brew --prefix python@3.12)/bin/python3.12"
"$python_path" migrate_install.py
printf '\nPress Return to close.\n'
read -r
