const {test}=require('node:test');
const assert=require('node:assert/strict');
const StorageLock=require('../static/browser-storage-lock.js');
const Notes=require('../static/personal-note-store.js');
const Reads=require('../static/comment-read-store.js');
const Wizard=require('../static/wizard-drafts.js');
const scope=['installation','account','1','project'];

function manager() {
    let flight=Promise.resolve();
    return {request(name, action) {
        const current=flight.catch(()=>{}).then(()=>action({name,mode:'exclusive'}));
        flight=current;return current;
    }};
}
function disk() {
    const data=new Map();
    return {getItem:key=>data.get(key)??null,setItem:(key,value)=>data.set(key,value),removeItem:key=>data.delete(key)};
}
function snapshots() {
    const data=new Map();
    return {read:key=>data.get(key)??null, tab() {
        let snapshot, changed=new Map();
        const get=()=>snapshot??=new Map(data);
        return {storage:{getItem:key=>get().get(key)??null,
            setItem(key,value){get().set(key,value);changed.set(key,value);},
            removeItem(key){get().delete(key);changed.set(key,null);}},
            async checkpoint() {
                for(const [key,value] of changed)value===null?data.delete(key):data.set(key,value);
                changed=new Map();snapshot=undefined;
            }};
    }};
}

test('the lock holds through both task checkpoints and preserves results and failures',async()=>{
    const events=[],locks=manager();
    const lock=StorageLock.create({request:async(name,action)=>{
        events.push('acquired');try{return await locks.request(name,action);}finally{events.push('released');}
    }},async()=>{events.push('checkpoint');});
    assert.equal(await lock('notes',()=>{events.push('write');return 7;}),7);
    assert.deepEqual(events,['acquired','checkpoint','write','checkpoint','released']);
    events.length=0;const failure=Error('quota');
    await assert.rejects(lock('notes',()=>{events.push('write');throw failure;}),error=>error===failure);
    assert.deepEqual(events,['acquired','checkpoint','write','checkpoint','released']);
    assert.equal(await lock('notes',()=>9),9);
});

test('unavailable Web Locks cannot silently become an unlocked shared writer',()=>{
    assert.equal(StorageLock.create(undefined),undefined);
});

test('a locked note is published before another tab checks its cached storage snapshot',async()=>{
    const shared=snapshots(),locks=manager(),a=shared.tab(),b=shared.tab();
    const make=tab=>Notes.create({storage:tab.storage,journal:disk(),scope,key:'notes',lock:StorageLock.create(locks,tab.checkpoint)});
    const first=make(a),second=make(b);first.load();second.load();first.stage('A');second.stage('B');
    const results=await Promise.allSettled([first.save(),second.save()]);
    assert.equal(results[0].status,'fulfilled');assert.equal(results[1].reason.noteCode,'changed');
    assert.equal(JSON.parse(shared.read('notes')).content,'A');assert.equal(second.text(),'B');assert.equal(second.dirty(),true);
    await second.save(true);assert.equal(JSON.parse(shared.read('notes')).content,'B');
});

test('a delayed smaller read acknowledgement cannot replace a larger tab snapshot',async()=>{
    const shared=snapshots(),locks=manager(),a=shared.tab(),b=shared.tab();
    const make=tab=>Reads.create({storage:tab.storage,scope,key:'reads',lock:StorageLock.create(locks,tab.checkpoint)});
    const first=make(a),second=make(b),entry={project_id:'project',document_id:'document',id:1};
    first.read(entry);second.read(entry);
    assert.deepEqual(await Promise.all([first.mark(entry,20),second.mark(entry,10)]),[20,20]);
    await a.checkpoint();assert.equal(first.read(entry),20);
});

test('a wizard tab with a stale snapshot retains its draft instead of replacing the winner',async()=>{
    const shared=snapshots(),locks=manager(),a=shared.tab(),b=shared.tab();
    const make=tab=>Wizard.create({storage:tab.storage,owner:scope,key:'wizard',lock:StorageLock.create(locks,tab.checkpoint)});
    const first=make(a),second=make(b);first.read();second.read();
    const results=await Promise.allSettled([first.write({...Wizard.empty(),name:'A'}),second.write({...Wizard.empty(),name:'B'})]);
    assert.equal(results[0].status,'fulfilled');assert.equal(results[1].reason.draftCode,'changed');
    assert.equal(JSON.parse(shared.read('wizard')).draft.name,'A');
});

test('the production MessageChannel checkpoint runs after queued microtasks',async()=>{
    const lock=StorageLock.create(manager()),events=[];
    const result=lock('notes',()=>{events.push('write');return 'saved';});
    queueMicrotask(()=>events.push('microtask'));
    assert.equal(await result,'saved');assert.deepEqual(events,['microtask','write']);
});
