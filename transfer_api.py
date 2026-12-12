"""Local media upload and non-destructive transcript recovery from SQLite backups."""
import asyncio,json,shutil,sqlite3,time,uuid,re
from pathlib import Path
from fastapi import HTTPException,Request
import store,engine

async def receive(request,path,limit):
    size=0
    with path.open('wb') as f:
        async for block in request.stream():
            size+=len(block)
            if size>limit:raise HTTPException(413,'File exceeds the supported size limit.')
            if shutil.disk_usage(store.DATA).free<len(block)+512*1024**2:raise HTTPException(409,'Not enough free disk space.')
            f.write(block)
    if not size:raise HTTPException(400,'Choose a non-empty file.')


def inspect_backup(path):
    c=sqlite3.connect(f'file:{path}?mode=ro',uri=True)
    try:
        c.execute('PRAGMA trusted_schema=OFF')
        deadline=time.monotonic()+10
        c.set_progress_handler(lambda:time.monotonic()>deadline,10000)
        if c.execute('PRAGMA quick_check').fetchone()[0]!='ok':raise ValueError('Backup integrity check failed.')
        if c.execute("SELECT type FROM sqlite_master WHERE name='jobs'").fetchone()!=('table',):raise ValueError('Not a Lesson Scribe backup.')
        c.row_factory=sqlite3.Row
        rows=[dict(r) for r in c.execute("SELECT * FROM jobs WHERE result IS NOT NULL AND status IN ('completed','needs_review') LIMIT 10001")]
        if len(rows)>10000:raise ValueError('Backup exceeds 10,000 transcripts.')
        rows=[row for row in rows if row.get('job_kind','lesson')=='lesson']
        for row in rows:
            if not isinstance(row.get('id'),str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',row['id']):raise ValueError('Invalid lesson identifier in backup.')
            data=json.loads(row['result'])
            if not isinstance(data.get('segments'),list) or not isinstance(data.get('text'),str):raise ValueError('Invalid transcript in backup.')
            for segment in data['segments']:
                if not isinstance(segment.get('text'),str) or not isinstance(segment.get('start'),(float,int)):raise ValueError('Invalid transcript segment.')
        return rows
    finally:c.close()


def register(app):
    @app.post('/api/media')
    async def media(request:Request,model:str='small',language:str='auto',name:str='Uploaded lesson',collection:str='My lessons'):
        from languages import LANGUAGES
        if model not in {'small','medium','large-v3-turbo','large-v3-turbo-q5_0'} or not (store.DATA/'models'/f'ggml-{model}.bin').exists():raise HTTPException(400,'Select an installed speech model.')
        if language not in LANGUAGES:raise HTTPException(400,'Unsupported language.')
        import library
        if collection not in {f['name'] for f in library.collections()}:raise HTTPException(400,'Choose an existing folder.')
        jid=uuid.uuid4().hex;work=store.DATA/'work'/jid;work.mkdir(parents=True)
        try:
            source=work/'source.media'
            await receive(request,source,2*1024**3)
            try:duration=await engine.Runner().probe(source)
            except RuntimeError:raise HTTPException(400,'Cannot read usable audio from this file. Choose a supported audio or video file.')
            (work/'source.info.json').write_text(json.dumps({'duration':duration}))
            with store.db() as c:
                c.execute("INSERT INTO jobs(id,video,title,model,status,created,collection,language,speaker_mode,expected_duration,source_kind) VALUES(?,?,?,?,?,?,?,?,?,?,?)",(jid,jid[:11],Path(name).name[:500] or 'Uploaded lesson',model,'queued',time.time(),collection,language,'unspecified',duration,'local'))
            return {'id':jid}
        except BaseException:
            shutil.rmtree(work,ignore_errors=True)
            raise

    @app.post('/api/restore/preview')
    async def preview(request:Request):
        folder=store.DATA/'restore';folder.mkdir(exist_ok=True)
        for old in folder.glob('*.sqlite3'):
            if time.time()-old.stat().st_mtime>86400:old.unlink(missing_ok=True)
        # Only one staged candidate; never change the live library during inspection.
        token=uuid.uuid4().hex;path=folder/(token+'.sqlite3')
        try:
            await receive(request,path,64*1024**2)
            rows=await asyncio.to_thread(inspect_backup,path)
            return {'token':token,'transcripts':len(rows),'message':'Restore adds missing finished transcripts. Existing lessons stay unchanged. Restored transcripts go to Unfiled. Audio, models, settings, folder/playlist organization and unfinished jobs are not restored.'}
        except Exception as e:
            path.unlink(missing_ok=True)
            raise HTTPException(400,str(e))

    @app.post('/api/restore/{token}')
    def restore(token:str):
        if len(token)!=32 or any(c not in '0123456789abcdef' for c in token):raise HTTPException(400,'Invalid restore token.')
        path=store.DATA/'restore'/(token+'.sqlite3')
        if not path.exists():raise HTTPException(404,'Select your backup again.')
        try:rows=inspect_backup(path)
        except Exception as e:raise HTTPException(400,str(e))
        count=0
        with store.db() as c:
            columns={r[1] for r in c.execute('PRAGMA table_info(jobs)')}
            for row in rows:
                row={k:v for k,v in row.items() if k in columns}
                row.update(audio_expires=0,job_kind='lesson',parent_job=None,section_spec=None,collection='My lessons')
                keys=list(row)
                count+=c.execute('INSERT OR IGNORE INTO jobs('+','.join(keys)+') VALUES('+','.join('?' for _ in keys)+')',[row[k] for k in keys]).rowcount
        path.unlink(missing_ok=True)
        return {'restored':count,'skipped':len(rows)-count}
