const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createClearClient}=require('../static/translation-diagnostics.js');
const Scope=require('../static/browser-scope.js');
const scope=['installation-A','1'],key=Scope.key(scope,'diagnostic-clear',1);
const before='a'.repeat(32),after='b'.repeat(32);
function setup() {
    const state={stored:null,posts:[],revision:before,write:null,read:null};
    const storage={getItem:()=>state.stored,setItem:(_,value)=>{state.stored=value;},removeItem:()=>{state.stored=null;}};
    const api={operationId:()=> 'x'.repeat(32),request:async(path,options)=>{
        if(!options)return state.read?state.read():{revision:state.revision,available:true,scope:'active_files',history_preserved:true,rotations_preserved:true};
        state.posts.push(options.json);
        if(state.write)return state.write(options.json);
        return {success:true,previous_revision:options.json.revision,revision:after,operation_id:options.json.operation_id,replayed:false,outcome:'cleared',files:[{name:'api',state:'cleared'},{name:'errors',state:'cleared'}]};
    }};
    return {state,storage,api,client:createClearClient({api,storage,scope})};
}
const finalized=state=>assert.equal(JSON.parse(state.stored).records.pending,null);
test('clear persists before POST, validates receipt and requires a new read',async()=>{
    const {client,state}=setup();await client.read();const result=await client.run();
    assert.equal(result.outcome,'cleared');assert.equal(state.posts.length,1);finalized(state);
    await assert.rejects(client.run(),{code:'unavailable'});
});
test('lost ACK survives a new client and retries identical original command',async()=>{
    const {client,state,api,storage}=setup();await client.read();
    state.write=()=>{assert.ok(state.stored);throw Error('lost');};
    await assert.rejects(client.run());const first=state.posts[0];state.write=null;
    const next=createClearClient({api,storage,scope});await next.run();
    assert.deepEqual(state.posts,[first,first]);finalized(state);
});
test('malformed receipt and conflict preserve intent without automatic retry',async()=>{
    const {client,state}=setup();await client.read();state.write=()=>({success:true});
    await assert.rejects(client.run(),{code:'invalid_response'});assert.ok(state.stored);assert.equal(state.posts.length,1);
    state.write=()=>{throw {status:409};};await assert.rejects(client.run(),e=>e.status===409);assert.ok(state.stored);
    client.discard();finalized(state);await assert.rejects(client.run(),{code:'unavailable'});
});
test('double invocation shares the promise and one POST',async()=>{
    const {client,state}=setup();await client.read();const first=client.run(),second=client.run();
    assert.equal(first,second);await first;assert.equal(state.posts.length,1);
});
test('partial outcome is verified and finalized without silently re-clearing',async()=>{
    const {client,state}=setup();await client.read();
    state.write=command=>({success:true,previous_revision:command.revision,revision:after,operation_id:command.operation_id,replayed:false,outcome:'partial',files:[{name:'api',state:'cleared'},{name:'errors',state:'failed'}]});
    assert.equal((await client.run()).outcome,'partial');finalized(state);
});
test('storage failure or malformed saved command prevents mutation',async()=>{
    const {client,state,storage}=setup();await client.read();storage.setItem=()=>{throw Error('full');};
    await assert.rejects(client.run(),{code:'storage'});assert.equal(state.posts.length,0);
    state.stored='false';await assert.rejects(client.run(),{code:'storage'});
});
test('late read cannot restore a stale revision after clear',async()=>{
    const {client,state}=setup();await client.read();let release;
    state.read=()=>new Promise(resolve=>{release=resolve;});const read=client.read();await client.run();
    release({revision:before,available:true,scope:'active_files',history_preserved:true,rotations_preserved:true});await read;
    await assert.rejects(client.run(),{code:'unavailable'});assert.equal(state.posts.length,1);
});
test('versioned clear intent is immutable, owned, typed and durable before transport',async()=>{
    const {client,state}=setup();await client.read();
    state.write=command=>{
        assert.ok(Object.isFrozen(command));
        assert.deepEqual(JSON.parse(state.stored),{version:1,scope,records:{pending:{kind:'diagnostic-clear',command}}});
        throw Error('lost');
    };
    await assert.rejects(client.run());assert.deepEqual(client.pending(),state.posts[0]);
});
test('corrupt foreign incomplete and unknown version records remain blocked and unchanged',async()=>{
    const {state,storage,api}=setup();
    const envelope={version:1,scope,records:{pending:{kind:'diagnostic-clear',command:{revision:before,operation_id:'x'.repeat(32)}}}};
    const variants=['{','false',{...envelope,version:2},{...envelope,scope:['installation-B','1']},
        {...envelope,scope:['installation-A','2']},{...envelope,records:{pending:{kind:'other',command:envelope.records.pending.command}}},
        {...envelope,records:{pending:{kind:'diagnostic-clear',command:{revision:before}}}},
        {...envelope,records:{pending:{kind:'diagnostic-clear',command:{...envelope.records.pending.command,extra:true}}}}];
    for(const invalid of variants){
        state.stored=typeof invalid==='string'?invalid:JSON.stringify(invalid);const original=state.stored;
        const client=createClearClient({api,storage,scope});await client.read();
        assert.throws(()=>client.pending(),{code:'storage'});await assert.rejects(client.run(),{code:'storage'});
        assert.throws(()=>client.discard(),{code:'storage'});assert.equal(state.stored,original);
    }
    assert.equal(state.posts.length,0);
});
test('lost ACK isolation does not adopt another installation or account or legacy raw key',async()=>{
    const saved=new Map([['scriptneko-diagnostic-clear:1',JSON.stringify({revision:before,operation_id:'legacy-operation'})]]);
    const storage={getItem:key=>saved.get(key)||null,setItem:(key,value)=>saved.set(key,value)};
    const api={operationId:()=> 'z'.repeat(32),request:async()=>{throw Error('lost');}};
    saved.set(key,JSON.stringify({version:1,scope,records:{pending:{kind:'diagnostic-clear',command:{revision:before,operation_id:'x'.repeat(32)}}}}));
    for(const owner of [['installation-B','1'],['installation-A','2']])assert.equal(createClearClient({api,storage,scope:owner}).pending(),null);
    assert.deepEqual(createClearClient({api,storage,scope}).pending(),{revision:before,operation_id:'x'.repeat(32)});
    assert.ok(saved.has('scriptneko-diagnostic-clear:1'));
});
test('changed store and failed receipt finalization never lose or replace the original operation',async()=>{
    const {client,state,storage}=setup();await client.read();state.write=()=>{throw Error('lost');};
    await assert.rejects(client.run());const original=state.stored,command=client.pending();
    state.write=null;const set=storage.setItem;storage.setItem=()=>{throw Error('quota');};
    await assert.rejects(client.run(),{code:'storage'});assert.equal(state.posts.length,1);
    storage.setItem=set;
    state.write=()=>{storage.setItem=()=>{throw Error('quota');};return {success:true,previous_revision:before,revision:after,operation_id:command.operation_id,replayed:true,outcome:'cleared',files:[{name:'api',state:'cleared'},{name:'errors',state:'cleared'}]};};
    await assert.rejects(client.run(),{code:'storage'});assert.deepEqual(client.pending(),command);assert.equal(state.stored,original);
    storage.setItem=set;state.stored='external';
    await assert.rejects(client.run(),{code:'storage'});assert.equal(state.posts.length,2);assert.equal(state.stored,'external');
});
