'use strict';
(()=>{
 const node=id=>document.getElementById(id);
 let token='',busy=false,previousPhase='',initialVersion=null;
 const active=new Set(['uploading','requested','preparing','waiting','installing','restarting','rolling_back']);
 async function refreshUpdate(){
  if(busy)return;
  try{
   const response=await fetch('/api/updates');if(!response.ok)throw Error('Update status unavailable');
   const s=await response.json();token=s.token;
   if(initialVersion===null)initialVersion=s.installed_version;
   if(initialVersion!==s.installed_version){location.reload();return;}
   node('update-version').textContent='Installed version: '+s.installed_version;
   node('update-status').textContent=s.message||'Choose an update ZIP downloaded from your trusted Lesson Scribe release.';
   if(s.advice)node('update-status').textContent+=' '+s.advice;
   if(active.has(s.phase))node('update-status').textContent+=' Last update status: '+Math.floor((s.phase_age_seconds||0)/60)+' min ago.';
   node('update-notes').textContent=s.notes?`Version ${s.version}\n${s.notes}`:'';
   node('update-file').disabled=!s.enabled||active.has(s.phase)||s.phase==='staged';
   node('install-update').hidden=s.phase!=='staged';
   node('cancel-update').hidden=!['staged','requested','preparing','waiting'].includes(s.phase);
   node('update-activity').hidden=!active.has(s.phase);
   if(previousPhase!==s.phase && s.phase==='complete'){
    // Also reload if the browser tab was opened during the restart window.
    const marker='lesson-scribe-update-'+s.id;
    if(!sessionStorage.getItem(marker)){sessionStorage.setItem(marker,'1');location.reload();return;}
   }
   previousPhase=s.phase;
  }catch(e){node('update-status').textContent='Waiting for Lesson Scribe to reconnect. This page will check again automatically.';}
 }
 async function send(path,body){
  busy=true;
  try{
   if(path==='stage'){await new Promise((resolve,reject)=>{const x=new XMLHttpRequest();x.open('POST','/api/updates/stage');x.setRequestHeader('X-Update-Token',token);x.setRequestHeader('Content-Type','application/zip');x.timeout=180000;x.upload.onprogress=e=>{if(e.lengthComputable)node('update-status').textContent=e.loaded===e.total?'Upload complete. Validating package…':`Uploading update: ${Math.floor(100*e.loaded/e.total)}%`;};x.onerror=()=>reject(Error('Upload connection failed. Select the ZIP again.'));x.ontimeout=()=>reject(Error('Upload timed out. Refresh to check status before retrying.'));x.onload=()=>{if(x.status>=200&&x.status<300)resolve();else{let message='Package validation failed.';try{message=JSON.parse(x.responseText).detail||message;}catch{}reject(Error(message));}};x.send(body);});return;}
   const r=await fetch('/api/updates/'+path,{method:'POST',headers:{'X-Update-Token':token,'Content-Type':body?'application/zip':'application/json'},body:body||'{}'});
   if(!r.ok){let error;try{error=(await r.json()).detail;}catch{error='Update request failed.';}throw Error(error);}
  }catch(e){node('update-status').textContent=e.message;throw e;}
  finally{busy=false;}
 }
 node('update-file').addEventListener('change',async e=>{
  const file=e.target.files[0];if(!file)return;
  if(file.size>32*1024*1024){node('update-status').textContent='Choose an update ZIP smaller than 32 MB.';e.target.value='';return;}
  node('update-status').textContent='Uploading and checking update…';node('update-file').disabled=true;
  try{await send('stage',file);await refreshUpdate();}catch{}finally{e.target.value='';}
 });
 node('install-update').addEventListener('click',async()=>{node('install-update').disabled=true;try{await send('install');await refreshUpdate();}catch{}finally{node('install-update').disabled=false;}});
 node('cancel-update').addEventListener('click',async()=>{try{await send('cancel');await refreshUpdate();}catch{}});
 refreshUpdate();setInterval(refreshUpdate,2000);
})();
