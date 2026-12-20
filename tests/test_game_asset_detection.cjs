'use strict';
const test=require('node:test'),assert=require('node:assert/strict'),{createHash}=require('node:crypto');
const Assets=require('../static/game-assets.js');
const WorkerCore=require('../static/game-assets-detection-worker.js');
const sha256=require('../static/sha256.min.js');
const digest=value=>createHash('sha256').update(value).digest('hex');
const profile=(id='island',sources=[{name:'scene.int',sha256:digest('scene')}])=>({profile_id:'fixture:'+id,version:'1.0.0',
 name:id,engine:'Fixture',edition:'Inert test edition',sources,availability:{read:true,write:true}});
function file(path,content='scene'){
 const value=new File([content],path.split('/').at(-1));Object.defineProperty(value,'webkitRelativePath',{value:path});
 return value;
}
const options={directory:true,hashFile:async value=>digest(Buffer.from(await value.arrayBuffer()))};

test('only unique complete native fingerprints auto-select; executable/save bytes are never inspected',async()=>{
 const wanted=file('game/Data/scene.int'),exe=file('game/game.exe','MZ'),save=file('game/save/scene.int','save');
 exe.slice=exe.arrayBuffer=()=>assert.fail('Unrelated runtime executable was read');
 save.slice=save.arrayBuffer=()=>assert.fail('Unrelated save was read');
 const recipe=profile('island',[{name:'Data/scene.int',sha256:digest('scene')}]);
 const result=await Assets.detectProfiles([wanted,exe,save],[recipe],options);
 assert.equal(result.matched,true);assert.equal(result.profile_id,recipe.profile_id);assert.equal(result.root,'');
 assert.equal(result.selected_files,1);assert.equal(result.ignored_files,2);
 assert.deepEqual(Assets.selectDirectoryFiles([wanted,exe,save],recipe,{root:result.root}).map(value=>value.name),['Data/scene.int']);
});

test('checksum progress counts unique bytes across files and drops unused work after an edition mismatch',async()=>{
 const first=file('Game/a.bin','aa'),last=file('Game/b.bin','bbbbbb'),other=file('Game/c.bin','unused');
 const profiles=[profile('a',[
  {name:'a.bin',sha256:digest('xx')},{name:'c.bin',sha256:digest('unused')}]),
  profile('b',[{name:'a.bin',sha256:digest('aa')},{name:'b.bin',sha256:digest('bbbbbb')}])];
 const events=[];
 const result=await Assets.detectProfiles([first,last,other],profiles,{directory:true,
  async hashFile(value,{onProgress}){
   assert.notEqual(value,other);
   onProgress(value.size/2,value.size);onProgress(value.size,value.size);
   return options.hashFile(value);
  },
  onProgress:({checkedBytes,plannedBytes,filesDone,filesTotal})=>events.push([checkedBytes,plannedBytes,filesDone,filesTotal])});
 assert.equal(result.profile_id,'fixture:b');
 assert.deepEqual(events,[[1,14,0,3],[2,14,1,3],[5,8,1,2],[8,8,2,2]]);
});

test('nested game-data roots preserve exact relative paths; two roots/editions remain explicit choices',async()=>{
 const recipe=profile('unity',[{name:'Game_Data/shared.assets',sha256:digest('scene')}]);
 const first=file('Steam/Game A/Game_Data/shared.assets'),second=file('Steam/Game B/Game_Data/shared.assets');
 let result=await Assets.detectProfiles([first],[recipe],options);
 assert.equal(result.root,'Game A');assert.equal(result.matched,true);
 assert.equal(Assets.selectDirectoryFiles([first],recipe)[0].name,'Game_Data/shared.assets');
 result=await Assets.detectProfiles([first,second],[recipe],options);
 assert.equal(result.status,'ambiguous');assert.equal(result.matched,false);assert.equal(result.candidates.filter(value=>value.confirmed).length,2);
 assert.throws(()=>Assets.selectDirectoryFiles([first,second],recipe),{code:'gameAssets.ambiguousArchives'});
 assert.equal(await Assets.selectDirectoryFiles([first,second],recipe,{root:'Game B'})[0].text(),'scene');
 result=await Assets.detectProfiles([first],[recipe,{...recipe,profile_id:'fixture:other'}],options);
 assert.equal(result.status,'ambiguous');assert.equal(result.matched,false);
});

test('distinct English and Japanese source slots require an explicit profile when both match',async()=>{
 const common={name:'data.win',sha256:digest('image')};
 const english=profile('english',[{name:'lang_en.ini',sha256:digest('en')},
  {name:'lang_extra_en.ini',sha256:digest('extra-en')},common]);
 const japanese=profile('japanese',[{name:'lang_jp.ini',package:{codec_id:'fixture:ja-pair',version:'1.0.0'},files:[
  {name:'lang_jp.ini',sha256:digest('ja')},{name:'lang_extra_jp.ini',sha256:digest('extra-ja')}]},common]);
 const selected=[file('game/lang_en.ini','en'),file('game/lang_extra_en.ini','extra-en'),
  file('game/lang_jp.ini','ja'),file('game/lang_extra_jp.ini','extra-ja'),file('game/data.win','image')];
 const result=await Assets.detectProfiles(selected,[english,japanese],options);
 assert.equal(result.status,'ambiguous');assert.equal(result.matched,false);
 assert.deepEqual(new Set(result.candidates.filter(c=>c.confirmed).map(c=>c.profile_id)),new Set([english.profile_id,japanese.profile_id]));
 const selectedEnglish=await Assets.detectProfiles(selected.filter(f=>!f.name.includes('_jp.')),[english,japanese],options);
 assert.equal(selectedEnglish.matched,true);assert.equal(selectedEnglish.profile_id,english.profile_id);
});

test('mismatching, partial, absent and unavailable fingerprints never claim a confirmed edition',async()=>{
 const selected=file('game/scene.int');
 assert.equal((await Assets.detectProfiles([selected],[profile('wrong',[{name:'scene.int',sha256:'0'.repeat(64)}])],options)).status,'no_match');
 assert.equal((await Assets.detectProfiles([selected],[profile('paths',[{name:'scene.int'}])],options)).status,'unverified');
 const incomplete=profile('incomplete',[{name:'scene.int',sha256:digest('scene')},{name:'image.int',sha256:digest('image')}]);
 const result=await Assets.detectProfiles([selected],[incomplete],{...options,hashFile:()=>assert.fail('Incomplete recipe must not read file bytes')});
 assert.equal(result.matched,false);assert.deepEqual(result.candidates[0].missing,['image.int']);
 assert.equal((await Assets.detectProfiles([selected],[{...profile(),availability:{read:true,write:false}}],options)).candidates.length,0);
 for(const bad of ['a'.repeat(63),'X'.repeat(64),42])assert.equal(Assets.validProfile(profile('bad',[{name:'scene.int',sha256:bad}])),false);
});

test('path collisions/traversal are rejected and source groups bind every required packaged file',async()=>{
 const recipe=profile('package',[{name:'index.bin',package:{codec_id:'fixture:package',version:'1.0.0'},files:[
  {name:'index.bin',sha256:digest('scene')},{name:'Data/storage.bin',sha256:digest('data')}]}]);
 const result=await Assets.detectProfiles([file('game/index.bin'),file('game/Data/storage.bin','data')],[recipe],options);
 assert.equal(result.matched,true);assert.equal(result.candidates[0].fingerprint_count,2);
 await assert.rejects(Assets.detectProfiles([file('game/../index.bin')],[recipe],options),{code:'gameAssets.wrongArchives'});
 await assert.rejects(Assets.detectProfiles([file('game/index.bin'),file('game/INDEX.bin')],[recipe],options),{code:'gameAssets.ambiguousArchives'});
});

test('loose native files work without directory permission; names alone cannot auto-confirm',async()=>{
 const selected=new File(['scene'],'scene.int');
 assert.equal((await Assets.detectProfiles([selected],[profile()],{...options,directory:false})).matched,true);
 const wrong=new File(['scene'],'other.int');wrong.arrayBuffer=()=>assert.fail('Unrelated loose file was read');
 assert.equal((await Assets.detectProfiles([wrong],[profile()],{...options,directory:false})).status,'no_match');
});

test('detection cancels between candidate fingerprints and cannot publish a stale match',async()=>{
 const controller=new AbortController();let calls=0;
 await assert.rejects(Assets.detectProfiles([file('game/scene.int'),file('game/image.int')],[profile('two',[
  {name:'scene.int',sha256:digest('scene')},{name:'image.int',sha256:digest('scene')}])],{
  directory:true,signal:controller.signal,hashFile:async()=>{calls++;controller.abort(new Error('Changed selection'));return digest('scene');}
 }),/Changed selection/);assert.equal(calls,1);
});

test('incremental worker hashing uses bounded 1 MiB slices and matches independent SHA-256 vectors',async()=>{
 for(const content of [Buffer.alloc(0),Buffer.from('abc'),Buffer.alloc(2*WorkerCore.CHUNK_BYTES+67,0xa7)]){
  if(!content.length)continue; // Intake sources cannot be empty.
  const selected=new File([content],'data.bin'),slice=selected.slice.bind(selected);let reads=0,max=0;
  selected.arrayBuffer=()=>assert.fail('Whole file arrayBuffer must never be called');
  selected.slice=(start,end)=>{reads++;max=Math.max(max,end-start);assert(end-start<=WorkerCore.CHUNK_BYTES);return slice(start,end);};
  const result=await WorkerCore.hashFile(selected,()=>sha256.create());
  assert.equal(result,digest(content));assert.equal(reads,Math.ceil(content.length/WorkerCore.CHUNK_BYTES));assert(max<=WorkerCore.CHUNK_BYTES);
 }
});

class FakeWorker {
 static instances=[];
 constructor(url){this.url=url;this.terminated=false;FakeWorker.instances.push(this);}
 postMessage({id,file}){this.request={id,file};setImmediate(async()=>{if(this.terminated)return;
  const result=await WorkerCore.hashFile(file,()=>sha256.create(),done=>this.onmessage?.({data:{id,done,total:file.size}}));
  if(!this.terminated)this.onmessage?.({data:{id,sha256:result}});
 });}
 terminate(){this.terminated=true;}
}
test('hasher caches by immutable File identity and abort terminates the current worker',async()=>{
 FakeWorker.instances=[];
 const hasher=Assets.createFileHasher({Worker:FakeWorker,workerUrl:'/static/game-assets-detection-worker.js'}),selected=new File(['abc'],'test.bin');
 assert.equal(await hasher.hashFile(selected),digest('abc'));
 const count=FakeWorker.instances.length,request=FakeWorker.instances.at(-1).request;
 assert.equal(await hasher.hashFile(selected),digest('abc'));assert.equal(FakeWorker.instances.length,count);assert.equal(FakeWorker.instances.at(-1).request,request);
 const controller=new AbortController(),pending=hasher.hashFile(new File(['def'],'other.bin'),{signal:controller.signal});
 controller.abort(new Error('Closed wizard'));await assert.rejects(pending,/Closed wizard/);assert.equal(FakeWorker.instances.at(-1).terminated,true);
 assert.equal(await hasher.hashFile(new File(['def'],'other.bin')),digest('def'));assert.equal(FakeWorker.instances.length,count+1);
 hasher.dispose();assert.equal(FakeWorker.instances.at(-1).terminated,true);
});

class Element {
 constructor(){this.children=[];this.listeners=new Map();this.value='';this.hidden=false;this.disabled=false;this.checked=false;this.webkitdirectory=true;this.files=[];this.dataset={};}
 append(...children){this.children.push(...children);}replaceChildren(...children){this.children=[...children];}
 before(){}after(){}closest(){return null;}setAttribute(){}removeAttribute(){}
 addEventListener(name,handler){this.listeners.set(name,handler);}fire(name){this.listeners.get(name)?.();}
}
function mount(profiles,hashFile=options.hashFile,request=async path=>({success:true,items:path.endsWith('?discover=1')?[]:profiles})){
 const ids=['np-game-assets','np-game-enabled','np-game-search','np-game-profile','np-game-files','np-game-choose','np-game-directory',
  'np-game-choose-directory','np-game-fields','np-standard-import','np-game-profile-help','np-game-file-list','np-game-status','np-game-status-text',
  'np-game-progress','np-game-retry','np-game-new-attempt','np-game-detection-status'];
 const nodes=new Map(ids.map(id=>[id,new Element()])),events=[];
 const document={getElementById:id=>nodes.get(id)||null,createElement:()=>new Element(),createComment:()=>new Element(),addEventListener(){},
  documentElement:{lang:'en'},dispatchEvent:event=>events.push(event.type)};
 const saved=[];
 const wizard=Assets.mount({document,api:{request,operationId:()=>'a'.repeat(32)},bridge:{write:async(owner,value)=>{saved.push(structuredClone(value));return true;},onReady(){}},
  translate:(key,values)=>key+(values?JSON.stringify(values):''),hashFile});
 return {wizard,nodes,events,saved};
}
const flush=()=>new Promise(resolve=>setImmediate(resolve));
const catalog='/api/v1/game-assets/profiles';
function trustedFolder({current=[],offers=[],activate,resolve,hashFile}={}){
 const calls=[];
 const host=mount(current,hashFile,async(path,{json,method='GET'}={})=>{
  calls.push({path,method,json});
  if(path===catalog)return {success:true,items:current};
  if(path===catalog+'?discover=1')return {success:true,items:offers.map(({profile_id,version,sources})=>({profile_id,version,anchor:sources[0].name}))};
  if(path===catalog+'/candidates')return {success:true,items:offers.filter(p=>json.profile_ids.includes(p.profile_id)).map(p=>({
   ...p,auto_enable:p.availability.read && p.availability.write,sources:p.sources.map(({rules,...source})=>source)}))};
  if(path===catalog+'/resolve')return resolve?resolve(json):{success:true,suppressed:json.groups.map(()=>[])};
  if(path===catalog+'/activate'){
   if(activate)return activate(json);
   return {success:true,items:[...current.filter(p=>p.profile_id!==json.profile_id),offers.find(p=>p.profile_id===json.profile_id)]};
  }
  if(path==='/api/v1/game-assets/imports')return {import_id:json.operation_id,source_locale:json.source_locale,target_locale:json.target_locale,
   import_kinds:json.import_kinds,state:'ready',can_cancel:false,revision:1,project:{id:'b'.repeat(32),name:json.name,folder:json.folder},
   files:['test.ss'],templates:[],progress:{phase:'ready',done:1,total:1}};
  assert.fail('Unexpected transport '+path);
 });
 return {...host,calls};
}
const folderProfile=()=>({...profile('trial',[
 {name:'Data/Scene.pck',sha256:digest('scene'),rules:[{kind:'dialogue'}]},
 {name:'image.bin',sha256:digest('image'),rules:[{kind:'image'}]}
]),source_locales:['ja']});
const folderFiles=()=>[file('Downloads/Nested/dAtA/sCene.pck'),file('Downloads/Nested/image.bin','image'),file('Downloads/Nested/license.txt','private')];
test('only local path hits request candidates, full fingerprints enable a trusted edition and dialogue sends just the script',async()=>{
 const recipe=folderProfile(),hashed=[];
 const {wizard,calls,saved}=trustedFolder({current:[{...recipe,availability:{read:true,write:false}}],offers:[recipe],
  hashFile:async input=>{hashed.push(input.name);return options.hashFile(input);}});
 await wizard.setImportKinds(['dialogue']);
 const result=await wizard.selectInputFiles(folderFiles(),{directory:true});
 assert.equal(result.matched,true);assert.equal(result.game_folder,true);assert.equal(result.root,'Nested');
 assert.deepEqual(hashed.sort(),['image.bin','sCene.pck']);
 assert.deepEqual(calls,[
  {path:catalog,method:'GET',json:undefined},{path:catalog+'?discover=1',method:'GET',json:undefined},
  {path:catalog+'/candidates',method:'POST',json:{profile_ids:[recipe.profile_id]}},
  {path:catalog+'/activate',method:'POST',json:{profile_id:recipe.profile_id,profile_version:recipe.version}}]);
 assert.deepEqual(wizard.sourceCounts(),{dialogue:1,image:1});assert.deepEqual(wizard.selectedProfile().source_locales,['ja']);
 assert.deepEqual(wizard.readDraft().import_kinds,['dialogue']);assert.equal(JSON.stringify(saved).includes('license.txt'),false);
 const response=await wizard.importFiles({name:'Trial',folder:'trial',source_locale:'ja',target_locale:'pl',import_kinds:['dialogue']});
 assert.equal(response.state,'ready');assert.deepEqual(calls.at(-1).json.files,[{name:'Data/Scene.pck',size:5}]);
 assert.deepEqual(wizard.readDraft().files.map(f=>f.name),['Data/Scene.pck']);
});

test('scope filtering preserves an entire mixed package and skips only the deselected role',async()=>{
 const recipe=folderProfile();
 recipe.sources.push({name:'index.bin',package:{codec_id:'fixture:pack',version:'1.0.0'},
  files:[{name:'index.bin',sha256:digest('a')},{name:'data.bin',sha256:digest('b')}],rules:[{kind:'dialogue'},{kind:'image'}]});
 const {wizard,calls}=trustedFolder({offers:[recipe]});
 await wizard.selectInputFiles([...folderFiles(),file('Downloads/Nested/index.bin','a'),file('Downloads/Nested/data.bin','b')],{directory:true});
 await wizard.setImportKinds(['image']);
 await wizard.importFiles({name:'Trial',folder:'trial',source_locale:'en',target_locale:'pl',import_kinds:['image']});
 assert.deepEqual(calls.at(-1).json.files.map(item=>item.name),['data.bin','image.bin','index.bin']);
});

test('loose files and unrelated folders do not request candidates, hash anything or activate plugins',async()=>{
 const {wizard,calls}=trustedFolder({offers:[folderProfile()],hashFile:()=>assert.fail('Unrelated file read')});
 for(const directory of [false,true]){
  const result=await wizard.selectInputFiles([file('Docs/myData/Scene.pck'),file('Docs/notes.txt')],{directory});
  assert.equal(result.status,'no_match');assert.equal(!!result.game_folder,false);
 }
 assert.deepEqual(calls.map(c=>c.path),[catalog,catalog+'?discover=1']);
});

test('discovery batches large anchor collisions and does not misclassify unrelated plain TXT folders',async()=>{
 const offers=Array.from({length:257},(_,n)=>profile('game'+n,[{name:'0.txt',sha256:digest('edition '+n)}]));
 const {wizard,calls}=trustedFolder({offers});
 const result=await wizard.selectInputFiles([file('Folder/0.txt','unrelated'),file('Folder/1.txt','also unrelated')],{directory:true});
 assert.equal(result.status,'no_match');assert.equal(!!result.game_folder,false);
 const batches=calls.filter(c=>c.path.endsWith('/candidates')).map(c=>c.json.profile_ids);
 assert.deepEqual(batches.map(batch=>batch.length),[256,1]);assert.deepEqual(batches.flat(),offers.map(offer=>offer.profile_id));
 assert.equal(calls.some(c=>c.path.endsWith('/activate')),false);
});

test('unexpected or incomplete catalog replies cannot authorize activation or silently ignore competitors',async()=>{
 const recipe=profile(),anchor={profile_id:recipe.profile_id,version:recipe.version,anchor:'scene.int'};
 for(const items of [[],[recipe],[{...recipe,auto_enable:true,version:'1.1.0'}],[{...profile('unrequested'),auto_enable:true}]]){
  const calls=[];
  const {wizard}=mount([],options.hashFile,async path=>{
   calls.push(path);
   return {success:true,items:path===catalog?[]:path.endsWith('?discover=1')?[anchor]:items};
  });
  await assert.rejects(wizard.selectInputFiles([file('Game/scene.int')],{directory:true}),{code:'gameAssets.invalidProfiles'});
  assert.equal(wizard.isEnabled(),false);assert.equal(calls.some(path=>path.endsWith('/activate')),false);
 }
});

test('a different edition and a partial installation never activate or fall through as loose text',async()=>{
 for(const input of [folderFiles().slice(0,1),[...folderFiles().slice(0,1),file('Downloads/Nested/image.bin','other')]]){
  const {wizard,nodes,calls}=trustedFolder({offers:[folderProfile()]});
  const result=await wizard.selectInputFiles([...input,file('Downloads/Nested/license.txt')],{directory:true});
  assert.equal(result.matched,false);assert.equal(result.game_folder,true);assert.equal(wizard.isEnabled(),false);
  assert.equal(nodes.get('np-game-detection-status').textContent.startsWith('gameAssets.folderMismatch'),true);
  assert.equal(calls.some(c=>c.path.endsWith('/activate')),false);assert.equal(wizard.readDraft().files.length,0);
 }
});

test('import scope selects the only compatible variant and graphics report ignored siblings',async()=>{
 const variants=[{...profile('art'),import_kinds:['image']},{...profile('text'),import_kinds:['dialogue']}];
 const {wizard}=trustedFolder({offers:variants});
 await wizard.setImportKinds(['image']);
 assert.equal((await wizard.selectInputFiles([file('Game/scene.int')],{directory:true})).profile_id,'fixture:art');
 const recipe={...profile('images',[{name:'G00/a.g00',sha256:digest('a'),rules:[{kind:'image'}]}]),import_kinds:['image']};
 const sample=trustedFolder({offers:[recipe]});
 await sample.wizard.selectInputFiles([file('Game/G00/a.g00','a'),file('Game/G00/b.G00'),file('Game/Another/c.g00')],{directory:true});
 const warning=sample.nodes.get('np-game-detection-status').children.at(-1);
 assert.equal(warning.className,'sn-scope-warning');
 assert.equal(warning.textContent,'wizard.feedback.omitted'+JSON.stringify({count:1}));
 assert.equal(sample.wizard.readDraft().files.length,1);
});
test('a bundled successor replaces a confirmed older release without disclosing paths',async()=>{
 const previous=profile('older'),newer=profile('newer');
 const {wizard,calls}=trustedFolder({offers:[previous,newer],resolve:body=>{
  assert.deepEqual(Object.keys(body),['groups']);
  assert.deepEqual(body.groups[0].slice().sort(),[newer.profile_id,previous.profile_id]);
  return {success:true,suppressed:[[previous.profile_id]]};
 }});
 const result=await wizard.selectInputFiles([file('Folder/Private/scene.int')],{directory:true});
 assert.equal(result.profile_id,newer.profile_id);assert.equal(result.root,'Private');
 assert.equal(calls.filter(c=>c.path.endsWith('/activate')).length,1);
 assert.ok(!JSON.stringify(calls).includes('Private'));
});
test('resolution never loses an entire group, accepts foreign IDs or merges installations',async()=>{
 const offers=[profile('older'),profile('newer')];
 for(const suppressed of [[],[['other']],[[offers[0].profile_id,offers[1].profile_id]]]){
  const {wizard,calls}=trustedFolder({offers,resolve:()=>({success:true,suppressed})});
  await assert.rejects(wizard.selectInputFiles([file('Folder/scene.int')],{directory:true}),{code:'gameAssets.invalidProfiles'});
  assert.equal(calls.some(c=>c.path.endsWith('/activate')),false);
 }
 const {wizard}=trustedFolder({offers,resolve:()=>({success:true,suppressed:[[offers[0].profile_id],[offers[0].profile_id]]})});
 const result=await wizard.selectInputFiles([file('Folder/X/scene.int'),file('Folder/Y/scene.int')],{directory:true});
 assert.equal(result.status,'ambiguous');assert.equal(result.folder_issue,'gameAssets.multipleRoots');
});
test('disabled and read-only profiles explain the limitation without offering activation or loose text',async()=>{
 for(const reason of ['disabled','read_only','unavailable']){
  const blocked={...profile(),availability:{read:reason==='read_only',write:false,reason}};
  const {wizard,calls}=trustedFolder({offers:[blocked]});
  const result=await wizard.selectInputFiles([file('Folder/scene.int'),file('Folder/LICENSE.txt')],{directory:true});
  assert.equal(result.game_folder,true);assert.equal(result.matched,false);
  assert.equal(result.candidates[0].blocked,reason);
  assert.ok(result.folder_issue);assert.equal(calls.some(c=>c.path.endsWith('/activate')),false);
 }
});
test('a confirmed conflict with an active profile can activate only the manually selected verified candidate',async()=>{
 const enabled=profile('enabled'),pending=profile('other');
 const {wizard,nodes,calls,events}=trustedFolder({current:[enabled],offers:[enabled,pending]});
 const result=await wizard.selectInputFiles([file('Game/scene.int')],{directory:true});
 assert.equal(result.status,'ambiguous');assert.equal(wizard.isEnabled(),false);
 assert.deepEqual(calls.find(c=>c.path.endsWith('/candidates')).json,{profile_ids:[pending.profile_id]});
 nodes.get('np-game-enabled').checked=true;nodes.get('np-game-enabled').fire('change');await flush();
 nodes.get('np-game-profile').value=pending.profile_id;nodes.get('np-game-profile').fire('change');await flush();
 assert.equal(wizard.readDraft().profile_id,pending.profile_id);assert.deepEqual(wizard.readDraft().files.map(f=>f.name),['scene.int']);
 assert.equal(calls.filter(c=>c.path.endsWith('/activate')).length,1);assert.equal(calls.at(-1).json.profile_id,pending.profile_id);
 assert.equal(wizard.getDetection().status,'ambiguous');assert.ok(events.includes('game-assets:folder-profile'));
});

test('choosing a profile cannot auto-enable it when two verified roots remain',async()=>{
 const recipe=profile(),{wizard,nodes,calls}=trustedFolder({offers:[recipe]});
 const result=await wizard.selectInputFiles([file('Game/scene.int'),file('Game/Other/scene.int')],{directory:true});
 assert.equal(result.status,'ambiguous');assert.equal(nodes.get('np-game-assets').hidden,false);
 nodes.get('np-game-enabled').checked=true;nodes.get('np-game-enabled').fire('change');await flush();
 nodes.get('np-game-profile').value=recipe.profile_id;nodes.get('np-game-profile').fire('change');await flush();
 assert.equal(calls.some(c=>c.path.endsWith('/activate')),false);assert.equal(wizard.readDraft().profile_id,'');
 assert.equal(nodes.get('np-game-detection-status').textContent,'gameAssets.ambiguousArchives');
});

test('denied activation and changed source fingerprints fail closed, and reset rejects a late response',async()=>{
 const recipe=folderProfile();
 for(const activate of [async()=>{throw Object.assign(Error(),{code:'plugin_unavailable'});},
  async()=>({success:true,items:[{...recipe,version:'1.1.0'}]}),
  async()=>({success:true,items:[{...recipe,sources:recipe.sources.map(source=>({...source,sha256:digest('changed')}))}]})]){
  const {wizard,nodes}=trustedFolder({offers:[recipe],activate});
  await assert.rejects(wizard.selectInputFiles(folderFiles(),{directory:true}),{code:'gameAssets.activationFailed'});
  assert.equal(wizard.isEnabled(),false);assert.equal(wizard.getDetection(),null);
  assert.equal(nodes.get('np-game-detection-status').textContent,'gameAssets.activationFailed');
 }
 let reply;
 const {wizard}=trustedFolder({offers:[recipe],activate:()=>new Promise(resolve=>reply=resolve)});
 const pending=wizard.selectInputFiles(folderFiles(),{directory:true});await flush();
 wizard.reset();reply({success:true,items:[recipe]});await assert.rejects(pending,{code:'gameAssets.detectionCancelled'});
 assert.equal(wizard.isEnabled(),false);assert.equal(wizard.readDraft().profile_id,'');
});

test('manual override remaps retained browser folder without another file dialog or upload',async()=>{
 const first=profile(),second=profile('other',[{name:'image.arc',sha256:'f'.repeat(64)}]),{wizard,nodes,events}=mount([first,second]);
 await wizard.load();
 const result=await wizard.selectInputFiles([file('game/scene.int'),file('game/image.arc','image')],{directory:true});
 assert.equal(result.matched,true);assert.equal(wizard.readDraft().profile_id,first.profile_id);
 nodes.get('np-game-profile').value=second.profile_id;nodes.get('np-game-profile').fire('change');await flush();
 assert.equal(wizard.readDraft().profile_id,second.profile_id);assert.deepEqual(wizard.readDraft().files.map(value=>value.name),['image.arc']);
 assert.equal(nodes.get('np-game-detection-status').textContent,'gameAssets.profileSelected'+JSON.stringify({name:second.name,count:1}));
 assert.equal(wizard.getDetection().profile_id,first.profile_id,'Manual selection must not forge a fresh fingerprint receipt');
 assert(events.includes('game-assets:state'));assert.equal(wizard.isBusy(),false);
});

test('manual override cannot guess between complete roots or reuse a stale confirmed status',async()=>{
 const recipe=profile();let hashes=0;
 const {wizard,nodes}=mount([recipe],async value=>{hashes++;return options.hashFile(value);});await wizard.load();
 const result=await wizard.selectInputFiles([file('games/scene.int'),file('games/Copy/scene.int')],{directory:true});
 assert.equal(result.status,'ambiguous');assert.equal(result.matched,false);assert.equal(hashes,2);
 nodes.get('np-game-enabled').checked=true;nodes.get('np-game-enabled').fire('change');await flush();
 nodes.get('np-game-profile').value=recipe.profile_id;nodes.get('np-game-profile').fire('change');await flush();
 assert.deepEqual(wizard.readDraft().files,[]);assert.equal(hashes,2,'Manual choice must not initiate another fingerprint scan');
 assert.equal(nodes.get('np-game-detection-status').textContent,'gameAssets.ambiguousArchives'+JSON.stringify({name:recipe.name,count:0}));
 assert.deepEqual(wizard.getDetection().candidates.map(value=>value.root),['','Copy']);
 assert.throws(()=>Assets.selectDirectoryFiles([file('games/scene.int'),file('games/Copy/scene.int')],recipe),{code:'gameAssets.ambiguousArchives'});
 nodes.get('np-game-profile').value='';nodes.get('np-game-profile').fire('change');await flush();
 assert.equal(nodes.get('np-game-detection-status').hidden,true);assert.equal(nodes.get('np-game-detection-status').textContent,'');
});

test('late detection cannot restore a selection after reset and accepted import intent remains locked',async()=>{
 let release;
 const {wizard}=mount([profile()],async()=>new Promise(resolve=>release=resolve));await wizard.load();
 const pending=wizard.selectInputFiles([file('game/scene.int')],{directory:true});await flush();assert.equal(wizard.isBusy(),true);
 wizard.reset();release(digest('scene'));await assert.rejects(pending,{code:'gameAssets.detectionCancelled'});assert.equal(wizard.readDraft().enabled,false);
 const frozen={...Assets.emptyDraft(),enabled:true,profile_id:profile().profile_id,profile_version:'1.0.0',operation_id:'a'.repeat(32),
  name:'Frozen',folder:'frozen',source_locale:'en',target_locale:'pl',files:[{name:'scene.int',size:5,last_modified:0}],state:'submitted'};
 wizard.reset(frozen);await assert.rejects(wizard.selectInputFiles([file('game/scene.int')],{directory:true}),{code:'gameAssets.selectionLocked'});
 assert.deepEqual(wizard.readDraft(),frozen);
});

test('a failed replacement scan invalidates and persists the previous unsubmitted native selection',async()=>{
 for(const cause of ['invalid-path','hash-failure']) {
  let failHash=false;
  const {wizard,nodes,saved}=mount([profile()],async value=>{
   if(failHash){
    assert.equal(saved.at(-1).enabled,false,'Reset must be durable before reading replacement bytes');
    assert.deepEqual(saved.at(-1).files,[]);
    throw Object.assign(new Error('Local hash failed'),{code:'gameAssets.hashUnavailable'});
   }
   return options.hashFile(value);
  });
  await wizard.load();await wizard.selectInputFiles([file('Original/scene.int')],{directory:true});
  assert.equal(wizard.isEnabled(),true);assert.equal(wizard.readDraft().files.length,1);
  failHash=cause==='hash-failure';
  await assert.rejects(wizard.selectInputFiles([file(cause==='invalid-path'?'Replacement/../scene.int':'Replacement/scene.int')],{directory:true}),
   {code:cause==='invalid-path'?'gameAssets.wrongArchives':'gameAssets.hashUnavailable'});
  assert.equal(wizard.isEnabled(),false,cause);assert.equal(wizard.readDraft().profile_id,'',cause);
  assert.deepEqual(wizard.readDraft().files,[],cause);assert.equal(wizard.getDetection(),null,cause);
  assert.equal(saved.at(-1).enabled,false,cause);assert.equal(saved.at(-1).profile_id,'',cause);assert.deepEqual(saved.at(-1).files,[],cause);
  await assert.rejects(wizard.importFiles({name:'Replacement',folder:'replacement',source_locale:'en',target_locale:'pl'}),{code:'gameAssets.selectProfile'});
  nodes.get('np-game-enabled').checked=true;nodes.get('np-game-enabled').fire('change');await flush();
  nodes.get('np-game-profile').value=profile().profile_id;nodes.get('np-game-profile').fire('change');await flush();
  assert.deepEqual(wizard.readDraft().files,[],cause+' must not leave retained handles to the old folder');
 }
});

test('a cancelled replacement scan cannot revive the previous confirmed native selection',async()=>{
 let wait=false,release;
 const {wizard,saved}=mount([profile()],async value=>wait?new Promise(resolve=>release=resolve):options.hashFile(value));
 await wizard.load();await wizard.selectInputFiles([file('Original/scene.int')],{directory:true});wait=true;
 const controller=new AbortController(),pending=wizard.selectInputFiles([file('Replacement/scene.int')],{directory:true,signal:controller.signal});
 await flush();assert.equal(wizard.isBusy(),true);assert.equal(wizard.isEnabled(),false);assert.deepEqual(saved.at(-1).files,[]);
 controller.abort(new Error('Cancelled replacement'));release(digest('scene'));
 await assert.rejects(pending,/Cancelled replacement/);
 assert.equal(wizard.isEnabled(),false);assert.equal(wizard.getDetection(),null);assert.equal(saved.at(-1).profile_id,'');
});

test('an unresolved ordinary import source lock blocks native controls and programmatic selection',async()=>{
 const {wizard,nodes,saved}=mount([profile()]);await wizard.load();
 const original=wizard.readDraft();
 wizard.sync({busy:false,projectExists:false,finalizing:false,sourceLocked:true});
 for(const id of ['np-game-enabled','np-game-search','np-game-profile','np-game-files','np-game-choose','np-game-directory','np-game-choose-directory'])
  assert.equal(nodes.get(id).disabled,true,id);
 await assert.rejects(wizard.selectInputFiles([file('game/scene.int')],{directory:true}),{code:'gameAssets.selectionLocked'});
 nodes.get('np-game-enabled').checked=true;nodes.get('np-game-enabled').fire('change');await flush();
 nodes.get('np-game-profile').value=profile().profile_id;nodes.get('np-game-profile').fire('change');await flush();
 assert.deepEqual(wizard.readDraft(),original);assert.equal(saved.length,0);
 wizard.sync({busy:false,projectExists:false,finalizing:false});
 assert.equal(nodes.get('np-game-enabled').disabled,false);
 assert.equal((await wizard.selectInputFiles([file('game/scene.int')],{directory:true})).matched,true);
});

test('real browser worker loads only pinned local assets and detects the same native recipe',async()=>{
 const {chromium}=require('@playwright/test'),fs=require('node:fs'),path=require('node:path');
 const browser=await chromium.launch({headless:true});
 try {
  const page=await browser.newPage(),requests=[],errors=[];
  page.on('pageerror',error=>errors.push(error.message));
  const html=fs.readFileSync(path.join(__dirname,'../appearance/neko/project-wizard.html'),'utf8').replace(/{%[\s\S]*?%}/g,'').replace(/{{[\s\S]*?}}/g,'');
  await page.route('**/*',route=>{
   const url=new URL(route.request().url());requests.push(url.pathname);
   if(url.origin!=='http://native-intake.test')return route.abort();
   if(url.pathname==='/')return route.fulfill({contentType:'text/html',body:'<html><body>'+html+'</body></html>'});
   const asset=url.pathname.slice('/static/'.length);
   if(!['game-assets.js','game-assets-detection-worker.js','sha256.min.js'].includes(asset))return route.abort();
   return route.fulfill({contentType:'application/javascript',body:fs.readFileSync(path.join(__dirname,'../static',asset))});
  });
  await page.goto('http://native-intake.test/');
  await page.evaluate(recipe=>{
   window.scriptNekoApi={request:async path=>({success:true,items:path.endsWith('?discover=1')?[]:[recipe]})};window.t=key=>key;
   window.ScriptNekoWizardBridge={write:async()=>true,onReady(){}};
  },profile());
  await page.addScriptTag({url:'http://native-intake.test/static/game-assets.js'});
  const result=await page.evaluate(async()=>{
   const selected=new File(['scene'],'scene.int');Object.defineProperty(selected,'webkitRelativePath',{value:'game/scene.int'});
   await window.ScriptNekoGameAssets.load();
   const result=await window.ScriptNekoGameAssets.selectInputFiles([selected],{directory:true});
   const extra=await window.ScriptNekoGameAssets.hashFile(new File(['abc'],'extra.txt'));
   window.ScriptNekoGameAssets.detach();return {result,extra};
  });
  assert.equal(result.result.matched,true);assert.equal(result.extra,digest('abc'));
  assert(requests.includes('/static/game-assets-detection-worker.js'));assert(requests.includes('/static/sha256.min.js'));
  assert.deepEqual(errors,[]);
 }finally {await browser.close();}
});
