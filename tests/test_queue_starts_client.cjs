const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createClient}=require('../static/queue-starts.js');
const operation_id='start-operation-fixture';
const scope=['installation-fixture','1'];
const empty=state=>assert.deepEqual(JSON.parse(state.stored).records,{});
const result=(pending,started=0,project_id=null)=>({success:true,operation_id,project_id,state:pending?'pending':'completed',total:pending+started,pending,started,skipped:0,rejected:0,errors:[]});
function setup(results=[result(2),result(1,1),result(0,2)]) {
    const state={stored:null,calls:[],results,failWrite:false};
    const storage={getItem:()=>state.stored,setItem:(_key,value)=>{if(state.failWrite)throw Error();state.stored=value;},removeItem:()=>{state.stored=null;}};
    const api={operationId:()=>operation_id,request:async(path,options)=>{
        assert.ok(state.stored);state.calls.push({path,options});const next=state.results.shift();
        if(next instanceof Error)throw next;return typeof next==='function'?next():next;
    }};
    return {state,api,storage,client:createClient({api,storage,key:'test',scope})};
}
test('start persists identity once and advances its same manifest to completion',async()=>{
    const {client,state}=setup();const final=await client.run();assert.equal(final.started,2);empty(state);
    assert.equal(state.calls.length,3);assert.ok(state.calls.every(call=>call.path==='/api/v1/job-queue/start'&&call.options.json.operation_id===operation_id));
});
test('lost step acknowledgement survives reload and continues the same operation',async()=>{
    const {client,state,api,storage}=setup([result(2),Object.assign(Error(),{uncertain:true})]);
    await assert.rejects(client.run());assert.ok(state.stored);
    state.results=[result(1,1),result(0,2)];await createClient({api,storage,key:'test',scope}).run();
    assert.equal(state.calls.length,4);assert.ok(state.calls.every(call=>call.options.json.operation_id===operation_id));
});
test('stop suspends continuation and interrupted reply cannot restart remaining files',async()=>{
    let release;const {client,state}=setup([()=>new Promise(resolve=>release=resolve)]);
    const task=client.run();client.suspend();release(result(1,1));await task;
    assert.equal(state.calls.length,1);assert.ok(state.stored);
    state.results=[{...result(1,1),state:'interrupted'}];await client.run();
    assert.equal(state.calls.length,2);empty(state);
});
test('malformed ACK or authorization failure never silently creates a new operation',async()=>{
    for(const response of [{...result(1),operation_id:'other'},{...result(1),total:3},Object.assign(Error(),{status:401})]) {
        const {client,state}=setup([response]);await assert.rejects(client.run());assert.ok(state.stored);assert.equal(state.calls.length,1);
    }
});
test('duplicate clicks share execution; discard while running is rejected',async()=>{
    let release;const {client,state}=setup([()=>new Promise(resolve=>release=resolve)]);
    const one=client.run(),two=client.run();assert.equal(one,two);assert.throws(()=>client.discard(),{code:'busy'});
    release(result(0,1));await one;assert.equal(state.calls.length,1);
});
test('unavailable or corrupted storage prevents any start request',async()=>{
    for(const failure of ['read','write','corrupt']) {
        const {client,state,storage}=setup();
        if(failure==='read')storage.getItem=()=>{throw Error();};
        if(failure==='write')state.failWrite=true;
        if(failure==='corrupt')state.stored='{}';
        await assert.rejects(client.run(),{code:'storage'});assert.equal(state.calls.length,0);
    }
});

test('start envelopes reject foreign owners, unknown versions and extra nested fields preserving evidence',async()=>{
    const attempt={kind:'queue_start',command:{operation_id}};
    for(const changes of [
        {version:2},{scope:['other-installation','1']},{scope:['installation-fixture','2']},
        {records:{start:{...attempt,kind:'queue_pause'}}},
        {records:{start:{...attempt,command:{operation_id,extra:true}}}},
        {records:{start:{...attempt,command:{operation_id:'short'}}}},
        {records:{unexpected:attempt}}
    ]) {
        const {state,api,storage}=setup();state.stored=JSON.stringify({version:1,scope,records:{start:attempt},...changes});
        const original=state.stored,client=createClient({api,storage,key:'test',scope});
        await assert.rejects(client.run(),{code:'storage'});assert.throws(()=>client.discard(),{code:'storage'});
        assert.equal(state.stored,original);assert.equal(state.calls.length,0);
    }
});
test('a failed write retains the same unsent start operation and storage change stops continuation',async()=>{
    const {client,state,api}=setup([result(1),result(0,1)]);state.failWrite=true;
    await assert.rejects(client.run(),{code:'storage'});assert.equal(client.pending().command.operation_id,operation_id);
    api.operationId=()=> 'newer-operation-fixture';state.failWrite=false;
    state.results=[()=>{state.stored='foreign evidence';return result(1);}];
    await assert.rejects(client.run(),{code:'storage'});
    assert.equal(state.calls.length,1);assert.deepEqual(state.calls[0].options.json,{operation_id});
    assert.equal(state.stored,'foreign evidence');
});
test('failure to clear a completed manifest keeps the original operation for terminal replay',async()=>{
    const {client,state}=setup([()=>{state.failWrite=true;return result(0,1);}]);
    await assert.rejects(client.run(),{code:'storage'});assert.ok(client.pending());
    state.failWrite=false;state.results=[result(0,1)];await client.run();
    assert.deepEqual(state.calls[0],state.calls[1]);empty(state);
});
test('installation and account namespaces never adopt a historical manifest operation',async()=>{
    const BrowserScope=require('../static/browser-scope.js'),historical='scriptneko:queue-start:v1:1';
    const records=new Map([[historical,JSON.stringify({operation_id:'historical-start-fixture'})]]);
    const storage={getItem:key=>records.get(key)??null,setItem:(key,value)=>records.set(key,value)};
    const {api,state}=setup();api.request=async(path,options)=>{state.calls.push({path,options});throw Object.assign(Error(),{uncertain:true});};
    const make=owner=>createClient({api,storage,scope:owner,key:BrowserScope.key(owner,'queue-start',1)});
    await assert.rejects(make(scope).run());assert.equal(make(scope).pending().command.operation_id,operation_id);
    for(const owner of [['other-installation','1'],['installation-fixture','2']])assert.equal(make(owner).pending(),null);
    assert.equal(records.get(historical),JSON.stringify({operation_id:'historical-start-fixture'}));
    assert.equal(state.calls.length,1);assert.deepEqual(state.calls[0].options.json,{operation_id});
});
test('lost start ACK then forbidden response retries the same manifest after access returns',async()=>{
    const {client,state,api,storage}=setup([Object.assign(Error(),{uncertain:true})]);
    await assert.rejects(client.run());const original=state.stored;
    const reopened=createClient({api,storage,key:'test',scope});state.results=[Object.assign(Error(),{status:403})];
    await assert.rejects(reopened.run());assert.equal(state.stored,original);
    state.results=[result(0,1)];await reopened.run();empty(state);
    assert.deepEqual(state.calls[0],state.calls[1]);assert.deepEqual(state.calls[0],state.calls[2]);
});
test('missing or invalid account identity never falls back to a shared start store',async()=>{
    for(const owner of [undefined,[],['installation-fixture',''],['installation-fixture',1],['installation-fixture','0']]){
        const {api,storage,state}=setup();await assert.rejects(createClient({api,storage,key:'test',scope:owner}).run(),{code:'storage'});
        assert.equal(state.calls.length,0);assert.equal(state.stored,null);
    }
});

test('project start retains destination through lost ACK, reload and explicit global retry',async()=>{
    const project='a'.repeat(32),other='b'.repeat(32);
    const {client,state,api,storage}=setup([Object.assign(Error(),{uncertain:true})]);
    await assert.rejects(client.run(project));
    assert.equal(client.pending().command.project_id,project);
    await assert.rejects(client.run(other),{code:'scope_changed'});
    assert.equal(state.calls.length,1);
    const reloaded=createClient({api,storage,key:'test',scope});
    state.results=[result(1,0,project),result(0,1,project)];
    await reloaded.run();
    assert.ok(state.calls.every(call=>call.options.json.project_id===project&&call.options.json.operation_id===operation_id));
    empty(state);
});
test('global retained start cannot become project-local and wrong destination ACK is retained',async()=>{
    const project='a'.repeat(32);
    const {client,state}=setup([result(0,1,project)]);
    await assert.rejects(client.run(),{code:'invalid_response'});
    assert.equal(client.pending().command.project_id,undefined);
    await assert.rejects(client.run(project),{code:'scope_changed'});
    assert.equal(state.calls.length,1);
});
test('concurrent project start shares same target and refuses a different project',async()=>{
    const project='a'.repeat(32),other='b'.repeat(32);let release;
    const {client,state}=setup([()=>new Promise(resolve=>release=resolve)]);
    const one=client.run(project);assert.equal(client.run(project),one);
    await assert.rejects(client.run(other),{code:'scope_changed'});
    release(result(0,1,project));await one;assert.equal(state.calls.length,1);
});
test('invalid project identities never create an operation or perform transport',async()=>{
    for(const identity of [null,'Fixture','A'.repeat(32),'a'.repeat(31),{}]) {
        const {client,state}=setup();await assert.rejects(client.run(identity),{code:'invalid_command'});
        assert.equal(state.calls.length,0);assert.equal(client.pending(),null);
    }
});
