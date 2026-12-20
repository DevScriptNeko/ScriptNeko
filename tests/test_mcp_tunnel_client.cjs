'use strict';
const {test}=require('node:test'),assert=require('node:assert/strict');
const {createClient}=require('../static/mcp-tunnel-client.js');
const url='https://fixture-tunnel.trycloudflare.com';
const record=(extra={})=>({id:'cloudflare_quick_tunnel',enabled:true,error:null,actions:[{id:'start',scope:'global'},{id:'status',scope:'global'}],...extra});
const catalog=plugins=>({success:true,plugins});
const ack=(status='stopped',origin=null)=>({success:true,result:{status,url:origin,error:null}});
function fixture({plugins=[record()],response=ack(),start=ack('starting')}={}){
    const calls=[];let current=response;
    const client=createClient({request:async(path,options)=>{
        calls.push([path,options]);if(path==='/api/v1/settings/plugins')return catalog(plugins);
        if(path.endsWith('/start')){if(start instanceof Error)throw start;return start;}
        return current;
    }});
    return{client,calls,plugins,set:value=>{current=value;}};
}
test('only active Quick Tunnel enables address generation; Turnstile and invalid catalogs do not',async()=>{
    for(const plugins of [[],[record({enabled:false})],[record({error:'Broken'})],[record({id:'cloudflare_turnstile'})],[record({actions:[{id:'start',scope:'project'},{id:'status',scope:'global'}]})]]){
        const{client,calls}=fixture({plugins});assert.equal(await client.available(),false);await assert.rejects(client.start(),{code:'plugin_unavailable'});assert.ok(calls.every(([path])=>path==='/api/v1/settings/plugins'));
    }
    for(const value of [{},null,{success:false,plugins:[]}])await assert.rejects(createClient({request:async()=>value}).available(),{code:'invalid_acknowledgement'});
});
test('a currently running or starting host tunnel is reused without a start command',async()=>{
    for(const response of [ack('running',url),ack('starting')]){const{client,calls}=fixture({response});assert.deepEqual(await client.start(),response.result);assert.equal(calls.filter(([path])=>path.endsWith('/start')).length,0);}
});
test('starting is coalesced and uses only canonical host actions with an empty payload',async()=>{
    const{client,calls}=fixture();const first=client.start(),second=client.start();assert.equal(first,second);await first;
    assert.equal(calls.filter(([path])=>path.endsWith('/start')).length,1);
    for(const[path,options]of calls.filter(([path])=>path.includes('/actions/'))){assert.ok(['/status','/start'].some(suffix=>path.endsWith(suffix)));assert.deepEqual(options.json,{payload:{}});assert.equal(options.method,'POST');}
    assert.ok(!calls.some(([path])=>path.includes('/stop')||path==='/api/v1/settings/global'));
});
test('an unknown start is reconciled through status, never silently repeated',async()=>{
    const{client,calls,set}=fixture({start:Object.assign(new Error('Connection lost'),{uncertain:true})});
    await assert.rejects(client.start(),{uncertain:true});assert.equal(calls.filter(([path])=>path.endsWith('/start')).length,1);
    set(ack('running',url));assert.equal((await client.start()).url,url);assert.equal(calls.filter(([path])=>path.endsWith('/start')).length,1);
});
test('use rechecks the current plugin and fresh status without changing MCP configuration',async()=>{
    const{client,calls,plugins,set}=fixture({response:ack('running',url)});assert.equal(await client.use(),url);
    set(ack('running','https://changed-tunnel.trycloudflare.com'));assert.equal(await client.use(),'https://changed-tunnel.trycloudflare.com');
    plugins[0].enabled=false;await assert.rejects(client.use(),{code:'plugin_unavailable'});assert.ok(!calls.some(([path])=>path==='/api/v1/settings/global'));
});
test('use rejects a stopped, pending or errored tunnel',async()=>{
    for(const status of ['stopped','starting','error'])await assert.rejects(fixture({response:ack(status)}).client.use(),{code:'tunnel_not_running'});
});
test('only an exact lowercase Cloudflare HTTPS origin can populate MCP',async()=>{
    for(const origin of ['http://fixture.trycloudflare.com','https://fixture.trycloudflare.com/','https://fixture.trycloudflare.com/mcp','https://fixture.trycloudflare.com?x=1','https://fixture.trycloudflare.com#x','https://fixture.trycloudflare.com:443','https://a:pass@fixture.trycloudflare.com','https://fixture.trycloudflare.com.evil.test','https://fixture.evil.trycloudflare.com','https://-fixture.trycloudflare.com','https://fixture-.trycloudflare.com','https://FIXTURE.trycloudflare.com','https://127.0.0.1'])await assert.rejects(fixture({response:ack('running',origin)}).client.use(),{code:'invalid_acknowledgement'});
});
test('unverifiable status acknowledgements are retained as uncertain outcomes',async()=>{
    for(const response of [null,{},ack('running'),ack('stopped',url),{success:true,result:{status:['starting'],url:null,error:null}},{success:true,result:{status:'starting',url:null,error:null,extra:true}},{...ack(),success:false}])await assert.rejects(fixture({response}).client.status(),{code:'invalid_acknowledgement',uncertain:true});
});
test('server permission loss propagates before any start command',async()=>{
    const calls=[],error=Object.assign(new Error('Access revoked'),{status:403});
    const client=createClient({request:async(path)=>{calls.push(path);if(path==='/api/v1/settings/plugins')return catalog([record()]);throw error;}});
    await assert.rejects(client.start(),{status:403});assert.equal(calls.filter(path=>path.endsWith('/start')).length,0);
});
