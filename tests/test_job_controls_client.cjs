const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createClient}=require('../static/job-controls.js');
const command={job_id:'old-job',action:'pause',revision:4,operation_id:'operation-fixture-123',confirm_retry:false};
const scope=['installation-fixture','1'];
const target={project_id:'a'.repeat(32),file_key:'a.json'};
const empty=state=>assert.deepEqual(JSON.parse(state.stored).records,{});
function setup() {
    const state={stored:null,calls:[],response:null,failWrite:false};
    const storage={getItem:()=>state.stored,setItem:(_,value)=>{if(state.failWrite)throw Error();state.stored=value;},removeItem:()=>{state.stored=null;}};
    const api={request:async(path,options)=>{state.calls.push({path,...options});assert.ok(state.stored);return state.response?state.response():{success:true,job_id:'old-job',operation_id:command.operation_id,previous_revision:4,action:'pause',job:{project_id:target.project_id,document_id:"fixture-document",id:'old-job',revision:5,state:'paused'},replayed:false};}};
    return {state,storage,api,client:createClient({api,storage,key:'test',scope})};
}
test('persists command before POST, validates receipt and clears only on confirmation',async()=>{
    const {client,state}=setup();await client.run(target,command);
    assert.equal(state.calls.length,1);assert.equal(state.calls[0].path,'/api/v1/jobs/old-job/pause');empty(state);
});
test('foreign project or missing document identity cannot acknowledge a job command',async()=>{
    for(const job of [{id:'old-job',revision:5,state:'paused',project_id:'b'.repeat(32),document_id:'doc'},
                      {id:'old-job',revision:5,state:'paused',project_id:target.project_id}]) {
        const {client,state}=setup();state.response=()=>({success:true,job_id:command.job_id,operation_id:command.operation_id,
            previous_revision:4,action:'pause',job,replayed:false});
        await assert.rejects(client.run(target,command),{code:'invalid_response'});
        assert.equal(Object.keys(client.pending()).length,1);
    }
});
test('lost acknowledgement survives reload and never targets a newer supplied job',async()=>{
    const {client,state,api,storage}=setup();state.response=()=>{throw Object.assign(Error(),{status:0,uncertain:true});};
    await assert.rejects(client.run(target,command));assert.ok(state.stored);
    state.response=null;const reopened=createClient({api,storage,key:'test',scope});
    await reopened.run(target,{...command,job_id:'new-job',revision:99});
    assert.equal(state.calls[1].path,'/api/v1/jobs/old-job/pause');assert.equal(state.calls[1].json.revision,4);
});
test('malformed or mismatched ACK keeps the pending command',async()=>{
    for(const changes of [{operation_id:'other'},{job_id:'new-job'},{previous_revision:5},{action:'resume'},{job:{project_id:target.project_id,document_id:"fixture-document",id:'old-job',revision:5,state:'queued'}}]) {
        const {client,state}=setup();state.response=()=>({success:true,job_id:'old-job',operation_id:command.operation_id,previous_revision:4,action:'pause',job:{project_id:target.project_id,document_id:"fixture-document",id:'old-job',revision:5,state:'paused'},replayed:false,...changes});
        await assert.rejects(client.run(target,command),{code:'invalid_response'});assert.ok(state.stored);
    }
});
test('conflict preserves the command until explicit discard and storage failure sends nothing',async()=>{
    const {client,state}=setup();state.response=()=>{throw Object.assign(Error(),{code:'conflict',status:409,uncertain:false});};
    await assert.rejects(client.run(target,command));assert.ok(client.pending()[client.slot(target)]);
    client.discard(client.slot(target));empty(state);
    state.failWrite=true;await assert.rejects(client.run(target,command),{code:'storage'});assert.equal(state.calls.length,1);
});
test('duplicate clicks share one request and pending cannot be discarded during dispatch',async()=>{
    const {client,state}=setup();let release;state.response=()=>new Promise(resolve=>release=resolve);
    const one=client.run(target,command),two=client.run(target,command);assert.equal(one,two);assert.equal(state.calls.length,1);
    assert.throws(()=>client.discard(client.slot(target)),{code:'busy'});
    release({success:true,job_id:'old-job',operation_id:command.operation_id,previous_revision:4,action:'pause',job:{project_id:target.project_id,document_id:"fixture-document",id:'old-job',revision:5,state:'paused'},replayed:false});await one;
});
test('malformed stored command fails closed without any network call',async()=>{
    const {client,state}=setup();state.stored=JSON.stringify({'Folder/a.json':{...command,action:'reset'}});
    await assert.rejects(client.run(target,command),{code:'storage'});assert.equal(state.calls.length,0);
});

const creation={...target,action:'create',previous_job_id:null,revision:null,operation_id:'submission-fixture-123',confirm_retry:false};
const created={success:true,...target,action:'create',previous_job_id:null,previous_revision:null,operation_id:creation.operation_id,job:{project_id:target.project_id,document_id:"fixture-document",id:'created-job',file_key:'a.json',revision:0,state:'queued'},replayed:false};
test('creation persists before submission and accepts only the matching project receipt',async()=>{
    const {client,state}=setup();state.response=()=>created;await client.run(target,creation);
    assert.equal(state.calls[0].path,'/api/v1/projects/'+target.project_id+'/translation-jobs');empty(state);
    assert.equal(state.calls[0].json.previous_job_id,null);assert.equal(state.calls[0].json.action,'create');
});
test('lost reset ACK retries its original predecessor after reload',async()=>{
    const {client,state,api,storage}=setup();const reset={...creation,action:'reset',previous_job_id:'old-job',revision:9,confirm_retry:true};
    state.response=()=>{throw Object.assign(Error(),{uncertain:true});};await assert.rejects(client.run(target,reset));
    state.response=()=>({...created,action:'reset',previous_job_id:'old-job',previous_revision:9,replayed:true});
    await createClient({api,storage,key:'test',scope}).run(target,{...reset,previous_job_id:'newer',revision:11});
    assert.equal(state.calls[1].json.previous_job_id,'old-job');assert.equal(state.calls[1].json.revision,9);empty(state);
});
test('malformed submission ACK and conflict retain their command until explicit discard',async()=>{
    for(const changes of [{project_id:'other'},{previous_job_id:'other'},{previous_revision:2},{job:{project_id:target.project_id,document_id:"fixture-document",...created.job,state:'running'}}]){
        const {client,state}=setup();state.response=()=>({...created,...changes});await assert.rejects(client.run(target,creation),{code:'invalid_response'});assert.ok(state.stored);
    }
    const {client,state}=setup();state.response=()=>{throw Object.assign(Error(),{status:409});};await assert.rejects(client.run(target,creation));assert.ok(client.pending()[client.slot(target)]);
    client.discard(client.slot(target));empty(state);
});
test('lost control or submission ACK then forbidden response retains exact intent through restored access',async()=>{
    for(const intent of [command,creation]){
        const {client,state,api,storage}=setup();state.response=()=>{throw Object.assign(Error(),{uncertain:true});};
        await assert.rejects(client.run(target,intent));const original=state.stored;
        const reopened=createClient({api,storage,key:'test',scope});state.response=()=>{throw Object.assign(Error(),{status:403});};
        await assert.rejects(reopened.run(target,{...intent,operation_id:'newer-operation-fixture'}));assert.equal(state.stored,original);
        state.response=()=>intent===creation?{...created,replayed:true}:{success:true,job_id:'old-job',operation_id:command.operation_id,previous_revision:4,action:'pause',job:{project_id:target.project_id,document_id:"fixture-document",id:'old-job',revision:5,state:'paused'},replayed:true};
        await reopened.run(target);empty(state);assert.deepEqual(state.calls[0],state.calls[1]);assert.deepEqual(state.calls[0],state.calls[2]);
    }
});

test('job envelopes reject ownership, type, slot and nested destination corruption and preserve the original',async()=>{
    const attempt={kind:'job_submission',destination:target,command:creation,label:'Folder/a.json'},key=JSON.stringify([target.project_id,target.file_key]);
    for(const changes of [
        {version:2},{scope:['other-installation','1']},{scope:['installation-fixture','2']},
        {records:{[key]:{...attempt,kind:'job_control'}}},
        {records:{[key]:{...attempt,destination:{...target,project_id:'b'.repeat(32)}}}},
        {records:{[key]:{...attempt,command:{...creation,file_key:'other.json'}}}},
        {records:{[key]:{...attempt,command:{...creation,provider:'hidden'}}}},
        {records:{[key]:{...attempt,destination:{...target,file_key:'../a.json'}}}},
        {records:{'Folder/a.json':attempt}},
        {records:{[key]:{...attempt,command:{...creation,previous_job_id:'old-job'}}}}
    ]) {
        const {state,api,storage}=setup();state.stored=JSON.stringify({version:1,scope,records:{[key]:attempt},...changes});
        const original=state.stored,client=createClient({api,storage,key:'test',scope});
        await assert.rejects(client.run(target,creation),{code:'storage'});assert.throws(()=>client.discard(key),{code:'storage'});
        assert.equal(state.stored,original);assert.equal(state.calls.length,0);
    }
});
test('new job submissions validate complete HTTP fields and payload limits before transport',async()=>{
    for(const change of [
        {file_key:''},{file_key:'../a.json'},{file_key:'a//b.json'},{file_key:'a\\b.json'},
        {file_key:'a:b.json'},{file_key:'a\0b.json'},{file_key:'a/./b.json'},
        {file_key:'a'.repeat(1025)},{file_key:'\ud800.json'},{file_key:'ą'.repeat(1020)},
        {project_id:'project'},{revision:0},{operation_id:'short'},
        {action:'reset',previous_job_id:'old-job',revision:Number.MAX_SAFE_INTEGER,confirm_retry:true},
        {action:'reset',previous_job_id:'x'.repeat(129),revision:0,confirm_retry:true},
        {action:'reset',previous_job_id:'old-job',revision:0,confirm_retry:false},
        {confirm_retry:null},{unknown:true}
    ]) {
        const {client,state}=setup();await assert.rejects(client.run(target,{...creation,...change}),{code:'invalid_command'});
        assert.equal(state.calls.length,0);assert.equal(state.stored,null);
    }
    for(const change of [{job_id:''},{job_id:'../job'},{job_id:'x'.repeat(129)},{revision:Number.MAX_SAFE_INTEGER},{action:'reset'},{confirm_retry:0},{unknown:true}]) {
        const {client,state}=setup();await assert.rejects(client.run(target,{...command,...change}),{code:'invalid_command'});assert.equal(state.calls.length,0);
    }
});
test('a failed first save keeps an immutable job intent and a newer action cannot replace it',async()=>{
    const {client,state}=setup();state.failWrite=true;const intent={...command};
    await assert.rejects(client.run(target,intent),{code:'storage'});intent.job_id='modified-after-save';
    state.failWrite=false;await client.run(target,{...command,action:'cancel',job_id:'newer-job',revision:99});
    assert.equal(state.calls.length,1);assert.equal(state.calls[0].path,'/api/v1/jobs/old-job/pause');assert.equal(state.calls[0].json.revision,4);empty(state);
});
test('a failed receipt cleanup retains the same job command; an external writer blocks retry',async()=>{
    const {client,state,api,storage}=setup();const receipt={success:true,job_id:'old-job',operation_id:command.operation_id,previous_revision:4,action:'pause',job:{project_id:target.project_id,document_id:"fixture-document",id:'old-job',revision:5,state:'paused'},replayed:false};
    state.response=()=>{state.failWrite=true;return receipt;};await assert.rejects(client.run(target,command),{code:'storage'});
    assert.ok(client.pending()[client.slot(target)]);state.failWrite=false;state.response=()=>receipt;
    await createClient({api,storage,key:'test',scope}).run(target);assert.deepEqual(state.calls[0],state.calls[1]);empty(state);
    state.stored='foreign evidence';await assert.rejects(client.run(target,command),{code:'storage'});
    assert.equal(state.calls.length,2);assert.equal(state.stored,'foreign evidence');
});
test('identical file labels under a different project ID create separate intents',async()=>{
    const {client,state}=setup();state.response=()=>{throw Object.assign(Error(),{uncertain:true});};
    const other={...target,project_id:'b'.repeat(32)};
    await assert.rejects(client.run(target,creation,'Same/a.json'));
    await assert.rejects(client.run(other,{...creation,...other,operation_id:'other-submission-fixture'},'Same/a.json'));
    assert.equal(Object.keys(client.pending()).length,2);
    assert.equal(state.calls[0].path,'/api/v1/projects/'+target.project_id+'/translation-jobs');
    assert.equal(state.calls[1].path,'/api/v1/projects/'+other.project_id+'/translation-jobs');
});
test('installation and account namespaces never adopt historical folder commands',async()=>{
    const BrowserScope=require('../static/browser-scope.js'),historical='scriptneko:job-controls:v1:1';
    const legacy=JSON.stringify({'Folder/a.json':command}),records=new Map([[historical,legacy]]);
    const storage={getItem:key=>records.get(key)??null,setItem:(key,value)=>records.set(key,value)};
    const {api,state}=setup();api.request=async(path,options)=>{state.calls.push({path,options});throw Object.assign(Error(),{uncertain:true});};
    const make=owner=>createClient({api,storage,scope:owner,key:BrowserScope.key(owner,'job-controls',1)});
    await assert.rejects(make(scope).run(target,creation));assert.equal(Object.keys(make(scope).pending()).length,1);
    for(const owner of [['other-installation','1'],['installation-fixture','2']])assert.deepEqual(make(owner).pending(),{});
    assert.equal(records.get(historical),legacy);assert.equal(state.calls.length,1);
});
test('missing or invalid account identity never falls back to a shared job store',async()=>{
    for(const owner of [undefined,[],['installation-fixture',''],['installation-fixture',1],['installation-fixture','0']]){
        const {api,storage,state}=setup();await assert.rejects(createClient({api,storage,key:'test',scope:owner}).run(target,command),{code:'storage'});
        assert.equal(state.calls.length,0);assert.equal(state.stored,null);
    }
});
