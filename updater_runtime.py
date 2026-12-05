"""Protocol 1 update manager. Standard library only; installed outside releases."""
import contextlib
import fcntl
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import signal
import sqlite3
import stat
import subprocess
import sys
import time
import urllib.request
import uuid
import zipfile

PROTOCOL=1
MAX_ARCHIVE=32*1024**2
MAX_EXPANDED=64*1024**2
BUSY={'requested','preparing','waiting','installing','restarting','rolling_back'}
MAINTENANCE={'installing','restarting','rolling_back'}
ROOT=Path(os.environ.get('LESSON_SCRIBE_HOME',Path.home()/'Applications/Lesson-Scribe'))
DATA=Path(os.environ.get('TRANSCRIBER_DATA',Path.home()/'Library/Application Support/Playlist Transcriber'))
LABEL='local.lessonscribe.personal'
DOMAIN=f'gui/{os.getuid()}'

def state_dir():
    p=ROOT/'updates'; p.mkdir(parents=True,exist_ok=True); return p

def atomic_json(path,value):
    temp=path.with_name(path.name+'.tmp-'+uuid.uuid4().hex)
    with temp.open('w') as f:
        json.dump(value,f); f.flush(); os.fsync(f.fileno())
    os.replace(temp,path)
    fd=os.open(path.parent,os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)

def status():
    try: return json.loads((state_dir()/'status.json').read_text())
    except FileNotFoundError: return {'phase':'idle'}

@contextlib.contextmanager
def journal_lock():
    with (state_dir()/'journal.lock').open('a') as f:
        fcntl.flock(f,fcntl.LOCK_EX); yield

def change(**values):
    with journal_lock():
        s=status(); s.update(values,updated_at=time.time()); atomic_json(state_dir()/'status.json',s); return s

def version(value):
    if not isinstance(value,str) or not re.fullmatch(r'\d+\.\d+\.\d+',value): raise ValueError('Invalid release version.')
    return tuple(map(int,value.split('.')))

def active():
    release=json.loads((ROOT/'active.json').read_text())['release']
    if not re.fullmatch(r'\d+\.\d+\.\d+',release): raise ValueError('Invalid installed release.')
    return ROOT/'releases'/release

def validate(archive,current):
    if archive.stat().st_size>MAX_ARCHIVE: raise ValueError('Update exceeds the 32 MB upload limit.')
    with zipfile.ZipFile(archive) as z:
        infos=z.infolist(); names=[i.filename for i in infos]
        if len(names)!=len(set(names)) or len(names)>1000: raise ValueError('Duplicate or excessive archive entries.')
        if sum(i.file_size for i in infos)>MAX_EXPANDED: raise ValueError('Expanded update is too large.')
        for i in infos:
            path=PurePosixPath(i.filename)
            mode=i.external_attr>>16
            if (path.is_absolute() or '..' in path.parts or '\\' in i.filename or ':' in i.filename
                or str(path)!=i.filename or i.is_dir() or stat.S_ISLNK(mode)
                or (stat.S_IFMT(mode) not in (0,stat.S_IFREG))):
                raise ValueError('Unsafe update entry.')
        if 'release.json' not in names: raise ValueError('Select an updater ZIP, not a legacy installation ZIP.')
        if z.getinfo('release.json').file_size>128*1024: raise ValueError('Manifest too large.')
        m=json.loads(z.read('release.json'))
        if m.get('app')!='lesson-scribe' or m.get('protocol')!=PROTOCOL or m.get('schema')!=2 or m.get('migration')!='additive':
            raise ValueError('This release requires a separate migration installer.')
        if version(m.get('version'))<=version(current): raise ValueError('Select a version newer than the installed version.')
        if m.get('system_dependencies')!=['python3.12','ffmpeg','ffprobe','whisper-cli','deno']:
            raise ValueError('System dependency changes require a migration installer.')
        files=m.get('files')
        if not isinstance(files,dict) or set(names)!={'release.json',*files}: raise ValueError('Manifest file list does not match the ZIP.')
        if not {'app.py','serve.py','requirements.lock','static/index.html','engine.py','store.py'}<=set(files): raise ValueError('Incomplete release.')
        for name,digest in files.items():
            if name.startswith('.') or any(part.startswith('.') for part in PurePosixPath(name).parts): raise ValueError('Hidden files are not allowed.')
            if not isinstance(digest,str) or hashlib.sha256(z.read(name)).hexdigest()!=digest: raise ValueError('Update checksum mismatch.')
        if not isinstance(m.get('notes'),str) or len(m['notes'])>10000: raise ValueError('Invalid release notes.')
        declared=re.search(r"^VERSION='([^']+)'",z.read('app.py').decode(),re.M)
        if not declared or declared[1]!=m['version']: raise ValueError('App version does not match the manifest.')
        lock=z.read('requirements.lock').decode().splitlines()
        if not lock or any(not re.fullmatch(r'[A-Za-z0-9_.-]+==[A-Za-z0-9_.+!-]+',line) for line in lock): raise ValueError('Dependencies must be pinned package versions.')
        return m

def extract(archive,manifest):
    target=ROOT/'releases'/manifest['version']
    if target.exists(): raise ValueError('Release directory already exists. Cancel this update and select a new release.')
    target.mkdir(parents=True)
    try:
        with zipfile.ZipFile(archive) as z:
            for name in ['release.json',*manifest['files']]:
                p=target/name; p.parent.mkdir(parents=True,exist_ok=True); p.write_bytes(z.read(name))
        return target
    except Exception:
        shutil.rmtree(target,ignore_errors=True); raise

def cancelled(): return status().get('cancel',False)

class Cancelled(Exception): pass

def run_checked(args,timeout=900,cancellable=True):
    with (state_dir()/'update.log').open('a') as log:
        process=subprocess.Popen(list(map(str,args)),stdout=log,stderr=log,start_new_session=True)
        began=time.monotonic()
        try:
            while process.poll() is None:
                if cancellable and cancelled(): raise Cancelled('Update cancelled. Current version kept.')
                if time.monotonic()-began>timeout: raise RuntimeError('Update step timed out; see update.log.')
                time.sleep(.2)
            if process.returncode: raise RuntimeError('Update preparation failed. See update.log for details.')
        finally:
            if process.poll() is None:
                os.killpg(process.pid,signal.SIGTERM)
                try: process.wait(5)
                except subprocess.TimeoutExpired: os.killpg(process.pid,signal.SIGKILL); process.wait()

def prepare(target):
    if shutil.disk_usage(ROOT).free<2*1024**3: raise RuntimeError('Free at least 2 GB before installing an update.')
    run_checked([sys.executable,'-m','venv',target/'.venv'])
    python=target/'.venv/bin/python'
    run_checked([python,'-m','pip','install','--disable-pip-version-check','-r',target/'requirements.lock'])
    run_checked([python,'-m','pip','check'])
    # Import only: no application lifespan or database migration runs here.
    run_checked([python,'-c',f'import sys; sys.path.insert(0,{str(target)!r}); import app'])

def launchctl(*args): return subprocess.run(['launchctl',*args],capture_output=True,text=True)

def stop_app():
    launchctl('bootout',DOMAIN+'/'+LABEL)
    # A stopped HTTP listener alone does not prove SQLite writers have exited.
    with (DATA/'app.lock').open('a') as f:
        deadline=time.monotonic()+30
        while True:
            try: fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB); break
            except BlockingIOError:
                if time.monotonic()>deadline: raise RuntimeError('The app did not stop. Update was not applied.')
                time.sleep(.2)

def start_app():
    plist=Path.home()/'Library/LaunchAgents'/f'{LABEL}.plist'
    if not plist.exists(): plist=DATA/'session-service.plist'
    r=launchctl('bootstrap',DOMAIN,str(plist))
    if r.returncode and launchctl('print',DOMAIN+'/'+LABEL).returncode:
        raise RuntimeError('Could not restart the app: '+r.stderr.strip())
    launchctl('kickstart',DOMAIN+'/'+LABEL)

def health(expected,timeout=60):
    deadline=time.monotonic()+timeout
    while time.monotonic()<deadline:
        try:
            with urllib.request.urlopen('http://127.0.0.1:8765/api/health',timeout=2) as r: data=json.load(r)
            if data.get('app')=='lesson-scribe' and data.get('release')==expected and data.get('ready'): return
        except (OSError,ValueError): pass
        time.sleep(.5)
    raise RuntimeError('Updated app did not pass its startup check.')

def backup_database(destination):
    temporary=destination.with_name(destination.name+'.pending')
    temporary.unlink(missing_ok=True)
    with sqlite3.connect(DATA/'jobs.sqlite3') as source, sqlite3.connect(temporary) as backup:
        source.backup(backup)
        if backup.execute('PRAGMA quick_check').fetchone()[0]!='ok': raise RuntimeError('Database backup check failed.')
    with temporary.open('rb') as f: os.fsync(f.fileno())
    os.replace(temporary,destination)
    fd=os.open(destination.parent,os.O_RDONLY)
    try: os.fsync(fd)
    finally: os.close(fd)

def restore_database(source):
    if not source.exists(): raise RuntimeError('Recovery backup is missing. Library was not replaced.')
    temp=DATA/'restore.sqlite3'; shutil.copy2(source,temp)
    for suffix in ('-wal','-shm'): (DATA/('jobs.sqlite3'+suffix)).unlink(missing_ok=True)
    os.replace(temp,DATA/'jobs.sqlite3')

def switch(release): atomic_json(ROOT/'active.json',{'release':release})

def rollback(s,reason):
    change(phase='rolling_back',message='Restoring previous version…')
    stop_app()
    backup=state_dir()/s['backup']
    # A crash before a backup was made cannot have switched the release.
    if backup.exists(): restore_database(backup)
    switch(s['previous'])
    start_app(); health(s['previous'])
    change(phase='failed',message='Previous version restored. '+reason,cancel=False)
    failed=ROOT/'releases'/s['version']
    if failed!=active(): shutil.rmtree(failed,ignore_errors=True)

def checkpoint_ready():
    with sqlite3.connect(DATA/'jobs.sqlite3',timeout=30) as c:
        return not c.execute("SELECT 1 FROM jobs WHERE status IN ('downloading','normalizing','transcribing','speakers','verifying') LIMIT 1").fetchone()

def transaction():
    s=status()
    if s['phase'] in MAINTENANCE:
        rollback(s,'An interrupted installation was recovered.'); return
    target=ROOT/'releases'/s['version']
    try:
        if s['phase']=='requested':
            change(phase='preparing',message='Preparing dependencies; your current app remains available.')
            prepare(target)
        elif s['phase']=='preparing':
            raise RuntimeError('Preparation was interrupted. Cancel and select the package again.')
        if cancelled(): raise Cancelled('Update cancelled.')
        change(phase='waiting',message='Waiting for the current saved chunk or stage to finish…')
        while not checkpoint_ready():
            if cancelled(): raise Cancelled('Update cancelled.')
            time.sleep(.5)
        # Serialize cancellation against the irreversible part of the transaction.
        with journal_lock():
            s=status()
            if s.get('cancel'): raise Cancelled('Update cancelled.')
            s.update(phase='installing',previous=active().name,backup='backup-'+s['id']+'.sqlite3',message='Installing update…')
            atomic_json(state_dir()/'status.json',s)
        required=max(512*1024**2,(DATA/'jobs.sqlite3').stat().st_size*3)
        if shutil.disk_usage(DATA).free<required: raise RuntimeError('Not enough space to back up the library safely.')
        stop_app(); backup_database(state_dir()/s['backup'])
        switch(s['version']); change(phase='restarting',message='Restarting and checking the new version…')
        start_app(); health(s['version'])
        change(phase='complete',message='Updated successfully to '+s['version']+'.',cancel=False)
        with contextlib.suppress(OSError): prune(s)
    except Exception as e:
        s=status()
        if s['phase'] in MAINTENANCE: rollback(s,str(e))
        else:
            change(phase='cancelled' if isinstance(e,Cancelled) else 'failed',message=str(e),cancel=False)
            if target.exists() and target!=active(): shutil.rmtree(target)

def prune(s):
    # Only remove release directories with our manifest, never installation/user backups.
    for path in (ROOT/'releases').iterdir():
        if path.name in {s['version'],s['previous']} or path.is_symlink(): continue
        try:
            manifest=json.loads((path/'release.json').read_text())
            if manifest.get('app')=='lesson-scribe' and manifest.get('version')==path.name: shutil.rmtree(path)
        except (OSError,ValueError): pass
    for path in state_dir().glob('backup-*.sqlite3'):
        if path.name!=s['backup']: path.unlink(missing_ok=True)

def helper():
    # The helper has its own LaunchAgent and is not a child of the web service.
    with (state_dir()/'helper.lock').open('a') as f:
        try: fcntl.flock(f,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError: return
        while True:
            try:
                if status()['phase'] in BUSY: transaction()
            except Exception as e:
                # Keep maintenance active if recovery itself fails; never start jobs against uncertain data.
                change(message='Recovery needs attention: '+str(e))
            time.sleep(1)

if __name__=='__main__': helper()
