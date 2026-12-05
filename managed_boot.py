"""Stable entry point; never moved with a versioned Python environment."""
import os
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parent
os.environ['LESSON_SCRIBE_HOME']=str(ROOT)
os.environ['LESSON_SCRIBE_MANAGED']='1'
sys.path.insert(0,str(ROOT))
import updater_runtime as updates
release=updates.active()
# An interrupted helper must recover before the app opens its database.
if updates.status()['phase']=='installing':
    import time
    while updates.status()['phase']=='installing': time.sleep(.5)
os.chdir(release)
os.execv(str(release/'.venv/bin/python'),[str(release/'.venv/bin/python'),str(release/'serve.py')])
