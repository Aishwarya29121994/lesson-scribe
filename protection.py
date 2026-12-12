"""Versioned text-library backups and conservative storage maintenance."""
import hashlib,json,math,re,shutil,sqlite3,time,uuid,threading,functools
from pathlib import Path
from fastapi import HTTPException,Request
from fastapi.responses import Response
import store,library
from transfer_api import receive
LIMIT=64*1024**2
JOB_FIELDS=('id','video','title','model','status','result','created','collection','language','speaker_mode','source_kind','expected_duration','audio_duration','report','revision','quality_notice','glossary_snapshot','deleted_at')

LIBRARY_LOCK=threading.RLock()
def serialized(fn):
    @functools.wraps(fn)
    def call(*args,**kwargs):
        with LIBRARY_LOCK:return fn(*args,**kwargs)
    return call

def valid_id(value):
    if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9_-]{1,128}',value):raise ValueError('Invalid backup identifier.')
    return value

def backup_payload():
    with store.db() as c:
        c.execute('BEGIN')
        jobs=[dict(r) for r in c.execute("SELECT * FROM jobs WHERE job_kind='lesson' AND result IS NOT NULL AND status IN ('completed','needs_review')")]
        ids={j['id'] for j in jobs}
        tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        return {'app':'lesson-scribe-library','version':1,'created':time.time(),
            'lessons':[{k:j.get(k) for k in JOB_FIELDS if k in j} for j in jobs],
            'folders':[dict(r) for r in c.execute('SELECT * FROM collections')],
            'playlists':[dict(r) for r in c.execute('SELECT * FROM playlists')],
            'playlist_names':[dict(r) for r in c.execute('SELECT * FROM playlist_names')],
            'memberships':[dict(r) for r in c.execute('SELECT * FROM playlist_items') if r['job'] in ids],
            'annotations':[dict(r) for r in c.execute('SELECT * FROM annotations') if r['job'] in ids] if 'annotations' in tables else []}

def inspect_payload(raw):
    if len(raw)>LIMIT:raise ValueError('Backup exceeds 64 MB.')
    d=json.loads(raw)
    if not isinstance(d,dict) or d.get('app')!='lesson-scribe-library' or d.get('version')!=1:raise ValueError('Unsupported library backup version.')
    for key in ('lessons','folders','playlists','playlist_names','memberships','annotations'):
        if not isinstance(d.get(key),list) or len(d[key])>100000 or any(not isinstance(item,dict) for item in d[key]):raise ValueError('Invalid backup contents.')
    if len(d['lessons'])>10000:raise ValueError('Backup exceeds 10,000 lessons.')
    ids=set()
    for j in d['lessons']:
        valid_id(j['id'])
        if j['id'] in ids:raise ValueError('Duplicate lesson identifier.')
        ids.add(j['id'])
        if j.get('deleted_at')==0:j['deleted_at']=None
        if j.get('status') not in store.FINAL:raise ValueError('Only finished transcripts can be restored.')
        for field in ('title','video','model','collection','language','speaker_mode'):
            if not isinstance(j.get(field),str):raise ValueError('Invalid lesson metadata.')
        library.collection_name(j['collection'])
        transcript=json.loads(j['result'])
        if not isinstance(transcript.get('text'),str) or not isinstance(transcript.get('segments'),list):raise ValueError('Invalid transcript.')
        names=transcript.get('speaker_names',{})
        if not isinstance(names,dict) or any(not isinstance(k,str) or not isinstance(v,str) for k,v in names.items()):raise ValueError('Invalid speaker names.')
        for s in transcript['segments']:
            if not isinstance(s,dict):raise ValueError('Invalid transcript passage.')
            if s.get('speaker') is not None and not isinstance(s['speaker'],str):raise ValueError('Invalid speaker label.')
            if s.get('end') is not None and (not isinstance(s['end'],(float,int)) or not math.isfinite(s['end']) or s['end']<s.get('start',0)):raise ValueError('Invalid passage end.')
            if not isinstance(s.get('text'),str) or not isinstance(s.get('start'),(int,float)) or not math.isfinite(s['start']) or s['start']<0:raise ValueError('Invalid transcript passage.')
        for field in ('source_kind','quality_notice','glossary_snapshot'):
            if j.get(field) is not None and not isinstance(j[field],str):raise ValueError('Invalid lesson metadata.')
        if not isinstance(j.get('revision',0),int) or j.get('revision',0)<0:raise ValueError('Invalid transcript revision.')
        if j.get('report') is not None and not isinstance(json.loads(j['report']),dict):raise ValueError('Invalid completion report.')
        for field in ('created','expected_duration','audio_duration','deleted_at'):
            if j.get(field) is not None and (not isinstance(j[field],(float,int)) or not math.isfinite(j[field]) or j[field]<0):raise ValueError('Invalid lesson time.')
    for f in d['folders']:
        library.collection_name(f['name'])
        if not isinstance(f.get('glossary',''),str):raise ValueError('Invalid folder metadata.')
    pids=set()
    for p in d['playlists']:
        valid_id(p['id']);pids.add(p['id'])
        if not isinstance(p.get('title'),str) or not isinstance(p.get('url'),str) or not p['url'].startswith('https://www.youtube.com/playlist?list='):raise ValueError('Invalid playlist source.')
        if not isinstance(json.loads(p.get('skipped','[]')),list):raise ValueError('Invalid skipped entries.')
    for p in d['playlist_names']:
        if p['id'] not in pids:raise ValueError('Unknown playlist alias.')
        library.collection_name(p['display_name'])
    for m in d['memberships']:
        if m.get('job') not in ids or m.get('playlist') not in pids or not isinstance(m.get('position'),int) or m['position']<0:raise ValueError('Invalid playlist membership.')
    note_ids=set()
    for n in d['annotations']:
        if n.get('id') in note_ids:raise ValueError('Duplicate annotation identifier.')
        note_ids.add(n.get('id'))
        valid_id(n['id'])
        if n.get('job') not in ids:raise ValueError('Unknown annotated lesson.')
        validate_annotation(n)
    return d

def validate_annotation(n):
    for k,limit in [('label',200),('body',20000),('snapshot',20000)]:
        if not isinstance(n.get(k,''),str) or len(n.get(k,''))>limit:raise ValueError('Invalid note text.')
    if n.get('at') is not None and (not isinstance(n['at'],(int,float)) or not math.isfinite(n['at']) or n['at']<0):raise ValueError('Invalid bookmark timestamp.')

def snapshot():
    folder=store.DATA/'backups';folder.mkdir(exist_ok=True)
    path=folder/('before-restore-'+uuid.uuid4().hex+'.sqlite3')
    with store.db() as source:
        target=sqlite3.connect(path);source.backup(target);target.close()
    return path

@serialized
def restore_payload(d):
    snapshot() # Separate committed SQLite snapshot, including WAL, before mutation.
    added=set()
    with store.db() as c:
        c.execute('BEGIN IMMEDIATE')
        known={r[0] for r in c.execute('SELECT id FROM jobs')}
        names={r[0].strip().casefold():r[0] for r in c.execute('SELECT name FROM collections')}
        mapping={}
        for f in d['folders']:
            name=library.collection_name(f['name']);key=name.casefold()
            if key not in names:c.execute('INSERT INTO collections VALUES(?,?)',(name,f.get('glossary','')));names[key]=name
            mapping[f['name']]=names[key]
        for j in d['lessons']:
            if j['id'] in known:continue
            row={k:v for k,v in j.items() if k in JOB_FIELDS and k in {'id','video','title','model','status','result','created',*store.SCHEMA}}
            row['collection']=mapping.get(j['collection'],names.get(j['collection'].strip().casefold(),'My lessons'))
            row.update(job_kind='lesson',audio_expires=0)
            keys=list(row);c.execute('INSERT INTO jobs('+','.join(keys)+') VALUES('+','.join('?' for _ in keys)+')',[row[k] for k in keys]);added.add(j['id'])
        existing_playlists={r[0] for r in c.execute('SELECT id FROM playlists')}
        for p in d['playlists']:c.execute('INSERT OR IGNORE INTO playlists(id,title,url,skipped) VALUES(?,?,?,?)',(p['id'],p['title'],p['url'],p.get('skipped','[]')))
        for p in d['playlist_names']:
            if p['id'] not in existing_playlists:c.execute('INSERT OR IGNORE INTO playlist_names VALUES(?,?)',(p['id'],p['display_name']))
        for m in d['memberships']:
            if m['job'] in added:c.execute('INSERT OR IGNORE INTO playlist_items VALUES(?,?,?)',(m['playlist'],m['job'],m['position']))
        tables={r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        if 'annotations' in tables:
            for n in d['annotations']:
                if n['job'] in added:
                    aid=n['id'] if not c.execute('SELECT 1 FROM annotations WHERE id=?',(n['id'],)).fetchone() else uuid.uuid4().hex
                    c.execute('INSERT INTO annotations(id,job,at,label,body,snapshot,revision,updated) VALUES(?,?,?,?,?,?,0,?)',(aid,n['job'],n.get('at'),n.get('label',''),n.get('body',''),n.get('snapshot',''),time.time()))
    return {'restored':len(added),'skipped':len(d['lessons'])-len(added)}

def size(path):
    if path.is_symlink():return 0
    if path.is_file():return path.stat().st_size
    return sum(p.stat().st_size for p in path.rglob('*') if p.is_file() and not p.is_symlink()) if path.exists() else 0

def cleanup_candidates():
    with store.db() as c:
        blocked={r[0] for r in c.execute("SELECT DISTINCT parent_job FROM jobs WHERE parent_job IS NOT NULL AND status IN ('queued','downloading','normalizing','transcribing','speakers','verifying','paused','interrupted')")}
        return [dict(j) for j in c.execute("SELECT * FROM jobs WHERE job_kind='lesson' AND status IN ('completed','needs_review','cancelled','failed')") if j['id'] not in blocked]

def retained_size(jid):return size(store.DATA/'work'/jid)+sum(size(store.DATA/'audio'/f'{jid}.{suffix}') for suffix in ('wav','m4a','partial'))

def register(app):
    @app.get('/api/library-backup')
    def download():
        raw=json.dumps(backup_payload(),ensure_ascii=False,allow_nan=False).encode()
        if len(raw)>LIMIT:raise HTTPException(413,'Library exceeds the current 64 MB backup limit.')
        return Response(raw,media_type='application/json',headers={'Content-Disposition':'attachment; filename="lesson-library-'+time.strftime('%Y-%m-%d')+'.json"'})
    @app.post('/api/library-restore/inspect')
    async def inspect(request:Request):
        folder=store.DATA/'restore';folder.mkdir(exist_ok=True);token=uuid.uuid4().hex;path=folder/(token+'.json')
        try:
            await receive(request,path,LIMIT);d=inspect_payload(path.read_bytes())
            with store.db() as c:known={r[0] for r in c.execute('SELECT id FROM jobs')}
            return {'token':token,'lessons':len(d['lessons']),'additions':sum(j['id'] not in known for j in d['lessons']),'skipped':sum(j['id'] in known for j in d['lessons']),'folders':len(d['folders']),'playlists':len(d['playlists']),'notes':len(d['annotations']),'message':'Adds missing finished lessons and their organization. Existing lessons and edits stay unchanged. Audio, models, settings and unfinished jobs are excluded.'}
        except (ValueError,KeyError,TypeError) as e:path.unlink(missing_ok=True);raise HTTPException(400,str(e))
    @app.post('/api/library-restore/{token}')
    def restore(token:str):
        if not re.fullmatch('[a-f0-9]{32}',token):raise HTTPException(400,'Invalid restore token.')
        path=store.DATA/'restore'/(token+'.json')
        if not path.exists():raise HTTPException(404,'Inspect the backup again.')
        try:d=inspect_payload(path.read_bytes());result=restore_payload(d)
        except (ValueError,KeyError,TypeError) as e:raise HTTPException(400,str(e))
        path.unlink(missing_ok=True);return result
    @app.get('/api/storage')
    def usage():return {'bytes':{'library':sum(size(store.DATA/n) for n in ('jobs.sqlite3','jobs.sqlite3-wal','jobs.sqlite3-shm')),'audio':size(store.DATA/'audio'),'working':size(store.DATA/'work'),'models':size(store.DATA/'models'),'backups':size(store.DATA/'backups')+sum(size(p) for p in store.DATA.glob('before-*.sqlite3'))},'reclaimable_audio_bytes':sum(retained_size(j['id']) for j in cleanup_candidates()),'free_bytes':shutil.disk_usage(store.DATA).free}
    @app.post('/api/storage/cleanup-audio')
    def cleanup():
        removed=0
        for j in cleanup_candidates():
            with store.db() as c:
                c.execute('BEGIN IMMEDIATE')
                row=c.execute('SELECT status FROM jobs WHERE id=?',(j['id'],)).fetchone()
                if not row or row['status'] not in (*store.FINAL,'cancelled','failed'):continue
                if c.execute("SELECT 1 FROM jobs WHERE parent_job=? AND status IN ('queued','downloading','normalizing','transcribing','speakers','verifying','paused','interrupted')",(j['id'],)).fetchone():continue
                removed+=retained_size(j['id'])
                for suffix in ('wav','m4a','partial'):(store.DATA/'audio'/f'{j["id"]}.{suffix}').unlink(missing_ok=True)
                shutil.rmtree(store.DATA/'work'/j['id'],ignore_errors=True)
                c.execute('UPDATE jobs SET audio_expires=NULL WHERE id=?',(j['id'],))
        return {'removed_bytes':removed}
