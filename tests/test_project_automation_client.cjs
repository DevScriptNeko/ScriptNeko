'use strict';
const {test}=require('node:test');const assert=require('node:assert/strict');
const {createClient,defaults,fresh,patchDownload}=require('../static/project-automation.js');
const project='a'.repeat(32),op='b'.repeat(32),rid='c'.repeat(32);
test('Madman shows only a finished patch from the same project and operation',()=>{
 const path='/api/v1/projects/'+project+'/game-patches/'+op+'/download';
 const run={state:'completed',project_id:project,result:{patch:{download_url:path,operation_id:op}}};
 assert.equal(patchDownload(project,run),path);
 assert.equal(patchDownload(project,{...run,state:'completed_with_issues'}),path);
 for(const invalid of [{result:{}},{project_id:rid},{state:'running'},{state:'needs_input'},
   {result:{patch:{download_url:path,operation_id:rid}}},
   {result:{patch:{download_url:'https://example.invalid/'+path,operation_id:op}}}]){
  assert.equal(patchDownload(project,{...run,...invalid}),null);
 }
});
test('opening Madman or preparing defaults dispatches no request',()=>{const calls=[];createClient({request:(...args)=>calls.push(args)},project);assert.equal(calls.length,0);assert.equal(fresh().mode,'assisted');assert.equal(defaults.strict_cost,true);});
test('an explicit plan approval is required before the start HTTP mutation',()=>{let calls=0;const api=createClient({request:()=>calls++},project);for(const consent of [false,undefined,'true'])assert.throws(()=>api.start(defaults,op,consent),/approval/);assert.equal(calls,0);});
test('a lost start response can replay the same durable operation without a hidden new identity',async()=>{const calls=[];const api=createClient({request:async(path,body)=>{calls.push({path,body:structuredClone(body)});if(calls.length===1)throw Error('lost response');return {run:{id:rid}};}},project);await assert.rejects(api.start(defaults,op,true));await api.start(defaults,op,true);assert.deepEqual(calls[0],calls[1]);assert.equal(calls[1].body.json.operation_id,op);});
test('controls carry the accepted revision and callers cannot inject another action or path',async()=>{const calls=[];const api=createClient({request:async(...args)=>calls.push(args)},project);await api.control({id:rid,revision:7},'pause',op);assert.deepEqual(calls[0][1].json,{action:'pause',expected_revision:7,operation_id:op});assert.throws(()=>api.control({id:rid,revision:7},'publish',op));assert.throws(()=>api.read('../other-project'));assert.throws(()=>createClient({},'../project'));});
test('preflight remains a separate non-starting endpoint and request parameters stay structured',async()=>{const calls=[];const api=createClient({request:async(...args)=>calls.push(args)},project);await api.preflight({...defaults,model:'model/value'});assert.equal(calls.length,1);assert.equal(calls[0][0],'/api/v1/projects/'+project+'/automation/preflight');assert.equal(calls[0][1].json.plan.model,'model/value');});
test('pause refreshes a racing progress revision with a finite retry and a fresh control identity',async()=>{
 const calls=[];const api=createClient({operationId:()=> 'd'.repeat(32),request:async(path,options)=>{calls.push({path,options});if(calls.length===1)throw Object.assign(Error('progress advanced'),{status:409});if(!options)return {run:{id:rid,project_id:project,revision:8,state:'running'}};return {success:true};}},project);
 await api.control({id:rid,revision:7},'pause',op);assert.equal(calls.length,3);assert.equal(calls[2].options.json.expected_revision,8);assert.equal(calls[2].options.json.operation_id,'d'.repeat(32));
});
test('resume never rebases stale approval and uncertain controls never create hidden retries',async()=>{
 for(const [action,uncertain]of [['resume',false],['pause',true]]){let count=0;const api=createClient({request:async()=>{count++;throw Object.assign(Error('conflict'),{status:409,uncertain});}},project);await assert.rejects(api.control({id:rid,revision:7},action,op));assert.equal(count,1);}
});
