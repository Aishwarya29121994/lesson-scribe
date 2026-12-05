"""Create a small Mac application that opens the local service."""
from pathlib import Path
import shlex
import subprocess
import json
import os
root=Path(os.environ.get('LESSON_SCRIBE_HOME',Path(__file__).resolve().parent))
app=Path.home()/'Applications'/'Lesson Scribe.app'
app.parent.mkdir(exist_ok=True)
python=(root/'runtime-python').read_text().strip() if (root/'runtime-python').exists() else str(root/'.venv/bin/python')
command=shlex.join([python,str(root/'launch.py')])
# AppleScript string literals accept escaped quotes and backslashes.
script='do shell script '+json.dumps(command)
subprocess.run(['osacompile','-o',str(app),'-e',script],check=True)
print('Application shortcut created at '+str(app))
