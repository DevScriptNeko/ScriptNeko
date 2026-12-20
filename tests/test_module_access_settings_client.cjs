'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const {createClient,MODULES}=require('../static/module-access-settings.js');
const all=()=>Object.fromEntries(MODULES.map(key=>[key,true]));
const account={kind:'account',id:7},project={kind:'project',id:'c'.repeat(32)};
const before=(target=account)=>({success:true,kind:target.kind,subject_id:target.id,revision:2,modules:all()});
function fixture(request,{target=account,records=new Map(),storage}={}) {
    storage ||= {getItem:key=>records.get(key)??null,setItem:(key,value)=>records.set(key,value),removeItem:key=>records.delete(key)};
    let next=0;const client=createClient({api:{request,operationId:()=> (++next).toString(16).padStart(32,'0')},storage,key:'subject',target});
    return {client,records};
}
test('account and project routes use immutable canonical identities',async()=>{
    const paths=[];
    for(const target of [account,project]){
        const {client}=fixture(async path=>{paths.push(path);return before(target);},{target});await client.load();
    }
    assert.deepEqual(paths,['/api/v1/settings/module-access/accounts/7','/api/v1/settings/module-access/projects/'+project.id]);
    for(const target of [{kind:'account',id:0},{kind:'project',id:'../private'},{kind:'project',id:7}])assert.throws(()=>fixture(async()=>{}, {target}));
});
test('lost acknowledgement keeps exact old revision and permission map through reload',async()=>{
    const sent=[];let fail=true;
    const {client,records}=fixture(async(path,options)=>{
        if(!options)return {...before(),revision:3};
        sent.push(structuredClone(options.json));if(fail){fail=false;throw Object.assign(new Error('Network'),{uncertain:true});}
        return {...before(),revision:3,modules:options.json.modules};
    });
    const values={...all(),tasks:false,ai_chat:false};
    await assert.rejects(client.save(before(),values));assert.equal(records.size,1);
    const reloaded=fixture(async(path,options)=>{sent.push(structuredClone(options.json));return {...before(),revision:3,modules:options.json.modules};},{records}).client;
    const result=await reloaded.save({...before(),revision:10},all());
    assert.deepEqual(sent[0],sent[1]);assert.deepEqual(result.modules,values);assert.equal(reloaded.pending(),null);
});
test('definite revision conflict clears pending without automatically resending',async()=>{
    let writes=0;const {client}=fixture(async()=>{writes++;throw Object.assign(new Error('Conflict'),{status:409,uncertain:false});});
    await assert.rejects(client.save(before(),{...all(),chat:false}));assert.equal(client.pending(),null);assert.equal(writes,1);
});
test('success response for the wrong subject cannot falsely acknowledge a save',async()=>{
    const {client}=fixture(async()=>({...before(),subject_id:8}));
    await assert.rejects(client.save(before(),all()));assert.ok(client.pending());
});
test('malformed complete-map response and fractional revision fail closed',async()=>{
    for(const change of [{modules:{tasks:true}},{modules:{...all(),unexpected:true}},{modules:{...all(),chat:'yes'}},{revision:0.5},{revision:Number.MAX_SAFE_INTEGER+1},{success:false}]){
        const {client}=fixture(async()=>({...before(),...change}));await assert.rejects(client.load());
    }
});
test('a pending command belonging to a different subject cannot be replayed',async()=>{
    let writes=0;const {client,records}=fixture(async()=>{writes++;return before();});
    records.set('subject',JSON.stringify({kind:'account',subject_id:8,command:{operation_id:'a'.repeat(32),revision:2,modules:all()}}));
    assert.throws(()=>client.pending());await assert.rejects(client.save(before(),all()));assert.equal(writes,0);
});
test('receipt storage failure stops permission mutation before transport',async()=>{
    let writes=0;const {client}=fixture(async()=>{writes++;return before();},{storage:{getItem:()=>null,setItem:()=>{throw new Error('Storage unavailable');},removeItem:()=>{}}});
    await assert.rejects(client.save(before(),all()));assert.equal(writes,0);
});
test('a concurrent save cannot replace the first immutable command',async()=>{
    let resolve;const {client}=fixture(()=>new Promise(done=>{resolve=done;}));
    const first=client.save(before(),{...all(),glossary:false});
    await assert.rejects(client.save(before(),all()));assert.equal(client.pending().modules.glossary,false);
    resolve({...before(),revision:3,modules:{...all(),glossary:false}});await first;
});
test('invalid partial command never leaves a pending receipt or sends permissions',async()=>{
    let writes=0;const {client}=fixture(async()=>{writes++;return before();});
    await assert.rejects(client.save(before(),{tasks:false}));assert.equal(client.pending(),null);assert.equal(writes,0);
});
