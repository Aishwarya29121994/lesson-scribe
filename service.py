"""A per-user Mac LaunchAgent: no administrator rights or remote exposure."""
import json
import os
from pathlib import Path
import plistlib
import subprocess
import sys
import time
import urllib.error
import urllib.request

ROOT=Path(os.environ.get('LESSON_SCRIBE_HOME',Path(__file__).resolve().parent))
DATA=Path(os.environ.get('TRANSCRIBER_DATA',Path.home()/'Library/Application Support/Playlist Transcriber'))
PORT=int(os.environ.get('TRANSCRIBER_PORT','8765'))
LABEL='local.lessonscribe.personal'
PLIST=Path.home()/'Library/LaunchAgents'/f'{LABEL}.plist'
DOMAIN=f'gui/{os.getuid()}'
URL=f'http://127.0.0.1:{PORT}'

def health():
    try:
        with urllib.request.urlopen(URL+'/api/health',timeout=2) as r:
            info=json.load(r)
            return info if info.get('app')=='lesson-scribe' else None
    except (OSError,ValueError): return None

def command(*args,check=False):
    return subprocess.run(['launchctl',*args],capture_output=True,text=True,check=check)

def install(autostart=True):
    if sys.platform!='darwin': raise RuntimeError('Background login setup is supported on macOS only.')
    DATA.mkdir(parents=True,exist_ok=True)
    PLIST.parent.mkdir(parents=True,exist_ok=True)
    managed=(ROOT/'active.json').exists()
    python=(ROOT/'runtime-python').read_text().strip() if managed else str(ROOT/'.venv/bin/python')
    config={'Label':LABEL,'ProgramArguments':[python,str(ROOT/'managed_boot.py' if managed else ROOT/'serve.py')],
            'WorkingDirectory':str(ROOT),'RunAtLoad':True,'KeepAlive':{'SuccessfulExit':False},'ThrottleInterval':10,
            'ProcessType':'Background',
            'EnvironmentVariables':{'PATH':'/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin','TRANSCRIBER_DATA':str(DATA),'TRANSCRIBER_PORT':str(PORT),'PYTHONUNBUFFERED':'1'},
            'StandardOutPath':str(DATA/'service.log'),'StandardErrorPath':str(DATA/'service-error.log')}
    if managed:
        helper=dict(config,Label=LABEL+'.updater',ProgramArguments=[python,str(ROOT/'updater_runtime.py')],KeepAlive=True,StandardOutPath=str(DATA/'updater.log'),StandardErrorPath=str(DATA/'updater-error.log'))
        helper['EnvironmentVariables']={**config['EnvironmentVariables'],'LESSON_SCRIBE_HOME':str(ROOT)}
        helper_path=PLIST.with_name(LABEL+'.updater.plist') if autostart else DATA/'session-updater.plist'
        helper_path.write_bytes(plistlib.dumps(helper)); helper_path.chmod(0o600)
        if command('print',DOMAIN+'/'+LABEL+'.updater').returncode:
            result=command('bootstrap',DOMAIN,str(helper_path))
            if result.returncode: raise RuntimeError('Could not start update helper: '+result.stderr.strip())
    command('bootout',DOMAIN+'/'+LABEL)
    target=PLIST if autostart else DATA/'session-service.plist'
    target.write_bytes(plistlib.dumps(config)); target.chmod(0o600)
    if autostart: (DATA/'autostart-disabled').unlink(missing_ok=True)
    result=command('bootstrap',DOMAIN,str(target))
    if result.returncode: raise RuntimeError(result.stderr.strip() or 'Could not register the background service.')
    for _ in range(20):
        if health(): return
        time.sleep(.5)
    raise RuntimeError(f'The service did not become ready. Check {DATA / "service-error.log"}. Another app may be using port {PORT}.')

def ensure():
    if health(): return
    install(autostart=not (DATA/'autostart-disabled').exists())

def stop():
    if sys.platform!='darwin': raise RuntimeError('This command is for macOS.')
    result=command('bootout',DOMAIN+'/'+LABEL)
    if result.returncode and health(): raise RuntimeError('Could not stop the background service; close any manually launched server.')

def uninstall():
    stop(); PLIST.unlink(missing_ok=True)
    command('bootout',DOMAIN+'/'+LABEL+'.updater')
    PLIST.with_name(LABEL+'.updater.plist').unlink(missing_ok=True)
    DATA.mkdir(parents=True,exist_ok=True)
    (DATA/'autostart-disabled').write_text('Automatic login startup disabled by user.\n')

if __name__=='__main__':
    action=sys.argv[1] if len(sys.argv)>1 else 'ensure'
    if action=='install': install()
    elif action=='ensure': ensure()
    elif action=='stop': stop()
    elif action=='uninstall': uninstall()
    else: raise SystemExit('Choose install, ensure, stop, or uninstall.')
    print('Lesson Scribe background service: '+action)
