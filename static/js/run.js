(() => {
 const monitor=document.getElementById('run-monitor');
 if(!monitor)return;
 const statuses=new Set(['QUEUED','RUNNING','PENDING','PASSED','FAILED','SKIPPED','ABORTED','ERROR','INTERRUPTED','UNSTABLE','UNKNOWN']);
 const terminal=new Set(['PASSED','FAILED','ABORTED','ERROR','INTERRUPTED','UNSTABLE']);
 let busy=false,timer=null,last=monitor.dataset.status;
 function badge(value){const v=statuses.has(value)?value:'UNKNOWN';const node=document.createElement('span');node.className='status status-'+v.toLowerCase();const dot=document.createElement('span');dot.className='status-dot';node.append(dot,document.createTextNode(v[0]+v.slice(1).toLowerCase()));return node;}
 function set(id,value){document.getElementById(id).textContent=value??'—'}
 async function poll(){
  if(busy)return;busy=true;
  try{
   const response=await fetch(monitor.dataset.url,{credentials:'same-origin',cache:'no-store'});
   if(!response.ok)throw Error('Unable to refresh; sign in again if session has expired.');
   const data=await response.json();document.getElementById('run-status').replaceChildren(badge(data.status));
   set('build-number',data.build_number==null?'—':'#'+data.build_number);set('test-count',data.total_tests);set('failed-count',data.failed_tests);
   set('commit-sha',data.commit_sha||'Not reported');set('run-error-text',data.error||'');document.getElementById('run-error').classList.toggle('hidden',!data.error);
   const log=document.getElementById('build-log');const bottom=log.scrollHeight-log.scrollTop-log.clientHeight<70;
   log.textContent=data.log||'Waiting for build output…';if(bottom)log.scrollTop=log.scrollHeight;
   for(const stage of data.stages){const row=document.querySelector('[data-stage="'+Number(stage.ordinal)+'"]');if(!row)continue;row.querySelector('.stage-state').replaceChildren(badge(stage.status));row.querySelector('.stage-detail').textContent=stage.detail||'Waiting for execution';row.querySelector('.stage-orb').className='stage-orb status-'+(statuses.has(stage.status)?stage.status.toLowerCase():'unknown');}
   if(data.deployed_url){try{const u=new URL(data.deployed_url);if(['http:','https:'].includes(u.protocol)&&!u.username&&!u.password){const a=document.createElement('a');a.href=u.href;a.textContent=u.href;a.target='_blank';a.rel='noopener';document.getElementById('deploy-url').replaceChildren(a)}}catch{}}
   if(terminal.has(data.status)){set('poll-status','Completed');set('monitor-caption','Terminal pipeline record');if(timer){clearInterval(timer);timer=null;}if(!terminal.has(last)){location.reload();}}
   else set('poll-status','Live updates');
   last=data.status;
  }catch(err){set('poll-status',err.message);}
  finally{busy=false;}
 }
 document.getElementById('refresh-run').addEventListener('click',poll);
 if(!terminal.has(last)){timer=setInterval(poll,2000);poll();}
})();
