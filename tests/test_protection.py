import json
import pytest
from fastapi.testclient import TestClient
import app,store,library,protection
from test_app import env,add,finished

def test_backup_roundtrip_and_conflicts(env):
    library.create_collection('Python','original glossary');j=add(collection='Python');finished(j)
    with store.db() as c:
        c.execute('INSERT INTO playlists VALUES(?,?,?,?)',('PLdemo','Original','https://www.youtube.com/playlist?list=PLdemo','[]'))
        c.execute('INSERT INTO playlist_names VALUES(?,?)',('PLdemo','My course'))
        c.execute('INSERT INTO playlist_items VALUES(?,?,?)',('PLdemo',j['id'],0))
    d=protection.inspect_payload(json.dumps(protection.backup_payload()).encode())
    original=store.get(j['id'])['result'];store.update(j['id'],title='New title')
    assert protection.restore_payload(d)=={'restored':0,'skipped':1}
    assert store.get(j['id'])['title']=='New title'
    store.delete(j['id']);library.delete_collection('Python')
    library.create_collection('PYTHON','keep this glossary')
    assert protection.restore_payload(d)['restored']==1
    assert store.get(j['id'])['collection']=='PYTHON'
    assert library.glossary('PYTHON')=='keep this glossary'
    assert store.get(j['id'])['result']==original
    assert library.playlists()[0]['title']=='My course'
    assert len(list((env/'backups').glob('*.sqlite3')))==2

def test_invalid_backup_and_transaction(env):
    j=add();finished(j);d=protection.backup_payload();d['lessons'][0]['id']='../../outside'
    with pytest.raises(ValueError):protection.inspect_payload(json.dumps(d).encode())
    assert store.get(j['id'])
    d=protection.backup_payload();d['version']=99
    with pytest.raises(ValueError):protection.inspect_payload(json.dumps(d).encode())

def test_storage_excludes_running_and_pending_children(env):
    j=add();finished(j);k=add('ABCDEFGHIJK');store.update(k['id'],status='paused')
    for job in [j,k]:
        p=env/'audio'/f'{job["id"]}.wav';p.write_bytes(b'audio');store.update(job['id'],audio_expires=9999999999)
    c=TestClient(app.app)
    assert c.get('/api/storage').status_code==200
    assert c.post('/api/storage/cleanup-audio').json()['removed_bytes']==5
    assert not (env/'audio'/f'{j["id"]}.wav').exists()
    assert (env/'audio'/f'{k["id"]}.wav').exists()
    assert store.get(j['id'])['result']

def test_restore_rollback_preserves_library(env):
    import sqlite3
    first=add();finished(first);second=add('ABCDEFGHIJK');finished(second)
    d=protection.backup_payload();store.delete(first['id']);store.delete(second['id'])
    with store.db() as c:
        c.execute("CREATE TRIGGER reject_restore BEFORE INSERT ON jobs WHEN NEW.video='ABCDEFGHIJK' BEGIN SELECT RAISE(ABORT, 'simulated interrupted restore'); END")
    with pytest.raises(sqlite3.IntegrityError):protection.restore_payload(d)
    assert store.rows()==[]
    assert list((env/'backups').glob('*.sqlite3'))

def test_backup_preserves_existing_alias_and_rejects_corrupt_input(env):
    j=add();finished(j)
    with store.db() as c:c.execute('INSERT INTO playlists VALUES(?,?,?,?)',('PLdemo','Current name','https://www.youtube.com/playlist?list=PLdemo','[]'))
    d=protection.backup_payload();d['playlist_names']=[{'id':'PLdemo','display_name':'Older alias'}]
    protection.restore_payload(d);assert library.playlists()[0]['title']=='Current name'
    d['lessons'][0]['result']=json.dumps({'text':'hello','segments':[{'start':0,'end':float('nan'),'text':'hello'}]})
    with pytest.raises(ValueError):protection.inspect_payload(json.dumps(d).encode())
