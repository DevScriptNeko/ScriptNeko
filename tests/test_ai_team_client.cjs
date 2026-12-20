'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createCommandClient}=require('../static/ai-team-workspace.js');
const scope='/api/v1/projects/'+'1'.repeat(32)+'/ai-team';
const command=()=>({path:scope+'/runs',method:'POST',payload:{operation_id:'2'.repeat(32),kind:'dialogues',document_id:'3'.repeat(32),entry_ids:[1],config_revision:'a'.repeat(64),confirm_cost:true}});
function storage(){const values=new Map();return {getItem:key=>values.get(key)||null,setItem:(key,value)=>values.set(key,value),removeItem:key=>values.delete(key)};}
const client=(api,store=storage())=>createCommandClient({api,storage:store,key:'test-account-project',scope});
const failure=(uncertain=true)=>Object.assign(new Error('Synthetic response lost'),{uncertain});

test('a lost acknowledgement retains the exact command across clients without automatic paid retry',async()=>{
 const store=storage(),sent=[];let fail=true;
 const api={request:async(path,options)=>{sent.push({path,...options});if(fail)throw failure();return {success:true,run:{id:'4'.repeat(32)}};}};
 const first=client(api,store),original=command();await assert.rejects(first.run(original));
 assert.deepEqual(first.pending(),original);assert.equal(sent.length,1);
 const reloaded=client(api,store);assert.deepEqual(reloaded.pending(),original);assert.equal(sent.length,1);
 fail=false;await reloaded.run();assert.equal(sent.length,2);assert.deepEqual(sent[1],sent[0]);assert.equal(reloaded.pending(),null);
});
test('a pending operation blocks a new command instead of silently replacing its identity',async()=>{
 const owner=client({request:async()=>{throw failure();}});await assert.rejects(owner.run(command()));
 const second=command();second.payload.operation_id='5'.repeat(32);await assert.rejects(owner.run(second),/Resolve the pending/);
 assert.equal(owner.pending().payload.operation_id,'2'.repeat(32));
});
test('a confirmed rejection clears the operation so the user can change input',async()=>{
 const owner=client({request:async()=>{throw failure(false);}});await assert.rejects(owner.run(command()));assert.equal(owner.pending(),null);
});
test('invalid success envelopes keep the pending command and do not pretend a write succeeded',async()=>{
 const owner=client({request:async()=>({run:{id:'4'.repeat(32)}})});await assert.rejects(owner.run(command()),/Invalid AI team response/);assert.deepEqual(owner.pending(),command());
});
test('storage failure occurs before dispatch and never causes an untracked paid call',async()=>{
 let requests=0;const owner=client({request:async()=>{requests++;return {success:true};}},{getItem:()=>null,setItem:()=>{throw new Error('Full');},removeItem:()=>{}});
 await assert.rejects(owner.run(command()),/Full/);assert.equal(requests,0);
});
test('commands are confined to the selected project and supported AI-team mutation paths',async()=>{
 let requests=0;const owner=client({request:async()=>{requests++;return {success:true};}});
 for(const path of ['/api/v1/projects/'+'a'.repeat(32)+'/ai-team/runs',scope+'/runs/../../settings',scope+'/credentials','https://example.com'+scope+'/runs'])await assert.rejects(owner.run({...command(),path}),/Invalid AI team command/);
 assert.equal(requests,0);
});
test('duplicate clicks while a command is in flight never dispatch a second request',async()=>{
 let release,requests=0;const waiting=new Promise(resolve=>{release=resolve;});const owner=client({request:async()=>{requests++;await waiting;return {success:true};}});
 const first=owner.run(command());assert.equal(owner.busy(),true);await assert.rejects(owner.run(),/already in progress/);assert.equal(requests,1);release();await first;assert.equal(owner.busy(),false);
});
test('malformed durable state is rejected without a request',async()=>{
 let requests=0;const store=storage();store.setItem('test-account-project','{"path":"/evil"}');const owner=client({request:async()=>{requests++;return {success:true};}},store);
 assert.throws(()=>owner.pending(),/Invalid AI team pending/);await assert.rejects(owner.run());assert.equal(requests,0);
});
test('failed cleanup after a confirmed response retains the receipt for idempotent human retry',async()=>{
 const store=storage();let fail=true;const remove=store.removeItem;store.removeItem=key=>{if(fail)throw new Error('Storage unavailable');return remove(key);};
 const sent=[];const owner=client({request:async(path,options)=>{sent.push(options.json);return {success:true};}},store);
 await assert.rejects(owner.run(command()),/Storage unavailable/);assert.deepEqual(owner.pending(),command());fail=false;await owner.run();assert.deepEqual(sent[1],sent[0]);
});
