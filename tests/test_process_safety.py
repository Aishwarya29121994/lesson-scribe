import asyncio
import fcntl
import os
from pathlib import Path
import signal
import subprocess
import sys
import time

import pytest
import engine
import store
from test_app import env,add,FakeSpeechRunner


def alive(pid):
    result=subprocess.run(['ps','-o','stat=','-p',str(pid)],capture_output=True,text=True)
    return bool(result.stdout.strip()) and not result.stdout.strip().startswith('Z')


def test_guard_kills_tool_after_server_sigkill(tmp_path):
    pidfile=tmp_path/'child.pid'
    child=f'import os,signal,time;from pathlib import Path;signal.signal(signal.SIGTERM,signal.SIG_IGN);Path({str(pidfile)!r}).write_text(str(os.getpid()));time.sleep(60)'
    server=f'import asyncio,engine,sys;asyncio.run(engine.Runner().command([sys.executable,"-c",{child!r}]))'
    parent=subprocess.Popen([sys.executable,'-c',server],cwd=engine.ROOT)
    unrelated=subprocess.Popen([sys.executable,'-c','import time;time.sleep(60)'])
    try:
        deadline=time.monotonic()+5
        while not pidfile.exists() and time.monotonic()<deadline:time.sleep(.05)
        assert pidfile.exists();pid=int(pidfile.read_text())
        parent.kill();parent.wait()
        deadline=time.monotonic()+6
        while alive(pid) and time.monotonic()<deadline:time.sleep(.05)
        assert not alive(pid)
        assert unrelated.poll() is None
    finally:
        if parent.poll() is None:parent.kill();parent.wait()
        unrelated.terminate();unrelated.wait()
        if pidfile.exists() and alive(int(pidfile.read_text())):os.kill(int(pidfile.read_text()),signal.SIGKILL)


def test_preparation_stall_stops_tool(env):
    job=add();meter=engine.PreparationProgress(job['id'],100)
    meter.idle_timeout=.1;meter.last_advance-=1
    with pytest.raises(RuntimeError,match='No measured progress'):
        asyncio.run(engine.Runner().command([sys.executable,'-c','import time;time.sleep(60)'],progress=meter))


def test_progress_is_measured_not_invented(env):
    j=add();meter=engine.PreparationProgress(j['id'],100)
    meter.started-=10;meter('out_time_us=25000000\n')
    row=store.get(j['id']);assert row['progress']==25;assert row['preparation_seconds']==25
    assert row['eta_seconds']>=30
    meter('out_time_us=1000000\n');assert store.get(j['id'])['progress']==25


def test_locked_lesson_not_overwritten(env):
    j=add();locks=env/'locks';locks.mkdir()
    with (locks/(j['id']+'.lock')).open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        asyncio.run(engine.Runner().run(j))
    assert store.get(j['id'])['status']=='failed'
    assert not (env/'work'/j['id']).exists()


def test_playback_wav_and_legacy_audio(env):
    j=add();asyncio.run(FakeSpeechRunner().run(j))
    assert store.audio_path(j['id']).suffix=='.wav'
    assert store.audio_path(j['id']).read_bytes()[:4]==b'RIFF'
    legacy=env/'audio'/'legacy.m4a';legacy.write_bytes(b'legacy')
    assert store.audio_path('legacy')==legacy


def test_long_tool_output_does_not_block():
    text=asyncio.run(engine.Runner().command([sys.executable,'-c','print("x"*200000)']))
    assert len(text.strip())==200000

def test_resume_reuses_download_and_wav_without_aac(env):
    j=add();work=env/'work'/j['id'];work.mkdir()
    class DownloadOnly(FakeSpeechRunner):
        async def command(self,args,timeout=7200,progress=None):
            if str(args[0])=='ffmpeg':raise engine.StopWork('paused')
            return await super().command(args,timeout,progress)
    asyncio.run(DownloadOnly().run(j))
    assert (work/'source.info.json').exists()
    class Resume(FakeSpeechRunner):
        async def command(self,args,timeout=7200,progress=None):
            assert 'yt_dlp' not in args
            assert 'aac' not in args
            return await super().command(args,timeout,progress)
    asyncio.run(Resume().run(store.get(j['id'])))
    assert store.get(j['id'])['status'] in store.FINAL
