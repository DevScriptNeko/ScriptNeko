const {test}=require('node:test');
const assert=require('node:assert/strict');
const Notes=require('../static/personal-note-store.js');
const Reads=require('../static/comment-read-store.js');
const Scope=require('../static/browser-scope.js');
const scope=['installation','account','1','project'];
function disk(){const records=new Map();return {records,get length(){return records.size;},key:i=>[...records.keys()][i],
    getItem:k=>records.get(k)??null,setItem:(k,v)=>records.set(k,v),removeItem:k=>records.delete(k)};}
function locks(){let queue=Promise.resolve();return (_key,action)=>{const task=queue.catch(()=>{}).then(action);queue=task;return task;};}
function fixture(){const storage=disk(),journal=disk(),lock=locks();
    const open=(owner=scope,tab=journal)=>Notes.create({storage,journal:tab,scope:owner,key:Scope.key(owner,'notes',1),lock});
    return {storage,journal,lock,open};}
test('notes survive reload before lock acquisition, without automatically claiming another owner',async()=>{
    const f=fixture(),one=f.open();one.load();one.stage('Immediate text');
    const reloaded=f.open();assert.equal(reloaded.load(),'Immediate text');await reloaded.save();
    assert.equal(f.open().load(),'Immediate text');assert.equal(f.journal.length,0);
    for(const owner of [['other','account','1','project'],['installation','account','2','project'],
        ['installation','account','1','different'],['installation','guest','session','project']])assert.equal(f.open(owner).load(),'');
});
test('simultaneous tabs serialize writes and preserve the losing text as an explicit conflict',async()=>{
    const f=fixture(),a=f.open(),b=f.open(scope,disk());a.load();b.load();a.stage('A');b.stage('B');
    const outcomes=await Promise.allSettled([a.save(),b.save()]);
    assert.equal(outcomes[0].status,'fulfilled');assert.equal(outcomes[1].reason.noteCode,'changed');
    assert.equal(b.refresh(),'B');assert.equal(f.open().load(),'A');
    await b.save(true);assert.equal(f.open().load(),'B');
});
test('two successful writes from the same stale snapshot restore the displaced tab draft',async()=>{
    for(const baseline of [null,JSON.stringify({version:1,scope,content:'Legacy'}),'saved']){
        const f=fixture(),key=Scope.key(scope,'notes',1);
        if(baseline==='saved'){
            const original=f.open();original.load();original.stage('Base');await original.save();
        }else if(baseline!==null) f.storage.setItem(key,baseline);
        const snapshot=f.storage.getItem(key),otherJournal=disk();
        const a=f.open(),b=f.open(scope,otherJournal);
        a.load();b.load();a.stage('First');b.stage('Second');
        await a.save();
        // Simulate an out-of-date storage snapshot at the next lock acquisition.
        const get=f.storage.getItem;
        f.storage.getItem=k=>k===key?snapshot:get(k);
        try {await b.save();}finally{f.storage.getItem=get;}
        assert.equal(JSON.parse(get(key)).content,'Second');
        assert.equal(b.refresh(),'Second');assert.equal(b.dirty(),false);
        const event=get(key);
        if(baseline==='saved'){
            b.stage('Second!');await b.save();
            assert.equal(JSON.parse(get(key)).content,'Second!');
        }
        assert.equal(a.refresh(baseline==='saved'?event:undefined),'First');assert.equal(a.problem(),'changed');
        assert.equal(a.dirty(),true);
        const reload=f.open();assert.equal(reload.load(),'First');assert.equal(reload.problem(),'changed');
        await assert.rejects(reload.save(),{noteCode:'changed'});
        await reload.save(true);assert.equal(b.refresh(),'First');assert.equal(b.problem(),null);
        b.stage('Sequential');await b.save();assert.equal(reload.refresh(),'Sequential');
        assert.equal(reload.dirty(),false);assert.equal(f.journal.length,0);
    }
});
test('typing while the shared lock is held retains the newer text and rebases it on its own receipt',async()=>{
    const f=fixture();let release,held;
    const lock=f.lock;const barrier=new Promise(resolve=>release=resolve);
    const notes=Notes.create({storage:f.storage,journal:f.journal,scope,key:'test',lock:async(k,action)=>{
        held=true;await barrier;return lock(k,action);
    }});
    notes.load();notes.stage('First');const saving=notes.save();await Promise.resolve();await Promise.resolve();
    assert.equal(held,true);notes.stage('Newer');release();await saving;
    assert.equal(notes.dirty(),true);await notes.save();assert.equal(notes.dirty(),false);
    assert.equal(JSON.parse(f.storage.getItem('test')).content,'Newer');
});
test('queued flushes from input and pagehide do not create a second conflicting writer',async()=>{
    const f=fixture(),notes=f.open();notes.load();notes.stage('One');
    await Promise.all([notes.save(),notes.save(),notes.save()]);assert.equal(f.open().load(),'One');
});
test('malformed notes, unknown versions and foreign owners cannot be overwritten even explicitly',async()=>{
    for(const raw of ['{broken',JSON.stringify({version:2,scope,content:'old'}),
        JSON.stringify({version:1,scope:['wrong','account','1','project'],content:'old'})]){
        const f=fixture(),key=Scope.key(scope,'notes',1);f.storage.setItem(key,raw);
        const notes=f.open();assert.throws(()=>notes.load(),{noteCode:'invalid'});notes.stage('New');
        await assert.rejects(notes.save(true),{noteCode:'invalid'});assert.equal(f.storage.getItem(key),raw);
        assert.equal(notes.dirty(),true);
    }
});
test('unreadable storage, quota and unavailable locks preserve the editable journal and original',async()=>{
    const f=fixture(),notes=f.open();notes.load();notes.stage('Original');await notes.save();
    const original=f.storage.getItem(Scope.key(scope,'notes',1));const write=f.storage.setItem;
    f.storage.setItem=()=>{throw Error('Quota');};notes.stage('Retained');await assert.rejects(notes.save(),{noteCode:'storage'});
    assert.equal(f.storage.getItem(Scope.key(scope,'notes',1)),original);assert.equal(f.open().load(),'Retained');
    f.storage.setItem=write;await notes.save();assert.equal(f.open().load(),'Retained');
    const unsupported=Notes.create({storage:f.storage,journal:disk(),scope,key:'other'});
    unsupported.load();unsupported.stage('Pending');await assert.rejects(unsupported.save(),{noteCode:'unavailable'});
});
test('reading failed first does not authorize replacing existing valid notes; explicit load drops only local draft',async()=>{
    const f=fixture(),original=f.open();original.load();original.stage('Existing');await original.save();
    const get=f.storage.getItem;f.storage.getItem=()=>{throw Error('Denied');};
    const unread=f.open();assert.throws(()=>unread.load(),{noteCode:'storage'});unread.stage('Unverified');
    f.storage.getItem=get;await assert.rejects(unread.save(),{noteCode:'changed'});
    assert.equal(unread.discard(),'Existing');assert.equal(unread.dirty(),false);
});
test('corrupt journal is preserved instead of becoming an empty writable draft',async()=>{
    const f=fixture(),key=Scope.key(scope,'notes',1)+':draft';f.journal.setItem(key,'{evidence');
    const notes=f.open();assert.throws(()=>notes.load(),{noteCode:'invalid'});assert.throws(()=>notes.stage('typed'));
    await assert.rejects(notes.save(true),{noteCode:'invalid'});assert.equal(f.journal.getItem(key),'{evidence');
});
test('historical notes offer only explicit text copies without destination inference or deletion',()=>{
    const storage=disk();storage.setItem('editor_notes_Folder','old');storage.setItem('editor_notes_open_Folder','1');
    storage.setItem('scriptneko.notes.v2:["Folder","account",1,"name"]','v2');
    storage.setItem('scriptneko.notes.v2:["Folder","account",1,"name"]:open','1');storage.setItem('unrelated','private');
    assert.deepEqual(Notes.historical([storage]).items.map(v=>v.text),['old','v2']);assert.equal(storage.length,5);
});
test('discarding text invalidates a save waiting for a lock instead of publishing the discarded draft',async()=>{
    const f=fixture();let release,held;const barrier=new Promise(resolve=>release=resolve);
    const notes=Notes.create({storage:f.storage,journal:f.journal,scope,key:'test',lock:async(_key,action)=>{
        held=true;await barrier;return action();
    }});
    notes.load();notes.stage('Discarded');const saving=notes.save();await Promise.resolve();await Promise.resolve();
    assert.equal(held,true);assert.equal(notes.discard(),'');release();await saving;
    assert.equal(f.storage.getItem('test'),null);assert.equal(notes.dirty(),false);
});
test('a valid local journal remains recoverable when the shared note becomes corrupt',async()=>{
    const f=fixture(),notes=f.open();notes.load();notes.stage('Rescue text');
    const key=Scope.key(scope,'notes',1);f.storage.setItem(key,'{broken');const reloaded=f.open();
    assert.throws(()=>reloaded.load(),{noteCode:'invalid'});assert.equal(reloaded.text(),'Rescue text');
    await assert.rejects(reloaded.save(true),{noteCode:'invalid'});assert.equal(f.storage.getItem(key),'{broken');
});
const entry={project_id:'project',document_id:'document',id:1};
test('read markers use monotone snapshots through simultaneous and delayed acknowledgements',async()=>{
    const storage=disk(),lock=locks(),key=Scope.key(scope,'comment-reads',1);
    const a=Reads.create({storage,lock,key,scope}),b=Reads.create({storage,lock,key,scope});
    await Promise.all([a.mark(entry,20),b.mark(entry,10)]);assert.equal(a.read(entry),20);
    await b.mark(entry,4);assert.equal(b.read(entry),20);assert.equal(b.read({...entry,document_id:'other'}),0);
    assert.throws(()=>b.read({...entry,project_id:'wrong'}));
});
test('old folder markers and other accounts or installations cannot acknowledge comments',async()=>{
    const storage=disk(),lock=locks();storage.setItem('editor_comments_seen_id_Folder_1','999');
    const read=owner=>Reads.create({storage,lock,key:Scope.key(owner,'comment-reads',1),scope:owner});
    assert.equal(read(scope).read(entry),0);await read(scope).mark(entry,5);
    for(const owner of [['other','account','1','project'],['installation','account','2','project']])assert.equal(read(owner).read(entry),0);
    assert.equal(storage.getItem('editor_comments_seen_id_Folder_1'),'999');
});
test('bad read marker or failed write is never reported as a successful acknowledgement',async()=>{
    const storage=disk(),lock=locks(),options={storage,lock,key:'test',scope},read=Reads.create(options);
    await read.mark(entry,3);const k=[...storage.records.keys()][0],raw=storage.getItem(k);storage.setItem(k,'{}');
    await assert.rejects(read.mark(entry,9));assert.equal(storage.getItem(k),'{}');storage.setItem(k,raw);
    storage.setItem=()=>{throw Error('Quota');};await assert.rejects(read.mark(entry,9));assert.equal(read.read(entry),3);
});
