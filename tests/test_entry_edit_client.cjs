const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createClient}=require('../static/entry-edit-client.js');
const Drafts=require('../static/edit-drafts.js');
const scope=['installation','account','1','project-one'];
const entry={id:1,project_id:'project-one',document_id:'doc-one',revision:3};
const receipt=(entry,command)=>({success:true,operation_id:command.operation_id,entries:[{...entry,revision:command.expected_revision+1,...command.changes}]});
function storage(){const data=new Map();return {getItem:key=>data.get(key),setItem:(key,value)=>data.set(key,value)};}

test('canonical request binds identity and uses UTF-8 byte budget for keepalive',async()=>{
    const calls=[];const client=createClient({scope,request:async(...args)=>{calls.push(args);return receipt(entry,args[1].json);}});
    await client.saveDraft({...entry,expected_revision:3,content:'literal',operation_id:'unchanged-intent'});
    assert.equal(calls[0][0],'/api/v1/projects/project-one/documents/doc-one/entries/1');
    assert.equal(calls[0][1].method,'PATCH');assert.equal(calls[0][1].keepalive,true);
    assert.deepEqual(calls[0][1].json,{changes:{target_text:'literal'},expected_revision:3,operation_id:'unchanged-intent'});
    await client.saveDraft({...entry,expected_revision:3,content:'😀'.repeat(16000),operation_id:'large-intent-0001'});
    assert.equal(calls[1][1].keepalive,false);
});
test('status and lock attempts survive reload and retain exact revision and operation ID',async()=>{
    const disk=storage(), sent=[];
    const options={scope,storage:disk,key:'commands',id:()=> 'original-intent-001',request:async(url,args)=>{sent.push(args.json);return {success:false,uncertain:true};}};
    const first=createClient(options);
    await first.update(entry,{is_locked:true,lock_note:'Reason'},'lock');
    const restored=createClient({scope,...options,id:()=>assert.fail('must reuse'),request:async(url,args)=>{sent.push(args.json);return receipt(entry,args.json);}});
    const newer={...entry,revision:99};
    await restored.update(newer,{is_locked:true,lock_note:'Reason'},'lock');
    assert.deepEqual(sent[0],sent[1]);assert.equal(sent[1].expected_revision,3);
    assert.deepEqual(JSON.parse(disk.getItem('commands')).records,{});
});
test('different intent cannot discard an uncertain command; duplicate click shares one request',async()=>{
    let release,calls=0,attempt;
    const client=createClient({scope,storage:storage(),key:'commands',id:()=> 'operation-original',request:(_url,{json})=>{calls++;attempt=json;return new Promise(r=>release=r);}});
    const first=client.update(entry,{entry_status:'translated'},'status');
    assert.equal(client.update(entry,{entry_status:'translated'},'status'),first);
    assert.equal((await client.update(entry,{entry_status:'approved'},'status')).code,'pending_command');
    release({success:false,uncertain:true});await first;
    const retry=client.retry(entry,'status');release(receipt(entry,attempt));await retry;
    assert.equal(calls,2);
});
test('definitive conflict permits a fresh explicit command at the loaded revision',async()=>{
    const requests=[];let i=0;
    const client=createClient({scope,storage:storage(),key:'commands',id:()=>`operation-command-${++i}`,request:async(url,{json})=>{requests.push(json);return {success:false,code:'conflict',current:{...entry,revision:4,target_text:'remote',entry_status:'translated',is_locked:0,lock_note:null}};}});
    await client.update(entry,{entry_status:'translated'},'status');
    await client.update({...entry,revision:4},{entry_status:'translated'},'status');
    assert.notEqual(requests[0].operation_id,requests[1].operation_id);
    assert.equal(requests[1].expected_revision,4);
});
test('historical pending request without scope is preserved and never upgraded or sent',async()=>{
    const disk=storage(),raw=JSON.stringify({1:{content:'New typing',revision:3,request:{id:1,content:'Original',expected_revision:3,operation_id:'legacy-operation'}}});
    disk.setItem('drafts',raw);
    const drafts=new Drafts({storage:disk,key:'drafts',scope,id:()=> 'new-attempt'});
    const result=await drafts.save({...entry},'Newest typing',()=>assert.fail('unverified request must not be sent'));
    assert.equal(result.success,false);assert.equal(disk.getItem('drafts'),raw);
});

test('remote event before a lost acknowledgement does not block receipt recovery or erase later text',async()=>{
    const drafts=new Drafts({storage:storage(),key:'drafts',scope,id:()=> 'first-operation-001'});let sent;
    const current={...entry};
    await drafts.save(current,'Submitted',async body=>{sent=body;drafts.remote({...current,revision:4,target_text:'Submitted'});return {success:false,uncertain:true};});
    await drafts.save(current,'Typed afterwards',async body=>{
        assert.deepEqual(body,sent);return {success:true,operation_id:body.operation_id,entries:[{...current,revision:4,target_text:'Submitted'}]};
    });
    assert.equal(drafts.get(1).content,'Typed afterwards');
    assert.equal(drafts.get(1).revision,4);assert.equal(drafts.get(1).remote,undefined);
});

test('status changes capture their intent and storage failures stop transmission',async()=>{
    const disk=storage(),write=disk.setItem;let full=true,calls=0;
    disk.setItem=(...args)=>{if(full)throw Error('quota');write(...args);};
    const client=createClient({storage:disk,key:'commands',scope,id:()=> 'stable-operation-001',request:async(url,{json})=>{
        calls++;assert.deepEqual(json.changes,{entry_status:'translated'});return {success:false,uncertain:true};
    }});
    const changes={entry_status:'translated'};
    assert.equal((await client.update(entry,changes,'status')).success,false);assert.equal(calls,0);
    changes.entry_status='approved';full=false;await client.retry(entry,'status');assert.equal(calls,1);
});

test('a malformed saved metadata command is retained and cannot be sent',async()=>{
    for(const command of [
        {changes:{target_text:'Wrong kind'},expected_revision:3,operation_id:'test-operation-valid'},
        {changes:{entry_status:'translated'},expected_revision:3,operation_id:'invalid'}
    ]) {
        const disk=storage(),slot='project-one:doc-one:1:status';
        const raw=JSON.stringify({version:1,scope,records:{[slot]:command}});disk.setItem('commands',raw);
        const client=createClient({storage:disk,key:'commands',scope,id:()=> 'test-operation-new',request:()=>assert.fail('malformed command')});
        assert.equal((await client.update(entry,{entry_status:'translated'},'status')).success,false);
        assert.equal(disk.getItem('commands'),raw);
    }
});

test('authority denial after lost metadata ACK preserves status and lock commands across reload',async()=>{
    for(const [kind,changes] of [['status',{entry_status:'translated'}],['lock',{is_locked:true,lock_note:'Reason'}]])for(const code of ['unauthorized','forbidden','role_forbidden','not_found','operation_conflict','unknown']){
        const disk=storage(),bodies=[];let phase=0;
        const options={scope,storage:disk,key:'commands',id:()=> 'metadata-original-001',request:async(_url,{json})=>{
            bodies.push(json);if(phase===0)return {success:false,uncertain:true};if(phase===1)return {success:false,code,uncertain:false};return receipt(entry,json);
        }};
        const client=createClient(options);await client.update(entry,changes,kind);phase=1;
        const denied=await client.retry({...entry,revision:99},kind);assert.equal(denied.uncertain,true);
        assert.equal((await client.update(entry,kind==='status'?{entry_status:'approved'}:{is_locked:false,lock_note:''},kind)).code,'pending_command');
        phase=2;await createClient({...options,id:()=>assert.fail('reuse original')}).update({...entry,revision:99},changes,kind);
        assert.deepEqual(bodies,[bodies[0],bodies[0],bodies[0]]);assert.deepEqual(JSON.parse(disk.getItem('commands')).records,{});
    }
});
test('metadata receipt validates operation identity, requested fields and safe revision before cleanup',async()=>{
    for(const corrupt of [r=>{delete r.operation_id;},r=>{r.operation_id='wrong-operation-001';},r=>{r.entries=[];},
        r=>{r.entries[0].document_id='foreign';},r=>{r.entries[0].is_locked=0;},r=>{r.entries[0].lock_note='wrong';},r=>{r.entries[0].revision=true;}]){
        const disk=storage(),sent=[];let bad=true;
        const client=createClient({scope,storage:disk,key:'commands',id:()=> 'metadata-original-001',request:async(_url,{json})=>{sent.push(json);const result=receipt(entry,json);if(bad)corrupt(result);return result;}});
        assert.equal((await client.update(entry,{is_locked:true,lock_note:'Reason'},'lock')).uncertain,true);
        assert.ok(JSON.parse(disk.getItem('commands')).records['project-one:doc-one:1:lock']);bad=false;await client.retry(entry,'lock');
        assert.deepEqual(sent[0],sent[1]);assert.deepEqual(JSON.parse(disk.getItem('commands')).records,{});
    }
});
test('metadata clear quota retains the original command in memory and storage for exact replay',async()=>{
    const disk=storage(),write=disk.setItem,sent=[];let failClear=true;
    disk.setItem=(key,value)=>{if(failClear&&!Object.keys(JSON.parse(value).records).length)throw Error('Cleanup quota');write(key,value);};
    const options={scope,storage:disk,key:'commands',id:()=> 'metadata-original-001',request:async(_url,{json})=>{sent.push(json);return receipt(entry,json);}};
    const client=createClient(options);assert.equal((await client.update(entry,{entry_status:'translated'},'status')).uncertain,true);
    assert.ok(JSON.parse(disk.getItem('commands')).records['project-one:doc-one:1:status']);
    assert.equal((await client.update(entry,{entry_status:'approved'},'status')).code,'pending_command');failClear=false;
    await createClient({...options,id:()=>assert.fail('reuse original')}).retry(entry,'status');assert.deepEqual(sent[0],sent[1]);
});
test('legal metadata no-op receipt permits SQLite 0/1 locks and null empty lock notes',async()=>{
    const disk=storage();
    const client=createClient({scope,storage:disk,key:'commands',id:()=> 'metadata-noop-001',request:async(_url,{json})=>({success:true,operation_id:json.operation_id,entries:[{...entry,is_locked:0,lock_note:null}]})});
    assert.equal((await client.update(entry,{is_locked:false,lock_note:''},'lock')).success,true);assert.deepEqual(JSON.parse(disk.getItem('commands')).records,{});
});
test('shared receipt checker rejects duplicate or incomplete target lists without quadratic lookup',()=>{
    const {confirmed}=require('../static/edit-receipts.js');
    const edits=[1,2].map(id=>({...entry,id,expected_revision:3,changes:{target_text:'sent'}}));
    const result={success:true,operation_id:'review-receipt-001',entries:edits.map(e=>({...e,revision:4,target_text:'sent'}))};
    assert.equal(confirmed(result,result.operation_id,edits),true);
    assert.equal(confirmed({...result,entries:[result.entries[0]]},result.operation_id,edits),false);
    assert.equal(confirmed({...result,entries:[result.entries[0],result.entries[0]]},result.operation_id,edits),false);
    assert.equal(confirmed(result,result.operation_id,[edits[0],edits[0]]),false);
});
