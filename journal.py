"""Recoverable lesson deletion and independent timestamped annotations."""
import json,time,uuid
from fastapi import HTTPException
from fastapi.responses import Response
from pydantic import BaseModel,Field
import store,protection

class IDs(BaseModel):ids:list[str]=Field(min_length=1,max_length=1000)
class Annotation(BaseModel):
    at:float|None=Field(default=None,ge=0)
    label:str=Field(default='',max_length=200)
    body:str=Field(default='',max_length=20000)
    snapshot:str=Field(default='',max_length=20000)
    revision:int=Field(default=0,ge=0)

@protection.serialized
def trash(ids):
    ids=list(dict.fromkeys(ids))
    with store.db() as c:
        c.execute('BEGIN IMMEDIATE')
        for jid in ids:
            j=c.execute("SELECT * FROM jobs WHERE id=? AND job_kind='lesson'",(jid,)).fetchone()
            if not j:raise HTTPException(404,'Lesson not found.')
            if j['status'] in (*store.ACTIVE,'queued'):raise HTTPException(409,'Pause or cancel processing before moving to Trash.')
            if c.execute("SELECT 1 FROM jobs WHERE parent_job=? AND status IN ('queued','downloading','normalizing','transcribing','speakers','verifying','paused','interrupted')",(jid,)).fetchone():raise HTTPException(409,'Cancel section processing before moving its lesson to Trash.')
        now=time.time()
        for jid in ids:c.execute('UPDATE jobs SET deleted_at=COALESCE(deleted_at,?) WHERE id=? OR parent_job=?',(now,jid,jid))
    return {'trashed':ids}

@protection.serialized
def restore(ids):
    ids=list(dict.fromkeys(ids))
    with store.db() as c:
        c.execute('BEGIN IMMEDIATE')
        for jid in ids:
            j=c.execute("SELECT * FROM jobs WHERE id=? AND deleted_at IS NOT NULL AND job_kind='lesson'",(jid,)).fetchone()
            if not j:raise HTTPException(404,'Trashed lesson no longer exists.')
            folder=j['collection'] if c.execute('SELECT 1 FROM collections WHERE name=?',(j['collection'],)).fetchone() else 'My lessons'
            c.execute("UPDATE jobs SET deleted_at=NULL,collection=?,status=CASE WHEN status IN ('completed','needs_review') THEN status ELSE 'paused' END WHERE id=? OR parent_job=?",(folder,jid,jid))
    return {'restored':ids}

def annotations(jid):
    j=store.get(jid)
    if not j or not j['result']:raise HTTPException(404,'Readable lesson not found.')
    with store.db() as c:return [dict(r) for r in c.execute('SELECT * FROM annotations WHERE job=? ORDER BY at IS NULL,at,updated,id',(jid,))]

def register(app):
    @app.get('/api/trash')
    def listing():
        return [{'id':j['id'],'title':j['title'],'deleted_at':j['deleted_at'],'collection':j['collection'],'audio_available':store.audio_available(j)} for j in store.rows(include_trash=True) if j['deleted_at'] and j['job_kind']=='lesson']
    @app.post('/api/trash')
    def move(body:IDs):return trash(body.ids)
    @app.post('/api/trash/restore')
    def recover(body:IDs):return restore(body.ids)
    @app.post('/api/trash/purge')
    @protection.serialized
    def purge(body:IDs):
        for jid in body.ids:
            j=store.get(jid,include_trash=True)
            if not j or not j['deleted_at']:raise HTTPException(409,'Only lessons in Trash can be permanently deleted.')
        for jid in body.ids:store.delete(jid)
        return {'deleted':body.ids}
    @app.get('/api/jobs/{jid}/annotations')
    def read(jid:str):return annotations(jid)
    @app.post('/api/jobs/{jid}/annotations')
    @protection.serialized
    def create(jid:str,body:Annotation):
        annotations(jid);protection.validate_annotation(body.model_dump());aid=uuid.uuid4().hex
        with store.db() as c:c.execute('INSERT INTO annotations VALUES(?,?,?,?,?,?,0,?)',(aid,jid,body.at,body.label,body.body,body.snapshot,time.time()))
        return {'id':aid,'revision':0}
    @app.patch('/api/jobs/{jid}/annotations/{aid}')
    @protection.serialized
    def edit(jid:str,aid:str,body:Annotation):
        annotations(jid);protection.validate_annotation(body.model_dump())
        with store.db() as c:
            if not c.execute('UPDATE annotations SET at=?,label=?,body=?,snapshot=?,revision=revision+1,updated=? WHERE id=? AND job=? AND revision=?',(body.at,body.label,body.body,body.snapshot,time.time(),aid,jid,body.revision)).rowcount:raise HTTPException(409,'This note changed. Reopen it before editing.')
        return {'revision':body.revision+1}
    @app.delete('/api/jobs/{jid}/annotations/{aid}')
    @protection.serialized
    def remove(jid:str,aid:str):
        annotations(jid)
        with store.db() as c:c.execute('DELETE FROM annotations WHERE id=? AND job=?',(aid,jid))
        return {'ok':True}
    @app.get('/api/jobs/{jid}/annotations-export')
    def export(jid:str,fmt:str='md'):
        if fmt not in ('md','txt'):raise HTTPException(400,'Choose Markdown or plain text.')
        notes=annotations(jid);j=store.get(jid);lines=[('# ' if fmt=='md' else '')+j['title']+' — bookmarks and notes']
        for n in notes:lines.extend([(('['+store.timestamp(n['at'])+'] ') if n['at'] is not None else '')+n['label'],n['snapshot'],n['body']])
        return Response('\n\n'.join(lines)+'\n',media_type='text/plain',headers={'Content-Disposition':f'attachment; filename="lesson-notes.{fmt}"'})
