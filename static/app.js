'use strict';
const $=id=>document.getElementById(id);
let selectedJobs=new Set();
let state={imports:[],jobs:[],health:null,preview:[],reader:null,transcript:null,editing:false};
const active=['queued','downloading','normalizing','transcribing','speakers','verifying'];
const finished=['completed','needs_review'];
const statusNames={queued:'Queued',downloading:'Downloading',normalizing:'Preparing audio',transcribing:'Transcribing',speakers:'Separating speakers',verifying:'Checking coverage',completed:'Ready',needs_review:'Ready · review notices',failed:'Needs attention',paused:'Paused',interrupted:'Interrupted',cancelled:'Cancelled'};
function el(tag,text='',cls=''){const n=document.createElement(tag);n.textContent=text;if(cls)n.className=cls;return n;}
function stamp(seconds){if(seconds==null)return 'Unknown';const n=Math.floor(seconds);return [Math.floor(n/3600),Math.floor(n/60)%60,n%60].map(x=>String(x).padStart(2,'0')).join(':');}
function notice(text,error=false){$('notice').hidden=false;$('notice').textContent=text;$('notice').className=error?'error':'';}
async function api(path,body,method='POST'){const r=await fetch(path,body===undefined?{}:{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(!r.ok){let msg;try{msg=(await r.json()).detail;}catch{msg=r.statusText;}throw Error(typeof msg==='string'?msg:JSON.stringify(msg));}return r.json();}
function action(label,fn,cls='secondary'){const b=el('button',label,cls);b.addEventListener('click',async()=>{b.disabled=true;try{await fn();}catch(e){if($('reader').open){$('reader-notice').textContent=e.message;$('reader-notice').className='error';}else notice(e.message,true);}finally{b.disabled=false;}});return b;}
function renderJobs(){
 $('stat-ready').textContent=state.jobs.filter(j=>j.has_transcript).length;
 $('stat-work').textContent=state.jobs.filter(j=>active.includes(j.status)).length;
 const resumable=state.jobs.filter(j=>['paused','interrupted','failed'].includes(j.status)).length;
 $('resume-all-button').hidden=!resumable;$('resume-all-button').textContent=`Resume all (${resumable})`;
 const seconds=state.jobs.reduce((n,j)=>n+(j.processed_seconds||0),0);$('stat-time').textContent=seconds>=3600?(seconds/3600).toFixed(1)+' hr':Math.floor(seconds/60)+' min';
 const q=$('search').value.trim().toLocaleLowerCase(),filter=$('status-filter').value;
 const jobs=state.jobs.filter(j=>(!q||j.title.toLocaleLowerCase().includes(q)||j.search_match)&&(!filter||(filter==='ready'?j.has_transcript:filter==='active'?active.includes(j.status):['failed','needs_review','interrupted','paused'].includes(j.status))));
 $('lesson-count').textContent=`${jobs.length} lesson${jobs.length===1?'':'s'}`;$('jobs').replaceChildren();
 if(!jobs.length){$('jobs').append(el('div',state.jobs.length?'No lessons match these filters.':'Your next lesson starts with a link. Add one above.','empty'));return;}
 for(const j of jobs){const card=el('article','','lesson');card.dataset.job=j.id;const choose=document.createElement('input');choose.type='checkbox';choose.checked=selectedJobs.has(j.id);choose.setAttribute('aria-label','Select lesson '+j.title);choose.onchange=()=>{if(choose.checked)selectedJobs.add(j.id);else selectedJobs.delete(j.id);$('selection-count').textContent=selectedJobs.size+' selected';};card.append(choose);const top=el('div','','lesson-top'),heading=el('div');heading.append(el('h3',j.title),el('div',j.model+' model · '+(j.audio_duration?stamp(j.audio_duration):j.expected_duration?stamp(j.expected_duration):'Duration pending'),'meta'));top.append(heading,el('span',statusNames[j.status]||j.status,'lesson-status '+j.status));card.append(top);
  if(active.includes(j.status)&&j.status!=='queued'){const p=document.createElement('progress');p.max=100;if(j.status!=='speakers')p.value=Math.min(99,j.progress||0);p.setAttribute('aria-label',j.detail||j.status);card.append(p);}
  const metrics=el('div','','progress-metrics');
  if(active.includes(j.status)&&j.status!=='queued'){metrics.append(el('span','Stage: '+statusNames[j.status]));if(j.last_progress_at)metrics.append(el('span','Last measured progress: '+new Date(j.last_progress_at*1000).toLocaleTimeString()));if(j.status==='verifying')metrics.append(el('span','Transcription finished; the transcript is not ready until saving completes.'));}
  if(j.resume_note&&['queued','paused','transcribing'].includes(j.status))metrics.append(el('span',j.resume_note,'hint'));
  if(j.elapsed_seconds>0)metrics.append(el('span','Active time: '+stamp(j.elapsed_seconds)));
  if(j.status==='transcribing'){
   metrics.append(el('span',`Transcribing: ${Math.min(99.9,j.progress||0).toFixed(1)}%`));
   metrics.append(el('span',`Audio processed (approx.): ${stamp(j.live_processed_seconds||j.processed_seconds||0)} / ${stamp(j.audio_duration)}`));
   const stale=j.heartbeat_at && Date.now()/1000-j.heartbeat_at>15;
   const estimateAge=j.eta_updated_at?Date.now()/1000-j.eta_updated_at:0;
   const estimateKnown=j.eta_seconds!=null && estimateAge<90;
   const remaining=Math.max(0,j.eta_seconds-estimateAge);
   const finish=new Date(((j.eta_updated_at||Date.now()/1000)+j.eta_seconds)*1000);
   metrics.append(el('span',stale?'Worker updates delayed — remaining time unavailable':!estimateKnown?'Measuring speed — a time estimate will appear after enough audio is processed.':remaining<=0?'Taking longer than estimated — waiting for fresh progress.':`About ${Math.max(1,Math.ceil(remaining/60))} min left · estimated transcription finish ${finish.toLocaleTimeString([], {hour:'numeric',minute:'2-digit'})}`));
   metrics.append(el('span','Estimate varies with speech and Mac speed; speaker detection and final checks follow.','hint'));
  } else if(j.status==='normalizing'){
   metrics.append(el('span',`Preparing audio: ${Math.round(j.progress||0)}%`));
   if(j.stage_started_at)metrics.append(el('span','Time in preparation: '+stamp(Math.max(0,(j.heartbeat_at||Date.now()/1000)-j.stage_started_at))));
   if(j.preparation_total)metrics.append(el('span',`${stamp(j.preparation_seconds||0)} / ${stamp(j.preparation_total)} of audio prepared`));
   const age=j.eta_updated_at?Date.now()/1000-j.eta_updated_at:Infinity;
   metrics.append(el('span',j.eta_seconds!=null&&age<15?`About ${Math.max(1,Math.ceil(j.eta_seconds/60))} min of preparation left`:'Measuring preparation speed…'));
   metrics.append(el('span','Transcription follows audio preparation. A stalled conversion stops automatically.','hint'));
  } else if(['downloading','speakers','verifying'].includes(j.status)){
   metrics.append(el('span',j.status==='downloading'?`Download: ${Math.round(j.progress||0)}% · transcription follows`:j.status==='normalizing'?'Preparing the audio file — transcription and its time estimate start next.':j.status==='speakers'?'Identifying speakers — transcription is done; this stage has no reliable time estimate.':'Checking completeness before marking the transcript ready.'));
  }
  if(metrics.childNodes.length)card.append(metrics);
  const bottom=el('div','','lesson-bottom');bottom.append(el('span',j.detail||(j.report?'':j.has_transcript?'Older transcript · coverage not measured':'Waiting to begin'),'hint'));
  if(j.has_transcript)bottom.append(action('Read transcript',()=>openReader(j),'primary'));
  if(active.includes(j.status)){bottom.append(action('Pause',async()=>{await api(`/api/jobs/${j.id}/pause`,{});await refresh();}),action('Cancel',async()=>{await api(`/api/jobs/${j.id}/cancel`,{});await refresh();}));}
  if(['failed','paused','cancelled','interrupted'].includes(j.status))bottom.append(action(j.status==='failed'?'Retry':'Resume',async()=>{await api(`/api/jobs/${j.id}/retry`,{});await refresh();}));
  if(!active.includes(j.status)&&!j.has_transcript)bottom.append(action('Delete',async()=>{if(confirm('Delete this lesson and its saved working audio?')){await api(`/api/jobs/${j.id}`,{},'DELETE');await refresh();}},'danger'));
  card.append(bottom);if(j.error){card.append(el('p',j.help||'Review the error and retry.','report-warning'));const details=document.createElement('details');details.append(el('summary','What happened?'),el('p',j.error,'error'));card.append(details);} $('jobs').append(card);
 }
}
async function refresh(){try{const query=$('search').value.trim();state.jobs=await api('/api/jobs'+(query?'?q='+encodeURIComponent(query):''));const ids=new Set(state.jobs.map(j=>j.id));selectedJobs=new Set([...selectedJobs].filter(id=>ids.has(id)));$('selection-count').textContent=selectedJobs.size+' selected';renderJobs();}catch(e){notice('Cannot reach Lesson Scribe. Open the app from Applications to restart it.',true);}}
const modelMeta={
 'large-v3-turbo-q5_0':{label:'Turbo · large-v3-turbo-q5_0 (default)',short:'large-v3-turbo-q5_0 (574 MB)'},
 'large-v3-turbo':{label:'Full precision turbo · large-v3-turbo (1.6 GB)',short:'large-v3-turbo (1.6 GB)'},
 'small':{label:'Standard · small',short:'small (466 MB)'},
 'medium':{label:'Legacy · medium (slower)',short:'medium (1.5 GB)'}
};
const modelOrder=['large-v3-turbo-q5_0','large-v3-turbo','small','medium'];
let modelInitialized=false,lastDownloadActive=false,lastDownloadModel=null,modelPoll=null;
async function downloadModel(model){
 try{await api('/api/models/download',{model});notice(`Downloading free ${model} model in the background…`);await loadHealth();}
 catch(e){notice(e.message,true);}
}
async function loadHealth(){state.health=await api('/api/health');const h=state.health;
 const language=$('language').value;$('language').replaceChildren(...Object.entries(h.languages).sort(([a,an],[b,bn])=>a==='auto'?-1:b==='auto'?1:an.localeCompare(bn)).map(([code,name])=>new Option(name,code)));$('language').value=language;
 for(const o of $('model').options){const meta=modelMeta[o.value]||{label:o.value};const installed=!!h.models[o.value];o.disabled=!installed;o.textContent=meta.label+(installed?'':' (not installed)');}
 if(!modelInitialized||!h.models[$('model').value]){const best=modelOrder.find(k=>h.models[k]);if(best)$('model').value=best;modelInitialized=true;}
 const md=h.model_download||{};
 if(lastDownloadActive&&!md.active){
  if(md.error)notice(md.error,true);
  else if(lastDownloadModel&&h.models[lastDownloadModel]){$('model').value=lastDownloadModel;notice(`${lastDownloadModel} is installed and selected as your active speech model.`);}
 }
 lastDownloadActive=!!md.active;lastDownloadModel=md.model||lastDownloadModel;
 $('turbo-cta').hidden=!!h.models['large-v3-turbo-q5_0']||!!md.active;
 $('download-default-model').disabled=!!md.active;
 $('model-list').replaceChildren();
 for(const m of modelOrder){
  const meta=modelMeta[m];
  if(h.models[m]){const pill=el('span',`✓ ${meta.short} installed`,'pill');$('model-list').append(pill);}
  else{const b=action(`Download ${meta.short}`,()=>downloadModel(m),'secondary');b.disabled=!!md.active;$('model-list').append(b);}
 }
 $('model-download-status').textContent=md.active?(md.detail||`Downloading ${md.model}…`):(md.error||md.detail||'');
 $('model-download-status').className=md.error?'error':'hint';
 $('model-progress').hidden=!md.active;$('model-progress').value=md.progress||0;
 if(md.active&&!modelPoll){modelPoll=setInterval(()=>{loadHealth().catch(()=>{});},1000);}
 else if(!md.active&&modelPoll){clearInterval(modelPoll);modelPoll=null;}
 const automatic=$('speaker-mode').querySelector('option[value=auto]');automatic.disabled=!h.speakers_ready;automatic.textContent=h.speakers_ready?'Detect automatically':'Automatic detection · setup needed';
 const missing=Object.entries(h.dependencies).filter(([k,v])=>!v).map(([k])=>k);
 $('health').textContent=`Version ${h.version} · ${h.free_gb} GB free · ${missing.length?'Missing tools: '+missing.join(', '):'Local tools ready'} · ${h.speakers_ready?'Speaker model installed':'Manual speaker labels available'}`;
 $('queue-button').textContent=h.queue_paused?'Resume queue':'Pause queue';
 $('decode-mode').value=h.decode_mode||'fast';
 if(h.maintenance){$('queue-banner').hidden=false;$('queue-banner').textContent='Queue paused temporarily while Lesson Scribe installs an update and restarts.';}
 else if(h.queue_paused){$('queue-banner').hidden=false;$('queue-banner').textContent='The processing queue is paused. Click "Resume queue" to continue queued lessons.';}
 else{$('queue-banner').hidden=true;$('queue-banner').textContent='';}
}
$('preview-button').onclick=async()=>{const b=$('preview-button');b.disabled=true;$('selection-actions').hidden=true;$('preview-list').hidden=true;$('preview-list').replaceChildren();$('preview-message').textContent='Looking up your lessons…';try{const links=$('links').value.split('\n').map(x=>x.trim()).filter(Boolean);if(!links.length)throw Error('Paste a video or playlist link first.');const r=await api('/api/preview',{links});state.preview=r.videos;state.imports=r.imports||[];$('preview-message').textContent=[`${r.videos.length} lessons found.`,...r.errors].join('\n');for(const v of r.videos){const label=el('label','','preview-row'),check=document.createElement('input');check.type='checkbox';check.checked=true;check.value=v.video;check.setAttribute('aria-label','Select '+v.title);label.append(check,el('span',v.title+(v.duration?' · '+stamp(v.duration):'')));$('preview-list').append(label);}$('select-all').checked=true;$('preview-list').hidden=!r.videos.length;$('selection-actions').hidden=!r.videos.length;}catch(e){$('preview-message').textContent=e.message;}finally{b.disabled=false;}};
$('select-all').onchange=()=>{$('preview-list').querySelectorAll('input').forEach(c=>c.checked=$('select-all').checked);};
$('start-button').onclick=async()=>{const b=$('start-button');b.disabled=true;try{const selected=new Set([...$('preview-list').querySelectorAll('input:checked')].map(x=>x.value));if(!selected.size)throw Error('Select at least one lesson.');const r=await api('/api/jobs',{videos:state.preview.filter(v=>selected.has(v.video)),collection:'My lessons',model:$('model').value,language:$('language').value,speaker_mode:$('speaker-mode').value,glossary:$('job-glossary').value.trim()||null,imports:state.imports});notice(r.added ? `${r.added} lesson${r.added===1?'':'s'} added. Follow progress below.` : 'These lessons are already in your library with the same settings.');await refresh();}catch(e){notice(e.message,true);}finally{b.disabled=false;}};
$('queue-button').onclick=async()=>{try{await api('/api/queue',{paused:!state.health.queue_paused});await loadHealth();await refresh();}catch(e){notice(e.message,true);}};
document.querySelector('a[href="#add"]').addEventListener('click',e=>{e.preventDefault();$('add').scrollIntoView({behavior:'smooth',block:'start'});$('links').focus({preventScroll:true});$('links').placeholder='Paste a YouTube video or playlist link here to begin';});
$('status-filter').onchange=renderJobs;
let searchTimer;$('search').oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(refresh,250);};
function renderReport(){const target=$('report');target.replaceChildren();const report=state.transcript.report;if(!report){target.append(el('p','This older transcript has no measured completion report. Its saved timestamps are available; create a fresh transcript to measure coverage and generate subtitle end times.','report-warning'));return;}
 const d=document.createElement('details');d.open=true;d.append(el('summary',report.all_audio_processed?'All audio intervals processed · view checks':'Processing coverage · view checks'));
 const grid=el('div','','report-grid');for(const [label,value] of [['YouTube duration',stamp(report.source_duration)],['Downloaded audio',stamp(report.downloaded_duration)],['Audio processed',stamp(report.processed_seconds)],['Last recognized speech',stamp(report.last_speech_end)]]){const cell=el('div');cell.append(el('strong',value),el('small',label));grid.append(cell);}d.append(grid,el('p',`Download duration: ${report.download_check}. Decoded duration: ${report.decode_check}. ${report.processed_percent}% of measured audio submitted successfully to transcription. This is not an accuracy score.`,'report-summary'));
 if(report.unprocessed_intervals?.length){d.append(el('p','Unprocessed intervals: '+report.unprocessed_intervals.map(x=>stamp(x.start)+'–'+stamp(x.end)).join(', '),'report-warning'));}
 if(report.warnings.length){const ul=el('ul','','report-warning');for(const w of report.warnings)ul.append(el('li',w));d.append(ul);}target.append(d);}
function speakerName(s){return s.speaker?(state.transcript.speaker_names[s.speaker]||s.speaker):'Speaker not assigned';}
async function openReader(job){state.reader=job;state.transcript=await api(`/api/jobs/${job.id}/text`);state.editing=false;$('reader-title').textContent=job.title;$('reader-notice').textContent='';$('reader-notice').className='';$('segment-search').value='';$('youtube-link').hidden=job.source_kind==='local';$('reprocess').hidden=job.source_kind==='local';$('youtube-link').href=`https://www.youtube.com/watch?v=${job.video}`;
 const audio=$('audio');audio.pause();if(job.audio_available){audio.src=`/api/jobs/${job.id}/audio`;audio.hidden=false;$('audio-note').textContent='Audio retained until '+new Date(job.audio_expires*1000).toLocaleString()+'. Click any timestamp to listen.';}else{audio.removeAttribute('src');audio.load();audio.hidden=true;$('audio-note').textContent='Audio is not retained. Timestamp buttons open the original video at that moment.';}
 $('review-only').checked=false;$('quality-notice').textContent=job.quality_notice||'';if(window.prepareSectionReader)window.prepareSectionReader();$('delete-audio').hidden=!job.audio_available;renderReport();renderSpeakers();renderSegments();setExport();if(!$('reader').open)$('reader').showModal();}
function renderSpeakers(){$('speaker-names').replaceChildren();const labels=[...new Set(state.transcript.segments.map(s=>s.speaker).filter(Boolean))];for(const label of labels){const name=state.transcript.speaker_names[label]||label;const b=action(name+' · rename',async()=>{if(state.editing)throw Error('Save or cancel your edit before renaming a speaker.');const value=prompt('Name for '+label,name);if(!value||value===name)return;const r=await api(`/api/jobs/${state.reader.id}/speakers/${encodeURIComponent(label)}`,{revision:state.transcript.revision,name:value},'PATCH');state.transcript.revision=r.revision;state.transcript.speaker_names[label]=value;renderSpeakers();renderSegments();setExport();},'speaker-name');$('speaker-names').append(b);}}
function seek(seconds){if(state.reader.audio_available){$('audio').currentTime=seconds;$('audio').play().catch(()=>{});}else if(state.reader.source_kind==='local')$('reader-notice').textContent='Retained audio has expired. Upload the original file again to listen.';else window.open(`https://www.youtube.com/watch?v=${state.reader.video}&t=${Math.floor(seconds)}s`,'_blank','noopener,noreferrer');}
function renderSegments(){const query=$('segment-search').value.toLocaleLowerCase();$('segments').replaceChildren();state.editing=false;state.transcript.segments.forEach((s,index)=>{if(query&&!s.text.toLocaleLowerCase().includes(query))return;if($('review-only').checked&&!s.review_suggested)return;const row=el('div','','segment');row.dataset.index=index;const time=action(stamp(s.start),()=>seek(s.start),'time-button');time.setAttribute('aria-label','Play from '+stamp(s.start));const content=el('div');content.append(el('span',speakerName(s)+(s.speaker_review?' · check speaker':''),'speaker-tag'),el('p',s.text));if(s.review_suggested)content.append(el('span',s.encoding_review?'Review suggested · repaired text encoding':'Review suggested · low recognition confidence','report-warning'));const edit=action('Edit',()=>editSegment(row,content,s,index),'edit-button');row.append(time,content,edit);$('segments').append(row);});if(state.transcript.segments.length&&!$('segments').children.length)$('segments').append(el('p','No passages match this filter. Clear the search or review filter.','hint'));if(!state.transcript.segments.length)$('segments').append(el('p','No speech was recognized. Review the retained audio before reprocessing.','report-warning'));}
function editSegment(row,content,s,index){if(state.editing){$('reader-notice').textContent='Save or cancel your current edit first.';return;}state.editing=true;content.replaceChildren();content.className='edit-fields';const text=document.createElement('textarea');text.value=s.text;text.setAttribute('aria-label','Transcript text');const speaker=document.createElement('input');speaker.value=s.speaker||'';speaker.placeholder='Speaker 1, Speaker 2, or leave blank';speaker.setAttribute('aria-label','Speaker label');const buttons=el('div','','actions');buttons.append(action('Save',async()=>{const r=await api(`/api/jobs/${state.reader.id}/segments/${index}`,{revision:state.transcript.revision,text:text.value,speaker:speaker.value||null},'PATCH');state.transcript.revision=r.revision;s.text=text.value;s.speaker=speaker.value.trim()||null;state.editing=false;renderSpeakers();renderSegments();setExport();}),action('Cancel',()=>{state.editing=false;renderSegments();}));content.append(text,speaker,buttons);text.focus();}
$('segment-search').oninput=()=>{if(state.editing){$('reader-notice').textContent='Save or cancel your edit before filtering.';return;}renderSegments();};
$('audio').ontimeupdate=()=>{const t=$('audio').currentTime;for(const row of $('segments').children){const s=state.transcript?.segments[Number(row.dataset.index)];if(s)row.classList.toggle('playing',s.start<=t&&s.end!=null&&t<s.end);}};
$('audio').onerror=()=>{if($('reader').open&&$('audio').getAttribute('src')){$('audio-note').textContent='Audio could not be loaded. It may have expired. Use the original video link or reopen this transcript.';}};
let exportRequest=0;
async function setExport(){
 const request=++exportRequest,format=$('export-format').value;
 const url=`/api/jobs/${state.reader.id}/export?fmt=${format}&timestamps=${$('reader-timestamps').checked}&speakers=${$('reader-speakers').checked}`;
 $('reader-download').href=url;$('reader-download').textContent='Download .'+format;
 $('export-preview-title').textContent=$('export-format').selectedOptions[0].textContent+' file preview';
 $('export-preview').textContent='Loading preview…';
 try{const response=await fetch(url);if(!response.ok)throw Error('Preview unavailable. Try downloading the file.');const text=await response.text();if(request===exportRequest)$('export-preview').textContent=text;}
 catch(e){if(request===exportRequest)$('export-preview').textContent=e.message;}
}
$('export-format').onchange=setExport;$('reader-timestamps').onchange=setExport;$('reader-speakers').onchange=setExport;
$('review-only').onchange=()=>{if(state.editing){$('review-only').checked=false;return;}renderSegments();};
$('copy').onclick=async()=>{try{await navigator.clipboard.writeText(state.transcript.segments.map(s=>`[${stamp(s.start)}] ${s.speaker?speakerName(s)+': ':''}${s.text}`).join('\n\n'));$('copy').textContent='Copied';setTimeout(()=>$('copy').textContent='Copy with timestamps',1500);}catch{$('reader-notice').textContent='Clipboard unavailable. Use Download to save the transcript.';}};
function closeReader(){if(state.editing&&!confirm('Discard your unsaved edit?'))return;$('audio').pause();$('reader').close();state.editing=false;}
$('close-reader').onclick=closeReader;$('reader').addEventListener('cancel',e=>{e.preventDefault();closeReader();});
$('delete-audio').onclick=async()=>{if(!confirm('Delete retained audio now? Your transcript stays saved.'))return;try{await api(`/api/jobs/${state.reader.id}/audio`,{},'DELETE');await refresh();await openReader(state.jobs.find(j=>j.id===state.reader.id));}catch(e){$('reader-notice').textContent=e.message;}};
$('delete-lesson').onclick=async()=>{if(!confirm('Delete this lesson, its transcript, edits, and audio? This cannot be undone.'))return;try{await api(`/api/jobs/${state.reader.id}`,{},'DELETE');$('audio').pause();$('reader').close();await refresh();}catch(e){$('reader-notice').textContent=e.message;}};
$('reprocess').onclick=async()=>{if(!confirm('Download and transcribe this lesson again? Your existing transcript and edits will be preserved as a separate version.'))return;try{await api(`/api/jobs/${state.reader.id}/reprocess`,{});$('reader-notice').textContent='New version queued. This transcript remains saved.';await refresh();}catch(e){$('reader-notice').textContent=e.message;}};
(async()=>{try{await loadHealth();await refresh();}catch(e){notice(e.message,true);}})();
let polling=false;setInterval(async()=>{if(polling)return;polling=true;try{await refresh();await loadHealth();}catch(e){notice('Connection interrupted. Retrying automatically.',true);}finally{polling=false;}},4000);

$('resume-all-button').onclick=async()=>{try{const r=await api('/api/queue/resume-all',{});notice(r.resumed+' lessons queued to resume.');await loadHealth();await refresh();}catch(e){notice(e.message,true);}};
$('decode-mode').onchange=async()=>{try{await api('/api/settings/decode',{mode:$('decode-mode').value});notice('Decoding mode saved for subsequent speech processing.');}catch(e){notice(e.message,true);}};
$('download-default-model').onclick=()=>downloadModel('large-v3-turbo-q5_0');
