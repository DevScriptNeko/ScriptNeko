'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const Library=require('../static/game-library.js');
const BASE='/api/v1/local-game-library',id='a'.repeat(32),installationId='b'.repeat(32),selectionId='c'.repeat(32);
const installation=()=>({installation_id:installationId,store:'steam',store_id:'1234',name:'Synthetic game',directory_name:'Synthetic Game'});
const detecting=()=>({success:true,detection_id:id,installation_id:installationId,name:'Synthetic game',state:'detecting',revision:0,progress:{phase:'matching',done:0,total:0}});
const candidate=()=>({profile_id:'fixture:synthetic',version:'1.0.0',name:'Synthetic profile',edition:'Test edition',confirmed:true,selection_id:selectionId,
 files:[{name:'data/scene.int',size:10,last_modified:123456789}]});
const ready=()=>({...detecting(),state:'ready',revision:3,status:'confirmed',matched:true,candidates:[candidate()],progress:{phase:'hashing',done:10,total:10}});
function events(){let instance;class Events{constructor(url){instance=this;this.url=url;this.readyState=1;this.listeners=new Map();this.closed=false;}
 addEventListener(kind,callback){this.listeners.set(kind,callback);}close(){this.closed=true;}emit(kind,value){this.listeners.get(kind)?.({data:typeof value==='string'?value:JSON.stringify(value)});}}
 return {Events,get stream(){return instance;}};}

test('optional cover availability is a boolean; older scans retain their title fallback',async()=>{
 const item=installation(),response={success:true,items:[item],diagnostics:[]};
 const client=Library.createClient({api:{request:async()=>response}});
 assert.equal((await client.scan()).items[0].cover_available,undefined);
 for(const value of [true,false]){item.cover_available=value;assert.equal((await client.scan()).items[0].cover_available,value);}
 for(const value of ['https://example.invalid/cover.jpg',null,1,{}]){item.cover_available=value;await assert.rejects(client.scan(),{code:'gameLibrary.invalidResponse'});}
});

test('capability and scan contracts are bounded, cloned and use only the local API',async()=>{
 const calls=[],source={success:true,items:[installation()],diagnostics:[{store:'gog',code:'unavailable',message:'Synthetic notice'}]};
 const client=Library.createClient({api:{request:async(path,options)=>{calls.push({path,options});return path.endsWith('/capabilities')?{success:true,available:true,stores:['steam','gog','epic']}:source;}}});
 assert.equal((await client.capabilities()).available,true);const result=await client.scan();source.items[0].name='Changed after receipt';
 assert.equal(result.items[0].name,'Synthetic game');assert.deepEqual(calls.map(call=>call.path),[BASE+'/capabilities',BASE+'/scan']);
 assert.equal(calls[1].options.method,'POST');assert.deepEqual(calls[1].options.json,{});
 assert.equal((await Library.createClient({api:{request:async()=>({success:true,available:false,stores:[]})}}).capabilities()).available,false);
});

test('malformed capabilities and scans cannot create local selections',async()=>{
 for(const response of [{success:true,available:true,stores:[]},{success:true,available:false,stores:['steam']},{success:true,available:true,stores:['unknown']},
  {success:true,available:true,stores:['steam','steam']}])await assert.rejects(Library.createClient({api:{request:async()=>response}}).capabilities(),{code:'gameLibrary.invalidResponse'});
 const scan={success:true,items:[installation()],diagnostics:[]};
 for(const item of [{...installation(),installation_id:'../id'},{...installation(),store:'unknown'},{...installation(),directory_name:'C:\\private\\Game'},{...installation(),name:'\ud800'}])
  await assert.rejects(Library.createClient({api:{request:async()=>({...scan,items:[item]})}}).scan(),{code:'gameLibrary.invalidResponse'});
 for(const items of [[installation(),installation()],Array(4097).fill(installation())])await assert.rejects(Library.createClient({api:{request:async()=>({...scan,items})}}).scan(),{code:'gameLibrary.invalidResponse'});
});

test('filename hints are optional descriptive states and cannot become detection grants',async()=>{
 for(const hint of ['candidate','bundled','none','unchecked',undefined]){
  const item={...installation(),...(hint===undefined?{}:{recipe_hint:hint})};
  const result=await Library.createClient({api:{request:async()=>({success:true,items:[item],diagnostics:[]})}}).scan();
  assert.equal(result.items[0].recipe_hint,hint);assert.equal(result.items[0].selection_id,undefined);
 }
 for(const hint of ['confirmed',true,{},null])await assert.rejects(Library.createClient({api:{request:async()=>({success:true,items:[{...installation(),recipe_hint:hint}],diagnostics:[]})}}).scan(),{code:'gameLibrary.invalidResponse'});
});

test('begin captures installation identity before awaiting the acknowledgement',async()=>{
 let release;const gate=new Promise(resolve=>release=resolve),item=installation(),calls=[];
 const client=Library.createClient({api:{request:async(path,options)=>{calls.push({path,options});await gate;return detecting();}}});
 const pending=client.begin(item);item.installation_id='d'.repeat(32);item.name='Changed';release();
 assert.equal((await pending).installation_id,installationId);assert.deepEqual(calls[0].options.json,{installation_id:installationId});
 assert.equal(calls[0].options.signal,undefined,'Begin ACK remains observable for cancellation after a close');
 await assert.rejects(client.begin({...installation(),installation_id:'bad'}),{code:'gameLibrary.invalidResponse'});
});

test('only a confirmed bundled choice can request activation, using just its opaque ID',async()=>{
 const item={...candidate(),auto_enable:true},calls=[];
 const client=Library.createClient({api:{request:async(path,options)=>{calls.push({path,options});return {success:true,selection_id:selectionId};}}});
 for(const row of [candidate(),{...item,confirmed:false},{...item,selection_id:undefined},{...item,auto_enable:'yes'}])
  await assert.rejects(client.activate(row),{code:'gameLibrary.invalidResponse'});
 assert.equal(calls.length,0);
 await client.activate(item);
 assert.deepEqual(calls.map(({path,options})=>[path,options.method,options.json]),[[BASE+'/activate','POST',{selection_id:selectionId}]]);
 await assert.rejects(Library.createClient({api:{request:async()=>({success:true,selection_id:id})}}).activate(item),{code:'gameLibrary.invalidResponse'});
 for(const [cause,code] of [[{code:'source_changed'},'gameLibrary.detectionFailed'],[{status:404},'gameLibrary.detectionFailed'],
                            [{status:409,code:'plugin_unavailable'},'gameAssets.activationFailed']]){
  await assert.rejects(Library.createClient({api:{request:async()=>{throw cause;}}}).activate(item),{code});
 }
});

test('candidate source paths, byte limits and identity are checked before returning a ready result',async()=>{
 const bad=[{...ready(),installation_id:'d'.repeat(32)},{...ready(),name:'Other game'},
  {...ready(),progress:{phase:'hashing',done:11,total:10}},{...ready(),revision:-1}];
 for(const files of [[{name:'../outside',size:1,last_modified:0}],[{name:'scene.int',size:0,last_modified:0}],
  [{name:'scene.int',size:16*1024**3,last_modified:0},{name:'other.int',size:1,last_modified:0}],
  [{name:'Data.int',size:1,last_modified:0},{name:'data.int',size:1,last_modified:0}],[]])bad.push({...ready(),candidates:[{...candidate(),files}]});
 for(const response of bad)await assert.rejects(Library.createClient({api:{request:async()=>response}}).begin(installation()),{code:'gameLibrary.invalidResponse'});
});

test('healthy SSE never polls and replays cannot move the detection backwards',async()=>{
 const source=events(),progress=[];
 const client=Library.createClient({api:{request:async()=>assert.fail('Healthy SSE polled HTTP')},EventSource:source.Events,delay:async()=>assert.fail('Healthy SSE started a poll timer')});
 const pending=client.watch(detecting(),{onProgress:value=>{progress.push(value.revision);value.name='Caller mutation';}});
 assert.equal(source.stream.url,BASE+'/detections/'+id+'/events');
 source.stream.emit('progress',{...detecting(),revision:2,progress:{phase:'hashing',done:1,total:10}});source.stream.emit('progress',{...detecting(),revision:1});
 source.stream.emit('progress',ready());assert.equal((await pending).name,'Synthetic game');assert.deepEqual(progress,[0,2,3]);assert.equal(source.stream.closed,true);
});

test('no_match may explain a rejected fingerprint but never carries an import grant',async()=>{
 const rejected={...candidate(),confirmed:false};delete rejected.selection_id;
 const response={...ready(),status:'no_match',matched:false,candidates:[rejected]};
 assert.equal((await Library.createClient({api:{request:async()=>response}}).begin(installation())).status,'no_match');
 await assert.rejects(Library.createClient({api:{request:async()=>({...response,candidates:[candidate()]})}}).begin(installation()),{code:'gameLibrary.invalidResponse'});
});

test('invalid SSE snapshots and revoked sessions stop the observation',async()=>{
 for(const value of ['not json',{...ready(),detection_id:'e'.repeat(32)},{...ready(),revision:0}]){
  const source=events(),pending=Library.createClient({api:{request:async()=>assert.fail()},EventSource:source.Events}).watch(detecting());
  source.stream.emit('progress',value);await assert.rejects(pending);assert.equal(source.stream.closed,true);
 }
 const source=events(),pending=Library.createClient({api:{request:async()=>assert.fail()},EventSource:source.Events}).watch(detecting());
 source.stream.emit('revoked',{});await assert.rejects(pending,{status:403});assert.equal(source.stream.closed,true);
});

test('fallback uses bounded exponential delays and no one-second polling',async()=>{
 const delays=[],calls=[];let revision=0;
 const client=Library.createClient({api:{request:async path=>{calls.push(path);revision++;return revision===3?ready():{...detecting(),revision};}},delay:async milliseconds=>{delays.push(milliseconds);}});
 assert.equal((await client.watch(detecting())).state,'ready');assert.deepEqual(delays,[2000,4000,8000]);assert.equal(calls.length,3);
 const source=events(),closedDelays=[];
 const fallback=Library.createClient({api:{request:async()=>ready()},EventSource:source.Events,delay:async value=>closedDelays.push(value)}).watch(detecting());
 source.stream.readyState=2;source.stream.emit('error',{});assert.equal((await fallback).state,'ready');assert.deepEqual(closedDelays,[2000]);
});

test('aborting closes SSE and a terminal result opens no stream or timer',async()=>{
 const source=events(),controller=new AbortController();
 const pending=Library.createClient({api:{request:async()=>assert.fail()},EventSource:source.Events}).watch(detecting(),{signal:controller.signal});
 controller.abort();await assert.rejects(pending,{name:'AbortError'});assert.equal(source.stream.closed,true);
 assert.equal((await Library.createClient({api:{request:async()=>assert.fail()},EventSource:class{constructor(){assert.fail('Terminal result opened SSE');}}}).watch(ready())).state,'ready');
});

test('cancel sends one explicit delete bound to the detection identity',async()=>{
 const calls=[];const client=Library.createClient({api:{request:async(path,options)=>{calls.push({path,options});return {...detecting(),state:'cancelled',revision:1};}}});
 assert.equal((await client.cancel(detecting())).state,'cancelled');assert.equal(calls[0].path,BASE+'/detections/'+id);assert.equal(calls[0].options.method,'DELETE');assert.deepEqual(calls[0].options.json,{});
});
