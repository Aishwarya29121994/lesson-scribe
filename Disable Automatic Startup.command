#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
.venv/bin/python service.py uninstall
echo 'Automatic startup disabled. Your library and models remain saved.'
