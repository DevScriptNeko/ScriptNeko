'use strict';
const {test,expect,projectTab}=require('./editor_ui_public.cjs');
const {installTransport}=require('./editor_ui_transport.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN||'http://127.0.0.1:20387';
const identity='a'.repeat(32);
const expectedBudget='Today: 24,000 tokens and 9 calls remaining · This month: 95,000 tokens';
async function setup(page){
 await installTransport(page);await page.addInitScript(()=>localStorage.setItem('gtr_lang','en'));
 await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.continue():route.abort());
 expect((await page.request.get(origin+'/__fixture_login?user=1',{maxRedirects:0})).status()).toBe(302);
 await page.goto(origin+'/editor/Fixture/');await page.evaluate(()=>scriptNekoTestDOM.ready());
 await page.evaluate(async()=>{const saved=await scriptNekoApi.request('/api/v1/settings/global');await scriptNekoApi.request('/api/v1/settings/global',{method:'PATCH',json:{operation_id:crypto.randomUUID().replaceAll('-',''),revision:saved.revision,values:{AI_CHAT_ENABLED:true}}});});
 await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());
 const pid=await page.evaluate(()=>scriptNekoTestHTTP.config().PROJECT_ID);
 const scope=(tokens,calls,month)=>({limits:{daily_tokens:tokens,daily_calls:calls,monthly_tokens:month},used:{daily_tokens:1000,daily_calls:1,monthly_tokens:5000,retained_tokens:0}});
 const state={items:[],commands:[],reads:[],lose:false,enabled:true,costApproved:false,next:{},apply:null,applyGraphics:null,applyImage:null,graphics:false,imageInput:null,modelImageInputs:{},budget:{installation:{...scope(100000,50,1000000),unreconciled_calls:0},account:scope(25000,10,100000),membership:null,reset_timezone:'UTC'}};
 const value=body=>({id:identity,project_id:pid,message:body.message,state:'completed',answer:'Literal <img src=x onerror="window.assistantXss=true"> answer',proposals:[],graphics_actions:[],tag_suggestions:[],calls_used:1,tokens_used:42,usage_known:true,error_code:null,review_result:null,created_at:1000,updated_at:1001,provider:'fixture',model:'fake',facts:{project_summary:{kind:'project_summary',total_dialogues:3,saved_translations:2,approved_dialogues:0}},...state.next});
 await page.route('**/api/v1/projects/'+pid+'/ai-assistant/**',async route=>{
  const request=route.request(),path=new URL(request.url()).pathname.split('/ai-assistant/')[1],method=request.method();let result;
  if(method==='GET')state.reads.push(path);else state.commands.push({path,body:request.postDataJSON()});
  if(path==='config')result={success:true,enabled:state.enabled,can_chat:true,cost_approved:state.costApproved,providers:[{id:'fixture',name:'Synthetic provider',model_default:'fake',model_editable:true,output_token_limit:true,image_input:state.imageInput}],supports_tags:true,supports_apply:true,can_apply:true,supports_graphics:state.graphics,can_apply_graphics:state.graphics,can_start_image_edits:state.graphics,graphics_capabilities:{can_edit:state.graphics,can_review:state.graphics,can_comment:state.graphics,can_purge:state.graphics},budget:state.budget,max_calls:2,max_message:4000};
  else if(path==='model'){const params=new URL(request.url()).searchParams,name=params.get('model');result={success:true,provider:params.get('provider'),model:name,image_input:Object.hasOwn(state.modelImageInputs,name)?state.modelImageInputs[name]:name==='registered-other-model'?state.imageInput:null};}
  else if(path==='turns'&&method==='GET')result={success:true,items:state.items,total:state.items.length,limit:10,offset:0};
  else if(path==='turns/'+identity+'/navigation'&&method==='GET')result={success:true,navigation:state.items[0]?.navigation??null};
  else if(path==='turns'&&method==='POST'){if(!state.items.length)state.items=[value(request.postDataJSON())];state.costApproved=true;if(state.lose){state.lose=false;await route.abort('connectionfailed');return;}result={success:true,turn:state.items[0]};}
  else if(path==='turns/'+identity+'/cancel'){state.items[0].state='cancelled';result={success:true,turn_id:identity,state:'cancelled'};}
  else if(path==='history/clear'){const count=state.items.length;state.items=[];result={success:true,deleted:count};}
  else if(path==='turns/'+identity+'/tags'){state.items[0].review_result={tags:[{state:'applied',entry_id:1}]};result={success:true,kind:'tags',results:state.items[0].review_result.tags};}
  else if(path==='turns/'+identity+'/apply'&&state.apply){await state.apply(route,request.postDataJSON());return;}
  else if(path==='turns/'+identity+'/apply-graphics'&&state.applyGraphics){await state.applyGraphics(route,request.postDataJSON());return;}
  else if(path.startsWith('turns/'+identity+'/image-edits/')&&state.applyImage){await state.applyImage(route,request.postDataJSON());return;}
  else throw new Error('Unexpected fake assistant route '+method+' '+path);
  await route.fulfill({status:200,contentType:'application/json',body:JSON.stringify(result)});
 });
 if(await page.locator('#mobile-tools-toggle').isVisible())await page.locator('#mobile-tools-toggle').click();
 await page.locator('#ai-assistant-toggle').click();await expect(page.locator('#ai-assistant-provider')).toHaveValue('fixture');
 return {state,pid};
}

for(const width of [1280,390])test('private compact assistant is literal, cost-approved and fits '+width+'px',async({page},testInfo)=>{
 await page.setViewportSize({width,height:900});const errors=[];page.on('pageerror',error=>errors.push(error.message));const {state}=await setup(page);
 await expect(page.locator('#ai-assistant-panel')).toBeVisible();await page.locator('#ai-assistant-message').fill('Check the project.');await expect(page.locator('#ai-assistant-send')).toBeDisabled();expect(state.commands).toHaveLength(0);
 await page.locator('#ai-assistant-cost').check();await page.locator('#ai-assistant-send').click();await expect(page.locator('#ai-assistant-messages')).toContainText('Literal <img');expect(await page.evaluate(()=>window.assistantXss)).toBeUndefined();expect(await page.locator('#ai-assistant-messages img').count()).toBe(0);
 expect(state.commands[0].body.confirm_cost).toBe(true);await expect(page.locator('#ai-assistant-cost')).toBeChecked();await expect(page.locator('#ai-assistant-cost').locator('..')).toBeHidden();
 for(const theme of ['light','dark']){await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);const box=await page.locator('#ai-assistant-panel').boundingBox();expect(box.x).toBeGreaterThanOrEqual(0);expect(box.x+box.width).toBeLessThanOrEqual(width+1);expect(box.y+box.height).toBeLessThanOrEqual(901);await page.screenshot({path:testInfo.outputPath('assistant-'+theme+'-'+width+'.png'),fullPage:true});}
 const before=state.reads.length;await page.locator('#ai-assistant-close').click();await expect(page.locator('#ai-assistant-panel')).toBeHidden();await page.waitForTimeout(2300);expect(state.reads.length).toBe(before);expect(errors).toEqual([]);
});

for(const width of [1280,390])test('private shortcut CRUD only drafts a message and collapsed options preserve model selection at '+width+'px',async({page},info)=>{
 await page.setViewportSize({width,height:900});const errors=[];page.on('pageerror',error=>errors.push(error.message));const {state}=await setup(page);
 await expect(page.locator('#ai-assistant-options')).not.toHaveAttribute('open','');await expect(page.locator('#ai-assistant-provider')).toBeHidden();await expect(page.locator('#ai-assistant-recent')).toBeVisible();await expect(page.locator('#ai-assistant-week')).toBeVisible();
 await page.locator('#ai-assistant-options>summary').click();await page.locator('#ai-assistant-model').fill('chosen-model');await page.locator('#ai-assistant-shortcut-new').click();
 const name='My <img src=x onerror=alert(1)>',prompt='Review the last 10 dialogues and list spelling issues.';
 await page.locator('#ai-assistant-shortcut-name').fill(name);await page.locator('#ai-assistant-shortcut-prompt').fill(prompt);await page.locator('#ai-assistant-shortcut-form [type=submit]').click();await expect(page.locator('#ai-assistant-custom-quick button')).toHaveText(name);await expect(page.locator('#ai-assistant-custom-quick img')).toHaveCount(0);
 await page.locator('#ai-assistant-options>summary').click();await page.locator('#ai-assistant-cost').check();await page.locator('#ai-assistant-custom-quick button').click();await expect(page.locator('#ai-assistant-message')).toHaveValue(prompt);await expect(page.locator('#ai-assistant-cost')).toBeChecked();await expect(page.locator('#ai-assistant-send')).toBeEnabled();await expect(page.locator('#ai-assistant-model')).toHaveValue('chosen-model');expect(state.commands).toHaveLength(0);
 await page.screenshot({path:info.outputPath('assistant-custom-button-'+width+'.png'),fullPage:true});
 await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());if(await page.locator('#mobile-tools-toggle').isVisible())await page.locator('#mobile-tools-toggle').click();await page.locator('#ai-assistant-toggle').click();await expect(page.locator('#ai-assistant-custom-quick button')).toHaveText(name);await page.locator('#ai-assistant-options>summary').click();await page.locator('.sn-ai-assistant-shortcut-row').filter({hasText:name}).locator('[data-shortcut-action=edit]').click();await page.locator('#ai-assistant-shortcut-name').fill('My spelling review');await page.locator('#ai-assistant-shortcut-prompt').fill('Check spelling.');await page.locator('#ai-assistant-shortcut-form [type=submit]').click();await expect(page.locator('#ai-assistant-custom-quick button')).toHaveText('My spelling review');
 await page.locator('.sn-ai-assistant-shortcut-row').filter({hasText:'My spelling review'}).locator('[data-shortcut-action=delete]').click();await expect(page.locator('#ai-assistant-custom-quick')).toBeHidden();expect(state.commands).toHaveLength(0);expect(errors).toEqual([]);
});

test('session cost approval survives messages and reload but a new login requires approval again',async({page},info)=>{
 const {state}=await setup(page),cost=page.locator('#ai-assistant-cost'),consent=cost.locator('..');
 await page.locator('#ai-assistant-message').fill('First approved message.');await expect(consent).toBeVisible();await expect(cost).not.toBeChecked();
 await cost.check();await page.locator('#ai-assistant-options>summary').click();await page.locator('#ai-assistant-model').fill('chosen-model');await expect(cost).toBeChecked();
 await page.locator('#ai-assistant-options>summary').click();await page.locator('#ai-assistant-recent').click();await expect(cost).toBeChecked();
 await page.locator('#ai-assistant-send').click();await expect(page.locator('#ai-assistant-messages')).toContainText('Completed');await expect(consent).toBeHidden();
 await page.locator('#ai-assistant-message').fill('Second message without another checkbox.');await expect(page.locator('#ai-assistant-send')).toBeEnabled();await page.locator('#ai-assistant-send').click();
 await expect.poll(()=>state.commands.filter(row=>row.path==='turns').length).toBe(2);await expect(page.locator('#ai-assistant-message')).toHaveValue('');
 await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());if(await page.locator('#mobile-tools-toggle').isVisible())await page.locator('#mobile-tools-toggle').click();await page.locator('#ai-assistant-toggle').click();
 await expect(consent).toBeHidden();await expect(cost).toBeChecked();await page.locator('#ai-assistant-message').fill('Third message after reload.');await expect(page.locator('#ai-assistant-send')).toBeEnabled();await page.locator('#ai-assistant-send').click();
 await expect.poll(()=>state.commands.filter(row=>row.path==='turns').length).toBe(3);expect(state.commands.filter(row=>row.path==='turns').every(row=>row.body.confirm_cost===true)).toBe(true);
 expect(await page.evaluate(()=>Object.keys(localStorage).filter(key=>/cost|approval|consent/i.test(key)))).toEqual([]);
 await page.screenshot({path:info.outputPath('assistant-session-approved.png')});
 state.costApproved=false;state.items=[];await page.goto(origin+'/__fixture_login?user=1');await page.evaluate(()=>scriptNekoTestDOM.ready());if(await page.locator('#mobile-tools-toggle').isVisible())await page.locator('#mobile-tools-toggle').click();await page.locator('#ai-assistant-toggle').click();
 await expect(consent).toBeVisible();await expect(cost).not.toBeChecked();await page.locator('#ai-assistant-message').fill('A fresh login needs fresh approval.');await expect(page.locator('#ai-assistant-send')).toBeDisabled();
});

for(const width of [1280,390])test('compact header quota, shortcut options and contextual Madman work by keyboard at '+width+'px',async({page},info)=>{
 await page.setViewportSize({width,height:844});const errors=[],external=[],automation=[];page.on('pageerror',error=>errors.push(error.message));page.on('request',request=>{if(new URL(request.url()).hostname!=='127.0.0.1')external.push(request.url());});const {state,pid}=await setup(page);
 const panel=page.locator('#ai-assistant-panel'),quota=page.locator('#ai-assistant-quota'),summary=quota.locator('summary'),budget=page.locator('#ai-assistant-budget'),pencil=page.locator('#ai-assistant-shortcut-open'),options=page.locator('#ai-assistant-options');
 await expect(panel.locator('[data-i18n="aiAssistant.private"]')).toHaveCount(0);await expect(budget).toBeHidden();await expect(pencil).toHaveCount(0);await expect(summary).toHaveAccessibleName('Limits');await expect(summary).toHaveAccessibleDescription(expectedBudget);
 const before=await page.locator('#ai-assistant-messages').boundingBox();await summary.focus();await page.keyboard.press('Enter');await expect(budget).toBeVisible();await expect(budget).toHaveText(expectedBudget);
 const after=await page.locator('#ai-assistant-messages').boundingBox(),bounds=await budget.boundingBox();
 // The expanded header reserves room for the quota above the messages.
 expect(after.x).toBe(before.x);expect(after.width).toBe(before.width);
 expect(after.y+after.height).toBeCloseTo(before.y+before.height,1);
 expect(after.height).toBeGreaterThan(0);expect(bounds.y+bounds.height).toBeLessThanOrEqual(after.y);
 expect(bounds.x).toBeGreaterThanOrEqual(0);expect(bounds.x+bounds.width).toBeLessThanOrEqual(width);await page.screenshot({path:info.outputPath('compact-quota-'+width+'.png')});
 await page.keyboard.press('Escape');await expect(quota).not.toHaveAttribute('open','');await expect(panel).toBeVisible();await expect(summary).toBeFocused();
 await expect.poll(()=>page.locator('#ai-assistant-messages').boundingBox()).toEqual(before);
 await options.locator('summary').focus();await page.keyboard.press('Space');await expect(options).toHaveAttribute('open','');await page.locator('[data-shortcut-action=edit]').first().click();await expect(page.locator('#ai-assistant-shortcut-form')).toBeVisible();
 await page.locator('#ai-assistant-shortcut-name').fill('My review');await page.locator('#ai-assistant-shortcut-prompt').fill('Only draft this review.');await page.locator('#ai-assistant-shortcut-form [type=submit]').click();await options.locator('summary').focus();await page.keyboard.press('Enter');await expect(options).not.toHaveAttribute('open','');await expect(page.locator('#ai-assistant-recent')).toHaveText('My review');await page.locator('#ai-assistant-recent').click();await expect(page.locator('#ai-assistant-message')).toHaveValue('Only draft this review.');expect(state.commands).toHaveLength(0);
 await options.locator('summary').click();await page.locator('#ai-assistant-shortcut-new').click();await page.locator('#ai-assistant-shortcut-name').fill('New quick check');await page.locator('#ai-assistant-shortcut-prompt').fill('Draft the new request.');await page.locator('#ai-assistant-shortcut-form [type=submit]').click();await options.locator('summary').click();await expect(page.locator('#ai-assistant-custom-quick button')).toHaveText('New quick check');
 state.graphics=true;await page.evaluate(()=>ScriptNekoAiAssistant.init().refresh());const attach=await page.locator('#ai-assistant-attach').boundingBox(),clip=await page.locator('#ai-assistant-attach svg').boundingBox();expect(Math.abs(attach.x+attach.width/2-clip.x-clip.width/2)).toBeLessThan(1);expect(Math.abs(attach.y+attach.height/2-clip.y-clip.height/2)).toBeLessThan(1);
 for(const theme of ['light','dark']){await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);const box=await panel.boundingBox();expect(box.x+box.width).toBeLessThanOrEqual(width+1);expect(box.y+box.height).toBeLessThanOrEqual(845);await page.screenshot({path:info.outputPath('compact-assistant-'+theme+'-'+width+'.png')});}
 state.budget.account.used.daily_calls=10;await page.evaluate(()=>ScriptNekoAiAssistant.init().refresh());await expect(quota).toHaveAttribute('data-limited','');await expect(summary).toHaveAttribute('title',/0 calls remaining/);await expect(page.locator('#ai-assistant-send')).toBeDisabled();expect(state.commands).toHaveLength(0);
 await page.locator('#ai-assistant-close').click();await expect(panel).toBeHidden();
 await page.route('**/api/v1/projects/'+pid+'/automation/**',async route=>{const request=route.request(),path=new URL(request.url()).pathname;automation.push({path,method:request.method()});await route.fulfill({status:200,json:path.endsWith('/config')?{success:true,providers:[],defaults:{}}:{success:true,runs:[]}});});
 await expect(page.locator('.sn-dialogue-footer [data-automation-open]')).toHaveCount(0);await projectTab(page,'translator',{keyboard:true});await page.locator('#ai-team-tab').click();const madman=page.locator('#ai-team-workspace [data-automation-open]');await expect(madman).toBeVisible();await expect(madman).toHaveAccessibleName('✦ Madman');await expect(madman).toHaveAttribute('aria-haspopup','dialog');await madman.focus();await page.keyboard.press('Enter');await expect(page.locator('#project-automation-dialog')).toBeVisible();await expect.poll(()=>automation.length).toBeGreaterThanOrEqual(2);expect(automation.every(request=>request.method==='GET')).toBe(true);await page.screenshot({path:info.outputPath('contextual-madman-'+width+'.png')});await page.locator('[data-automation-close]').click();expect(external).toEqual([]);expect(errors).toEqual([]);
});

test('assistant snapshots the canonical current dialogue and waits for its pending saved translation',async({page})=>{
 const {state}=await setup(page),first=await page.evaluate(()=>scriptNekoTestHTTP.current());let release;
 const gate=new Promise(resolve=>{release=resolve;}),path='**/documents/'+first.document_id+'/entries/'+first.id;
 let saving=false;await page.route(path,async route=>{if(route.request().method()!=='PATCH')return route.fallback();saving=true;await gate;return route.fallback();});
 const changed='Assistant selected dialogue '+Date.now();
 try{
  await page.locator('#ai-assistant-message').fill('Check this dialogue.');await page.locator('#tgt-ta').fill(changed);await page.locator('#ai-assistant-cost').check();await page.locator('#ai-assistant-send').click();
  await expect.poll(()=>saving).toBe(true);expect(state.commands.filter(row=>row.path==='turns')).toHaveLength(0);release();
  await expect.poll(()=>state.commands.filter(row=>row.path==='turns').length).toBe(1);await expect(page.locator('#ai-assistant-message')).toHaveValue('');
  expect(state.commands[0].body.selected_dialogue).toEqual({document_id:first.document_id,entry_id:first.id});
  expect((await page.evaluate(()=>scriptNekoTestHTTP.current())).target_text).toBe(changed);
  await page.locator('#tgt-ta').fill(first.target_text);expect(await page.evaluate(original=>scriptNekoTestDOM.saveCurrent(original),first.target_text)).toBe(true);
  await page.evaluate(()=>scriptNekoTestDOM.selectIndex(1));const second=await page.evaluate(()=>scriptNekoTestHTTP.current());expect(second.id).not.toBe(first.id);
  await page.locator('#ai-assistant-message').fill('Now check the next dialogue.');await page.locator('#ai-assistant-send').click();await expect.poll(()=>state.commands.filter(row=>row.path==='turns').length).toBe(2);
  expect(state.commands[1].body.selected_dialogue).toEqual({document_id:second.document_id,entry_id:second.id});expect(Object.keys(state.commands[1].body.selected_dialogue).sort()).toEqual(['document_id','entry_id']);
 }finally{release();await page.unroute(path);await page.locator('#ai-assistant-close').click();await page.evaluate(()=>scriptNekoTestDOM.selectIndex(0));if(await page.locator('#tgt-ta').inputValue()!==first.target_text)expect(await page.evaluate(original=>scriptNekoTestDOM.saveCurrent(original),first.target_text)).toBe(true);}
});

test('default quick buttons can be edited or deleted permanently and edited prompts send no hidden quick action',async({page})=>{
 const {state}=await setup(page);await page.locator('#ai-assistant-options>summary').click();const rows=page.locator('.sn-ai-assistant-shortcut-row');await expect(rows).toHaveCount(2);
 await rows.first().locator('[data-shortcut-action=edit]').click();await page.locator('#ai-assistant-shortcut-name').fill('My glossary check');await page.locator('#ai-assistant-shortcut-prompt').fill('Check the glossary for duplicate terms.');await page.locator('#ai-assistant-shortcut-form [type=submit]').click();
 await page.locator('#ai-assistant-options>summary').click();await page.locator('#ai-assistant-cost').check();await page.locator('#ai-assistant-recent').click();await expect(page.locator('#ai-assistant-message')).toHaveValue('Check the glossary for duplicate terms.');await expect(page.locator('#ai-assistant-cost')).toBeChecked();expect(state.commands).toHaveLength(0);
 await page.locator('#ai-assistant-cost').check();await page.locator('#ai-assistant-send').click();await expect(page.locator('#ai-assistant-messages')).toContainText('Completed');expect(state.commands[0].body.quick_action).toBeUndefined();
 await page.locator('#ai-assistant-options>summary').click();await rows.first().locator('[data-shortcut-action=delete]').click();await rows.first().locator('[data-shortcut-action=delete]').click();await expect(page.locator('#ai-assistant-builtin-quick')).toBeHidden();await expect(rows).toHaveCount(0);
 await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await page.locator('#ai-assistant-toggle').click();await expect(page.locator('#ai-assistant-recent')).toHaveCount(0);await expect(page.locator('#ai-assistant-week')).toHaveCount(0);await expect(page.locator('#ai-assistant-builtin-quick')).toBeHidden();expect(state.commands).toHaveLength(1);
});

async function canonicalDialogue(page,pid){return page.evaluate(async pid=>{const files=await scriptNekoApi.request('/api/v1/projects/'+pid+'/files'),file=files.files.find(item=>item.document_id&&!item.missing);const rows=await scriptNekoApi.request('/api/v1/projects/'+pid+'/documents/'+file.document_id+'/entries?limit=50&offset=0');return {file,entry:rows.dialogues[0]};},pid);}

async function sendNavigation(page,state,navigation,extra={}){
 state.next={navigation,...extra};await page.locator('#ai-assistant-message').fill('Open the requested project item automatically.');await page.locator('#ai-assistant-cost').check();await page.locator('#ai-assistant-send').click();
}
for(const kind of ['dialogue','document'])test('automatic navigation uses the canonical '+kind+' editor without closing the chat',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));const {state,pid}=await setup(page),{file}=await canonicalDialogue(page,pid);
 const target=await page.evaluate(async({pid,documentId})=>(await scriptNekoApi.request('/api/v1/projects/'+pid+'/documents/'+documentId+'/entries?limit=3&offset=0')).dialogues[1],{pid,documentId:file.document_id});
 if(kind==='document')await page.evaluate(()=>ScriptNekoWorkspace.init().select('tasks'));
 await sendNavigation(page,state,{project_id:pid,kind,document_id:file.document_id,file_key:file.file_key,...(kind==='dialogue'?{entry_id:target.id}:{})});
 await expect.poll(()=>state.reads.filter(value=>value.endsWith('/navigation')).length).toBe(1);await expect(page.locator('body')).toHaveAttribute('data-v3-tab','editor');
 if(kind==='dialogue')await expect(page.locator('#meta-key')).toHaveText(String(target.unit_id));
 else expect((await page.evaluate(()=>scriptNekoTestHTTP.current())).document_id).toBe(file.document_id);
 await expect(page.locator('#ai-assistant-panel')).toBeVisible();await page.evaluate(()=>ScriptNekoAiAssistant.init().refresh());expect(state.reads.filter(value=>value.endsWith('/navigation'))).toHaveLength(1);expect(errors).toEqual([]);
});
test('automatic navigation opens a task through its existing project owner',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));const {state,pid}=await setup(page);
 const created=await page.evaluate(async pid=>scriptNekoApi.request('/api/v1/projects/'+pid+'/tasks',{method:'POST',json:{command_version:2,operation_id:scriptNekoApi.operationId(),title:'Automatic typed navigation task',body:'Synthetic task target',category:'other'}}),pid);
 await sendNavigation(page,state,{project_id:pid,kind:'task',task_id:created.task_id});
 await expect(page.locator('body')).toHaveAttribute('data-v3-tab','tasks');await expect(page.locator('#tasks-detail-title')).toHaveText('Automatic typed navigation task');await expect(page.locator('#ai-assistant-panel')).toBeVisible();expect(errors).toEqual([]);
});
test('automatic navigation maps the translation module through the workspace owner',async({page})=>{
 const {state,pid}=await setup(page);await sendNavigation(page,state,{project_id:pid,kind:'module',module:'translation'});
 await expect(page.locator('body')).toHaveAttribute('data-v3-tab','translator');await expect(page.locator('#ai-assistant-panel')).toBeVisible();expect(state.commands.filter(row=>row.path==='turns')).toHaveLength(1);
});
test('automatic navigation preserves an unsaved dialogue and explains why it stayed selected',async({page})=>{
 const {state,pid}=await setup(page),first=await page.evaluate(()=>scriptNekoTestHTTP.current()),{file}=await canonicalDialogue(page,pid);let release;
 const gate=new Promise(resolve=>{release=resolve;}),route='**/documents/'+first.document_id+'/entries/'+first.id;
 await page.route(route,async request=>{if(request.request().method()!=='PATCH')return request.fallback();await gate;return request.fallback();});
 try{
  await sendNavigation(page,state,{project_id:pid,kind:'module',module:'translation'},{state:'queued'});await expect(page.locator('#ai-assistant-messages')).toContainText('Queued');
  await page.locator('#tgt-ta').fill('Synthetic human draft while the assistant is working.');state.items[0].state='completed';await page.evaluate(()=>ScriptNekoAiAssistant.init().refresh());
  await expect(page.locator('#ai-assistant-status')).toHaveText('Unsaved changes.');await expect(page.locator('body')).toHaveAttribute('data-v3-tab','editor');
  await expect(page.locator('#tgt-ta')).toHaveValue('Synthetic human draft while the assistant is working.');expect((await page.evaluate(()=>scriptNekoTestHTTP.current())).id).toBe(first.id);await expect(page.locator('#ai-assistant-panel')).toBeVisible();
 }finally{release();await page.unroute(route);expect(await page.evaluate(original=>scriptNekoTestDOM.saveCurrent(original),first.target_text)).toBe(true);}
});
test('automatic navigation preserves an unfinished task form',async({page})=>{
 const {state,pid}=await setup(page);await sendNavigation(page,state,{project_id:pid,kind:'module',module:'translation'},{state:'queued'});await expect(page.locator('#ai-assistant-messages')).toContainText('Queued');
 await page.evaluate(()=>ScriptNekoEditor.actions.openNewTaskForm());await page.locator('#tasks-new-title').fill('Unsaved human task intention');state.items[0].state='completed';await page.evaluate(()=>ScriptNekoAiAssistant.init().refresh());
 await expect(page.locator('#ai-assistant-status')).toHaveText('Unsaved changes.');await expect(page.locator('body')).toHaveAttribute('data-v3-tab','tasks');await expect(page.locator('#tasks-new-title')).toHaveValue('Unsaved human task intention');await expect(page.locator('#ai-assistant-panel')).toBeVisible();
});
test('automatic navigation preserves task metadata retained in an inactive panel',async({page})=>{
 const {state,pid}=await setup(page),ids=await page.evaluate(async pid=>{const create=title=>scriptNekoApi.request('/api/v1/projects/'+pid+'/tasks',{method:'POST',json:{command_version:2,operation_id:scriptNekoApi.operationId(),title,body:'Synthetic navigation guard',category:'other'}});return[(await create('Retained edit task')).task_id,(await create('Different navigation task')).task_id];},pid);
 await sendNavigation(page,state,{project_id:pid,kind:'task',task_id:ids[1]},{state:'queued'});await expect(page.locator('#ai-assistant-messages')).toContainText('Queued');
 await page.evaluate(id=>ScriptNekoEditor.actions.openTask(id),ids[0]);await page.locator('#tasks-detail-edit-btn').click();await page.locator('#tasks-edit-title').fill('Human title retained while task panel is hidden');
 await page.evaluate(()=>ScriptNekoWorkspace.init().select('editor'));state.items[0].state='completed';await page.evaluate(()=>ScriptNekoAiAssistant.init().refresh());
 await expect(page.locator('#ai-assistant-status')).toHaveText('Unsaved changes.');await expect(page.locator('body')).toHaveAttribute('data-v3-tab','editor');await expect(page.locator('#tasks-edit-title')).toHaveValue('Human title retained while task panel is hidden');
 await page.evaluate(()=>ScriptNekoWorkspace.init().select('tasks'));await expect(page.locator('#tasks-edit-title')).toBeVisible();await expect(page.locator('#tasks-edit-title')).toHaveValue('Human title retained while task panel is hidden');
});
const dialogueEvidence=entry=>Object.fromEntries(['id','document_id','unit_id','source_text','target_text','speaker','revision'].map(key=>[key,entry[key]]));
async function sendSynthetic(page){await page.locator('#ai-assistant-message').fill('Summarize this task and improve the related dialogue.');await page.locator('#ai-assistant-cost').check();await page.locator('#ai-assistant-send').click();await expect(page.locator('[data-assistant-action=apply]')).toHaveCount(1);}
async function realEdit(page,pid,entry,target,operationId){const csrf=await page.locator('meta[name=csrf-token]').getAttribute('content');return page.request.patch(origin+'/api/v1/projects/'+pid+'/documents/'+entry.document_id+'/entries/'+entry.id,{headers:{'X-CSRF-Token':csrf},data:{operation_id:operationId,expected_revision:entry.revision,changes:{target_text:target}}});}
for(const width of [1280,390])test('task and reply evidence, on-demand budget and before-after changes require explicit approval at '+width+'px',async({page},info)=>{
 await page.setViewportSize({width,height:900});const errors=[],external=[];page.on('pageerror',error=>errors.push(error.message));page.on('request',request=>{if(new URL(request.url()).hostname!=='127.0.0.1')external.push(request.url());});const {state,pid}=await setup(page),{entry}=await canonicalDialogue(page,pid);
 const taskEvidence=await page.evaluate(async({pid,entry})=>{const base='/api/v1/projects/'+pid,created=await scriptNekoApi.request(base+'/tasks',{method:'POST',json:{command_version:2,operation_id:scriptNekoApi.operationId(),title:'Synthetic terminology review',body:'Keep the Star Compass name consistent. Literal <svg onload="window.taskFactXss=true">.',category:'proofreading',document_id:entry.document_id,entry_id:entry.id}});await scriptNekoApi.request(base+'/tasks/'+created.task_id+'/comments',{method:'POST',json:{operation_id:scriptNekoApi.operationId(),text:'Reply: use Gwiezdny Kompas; preserve {coins}.'}});const task=await scriptNekoApi.request(base+'/tasks/'+created.task_id),replies=await scriptNekoApi.request(base+'/tasks/'+created.task_id+'/comments?limit=10&offset=0');return {kind:'task_details',task:{id:task.task.id,title:task.task.title,description:task.task.body},replies:replies.comments.map(row=>({id:row.id,text:row.body})),counts:{replies:replies.total},truncated:false};},{pid,entry});
 expect(taskEvidence.replies[0].text).toContain('Gwiezdny Kompas');const proposed='Guard the Gwiezdny Kompas and keep {coins} coins. [UI '+width+']';
 state.next={answer:'The task requests consistent naming. '+taskEvidence.replies[0].text,proposals:[{entry_id:entry.id,expected_revision:entry.revision,target_text:proposed,rationale:'Use the terminology requested in the task reply.'}],facts:{task_details:taskEvidence,dialogue_details:{kind:'dialogue_details',dialogues:[dialogueEvidence(entry)]}}};
 state.apply=async(route,body)=>{const response=await realEdit(page,pid,entry,proposed,body.operation_id),result=await response.json();expect(response.status()).toBe(200);const changes={proposal_indexes:body.proposal_indexes,entries:result.entries};state.items[0].review_result={changes};await route.fulfill({status:200,json:{success:true,operation_id:body.operation_id,...changes}});};
 await page.locator('#ai-assistant-quota>summary').click();await expect(page.locator('#ai-assistant-budget')).toBeVisible();await expect(page.locator('#ai-assistant-budget')).toHaveText(expectedBudget);await sendSynthetic(page);await expect(page.locator('#ai-assistant-messages')).toContainText('Gwiezdny Kompas');
 await page.locator('.sn-ai-assistant-suggestions > summary').click();const comparison=page.locator('.sn-ai-assistant-comparison');await expect(comparison.locator('div').first()).toContainText(entry.target_text||'');await expect(comparison.locator('div').last()).toContainText(proposed);
 const facts=page.locator('.sn-ai-assistant-evidence').filter({has:page.locator('.sn-ai-technical')});
 await facts.locator(':scope > summary').click();await facts.locator('.sn-ai-technical > summary').click();
 const raw=facts.locator('.sn-ai-technical > pre');await expect(raw).toBeVisible();
 const evidence=JSON.parse(await raw.textContent());expect(evidence.task_details.task.description).toBe(taskEvidence.task.description);expect(evidence.task_details.replies[0].text).toBe(taskEvidence.replies[0].text);expect(await page.evaluate(()=>window.taskFactXss)).toBeUndefined();await expect(page.locator('#ai-assistant-messages svg[onload]')).toHaveCount(0);
 await page.locator('[data-assistant-action=apply]').click();await expect(page.locator('.sn-confirm-dialog')).toBeVisible();expect(state.commands.filter(item=>item.path.endsWith('/apply'))).toHaveLength(0);await page.locator('.sn-confirm-dialog .btn-secondary').click();expect((await canonicalDialogue(page,pid)).entry.target_text).toBe(entry.target_text);expect(state.commands.filter(item=>item.path.endsWith('/apply'))).toHaveLength(0);
 await page.locator('[data-assistant-action=apply]').click();await expect(page.locator('.sn-confirm-dialog')).toBeVisible();await page.locator('.sn-confirm-dialog .btn-primary').click();await expect(page.locator('[data-proposal-index="0"]')).toBeDisabled();await expect(page.locator('[data-assistant-action=apply]')).toBeDisabled();await expect(page.locator('#ai-assistant-status')).toHaveText(await page.evaluate(()=>I18N.t('aiAssistant.changesApplied')));const after=(await canonicalDialogue(page,pid)).entry;expect(after.target_text).toBe(proposed);expect(after.revision).toBe(entry.revision+1);
 const applied=state.commands.find(item=>item.path.endsWith('/apply'));expect(applied.body.confirm).toBe(true);expect(applied.body.proposal_indexes).toEqual([0]);expect(state.commands.filter(item=>item.path==='turns')).toHaveLength(1);expect(external).toEqual([]);expect(errors).toEqual([]);await page.screenshot({path:info.outputPath('assistant-task-apply-'+width+'.png'),fullPage:true});
});
test('a concurrent human edit rejects direct assistant changes without success, overwrite or automatic retry',async({page})=>{
 const {state,pid}=await setup(page),{entry}=await canonicalDialogue(page,pid),candidate='Synthetic assistant replacement';state.next={answer:'One suggested revision.',proposals:[{entry_id:entry.id,expected_revision:entry.revision,target_text:candidate,rationale:'Synthetic suggestion.'}],facts:{dialogue_details:{kind:'dialogue_details',dialogues:[dialogueEvidence(entry)]}}};
 state.apply=async(route,body)=>{const response=await realEdit(page,pid,entry,candidate,body.operation_id);expect(response.status()).toBe(409);await route.fulfill({status:409,json:await response.json()});};
 await sendSynthetic(page);await page.locator('.sn-ai-assistant-suggestions > summary').click();const human='A newer human translation '+Date.now();const changed=await realEdit(page,pid,entry,human,crypto.randomUUID().replaceAll('-',''));expect(changed.status()).toBe(200);
 await page.locator('[data-assistant-action=apply]').click();await page.locator('.sn-confirm-dialog .btn-primary').click();await expect(page.locator('#ai-assistant-status')).not.toBeEmpty();const success=await page.evaluate(()=>I18N.t('aiAssistant.changesApplied'));await expect(page.locator('#ai-assistant-status')).not.toHaveText(success);await expect(page.locator('#ai-assistant-pending')).toBeHidden();
 expect((await canonicalDialogue(page,pid)).entry.target_text).toBe(human);expect(state.commands.filter(item=>item.path.endsWith('/apply'))).toHaveLength(1);expect(state.commands.filter(item=>item.path==='turns')).toHaveLength(1);await expect(page.locator('[data-assistant-action=apply]')).toBeEnabled();
});
test('lost admission survives reload and only an explicit identical retry checks its receipt',async({page})=>{
 const {state}=await setup(page);state.lose=true;await page.locator('#ai-assistant-message').fill('What changed?');await page.locator('#ai-assistant-cost').check();await page.locator('#ai-assistant-send').click();await expect(page.locator('#ai-assistant-pending')).toBeVisible();const sent=state.commands[0];
 await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await page.locator('#ai-assistant-toggle').click();await expect(page.locator('#ai-assistant-pending')).toBeVisible();expect(state.commands).toHaveLength(1);await page.locator('#ai-assistant-retry').click();await expect(page.locator('#ai-assistant-pending')).toBeHidden();expect(state.commands).toHaveLength(2);expect(state.commands[1]).toEqual(sent);expect(state.items).toHaveLength(1);
});

test('a pending admission from an earlier login waits for fresh consent and preserves the exact original selection',async({page})=>{
 const {state}=await setup(page);state.lose=true;await page.locator('#ai-assistant-message').fill('Check this selected dialogue once.');await page.locator('#ai-assistant-cost').check();await page.locator('#ai-assistant-send').click();await expect(page.locator('#ai-assistant-pending')).toBeVisible();const sent=structuredClone(state.commands[0]);
 state.costApproved=false;await page.goto(origin+'/__fixture_login?user=1');await page.evaluate(()=>scriptNekoTestDOM.ready());await page.locator('#ai-assistant-toggle').click();
 await expect(page.locator('#ai-assistant-pending')).toBeVisible();await expect(page.locator('#ai-assistant-cost').locator('..')).toBeVisible();await expect(page.locator('#ai-assistant-cost')).not.toBeChecked();await expect(page.locator('#ai-assistant-retry')).toBeDisabled();expect(state.commands).toHaveLength(1);
 await page.evaluate(()=>scriptNekoTestDOM.selectIndex(1));const current=await page.evaluate(()=>scriptNekoTestHTTP.current());expect(current.id).not.toBe(sent.body.selected_dialogue.entry_id);
 await page.locator('#ai-assistant-cost').check();await expect(page.locator('#ai-assistant-retry')).toBeEnabled();await page.locator('#ai-assistant-retry').click();await expect(page.locator('#ai-assistant-pending')).toBeHidden();
 expect(state.commands).toHaveLength(2);expect(state.commands[1]).toEqual(sent);await expect(page.locator('#ai-assistant-cost').locator('..')).toBeHidden();expect(state.items).toHaveLength(1);
});

test('navigation during a pending selected-dialogue save keeps the selection captured when send was clicked',async({page})=>{
 const {state}=await setup(page),first=await page.evaluate(()=>scriptNekoTestHTTP.current());let release;const gate=new Promise(resolve=>{release=resolve;}),path='**/documents/'+first.document_id+'/entries/'+first.id;let saving=false;
 await page.route(path,async route=>{if(route.request().method()!=='PATCH')return route.fallback();saving=true;await gate;return route.fallback();});
 try{
  await page.locator('#ai-assistant-message').fill('Review the dialogue visible at send time.');await page.locator('#tgt-ta').fill('Synthetic captured dialogue '+Date.now());await page.locator('#ai-assistant-cost').check();await page.locator('#ai-assistant-send').click();await expect.poll(()=>saving).toBe(true);
  await page.evaluate(()=>scriptNekoTestDOM.selectIndex(1));const next=await page.evaluate(()=>scriptNekoTestHTTP.current());expect(next.id).not.toBe(first.id);expect(state.commands).toHaveLength(0);await expect(page.locator('#ai-assistant-send')).toBeDisabled();release();
  await expect.poll(()=>state.commands.length).toBe(1);await expect(page.locator('#ai-assistant-message')).toHaveValue('');expect(state.commands[0].body.selected_dialogue).toEqual({document_id:first.document_id,entry_id:first.id});expect((await page.evaluate(()=>scriptNekoTestHTTP.current())).id).toBe(next.id);
 }finally{release();await page.unroute(path);await page.locator('#ai-assistant-close').click();await page.evaluate(()=>scriptNekoTestDOM.selectIndex(0));expect(await page.evaluate(original=>scriptNekoTestDOM.saveCurrent(original),first.target_text)).toBe(true);}
});

test('a failed selected-dialogue save keeps the draft and prevents assistant admission',async({page})=>{
 const {state}=await setup(page),first=await page.evaluate(()=>scriptNekoTestHTTP.current()),path='**/documents/'+first.document_id+'/entries/'+first.id,changed='Unsaved synthetic selection '+Date.now();
 await page.route(path,async route=>route.request().method()==='PATCH'?route.fulfill({status:503,json:{success:false,code:'temporarily_unavailable',error:'Synthetic save failure'}}):route.fallback());
 try{
  await page.locator('#ai-assistant-message').fill('Review this unsaved dialogue.');await page.locator('#tgt-ta').fill(changed);await page.locator('#ai-assistant-cost').check();await page.locator('#ai-assistant-send').click();
  await expect(page.locator('#ai-assistant-status')).toHaveText(await page.evaluate(()=>I18N.t('aiAssistant.sendFailed')));expect(state.commands).toHaveLength(0);await expect(page.locator('#ai-assistant-pending')).toBeHidden();await expect(page.locator('#tgt-ta')).toHaveValue(changed);await expect(page.locator('#ai-assistant-message')).toHaveValue('Review this unsaved dialogue.');
 }finally{await page.unroute(path);await page.locator('#ai-assistant-close').click();expect(await page.evaluate(original=>scriptNekoTestDOM.saveCurrent(original),first.target_text)).toBe(true);}
});
test('weekly action sends explicit local-week UTC instants and enablement closes the panel',async({page})=>{
 const {state}=await setup(page);await page.locator('#ai-assistant-week').click();await page.locator('#ai-assistant-cost').check();await page.locator('#ai-assistant-send').click();await expect(page.locator('#ai-assistant-messages')).toContainText('Completed');const body=state.commands[0].body;expect(body.quick_action).toBe('weekly_progress');expect(body.period.start.endsWith('Z')).toBe(true);expect(body.period.end.endsWith('Z')).toBe(true);
 await page.evaluate(()=>window.dispatchEvent(new CustomEvent('ai-assistant:enabled',{detail:false})));await expect(page.locator('#ai-assistant-panel')).toBeHidden();await expect(page.locator('#ai-assistant-toggle')).toBeHidden();expect(state.commands).toHaveLength(1);
});
test('retired review buttons cannot write translations and historical review evidence leaves selected changes available',async({page})=>{
 const {state}=await setup(page);await page.locator('#ai-assistant-message').fill('Suggest improvements.');await page.locator('#ai-assistant-cost').check();await page.locator('#ai-assistant-send').click();await expect(page.locator('#ai-assistant-messages')).toContainText('Completed');state.items[0].proposals=[{entry_id:1,expected_revision:0,target_text:'Suggested replacement',rationale:'Consistent wording.'}];state.items[0].tag_suggestions=[{document_id:'c'.repeat(32),entry_id:1,expected_tag_revision:0,tag_ids:['d'.repeat(32)]}];state.items[0].facts.tag_catalog={kind:'tag_catalog',tags:[{id:'d'.repeat(32),name:'Item name'}]};await page.evaluate(()=>ScriptNekoAiAssistant.init().refresh());
 state.items[0].review_result={proposals:[{state:'created',run_id:'b'.repeat(32),document_id:'c'.repeat(32)}]};await page.evaluate(()=>ScriptNekoAiAssistant.init().refresh());
 expect(state.commands).toHaveLength(1);await page.locator('.sn-ai-assistant-suggestions > summary').first().click();await expect(page.locator('[data-assistant-action=proposals]')).toHaveCount(0);await expect(page.locator('[data-assistant-action=apply]')).toBeEnabled();
 await page.evaluate(turnId=>{const container=document.querySelector('.sn-ai-assistant-turn'),button=document.createElement('button');button.dataset.assistantAction='proposals';button.dataset.turnId=turnId;container.append(button);button.dispatchEvent(new MouseEvent('click',{bubbles:true}));button.remove();},identity);
 expect(state.commands).toHaveLength(1);await page.locator('.sn-ai-assistant-suggestions > summary').last().click();await page.locator('[data-assistant-action=tags]').click();await expect(page.locator('[data-assistant-action=tags]')).toBeDisabled();expect(state.commands.filter(command=>command.path.endsWith('/proposals'))).toHaveLength(0);expect(state.commands.filter(command=>command.path.endsWith('/apply'))).toHaveLength(0);expect(state.commands.filter(command=>command.path.endsWith('/tags'))).toHaveLength(1);
});

const menuPng=Buffer.from('iVBORw0KGgoAAAANSUhEUgAAABgAAAAQCAIAAACDRijCAAAAI0lEQVR4nGNsYGhgoAZgooopDKMGEQNGA5swGA0jwmDwhREA28wBIEuLvgoAAAAASUVORK5CYII=','base64');
async function createGraphic(page,pid,width){
 await page.evaluate(async pid=>{const base='/api/v1/projects/'+pid+'/features',flags=await scriptNekoApi.request(base);await scriptNekoApi.request(base,{method:'PATCH',json:{revision:flags.revision,allow_chat:flags.allow_chat,allow_user_uploads:flags.allow_user_uploads,stats_public:flags.stats_public,allow_graphics:true}});},pid);
 const csrf=await page.locator('meta[name=csrf-token]').getAttribute('content');
 const response=await page.request.post(origin+'/api/v1/projects/'+pid+'/graphics',{headers:{'X-CSRF-Token':csrf},multipart:{operation_id:crypto.randomUUID().replaceAll('-',''),name:'Menu <img src=x onerror="window.graphicFactXss=true"> '+width,source_text:'Start game',game_path:'ui/menu-'+width+'.png',file:{name:'menu.png',mimeType:'image/png',buffer:menuPng}}});expect(response.status()).toBe(200);return response.json();
}
test('automatic navigation opens the canonical graphic while keeping the chat open',async({page})=>{
 const errors=[];page.on('pageerror',e=>errors.push(e.message));const {state,pid}=await setup(page),created=await createGraphic(page,pid,'automatic-navigation');
 await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await page.locator('#ai-assistant-toggle').click();
 await sendNavigation(page,state,{project_id:pid,kind:'graphic',graphic_id:created.graphic.id});
 await expect(page.locator('body')).toHaveAttribute('data-v3-tab','graphics');await expect(page.locator('#graphics-detail-view')).toBeVisible();await expect.poll(()=>new URL(page.url()).hash).toContain('graphic='+created.graphic.id);await expect(page.locator('#ai-assistant-panel')).toBeVisible();expect(errors).toEqual([]);
});
test('automatic navigation preserves an unsaved graphic draft',async({page})=>{
 const {state,pid}=await setup(page),created=await createGraphic(page,pid,'automatic-dirty-navigation');await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await page.locator('#ai-assistant-toggle').click();
 await page.evaluate(async id=>{ScriptNekoWorkspace.init().select('graphics');await ScriptNekoProjectGraphics.init().navigate(id);},created.graphic.id);
 await sendNavigation(page,state,{project_id:pid,kind:'module',module:'translation'},{state:'queued'});await expect(page.locator('#ai-assistant-messages')).toContainText('Queued');
 await page.evaluate(()=>document.getElementById('graphics-details-tab').click());await page.locator('#graphics-name').fill('Unsaved human graphic name');state.items[0].state='completed';await page.evaluate(()=>ScriptNekoAiAssistant.init().refresh());
 await expect(page.locator('#ai-assistant-status')).toHaveText('Unsaved changes.');await expect(page.locator('body')).toHaveAttribute('data-v3-tab','graphics');await expect(page.locator('#graphics-name')).toHaveValue('Unsaved human graphic name');await expect(page.locator('#ai-assistant-panel')).toBeVisible();
});
test('automatic navigation preserves an existing graphic comment edit in an inactive panel',async({page})=>{
 const {state,pid}=await setup(page),first=await createGraphic(page,pid,'comment-edit-first'),second=await createGraphic(page,pid,'comment-edit-second');
 const commentId=await page.evaluate(async({pid,gid})=>{const base='/api/v1/projects/'+pid+'/graphics/'+gid+'/comments';await scriptNekoApi.request(base,{method:'POST',json:{operation_id:scriptNekoApi.operationId(),body:'Original navigation comment',version_id:null}});return(await scriptNekoApi.request(base+'?limit=30&offset=0')).comments.find(row=>row.body==='Original navigation comment').id;},{pid,gid:first.graphic.id});
 await page.reload();await page.evaluate(()=>scriptNekoTestDOM.ready());await page.locator('#ai-assistant-toggle').click();await page.evaluate(async id=>{ScriptNekoWorkspace.init().select('graphics');await ScriptNekoProjectGraphics.init().navigate(id);},first.graphic.id);
 await sendNavigation(page,state,{project_id:pid,kind:'graphic',graphic_id:second.graphic.id},{state:'queued'});await expect(page.locator('#ai-assistant-messages')).toContainText('Queued');
 await page.evaluate(()=>document.getElementById('graphics-comments-tab').click());const row=page.locator('#graphics-comments-list [data-comment-id="'+commentId+'"]');await row.getByRole('button',{name:'Edit',exact:true}).evaluate(button=>button.click());const input=row.locator('.sn-graphics-comment-edit textarea');await input.fill('Human inline comment draft that must survive.');
 await page.evaluate(()=>ScriptNekoWorkspace.init().select('editor'));state.items[0].state='completed';await page.evaluate(()=>ScriptNekoAiAssistant.init().refresh());
 await expect(page.locator('#ai-assistant-status')).toHaveText('Unsaved changes.');await expect(page.locator('body')).toHaveAttribute('data-v3-tab','editor');await expect(input).toHaveValue('Human inline comment draft that must survive.');await expect(page.locator('#ai-assistant-panel')).toBeVisible();
});
for(const width of [1280,390])test('selected graphic accepts a ten-image provider and rejects invalid capacity before paid consent at '+width+'px',async({page},info)=>{
 await page.setViewportSize({width,height:900});const errors=[];page.on('pageerror',error=>errors.push(error.message));const {state,pid}=await setup(page),created=await createGraphic(page,pid,width),asset=created.graphic;
 state.graphics=true;state.imageInput={max_images:10,max_bytes:131072,max_edge:1024,input_token_bound:2048,mime_types:['image/png','image/jpeg']};
 const localized={locale:'pl',revision:0,target_text:'',notes:'',status:'not_started',stale:false};const evidence={...asset,localization:localized};
 const proposal={graphic_id:asset.id,locale:'pl',expected_revision:0,expected_graphic_revision:asset.revision,expected_source_version_id:asset.current_source_version_id,target_text:'Rozpocznij grę',rationale:'A concise menu label.'};
 const graphicAction={name:'update_graphic_text',arguments:Object.fromEntries(Object.entries(proposal).filter(([key])=>key!=='rationale')),rationale:proposal.rationale};
 state.next={answer:'The selected image contains a game menu label.',graphics_actions:[graphicAction],facts:{selected_graphic:{kind:'graphic_details',graphic:evidence,image_evidence:{graphic_id:asset.id,version_id:created.version.id,resized_preview:true}}}};
 state.applyGraphics=async(route,body)=>{const csrf=await page.locator('meta[name=csrf-token]').getAttribute('content');const response=await page.request.patch(origin+'/api/v1/projects/'+pid+'/graphics/'+asset.id+'/localizations/pl',{headers:{'X-CSRF-Token':csrf},data:{operation_id:body.operation_id,expected_revision:0,expected_graphic_revision:asset.revision,expected_source_version_id:asset.current_source_version_id,target_text:proposal.target_text}});expect(response.status()).toBe(200);const saved=await response.json(),results=[{graphic_id:asset.id,locale:'pl',revision:saved.localization.revision,target_text:saved.localization.target_text}];state.items[0].review_result={graphics_actions:{action_indexes:body.action_indexes,results:results.map((result,index)=>({action_index:body.action_indexes[index],result}))}};await route.fulfill({status:200,json:{success:true,kind:'graphics_actions',turn_id:identity,operation_id:body.operation_id,action_indexes:body.action_indexes,actions:[graphicAction],results}});};
 await page.evaluate(({graphicId,versionId,name})=>document.dispatchEvent(new CustomEvent('editor:assistant-graphic-image',{detail:{graphicId,versionId,name}})),{graphicId:asset.id,versionId:created.version.id,name:asset.name});
 await expect(page.locator('#ai-assistant-graphic-image')).toBeVisible();await expect(page.locator('#ai-assistant-graphic-image-name')).toHaveText(asset.name);await expect(page.locator('#ai-assistant-cost')).not.toBeChecked();expect(state.commands).toHaveLength(0);
 await page.locator('#ai-assistant-options > summary').click();await page.locator('#ai-assistant-model').fill('unverified-custom-model');await page.locator('#ai-assistant-cost').check();await expect(page.locator('#ai-assistant-send')).toBeDisabled();await expect(page.locator('#ai-assistant-graphic-image-description')).toHaveText(await page.evaluate(()=>I18N.t('aiAssistant.imageUnsupported')));
 for(const invalid of [0,11,1.5]){const name='invalid-image-capacity-'+invalid;state.modelImageInputs[name]={...state.imageInput,max_images:invalid};await page.locator('#ai-assistant-model').fill(name);await page.locator('#ai-assistant-cost').check();await expect(page.locator('#ai-assistant-graphic-image-description')).toHaveText(await page.evaluate(()=>I18N.t('aiAssistant.imageUnsupported')));await expect(page.locator('#ai-assistant-send')).toBeDisabled();expect(state.commands).toHaveLength(0);}
 await page.locator('#ai-assistant-model').fill('registered-other-model');await expect(page.locator('#ai-assistant-cost')).toBeChecked();await expect(page.locator('#ai-assistant-graphic-image-description')).toContainText(created.version.id.slice(0,8));await expect(page.locator('#ai-assistant-send')).toBeEnabled();
 await page.locator('#ai-assistant-send').click();await expect(page.locator('[data-assistant-action=apply-graphics]')).toHaveCount(1);expect(state.commands[0].body.graphic_image).toEqual({graphic_id:asset.id,version_id:created.version.id});expect(state.commands[0].body.model).toBe('registered-other-model');await expect(page.locator('#ai-assistant-graphic-image')).toBeHidden();
 await page.locator('.sn-ai-assistant-suggestions > summary').click();await expect(page.locator('.sn-ai-assistant-comparison')).toContainText('Rozpocznij grę');expect(await page.evaluate(()=>window.graphicFactXss)).toBeUndefined();await expect(page.locator('#ai-assistant-messages img')).toHaveCount(0);
 await page.locator('[data-assistant-action=apply-graphics]').click();await expect(page.locator('.sn-confirm-dialog')).toBeVisible();expect(state.commands.filter(item=>item.path.endsWith('/apply-graphics'))).toHaveLength(0);await page.locator('.sn-confirm-dialog .btn-primary').click();await expect(page.locator('[data-graphic-action-index="0"]')).toBeDisabled();
 const saved=await page.request.get(origin+'/api/v1/projects/'+pid+'/graphics/'+asset.id);expect((await saved.json()).graphic.localization.target_text).toBe(proposal.target_text);const original=await page.request.get(origin+'/api/v1/projects/'+pid+'/graphics/'+asset.id+'/versions/'+created.version.id+'/download');expect(await original.body()).toEqual(menuPng);
 for(const theme of ['light','dark']){await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);const box=await page.locator('#ai-assistant-panel').boundingBox();expect(box.x+box.width).toBeLessThanOrEqual(width+1);expect(box.y+box.height).toBeLessThanOrEqual(901);await page.screenshot({path:info.outputPath('assistant-graphic-'+theme+'-'+width+'.png'),fullPage:true});}expect(errors).toEqual([]);
});

for(const width of [1280,390])test('image edit bundle requires cost approval, shows private job and needs second pixel approval '+width+'px',async({page},info)=>{
 await page.setViewportSize({width,height:900});const errors=[],external=[];page.on('pageerror',e=>errors.push(e.message));page.on('request',r=>{if(new URL(r.url()).hostname!=='127.0.0.1')external.push(r.url());});
 const {state,pid}=await setup(page),created=await createGraphic(page,pid,'image-'+width),asset=created.graphic,jid='f'.repeat(32);state.graphics=true;
 await page.evaluate(()=>ScriptNekoAiAssistant.init().refresh());
 await page.locator('#ai-assistant-graphic-file').setInputFiles({name:'prepared-menu.png',mimeType:'image/png',buffer:menuPng});await expect(page.locator('#ai-assistant-graphic-upload-name')).toHaveText('prepared-menu.png');await expect(page.locator('#ai-assistant-graphic-upload-description')).toContainText('SHA-256');expect(state.commands).toHaveLength(0);
 const suggestion={name:'request_graphic_image_edit',arguments:{graphic_id:asset.id,version_id:created.version.id,expected_graphic_revision:asset.revision,expected_source_version_id:created.version.id,provider:'fixture-image',model:'synthetic-image-model',instruction:'Replace Start with Play. Preserve the art.',preserve_dimensions:true},rationale:'Use the declared image editor for pixel changes.'};
 state.next={answer:'Review this image edit request.',graphics_actions:[suggestion],facts:{graphic_details:{kind:'graphic_details',graphic:{...asset,localization:{locale:'pl',revision:0,target_text:''}}}}};
 const job={id:jid,project_id:pid,graphic_id:asset.id,version_id:created.version.id,state:'queued',revision:0,provider:'fixture-image',model:'synthetic-image-model',instruction:suggestion.arguments.instruction,reserved_tokens:3000,tokens_used:0,usage_known:false,applied_version_id:null,output:null,warnings:[],error_code:null};
 await page.route('**/api/v1/projects/'+pid+'/graphics/image-edits/'+jid+'**',async route=>{const path=new URL(route.request().url()).pathname;if(path.endsWith('/preview'))await route.fulfill({status:200,contentType:'image/png',body:menuPng});else await route.fulfill({status:200,json:{success:true,job}});});
 state.applyGraphics=async(route,body)=>{expect(body.confirm_cost).toBe(true);state.items[0].review_result={graphics_actions:{action_indexes:[0],results:[{action_index:0,result:{success:true,job}}]}};await route.fulfill({status:200,json:{success:true,kind:'graphics_actions',turn_id:identity,operation_id:body.operation_id,action_indexes:[0],actions:[suggestion],results:[{success:true,job}]}});};
 state.applyImage=async(route,body)=>{job.state='applied';job.revision++;job.applied_version_id='e'.repeat(32);await route.fulfill({status:200,json:{success:true,kind:'graphic_image_edit',operation_id:body.operation_id,turn_id:identity,job_id:jid,action:{name:'apply_graphic_image_edit',arguments:{graphic_id:asset.id,job_id:jid,confirm:true}},result:{success:true,version_id:job.applied_version_id}}});};
 await page.locator('#ai-assistant-message').fill('Use the prepared image as a reference for this project graphic.');await page.locator('#ai-assistant-cost').check();await page.locator('#ai-assistant-send').click();await expect(page.locator('[data-assistant-action=apply-graphics]')).toHaveCount(1);
 await page.locator('.sn-ai-assistant-suggestions>summary').click();await expect(page.locator('#ai-assistant-messages')).toContainText('synthetic-image-model');await page.locator('[data-assistant-action=apply-graphics]').click();await expect(page.locator('.sn-confirm-dialog')).toBeHidden();expect(state.commands.filter(r=>r.path.endsWith('/apply-graphics'))).toHaveLength(0);
 await page.locator('[data-image-cost]').check();await page.locator('[data-assistant-action=apply-graphics]').click();await page.locator('.sn-confirm-dialog .btn-primary').click();await expect(page.locator('[data-image-job]')).toContainText('Queued');expect(state.commands[0].body.graphic_upload.upload_id).toMatch(/^[a-f0-9]{32}$/);expect(state.commands[0].body.graphic_upload.data).toBeUndefined();
 job.state='ready';job.revision++;job.tokens_used=8;job.usage_known=true;job.output={width:24,height:16,sha256:'a'.repeat(64)};await page.evaluate(pid=>window.dispatchEvent(new CustomEvent('graphics:changed',{detail:{project_id:pid}})),pid);
 await expect(page.locator('[data-assistant-action=apply-image]')).toBeVisible();await expect(page.locator('.sn-ai-assistant-image-result')).toBeVisible();expect(state.commands.filter(r=>r.path.includes('/image-edits/'))).toHaveLength(0);await page.locator('[data-assistant-action=apply-image]').click();await page.locator('.sn-confirm-dialog .btn-primary').click();await expect(page.locator('[data-image-job]')).toContainText('Version saved');expect(state.commands.filter(r=>r.path.includes('/image-edits/'))).toHaveLength(1);expect(external).toEqual([]);expect(errors).toEqual([]);
 for(const theme of ['light','dark']){await page.evaluate(theme=>document.documentElement.dataset.theme=theme,theme);const box=await page.locator('#ai-assistant-panel').boundingBox();expect(box.x).toBeGreaterThanOrEqual(0);expect(box.x+box.width).toBeLessThanOrEqual(width+1);expect(box.y+box.height).toBeLessThanOrEqual(901);await page.screenshot({path:info.outputPath('assistant-image-actions-'+theme+'-'+width+'.png'),fullPage:true});}
 await page.locator('#ai-assistant-close').click();
});
