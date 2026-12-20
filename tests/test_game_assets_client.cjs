'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const Assets=require('../static/game-assets.js');
const Drafts=require('../static/wizard-drafts.js');
const {createHash}=require('node:crypto');
const hash=data=>createHash('sha256').update(Buffer.from(data)).digest('hex');
const partSize=8388608;
const id='a'.repeat(32);
const profile=()=>({profile_id:'catsystem2:island',version:'1.0.0',name:'ISLAND',engine:'CatSystem2',edition:'English PC',description:'Profile fixture',plugin_id:'catsystem2',
 sources:[{name:'scene.int',archive:{codec_id:'catsystem2:kif',version:'1.0.0',config:{}},rules:[]},
          {name:'image.int',archive:{codec_id:'catsystem2:kif',version:'1.0.0',config:{}},rules:[]}],availability:{read:true,write:true,reason:null}});
const preparing=()=>({import_id:id,source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image'],state:'preparing',can_cancel:true,revision:1,project:null,files:[],templates:[],progress:{phase:'extracting',done:1,total:2}});
const ready=()=>({import_id:id,source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image'],state:'ready',can_cancel:false,revision:2,project:{id:'b'.repeat(32),name:'Island test',folder:'project-island-test'},files:['BAD_01.cst'],templates:['CatSystem2 CST'],progress:{phase:'ready',done:2,total:2}});
const cancelling=()=>({...preparing(),state:'cancelling',can_cancel:false,revision:2,progress:{phase:'cancelling',done:1,total:2}});
const cancelled=()=>({...preparing(),state:'cancelled',can_cancel:false,revision:3,progress:{phase:'cancelled',done:1,total:2}});
function receiving(files,parts={},sealed=false,importKinds=['dialogue','image']) {
 const sources=files.map(file=>({name:file.name,size:file.size,parts:parts[file.name] || []}));
 for(const source of sources)source.received_bytes=source.parts.reduce((total,part)=>total+part.size,0);
 return {...preparing(),import_kinds:[...importKinds],state:'receiving',requires_upload:!sealed,upload:{part_size:partSize,
  total_bytes:sources.reduce((total,source)=>total+source.size,0),received_bytes:sources.reduce((total,source)=>total+source.received_bytes,0),sealed,sources}};
}
function transport(files,{parts={},losePart=false,importKinds=['dialogue','image']}={}) {
 const calls=[],stored=structuredClone(parts);let sealed=false;
 return {calls,stored,request:async(path,options={})=>{
  calls.push({path,options});
  if(path==='/api/v1/game-assets/imports')return receiving(files,stored,false,importKinds);
  if(options.method==='PUT') {
   const match=path.match(/\/sources\/(.+)\/parts\/(\d+)$/);assert(match);
   const name=match[1].split('/').map(decodeURIComponent).join('/'),position=Number(match[2]),body=options.body;
   assert(body instanceof ArrayBuffer);assert(body.byteLength<=partSize);assert.equal(options.headers['X-Part-SHA256'],hash(body));
   (stored[name] ||= []).push({position,size:body.byteLength,sha256:hash(body)});
   if(losePart){losePart=false;throw Object.assign(new Error('Response lost'),{uncertain:true});}
   return {success:true,import_id:id,kind:'import',state:'receiving',revision:1,
    part:{source_name:name,position,size:body.byteLength,sha256:hash(body)}};
  }
  if(path.endsWith('/seal')){assert.deepEqual(options.json,{});sealed=true;return {...ready(),import_kinds:[...importKinds]};}
  return sealed?{...ready(),import_kinds:[...importKinds]}:receiving(files,stored,false,importKinds);
 }};
}
const plan=files=>({operation_id:id,name:'Island test',folder:'project-island-test',source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image'],profile:profile(),files});

test('native commands require an explicit canonical pair before sending requests or reading files',async()=>{
 const file=new File(['native'],'scene.int');file.slice=()=>assert.fail('Invalid language intent read native bytes');
 const api={request:async()=>assert.fail('Invalid language intent reached the server')};
 const client=Assets.createClient({api});
 for(const pair of [{source_locale:undefined},{target_locale:undefined},{source_locale:''},{target_locale:null},
  {source_locale:'JA'},{target_locale:'pt-br'},{source_locale:'ja_JP'},{target_locale:'x'.repeat(129)}])
  await assert.rejects(client.importFiles({...plan([file]),...pair}),{code:'gameAssets.sameSelection'});
});

test('begin and resume receipts must retain the frozen language pair',async()=>{
 const file=new File(['native'],'scene.int');file.slice=()=>assert.fail('Mismatched receipt read native bytes');
 const client=Assets.createClient({api:{request:async()=>({...receiving([file]),source_locale:'en'})}});
 await assert.rejects(client.importFiles(plan([file])),{code:'gameAssets.invalidReceipt'});
 await assert.rejects(client.resume(id,{languages:{source_locale:'ja',target_locale:'pl'}}),{code:'gameAssets.invalidReceipt'});
 for(const value of [{...ready(),source_locale:undefined},{...ready(),target_locale:'PT-br'}])
  await assert.rejects(Assets.createClient({api:{request:async()=>value}}).resume(id),{code:'gameAssets.invalidReceipt'});
});

test('native publication scope is explicit canonical data and invalid selections read no source bytes',async()=>{
 const file=new File(['native'],'scene.int');file.slice=()=>assert.fail('Invalid publication scope read source bytes');
 const client=Assets.createClient({api:{request:async()=>assert.fail('Invalid scope reached transport')}});
 for(const import_kinds of [undefined,null,[],['image','dialogue'],['dialogue','dialogue'],['graphics'],{dialogue:true,image:false}])
  await assert.rejects(client.importFiles({...plan([file]),import_kinds}),{code:'gameAssets.sameSelection'});
});

test('profile source-language admission rejects mismatch before reading or uploading',async()=>{
 const file=new File(['native'],'scene.int');file.slice=()=>assert.fail('Wrong locale read native bytes');
 const client=Assets.createClient({api:{request:async()=>assert.fail('Wrong locale reached transport')}});
 await assert.rejects(client.importFiles({...plan([file]),profile:{...profile(),source_locales:['ru']}}),{code:'gameAssets.sourceLocaleMismatch'});
});

test('profile source-language lists require unique canonical tags',async()=>{
 for(const values of [[],['RU'],['ru','ru'],['bad_tag'],[null]]) {
  const client=Assets.createClient({api:{request:async()=>({items:[{...profile(),source_locales:values}]})}});
  await assert.rejects(client.profiles(),{code:'gameAssets.invalidProfiles'});
 }
 const client=Assets.createClient({api:{request:async()=>({items:[{...profile(),source_locales:['ru','ja-JP']}]})}});
 assert.deepEqual((await client.profiles())[0].source_locales,['ru','ja-JP']);
});

test('package validation accepts one or more files and requires the primary file',async()=>{
 const definition=profile();
 const source={name:'scene.int',package:{codec_id:'catsystem2:kif',version:'1.0.0'},rules:[]};
 const clientFor=files=>Assets.createClient({api:{request:async()=>({
  items:[{...definition,sources:[{...source,files}]}]
 })}});
 for(const files of [[{name:'scene.int'}],[{name:'scene.int'},{name:'sidecar.int'}]])
  assert.deepEqual((await clientFor(files).profiles())[0].sources[0].files,files);
 for(const files of [[],[{name:'sidecar.int'}]])
  await assert.rejects(clientFor(files).profiles(),{code:'gameAssets.invalidProfiles'});
});

test('image-only publication still uploads complete selected native source archives',async()=>{
 const files=[new File(['scripts-and-opaque'],'scene.int'),new File(['native-images'],'image.int')];
 const api=transport(files,{importKinds:['image']});
 const result=await Assets.createClient({api,hashPart:async bytes=>hash(bytes)}).importFiles({...plan(files),import_kinds:['image']});
 assert.deepEqual(result.import_kinds,['image']);assert.deepEqual(api.calls[0].options.json.import_kinds,['image']);
 assert.deepEqual(api.calls[0].options.json.files,files.map(file=>({name:file.name,size:file.size})));
 assert.equal(api.calls.filter(call=>call.options.method==='PUT').length,2);
});

test('begin resume and stream receipts must retain the frozen publication scope',async()=>{
 const file=new File(['native'],'scene.int');file.slice=()=>assert.fail('Mismatched scope read source bytes');
 const client=Assets.createClient({api:{request:async()=>receiving([file])}});
 await assert.rejects(client.importFiles({...plan([file]),import_kinds:['image']}),{code:'gameAssets.invalidReceipt'});
 await assert.rejects(client.resume(id,{import_kinds:['image']}),{code:'gameAssets.invalidReceipt'});
 for(const import_kinds of [undefined,null,[],['image','dialogue'],['dialogue','dialogue']])
  await assert.rejects(Assets.createClient({api:{request:async()=>({...ready(),import_kinds})}}).resume(id),{code:'gameAssets.invalidReceipt'});
 let stream;class Events{constructor(){stream=this;this.handlers=new Map();}addEventListener(kind,handler){this.handlers.set(kind,handler);}close(){this.closed=true;}}
 const current=Assets.createClient({api:{request:async()=>({...preparing(),import_kinds:['image']})},EventSource:Events});
 const pending=current.resume(id);for(let count=0;count<8;count++)await Promise.resolve();
 stream.handlers.get('progress')({data:JSON.stringify({...ready(),import_kinds:['dialogue']})});
 await assert.rejects(pending,{code:'gameAssets.invalidReceipt'});assert.equal(stream.closed,true);
});

test('caller mutations cannot change captured scope during begin or resume',async()=>{
 const file=new File(['native'],'scene.int'),import_kinds=['image'];
 const api=transport([file],{importKinds:['image']}),request=api.request;
 api.request=async(...args)=>{const response=await request(...args);import_kinds[0]='dialogue';return response;};
 assert.equal((await Assets.createClient({api,hashPart:async bytes=>hash(bytes)}).importFiles({...plan([file]),import_kinds})).state,'ready');
 assert.deepEqual(api.calls[0].options.json.import_kinds,['image']);
 let release;const gate=new Promise(resolve=>release=resolve),expected=['image'];
 const client=Assets.createClient({api:{request:async()=>{await gate;return {...ready(),import_kinds:['image']};}}});
 const pending=client.resume(id,{import_kinds:expected});expected[0]='dialogue';release();
 assert.deepEqual((await pending).import_kinds,['image']);
});

test('native inspection reports only the selected published projection',async()=>{
 const inspection={profile_id:profile().profile_id,profile_version:'1.0.0',native_context:{source_locale:'ja',target_locale:'pl'},
  import_kinds:['image'],dialogue:0,image:2,sources:[{name:'scene.int',size:5},{name:'image.int',size:5}]};
 const response={...ready(),import_kinds:['image'],inspection};
 assert.equal((await Assets.createClient({api:{request:async()=>response}}).resume(id)).inspection.image,2);
 for(const change of [{import_kinds:['dialogue','image']},{dialogue:1},{image:-1},{image:1.5}])
  await assert.rejects(Assets.createClient({api:{request:async()=>({...response,inspection:{...inspection,...change}})}}).resume(id),{code:'gameAssets.invalidReceipt'});
});

test('a caller cannot mutate the captured pair while begin or SSE is in flight',async()=>{
 const file=new File(['native'],'scene.int'),intent=plan([file]),api=transport([file]),request=api.request;
 api.request=async(...args)=>{const response=await request(...args);intent.source_locale='en';return response;};
 assert.equal((await Assets.createClient({api,hashPart:async bytes=>hash(bytes)}).importFiles(intent)).state,'ready');
 assert.equal(api.calls[0].options.json.source_locale,'ja');
 let stream;
 class Events{constructor(){stream=this;this.handlers=new Map();}addEventListener(kind,handler){this.handlers.set(kind,handler);}close(){this.closed=true;}}
 const languages={source_locale:'ja',target_locale:'pl'};
 const client=Assets.createClient({api:{request:async()=>preparing()},EventSource:Events});
 const pending=client.resume(id,{languages});languages.target_locale='de';
 for(let count=0;count<8;count++)await Promise.resolve();
 stream.handlers.get('progress')({data:JSON.stringify({...ready(),target_locale:'de'})});
 await assert.rejects(pending,{code:'gameAssets.invalidReceipt'});assert.equal(stream.closed,true);
});

test('directory intake preserves exact relative paths and excludes saves and runtime files',async()=>{
 const file=(path,bytes='native')=>{const result=new File([bytes],path.split('/').at(-1));
  Object.defineProperty(result,'webkitRelativePath',{value:path});result.arrayBuffer=()=>assert.fail('Folder selection must not read bytes');return result;};
 const expected={...profile(),sources:[{name:'data/en/scene.ks'},{name:'data/ja/scene.ks'},{name:'data/hero.png'}]};
 const chosen=Assets.selectDirectoryFiles([file('game/data/en/scene.ks'),file('game/data/ja/scene.ks'),
  file('game/data/hero.png'),file('game/save/slot1.sav'),file('game/engine.js')],expected);
 assert.deepEqual(chosen.map(item=>item.name),expected.sources.map(item=>item.name).sort());
 assert.equal(await chosen.find(item=>item.name==='data/en/scene.ks').text(),'native');
 assert.throws(()=>Assets.selectDirectoryFiles([file('game/elsewhere/scene.ks')],expected),{code:'gameAssets.chooseProfileDirectory'});
 assert.throws(()=>Assets.selectDirectoryFiles([file('game/data/en/scene.ks'),file('game/data/en/scene.ks')],expected),{code:'gameAssets.ambiguousArchives'});
 assert.throws(()=>Assets.selectDirectoryFiles([file('game/../data/en/scene.ks')],expected),{code:'gameAssets.wrongArchives'});
});

test('native packages are selected and transferred as complete file groups',async()=>{
 const group={...profile(),sources:[{name:'index.bin',package:{codec_id:'fixture:package',version:'1.0.0'},
  files:[{name:'index.bin'},{name:'storage.bin'}]}]};
 assert.equal(Assets.validProfile(group),true);
 const index=new File(['index'],'index.bin'),storage=new File(['storage'],'storage.bin');
 const api=transport([index,storage]),client=Assets.createClient({api,hashPart:async bytes=>hash(bytes)});
 await assert.rejects(client.importFiles({...plan([index]),profile:group}),{code:'gameAssets.packageIncomplete'});
 assert.equal(api.calls.length,0);
 assert.equal((await client.importFiles({...plan([index,storage]),profile:group})).state,'ready');
 assert.equal(Assets.validProfile({...group,sources:[...group.sources,{name:'storage.bin'}]}),false);
 assert.equal(Assets.validProfile({...group,sources:[{...group.sources[0],files:[{name:'storage.bin'}]}]}),false);
});

test('compact part acknowledgments bind operation source offset bytes and checksum before seal',async()=>{
 const file=new File(['native'],'scene.int');
 for(const change of [ack=>({...ack,import_id:'b'.repeat(32)}),ack=>({...ack,kind:'export'}),
  ack=>({...ack,part:{...ack.part,source_name:'other.int'}}),ack=>({...ack,part:{...ack.part,position:1}}),
  ack=>({...ack,part:{...ack.part,size:1}}),ack=>({...ack,part:{...ack.part,sha256:'0'.repeat(64)}})]){
  const api=transport([file]),request=api.request;
  api.request=async(path,options)=>{const receipt=await request(path,options);return options?.method==='PUT'?change(receipt):receipt;};
  await assert.rejects(Assets.createClient({api,hashPart:async data=>hash(data)}).importFiles(plan([file])),{code:'gameAssets.invalidReceipt'});
  assert(!api.calls.some(call=>call.path.endsWith('/seal')));
 }
});

test('revoked native import stream closes without polling or reconnecting',async()=>{
 let stream;
 class Events{constructor(){stream=this;this.handlers=new Map();}addEventListener(kind,handler){this.handlers.set(kind,handler);}close(){this.closed=true;}}
 const client=Assets.createClient({api:{request:async()=>preparing()},EventSource:Events,delay:()=>assert.fail('revoked stream must not poll')});
 const pending=client.resume(id);
 for(let count=0;count<8;count++)await Promise.resolve();
 stream.handlers.get('revoked')({data:'{"code":"forbidden"}'});
 await assert.rejects(pending,{code:'gameAssets.connectionLost'});
 assert.equal(stream.closed,true);
});

test('catalog is generated from plugin profiles and rejects incomplete/untrusted shapes',async()=>{
 const client=Assets.createClient({api:{request:async()=>({items:[profile()]})}});
 assert.deepEqual(await client.profiles(),[profile()]);
 for(const value of [{}, {items:[{...profile(),sources:[]}]},{items:[{...profile(),sources:[{name:'../scene.int'}]}]},
  {items:[{...profile(),availability:{read:'yes',write:true}}]}]){
  const bad=Assets.createClient({api:{request:async()=>value}});
  await assert.rejects(bad.profiles(),{code:'gameAssets.invalidProfiles'});
 }
});

test('canonical community profiles allow 8192 nested sources and full label/version bounds',async()=>{
 const boundary={...profile(),profile_id:'catsystem2:boundary',name:'a'.repeat(500),engine:'a'.repeat(500),edition:'a'.repeat(500),version:'1.0.0-'+ 'a'.repeat(94),
  sources:Array.from({length:8192},(_,index)=>({name:'folder-'+index+'/scene.int'}))};
 const client=Assets.createClient({api:{request:async()=>({items:[profile(),boundary]})}});
 assert.equal((await client.profiles()).length,2);
 assert.equal(Assets.validProfile({...boundary,name:'a'.repeat(501)}),false);
 assert.equal(Assets.validProfile({...boundary,version:boundary.version+'a'}),false);
 assert.equal(Assets.validProfile({...boundary,sources:[...boundary.sources,{name:'extra.int'}]}),false);
 const longPath=['a'.repeat(255),'a'.repeat(255),'a'.repeat(255),'a'.repeat(254)+'é'].join('/');assert.equal(Buffer.byteLength(longPath),1024);
 assert.equal(Assets.validProfile({...profile(),sources:[{name:longPath}]}),true);
 for(const name of ['../scene.int','dir//scene.int','dir\\scene.int','/scene.int','C:/scene.int','dir/CON.int','dir/name.','dir/name ','dir/scene\x7f.int','bad\ud800.int','a'.repeat(256)])
  assert.equal(Assets.validProfile({...profile(),sources:[{name}]}),false,name);
 assert.equal(Assets.validProfile({...profile(),sources:[{name:'dir/e\u0301.int'},{name:'dir/é.int'}]}),false);
 const metadata=boundary.sources.map(source=>({name:source.name,size:1,last_modified:0}));
 assert.equal(Assets.validDraft({...Assets.emptyDraft(),files:metadata}),true);
 assert.equal(Assets.validDraft({...Assets.emptyDraft(),files:[...metadata,{name:'extra.int',size:1,last_modified:0}]}),false);
});

test('all canonical sources can upload with separately encoded nested path segments',async()=>{
 const files=Array.from({length:300},(_,index)=>new File(['x'],'folder '+index+'/scene.int'));
 const native={...profile(),sources:files.map(file=>({name:file.name}))};
 const api=transport(files),client=Assets.createClient({api,hashPart:async bytes=>hash(bytes)});
 assert.equal((await client.importFiles({...plan(files),profile:native})).state,'ready');
 assert.equal(api.calls.filter(call=>call.options.method==='PUT').length,300);
 assert(api.calls[1].path.endsWith('/sources/folder%200/scene.int/parts/0'));
});

test('native upload freezes a JSON plan and hashes bounded parts without reading whole File buffers',async()=>{
 const first=new File([new Uint8Array(partSize+14)],'scene.int'),second=new File(['native-images'],'image.int');
 first.arrayBuffer=()=>assert.fail('Native browser archives must not be materialized for hashing');
 second.arrayBuffer=()=>assert.fail('Native browser archives must not be materialized for hashing');
 const api=transport([first,second]),client=Assets.createClient({api,hashPart:async bytes=>hash(bytes)}),progress=[];
 assert.equal((await client.importFiles(plan([first,second]),{onProgress:value=>progress.push(value)})).state,'ready');
 const {path,options}=api.calls[0];assert.equal(path,'/api/v1/game-assets/imports');assert.equal(options.method,'POST');assert.equal(options.body,undefined);
 assert.deepEqual(options.json,{name:'Island test',folder:'project-island-test',profile_id:'catsystem2:island',profile_version:'1.0.0',operation_id:id,
  source_locale:'ja',target_locale:'pl',import_kinds:['dialogue','image'],
  files:[{name:'scene.int',size:first.size},{name:'image.int',size:second.size}]});
 const puts=api.calls.filter(call=>call.options.method==='PUT');assert.equal(puts.length,3);
 assert.deepEqual(puts.map(call=>call.options.body.byteLength),[partSize,14,second.size]);
 assert(puts[1].path.endsWith('/parts/'+partSize));assert(api.calls.at(-1).path.endsWith('/seal'));
 assert(progress.some(value=>value.state==='receiving' && value.requires_upload && value.uploading));
});

test('resume verifies received part hashes and sends only missing byte offsets',async()=>{
 const file=new File([new Uint8Array(partSize+9)],'scene.int'),first=await file.slice(0,partSize).arrayBuffer();
 file.arrayBuffer=()=>assert.fail('No full File reads');
 const api=transport([file],{parts:{'scene.int':[{position:0,size:partSize,sha256:hash(first)}]}});
 const client=Assets.createClient({api,hashPart:async bytes=>hash(bytes)});
 assert.equal((await client.importFiles(plan([file]))).state,'ready');
 assert.deepEqual(api.calls.filter(call=>call.options.method==='PUT').map(call=>call.path.split('/').at(-1)),[String(partSize)]);
});

test('an accepted seal with unavailable durable parts can resume and repair before resealing',async()=>{
 const scene=new File(['scene'],'scene.int'),image=new File(['image'],'image.int');
 const api=transport([scene,image],{parts:{'scene.int':[{position:0,size:scene.size,sha256:hash(await scene.arrayBuffer())}]}});
 const original=api.request;api.request=async(...args)=>{const value=await original(...args);
  return value.state==='receiving'?{...value,upload:{...value.upload,sealed:true},requires_upload:true}:value;};
 const client=Assets.createClient({api,hashPart:async bytes=>hash(bytes)});
 const partial=await client.resume(id);assert.equal(partial.upload.sealed,true);assert.equal(partial.requires_upload,true);
 assert(partial.upload.received_bytes<partial.upload.total_bytes);
 assert.equal((await client.importFiles(plan([scene,image]))).state,'ready');
 assert.deepEqual(api.calls.filter(call=>call.options.method==='PUT').map(call=>call.path.split('/sources/')[1]),['image.int/parts/0']);
 assert(api.calls.at(-1).path.endsWith('/seal'));
});

test('changed source bytes fail before replacing a received part or sealing the upload',async()=>{
 const file=new File(['changed'],'scene.int'),api=transport([file],{parts:{'scene.int':[{position:0,size:file.size,sha256:'0'.repeat(64)}]}});
 const client=Assets.createClient({api,hashPart:async bytes=>hash(bytes)});
 await assert.rejects(client.importFiles(plan([file])),{code:'gameAssets.changedArchive'});
 assert.deepEqual(api.calls.map(call=>call.options.method),['POST']);
});

test('a changed accepted tail is rejected before filling an earlier missing part',async()=>{
 const file=new File([new Uint8Array(partSize+9)],'scene.int');
 const api=transport([file],{parts:{'scene.int':[{position:partSize,size:9,sha256:'0'.repeat(64)}]}});
 const client=Assets.createClient({api,hashPart:async bytes=>hash(bytes)});
 await assert.rejects(client.importFiles(plan([file])),{code:'gameAssets.changedArchive'});
 assert.deepEqual(api.calls.map(call=>call.options.method),['POST']);
});

test('a lost PUT response resumes using server receipts without resending an accepted part',async()=>{
 const file=new File(['scenario'],'scene.int'),api=transport([file],{losePart:true}),client=Assets.createClient({api,hashPart:async bytes=>hash(bytes)});
 await assert.rejects(client.importFiles(plan([file])),{uncertain:true});
 assert.equal((await client.importFiles(plan([file]))).state,'ready');
 assert.equal(api.calls.filter(call=>call.options.method==='PUT').length,1);
});

test('closing during a part digest cannot publish stale progress or send another request',async()=>{
 const file=new File(['scenario'],'scene.int'),api=transport([file]),controller=new AbortController();
 let release,started;const hashing=new Promise(resolve=>started=resolve),progress=[];
 const client=Assets.createClient({api,hashPart:async bytes=>{started();await new Promise(resolve=>release=resolve);return hash(bytes);}});
 const pending=client.importFiles(plan([file]),{signal:controller.signal,onProgress:value=>progress.push(value)});
 await hashing;const count=progress.length,reason=new Error('View closed');controller.abort(reason);release();
 await assert.rejects(pending,error=>error===reason);
 assert.equal(progress.length,count);assert.deepEqual(api.calls.map(call=>call.options.method),['POST']);
});

test('invalid upload counters hashes positions and renamed source receipts fail before file reads',async()=>{
 const file=new File(['scenario'],'scene.int');file.slice=()=>assert.fail('Malformed receipt must fail before reading the source');
 const base=receiving([file]);
 for(const upload of [{...base.upload,part_size:64*1024**2},{...base.upload,total_bytes:99},{...base.upload,received_bytes:99},
  {...base.upload,sources:[{...base.upload.sources[0],name:'other.int'}]},
  {...base.upload,sources:[{...base.upload.sources[0],parts:[{position:1,size:1,sha256:'bad'}]}]}]){
  const client=Assets.createClient({api:{request:async()=>({...base,upload})}});
  await assert.rejects(client.importFiles(plan([file])),{code:'gameAssets.invalidReceipt'});
 }
});

test('wrong filenames, duplicate archives and unavailable export fail before uploading',async()=>{
 let calls=0;const client=Assets.createClient({api:{request:async()=>{calls++;return ready();}}});
 for(const files of [[new File(['x'],'other.int')],[new File(['x'],'SCENE.INT')],[new File(['x'],'scene.int'),new File(['x'],'SCENE.INT')]])
  await assert.rejects(client.importFiles({...plan(files),name:'Test',folder:'test'}),{code:'gameAssets.wrongArchives'});
 const unavailable=profile();unavailable.availability.write=false;
 await assert.rejects(client.importFiles({operation_id:id,name:'Test',folder:'test',profile:unavailable,files:[new File(['x'],'scene.int')]}),{code:'gameAssets.selectProfile'});
 assert.equal(calls,0);
});

test('SSE progress reaches ready and closes; healthy streams do not run a timer poll',async()=>{
 let stream;const calls=[],progress=[];
 class Events {
  constructor(path){this.path=path;this.handlers=new Map();this.closed=false;this.readyState=1;stream=this;}
  addEventListener(kind,fn){this.handlers.set(kind,fn);}
  close(){this.closed=true;}
  emit(value){this.handlers.get('progress')({data:JSON.stringify(value)});}
 }
 const client=Assets.createClient({api:{request:async path=>{calls.push(path);return preparing();}},EventSource:Events,delay:()=>assert.fail('SSE must not poll')});
 const result=client.resume(id,{onProgress:value=>progress.push(value)});await Promise.resolve();await Promise.resolve();
 assert.equal(stream.path,'/api/v1/game-assets/imports/'+id+'/events');
 stream.emit({...preparing(),revision:2,progress:{phase:'documents',done:2,total:2}});stream.emit(ready());
 assert.equal((await result).state,'ready');assert.equal(stream.closed,true);assert.equal(calls.length,1);assert.equal(progress.length,3);
});

test('resume reads the same operation without another upload plan or file read',async()=>{
 const calls=[];const client=Assets.createClient({api:{request:async(path,options)=>{calls.push({path,options});return ready();}}});
 assert.equal((await client.resume(id)).project.id,'b'.repeat(32));
 assert.equal(calls[0].path,'/api/v1/game-assets/imports/'+id);assert.equal(calls[0].options.body,undefined);
});

test('cancellation validates the canonical import identity and sends only an empty command body',async()=>{
 const calls=[],controller=new AbortController();
 const client=Assets.createClient({api:{request:async(path,options)=>{calls.push({path,options});return cancelled();}}});
 for(const invalid of [undefined,null,'','a'.repeat(31),'A'.repeat(32),'../'+id,id+'/cancel'])
  await assert.rejects(client.cancel(invalid),{code:'gameAssets.invalidReceipt'});
 assert.equal(calls.length,0);
 assert.equal((await client.cancel(id,{signal:controller.signal,languages:{source_locale:'ja',target_locale:'pl'},import_kinds:['dialogue','image']})).state,'cancelled');
 assert.equal(calls.length,1);assert.equal(calls[0].path,'/api/v1/game-assets/imports/'+id+'/cancel');
 assert.equal(calls[0].options.method,'POST');assert.deepEqual(calls[0].options.json,{});
 assert.equal(calls[0].options.body,undefined);assert.equal(calls[0].options.signal,controller.signal);
});

test('an accepted cancellation follows SSE until the server confirms its terminal state',async()=>{
 let stream;const calls=[],progress=[];
 class Events {
  constructor(path){this.path=path;this.handlers=new Map();stream=this;}
  addEventListener(kind,handler){this.handlers.set(kind,handler);}
  close(){this.closed=true;}
 }
 const client=Assets.createClient({api:{request:async(path,options)=>{calls.push({path,options});return cancelling();}},
  EventSource:Events,delay:()=>assert.fail('A healthy cancellation stream must not poll')});
 let settled=false;
 const pending=client.cancel(id,{onProgress:value=>progress.push(value)}).then(value=>{settled=true;return value;});
 for(let count=0;count<12;count++)await Promise.resolve();
 assert.equal(settled,false);assert.equal(stream.path,'/api/v1/game-assets/imports/'+id+'/events');
 stream.handlers.get('progress')({data:JSON.stringify(cancelled())});
 assert.equal((await pending).state,'cancelled');assert.equal(stream.closed,true);
 assert.equal(calls[0].path,'/api/v1/game-assets/imports/'+id+'/cancel');
 assert.equal(calls.filter(call=>call.options.method==='POST').length,1);
 assert.equal(progress.at(-1).state,'cancelled');
});

test('resuming a cancelled operation never opens progress streams or uploads more source parts',async()=>{
 const calls=[],file=new File(['native'],'scene.int');file.slice=()=>assert.fail('Cancelled operations cannot read source bytes');
 const client=Assets.createClient({api:{request:async(path,options)=>{calls.push({path,options});return cancelled();}},
  EventSource:class {constructor(){assert.fail('A terminal cancellation must not open a stream');}},
  delay:()=>assert.fail('A terminal cancellation must not poll'),hashPart:()=>assert.fail('Cancelled operations cannot hash source bytes')});
 assert.equal((await client.resume(id)).state,'cancelled');
 assert.equal((await client.importFiles(plan([file]))).state,'cancelled');
 assert.deepEqual(calls.map(call=>call.path),['/api/v1/game-assets/imports/'+id,'/api/v1/game-assets/imports']);
 assert.equal(calls[1].options.json.operation_id,id);
 assert(!calls.some(call=>call.options.method==='PUT' || call.path.endsWith('/seal')));
});

test('retrying a lost cancellation acknowledgment targets the same operation without a new upload',async()=>{
 const calls=[];let lost=true;
 const client=Assets.createClient({api:{request:async(path,options)=>{
  calls.push({path,options});
  assert.equal(path,'/api/v1/game-assets/imports/'+id+'/cancel');
  if(lost){lost=false;throw Object.assign(new Error('Acknowledgment lost'),{uncertain:true});}
  return cancelled();
 }}});
 await assert.rejects(client.cancel(id),{uncertain:true});
 assert.equal((await client.cancel(id)).state,'cancelled');
 assert.equal(calls.length,2);assert.deepEqual(calls[0].options.json,{});assert.deepEqual(calls[1].options.json,{});
 assert.equal(calls[0].options.method,'POST');assert.equal(calls[1].options.method,'POST');
});

test('all import reads reject missing or non-boolean cancellation capabilities',async()=>{
 for(const can_cancel of [undefined,null,0,1,'true','false',[],{}]) {
  const client=Assets.createClient({api:{request:async()=>({...ready(),can_cancel})}});
  await assert.rejects(client.resume(id),{code:'gameAssets.invalidReceipt'});
  await assert.rejects(client.cancel(id),{code:'gameAssets.invalidReceipt'});
 }
});

test('resubmitted import plans continue tracking cancellation instead of treating it as complete',async()=>{
 const file=new File(['native'],'scene.int'),calls=[],values=[cancelling(),cancelling(),cancelled()];
 file.slice=()=>assert.fail('Cancelling import plans cannot read source bytes');
 const client=Assets.createClient({api:{request:async(path,options)=>{calls.push({path,options});return values.shift();}},delay:async()=>{}});
 assert.equal((await client.importFiles(plan([file]))).state,'cancelled');
 assert.deepEqual(calls.map(call=>call.path),['/api/v1/game-assets/imports','/api/v1/game-assets/imports/'+id,'/api/v1/game-assets/imports/'+id]);
 assert(!calls.some(call=>call.options.method==='PUT' || call.path.endsWith('/seal')));
});

test('an interrupted receiving job returns part receipts instead of opening an endless stream',async()=>{
 const interrupted=receiving([{name:'scene.int',size:9}]);
 const client=Assets.createClient({api:{request:async()=>interrupted},EventSource:class {constructor(){assert.fail('An interrupted upload requires files.');}}});
 const result=await client.resume(id);assert.equal(result.requires_upload,true);assert.equal(result.import_id,id);
});

test('receiving progress remains active until the server begins processing and reaches ready',async()=>{
 const accepted=receiving([{name:'scene.int',size:9}],{'scene.int':[{position:0,size:9,sha256:'a'.repeat(64)}]},true);
 const values=[accepted,preparing(),ready()],delays=[];
 const client=Assets.createClient({api:{request:async()=>values.shift()},delay:async milliseconds=>delays.push(milliseconds)});
 assert.equal((await client.resume(id)).state,'ready');assert.deepEqual(delays,[2000,4000]);
});

test('browsers without SSE use backoff when the operation revision stays unchanged',async()=>{
 const delays=[],values=[preparing(),preparing(),preparing(),ready()];
 const client=Assets.createClient({api:{request:async()=>values.shift()},delay:async value=>delays.push(value)});
 assert.equal((await client.resume(id)).state,'ready');assert.deepEqual(delays,[2000,4000,8000]);
});

test('closing the import view interrupts fallback backoff before the next status request',async()=>{
 const controller=new AbortController(),reason=new Error('View closed');
 const {promise,resolve}=Promise.withResolvers();let requests=0;
 const client=Assets.createClient({api:{request:async()=>++requests===1?preparing():ready()},
  delay:()=>{controller.abort(reason);return promise;}});
 const pending=client.resume(id,{signal:controller.signal});
 let settled=false;
 const checked=assert.rejects(pending,error=>error===reason).then(()=>{settled=true;});
 await new Promise(done=>setImmediate(done));
 const interrupted=settled;resolve();await checked;assert.equal(interrupted,true);assert.equal(requests,1);
});

test('an older import receipt cannot replace a newer cancelling state during polling or SSE',async()=>{
 for(const sse of [false,true]){
  let stream;const seen=[],values=[cancelling(),preparing(),cancelled()];
  class Events{
   constructor(){stream=this;}
   addEventListener(kind,handler){if(kind==='progress')this.receive=handler;}
   close(){}
  }
  const client=Assets.createClient({api:{request:async()=>values.shift()},delay:async()=>{},EventSource:sse?Events:undefined});
  const pending=client.resume(id,{onProgress:value=>seen.push(value.state)});
  if(sse){
   await new Promise(done=>setImmediate(done));
   for(const value of values)stream.receive({data:JSON.stringify(value)});
  }
  assert.equal((await pending).state,'cancelled');
  assert.deepEqual(seen,['cancelling','cancelled']);
 }
});

test('foreign or malformed import receipts never select a project',async()=>{
 for(const value of [{...ready(),import_id:'c'.repeat(32)},{...ready(),project:{id:'bad',folder:'bad'}},{...ready(),files:[{}]},{...ready(),state:'complete'}]){
  const client=Assets.createClient({api:{request:async()=>value}});
  await assert.rejects(client.resume(id),{code:'gameAssets.invalidReceipt'});
 }
});

test('closing a progress stream detaches the client without cancelling the server operation',async()=>{
 let stream;const controller=new AbortController();
 class Events {constructor(){stream=this;}addEventListener(){}close(){this.closed=true;}}
 const client=Assets.createClient({api:{request:async()=>preparing()},EventSource:Events});
 const promise=client.resume(id,{signal:controller.signal});await Promise.resolve();await Promise.resolve();
 const reason=new Error('Closing view');controller.abort(reason);await assert.rejects(promise,error=>error===reason);assert.equal(stream.closed,true);
});

test('host-owned draft stores the operation identity and file metadata without source paths or credentials',()=>{
 const empty=Assets.emptyDraft();assert.equal(Assets.validDraft(empty),true);
 const value={...empty,enabled:true,profile_id:profile().profile_id,profile_version:'1.0.0',operation_id:id,import_id:id,
  source_locale:'en',target_locale:'pl',
  name:'Island test',folder:'project-test',files:[{name:'scene.int',size:123,last_modified:100}],state:'preparing'};
 assert.equal(Assets.validDraft(value),true);
 for(const state of ['cancelling','cancelled'])assert.equal(Assets.validDraft({...value,state}),true);
 for(const bad of [{...value,import_id:'b'.repeat(32)},{...value,files:[{...value.files[0],path:'C:/Gry/ISLAND/scene.int'}]},
  {...value,operation_id:null},{...value,state:'unknown'},{...value,files:[{name:'x',size:-1,last_modified:0}]},
  {...value,schema_version:1},{...value,source_locale:''},{...value,target_locale:'PT-br'}])assert.equal(Assets.validDraft(bad),false);
});

test('graphics-only finalization keeps an empty recipe list only with a ready native inspection',async()=>{
 const values=new Map(),storage={getItem:key=>values.get(key)??null,setItem:(key,value)=>values.set(key,value),removeItem:key=>values.delete(key)};
 const store=Drafts.create({storage,owner:['fixture','1'],key:'fixture-key',lock:async(_key,action)=>action()});store.read();
 const native={...Assets.emptyDraft(),enabled:true,profile_id:profile().profile_id,profile_version:'1.0.0',operation_id:id,import_id:id,
  source_locale:'en',target_locale:'pl',
  name:'Graphics project',folder:'project-graphics',files:[{name:'image.int',size:123,last_modified:0}],state:'ready',inspection:{dialogue:0,image:5}};
 const value={...Drafts.empty(),name:'Graphics project',projectId:'b'.repeat(32),stage:'review',pluginDrafts:{game_assets:{data:native,suggestions:{}}},
  finalization:{stage:'configuration',revision:'c'.repeat(64),members:[],accessPlan:{mode:'private',linkDays:30,tunnelRequested:false},
   configuration:{templates:[],engine:'',prompt:'',prompt_mode:'default',source_locale:'en',target_locale:'pl',glossary:[],characters:[],story_context:''}}};
 await store.write(value);assert.deepEqual(store.read().finalization.configuration.templates,[]);
 await assert.rejects(store.write({...value,source_locale:'ja'}),{draftCode:'invalid'});
 await assert.rejects(store.write({...value,finalization:{...value.finalization,configuration:{...value.finalization.configuration,target_locale:'de'}}}),{draftCode:'invalid'});
 for(const changed of [{state:'preparing'},{inspection:{dialogue:1,image:5}},{inspection:{dialogue:0,image:0}},{import_id:'d'.repeat(32)}])
  await assert.rejects(store.write({...value,pluginDrafts:{game_assets:{data:{...native,...changed},suggestions:{}}}}),{draftCode:'invalid'});
 await assert.rejects(store.write({...value,pluginDrafts:{}}),{draftCode:'invalid'});
});

test('host native metadata fits 8192 long source paths while plugin budgets stay bounded',async()=>{
 const values=new Map(),storage={getItem:key=>values.get(key)??null,setItem:(key,value)=>values.set(key,value),removeItem:key=>values.delete(key)};
 const store=Drafts.create({storage,owner:['fixture','1'],key:'fixture-budget',lock:async(_key,action)=>action()});store.read();
 const native={...Assets.emptyDraft(),files:Array.from({length:8192},(_,index)=>({name:String(index).padStart(4,'0')+'/'+
  ['a'.repeat(255),'a'.repeat(255),'a'.repeat(255),'a'.repeat(250)].join('/'),size:1,last_modified:0}))};
 assert(Assets.validDraft(native));
 const entry={data:native,suggestions:{}},draft={...Drafts.empty(),pluginDrafts:{game_assets:entry}};
 assert(Buffer.byteLength(JSON.stringify(entry))>256*1024);await store.write(draft);
 assert.equal(store.read().pluginDrafts.game_assets.data.files.length,8192);
 await assert.rejects(store.write({...draft,pluginDrafts:{community:entry}}),{draftCode:'invalid'});
 await assert.rejects(store.write({...draft,pluginDrafts:{game_assets:{data:{payload:'x'.repeat(32*1024*1024)},suggestions:{}}}}),{draftCode:'invalid'});
 const plugin={data:{payload:'x'.repeat(262100)},suggestions:{}};
 await assert.rejects(store.write({...draft,pluginDrafts:{game_assets:entry,one:plugin,two:plugin,three:plugin,four:plugin}}),{draftCode:'invalid'});
});
