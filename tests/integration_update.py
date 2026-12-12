import os,sys,json,subprocess,time,zipfile,hashlib,shutil,signal
from pathlib import Path
SOURCE=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(SOURCE))
import build_release, updater_runtime as u
root=Path('/tmp/lesson-updater-integration');shutil.rmtree(root,ignore_errors=True);root.mkdir()
data=root/'data';data.mkdir();u.ROOT=root;u.DATA=data
os.environ.update(LESSON_SCRIBE_HOME=str(root),LESSON_SCRIBE_MANAGED='1',TRANSCRIBER_DATA=str(data),TRANSCRIBER_PORT='8765')
import store
store.DATA=data;store.initialize();store.set_setting('queue_paused','1')
store.enqueue([{'video':'abcdefghijk','title':'Preserved lesson','duration':20}],'small','auto','single','My lessons');j=store.rows()[0];store.update(j['id'],status='completed',result=json.dumps({'text':'Keep my notes','segments':[{'start':0,'text':'Keep my notes'}],'speaker_names':{}}))
archive=root/'base.zip';build_release.build(archive,'Update support')
m=u.validate(archive,'2.2.1');old=u.extract(archive,m)
(old/'.venv').symlink_to(sys.prefix,target_is_directory=True)
u.switch('2.10.0');u.change(phase='idle')
with zipfile.ZipFile(archive) as z:files={n:z.read(n) for n in z.namelist()}
m=json.loads(files['release.json']);m['version']='2.10.1';m['notes']='Integration test only'
files['app.py']=files['app.py'].replace(b"VERSION='2.10.0'",b"VERSION='2.10.1'");m['files']['app.py']=hashlib.sha256(files['app.py']).hexdigest();files['release.json']=json.dumps(m).encode()
with zipfile.ZipFile(root/'next.zip','w',zipfile.ZIP_DEFLATED) as z:
 for n,b in files.items():z.writestr(n,b)
process=None
log=(root/'server.log').open('w')
def start():
 global process
 release=u.active();process=subprocess.Popen([str(release/'.venv/bin/python'),str(release/'serve.py')],env=os.environ,cwd=release,stdout=log,stderr=log,start_new_session=True)
def stop():
 global process
 if process and process.poll() is None:
  os.killpg(process.pid,signal.SIGTERM);process.wait(timeout=20)
u.start_app=start;u.stop_app=stop
start();u.health('2.10.0');print('READY',flush=True)
try:
 deadline=time.time()+180
 while time.time()<deadline:
  if u.status()['phase']=='requested':
   u.transaction()
   print(json.dumps(u.status()),flush=True)
   if u.status()['phase']=='complete':
    assert store.rows()[0]['result']==json.dumps({'text':'Keep my notes','segments':[{'start':0,'text':'Keep my notes'}],'speaker_names':{}})
    assert store.setting('queue_paused')=='1'
    print('REAL_INSTALL_VERIFIED',flush=True)
   deadline=time.time()+30
   break
  time.sleep(.2)
 while time.time()<deadline:time.sleep(.2)
finally:stop();log.close()
