'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createClient}=require('../static/project-link-client.js');
const id='a'.repeat(32), revision='b'.repeat(64), token='X'.repeat(43);
const state={success:true,project_id:id,enabled:false,expires_at:null,revision};
const created={...state,enabled:true,expires_at:'2099-01-01T00:00:00Z',token,entry_path:'/editor/Some%20project/access?project_id='+id};
const client=(request=async()=>state)=>createClient({request,origin:'http://127.0.0.1:20134',t:key=>key});
test('link token stays in the fragment and public origins require HTTPS',()=>{
    const links=client(), url=links.url(created);
    assert.equal(new URL(url).searchParams.get('project_id'),id);
    assert.equal(new URL(url).hash,'#token='+token);
    assert.equal(links.url(created,'https://public.example'),url.replace('http://127.0.0.1:20134','https://public.example'));
    for(const origin of ['http://192.168.1.2:20134','http://public.example','javascript:alert(1)','https://user:pass@public.example','https://public.example/elsewhere']) {
        assert.throws(()=>links.url(created,origin));
    }
});
test('malformed or cross-project entry paths never become shareable links',()=>{
    const links=client();
    for(const patch of [{token:'x'},{entry_path:'//evil.example/access?project_id='+id},
        {entry_path:'/editor/Some/access?project_id='+'c'.repeat(32)},
        {entry_path:'/editor/Some/access?project_id='+id+'&redirect=evil'},
        {entry_path:'/editor/Some/access?project_id='+id+'#secret'},
        {entry_path:'/editor/../../access?project_id='+id}]) assert.throws(()=>links.url({...created,...patch}));
});
test('strict acknowledgements reject leaked credentials, wrong identity and expired creation',async()=>{
    for(const response of [{...state,token},{...state,project_id:'c'.repeat(32)},{...state,expires_at:'invalid'},{...state,revision:''}]) {
        await assert.rejects(client(async()=>response).read(id),error=>error.code==='invalid_acknowledgement');
    }
    await assert.rejects(client(async()=>({...created,expires_at:'2000-01-01T00:00:00Z'})).create(id,revision,30));
});
test('mutation sends only the explicit CAS payload, once; reads never recover a secret',async()=>{
    const calls=[];
    const links=client(async(path,options)=>{calls.push({path,options});return options?.method==='POST'?created:state;});
    assert.deepEqual(await links.read(id),state);
    assert.deepEqual(await links.create(id,revision,30),created);
    assert.deepEqual(await links.revoke(id,revision),state);
    assert.deepEqual(calls.map(row=>row.options?.json),[undefined,{revision,expires_in_days:30},{revision}]);
    await assert.rejects(links.create(id,revision,1));assert.equal(calls.length,3);
    let attempts=0;
    await assert.rejects(client(async()=>{attempts++;throw new Error('lost ack');}).create(id,revision,7));
    assert.equal(attempts,1);
});
test('Cloudflare accepts only a confirmed HTTPS Quick Tunnel origin',async()=>{
    const state={status:'running',url:'https://sample-tunnel.trycloudflare.com',error:null};
    assert.deepEqual(await client(async()=>({success:true,result:state})).startTunnel(),state);
    for(const url of ['https://evil.example','https://example.trycloudflare.com.evil.example','https://example.trycloudflare.com/path','https://example.trycloudflare.com#secret','http://example.trycloudflare.com','https://example.trycloudflare.com:444']) {
        await assert.rejects(client(async()=>({success:true,result:{...state,url}})).statusTunnel());
    }
});
test('a rejected insecure transport retains its API code and gets a localized message',async()=>{
    await assert.rejects(client(async()=>{throw Object.assign(new Error('HTTPS required'),{code:'secure_transport_required',status:403});}).create(id,revision,30),
        error=>error.code==='secure_transport_required'&&error.status===403&&error.message==='v3.sharing.insecureOrigin');
});
