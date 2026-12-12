import asyncio
import io
import json
import sqlite3
import time
import wave
import zipfile
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
import app
import engine
import store

@pytest.fixture
def env(tmp_path,monkeypatch):
    monkeypatch.setattr(store,'DATA',tmp_path)
    store.initialize()
    (tmp_path/'models/ggml-small.bin').write_bytes(b'test model')
    return tmp_path

def add(vid='abcdefghijk',collection='My lessons',**kwargs):
    store.enqueue([{'video':vid,'title':'Lesson हिन्दी','duration':kwargs.pop('duration',5)}],kwargs.pop('model','small'),kwargs.pop('language','auto'),kwargs.pop('speaker_mode','unspecified'),collection)
    return store.rows()[-1]

def finished(job,legacy=False):
    s={'start':1.1,'text':'नमस्ते world'}
    if not legacy: s.update(end=2.4,speaker='Speaker 1')
    store.update(job['id'],status='completed',result=json.dumps({'text':s['text'],'segments':[s],'speaker_names':{'Speaker 1':'Teacher'}}))

def test_urls():
    assert engine.canonical('https://youtu.be/abcdefghijk')=='https://www.youtube.com/watch?v=abcdefghijk'
    assert 'playlist?list=PL123' in engine.canonical('https://www.youtube.com/playlist?list=PL123')
    assert 'watch?v=' in engine.canonical('https://youtube.com/watch?v=abcdefghijk&list=PL123')
    for url in ['file:///etc/passwd','https://youtube.com.evil.org/watch?v=abcdefghijk','https://youtube.com/watch?v=bad']:
        with pytest.raises(ValueError): engine.canonical(url)

def test_old_database_migration(tmp_path,monkeypatch):
    monkeypatch.setattr(store,'DATA',tmp_path)
    with sqlite3.connect(tmp_path/'jobs.sqlite3') as c:
        c.execute('CREATE TABLE jobs(id TEXT PRIMARY KEY,video TEXT,title TEXT,model TEXT,status TEXT,error TEXT DEFAULT "",result TEXT,created REAL)')
        c.execute('INSERT INTO jobs VALUES(?,?,?,?,?,?,?,?)',('old','abcdefghijk','Saved','small','completed','',json.dumps({'text':'hello','segments':[{'start':0,'text':'hello'}]}),1))
    store.initialize()
    j=store.get('old')
    assert j['collection']=='My lessons' and j['report'] is None
    assert store.result(j)['segments'][0]['end'] is None
    assert len(list(tmp_path.glob('before-v2-*.sqlite3')))==1
    assert 'hello' in store.export(j,'md')
    with pytest.raises(ValueError,match='end timestamps'): store.export(j,'srt')
    store.initialize()
    assert store.get('old')['result']==j['result']

def test_duplicate_options_and_collections(env):
    add(); add(); assert len(store.rows())==1
    add(collection='Another course');add(language='hi');add(speaker_mode='single')
    assert len(store.rows())==4

def test_restart_preserves_checkpoint(env):
    j=add();store.update(j['id'],status='transcribing',audio_expires=time.time()+3600)
    store.save_chunk(j['id'],0,0,300,[])
    work=env/'work'/j['id'];work.mkdir();(work/'audio.wav').write_bytes(b'audio')
    store.initialize()
    assert store.get(j['id'])['status']=='queued'
    assert store.chunks(j['id'])[0]['end']==300
    assert (work/'audio.wav').exists()

def test_retention_preserves_transcript_and_active(env):
    j=add();finished(j);store.audio_path(j['id']).write_bytes(b'audio')
    store.update(j['id'],audio_expires=10)
    active=add('ABCDEFGHIJK');store.update(active['id'],status='transcribing',audio_expires=10)
    store.audio_path(active['id']).write_bytes(b'audio')
    store.cleanup(now=20)
    assert not store.audio_path(j['id']).exists() and store.get(j['id'])['result']
    assert store.audio_path(active['id']).exists()

def test_expired_checkpoint_restarts(env):
    j=add();store.update(j['id'],status='paused',audio_expires=10)
    store.save_chunk(j['id'],0,0,300,[])
    store.cleanup(now=20)
    assert not store.chunks(j['id']) and store.get(j['id'])['processed_seconds']==0

def test_export_formats_and_collection(env):
    j=add();finished(j);finished(add('ABCDEFGHIJK',collection='Other'))
    data=zipfile.ZipFile(io.BytesIO(store.archive('My lessons')))
    assert len(data.namelist())==2
    assert {n.rsplit('.',1)[1] for n in data.namelist()}=={'md','txt'}
    assert 'Teacher: नमस्ते' in store.export(store.get(j['id']),'md')
    assert '00:00:01,100 --> 00:00:02,400' in store.export(store.get(j['id']),'srt')
    assert store.export(store.get(j['id']),'vtt').startswith('WEBVTT')
    assert json.loads(store.export(store.get(j['id']),'json'))['segments'][0]['end']==2.4

def test_duration_match_does_not_claim_accuracy():
    report=engine.coverage_report(600,600,600,[{'start':0,'end':300},{'start':300,'end':600}],600,[{'end':599}])
    assert report['download_check']=='matched' and report['all_audio_processed']
    assert not report['word_accuracy_verified'] and not report['warnings']

def test_truncation_and_gap_report():
    report=engine.coverage_report(600,500,500,[{'start':0,'end':200},{'start':300,'end':500}],500,[{'end':490}])
    assert report['download_check']=='mismatch'
    assert report['processed_seconds']==400 and not report['all_audio_processed']
    assert report['unprocessed_intervals']==[{'start':200,'end':300}]

def test_silence_tail_is_review_not_processing_gap():
    report=engine.coverage_report(None,600,600,[{'start':0,'end':600}],600,[{'end':500}])
    assert report['all_audio_processed'] and report['download_check']=='unknown'
    assert report['trailing_seconds']==100 and len(report['warnings'])==2

def test_overlap_assignment():
    payload={'transcription':[{'offsets':{'from':0,'to':1000},'text':'previous'},{'offsets':{'from':2500,'to':3500},'text':'current'}]}
    segments=engine.parse_segments(payload,298,300,600,900)
    assert [s['text'] for s in segments]==['current']
    assert segments[0]['start']==300.5

def test_speaker_mapping():
    segments=[{'start':0,'end':2},{'start':2,'end':4},{'start':10,'end':11}]
    turns=[{'start':0,'end':2.5,'speaker':'a'},{'start':2.5,'end':4,'speaker':'b'}]
    engine.assign_speakers(segments,turns)
    assert segments[0]['speaker']=='Speaker 1'
    assert segments[1]['speaker']=='Speaker 2' and segments[1]['speaker_review']
    assert 'speaker' not in segments[2]

def test_http_and_edit_conflict(env):
    j=add();finished(j);store.set_setting('queue_paused','1')
    with TestClient(app.app) as c:
        assert c.get('/').status_code==200
        assert c.get('/api/health').json()['app']=='lesson-scribe'
        assert c.get('/api/jobs',headers={'host':'evil.example'}).status_code==403
        assert c.get('/api/jobs',headers={'sec-fetch-site':'cross-site'}).status_code==403
        assert c.post('/api/jobs',json={'videos':[]},headers={'origin':'https://evil.example'}).status_code==403
        assert c.post('/api/jobs',json={'videos':[{'video':'bad','title':'X'}]}).status_code==422
        body={'revision':0,'text':'corrected हिन्दी','speaker':'Speaker 2'}
        assert c.patch(f'/api/jobs/{j["id"]}/segments/0',json=body).status_code==200
        assert c.patch(f'/api/jobs/{j["id"]}/segments/0',json=body).status_code==409
        r=c.get(f'/api/jobs/{j["id"]}/text').json()
        assert r['segments'][0]['start']==1.1 and r['text']=='corrected हिन्दी'
        assert c.get('/api/jobs?q=corrected').json()[0]['search_match']
        r=c.patch(f'/api/jobs/{j["id"]}/speakers/Speaker%202',json={'revision':1,'name':'Guest'})
        assert r.status_code==200
        assert 'Guest' in c.get(f'/api/jobs/{j["id"]}/export?fmt=md').text
        assert c.get(f'/api/jobs/{j["id"]}/audio').status_code==410
        backup=c.get('/api/backup')
        assert backup.content.startswith(b'SQLite format 3')
        assert c.get('/api/jobs/missing/text').status_code==404

def test_preflight_model_and_speaker(env,monkeypatch):
    store.set_setting('queue_paused','1')
    monkeypatch.setattr(app,'speakers_ready',lambda:False)
    body={'videos':[{'video':'abcdefghijk','title':'test'}],'model':'small'}
    with TestClient(app.app) as c:
        assert c.post('/api/jobs',json={**body,'model':'medium'}).status_code==409
        assert c.post('/api/jobs',json={**body,'speaker_mode':'auto'}).status_code==409
        assert c.post('/api/jobs',json={**body,'language':'invalid'}).status_code==400
        assert c.post('/api/jobs',json=body).json()['added']==1

def test_reprocess_preserves_old(env):
    j=add();finished(j);store.set_setting('queue_paused','1')
    with TestClient(app.app) as c:
        new=c.post(f'/api/jobs/{j["id"]}/reprocess',json={}).json()['id']
        assert new!=j['id'] and store.get(j['id'])['result']
        assert store.get(new)['status']=='queued'

def test_audio_range_request(env):
    j=add();finished(j);store.audio_path(j['id']).write_bytes(b'1234567890')
    store.update(j['id'],audio_expires=time.time()+1000)
    with TestClient(app.app) as c:
        r=c.get(f'/api/jobs/{j["id"]}/audio',headers={'Range':'bytes=2-5'})
        assert r.status_code==206 and r.content==b'3456'

class FakeSpeechRunner(engine.Runner):
    """Real ffmpeg/probe, simulated download and ASR to test orchestration."""
    def __init__(self,fail_at=None):
        super().__init__();self.downloads=0;self.inferences=0;self.fail_at=fail_at
    def start_prefetch(self,current_id):pass  # Network access is simulated in this test runner.
    async def command(self,args,timeout=7200,progress=None):
        args=list(map(str,args))
        if 'yt_dlp' in args:
            self.downloads+=1
            pattern=args[args.index('-o')+1];target=Path(pattern.replace('%(ext)s','wav'))
            with wave.open(str(target),'wb') as w:
                w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(b'\0\0'*16000*5)
            target.with_suffix('.info.json').write_text(json.dumps({'duration':5}))
            if progress: progress('LS_PROGRESS:100.0%')
            return ''
        if args[0]=='whisper-cli':
            self.inferences+=1
            if self.inferences==self.fail_at: raise engine.StopWork('paused')
            wav=Path(args[args.index('-f')+1])
            with wave.open(str(wav),'rb') as w: duration=w.getnframes()/w.getframerate()
            segments=[{'offsets':{'from':i*1000,'to':min((i+1)*1000,int(duration*1000))},'text':'नमस्ते hello'} for i in range(int(duration))]
            Path(args[args.index('-of')+1]+'.json').write_text(json.dumps({'transcription':segments}))
            return ''
        return await super().command(args,timeout=timeout,progress=progress)

def test_real_ffmpeg_pipeline_and_resume(env,monkeypatch):
    monkeypatch.setattr(engine,'CHUNK_SECONDS',2)
    j=add(speaker_mode='single');r=FakeSpeechRunner(fail_at=2)
    asyncio.run(r.run(j))
    assert store.get(j['id'])['status']=='paused'
    assert len(store.chunks(j['id']))==1
    assert store.audio_path(j['id']).exists()
    r.fail_at=None
    asyncio.run(r.run(store.get(j['id'])))
    done=store.get(j['id'])
    assert done['status']=='completed',done['error']
    assert r.downloads==1 and len(store.chunks(j['id']))==3
    assert not (env/'work'/j['id']).exists()
    assert store.audio_available(done)
    report=json.loads(done['report'])
    assert report['all_audio_processed'] and report['download_check']=='matched'
    assert all(s['speaker']=='Speaker 1' for s in store.result(done)['segments'])

def test_failure_does_not_claim_completion(env,monkeypatch):
    j=add();r=engine.Runner()
    async def fail(*args,**kwargs): raise RuntimeError('download blocked')
    monkeypatch.setattr(r,'command',fail)
    asyncio.run(r.run(j))
    assert store.get(j['id'])['status']=='failed' and not store.get(j['id'])['report']

def test_process_stop_reaps_child(env):
    async def run():
        r=engine.Runner();r.current='test'
        task=asyncio.create_task(r.command([__import__('sys').executable,'-c','import time;time.sleep(30)']))
        while r.process is None: await asyncio.sleep(.01)
        await r.stop('test','paused')
        with pytest.raises(engine.StopWork): await task
        assert r.process is None
    asyncio.run(run())

def test_background_plist_and_startup_preference(tmp_path,monkeypatch):
    import service, plistlib
    monkeypatch.setattr(service.sys,'platform','darwin')
    monkeypatch.setattr(service,'DATA',tmp_path/'data')
    monkeypatch.setattr(service,'PLIST',tmp_path/'agents/service.plist')
    calls=[]
    def command(*args,**kwargs):
        calls.append(args)
        return __import__('subprocess').CompletedProcess(args,0,'','')
    monkeypatch.setattr(service,'command',command)
    monkeypatch.setattr(service,'health',lambda:{'app':'lesson-scribe'})
    service.install()
    config=plistlib.loads(service.PLIST.read_bytes())
    assert config['RunAtLoad'] and config['ProgramArguments'][-1].endswith('serve.py')
    assert config['EnvironmentVariables']['TRANSCRIBER_PORT']=='8765'
    assert config['KeepAlive']=={'SuccessfulExit':False}
    service.uninstall()
    assert not service.PLIST.exists()
    assert (service.DATA/'autostart-disabled').exists()
    service.install(autostart=False)
    assert not service.PLIST.exists() and (service.DATA/'session-service.plist').exists()


def test_queue_pause_is_persistent(env):
    with TestClient(app.app) as c:
        assert c.post('/api/queue',json={'paused':True}).json()['paused']
        assert c.get('/api/health').json()['queue_paused']
        assert not c.post('/api/queue',json={'paused':False}).json()['paused']


def test_delete_does_not_touch_other_lesson(env):
    first=add();finished(first)
    second=add('ABCDEFGHIJK');finished(second)
    store.audio_path(first['id']).write_bytes(b'audio')
    store.delete(first['id'])
    assert store.get(first['id']) is None
    assert store.get(second['id'])['result']
    assert not store.audio_path(first['id']).exists()

def test_speech_progress_measured_estimate_and_overlap(env):
    job=add(); now=[0.0]
    meter=engine.SpeechProgress(job['id'],600,clock=lambda:now[0])
    meter.begin(0,300,0,302)
    meter.line('unrelated 50%')
    assert store.get(job['id'])['eta_seconds'] is None
    now[0]=20
    meter.line('whisper_print_progress_callback: progress =  50%')
    row=store.get(job['id'])
    assert row['live_processed_seconds']==151
    assert row['eta_seconds']==pytest.approx(449*20/151)
    assert row['processed_seconds']==0  # Live estimates never certify coverage.
    meter.line('whisper_print_progress_callback: progress =  10%')
    assert store.get(job['id'])['live_processed_seconds']==151
    now[0]=40; meter.finish()
    meter.begin(300,600,298,600)
    assert store.get(job['id'])['eta_seconds']==pytest.approx(40)
    assert store.get(job['id'])['eta_updated_at'] is not None
    now[0]=60
    meter.line('whisper_print_progress_callback: progress = 100%')
    assert store.get(job['id'])['progress']<100


def test_progress_callback_reads_stderr(env):
    lines=[]
    import sys
    asyncio.run(engine.Runner().command([sys.executable,'-c',
        'import sys; print("whisper_print_progress_callback: progress =  25%", file=sys.stderr)'],progress=lines.append))
    assert any('25%' in line for line in lines)


def test_elapsed_freezes_after_failure_and_preserves_previous_time(env):
    job=add(); store.update(job['id'],elapsed_seconds=42)
    (env/'models/ggml-small.bin').unlink()
    asyncio.run(engine.Runner().run(store.get(job['id'])))
    row=store.get(job['id'])
    assert row['status']=='failed'
    assert 42<=row['elapsed_seconds']<44
    assert row['eta_seconds'] is None
    assert row['heartbeat_at'] is not None

def test_update_waits_for_saved_chunk_then_resumes(env,monkeypatch):
    pending=[False]
    monkeypatch.setattr(engine.update_api,'waiting',lambda:pending[0])
    monkeypatch.setattr(engine,'CHUNK_SECONDS',2)
    class UpdatingRunner(FakeSpeechRunner):
        async def command(self,args,timeout=7200,progress=None):
            result=await super().command(args,timeout,progress)
            if str(args[0])=='whisper-cli':pending[0]=True
            return result
    job=add();r=UpdatingRunner();asyncio.run(r.run(job))
    assert store.get(job['id'])['status']=='queued'
    assert len(store.chunks(job['id']))==1
    pending[0]=False
    asyncio.run(FakeSpeechRunner().run(store.get(job['id'])))
    assert store.get(job['id'])['status'] in store.FINAL
    assert len(store.chunks(job['id']))==3


def test_resume_reuses_checkpoint_and_explains_start(env,monkeypatch):
    monkeypatch.setattr(engine,'CHUNK_SECONDS',2)
    j=add();first=FakeSpeechRunner(fail_at=2)
    asyncio.run(first.run(j))
    resumed=FakeSpeechRunner()
    asyncio.run(resumed.run(store.get(j['id'])))
    done=store.get(j['id'])
    assert done['status']=='completed'
    assert resumed.downloads==0
    assert resumed.inferences==2
    assert done['reused_parts']==1
    assert done['resume_from_seconds']==2
    assert done['audio_reuse']=='prepared_audio'
    assert 'Resuming from 00:00:02' in done['resume_note']


def test_pause_before_first_checkpoint_explains_repeated_part(env,monkeypatch):
    monkeypatch.setattr(engine,'CHUNK_SECONDS',2)
    j=add();first=FakeSpeechRunner(fail_at=1)
    asyncio.run(first.run(j))
    assert not store.chunks(j['id'])
    resumed=FakeSpeechRunner()
    asyncio.run(resumed.run(store.get(j['id'])))
    done=store.get(j['id'])
    assert resumed.downloads==0
    assert done['reused_parts']==0
    assert done['resume_from_seconds']==0
    assert 'No full part was saved yet' in done['resume_note']
