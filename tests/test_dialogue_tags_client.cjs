const test=require('node:test');
const assert=require('node:assert/strict');
const {createClient}=require('../static/dialogue-tags.js');
const project='a'.repeat(32),document='b'.repeat(32),operation='c'.repeat(32);
const scope='/api/v1/projects/'+project;
function fixture(send){let value=null;return{client:createClient({api:{request:send},scope,key:'fixture-account-project-tags',storage:{getItem:()=>value,setItem:(_,raw)=>{value=raw;},removeItem:()=>{value=null;}}}),stored:()=>value};}
function command(){return{path:scope+'/documents/'+document+'/entries/42/tags',method:'PUT',json:{tag_ids:[],expected_revision:2,operation_id:operation}};}

test('uncertain response retains exact operation and requires explicit retry',async()=>{
 const sent=[];let fail=true;const f=fixture(async(path,options)=>{sent.push([path,options]);if(fail)throw new Error('Synthetic network drop');return{success:true,revision:3,tags:[],can_edit:true};});
 await assert.rejects(f.client.run(command()));assert.deepEqual(f.client.pending(),command());
 await assert.rejects(f.client.run({...command(),json:{...command().json,operation_id:'d'.repeat(32)}}));
 fail=false;await f.client.run();assert.equal(f.stored(),null);assert.deepEqual(sent[0],sent[1]);
});
test('confirmed rejection clears receipt journal and allows corrected command',async()=>{
 const f=fixture(async()=>{throw Object.assign(new Error('Synthetic conflict'),{uncertain:false,code:'conflict'});});
 await assert.rejects(f.client.run(command()));assert.equal(f.client.pending(),null);
});
test('parallel commands cannot replace a running operation',async()=>{
 let done;const f=fixture(()=>new Promise(resolve=>{done=resolve;}));const pending=f.client.run(command());
 assert.equal(f.client.busy(),true);await assert.rejects(f.client.run(command()));done({success:true});await pending;assert.equal(f.client.busy(),false);
});
test('command journal accepts only canonical tag routes for its project',async()=>{
 const f=fixture(async()=>({success:true}));
 for(const wrong of [{...command(),path:scope.replace(project,'f'.repeat(32))+'/dialogue-tags'},
   {...command(),path:scope+'/documents/'+document+'/entries/0/tags'},
   {...command(),method:'DELETE'}, {...command(),path:scope+'/ai-team/runs'}])await assert.rejects(f.client.run(wrong));
 await f.client.run({path:scope+'/dialogue-tags',method:'POST',json:{name:'Item',color:'#a78bfa',operation_id:operation}});
});
