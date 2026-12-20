/* Experimental orchestration UI. Durable identity and authority belong to the host. */
(function(root){
 'use strict';
 const defaults={preset:'balanced',max_turns:1000,max_tokens:2000000,max_cost_micros:10000000,max_seconds:86400,max_output_tokens:8192,max_input_bytes:262144,cost_per_turn_micros:100000,include_graphics:true,create_patch:true,allow_partial:false,enrich:true,provider:'',model:'',strict_cost:true};
 const fresh=()=>({mode:'assisted',plan:null,operation_id:'',run_id:''});
 const clone=value=>JSON.parse(JSON.stringify(value));
 const hex=value=>typeof value==='string'&&/^[a-f0-9]{32}$/.test(value);
 function createClient(api,pid){
  if(!hex(pid))throw new TypeError('Invalid project identity');
  const base='/api/v1/projects/'+pid+'/automation';
  return Object.freeze({configuration:()=>api.request(base+'/config'),preflight:plan=>api.request(base+'/preflight',{method:'POST',json:{plan}}),runs:()=>api.request(base+'/runs'),read:id=>api.request(base+'/runs/'+checked(id)),start:(plan,id,approved)=>{if(approved!==true)throw new Error('Explicit plan approval required');return api.request(base+'/runs',{method:'POST',json:{plan,operation_id:checked(id),confirm_cost:true}});},control:(run,action,operation)=>{
   if(!['pause','stop','resume'].includes(action))throw new TypeError('Invalid control');
   const rid=checked(run.id);checked(operation);
   return (async()=>{let accepted=run,nonce=operation;
    for(let attempt=0;attempt<3;attempt++){
     try{return await api.request(base+'/runs/'+rid+'/control',{method:'POST',json:{action,expected_revision:accepted.revision,operation_id:nonce}});}
     catch(error){
      if(error.status!==409||error.uncertain||action==='resume'||attempt===2)throw error;
      const latest=await api.request(base+'/runs/'+rid);
      if(latest?.run?.id!==rid||latest.run.project_id!==pid||!Number.isSafeInteger(latest.run.revision))throw new Error('Invalid control snapshot');
      accepted=latest.run;
      if(!['running','pausing','stopping'].includes(accepted.state))return {success:true,run:accepted};
      nonce=checked(api.operationId());
     }
    }
   })();
  }});
 }
 function checked(id){if(!hex(id))throw new TypeError('Invalid operation identity');return id;}
 // Only offer the signed-in project's own completed release. Never follow an arbitrary URL from a receipt.
 function patchDownload(pid,run){
  const patch=run?.result?.patch;
  if(!hex(pid)||run?.project_id!==pid||!['completed','completed_with_issues'].includes(run.state)||!hex(patch?.operation_id))return null;
  const path='/api/v1/projects/'+pid+'/game-patches/'+patch.operation_id+'/download';
  return patch.download_url===path?path:null;
 }
 if(typeof module!=='undefined'&&module.exports){module.exports={createClient,defaults,fresh,patchDownload};return;}
 const doc=root.document,t=(key,values)=>root.I18N?.t('automation.'+key,values)||key;
 let wizard=fresh(),dialog,client=null,project='',selected=null,run=null,timer=null,generation=0,busy=false,startIntent=null;
 const controlIntents=new Map();
 let planBlocked=false,readVersion=0;
 const q=selector=>dialog?.querySelector(selector);
 const id=()=>root.scriptNekoApi.operationId();
 const money=value=>new Intl.NumberFormat(root.I18N?.getLang()||'en',{style:'currency',currency:'USD',maximumFractionDigits:4}).format(value/1000000);
 function node(tag,text,className){const n=doc.createElement(tag);if(text!==undefined)n.textContent=text;if(className)n.className=className;return n;}
 function currentProject(){try{return JSON.parse(doc.getElementById('scriptneko-editor-bootstrap')?.textContent||'{}').PROJECT_ID||new URLSearchParams(root.location.search).get('project_id')||'';}catch{return'';}}
 function notice(text,error=false){
  const target=q('[data-automation-status]');
  if(!target)return;
  const actions=q(!q('[data-automation-create]').hidden?'[data-automation-create] .sn-automation-actions':'[data-automation-detail] .sn-automation-actions');
  if(actions&&actions.previousElementSibling!==target)actions.before(target);
  target.textContent=text;target.dataset.error=String(error);
  if(text)(actions||target).scrollIntoView({block:'nearest'});
 }
 function fields(container,plan){
  if(!container)return;
  if(!container.childElementCount)container.append(doc.getElementById('project-automation-plan-fields').content.cloneNode(true));
  for(const input of container.querySelectorAll('[data-plan]')){
   const key=input.dataset.plan,value=plan[key];if(input.type==='checkbox')input.checked=!!value;else input.value=String(key.endsWith('_micros')?value/1000000:value??'');
  }
  paintPreset(container);root.I18N?.apply?.(undefined,container);
 }
 function readPlan(container,provider){
  const plan=clone(defaults);plan.provider=provider||'';
  for(const input of container.querySelectorAll('[data-plan]')){
   const key=input.dataset.plan;
   if(input.type==='checkbox')plan[key]=input.checked;
   else if(input.type==='number'){if(!input.checkValidity())throw new Error(t('invalidLimits'));plan[key]=key.endsWith('_micros')?Math.round(Number(input.value)*1000000):Number(input.value);}
   else plan[key]=input.value;
  }
  return plan;
 }
 function paintPreset(container){const target=container.querySelector('[data-preset-help]');if(target)target.textContent=t('preset.'+(container.querySelector('[data-plan=preset]')?.value||'balanced'));}
 function wizardDraft(){
  const container=doc.querySelector('[data-wizard-automation-plan]');
  if(container&&wizard.mode==='madman')wizard.plan=readPlan(container,doc.getElementById('np-engine')?.value||'');
  return clone(wizard);
 }
 function restoreWizard(value){wizard=value?clone(value):fresh();renderWizard();}
 function renderWizard(mode){
  const ai=mode?mode==='ai':doc.getElementById('np-mode-ai')?.checked;
  const choice=doc.querySelector('[data-wizard-automation-choice]');if(choice)choice.hidden=!ai;
  for(const input of doc.querySelectorAll('[name=np-ai-mode]'))input.checked=input.value===wizard.mode;
  const container=doc.querySelector('[data-wizard-automation-plan]');if(container){container.hidden=!(ai&&wizard.mode==='madman');if(!container.childElementCount)fields(container,wizard.plan||defaults);}
  const consent=doc.querySelector('[data-wizard-automation-consent]');if(consent)consent.hidden=!(ai&&wizard.mode==='madman');
 }
 async function startWizard(projectRow){
  if(wizard.mode!=='madman')return null;
  const consent=doc.querySelector('[data-wizard-automation-consent] input');if(!consent?.checked)throw new Error(t('approvalRequired'));
  const desired=wizardDraft().plan,api=createClient(root.scriptNekoApi,projectRow.id);
  if(wizard.run_id)return api.read(wizard.run_id);
  if(!wizard.operation_id){wizard.operation_id=id();await root.saveWizardDraft();}
  const inspection=await api.preflight(desired);
  if(inspection.blockers?.length)throw new Error(blockersText(inspection.blockers));
  const result=await api.start(desired,wizard.operation_id,true);wizard.run_id=result.run.id;
  await root.saveWizardDraft();return result;
 }
 function blockersText(rows){return[t('blocked'),...rows.map(row=>{const key='blocker.'+row.code,value=t(key);return value==='automation.'+key?row.code:value;})].join('\n');}
 function lock(value){
  busy=value;
  dialog?.querySelectorAll('[data-automation-start],[data-automation-preflight],[data-automation-control],[data-automation-new]').forEach(el=>{
   el.disabled=value||(el.hasAttribute('data-automation-start')&&(planBlocked||!q('[data-automation-consent]').checked));
  });
 }
 function display(data){
  run=data.run;selected=run.id;q('[data-automation-cost-mode]').hidden=run.plan.strict_cost;
  q('[data-automation-detail]').hidden=false;q('[data-automation-create]').hidden=true;
  const number=new Intl.NumberFormat(root.I18N?.getLang()||'en');
  q('[data-automation-tokens]').textContent=number.format(run.tokens_used+run.tokens_reserved);
  q('[data-automation-max-tokens]').textContent=number.format(run.plan.max_tokens);
  q('[data-automation-progress]').textContent=run.steps_done+' / '+run.steps_total;
  q('[data-automation-calls]').textContent=run.turns_used+' / '+run.plan.max_turns;
  q('[data-automation-cost]').textContent=money(run.cost_committed_micros)+' / '+money(run.cost_reserved_micros);
  q('[data-automation-remaining]').textContent=money(Math.max(0,run.plan.max_cost_micros-run.cost_committed_micros-run.cost_reserved_micros));
  q('[data-automation-bar]').value=run.steps_total?100*run.steps_done/run.steps_total:0;
  q('[data-automation-state]').textContent=t('state.'+run.state);
  const spent=run.state==='stopped'&&run.error_code==='budget';
  const actions={
   pause:['running'],
   stop:['running','pausing','paused','budget_exhausted','needs_input'],
   resume:spent?[]:['paused','stopped','needs_input']
  };
  for(const button of dialog.querySelectorAll('[data-automation-control]')){
   button.hidden=!actions[button.dataset.automationControl].includes(run.state);
   button.disabled=busy;
  }
  const path=patchDownload(project,run),download=q('[data-automation-download]');
  if(path)download.setAttribute('href',path);
  else download.removeAttribute('href');
  q('[data-automation-release]').hidden=!path;
  const help=q('[data-automation-guidance]');
  const limit=run.state==='budget_exhausted';
  help.dataset.warning=String(limit||!!run.error_code);
  help.textContent=limit?(run.turns_used>=run.plan.max_turns?t('callLimit',{used:run.turns_used,max:run.plan.max_turns}):t('otherLimit')):
    spent?t('stoppedLimit'):run.state==='stopped'?t('stoppedHelp'):run.error_code?t('reportIssue'):
    ['paused','running','pausing'].includes(run.state)?t('holdHelp'):'';
  help.hidden=!help.textContent;
  const list=q('[data-automation-steps]');list.replaceChildren();
  const scope=q('[data-automation-step-scope]');scope.hidden=!data.steps_truncated;
  scope.textContent=root.I18N.t('editor.preview')+' · '+(data.steps||[]).length+' / '+run.steps_total;
  for(const step of data.steps||[]){
   const state=['paused','stopped','budget_exhausted'].includes(run.state)&&['running','waiting','dispatching'].includes(step.state)?run.state:step.state;
   const row=node('li');row.dataset.state=state;
   row.append(node('span',t('stage.'+step.stage)),node('span',t('state.'+state)));list.append(row);
  }
  const issues=(data.steps||[]).filter(row=>row.error_code);
  q('[data-automation-summary]').textContent=t('stagesSummary',{done:run.steps_done,total:run.steps_total,issues:issues.length})+
    (run.state==='completed'?' '+t('doneSummary'):'');
  q('[data-automation-result]').textContent=JSON.stringify({error:run.error_code,result:run.result,steps_truncated:!!data.steps_truncated,issues:issues.map(row=>({stage:row.stage,error:row.error_code,result:row.result}))},null,2);
 }
 async function history(owner=generation,version=readVersion){
  const rows=await client.runs();if(owner!==generation||version!==readVersion||!dialog.open)return;
  const list=q('[data-automation-runs]');list.replaceChildren();
  for(const summary of rows.runs||[]){
   const item=summary.id===selected&&run?.id===selected?run:summary;
   const button=node('button',undefined,'sn-automation-run');button.type='button';
   button.setAttribute('aria-pressed',String(item.id===selected));
   const label=node('strong',t('state.'+item.state));label.dataset.i18n='automation.state.'+item.state;
   button.append(label,node('small',item.id.slice(0,8)+' · '+item.steps_done+'/'+item.steps_total));
   button.onclick=()=>loadRun(item.id);list.append(button);
  }
  if(!list.childElementCount){const empty=node('p',t('empty'));empty.dataset.i18n='automation.empty';list.append(empty);}
 }
 async function loadRun(rid){
  const owner=generation,version=++readVersion;
  try{
   const data=await client.read(rid);
   if(owner!==generation||version!==readVersion||!dialog.open)return;
   if(selected!==rid){notice('');q('[data-automation-detail] details').open=false;}
   display(data);await history(owner,version);
  }catch(error){if(owner===generation&&version===readVersion)notice(error.message,true);}
 }
 function poll(){clearTimeout(timer);if(!dialog?.open)return;timer=setTimeout(async()=>{if(!doc.hidden&&selected&&!busy)await loadRun(selected);poll();},2000);}
 async function open(pid=currentProject(),rid=null){
  if(!dialog||!hex(pid))return;
  const owner=++generation;project=pid;client=createClient(root.scriptNekoApi,pid);planBlocked=false;q('[data-automation-consent]').checked=false;selected=rid;run=null;startIntent=null;notice('');lock(true);
  q('[data-automation-detail] details').open=false;
  if(!dialog.open)dialog.showModal();q('[data-automation-detail]').hidden=true;q('[data-automation-create]').hidden=false;
  try{const config=await client.configuration();if(owner!==generation)return;
   const select=q('[data-automation-provider]');select.replaceChildren();for(const row of config.providers||[]){const opt=node('option',row.name||row.id);opt.value=row.id;select.append(opt);}
   fields(q('[data-automation-plan]'),config.defaults||defaults);await history();if(rid)await loadRun(rid);poll();
  }catch(error){notice(error.message,true);}finally{if(owner===generation)lock(false);}
 }
 function mount(){
  dialog=doc.getElementById('project-automation-dialog');if(!dialog)return;
  dialog.querySelector('[data-automation-close]').onclick=()=>dialog.close();dialog.addEventListener('close',()=>{generation++;clearTimeout(timer);});
  doc.querySelectorAll('[data-automation-open]').forEach(button=>button.onclick=()=>open());
  doc.querySelectorAll('[name=np-ai-mode]').forEach(input=>input.addEventListener('change',async()=>{wizard.mode=input.value;wizard.operation_id='';wizard.run_id='';renderWizard();root.updateWizardUI?.();await root.saveWizardDraft?.();}));
  doc.addEventListener('change',event=>{const container=event.target.closest('[data-automation-plan],[data-wizard-automation-plan]');if(!container)return;paintPreset(container);if(event.target.closest('[data-wizard-automation-plan]')){wizard.operation_id='';wizard.run_id='';void root.saveWizardDraft?.();}});
  const create=q('[data-automation-create]');
  create.addEventListener('input',event=>{
   if(!event.target.matches('[data-automation-consent]')){notice('');planBlocked=false;}
   lock(busy);
  });
  q('[data-automation-new]').onclick=()=>{
   ++readVersion;
   const previous=run?.plan;
   selected=null;run=null;startIntent=null;planBlocked=false;
   if(previous){
    fields(q('[data-automation-plan]'),previous);
    if(previous.provider)q('[data-automation-provider]').value=previous.provider;
   }
   q('[data-automation-consent]').checked=false;
   create.hidden=false;
   q('[data-automation-detail]').hidden=true;notice('');lock(false);
   dialog.querySelectorAll('.sn-automation-run').forEach(button=>button.setAttribute('aria-pressed','false'));
  };
  q('[data-automation-preflight]').onclick=async()=>{lock(true);try{const data=await client.preflight(readPlan(q('[data-automation-plan]'),q('[data-automation-provider]').value));planBlocked=!!data.blockers?.length;notice(data.blockers?.length?blockersText(data.blockers):t('ready'),!!data.blockers?.length);}catch(error){notice(error.message,true);}finally{lock(false);}};
  q('[data-automation-create]').onsubmit=async event=>{event.preventDefault();if(busy||planBlocked)return;notice('');lock(true);try{if(!q('[data-automation-consent]').checked)throw new Error(t('approvalRequired'));const plan=readPlan(q('[data-automation-plan]'),q('[data-automation-provider]').value);const fingerprint=JSON.stringify(plan);if(!startIntent||startIntent.fingerprint!==fingerprint)startIntent={fingerprint,id:id()};const data=await client.start(plan,startIntent.id,true);await loadRun(data.run.id);poll();}catch(error){notice(error.current?.blockers?blockersText(error.current.blockers):error.message,true);}finally{lock(false);}};
  dialog.querySelectorAll('[data-automation-control]').forEach(button=>button.onclick=async()=>{if(busy||!run)return;notice('');lock(true);try{const action=button.dataset.automationControl,key=run.id+':'+run.revision+':'+action;if(!controlIntents.has(key))controlIntents.set(key,id());await client.control(run,action,controlIntents.get(key));await loadRun(run.id);}catch(error){notice(error.message,true);}finally{lock(false);}});
  renderWizard();doc.addEventListener('i18n:changed',()=>{doc.querySelectorAll('[data-preset-help]').forEach(target=>paintPreset(target.parentElement));if(run&&dialog.open)void loadRun(run.id);});
 }
 root.ScriptNekoAutomation=Object.freeze({open,wizardDraft,restoreWizard,renderWizard,startWizard,isWizardMadman:()=>wizard.mode==='madman'});
 if(doc.readyState==='loading')doc.addEventListener('DOMContentLoaded',mount,{once:true});else mount();
})(globalThis);
