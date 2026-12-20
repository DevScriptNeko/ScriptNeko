const {test}=require('node:test');
const assert=require('node:assert/strict');
const Store=require('../static/scoped-draft-store.js');
const Scope=require('../static/browser-scope.js');
const Recovery=require('../static/draft-recovery.js');
const Drafts=require('../static/edit-drafts.js');
const Reviews=require('../static/review-edit-client.js');
function storage() {
    const data=new Map();return {get length(){return data.size;},key:i=>[...data.keys()][i],
        getItem:k=>data.get(k)??null,setItem:(k,v)=>data.set(k,v)};
}
const owner=['install','account','1','project'],entry={id:1,project_id:'project',document_id:'document',revision:0};
test('installation, account, guest session and project have distinct editor namespaces',async()=>{
    const disk=storage(),open=scope=>new Drafts({storage:disk,key:Scope.key(scope,'editor-drafts',1),scope,id:()=> 'test-operation-attempt'});
    const first=open(owner);await first.save(entry,'private',async()=>({success:false,uncertain:true}));
    for (const scope of [['other','account','1','project'],['install','account','2','project'],
        ['install','guest','session','project'],['install','account','1','different']]) assert.equal(open(scope).get(1),undefined);
    assert.equal(open(owner).get(1).request.content,'private');
});
test('guest scope comes from host session identity, never a shared guest literal or display name',()=>{
    const values={'scriptneko-installation-id':'install','scriptneko-user-id':'','scriptneko-guest-id':'a'.repeat(64)};
    const document={querySelector:selector=>({content:values[selector.match(/name="([^"]+)"/)[1]]})};
    const one=Scope.editor(document,'b'.repeat(32));values['scriptneko-guest-id']='c'.repeat(64);
    assert.notDeepEqual(Scope.editor(document,'b'.repeat(32)),one);
    values['scriptneko-guest-id']='';assert.throws(()=>Scope.editor(document,'b'.repeat(32)));
});
test('different document cannot complete or rewrite an existing entry request',async()=>{
    const disk=storage(),drafts=new Drafts({storage:disk,key:'test',scope:owner,id:()=> 'test-operation-attempt'});
    await drafts.save(entry,'original',async()=>({success:false,uncertain:true}));const before=disk.getItem('test');
    const result=await drafts.save({...entry,document_id:'other'},'wrong',()=>assert.fail('wrong document'));
    assert.equal(result.code,'invalid_identity');assert.equal(disk.getItem('test'),before);
});
test('forged nested pending identity and unknown version preserve the entire original record',async()=>{
    for (const change of [saved=>{saved.version=2;},saved=>{saved.records[1].request.document_id='other';},saved=>{saved.scope[0]='other';},saved=>{saved.records[1].request.operation_id='invalid';}]) {
        const disk=storage(),options={storage:disk,key:'test',scope:owner,id:()=> 'test-operation-attempt'};
        await new Drafts(options).save(entry,'original',async()=>({success:false,uncertain:true}));
        const saved=JSON.parse(disk.getItem('test'));change(saved);const raw=JSON.stringify(saved);disk.setItem('test',raw);
        const next=new Drafts(options);const result=await next.save(entry,'typed',()=>assert.fail('unverified record'));
        assert.equal(result.success,false);assert.equal(disk.getItem('test'),raw);
    }
});
test('failed draft storage cannot send an edit; original operation persists when storage recovers',async()=>{
    const disk=storage(),write=disk.setItem;let full=true,sent=0;
    disk.setItem=(...args)=>{if(full)throw Error('quota');return write(...args);};
    const drafts=new Drafts({storage:disk,key:'test',scope:owner,id:()=> 'test-operation-attempt'});
    assert.equal((await drafts.save(entry,'text',()=>assert.fail('not persisted'))).success,false);
    const request={...drafts.get(1).request};full=false;
    await drafts.save(entry,'newer',async body=>{sent++;assert.deepEqual(body,request);return {success:false,uncertain:true};});
    assert.equal(sent,1);assert.equal(JSON.parse(disk.getItem('test')).records[1].content,'newer');
});
test('a stale session writer cannot replace drafts saved by another popup instance',()=>{
    const disk=storage(),options={storage:disk,key:'test',scope:owner,validate:Store.object};
    const one=Store.create(options),two=Store.create(options);assert.equal(one.write({text:'first'}),true);
    assert.equal(two.write({text:'stale'}),false);assert.equal(two.problem(),'draft_changed');
    assert.equal(Store.create(options).records.text,'first');
});
test('review rejects malformed pending commands without replacing evidence',async()=>{
    for(const [operationId,revision] of [['test-operation-attempt','0'],['invalid',0]]) {
        const disk=storage(),scope=['install','1'],row={project_id:'p',document_id:'d',entry_id:1,revision:0};
        const raw=JSON.stringify({version:1,scope,records:{'["p","d"]':{project_id:'p',document_id:'d',drafts:{},
            command:{operation_id:operationId,edits:[{id:1,target_text:'bad',expected_revision:revision}]}}}});
        disk.setItem('test',raw);
        const client=Reviews.createClient({storage:disk,key:'test',scope,id:()=> 'test-operation-new',request:()=>assert.fail('invalid command')});
        client.edit(row,'text');assert.equal((await client.save(row)).success,false);assert.equal(disk.getItem('test'),raw);
    }
});
test('historical recovery exposes only text, keeps evidence and does not infer destination from keys',()=>{
    const disk=storage();disk.setItem('scriptneko-drafts:1:old-folder',JSON.stringify({1:{content:'Editable',revision:3,
        request:{content:'Submitted earlier',expected_revision:2,operation_id:'old'},remote:{target:'remote',revision:4}}}));
    disk.setItem('scriptneko-review-drafts:1',JSON.stringify({'["guessed-folder/file","key"]':{target:'Review',revision:9}}));
    disk.setItem('scriptneko-review-drafts:1:v1','{bad');disk.setItem('unrelated',JSON.stringify({content:'Private',revision:0}));
    const result=Recovery.collect(disk);assert.deepEqual(result.items.map(item=>item.text),['Editable','Review']);
    assert.equal(result.failures.length,1);assert.equal(disk.length,4);
    assert.deepEqual(Object.keys(result.items[0]),['label','text']);
});
