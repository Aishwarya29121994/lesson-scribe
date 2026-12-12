"""Local storage, additive v1 migration, and transcript exports."""
import contextlib
import io
import json
import os
from pathlib import Path
import re
import shutil
import sqlite3
import time
import uuid
import zipfile

DATA = Path(os.environ.get('TRANSCRIBER_DATA', Path.home() / 'Library/Application Support/Playlist Transcriber'))
ACTIVE = ('downloading', 'normalizing', 'transcribing', 'speakers', 'verifying')
FINAL = ('completed', 'needs_review')
SCHEMA = {
    'deleted_at': 'REAL',
    'resume_from_seconds': 'REAL DEFAULT 0', 'reused_parts': 'INTEGER DEFAULT 0',
    'resume_note': "TEXT DEFAULT ''", 'audio_reuse': "TEXT DEFAULT 'unknown'",
    'source_kind': "TEXT DEFAULT 'youtube'", 'recovery_count': 'INTEGER DEFAULT 0', 'last_progress_at': 'REAL',
    'job_kind': "TEXT DEFAULT 'lesson'", 'parent_job': 'TEXT', 'section_spec': 'TEXT',
    'glossary_snapshot': "TEXT DEFAULT ''", 'quality_notice': "TEXT DEFAULT ''", 'attempt': 'INTEGER DEFAULT 0',
    'collection': "TEXT DEFAULT 'My lessons'", 'language': "TEXT DEFAULT 'auto'",
    'speaker_mode': "TEXT DEFAULT 'unspecified'", 'expected_duration': 'REAL',
    'audio_duration': 'REAL', 'processed_seconds': 'REAL DEFAULT 0',
    'progress': 'REAL DEFAULT 0', 'detail': "TEXT DEFAULT ''", 'report': 'TEXT',
    'stage_started_at': 'REAL', 'preparation_seconds': 'REAL DEFAULT 0', 'preparation_total': 'REAL',
    'elapsed_seconds': 'REAL DEFAULT 0', 'live_processed_seconds': 'REAL DEFAULT 0',
    'eta_seconds': 'REAL', 'eta_updated_at': 'REAL', 'heartbeat_at': 'REAL',
    'audio_expires': 'REAL', 'revision': 'INTEGER DEFAULT 0',
}

MAX_AUTO_RESUMES = 3

@contextlib.contextmanager
def db():
    DATA.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(DATA / 'jobs.sqlite3', timeout=30)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA busy_timeout=30000')
    c.execute('PRAGMA synchronous=NORMAL')
    try:
        with c: yield c
    finally: c.close()

def _load_counts(c):
    row = c.execute("SELECT value FROM settings WHERE key='interrupted_counts'").fetchone()
    if not row: return {}
    try:
        data = json.loads(row['value'])
        return data if isinstance(data, dict) else {}
    except (ValueError, TypeError):
        return {}

def _save_counts(c, counts):
    if counts:
        c.execute("INSERT OR REPLACE INTO settings VALUES('interrupted_counts', ?)", (json.dumps(counts),))
    else:
        c.execute("DELETE FROM settings WHERE key='interrupted_counts'")

def clear_interruption(jid):
    with db() as c:
        counts = _load_counts(c)
        if jid in counts:
            counts.pop(jid, None)
            _save_counts(c, counts)

def initialize(cleanup_audio=True, resume_active=False):
    DATA.mkdir(parents=True, exist_ok=True)
    for name in ('models', 'audio', 'work'): (DATA / name).mkdir(exist_ok=True)
    with db() as c:
        c.execute('PRAGMA journal_mode=WAL')
        c.execute('CREATE TABLE IF NOT EXISTS jobs (id TEXT PRIMARY KEY, video TEXT, title TEXT, model TEXT, status TEXT, error TEXT DEFAULT "", result TEXT, created REAL)')
        columns = {r['name'] for r in c.execute('PRAGMA table_info(jobs)')}
        if not set(SCHEMA).issubset(columns):
            # SQLite backup includes WAL contents and precedes schema changes.
            backup = sqlite3.connect(DATA / f'before-v2-{int(time.time())}.sqlite3')
            c.backup(backup); backup.close()
            for column, declaration in SCHEMA.items():
                if column not in columns: c.execute(f'ALTER TABLE jobs ADD COLUMN {column} {declaration}')
        c.execute('CREATE TABLE IF NOT EXISTS chunks (job TEXT, number INTEGER, start REAL, end REAL, result TEXT, PRIMARY KEY(job, number))')
        c.execute('CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT)')
        c.execute('CREATE INDEX IF NOT EXISTS jobs_status ON jobs(status)')
        import library
        library.initialize(c)
        c.execute('PRAGMA user_version=2')
        active_rows = c.execute('SELECT id FROM jobs WHERE status IN (' + ','.join('?' for _ in ACTIVE) + ')', ACTIVE).fetchall()
        if resume_active:
            for r in active_rows:
                c.execute("UPDATE jobs SET status='queued', detail='Update recovery: resuming from saved chunks.' WHERE id=?", (r['id'],))
        elif active_rows:
            counts = _load_counts(c)
            for r in active_rows:
                jid = r['id']
                count = int(counts.get(jid, 0)) + 1
                counts[jid] = count
                if count <= MAX_AUTO_RESUMES:
                    c.execute("UPDATE jobs SET status='queued', detail='App restarted; resuming automatically from saved parts.' WHERE id=?", (jid,))
                else:
                    c.execute("UPDATE jobs SET status='interrupted', detail='Stopped repeatedly. Use Resume to retry from saved chunks.' WHERE id=?", (jid,))
            _save_counts(c, counts)
    shutil.rmtree(DATA / 'temporary', ignore_errors=True)  # v1 scratch only
    if cleanup_audio: cleanup()

def rows(collection=None,include_trash=False):
    with db() as c:
        if collection is None: return [dict(r) for r in c.execute('SELECT * FROM jobs'+('' if include_trash else ' WHERE deleted_at IS NULL')+' ORDER BY created, rowid')]
        return [dict(r) for r in c.execute('SELECT * FROM jobs WHERE collection=?'+('' if include_trash else ' AND deleted_at IS NULL')+' ORDER BY created, rowid', (collection,))]

def get(jid,include_trash=False):
    with db() as c:
        r = c.execute('SELECT * FROM jobs WHERE id=?', (jid,)).fetchone()
        return dict(r) if r and (include_trash or not r['deleted_at']) else None

def update(jid, **values):
    allowed = set(SCHEMA) | {'status', 'error', 'result', 'title'}
    if not values or not set(values).issubset(allowed): raise ValueError('Invalid update')
    with db() as c:
        c.execute('UPDATE jobs SET '+', '.join(k+'=?' for k in values)+' WHERE id=?', [*values.values(), jid])

def enqueue(videos, model, language, speaker_mode, collection, terms=None):
    import library
    collection=library.collection_name(collection)
    if terms is None:terms=library.glossary(collection)
    added=0
    with db() as c:
        c.execute('INSERT OR IGNORE INTO collections(name) VALUES(?)',(collection,))
        for v in videos:
            if c.execute("SELECT 1 FROM jobs WHERE video=? AND deleted_at IS NOT NULL AND job_kind='lesson'",(v['video'],)).fetchone():raise ValueError('This source is in Trash. Restore it before importing again.')
            old=c.execute("SELECT * FROM jobs WHERE video=? AND model=? AND language=? AND speaker_mode=? AND collection=? AND glossary_snapshot=? AND job_kind='lesson' ORDER BY created DESC LIMIT 1",(v['video'],model,language,speaker_mode,collection,terms)).fetchone()
            if old:
                if old['status'] in ('failed','cancelled'):
                    c.execute("UPDATE jobs SET status='queued',attempt=attempt+1,error='' WHERE id=?",(old['id'],));added+=1
                continue
            c.execute('INSERT INTO jobs(id,video,title,model,status,created,collection,language,speaker_mode,expected_duration,glossary_snapshot) VALUES(?,?,?,?,?,?,?,?,?,?,?)',
                (uuid.uuid4().hex,v['video'],v['title'],model,'queued',time.time(),collection,language,speaker_mode,v.get('duration'),terms))
            added+=1
    return added

def chunks(jid):
    with db() as c: return [dict(r) for r in c.execute('SELECT * FROM chunks WHERE job=? ORDER BY number', (jid,))]

def save_chunk(jid, number, start, end, segments):
    with db() as c:
        c.execute('INSERT OR REPLACE INTO chunks VALUES(?,?,?,?,?)', (jid, number, start, end, json.dumps(segments, ensure_ascii=False)))
        c.execute('UPDATE jobs SET processed_seconds=? WHERE id=?', (end, jid))
        counts=_load_counts(c)
        if jid in counts:counts.pop(jid,None);_save_counts(c,counts)

def resume_all():
    with db() as c:
        changed = c.execute("UPDATE jobs SET status='queued', error='', attempt=attempt+1, detail='Queued to resume from saved parts.' WHERE deleted_at IS NULL AND status IN ('paused','interrupted','failed') AND job_kind='lesson'").rowcount
        counts = _load_counts(c)
        if counts: _save_counts(c, {})
        return changed

def setting(key, default=''):
    with db() as c:
        r=c.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone()
        return r['value'] if r else default

def set_setting(key, value):
    with db() as c: c.execute('INSERT OR REPLACE INTO settings VALUES(?,?)', (key, str(value)))

def cleanup(now=None):
    now = time.time() if now is None else now
    for j in rows(include_trash=True):
        if j['status'] in ACTIVE: continue
        with db() as c:
            if c.execute("SELECT 1 FROM jobs WHERE parent_job=? AND status IN ('queued','downloading','normalizing','transcribing','speakers','verifying','paused','interrupted')",(j['id'],)).fetchone():continue
        if j['audio_expires'] and j['audio_expires'] <= now:
            remove_audio(j['id'])
            shutil.rmtree(DATA / 'work' / j['id'], ignore_errors=True)
            update(j['id'], audio_expires=None)
            if j['status'] not in FINAL:
                with db() as c: c.execute('DELETE FROM chunks WHERE job=?', (j['id'],))
                update(j['id'], processed_seconds=0, progress=0,
                       detail='Temporary audio expired after seven days. Resume will download it again.')

def audio_path(jid):
    wav=DATA/'audio'/f'{jid}.wav'
    legacy=DATA/'audio'/f'{jid}.m4a'
    return legacy if legacy.exists() and not wav.exists() else wav

def audio_available(job):
    return bool(job['audio_expires'] and job['audio_expires'] > time.time() and audio_path(job['id']).exists())

def remove_audio(jid):
    for suffix in ('wav','m4a','partial'):
        (DATA/'audio'/f'{jid}.{suffix}').unlink(missing_ok=True)
    shutil.rmtree(DATA / 'work' / jid, ignore_errors=True)
    update(jid, audio_expires=None)

def delete(jid):
    with db() as c:children=[r[0] for r in c.execute('SELECT id FROM jobs WHERE parent_job=?',(jid,))]
    for child in children:delete(child)
    remove_audio(jid)
    with db() as c:
        c.execute('DELETE FROM chunks WHERE job=?', (jid,))
        c.execute('DELETE FROM playlist_items WHERE job=?',(jid,))
        c.execute('DELETE FROM section_history WHERE job=? OR proposal=?',(jid,jid))
        c.execute('DELETE FROM annotations WHERE job=?',(jid,))
        c.execute('DELETE FROM jobs WHERE id=?', (jid,))

def result(job):
    data=json.loads(job['result'])
    # Never invent end timestamps or speaker identities for old transcripts.
    for s in data['segments']:
        s.setdefault('end', None); s.setdefault('speaker', None)
    data.setdefault('speaker_names', {})
    return data

def timestamp(seconds, milliseconds=False, srt=False):
    n = int(round(max(0, seconds) * 1000))
    h, rem = divmod(n, 3600000); m, rem = divmod(rem, 60000); s, ms = divmod(rem, 1000)
    out=f'{h:02}:{m:02}:{s:02}'
    return out + ((',' if srt else '.')+f'{ms:03}' if milliseconds else '')

def speaker_label(segment, data):
    speaker=segment.get('speaker')
    return data.get('speaker_names', {}).get(speaker, speaker) if speaker else ''

def export(job, fmt='md'):
    data=result(job)
    if fmt=='json': return json.dumps({'title':job['title'], 'source':f'https://www.youtube.com/watch?v={job["video"]}', 'report':json.loads(job['report']) if job['report'] else None, **data}, ensure_ascii=False, indent=2)
    if fmt=='txt': return '\n'.join(s['text'] for s in data['segments'])+'\n'
    if fmt in ('srt','vtt'):
        if any(s['end'] is None for s in data['segments']): raise ValueError('This older transcript has no end timestamps. Reprocess it to create subtitles.')
        blocks=[]
        for i,s in enumerate(data['segments'], 1):
            label=speaker_label(s,data)
            # Prevent transcript text from introducing new subtitle cues/markup.
            text=re.sub(r'[\r\n]+',' ',s['text']).replace('-->', '→')
            if fmt=='vtt':
                import html
                text=html.escape((label+': ' if label else '')+text)
            else: text=(label+': ' if label else '')+text
            blocks.append((f'{i}\n' if fmt=='srt' else '')+f'{timestamp(s["start"],True,fmt=="srt")} --> {timestamp(s["end"],True,fmt=="srt")}\n{text}')
        return ('WEBVTT\n\n' if fmt=='vtt' else '')+'\n\n'.join(blocks)+'\n'
    if fmt!='md': raise ValueError('Unsupported export format')
    lines=[f'# {job["title"].replace(chr(10), " ")}', f'Source: https://www.youtube.com/watch?v={job["video"]}']
    for s in data['segments']:
        label=speaker_label(s,data)
        lines.append(f'[{timestamp(s["start"])}] '+(f'{label}: ' if label else '')+s['text'])
    return '\n\n'.join(lines)+'\n'

def archive(collection=None):
    stream=io.BytesIO()
    with zipfile.ZipFile(stream,'w',zipfile.ZIP_DEFLATED) as z:
        for i,j in enumerate((j for j in rows(collection) if j['status'] in FINAL and j['result'] and j['job_kind']=='lesson'), 1):
            name=re.sub(r'[^\w .-]','_',j['title'])[:70]
            for fmt in ('txt','md'):
                import library
                try: content=library.notes_text(j,fmt)
                except ValueError: continue
                z.writestr(f'{i:03}-{name}-{j["video"]}.{fmt}',content)
    return stream.getvalue()
