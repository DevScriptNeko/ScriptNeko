const test = require('node:test');
const assert = require('node:assert/strict');
const {createClient, ApiError} = require('../static/api-client.js');
const Drafts = require('../static/edit-drafts.js');
const response = (data, status = 200) => new Response(JSON.stringify(data), {status, headers: {'Content-Type':'application/json', 'X-Request-ID':'server-request'}});
const client = fetch => createClient({fetch, baseUrl:'http://fixture.test/editor/Test/', csrf:()=> 'fixture-token', id:()=> 'client-request'});

test('JSON request carries CSRF, correlation and body; raw transport never leaks to other origins', async () => {
    const calls=[]; const api=client(async (...args)=>{calls.push(args);return response({success:true});});
    await api.request('/save', {json:{text:'Zażółć <tag>'}, keepalive:true});
    assert.equal(calls[0][0], 'http://fixture.test/save');
    const init=calls[0][1];
    assert.equal(init.headers.get('X-CSRF-Token'), 'fixture-token');
    assert.equal(init.headers.get('X-Request-ID'), 'client-request');
    assert.equal(init.keepalive,true); assert.equal(JSON.parse(init.body).text,'Zażółć <tag>');
    await api.raw('https://external.invalid/',{method:'POST'});
    assert.equal(calls[1][1].headers.get('X-CSRF-Token'),null);
    assert.equal(calls[1][1].headers.get('X-Request-ID'),null);
    await assert.rejects(api.request('https://external.invalid/'), e=>e.code==='invalid_origin');
    assert.equal(calls.length,2);
});

test('browser bootstrap leaves native fetch intact; only the host client adds credentials', async () => {
    const vm = require('node:vm');
    const fs = require('node:fs');
    const calls = [];
    const nativeFetch = async (...args) => { calls.push(args); return response({success:true}); };
    const window = {fetch: nativeFetch};
    const document = {querySelector: () => ({content:'host-csrf'}), addEventListener: () => {}};
    vm.runInNewContext(fs.readFileSync(require.resolve('../static/request-security.js'), 'utf8'), {
        window, document, location: new URL('http://fixture.test/'), ScriptNekoApi: {createClient}
    });
    assert.equal(window.fetch, nativeFetch);
    await window.fetch('https://external.invalid/', {method:'POST'});
    assert.equal(calls[0][1].headers, undefined);
    await window.scriptNekoApi.request('/api/v1/example', {json:{}});
    assert.equal(calls[1][1].headers.get('X-CSRF-Token'), 'host-csrf');
    assert.ok(calls[1][1].headers.get('X-Request-ID'));
});

test('conflicts preserve current revision and safe error metadata', async () => {
    const current={id:1,revision:4,target_text:'remote'};
    const api=client(async()=>response({success:false,code:'conflict',error:'Changed',current},409));
    await assert.rejects(api.request('/save',{json:{}}), e=>e instanceof ApiError && e.current.revision===4 && e.status===409 && e.requestId==='server-request');
    const result=await api.result('/save',{json:{}});
    assert.deepEqual(result.current,current); assert.equal(result.uncertain,false);
});

test('timeout covers the response body and never retries; abort is distinguishable', async () => {
    let calls=0;
    const api=client(async (_url,{signal})=>{
        calls++;
        return {ok:true,status:200,headers:new Headers({'Content-Type':'application/json'}),json:()=>new Promise((_,reject)=>{
            signal.addEventListener('abort',()=>reject(new Error('aborted')),{once:true});
        })};
    });
    assert.equal((await api.result('/slow',{timeoutMs:10})).code,'timeout');
    const controller=new AbortController();
    const pending=api.result('/slow',{signal:controller.signal}); controller.abort();
    assert.equal((await pending).code,'aborted'); assert.equal(calls,2);
});

test('invalid JSON, HTML and 5xx keep uncertain save receipts across reload', async () => {
    for (const transport of [async()=>{throw Error('private network details');}, async()=>new Response('<html>Login</html>'),
        async()=>new Response('{',{headers:{'Content-Type':'application/json'}}),async()=>response({success:false,error:'Unavailable'},503)]) {
        const api=client(transport); const values=new Map();
        const storage={getItem:k=>values.get(k),setItem:(k,v)=>values.set(k,v)};
        const drafts=new Drafts({storage,key:'test',scope:['installation','1','project'],id:()=> 'original-operation'});
        const entry={id:1,revision:3,project_id:'project',document_id:'document'};
        const failed=await drafts.save(entry,'first', body=>api.result('/save',{json:body}));
        assert.equal(failed.uncertain,true); assert.ok(!failed.error.includes('private'));
        const restored=new Drafts({storage,key:'test',scope:['installation','1','project'],id:()=> assert.fail('must reuse receipt')});
        await restored.save(entry,'new text',async body=>{
            assert.equal(body.operation_id,'original-operation'); assert.equal(body.content,'first');
            return {success:true,operation_id:body.operation_id,entries:[{id:1,project_id:body.project_id,document_id:body.document_id,revision:4,target_text:'first'}]};
        });
        assert.equal(restored.get(1).content,'new text');
    }
});

test('raw adapter preserves Request method, body, headers and signal', async () => {
    const controller=new AbortController(); let sent;
    const api=client(async(input,init)=>{sent=new Request(input,init);return response({success:true});});
    await api.raw(new Request('http://fixture.test/upload',{method:'POST',headers:{'X-Custom':'value'},body:'raw',signal:controller.signal}));
    assert.equal(sent.method,'POST');assert.equal(await sent.text(),'raw');
    assert.equal(sent.headers.get('X-Custom'),'value');assert.equal(sent.headers.get('X-CSRF-Token'),'fixture-token');
    controller.abort();assert.equal(sent.signal.aborted,true);
});


test('empty response is explicit, keeps CSRF, and does not accept malformed success', async () => {
    let sent;
    const api=client(async (_url,init)=>{sent=init;return new Response(null,{status:204});});
    assert.equal(await api.request('/members/2',{method:'PUT',responseType:'empty'}),null);
    assert.equal(sent.headers.get('X-CSRF-Token'),'fixture-token');
    await assert.rejects(api.request('/members/2'),e=>e.code==='invalid_response');
    for (const reply of [response({success:true}),new Response('<html>')]) {
        await assert.rejects(client(async()=>reply).request('/members/2',{method:'DELETE',responseType:'empty'}),e=>e.code==='invalid_response');
    }
    await assert.rejects(client(async()=>response({error:'Denied'},403)).request('/members/2',{method:'PUT',responseType:'empty'}),e=>e.status===403 && e.message==='Denied' && !e.uncertain);
});
