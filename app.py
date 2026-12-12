import asyncio
import contextlib
import fcntl
import io
import json
import os
from pathlib import Path
import shutil
import sqlite3
import sys
import tempfile
import time
from urllib.parse import urlparse
from contextlib import asynccontextmanager
from typing import Literal
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
import engine
import download_model
import threading
import store
import library
import library_api
import update_api
from languages import LANGUAGES

ROOT=Path(__file__).parent
VERSION='2.10.0'
runner=engine.Runner()
preview_lock=asyncio.Lock()
model_download={'active':False,'model':None,'progress':0.0,'detail':'','error':''}
model_download_task=None
model_download_cancel=threading.Event()

@asynccontextmanager
async def lifespan(app):
    store.DATA.mkdir(parents=True,exist_ok=True)
    lock=(store.DATA/'app.lock').open('a')
    try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
    except BlockingIOError:
        lock.close(); raise RuntimeError('Lesson Scribe is already running. Open its existing window.')
    try:
        update_api.recover_upload()
        store.initialize(cleanup_audio=not update_api.waiting(),resume_active=update_api.waiting())
        task=asyncio.create_task(runner.loop())
        try: yield
        finally:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError): await task
    finally:
        model_download_cancel.set()
        if model_download_task and not model_download_task.done():
            with contextlib.suppress(Exception):await asyncio.wait_for(asyncio.shield(model_download_task),20)
        lock.close()

app=FastAPI(lifespan=lifespan)
@app.middleware('http')
async def local_only(request: Request, call_next):
    host=request.headers.get('host','')
    hostname=host.split(':')[0]
    origin=request.headers.get('origin')
    if hostname not in ('localhost','127.0.0.1','testserver') or request.headers.get('sec-fetch-site')=='cross-site' or (origin and urlparse(origin).netloc!=host):
        return Response('Local access only',status_code=403)
    if update_api.waiting() and request.method not in ('GET','HEAD') and not request.url.path.startswith('/api/updates/'):
        return Response('An update is waiting for a safe checkpoint or restarting. Please wait.',status_code=503)
    response=await call_next(request)
    response.headers['X-Content-Type-Options']='nosniff'
    response.headers['Referrer-Policy']='no-referrer'
    response.headers['Cache-Control']='no-store'
    response.headers['Content-Security-Policy']="default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; media-src 'self'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"
    return response

class Links(BaseModel):
    links: list[str] = Field(min_length=1,max_length=30)
class Video(BaseModel):
    video: str = Field(pattern=r'^[\w-]{11}$')
    title: str = Field(min_length=1,max_length=500)
    duration: float | None = Field(default=None,gt=0,allow_inf_nan=False)
class ImportEntry(BaseModel):
    video:str|None=Field(default=None,pattern=r'^[\w-]{11}$')
    title:str=Field(default='Unavailable entry',max_length=500)
    reason:str=Field(default='',max_length=300)
class ImportGroup(BaseModel):
    id:str=Field(pattern=r'^[\w-]{1,150}$')
    title:str=Field(max_length=500)
    url:str=Field(max_length=500)
    entries:list[ImportEntry]=Field(max_length=1000)
class Selection(BaseModel):
    videos: list[Video] = Field(min_length=1,max_length=1000)
    model: Literal['large-v3-turbo-q5_0','large-v3-turbo','small','medium']=download_model.DEFAULT_MODEL
    language: str='auto'
    speaker_mode: Literal['single','unspecified','auto']='unspecified'
    collection: str = Field(default='My lessons',min_length=1,max_length=120)
    glossary:str|None=Field(default=None,max_length=2000)
    imports:list[ImportGroup]=Field(default_factory=list,max_length=30)
class ModelDownload(BaseModel):
    model: Literal['large-v3-turbo-q5_0','large-v3-turbo','small','medium']
class DecodeMode(BaseModel):
    mode: Literal['fast','balanced','accurate']
class Edit(BaseModel):
    revision: int
    text: str = Field(max_length=20000)
    speaker: str | None = Field(default=None,max_length=80)
class Rename(BaseModel):
    revision: int
    name: str = Field(min_length=1,max_length=80)
class QueueAction(BaseModel):
    paused: bool

def job_or_404(jid):
    job=store.get(jid)
    if not job: raise HTTPException(404,'Lesson not found')
    return job

def ready(jid):
    j=job_or_404(jid)
    if not j['result']: raise HTTPException(409,'Transcript is not ready yet.')
    return j

def speakers_ready():
    return (Path(os.environ.get('LESSON_SCRIBE_HOME',ROOT))/'.speaker-venv/bin/python').exists() and (store.DATA/'models/speakers/ready.json').exists()

@app.get('/api/health')
def health():
    return {'app':'lesson-scribe','version':VERSION,'release':update_api.release(),'ready':True,'maintenance':update_api.blocked(),'dependencies':{x:bool(shutil.which(x)) for x in ('ffmpeg','ffprobe','whisper-cli','deno')},
            'models':{x:(store.DATA/'models'/f'ggml-{x}.bin').exists() for x in download_model.MODELS},
            'default_model':download_model.DEFAULT_MODEL,'model_download':dict(model_download),'decode_mode':store.setting('decode_mode','fast'),'speakers_ready':speakers_ready(),'free_gb':round(shutil.disk_usage(store.DATA).free/1024**3,1),
            'queue_paused':store.setting('queue_paused','0')=='1','languages':LANGUAGES,
            'retention_days':7}

@app.post('/api/preview')
async def preview(body:Links):
    if preview_lock.locked():raise HTTPException(409,'A preview is already running. Please wait.')
    semaphore=asyncio.Semaphore(4)
    async def fetch(link):
        async with semaphore:
            try:
                url=engine.canonical(link);worker=engine.Runner();worker.output_limit=32*1024**2
                output=await worker.command([sys.executable,'-m','yt_dlp','--ignore-config','--flat-playlist','--dump-single-json','--ignore-errors','--playlist-end','1000','--socket-timeout','20',url],timeout=180)
                return url,json.loads(output,strict=False),None
            except Exception as e:return None,None,str(e)
    videos=[];errors=[];groups=[];seen=set()
    async with preview_lock:
        results=await asyncio.gather(*(fetch(link) for link in body.links))
        for url,data,error in results:
            if error:errors.append(error);continue
            if (data.get('playlist_count') or 0)>1000:errors.append('Only the first 1,000 playlist entries were loaded.')
            group=None
            if 'entries' in data:
                pid=engine.parse_qs(engine.urlparse(url).query).get('list',[''])[0]
                group={'id':pid,'title':str(data.get('title') or 'Playlist')[:500],'url':url,'entries':[]};groups.append(group)
            for item in data.get('entries',[data]):
                if not item or item.get('live_status') in ('is_live','is_upcoming') or item.get('availability') in ('private','premium_only','subscriber_only'):
                    title=str((item or {}).get('title','Unavailable entry'))[:500]
                    errors.append('Skipped unavailable or live lesson: '+title)
                    if group is not None:group['entries'].append({'title':title,'reason':'Unavailable, private, or live'})
                    continue
                vid=item.get('id','')
                if not engine.re.fullmatch(r'[\w-]{11}',vid):
                    if group is not None:group['entries'].append({'title':'Unavailable entry','reason':'Missing video identifier'})
                    continue
                if group is not None:group['entries'].append({'video':vid,'title':str(item.get('title') or vid)[:500]})
                if vid in seen:continue
                seen.add(vid);videos.append({'video':vid,'title':str(item.get('title') or vid)[:500],'duration':engine.finite_positive(item.get('duration'))})
    return {'videos':videos,'errors':errors,'imports':groups}

@app.get('/api/jobs')
def jobs(q: str = ''):
    output=[]
    for j in store.rows():
        if j['job_kind']!='lesson':continue
        item={k:v for k,v in j.items() if k not in ('result','report')}
        item['search_match']=bool(q and j['result'] and q.casefold() in store.result(j)['text'].casefold())
        item['has_transcript']=bool(j['result']); item['audio_available']=store.audio_available(j)
        item['help']=library.failure_help(j) if j['error'] else None
        item['report']=json.loads(j['report']) if j['report'] else None
        output.append(item)
    return output

@app.get('/api/library')
def library_page(folder:str='',q:str='',status:str='',page:int=1):
    if page<1:raise HTTPException(400,'Page must be positive.')
    if status not in ('','ready','active','attention'):raise HTTPException(400,'Invalid status filter.')
    groups=library.playlists()
    memberships={}
    for g in groups:
        for n,j in enumerate(g['lessons']):memberships.setdefault(j['id'],[]).append((g['id'],g['title'],n))
    all_jobs=jobs(q)
    rows=[j for j in all_jobs if (not folder or j['collection']==folder)
          and (not q or q.casefold() in j['title'].casefold() or j['search_match'])
          and (not status or (status=='ready' and j['has_transcript']) or (status=='active' and j['status'] in (*store.ACTIVE,'queued')) or (status=='attention' and j['status'] in ('failed','needs_review','paused','interrupted')))]
    group_order={g['id']:i for i,g in enumerate(groups)}
    def order(j):
        m=memberships.get(j['id'],[])
        return (group_order[m[0][0]],m[0][2],j['id']) if m else (len(groups),-j['created'],j['id'])
    rows.sort(key=order)
    total=len(rows);pages=max(1,(total+9)//10);page=min(page,pages);start=(page-1)*10
    output=[]
    for j in rows[start:start+10]:
        m=memberships.get(j['id'],[])
        output.append({**j,'playlist_memberships':[{'id':x[0],'title':x[1]} for x in m],'primary_playlist':m[0][0] if m else None})
    before={memberships[j['id']][0][0] for j in rows[:start] if memberships.get(j['id'])}
    return {'items':output,'total':total,'page':page,'pages':pages,'page_size':10,'continued':list(before),'playlists':groups,
            'processing':sum(j['status'] in (*store.ACTIVE,'queued') for j in all_jobs)}

@app.post('/api/jobs')
def enqueue(body: Selection):
    if body.language not in LANGUAGES: raise HTTPException(400,'Unsupported language code')
    if not (store.DATA/'models'/f'ggml-{body.model}.bin').exists(): raise HTTPException(409,f'Install the {body.model} model from App & storage → Speech models.')
    if body.speaker_mode=='auto' and not speakers_ready(): raise HTTPException(409,'Install the optional speaker model first using Setup Speakers.command, or choose manual speaker labels.')
    with store.db() as c:
        matches=[dict(r) for v in body.videos for r in c.execute("SELECT id,title FROM jobs WHERE video=? AND deleted_at IS NOT NULL AND job_kind='lesson'",(v.video,))]
    if matches:raise HTTPException(409,{'message':'Some sources are in Trash. Restore them before importing again.','trashed':matches})
    collection=body.collection.strip()
    if not collection: raise HTTPException(400,'Enter a collection name.')
    for group in body.imports:
        if engine.canonical(group.url)!=f'https://www.youtube.com/playlist?list={group.id}':raise HTTPException(400,'Invalid playlist source.')
    body.collection=collection
    videos=[v.model_dump() for v in body.videos]
    added=store.enqueue(videos,body.model,body.language,body.speaker_mode,collection,body.glossary)
    library.attach_imports([g.model_dump() for g in body.imports],videos,body)
    return {'added':added}

@app.post('/api/queue')
async def queue(body: QueueAction):
    store.set_setting('queue_paused','1' if body.paused else '0')
    if body.paused:
        await runner.stop_prefetch('queued')
        if runner.current:await runner.stop(runner.current,'queued')
    return {'paused':body.paused}

@app.post('/api/queue/resume-all')
def resume_all():
    store.set_setting('queue_paused','0')
    return {'resumed':store.resume_all()}

@app.post('/api/settings/decode')
def decode(body:DecodeMode):
    store.set_setting('decode_mode',body.mode)
    return {'mode':body.mode}

@app.post('/api/models/download')
async def model_download_start(body:ModelDownload):
    global model_download_task
    if model_download['active']:raise HTTPException(409,'A model download is already in progress.')
    model_download_cancel.clear()
    model_download.update(active=True,model=body.model,progress=0,detail='Starting model download…',error='')
    def progress(pct,detail):model_download.update(progress=pct,detail=detail)
    async def worker():
        try:
            await asyncio.to_thread(download_model.download,body.model,store.DATA,progress,model_download_cancel)
            model_download.update(progress=100,detail=body.model+' verified and installed.')
        except Exception as e:model_download.update(error=str(e),detail='Model download stopped. Retry from Speech models.')
        finally:model_download['active']=False
    model_download_task=asyncio.create_task(worker())
    return dict(model_download)

@app.post('/api/jobs/{jid}/pause')
async def pause(jid):
    j=job_or_404(jid)
    if j['status'] in (*store.ACTIVE,'queued'): await runner.stop(jid,'paused')
    return {'ok':True}

@app.post('/api/jobs/{jid}/cancel')
async def cancel(jid):
    j=job_or_404(jid)
    if j['status'] in (*store.ACTIVE,'queued','paused'): await runner.stop(jid,'cancelled')
    return {'ok':True}

@app.post('/api/jobs/{jid}/retry')
def retry(jid):
    j=job_or_404(jid)
    if j['status'] in ('failed','paused','cancelled','interrupted'):
        store.update(jid,status='queued',error='',detail='Waiting to resume from saved parts.',attempt=j['attempt']+1)
    return {'ok':True}

@app.post('/api/jobs/{jid}/reprocess')
def reprocess(jid):
    # Create a separate version; preserve edited/legacy results and their provenance.
    j=job_or_404(jid)
    if j.get('source_kind')=='local':raise HTTPException(409,'Upload the original file to create a fresh transcript.')
    if j['status'] not in store.FINAL: raise HTTPException(409,'Only finished lessons can be reprocessed.')
    new_id=__import__('uuid').uuid4().hex
    with store.db() as c:
        c.execute('INSERT INTO jobs(id,video,title,model,status,created,collection,language,speaker_mode,expected_duration,glossary_snapshot) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
           (new_id,j['video'],j['title']+' (new version)',j['model'],'queued',time.time(),j['collection'],j['language'],j['speaker_mode'],j['expected_duration'],j['glossary_snapshot']))
    return {'id':new_id}

@app.get('/api/jobs/{jid}/text')
def transcript(jid):
    j=ready(jid)
    return {**store.result(j),'revision':j['revision'],'report':json.loads(j['report']) if j['report'] else None}

@app.patch('/api/jobs/{jid}/segments/{index}')
def edit_segment(jid,index:int,body:Edit):
    j=ready(jid); data=store.result(j)
    if not 0<=index<len(data['segments']): raise HTTPException(404,'Segment not found')
    data['segments'][index]['text']=body.text
    data['segments'][index]['speaker']=body.speaker.strip() or None if body.speaker else None
    data['segments'][index]['edited']=True
    data['text']=' '.join(s['text'] for s in data['segments'])
    with store.db() as c:
        changed=c.execute('UPDATE jobs SET result=?,revision=revision+1 WHERE id=? AND revision=?',
                           (json.dumps(data,ensure_ascii=False),jid,body.revision)).rowcount
    if not changed: raise HTTPException(409,'This transcript changed in another window. Reopen it before saving.')
    return {'revision':body.revision+1}

@app.patch('/api/jobs/{jid}/speakers/{speaker}')
def rename_speaker(jid,speaker:str,body:Rename):
    j=ready(jid); data=store.result(j)
    if speaker not in {s.get('speaker') for s in data['segments']}: raise HTTPException(404,'Speaker label not found')
    data['speaker_names'][speaker]=body.name.strip() or speaker
    with store.db() as c:
        changed=c.execute('UPDATE jobs SET result=?,revision=revision+1 WHERE id=? AND revision=?',
            (json.dumps(data,ensure_ascii=False),jid,body.revision)).rowcount
    if not changed: raise HTTPException(409,'This transcript changed. Reopen it before saving.')
    return {'revision':body.revision+1}

@app.get('/api/jobs/{jid}/audio')
def audio(jid):
    j=job_or_404(jid)
    if not store.audio_available(j): raise HTTPException(410,'Audio is no longer retained. Use the original YouTube link.')
    path=store.audio_path(jid)
    return FileResponse(path,media_type='audio/wav' if path.suffix=='.wav' else 'audio/mp4')

@app.delete('/api/jobs/{jid}/audio')
def delete_audio(jid):
    j=job_or_404(jid)
    if j['status'] in (*store.ACTIVE,'queued'): raise HTTPException(409,'Pause this lesson before deleting its audio.')
    with store.db() as c:
        if c.execute("SELECT 1 FROM jobs WHERE parent_job=? AND status IN ('queued','downloading','normalizing','transcribing','speakers','verifying','paused','interrupted')",(jid,)).fetchone():raise HTTPException(409,'Cancel section jobs before deleting their source audio.')
    store.remove_audio(jid)
    if j['status'] not in store.FINAL:
        with store.db() as c: c.execute('DELETE FROM chunks WHERE job=?',(jid,))
        store.update(jid,processed_seconds=0,progress=0)
    return {'ok':True}

@app.delete('/api/jobs/{jid}')
def delete_job(jid):
    j=job_or_404(jid)
    if j['status'] in (*store.ACTIVE,'queued'): raise HTTPException(409,'Pause or cancel the lesson before deleting it.')
    with store.db() as c:
        if c.execute("SELECT 1 FROM jobs WHERE parent_job=? AND status IN ('queued','downloading','normalizing','transcribing','speakers','verifying','paused','interrupted')",(jid,)).fetchone():raise HTTPException(409,'Cancel section jobs before deleting this lesson.')
    import journal
    journal.trash([jid])
    return {'ok':True,'trashed':[jid]}

@app.get('/api/jobs/{jid}/export')
def download(jid,fmt:Literal['txt','md','json','srt','vtt']='md',timestamps:bool=True,speakers:bool=True):
    j=ready(jid)
    try: content=library.notes_text(j,fmt,timestamps,speakers) if fmt in ('md','txt') else store.export(j,fmt)
    except ValueError as e: raise HTTPException(409,str(e))
    return Response(content,media_type='text/plain',headers={'Content-Disposition':f'attachment; filename="{j["video"]}.{fmt}"'})

@app.get('/api/export')
def bundle(fmt:Literal['zip','md']='zip',collection:str|None=None):
    if fmt=='md':
        text='\n\n---\n\n'.join(library.notes_text(j,'md') for j in store.rows(collection) if j['result'] and j['status'] in store.FINAL and j['job_kind']=='lesson')
        return Response(text,media_type='text/markdown',headers={'Content-Disposition':'attachment; filename="transcripts.md"'})
    return Response(store.archive(collection),media_type='application/zip',headers={'Content-Disposition':'attachment; filename="transcripts.zip"'})

@app.get('/api/backup')
def backup():
    with tempfile.TemporaryDirectory() as tmp:
        path=Path(tmp)/'jobs.sqlite3'
        with store.db() as source:
            target=sqlite3.connect(path); source.backup(target); target.close()
        return Response(path.read_bytes(),media_type='application/octet-stream',headers={'Content-Disposition':f'attachment; filename="lesson-scribe-{time.strftime("%Y-%m-%d")}.sqlite3"'})

@app.get('/api/diagnostics')
def diagnostics():
    data=library.safe_diagnostics(health(),update_api.state())
    return Response(json.dumps(data,ensure_ascii=False,indent=2),media_type='application/json',headers={'Content-Disposition':'attachment; filename="lesson-scribe-diagnostics.json"'})

import transfer_api
transfer_api.register(app)
library_api.register(app,health,job_or_404)
update_api.register(app,VERSION)

import protection
protection.register(app)

import journal
journal.register(app)

app.mount('/',StaticFiles(directory=ROOT/'static',html=True),name='ui')
