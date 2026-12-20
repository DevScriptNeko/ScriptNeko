'use strict';
// Standalone browser primitives and fake local API: no app, providers or keys.
const {test}=require('node:test');
const assert=require('node:assert/strict');
const path=require('node:path');
const {chromium}=require('@playwright/test');

async function setup(t){
 const browser=await chromium.launch({headless:true});t.after(()=>browser.close());const page=await browser.newPage();
 await page.addScriptTag({path:path.resolve(__dirname,'../static/graphic-image-edit-workspace.js')});
 await page.evaluate(()=>{
  const pid='a'.repeat(32),gid='b'.repeat(32),vid='c'.repeat(32),base='/api/v1/projects/'+pid+'/graphics/image-edits';
  let operation=0,reads=0;const state={calls:[],delayConfig:false,delayQuote:false,delayNextJobs:false,wrongAdmission:false,wrongMutation:false,quoteResolve:null,jobsResolve:null,jobs:[]};
  const config={success:true,can_start:true,can_apply:true,budget:{account:{limits:{daily_tokens:10000,monthly_tokens:10000},used:{daily_tokens:0,monthly_tokens:0}}},providers:[{id:'fixture',name:'Offline fixture',model_default:'fake',capability:{input_token_bound:100,output_token_bound:100}}]};
  const api={operationId:()=>('d'.repeat(31)+(++operation).toString(16)),request:async(url,options={})=>{
   state.calls.push({url,method:options.method||'GET',body:options.json});
   if(url===base+'/config'){if(state.delayConfig)await new Promise((resolve,reject)=>{const timer=setTimeout(resolve,40);options.signal?.addEventListener('abort',()=>{clearTimeout(timer);reject(new Error('Aborted old config'));},{once:true});});return structuredClone(config);}
   if(url===base+'/quote')return new Promise(resolve=>{state.quoteResolve=()=>resolve({success:true,reserved_tokens:1,budget:config.budget});});
   if(url===base&&options.method==='POST'){if(state.rejectStart)throw Object.assign(new Error('Controlled permission rejection'),{code:state.rejectStart,uncertain:false});const body=options.json;const job={id:'e'.repeat(32),project_id:pid,graphic_id:body.graphic_id,version_id:body.version_id,state:'queued',revision:0,reserved_tokens:100,tokens_used:0,usage_known:false,provider:body.provider,model:body.model,instruction:body.instruction,preserve_dimensions:body.preserve_dimensions,source_version_id:body.expected_source_version_id,graphic_revision:body.expected_graphic_revision,input_sha256:'1'.repeat(64),output:null,output_available:false,applied_version_id:null,warnings:[],created_at:1,updated_at:1,error_code:null};state.jobs=[job];return {success:true,operation_id:body.operation_id,job:state.wrongAdmission?{...job,graphic_id:'f'.repeat(32)}:job};}
   if(options.method==='POST'&&url.startsWith(base+'/')){const job=state.jobs[0],jobId=state.wrongMutation?'f'.repeat(32):job.id;return url.endsWith('/apply')?{success:true,operation_id:options.json.operation_id,job_id:jobId,graphic_id:job.graphic_id,version_id:'9'.repeat(32),version:{id:'9'.repeat(32),project_id:pid,graphic_id:job.graphic_id,kind:'localized',locale:'pl',review_state:'draft',review_revision:0,number:2,filename:'localized.png',mime:'image/png',width:1,height:1,size:100,sha256:'2'.repeat(64),source_version_id:vid,created_by:1,created_at:2}}:{success:true,operation_id:options.json.operation_id,job_id:jobId,graphic_id:job.graphic_id,cancel_requested:false};}
   if(url.startsWith(base+'?')){reads++;const query=new URL(url,'http://local.invalid').searchParams,offset=Number(query.get('offset')||0),limit=Number(query.get('limit')||20),total=state.jobs.length,old=structuredClone(state.jobs.slice(offset,offset+limit));if(state.delayNextJobs){state.delayNextJobs=false;return new Promise(resolve=>{state.jobsResolve=()=>resolve({success:true,jobs:old,total});});}return {success:true,jobs:old,total};}
   throw new Error('Unexpected fake URL '+url);
  }};
  window.ScriptNekoImageViewport={create:()=>({dispose(){}})};
  const store=new Map(),storage={getItem:key=>store.get(key)||null,setItem:(key,value)=>store.set(key,value),removeItem:key=>store.delete(key)};
  const owner=ScriptNekoGraphicImageEditor.create({document,window,api,projectId:pid,storage,storageKey:'offline-image-review',t:key=>key,changed:()=>{}});
  window.imageReview={state,owner,stored:()=>store.has('offline-image-review'),selection:{graphic_id:gid,version_id:vid,expected_graphic_revision:1,expected_source_version_id:vid,name:'First graphic'},second:{graphic_id:'f'.repeat(32),version_id:vid,expected_graphic_revision:1,expected_source_version_id:vid,name:'Second graphic'},base};
 });
 return page;
}
async function open(page){await page.evaluate(()=>imageReview.owner.open(imageReview.selection));await page.waitForFunction(()=>document.querySelector('.sn-image-ai-settings select')?.value==='fixture');}
async function instruction(page,value){await page.locator('.sn-image-ai-form textarea').fill(value);}
function cost(page){return page.locator('.sn-image-ai-form input[type=checkbox]').last();}
async function readyJob(page){await page.evaluate(()=>{const {state,selection}=imageReview;state.jobs=[{id:'e'.repeat(32),project_id:'a'.repeat(32),graphic_id:selection.graphic_id,version_id:selection.version_id,state:'ready',revision:1,reserved_tokens:100,tokens_used:10,usage_known:true,provider:'fixture',model:'fake',instruction:'Prepared result',preserve_dimensions:true,source_version_id:selection.expected_source_version_id,graphic_revision:selection.expected_graphic_revision,input_sha256:'1'.repeat(64),output:{width:1,height:1,sha256:'2'.repeat(64)},output_available:true,applied_version_id:null,warnings:[],created_at:1,updated_at:2,error_code:null}];});}

test('changing selected graphic never reuses the previous cost approval',async t=>{
 const page=await setup(t);await open(page);await instruction(page,'Edit the first graphic');await cost(page).check();
 await page.evaluate(()=>imageReview.owner.close());await page.waitForTimeout(20);
 await page.evaluate(()=>imageReview.owner.open(imageReview.second));await page.waitForFunction(()=>document.querySelector('.sn-image-ai-settings select')?.value==='fixture');
 assert.equal(await cost(page).isChecked(),false,'Cost approval belonged to the previous graphic');
});

test('a queued native close event cannot abort a newly opened modal',async t=>{
 const page=await setup(t);await page.evaluate(()=>{imageReview.state.delayConfig=true;imageReview.owner.open(imageReview.selection);imageReview.owner.open(imageReview.second);});
 await page.waitForTimeout(100);
 assert.equal(await page.locator('dialog').evaluate(box=>box.open),true);
 assert.equal(await page.locator('.sn-image-ai-settings select').inputValue(),'fixture','Old close must not abort the second configuration');
});

test('quote from a previous form snapshot is ignored after editing the instruction',async t=>{
 const page=await setup(t);await open(page);await instruction(page,'First instruction');await page.locator('[data-i18n="graphics.imageAI.estimate"]').click();
 await page.waitForFunction(()=>typeof imageReview.state.quoteResolve==='function');await instruction(page,'New instruction');await page.evaluate(()=>imageReview.state.quoteResolve());await page.waitForTimeout(20);
 assert.equal(await page.locator('.sn-image-ai-budget').textContent(),'','The old price cannot describe the new instruction');
});

test('a mutation during an older GET queues a fresh job read instead of losing the event',async t=>{
 const page=await setup(t);await open(page);await page.waitForFunction(()=>imageReview.state.calls.some(call=>call.url.includes('?graphic_id=')));
 await instruction(page,'Prepare the localized image');await cost(page).check();
 await page.evaluate(()=>{imageReview.state.delayNextJobs=true;window.dispatchEvent(new CustomEvent('graphics:changed',{detail:{project_id:'a'.repeat(32)}}));});
 await page.waitForFunction(()=>typeof imageReview.state.jobsResolve==='function');await page.locator('[data-i18n="graphics.imageAI.start"]').click();
 await page.waitForFunction(()=>imageReview.state.calls.some(call=>call.method==='POST'&&call.url===imageReview.base));
 await page.evaluate(()=>{window.dispatchEvent(new CustomEvent('graphics:changed',{detail:{project_id:'a'.repeat(32)}}));imageReview.state.jobsResolve();});await page.waitForTimeout(50);
 assert.equal(await page.locator('.sn-image-ai-job').count(),1,'The queued result must appear even if both refresh requests raced an older GET');
});

test('an admission receipt for a different graphic cannot erase the original paid-operation journal',async t=>{
 const page=await setup(t);await open(page);await instruction(page,'Edit this exact graphic');await cost(page).check();await page.evaluate(()=>imageReview.state.wrongAdmission=true);
 await page.locator('[data-i18n="graphics.imageAI.start"]').click();await page.waitForFunction(()=>imageReview.state.calls.some(call=>call.method==='POST'&&call.url===imageReview.base));await page.waitForTimeout(20);
 assert.equal(await page.evaluate(()=>imageReview.stored()),true,'Unexpected job identity must leave the same paid operation recoverable');
 assert.equal(await page.locator('.sn-image-ai-pending').isVisible(),true);
});

for(const action of ['apply','retire'])test('a '+action+' receipt for a different job cannot erase the original operation journal',async t=>{
 const page=await setup(t);await readyJob(page);await open(page);await page.waitForFunction(()=>document.querySelector('.sn-image-ai-job'));
 await page.evaluate(()=>imageReview.state.wrongMutation=true);await page.locator('[data-i18n="graphics.imageAI.'+action+'"]').click();
 await page.waitForFunction(action=>imageReview.state.calls.some(call=>call.method==='POST'&&call.url.endsWith('/'+action)),action);await page.waitForTimeout(20);
 assert.equal(await page.evaluate(()=>imageReview.stored()),true,'The unexpected job receipt must remain recoverable as the same operation');
 assert.equal(await page.locator('.sn-image-ai-pending').isVisible(),true);
});

for(const action of ['apply','retire'])test('a verified '+action+' receipt clears its exact operation journal',async t=>{
 const page=await setup(t);await readyJob(page);await open(page);await page.waitForFunction(()=>document.querySelector('.sn-image-ai-job'));
 await page.locator('[data-i18n="graphics.imageAI.'+action+'"]').click();
 await page.waitForFunction(action=>imageReview.state.calls.some(call=>call.method==='POST'&&call.url.endsWith('/'+action)),action);
 await page.waitForFunction(()=>!imageReview.stored());assert.equal(await page.locator('.sn-image-ai-pending').isVisible(),false);
});

test('an authorization rejection preserves a previously unconfirmed paid admission for later recovery',async t=>{
 const page=await setup(t);await open(page);await instruction(page,'Edit this exact graphic');await cost(page).check();await page.evaluate(()=>imageReview.state.rejectStart='forbidden');
 await page.locator('[data-i18n="graphics.imageAI.start"]').click();await page.waitForFunction(()=>imageReview.state.calls.some(call=>call.method==='POST'&&call.url===imageReview.base));
 await page.waitForFunction(()=>document.querySelector('.sn-image-ai-status')?.textContent==='graphics.imageAI.error.forbidden');assert.equal(await page.evaluate(()=>imageReview.stored()),true);
});

test('live refresh preserves previously loaded pages of private history',async t=>{
 const page=await setup(t);await readyJob(page);await page.evaluate(()=>{const template=imageReview.state.jobs[0];imageReview.state.jobs=Array.from({length:25},(_,i)=>({...template,id:i.toString(16).padStart(32,'0'),state:'applied'}));});await open(page);
 await page.waitForFunction(()=>document.querySelectorAll('.sn-image-ai-job').length===20);await page.locator('[data-i18n="graphics.imageAI.more"]').click();await page.waitForFunction(()=>document.querySelectorAll('.sn-image-ai-job').length===25);
 await page.evaluate(()=>window.dispatchEvent(new CustomEvent('graphics:changed',{detail:{project_id:'a'.repeat(32)}})));
 await page.waitForFunction(()=>imageReview.state.calls.filter(call=>call.method==='GET'&&call.url.includes('limit=25')).length>0);
 assert.equal(await page.locator('.sn-image-ai-job').count(),25);
});
