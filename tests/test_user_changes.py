import asyncio
import hashlib
import io
import json
import sqlite3
import threading
from pathlib import Path
import pytest
import app
import download_model
import engine
import store
from test_app import env,add,FakeSpeechRunner


def test_turbo_models_default_and_decode_modes(env):
    assert download_model.DEFAULT_MODEL=='large-v3-turbo-q5_0'
    assert set(download_model.MODELS)=={'large-v3-turbo-q5_0','large-v3-turbo','small','medium'}
    for mode,beam in [('fast','1'),('balanced','2'),('accurate','5')]:
        store.set_setting('decode_mode',mode)
        assert engine.whisper_decode_args()==['-bs',beam,'-bo',beam]
    assert app.Selection(videos=[app.Video(video='abcdefghijk',title='test')]).model==download_model.DEFAULT_MODEL


def test_model_download_checks_hash_and_never_replaces_on_mismatch(env,monkeypatch):
    payload=b'known test model';digest=hashlib.sha256(payload).hexdigest();bad=[False]
    def urlopen(url,timeout):
        if '/api/' in url:return io.BytesIO(json.dumps([{'path':'ggml-large-v3-turbo-q5_0.bin','size':len(payload),'lfs':{'oid':digest}}]).encode())
        return io.BytesIO(b'bad model' if bad[0] else payload)
    monkeypatch.setattr(download_model.urllib.request,'urlopen',urlopen)
    progress=[];target=download_model.download(download_model.DEFAULT_MODEL,env,lambda pct,msg:progress.append(pct))
    assert target.read_bytes()==payload and progress[-1]==100
    target.write_bytes(b'previous model');bad[0]=True
    with pytest.raises(RuntimeError,match='checksum'):download_model.download(download_model.DEFAULT_MODEL,env)
    assert target.read_bytes()==b'previous model'
    assert not list((env/'models').glob('*.part'))
    cancel=threading.Event();cancel.set()
    with pytest.raises(RuntimeError,match='stopped'):download_model.download(download_model.DEFAULT_MODEL,env,cancel=cancel)


def test_wal_auto_resume_is_bounded_and_success_resets_count(env):
    j=add()
    for attempt in range(1,5):
        store.update(j['id'],status='transcribing');store.initialize()
        assert store.get(j['id'])['status']==('queued' if attempt<=3 else 'interrupted')
    store.save_chunk(j['id'],0,0,1,[])
    store.update(j['id'],status='transcribing');store.initialize()
    assert store.get(j['id'])['status']=='queued'
    with store.db() as c:assert c.execute('PRAGMA journal_mode').fetchone()[0]=='wal'


def test_prefetch_prepares_with_guard_and_lock_and_respects_pause(env):
    j=add();manager=engine.Runner();worker=FakeSpeechRunner()
    async def work():
        manager.prefetch_id=j['id'];manager.prefetch_worker=worker
        manager.prefetch_task=asyncio.create_task(manager.prefetch(j,worker))
        await manager.prefetch_task
        assert (env/'work'/j['id']/'manifest.json').exists()
        assert store.get(j['id'])['status']=='queued'
        await manager.stop_prefetch('paused')
    asyncio.run(work())
    assert store.get(j['id'])['status']=='paused'
    assert worker.job_lock is None
    assert store.audio_path(j['id']).suffix=='.wav'


def test_existing_prefetched_manifest_gets_playback_wav(env):
    j=add();r=FakeSpeechRunner(fail_at=1);asyncio.run(r.run(j))
    assert (env/'work'/j['id']/'manifest.json').exists()
    store.audio_path(j['id']).unlink()
    asyncio.run(FakeSpeechRunner().run(store.get(j['id'])))
    assert store.get(j['id'])['status'] in store.FINAL and store.audio_path(j['id']).exists()


def test_utf8_pipe_boundaries_and_relaxed_json(env):
    import sys
    value='x'*16383+'हिन्दी Python'
    result=asyncio.run(engine.Runner().command([sys.executable,'-c',f'import sys;sys.stdout.buffer.write({value.encode()!r})']))
    assert result==value
