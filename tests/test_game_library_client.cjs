'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const Library=require('../static/game-library.js');
const BASE='/api/v1/local-game-library',id='a'.repeat(32),installationId='b'.repeat(32),selectionId='c'.repeat(32);
const installation=()=>({installation_id:installationId,store:'steam',store_id:'1234',name:'Synthetic game',directory_name:'Synthetic Game'});
const detecting=()=>({success:true,detection_id:id,installation_id:installationId,name:'Synthetic game',state:'detecting',revision:0,progress:{phase:'matching',done:0,total:0}});
const candidate=()=>({profile_id:'fixture:synthetic',version:'1.0.0',name:'Synthetic profile',edition:'Test edition',confirmed:true,selection_id:selectionId,
 files:[{name:'data/scene.int',size:10,last_modified:123456789}]});
const ready=()=>({...detecting(),state:'ready',revision:3,status:'confirmed',matched:true,candidates:[candidate()],progress:{phase:'hashing',done:10,total:10}});
const experimental=()=>({...ready(),status:'unverified',matched:false,
 vn:{engine:'KiriKiri',lines:8,speaker_lines:4,images:1,skipped:2,issues:['limit','encoding']},
 candidates:[{...candidate(),profile_id:'vn_auto:local-test',confirmed:false}]});
test('VN scan uses an opaque installation or the native picker and activates only an explicit selection',async()=>{
 const requests=[],result=experimental(),choice=result.candidates[0];
 const profile={profile_id:choice.profile_id,version:choice.version,sources:[{name:'data/scene.int'}],availability:{read:true,write:true}};
 const client=Library.createClient({delay:async()=>{},api:{request:async(path,options)=>{
  requests.push([path,options?.json]);
  if(path.endsWith('/vn-detections'))return detecting();
  if(path.endsWith('/vn-activate'))return {success:true,items:[profile]};
  if(path.endsWith('/detections/'+id))return result;
  assert.fail('Unexpected call '+path);
 }}});
 const initial=await client.beginVN({...installation(),root:'not sent'},'pl');
 assert.deepEqual(await client.watch(initial),result);
 assert.deepEqual(requests,[[BASE+'/vn-detections',{installation_id:installationId,target_locale:'pl'}],[BASE+'/detections/'+id,undefined]]);
 await client.beginVN();assert.deepEqual(requests.at(-1),[BASE+'/vn-detections',{}]);
 assert.deepEqual(await client.activateVN(choice),profile);
 assert.deepEqual(requests.at(-1),[BASE+'/vn-activate',{selection_id:selectionId}]);
});
test('only an explicit RenPy retry selects the base script without changing the source language',async()=>{
 const requests=[];
 const client=Library.createClient({api:{request:async(path,options)=>{
  assert.equal(path,BASE+'/vn-detections');requests.push(options.json);return detecting();
 }}});
 await client.beginVN(undefined,'pl',false,'ja',true);
 await client.beginVN(installation(),'pl',false,'ja',true);
 await client.beginVN(undefined,'pl',false,'ja');
 await assert.rejects(client.beginVN(undefined,'pl',true,'ja',true),{code:'gameLibrary.invalidResponse'});
 await assert.rejects(client.beginVN(undefined,'pl',false,'ja','true'),{code:'gameLibrary.invalidResponse'});
 assert.deepEqual(requests,[{target_locale:'pl',source_locale:'ja',renpy_base:true},
  {installation_id:installationId,target_locale:'pl',source_locale:'ja',renpy_base:true},{target_locale:'pl',source_locale:'ja'}]);
});
test('only an explicit Polish or Turkish VN rescan requests the Amaterasu map',async()=>{
 const requests=[];
 const client=Library.createClient({api:{request:async(path,options)=>{
  assert.equal(path,BASE+'/vn-detections');requests.push(options.json);return detecting();
 }}});
 await client.beginVN(undefined,'pl',false);
 await client.beginVN(undefined,'pl-PL',true);
 await client.beginVN(installation(),'tr-TR',true);
 await client.beginVN(undefined,'tr');
 for(const [target,flag] of [['fr',true],['plx',true],[undefined,true],['tr','true'],['pl',1]])
  await assert.rejects(client.beginVN(undefined,target,flag),{code:'gameLibrary.invalidResponse'});
 assert.deepEqual(requests,[{target_locale:'pl'},{target_locale:'pl-PL',amaterasu_latin:true},
  {installation_id:installationId,target_locale:'tr-TR',amaterasu_latin:true},{target_locale:'tr'}]);
});
test('KiriKiri retries preserve the pair and never send a disabled or mixed option',async()=>{
 const requests=[];
 const client=Library.createClient({api:{request:async(path,options)=>{
  assert.equal(path,BASE+'/vn-detections');requests.push(options.json);return detecting();
 }}});
 for(const item of [undefined,installation()]){
  const expected={...(item?{installation_id:installationId}:{}),target_locale:'pl',source_locale:'en'};
  await client.beginVN(item,'pl',false,'en',false,true,false);
  await client.beginVN(item,'pl',false,'en',false,false,true);
  await client.beginVN(item,'pl',false,'en',false,false,false,true);
  await client.beginVN(item,'pl',false,'en',false,false,false);
  assert.deepEqual(requests.splice(0),[{...expected,kag_unicode:true},{...expected,kunado_shared_picker:true},{...expected,wee3_music_metadata:true},expected]);
 }
 for(let bits=0;bits<32;bits++){
  const flags=[1,2,4,8,16].map(mask=>Boolean(mask&bits));
  if(flags.filter(Boolean).length<2)continue;
  const [latin,base,kag,picker,music]=flags;
  await assert.rejects(client.beginVN(undefined,'pl',latin,'en',base,kag,picker,music),{code:'gameLibrary.invalidResponse'});
 }
 for(const flag of [null,'false','true',0,1,{},[]]){
  await assert.rejects(client.beginVN(undefined,'pl',false,'en',false,flag),{code:'gameLibrary.invalidResponse'});
  await assert.rejects(client.beginVN(undefined,'pl',false,'en',false,false,false,flag),{code:'gameLibrary.invalidResponse'});
  await assert.rejects(client.beginVN(undefined,'pl',false,'en',false,false,flag),{code:'gameLibrary.invalidResponse'});
 }
 assert.deepEqual(requests,[]);
});
test('KiriKiri summaries accept only a single known opt-in state for the matching engine',async()=>{
 const client=Library.createClient({api:{request:async()=>assert.fail('Validation must not start an import')}});
 const sample=experimental();
 for(const key of ['kag_unicode','kunado_shared_picker','wee3_music_metadata']){
  for(const state of ['available','selected']){
   const vn={...sample.vn,[key]:state};
   assert.deepEqual((await client.watch({...sample,vn})).vn,vn);
   if(key!=='wee3_music_metadata')
    await assert.rejects(client.watch({...sample,vn:{...vn,wee3_music_metadata:'available'}}),{code:'gameLibrary.invalidResponse'});
   await assert.rejects(client.watch({...sample,vn:{...vn,engine:"Ren'Py"}}),{code:'gameLibrary.invalidResponse'});
   await assert.rejects(client.watch({...sample,vn:{...vn,kag_unicode:'available',kunado_shared_picker:state}}),
    {code:'gameLibrary.invalidResponse'});
  }
  for(const bad of ['','enabled',false,true,null,{},['available'],1])
   await assert.rejects(client.watch({...sample,vn:{...sample.vn,[key]:bad}}),{code:'gameLibrary.invalidResponse'});
 }
});
test('experimental results cannot be promoted or mixed with catalog candidates',async()=>{
 const client=Library.createClient({api:{request:async()=>assert.fail('Invalid request reached transport')}});
 const result=experimental(),choice=result.candidates[0],verified={...choice,confirmed:true,auto_enable:true};
 for(const change of [{matched:true},{status:'confirmed'},{vn:undefined},{candidates:[candidate()]},{candidates:[verified]},
  {vn:{...result.vn,lines:0}},{vn:{...result.vn,images:-1}},{vn:{...result.vn,speaker_lines:9}},{vn:{...result.vn,issues:['<unsafe>']}}])
  await assert.rejects(client.watch({...result,...change}),{code:'gameLibrary.invalidResponse'});
 for(const item of [verified,candidate(),{...choice,selection_id:undefined}])
  await assert.rejects(client.activateVN(item),{code:'gameLibrary.invalidResponse'});
 await assert.rejects(client.activate(verified),{code:'gameLibrary.invalidResponse'});
 await assert.rejects(client.beginVN(undefined,'../../en'),{code:'gameLibrary.invalidResponse'});
});
test('VN evidence preserves private summaries, validates counts and rejects paths',async()=>{
 const client=Library.createClient({api:{request:async()=>assert.fail('Validation should not perform an import')}});
 const report=experimental();
 const vn={...report.vn,issue_counts:{limit:1,encoding:1},languages:['ja','en','zh-Hans','pt-BR'],
  fonts:{found:4,checked:3,covered:0},nested:true,conflicts:1,candidates_engines:['RPG Maker MV/MZ','Tyrano/Electron']};
 assert.deepEqual((await client.watch({...report,vn})).vn,vn);
 const annotated={...vn,engine:'KiriKiri',xp3_notes:['names','sizes','integrity','zero_header']};
 assert.deepEqual((await client.watch({...report,vn:annotated})).vn,annotated);
 for(const xp3_notes of [['notice'],[...annotated.xp3_notes,'notice'],[...annotated.xp3_notes,'notice','patch_unknown']]){
  const withNotice={...annotated,xp3_notes};
  assert.deepEqual((await client.watch({...report,vn:withNotice})).vn,withNotice);
 }
 const knownIndexes=['Hxv4','hnfn','sen:','yuzu','eliF','File'];
 for(const xp3_indexes of [[],['File'],['hnfn','eliF'],knownIndexes]){
  const withIndexes={...annotated,xp3_indexes};
  assert.deepEqual((await client.watch({...report,vn:withIndexes})).vn,withIndexes);
 }
 for(const change of [{issue_counts:{limit:2}},{issue_counts:{limit:1,encoding:2}},
  {xp3_indexes:['File','File']},{xp3_indexes:[...knownIndexes,'File']},{xp3_indexes:null},{xp3_indexes:'File'},
  {xp3_indexes:['file']},{xp3_indexes:['sen']},{xp3_indexes:['hnfn','patch.xp3']},{xp3_indexes:['C:/Games']},
  {xp3_indexes:[['Hxv4']]},{xp3_indexes:[false]},{xp3_indexes:['<script>']},
  {xp3_notes:['notice','notice']},{xp3_notes:['notice',...annotated.xp3_notes,'other']},{xp3_notes:['notice.txt']},
  {xp3_notes:['names','names']},{xp3_notes:['C:/My game']},{xp3_notes:'sizes'},{xp3_notes:null},
  {issue_counts:{limit:1,other:1}},{issue_counts:{limit:0,encoding:2}},
  {issue_counts:{limit:1,encoding:1,other:1}},{issue_counts:null},{issues:['limit','limit']},
  {languages:['JA']},{languages:['zh-hans']},{languages:['ja','ja']},{languages:['../ja']},
  {fonts:{found:1,checked:2,covered:2}},{fonts:{found:2,checked:1,covered:2}},{fonts:{found:4,checked:2}},
  {nested:1},{conflicts:-1},{candidates_engines:['D:\\Games']},{candidates_engines:['/home/user']},
  {candidates_engines:['KiriKiri','KiriKiri']},{engine:'C:/Private/Game'}]){
  await assert.rejects(client.watch({...report,vn:{...vn,...change}}),{code:'gameLibrary.invalidResponse'});
 }
});
test('VN activation rejects changed profile identities or unavailable codecs',async()=>{
 const choice=experimental().candidates[0],profile={profile_id:choice.profile_id,version:choice.version,sources:[{}],availability:{read:true,write:true}};
 for(const items of [[],[profile,profile],[{...profile,version:'2.0.0'}],[{...profile,profile_id:'other:name'}],
  [{...profile,auto_enable:true}],[{...profile,availability:{read:true,write:false}}]]){
  const client=Library.createClient({api:{request:async()=>({success:true,items})}});
  await assert.rejects(client.activateVN(choice),{code:'gameLibrary.invalidResponse'});
 }
});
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
