'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict');
const {createClient}=require('../static/member-ai-chat.js');
const path='/api/v1/projects/'+'1'.repeat(32)+'/members/2/ai-chat';
const limits={daily_tokens:25000,daily_calls:10,monthly_tokens:100000};
const command=()=>({operation_id:'2'.repeat(32),revision:0,allow_ai_chat:true,limits:{...limits}});
const result=()=>({success:true,project_id:'1'.repeat(32),user_id:2,allow_ai_chat:true,ai_chat_revision:1,ai_chat_limits:{...limits}});
function storage(){const values=new Map();return {getItem:key=>values.get(key)||null,setItem:(key,value)=>values.set(key,value),removeItem:key=>values.delete(key)};}
const client=(api,store=storage(),endpoint=path)=>createClient({api,path:endpoint,storage:store,key:'account-project-member'});
test('lost AI-member acknowledgement survives reload and replays only the same operation',async()=>{
 const store=storage(),sent=[];let lost=true;const api={request:async(endpoint,body)=>{sent.push({endpoint,...body});if(lost)throw Object.assign(new Error('Synthetic response loss'),{uncertain:true});return result();}};
 const first=client(api,store),body=command();await assert.rejects(first.run(body));assert.deepEqual(first.pending(),body);assert.equal(sent.length,1);
 const restored=client(api,store);assert.deepEqual(restored.pending(),body);assert.equal(sent.length,1);lost=false;await restored.run();assert.deepEqual(sent[1],sent[0]);assert.equal(restored.pending(),null);
});
test('the pending membership command cannot cross projects or be overwritten by a new grant',async()=>{
 const store=storage(),first=client({request:async()=>{throw Object.assign(new Error('Lost'),{uncertain:true});}},store);await assert.rejects(first.run(command()));
 await assert.rejects(first.run({...command(),operation_id:'3'.repeat(32)}),/Resolve the pending/);
 let sent=0;const other=client({request:async()=>{sent++;return result();}},store,path.replace('1'.repeat(32),'4'.repeat(32)));
 assert.throws(()=>other.pending(),/Invalid pending AI permission/);await assert.rejects(other.run());assert.equal(sent,0);
 for(const endpoint of ['/api/v1/projects/'+ '1'.repeat(32)+'/members/2/ai-chat/../../settings','https://example.com'+path,'/api/v1/projects/Folder/members/2/ai-chat'])assert.throws(()=>client({},store,endpoint),/Canonical membership/);
});
test('one in-flight member permission write blocks duplicate dispatch',async()=>{
 let release,calls=0;const waiting=new Promise(resolve=>{release=resolve;});const owner=client({request:async()=>{calls++;await waiting;return result();}});
 const first=owner.run(command());await assert.rejects(owner.run(),/write in progress/);assert.equal(calls,1);release();await first;assert.equal(owner.pending(),null);
});
test('confirmed permission rejection clears the pending command while an invalid acknowledgement retains it',async()=>{
 const rejected=client({request:async()=>{throw Object.assign(new Error('Forbidden'),{uncertain:false});}});await assert.rejects(rejected.run(command()));assert.equal(rejected.pending(),null);
 const invalid=client({request:async()=>({success:true,allow_ai_chat:true,ai_chat_revision:1,ai_chat_limits:{...limits,daily_tokens:0}})});await assert.rejects(invalid.run(command()),/acknowledgement/);assert.deepEqual(invalid.pending(),command());
});
test('invalid budget fields and failed journaling never dispatch a permission mutation',async()=>{
 let calls=0;const api={request:async()=>{calls++;return result();}},owner=client(api);
 for(const bad of [{...command(),revision:true},{...command(),limits:{...limits,daily_calls:0}},{...command(),limits:{...limits,daily_tokens:1000001}},{...command(),allow_ai_chat:'true'},{...command(),limits:{...limits,extra:1}}])await assert.rejects(owner.run(bad));
 const failed=client(api,{getItem:()=>null,setItem:()=>{throw new Error('Quota');},removeItem:()=>{}});await assert.rejects(failed.run(command()),/Quota/);assert.equal(calls,0);
});

test('a structurally valid acknowledgement must match the submitted membership, revision and permission',async()=>{
 for(const changed of [{project_id:'4'.repeat(32)},{user_id:3},{ai_chat_revision:9},{allow_ai_chat:false},{ai_chat_limits:{...limits,daily_calls:11}}]){
  const owner=client({request:async()=>({...result(),...changed})});await assert.rejects(owner.run(command()),/acknowledgement/);assert.deepEqual(owner.pending(),command());
 }
});
