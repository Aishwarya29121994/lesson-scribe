import asyncio
import json
from pathlib import Path
from typing import Literal
from fastapi import HTTPException,Request
from fastapi.responses import Response,FileResponse
from pydantic import BaseModel,Field
import library
import store
import update_api
from languages import LANGUAGES

class Collection(BaseModel):
    name:str=Field(min_length=1,max_length=120)
    glossary:str=Field(default='',max_length=2000)
class Move(BaseModel):
    ids:list[str]=Field(min_length=1,max_length=1000)
    collection:str
class Notifications(BaseModel):enabled:bool
class Section(BaseModel):
    first:int=Field(ge=0)
    last:int=Field(ge=0)
    model:Literal['large-v3-turbo-q5_0','large-v3-turbo','small','medium']='small'
    language:str='auto'
    glossary:str|None=Field(default=None,max_length=2000)
    redownload:bool=False
class Revision(BaseModel):revision:int
class Export(BaseModel):
    ids:list[str]=Field(default_factory=list,max_length=1000)
    collection:str|None=None
    playlist:str|None=None
    fmt:Literal['md','txt']='md'
    timestamps:bool=True
    speakers:bool=True
    zipped:bool=False

def register(app,health,job_or_404):
    @app.exception_handler(ValueError)
    async def value_error(request,exc):return Response(json.dumps({'detail':str(exc)}),status_code=400,media_type='application/json')

    @app.get('/api/collections')
    def get_collections():return library.collections()
    @app.post('/api/collections')
    def create(body:Collection):return {'name':library.create_collection(body.name,body.glossary)}
    @app.patch('/api/collections/{name:path}')
    def change(name:str,body:Collection):
        library.change_collection(name,body.name,body.glossary);return {'ok':True}
    @app.delete('/api/collections/{name:path}')
    def remove(name:str):library.delete_collection(name);return {'ok':True}
    @app.post('/api/collections/move-lessons')
    def move(body:Move):library.move_jobs(body.ids,body.collection);return {'ok':True}
    @app.get('/api/playlists')
    def playlists():return library.playlists()
    @app.patch('/api/playlists/{pid}')
    def rename(pid:str,body:Collection):
        library.rename_playlist(pid,body.name);return {'ok':True}
    @app.post('/api/playlists/{pid}/retry-failed')
    def retry(pid:str):return {'retried':library.retry_playlist(pid)}
    @app.get('/api/activity')
    def activity():
        with store.db() as c:events=[dict(r) for r in c.execute('SELECT * FROM activity ORDER BY created DESC LIMIT 100')]
        return {'enabled':store.setting('notifications_enabled','0')=='1','events':events}
    @app.post('/api/notifications')
    def notifications(body:Notifications):
        store.set_setting('notifications_enabled','1' if body.enabled else '0');return {'enabled':body.enabled}
    @app.post('/api/notifications/test')
    async def test_notification():return {'message':await asyncio.to_thread(library.native_notification,'Test notification. Lessons will appear here when they finish.')}
    @app.post('/api/jobs/{jid}/sections')
    def section(jid:str,body:Section):
        p=job_or_404(jid)
        if body.language not in LANGUAGES:raise ValueError('Unsupported language.')
        if not (store.DATA/'models'/f'ggml-{body.model}.bin').exists():raise ValueError('Install the selected speech model first.')
        return {'id':library.section_request(p,body.first,body.last,body.model,body.language,body.glossary if body.glossary is not None else library.glossary(p['collection']),body.redownload)}
    @app.get('/api/jobs/{jid}/sections')
    def proposals(jid:str):
        job_or_404(jid)
        with store.db() as c:
            rows=[dict(r) for r in c.execute('SELECT * FROM jobs WHERE parent_job=? ORDER BY created DESC',(jid,))]
            histories=[dict(r) for r in c.execute('SELECT id,proposal,applied_revision,undone FROM section_history WHERE job=? ORDER BY rowid DESC',(jid,))]
        return {'proposals':[{'id':j['id'],'status':j['status'],'error':j['error'],'quality_notice':j['quality_notice'],'spec':json.loads(j['section_spec']),'segments':store.result(j)['segments'] if j['result'] else []} for j in rows],'history':histories}
    @app.post('/api/jobs/{jid}/sections/{pid}/accept')
    def accept(jid:str,pid:str,body:Revision):
        try:return library.accept_section(jid,pid,body.revision)
        except ValueError as e:raise HTTPException(409,str(e))
    @app.post('/api/jobs/{jid}/sections/{hid}/undo')
    def undo(jid:str,hid:str,body:Revision):
        try:return library.undo_section(jid,hid,body.revision)
        except ValueError as e:raise HTTPException(409,str(e))
    @app.post('/api/notes/export')
    def export(body:Export):
        data=library.export_selection(body.ids,body.collection,body.playlist,body.fmt,body.timestamps,body.speakers,body.zipped)
        suffix='zip' if body.zipped else body.fmt
        return Response(data,media_type='application/zip' if body.zipped else 'text/plain; charset=utf-8',headers={'Content-Disposition':f'attachment; filename="lesson-notes.{suffix}"'})
    @app.get('/api/troubleshooting')
    def troubleshoot():return library.safe_diagnostics(health(),update_api.state())
    @app.post('/api/private-course/report')
    async def compatibility(request:Request):
        data=bytearray()
        async for chunk in request.stream():
            data.extend(chunk)
            if len(data)>256*1024:raise ValueError('Report exceeds 256 KB.')
        try:raw=json.loads(data)
        except (ValueError,UnicodeDecodeError):raise ValueError('Choose a valid JSON report.')
        if not isinstance(raw,dict):raise ValueError('Invalid report.')
        return library.compatibility(raw)
    @app.get('/api/private-course/checker')
    def checker():return FileResponse(Path(__file__).parent/'static/course-checker.zip',filename='Lesson-Scribe-Course-Checker.zip',media_type='application/zip')
