'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict');
const {navigation,navigationGate}=require('../static/ai-assistant.js');
const pid='a'.repeat(32),tid='b'.repeat(32),doc='c'.repeat(32);
const target={project_id:pid,kind:'dialogue',document_id:doc,file_key:'dir/scene.json',entry_id:7};
const turn=(changes={})=>({id:tid,state:'completed',navigation:target,...changes});
function fixture({read,navigate}={}){const calls=[],failures=[];return {calls,failures,gate:navigationGate({projectId:pid,read:read|| (async id=>{calls.push(['read',id]);return{success:true,navigation:target};}),navigate:navigate|| (async value=>{calls.push(['navigate',value]);return{success:true};}),failed:code=>failures.push(code)})};}

test('navigation admits only exact canonical typed destinations and never URLs',()=>{
 for(const value of [target,{project_id:pid,kind:'document',document_id:doc,file_key:'scene.json'},{project_id:pid,kind:'graphic',graphic_id:doc},{project_id:pid,kind:'task',task_id:12},...['dialogues','tasks','translation','characters','glossary','statistics','graphics'].map(module=>({project_id:pid,kind:'module',module}))])assert.equal(navigation(value),true);
 for(const value of [{...target,url:'https://outside.invalid'},{...target,file_key:'../escape'}, {...target,file_key:'/absolute'},{...target,file_key:'https://outside.invalid'},{...target,file_key:'dir\\file'}, {...target,entry_id:0},{...target,entry_id:2**53},{...target,document_id:'bad'},{project_id:pid,kind:'module',module:'settings'},{project_id:pid,kind:'module',module:['statistics']},{project_id:pid,kind:'__proto__'},{project_id:pid,kind:'constructor'}, {project_id:pid,kind:'task',task_id:'12'}])assert.equal(navigation(value),false);
});
test('historical completed and pending turns never trigger validation or navigation',async()=>{
 const f=fixture();for(const item of [turn(),turn({state:'running'}),turn()])assert.equal(await f.gate.observe(item,()=>true),false);assert.deepEqual(f.calls,[]);
});
test('new completion consumes before async validation and repeated polls or admissions cannot replay',async()=>{
 let release;const pending=new Promise(resolve=>{release=resolve;});const f=fixture({read:async()=>{f.calls.push(['read']);await pending;return{success:true,navigation:target};}});
 f.gate.admit(tid);assert.equal(await f.gate.observe(turn({state:'running'}),()=>true),false);
 const first=f.gate.observe(turn(),()=>true);assert.equal(await f.gate.observe(turn(),()=>true),false);release();assert.equal(await first,true);
 f.gate.admit(tid);assert.equal(await f.gate.observe(turn(),()=>true),false);assert.equal(f.calls.filter(row=>row[0]==='read').length,1);assert.equal(f.calls.filter(row=>row[0]==='navigate').length,1);
});
test('close or disposal during revalidation prevents stale navigation',async()=>{
 let release;const pending=new Promise(resolve=>{release=resolve;});const f=fixture({read:async()=>{await pending;return{success:true,navigation:target};}});
 f.gate.admit(tid);const first=f.gate.observe(turn(),()=>true);f.gate.clear();release();assert.equal(await first,false);assert.deepEqual(f.calls,[]);assert.deepEqual(f.failures,[]);
});
test('dirty-state denial is explained once and never retried by later polls',async()=>{
 const f=fixture({navigate:async()=>({success:false,code:'unsaved'})});f.gate.admit(tid);assert.equal(await f.gate.observe(turn(),()=>true),false);assert.deepEqual(f.failures,['unsaved']);assert.equal(await f.gate.observe(turn(),()=>true),false);assert.equal(f.calls.length,1);
});
test('cross-project and changed identities cannot navigate, even in a successful revalidation response',async()=>{
 for(const fresh of [{...target,project_id:'d'.repeat(32)},{...target,entry_id:8},null,{...target,url:'/editor/other'}]){
  const f=fixture({read:async()=>({success:true,navigation:fresh})});f.gate.admit(tid);assert.equal(await f.gate.observe(turn(),()=>true),false);assert.deepEqual(f.calls,[]);assert.deepEqual(f.failures,['unavailable']);
 }
 const f=fixture();f.gate.admit(tid);assert.equal(await f.gate.observe(turn({navigation:{...target,project_id:'d'.repeat(32)}}),()=>true),false);assert.deepEqual(f.calls,[]);
});
test('fresh canonical file mapping may change while entity identity stays fixed',async()=>{
 const fresh={...target,file_key:'renamed/scene.json'},f=fixture({read:async()=>({success:true,navigation:fresh})});f.gate.admit(tid);assert.equal(await f.gate.observe(turn(),()=>true),true);assert.deepEqual(f.calls,[['navigate',fresh]]);
});
test('old replies without navigation and failed/cancelled turns never execute',async()=>{
 for(const item of [turn({navigation:null}),turn({navigation:undefined}),turn({state:'failed'}),turn({state:'cancelled'})]){const f=fixture();f.gate.admit(tid);assert.equal(await f.gate.observe(item,()=>true),false);assert.deepEqual(f.calls,[]);}
});
test('access/read errors and missing handlers fail safely without retries or arbitrary actions',async()=>{
 const f=fixture({read:async()=>{throw new Error('forbidden');}});f.gate.admit(tid);assert.equal(await f.gate.observe(turn(),()=>true),false);assert.deepEqual(f.failures,['unavailable']);assert.deepEqual(f.calls,[]);assert.equal(await f.gate.observe(turn(),()=>true),false);
});
