'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict');
const {createAccessClient}=require('../static/project-share.js');
const project='a'.repeat(32),revision='b'.repeat(64);
const policy={success:true,project_id:project,allow_guest_edit:false,download_allow_user:true,download_allow_guest:false,has_password:false,revision};
test('share policy reads are bounded to one project and reject leaked secrets or invalid flags',async()=>{
 for(const response of [{...policy,project_id:'c'.repeat(32)},{...policy,revision:'bad'},{...policy,allow_guest_edit:1},{...policy,password:'leaked'}]){
  await assert.rejects(createAccessClient({projectId:project,request:async()=>response}).read(),{code:'invalid_acknowledgement'});
 }
 assert.throws(()=>createAccessClient({projectId:'bad',request:async()=>policy}));
});
test('explicit access command preserves download permissions and sends the current CAS revision',async()=>{
 const calls=[];const client=createAccessClient({projectId:project,request:async(path,options)=>{calls.push({path,options});return policy;}});
 await client.save(policy,true,'a long project password');
 assert.deepEqual(calls,[{path:'/api/v1/projects/'+project+'/guest-access',options:{method:'PATCH',json:{revision,allow_guest_edit:true,download_allow_user:true,download_allow_guest:false,password:'a long project password'}}}]);
 await client.save(policy,false);assert.equal(Object.hasOwn(calls[1].options.json,'password'),false);
});
test('short password and invalid prior snapshot cannot start a command',async()=>{
 let calls=0;const client=createAccessClient({projectId:project,request:async()=>{calls++;return policy;}});
 await assert.rejects(client.save(policy,true,'short'),{code:'invalid_password'});
 await assert.rejects(client.save({...policy,revision:'bad'},false),{code:'invalid_acknowledgement'});assert.equal(calls,0);
});
test('lost acknowledgement is propagated once without replaying the write',async()=>{
 let calls=0;const client=createAccessClient({projectId:project,request:async()=>{calls++;throw new Error('lost');}});
 await assert.rejects(client.save(policy,false));assert.equal(calls,1);
});
