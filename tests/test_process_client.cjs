const {test}=require('node:test');
const assert=require('node:assert/strict');
const {create}=require('../static/process-client.js');
const Scope=require('../static/browser-scope.js');
const before='a'.repeat(32),after='b'.repeat(32),op='c'.repeat(32);
const owner=['fixture-installation','1'];
const saved=(command,scope=owner)=>JSON.stringify({version:1,scope,records:{restart:{kind:'process-restart',command}}});
function fixture(options={}) {
    const state={time:0,gets:0,posts:[],stored:options.stored??null,keys:[],quota:false};
    const storage={getItem:key=>{state.keys.push(key);return state.stored;},setItem:(_,value)=>{if(state.quota)throw Error('full');state.stored=value;}};
    const snapshot=(id=before,ready=true)=>({instance_id:id,ready,restart_available:true,restart:null});
    const api={operationId:()=>op,request:async(path,init)=>{
        if(path.endsWith('/process')) {state.gets++;return options.read?options.read(state,snapshot):snapshot(state.posts.length?after:before);}
        state.posts.push(init.json);
        if(options.write)return options.write(state,init.json);
        return {success:true,...init.json,state:'accepted',replayed:false};
    }};
    const make=scope=>create({api,storage,key:Scope.key(scope,'process-restart',1),scope,now:()=>state.time,sleep:async ms=>{state.time+=ms;},timeout:2000});
    const client=make(options.scope||owner);
    return {client,state,storage,snapshot,make};
}
test('only a ready different process completes; no old dashboard heuristic',async()=>{
    const {client,state}=fixture({read:(state,snapshot)=>snapshot(state.gets<3?before:after,state.gets!==3)});
    const result=await client.run();assert.equal(result.instance_id,after);assert.equal(state.gets,4);
    assert.equal(state.posts.length,1);assert.deepEqual(JSON.parse(state.stored).records,{});
});
test('healthy old process reaches the deadline and retains intent',async()=>{
    const {client,state}=fixture({read:(_,snapshot)=>snapshot()});
    await assert.rejects(client.run(),{code:'timeout'});assert.equal(state.time,2000);
    assert.equal(state.posts.length,1);assert.equal(JSON.parse(state.stored).records.restart.command.instance_id,before);
});
test('HTTP failures and invalid status responses also reach the deadline',async()=>{
    for(const bad of [{status:503},{status:404},{invalid:true}]) {
        const {client,state}=fixture({read:(s,snapshot)=>{
            if(s.gets===1)return snapshot();if(bad.invalid)return bad;throw bad;
        }});
        await assert.rejects(client.run(),{code:'timeout'});assert.equal(state.time,2000);
    }
});
test('lost or malformed ACK polls without issuing another command',async()=>{
    for(const write of [()=>{throw {status:0};},()=>({success:true})]) {
        const {client,state}=fixture({write});await client.run();assert.equal(state.posts.length,1);
    }
});
test('new client with stored intent confirms new process without POST',async()=>{
    const {client,state}=fixture({stored:saved({instance_id:before,operation_id:op}),read:(_,snapshot)=>snapshot(after)});
    await client.run();assert.equal(state.posts.length,0);assert.deepEqual(JSON.parse(state.stored).records,{});
});
test('explicit retry uses identical original instance and operation',async()=>{
    let completed=false;
    const {client,state}=fixture({read:(_,snapshot)=>snapshot(completed?after:before)});
    await assert.rejects(client.run(),{code:'timeout'});
    const first=state.posts[0];
    state.time=0;
    const running=client.run(()=>{completed=true;});await running;
    assert.deepEqual(state.posts,[first,first]);
});
test('duplicate invocation shares the in-flight operation',async()=>{
    const {client,state}=fixture();const first=client.run(),second=client.run();
    assert.equal(first,second);await first;assert.equal(state.posts.length,1);
});
test('external supervisor and failed replacement never become success',async()=>{
    const external=fixture({read:(_,snapshot)=>({...snapshot(),restart_available:false})});
    await assert.rejects(external.client.run(),{code:'unsupported'});assert.equal(external.state.posts.length,0);
    const failed=fixture({write:(_,command)=>({success:true,...command,replayed:false,state:'failed'})});
    await assert.rejects(failed.client.run(),{code:'failed'});assert.ok(failed.state.stored);
});
test('permission loss ends polling immediately',async()=>{
    const {client,state}=fixture({read:(s,snapshot)=>{if(s.gets===1)return snapshot();throw {status:401};}});
    await assert.rejects(client.run(),e=>e.status===401);assert.equal(state.gets,2);
});
test('unavailable storage or malformed pending intent cannot schedule',async()=>{
    const {client,state,storage}=fixture();storage.setItem=()=>{throw Error('full');};
    await assert.rejects(client.run(),{code:'storage'});assert.equal(state.posts.length,0);
    state.stored='{}';await assert.rejects(client.run(),{code:'storage'});assert.equal(state.posts.length,0);
});

test('foreign scope, wrong version and malformed nested command are preserved',async()=>{
    for(const stored of [saved({instance_id:before,operation_id:op},['another-installation','1']),
        saved({instance_id:before,operation_id:op},['fixture-installation','2']),
        saved({instance_id:before,operation_id:'invalid'}),saved({instance_id:before,operation_id:op,extra:true}),
        saved({instance_id:before,operation_id:op}).replace('"version":1','"version":2')]) {
        const {client,state}=fixture({stored});await assert.rejects(client.run(),{code:'storage'});
        assert.equal(state.stored,stored);assert.equal(state.posts.length,0);assert.equal(state.gets,0);
    }
});

test('quota before POST retains the same intent and retries after storage recovers',async()=>{
    const {client,state}=fixture();state.quota=true;
    await assert.rejects(client.run(),{code:'storage'});assert.equal(state.posts.length,0);
    const command=client.pending();assert.deepEqual(command,{instance_id:before,operation_id:op});
    state.quota=false;await client.run();assert.deepEqual(state.posts,[command]);
});

test('quota clearing ACK retains restart until ready replacement is confirmed again',async()=>{
    const {client,state}=fixture({write:(s,command)=>{s.quota=true;return {success:true,...command,state:'accepted',replayed:false};}});
    await assert.rejects(client.run(),{code:'storage'});assert.equal(state.posts.length,1);
    assert.deepEqual(client.pending(),{instance_id:before,operation_id:op});
    state.quota=false;await client.run();assert.equal(state.posts.length,1);
    assert.deepEqual(JSON.parse(state.stored).records,{});
});

test('changed authoritative storage blocks retry without replacing either intent',async()=>{
    const {client,state}=fixture({read:(_,snapshot)=>snapshot()});
    await assert.rejects(client.run(),{code:'timeout'});
    const foreign=saved({instance_id:before,operation_id:'d'.repeat(32)});state.stored=foreign;state.time=0;
    await assert.rejects(client.run(),{code:'storage'});assert.equal(state.posts.length,1);assert.equal(state.stored,foreign);
});

test('the original raw restart format is never adopted or sent',async()=>{
    const stored=JSON.stringify({instance_id:before,operation_id:op});
    const {client,state}=fixture({stored});await assert.rejects(client.run(),{code:'storage'});
    assert.equal(state.stored,stored);assert.equal(state.posts.length,0);
});

test('reload retry preserves exactly the original complete command',async()=>{
    let finished=false;
    const {client,state,make}=fixture({read:(_,snapshot)=>snapshot(finished?after:before)});
    await assert.rejects(client.run(),{code:'timeout'});const original=state.posts[0];state.time=0;
    const reloaded=make(owner);await reloaded.run(()=>{finished=true;});
    assert.deepEqual(state.posts,[original,original]);
});

test('a caller cannot mutate the retained intent returned by pending',async()=>{
    const {client,state}=fixture({read:(_,snapshot)=>snapshot()});
    await assert.rejects(client.run(),{code:'timeout'});const command=client.pending();command.instance_id=after;
    assert.equal(client.pending().instance_id,before);
    assert.deepEqual(JSON.parse(state.stored).records.restart.command,state.posts[0]);
});
