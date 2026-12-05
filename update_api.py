"""Local update API and checkpoint state shared with the stable helper."""
import asyncio
import hashlib
import json
import os
import secrets
import shutil
import time
import uuid
from pathlib import Path
from fastapi import HTTPException, Request
import updater_runtime as runtime

TOKEN=secrets.token_urlsafe(32)
upload_lock=asyncio.Lock()

def enabled(): return (runtime.ROOT/'active.json').exists() and os.environ.get('LESSON_SCRIBE_MANAGED')=='1'
def state(): return runtime.status() if enabled() else {'phase':'unavailable','message':'Run Install Update Support.command once to enable in-app updates.'}
def recover_upload():
    if enabled() and state()['phase']=='uploading':
        runtime.change(phase='failed',message='Upload was interrupted. Select the update ZIP again.')
        for path in runtime.state_dir().glob('upload-*.zip'): path.unlink(missing_ok=True)

def blocked(): return enabled() and state()['phase'] in runtime.MAINTENANCE
def waiting(): return enabled() and state()['phase'] in {'waiting',*runtime.MAINTENANCE}
def release():
    try: return json.loads((Path(__file__).parent/'release.json').read_text())['version']
    except FileNotFoundError: return None

def authorize(request):
    if not enabled(): raise HTTPException(409,'Run the one-time update-support installer first.')
    if request.headers.get('origin')!=str(request.base_url).rstrip('/') or not secrets.compare_digest(request.headers.get('x-update-token',''),TOKEN):
        raise HTTPException(403,'Reload this local page before updating.')

async def stage(request: Request,current):
    authorize(request)
    if upload_lock.locked(): raise HTTPException(409,'Another upload is in progress.')
    async with upload_lock:
        with runtime.journal_lock():
            if state()['phase'] in {*runtime.BUSY,'staged','uploading'}: raise HTTPException(409,'Finish or cancel the current update first.')
            runtime.atomic_json(runtime.state_dir()/'status.json',{'phase':'uploading','message':'Checking update package…'})
        archive=runtime.state_dir()/('upload-'+uuid.uuid4().hex+'.zip')
        target=None
        try:
            size=0
            with archive.open('wb') as f:
                async for data in request.stream():
                    size+=len(data)
                    if size>runtime.MAX_ARCHIVE: raise ValueError('Select an update ZIP smaller than 32 MB.')
                    f.write(data)
            if shutil.disk_usage(runtime.ROOT).free<2*1024**3: raise ValueError('Free at least 2 GB before updating.')
            manifest=await asyncio.to_thread(runtime.validate,archive,current)
            target=await asyncio.to_thread(runtime.extract,archive,manifest)
            return runtime.change(phase='staged',id=uuid.uuid4().hex,version=manifest['version'],notes=manifest['notes'],cancel=False,message='Update checked. Ready to install.')
        except asyncio.CancelledError:
            runtime.change(phase='failed',message='Upload was interrupted. Select the ZIP again.')
            raise
        except Exception as e:
            if target: shutil.rmtree(target,ignore_errors=True)
            runtime.change(phase='failed',message=str(e))
            raise HTTPException(400,str(e))
        finally: archive.unlink(missing_ok=True)

def register(app,current):
    @app.get('/api/updates')
    def get_updates():
        s=state();age=max(0,time.time()-s.get('updated_at',time.time()))
        advice=''
        if age>300 and s['phase'] in {'requested','preparing','waiting'}:advice='This step is taking longer than usual. You can cancel this update and retry; your current library stays saved.'
        return {**s,'phase_age_seconds':round(age),'advice':advice,'installed_version':current,'enabled':enabled(),'token':TOKEN}

    @app.post('/api/updates/stage')
    async def upload(request: Request): return await stage(request,current)

    @app.post('/api/updates/install')
    def install(request: Request):
        authorize(request)
        with runtime.journal_lock():
            s=state()
            if s['phase']!='staged': raise HTTPException(409,'Select and validate an update first.')
            s.update(phase='requested',message='Update requested.',cancel=False)
            runtime.atomic_json(runtime.state_dir()/'status.json',s)
        return s

    @app.post('/api/updates/cancel')
    def cancel(request: Request):
        authorize(request)
        with runtime.journal_lock():
            s=state()
            if s['phase']=='staged':
                target=runtime.ROOT/'releases'/s['version']
                if target!=runtime.active(): shutil.rmtree(target,ignore_errors=True)
                s.update(phase='cancelled',message='Update cancelled.')
            elif s['phase'] in {'requested','preparing','waiting'}: s['cancel']=True
            else: raise HTTPException(409,'This update can no longer be cancelled.')
            runtime.atomic_json(runtime.state_dir()/'status.json',s)
        return s
