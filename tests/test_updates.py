import asyncio
import hashlib
import io
import json
from pathlib import Path
import shutil
import sqlite3
import zipfile

import pytest
from fastapi.testclient import TestClient
import app
import build_release
import engine
import store
import update_api
import updater_runtime as u

@pytest.fixture
def managed(tmp_path,monkeypatch):
    root=tmp_path/'install';data=tmp_path/'data';root.mkdir();data.mkdir()
    monkeypatch.setattr(u,'ROOT',root);monkeypatch.setattr(u,'DATA',data);monkeypatch.setattr(store,'DATA',data)
    monkeypatch.setenv('LESSON_SCRIBE_MANAGED','1');store.initialize()
    old=root/'releases/2.3.0';old.mkdir(parents=True)
    (old/'release.json').write_text(json.dumps({'app':'lesson-scribe','version':'2.3.0'}))
    u.switch('2.3.0');u.change(phase='idle')
    store.enqueue([{'video':'abcdefghijk','title':'Saved lesson','duration':60}],'small','auto','single','Course')
    j=store.rows()[0];store.update(j['id'],status='paused',result=json.dumps({'text':'My edited notes','segments':[]}))
    return root,data

@pytest.fixture
def package(tmp_path):
    path=tmp_path/'release.zip';build_release.build(path,'Test release')
    with zipfile.ZipFile(path) as z: files={n:z.read(n) for n in z.namelist()}
    m=json.loads(files['release.json']);m['version']='9.9.9'
    files['app.py']=files['app.py'].replace(f"VERSION='{app.VERSION}'".encode(),b"VERSION='9.9.9'")
    m['files']['app.py']=hashlib.sha256(files['app.py']).hexdigest()
    files['release.json']=json.dumps(m).encode()
    write_zip(path,files)
    return path

def write_zip(path,files):
    with zipfile.ZipFile(path,'w') as z:
        for name,data in files.items():z.writestr(name,data)

def pending(package):
    m=u.validate(package,'2.3.0');u.extract(package,m)
    u.change(phase='requested',id='abc',version='9.9.9',cancel=False)

def stub_machine(monkeypatch):
    monkeypatch.setattr(u,'prepare',lambda p:None)
    monkeypatch.setattr(u,'stop_app',lambda:None)
    monkeypatch.setattr(u,'start_app',lambda:None)
    monkeypatch.setattr(u,'health',lambda v:None)

def test_reproducible_package(tmp_path):
    a=tmp_path/'a.zip';b=tmp_path/'b.zip'
    build_release.build(a,'Same');build_release.build(b,'Same');assert a.read_bytes()==b.read_bytes()

@pytest.mark.parametrize('kind',['traversal','symlink','checksum','app','protocol','schema','version','app_version','dependencies','unpinned','duplicate'])
def test_invalid_packages(managed,package,kind):
    with zipfile.ZipFile(package) as z: files={n:z.read(n) for n in z.namelist()}
    m=json.loads(files['release.json'])
    if kind=='traversal': files['../escape']=b'x'
    if kind=='checksum': files['engine.py']+=b'bad'
    if kind=='app':m['app']='other'
    if kind=='protocol':m['protocol']=2
    if kind=='schema':m['schema']=9
    if kind=='version':m['version']='2.2.1'
    if kind=='app_version':m['version']='2.3.3'
    if kind=='dependencies':m['system_dependencies'].append('new-tool')
    if kind=='unpinned':
        files['requirements.lock']=b'fastapi>=0.1\n';m['files']['requirements.lock']=hashlib.sha256(files['requirements.lock']).hexdigest()
    files['release.json']=json.dumps(m).encode();write_zip(package,files)
    if kind in ('symlink','duplicate'):
        with zipfile.ZipFile(package,'a') as z:
            if kind=='symlink':
                i=zipfile.ZipInfo('link');i.external_attr=0o120777<<16;z.writestr(i,'outside')
            else:z.writestr('app.py','duplicate')
    with pytest.raises(ValueError):u.validate(package,'2.3.0')
    assert not (u.ROOT.parent/'escape').exists()

def test_success_preserves_library_and_queue(managed,package,monkeypatch):
    pending(package);stub_machine(monkeypatch);store.set_setting('queue_paused','1')
    before=store.rows();u.transaction()
    assert u.active().name=='9.9.9';assert u.status()['phase']=='complete'
    assert store.rows()==before;assert store.setting('queue_paused')=='1'
    assert (u.ROOT/'releases/2.3.0').exists()
    assert (u.state_dir()/'backup-abc.sqlite3').exists()

def test_failed_new_start_restores_database_and_code(managed,package,monkeypatch):
    pending(package);stub_machine(monkeypatch);before=store.rows()
    def check(v):
        if v=='9.9.9':
            store.update(before[0]['id'],title='Changed by failed migration')
            raise RuntimeError('Bad startup')
    monkeypatch.setattr(u,'health',check);u.transaction()
    assert u.active().name=='2.3.0';assert store.rows()==before
    assert u.status()['phase']=='failed';assert 'restored' in u.status()['message']

@pytest.mark.parametrize('phase',['installing','restarting','rolling_back'])
def test_recovery_after_interruption(managed,package,monkeypatch,phase):
    pending(package);stub_machine(monkeypatch)
    u.backup_database(u.state_dir()/'backup-abc.sqlite3')
    u.change(phase=phase,previous='2.3.0',backup='backup-abc.sqlite3');u.switch('9.9.9')
    u.transaction();assert u.active().name=='2.3.0';assert u.status()['phase']=='failed'

@pytest.mark.parametrize('failure',['dependencies','cancel','disk'])
def test_preparation_failure_keeps_current(managed,package,monkeypatch,failure):
    pending(package);stub_machine(monkeypatch)
    def fail(p):raise u.Cancelled('Cancelled') if failure=='cancel' else RuntimeError(failure)
    monkeypatch.setattr(u,'prepare',fail);before=store.rows();u.transaction()
    assert u.active().name=='2.3.0';assert store.rows()==before
    assert u.status()['phase'] in ('failed','cancelled')

def test_checkpoint_yields_only_at_explicit_boundary(managed):
    u.change(phase='waiting');r=engine.Runner()
    r.check_stop() # does not kill an in-flight subprocess
    with pytest.raises(engine.StopWork,match='queued'):r.checkpoint()
    u.change(phase='cancelled');r.checkpoint()

def test_api_upload_auth_cancel_duplicate(managed,package):
    with TestClient(app.app) as c:
        headers={'Origin':'http://testserver','X-Update-Token':c.get('/api/updates').json()['token']}
        assert c.post('/api/updates/stage',content=package.read_bytes()).status_code==403
        assert c.post('/api/updates/stage',headers=headers,content=package.read_bytes()).status_code==200
        assert c.post('/api/updates/stage',headers=headers,content=package.read_bytes()).status_code==409
        assert c.post('/api/updates/cancel',headers=headers).status_code==200
        assert not (u.ROOT/'releases/9.9.9').exists()
        assert c.post('/api/updates/stage',headers=headers,content=package.read_bytes()).status_code==200
        assert c.post('/api/updates/install',headers=headers).status_code==200
        assert c.post('/api/updates/install',headers=headers).status_code==409
        u.change(phase='waiting');assert c.post('/api/queue',json={'paused':False}).status_code==503
        assert c.post('/api/updates/cancel',headers=headers).status_code==200

def test_cross_origin_and_install_cancel_boundary(managed):
    with TestClient(app.app) as c:
        token=c.get('/api/updates').json()['token']
        assert c.post('/api/updates/install',headers={'Origin':'https://evil.example','X-Update-Token':token}).status_code==403
        u.change(phase='installing')
        assert c.post('/api/updates/cancel',headers={'Origin':'http://testserver','X-Update-Token':token}).status_code==409

def test_oversized_archive_rejected(managed,package,monkeypatch):
    monkeypatch.setattr(u,'MAX_ARCHIVE',10)
    with pytest.raises(ValueError,match='limit'):u.validate(package,'2.3.0')

def test_interrupted_upload_can_retry(managed):
    u.change(phase='uploading');p=u.state_dir()/'upload-old.zip';p.write_bytes(b'partial')
    update_api.recover_upload();assert u.status()['phase']=='failed';assert not p.exists()

def test_update_restart_requeues_only_previously_active_jobs(managed):
    job=store.rows()[0]
    store.update(job['id'],status='transcribing')
    store.save_chunk(job['id'],0,0,30,[])
    u.change(phase='waiting')
    with TestClient(app.app):
        assert store.get(job['id'])['status']=='queued'
        assert len(store.chunks(job['id']))==1
