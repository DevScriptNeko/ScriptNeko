const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createClient}=require('../static/queue-controls.js');
const revision='a'.repeat(64),operation_id='queue-operation-fixture';
const scope=['installation-fixture','1'];
const empty=state=>assert.deepEqual(JSON.parse(state.stored).records,{});
function setup() {
    const state={stored:null,calls:[],response:null,failWrite:false};
    const storage={getItem:()=>state.stored,setItem:(_key,value)=>{if(state.failWrite)throw Error();state.stored=value;},removeItem:()=>{state.stored=null;}};
    const receipt={success:true,project_id:null,operation_id,revision,affected:2,paused:1,pause_requested:1,interrupted_starts:0,replayed:false};
    const api={operationId:()=>operation_id,request:async(path,options)=>{
        state.calls.push({path,options});
        if(!options)return {success:true,project_id:null,revision,count:2,pending_starts:0};
        assert.ok(state.stored);return state.response?state.response():receipt;
    }};
    return {client:createClient({api,storage,key:'test',scope}),api,storage,state,receipt};
}
test('scope read and persisted exact command precede pause; ACK clears storage',async()=>{
    const {client,state}=setup();await client.run();
    assert.equal(state.calls[0].path,'/api/v1/job-queue/pause-scope');
    assert.deepEqual(state.calls[1],{path:'/api/v1/job-queue/pause',options:{json:{operation_id,revision}}});
    empty(state);
});
test('lost ACK and reload reuse command without reading a newer scope',async()=>{
    const {client,state,api,storage}=setup();state.response=()=>{throw Object.assign(Error(),{uncertain:true});};
    await assert.rejects(client.run());assert.ok(state.stored);state.response=null;
    await createClient({api,storage,key:'test',scope}).run();
    assert.equal(state.calls.length,3);assert.deepEqual(state.calls[2],state.calls[1]);
});
test('malformed ACK retains scope, including contradictory counts or mismatched revision',async()=>{
    for(const changes of [{revision:'b'.repeat(64)},{operation_id:'other'},{affected:3},{paused:-1},{pause_requested:0},{replayed:null},{success:false}]) {
        const {client,state,receipt}=setup();state.response=()=>({...receipt,...changes});
        await assert.rejects(client.run(),{code:'invalid_response'});assert.ok(state.stored);
    }
});
test('every transport rejection retains the command until receipt or explicit discard',async()=>{
    for(const error of [{status:400},{status:401},{status:403},{status:404},{status:409},{status:413},{status:503,uncertain:true}]) {
        const {client,state}=setup();state.response=()=>{throw Object.assign(Error(),error);};
        await assert.rejects(client.run());assert.ok(JSON.parse(state.stored).records.pause);
        client.discard();empty(state);
    }
});
test('lost pause ACK then forbidden response survives restored access and exact receipt replay',async()=>{
    const {client,state,api,storage,receipt}=setup();state.response=()=>{throw Object.assign(Error(),{uncertain:true});};
    await assert.rejects(client.run());const original=state.stored;
    const reopened=createClient({api,storage,key:'test',scope});state.response=()=>{throw Object.assign(Error(),{status:403});};
    await assert.rejects(reopened.run());assert.equal(state.stored,original);
    state.response=()=>({...receipt,replayed:true});await reopened.run();empty(state);
    assert.equal(state.calls.length,4);assert.deepEqual(state.calls[1],state.calls[2]);assert.deepEqual(state.calls[1],state.calls[3]);
});
test('duplicate actions share the request and cannot discard an in-flight command',async()=>{
    const {client,state,receipt}=setup();let release;
    state.response=()=>new Promise(resolve=>release=resolve);
    const first=client.run(),second=client.run();assert.equal(first,second);
    await new Promise(resolve=>setImmediate(resolve));assert.equal(state.calls.length,2);
    assert.throws(()=>client.discard(),{code:'busy'});release(receipt);await first;
});
test('broken or unavailable storage fails closed before a write request',async()=>{
    for(const failure of ['corrupted','write','read']) {
        const {client,state,storage}=setup();
        if(failure==='corrupted')state.stored='{}';
        else if(failure==='write')state.failWrite=true;
        else storage.getItem=()=>{throw Error();};
        await assert.rejects(client.run(),{code:'storage'});
        assert.equal(state.calls.filter(call=>call.options).length,0);
    }
});

test('pause envelopes reject foreign owners, unknown versions and incomplete nested intents without overwriting evidence',async()=>{
    const attempt={kind:'queue_pause',command:{operation_id,revision},expected:{count:2,pending_starts:0}};
    for(const changes of [
        {version:2},{scope:['other-installation','1']},{scope:['installation-fixture','2']},
        {records:{pause:{...attempt,kind:'queue_start'}}},
        {records:{pause:{...attempt,command:{operation_id,revision,extra:true}}}},
        {records:{pause:{...attempt,expected:{count:2}}}},
        {records:{pause:{...attempt,command:{operation_id:'short',revision}}}},
        {records:{pause:{...attempt,command:{operation_id,revision:'bad'}}}},
        {records:{unexpected:attempt}}
    ]) {
        const {state,api,storage}=setup();state.stored=JSON.stringify({version:1,scope,records:{pause:attempt},...changes});
        const original=state.stored,client=createClient({api,storage,key:'test',scope});
        await assert.rejects(client.run(),{code:'storage'});assert.throws(()=>client.discard(),{code:'storage'});
        assert.equal(state.stored,original);assert.equal(state.calls.length,0);
    }
});
test('a failed first write retains the same unsent pause intent and retry never refreshes its scope',async()=>{
    const {client,state,api}=setup();state.failWrite=true;
    await assert.rejects(client.run(),{code:'storage'});
    const original=client.pending();api.operationId=()=> 'newer-operation-fixture';state.failWrite=false;
    await client.run();assert.deepEqual(state.calls[1].options.json,original.command);
    assert.equal(state.calls.length,2);empty(state);
});
test('competing writers and changed storage block pause transport and preserve the other record',async()=>{
    const {client,state,api,storage}=setup();const other=createClient({api,storage,key:'test',scope});
    state.response=()=>{throw Object.assign(Error(),{uncertain:true});};await assert.rejects(client.run());
    const original=state.stored;await assert.rejects(other.run(),{code:'storage'});
    assert.equal(state.calls.filter(call=>call.options).length,1);assert.equal(state.stored,original);
    state.stored='foreign evidence';await assert.rejects(client.run(),{code:'storage'});
    assert.equal(state.stored,'foreign evidence');assert.equal(state.calls.filter(call=>call.options).length,1);
});
test('failure to clear an acknowledged pause keeps its exact command for replay',async()=>{
    const {client,state,receipt}=setup();state.response=()=>{state.failWrite=true;return receipt;};
    await assert.rejects(client.run(),{code:'storage'});assert.ok(client.pending());
    state.failWrite=false;state.response=null;await client.run();
    assert.deepEqual(state.calls[1],state.calls[2]);empty(state);
});
test('account namespaces isolate installation and account and never import the historical pause key',async()=>{
    const BrowserScope=require('../static/browser-scope.js');
    const records=new Map([['scriptneko:queue-pause:v1:1',JSON.stringify({count:2,revision,operation_id})]]);
    const storage={getItem:key=>records.get(key)??null,setItem:(key,value)=>records.set(key,value)};
    const {api,state}=setup();api.request=async path=>{state.calls.push(path);if(path.endsWith('pause-scope'))return {success:true,project_id:null,count:2,pending_starts:0,revision};throw Object.assign(Error(),{uncertain:true});};
    const make=owner=>createClient({api,storage,scope:owner,key:BrowserScope.key(owner,'queue-pause',1)});
    await assert.rejects(make(scope).run());assert.ok(make(scope).pending());
    for(const owner of [['other-installation','1'],['installation-fixture','2']])assert.equal(make(owner).pending(),null);
    assert.equal(records.get('scriptneko:queue-pause:v1:1'),JSON.stringify({count:2,revision,operation_id}));
    assert.deepEqual(JSON.parse(records.get(BrowserScope.key(scope,'queue-pause',1))).scope,scope);
    assert.equal(state.calls.length,2);
});
test('missing or invalid account identity never falls back to a shared pause store',async()=>{
    for(const owner of [undefined,[],['installation-fixture',''],['installation-fixture',1],['installation-fixture','0']]){
        const {api,storage,state}=setup();await assert.rejects(createClient({api,storage,key:'test',scope:owner}).run(),{code:'storage'});
        assert.equal(state.calls.length,0);assert.equal(state.stored,null);
    }
});

test('project pause retains original scope after lost ACK and refuses a different project',async()=>{
    const project='a'.repeat(32),other='b'.repeat(32);
    const {client,state,api,storage,receipt}=setup();
    api.request=async(path,options)=>{
        state.calls.push({path,options});
        if(!options)return {success:true,project_id:project,revision,count:2,pending_starts:0};
        if(state.response)return state.response();
        return {...receipt,project_id:project};
    };
    state.response=()=>{throw Object.assign(Error(),{uncertain:true});};
    await assert.rejects(client.run(project));
    assert.equal(state.calls[0].path,'/api/v1/job-queue/pause-scope?project_id='+project);
    assert.equal(client.pending().command.project_id,project);
    await assert.rejects(client.run(other),{code:'scope_changed'});assert.equal(state.calls.length,2);
    state.response=null;await createClient({api,storage,key:'test',scope}).run();
    assert.deepEqual(state.calls[2],state.calls[1]);empty(state);
});
test('global pending pause cannot be repurposed and destination mismatch ACK does not clear it',async()=>{
    const {client,state,receipt}=setup();state.response=()=>({...receipt,project_id:'a'.repeat(32)});
    await assert.rejects(client.run(),{code:'invalid_response'});
    await assert.rejects(client.run('a'.repeat(32)),{code:'scope_changed'});
    assert.equal(state.calls.length,2);assert.equal(client.pending().command.project_id,undefined);
});
test('invalid project identities cannot read a scope or generate a pause command',async()=>{
    for(const identity of [null,'Fixture','A'.repeat(32),'a'.repeat(31),{}]) {
        const {client,state}=setup();await assert.rejects(client.run(identity),{code:'invalid_command'});
        assert.equal(state.calls.length,0);assert.equal(client.pending(),null);
    }
});
test('pause destination is already reserved while its read scope has not resolved',async()=>{
    const project='a'.repeat(32),other='b'.repeat(32);let release;
    const {client,state,api,receipt}=setup();
    api.request=async(path,options)=>{
        state.calls.push({path,options});
        if(!options)return new Promise(resolve=>release=resolve);
        return {...receipt,project_id:project};
    };
    const one=client.run(project);assert.equal(client.run(project),one);
    await assert.rejects(client.run(other),{code:'scope_changed'});
    assert.equal(state.calls.length,1);assert.equal(client.pending(),null);
    release({success:true,project_id:project,revision,count:2,pending_starts:0});
    await one;assert.equal(state.calls.length,2);assert.equal(state.calls[1].options.json.project_id,project);
});
