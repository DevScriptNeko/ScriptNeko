const test = require('node:test');
const assert = require('node:assert/strict');
const Drafts = require('../static/edit-drafts.js');
const scope=['installation','account','1','project'];
const receipt=(request,revision=request.expected_revision+1)=>({success:true,operation_id:request.operation_id,
    entries:[{project_id:request.project_id,document_id:request.document_id,id:request.id,revision,target_text:request.content}]});
function fixture() {
    const values = new Map();
    const storage = {getItem: k => values.get(k) ?? null, setItem: (k,v) => values.set(k,v)};
    let sequence = 0;
    return {storage, drafts: new Drafts({storage,key:'drafts',scope,id:() => `draft-operation-${++sequence}`})};
}

test('only the matching validator rejection frees a command, keeping corrected typing across reload',async()=>{
    const {storage,drafts}=fixture(), entry={id:1,project_id:'project',document_id:'document',revision:2};
    const requests=[];
    for (const rejection of [undefined,'a-different-command',true]) {
        const result=await drafts.save(entry,requests.length?'Hej {name}':'Hej',async request=>{
            requests.push(request);
            return {success:false,code:'invalid',rejected_operation_id:rejection===true?request.operation_id:rejection};
        });
        assert.equal(!!result.uncertain,rejection!==true);
        assert.deepEqual(requests.at(-1),requests[0]);
    }
    const restored=new Drafts({scope,storage,key:'drafts',id:()=> 'corrected-command'});
    assert.equal(restored.get(1).content,'Hej {name}');
    await restored.save(entry,restored.get(1).content,async request=>{
        assert.notEqual(request.operation_id,requests[0].operation_id);
        assert.equal(request.content,'Hej {name}');
        return receipt(request);
    });
    assert.equal(restored.get(1),undefined);
});

test('standalone recovery preserves the exact pending request across popup close without replacing parent drafts',async()=>{
    const parent=fixture().storage, own=fixture().storage;
    const opener={closed:false,location:{origin:'https://fixture.invalid'},sessionStorage:parent};
    const window={location:opener.location,opener,sessionStorage:own};
    parent.setItem('drafts','{"1":{"content":"Parent independent draft","revision":2}}');
    const drafts=new Drafts({storage:Drafts.storageForWindow(window,true),key:'drafts',scope,id:()=> 'original-operation'});
    await drafts.save({project_id:'project',document_id:'document',id:1,revision:2,project_id:'project',document_id:'document'},'Popup draft',
        async()=>({success:false,uncertain:true}));
    const request=drafts.get(1).request;
    const reopened={...window,sessionStorage:fixture().storage};
    const recovered=new Drafts({storage:Drafts.storageForWindow(reopened,true),key:'drafts',scope,id:()=>assert.fail('Do not replace operation')});
    assert.deepEqual(recovered.get(1).request,request);
    await recovered.save({project_id:'project',document_id:'document',id:1,revision:2},'Popup draft',async body=>{
        assert.deepEqual(body,request);return receipt(body);
    });
    assert.equal(new Drafts({storage:Drafts.storageForWindow(reopened,true),key:'drafts',scope}).get(1),undefined);
    assert.equal(JSON.parse(parent.getItem('drafts'))[1].content,'Parent independent draft');
});

test('standalone storage selects one authority and isolates parents, accounts and projects',()=>{
    const first=fixture().storage,second=fixture().storage,own=fixture().storage;
    own.setItem('old','legacy popup state');
    const host=sessionStorage=>({closed:false,location:{origin:'https://fixture.invalid'},sessionStorage});
    const one={location:host(first).location,sessionStorage:own,opener:host(first)};
    const two={...one,sessionStorage:fixture().storage,opener:host(second)};
    const storage=Drafts.storageForWindow(one,true);
    assert.equal(storage.getItem('old'),null); // parent is the single recovery authority
    storage.setItem('user-1:project-1','retained');
    assert.equal(Drafts.storageForWindow(two,true).getItem('user-1:project-1'),null);
    assert.equal(storage.getItem('user-2:project-1'),null);
    assert.equal(storage.getItem('user-1:project-2'),null);
    assert.equal(Drafts.storageForWindow(one,false),own);
});

test('closed, foreign or blocked opener falls back to the popup session without breaking edits',()=>{
    const own=fixture().storage;
    const window={location:{origin:'https://fixture.invalid'},sessionStorage:own,
        opener:{closed:false,location:{origin:'https://other.invalid'},get sessionStorage(){assert.fail('Foreign access');}}};
    const storage=Drafts.storageForWindow(window,true);
    storage.setItem('key','own');assert.equal(storage.getItem('key'),'own');
    window.opener={closed:true};storage.setItem('key','closed');assert.equal(storage.getItem('key'),'closed');
    Object.defineProperty(window,'opener',{get(){throw Error('Blocked');}});
    storage.setItem('key','blocked');assert.equal(storage.getItem('key'),'blocked');
});

test('a detached standalone popup never adopts its cloned parent editor namespace',()=>{
    const own=fixture().storage;own.setItem('drafts','cloned parent draft');
    const storage=Drafts.storageForWindow({sessionStorage:own,opener:null},true);
    assert.equal(storage.getItem('drafts'),null);
    storage.setItem('drafts','independent popup');assert.equal(own.getItem('drafts'),'cloned parent draft');
});

test('a full popup store does not prevent recovery in its parent; denied storage remains usable in memory',()=>{
    const parent=fixture().storage,origin='https://fixture.invalid';
    const window={location:{origin},sessionStorage:{getItem(){throw Error('Denied');},setItem(){throw Error('Full');}},
        opener:{closed:false,location:{origin},sessionStorage:parent}};
    const storage=Drafts.storageForWindow(window,true);
    storage.setItem('key','recoverable');assert.equal(storage.getItem('key'),'recoverable');
    window.opener=null;
    const drafts=new Drafts({storage,key:'drafts',scope});drafts.edit({project_id:'project',document_id:'document',id:1,revision:0},'In memory');
    assert.equal(drafts.get(1).content,'In memory');
});
test('a late receipt preserves text typed while the request was in flight', async () => {
    const {drafts} = fixture(); const entry = {project_id:'project',document_id:'document',id:1, revision:0}; let resolve;
    const first = drafts.save(entry, 'A', () => new Promise(r => { resolve = r; }));
    const second = drafts.save(entry, 'AB', () => assert.fail('concurrent request'));
    assert.equal(first, second);
    resolve(receipt(drafts.get(1).request)); await first;
    assert.equal(drafts.get(1).content, 'AB'); assert.equal(drafts.get(1).revision, 1);
    await drafts.save(entry, 'AB', async request => {
        assert.equal(request.expected_revision, 1);
        return receipt(request);
    });
    assert.equal(drafts.get(1), undefined);
});
test('an uncertain save retries the original request after reload', async () => {
    const {drafts, storage} = fixture(); const entry = {project_id:'project',document_id:'document',id:1,revision:3}; let sent;
    await drafts.save(entry, 'A', async request => { sent = request; throw Error('offline'); });
    const restored = new Drafts({storage,key:'drafts',scope});
    await restored.save(entry, 'AB', async request => {
        assert.deepEqual(request, sent);
        return receipt(request);
    });
    assert.equal(restored.get(1).content, 'AB');
});
test('newer remote event cannot advance the base of a local draft silently', async () => {
    const {drafts} = fixture(); const entry = {project_id:'project',document_id:'document',id:1,revision:0};
    drafts.edit(entry, 'local'); drafts.remote({project_id:'project',document_id:'document',id:1,revision:1,target_text:'remote'});
    const rejected = await drafts.save(entry, 'local', () => assert.fail('must resolve conflict'));
    assert.equal(rejected.code, 'conflict'); assert.equal(drafts.get(1).revision, 0);
    drafts.resolve(1, true);
    await drafts.save(entry, 'local', async request => {
        assert.equal(request.expected_revision, 1);
        return receipt(request);
    });
    assert.equal(drafts.get(1), undefined);
});
test('navigation and a newer event before receipt preserve the correct entry draft', async () => {
    const {drafts} = fixture(); const entry = {project_id:'project',document_id:'document',id:1,revision:0}; let resolve;
    const pending = drafts.save(entry, 'mine', () => new Promise(r => {resolve = r;}));
    drafts.edit({project_id:'project',document_id:'document',id:2,revision:8}, 'other entry');
    drafts.remote({project_id:'project',document_id:'document',id:1,revision:2,target_text:'newer'});
    resolve(receipt(drafts.get(1).request)); await pending;
    assert.equal(drafts.get(1).remote.revision, 2);
    assert.equal(drafts.get(2).content, 'other entry');
    drafts.resolve(1, false); assert.equal(drafts.get(1), undefined);
});

test('definitive conflict stops transport retries until the user resolves it', async () => {
    const {drafts}=fixture(),entry={project_id:'project',document_id:'document',id:1,revision:0};let rejected;
    await drafts.save(entry,'Local',async request=>{
        rejected=request;return {success:false,code:'conflict',current:{project_id:'project',document_id:'document',id:1,revision:1,target_text:'Remote',entry_status:'translated',is_locked:0,lock_note:null}};
    });
    const conflict=await drafts.save(entry,'New local',async()=>assert.fail('a rejected command must not be resent'));
    assert.equal(conflict.code,'conflict');assert.equal(drafts.get(1).content,'New local');
    drafts.resolve(1,true);
    await drafts.save(entry,'New local',async request=>{
        assert.notEqual(request.operation_id,rejected.operation_id);assert.equal(request.expected_revision,1);
        return receipt(request);
    });
    assert.equal(drafts.get(1),undefined);
});

test('lost ACK then authority denial and reload preserve exact edit intent until access is restored',async()=>{
    for(const code of ['unauthorized','forbidden','role_forbidden','not_found','operation_conflict','unknown']){
        const {drafts,storage}=fixture(),entry={id:1,project_id:'project',document_id:'document',revision:3};let original;
        await drafts.save(entry,'Committed intent',async request=>{original=request;throw Error('Lost ACK');});
        const denied=await drafts.save(entry,'Newer text',async request=>{assert.deepEqual(request,original);return {success:false,code,status:code==='unauthorized'?401:code==='not_found'?404:403,uncertain:false};});
        assert.equal(denied.uncertain,true);assert.deepEqual(drafts.get(1).request,original);
        const restored=new Drafts({storage,key:'drafts',scope,id:()=>assert.fail('same operation required')});
        assert.equal(restored.get(1).content,'Newer text');
        await restored.save({...entry,revision:99},'Newest text',async request=>{assert.deepEqual(request,original);return receipt(request);});
        assert.equal(restored.get(1).content,'Newest text');assert.equal(restored.get(1).revision,4);assert.equal(restored.get(1).request,undefined);
    }
});
test('malformed and foreign edit receipts never clear a pending command or apply server values',async()=>{
    for(const corrupt of [r=>{delete r.operation_id;},r=>{r.operation_id='forged-operation-id';},r=>{r.entries=[];},
        r=>{r.entries.push({...r.entries[0]});},r=>{r.entries[0].project_id='foreign';},r=>{r.entries[0].document_id='other';},
        r=>{r.entries[0].id=2;},r=>{r.entries[0].revision=12;},r=>{r.entries[0].target_text='wrong';}]){
        const {drafts,storage}=fixture(),entry={id:1,project_id:'project',document_id:'document',revision:3};let original;
        const result=await drafts.save(entry,'Exact intent',async request=>{original=request;const result=receipt(request);corrupt(result);return result;});
        assert.equal(result.uncertain,true);assert.equal(result.success,false);assert.equal(entry.revision,3);
        assert.deepEqual(drafts.get(1).request,original);
        const restored=new Drafts({storage,key:'drafts',scope,id:()=>assert.fail('same operation')});
        await restored.save(entry,'Exact intent',async request=>{assert.deepEqual(request,original);return receipt(request);});assert.equal(restored.get(1),undefined);
    }
});
test('ACK cleanup quota retains original request and newer text in memory and on disk for exact replay',async()=>{
    const {drafts,storage}=fixture(),entry={id:1,project_id:'project',document_id:'document',revision:0};let release;
    const write=storage.setItem;let failClear=true;
    storage.setItem=(key,value)=>{if(failClear&&!JSON.parse(value).records[1]?.request)throw Error('Cleanup quota');write(key,value);};
    const task=drafts.save(entry,'First',()=>new Promise(resolve=>release=resolve));const original={...drafts.get(1).request};
    drafts.edit(entry,'Newer');release(receipt(original));const result=await task;
    assert.equal(result.uncertain,true);assert.deepEqual(drafts.get(1).request,original);assert.equal(drafts.get(1).content,'Newer');assert.equal(entry.revision,0);
    const stored=JSON.parse(storage.getItem('drafts')).records[1];assert.deepEqual(stored.request,original);assert.equal(stored.content,'Newer');
    failClear=false;const restored=new Drafts({storage,key:'drafts',scope,id:()=>assert.fail('same operation')});
    await restored.save(entry,'Newer',async request=>{assert.deepEqual(request,original);return receipt(request);});
    assert.equal(restored.get(1).revision,1);assert.equal(restored.get(1).content,'Newer');assert.equal(restored.get(1).request,undefined);
});
test('only validated current conflict or locked rejection can release edit intent for explicit resolution',async()=>{
    const current={id:1,project_id:'project',document_id:'document',revision:1,target_text:'Remote',entry_status:'translated',is_locked:0,lock_note:null};
    for(const error of [{success:false,code:'conflict'},{success:false,code:'conflict',current:{...current,document_id:'other'}},
        {success:false,code:'conflict',current:{...current,revision:0}},{success:false,code:'locked',current:{...current,is_locked:0,revision:0}}]){
        const {drafts}=fixture(),entry={id:1,project_id:'project',document_id:'document',revision:0};
        const result=await drafts.save(entry,'Local',async()=>error);assert.equal(result.uncertain,true);assert.ok(drafts.get(1).request);assert.equal(drafts.resolve(1,true),undefined);
    }
    const {drafts}=fixture(),entry={id:1,project_id:'project',document_id:'document',revision:0};
    const result=await drafts.save(entry,'Local',async()=>({success:false,code:'locked',current:{...current,revision:0,is_locked:1,lock_note:'locked'}}));
    assert.equal(result.code,'locked');assert.equal(result.uncertain,undefined);assert.equal(drafts.get(1).request,undefined);assert.ok(drafts.resolve(1,true));
});
test('legal no-op edit receipt keeps the existing revision and still finalizes the operation',async()=>{
    const {drafts}=fixture(),entry={id:1,project_id:'project',document_id:'document',revision:3,target_text:'same'};
    const result=await drafts.save(entry,'same',async request=>receipt(request,3));assert.equal(result.success,true);assert.equal(entry.revision,3);assert.equal(drafts.get(1),undefined);
});

const metadataEntry=()=>({id:1,project_id:'project',document_id:'document',revision:3,
    target_text:'Original',entry_status:'untranslated',is_locked:0,lock_note:null});
const metadataReceipt=(entry,changes={entry_status:'edited'})=>({success:true,operation_id:'metadata-operation-1',
    entries:[{...entry,...changes,revision:entry.revision+1}]});

test('an own metadata ACK rebases a newer text draft and settles the same broadcast without losing content',async()=>{
    const {drafts,storage}=fixture(),entry=metadataEntry(),result=metadataReceipt(entry);
    drafts.edit(entry,'Typed while status ACK was delayed');
    drafts.remote(result.entries[0]); // The real socket broadcast can precede the HTTP ACK.
    assert.equal(drafts.get(1).revision,3);assert.ok(drafts.get(1).remote);
    assert.deepEqual(drafts.confirmMetadata(entry,result),{success:true});
    assert.equal(drafts.get(1).content,'Typed while status ACK was delayed');
    assert.equal(drafts.get(1).revision,4);assert.equal(drafts.get(1).remote,undefined);
    const reopened=new Drafts({storage,key:'drafts',scope});
    await reopened.save(result.entries[0],'Typed while status ACK was delayed',async request=>{
        assert.equal(request.expected_revision,4);return receipt(request);
    });
    assert.equal(reopened.get(1),undefined);
});

test('legal no-op metadata and own locks retain a text draft without authorizing a text write',()=>{
    for(const changes of [{entry_status:'untranslated'},{is_locked:1,lock_note:'Own lock'}]){
        const {drafts}=fixture(),entry=metadataEntry(),result=metadataReceipt(entry,changes);
        if(changes.entry_status)result.entries[0].revision=entry.revision;
        drafts.edit(entry,'Retained local text');
        assert.equal(drafts.confirmMetadata(entry,result).success,true);
        assert.equal(drafts.get(1).content,'Retained local text');
        assert.equal(drafts.get(1).revision,result.entries[0].revision);
        assert.equal(result.entries[0].is_locked,changes.is_locked||0);
    }
});

test('foreign, rejected, uncertain and unrelated metadata cannot silently advance a text draft',()=>{
    const cases=[
        (entry,result)=>{result.success=false;result.code='conflict';result.current=result.entries[0];},
        (entry,result)=>{result.success=false;result.code='locked';result.current={...entry,is_locked:1};},
        (entry,result)=>{result.uncertain=true;},
        (entry,result)=>{delete result.operation_id;},
        (entry,result)=>{result.entries[0].project_id='foreign';},
        (entry,result)=>{result.entries[0].document_id='foreign';},
        (entry,result)=>{result.entries[0].id=2;},
        (entry,result)=>{result.entries[0].target_text='Someone else changed the translation';},
        (entry,result)=>{result.entries[0].revision=entry.revision+2;},
        (entry,result,drafts)=>{drafts.remote({...result.entries[0],revision:5,target_text:'Newer remote'});},
        (entry,result,drafts)=>{drafts.remote({...result.entries[0],target_text:'Different remote text'});},
        (entry,result,drafts)=>{drafts.remote({...result.entries[0],entry_status:'approved'});},
        (entry,result,drafts)=>{drafts.edit({...entry,id:2},'Other row');entry.revision=4;}
    ];
    for(const corrupt of cases){
        const {drafts,storage}=fixture(),entry=metadataEntry(),result=metadataReceipt(entry);
        drafts.edit(entry,'Local');corrupt(entry,result,drafts);
        const prior=JSON.stringify(drafts.records),stored=storage.getItem('drafts');
        assert.equal(drafts.confirmMetadata(entry,result),null);
        assert.equal(JSON.stringify(drafts.records),prior);assert.equal(storage.getItem('drafts'),stored);
    }
});

test('an in-flight or uncertain text command prevents metadata from changing its immutable base',async()=>{
    const {drafts}=fixture(),entry=metadataEntry(),result=metadataReceipt(entry);let release;
    const saving=drafts.save(entry,'Original text intent',()=>new Promise(resolve=>release=resolve));
    const request={...drafts.get(1).request};drafts.edit(entry,'Newer text');
    assert.equal(drafts.confirmMetadata(entry,result),null);
    assert.deepEqual(drafts.get(1).request,request);
    release({success:false,uncertain:true});await saving;
    assert.equal(drafts.confirmMetadata(entry,result),null);
    assert.deepEqual(drafts.get(1).request,request);assert.equal(drafts.get(1).revision,3);
});

test('metadata rebase quota failure is atomic and never reports a durable success',()=>{
    const {drafts,storage}=fixture(),entry=metadataEntry(),result=metadataReceipt(entry);
    drafts.edit(entry,'Recoverable local');drafts.remote(result.entries[0]);
    const prior=JSON.stringify(drafts.records),stored=storage.getItem('drafts'),write=storage.setItem;
    storage.setItem=()=>{throw Error('Rebase quota');};
    const failed=drafts.confirmMetadata(entry,result);
    assert.equal(failed.success,false);assert.equal(failed.code,'draft_storage');assert.equal(drafts.durable(),false);
    assert.equal(JSON.stringify(drafts.records),prior);assert.equal(storage.getItem('drafts'),stored);
    storage.setItem=write;assert.equal(drafts.confirmMetadata(entry,result).success,true);
    assert.equal(drafts.get(1).revision,4);assert.equal(drafts.get(1).content,'Recoverable local');
});
