'use strict';
const {test,expect,projectTab}=require('./editor_ui_public.cjs');
const {installTransport}=require('./editor_ui_transport.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20386';
const runId='a'.repeat(32),proposalId='b'.repeat(32);
const prompts={dialogues:'Review dialogue faithfully.',graphics:'Review image text, typography and game context.'};
const settings={enabled:false,preset:'review_existing',roles:{translator:{enabled:false,provider:'',model:'',prompts},proofreader:{enabled:true,provider:'',model:'',prompts},lore:{enabled:false,provider:'',model:'',prompts},coordinator:{enabled:false,provider:'',model:'',prompts}},max_rounds:2,max_calls:6,token_budget:20000};
const clone=value=>JSON.parse(JSON.stringify(value));
async function setup(page,user=1) {
 await installTransport(page);await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
 await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
 expect((await page.request.get(origin+'/__fixture_login?user=1',{maxRedirects:0})).status()).toBe(302);
 await page.goto(origin+'/editor/Fixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());
 if(user!==1){await page.evaluate(user=>scriptNekoApi.request('/api/v1/projects/'+scriptNekoTestHTTP.config().PROJECT_ID+'/members/'+user,{method:'PUT',responseType:'empty'}),user);expect((await page.request.get(origin+'/__fixture_login?user='+user,{maxRedirects:0})).status()).toBe(302);await page.goto(origin+'/editor/Fixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());}
 const canonical=await page.evaluate(async()=>{const config=scriptNekoTestHTTP.config(),files=await scriptNekoApi.request('/api/v1/projects/'+config.PROJECT_ID+'/files');
  const file=files.files.find(item=>item.document_id&&!item.missing);const entries=await scriptNekoApi.request('/api/v1/projects/'+config.PROJECT_ID+'/documents/'+file.document_id+'/entries?limit=50&offset=0');return {projectId:config.PROJECT_ID,file,entries:entries.dialogues};});
 const state={configuration:{success:true,project_id:canonical.projectId,revision:'c'.repeat(64),settings:clone(settings),presets:['fast_translation','review_existing','full_localization'].map(id=>({id,settings:{...clone(settings),preset:id}})),providers:[{id:'fixture',name:'Synthetic provider',model_editable:true,model_default:'fixture-model'}],can_configure:user===1,can_start:user===1},runs:[],entries:[{id:canonical.entries[0].id,unit_id:canonical.entries[0].unit_id,speaker:canonical.entries[0].speaker,source_text:'Literal <img src=x onerror="window.teamXss=true"> source',target_text:canonical.entries[0].target_text,revision:canonical.entries[0].revision}],proposals:[],attempts:[],commands:[],reads:[],loseStart:false};
 state.proposals=[{kind:'dialogues',id:proposalId,run_id:runId,entry_id:canonical.entries[0].id,document_id:canonical.file.document_id,unit_id:canonical.entries[0].unit_id,speaker:canonical.entries[0].speaker,source_text:'Literal <img src=x onerror="window.teamXss=true"> source',target_before:canonical.entries[0].target_text,proposed_text:'A reviewed greeting',rationale:'A natural greeting with matching terminology.',diagnostics:[],state:'accepted',revision:1,base_revision:canonical.entries[0].revision,role:'proofreader',current_entry_revision:canonical.entries[0].revision+1,current_text:'A reviewed greeting',stale:false,execution:{decision:'revise',outcome:'applied',reason:null,role:'proofreader',operation_id:'f'.repeat(32),result_revision:canonical.entries[0].revision+1,results:[]}}];
 state.attempts=[{id:'d'.repeat(32),role:'proofreader',round:1,number:1,state:'received',request:{system:'Trusted synthetic instructions',user:'Literal untrusted source <script>window.teamXss=true</script>'},response:'Cached synthetic response',usage_tokens:25,results:[],error_code:null,started_at:1000,finished_at:1001}];
 state.makeRun=()=>({id:runId,kind:'dialogues',state:'completed',revision:1,document_id:canonical.file.document_id,entry_keys:state.entries.map(entry=>entry.unit_id),calls_used:1,settings:clone(state.configuration.settings),tokens_used:25,tokens_reserved:0,usage_known:true,created_at:1000,updated_at:1001,roles:{proofreader:{provider:'fixture',model:'fixture-model'}},item_count:state.entries.length});
 await page.route('**/api/v1/projects/'+canonical.projectId+'/ai-team/**',async route=>{
  const request=route.request(),url=new URL(request.url()),path=url.pathname.split('/ai-team/')[1],method=request.method();let result;
  if(method==='GET')state.reads.push(path);
  if(method!=='GET')state.commands.push({path,method,body:request.postDataJSON()});
  if(path==='config'&&method==='GET')result=state.configuration;
  else if(path==='config'&&method==='PATCH'){state.configuration.settings=request.postDataJSON().settings;state.configuration.revision='e'.repeat(64);result=state.configuration;}
  else if(path==='runs'&&method==='GET')result={success:true,items:state.runs,total:state.runs.length,limit:10,offset:0};
  else if(path==='runs'&&method==='POST'){if(!state.runs.length)state.runs=[state.makeRun()];if(state.loseStart){state.loseStart=false;await route.abort('connectionfailed');return;}result={success:true,run:state.runs[0]};}
  else if(path==='runs/'+runId&&method==='GET')result={success:true,run:state.runs[0],entries:state.runs[0].kind==='graphics'?[]:state.entries,proposals:state.proposals,attempts:state.attempts.map(({request,response,results,...summary})=>({...summary,has_request:request!=null,has_response:response!=null,has_results:results!=null}))};
  else if(path.startsWith('runs/'+runId+'/attempts/')&&method==='GET')result={success:true,run_id:runId,attempt:state.attempts.find(attempt=>path.endsWith('/'+attempt.id))};
  else if(path==='runs/'+runId+'/control'&&method==='POST'){const {action}=request.postDataJSON();state.runs[0].state=action==='pause'?'paused':action==='cancel'?'cancelled':'completed';state.runs[0].revision++;result={success:true,run:state.runs[0]};}
  else if(path==='proposals/'+proposalId+'/task')result={success:true,task_id:42};
  else throw new Error('Unexpected synthetic AI-team request: '+method+' '+path);
  await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(result)});
 });
 await projectTab(page,'translator');await page.locator('#ai-team-tab').click();await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');
 // The real workspace starts without fabricated history. Enter the optional
 // administrative preview only through its visible public control.
 if(user===1){await expect(page.locator('#ai-team-demo-preview')).toBeHidden();await page.locator('#ai-team-demo-toggle').click();await expect(page.locator('#ai-team-demo-preview')).toBeVisible();await page.locator('#ai-team-demo-return').click();await expect(page.locator('#ai-team-demo-preview')).toBeHidden();await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');}
 await expect(page.locator('#ai-team-status')).toHaveText('');
 return {...canonical,state};
}
async function enabled(page){await page.locator('#ai-team-enabled').check();await page.locator('#ai-team-config-save').click();await expect(page.locator('#ai-team-config-save')).toBeDisabled();}
async function selectedPassage(page,documentId){await page.locator('#ai-team-document').selectOption(documentId);await expect(page.locator('#ai-team-entries')).toHaveAttribute('aria-busy','false');await page.locator('#ai-team-select-page').check();}

test('switching runs hides the previous icons and shared model even when the new detail fails',async({page})=>{
 const {state,projectId}=await setup(page);
 const first=state.makeRun(),otherId='f'.repeat(32);
 first.settings.roles.translator.enabled=true;
 first.roles.translator={...first.roles.proofreader};
 state.runs=[first,{...state.makeRun(),id:otherId}];
 await page.route('**/api/v1/projects/'+projectId+'/ai-team/runs/'+otherId,route=>route.fulfill({status:500,json:{success:false}}));
 await page.locator('#ai-team-refresh').click();
 await page.locator('[data-team-run="'+runId+'"]').click();
 const caption=page.locator('#ai-team-shared-model');
 await expect(caption).toBeVisible();
 await expect(caption).toContainText('fixture-model');
 await page.locator('[data-team-run="'+otherId+'"]').click();
 await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');
 await expect(page.locator('#ai-team-status')).not.toHaveText('');
 await expect(page.locator('#ai-team-timeline')).toBeHidden();
 await expect(caption).toBeHidden();
 first.roles.translator.model='other-model';
 await page.locator('[data-team-run="'+runId+'"]').click();
 await expect(page.locator('#ai-team-timeline .sn-ai-stage-info')).toHaveText(['fixture · other-model','fixture · fixture-model']);
 await expect(caption).toBeHidden();
 expect(state.commands).toEqual([]);
});

for(const width of [1280,390])test('selected run shows its complete frozen dialogue scope even without AI results at '+width+'px',async({page},testInfo)=>{
 await page.setViewportSize({width,height:900});const errors=[];page.on('pageerror',error=>errors.push(error.message));const {state,projectId}=await setup(page);
 state.entries=[{...state.entries[0],speaker:'Setsuna'},
  {id:100002,unit_id:'scope.2',speaker:null,source_text:'No model result <b>original</b>',target_text:'Frozen translation before the run',revision:3},
  {id:100003,unit_id:'scope.3',speaker:'Karen',source_text:'Third dialogue in the same scope',target_text:'',revision:0}];
 state.runs=[state.makeRun()];await page.locator('#ai-team-refresh').click();await expect(page.locator('[data-team-run]')).toHaveCount(1);await page.locator('[data-team-run]').click();
 await expect(page.locator('#ai-team-run-scope')).toBeVisible();const rows=page.locator('#ai-team-run-scope-items [data-team-scope-entry]');await expect(rows).toHaveCount(3);
 for(const entry of state.entries){const row=page.locator('[data-team-scope-entry="'+entry.id+'"]');await expect(row).toContainText(entry.unit_id);await expect(row).toContainText(entry.source_text);if(entry.target_text)await expect(row).toContainText(entry.target_text);if(entry.speaker)await expect(row).toContainText(entry.speaker);}
 await expect(rows.first()).toContainText('A reviewed greeting');expect(await page.locator('#ai-team-run-scope-items img,#ai-team-run-scope-items b').count()).toBe(0);expect(await page.evaluate(()=>window.teamXss)).toBeUndefined();
 await expect(page.locator('#ai-team-proposal-page')).toHaveText('1 / 3');await page.locator('[data-team-scope-select="100002"]').click();
 await expect(page.locator('#ai-team-proposal-page')).toHaveText('2 / 3');const inputs=page.locator('#ai-team-proposals .sn-ai-team-proposal-columns textarea');await expect(inputs.nth(0)).toHaveValue(state.entries[1].source_text);await expect(inputs.nth(1)).toHaveValue(state.entries[1].target_text);
 const noResult=await page.evaluate(()=>I18N.t('aiTeam.noResult'));await expect(page.locator('[data-team-scope-entry="100002"]')).toContainText(noResult);await expect(page.locator('[data-team-scope-detail="100002"]')).toContainText(noResult);await expect(inputs.nth(2)).toHaveValue('');await expect(inputs.nth(2)).toHaveAttribute('placeholder',noResult);
 expect(await inputs.evaluateAll(elements=>elements.every(element=>element.readOnly))).toBe(true);await expect(page.locator('[data-team-action]')).toHaveCount(0);
 const previousReads=state.reads.filter(path=>path==='runs/'+runId).length;
 await page.evaluate(projectId=>window.dispatchEvent(new CustomEvent('ai-team:changed',{detail:{project_id:projectId,run_id:'a'.repeat(32)}})),projectId);
 await expect.poll(()=>state.reads.filter(path=>path==='runs/'+runId).length).toBeGreaterThan(previousReads);await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');await expect(page.locator('#ai-team-proposal-page')).toHaveText('2 / 3');await expect(inputs.nth(0)).toHaveValue(state.entries[1].source_text);
 await page.locator('#ai-team-proposal-next').click();await expect(page.locator('#ai-team-proposal-page')).toHaveText('3 / 3');await expect(inputs.nth(0)).toHaveValue(state.entries[2].source_text);await page.locator('#ai-team-proposal-prev').click();await expect(inputs.nth(0)).toHaveValue(state.entries[1].source_text);
 for(const theme of ['light','dark']){await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await page.locator('#ai-team-review').screenshot({path:testInfo.outputPath('full-run-scope-'+theme+'-'+width+'.png')});}
 expect(state.commands).toEqual([]);expect(errors).toEqual([]);
});

for(const width of [1280,390])test('graphics workflow stages a real image and reports skipped extra image costs without manual approval at '+width+'px',async({page},testInfo)=>{
 await page.setViewportSize({width,height:900});const errors=[];page.on('pageerror',error=>errors.push(error.message));const {state,projectId}=await setup(page);
 const {graphic,pngBase64}=await page.evaluate(async pid=>{
  const base='/api/v1/projects/'+pid;const before=await scriptNekoApi.request(base+'/features');await scriptNekoApi.request(base+'/features',{method:'PATCH',json:{revision:before.revision,allow_chat:before.allow_chat,allow_user_uploads:before.allow_user_uploads,stats_public:before.stats_public,allow_graphics:true}});
  const canvas=document.createElement('canvas');canvas.width=64;canvas.height=32;const context=canvas.getContext('2d');context.fillStyle='#8c70f5';context.fillRect(0,0,64,32);const pngBase64=canvas.toDataURL('image/png').split(',')[1];const bytes=Uint8Array.from(atob(pngBase64),char=>char.charCodeAt(0));const form=new FormData();form.set('operation_id',scriptNekoApi.operationId());form.set('name','Menu original.png');form.set('source_text','Start game');form.set('file',new File([bytes],'Menu original.png',{type:'image/png'}));return {graphic:(await scriptNekoApi.request(base+'/graphics',{method:'POST',body:form})).graphic,pngBase64};
 },projectId);
 state.configuration.graphics_available=true;await page.locator('#ai-team-refresh').click();await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');await enabled(page);
 await page.locator('[data-team-role=proofreader] > summary').click();await page.locator('[data-team-role=proofreader] .sn-ai-team-role-prompts > summary').click();await page.locator('[data-role-prompt=proofreader][data-prompt-kind=graphics]').fill('Check spelling and pixel readability.');await page.locator('#ai-team-config-save').click();await expect(page.locator('#ai-team-config-save')).toBeDisabled();
 expect(state.commands.filter(item=>item.path==='config').at(-1).body.settings.roles.proofreader.prompts.graphics).toBe('Check spelling and pixel readability.');
 await page.locator('#ai-team-kind').selectOption('graphics');await expect(page.locator('#ai-team-entries')).toContainText('Menu original.png');await expect(page.locator('#ai-team-document-field')).toBeHidden();
 await page.locator('[data-team-graphic-file="'+graphic.id+'"]').setInputFiles({name:'localized.png',mimeType:'image/png',buffer:Buffer.from(pngBase64,'base64')});
 await expect(page.locator('#ai-team-status')).toContainText('Prepared image verified');
 state.makeRun=()=>({id:runId,kind:'graphics',state:'completed',revision:1,document_id:null,entry_keys:[],calls_used:1,settings:clone(state.configuration.settings),tokens_used:25,tokens_reserved:80000,usage_known:true,created_at:1000,updated_at:1001,graphic_ids:[graphic.id],item_count:1});
 state.proposals=[{kind:'graphics',id:proposalId,run_id:runId,graphic_id:graphic.id,graphic_name:graphic.name,evidence:{current_source_version_id:graphic.current_source_version_id,localization:null},actions:[{name:'request_graphic_image_edit',arguments:{graphic_id:graphic.id,version_id:graphic.current_source_version_id,expected_graphic_revision:graphic.revision,expected_source_version_id:graphic.current_source_version_id,provider:'fixture',model:'synthetic-image-editor',instruction:'Replace the menu label and preserve the artwork.'}}],rationale:'Readable target-language typography.',diagnostics:[],state:'rejected',revision:1,base_revision:graphic.revision,role:'proofreader',stale:false,execution:{decision:'revise',outcome:'skipped',reason:'additional_cost',role:'proofreader',operation_id:null,result_revision:null,results:[]}}];
 await page.locator('#ai-team-confirm-cost').check();await page.locator('#ai-team-start').click();await expect(page.locator('.sn-ai-team-graphic-proposal')).toHaveCount(1);
 await expect.poll(()=>page.locator('.sn-ai-team-graphic-previews img').evaluateAll(images=>images.length>0&&images.every(image=>image.complete&&image.naturalWidth>0))).toBe(true);await expect(page.locator('#ai-team-scope-title')).toHaveText('Graphics');await expect(page.locator('#ai-team-scope-hint')).toBeHidden();
 const started=state.commands.find(item=>item.path==='runs').body;expect(started.kind).toBe('graphics');expect(started.document_id).toBeUndefined();expect(started.graphic_ids).toEqual([graphic.id]);expect(started.graphic_uploads).toHaveLength(1);
 await expect(page.locator('[data-team-action=accept],[data-team-action=reject],[data-graphic-cost]')).toHaveCount(0);
 await expect(page.locator('#ai-team-proposals')).toContainText('Readable target-language typography.');
 for(const theme of ['light','dark']){await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await page.screenshot({path:testInfo.outputPath('graphics-team-'+theme+'-'+width+'.png'),fullPage:true});}
 expect(state.commands.filter(item=>item.path.endsWith('/decision'))).toHaveLength(0);expect(errors).toEqual([]);
});

for(const width of [1280,390])test('team workflow approves costs once and renders autonomous results read-only at '+width+'px',async({page},testInfo)=>{
 await page.setViewportSize({width,height:900});const errors=[];page.on('pageerror',error=>errors.push(error.message));const {state,file}=await setup(page);
 await enabled(page);await selectedPassage(page,file.document_id);await expect(page.locator('#ai-team-start')).toBeDisabled();expect(state.commands.filter(command=>command.path==='runs')).toHaveLength(0);
 await expect(page.locator('#ai-team-roles .sn-ai-avatar')).toHaveCount(4);
 if(width>=1024){expect(await page.locator('#ai-team-preset').evaluate(element=>element.getBoundingClientRect().height)).toBeLessThanOrEqual(38);expect(await page.locator('#ai-team-refresh').evaluate(element=>element.getBoundingClientRect().height)).toBeLessThanOrEqual(38);}
 await page.locator('#ai-team-confirm-cost').check();await page.locator('#ai-team-start').click();
 await expect(page.locator('[data-team-run]')).toHaveCount(1);await expect(page.locator('#ai-team-proposals [data-team-proposal]')).toHaveCount(1);await expect(page.locator('#ai-team-proposals textarea').first()).toHaveValue('Literal <img src=x onerror="window.teamXss=true"> source');
 await expect(page.locator('#ai-team-timeline .sn-ai-avatar')).toHaveCount(2);
 expect(await page.evaluate(()=>window.teamXss)).toBeUndefined();expect(await page.locator('#ai-team-proposals img').count()).toBe(0);
 const sent=state.commands.find(command=>command.path==='runs');expect(sent.body.confirm_cost).toBe(true);expect(sent.body.entry_ids.length).toBeGreaterThan(0);expect(sent.body.entry_ids.length).toBeLessThanOrEqual(50);
 const output=page.locator('[data-proposal-target]');await expect(output).toHaveValue('A reviewed greeting');expect(await output.evaluate(element=>element.readOnly||element.disabled)).toBe(true);const beforeHint=state.reads.length;
 await page.evaluate(({projectId})=>window.dispatchEvent(new CustomEvent('ai-team:changed',{detail:{project_id:projectId,run_id:'a'.repeat(32)}})),{projectId:state.configuration.project_id});
 await expect.poll(()=>state.reads.length).toBeGreaterThan(beforeHint);await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');await expect(output).toHaveValue('A reviewed greeting');
 await page.locator('.sn-ai-team-technical > summary').click();await page.locator('.sn-ai-team-attempt > summary').click();await expect(page.locator('#ai-team-attempts')).toContainText('Trusted synthetic instructions');expect(await page.evaluate(()=>window.teamXss)).toBeUndefined();
 for(const theme of ['light','dark']){await page.evaluate(theme=>{document.documentElement.dataset.theme=theme;localStorage.setItem('gtr_theme',theme);},theme);expect(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+1)).toBe(true);await page.screenshot({path:testInfo.outputPath('team-'+theme+'-'+width+'.png'),fullPage:true});}
 await expect(page.locator('[data-team-action=accept],[data-team-action=reject]')).toHaveCount(0);
 await expect(page.locator('#ai-team-proposals')).toContainText('A natural greeting with matching terminology.');
 expect(state.commands.filter(command=>command.path.endsWith('/decision'))).toHaveLength(0);expect(errors).toEqual([]);
});
for(const width of [1280,390])test('AI batch avatars identify actual dialogue activity without human chat controls at '+width+'px',async({page})=>{
 await page.setViewportSize({width,height:900});const errors=[];page.on('pageerror',error=>errors.push(error.message));const {entries,file}=await setup(page);
 await projectTab(page,'editor');await page.waitForFunction(()=>scriptNekoTransportProbe.join()?.success===true);
 await page.evaluate(({entryId,documentId,fileKey})=>{
  const base=scriptNekoTransportProbe.delivered('presence.v1.snapshot').payload||scriptNekoTransportProbe.join().snapshot;
  window.aiPresenceFixture={...base,revision:base.revision+1000};
  const ai={participant_id:'ai:'+'f'.repeat(32)+':proofreader',kind:'ai',resource_kind:'dialogues',role:'proofreader',name:'AI proofreader',color:'#60a5fa',user_id:null,is_admin:false,file_key:fileKey,document_id:documentId,entry_id:null,entry_ids:[entryId,entryId+1]};
  scriptNekoTransportProbe.inject('presence.v1.snapshot',{...window.aiPresenceFixture,users:[...base.users,ai]});
 },{entryId:entries[0].id,documentId:file.document_id,fileKey:file.file_key});
 await expect(page.locator('#presence-avatars .presence-avatar-ai .sn-ai-avatar')).toHaveCount(1);
 await expect(page.locator('#presence-avatars .presence-avatar-ai')).not.toHaveClass(/clickable/);
 await expect(page.locator('#entry-editing-badge')).toContainText('analyzing a batch containing this dialogue');
 expect(await page.locator('#entry-editing-badge').evaluate(element=>element.scrollWidth<=element.clientWidth+1)).toBe(true);
 await page.evaluate(()=>scriptNekoTransportProbe.inject('presence.v1.snapshot',{...window.aiPresenceFixture,revision:window.aiPresenceFixture.revision+1}));
 await expect(page.locator('#presence-avatars .presence-avatar-ai')).toHaveCount(0);await expect(page.locator('#entry-editing-badge')).toBeHidden();expect(errors).toEqual([]);
});
test('a stale dialogue reports the skipped autonomous decision and file translation remains available',async({page})=>{
 const {state}=await setup(page);state.runs=[state.makeRun()];Object.assign(state.proposals[0],{state:'rejected',stale:true,current_entry_revision:2,current_text:'A newer human translation',execution:{decision:'revise',outcome:'skipped',reason:'conflict',role:'proofreader',operation_id:null,result_revision:null,results:[]}});
 await page.locator('#ai-team-refresh').click();await page.locator('[data-team-run]').click();await expect(page.locator('[data-team-action=accept],[data-team-action=reject]')).toHaveCount(0);await expect(page.locator('[data-team-execution=skipped]')).toBeVisible();await expect(page.locator('[data-proposal-target]')).toHaveValue('A reviewed greeting');
 expect(state.commands.filter(command=>command.path.endsWith('/decision'))).toHaveLength(0);
 await page.locator('#ai-team-files-tab').click();await expect(page.locator('#v3-translator-files')).toBeVisible();await expect(page.locator('#ai-team-workspace')).toBeHidden();
});
test('an unconfirmed start survives reload and retry uses the identical operation without another run',async({page})=>{
 const {state,file}=await setup(page);await enabled(page);await selectedPassage(page,file.document_id);state.loseStart=true;
 await page.locator('#ai-team-confirm-cost').check();await page.locator('#ai-team-start').click();await expect(page.locator('#ai-team-pending')).toBeVisible();const first=state.commands.find(command=>command.path==='runs');
 await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await projectTab(page,'translator');await page.locator('#ai-team-tab').click();await expect(page.locator('#ai-team-pending')).toBeVisible();expect(state.commands.filter(command=>command.path==='runs')).toHaveLength(1);
 await page.locator('#ai-team-retry').click();await expect(page.locator('#ai-team-pending')).toBeHidden();const sent=state.commands.filter(command=>command.path==='runs');expect(sent).toHaveLength(2);expect(sent[1].body).toEqual(first.body);expect(state.runs).toHaveLength(1);
});
test('a member can inspect autonomous results but cannot enable or start paid workflows',async({page})=>{
  const {state}=await setup(page,2);state.runs=[state.makeRun()];await page.locator('#ai-team-refresh').click();await expect(page.locator('#ai-team-enabled')).toBeDisabled();await expect(page.locator('#ai-team-start')).toBeDisabled();await expect(page.locator('#ai-team-read-only')).toBeVisible();
 await page.locator('[data-team-run]').click();await expect(page.locator('[data-proposal-target]')).toHaveValue('A reviewed greeting');await expect(page.locator('[data-team-action=accept],[data-team-action=reject]')).toHaveCount(0);expect(await page.locator('[data-proposal-target]').evaluate(element=>element.readOnly||element.disabled)).toBe(true);expect(state.commands).toEqual([]);
});
test('team invalidation hints are coalesced and hidden sections do not read until opened',async({page})=>{
 const {state,projectId}=await setup(page);await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');const baseline=state.reads.length;
 await page.evaluate(projectId=>{for(let i=0;i<20;i++)window.dispatchEvent(new CustomEvent('ai-team:changed',{detail:{project_id:projectId,run_id:'a'.repeat(32)}}));},projectId);
 await expect.poll(()=>state.reads.length).toBe(baseline+2);await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');
 await page.locator('#ai-team-files-tab').click();const hidden=state.reads.length;
 await page.evaluate(projectId=>{for(let i=0;i<20;i++)window.dispatchEvent(new CustomEvent('ai-team:changed',{detail:{project_id:projectId,run_id:'a'.repeat(32)}}));},projectId);
 await page.waitForTimeout(900);expect(state.reads.length).toBe(hidden);
 await page.locator('#ai-team-tab').click();await expect.poll(()=>state.reads.length).toBe(hidden+2);
});
test('historical results retain their evidence without providing a manual approval path',async({page})=>{
 const {state}=await setup(page,2);state.runs=[{...state.makeRun(),state:'imported'}];state.proposals[0].execution=null;
 await page.locator('#ai-team-refresh').click();await page.locator('[data-team-run]').click();await expect(page.locator('[data-proposal-target]')).toHaveValue('A reviewed greeting');
 expect(await page.locator('[data-proposal-target]').evaluate(element=>element.readOnly||element.disabled)).toBe(true);await expect(page.locator('[data-team-action=accept],[data-team-action=reject]')).toHaveCount(0);expect(state.commands).toEqual([]);
});
test('imported graphic outcomes retain inspectable evidence after a result comment was deleted',async({page})=>{
 const {state}=await setup(page),graphicId='c'.repeat(32);
 state.runs=[{...state.makeRun(),kind:'graphics',document_id:null,entry_keys:[],graphic_ids:[graphicId],state:'imported'}];
 state.proposals=[{kind:'graphics',id:proposalId,run_id:runId,graphic_id:graphicId,graphic_name:'Archived game menu.png',evidence:{current_source_version_id:null,localization:null},actions:[],rationale:'Historical terminology note.',diagnostics:[],state:'accepted',revision:1,base_revision:1,role:'proofreader',stale:false,execution:{decision:'revise',outcome:'applied',reason:null,role:'proofreader',operation_id:'f'.repeat(32),result_revision:2,results:[{action:'add_graphic_comment',resource:'comment',id:null,revision:1}]}}];
 await page.locator('#ai-team-refresh').click();await page.locator('[data-team-run]').click();await expect(page.locator('.sn-ai-team-graphic-proposal')).toContainText('Archived game menu.png');await expect(page.locator('[data-team-execution=applied]')).toBeVisible();await expect(page.locator('#ai-team-status')).toHaveText('');expect(state.commands).toEqual([]);
});
test('forged manual approval controls cannot call the removed decision endpoint',async({page})=>{
 const {state}=await setup(page);state.runs=[state.makeRun()];await page.locator('#ai-team-refresh').click();await page.locator('[data-team-run]').click();
 await page.evaluate(id=>{const panel=document.getElementById('ai-team-workspace');for(const action of ['accept','reject']){const button=document.createElement('button');button.type='button';button.dataset.teamAction=action;button.dataset.teamId=id;panel.append(button);button.dispatchEvent(new MouseEvent('click',{bubbles:true}));button.remove();}},proposalId);
 expect(state.commands).toEqual([]);
});
test('failed calls explain their reason and cached recovery can finish at the call limit without paid confirmation',async({page})=>{
 const {state}=await setup(page);state.runs=[{...state.makeRun(),state:'failed',calls_used:6,error_code:'provider_changed'}];state.attempts[0].state='failed';state.attempts[0].error_code='provider_changed';
 await page.locator('#ai-team-refresh').click();await page.locator('[data-team-run]').click();await expect(page.locator('#ai-team-run-meta')).toContainText('The provider plugin changed');await expect(page.locator('[data-team-action=resume]')).toHaveCount(0);
 await page.locator('.sn-ai-team-technical > summary').click();await page.locator('.sn-ai-team-attempt > summary').click();await expect(page.locator('#ai-team-attempts')).toContainText('The provider plugin changed');
 state.runs[0].state='paused';state.runs[0].error_code=null;state.attempts[0].state='received';state.attempts[0].error_code=null;
 await page.locator('#ai-team-refresh').click();await expect(page.locator('[data-team-action=resume]')).toHaveText('Finish saved response');await page.locator('[data-team-action=resume]').click();
 await expect(page.locator('.sn-confirm-dialog')).toHaveCount(0);await expect(page.locator('#ai-team-run-meta')).toContainText('Completed');
 const command=state.commands.find(value=>value.path.endsWith('/control'));expect(command.body.confirm_retry).toBe(false);expect(state.commands.filter(value=>value.path==='runs')).toHaveLength(0);
});

test('an administrator can pause, resume and cancel active work without manual result decisions',async({page})=>{
 const {state}=await setup(page);state.runs=[{...state.makeRun(),state:'running'}];state.attempts[0].state='dispatching';state.attempts[0].response=null;state.proposals=[];
 await page.locator('#ai-team-refresh').click();await page.locator('[data-team-run]').click();await page.locator('[data-team-action=pause]').click();await expect(page.locator('[data-team-action=resume]')).toBeVisible();await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');
 const paused=state.commands.find(command=>command.path.endsWith('/control'));expect(paused.body.action).toBe('pause');
 state.attempts[0].state='received';state.attempts[0].response='Saved complete provider response';await page.locator('#ai-team-refresh').click();await expect(page.locator('[data-team-action=resume]')).toHaveText('Finish saved response');await page.locator('[data-team-action=resume]').click();
 await expect.poll(()=>state.commands.filter(command=>command.path.endsWith('/control')).at(-1).body.action).toBe('resume');await expect(page.locator('#ai-team-runs')).toHaveAttribute('aria-busy','false');
 state.runs[0].state='running';await page.locator('#ai-team-refresh').click();await expect(page.locator('[data-team-action=cancel]')).toBeVisible();await page.locator('[data-team-action=cancel]').click();
 await expect.poll(()=>state.commands.filter(command=>command.path.endsWith('/control')).at(-1).body.action).toBe('cancel');await expect(page.locator('[data-team-action=accept],[data-team-action=reject]')).toHaveCount(0);
});

test('budget exhaustion exposes a terminal reason without an approval or another paid start',async({page})=>{
 const {state}=await setup(page);state.runs=[{...state.makeRun(),state:'failed',calls_used:6,error_code:'budget'}];state.proposals=[];state.attempts[0].state='failed';state.attempts[0].response=null;
 await page.locator('#ai-team-refresh').click();await page.locator('[data-team-run]').click();await expect(page.locator('#ai-team-run-meta')).toContainText('The configured call or usage limit was reached.');await expect(page.locator('[data-team-action=resume]')).toHaveCount(0);await expect(page.locator('[data-team-action=accept],[data-team-action=reject]')).toHaveCount(0);expect(state.commands).toEqual([]);
});
