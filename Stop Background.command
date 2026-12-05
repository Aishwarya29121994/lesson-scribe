#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
.venv/bin/python service.py stop
echo 'Background service stopped. Open Lesson Scribe to start it again.'
