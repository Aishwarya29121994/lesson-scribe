'use strict';
let libraryPolling=false,sectionPoll=0;
function feedback(id,error){$(id).textContent=error.message||String(error);}
$('select-visible').onclick=()=>{document.querySelectorAll('#jobs .lesson').forEach(n=>selectedJobs.add(n.dataset.job));$('selection-count').textContent=selectedJobs.size+' selected';renderJobs();};
$('clear-selected').onclick=()=>{selectedJobs.clear();$('selection-count').textContent='0 selected';renderJobs();};
function renderPlaylists(playlists){
 const target=$('playlist-list');const expanded=new Set([...target.querySelectorAll('details[open]')].map(d=>d.dataset.playlist));target.replaceChildren();if(!playlists.length)target.append(el('p','New playlist imports appear here. All saved lessons remain in your library.','hint'));
 const selected=$('notes-scope').value;$('notes-scope').replaceChildren(new Option('Selected lessons','selected'),new Option('All finished lessons','all'),...playlists.map(p=>new Option('Playlist: '+p.title,'playlist:'+p.id)));$('notes-scope').value=selected||'selected';
 for(const p of playlists){const card=el('article','','lesson');card.append(el('h3',p.title),el('p',`${p.finished} of ${p.total} selected lessons ready · ${p.counts.failed} failed · ${p.counts.queued} queued · ${p.counts.paused+p.counts.interrupted} paused/interrupted · ${Object.keys(p.counts).filter(k=>['downloading','normalizing','transcribing','speakers','verifying'].includes(k)).reduce((n,k)=>n+p.counts[k],0)} processing`));
 const progress=document.createElement('progress');progress.max=Math.max(1,p.total);progress.value=p.finished;progress.setAttribute('aria-label','Playlist completed lessons');card.append(progress);
 card.append(action('Retry failed',async()=>{const r=await api(`/api/playlists/${p.id}/retry-failed`,{});notice(r.retried+' failed lessons queued.');await refresh();await refreshLibrary();}));
 const details=document.createElement('details');details.dataset.playlist=p.id;details.open=expanded.has(p.id);details.append(el('summary','Lessons and skipped entries'));
 for(const j of p.lessons){const row=el('div','','playlist-row');row.append(el('span',j.title+' · '+(statusNames[j.status]||j.status)));if(['failed','paused','interrupted','cancelled'].includes(j.status))row.append(action(j.status==='failed'?'Retry':'Resume',async()=>{await api(`/api/jobs/${j.id}/retry`,{});await refresh();}));if(active.includes(j.status))row.append(action('Pause',async()=>{await api(`/api/jobs/${j.id}/pause`,{});await refresh();}));if(finished.includes(j.status))row.append(action('Read',()=>openReader(state.jobs.find(x=>x.id===j.id))));details.append(row);}
 for(const skipped of p.skipped)details.append(el('p',(skipped.title||'Unavailable entry')+' · skipped: '+(skipped.reason||'Unavailable'),'hint'));card.append(details);target.append(card);
 }
}
async function notesRequest(zipped){
 const scope=$('notes-scope').value;const body={fmt:$('notes-format').value,timestamps:$('notes-timestamps').checked,speakers:$('notes-speakers').checked,zipped};
 if(scope==='selected'){if(!selectedJobs.size)throw Error('Select at least one finished lesson in the library.');body.ids=[...selectedJobs];}
 else if(scope.startsWith('playlist:'))body.playlist=scope.slice(9);
 const r=await fetch('/api/notes/export',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
 if(!r.ok){let msg;try{msg=(await r.json()).detail;}catch{msg='Export failed.';}throw Error(msg);}return r;
}
$('notes-preview-button').onclick=async()=>{try{$('notes-preview').textContent=await(await notesRequest(false)).text();}catch(e){feedback('notes-preview',e);}};
async function downloadNotes(zipped){try{const r=await notesRequest(zipped),blob=await r.blob(),url=URL.createObjectURL(blob),a=document.createElement('a');a.href=url;a.download='lesson-notes.'+(zipped?'zip':$('notes-format').value);document.body.append(a);a.click();a.remove();setTimeout(()=>URL.revokeObjectURL(url),1000);}catch(e){feedback('notes-preview',e);}}
$('notes-download').onclick=()=>downloadNotes(false);$('notes-zip').onclick=()=>downloadNotes(true);
$('notifications-enabled').onchange=async()=>{try{await api('/api/notifications',{enabled:$('notifications-enabled').checked});$('notification-feedback').textContent=$('notifications-enabled').checked?'Mac notifications enabled. Use the test button to check delivery.':'Mac notifications disabled; activity stays available here.';}catch(e){feedback('notification-feedback',e);}};
$('test-notification').onclick=async()=>{try{const r=await api('/api/notifications/test',{});$('notification-feedback').textContent=r.message;}catch(e){feedback('notification-feedback',e);}};
$('refresh-diagnostics').onclick=async()=>{try{const d=await api('/api/troubleshooting');$('diagnostics-preview').textContent=JSON.stringify(d,null,2);}catch(e){feedback('diagnostics-preview',e);}};
$('compatibility-file').onchange=async e=>{const file=e.target.files[0];if(!file)return;try{if(file.size>256*1024)throw Error('Report must be smaller than 256 KB.');const r=await fetch('/api/private-course/report',{method:'POST',headers:{'Content-Type':'application/json'},body:await file.text()});const d=await r.json();if(!r.ok)throw Error(d.detail);$('compatibility-result').textContent=d.status.replaceAll('_',' ')+'\n'+d.explanation+'\nObserved hosts: '+d.hosts.join(', ')+'\nSignals: '+(d.signals.join(', ')||'None observed')+'\nFull extraction is not yet supported.';}catch(e){feedback('compatibility-result',e);}finally{e.target.value='';}};
window.prepareSectionReader=()=>{
 for(const id of ['section-first','section-last'])$(id).replaceChildren(...state.transcript.segments.map((s,i)=>new Option(`${i+1} · ${stamp(s.start)} · ${s.text.slice(0,55)}`,String(i))));
 $('section-model').replaceChildren(...[...$('model').options].map(o=>{const n=new Option(o.textContent,o.value);n.disabled=o.disabled;return n;}));$('section-model').value=state.reader.model;
 $('section-language').replaceChildren(...[...$('language').options].map(o=>new Option(o.textContent,o.value)));$('section-language').value=state.reader.language;
 $('section-glossary').value='';$('section-redownload').checked=false;$('section-proposals').replaceChildren();refreshSections();
};
$('request-section').onclick=async()=>{try{if(state.editing)throw Error('Save or cancel your current edit first.');await api(`/api/jobs/${state.reader.id}/sections`,{first:Number($('section-first').value),last:Number($('section-last').value),model:$('section-model').value,language:$('section-language').value,glossary:$('section-glossary').value.trim()||null,redownload:$('section-redownload').checked});$('reader-notice').textContent='Section queued. Your original text stays unchanged until you accept the proposal.';await refreshSections();}catch(e){feedback('reader-notice',e);}};
async function refreshSections(){
 if(!state.reader)return;const jid=state.reader.id;const request=++sectionPoll;
 try{const data=await api(`/api/jobs/${jid}/sections`);if(!state.reader||!$('reader').open||state.reader.id!==jid||request!==sectionPoll)return;
 const target=$('section-proposals');target.replaceChildren();
 for(const proposal of data.proposals){const card=el('article','','section-proposal');card.append(el('h4',`${stamp(proposal.spec.start)}–${stamp(proposal.spec.end)} · ${statusNames[proposal.status]||proposal.status}`));
 if(proposal.error)card.append(el('p',proposal.error,'error'));if(proposal.quality_notice)card.append(el('p',proposal.quality_notice,'hint'));
 const columns=el('div','','proposal-columns');for(const [title,segments] of [['Original',proposal.spec.original],['Proposal',proposal.segments]]){const col=el('div');col.append(el('strong',title),el('p',segments.map(s=>s.text).join('\n')));columns.append(col);}card.append(columns);
 const history=data.history.find(h=>h.proposal===proposal.id);
 if(finished.includes(proposal.status)&&!history)card.append(action('Accept proposal',async()=>{if(state.editing)throw Error('Save or cancel your edit first.');await api(`/api/jobs/${jid}/sections/${proposal.id}/accept`,{revision:state.transcript.revision});await openReader(state.jobs.find(j=>j.id===jid));}));
 if(history&&!history.undone)card.append(action('Undo accepted proposal',async()=>{if(state.editing)throw Error('Save or cancel your edit first.');await api(`/api/jobs/${jid}/sections/${history.id}/undo`,{revision:state.transcript.revision});await openReader(state.jobs.find(j=>j.id===jid));}));
 if(active.includes(proposal.status))card.append(action('Pause',async()=>{await api(`/api/jobs/${proposal.id}/pause`,{});await refreshSections();}),action('Cancel',async()=>{await api(`/api/jobs/${proposal.id}/cancel`,{});await refreshSections();}));
 if(['failed','paused','interrupted','cancelled'].includes(proposal.status))card.append(action('Retry / resume',async()=>{await api(`/api/jobs/${proposal.id}/retry`,{});await refreshSections();}));
 target.append(card);}
 }catch(e){feedback('reader-notice',e);}
}
async function refreshLibrary(){
 if(libraryPolling)return;libraryPolling=true;
 try{const [playlists,activity,diagnostics]=await Promise.all([api('/api/playlists'),api('/api/activity'),api('/api/troubleshooting')]);renderPlaylists(playlists);
 if(document.activeElement!==$('notifications-enabled'))$('notifications-enabled').checked=activity.enabled;
 $('activity-list').replaceChildren(...activity.events.map(e=>el('p',new Date(e.created*1000).toLocaleString()+' · '+e.message+' · '+e.delivery)));
 if(!activity.events.length)$('activity-list').append(el('p','Completion and failure events appear here.','hint'));
 $('troubleshooting-jobs').replaceChildren(...diagnostics.jobs.filter(j=>active.includes(j.status)||j.status==='failed').map(j=>{const card=el('div','','playlist-row');const lesson=state.jobs.find(x=>x.id===j.id);card.append(el('span',(lesson?.title||'Section task')+' · '+(statusNames[j.status]||j.status)+(j.help?' · '+j.help:'')));if(j.heartbeat_at)card.append(el('span','Worker update '+new Date(j.heartbeat_at*1000).toLocaleTimeString(),'hint'));if(j.status==='failed')card.append(action('Retry',async()=>{await api(`/api/jobs/${j.id}/retry`,{});await refresh();}));else card.append(action('Pause',async()=>{await api(`/api/jobs/${j.id}/pause`,{});await refresh();}));return card;}));
 if($('reader').open&&!state.editing)await refreshSections();
 }catch(e){/* Main status and update panels handle connection interruptions. */}finally{libraryPolling=false;}
}
refreshLibrary();setInterval(refreshLibrary,5000);

for(const id of ['notes-format','notes-timestamps','notes-speakers','notes-scope'])$(id).addEventListener('change',()=>{$('notes-preview').textContent='Options changed. Click Preview combined file to see the updated export.';});
