"""Seed only a disposable TRANSCRIBER_DATA directory for browser acceptance tests."""
import os,sys,json
from pathlib import Path
if not os.environ.get('TRANSCRIBER_DATA'):raise SystemExit('Set TRANSCRIBER_DATA to a disposable test directory.')
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import store,library
store.initialize();store.set_setting('queue_paused','1')
for model in ['small','large-v3-turbo-q5_0']:(store.DATA/'models'/f'ggml-{model}.bin').write_bytes(b'fixture')
for name in ['Python','Psychology']:library.create_collection(name)
for n in range(35):
    store.enqueue([{'video':f'{n:011d}','title':f'Lesson {n:02d}','duration':20}],'small','auto','single','Python' if n<22 else 'My lessons')
    j=next(j for j in store.rows() if j['video']==f'{n:011d}')
    segments=[{'start':0,'end':5,'text':'Python first passage','speaker':None},{'start':5,'end':10,'text':'Different second passage','speaker':None},{'start':10,'end':20,'text':'Python third passage','speaker':None}]
    store.update(j['id'],status='completed',audio_duration=20,result=json.dumps({'text':' '.join(s['text'] for s in segments),'segments':segments,'speaker_names':{}}))
    if n<18:
        with store.db() as c:
            c.execute('INSERT OR IGNORE INTO playlists VALUES(?,?,?,?)',('PLworkspace','Python fundamentals','https://www.youtube.com/playlist?list=PLworkspace','[]'))
            c.execute('INSERT OR IGNORE INTO playlist_items VALUES(?,?,?)',('PLworkspace',j['id'],n))
print('35 lessons seeded')
