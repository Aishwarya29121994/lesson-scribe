import asyncio,io,json,sqlite3,sys,wave
from fastapi.testclient import TestClient
import pytest
import app,store,engine,transfer_api
from test_app import env,add,finished


def test_media_and_invalid_upload(env):
    store.set_setting('queue_paused','1')
    out=io.BytesIO()
    with wave.open(out,'wb') as f:f.setnchannels(1);f.setsampwidth(2);f.setframerate(16000);f.writeframes(b'\0'*32000)
    with TestClient(app.app) as c:
        r=c.post('/api/media?name=local.wav&model=small',content=out.getvalue());assert r.status_code==200,r.text
        j=store.get(r.json()['id']);assert j['source_kind']=='local'
        assert j['expected_duration']==1
        metadata=asyncio.run(engine.Runner().prepare(j,store.DATA/'work'/j['id']))
        assert metadata['decoded_duration']==1
        assert c.post('/api/media?model=small',content=b'bad').status_code in (400,422)


def test_restore_is_non_destructive_and_repeatable(env):
    j=add();finished(j);
    import library
    library.create_collection('Old folder');library.move_jobs([j['id']],'Old folder')
    original=store.get(j['id'])['result']
    backup=env/'backup.sqlite3'
    with store.db() as src:
        dst=sqlite3.connect(backup);src.backup(dst);dst.close()
    payload=backup.read_bytes()
    with TestClient(app.app) as c:
        preview=c.post('/api/restore/preview',content=payload);assert preview.status_code==200
        assert c.post('/api/restore/'+preview.json()['token']).json()=={'restored':0,'skipped':1}
        assert store.get(j['id'])['result']==original
        store.delete(j['id'])
        token=c.post('/api/restore/preview',content=payload).json()['token']
        assert c.post('/api/restore/'+token).json()['restored']==1
        assert store.get(j['id'])['collection']=='My lessons'
        assert store.get(j['id'])['result']==original
        assert c.post('/api/restore/preview',content=b'not sqlite').status_code==400


def test_no_output_watchdog_reaps_process(env):
    runner=engine.Runner();runner.idle_limit=.1
    with pytest.raises(engine.StalledWork):asyncio.run(runner.command([sys.executable,'-c','import time;time.sleep(60)']))
    assert runner.process is None


def test_stall_retries_are_bounded(env):
    class Stalling(engine.Runner):
        async def speech_flags(self,job):return []
        async def prepare(self,job,work):raise engine.StalledWork('stalled')
    j=add()
    for count in range(1,4):
        asyncio.run(Stalling().run(store.get(j['id'])))
        assert store.get(j['id'])['recovery_count']==count
    assert store.get(j['id'])['status']=='failed'
