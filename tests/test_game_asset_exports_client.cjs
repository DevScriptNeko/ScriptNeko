'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const Exports=require('../static/game-assets-export.js');
test('phase timing resets on changes in phase, total or position and suppresses early guesses',()=>{
 const fs=require('node:fs'),vm=require('node:vm');
 const factory=vm.runInNewContext(fs.readFileSync(require.resolve('../static/game-progress.js'),'utf8')+'\ncreateGameProgress');
 let now=0;
 const meter=factory('pl',()=>now);
 assert.equal(meter('upload',0,100),'0%');now=2000;
 assert.equal(meter('upload',10,100),'10%');now=4000;
 assert.match(meter('upload',20,100),/^20% · ≈ 16/);
 assert.equal(meter('write',40,100),'40%');now=8000;
 assert.equal(meter('write',1,100),'1%');now=12000;
 assert.equal(meter('write',2,1000),'<1%');
 assert.equal(meter('write',1000,1000),'');assert.equal(meter('write',0,0),'');
});
const project='b'.repeat(32),operation='e'.repeat(32);
const preparing=(revision=1,include_images=true)=>({kind:'export',import_id:operation,source_import_id:'d'.repeat(32),project:{id:project},state:'preparing',revision,
 selection:{include_images},progress:{phase:'snapshot',done:1,total:2}});
const ready=(include_images=true)=>({...preparing(5,include_images),state:'ready',outputs:[{name:'scene.int',size:1024,sha256:'a'.repeat(64)},{name:'assets/image.int',size:2048,sha256:'c'.repeat(64)}]});
const flush=async()=>{for(let index=0;index<8;index++)await Promise.resolve();};

test('revoked native export stream closes without polling or reconnecting',async()=>{
 let stream;
 class Events{constructor(){stream=this;this.handlers=new Map();}addEventListener(kind,handler){this.handlers.set(kind,handler);}close(){this.closed=true;}}
 const client=Exports.createClient({api:{request:async()=>preparing()},EventSource:Events,delay:()=>assert.fail('revoked stream must not poll')});
 const pending=client.wait(project,operation);await flush();
 stream.handlers.get('revoked')({data:'{"code":"unauthenticated"}'});
 await assert.rejects(pending,{code:'gameAssets.connectionLost'});
 assert.equal(stream.closed,true);
});

test('native availability is separate from ZIP download and missing source stays hidden',async()=>{
 for(const available of [true,false]){
  const client=Exports.createClient({api:{request:async path=>{assert.equal(path,'/api/v1/projects/'+project+'/game-assets');return {available};}}});
  assert.equal(await client.available(project),available);
 }
 const bad=Exports.createClient({api:{request:async()=>({available:'yes'})}});
 await assert.rejects(bad.available(project),{code:'gameAssets.invalidReceipt'});
});

test('native preparation sends one canonical operation and explicit include_images selection through the API client',async()=>{
 for(const include_images of [true,false]){
  const calls=[],controller=new AbortController();
  const client=Exports.createClient({api:{request:async(path,options)=>{calls.push({path,options});return preparing(1,include_images);}}});
  await client.prepare(project,operation,{include_images,signal:controller.signal});
  assert.equal(calls[0].path,'/api/v1/projects/'+project+'/game-assets/exports');
  assert.equal(calls[0].options.method,'POST');assert.deepEqual(calls[0].options.json,{operation_id:operation,include_images});
  assert.equal(calls[0].options.signal,controller.signal);
 }
});

test('include_images is a required boolean before an export request can be submitted',async()=>{
 let calls=0;const client=Exports.createClient({api:{request:()=>{calls++;assert.fail('invalid choice must not reach the API');}}});
 for(const options of [undefined,null,{},false,{include_images:undefined},{include_images:'false'},{include_images:0},{include_images:[]}]){
  await assert.rejects(client.prepare(project,operation,options),{code:'gameAssets.invalidReceipt'});
 }
 assert.equal(calls,0);
});

test('preparation rejects a receipt that acknowledges another image selection',async()=>{
 const client=Exports.createClient({api:{request:async()=>preparing(1,true)}});
 await assert.rejects(client.prepare(project,operation,{include_images:false}),{code:'gameAssets.invalidReceipt'});
});

test('explicit export cancellation uses the project operation endpoint and an empty canonical body',async()=>{
 for(const include_images of [true,false]){
  const calls=[],cancelling={...preparing(2,include_images),state:'cancelling'};
  const client=Exports.createClient({api:{request:async(path,options)=>{calls.push({path,options});return cancelling;}}});
  assert.deepEqual(await client.cancel(project,operation),cancelling);
  assert.deepEqual(calls,[{path:'/api/v1/projects/'+project+'/game-assets/exports/'+operation+'/cancel',options:{method:'POST',json:{}}}]);
 }
});

test('repeated explicit cancellation observes one operation without preparing or deleting another export',async()=>{
 const calls=[],receipts=[{...preparing(2,false),state:'cancelling'},{...preparing(3,false),state:'cancelled'}];
 const client=Exports.createClient({api:{request:async(path,options)=>{calls.push({path,options});return receipts.shift();}}});
 assert.equal((await client.cancel(project,operation)).state,'cancelling');
 const terminal=await client.cancel(project,operation);assert.equal(terminal.state,'cancelled');
 assert.equal(calls.length,2);assert.equal(calls[0].path,calls[1].path);
 for(const call of calls){assert.equal(call.options.method,'POST');assert.deepEqual(call.options.json,{});}
 assert.throws(()=>client.downloads(terminal),{code:'gameAssets.invalidReceipt'});
});

test('cancelling export receipts keep the stream open until actual worker cancellation',async()=>{
 let stream;const progress=[];
 class Events{constructor(){stream=this;this.callbacks=new Map();}addEventListener(kind,callback){this.callbacks.set(kind,callback);}close(){this.closed=true;}}
 const client=Exports.createClient({api:{request:()=>assert.fail('uses accepted cancellation receipt')},EventSource:Events});
 const pending=client.wait(project,operation,{initial:{...preparing(2,false),state:'cancelling'},onProgress:value=>progress.push(value.state)});
 await flush();let resolved=false;pending.then(()=>resolved=true);
 stream.callbacks.get('progress')({data:JSON.stringify({...preparing(3,false),state:'cancelling'})});await flush();
 assert.equal(resolved,false);assert.equal(stream.closed,undefined);
 stream.callbacks.get('progress')({data:JSON.stringify({...preparing(4,false),state:'cancelled'})});
 assert.equal((await pending).state,'cancelled');assert.equal(stream.closed,true);
 assert.deepEqual(progress,['cancelling','cancelling','cancelled']);
});

test('export cancellation rejects invalid identities and foreign acknowledgement receipts',async()=>{
 let calls=0;const client=Exports.createClient({api:{request:async()=>{calls++;return {...preparing(),import_id:'a'.repeat(32)};}}});
 for(const [pid,id]of [[project+'\n',operation],[project,operation+'\n'],['invalid',operation],[project,'invalid']]){
  await assert.rejects(client.cancel(pid,id),{code:'gameAssets.invalidReceipt'});
 }
 assert.equal(calls,0);await assert.rejects(client.cancel(project,operation),{code:'gameAssets.invalidReceipt'});assert.equal(calls,1);
});

test('healthy SSE streams do not poll; completion closes the event source',async()=>{
 let stream;const calls=[],progress=[];
 class Events{
  constructor(path){stream=this;this.path=path;this.handlers=new Map();this.readyState=1;}
  addEventListener(kind,callback){this.handlers.set(kind,callback);}close(){this.closed=true;}
  emit(value){this.handlers.get('progress')({data:JSON.stringify(value)});}
 }
 const client=Exports.createClient({api:{request:async path=>{calls.push(path);return preparing();}},EventSource:Events,delay:()=>assert.fail('SSE must not poll')});
 const promise=client.wait(project,operation,{onProgress:value=>progress.push(value)});await flush();
 assert.equal(stream.path,'/api/v1/game-assets/imports/'+operation+'/events');
 stream.emit(preparing(4));stream.emit(preparing(2));stream.emit(ready());
 assert.equal((await promise).state,'ready');assert.equal(stream.closed,true);assert.equal(calls.length,1);
 assert.deepEqual(progress.map(value=>value.revision),[1,4,5]);
});

test('POST receipt starts SSE without another redundant status fetch',async()=>{
 let stream;
 class Events{constructor(){stream=this;this.callbacks=new Map();}addEventListener(kind,callback){this.callbacks.set(kind,callback);}close(){}}
 const client=Exports.createClient({api:{request:()=>assert.fail('initial receipt is already available')},EventSource:Events});
 const promise=client.wait(project,operation,{initial:preparing()});await flush();
 stream.callbacks.get('progress')({data:JSON.stringify(ready())});assert.equal((await promise).state,'ready');
});

test('foreign project, operation, kind or unsafe output receipts fail closed',async()=>{
 for(const value of [
  {...ready(),kind:'import'}, {...ready(),import_id:'f'.repeat(32)}, {...ready(),project:{id:'c'.repeat(32)}},
  {...ready(),source_import_id:undefined}, {...ready(),source_import_id:'not-an-import'}, {...ready(),source_import_id:'d'.repeat(32)+'\n'},
  {...ready(),selection:undefined},{...ready(),selection:null},{...ready(),selection:{}},
  {...ready(),selection:{include_images:'false'}},{...ready(),selection:{include_images:1}},
  {...ready(),selection:undefined,include_images:true},
  {...ready(),revision:-1}, {...ready(),outputs:[{name:'../scene.int',size:2,sha256:'a'.repeat(64)}]},
  {...ready(),outputs:[{name:'scene.int',size:2,sha256:'broken'}]},
  {...ready(),outputs:[ready().outputs[0],{...ready().outputs[0],name:'SCENE.INT'}]},
 ]){
  const client=Exports.createClient({api:{request:async()=>value}});
  await assert.rejects(client.wait(project,operation),{code:'gameAssets.invalidReceipt'});
 }
});

test('native preparation and every SSE receipt require the original source import identity',async()=>{
 const initial=preparing();delete initial.source_import_id;
 const invalid=Exports.createClient({api:{request:async()=>initial}});
 await assert.rejects(invalid.prepare(project,operation,{include_images:true}),{code:'gameAssets.invalidReceipt'});
 let stream;
 class Events{constructor(){stream=this;this.callbacks=new Map();}addEventListener(kind,callback){this.callbacks.set(kind,callback);}close(){this.closed=true;}}
 const client=Exports.createClient({api:{request:()=>assert.fail('uses validated POST receipt')},EventSource:Events});
 const pending=client.wait(project,operation,{initial:preparing()});await flush();
 const malformed=ready();delete malformed.source_import_id;
 stream.callbacks.get('progress')({data:JSON.stringify(malformed)});
 await assert.rejects(pending,{code:'gameAssets.invalidReceipt'});assert.equal(stream.closed,true);
});

test('SSE receipts cannot change the frozen include_images selection or source lineage',async()=>{
 for(const change of [value=>({...value,selection:{include_images:false}}),value=>({...value,source_import_id:'a'.repeat(32)})]){
  let stream;
  class Events{constructor(){stream=this;this.callbacks=new Map();}addEventListener(kind,callback){this.callbacks.set(kind,callback);}close(){this.closed=true;}}
  const client=Exports.createClient({api:{request:()=>assert.fail('validated POST receipt is available')},EventSource:Events});
  const pending=client.wait(project,operation,{initial:preparing()});await flush();
  stream.callbacks.get('progress')({data:JSON.stringify(change(ready()))});
  await assert.rejects(pending,{code:'gameAssets.invalidReceipt'});assert.equal(stream.closed,true);
 }
});

test('fallback observations reject changed include_images instead of silently accepting another export mode',async()=>{
 const values=[preparing(1,false),ready(true)],delays=[];
 const client=Exports.createClient({api:{request:async()=>values.shift()},delay:async value=>delays.push(value)});
 await assert.rejects(client.wait(project,operation),{code:'gameAssets.invalidReceipt'});assert.deepEqual(delays,[2000]);
});

test('a complete false image selection survives preparation and observed completion',async()=>{
 const client=Exports.createClient({api:{request:async()=>preparing(1,false)}});
 const initial=await client.prepare(project,operation,{include_images:false});
 const values=[ready(false)];
 const observer=Exports.createClient({api:{request:async()=>values.shift()},delay:async()=>{}});
 const result=await observer.wait(project,operation,{initial});assert.equal(result.selection.include_images,false);
 assert.equal(result.outputs.length,2,'all original archive destinations remain available');
});

test('download URLs are same-origin scoped paths with encoded names',()=>{
 const client=Exports.createClient({api:{}});
 const value=ready();value.outputs=[{name:'日本語/image #1.int',size:2,sha256:'a'.repeat(64)}];
 const output=client.downloads(value)[0];
 assert.equal(output.url,'/api/v1/projects/'+project+'/game-assets/exports/'+operation+'/files/'+encodeURIComponent('日本語')+'/image%20%231.int');
 for(const name of ['../x','/absolute','x\\y','C:x','x/../y','x\0y','x/','x.'])assert.equal(Exports.safeName(name),false);
});

test('one canonical bundle URL requires the same complete ready receipt as individual downloads',()=>{
 const client=Exports.createClient({api:{}});
 assert.equal(client.bundle(ready()),'/api/v1/projects/'+project+'/game-assets/exports/'+operation+'/bundle');
 for(const value of [null,undefined,{},preparing(),{...ready(),state:'failed'},
  {...ready(),kind:'import'},{...ready(),project:{id:project+'\n'}},{...ready(),import_id:operation+'\n'},
  {...ready(),outputs:[]},{...ready(),outputs:[{name:'../unsafe',size:1,sha256:'a'.repeat(64)}]},
  {...ready(),outputs:[{name:'safe',size:1,sha256:'invalid'}]},
  {...ready(),outputs:[{name:'safe',size:1,sha256:'a'.repeat(64)+'\n'}]},
  {...ready(),outputs:[ready().outputs[0],{...ready().outputs[0],name:'SCENE.INT'}]},
 ]){
  assert.throws(()=>client.bundle(value),{code:'gameAssets.invalidReceipt'});
  assert.throws(()=>client.downloads(value),{code:'gameAssets.invalidReceipt'});
 }
});

test('closed event streams report interruption; browser reconnects do not trigger polling',async()=>{
 let stream;
 class Events{constructor(){stream=this;this.handlers=new Map();this.readyState=1;}addEventListener(kind,callback){this.handlers.set(kind,callback);}close(){this.closed=true;}}
 const observed=[];const client=Exports.createClient({api:{request:async()=>preparing()},EventSource:Events});
 const promise=client.wait(project,operation,{onProgress:value=>observed.push(value)});await flush();
 stream.handlers.get('error')();assert.equal(observed.at(-1).reconnecting,true);
 stream.readyState=2;stream.handlers.get('error')();await assert.rejects(promise,{code:'gameAssets.exportInterrupted'});
 assert.equal(stream.closed,true);
});

test('detaching client closes SSE without cancelling or deleting server operation',async()=>{
 let stream;const controller=new AbortController(),calls=[];
 class Events{constructor(){stream=this;}addEventListener(){}close(){this.closed=true;}}
 const client=Exports.createClient({api:{request:async(path,options)=>{calls.push({path,options});return preparing();}},EventSource:Events});
 const promise=client.wait(project,operation,{signal:controller.signal});await flush();controller.abort();
 await assert.rejects(promise,{name:'AbortError'});assert.equal(stream.closed,true);
 assert.equal(calls.length,1);assert.equal(calls[0].options.method,undefined);
});

test('fallback uses increasing backoff only in browsers without SSE',async()=>{
 const values=[preparing(),preparing(),preparing(),ready()],delays=[];
 const client=Exports.createClient({api:{request:async()=>values.shift()},delay:async value=>delays.push(value)});
 assert.equal((await client.wait(project,operation)).state,'ready');assert.deepEqual(delays,[2000,4000,8000]);
});

test('fallback cancellation interrupts backoff immediately and never performs another status request',{timeout:2000},async()=>{
 let waiting;const started=new Promise(resolve=>waiting=resolve),controller=new AbortController(),calls=[];
 const reason=Object.assign(new Error('Explicit cancellation'),{code:'aborted'});
 const client=Exports.createClient({api:{request:async path=>{calls.push(path);return preparing();}},
  delay:milliseconds=>{assert.equal(milliseconds,2000);waiting();return new Promise(()=>{});}});
 const pending=client.wait(project,operation,{signal:controller.signal});await started;controller.abort(reason);
 await assert.rejects(pending,error=>error===reason);assert.deepEqual(calls,['/api/v1/game-assets/imports/'+operation]);
});

class Node extends EventTarget{
 constructor(tagName){super();this.tagName=tagName;this.hidden=true;this.disabled=false;this.open=false;this.style={display:'flex'};this.dataset={};this.children=[];this.active=true;this.classList={contains:()=>this.active};}
 append(...nodes){this.children.push(...nodes);}replaceChildren(...nodes){this.children=nodes;}
 setAttribute(name,value){this[name]=value;}
 removeAttribute(name){delete this[name];}
}
function viewFixture(api,translate=key=>key){
 const ids=['native-game-export-button','editor-download-choice','native-game-export-status','native-game-export-progress','native-game-export-files','native-game-export-cancel'];
 const nodes=Object.fromEntries(ids.map(id=>[id,new Node()]));
 const document=new EventTarget();document.hidden=false;document.getElementById=id=>nodes[id];document.createElement=tag=>new Node(tag);
 const window=new EventTarget(),storage=new Map();
 window.sessionStorage={getItem:key=>storage.get(key)||null,setItem:(key,value)=>storage.set(key,value),removeItem:key=>storage.delete(key)};
 window.AbortController=AbortController;
 let visibility;
 window.MutationObserver=class{constructor(callback){visibility=callback;}observe(){}disconnect(){}};
 const controller=Exports.mount({document,window,api,projectId:project,actorId:2,isAdmin:true,translate});
 return {controller,nodes,window,document,storage,visibility:()=>visibility()};
}

test('native export cancellation is sent once and clears the pending operation without a failure message',async()=>{
 let posts=0,resolve;
 const status=new Promise(done=>resolve=done);
 const fixture=viewFixture({operationId:()=>operation,request:async(path,options)=>{
  if(path.endsWith('/game-assets'))return {available:true};
  if(path.endsWith('/cancel')){posts++;return {...preparing(4),state:'cancelled'};}
  return options?.method==='POST'?preparing():status;
 }});
 await flush();const job=fixture.controller.start();await flush();
 const cancel=fixture.nodes['native-game-export-cancel'];
 assert.equal(cancel.hidden,false);cancel.dispatchEvent(new Event('click'));cancel.dispatchEvent(new Event('click'));
 await flush();assert.equal(posts,1);assert.equal(cancel.hidden,true);
 resolve({...preparing(4),state:'cancelled'});await job;
 assert.equal(fixture.storage.size,0);
 assert.equal(fixture.nodes['native-game-export-status'].textContent,'v3.translator.cancelled');
 fixture.controller.dispose();
});

test('native option remains hidden in ordinary projects and for non-admin users',async()=>{
 const {controller,nodes}=viewFixture({request:async()=>({available:false})});await flush();
 assert.equal(nodes['native-game-export-button'].hidden,true);controller.dispose();
 assert.equal(Exports.mount({document:{getElementById:()=>new Node()},api:{},projectId:project,isAdmin:false}),null);
});

test('native ready UI offers one ZIP and lazily renders individual files; double click submits once',async()=>{
 let resolve,calls=0;
 const posted=new Promise(done=>resolve=done);
 const fixture=viewFixture({operationId:()=>operation,request:async(path,options)=>{
  if(path.endsWith('/game-assets'))return {available:true};
  if(options?.method==='POST'){assert.deepEqual(options.json,{operation_id:operation,include_images:true});calls++;return posted;}return ready();
 }});
 await flush();assert.equal(fixture.nodes['native-game-export-button'].hidden,false);
 const first=fixture.controller.start();const second=fixture.controller.start();resolve(ready());await Promise.all([first,second]);
 assert.equal(calls,1);assert.equal(fixture.nodes['native-game-export-files'].children.length,2);
 assert.equal(fixture.nodes['native-game-export-status'].textContent,'gameAssets.exportReady');
 const [bundle,details]=fixture.nodes['native-game-export-files'].children;
 assert.equal(bundle.href,'/api/v1/projects/'+project+'/game-assets/exports/'+operation+'/bundle');
 assert.equal(bundle.textContent,'gameAssets.downloadBundle');assert.equal(bundle.className,'btn btn-primary native-game-export-bundle');
 assert.equal(details.tagName,'details');assert.equal(details.open,false);
 const [summary,list]=details.children;assert.equal(summary.tagName,'summary');assert.equal(list.children.length,0);
 assert.equal(summary.children[0].dataset.i18n,'gameAssets.individualDownloads');
 assert.deepEqual(JSON.parse(summary.children[0].dataset.i18nValues),{count:2});
 details.open=true;details.dispatchEvent(new Event('toggle'));
 assert.equal(list.children.length,2);assert.equal(summary.children[1].textContent,'▾');
 assert.equal(list.children[1].href,'/api/v1/projects/'+project+'/game-assets/exports/'+operation+'/files/assets/image.int');
 const firstLink=list.children[0];details.open=false;details.dispatchEvent(new Event('toggle'));
 assert.equal(summary.children[1].textContent,'▸');details.open=true;details.dispatchEvent(new Event('toggle'));
 assert.equal(list.children[0],firstLink,'reopening does not rebuild an existing list');
 fixture.controller.dispose();
});

test('1899 native outputs create no individual links before the details are opened',async()=>{
 const value=ready();value.outputs=Array.from({length:1899},(_,index)=>({name:'game/images/'+index+'.webp',size:1,sha256:'a'.repeat(64)}));
 const fixture=viewFixture({operationId:()=>operation,request:async path=>path.endsWith('/game-assets')?{available:true}:value});
 await flush();await fixture.controller.start();
 const files=fixture.nodes['native-game-export-files'],details=files.children[1],list=details.children[1];
 assert.equal(files.children.length,2);assert.equal(list.children.length,0);
 assert.deepEqual(JSON.parse(details.children[0].children[0].dataset.i18nValues),{count:1899});
 details.open=true;details.dispatchEvent(new Event('toggle'));assert.equal(list.children.length,1899);
 fixture.controller.dispose();
});

test('an uncertain POST is retried with the same operation id',async()=>{
 const ids=[];let allocated=0;
 const fixture=viewFixture({operationId:()=>{allocated++;return operation;},request:async(path,options)=>{
  if(path.endsWith('/game-assets'))return {available:true};
  if(options?.method==='POST'){ids.push(options.json.operation_id);throw new Error('network interruption');}
  throw new Error('not found');
 }});
 await flush();await fixture.controller.start();await fixture.controller.start();
 assert.deepEqual(ids,[operation,operation]);assert.equal(allocated,1);
 assert.equal(fixture.storage.size,1);fixture.controller.dispose();
});

test('a failed availability check retries once when downloads reopen without submitting an export',async()=>{
 let checks=0;
 const fixture=viewFixture({request:async path=>{
  assert.equal(path,'/api/v1/projects/'+project+'/game-assets');
  if(++checks===1)throw new Error('offline');
  return {available:true};
 }});
 try{
  await flush();const modal=fixture.nodes['editor-download-choice'];
  modal.active=false;fixture.visibility();modal.active=true;fixture.visibility();fixture.visibility();await flush();
  assert.equal(checks,2);assert.equal(fixture.nodes['native-game-export-button'].hidden,false);
 }finally{fixture.controller.dispose();}
});

test('a lost POST after an earlier ready export retries the new operation instead of allocating a third one',async()=>{
 const ids=[];let allocated=0;
 const fixture=viewFixture({operationId:()=>String(++allocated).padStart(32,'0'),request:async(path,options)=>{
  if(path.endsWith('/game-assets'))return {available:true};
  const id=options.json.operation_id;ids.push(id);
  if(ids.length===2)throw new Error('network interruption');
  return {...ready(),import_id:id};
 }});
 try{
  await flush();await fixture.controller.start();await fixture.controller.start();await fixture.controller.start();
  assert.notEqual(ids[0],ids[1]);assert.equal(ids[1],ids[2]);assert.equal(allocated,2);
  assert.equal(fixture.nodes['native-game-export-files'].children[0].href,'/api/v1/projects/'+project+'/game-assets/exports/'+ids[1]+'/bundle');
 }finally{fixture.controller.dispose();}
});

test('native ZIP and lazy individual downloads fit desktop and touch mobile using the current template',async()=>{
 const fs=require('node:fs'),path=require('node:path'),{chromium,expect}=require('@playwright/test');
 const root=path.resolve(__dirname,'..'),source=fs.readFileSync(path.join(root,'appearance/neko/editor.html'),'utf8');
 const start=source.indexOf('<div class="modal-overlay" id="editor-download-choice"');
 assert(start>=0);const end=source.indexOf('{% if is_logged_in %}',start);assert(end>start);
 const html=source.slice(start,end).replace(/{%[\s\S]*?%}/g,'').replace(/{{[\s\S]*?}}/g,'');
 const value=ready();value.outputs=Array.from({length:1899},(_,index)=>({
  name:'game/images/'+index+'/'+'画像と長い名前'.repeat(12)+'.webp',size:1,sha256:'a'.repeat(64)}));
 const messages=JSON.parse(fs.readFileSync(path.join(root,'locales/pl.json'),'utf8')).messages;
 const browser=await chromium.launch({headless:true});
 try{
  const page=await browser.newPage({viewport:{width:1440,height:1000},hasTouch:true}),errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  await page.setContent('<html class="neko-base neko-workspace neko-tools" data-neko-page="editor" lang="pl" data-theme="dark"><body class="v3-app">'+html+'</body></html>');
  await page.addStyleTag({path:path.join(root,'appearance/neko/theme.css')});
  await page.addScriptTag({path:path.join(root,'static/game-assets-export.js')});
  await page.evaluate(({project,operation,value,messages})=>{
   const modal=document.getElementById('editor-download-choice');modal.classList.add('active');modal.style.display='flex';
   window.ScriptNekoNativeGameExport.mount({document,window,projectId:project,actorId:1,isAdmin:true,
    api:{operationId:()=>operation,request:async path=>path.endsWith('/game-assets')?{available:true}:value},
    translate:(key,values={})=>(messages[key]||key).replace(/\{(\w+)\}/g,(_,name)=>String(values[name]??name))});
  },{project,operation,value,messages});
  await page.locator('#native-game-export-button').click();
  const files=page.locator('#native-game-export-files'),summary=files.locator('summary'),bundle=files.locator(':scope > a');
  await expect(bundle).toHaveText(messages['gameAssets.downloadBundle']);
  await expect(summary).toContainText('1899');await expect(files.locator('a')).toHaveCount(1);
  assert.equal(await files.locator('details').evaluate(node=>node.open),false);
  for(const viewport of [{width:1440,height:1000},{width:390,height:844}]){
   await page.setViewportSize(viewport);
   for(const control of [bundle,summary]){
    await control.scrollIntoViewIfNeeded();const box=await control.boundingBox();
    assert(box&&box.width>=44&&box.height>=44&&box.x>=0&&box.x+box.width<=viewport.width,'touch target remains inside the viewport');
   }
   assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,'closed downloads do not overflow');
  }
  await summary.tap();await expect(files.locator('a')).toHaveCount(1900);
  assert.equal(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth),true,'long native filenames wrap on mobile');
  assert.equal(await files.locator('details > div').evaluate(node=>node.clientHeight<=innerHeight/2),true,'individual list has a bounded scrolling area');
  await summary.tap();assert.equal(await files.locator('details').evaluate(node=>node.open),false);
  assert.deepEqual(errors,[]);
 }finally{await browser.close();}
});


test('streamed texture safety failure shows a translatable explanation instead of raw plugin text',async()=>{
 const failed={...preparing(2,true),state:'failed',error:{code:'stream_write_unsupported',message:'raw plugin diagnostic'}};
 const fixture=viewFixture({operationId:()=>operation,request:async path=>path.endsWith('/game-assets')?{available:true}:failed});
 await flush();await fixture.controller.start();
 assert.equal(fixture.nodes['native-game-export-status'].textContent,'gameAssets.streamWriteUnsupported');
 assert.equal(fixture.nodes['native-game-export-status'].dataset.i18n,'gameAssets.streamWriteUnsupported');
 fixture.controller.dispose();
});

test('ambiguous BC1 transparency renders its localized error',async()=>{
 const fs=require('node:fs'),path=require('node:path');
 for(const language of ['pl','en']){
  const messages=JSON.parse(fs.readFileSync(path.join(__dirname,'../locales',language+'.json'),'utf8')).messages;
  const failed={...preparing(2,true),state:'failed',error:{code:'bc1_alpha_ambiguous',message:'raw plugin diagnostic'}};
  const fixture=viewFixture({operationId:()=>operation,request:async p=>p.endsWith('/game-assets')?{available:true}:failed},key=>messages[key]||key);
  await flush();await fixture.controller.start();
  assert.equal(fixture.nodes['native-game-export-status'].textContent,messages['gameAssets.bc1AlphaUnsupported']);
  assert.notEqual(fixture.nodes['native-game-export-status'].textContent,'raw plugin diagnostic');
  fixture.controller.dispose();
 }
});

test('BC1 palette refusal renders its localized error',async()=>{
 const fs=require('node:fs'),path=require('node:path');
 for(const language of ['pl','en']){
  const messages=JSON.parse(fs.readFileSync(path.join(__dirname,'../locales',language+'.json'),'utf8')).messages;
  const failed={...preparing(2,true),state:'failed',error:{code:'bc1_palette_unsupported',message:'raw plugin diagnostic'}};
  const fixture=viewFixture({operationId:()=>operation,request:async p=>p.endsWith('/game-assets')?{available:true}:failed},key=>messages[key]||key);
  await flush();await fixture.controller.start();
  assert.equal(fixture.nodes['native-game-export-status'].textContent,messages['gameAssets.bc1PaletteUnsupported']);
  assert.notEqual(fixture.nodes['native-game-export-status'].textContent,'raw plugin diagnostic');
  fixture.controller.dispose();
 }
});

test('BC1 and filesystem safety explanations exist in all locale catalogs',()=>{
 const fs=require('node:fs'),path=require('node:path'),root=path.join(__dirname,'../locales');
 const files=fs.readdirSync(root).filter(name=>name.endsWith('.json'));
 assert.equal(files.length,50);
 for(const file of files){
  const messages=JSON.parse(fs.readFileSync(path.join(root,file),'utf8')).messages;
  assert.ok(messages['gameAssets.bc1AlphaUnsupported'],file);
  assert.ok(messages['gameAssets.bc1PaletteUnsupported'],file);
  assert.ok(messages['gameAssets.streamWriteUnsupported'],file);
  assert.ok(messages['project.unsupportedFilesystem'],file);
 }
});


test('streamed texture refusal renders the actual Polish and English locale strings',async()=>{
 const fs=require('node:fs'),path=require('node:path');
 for(const language of ['pl','en']){
  const messages=JSON.parse(fs.readFileSync(path.join(__dirname,'../locales',language+'.json'),'utf8')).messages;
  const failed={...preparing(2,true),state:'failed',error:{code:'stream_write_unsupported',message:'raw plugin diagnostic'}};
  const fixture=viewFixture({operationId:()=>operation,request:async path=>path.endsWith('/game-assets')?{available:true}:failed},key=>messages[key]||key);
  await flush();await fixture.controller.start();
  assert.equal(fixture.nodes['native-game-export-status'].textContent,messages['gameAssets.streamWriteUnsupported']);
  assert.notEqual(fixture.nodes['native-game-export-status'].textContent,'raw plugin diagnostic');
  fixture.controller.dispose();
 }
});
