"""Collections, playlist membership, section review, activity and safe exports."""
import asyncio
import hashlib
import io
import json
import math
import re
import subprocess
import sys
import time
import uuid
import zipfile
import store

DEFAULT='My lessons'

def initialize(c):
    c.execute('CREATE TABLE IF NOT EXISTS annotations(id TEXT PRIMARY KEY,job TEXT NOT NULL,at REAL,label TEXT NOT NULL DEFAULT "",body TEXT NOT NULL DEFAULT "",snapshot TEXT NOT NULL DEFAULT "",revision INTEGER NOT NULL DEFAULT 0,updated REAL NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS collections(name TEXT PRIMARY KEY, glossary TEXT NOT NULL DEFAULT "")')
    c.execute('INSERT OR IGNORE INTO collections(name) VALUES(?)',(DEFAULT,))
    c.execute('INSERT OR IGNORE INTO collections(name) SELECT DISTINCT collection FROM jobs WHERE collection IS NOT NULL')
    c.execute('CREATE TABLE IF NOT EXISTS playlists(id TEXT PRIMARY KEY,title TEXT,url TEXT,skipped TEXT DEFAULT "[]")')
    c.execute('CREATE TABLE IF NOT EXISTS playlist_names(id TEXT PRIMARY KEY,display_name TEXT NOT NULL)')
    c.execute('CREATE TABLE IF NOT EXISTS playlist_items(playlist TEXT,job TEXT,position INTEGER,PRIMARY KEY(playlist,job))')
    c.execute('CREATE TABLE IF NOT EXISTS activity(id TEXT PRIMARY KEY,created REAL,kind TEXT,message TEXT,notify INTEGER,delivery TEXT DEFAULT "pending")')
    c.execute('CREATE TABLE IF NOT EXISTS observations(job TEXT PRIMARY KEY,state TEXT)')
    c.execute('CREATE TABLE IF NOT EXISTS section_history(id TEXT PRIMARY KEY,job TEXT,proposal TEXT,previous TEXT,applied_revision INTEGER,undone INTEGER DEFAULT 0)')
    # Do not announce an existing library on first installation.
    if not c.execute("SELECT 1 FROM settings WHERE key='activity_initialized'").fetchone():
        c.execute("INSERT OR IGNORE INTO observations SELECT id,status||':'||attempt FROM jobs")
        c.execute("INSERT INTO settings VALUES('activity_initialized','1')")

def collection_name(name):
    name=name.strip()
    if not name or len(name)>120 or any(ord(x)<32 for x in name) or name=='__new__':raise ValueError('Enter a folder name of 1–120 characters.')
    return name

def collections():
    with store.db() as c:
        return [dict(r) for r in c.execute("SELECT c.name,c.glossary,count(j.id) AS lessons FROM collections c LEFT JOIN jobs j ON j.collection=c.name AND j.job_kind='lesson' AND j.deleted_at IS NULL GROUP BY c.name ORDER BY c.name")]

def create_collection(name,glossary=''):
    name=collection_name(name)
    with store.db() as c:
        if any(r[0].casefold()==name.casefold() for r in c.execute('SELECT name FROM collections')):raise ValueError('A folder with that name already exists.')
        c.execute('INSERT INTO collections VALUES(?,?)',(name,glossary))
    return name

def change_collection(name,new_name,glossary):
    new_name=collection_name(new_name)
    if name==DEFAULT and new_name!=DEFAULT:raise ValueError('Unfiled cannot be renamed.')
    with store.db() as c:
        if not c.execute('SELECT 1 FROM collections WHERE name=?',(name,)).fetchone():raise ValueError('Folder not found.')
        if any(r[0]!=name and r[0].casefold()==new_name.casefold() for r in c.execute('SELECT name FROM collections')):raise ValueError('A folder with that name already exists.')
        c.execute('UPDATE collections SET name=?,glossary=? WHERE name=?',(new_name,glossary,name))
        c.execute('UPDATE jobs SET collection=? WHERE collection=?',(new_name,name))

def delete_collection(name):
    if name==DEFAULT:raise ValueError('Unfiled cannot be deleted.')
    with store.db() as c:
        c.execute('UPDATE jobs SET collection=? WHERE collection=?',(DEFAULT,name))
        c.execute('DELETE FROM collections WHERE name=?',(name,))

def move_jobs(ids,name):
    with store.db() as c:
        if not c.execute('SELECT 1 FROM collections WHERE name=?',(name,)).fetchone():raise ValueError('Folder not found.')
        if any(not c.execute("SELECT 1 FROM jobs WHERE id=? AND job_kind='lesson'",(jid,)).fetchone() for jid in ids):raise ValueError('A selected lesson no longer exists.')
        for jid in ids:
            c.execute('UPDATE jobs SET collection=? WHERE id=? OR parent_job=?',(name,jid,jid))

def glossary(name):
    with store.db() as c:
        row=c.execute('SELECT glossary FROM collections WHERE name=?',(name,)).fetchone()
        return row[0] if row else ''

def attach_imports(groups,videos,selection):
    selected={v['video'] for v in videos}
    terms=selection.glossary if selection.glossary is not None else glossary(selection.collection)
    with store.db() as c:
        for group in groups:
            matching=[(i,v) for i,v in enumerate(group['entries']) if v.get('video') in selected]
            if not matching:continue
            c.execute('INSERT INTO playlists VALUES(?,?,?,?) ON CONFLICT(id) DO UPDATE SET title=excluded.title,url=excluded.url,skipped=excluded.skipped',
                (group['id'],group['title'],group['url'],json.dumps([e for e in group['entries'] if not e.get('video')],ensure_ascii=False)))
            for position,v in matching:
                row=c.execute("SELECT id FROM jobs WHERE video=? AND collection=? AND model=? AND language=? AND speaker_mode=? AND glossary_snapshot=? AND job_kind='lesson' ORDER BY created DESC,rowid DESC LIMIT 1",
                    (v['video'],selection.collection,selection.model,selection.language,selection.speaker_mode,terms)).fetchone()
                if row:c.execute('INSERT OR REPLACE INTO playlist_items VALUES(?,?,?)',(group['id'],row[0],position))

def playlists():
    with store.db() as c:
        output=[]
        for p in c.execute('SELECT * FROM playlists ORDER BY rowid DESC').fetchall():
            rows=[dict(r) for r in c.execute('SELECT j.id,j.title,j.status,j.attempt,j.error FROM playlist_items i JOIN jobs j ON j.id=i.job WHERE i.playlist=? AND j.deleted_at IS NULL ORDER BY i.position,j.created',(p['id'],))]
            counts={k:sum(j['status']==k for j in rows) for k in {*store.ACTIVE,*store.FINAL,'queued','paused','failed','cancelled','interrupted'}}
            custom=c.execute('SELECT display_name FROM playlist_names WHERE id=?',(p['id'],)).fetchone()
            output.append({**dict(p),'source_title':p['title'],'title':custom[0] if custom else p['title'],'skipped':json.loads(p['skipped']),'lessons':rows,'total':len(rows),'finished':sum(j['status'] in store.FINAL for j in rows),'counts':counts})
        return output

def retry_playlist(pid):
    with store.db() as c:
        count=c.execute("UPDATE jobs SET status='queued',error='',detail='Retry queued.',attempt=attempt+1 WHERE deleted_at IS NULL AND status='failed' AND id IN (SELECT job FROM playlist_items WHERE playlist=?)",(pid,)).rowcount
    return count

def record_events():
    with store.db() as c:
        for j in c.execute('SELECT * FROM jobs WHERE deleted_at IS NULL').fetchall():
            key=j['status']+':'+str(j['attempt']);old=c.execute('SELECT state FROM observations WHERE job=?',(j['id'],)).fetchone()
            if old and old[0]==key:continue
            c.execute('INSERT OR REPLACE INTO observations VALUES(?,?)',(j['id'],key))
            if j['status'] not in (*store.FINAL,'failed'):continue
            member=c.execute('SELECT 1 FROM playlist_items WHERE job=?',(j['id'],)).fetchone()
            label='Section ready for review' if j['job_kind']=='section' and j['status'] in store.FINAL else 'Lesson ready' if j['status'] in store.FINAL else 'Processing needs attention'
            eid=f'job:{j["id"]}:{key}'
            c.execute('INSERT OR IGNORE INTO activity(id,created,kind,message,notify) VALUES(?,?,?,?,?)',(eid,time.time(),'job',label+': '+j['title'],int(not member)))
    for p in playlists():
        if not p['lessons'] or not all(j['status'] in (*store.FINAL,'failed','cancelled') for j in p['lessons']):continue
        signature=hashlib.sha256(json.dumps([(j['id'],j['attempt'],j['status']) for j in p['lessons']]).encode()).hexdigest()
        with store.db() as c:c.execute('INSERT OR IGNORE INTO activity(id,created,kind,message,notify) VALUES(?,?,?,?,1)',
            ('playlist:'+p['id']+':'+signature,time.time(),'playlist',f'{p["title"]}: {p["finished"]} of {p["total"]} ready; {p["counts"]["failed"]} failed.'))

def native_notification(message):
    if sys.platform!='darwin':return 'unavailable on this platform'
    # Literal strings, never shell interpolation or source supplied by transcript text.
    script='display notification '+json.dumps(message[:250],ensure_ascii=False)+' with title "Lesson Scribe"'
    try:
        p=subprocess.run(['osascript','-e',script],capture_output=True,timeout=5)
        return 'submitted to macOS' if p.returncode==0 else 'macOS notification failed; check System Settings'
    except (OSError,subprocess.TimeoutExpired):return 'macOS notification unavailable'

async def dispatch_events():
    record_events()
    with store.db() as c:rows=[dict(r) for r in c.execute("SELECT * FROM activity WHERE delivery='pending' ORDER BY created LIMIT 20")]
    for row in rows:
        enabled=store.setting('notifications_enabled','0')=='1' and row['notify']
        # Mark before dispatch: restart must not replay old notifications.
        with store.db() as c:c.execute('UPDATE activity SET delivery=? WHERE id=?',('dispatching' if enabled else 'in-app only',row['id']))
        if enabled:
            outcome=await asyncio.to_thread(native_notification,row['message'])
            with store.db() as c:c.execute('UPDATE activity SET delivery=? WHERE id=?',(outcome,row['id']))

def section_request(parent,first,last,model,language,terms,redownload):
    if parent.get("source_kind")=="local" and not store.audio_available(parent):raise ValueError("Upload the original file again; the retained local audio has expired.")
    if parent['job_kind']!='lesson' or parent['status'] not in store.FINAL or not parent['result']:raise ValueError('Choose a finished transcript.')
    data=store.result(parent);segments=data['segments']
    if not 0<=first<=last<len(segments):raise ValueError('Select a valid range of whole segments.')
    start=segments[first]['start'];end=segments[last].get('end')
    if end is None:end=segments[last+1]['start'] if last+1<len(segments) else parent['audio_duration'] or parent['expected_duration']
    if end is None or not math.isfinite(end) or end<=start:raise ValueError('This transcript has no usable ending time. Create a fresh transcript first.')
    duration=parent['audio_duration'] or parent['expected_duration']
    if not duration:raise ValueError('The source duration is unknown. Create a fresh transcript before section review.')
    if not store.audio_available(parent) and not redownload:raise ValueError('Audio has expired. Enable “Download the source again” to proceed.')
    spec={'first':first,'last':last,'start':start,'end':end,'revision':parent['revision'],'duration':duration,'redownload':redownload,'original':data['segments'][first:last+1]}
    jid=uuid.uuid4().hex
    with store.db() as c:
        c.execute('INSERT INTO jobs(id,video,title,model,status,created,collection,language,speaker_mode,expected_duration,job_kind,parent_job,section_spec,glossary_snapshot) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)',
            (jid,parent['video'],parent['title']+' · section','small' if model is None else model,'queued',time.time(),parent['collection'],language,'unspecified',duration,'section',parent['id'],json.dumps(spec),terms))
    return jid

def accept_section(parent_id,proposal_id,revision):
    with store.db() as c:
        c.execute('BEGIN IMMEDIATE')
        p=c.execute('SELECT * FROM jobs WHERE id=?',(parent_id,)).fetchone();q=c.execute('SELECT * FROM jobs WHERE id=? AND parent_job=?',(proposal_id,parent_id)).fetchone()
        if not p or not q or q['status'] not in store.FINAL:raise ValueError('Section proposal is not ready.')
        spec=json.loads(q['section_spec'])
        if p['revision']!=revision or revision!=spec['revision']:raise ValueError('Transcript changed. Generate a new section proposal before accepting.')
        if c.execute('SELECT 1 FROM section_history WHERE proposal=?',(proposal_id,)).fetchone():raise ValueError('This proposal was already accepted.')
        data=store.result(dict(p));proposed=store.result(dict(q))['segments']
        if not proposed:raise ValueError('No speech was recognized; the original text has been kept.')
        # Restore speaker labels by greatest overlap with original segments.
        for segment in proposed:
            original=max(spec['original'],key=lambda s:max(0,min(s.get('end') or spec['end'],segment['end'])-max(s['start'],segment['start'])))
            overlap=max(0,min(original.get('end') or spec['end'],segment['end'])-max(original['start'],segment['start']))
            segment['speaker']=original.get('speaker') if overlap else None;segment['edited']=True
        data['segments'][spec['first']:spec['last']+1]=proposed;data['text']=' '.join(s['text'] for s in data['segments'])
        hid=uuid.uuid4().hex
        c.execute('INSERT INTO section_history(id,job,proposal,previous,applied_revision) VALUES(?,?,?,?,?)',(hid,parent_id,proposal_id,p['result'],revision+1))
        c.execute('UPDATE jobs SET result=?,revision=revision+1 WHERE id=?',(json.dumps(data,ensure_ascii=False),parent_id))
        return {'revision':revision+1,'undo_id':hid}

def undo_section(parent_id,hid,revision):
    with store.db() as c:
        c.execute('BEGIN IMMEDIATE')
        p=c.execute('SELECT revision FROM jobs WHERE id=?',(parent_id,)).fetchone();h=c.execute('SELECT * FROM section_history WHERE id=? AND job=?',(hid,parent_id)).fetchone()
        if not p or not h or h['undone'] or p[0]!=revision or h['applied_revision']!=revision:raise ValueError('Cannot undo after another edit. Your current transcript is unchanged.')
        c.execute('UPDATE jobs SET result=?,revision=revision+1 WHERE id=?',(h['previous'],parent_id));c.execute('UPDATE section_history SET undone=1 WHERE id=?',(hid,))
        return {'revision':revision+1}

def notes_text(job,fmt,timestamps=True,speakers=True):
    data=store.result(job)
    lines=[('# ' if fmt=='md' else '')+job['title'].replace('\n',' '),('Source: uploaded file' if job.get('source_kind')=='local' else 'Source: https://www.youtube.com/watch?v='+job['video'])]
    for s in data['segments']:
        label=store.speaker_label(s,data) if speakers else ''
        lines.append((f'[{store.timestamp(s["start"])}] ' if timestamps else '')+(label+': ' if label else '')+s['text'])
    return '\n\n'.join(lines)+'\n'

def export_selection(ids,collection,playlist,fmt,timestamps,speakers,zipped):
    if playlist:
        with store.db() as c:jobs=[dict(r) for r in c.execute('SELECT j.* FROM playlist_items i JOIN jobs j ON j.id=i.job WHERE i.playlist=? AND j.deleted_at IS NULL ORDER BY i.position,j.created',(playlist,))]
    else:jobs=store.rows(collection)
    selected=set(ids) if ids else None
    jobs=[j for j in jobs if j['job_kind']=='lesson' and j['status'] in store.FINAL and j['result'] and (selected is None or j['id'] in selected)]
    if not jobs:raise ValueError('No finished lessons selected.')
    texts=[notes_text(j,fmt,timestamps,speakers) for j in jobs]
    if not zipped:return ('\n\n---\n\n'.join(texts)).encode()
    out=io.BytesIO()
    with zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED) as z:
        for i,(job,text) in enumerate(zip(jobs,texts),1):
            title=re.sub(r'[^\w .-]','_',job['title'])[:60].strip(' .') or 'lesson'
            z.writestr(f'{i:03}-{title}-{job["id"][:8]}.{fmt}',text)
    return out.getvalue()

def failure_help(job):
    text=(job.get('error') or '').lower()
    if 'locked' in text:return 'Another process owns this lesson. Wait for it to stop, then Retry. No files were overwritten.'
    if 'space' in text or 'disk' in text:return 'Free disk space, then Retry. Saved transcripts remain available.'
    if 'model' in text:return 'Check App & storage for the required speech or speaker model.'
    if 'no progress' in text or 'timed out' in text:return 'Processing stopped after a timeout or lack of progress. Resume retries from saved audio.'
    if 'youtube' in text or '403' in text or 'unavailable' in text:return 'The source may be unavailable or blocked. Check the original video, then Retry.'
    return 'Open technical details for the error. Retry resumes from saved checkpoints where available.'

def safe_diagnostics(health,update):
    # Allowlist only. No raw errors, titles, transcript text, paths, URLs, or headers.
    return {'version':health['version'],'dependencies':health['dependencies'],'models':health['models'],'free_gb':health['free_gb'],
      'maintenance':health['maintenance'],'update_phase':update.get('phase'),'queue_paused':health['queue_paused'],
      'jobs':[{'id':j['id'],'status':j['status'],'stage_started_at':j['stage_started_at'],'heartbeat_at':j['heartbeat_at'],'progress':j['progress'],'processed_seconds':j['processed_seconds'],'saved_parts':len(store.chunks(j['id'])),'resume_from_seconds':j['resume_from_seconds'],'reused_parts':j['reused_parts'],'audio_reuse':j['audio_reuse'],'recovery_count':j['recovery_count'],'last_progress_at':j['last_progress_at'],'preparation_seconds':j['preparation_seconds'],'eta_updated_at':j['eta_updated_at'],'help':failure_help(j) if j['error'] else None} for j in store.rows()]}

SIGNALS={'hls_aes128_encryption','hls_sample_encryption','hls_nonidentity_key_format','dash_content_protection','dash_encryption_metadata'}
def compatibility(raw):
    if raw.get('format_version')!=1 or raw.get('tool')!='Lesson Scribe compatibility check':raise ValueError('Select a report from the Lesson Scribe compatibility checker.')
    def host(value):
        if not isinstance(value,str) or not re.fullmatch(r'[A-Za-z0-9.-]{1,253}',value):raise ValueError('Report contains an invalid hostname.')
        return value
    requests=raw.get('media_requests');checks=raw.get('manifest_checks');elements=raw.get('media_elements')
    if not isinstance(requests,list) or not isinstance(checks,list) or not isinstance(elements,list) or len(requests)>100 or len(checks)>40 or len(elements)>50:raise ValueError('Invalid or oversized report.')
    signals=set();media=False;hosts=set()
    if raw.get('page_host'):hosts.add(host(raw['page_host']))
    for r in requests:
        if not isinstance(r,dict) or r.get('kind') not in {'audio_file','video_file','media_segment','hls_manifest','dash_manifest','unknown'}:raise ValueError('Invalid media request.')
        hosts.add(host(r.get('host')))
        code=r.get('status');count=r.get('count')
        if type(code)!=int or not 0<=code<=599 or type(count)!=int or not 0<=count<=100000:raise ValueError('Invalid request count/status.')
        media|=200<=code<300 and count>0
    for check in checks:
        if not isinstance(check,dict) or not isinstance(check.get('signals'),list):raise ValueError('Invalid manifest observations.')
        if any(not isinstance(signal,str) or signal not in SIGNALS for signal in check['signals']):raise ValueError('Unrecognized protection signal.')
        signals.update(check['signals'])
    for element in elements:
        if not isinstance(element,dict) or type(element.get('media_keys_attached'))!=bool:raise ValueError('Invalid media observations.')
        if element['media_keys_attached']:signals.add('media_keys_attached')
    status='protection_observed' if signals else 'media_observed' if media else 'inconclusive'
    explanation={'protection_observed':'Encryption or protection was observed. Use provider-supported access; extraction is not validated.',
      'media_observed':'Media delivery was observed. Full audio retrieval still requires a separate authorized test.',
      'inconclusive':'Open the checker, reload the lesson and play 15–30 seconds, then save another report.'}[status]
    return {'status':status,'hosts':sorted(hosts),'signals':sorted(signals),'explanation':explanation,'extraction_supported':False}


def rename_playlist(pid,name):
    name=collection_name(name)
    with store.db() as c:
        if not c.execute('SELECT 1 FROM playlists WHERE id=?',(pid,)).fetchone():raise ValueError('Playlist not found.')
        c.execute('INSERT INTO playlist_names VALUES(?,?) ON CONFLICT(id) DO UPDATE SET display_name=excluded.display_name',(pid,name))
