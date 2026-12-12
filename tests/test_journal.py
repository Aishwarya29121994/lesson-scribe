import json,time
import pytest
from fastapi.testclient import TestClient
import app,store,library,journal,protection
from test_app import env,add,finished

def test_trash_restore_and_purge(env):
    library.create_collection('Python');j=add(collection='Python');finished(j)
    c=TestClient(app.app);note=c.post('/api/jobs/'+j['id']+'/annotations',json={'at':1.1,'label':'Important','snapshot':'original','body':'my note'}).json()
    assert c.delete('/api/jobs/'+j['id']).status_code==200
    assert not store.rows() and store.get(j['id']) is None
    assert c.get('/api/jobs/'+j['id']+'/export').status_code==404
    assert c.get('/api/trash').json()[0]['id']==j['id']
    assert c.get('/api/library').json()['total']==0
    library.delete_collection('Python');assert c.post('/api/trash/restore',json={'ids':[j['id']]}).status_code==200
    assert store.get(j['id'])['collection']=='My lessons'
    assert c.get('/api/jobs/'+j['id']+'/annotations').json()[0]['body']=='my note'
    journal.trash([j['id']]);assert c.post('/api/trash/purge',json={'ids':[j['id']]}).status_code==200
    assert not store.get(j['id'],include_trash=True)
    with store.db() as db:assert db.execute('SELECT count(*) FROM annotations').fetchone()[0]==0

def test_trash_duplicate_and_atomic_guards(env):
    j=add();finished(j);active=add('ABCDEFGHIJK')
    with pytest.raises(Exception):journal.trash([j['id'],active['id']])
    assert store.get(j['id'])
    journal.trash([j['id']])
    with pytest.raises(ValueError,match='Trash'):add()
    assert store.resume_all()==0
    assert len(store.rows())==1

def test_notes_conflict_snapshot_and_backup(env):
    j=add();finished(j);c=TestClient(app.app);url='/api/jobs/'+j['id']+'/annotations'
    data={'at':1.1,'label':'Bookmark','body':'Personal','snapshot':'Original passage'}
    n=c.post(url,json=data).json();data['body']='Changed';assert c.patch(url+'/'+n['id'],json=data).status_code==200
    assert c.patch(url+'/'+n['id'],json=data).status_code==409
    before=store.get(j['id'])['result'];assert before
    journal.trash([j['id']]);backup=protection.inspect_payload(json.dumps(protection.backup_payload()).encode());store.delete(j['id']);protection.restore_payload(backup)
    assert store.get(j['id']) is None
    journal.restore([j['id']]);notes=c.get(url).json();assert notes[0]['body']=='Changed' and notes[0]['snapshot']=='Original passage'
    assert store.get(j['id'])['result']==before
    assert 'Changed' in c.get('/api/jobs/'+j['id']+'/annotations-export?fmt=txt').text

def test_section_guard_and_unfinished_restore(env):
    j=add();store.update(j['id'],status='paused')
    child=add('ABCDEFGHIJK');store.update(child['id'],parent_job=j['id'],job_kind='section',status='paused')
    with pytest.raises(Exception):journal.trash([j['id']])
    store.update(child['id'],status='cancelled');journal.trash([j['id']]);journal.restore([j['id']])
    assert store.get(j['id'])['status']=='paused'

def test_trash_audio_expiry_does_not_remove_text(env):
    j=add();finished(j);journal.trash([j['id']]);store.update(j['id'],audio_expires=1)
    (env/'audio'/f'{j["id"]}.wav').write_bytes(b'audio')
    store.cleanup(now=2)
    assert store.get(j['id'],include_trash=True)['result']
    assert not (env/'audio'/f'{j["id"]}.wav').exists()
