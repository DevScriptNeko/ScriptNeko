const test=require('node:test');
const assert=require('node:assert/strict');
const {createClient}=require('../static/ai-assistant-settings.js');
const revision='a'.repeat(64), operation='b'.repeat(32);
const budget={daily_tokens:1000000,daily_calls:200,monthly_tokens:10000000,max_output_tokens:2048,account_daily_tokens:100000,account_daily_calls:20,account_monthly_tokens:1000000};
function fixture(request) {
    const records=new Map();
    const storage={getItem:key=>records.get(key)??null,setItem:(key,value)=>records.set(key,value),removeItem:key=>records.delete(key)};
    return createClient({storage,key:'account:settings',api:{request,operationId:()=>operation}});
}
test('uncertain setting response reuses the same revision, operation and boolean after reload',async()=>{
    const commands=[];let count=0;
    const client=fixture(async(path,options)=>{
        if(!options)return {revision:'c'.repeat(64),values:{AI_CHAT_DEFAULTS:{provider:'fixture',model:'chat-test'},AI_CHAT_LIMITS:budget,AI_CHAT_ENABLED:true}};
        commands.push(structuredClone(options.json));
        if(++count===1)throw Object.assign(new Error('Lost response'),{uncertain:true});
        return {revision:'c'.repeat(64),values:{AI_CHAT_DEFAULTS:{provider:'fixture',model:'chat-test'},AI_CHAT_LIMITS:budget,AI_CHAT_ENABLED:true}};
    });
    await assert.rejects(client.save({revision,values:{AI_CHAT_DEFAULTS:{provider:'fixture',model:'chat-test'},AI_CHAT_LIMITS:budget,AI_CHAT_ENABLED:false}},true,budget));
    const before=await client.load();await client.save(before,false,budget);
    assert.deepEqual(commands[0],commands[1]);assert.equal(commands[1].values.AI_CHAT_ENABLED,true);assert.deepEqual(commands[1].values.AI_CHAT_DEFAULTS,{provider:'fixture',model:'chat-test'});
    assert.equal(client.pending(),null);
});
test('known conflict releases receipt and never retries automatically',async()=>{
    let calls=0;const client=fixture(async()=>{calls++;throw Object.assign(new Error('Conflict'),{uncertain:false});});
    await assert.rejects(client.save({revision,values:{AI_CHAT_DEFAULTS:{provider:'fixture',model:'chat-test'},AI_CHAT_LIMITS:budget,AI_CHAT_ENABLED:false}},true,budget));
    assert.equal(calls,1);assert.equal(client.pending(),null);
});
test('simultaneous settings commands cannot race or replace the pending operation',async()=>{
    let release;const client=fixture(()=>new Promise(resolve=>{release=resolve;}));
    const first=client.save({revision,values:{AI_CHAT_DEFAULTS:{provider:'fixture',model:'chat-test'},AI_CHAT_LIMITS:budget,AI_CHAT_ENABLED:false}},true,budget);
    await assert.rejects(client.save({revision,values:{AI_CHAT_DEFAULTS:{provider:'fixture',model:'chat-test'},AI_CHAT_LIMITS:budget,AI_CHAT_ENABLED:false}},false,budget));
    release({revision,values:{AI_CHAT_DEFAULTS:{provider:'fixture',model:'chat-test'},AI_CHAT_LIMITS:budget,AI_CHAT_ENABLED:true}});await first;
});
