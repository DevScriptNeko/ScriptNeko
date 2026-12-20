'use strict';
const {test,expect,projectTab}=require('./editor_ui_public.cjs');
const {installTransport}=require('./editor_ui_transport.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
const prompts={dialogues:'Synthetic review',graphics:'Synthetic review'};
const settings={enabled:true,preset:'full_localization',roles:Object.fromEntries(['translator','proofreader','lore','coordinator'].map(role=>[role,{enabled:true,provider:'fixture',model:'fixture-model',prompts}])),max_rounds:2,max_calls:8,token_budget:60000};
async function setup(page,{member=false,lang='en',runs=0}={}){
 await installTransport(page);await page.addInitScript(lang=>localStorage.setItem('gtr_lang',lang),lang);
 await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
 expect((await page.request.get(origin+'/__fixture_login?user=1',{maxRedirects:0})).status()).toBe(302);
 await page.goto(origin+'/editor/Fixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());
 if(member){await page.evaluate(()=>scriptNekoApi.request('/api/v1/projects/'+scriptNekoTestHTTP.config().PROJECT_ID+'/members/2',{method:'PUT',responseType:'empty'}));expect((await page.request.get(origin+'/__fixture_login?user=2',{maxRedirects:0})).status()).toBe(302);await page.goto(origin+'/editor/Fixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());}
 const {projectId,file}=await page.evaluate(async()=>{const projectId=scriptNekoTestHTTP.config().PROJECT_ID;return {projectId,file:(await scriptNekoApi.request('/api/v1/projects/'+projectId+'/files')).files.find(item=>item.document_id&&!item.missing)};});
 const state={runs:[],mutations:[],reads:[],documentId:file.document_id};
 const realRun=index=>({id:String(index+1).repeat(32),kind:'dialogues',document_id:file.document_id,entry_keys:['54.660'],state:'completed',revision:1,calls_used:1,settings,tokens_used:100,tokens_reserved:0,usage_known:true,created_at:1000,updated_at:1001});
 state.runs=Array.from({length:runs},(_,index)=>realRun(index));state.realRun=realRun;
 await page.route('**/api/v1/projects/'+projectId+'/ai-team/**',async route=>{
  const request=route.request(),url=new URL(request.url()),part=url.pathname.split('/ai-team/')[1];
  if(request.method()!=='GET'){state.mutations.push({part,method:request.method()});await route.fulfill({status:500,contentType:'application/json',body:JSON.stringify({success:false})});return;}
  state.reads.push(part);let value;
  if(part==='config')value={success:true,project_id:projectId,revision:'a'.repeat(64),settings,presets:['fast_translation','review_existing','full_localization'].map(id=>({id,settings:{...settings,preset:id}})),providers:[{id:'fixture',name:'Synthetic provider',model_editable:true}],can_configure:!member,can_start:!member};
  else if(part==='runs')value={success:true,items:state.runs,total:state.runs.length,limit:10,offset:0};
  else if(part.startsWith('runs/'))value={success:true,run:state.runs.find(run=>part.endsWith(run.id)),entries:[],proposals:[],attempts:[]};
  else throw Error('Unexpected read: '+part);
  await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(value)});
 });
 await projectTab(page,'translator');await page.locator('#ai-team-tab').click();await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');if(runs||member)await expect(page.locator('#ai-team-status')).toHaveText('');
 return {state,file,projectId};
}
async function samples(page,projectId,file){
 const value=await page.evaluate(path=>scriptNekoApi.request(path),'/api/v1/projects/'+projectId+'/documents/'+file.document_id+'/entries?limit=12&offset=0');
 expect(value.success).toBe(true);
 const visible=value.dialogues.filter(entry=>entry.source_text.trim()),translated=visible.filter(entry=>entry.target_text.trim());
 return {value,entries:[...translated,...visible.filter(entry=>!entry.target_text.trim())].slice(0,3)};
}
async function verifyStageIcons(page,vertical) {
 const timeline=page.locator('#ai-team-timeline');
 await expect(timeline.locator('.sn-ai-avatar[aria-hidden=true] svg')).toHaveCount(5);
 const layout=await timeline.evaluate(list=>{
  const icons=[...list.querySelectorAll('.sn-ai-avatar')];
  const drawings=icons.map(icon=>[...icon.querySelectorAll('path')].map(p=>p.getAttribute('d')).join(' '));
  const rects=icons.map(icon=>icon.getBoundingClientRect());
  return {
   roles:icons.map(icon=>icon.dataset.aiRole),unique:new Set(drawings).size,
   columns:new Set(rects.map(box=>Math.round(box.left))).size,
   rows:new Set(rects.map(box=>Math.round(box.top))).size,
   clipped:[list,...list.querySelectorAll('li > span, li > small')].some(el=>el.scrollWidth>el.clientWidth+1),
   readable:icons.every(icon=>icon.querySelector('svg').getBoundingClientRect().width>=28)
  };
 });
 expect(layout).toEqual({roles:['translator','proofreader','lore','coordinator','qa'],unique:5,
                         columns:vertical?1:5,rows:vertical?5:1,clipped:false,readable:true});
}
async function assertActualPreview(page,file,entries){
 await expect(page.locator('[data-team-demo-run]')).toHaveCount(8);
 await expect(page.locator('[data-team-demo-run]').first()).toContainText(file.file_key);
 await expect(page.locator('#ai-team-run-scope-items [data-team-scope-entry]')).toHaveCount(entries.length);
 await expect(page.locator('#ai-team-proposals [data-team-proposal]')).toHaveCount(entries.length?1:0);
 for(const [index,entry]of entries.entries()){
  const card=page.locator('#ai-team-proposals [data-team-proposal]');
  await expect(card).toContainText(entry.unit_id);
  if(entry.speaker)await expect(card).toContainText(entry.speaker);
  await expect(card.locator('.sn-ai-team-proposal-columns textarea').nth(0)).toHaveValue(entry.source_text);
  await expect(card.locator('.sn-ai-team-proposal-columns textarea').nth(1)).toHaveValue(entry.target_text);
  await expect(card.locator('[data-proposal-target]')).toHaveValue(entry.target_text);
  await expect(card.locator('[data-proposal-target]')).toHaveAttribute('readonly','');
  if(index<entries.length-1)await page.locator('#ai-team-proposal-next').click();
 }
 for(let index=1;index<entries.length;index++)await page.locator('#ai-team-proposal-prev').click();
}
for(const width of [1280,390])test('simulated history uses actual dialogues and remains isolated, localized and inert at '+width+'px',async({page},testInfo)=>{
 await page.setViewportSize({width,height:900});const errors=[];page.on('pageerror',error=>errors.push(error.message));
 const {state,file,projectId}=await setup(page,{lang:width===390?'pl':'en',runs:1});const actual=await samples(page,projectId,file);
 await expect(page.locator('[data-team-run]')).toHaveCount(1);await expect(page.locator('[data-team-demo-run]')).toHaveCount(0);
 await page.locator('#ai-team-document').selectOption(file.document_id);await expect(page.locator('#ai-team-entries')).toHaveAttribute('aria-busy','false');await page.locator('#ai-team-select-page').check();await page.locator('#ai-team-confirm-cost').check();await expect(page.locator('#ai-team-start')).toBeEnabled();
 await page.locator('#ai-team-demo-toggle').click();await expect(page.locator('#ai-team-demo-preview')).toBeVisible();
 await assertActualPreview(page,file,actual.entries);await expect(page.locator('[data-team-run]')).toHaveCount(0);await expect(page.locator('#ai-team-confirm-cost')).not.toBeChecked();
 await expect(page.locator('#ai-team-start')).toBeDisabled();await expect(page.locator('#ai-team-config-fields')).toHaveAttribute('disabled','');await expect(page.locator('#ai-team-enabled')).toBeDisabled();await expect(page.locator('#ai-team-config-save')).toBeDisabled();await expect(page.locator('#ai-team-retry')).toBeDisabled();
 await expect(page.locator('#ai-team-timeline')).toContainText(width===390?'Koordynator AI':'AI coordinator');
 await verifyStageIcons(page,width===390);
 await expect(page.locator('#ai-team-shared-model')).toContainText('demo-model');
 await expect(page.locator('#ai-team-timeline .sn-ai-stage-info')).toHaveCount(0);
 await expect(page.locator('[data-team-action]')).toHaveCount(0);
 await expect(page.locator('[data-proposal-target]').first()).toHaveAttribute('readonly','');
 const states=await page.locator('#ai-team-runs tr[data-state]').evaluateAll(rows=>rows.map(row=>row.dataset.state));expect(states).toEqual(['completed','completed','running','paused','failed','uncertain','cancelled','imported']);
 for(const [index]of states.entries()){await page.locator('[data-team-demo-run]').nth(index).click();await expect(page.locator('#ai-team-review')).toBeVisible();await expect(page.locator('[data-team-action]')).toHaveCount(0);await expect(page.locator('#ai-team-run-controls button')).toHaveCount(0);await expect(page.locator('#ai-team-run-scope-items [data-team-scope-entry]')).toHaveCount(actual.entries.length);if(['running','paused','failed','uncertain'].includes(states[index])){await expect(page.locator('#ai-team-proposals .sn-ai-team-proposal-columns textarea').nth(0)).toHaveValue(actual.entries[0].source_text);await expect(page.locator('#ai-team-proposal-page')).toHaveText('1 / '+actual.entries.length);}}
 await page.locator('[data-team-demo-run]').first().click();
 await page.locator('.sn-ai-team-technical > summary').click();await page.locator('.sn-ai-team-attempt > summary').first().click();await expect(page.locator('#ai-team-attempts')).toContainText(width===390?'FIKCYJNA WYMIANA':'SYNTHETIC EXCHANGE');
 // Directly dispatched events must be inert even if disabled DOM controls are bypassed.
 await page.evaluate(()=>{const p=document.getElementById('ai-team-workspace');for(const action of ['accept','reject','task','pause','resume','cancel']){const button=document.createElement('button');button.dataset.teamAction=action;button.dataset.teamId='1'.repeat(32);p.append(button);button.dispatchEvent(new MouseEvent('click',{bubbles:true}));button.remove();}for(const id of ['ai-team-start','ai-team-retry'])document.getElementById(id).dispatchEvent(new MouseEvent('click',{bubbles:true}));document.getElementById('ai-team-config-form').dispatchEvent(new Event('submit',{bubbles:true,cancelable:true}));});
 expect(state.mutations).toEqual([]);expect(state.reads.some(read=>read.includes('demo-'))).toBe(false);
 for(const theme of ['light','dark']){await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await page.locator('#ai-team-runs').screenshot({path:testInfo.outputPath('example-runs-'+theme+'-'+width+'.png')});await page.locator('#ai-team-review').screenshot({path:testInfo.outputPath('example-details-'+theme+'-'+width+'.png')});}
 await page.locator('#ai-team-demo-return').click();await expect(page.locator('#ai-team-demo-preview')).toBeHidden();await expect(page.locator('[data-team-run]')).toHaveCount(1);await expect(page.locator('[data-team-demo-run]')).toHaveCount(0);await expect(page.locator('#ai-team-confirm-cost')).not.toBeChecked();
 expect(state.mutations).toEqual([]);expect(errors).toEqual([]);
});
test('new real runs supersede an open demo without dispatching any command',async({page})=>{
 const {state}=await setup(page);await page.locator('#ai-team-demo-toggle').click();await expect(page.locator('[data-team-demo-run]')).toHaveCount(8);
 state.runs=[state.realRun(0)];await page.locator('#ai-team-refresh').click();await expect(page.locator('#ai-team-demo-preview')).toBeHidden();await expect(page.locator('[data-team-run]')).toHaveCount(1);await expect(page.locator('#ai-team-status')).toContainText('New project runs are available');expect(state.mutations).toEqual([]);
});

test('empty history stays real after refresh, reopening and a fresh page load',async({page})=>{
 const sampleReads=[];page.on('request',request=>{const url=new URL(request.url());if(url.pathname.endsWith('/entries')&&url.searchParams.get('limit')==='12')sampleReads.push(url.pathname);});
 const {state}=await setup(page,{lang:'pl'});
 await expect(page.locator('#ai-team-demo-preview')).toBeHidden();
 await expect(page.locator('[data-team-demo-run]')).toHaveCount(0);
 await expect(page.locator('[data-team-run]')).toHaveCount(0);
 await expect(page.locator('#ai-team-runs-count')).toHaveText('0');
 await expect(page.locator('#ai-team-enabled')).toBeEnabled();
 await page.locator('#ai-team-refresh').click();await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');
 await expect(page.locator('[data-team-demo-run]')).toHaveCount(0);
 await page.locator('#ai-team-files-tab').click();await page.locator('#ai-team-tab').click();
 await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');
 await expect(page.locator('#ai-team-demo-preview')).toBeHidden();
 await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await projectTab(page,'translator');await page.locator('#ai-team-tab').click();
 await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');
 await expect(page.locator('#ai-team-demo-preview')).toBeHidden();await expect(page.locator('[data-team-demo-run]')).toHaveCount(0);await expect(page.locator('#ai-team-enabled')).toBeEnabled();
 expect(sampleReads).toEqual([]);
 expect(state.mutations).toEqual([]);expect(state.reads.some(read=>read.includes('demo-'))).toBe(false);
});
test('members cannot enter the administrative UI preview through forged events',async({page})=>{
 const {state}=await setup(page,{member:true});await expect(page.locator('#ai-team-demo-toggle')).toBeHidden();await page.evaluate(()=>document.getElementById('ai-team-demo-toggle').dispatchEvent(new MouseEvent('click',{bubbles:true})));await expect(page.locator('#ai-team-demo-preview')).toBeHidden();await expect(page.locator('[data-team-demo-run]')).toHaveCount(0);expect(state.mutations).toEqual([]);
});

function sampleQuery(projectId){return url=>url.pathname.startsWith('/api/v1/projects/'+projectId+'/documents/')&&url.pathname.endsWith('/entries')&&url.searchParams.get('limit')==='12'&&url.searchParams.get('offset')==='0';}
test('actual character names and dialogue keys accompany source text without fabricated corrections',async({page})=>{
 const {state,file,projectId}=await setup(page,{runs:1});const actual=await samples(page,projectId,file);
 const entries=actual.entries.map((entry,index)=>({...entry,speaker:index?'Karen':'Setsuna',unit_id:'real-key-'+(index+1)}));
 await page.route(sampleQuery(projectId),route=>route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({...actual.value,dialogues:entries})}));
 await page.locator('#ai-team-demo-toggle').click();await assertActualPreview(page,file,entries);
 expect(state.mutations).toEqual([]);
});
test('returning to real history while sample reads are pending cannot reopen the preview',async({page})=>{
 const {state,file,projectId}=await setup(page,{runs:1});const actual=await samples(page,projectId,file);
 let release,started;const pending=new Promise(resolve=>{release=resolve;}),requested=new Promise(resolve=>{started=resolve;});
 await page.route(sampleQuery(projectId),async route=>{started();await pending;try{await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(actual.value)});}catch(error){if(!/closed|cancel|abort|handled/i.test(String(error)))throw error;}});
 try{
  await page.locator('#ai-team-demo-toggle').click();await requested;
  await expect(page.locator('#ai-team-demo-return')).toBeEnabled();await page.locator('#ai-team-demo-return').click();
  await expect(page.locator('#ai-team-demo-preview')).toBeHidden();release();
  await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');await page.locator('#ai-team-refresh').click();await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');
  await expect(page.locator('[data-team-run]')).toHaveCount(1);await expect(page.locator('[data-team-demo-run]')).toHaveCount(0);await expect(page.locator('#ai-team-demo-preview')).toBeHidden();
  expect(state.mutations).toEqual([]);
 }finally{release();}
});
for(const status of [500,403])test('a '+status+' sample read shows no fabricated sources and can be retried after authorization recovers',async({page})=>{
 const {state,file,projectId}=await setup(page,{runs:1});const actual=await samples(page,projectId,file),match=sampleQuery(projectId);
 await page.route(match,route=>route.fulfill({status,contentType:'application/json',body:JSON.stringify({success:false,error:'Sample read unavailable',code:status===403?'forbidden':'unavailable'})}));
 await page.locator('#ai-team-demo-toggle').click();await expect(page.locator('#ai-team-demo-error')).toContainText('Could not load the preview.');await expect(page.locator('#ai-team-status')).toHaveText('');
 await expect(page.locator('.sn-ai-team-heading')).toHaveCount(0);await expect(page.locator('#ai-team-refresh')).toHaveAttribute('aria-label','Refresh');await expect(page.locator('#ai-team-refresh')).toHaveText('');await expect(page.locator('#ai-team-refresh svg')).toHaveCount(1);
 await expect(page.locator('[data-team-demo-run]')).toHaveCount(0);await expect(page.locator('#ai-team-proposals [data-team-proposal]')).toHaveCount(0);await expect(page.locator('#ai-team-start')).toBeDisabled();
 await expect(page.locator('#ai-team-demo-retry')).toBeEnabled();await page.unroute(match);
 await page.locator('#ai-team-demo-retry').click();await assertActualPreview(page,file,actual.entries);await expect(page.locator('#ai-team-demo-error')).toBeHidden();await expect(page.locator('#ai-team-status')).toHaveText('');expect(state.mutations).toEqual([]);
});
test('documents with no dialogue entries show an empty preview instead of invented content',async({page})=>{
 const {state,file,projectId}=await setup(page,{runs:1});const actual=await samples(page,projectId,file);
 await page.route(sampleQuery(projectId),route=>route.fulfill({status:200,contentType:'application/json',body:JSON.stringify({...actual.value,dialogues:[],total:0})}));
 await page.locator('#ai-team-demo-toggle').click();await expect(page.locator('#ai-team-status')).toHaveText('No dialogues are available for the preview. Add project files or select another file.');
 await expect(page.locator('[data-team-demo-run]')).toHaveCount(0);await expect(page.locator('#ai-team-proposals [data-team-proposal]')).toHaveCount(0);await expect(page.locator('#ai-team-start')).toBeDisabled();expect(state.mutations).toEqual([]);
});
test('window live hints refresh visible team history and ignore foreign, malformed or inactive hints',async({page})=>{
 const {state,projectId}=await setup(page,{runs:1}),clock=new Date();await page.clock.install({time:clock});await page.clock.pauseAt(new Date(clock.getTime()+100));
 const hint=detail=>page.evaluate(detail=>window.dispatchEvent(new CustomEvent('ai-team:changed',{detail})),detail);
 const initial=state.reads.length;state.runs.push(state.realRun(1));
 await hint({project_id:'foreign-project',run_id:state.runs[1].id});await hint({project_id:projectId,run_id:'invalid-run'});await page.clock.runFor(400);
 expect(state.reads).toHaveLength(initial);await expect(page.locator('[data-team-run]')).toHaveCount(1);
 await hint({project_id:projectId,run_id:state.runs[1].id});await page.clock.runFor(399);expect(state.reads).toHaveLength(initial);
 await page.clock.runFor(1);await expect(page.locator('[data-team-run]')).toHaveCount(2);await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');
 await page.locator('#ai-team-files-tab').click();const inactive=state.reads.length;state.runs.push(state.realRun(2));
 await hint({project_id:projectId,run_id:state.runs[2].id});await page.clock.runFor(400);expect(state.reads).toHaveLength(inactive);expect(state.mutations).toEqual([]);
 await page.clock.resume();
});
