'use strict';
const $=id=>document.getElementById(id);
let selectedJobs=new Set();
let state={imports:[],jobs:[],health:null,preview:[],reader:null,transcript:null,editing:false};
const active=['queued','downloading','normalizing','transcribing','speakers','verifying'];
const finished=['completed','needs_review'];
const statusNames={queued:'Queued',downloading:'Downloading',normalizing:'Preparing audio',transcribing:'Transcribing',speakers:'Separating speakers',verifying:'Checking coverage',completed:'Ready',needs_review:'Ready · review notices',failed:'Needs attention',paused:'Paused',interrupted:'Interrupted',cancelled:'Cancelled'};
function el(tag,text='',cls=''){const n=document.createElement(tag);n.textContent=text;if(cls)n.className=cls;return n;}
function stamp(seconds){if(seconds==null)return 'Unknown';const n=Math.floor(seconds);return [Math.floor(n/3600),Math.floor(n/60)%60,n%60].map(x=>String(x).padStart(2,'0')).join(':');}
let noticeTimer,libraryMutationVersion=0;
function notice(text,error=false){
 clearTimeout(noticeTimer);const box=$('notice');box.hidden=false;box.className=error?'error':'';
 const message=el('span',text),dismiss=el('button','×','notice-dismiss');dismiss.type='button';dismiss.setAttribute('aria-label','Dismiss notification');
 const close=()=>{clearTimeout(noticeTimer);box.hidden=true;};dismiss.onclick=close;box.replaceChildren(message,dismiss);
 box.onmouseenter=()=>clearTimeout(noticeTimer);box.onfocusin=()=>clearTimeout(noticeTimer);
 const schedule=()=>{if(!error)noticeTimer=setTimeout(close,5000);};box.onmouseleave=schedule;box.onfocusout=schedule;schedule();
}
async function api(path,body,method='POST'){const r=await fetch(path,body===undefined?{}:{method,headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});if(!r.ok){let msg;try{msg=(await r.json()).detail;}catch{msg=r.statusText;}const error=Error(typeof msg==='string'?msg:msg?.message||JSON.stringify(msg));error.detail=msg;throw error;}const data=await r.json();if(body!==undefined&&method!=='GET')libraryMutationVersion++;return data;}
function action(label,fn,cls='secondary'){const b=el('button',label,cls);b.addEventListener('click',async()=>{b.disabled=true;try{await fn();}catch(e){if($('reader').open){$('reader-notice').textContent=e.message;$('reader-notice').className='error';}else notice(e.message,true);}finally{b.disabled=false;}});return b;}
function renderJobs(){return window.renderLibrary?.();}
async function refresh(){try{const query=$('search').value.trim();state.jobs=await api('/api/jobs'+(query?'?q='+encodeURIComponent(query):''));const ids=new Set(state.jobs.map(j=>j.id));selectedJobs=new Set([...selectedJobs].filter(id=>ids.has(id)));$('selection-count').textContent=selectedJobs.size+' selected';await renderJobs();}catch(e){notice('Cannot reach Lesson Scribe. Open the app from Applications to restart it.',true);}}
const modelMeta={
 'large-v3-turbo-q5_0':{label:'Turbo · large-v3-turbo-q5_0',short:'large-v3-turbo-q5_0 (574 MB)'},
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
 const language=$('language').value;if($('language').options.length<2)$('language').replaceChildren(...Object.entries(h.languages).sort(([a,an],[b,bn])=>a==='auto'?-1:b==='auto'?1:an.localeCompare(bn)).map(([code,name])=>new Option(name,code)));$('language').value=language;
 for(const o of $('model').options){const meta=modelMeta[o.value]||{label:o.value};const installed=!!h.models[o.value];o.disabled=!installed;o.textContent=meta.label+(installed?'':' (not installed)');}
 if(!modelInitialized||!h.models[$('model').value]){const preferred=localStorage.getItem('lesson-model');const best=[preferred,'small',...modelOrder].find(k=>h.models[k]);if(best)$('model').value=best;modelInitialized=true;}
 const md=h.model_download||{};
 if(lastDownloadActive&&!md.active){
  if(md.error)notice(md.error,true);
  else if(lastDownloadModel&&h.models[lastDownloadModel]){notice(`${lastDownloadModel} is installed. Select it before starting a lesson if you want to use it.`);}
 }
 lastDownloadActive=!!md.active;lastDownloadModel=md.model||lastDownloadModel;
 $('turbo-cta').hidden=!!h.models['large-v3-turbo-q5_0']||!!md.active;
 $('download-default-model').disabled=!!md.active;
 if(!$('model-list').contains(document.activeElement)){
 $('model-list').replaceChildren();
 for(const m of modelOrder){
  const meta=modelMeta[m];
  if(h.models[m]){const pill=el('span',`✓ ${meta.short} installed`,'pill');$('model-list').append(pill);}
  else{const b=action(`Download ${meta.short}`,()=>downloadModel(m),'secondary');b.disabled=!!md.active;$('model-list').append(b);}
 }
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
 if(!window.settingsDirty)$('decode-mode').value=h.decode_mode||'fast';
 if(h.maintenance){$('queue-banner').hidden=false;$('queue-banner').textContent='Queue paused temporarily while Lesson Scribe installs an update and restarts.';}
 else if(h.queue_paused){$('queue-banner').hidden=false;$('queue-banner').textContent='The processing queue is paused. Click "Resume queue" to continue queued lessons.';}
 else{$('queue-banner').hidden=true;$('queue-banner').textContent='';}
}
$('preview-button').onclick=async()=>{const b=$('preview-button');b.disabled=true;$('selection-actions').hidden=true;$('preview-list').hidden=true;$('preview-list').replaceChildren();$('preview-message').textContent='Looking up your lessons…';try{const links=window.sourceLinks?window.sourceLinks():$('links').value.split('\n').map(x=>x.trim()).filter(Boolean);if(!links.length)throw Error('Paste a video or playlist link first.');const r=await api('/api/preview',{links});state.preview=r.videos;state.imports=r.imports||[];$('preview-message').textContent=[`${r.videos.length} lessons found.`,...r.errors].join('\n');for(const v of r.videos){const label=el('label','','preview-row'),check=document.createElement('input');check.type='checkbox';check.checked=true;check.value=v.video;check.setAttribute('aria-label','Select '+v.title);check.onchange=()=>window.updateSelectionCount?.();label.append(check,el('span',v.title+(v.duration?' · '+stamp(v.duration):'')));$('preview-list').append(label);}$('select-all').checked=true;$('preview-list').hidden=!r.videos.length;$('selection-actions').hidden=!r.videos.length;window.updateSelectionCount?.();}catch(e){$('preview-message').textContent=e.message;}finally{b.disabled=false;}};
$('select-all').onchange=()=>{$('preview-list').querySelectorAll('input').forEach(c=>c.checked=$('select-all').checked);window.updateSelectionCount?.();};
$('start-button').onclick=async()=>{const b=$('start-button');b.disabled=true;try{const selected=new Set([...$('preview-list').querySelectorAll('input:checked')].map(x=>x.value));if(!selected.size)throw Error('Select at least one lesson.');const r=await api('/api/jobs',{videos:state.preview.filter(v=>selected.has(v.video)),collection:window.destinationFolder?.()||'My lessons',model:$('model').value,language:$('language').value,speaker_mode:$('speaker-mode').value,glossary:$('job-glossary').value.trim()||null,imports:state.imports});notice(r.added ? `${r.added} lesson${r.added===1?'':'s'} added. Follow progress below.` : 'These lessons are already in your library with the same settings.');await window.afterEnqueue?.();await refresh();window.navigate?.('library');}catch(e){if(!await window.handleTrashConflict?.(e))notice(e.message,true);}finally{b.disabled=false;}};
$('queue-button').onclick=async()=>{try{await api('/api/queue',{paused:!state.health.queue_paused});await loadHealth();await refresh();}catch(e){notice(e.message,true);}};
$('status-filter').onchange=renderJobs;
let searchTimer;$('search').oninput=()=>{clearTimeout(searchTimer);searchTimer=setTimeout(refresh,250);};
function renderReport(){const target=$('report');target.replaceChildren();const report=state.transcript.report;if(!report){target.append(el('p','This older transcript has no measured completion report. Its saved timestamps are available; create a fresh transcript to measure coverage and generate subtitle end times.','report-warning'));return;}
 const d=document.createElement('details');d.open=true;d.append(el('summary',report.all_audio_processed?'All audio intervals processed · view checks':'Processing coverage · view checks'));
 const grid=el('div','','report-grid');for(const [label,value] of [['Source duration',stamp(report.source_duration)],['Downloaded audio',stamp(report.downloaded_duration)],['Audio processed',stamp(report.processed_seconds)],['Last recognized speech',stamp(report.last_speech_end)]]){const cell=el('div');cell.append(el('strong',value),el('small',label));grid.append(cell);}d.append(grid,el('p',`Download duration: ${report.download_check}. Decoded duration: ${report.decode_check}. ${report.processed_percent}% of measured audio submitted successfully to transcription. This is not an accuracy score.`,'report-summary'));
 if(report.unprocessed_intervals?.length){d.append(el('p','Unprocessed intervals: '+report.unprocessed_intervals.map(x=>stamp(x.start)+'–'+stamp(x.end)).join(', '),'report-warning'));}
 if(report.warnings.length){const ul=el('ul','','report-warning');for(const w of report.warnings)ul.append(el('li',w));d.append(ul);}target.append(d);}
function speakerName(s){return s.speaker?(state.transcript.speaker_names[s.speaker]||s.speaker):'Speaker not assigned';}
async function openReader(job){if(state.editing&&!confirm('Discard your unsaved edit?'))return;state.reader=job;state.transcript=await api(`/api/jobs/${job.id}/text`);state.editing=false;$('reader-title').textContent=job.title;$('reader-notice').textContent='';$('reader-notice').className='';$('segment-search').value='';$('youtube-link').hidden=job.source_kind==='local';$('reprocess').hidden=job.source_kind==='local';$('youtube-link').href=`https://www.youtube.com/watch?v=${job.video}`;
 const audio=$('audio');audio.pause();if(job.audio_available){audio.src=`/api/jobs/${job.id}/audio`;audio.hidden=false;$('audio-note').textContent='Audio retained until '+new Date(job.audio_expires*1000).toLocaleString()+'. Click any timestamp to listen.';}else{audio.removeAttribute('src');audio.load();audio.hidden=true;$('audio-note').textContent='Audio is not retained. Use the original source if available.';}
 $('review-only').checked=false;$('quality-notice').textContent=job.quality_notice||'';if(window.prepareSectionReader)window.prepareSectionReader();$('delete-audio').hidden=!job.audio_available;renderReport();renderSpeakers();renderSegments();window.readerOpened?.();setExport();window.showReaderPage?window.showReaderPage(job.id):$('reader').showModal();}
function renderSpeakers(){$('speaker-names').replaceChildren();const labels=[...new Set(state.transcript.segments.map(s=>s.speaker).filter(Boolean))];for(const label of labels){const name=state.transcript.speaker_names[label]||label;const b=action(name+' · rename',async()=>{if(state.editing)throw Error('Save or cancel your edit before renaming a speaker.');const value=prompt('Name for '+label,name);if(!value||value===name)return;const r=await api(`/api/jobs/${state.reader.id}/speakers/${encodeURIComponent(label)}`,{revision:state.transcript.revision,name:value},'PATCH');state.transcript.revision=r.revision;state.transcript.speaker_names[label]=value;renderSpeakers();renderSegments();setExport();},'speaker-name');$('speaker-names').append(b);}}
function seek(seconds){if(state.reader.audio_available){$('audio').currentTime=seconds;$('audio').play().catch(()=>{});}else if(state.reader.source_kind==='local')$('reader-notice').textContent='Retained audio has expired. Upload the original file again to listen.';else window.open(`https://www.youtube.com/watch?v=${state.reader.video}&t=${Math.floor(seconds)}s`,'_blank','noopener,noreferrer');}
function renderSegments(){const query=$('segment-search').value.toLocaleLowerCase();$('segments').replaceChildren();state.editing=false;state.transcript.segments.forEach((s,index)=>{if(query&&!s.text.toLocaleLowerCase().includes(query))return;if($('review-only').checked&&!s.review_suggested)return;const row=el('div','','segment');row.dataset.index=index;const time=action(stamp(s.start),()=>seek(s.start),'time-button');time.setAttribute('aria-label','Play from '+stamp(s.start));const content=el('div');content.append(el('span',speakerName(s)+(s.speaker_review?' · check speaker':''),'speaker-tag'),el('p',s.text));if(s.review_suggested)content.append(el('span',s.encoding_review?'Review suggested · repaired text encoding':'Review suggested · low recognition confidence','report-warning'));const edit=action('Edit',()=>editSegment(row,content,s,index),'edit-button');row.append(time,content,edit);$('segments').append(row);});if(state.transcript.segments.length&&!$('segments').children.length)$('segments').append(el('p','No passages match this filter. Clear the search or review filter.','hint'));if(!state.transcript.segments.length)$('segments').append(el('p','No speech was recognized. Review the retained audio before reprocessing.','report-warning'));}
function editSegment(row,content,s,index){if(state.editing){$('reader-notice').textContent='Save or cancel your current edit first.';return;}state.editing=true;$('reader-notice').textContent='Unsaved changes';content.replaceChildren();content.className='edit-fields';const text=document.createElement('textarea');text.value=s.text;text.setAttribute('aria-label','Transcript text');const speaker=document.createElement('input');speaker.value=s.speaker||'';speaker.placeholder='Speaker 1, Speaker 2, or leave blank';speaker.setAttribute('aria-label','Speaker label');const buttons=el('div','','actions');buttons.append(action('Save changes',async()=>{const r=await api(`/api/jobs/${state.reader.id}/segments/${index}`,{revision:state.transcript.revision,text:text.value,speaker:speaker.value||null},'PATCH');state.transcript.revision=r.revision;s.text=text.value;s.speaker=speaker.value.trim()||null;state.editing=false;$('reader-notice').textContent='Saved';renderSpeakers();renderSegments();setExport();}),action('Cancel',()=>{state.editing=false;$('reader-notice').textContent='Edit cancelled';renderSegments();}));content.append(text,speaker,buttons);text.focus();}
$('segment-search').oninput=()=>{if(state.editing){$('reader-notice').textContent='Save or cancel your edit before filtering.';return;}renderSegments();};
$('audio').ontimeupdate=()=>{const t=$('audio').currentTime;for(const row of $('segments').children){const s=state.transcript?.segments[Number(row.dataset.index)];if(s)row.classList.toggle('playing',s.start<=t&&s.end!=null&&t<s.end);}};
$('audio').onerror=()=>{if($('reader').open&&$('audio').getAttribute('src')){$('audio-note').textContent='Audio could not be loaded. It may have expired. Use the original video link or reopen this transcript.';}};
let exportRequest=0;
async function setExport(){
 if(window.exportPreviewAllowed&&!window.exportPreviewAllowed()){window.updateExportLink?.();return;}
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
function closeReader(){if(state.editing&&!confirm('Discard your unsaved edit?'))return;$('audio').pause();$('reader').close();state.editing=false;window.navigate?.('library');}
$('close-reader').onclick=closeReader;$('reader').addEventListener('cancel',e=>{e.preventDefault();closeReader();});
$('delete-audio').onclick=async()=>{if(!confirm('Delete retained audio now? Your transcript stays saved.'))return;try{await api(`/api/jobs/${state.reader.id}/audio`,{},'DELETE');await refresh();await openReader(state.jobs.find(j=>j.id===state.reader.id));}catch(e){$('reader-notice').textContent=e.message;}};
$('delete-lesson').onclick=async()=>{if(!confirm('Delete this lesson, its transcript, edits, and audio? This cannot be undone.'))return;try{await api(`/api/jobs/${state.reader.id}`,{},'DELETE');$('audio').pause();$('reader').close();window.navigate?.('library');await refresh();}catch(e){$('reader-notice').textContent=e.message;}};
$('reprocess').onclick=async()=>{if(!confirm('Download and transcribe this lesson again? Your existing transcript and edits will be preserved as a separate version.'))return;try{await api(`/api/jobs/${state.reader.id}/reprocess`,{});$('reader-notice').textContent='New version queued. This transcript remains saved.';await refresh();}catch(e){$('reader-notice').textContent=e.message;}};
(async()=>{try{await loadHealth();await refresh();}catch(e){notice(e.message,true);}})();
let polling=false;setInterval(async()=>{if(polling)return;polling=true;try{await refresh();await loadHealth();}catch(e){notice('Connection interrupted. Retrying automatically.',true);}finally{polling=false;}},4000);

$('resume-all-button').onclick=async()=>{try{const r=await api('/api/queue/resume-all',{});notice(r.resumed+' lessons queued to resume.');await loadHealth();await refresh();}catch(e){notice(e.message,true);}};
$('decode-mode').onchange=async()=>{try{await api('/api/settings/decode',{mode:$('decode-mode').value});notice('Decoding mode saved for subsequent speech processing.');}catch(e){notice(e.message,true);}};
$('download-default-model').onclick=()=>downloadModel('large-v3-turbo-q5_0');
