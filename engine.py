"""One local worker, measured audio coverage and resumable five-minute chunks."""
import asyncio
import contextlib
import fcntl
import json
import math
import os
from pathlib import Path
import re
import shutil
import signal
import sqlite3
import subprocess
import codecs
import sys
import time
from urllib.parse import parse_qs, urlparse
import store
import library
import update_api

CHUNK_SECONDS = 300
OVERLAP = 2
ROOT = Path(__file__).parent

_PERF_CORES = None

def perf_cores():
    global _PERF_CORES
    if _PERF_CORES is None:
        cores = None
        if sys.platform == 'darwin':
            with contextlib.suppress(OSError, ValueError, subprocess.SubprocessError):
                out = subprocess.check_output(['sysctl', '-n', 'hw.perflevel0.logicalcpu'], text=True, timeout=2).strip()
                if out.isdigit() and int(out) > 0:
                    cores = int(out)
        _PERF_CORES = cores or min(8, max(4, os.cpu_count() or 4))
    return _PERF_CORES

def whisper_decode_args():
    mode = store.setting('decode_mode', 'fast')
    if mode == 'accurate': return ['-bs', '5', '-bo', '5']
    if mode == 'balanced': return ['-bs', '2', '-bo', '2']
    return ['-bs', '1', '-bo', '1']

class StopWork(Exception): pass

def canonical(url):
    p=urlparse(url.strip())
    if p.scheme not in ('https','http') or p.hostname not in ('youtube.com','www.youtube.com','m.youtube.com','youtu.be'):
        raise ValueError('Use a YouTube video or playlist link.')
    q=parse_qs(p.query)
    vid=p.path.strip('/') if p.hostname=='youtu.be' else q.get('v',[''])[0]
    if p.path.startswith('/shorts/'): vid=p.path.split('/')[2]
    if re.fullmatch(r'[\w-]{11}',vid): return f'https://www.youtube.com/watch?v={vid}'
    playlist=q.get('list',[''])[0]
    if re.fullmatch(r'[\w-]+',playlist): return f'https://www.youtube.com/playlist?list={playlist}'
    raise ValueError('The link does not contain a video or playlist ID.')

def finite_positive(value):
    try:
        n=float(value)
        return n if math.isfinite(n) and n > 0 else None
    except (ValueError, TypeError): return None

def coverage_report(expected, downloaded, normalized, completed_chunks, duration, segments):
    tolerance=max(2, min(10, (expected or duration)*.005))
    reasons=[]
    source_check='unknown' if expected is None else ('matched' if abs(expected-downloaded)<=tolerance else 'mismatch')
    if source_check=='unknown': reasons.append('YouTube did not provide a duration, so full-download length cannot be compared.')
    if source_check=='mismatch': reasons.append('Downloaded audio duration differs from YouTube metadata. Review or re-download this lesson.')
    decode_ok=abs(downloaded-normalized)<=max(1, downloaded*.001)
    if not decode_ok: reasons.append('Decoded audio duration differs from the downloaded file.')
    cursor=0.0;missing=[]
    for c in sorted(completed_chunks,key=lambda c:c['start']):
        start=max(0,min(duration,c['start']));end=max(start,min(duration,c['end']))
        if start>cursor+.05:missing.append({'start':cursor,'end':start})
        cursor=max(cursor,end)
    if cursor<duration-.05:missing.append({'start':cursor,'end':duration})
    processed=duration-sum(x['end']-x['start'] for x in missing)
    full=not missing
    if not full: reasons.append('Some audio intervals have not finished processing.')
    if not segments: reasons.append('No speech was recognized. The audio may be silent or recognition may have failed.')
    last=max((s['end'] for s in segments if s.get('end') is not None),default=0)
    tail=max(0,duration-last)
    if tail>30: reasons.append('More than 30 seconds after the last recognized speech. This may be silence/music; review the ending.')
    return {'source_duration':expected,'downloaded_duration':downloaded,'decoded_duration':normalized,
            'processed_seconds':processed,'total_seconds':duration,'processed_percent':round(100*processed/duration,1) if duration else 0,
            'download_check':source_check,'decode_check':'matched' if decode_ok else 'mismatch',
            'all_audio_processed':full,'unprocessed_intervals':missing,'last_speech_end':last,'trailing_seconds':tail,
            'warnings':reasons,'word_accuracy_verified':False,
            'summary':'All audio intervals processed; speech accuracy still needs review.' if full else 'Processing coverage is incomplete.'}

def parse_segments(payload, read_start, core_start, core_end, total):
    segments=[]
    for raw in payload['transcription']:
        start=read_start+float(raw['offsets']['from'])/1000
        end=read_start+float(raw['offsets']['to'])/1000
        encoding_review='\ufffd' in raw['text']
        text=raw['text'].replace('\ufffd','').strip()
        if not text or not math.isfinite(start) or not math.isfinite(end) or end<=start: continue
        # Context overlaps chunks. Assign each segment by midpoint to one core.
        midpoint=(start+end)/2
        if not core_start <= midpoint < core_end: continue
        start=max(core_start, min(start,total)); end=min(core_end,end,total)
        if end>start:
            probabilities=[]
            for token in raw.get('tokens',[]):
                value=token.get('p');word=token.get('text','')
                if not word.strip() or word.startswith(('[','<|')) or token.get('id',0)>=50256:continue
                if isinstance(value,(int,float)) and not isinstance(value,bool) and math.isfinite(value) and 0<=value<=1:probabilities.append(value)
            confidence=sum(probabilities)/len(probabilities) if probabilities else None
            segments.append({'start':round(start,3),'end':round(end,3),'text':text,'speaker':None,'confidence':confidence,'review_suggested':encoding_review or confidence is not None and confidence<.6,'encoding_review':encoding_review})
    return segments

def assign_speakers(segments, turns):
    mapping={}
    for s in segments:
        overlaps={}
        for t in turns:
            overlap=max(0,min(s['end'],t['end'])-max(s['start'],t['start']))
            if overlap: overlaps[t['speaker']]=overlaps.get(t['speaker'],0)+overlap
        if not overlaps: continue
        winner=max(overlaps,key=overlaps.get)
        mapping.setdefault(winner, f'Speaker {len(mapping)+1}')
        s['speaker']=mapping[winner]
        s['speaker_review']=len(overlaps)>1
    return segments

async def terminate(process):
    if process.returncode is not None: return
    with contextlib.suppress(ProcessLookupError): os.killpg(process.pid, signal.SIGTERM)
    try: await asyncio.wait_for(process.wait(),5)
    except asyncio.TimeoutError:
        with contextlib.suppress(ProcessLookupError): os.killpg(process.pid, signal.SIGKILL)
        await process.wait()

class SpeechProgress:
    idle_timeout=900
    """Estimate only ASR time, from this attempt's measured audio throughput."""
    def __init__(self, jid, total, clock=time.monotonic):
        self.jid, self.total, self.clock = jid, total, clock
        self.seconds = self.audio = self.last_db = 0.0

    def begin(self, start, end, read_start, read_end):
        self.start, self.end = start, end
        self.read_start, self.read_end = read_start, read_end
        self.began = self.clock()
        self.last_advance=time.monotonic()
        self.live = start
        self.publish(start, force=True)

    def publish(self, position, force=False):
        previous=self.live
        self.live = max(self.live, min(self.end, position))
        if self.live>previous:self.last_advance=time.monotonic()
        now = self.clock()
        if not force and now - self.last_db < 1.2:
            return
        self.last_db = now
        elapsed = self.seconds + now - self.began
        audio = self.audio + self.live - self.start
        eta = (self.total-self.live)*elapsed/audio if elapsed >= 10 and audio >= 5 else None
        with contextlib.suppress(sqlite3.OperationalError):
            store.update(self.jid, live_processed_seconds=self.live,
                         progress=min(99, 100*self.live/self.total), eta_seconds=eta, eta_updated_at=time.time(),**({'last_progress_at':time.time()} if self.live>previous else {}))

    def line(self, line):
        match = re.search(r'whisper_print_progress_callback: progress =\s*(\d+)%', line)
        if match:
            fraction = min(99, int(match[1])) / 100
            self.publish(self.read_start + fraction*(self.read_end-self.read_start))

    def finish(self):
        self.publish(self.end, force=True)
        self.seconds += self.clock()-self.began
        self.audio += self.end-self.start

class PreparationProgress:
    idle_timeout=120
    def __init__(self,jid,total):
        self.jid,self.total=jid,total
        self.started=self.last_advance=time.monotonic()
        self.seconds=0
    def __call__(self,line):
        match=re.fullmatch(r'out_time_us=(\d+)\s*',line)
        if not match:return
        seconds=min(self.total,int(match[1])/1_000_000)
        if seconds<=self.seconds:return
        self.seconds=seconds;self.last_advance=time.monotonic()
        elapsed=self.last_advance-self.started
        eta=(self.total-seconds)*elapsed/seconds if elapsed>=2 else None
        store.update(self.jid,last_progress_at=time.time(),progress=min(99,100*seconds/self.total),preparation_seconds=seconds,
          eta_seconds=eta,eta_updated_at=time.time(),detail=f'Preparing audio · {100*seconds/self.total:.0f}% · {store.timestamp(seconds)} / {store.timestamp(self.total)}')

class StalledWork(RuntimeError):
    pass

class Runner:
    def __init__(self):
        self.current=None; self.process=None; self.stop_reason=None; self.job_lock=None; self.speech_options=None; self.prefetch_id=None; self.prefetch_task=None; self.prefetch_worker=None

    def check_stop(self):
        if self.stop_reason: raise StopWork(self.stop_reason)

    async def command(self,args,timeout=7200,progress=None):
        self.check_stop()
        read_fd,write_fd=os.pipe()
        lock_fd=self.job_lock.fileno() if self.job_lock else -1
        inherited=(read_fd,) if lock_fd<0 else (read_fd,lock_fd)
        spawn=asyncio.create_task(asyncio.create_subprocess_exec(sys.executable,ROOT/'process_guard.py',str(read_fd),str(lock_fd),*map(str,args),
                    stdout=asyncio.subprocess.PIPE,stderr=asyncio.subprocess.PIPE,start_new_session=True,pass_fds=inherited))
        try:
            process=await asyncio.shield(spawn)
        except BaseException:
            os.close(write_fd)
            process=await spawn
            await terminate(process)
            raise
        finally: os.close(read_fd)
        self.process=process
        last_output=time.monotonic()
        idle_limit=getattr(self,'idle_limit',900 if any('whisper-cli' in str(a) for a in args) else 3600 if any('speakers.py' in str(a) for a in args) else 300)
        async def read(stream, callback=False):
            nonlocal last_output
            chunks=[];size=0;pending='';decoder=codecs.getincrementaldecoder('utf-8')('replace')
            while True:
                raw=await stream.read(16384)
                if not raw:break
                last_output=time.monotonic()
                text=decoder.decode(raw);chunks.append(text);size+=len(text)
                while size>getattr(self,'output_limit',2_000_000) and len(chunks)>1:size-=len(chunks.pop(0))
                if callback and progress:
                    pending+=text
                    while '\n' in pending:
                        line,pending=pending.split('\n',1);progress(line+'\n')
                    pending=pending[-65536:]
            if pending and callback and progress:progress(pending)
            return ''.join(chunks)
        readers=[asyncio.create_task(read(process.stdout,True)),asyncio.create_task(read(process.stderr,True))]
        try:
            async def wait_for_tool():
                while process.returncode is None:
                    self.check_stop()
                    if time.monotonic()-last_output>idle_limit:
                        raise StalledWork('No tool activity within the allowed time. Saved parts are preserved.')
                    meter=getattr(progress,'__self__',progress)
                    if hasattr(meter,'idle_timeout') and time.monotonic()-meter.last_advance>meter.idle_timeout:
                        raise StalledWork('No measured progress within the stage limit. The process was stopped safely; saved parts are preserved.')
                    await asyncio.sleep(.1)
                return await process.wait()
            await asyncio.wait_for(wait_for_tool(),timeout)
            stdout,stderr=await asyncio.gather(*readers)
            self.check_stop()
            if process.returncode:
                message=stderr.strip()[-1400:] or stdout.strip()[-1400:] or f'Command exited with code {process.returncode}.'
                raise RuntimeError(message)
            return stdout
        except asyncio.TimeoutError:
            raise StalledWork('This step timed out. Saved transcription chunks are kept; use Resume to retry.')
        finally:
            os.close(write_fd)
            cleanup=asyncio.create_task(terminate(process))
            try: await asyncio.shield(cleanup)
            except asyncio.CancelledError:
                await cleanup
                raise
            finally:
                self.process=None
            for task in readers:
                if not task.done(): task.cancel()
            await asyncio.gather(*readers,return_exceptions=True)
            self.process=None

    async def stop(self,jid,reason):
        if self.prefetch_id==jid:
            await self.stop_prefetch(reason);return
        if self.current==jid:
            self.stop_reason=reason
            if self.process: await terminate(self.process)
        else: store.update(jid,status=reason, detail='Paused.' if reason=='paused' else 'Cancelled.')

    async def probe(self,path):
        data=json.loads(await self.command(['ffprobe','-v','error','-show_entries','format=duration','-of','json',path],timeout=60))
        duration=finite_positive(data.get('format',{}).get('duration'))
        if duration is None: raise RuntimeError('Cannot measure a valid audio duration.')
        return duration

    def state(self,job,status,detail,progress):
        self.check_stop()
        previous=store.get(job['id'])
        values={} if status=='transcribing' and previous['status']=='transcribing' else {'eta_seconds':None}
        if previous['status']!=status: values['stage_started_at']=time.time()
        store.update(job['id'],status=status,detail=detail,progress=min(99,progress),error='',**values)

    def checkpoint(self):
        if update_api.waiting(): raise StopWork('queued')

    async def speech_flags(self,job):
        if self.speech_options is None:
            lines=[]
            if shutil.which('whisper-cli'):
                try: await self.command(['whisper-cli','--help'],timeout=15,progress=lines.append)
                except (StopWork,asyncio.CancelledError):raise
                except RuntimeError:pass
            text=''.join(lines)
            self.speech_options={'full':'--output-json-full' in text,'prompt':'--prompt' in text}
        flags=['-ojf' if self.speech_options['full'] else '-oj'];notices=[]
        if not self.speech_options['full']:notices.append('Recognition confidence is unavailable in this Whisper build.')
        if job.get('glossary_snapshot'):
            if self.speech_options['prompt']:flags+=['--prompt',job['glossary_snapshot']]
            else:notices.append('This Whisper build does not support a vocabulary prompt; the saved glossary was not applied.')
        store.update(job['id'],quality_notice=' '.join(notices))
        return flags

    async def run_section(self,job,work,model):
        spec=json.loads(job['section_spec']);parent=store.get(job['parent_job'])
        if not parent:raise RuntimeError('The original lesson was deleted.')
        if store.audio_available(parent):
            source=store.audio_path(parent['id'])
            measured=await self.probe(source)
        else:
            if not spec['redownload']:raise RuntimeError('Audio expired before processing. Create a new proposal with source download enabled.')
            metadata=await self.prepare(job,work);source=work/'audio.wav';measured=metadata['decoded_duration']
        if abs(measured-spec['duration'])>max(2,min(10,spec['duration']*.005)):
            raise RuntimeError('Source duration changed. Original transcript preserved; create a fresh full transcript to review this source.')
        self.checkpoint()
        flags=await self.speech_flags(job)
        saved={c['number']:c for c in store.chunks(job['id'])}
        total=spec['end']-spec['start'];count=math.ceil(total/CHUNK_SECONDS)
        for number in range(count):
            start=spec['start']+number*CHUNK_SECONDS;end=min(spec['end'],start+CHUNK_SECONDS)
            if number in saved:continue
            self.state(job,'transcribing',f'Review section · part {number+1} of {count}',100*(start-spec['start'])/total)
            read_start=max(spec['start'],start-OVERLAP);read_end=min(spec['end'],end+OVERLAP)
            chunk=work/'section.wav'
            await self.command(['ffmpeg','-nostdin','-y','-v','error','-ss',str(read_start),'-i',source,'-t',str(read_end-read_start),'-ar','16000','-ac','1','-c:a','pcm_s16le',chunk])
            if abs(await self.probe(chunk)-(read_end-read_start))>.2:raise RuntimeError('Section audio was truncated; original transcript preserved.')
            await self.command(['whisper-cli','-m',model,'-f',chunk,'-l',job['language'],'-t',str(perf_cores()),*whisper_decode_args(),'-pp',*flags,'-of',work/'chunk'],timeout=86400)
            segments=parse_segments(json.loads((work/'chunk.json').read_bytes().decode('utf-8','replace'),strict=False),read_start,start,end,spec['duration'])
            store.save_chunk(job['id'],number,start,end,segments)
            self.checkpoint()
        segments=[s for c in store.chunks(job['id']) for s in json.loads(c['result'])]
        if not segments:raise RuntimeError('No speech recognized in this section. The original transcript is unchanged.')
        store.update(job['id'],status='completed',progress=100,result=json.dumps({'text':' '.join(s['text'] for s in segments),'segments':segments,'speaker_names':{}},ensure_ascii=False),detail='Section proposal ready. Review and accept it in the original transcript.')
        shutil.rmtree(work,ignore_errors=True)

    async def retain_wav(self,job,wav):
        destination=store.DATA/'audio'/f'{job["id"]}.wav'
        if destination.exists():return
        partial=destination.with_suffix('.partial');partial.unlink(missing_ok=True)
        try:os.link(wav,partial)
        except OSError:
            with wav.open('rb') as src,partial.open('wb') as dst:
                while data:=src.read(1024*1024):
                    self.check_stop();dst.write(data);await asyncio.sleep(0)
        partial.replace(destination)

    async def prepare(self,job,work):
        manifest=work/'manifest.json'; wav=work/'audio.wav'
        if manifest.exists() and wav.exists():
            try:
                saved=json.loads(manifest.read_text())
                if abs(await self.probe(wav)-saved['decoded_duration'])<.1:
                    await self.retain_wav(job,wav)
                    store.update(job['id'],audio_duration=saved['decoded_duration'],audio_expires=time.time()+7*86400,audio_reuse='prepared_audio')
                    return saved
            except (StopWork, asyncio.CancelledError):
                raise
            except (ValueError, KeyError, TypeError, RuntimeError):
                pass  # Redownload if an interrupted write left an invalid checkpoint.
        had_saved_parts=bool(store.chunks(job['id']))
        store.update(job['id'],audio_reuse='source_check',resume_note='Saved parts could not be reused because the prepared audio checkpoint was missing or invalid.' if had_saved_parts else '')
        # No valid source means saved chunks cannot be safely reused.
        with store.db() as c: c.execute('DELETE FROM chunks WHERE job=?',(job['id'],))
        store.update(job['id'],processed_seconds=0)
        if shutil.disk_usage(store.DATA).free<2*1024**3: raise RuntimeError('Free at least 2 GB of disk space before continuing.')
        self.state(job,'downloading','Downloading audio and video metadata…',0)
        last_download_percent=-1
        def onprogress(line):
            nonlocal last_download_percent
            if line.startswith('LS_PROGRESS:'):
                match=re.search(r'(\d+(?:\.\d+)?)%',line)
                if match:
                    percent=min(99,float(match[1]))
                    if percent!=last_download_percent:
                        store.update(job['id'],progress=percent,last_progress_at=time.time(),detail=f'Downloading audio · {percent:.0f}%')
                        last_download_percent=percent
        cached_sources=[p for p in work.glob('source.*') if p.suffix not in ('.json','.part','.ytdl')]
        cached_ok=False
        if len(cached_sources)==1 and (work/'source.info.json').exists():
            try:
                info=json.loads((work/'source.info.json').read_bytes().decode('utf-8','replace'),strict=False)
                expected_cached=finite_positive(info.get('duration'))
                measured=await self.probe(cached_sources[0])
                cached_ok=expected_cached is not None and abs(measured-expected_cached)<=max(2,min(10,expected_cached*.005))
            except (StopWork,asyncio.CancelledError): raise
            except (ValueError,RuntimeError): pass
        if job.get('source_kind')=='local' and not cached_ok:
            raise RuntimeError('The uploaded source is no longer available. Upload the file again; saved transcripts remain unchanged.')
        if not cached_ok:
            await self.command([sys.executable,'-m','yt_dlp','--ignore-config','--no-playlist','--continue','--concurrent-fragments','4',
                  '--match-filters','!is_live & !is_upcoming','--abort-on-unavailable-fragments',
                  '--write-info-json','--newline','--progress','--progress-template','download:LS_PROGRESS:%(progress._percent_str)s',
                  '--socket-timeout','30','--retries','10','--fragment-retries','10','--retry-sleep','linear=1::2','-f','bestaudio','-o',work/'source.%(ext)s',
                  f'https://www.youtube.com/watch?v={job["video"]}'],progress=onprogress)
        store.update(job['id'],audio_reuse='cached_source' if cached_ok else 'downloaded_source')
        self.check_stop()
        sources=[p for p in work.glob('source.*') if p.suffix not in ('.json','.part','.ytdl')]
        if not sources: raise RuntimeError('No audio downloaded. The video may be live, unavailable, or blocked by YouTube.')
        source=sources[0]
        metadata=json.loads((work/'source.info.json').read_bytes().decode('utf-8','replace'),strict=False) if (work/'source.info.json').exists() else {}
        expected=finite_positive(metadata.get('duration')) or finite_positive(job['expected_duration'])
        downloaded=await self.probe(source)
        required=int(downloaded*16000*2*2.2)+512*1024**2
        if shutil.disk_usage(store.DATA).free<required: raise RuntimeError(f'Free at least {required/1024**3:.1f} GB more working space for decoded audio.')
        self.state(job,'normalizing','Preparing speech audio…',0)
        store.update(job['id'],preparation_total=downloaded,preparation_seconds=0,stage_started_at=time.time())
        normalized=None
        if wav.exists():
            try:
                measured=await self.probe(wav)
                if abs(measured-downloaded)<=max(1,downloaded*.001): normalized=measured
            except (StopWork,asyncio.CancelledError): raise
            except RuntimeError: pass
        if normalized is None:
            meter=PreparationProgress(job['id'],downloaded)
            await self.command(['ffmpeg','-nostdin','-y','-v','error','-nostats','-progress','pipe:1','-i',source,
                '-ar','16000','-ac','1','-c:a','pcm_s16le',wav],progress=meter,timeout=max(180,downloaded*2))
            normalized=await self.probe(wav)
        if abs(normalized-downloaded)>max(1,downloaded*.001): raise RuntimeError('Prepared audio length differs from the source. Resume to retry.')
        self.check_stop()
        store.update(job['id'],progress=99,detail='Saving prepared audio for playback…',preparation_seconds=normalized)
        await self.retain_wav(job,wav)
        (work/'review.m4a').unlink(missing_ok=True)
        saved={'source_duration':expected,'downloaded_duration':downloaded,'decoded_duration':normalized}
        manifest.write_text(json.dumps(saved))
        store.update(job['id'],expected_duration=expected,audio_duration=normalized,audio_expires=time.time()+7*86400,progress=100)
        source.unlink(missing_ok=True)
        return saved

    async def stop_prefetch(self,reason='queued'):
        if not self.prefetch_task:return
        worker=self.prefetch_worker;jid=self.prefetch_id
        if worker and not self.prefetch_task.done():
            worker.stop_reason=reason
            if worker.process:await terminate(worker.process)
            self.prefetch_task.cancel()
            await asyncio.gather(self.prefetch_task,return_exceptions=True)
        if jid and reason in ('paused','cancelled') and store.get(jid):
            store.update(jid,status=reason,detail='Prefetched lesson '+reason+'.')
        self.prefetch_task=None;self.prefetch_worker=None;self.prefetch_id=None

    async def prefetch(self,job,worker):
        lock=None
        try:
            locks=store.DATA/'locks';locks.mkdir(exist_ok=True)
            lock=(locks/(job['id']+'.lock')).open('a')
            try:fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
            except BlockingIOError:return
            worker.job_lock=lock;worker.current=job['id']
            work=store.DATA/'work'/job['id'];work.mkdir(parents=True,exist_ok=True)
            store.update(job['id'],audio_expires=time.time()+7*86400)
            await worker.prepare(job,work)
            store.update(job['id'],status='queued',detail='Audio prefetched; ready for transcription.')
        except (StopWork,asyncio.CancelledError):
            store.update(job['id'],status=worker.stop_reason or 'queued',detail='Prefetch stopped. Saved audio can be resumed.')
        except Exception:
            store.update(job['id'],status='queued',detail='Background preparation will be retried in the foreground.')
        finally:
            worker.current=None;worker.job_lock=None
            if lock:lock.close()

    def start_prefetch(self,current_id):
        if self.prefetch_task and not self.prefetch_task.done():return
        if update_api.waiting() or store.setting('queue_paused','0')=='1' or shutil.disk_usage(store.DATA).free<4*1024**3:return
        job=next((j for j in store.rows() if j['id']!=current_id and j['status']=='queued' and j['job_kind']=='lesson'),None)
        if not job:return
        work=store.DATA/'work'/job['id']
        if (work/'manifest.json').exists() and (work/'audio.wav').exists():return
        self.prefetch_id=job['id'];self.prefetch_worker=Runner()
        self.prefetch_task=asyncio.create_task(self.prefetch(job,self.prefetch_worker))

    async def run(self,job):
        if self.prefetch_id==job['id'] and self.prefetch_task:
            await self.prefetch_task
            await self.stop_prefetch()
        locks=store.DATA/'locks';locks.mkdir(exist_ok=True)
        lock=(locks/((job.get('parent_job') or job['id'])+'.lock')).open('a')
        try: fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        except BlockingIOError:
            lock.close()
            store.update(job['id'],status='failed',detail='Another process still owns this lesson. Wait for it to stop before retrying.',error='Lesson audio is locked; no files were changed.')
            return
        self.job_lock=lock
        self.current=job['id']; self.stop_reason=None
        work=store.DATA/'work'/job['id']; work.mkdir(parents=True,exist_ok=True)
        store.update(job['id'],audio_expires=time.time()+7*86400)
        awake=None
        began=time.monotonic()
        previous=job.get('elapsed_seconds') or 0
        def heartbeat():
            store.update(job['id'],elapsed_seconds=previous+time.monotonic()-began,heartbeat_at=time.time())
        async def ticking():
            while True:
                heartbeat()
                await asyncio.sleep(2)
        heartbeat()
        ticker=asyncio.create_task(ticking())
        try:
            if sys.platform=='darwin' and shutil.which('caffeinate'):
                awake=await asyncio.create_subprocess_exec('caffeinate','-i','-s','-w',str(os.getpid()),start_new_session=True)
            model=store.DATA/'models'/f'ggml-{job["model"]}.bin'
            if not model.exists(): raise RuntimeError(f'Missing {job["model"]} speech model. Run setup.command {job["model"]}.')
            if job.get('job_kind')=='section':
                await self.run_section(job,work,model);return
            flags=await self.speech_flags(job)
            store.update(job['id'],resume_note='',audio_reuse='checking')
            metadata=await self.prepare(job,work)
            self.checkpoint()
            self.start_prefetch(job['id'])
            duration=metadata['decoded_duration']
            meter=SpeechProgress(job['id'],duration)
            total=math.ceil(duration/CHUNK_SECONDS)
            completed={c['number']:c for c in store.chunks(job['id'])}
            first_missing=next((n for n in range(total) if n not in completed),total)
            resume_from=min(duration,first_missing*CHUNK_SECONDS)
            prior=store.get(job['id'])
            interrupted=bool((job.get('elapsed_seconds') or 0)>0 or job.get('attempt') or completed)
            note=(f'Resuming from {store.timestamp(resume_from)} · reusing {len(completed)} saved parts. Only the unfinished part repeats.' if completed else f'Restarting unfinished part from 00:00:00. No full part was saved yet; parts are saved every {store.timestamp(CHUNK_SECONDS)} of audio.' if interrupted else 'Starting transcription. Completed parts are saved automatically.')
            if prior.get('resume_note','').startswith('Saved parts could not'):note=prior['resume_note']+' '+note
            store.update(job['id'],resume_from_seconds=resume_from,reused_parts=len(completed),resume_note=note,live_processed_seconds=resume_from,progress=min(99,100*resume_from/duration),eta_seconds=None,eta_updated_at=None,last_progress_at=None)
            for number in range(total):
                self.check_stop()
                start=number*CHUNK_SECONDS; end=min(duration,start+CHUNK_SECONDS)
                if number in completed: continue
                read_start=max(0,start-OVERLAP); read_end=min(duration,end+OVERLAP)
                self.state(job,'transcribing',f'Part {number+1} of {total} · {store.timestamp(start)} / {store.timestamp(duration)}',100*start/duration)
                chunk=work/'chunk.wav'
                await self.command(['ffmpeg','-nostdin','-y','-v','error','-ss',str(read_start),'-i',work/'audio.wav','-t',str(read_end-read_start),'-c:a','pcm_s16le',chunk])
                chunk_duration=await self.probe(chunk)
                if abs(chunk_duration-(read_end-read_start))>.2: raise RuntimeError('Audio chunk was truncated. Resume to retry; coverage has not been marked complete.')
                meter.begin(start,end,read_start,read_end)
                await self.command(['whisper-cli','-m',model,'-f',chunk,'-l',job['language'],'-t',str(perf_cores()),*whisper_decode_args(),'-pp',*flags,'-of',work/'chunk'],timeout=86400,progress=meter.line)
                self.check_stop()
                payload=json.loads((work/'chunk.json').read_bytes().decode('utf-8','replace'),strict=False)
                segments=parse_segments(payload,read_start,start,end,duration)
                store.save_chunk(job['id'],number,start,end,segments)
                meter.finish()
                (work/'chunk.json').unlink(missing_ok=True); chunk.unlink(missing_ok=True)
                store.update(job['id'],progress=min(99,100*end/duration),last_progress_at=time.time())
                self.checkpoint()
            all_chunks=store.chunks(job['id'])
            segments=[s for c in all_chunks for s in json.loads(c['result'])]
            speaker_warning=None
            if job['speaker_mode']=='single':
                for s in segments: s['speaker']='Speaker 1'
            elif job['speaker_mode']=='auto':
                self.state(job,'speakers','Separating speakers locally. This can take several minutes…',0)
                try:
                    python=Path(os.environ.get('LESSON_SCRIBE_HOME',ROOT))/'.speaker-venv/bin/python'
                    if not python.exists() or not (store.DATA/'models/speakers/ready.json').exists():
                        raise RuntimeError('Automatic speaker model is not installed. Run Setup Speakers.command.')
                    await self.command([python,ROOT/'speakers.py',work/'audio.wav',work/'speakers.json',store.DATA/'models/speakers'],timeout=86400)
                    turns=json.loads((work/'speakers.json').read_text())
                    segments=assign_speakers(segments,turns)
                    if not turns: speaker_warning='No speakers detected. Review or assign speaker labels manually.'
                except (StopWork,asyncio.CancelledError): raise
                except Exception as e: speaker_warning='Speaker detection failed; transcript preserved. '+str(e)
            self.state(job,'verifying','Saving transcript and checking coverage…',99)
            report=coverage_report(metadata['source_duration'],metadata['downloaded_duration'],duration,all_chunks,duration,segments)
            report['speaker_mode']=job['speaker_mode']
            if speaker_warning: report['warnings'].append(speaker_warning)
            if any(s.get('speaker_review') for s in segments): report['warnings'].append('Some text segments span multiple speaker turns. Review their speaker assignments.')
            result={'text':' '.join(s['text'] for s in segments),'segments':segments,'speaker_names':{},'version':2}
            status='needs_review' if report['warnings'] else 'completed'
            store.update(job['id'],status=status,result=json.dumps(result,ensure_ascii=False),report=json.dumps(report),progress=100,
                         detail='Transcript ready · review notices' if status=='needs_review' else 'Transcript ready · all audio intervals processed',
                         audio_expires=time.time()+7*86400,error='')
            store.clear_interruption(job['id'])
            shutil.rmtree(work,ignore_errors=True)
        except StalledWork as e:
            count=(store.get(job['id']).get('recovery_count') or 0)+1
            store.update(job['id'],recovery_count=count,status='queued' if count<=2 else 'failed',error=str(e),detail=f'Automatic recovery {count}/2: retrying saved parts.' if count<=2 else 'Repeated stall. Saved parts are safe; review diagnostics before retrying.')
        except StopWork as e:
            status=str(e)
            saved=store.chunks(job['id'])
            saved_end=max((c['end'] for c in saved),default=0)
            if status=='paused':
                store.update(job['id'],resume_note=f'Paused · {len(saved)} parts saved through {store.timestamp(saved_end)}. The unfinished part will repeat when resumed.',progress=min(99,100*saved_end/(store.get(job['id'])['audio_duration'] or 1)),eta_seconds=None)
            store.update(job['id'],status=status,detail='Paused; completed parts are saved.' if status=='paused' else 'Waiting for the queue to resume.' if status=='queued' else 'Cancelled; completed parts are saved for seven days.')
        except asyncio.CancelledError:
            store.update(job['id'],status='queued',detail='App stopped; resuming automatically from saved chunks.')
            raise
        except Exception as e:
            store.update(job['id'],status='failed',error=str(e),detail='Could not finish this lesson. Completed parts are saved.')
        finally:
            ticker.cancel()
            await asyncio.gather(ticker,return_exceptions=True)
            heartbeat()
            store.update(job['id'],eta_seconds=None,live_processed_seconds=store.get(job['id'])['processed_seconds'])
            if awake: await terminate(awake)
            self.current=None; self.stop_reason=None
            self.job_lock.close();self.job_lock=None

    async def loop(self):
        try:await self.worker_loop()
        finally:await self.stop_prefetch()

    async def worker_loop(self):
        last_cleanup=0
        while True:
            if update_api.waiting():
                await self.stop_prefetch()
                await asyncio.sleep(.5); continue
            await library.dispatch_events()
            if time.time()-last_cleanup>60:
                store.cleanup(); last_cleanup=time.time()
            if store.setting('queue_paused','0')!='1':
                job=next((j for j in store.rows() if j['status']=='queued'),None)
                if job:
                    await self.run(job); continue
            await asyncio.sleep(.5)
