const {test}=require('node:test');const assert=require('node:assert/strict');
const {createClient}=require('../static/batch-edit-client.js');
const projectId='a'.repeat(32),scope=['installation','account','1',projectId];
const options={find_text:'Original',replace_with_text:'Preview',case_sensitive:false,whole_word:false,use_regex:false};
const plan={success:true,project_id:projectId,kind:'replace',count:1,edits:[{id:1,document_id:'doc',expected_revision:3,new_text:'Preview'}],preview:[]};
function receipt(json){return {success:true,count:1,operation_id:json.operation_id,entries:[{id:1,project_id:projectId,document_id:'doc',revision:4,target_text:'Preview'}]};}
function disk(){const map=new Map();return {getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v)};}
function client(request,storage=disk(),owner=scope){return createClient({request,storage,key:'batch',scope:owner,projectId,id:()=> 'original-operation'});}

test('batch shares edit receipt rules: no-op is legal and a forged revision jump retains the exact command',async()=>{
    for(const revision of [3,5]) {
        const sent=[];let valid=false;
        const c=client(async(url,{json})=>{
            if(url.endsWith('/preview'))return plan;
            sent.push(json);const result=receipt(json);if(!valid)result.entries[0].revision=revision;return result;
        });
        await c.preview('replace',options);const result=await c.apply('replace');
        if(revision===3){assert.equal(result.success,true);assert.equal(c.get('replace'),undefined);}
        else {
            assert.equal(result.uncertain,true);assert.ok(c.get('replace').command);
            valid=true;assert.equal((await c.apply('replace')).success,true);assert.deepEqual(sent[1],sent[0]);
        }
    }
});

test('pending intent survives reload, repeated clicks and attempted invalidation',async()=>{
    const storage=disk(),sent=[];let release;
    const first=client(async(url,{json})=>{sent.push({url,json});if(url.endsWith('/preview'))return plan;return new Promise(r=>release=r);},storage);
    await first.preview('replace',options);
    const applying=first.apply('replace');assert.equal(first.apply('replace'),applying);
    assert.equal(first.discard('replace').code,'pending_command');
    first.invalidate('replace');assert.equal((await first.preview('replace',options)).code,'pending_command');
    release({success:false,uncertain:true});await applying;
    const restored=client(async(url,{json})=>{sent.push({url,json});return receipt(json);},storage);
    assert.equal(restored.get('replace').options.find_text,'Original');
    await restored.apply('replace');assert.deepEqual(sent[2],sent[1]);assert.equal(restored.get('replace'),undefined);
});
test('late preview cannot restore a plan after options or modal changed',async()=>{
    let release;const c=client(()=>new Promise(r=>release=r));
    const pending=c.preview('replace',options);c.invalidate('replace');release(plan);
    assert.equal((await pending).code,'stale');assert.equal(c.get('replace'),undefined);
    assert.equal((await c.apply('replace')).code,'no_plan');
});
test('rejections retain intent until an explicit durable discard permits a new preview',async()=>{
    for(const result of [{success:false,code:'conflict'},{success:false,code:'operation_conflict'},{success:false,code:'unavailable',uncertain:true}]){
        const c=client(async url=>url.endsWith('/preview')?{...plan,kind:'copy-source'}:result);
        await c.preview('copy-source',{only_empty:true});await c.apply('copy-source');
        assert.ok(c.get('copy-source'));assert.equal(c.discard('copy-source').success,true);assert.equal(c.get('copy-source'),undefined);
    }
});
test('quota failure blocks transport; recovery retries the retained exact intent',async()=>{
    const data=disk(),sent=[];let broken=true;
    const storage={getItem:data.getItem,setItem:(...args)=>{if(broken)throw new Error('Quota');data.setItem(...args);}};
    const c=client(async(url,{json})=>{if(url.endsWith('/preview'))return {...plan,preview:[{file_key:'file',unit_id:'unit',is_locked:false,old_text:'x'.repeat(1000),new_text:'y'.repeat(1000)}]};sent.push(json);return receipt(json);},storage);
    await c.preview('replace',options);
    assert.equal((await c.apply('replace')).code,'draft_storage');assert.equal(sent.length,0);
    assert.equal(c.get('replace').command.operation_id,'original-operation');
    broken=false;assert.equal((await c.apply('replace')).success,true);assert.equal(sent.length,1);
    assert.equal(sent[0].operation_id,'original-operation');assert.equal(c.durable(),true);
});
test('persisted command is complete, scoped and contains only one full edit plan',async()=>{
    const data=disk();const c=client(async url=>url.endsWith('/preview')?{...plan,preview:[{file_key:'file',unit_id:'unit',is_locked:false,old_text:'x'.repeat(1000),new_text:'y'.repeat(1000)}]}:{success:false,uncertain:true},data);
    await c.preview('replace',options);await c.apply('replace');
    const saved=JSON.parse(data.getItem('batch')),stored=saved.records.replace;
    assert.deepEqual(saved.scope,scope);assert.equal(saved.version,1);assert.equal(stored.plan,undefined);
    assert.equal(stored.preview[0].old_text.length,160);assert.equal(stored.command.edits[0].new_text,'Preview');
});
for(const defect of ['json','version','owner','kind','operation','document','revision','text','extra','duplicate','options'])test(`invalid ${defect} record is preserved and blocks every batch transport`,async()=>{
    const data=disk();const saved={version:1,scope,records:{replace:{options,command:{edits:structuredClone(plan.edits),operation_id:'original-operation'},preview:[]}}};
    if(defect==='version')saved.version=2;
    if(defect==='owner')saved.scope=['other','account','1',projectId];
    if(defect==='kind')saved.records.other=saved.records.replace;
    if(defect==='operation')delete saved.records.replace.command.operation_id;
    if(defect==='document')saved.records.replace.command.edits[0].document_id=null;
    if(defect==='revision')saved.records.replace.command.edits[0].expected_revision=-1;
    if(defect==='text')saved.records.replace.command.edits[0].new_text=123;
    if(defect==='extra')saved.records.replace.command.edits[0].project_id=projectId;
    if(defect==='duplicate')saved.records.replace.command.edits.push(saved.records.replace.command.edits[0]);
    if(defect==='options')saved.records.replace.options={...options,case_sensitive:'false'};
    const raw=defect==='json'?'{broken':JSON.stringify(saved);data.setItem('batch',raw);
    let requests=0;const c=client(()=>{requests++;},data);
    assert.equal((await c.preview('replace',options)).success,false);assert.equal((await c.apply('replace')).success,false);
    assert.equal(requests,0);assert.equal(data.getItem('batch'),raw);
});
test('read failure, missing owner and changed record block transport',async()=>{
    let requests=0;const request=()=>{requests++;return plan;};
    const broken=client(request,{getItem:()=>{throw Error('Read');},setItem:()=>assert.fail()});
    assert.equal((await broken.preview('replace',options)).success,false);
    const missing=client(request,disk(),null);assert.equal((await missing.preview('replace',options)).code,'invalid_identity');
    const data=disk(),c=client(request,data);await c.preview('replace',options);data.setItem('batch','foreign changed value');
    assert.equal((await c.apply('replace')).code,'draft_changed');assert.equal(requests,1);assert.equal(data.getItem('batch'),'foreign changed value');
});
test('transport mutation and malformed ACK do not change or clear the durable intent',async()=>{
    const data=disk();let calls=0;
    const c=client(async(url,{json})=>{if(url.endsWith('/preview'))return plan;calls++;json.edits[0].new_text='Mutated';return {success:true};},data);
    await c.preview('replace',options);await c.apply('replace');
    assert.equal(c.get('replace').command.edits[0].new_text,'Preview');assert.equal(JSON.parse(data.getItem('batch')).records.replace.command.edits[0].new_text,'Preview');
    assert.equal((await c.apply('replace')).uncertain,true);assert.equal(calls,2);
});
test('failure clearing an ACK keeps the command for exact receipt recovery',async()=>{
    const data=disk();let writes=0;const storage={getItem:data.getItem,setItem:(...args)=>{if(++writes===2)throw Error('Quota after ACK');data.setItem(...args);}};
    const c=client(async(url,{json})=>url.endsWith('/preview')?plan:receipt(json),storage);
    await c.preview('replace',options);assert.equal((await c.apply('replace')).uncertain,true);
    assert.ok(c.get('replace').command);assert.equal((await c.apply('replace')).success,true);
});
test('foreign preview project or kind cannot produce an apply command',async()=>{
    for(const wrong of [{project_id:'b'.repeat(32)},{kind:'copy-source'}]) {
        let calls=0;const c=client(()=>{calls++;return {...plan,...wrong};});
        assert.equal((await c.preview('replace',options)).code,'invalid_plan');
        assert.equal((await c.apply('replace')).code,'no_plan');assert.equal(calls,1);
    }
});
test('Unicode limits count code points and reject lone surrogate payloads',async()=>{
    const unicodePlan={...plan,edits:[{...plan.edits[0],new_text:'😀'.repeat(1000000),document_id:'😀'.repeat(128)}]};
    const c=client(async()=>unicodePlan);
    assert.equal((await c.preview('replace',{...options,find_text:'😀'.repeat(2000),replace_with_text:'😀'.repeat(10000)})).success,true);
    assert.equal((await c.preview('replace',{...options,find_text:'😀'.repeat(2001)})).code,'invalid');
    const invalid=client(async()=>({...plan,edits:[{...plan.edits[0],new_text:'\ud800'}]}));
    assert.equal((await invalid.preview('replace',options)).code,'invalid_plan');
});
test('lost ACK then access denial preserves the command until access restores exact receipt replay',async()=>{
    const data=disk(),sent=[];let response={success:false,uncertain:true};
    const request=async(url,{json})=>{if(url.endsWith('/preview'))return plan;sent.push(json);return response || receipt(json);};
    const c=client(request,data);await c.preview('replace',options);await c.apply('replace');
    const restored=client(request,data);
    for(const status of [401,403,404,409]) {
        response={success:false,code:'http_error',status};assert.equal((await restored.apply('replace')).success,false);assert.ok(restored.get('replace'));
    }
    response=null;assert.equal((await restored.apply('replace')).success,true);
    assert.ok(sent.every(body=>JSON.stringify(body)===JSON.stringify(sent[0])));
});
test('preview truncation keeps complete Unicode code points and remains readable after reload',async()=>{
    const data=disk(),row={file_key:'file',unit_id:'unit',is_locked:false,old_text:'x'.repeat(159)+'😀tail',new_text:'y'.repeat(159)+'😀tail'};
    const c=client(async()=>({...plan,preview:[row]}),data);await c.preview('replace',options);await c.apply('replace');
    const stored=JSON.parse(data.getItem('batch')).records.replace.preview[0];
    assert.equal(stored.old_text,'x'.repeat(159)+'😀');assert.equal(stored.new_text,'y'.repeat(159)+'😀');
    assert.ok(client(async()=>({success:false,uncertain:true}),data).get('replace'));
});
test('failed local discard does not clear a batch command',async()=>{
    const data=disk();let broken=false;
    const c=client(async url=>url.endsWith('/preview')?plan:{success:false,code:'conflict'},
        {getItem:data.getItem,setItem:(...args)=>{if(broken)throw Error('Quota');data.setItem(...args);}});
    await c.preview('replace',options);await c.apply('replace');broken=true;
    assert.equal(c.discard('replace').success,false);assert.ok(c.get('replace').command);
    broken=false;assert.equal(c.discard('replace').success,true);assert.equal(c.get('replace'),undefined);
});
