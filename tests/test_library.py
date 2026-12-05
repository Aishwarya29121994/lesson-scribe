import asyncio
import io
import json
import time
from types import SimpleNamespace
import zipfile
import pytest
from fastapi.testclient import TestClient
import app
import engine
import library
import store
from test_app import env,add,finished,FakeSpeechRunner


def test_collection_crud_preserves_transcripts_and_empty_groups(env):
    library.create_collection('Python','NumPy, decorators')
    assert next(c for c in library.collections() if c['name']=='Python')['lessons']==0
    j=add();finished(j);before=store.get(j['id'])['result']
    library.move_jobs([j['id']],'Python');library.change_collection('Python','Programming','Python')
    assert store.get(j['id'])['collection']=='Programming'
    library.delete_collection('Programming')
    assert store.get(j['id'])['collection']=='My lessons'
    assert store.get(j['id'])['result']==before
    with pytest.raises(ValueError):library.delete_collection('My lessons')
    with pytest.raises(ValueError):library.change_collection('My lessons','Changed','')
    with pytest.raises(ValueError):library.create_collection('my LESSONS')


def test_move_is_atomic_and_glossary_is_snapshotted(env):
    library.change_collection('My lessons','My lessons','NumPy')
    j=add();assert j['glossary_snapshot']=='NumPy'
    library.change_collection('My lessons','My lessons','Pandas')
    assert store.get(j['id'])['glossary_snapshot']=='NumPy'
    library.create_collection('Other')
    with pytest.raises(ValueError):library.move_jobs([j['id'],'missing'],'Other')
    assert store.get(j['id'])['collection']=='My lessons'


def attach(ids):
    groups=[{'id':'PLtest','title':'Python','url':'https://www.youtube.com/playlist?list=PLtest','entries':[{'video':v,'title':v} for v in ids]+[{'title':'Private lesson','reason':'Unavailable'}]}]
    selection=SimpleNamespace(collection='My lessons',model='small',language='auto',speaker_mode='unspecified',glossary=None)
    library.attach_imports(groups,[{'video':v} for v in ids],selection)


def test_playlist_membership_order_skips_retry_and_exports(env):
    a=add();b=add('ABCDEFGHIJK');finished(a);store.update(b['id'],status='failed')
    attach([b['video'],a['video']]);attach([b['video'],a['video']])
    p=library.playlists()[0]
    assert p['total']==2 and p['finished']==1 and len(p['skipped'])==1
    assert p['lessons'][0]['id']==b['id']
    assert library.retry_playlist('PLtest')==1
    assert store.get(a['id'])['status']=='completed' and store.get(b['id'])['status']=='queued'
    finished(b)
    data=library.export_selection([],None,'PLtest','md',True,True,True)
    z=zipfile.ZipFile(io.BytesIO(data));assert len(z.namelist())==2
    first=z.read(z.namelist()[0]).decode();assert 'ABCDEFGHIJK' in first and '[00:00:01]' in first and 'Teacher:' in first


def test_notifications_are_durable_deduplicated_and_playlist_summarized(env,monkeypatch):
    a=add();b=add('ABCDEFGHIJK');attach([a['video'],b['video']]);finished(a)
    store.set_setting('notifications_enabled','1');sent=[]
    monkeypatch.setattr(library,'native_notification',lambda text:sent.append(text) or 'submitted')
    asyncio.run(library.dispatch_events());assert not sent
    store.update(b['id'],status='failed');asyncio.run(library.dispatch_events());asyncio.run(library.dispatch_events())
    assert len(sent)==1 and '1 of 2 ready' in sent[0]
    with store.db() as c:assert c.execute('SELECT count(*) FROM activity').fetchone()[0]==3
    c=add('12345678901');finished(c);asyncio.run(library.dispatch_events());assert len(sent)==2


def test_existing_library_does_not_notify_on_migration(env):
    j=add();finished(j)
    with store.db() as c:
        c.execute("DELETE FROM settings WHERE key='activity_initialized'");c.execute('DELETE FROM observations')
    store.initialize();library.record_events()
    with store.db() as c:assert c.execute('SELECT count(*) FROM activity').fetchone()[0]==0


def test_confidence_excludes_special_and_invalid_tokens():
    payload={'transcription':[{'offsets':{'from':0,'to':1000},'text':'Python','tokens':[{'id':100,'text':'Python','p':.4},{'id':50257,'text':'[_BEG_]','p':1},{'id':99,'text':' invalid','p':float('nan')}]}]}
    s=engine.parse_segments(payload,0,0,1,1)[0]
    assert s['confidence']==.4 and s['review_suggested']
    payload['transcription'][0].pop('tokens');s=engine.parse_segments(payload,0,0,1,1)[0]
    assert s['confidence'] is None and not s['review_suggested']


def test_glossary_capability_and_fallback(env,monkeypatch):
    j=add();store.update(j['id'],glossary_snapshot='Python; NumPy')
    r=engine.Runner();r.speech_options={'full':True,'prompt':True}
    flags=asyncio.run(r.speech_flags(store.get(j['id'])))
    assert flags==['-ojf','--prompt','Python; NumPy']
    r.speech_options={'full':False,'prompt':False}
    assert asyncio.run(r.speech_flags(store.get(j['id'])))==['-oj']
    assert 'not applied' in store.get(j['id'])['quality_notice']


def full_parent():
    j=add(speaker_mode='single');asyncio.run(FakeSpeechRunner().run(j));return store.get(j['id'])


def test_section_proposal_accept_undo_preserves_outside_text(env):
    parent=full_parent();original=parent['result']
    pid=library.section_request(parent,1,2,'small','en','Python',False)
    asyncio.run(FakeSpeechRunner().run(store.get(pid)));proposal=store.get(pid)
    assert proposal['status']=='completed'
    segments=store.result(proposal)['segments'];assert all(1<=s['start']<s['end']<=3 for s in segments)
    assert store.get(parent['id'])['result']==original
    data=store.result(proposal);data['segments'][0]['text']='Corrected Python'
    store.update(pid,result=json.dumps(data))
    result=library.accept_section(parent['id'],pid,parent['revision'])
    updated=store.result(store.get(parent['id']))
    assert updated['segments'][0]==store.result(parent)['segments'][0]
    assert updated['segments'][1]['text']=='Corrected Python'
    assert updated['segments'][1]['speaker']=='Speaker 1'
    library.undo_section(parent['id'],result['undo_id'],result['revision'])
    assert store.get(parent['id'])['result']==original
    with pytest.raises(ValueError):library.undo_section(parent['id'],result['undo_id'],result['revision'])


def test_section_conflict_and_expired_audio_require_explicit_download(env):
    p=full_parent();pid=library.section_request(p,0,1,'small','en','',False)
    asyncio.run(FakeSpeechRunner().run(store.get(pid)))
    store.update(p['id'],revision=1)
    with pytest.raises(ValueError,match='changed'):library.accept_section(p['id'],pid,1)
    store.remove_audio(p['id']);p=store.get(p['id'])
    with pytest.raises(ValueError,match='expired'):library.section_request(p,0,1,'small','en','',False)
    second=library.section_request(p,0,1,'small','en','',True)
    runner=FakeSpeechRunner();asyncio.run(runner.run(store.get(second)))
    assert runner.downloads==1 and store.get(second)['status']=='completed'


def test_section_duration_mismatch_keeps_parent(env):
    p=full_parent();pid=library.section_request(p,0,1,'small','en','',False)
    spec=json.loads(store.get(pid)['section_spec']);spec['duration']=500
    store.update(pid,section_spec=json.dumps(spec));asyncio.run(FakeSpeechRunner().run(store.get(pid)))
    assert store.get(pid)['status']=='failed'
    assert store.get(p['id'])['result']==p['result']


def test_diagnostics_allowlist_and_export_options(env):
    j=add();finished(j)
    store.update(j['id'],error='/Users/private/token https://site.test/?secret=abcd Authorization: Bearer secret')
    safe=library.safe_diagnostics(app.health(),{'phase':'idle','message':'secret'})
    encoded=json.dumps(safe)
    for forbidden in ['secret','/Users/','Authorization','नमस्ते','Lesson हिन्दी']:assert forbidden not in encoded
    text=library.export_selection([j['id']],None,None,'txt',False,False,False).decode()
    assert 'Source:' in text and 'Collection:' not in text and 'नमस्ते' in text and 'Teacher:' not in text and '[00:' not in text


def report():return {'format_version':1,'tool':'Lesson Scribe compatibility check','page_host':'example.com','media_requests':[],'manifest_checks':[],'media_elements':[]}


def test_compatibility_is_bounded_and_never_claims_extraction():
    r=report();r['password']='do-not-retain';assert library.compatibility(r)['status']=='inconclusive'
    r['media_requests']=[{'kind':'video_file','host':'cdn.example.com','status':200,'count':1}]
    safe=library.compatibility(r);assert safe['status']=='media_observed' and not safe['extraction_supported'] and 'password' not in safe
    r['manifest_checks']=[{'signals':['hls_aes128_encryption']}];assert library.compatibility(r)['status']=='protection_observed'
    r['media_requests'][0]['host']='cdn.example.com?token=secret'
    with pytest.raises(ValueError):library.compatibility(r)


def test_new_routes_and_section_audio_deletion_guard(env):
    p=full_parent()
    with TestClient(app.app) as c:
        assert c.post('/api/collections',json={'name':'Empty','glossary':'NumPy'}).status_code==200
        assert any(x['name']=='Empty' for x in c.get('/api/collections').json())
        proposal=c.post(f'/api/jobs/{p["id"]}/sections',json={'first':0,'last':1}).json()['id']
        assert c.delete(f'/api/jobs/{p["id"]}/audio').status_code==409
        assert c.delete(f'/api/jobs/{p["id"]}').status_code==409
        assert c.post('/api/private-course/report',json=report()).json()['status']=='inconclusive'
        assert c.post('/api/private-course/report',content=b'x'*(256*1024+1)).status_code==400
        z=c.get('/api/private-course/checker');assert z.status_code==200 and zipfile.is_zipfile(io.BytesIO(z.content))
        exported=c.post('/api/notes/export',json={'ids':[p['id']],'fmt':'md'});assert exported.status_code==200 and 'Source:' in exported.text


def test_resume_all_leaves_section_proposals_paused(env):
    parent=full_parent()
    pid=library.section_request(parent,0,1,'small','auto',None,False)
    store.update(pid,status='paused')
    store.update(parent['id'],status='paused')
    assert store.resume_all()==1
    assert store.get(parent['id'])['status']=='queued'
    assert store.get(pid)['status']=='paused'
