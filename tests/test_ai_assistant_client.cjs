'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {commandClient,weeklyPeriod,shortcutStore}=require('../static/ai-assistant.js');
const browserScope=require('../static/browser-scope.js');
const base='/api/v1/projects/'+'a'.repeat(32)+'/ai-assistant';
const command=()=>({path:base+'/turns',body:{operation_id:'b'.repeat(32),message:'Check the project.',provider:'fixture',model:'fake',confirm_cost:true}});
function storage(){const values=new Map();return {getItem:key=>values.get(key)??null,setItem:(key,value)=>values.set(key,value),removeItem:key=>values.delete(key)};}

test('assistant shortcuts persist across projects and remain isolated by account and installation',()=>{
 const saved=storage(),key=browserScope.key(['installation-a','1'],'ai-assistant-shortcuts',1),first=shortcutStore(saved,key),value={id:'f'.repeat(32),name:'My check',prompt:'Review the last ten dialogues.'};
 first.save(value);assert.deepEqual(shortcutStore(saved,key).list(),[value]);
 for(const scope of [['installation-a','2'],['installation-b','1']])assert.deepEqual(shortcutStore(saved,browserScope.key(scope,'ai-assistant-shortcuts',1)).list(),[]);
 first.save({...value,name:'Renamed'});assert.equal(first.list().length,1);assert.equal(first.list()[0].name,'Renamed');first.remove(value.id);assert.deepEqual(first.list(),[]);
});

test('shortcut storage bounds content and never overwrites corrupted or unavailable storage',()=>{
 const saved=storage(),client=shortcutStore(saved,'private'),value={id:'a'.repeat(32),name:'Valid',prompt:'Check this.'};
 for(const change of [{id:'bad'},{name:' '},{name:'a'.repeat(61)},{prompt:' '},{prompt:'a'.repeat(4001)}])assert.throws(()=>client.save({...value,...change}));
 saved.setItem('private','broken');assert.throws(()=>client.save(value));assert.equal(saved.getItem('private'),'broken');
 saved.removeItem('private');for(let n=0;n<40;n++)client.save({...value,id:n.toString(16).padStart(32,'0')});assert.throws(()=>client.save({...value,id:'f'.repeat(32)}));assert.equal(client.list().length,40);
 const blocked=shortcutStore({getItem:()=>null,setItem:()=>{throw new Error('Quota exceeded');}},'private');assert.throws(()=>blocked.save(value),/Quota/);
});
test('default buttons can be renamed, edited and permanently removed while v1 custom buttons migrate intact',()=>{
 const saved=storage(),custom={id:'a'.repeat(32),name:'My existing button',prompt:'Keep my prompt.'};saved.setItem('private',JSON.stringify({version:1,items:[custom]}));
 const defaults=()=>[{id:'0'.repeat(31)+'1',name:'Review ten',prompt:'Review last ten dialogues.',quickAction:'recent_dialogues'},{id:'0'.repeat(31)+'2',name:'Weekly progress',prompt:'Check this week.',quickAction:'weekly_progress'}],client=shortcutStore(saved,'private',defaults);
 assert.deepEqual(client.list(),[...defaults(),custom]);assert.equal(JSON.parse(saved.getItem('private')).version,1,'render never rewrites preferences');
 client.save({...defaults()[0],name:'My review'});assert.equal(client.list()[0].quickAction,'recent_dialogues');assert.equal(JSON.parse(saved.getItem('private')).version,2);
 client.save({...client.list()[0],prompt:'Check only the glossary.'});assert.equal(client.list()[0].quickAction,undefined,'edited prompt has no hidden special command');
 client.remove(defaults()[1].id);const restored=shortcutStore(saved,'private',defaults);assert.deepEqual(restored.list().map(row=>row.name),['My review',custom.name]);assert.deepEqual(restored.list()[1],custom);
 restored.remove(defaults()[0].id);assert.deepEqual(shortcutStore(saved,'private',defaults).list(),[custom]);
});
test('renamed defaults follow translated prompts while explicit custom prompts stay literal',()=>{
 const saved=storage();let prompt='Check last ten.';const defaults=()=>[{id:'0'.repeat(31)+'1',name:'Review',prompt,quickAction:'recent_dialogues'}],client=shortcutStore(saved,'private',defaults);
 client.save({...client.list()[0],name:'My review'});prompt='Sprawdź ostatnie dziesięć.';assert.equal(client.list()[0].prompt,prompt);assert.equal(client.list()[0].quickAction,'recent_dialogues');
 client.save({...client.list()[0],prompt:'My literal request.'});prompt='Other locale';assert.equal(client.list()[0].prompt,'My literal request.');assert.equal(client.list()[0].quickAction,undefined);
});
test('invalid persisted default overrides are rejected without losing any stored data',()=>{
 const saved=storage(),defaults=()=>[{id:'0'.repeat(31)+'1',name:'Review',prompt:'Check last ten.',quickAction:'recent_dialogues'}],client=shortcutStore(saved,'private',defaults);
 for(const builtins of [{unknown:null},{[defaults()[0].id]:{...defaults()[0],defaultPrompt:'yes'}}]){const raw=JSON.stringify({version:2,items:[],builtins});saved.setItem('private',raw);assert.throws(()=>client.list());assert.throws(()=>client.remove(defaults()[0].id));assert.equal(saved.getItem('private'),raw);}
});
function owner(api,store=storage()){return commandClient({api,storage:store,key:'account-project-private',base});}
const uncertain=()=>Object.assign(new Error('Synthetic response lost'),{uncertain:true});

test('a lost assistant response retains exact cost-approved command without automatic rebilling',async()=>{
 const store=storage(),calls=[];let fail=true;const api={request:async(path,options)=>{calls.push({path,...options});if(fail)throw uncertain();return {success:true};}};
 const first=owner(api,store),sent=command();await assert.rejects(first.run(sent));assert.equal(calls.length,1);assert.deepEqual(first.pending(),sent);
 const second=owner(api,store);assert.deepEqual(second.pending(),sent);fail=false;await second.run();assert.deepEqual(calls[1],calls[0]);assert.equal(second.pending(),null);
});
test('pending assistant command blocks replacement by a new paid question',async()=>{
 const client=owner({request:async()=>{throw uncertain();}});await assert.rejects(client.run(command()));await assert.rejects(client.run({...command(),body:{...command().body,operation_id:'c'.repeat(32)}}),/Resolve/);
});
test('confirmed rejection clears the command but an invalid success envelope does not',async()=>{
 const rejected=owner({request:async()=>{throw Object.assign(new Error('No access'),{uncertain:false});}});await assert.rejects(rejected.run(command()));assert.equal(rejected.pending(),null);
 const invalid=owner({request:async()=>({answer:'Unsafe envelope'})});await assert.rejects(invalid.run(command()));assert.deepEqual(invalid.pending(),command());
});
test('storage failure happens before any model admission request',async()=>{
 let requests=0;const client=owner({request:async()=>{requests++;return {success:true};}},{getItem:()=>null,setItem:()=>{throw new Error('Storage unavailable');},removeItem:()=>{}});await assert.rejects(client.run(command()));assert.equal(requests,0);
});
test('assistant commands cannot escape the current project or supported mutation paths',async()=>{
 let requests=0;const client=owner({request:async()=>{requests++;return {success:true};}});
 for(const path of [base+'/credentials',base+'/turns/../../delete','https://example.org'+base+'/turns',base.replace('a'.repeat(32),'c'.repeat(32))+'/turns',base+'/turns/'+'d'.repeat(32)+'/proposals'])await assert.rejects(client.run({...command(),path}));assert.equal(requests,0);
});
test('duplicate send clicks do not dispatch another command',async()=>{
 let done,requests=0;const wait=new Promise(resolve=>{done=resolve;});const client=owner({request:async()=>{requests++;await wait;return {success:true};}});const first=client.run(command());await assert.rejects(client.run());assert.equal(requests,1);done();await first;
});
test('a supportable private history clear is confined to the same account/project route',async()=>{
 const client=owner({request:async()=>({success:true,deleted:4})});assert.equal((await client.run({path:base+'/history/clear',body:{operation_id:'c'.repeat(32)}})).deleted,4);
});
test('the weekly period starts at local Monday but sends exact UTC instants',()=>{
 const now=new Date(2026,9,15,13,45),value=weeklyPeriod(now),start=new Date(value.start);assert.equal(start.getDay(),1);assert.equal(start.getHours(),0);assert.equal(start.getMinutes(),0);assert.equal(new Date(value.end).getTime(),now.getTime());assert.match(value.start,/Z$/);assert.ok((now-start)/86400000<7);
});

test('a lost graphic review admission preserves the selected version without rebilling',async()=>{
 const sent=command();sent.body.graphic_image={graphic_id:'c'.repeat(32),version_id:'d'.repeat(32)};
 const store=storage(),calls=[];let lost=true;const api={request:async(path,{json})=>{calls.push({path,json});if(lost)throw uncertain();return {success:true};}};
 await assert.rejects(owner(api,store).run(sent));const restored=owner(api,store);assert.deepEqual(restored.pending(),sent);lost=false;await restored.run();assert.deepEqual(calls[0],calls[1]);
});
test('graphics action receipt must match exact operation and selected action indexes',async()=>{
 const sent={path:base+'/turns/'+'d'.repeat(32)+'/apply-graphics',body:{operation_id:'b'.repeat(32),action_indexes:[0],confirm:true}};
 const invalid=owner({request:async()=>({success:true,kind:'graphics_actions',operation_id:'c'.repeat(32),action_indexes:[0],results:[]})});await assert.rejects(invalid.run(sent));assert.deepEqual(invalid.pending(),sent);
 const valid=owner({request:async()=>({success:true,kind:'graphics_actions',operation_id:sent.body.operation_id,action_indexes:[0],results:[{graphic_id:'c'.repeat(32),locale:'pl',revision:1,target_text:'Nowa gra'}]})});await valid.run(sent);assert.equal(valid.pending(),null);
});

test('ready generated image approval is journaled and validates the job receipt',async()=>{
 const sent={path:base+'/turns/'+'d'.repeat(32)+'/image-edits/'+'e'.repeat(32)+'/apply',body:{operation_id:'b'.repeat(32),confirm:true}};
 const valid=owner({request:async()=>({success:true,kind:'graphic_image_edit',operation_id:sent.body.operation_id,job_id:'e'.repeat(32),result:{version_id:'f'.repeat(32)}})});await valid.run(sent);assert.equal(valid.pending(),null);
 const invalid=owner({request:async()=>({success:true,kind:'graphic_image_edit',operation_id:sent.body.operation_id,job_id:'c'.repeat(32),result:{version_id:'f'.repeat(32)}})});await assert.rejects(invalid.run(sent));assert.deepEqual(invalid.pending(),sent);
});
