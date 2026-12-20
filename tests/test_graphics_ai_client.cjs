'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {configuration,createCommandClient}=require('../static/graphics-ai-workspace.js');
const project='a'.repeat(32),scope='/api/v1/projects/'+project+'/ai-team/graphics',operation='b'.repeat(32),rev='c'.repeat(64);
const role={provider:'fixture_vision',model:'fixture-model',instruction:''};
const settings={enabled:true,mode:'detect_only',detector:role,editor:{provider:'',model:'',instruction:''},quality:role,tag_name:'Text',min_confidence:.85,max_assets:10,max_calls:30,token_budget:2000000,max_image_jobs:10,preserve_dimensions:true};
const config={success:true,project_id:project,revision:rev,settings,source_locale:'en',target_locale:'pl',can_configure:true,can_start:true,providers:[{id:'fixture_vision',name:'Fixture vision',model_default:'fixture-model',model_editable:true}],image_editors:[]};
const command=()=>({path:scope+'/runs',method:'POST',payload:{operation_id:operation,config_revision:rev,scope:{kind:'selected',graphic_ids:['d'.repeat(32)]},confirm_cost:true}});
const store=()=>{const values=new Map();return {getItem:key=>values.get(key)??null,setItem:(key,value)=>values.set(key,value),removeItem:key=>values.delete(key)};};
test('lost start confirmation retries the exact frozen scope, consent, revision and operation',async()=>{
 const storage=store(),calls=[];let first=true;
 const client=createCommandClient({storage,key:'test',scope,api:{request:async(path,options)=>{calls.push({path,...structuredClone(options)});if(first){first=false;throw {uncertain:true};}return {success:true,operation_id:operation,run:{id:'e'.repeat(32),kind:'graphics'}};}}});
 const desired=command();await assert.rejects(client.run(desired));desired.payload.scope.graphic_ids.push('f'.repeat(32));desired.payload.config_revision='0'.repeat(64);
 assert.equal(client.pending().payload.scope.graphic_ids.length,1);await assert.rejects(client.run(desired),/saved/);await client.run();assert.deepEqual(calls[0],calls[1]);assert.equal(client.pending(),null);
});
test('settings command freezes the caller objects before awaiting and verifies the project receipt',async()=>{
 const storage=store();let release;const wait=new Promise(resolve=>release=resolve);let sent;
 const client=createCommandClient({storage,key:'test',scope,api:{request:async(path,options)=>{sent=structuredClone(options.json);await wait;return {...config,operation_id:operation};}}});
 const desired={path:scope+'/config',method:'PATCH',payload:{revision:rev,operation_id:operation,settings:structuredClone(settings)}};
 const result=client.run(desired);desired.payload.settings.detector.instruction='Changed after send';release();await result;
 assert.equal(sent.settings.detector.instruction,'');assert.equal(client.pending(),null);
 const wrong=createCommandClient({storage,key:'test',scope,api:{request:async()=>({...config,project_id:'f'.repeat(32),operation_id:operation})}});
 await assert.rejects(wrong.run(desired),error=>error.uncertain===true);assert.ok(wrong.pending());
});
test('a missing or mismatched receipt operation cannot clear a pending paid command',async()=>{
 for(const receiptOperation of [undefined,'f'.repeat(32)]){const client=createCommandClient({storage:store(),key:'test',scope,api:{request:async()=>({success:true,operation_id:receiptOperation,run:{id:'e'.repeat(32),kind:'graphics'}})}});await assert.rejects(client.run(command()),error=>error.uncertain===true);assert.ok(client.pending());}
});
test('commands reject foreign project routes, unapproved costs, extra scope fields and duplicate identities before IO',async()=>{
 let requests=0;const client=createCommandClient({storage:store(),key:'test',scope,api:{request:async()=>requests++}});
 const variants=[value=>value.path=value.path.replace(project,'f'.repeat(32)),value=>value.payload.confirm_cost=false,value=>value.payload.scope.extra=true,value=>value.payload.scope.graphic_ids.push('d'.repeat(32))];
 for(const mutate of variants){const value=command();mutate(value);await assert.rejects(client.run(value),/Invalid/);}assert.equal(requests,0);
});
test('definitive rejection releases the journal while an unknown network outcome keeps it',async()=>{
 for(const uncertain of [false,true]){const client=createCommandClient({storage:store(),key:'test',scope,api:{request:async()=>{throw {uncertain};}}});await assert.rejects(client.run(command()));assert.equal(!!client.pending(),uncertain);}
});
test('storage failure makes no request and corrupt journals fail closed',async()=>{
 let requests=0;const api={request:async()=>requests++};const storage=store();storage.setItem=()=>{throw new Error('Quota');};const client=createCommandClient({storage,key:'test',scope,api});await assert.rejects(client.run(command()),/Quota/);assert.equal(requests,0);assert.equal(client.busy(),false);
 const corrupt=store();corrupt.setItem('test','{"path":"/wrong"}');const other=createCommandClient({storage:corrupt,key:'test',scope,api});assert.throws(()=>other.pending(),/Invalid/);await assert.rejects(other.run(command()));assert.equal(requests,0);
});
test('configuration uses dynamic registered profiles and the agreed backend bounds',()=>{
 assert.equal(configuration(config),true);assert.equal(configuration({...config,image_editors:[{id:'fixture_image',name:'Fixture image',model_default:'image-demo',capability:{}}]}),true);
 for(const invalid of [{token_budget:0},{min_confidence:.49},{tag_name:'x'.repeat(81)},{detector:{...role,instruction:'x'.repeat(8001)}},{source_locale:'en'},{target_locale:'pl'}])assert.equal(configuration({...config,settings:{...settings,...invalid}}),false);
 assert.equal(configuration({...config,settings:{...settings,token_budget:100000000}}),true);assert.equal(configuration({...config,providers:[],image_editors:[]}),true);
});
