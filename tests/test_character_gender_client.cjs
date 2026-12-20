const test=require('node:test');
const assert=require('node:assert/strict');
const {createRunner,validCheck,preflightSuggestion}=require('../static/character-gender-check.js');
const pid='a'.repeat(32),cid='b'.repeat(32),other='c'.repeat(32),rev='d'.repeat(64),jid='e'.repeat(32);
function check(character=cid,state='completed',changes={}){
    return {id:jid,project_id:pid,character_id:character,character_hash:'f'.repeat(64),configuration_revision:rev,state,stale:false,
        sample_count:30,calls_used:1,tokens_used:12,result:null,...changes};
}
const choices={provider:'mock',model:'owned',sampleLimit:30,confirmCost:true};
test('selected characters run sequentially with a single admission per character',async()=>{
    const calls=[],seen=[];let current,serial=0;
    const api={async request(path,options){calls.push([path,options]);if(options?.method==='POST'){current=options.json.character_id;return {check:check(current,'queued')};}return {check:check(current)};}};
    const runner=createRunner({api,projectId:pid,revision:rev,onCheck:item=>seen.push(item),onError:error=>{throw error;},onBusy(){},wait:async()=>{},randomId:()=>String(++serial).padStart(32,'0')});
    await runner.run([cid,other],choices);
    assert.equal(calls.filter(([,options])=>options?.method==='POST').length,2);
    assert.deepEqual(seen.map(item=>item.character_id),[cid,cid,other,other]);
    assert.equal(runner.busy,false);
});
test('an uncertain admission is retried only with the same operation identity and exact body',async()=>{
    const bodies=[];let first=true;
    const api={async request(path,options){bodies.push(options.json);if(first){first=false;throw Object.assign(new Error('owned transport'),{uncertain:true});}return {check:check()};}};
    const runner=createRunner({api,projectId:pid,revision:rev,onCheck(){},onError(){},onBusy(){},randomId:()=>jid});
    await runner.run([cid],choices);await runner.run([cid],{...choices,model:'changed'});
    assert.equal(bodies.length,2);assert.deepEqual(bodies[0],bodies[1]);assert.equal(bodies[0].operation_id,jid);
});
test('cancelling while admission is pending cancels that returned job and never starts the next',async()=>{
    let resolveAdmission;const calls=[];
    const api={request(path,options){calls.push(path);if(path.endsWith('/cancel'))return Promise.resolve({check:check(cid,'cancelled')});return new Promise(resolve=>{resolveAdmission=resolve;});}};
    const runner=createRunner({api,projectId:pid,revision:rev,onCheck(){},onError(){},onBusy(){},randomId:()=>jid});
    const pending=runner.run([cid,other],choices);await Promise.resolve();await runner.cancel();
    resolveAdmission({check:check(cid,'queued')});await pending;
    assert.equal(calls.length,2);assert.match(calls[1],/\/cancel$/);assert.equal(runner.busy,false);
});
test('foreign project/character/revision responses cannot become local suggestions',async()=>{
    for(const invalid of [check(cid,'completed',{project_id:other}),check(other),check(cid,'completed',{configuration_revision:'f'.repeat(64)})]){
        let seen=0,errors=0;
        const runner=createRunner({api:{async request(){return {check:invalid};}},projectId:pid,revision:rev,onCheck(){seen++;},onError(){errors++;},onBusy(){},randomId:()=>jid});
        await runner.run([cid],choices);assert.equal(seen,0);assert.equal(errors,1);
    }
});
test('batch size and duplicate identities refuse before any request',async()=>{
    let calls=0;const runner=createRunner({api:{request(){calls++;}},projectId:pid,revision:rev,onCheck(){},onError(){},onBusy(){}});
    await assert.rejects(runner.run([],choices));await assert.rejects(runner.run([cid,cid],choices));
    await assert.rejects(runner.run(Array.from({length:21},(_,i)=>i.toString(16).padStart(32,'0')),choices));assert.equal(calls,0);
});
test('a failed or uncertain job stops the remaining selected batch',async()=>{
    for(const state of ['failed','uncertain']){
        let calls=0;const runner=createRunner({api:{async request(){calls++;return {check:check(cid,state)};}},projectId:pid,revision:rev,onCheck(){},onError(){},onBusy(){},randomId:()=>jid});
        await runner.run([cid,other],choices);assert.equal(calls,1);
    }
});
test('leaving the project cancels current work and cannot admit remaining characters',async()=>{
    let active=true;const calls=[];
    const runner=createRunner({api:{async request(path){calls.push(path);return {check:check(cid,path.endsWith('/cancel')?'cancelled':'queued')};}},
        projectId:pid,revision:rev,isCurrent:()=>active,onCheck(){active=false;},onError(){},onBusy(){},wait:async()=>{},randomId:()=>jid});
    await runner.run([cid,other],choices);assert.equal(calls.length,2);assert.match(calls[1],/\/cancel$/);
});
test('suggestion validation requires exact host grammar hints and bounded original evidence',()=>{
    const result={gender:'female',suggested_hint:'F',reason:'Explicit reference.',evidence:[{reason:'Mother.',source:'I am a mother.',entry_id:1,document_id:pid}]};
    assert.equal(validCheck(check(cid,'completed',{result}),pid,cid),true);
    assert.equal(validCheck(check(cid,'completed',{result:{...result,suggested_hint:'M'}}),pid,cid),false);
    assert.equal(validCheck(check(cid,'completed',{result:{...result,evidence:[{...result.evidence[0],source:'x'.repeat(1025)}]}}),pid,cid),false);
    assert.equal(validCheck(check(cid,'completed',{calls_used:2}),pid,cid),false);
});
test('Use preflight refuses changed/deleted evidence, changed result and foreign scope without applying or starting AI',async()=>{
    const result={gender:'female',suggested_hint:'F',reason:'Explicit reference.',evidence:[{reason:'Mother.',source:'I am a mother.',entry_id:1,document_id:pid}]};
    const cached=check(cid,'completed',{result});
    for(const fresh of [check(cid,'completed',{result,stale:true}),check(cid,'completed',{result:{...result,reason:'Changed'}}),
                       check(cid,'completed',{result,character_hash:'0'.repeat(64)}),check(cid,'completed',{result,project_id:other})]){
        let applied=0;const requests=[];
        await assert.rejects(preflightSuggestion({api:{async request(path,options){requests.push([path,options]);return {check:fresh};}},projectId:pid,revision:rev,cached}).then(()=>applied++));
        assert.equal(applied,0);assert.equal(requests.length,1);assert.equal(requests[0][1],undefined);
    }
});
test('Use preflight is read-only and lost/forbidden fresh reads apply nothing',async()=>{
    const result={gender:'female',suggested_hint:'F',reason:'Explicit reference.',evidence:[{reason:'Mother.',source:'I am a mother.',entry_id:1,document_id:pid}]};
    const cached=check(cid,'completed',{result});
    assert.equal((await preflightSuggestion({api:{async request(){return {check:cached};}},projectId:pid,revision:rev,cached})).id,jid);
    for(const code of ['forbidden','network']){
        let applied=0,calls=0;
        await assert.rejects(preflightSuggestion({api:{async request(path,options){calls++;assert.equal(options,undefined);throw Object.assign(new Error('owned failure'),{code});}},projectId:pid,revision:rev,cached}).then(()=>applied++));
        assert.equal(applied,0);assert.equal(calls,1);
    }
});
test('Use binds immutable cached identity before an API callback can mutate the caller object',async()=>{
    const result={gender:'female',suggested_hint:'F',reason:'Explicit reference.',evidence:[{reason:'Mother.',source:'I am a mother.',entry_id:1,document_id:pid}]};
    const cached=check(cid,'completed',{result});
    await assert.rejects(preflightSuggestion({api:{async request(){cached.character_hash='0'.repeat(64);return {check:{...cached}};}},projectId:pid,revision:rev,cached}));
});
