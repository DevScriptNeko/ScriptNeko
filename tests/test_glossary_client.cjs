'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
require('../static/glossary-client.js');
const create=globalThis.ScriptNekoGlossaryClient;
const oldRevision='a'.repeat(64), newRevision='b'.repeat(64);
const term={id:'term-one',term:'Alpha',translation:'Saved',notes:'Literal <note>'};
const snapshot=(revision=oldRevision,terms=[])=>({success:true,revision,terms,conflicts:[]});

// Use the real glossary controller, client and lifetime. Only the controls
// involved in opening the two confirmation paths need a DOM here.
require('../static/editor-glossary.js');
const lifetime=require('../static/editor-lifetime.js');
const second={...term,id:'term-two',term:'Beta'};
async function deletionFixture(bulk){
    class Control extends EventTarget {
        dataset={};style={};value='';
        setAttribute(){} removeAttribute(){} replaceChildren(){}
        querySelector(){return null;}
        querySelectorAll(selector){return selector==='[data-delete-id]'?[remove]:[];}
    }
    const remove=new Control();remove.dataset.deleteId=term.id;
    const controls=new Map(),document=new EventTarget();
    document.getElementById=id=>{
        if(id.startsWith('inline-glossary-'))return null;
        if(!controls.has(id))controls.set(id,new Control());
        return controls.get(id);
    };
    const window={HTMLElement:Control,HTMLButtonElement:Control,HTMLInputElement:Control,HTMLTextAreaElement:Control,
        ScriptNekoWorkspaceI18n:{label(){},text:key=>key}};
    const original={...snapshot(oldRevision,[term,second]),project_id:'project',source_locale:'en',target_locale:'pl'};
    const writes=[];
    let data=original,allowed=true,answer,resolveRead;
    const client=create(async(path,method,body)=>{
        if(method==='PUT'){writes.push(body);return snapshot(newRevision,body.terms);}
        return data;
    },'/glossary');
    const controller=ScriptNekoGlossary({document,window,client,createLifetime:()=>lifetime.create(globalThis),
        canWrite:()=>allowed,selectedSource:()=>null,t:key=>key,esc:text=>text,toast(){},onChanged(){},
        confirm:()=>new Promise(resolve=>answer=resolve)});
    await controller.loadGlossary();
    const all=document.getElementById('gls-select-all');
    if(bulk){all.checked=true;all.dispatchEvent(new Event('change'));}
    // Returning to the tab starts a GET but leaves the old rows actionable.
    data=new Promise(resolve=>resolveRead=resolve);
    const pending=controller.loadGlossary(true);
    (bulk?document.getElementById('gls-bulk-delete-btn'):remove).dispatchEvent(new Event('click'));
    assert.equal(typeof answer,'function');
    return {controller,writes,all,original,revoke(){allowed=false;},
        async complete(changes={}){resolveRead(structuredClone({...original,...changes}));await pending;},
        async refresh(){data=structuredClone(original);await controller.loadGlossary(true);},
        async confirm(value=true){answer(value);await new Promise(resolve=>setImmediate(resolve));}};
}

for(const bulk of [false,true]){
    const action=bulk?'bulk':'single';
    test(action+' delete survives an identical read while the confirmation is open',async t=>{
        const view=await deletionFixture(bulk);t.after(()=>view.controller.dispose());
        await view.complete();
        assert.deepEqual(view.writes,[]);
        await view.confirm();
        assert.deepEqual(view.writes,[{revision:oldRevision,terms:bulk?[]:[second]}]);
    });
    test(action+' delete rejects a changed snapshot, view, selection or permission',async()=>{
        for(const reason of ['revision','project','locale','terms','reverted','revoked','closed','suspended','cancelled',...(bulk?['selection']:[])]){
            const view=await deletionFixture(bulk);
            try{
                const changes={revision:{revision:newRevision},project:{project_id:'other'},locale:{target_locale:'de'},
                    terms:{terms:[term]},reverted:{revision:newRevision}};
                await view.complete(changes[reason]);
                if(reason==='reverted')await view.refresh();
                if(reason==='revoked')view.revoke();
                if(reason==='closed')view.controller.closeGlossary();
                if(reason==='suspended')view.controller.suspend();
                if(reason==='selection'){view.all.checked=false;view.all.dispatchEvent(new Event('change'));}
                await view.confirm(reason!=='cancelled');
                assert.deepEqual(view.writes,[],reason);
            }finally{view.controller.dispose();}
        }
    });
}

test('resumed read preserves the uncertain replacement and its original revision for an exact retry',async()=>{
    const writes=[];let committed=false;
    const client=create(async(path,method,body)=>{
        if(method!=='PUT')return snapshot(committed?newRevision:oldRevision,committed?[term]:[]);
        writes.push(structuredClone(body));
        if(!committed){committed=true;throw new Error('Lost acknowledgement');}
        return snapshot(newRevision,[term]);
    },'/glossary');
    await client.read();const draft=[{...term}];
    await assert.rejects(client.save(draft),/Lost acknowledgement/);
    draft[0].translation='Newer typing';
    await client.read({preservePending:true});
    assert.equal((await client.save(draft)).success,false);assert.equal(writes.length,1);
    assert.equal((await client.save([term])).success,true);
    assert.deepEqual(writes[1],writes[0]);assert.equal(writes[1].revision,oldRevision);
    assert.equal(client.snapshot().revision,newRevision);
});

test('accepted snapshot is immutable and detached from transport objects',async()=>{
    const dto=snapshot(newRevision,[{...term}]);dto.conflicts=[{term:'Alpha',previous:'Before',selected:'After'}];
    const client=create(async()=>dto,'/glossary');await client.read();
    const state=client.snapshot();dto.terms[0].translation='Mutated transport';dto.conflicts[0].selected='Mutated transport';
    assert.equal(state.terms[0].translation,'Saved');assert.equal(state.conflicts[0].selected,'After');
    assert.throws(()=>state.terms.push(term),TypeError);
    assert.throws(()=>state.terms[0].translation='Mutated consumer',TypeError);
    assert.throws(()=>state.conflicts[0].selected='Mutated consumer',TypeError);
    assert.throws(()=>state.revision='c'.repeat(64),TypeError);
});

test('explicit retry after a refreshed read sends the original uncertain command exactly once',async()=>{
    const writes=[];
    const client=create(async(path,method,body)=>{
        if(method!=='PUT')return snapshot(writes.length?newRevision:oldRevision,writes.length?[term]:[]);
        writes.push(structuredClone(body));
        if(writes.length===1)throw new Error('Response lost after commit');
        return snapshot(newRevision,[term]);
    },'/glossary');
    await client.read();
    await assert.rejects(client.save([term]),/Response lost/);
    await client.read({preservePending:true});
    assert.equal((await client.retry()).success,true);
    assert.deepEqual(writes[1],writes[0]);
    assert.equal(writes[1].revision,oldRevision);
    assert.equal((await client.retry()).success,false);
    assert.equal(writes.length,2);
});

test('malformed positive acknowledgement cannot discard the pending replacement',async()=>{
    for(const invalid of [null,{success:true},snapshot('invalid',[term]),snapshot(newRevision,[{...term,id:''}]),
        snapshot(newRevision,[{...term,notes:7}]),{...snapshot(newRevision,[term]),conflicts:[{term:'Alpha'}]}]){
        const writes=[];
        const client=create(async(path,method,body)=>{
            if(method!=='PUT')return snapshot();writes.push(structuredClone(body));
            return writes.length===1?invalid:snapshot(newRevision,[term]);
        },'/glossary');
        await client.read();const failed=await client.save([term]);
        assert.equal(failed.success,false);assert.equal(failed.uncertain,true);assert.equal(client.snapshot().revision,oldRevision);
        assert.equal((await client.save([term])).success,true);assert.deepEqual(writes[1],writes[0]);
    }
});

test('explicit reload releases a rejected intent; stale reads and reads during a write cannot publish',async()=>{
    let release,held=false,writes=0;
    const client=create(async(path,method)=>{
        if(method==='PUT'){writes++;return {success:false,code:'conflict',error:'Changed'};}
        if(held){held=false;return new Promise(resolve=>release=()=>resolve(snapshot(oldRevision)));}
        return snapshot(newRevision,[term]);
    },'/glossary');
    await client.read();assert.equal((await client.save([])).code,'conflict');
    await client.read();assert.equal((await client.save([term])).code,'conflict');assert.equal(writes,2);
    held=true;const stale=client.read();await client.read();release();
    assert.equal((await stale).code,'aborted');assert.equal(client.snapshot().revision,newRevision);
    let settle;
    const pending=create(async(path,method)=>method==='PUT'?new Promise(resolve=>settle=()=>resolve(snapshot(newRevision,[term]))):snapshot(),'/glossary');
    await pending.read();const write=pending.save([term]);
    assert.equal((await pending.read()).code,'aborted');settle();assert.equal((await write).success,true);
});
