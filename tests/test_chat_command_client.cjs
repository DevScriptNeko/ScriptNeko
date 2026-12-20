const {test}=require('node:test');const assert=require('node:assert/strict');
const {createClient}=require('../static/chat-command-client.js');
const scope=['installation','1'],project='a'.repeat(32),other='b'.repeat(32),base=`/api/v1/projects/${project}/chat`;
function disk(){const map=new Map();return {getItem:k=>map.get(k)??null,setItem:(k,v)=>map.set(k,v)};}
function client(request,storage=disk(),owner=scope){return createClient({request,storage,key:'chat',scope:owner,id:()=> 'original-operation'});}
const variants=[
    {key:'user:2',path:base+'/users/2/messages',method:'POST',body:{body:'Original message'}},
    {key:'group:3',path:base+'/groups/3/messages',method:'POST',body:{body:'Original message'}},
    {key:'create-group:'+project,path:base+'/groups',method:'POST',body:{name:'Original group',member_ids:[2,3]}},
    {key:'manage-group:3',path:base+'/groups/3',method:'PATCH',body:{name:'Original group',member_ids:[2,3],expected_revision:4}},
    {key:'manage-group:3',path:base+'/groups/3',method:'DELETE',body:{expected_revision:4}}
];
function run(c,v){return c.run(v.key,v.path,v.method,v.body);}
function receipt(path,json){return path.endsWith('/messages')?{success:true,operation_id:json.operation_id,message:{id:4,from_user_id:1,body:json.body.trim(),...(path.includes('/users/')?{to_user_id:2}:{group_id:3})}}:{success:true,operation_id:json.operation_id,group_id:3};}
for(const v of variants)test(`${v.key} ${v.method} persists before transport and resumes the original intent after reload`,async()=>{
    const data=disk(),sent=[];let release;
    const c=client((path,{method,json})=>{
        const saved=JSON.parse(data.getItem('chat'));assert.deepEqual(saved.scope,scope);assert.equal(saved.version,1);
        assert.deepEqual(saved.records[v.key],{path,method,body:json});sent.push({path,method,json});return new Promise(r=>release=r);
    },data);
    const first=run(c,v);assert.equal(await run(c,v),null);assert.equal(c.discard(v.key).code,'pending_command');release({success:false,uncertain:true});await first;
    const restored=client(async(path,{method,json})=>{sent.push({path,method,json});return receipt(path,json);},data);
    assert.equal(restored.commands.get(v.key).pending,false);
    await run(restored,{...v,path:v.path.replace(project,other),body:{...v.body,body:'New text',name:'New group'}});
    assert.equal(sent.length,2);assert.deepEqual(sent[1],sent[0]);assert.equal(restored.commands.get(v.key),undefined);
});
for(const v of variants)test(`${v.key} ${v.method} blocks transport on quota failure and retains one operation ID`,async()=>{
    const data=disk();let broken=true,calls=0;
    const storage={getItem:data.getItem,setItem:(...args)=>{if(broken)throw Error('Quota');data.setItem(...args);}};
    const c=client(async(path,{json})=>{calls++;return receipt(path,json);},storage);
    assert.equal((await run(c,v)).code,'draft_storage');assert.equal(calls,0);assert.equal(c.commands.get(v.key).body.operation_id,'original-operation');
    broken=false;assert.equal((await run(c,{...v,body:{name:'Other',body:'Other'}})).success,true);assert.equal(calls,1);
});
for(const defect of ['json','version','installation','account','path','slot','operation','extra','members','revision','text'])test(`invalid chat ${defect} record is preserved and never sent`,async()=>{
    const v=defect==='members'||defect==='revision'?variants[3]:variants[0],command={path:v.path,method:v.method,body:{...v.body,operation_id:'original-operation'}};
    const saved={version:1,scope,records:{[v.key]:command}};
    if(defect==='version')saved.version=2;
    if(defect==='installation')saved.scope=['other','1'];
    if(defect==='account')saved.scope=['installation','2'];
    if(defect==='path')command.path=base+'/users/7/messages';
    if(defect==='slot')saved.records['user:8']=command;
    if(defect==='operation')delete command.body.operation_id;
    if(defect==='extra')command.body.project_id=project;
    if(defect==='members')command.body.member_ids=[1,'2'];
    if(defect==='revision')command.body.expected_revision=-1;
    if(defect==='text')command.body.body=123;
    const raw=defect==='json'?'{broken':JSON.stringify(saved),data=disk();data.setItem('chat',raw);
    let calls=0;const c=client(()=>{calls++;},data);assert.equal((await run(c,variants[0])).success,false);
    assert.equal(calls,0);assert.equal(data.getItem('chat'),raw);
});
test('read error, missing account scope and concurrent record change block transport',async()=>{
    let calls=0;const request=()=>{calls++;};
    const c=client(request,{getItem:()=>{throw Error('Read');},setItem:()=>assert.fail()});assert.equal((await run(c,variants[0])).code,'draft_storage');
    assert.equal((await run(client(request,disk(),['installation','account','1',project]),variants[0])).code,'invalid_identity');
    const data=disk(),other=client(request,data);data.setItem('chat','Changed evidence');
    assert.equal((await run(other,variants[0])).code,'draft_changed');assert.equal(data.getItem('chat'),'Changed evidence');assert.equal(calls,0);
});
test('operation conflict and malformed receipt retain immutable intent and wrong method cannot replace it',async()=>{
    const data=disk();let calls=0;
    const c=client(async(path,{json})=>{calls++;json.body='Transport mutation';return calls===1?{success:false,code:'operation_conflict'}:{success:true,operation_id:'original-operation',message:{id:9,from_user_id:2,body:'Original message',to_user_id:2}};},data);
    await run(c,variants[0]);assert.equal(c.commands.get('user:2').body.body,'Original message');
    assert.equal((await c.run('user:2',base+'/users/2/messages','DELETE',{})).code,'pending_command');
    assert.equal((await run(c,variants[0])).uncertain,true);assert.equal(c.commands.get('user:2').body.body,'Original message');
});
test('failure to clear ACK retains durable command for receipt recovery',async()=>{
    const data=disk();let writes=0;
    const c=client(async(path,{json})=>receipt(path,json),{getItem:data.getItem,setItem:(...args)=>{if(++writes===2)throw Error('Quota after ACK');data.setItem(...args);}});
    assert.equal((await run(c,variants[0])).uncertain,true);assert.ok(c.commands.get('user:2'));
    assert.equal((await run(c,variants[0])).success,true);assert.equal(c.commands.get('user:2'),undefined);
});
test('chat Unicode limits accept complete emoji and reject excess or malformed Unicode',async()=>{
    const c=client(async(path,{json})=>receipt(path,json));
    assert.equal((await run(c,{...variants[0],body:{body:'😀'.repeat(2000)}})).success,true);
    assert.equal((await run(c,{...variants[0],body:{body:'😀'.repeat(2001)}})).code,'invalid');
    assert.equal((await run(c,{...variants[0],body:{body:'\ud800'}})).code,'invalid');
    assert.equal((await run(c,{...variants[2],body:{name:'😀'.repeat(200),member_ids:[]}})).success,true);
});
test('chat lost ACK then auth denial resumes the exact stored command after restored access',async()=>{
    const data=disk(),sent=[];let response={success:false,uncertain:true};
    const request=async(path,{json})=>{sent.push({path,json});return response || receipt(path,json);};
    await run(client(request,data),variants[0]);
    const restored=client(request,data);
    for(const status of [401,403,404,409]) {
        response={success:false,code:'http_error',status};await run(restored,variants[0]);assert.ok(restored.commands.get('user:2'));
    }
    response=null;assert.equal((await run(restored,variants[0])).success,true);
    assert.ok(sent.every(value=>JSON.stringify(value)===JSON.stringify(sent[0])));
});
test('chat rejected command can only be discarded with a successful storage write',async()=>{
    const data=disk();let broken=false;
    const c=client(async()=>({success:false,code:'conflict'}),{getItem:data.getItem,setItem:(...args)=>{if(broken)throw Error('Quota');data.setItem(...args);}});
    await run(c,variants[3]);assert.ok(c.commands.get(variants[3].key));
    broken=true;assert.equal(c.discard(variants[3].key).success,false);assert.ok(c.commands.get(variants[3].key));
    broken=false;assert.equal(c.discard(variants[3].key).success,true);assert.equal(c.commands.get(variants[3].key),undefined);
});
