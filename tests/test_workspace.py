import json
from types import SimpleNamespace
from fastapi.testclient import TestClient
import app,library,store
from test_app import env,add,finished

def test_paginated_folders_unique_membership_and_filters(env):
    library.create_collection('Python')
    ids=[]
    for n in range(35):
        store.enqueue([{'video':f'{n:011d}','title':f'Lesson {n:02d}','duration':10}],'small','auto','single','Python' if n<23 else 'My lessons')
        j=next(j for j in store.rows() if j['video']==f'{n:011d}')
        finished(j);ids.append(j['id'])
    with store.db() as c:
        for pid in ['one','two']:
            c.execute('INSERT INTO playlists VALUES(?,?,?,?)',(pid,pid,'https://www.youtube.com/playlist?list='+pid,'[]'))
            for n,jid in enumerate(ids[:18]):c.execute('INSERT INTO playlist_items VALUES(?,?,?)',(pid,jid,n))
    client=TestClient(app.app)
    pages=[client.get('/api/library',params={'page':p}).json() for p in range(1,5)]
    assert [len(p['items']) for p in pages]==[10,10,10,5]
    assert len({j['id'] for p in pages for j in p['items']})==35
    assert pages[1]['continued']
    assert len(pages[0]['items'][0]['playlist_memberships'])==2
    assert client.get('/api/library?folder=Python').json()['total']==23
    assert client.get('/api/library?folder=Python&q=Lesson%2001').json()['total']==1
    assert client.get('/api/library?status=active').json()['total']==0
    assert client.get('/api/library?page=0').status_code==400
    assert client.get('/api/library?page=99').json()['page']==4

def test_playlist_alias_survives_source_refresh(env):
    j=add();selection=SimpleNamespace(collection='My lessons',model='small',language='auto',speaker_mode='single',glossary=None)
    group={'id':'PLdemo','title':'Source title','url':'https://www.youtube.com/playlist?list=PLdemo','entries':[{'video':j['video'],'title':j['title']}]}
    library.attach_imports([group],[{'video':j['video']}],selection)
    library.rename_playlist('PLdemo','My course')
    group['title']='New source title';library.attach_imports([group],[{'video':j['video']}],selection)
    p=library.playlists()[0]
    assert p['title']=='My course' and p['source_title']=='New source title'

def test_folder_move_preserves_checkpoint_settings(env):
    library.create_collection('Psychology');j=add();store.update(j['id'],status='paused',processed_seconds=300,resume_from_seconds=300)
    old=store.get(j['id']);library.move_jobs([j['id']],'Psychology');new=store.get(j['id'])
    for key in ['status','processed_seconds','resume_from_seconds','model','glossary_snapshot']:assert old[key]==new[key]
    library.delete_collection('Psychology');assert store.get(j['id'])['collection']=='My lessons'

def test_uploaded_media_uses_selected_folder(env):
    import io,wave
    library.create_collection('Recordings');store.set_setting('queue_paused','1')
    audio=io.BytesIO()
    with wave.open(audio,'wb') as w:
        w.setnchannels(1);w.setsampwidth(2);w.setframerate(16000);w.writeframes(b'\0'*32000)
    with TestClient(app.app) as client:
        r=client.post('/api/media?name=recording.wav&model=small&collection=Recordings',content=audio.getvalue())
        assert r.status_code==200,r.text
        assert store.get(r.json()['id'])['collection']=='Recordings'
        assert client.post('/api/media?model=small&collection=Missing',content=audio.getvalue()).status_code==400


def test_active_page_includes_queued_jobs(env):
    add()
    response=TestClient(app.app).get('/api/library?status=active').json()
    assert response['total']==1 and response['processing']==1
