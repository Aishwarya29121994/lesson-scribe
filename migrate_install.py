"""One-time migration. Leave library/models and non-relocatable old venvs in place."""
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import zipfile
import updater_runtime as u

SOURCE=Path(__file__).resolve().parent

def main():
    if sys.platform!='darwin': raise RuntimeError('Run this installer on your Mac.')
    if not (u.ROOT/'app.py').exists() and not (u.ROOT/'active.json').exists():
        raise RuntimeError('Existing Lesson Scribe was not found in ~/Applications/Lesson-Scribe. Keep the current app there and run this installer again.')
    if (u.ROOT/'active.json').exists():
        raise RuntimeError('Update support is already installed. Use App & storage → Updates to select the update ZIP.')
    archive=SOURCE/'Lesson-Scribe-Update-2.3.0.zip'
    manifest=u.validate(archive,'0.0.0')
    target=u.ROOT/'releases'/manifest['version']
    if target.exists(): shutil.rmtree(target) # only the unactivated bootstrap release
    target=u.extract(archive,manifest)
    print('Preparing the new version. Your existing app can keep running.',flush=True)
    u.prepare(target)
    backup=u.ROOT/('before-updater-'+time.strftime('%Y%m%d-%H%M%S'))
    backup.mkdir()
    plist=Path.home()/'Library/LaunchAgents'/f'{u.LABEL}.plist'
    session=u.DATA/'session-service.plist'
    old_plist=plist if plist.exists() else session
    old_plist_bytes=old_plist.read_bytes() if old_plist.exists() else None
    files=['service.py','launch.py','install_shortcut.py','managed_boot.py','updater_runtime.py','runtime-python','Launch.command','Stop Background.command','Disable Automatic Startup.command']
    for name in files:
        if (u.ROOT/name).exists(): shutil.copy2(u.ROOT/name,backup/name)
    shortcut=Path.home()/'Applications/Lesson Scribe.app'
    if shortcut.exists(): shutil.copytree(shortcut,backup/'Lesson Scribe.app')
    print('Stopping the existing app. Completed transcription chunks remain saved.',flush=True)
    u.stop_app();u.backup_database(backup/'jobs.sqlite3')
    try:
        for name in ['service.py','launch.py','install_shortcut.py','managed_boot.py','updater_runtime.py']:
            shutil.copy2(SOURCE/name,u.ROOT/name)
        (u.ROOT/'runtime-python').write_text(str(Path(sys._base_executable).resolve()))
        for name,action in [('Launch.command','ensure'),('Stop Background.command','stop'),('Disable Automatic Startup.command','uninstall')]:
            script='#!/bin/bash\nset -euo pipefail\ncd "$(dirname "$0")"\npython_path="$(cat runtime-python)"\n'
            script+='"$python_path" '+('launch.py\n' if action=='ensure' else 'service.py '+action+'\n')
            (u.ROOT/name).write_text(script);(u.ROOT/name).chmod(0o755)
        u.switch(manifest['version'])
        u.change(phase='idle',message='Update support installed.')
        env={**os.environ,'LESSON_SCRIBE_HOME':str(u.ROOT)}
        # Preserve automatic-login preference; service.ensure uses the persisted opt-out marker.
        subprocess.run([sys.executable,u.ROOT/'service.py','ensure'],env=env,check=True)
        u.health(manifest['version'])
        subprocess.run([sys.executable,u.ROOT/'install_shortcut.py'],env=env,check=True)
    except Exception:
        u.launchctl('bootout',u.DOMAIN+'/'+u.LABEL+'.updater');u.stop_app()
        u.restore_database(backup/'jobs.sqlite3')
        (u.ROOT/'active.json').unlink(missing_ok=True)
        for name in files:
            if (backup/name).exists(): shutil.copy2(backup/name,u.ROOT/name)
            else: (u.ROOT/name).unlink(missing_ok=True)
        if (backup/'Lesson Scribe.app').exists():
            shutil.rmtree(shortcut,ignore_errors=True);shutil.copytree(backup/'Lesson Scribe.app',shortcut)
        if old_plist_bytes:
            old_plist.write_bytes(old_plist_bytes);u.launchctl('bootstrap',u.DOMAIN,str(old_plist))
        raise
    subprocess.run(['open','http://127.0.0.1:8765'])
    print('Update support installed. Future updates: App & storage → Updates → Choose update ZIP.',flush=True)

if __name__=='__main__':
    try: main()
    except Exception as e: print('Installation stopped: '+str(e),file=sys.stderr);sys.exit(1)
