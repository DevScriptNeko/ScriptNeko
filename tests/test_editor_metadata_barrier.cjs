'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const Drafts=require('../static/edit-drafts.js');
const Metadata=require('../static/entry-edit-client.js');
const Editing=require('../static/editor-editing.js');
const Lifetime=require('../static/editor-lifetime.js');
const scope=['installation','account','1','project'];
function fixture(changes={entry_status:'edited'}) {
    const values=new Map(),storage={getItem:key=>values.get(key)??null,setItem:(key,value)=>values.set(key,value)};
    const row={id:1,project_id:'project',document_id:'document',unit_id:'54.661',revision:3,
        source_text:'Source',target_text:'Original',entry_status:'untranslated',is_locked:0,lock_note:null};
    const server={...row},textRequests=[],toasts=[];let release,heldReceipt,sequence=0,owner;
    const drafts=new Drafts({storage,key:'drafts',scope,id:()=>`text-operation-${++sequence}`});
    const metadata=Metadata.createClient({storage,key:'metadata',scope,id:()=> 'metadata-operation-1',
        request:async(_url,{json})=>{
            assert.equal(json.expected_revision,server.revision);
            Object.assign(server,json.changes,{revision:server.revision+1});
            heldReceipt={success:true,operation_id:json.operation_id,entries:[{...server}]};
            return new Promise(resolve=>release=response=>resolve(response??heldReceipt));
        }});
    const classes=new Set(),target={value:row.target_text,classList:{contains:name=>classes.has(name),add:name=>classes.add(name),remove:name=>classes.delete(name)}};
    const elements=new Map([['tgt-ta',target]]);
    const node=()=>Object.assign(new EventTarget(),{append(){},setAttribute(){},remove(){}});
    const document={getElementById:id=>elements.get(id)||null,createElement:node};
    owner=Editing.create({document,drafts,metadata,canEdit:true,createLifetime:()=>Lifetime.create(globalThis),
        selected:()=>({...row}),findEntry:id=>id===row.id?{...row}:null,
        input:(_entry,text)=>drafts.edit(row,text),cancelAutosave(){},
        view:{input(content){if(content!==undefined)target.value=content;classes.add('dirty');},
            saved(){classes.delete('dirty');},failed(){},warnTags(){return true;}},
        save:(entry,content)=>drafts.save({...entry},content,async request=>{
            textRequests.push({...request});
            if(request.expected_revision!==server.revision)return {success:false,code:'conflict',current:{...server}};
            Object.assign(server,{target_text:request.content,revision:server.revision+1});
            return {success:true,operation_id:request.operation_id,entries:[{...server}]};
        }),
        accept:entry=>{if(entry.revision>=row.revision)Object.assign(row,entry);},
        refreshView(){target.readOnly=!!row.is_locked;},changed(){},overlayTarget:()=>null,refreshOverlay(){},
        t:key=>key,toast:message=>toasts.push(message)});
    owner.bind(row);
    const writing=owner.writeMetadata({...row},changes,changes.is_locked===undefined?'status':'lock');
    return {owner,drafts,row,server,storage,values,textRequests,toasts,writing,
        release:response=>release(response),receipt:()=>heldReceipt,
        type:text=>assert.equal(owner.prepare(row.id,text),true)};
}

test('a text flush awaits own metadata ACK, keeps newer typing and settles while suspended',async()=>{
    const f=fixture();
    try {
        const saving=f.owner.save(1,'First text');
        assert.equal(f.drafts.get(1).content,'First text'); // Public save owns content without a preceding input event.
        f.owner.remote(f.receipt().entries[0]);
        f.type('Newest text before pagehide');f.owner.capture();f.owner.suspend();
        assert.equal(f.textRequests.length,0);
        f.release();assert.equal((await f.writing).success,true);assert.equal(await saving,true);
        assert.equal(f.textRequests.length,1);assert.equal(f.textRequests[0].expected_revision,4);
        assert.equal(f.textRequests[0].content,'Newest text before pagehide');
        assert.equal(f.server.target_text,'Newest text before pagehide');assert.equal(f.row.revision,5);
        assert.equal(f.drafts.get(1),undefined);f.owner.resume();
    } finally {f.owner.dispose();}
});

test('a direct save replaces an older draft with its explicit content when no metadata is pending',async()=>{
    const f=fixture();
    try {
        f.release();await f.writing;f.type('Older local draft');
        assert.equal(await f.owner.save(1,'Explicit newer content'),true);
        assert.equal(f.textRequests.length,1);assert.equal(f.textRequests[0].content,'Explicit newer content');
        assert.equal(f.server.target_text,'Explicit newer content');assert.equal(f.drafts.get(1),undefined);
    } finally {f.owner.dispose();}
});

test('a queued direct save owns its explicit content before metadata capture can observe an older field',async()=>{
    const f=fixture();
    try {
        f.type('Older dirty textarea');const saving=f.owner.save(1,'Explicit newer command');
        assert.equal(f.drafts.get(1).content,'Explicit newer command');
        f.owner.remote(f.receipt().entries[0]);f.release();await f.writing;
        assert.equal(await saving,true);assert.equal(f.textRequests.length,1);
        assert.equal(f.textRequests[0].content,'Explicit newer command');assert.equal(f.server.target_text,'Explicit newer command');
    } finally {f.owner.dispose();}
});

test('an unconfirmed metadata ACK blocks the queued text and retains the exact metadata intent',async()=>{
    const f=fixture();
    try {
        f.type('Local text');const saving=f.owner.save(1,'Local text');
        f.release({success:false,uncertain:true,error:'Lost status ACK'});
        assert.equal((await f.writing).success,false);assert.equal(await saving,false);
        assert.equal(f.textRequests.length,0);assert.equal(f.server.target_text,'Original');
        assert.equal(f.drafts.get(1).content,'Local text');assert.equal(f.drafts.get(1).revision,3);
        const pending=Object.values(JSON.parse(f.storage.getItem('metadata')).records)[0];
        assert.equal(pending.expected_revision,3);assert.equal(pending.operation_id,'metadata-operation-1');
    } finally {f.owner.dispose();}
});

test('a newer foreign text remains authoritative after an older own status ACK',async()=>{
    const f=fixture();
    try {
        f.type('Local text');const saving=f.owner.save(1,'Local text');
        Object.assign(f.server,{revision:5,target_text:'Foreign revision'});f.owner.remote({...f.server});
        f.owner.suspend();f.release();await f.writing;assert.equal(await saving,false);
        assert.equal(f.textRequests.length,0);assert.equal(f.server.target_text,'Foreign revision');
        assert.equal(f.drafts.get(1).content,'Local text');assert.equal(f.drafts.get(1).revision,3);
        assert.equal(f.drafts.get(1).remote.revision,5);
    } finally {f.owner.dispose();}
});

test('a confirmed own lock preserves queued text without sending a write to the locked entry',async()=>{
    const f=fixture({is_locked:true,lock_note:'Own lock'});
    try {
        f.type('Local text');const saving=f.owner.save(1,'Local text');f.release();
        assert.equal((await f.writing).success,true);assert.equal(await saving,false);
        assert.equal(f.textRequests.length,0);assert.equal(f.server.target_text,'Original');
        assert.equal(f.row.is_locked,true);assert.equal(f.drafts.get(1).content,'Local text');
        assert.equal(f.drafts.get(1).revision,4);
    } finally {f.owner.dispose();}
});

test('draft quota failure after metadata ACK does not claim a save or send the queued text',async()=>{
    const f=fixture();
    try {
        f.type('Recoverable local text');const saving=f.owner.save(1,'Recoverable local text');
        const stored=f.storage.getItem('drafts'),write=f.storage.setItem;
        f.storage.setItem=(key,value)=>{if(key==='drafts')throw Error('Draft quota');write(key,value);};
        f.release();const result=await f.writing;
        assert.equal(result.success,false);assert.equal(result.code,'draft_storage');assert.equal(await saving,false);
        assert.equal(f.textRequests.length,0);assert.equal(f.row.entry_status,'edited');
        assert.equal(f.drafts.get(1).content,'Recoverable local text');assert.equal(f.drafts.get(1).revision,3);
        assert.equal(f.storage.getItem('drafts'),stored);assert.equal(f.drafts.durable(),false);
    } finally {f.owner.dispose();}
});
