'use strict';
/* Isolated application + synthetic AI-team transport. No model/API calls. */
const {test,expect,projectTab}=require('./editor_ui_public.cjs');
const {installTransport}=require('./editor_ui_transport.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20414';
const runId='a'.repeat(32),proposalId='b'.repeat(32),clone=value=>JSON.parse(JSON.stringify(value));
const prompts={dialogues:'Review dialogue faithfully.',graphics:'Review image localization faithfully.'};
const defaults=()=>({enabled:false,preset:'review_existing',max_rounds:2,max_calls:6,token_budget:20000,
 roles:Object.fromEntries(['translator','proofreader','lore','coordinator'].map(role=>[role,{enabled:role==='proofreader',provider:'',model:'',prompts:clone(prompts)}]))});

async function setup(page,{user=1,language='en',theme='dark'}={}) {
 await installTransport(page);
 await page.addInitScript(({language,theme})=>{localStorage.setItem('gtr_lang',language);localStorage.setItem('gtr_theme',theme);},{language,theme});
 await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
 expect((await page.request.get(origin+'/__fixture_login?user=1',{maxRedirects:0})).status()).toBe(302);
 await page.goto(origin+'/editor/Fixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());
 if(user!==1){await page.evaluate(user=>scriptNekoApi.request('/api/v1/projects/'+scriptNekoTestHTTP.config().PROJECT_ID+'/members/'+user,{method:'PUT',responseType:'empty'}),user);
  expect((await page.request.get(origin+'/__fixture_login?user='+user,{maxRedirects:0})).status()).toBe(302);
  await page.goto(origin+'/editor/Fixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());}
 const canonical=await page.evaluate(async()=>{const projectId=scriptNekoTestHTTP.config().PROJECT_ID;
  const files=await scriptNekoApi.request('/api/v1/projects/'+projectId+'/files'),file=files.files.find(item=>item.document_id&&!item.missing);
  const result=await scriptNekoApi.request('/api/v1/projects/'+projectId+'/documents/'+file.document_id+'/entries?limit=50&offset=0');
  return {projectId,file,entries:result.dialogues};});
 const state={commands:[],reads:[],runs:[],entries:[],proposals:[],attempts:[],stopAtBudget:false,
  configuration:{success:true,project_id:canonical.projectId,revision:'c'.repeat(64),settings:defaults(),
   presets:['fast_translation','review_existing','full_localization'].map(id=>({id,settings:{...defaults(),preset:id}})),
   providers:[{id:'fixture',name:'Synthetic provider',model_editable:true,model_default:'fixture-model'}],can_configure:user===1,can_start:user===1}};
 await page.route('**/api/v1/projects/'+canonical.projectId+'/ai-team/**',async route=>{
  const request=route.request(),path=new URL(request.url()).pathname.split('/ai-team/')[1],method=request.method();let result;
  if(method==='GET')state.reads.push(path);else state.commands.push({path,method,body:request.postDataJSON()});
  if(path==='config'&&method==='GET')result=state.configuration;
  else if(path==='config'&&method==='PATCH'){
   state.configuration.settings=clone(request.postDataJSON().settings);state.configuration.revision='e'.repeat(64);result=state.configuration;
  }else if(path==='runs'&&method==='GET')result={success:true,items:state.runs,total:state.runs.length,limit:10,offset:0};
  else if(path==='runs'&&method==='POST'){
   const body=request.postDataJSON();expect(body.confirm_cost).toBe(true);
   const settings=clone(state.configuration.settings);
   // Mirror the published frozen run/detail DTO: source order and complete
   // selected entry identities, with attempt bodies loaded separately on demand.
   state.entries=canonical.entries.filter(entry=>body.entry_ids.includes(entry.id)).map(entry=>({
    id:entry.id,unit_id:entry.unit_id,speaker:entry.speaker??null,source_text:entry.source_text,target_text:entry.target_text??'',revision:entry.revision}));
   const entry=state.entries[0];
   expect(state.entries).toHaveLength(body.entry_ids.length);
   state.runs=[{id:runId,kind:'dialogues',state:'awaiting_review',revision:1,document_id:canonical.file.document_id,entry_keys:state.entries.map(entry=>entry.unit_id),item_count:state.entries.length,
    settings,roles:{proofreader:{provider:'fixture',model:'fixture-model'},coordinator:{provider:'fixture',model:settings.roles.coordinator.model}},
    calls_used:2,tokens_used:75,tokens_reserved:0,usage_known:true,created_at:1000,updated_at:1002}];
   state.proposals=[{id:proposalId,run_id:runId,kind:'dialogues',entry_id:entry.id,document_id:canonical.file.document_id,unit_id:entry.unit_id,speaker:entry.speaker,source_text:entry.source_text,
    target_before:entry.target_text,proposed_text:'Coordinator-approved wording',rationale:'The earlier proofreader candidate was reviewed against game context.',diagnostics:[],
    state:'pending',revision:0,base_revision:entry.revision,role:'coordinator',current_entry_revision:entry.revision,current_text:entry.target_text,stale:false,execution:null,can_accept:true,can_decide:true}];
   state.attempts=[{id:'d'.repeat(32),role:'proofreader',round:1,number:1,state:'received',request:{system:'Synthetic proofreading contract',user:'Original passage'},response:'Earlier proofreader candidate',usage_tokens:25,results:[],started_at:1000,finished_at:1001},
    {id:'f'.repeat(32),role:'coordinator',round:1,number:1,state:'received',request:{system:'Synthetic coordinator contract',user:'Prior role: proofreader\nEarlier proofreader candidate'},response:'Coordinator-approved wording',usage_tokens:50,results:[],started_at:1001,finished_at:1002}];
   if(state.stopAtBudget){Object.assign(state.runs[0],{state:'paused',calls_used:1,tokens_used:25,error_code:'budget'});
    state.attempts=[{...state.attempts[0],state:'completed'}];state.proposals=[];}
   result={success:true,run:state.runs[0]};
  }else if(path==='runs/'+runId&&method==='GET')result={success:true,run:state.runs[0],entries:state.entries,proposals:state.proposals,
   attempts:state.attempts.map(({request,response,results,...summary})=>({...summary,has_request:request!=null,has_response:response!=null,has_results:results!=null}))};
  else if(path.startsWith('runs/'+runId+'/attempts/')&&method==='GET')result={success:true,run_id:runId,attempt:state.attempts.find(attempt=>path.endsWith('/'+attempt.id))};
  else throw Error('Unexpected coordinator UI request: '+method+' '+path);
  await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(result)});
 });
 await projectTab(page,'translator');await page.locator('#ai-team-tab').click();
 await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');
 await expect(page.locator('[data-team-role=coordinator]')).toHaveCount(1);
 return {...canonical,state};
}

async function selectPassage(page,documentId){await page.locator('#ai-team-document').selectOption(documentId);
 await expect(page.locator('#ai-team-entries')).toHaveAttribute('aria-busy','false');await page.locator('#ai-team-select-page').check();}

for(const width of [1280,390])for(const language of ['pl','en'])for(const theme of ['light','dark'])
 test('coordinator configuration and proposal review '+width+'px '+language+' '+theme,async({page},testInfo)=>{
  await page.setViewportSize({width,height:900});const errors=[];page.on('pageerror',error=>errors.push(error.message));
  const {state,file}=await setup(page,{language,theme}),coordinator=page.locator('[data-team-role=coordinator]');
  await expect(page.locator('#ai-team-tab')).toHaveAttribute('aria-selected','true');
  await expect(coordinator.locator('[data-role-enabled=coordinator]')).not.toBeChecked();
  await expect(coordinator.locator('[data-role-provider=coordinator]')).toHaveValue('');
  await expect(coordinator.locator('[data-role-model=coordinator]')).toHaveValue('');
  await expect(coordinator.locator('.sn-ai-avatar[data-ai-role=coordinator]')).toHaveCount(1);
  expect(state.commands).toEqual([]);
  await page.locator('#ai-team-enabled').check();await coordinator.locator('[data-role-enabled=coordinator]').check();
  // Compact roles use a native disclosure; enabling its summary checkbox does
  // not open the provider/model form. Follow the actual public expand action.
  await expect(coordinator).not.toHaveAttribute('open','');
  await coordinator.locator(':scope > summary').click();
  await expect(coordinator.locator('[data-role-provider=coordinator]')).toBeVisible();
  await coordinator.locator('[data-role-provider=coordinator]').selectOption('fixture');
  await coordinator.locator('[data-role-model=coordinator]').fill('coordinator-model');
  await coordinator.locator('.sn-ai-team-role-prompts > summary').click();
  await coordinator.locator('[data-role-prompt=coordinator][data-prompt-kind=dialogues]').fill('Review previous role proposals and resolve conflicting terminology.');
  await coordinator.locator('[data-role-prompt=coordinator][data-prompt-kind=graphics]').fill('Review previous image localization proposals.');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  const cardBounds=await coordinator.boundingBox(),hintBounds=await coordinator.locator('.sn-ai-team-coordinator-hint').boundingBox();
  expect(hintBounds.width).toBeGreaterThanOrEqual(cardBounds.width-40);
  await coordinator.screenshot({path:testInfo.outputPath('coordinator-settings-'+width+'-'+language+'-'+theme+'.png')});
  await page.locator('#ai-team-config-save').click();await expect(page.locator('#ai-team-config-save')).toBeDisabled();
  expect(state.commands).toHaveLength(1);const saved=state.commands[0].body.settings.roles.coordinator;
  expect(saved).toEqual({enabled:true,provider:'fixture',model:'coordinator-model',prompts:{dialogues:'Review previous role proposals and resolve conflicting terminology.',graphics:'Review previous image localization proposals.'}});
  expect(state.commands.filter(item=>item.path==='runs')).toHaveLength(0);
  await page.locator('.sn-ai-team-role-prompts[open] > summary').click();
  await selectPassage(page,file.document_id);await expect(page.locator('#ai-team-start')).toBeDisabled();
  await page.locator('#ai-team-confirm-cost').check();await expect(page.locator('#ai-team-start')).toBeEnabled();
  await page.locator('#ai-team-start').click();await expect(page.locator('[data-team-proposal]')).toHaveCount(1);
  expect(state.commands.filter(item=>item.path==='runs')).toHaveLength(1);
  await expect(page.locator('#ai-team-timeline [data-ai-role=coordinator]')).toHaveCount(1);
  await expect(page.locator('#ai-team-timeline')).toContainText('coordinator-model');
  await expect(page.locator('[data-proposal-target]')).toHaveValue('Coordinator-approved wording');
  await expect(page.locator('#ai-team-confirm-cost')).not.toBeChecked();
  await page.locator('.sn-ai-team-technical > summary').click();
  const attempt=page.locator('.sn-ai-team-attempt').filter({has:page.locator('summary').filter({hasText:language==='pl'?'Koordynator':'Coordinator'})});
  await expect(attempt).toHaveCount(1);await attempt.locator('summary').click();
  await expect(attempt).toContainText('Earlier proofreader candidate');await expect(attempt).toContainText('Coordinator-approved wording');
  expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);
  await page.locator('#ai-team-workspace').screenshot({path:testInfo.outputPath('coordinator-run-'+width+'-'+language+'-'+theme+'.png')});
  expect(errors).toEqual([]);
 });

test('project member cannot configure or start the coordinator',async({page})=>{
 const {state}=await setup(page,{user:2});
 await expect(page.locator('#ai-team-config-fields')).toHaveAttribute('disabled','');await expect(page.locator('#ai-team-start')).toBeDisabled();
 await expect(page.locator('[data-role-enabled=coordinator]')).toBeDisabled();
 await expect(page.locator('[data-role-provider=coordinator]')).toBeDisabled();await expect(page.locator('[data-role-model=coordinator]')).toBeDisabled();
 await expect(page.locator('#ai-team-read-only')).toBeVisible();expect(state.commands).toEqual([]);
});

test('a call cap reached before the coordinator cannot automatically dispatch another model call',async({page})=>{
 const {state,file}=await setup(page);state.stopAtBudget=true;await page.locator('#ai-team-enabled').check();await page.locator('[data-role-enabled=coordinator]').check();
 await page.locator('.sn-ai-team-limits > summary').click();await page.locator('#ai-team-calls').fill('1');
 await page.locator('#ai-team-config-save').click();await expect(page.locator('#ai-team-config-save')).toBeDisabled();
 expect(state.configuration.settings.max_calls).toBe(1);expect(state.configuration.settings.roles.coordinator.enabled).toBe(true);
 await selectPassage(page,file.document_id);await page.locator('#ai-team-confirm-cost').check();await page.locator('#ai-team-start').click();
 await expect(page.locator('#ai-team-run-meta')).toContainText('The configured call or usage limit was reached.');
 await expect(page.locator('[data-team-action=resume]')).toHaveCount(0);await expect(page.locator('[data-team-proposal]')).toHaveCount(0);
 expect(state.attempts.map(item=>item.role)).toEqual(['proofreader']);
 await page.locator('#ai-team-refresh').click();await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');
 expect(state.commands.filter(item=>item.path==='runs')).toHaveLength(1);
 expect(state.commands.filter(item=>item.path.endsWith('/control'))).toHaveLength(0);
});
