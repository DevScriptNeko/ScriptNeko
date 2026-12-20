'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),fs=require('node:fs'),path=require('node:path');
const {chromium,expect}=require('@playwright/test');
const root=path.resolve(__dirname,'..'),source=fs.readFileSync(path.join(root,'static/ai-assistant.js'),'utf8');
const markup=fs.readFileSync(path.join(root,'appearance/neko/ai-assistant.html'),'utf8');
const messages=JSON.parse(fs.readFileSync(path.join(root,'locales/en.json'),'utf8')).messages;
let browser;test.before(async()=>{browser=await chromium.launch({headless:true});});test.after(async()=>{await browser?.close();});
async function fixture(){
 const context=await browser.newContext(),page=await context.newPage(),errors=[];
 const project='a'.repeat(32),scope={limits:{daily_tokens:100000,daily_calls:50,monthly_tokens:1000000},used:{daily_tokens:0,daily_calls:0,monthly_tokens:0,retained_tokens:0}};
 const config={success:true,enabled:true,can_chat:true,cost_approved:false,supports_tags:false,supports_apply:false,can_apply:false,supports_graphics:false,can_apply_graphics:false,can_start_image_edits:false,graphics_capabilities:{can_edit:false,can_review:false,can_comment:false,can_purge:false},providers:[{id:'fixture',name:'Synthetic provider',model_default:'fake',model_editable:true,output_token_limit:true,image_input:null}],budget:{installation:{...scope,unreconciled_calls:0},account:scope,membership:null,reset_timezone:'UTC'}};
 const item={id:'b'.repeat(32),project_id:project,message:'Private prior question',state:'completed',answer:'PRIVATE CACHED TASK ANSWER',proposals:[],graphics_actions:[],tag_suggestions:[],calls_used:1,tokens_used:5,usage_known:true,error_code:null,review_result:null,created_at:1,updated_at:1,provider:'fixture',model:'fake',facts:{}};
 page.on('pageerror',error=>errors.push(error.message));
 // Loopback keeps the browser's secure-context crypto.randomUUID available
 // while every fixture request is fulfilled entirely inside Playwright.
 await page.route('http://127.0.0.1/assistant-module-fixture/**',route=>route.fulfill({contentType:'text/html',body:'<!doctype html><html><body>'+markup+'</body></html>'}));
 await page.goto('http://127.0.0.1/assistant-module-fixture/');await page.addScriptTag({content:source});
 await page.evaluate(({project,config,item,messages})=>{
  window.__scopeState={items:[item],config,forbidden:false,commands:0,writeCode:null,loseResponse:false,allowTurns:false,turnState:'completed',navigation:null,navigationReads:0,navigations:[],bodies:[],holdNavigation:false,navigationCode:''};
  const api={request:async(path,options={})=>{
   const state=window.__scopeState;
   if(options.method){state.commands++;state.bodies.push(options.json);
    if(state.allowTurns&&path.endsWith('/turns')){const admitted={...item,id:'c'.repeat(32),message:options.json.message,state:state.turnState,navigation:state.navigation};state.items=[admitted];if(state.loseResponse)throw Object.assign(new Error('Synthetic response lost'),{uncertain:true});return{success:true,turn:admitted};}
    if(state.loseResponse)throw Object.assign(new Error('Synthetic response lost'),{uncertain:true});if(state.writeCode)throw Object.assign(new Error('Synthetic admission rejected'),{code:state.writeCode,uncertain:false});throw new Error('No writes allowed');
   }
   if(state.forbidden)throw Object.assign(new Error('forbidden'),{code:'forbidden'});
   if(path.endsWith('/navigation')){state.navigationReads++;if(state.holdNavigation)await new Promise(resolve=>{window.__releaseNavigation=resolve;});return{success:true,navigation:state.navigation};}
   return path.endsWith('/config')?config:{success:true,items:state.items,total:state.items.length};
  }};
  const saved=new Map(),storage={getItem:key=>saved.get(key)||null,setItem:(key,value)=>saved.set(key,value),removeItem:key=>saved.delete(key)};
  window.__scopeCreate=()=>ScriptNekoAiAssistant.create({document,window,api,projectId:project,canAccess:true,storage,storageKey:'synthetic',navigate:async(target,current)=>{if(!current())return{success:false,code:'unavailable'};if(window.__scopeState.navigationCode)return{success:false,code:window.__scopeState.navigationCode};window.__scopeState.navigations.push(target);return{success:true};},t:(key,values={})=>(messages[key]||key).replace(/\{(\w+)\}/g,(_,key)=>values[key]??key)});
  window.__scopeOwner=window.__scopeCreate();
 },{project,config,item,messages});
 await page.evaluate(()=>window.__scopeOwner.open());
 return{page,item,errors,close:()=>context.close()};
}
test('an explicit history refresh removes opaque turns no longer returned by current module permissions',async()=>{
 const f=await fixture();try{
  await expect(f.page.locator('#ai-assistant-messages')).toContainText('PRIVATE CACHED TASK ANSWER');
  await f.page.evaluate(async()=>{window.__scopeState.items=[];await window.__scopeOwner.refresh();});
  await expect(f.page.locator('#ai-assistant-messages')).not.toContainText('PRIVATE CACHED TASK ANSWER');
  assert.equal(await f.page.evaluate(()=>window.__scopeState.commands),0);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

async function navigationSend(f,changes={}){
 await f.page.evaluate(changes=>{Object.assign(window.__scopeState,{allowTurns:true,navigation:{project_id:'a'.repeat(32),kind:'module',module:'tasks'}},changes);},changes);
 await f.page.locator('#ai-assistant-message').fill('Open the requested project item.');await f.page.locator('#ai-assistant-cost').check();await f.page.locator('#ai-assistant-send').click();
}
test('only a current local completion navigates once; history, refresh and reopen never replay it',async()=>{
 const f=await fixture();try{
  await f.page.evaluate(async()=>{window.__scopeState.items[0].navigation={project_id:'a'.repeat(32),kind:'module',module:'tasks'};await window.__scopeOwner.refresh();});
  assert.equal(await f.page.evaluate(()=>window.__scopeState.navigationReads),0);
  await navigationSend(f,{turnState:'queued'});await expect(f.page.locator('#ai-assistant-messages')).toContainText('Queued');
  await f.page.evaluate(async()=>{window.__scopeState.items[0].state='completed';await window.__scopeOwner.refresh();await window.__scopeOwner.refresh();});
  assert.equal(await f.page.evaluate(()=>window.__scopeState.navigations.length),1);assert.equal(await f.page.evaluate(()=>window.__scopeState.navigationReads),1);
  await f.page.evaluate(async()=>{window.__scopeOwner.close();await window.__scopeOwner.open();await window.__scopeOwner.refresh();});
  assert.equal(await f.page.evaluate(()=>window.__scopeState.navigations.length),1);await expect(f.page.locator('#ai-assistant-panel')).toBeVisible();assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
test('lost turn POST and same-operation retry within the open chat navigate once',async()=>{
 const f=await fixture();try{
  await navigationSend(f,{loseResponse:true});await expect(f.page.locator('#ai-assistant-pending')).toBeVisible();
  await f.page.evaluate(async()=>{await window.__scopeOwner.refresh();window.__scopeState.loseResponse=false;});
  assert.equal(await f.page.evaluate(()=>window.__scopeState.navigationReads),0);
  await f.page.locator('#ai-assistant-cost').check();await f.page.locator('#ai-assistant-retry').click();
  await expect.poll(()=>f.page.evaluate(()=>window.__scopeState.navigations.length)).toBe(1);
  await f.page.evaluate(()=>window.__scopeOwner.refresh());
  const state=await f.page.evaluate(()=>({reads:window.__scopeState.navigationReads,bodies:window.__scopeState.bodies,count:window.__scopeState.navigations.length}));
  assert.equal(state.reads,1);assert.equal(state.count,1);assert.deepEqual(state.bodies[0],state.bodies[1]);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
test('reopening or recreating a chat with a persisted pending command never executes its historical navigation',async()=>{
 for(const recreate of [false,true]){const f=await fixture();try{
  await navigationSend(f,{loseResponse:true});await expect(f.page.locator('#ai-assistant-pending')).toBeVisible();
  await f.page.evaluate(async recreate=>{if(recreate){window.__scopeOwner.dispose();window.__scopeOwner=window.__scopeCreate();}else window.__scopeOwner.close();window.__scopeState.loseResponse=false;await window.__scopeOwner.open();},recreate);
  await f.page.locator('#ai-assistant-cost').check();await f.page.locator('#ai-assistant-retry').click();await expect(f.page.locator('#ai-assistant-pending')).toBeHidden();
  assert.equal(await f.page.evaluate(()=>window.__scopeState.navigationReads),0);assert.equal(await f.page.evaluate(()=>window.__scopeState.navigations.length),0);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}}
});
test('closing or disposing during navigation preflight prevents stale execution',async()=>{
 for(const dispose of [false,true]){const f=await fixture();try{
  await navigationSend(f,{holdNavigation:true});await expect.poll(()=>f.page.evaluate(()=>window.__scopeState.navigationReads)).toBe(1);
  await f.page.evaluate(dispose=>{if(dispose)window.__scopeOwner.dispose();else window.__scopeOwner.close();window.__releaseNavigation();},dispose);
  await f.page.waitForTimeout(30);assert.equal(await f.page.evaluate(()=>window.__scopeState.navigations.length),0);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}}
});
test('dirty navigation denial stays visible, preserves the panel and cannot retry on polling',async()=>{
 const f=await fixture();try{
  await navigationSend(f,{navigationCode:'unsaved'});await expect(f.page.locator('#ai-assistant-status')).toHaveText(messages['moduleAccess.unsaved']);
  await f.page.evaluate(async()=>{window.__scopeState.navigationCode='';await window.__scopeOwner.refresh();});
  await expect(f.page.locator('#ai-assistant-status')).toHaveText(messages['moduleAccess.unsaved']);await expect(f.page.locator('#ai-assistant-panel')).toBeVisible();
  assert.equal(await f.page.evaluate(()=>window.__scopeState.navigationReads),1);assert.equal(await f.page.evaluate(()=>window.__scopeState.navigations.length),0);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
test('forbidden reads clear displayed cached answers and disabled tools get a localized explanation',async()=>{
 const f=await fixture();try{
  await f.page.evaluate(async()=>{window.__scopeState.items[0].facts={list_tasks:{kind:'list_tasks',unavailable:'This module is unavailable.',unavailable_code:'module_forbidden'}};await window.__scopeOwner.refresh();});
  await expect(f.page.locator('#ai-assistant-messages')).toContainText(messages['aiAssistant.moduleUnavailable']);
  await f.page.locator('#ai-assistant-message').fill('A request before access is revoked.');await f.page.locator('#ai-assistant-cost').check();await expect(f.page.locator('#ai-assistant-send')).toBeEnabled();
  await f.page.evaluate(async()=>{window.__scopeState.forbidden=true;await window.__scopeOwner.refresh();});
  await expect(f.page.locator('#ai-assistant-messages')).not.toContainText('PRIVATE CACHED TASK ANSWER');
  await expect(f.page.locator('#ai-assistant-cost')).not.toBeChecked();await expect(f.page.locator('#ai-assistant-send')).toBeDisabled();
  assert.equal(await f.page.evaluate(()=>window.__scopeState.commands),0);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('admission rejection explains the current budget or request error without treating every limit as exhausted usage',async()=>{
 const f=await fixture();try{
  for(const code of ['budget_calls','budget_tokens','budget_request','context_too_large','output_limit_changed','call_limit','history_limit','provider_changed','response_invalid','budget']){
   await f.page.evaluate(code=>{window.__scopeState.writeCode=code;},code);
   await f.page.locator('#ai-assistant-message').fill('Synthetic rejected request for '+code);await f.page.locator('#ai-assistant-cost').check();
   await f.page.locator('#ai-assistant-send').click();await expect(f.page.locator('#ai-assistant-status')).toHaveText(messages['aiAssistant.error.'+code]);
   await expect(f.page.locator('#ai-assistant-pending')).toBeHidden();await expect(f.page.locator('#ai-assistant-send')).toBeEnabled();
  }
  assert.equal(await f.page.evaluate(()=>window.__scopeState.commands),10);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('failed turn cards retain the specific current limit explanation',async()=>{
 const f=await fixture();try{
  for(const code of ['budget_calls','budget_tokens','budget_request','context_too_large','output_limit_changed','call_limit','history_limit']){
   await f.page.evaluate(async code=>{Object.assign(window.__scopeState.items[0],{state:'failed',error_code:code});await window.__scopeOwner.refresh();},code);
   await expect(f.page.locator('.sn-ai-assistant-turn .sn-ai-assistant-error')).toHaveText(messages['aiAssistant.error.'+code]);
  }
  assert.equal(await f.page.evaluate(()=>window.__scopeState.commands),0);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('authoritative session approval survives refresh and every unapproved session clears locally checked consent',async()=>{
 const f=await fixture();try{
  const cost=f.page.locator('#ai-assistant-cost'),consent=cost.locator('..');await f.page.locator('#ai-assistant-message').fill('Wait for current session approval.');await cost.check();await expect(f.page.locator('#ai-assistant-send')).toBeEnabled();
  await f.page.evaluate(()=>window.__scopeOwner.refresh());await expect(cost).not.toBeChecked();await expect(consent).toBeVisible();await expect(f.page.locator('#ai-assistant-send')).toBeDisabled();
  await f.page.evaluate(async()=>{window.__scopeState.config.cost_approved=true;await window.__scopeOwner.refresh();});await expect(cost).toBeChecked();await expect(consent).toBeHidden();await expect(f.page.locator('#ai-assistant-send')).toBeEnabled();
  await f.page.evaluate(()=>window.__scopeOwner.refresh());await expect(cost).toBeChecked();await expect(consent).toBeHidden();
  await f.page.evaluate(async()=>{window.__scopeState.config.cost_approved=false;await window.__scopeOwner.refresh();});await expect(cost).not.toBeChecked();await expect(consent).toBeVisible();await expect(f.page.locator('#ai-assistant-send')).toBeDisabled();
  assert.equal(await f.page.evaluate(()=>window.__scopeState.commands),0);assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});

test('a lost first submission cannot reuse local checkbox consent after an unapproved session refresh',async()=>{
 const f=await fixture();try{
  await f.page.evaluate(()=>{window.__scopeState.loseResponse=true;});await f.page.locator('#ai-assistant-message').fill('Synthetic admission with a lost response.');await f.page.locator('#ai-assistant-cost').check();await f.page.locator('#ai-assistant-send').click();await expect(f.page.locator('#ai-assistant-pending')).toBeVisible();await expect(f.page.locator('#ai-assistant-retry')).toBeEnabled();
  await f.page.evaluate(()=>window.__scopeOwner.refresh());await expect(f.page.locator('#ai-assistant-pending')).toBeVisible();await expect(f.page.locator('#ai-assistant-cost')).not.toBeChecked();await expect(f.page.locator('#ai-assistant-retry')).toBeDisabled();assert.equal(await f.page.evaluate(()=>window.__scopeState.commands),1);
  await f.page.locator('#ai-assistant-cost').check();await expect(f.page.locator('#ai-assistant-retry')).toBeEnabled();assert.deepEqual(f.errors,[]);
 }finally{await f.close();}
});
