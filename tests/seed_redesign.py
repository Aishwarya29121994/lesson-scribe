import sys,os,json
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT));sys.path.insert(0,str(ROOT/'tests'))
import store,library
from test_app import FakeSpeechRunner
import asyncio
store.initialize();store.set_setting('queue_paused','1')
(store.DATA/'models/ggml-small.bin').write_bytes(b'fixture')
store.enqueue([{'video':'abcdefghijk','title':'Python learning','duration':5}],'small','auto','single','My lessons')
j=store.rows()[0];asyncio.run(FakeSpeechRunner().run(j));j=store.get(j['id'])
data=store.result(j);data['segments'][0].update(text='Original Python explanation',confidence=.4,review_suggested=True);data['speaker_names']={'Speaker 1':'Teacher'};data['text']=' '.join(s['text'] for s in data['segments']);store.update(j['id'],result=json.dumps(data))
pid=library.section_request(store.get(j['id']),0,0,'small','en','Python',False);asyncio.run(FakeSpeechRunner().run(store.get(pid)));p=store.result(store.get(pid));p['segments'][0]['text']='Improved Python explanation';p['text']='Improved Python explanation';store.update(pid,result=json.dumps(p))
store.enqueue([{'video':'ABCDEFGHIJK','title':'Unavailable lesson','duration':5}],'small','auto','single','My lessons');failed=store.rows()[-1];store.update(failed['id'],status='failed',error='YouTube unavailable')
from types import SimpleNamespace
library.attach_imports([{'id':'PLfixture','title':'Python playlist','url':'https://www.youtube.com/playlist?list=PLfixture','entries':[{'video':'abcdefghijk','title':'Python learning'},{'video':'ABCDEFGHIJK','title':'Unavailable lesson'},{'title':'Private lesson','reason':'Unavailable'}]}],[{'video':'abcdefghijk'},{'video':'ABCDEFGHIJK'}],SimpleNamespace(collection='My lessons',model='small',language='auto',speaker_mode='single',glossary=None))
library.record_events()
print(j['id'])
