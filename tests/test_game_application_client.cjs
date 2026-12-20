'use strict';
const test=require('node:test'), assert=require('node:assert/strict'), crypto=require('node:crypto');
const Application=require('../static/game-application.js');
const encode=value=>typeof value==='string'?new TextEncoder().encode(value):new Uint8Array(value);
const hash=value=>crypto.createHash('sha256').update(encode(value)).digest('hex');
const descriptor=(name,value)=>({name,size:encode(value).byteLength,sha256:hash(value)});
const domError=name=>new DOMException(name,name);
const PROJECT='a'.repeat(32),IMPORT='b'.repeat(32),OP='d'.repeat(32);
class MemoryFS {
    constructor(files={}){this.root={kind:'directory',children:new Map()};this.writes=[];this.hook=()=>{};for(const[path,value]of Object.entries(files))this.put(path,value);this.handle=this.directory(this.root,'');}
    put(path,value){const parts=path.split('/');let node=this.root;for(const part of parts.slice(0,-1)){if(!node.children.has(part))node.children.set(part,{kind:'directory',children:new Map()});node=node.children.get(part);}node.children.set(parts.at(-1),{kind:'file',data:encode(value)});}
    node(path){let node=this.root;for(const part of path.split('/')){if(!node?.children?.has(part))throw domError('NotFoundError');node=node.children.get(part);}return node;}
    read(path){return new TextDecoder().decode(this.node(path).data);}
    exists(path){try{this.node(path);return true;}catch{return false;}}
    directory(node,path){const fs=this;return {kind:'directory',name:path.split('/').at(-1),
        async getDirectoryHandle(name,{create=false}={}){fs.hook({event:'directory',path:path+name});let child=node.children.get(name);if(!child){if(!create)throw domError('NotFoundError');child={kind:'directory',children:new Map()};node.children.set(name,child);}if(child.kind!=='directory')throw domError('TypeMismatchError');return fs.directory(child,path+name+'/');},
        async getFileHandle(name,{create=false}={}){fs.hook({event:'file',path:path+name});let child=node.children.get(name);if(!child){if(!create)throw domError('NotFoundError');child={kind:'file',data:encode('')};node.children.set(name,child);}if(child.kind!=='file')throw domError('TypeMismatchError');return fs.file(child,path+name);},
        async removeEntry(name){fs.hook({event:'remove',path:path+name});const child=node.children.get(name);if(!child)throw domError('NotFoundError');if(child.kind==='directory'&&child.children.size)throw domError('InvalidModificationError');node.children.delete(name);}
    };}
    file(node,path){const fs=this;return {kind:'file',name:path.split('/').at(-1),
        async getFile(){const snapshot=node.data.slice();return {size:snapshot.byteLength,async text(){return new TextDecoder().decode(snapshot);},stream(){let position=0;return new ReadableStream({pull(controller){if(position===snapshot.byteLength){controller.close();return;}const end=Math.min(position+65536,snapshot.byteLength);controller.enqueue(snapshot.slice(position,end));position=end;}});}};},
        async createWritable(options){fs.hook({event:'open',path,options});const chunks=[];let closed=false;return {
            async write(value){if(closed)throw Error('closed');fs.hook({event:'write',path,bytes:value.byteLength});chunks.push(encode(value));},
            async close(){fs.hook({event:'beforeClose',path});closed=true;const length=chunks.reduce((sum,value)=>sum+value.byteLength,0),data=new Uint8Array(length);let position=0;for(const chunk of chunks){data.set(chunk,position);position+=chunk.byteLength;}node.data=data;fs.writes.push(path);fs.hook({event:'afterClose',path});},
            async abort(){closed=true;chunks.length=0;}
        };}
    };}
}
class MemoryLocks {
    busy=false;
    async request(name,options,callback){assert.equal(name,'scriptneko-game-application');assert.deepEqual(options,{mode:'exclusive',ifAvailable:true});if(this.busy)return callback(null);this.busy=true;try{return await callback({name});}finally{this.busy=false;}}
}
function fixture(originals={'game.dat':'original'},translated={'game.dat':'translation'},options={}){
    const fs=new MemoryFS(originals),locks=options.locks||new MemoryLocks(),fetches=[];
    const plan={schema_version:1,project_id:PROJECT,source_import_id:IMPORT,fingerprint:'c'.repeat(64),files:Object.entries(originals).map(([path,value])=>({...descriptor(path,value),path}))};
    const outputs=Object.entries(translated).map(([name,value])=>descriptor(name,value));
    const core=Application.create({locks,createHash(){const value=crypto.createHash('sha256');return {update:chunk=>value.update(chunk),hex:()=>value.digest('hex')};},async fetchOutput(output,config){fetches.push(output.name);if(options.fetchOutput)return options.fetchOutput(output,config);const data=encode(translated[output.name]);return new ReadableStream({start(controller){controller.enqueue(data);controller.close();}});}});
    return {fs,plan,outputs,core,fetches,locks,apply:extra=>core.apply(fs.handle,{plan,outputs,operationId:OP,...extra})};
}
const journalPath='.scriptneko/application.json';
const statePath=`.scriptneko/state-${PROJECT}.json`;

test('streams, verifies, atomically applies and retains a verified backup by default',async()=>{
    const f=fixture(),progress=[];f.fs.hook=event=>{if(event.event==='open')assert.deepEqual(event.options,{mode:'exclusive',keepExistingData:false});};
    const result=await f.apply({onProgress:value=>progress.push(value)});
    assert.equal(f.fs.read('game.dat'),'translation');assert.equal(f.fs.read(`.scriptneko/operations/${OP}/originals/0.bin`),'original');
    assert.equal(result.changed,1);assert.equal(result.backup,true);assert.equal(result.cleanupPending,false);
    assert.equal(f.fs.exists(journalPath),false);assert.equal(f.fs.exists(`.scriptneko/operations/${OP}/stage`),false);
    assert.equal(JSON.parse(f.fs.read(statePath)).files[0].applied.sha256,hash('translation'));
    assert.deepEqual([...new Set(progress.map(value=>value.phase))],['checking','staging','backup','applying','committing','completed']);
    assert.deepEqual(await f.core.inspect(f.fs.handle,{plan:f.plan}),{pending:false});
});
test('reapplication uses the last successful baseline and does not fetch unchanged outputs',async()=>{
    const f=fixture();await f.apply();
    const again=await f.apply({operationId:'e'.repeat(32)});assert.equal(again.changed,0);assert.deepEqual(f.fetches,['game.dat']);
    f.fs.put('game.dat','outside modification');
    await assert.rejects(f.apply({operationId:'f'.repeat(32)}),{code:'source_changed'});
    assert.equal(f.fs.read('game.dat'),'outside modification');
});
test('a later translation revision backs up the previous applied bytes and retains the original import identity',async()=>{
    const translated={'game.dat':'first translation'},f=fixture({'game.dat':'original'},translated);await f.apply();
    translated['game.dat']='second translation';const nextOperation='e'.repeat(32);
    await f.apply({operationId:nextOperation,outputs:[descriptor('game.dat',translated['game.dat'])]});
    assert.equal(f.fs.read('game.dat'),'second translation');assert.equal(f.fs.read(`.scriptneko/operations/${nextOperation}/originals/0.bin`),'first translation');assert.equal(f.fs.read(`.scriptneko/operations/${OP}/originals/0.bin`),'original');
    const state=JSON.parse(f.fs.read(statePath));assert.equal(state.files[0].original.sha256,hash('original'));assert.equal(state.files[0].applied.sha256,hash('second translation'));assert.equal(state.source_import_id,IMPORT);
});
test('checks every original before creating transaction data or downloading anything',async()=>{
    const f=fixture({'a.dat':'a','b.dat':'b'},{'a.dat':'A','b.dat':'B'});f.fs.put('b.dat','wrong game');
    await assert.rejects(f.apply(),{code:'wrong_folder'});assert.equal(f.fs.exists('.scriptneko'),false);assert.deepEqual(f.fetches,[]);assert.equal(f.fs.read('a.dat'),'a');
});
test('missing game files fail closed and never create destination files',async()=>{
    const f=fixture();f.fs.root.children.delete('game.dat');await assert.rejects(f.apply(),{code:'wrong_folder'});assert.equal(f.fs.exists('game.dat'),false);assert.equal(f.fs.exists('.scriptneko'),false);
});
test('wrong or oversized downloaded bytes leave every game original intact',async()=>{
    for(const value of ['corrupted','translation plus too much']){
        const f=fixture(undefined,undefined,{fetchOutput:async()=>new ReadableStream({start(controller){controller.enqueue(encode(value));controller.close();}})});
        await assert.rejects(f.apply(),{code:'output_mismatch'});assert.equal(f.fs.read('game.dat'),'original');assert.equal(f.fs.exists(journalPath),false);assert.equal(f.fs.exists(statePath),false);
    }
});
test('without retained backups all originals still exist before committing and private files are removed after success',async()=>{
    const f=fixture({'a.dat':'a','b.dat':'b'},{'a.dat':'A','b.dat':'B'});
    f.fs.hook=event=>{if(event.event==='open'&&event.path==='a.dat'){assert.equal(f.fs.read(`.scriptneko/operations/${OP}/originals/0.bin`),'a');assert.equal(f.fs.read(`.scriptneko/operations/${OP}/originals/1.bin`),'b');assert.equal(JSON.parse(f.fs.read(journalPath)).entries.length,2);}};
    await f.apply({backup:false});assert.equal(f.fs.read('a.dat'),'A');assert.equal(f.fs.exists(`.scriptneko/operations/${OP}`),false);assert.equal(f.fs.exists(journalPath),false);
});
test('a partial commit error restores all already replaced files, including close failures after atomic swap',async()=>{
    const f=fixture({'a.dat':'a','b.dat':'b'},{'a.dat':'A','b.dat':'B'});let failed=false;
    f.fs.hook=event=>{if(event.event==='afterClose'&&event.path==='b.dat'&&!failed){failed=true;throw domError('QuotaExceededError');}};
    await assert.rejects(f.apply({backup:false}),{code:'storage_full'});assert.equal(f.fs.read('a.dat'),'a');assert.equal(f.fs.read('b.dat'),'b');assert.equal(f.fs.exists(journalPath),false);assert.equal(f.fs.exists(statePath),false);
});
test('interrupted replacement retains a validated journal and explicit recovery restores originals',async()=>{
    const f=fixture();let interrupted=false;
    f.fs.hook=event=>{if(event.event==='afterClose'&&event.path==='game.dat'){interrupted=true;throw Error('power loss');}if(interrupted&&event.event==='open')throw domError('NotAllowedError');};
    await assert.rejects(f.apply(),{code:'recovery_required'});assert.equal(f.fs.read('game.dat'),'translation');assert.equal(f.fs.exists(journalPath),true);
    const pending=await f.core.inspect(f.fs.handle,{plan:f.plan});assert.equal(pending.pending,true);assert.equal(pending.operationId,OP);
    await assert.rejects(f.apply({operationId:'e'.repeat(32)}),{code:'recovery_required'});
    f.fs.hook=()=>{};assert.deepEqual(await f.core.recover(f.fs.handle,{plan:f.plan}),{status:'recovered',operationId:OP});
    assert.equal(f.fs.read('game.dat'),'original');assert.equal(f.fs.exists(journalPath),false);assert.equal(f.fs.exists(statePath),false);
});
test('rollback and recovery preserve concurrent external edits and retain recovery material',async()=>{
    const f=fixture({'a.dat':'a','b.dat':'b'},{'a.dat':'A','b.dat':'B'});let changed=false;
    await assert.rejects(f.apply({onProgress(progress){if(progress.phase==='applying'&&!changed){changed=true;f.fs.put('b.dat','external');}}}),{code:'recovery_required'});
    assert.equal(f.fs.read('a.dat'),'a');assert.equal(f.fs.read('b.dat'),'external');assert.equal(f.fs.exists(journalPath),true);
    await assert.rejects(f.core.recover(f.fs.handle,{plan:f.plan}),{code:'recovery_required'});assert.equal(f.fs.read('b.dat'),'external');
    f.fs.put('b.dat','b');await f.core.recover(f.fs.handle,{plan:f.plan});assert.equal(f.fs.exists(journalPath),false);
});
test('abort during staging, backup or replacement restores every original before rejecting',async()=>{
    for(const phase of ['staging','backup','applying']){
        const f=fixture({'a.dat':'a','b.dat':'b'},{'a.dat':'A','b.dat':'B'}),controller=new AbortController();
        await assert.rejects(f.apply({signal:controller.signal,onProgress(value){if(value.phase===phase)controller.abort();}}),{code:'aborted'});
        assert.equal(f.fs.read('a.dat'),'a');assert.equal(f.fs.read('b.dat'),'b');assert.equal(f.fs.exists(journalPath),false);
    }
});

test('a pre-aborted request creates no metadata and fetches no output',async()=>{
    const f=fixture(),controller=new AbortController();controller.abort();
    await assert.rejects(f.apply({signal:controller.signal}),{code:'aborted'});
    assert.deepEqual(f.fetches,[]);assert.deepEqual(f.fs.writes,[]);assert.equal(f.fs.exists('.scriptneko'),false);
});

test('cancellation interrupts a stalled output read even when its source cancellation never resolves',{timeout:2000},async()=>{
    let reading,cancelled=0;
    const started=new Promise(resolve=>reading=resolve),controller=new AbortController();
    const f=fixture(undefined,undefined,{fetchOutput:async()=>new ReadableStream({
        pull(){reading();return new Promise(()=>{});},
        cancel(){cancelled++;return new Promise(()=>{});}
    },{highWaterMark:0})});
    const applying=f.apply({signal:controller.signal});await started;controller.abort();controller.abort();
    await assert.rejects(applying,{code:'aborted'});assert.equal(cancelled,1);
    assert.equal(f.fs.read('game.dat'),'original');assert.equal(f.fs.exists(journalPath),false);
    assert.equal(f.fs.exists(statePath),false);
});

test('cancellation after the last replacement still rolls back and rollback ignores repeated aborts',async()=>{
    const f=fixture({'a.dat':'a','b.dat':'b'},{'a.dat':'A','b.dat':'B'}),controller=new AbortController(),phases=[];
    await assert.rejects(f.apply({signal:controller.signal,onProgress(value){
        phases.push(value.phase);
        if(value.phase==='applying'&&value.done===value.total)controller.abort();
        if(value.phase==='rolling_back')controller.abort();
    }}),{code:'aborted'});
    assert.equal(f.fs.read('a.dat'),'a');assert.equal(f.fs.read('b.dat'),'b');
    assert.equal(f.fs.exists(journalPath),false);assert.equal(f.fs.exists(statePath),false);
    assert.equal(phases.includes('rolling_back'),true);assert.equal(phases.includes('committing'),false);
    assert.deepEqual(await f.core.inspect(f.fs.handle,{plan:f.plan}),{pending:false});
});

test('cancellation during final verification is honored before publishing a completed decision',async()=>{
    const f=fixture(),controller=new AbortController();let verifying=false;
    f.fs.hook=event=>{if(verifying&&event.event==='file'&&event.path==='game.dat')controller.abort();};
    await assert.rejects(f.apply({signal:controller.signal,onProgress(value){
        if(value.phase==='applying'&&value.done===value.total)verifying=true;
    }}),{code:'aborted'});
    assert.equal(f.fs.read('game.dat'),'original');assert.equal(f.fs.exists(journalPath),false);
    assert.equal(f.fs.exists(statePath),false);
});

test('cancellation at or after the committing cutoff cannot report a committed translation as cancelled',async()=>{
    for(const when of ['committing','decision','cleanup','completed']){
        const f=fixture(),controller=new AbortController();let committed=false;
        f.fs.hook=event=>{
            if(event.event==='afterClose'&&event.path===journalPath&&JSON.parse(f.fs.read(journalPath)).phase==='completed'){
                committed=true;if(when==='decision')controller.abort();
            }
            if(when==='cleanup'&&committed&&event.event==='remove')controller.abort();
        };
        const result=await f.apply({signal:controller.signal,onProgress(value){if(value.phase===when)controller.abort();}});
        assert.equal(controller.signal.aborted,true,when);assert.equal(result.status,'completed',when);
        assert.equal(f.fs.read('game.dat'),'translation',when);assert.equal(f.fs.writes.filter(path=>path==='game.dat').length,1,when);
        assert.equal(JSON.parse(f.fs.read(statePath)).files[0].applied.sha256,hash('translation'));
        assert.deepEqual(await f.core.inspect(f.fs.handle,{plan:f.plan}),{pending:false});
    }
});
test('denied permissions and full staging storage fail safely',async()=>{
    for(const name of ['NotAllowedError','QuotaExceededError']){
        const f=fixture();f.fs.hook=event=>{if(event.event==='open'&&event.path.endsWith('/stage/0.bin'))throw domError(name);};
        await assert.rejects(f.apply(),{code:name==='NotAllowedError'?'permission_denied':'storage_full'});assert.equal(f.fs.read('game.dat'),'original');assert.equal(f.fs.exists(journalPath),false);
    }
});
test('the origin lock rejects a second client while the first stages data',async()=>{
    let release,started;const wait=new Promise(resolve=>{started=resolve;}),hold=new Promise(resolve=>{release=resolve;}),locks=new MemoryLocks();
    const first=fixture(undefined,undefined,{locks,fetchOutput:async()=>{started();await hold;return new ReadableStream({start(controller){controller.enqueue(encode('translation'));controller.close();}});}});
    const pending=first.apply();await wait;
    const second=fixture(undefined,undefined,{locks});await assert.rejects(second.apply(),{code:'busy'});release();await pending;
    assert.equal(second.fs.exists('.scriptneko'),false);
});
test('an unavailable browser lock manager fails closed',async()=>{
    const f=fixture(),core=Application.create({locks:null,createHash(){assert.fail();},fetchOutput(){assert.fail();}});
    await assert.rejects(core.apply(f.fs.handle,{plan:f.plan,outputs:f.outputs,operationId:OP}),{code:'locking_unavailable'});
});
test('portable path rules reject traversal, device names, ambiguous parents and metadata targets before any writes',async()=>{
    const invalid=['../game.dat','/game.dat','C:game.dat','x\\game.dat','x/../game.dat','NUL.dat','COM¹.txt','x.','x ','x//y','x/\u0001','e\u0301.dat','.scriptneko/state.json','x/.SCRIPTNEKO/a'];
    for(const path of invalid){const f=fixture();f.plan.files[0].path=path;await assert.rejects(f.apply(),{code:'invalid_plan'},path);assert.deepEqual(f.fs.writes,[]);}
    for(const files of [
        [{name:'a',path:'A',size:1,sha256:hash('a')},{name:'b',path:'a/x',size:1,sha256:hash('b')}],
        [{name:'a',path:'Folder/a',size:1,sha256:hash('a')},{name:'b',path:'folder/b',size:1,sha256:hash('b')}],
        [{name:'same',path:'a',size:1,sha256:hash('a')},{name:'SAME',path:'b',size:1,sha256:hash('b')}],
    ]){const f=fixture();f.plan.files=files;await assert.rejects(f.apply(),{code:'invalid_plan'});assert.deepEqual(f.fs.writes,[]);}
});
test('identity fields and operation IDs are canonical strings, never coerced values',async()=>{
    for(const key of ['project_id','source_import_id'])for(const invalid of [undefined,null,{},32,'undefined','A'.repeat(32),'constructor','__proto__','a'.repeat(32)+'\n']){
        const f=fixture();f.plan[key]=invalid;await assert.rejects(f.apply(),{code:'invalid_plan'});assert.deepEqual(f.fs.writes,[]);
    }
    for(const operationId of [undefined,null,{},32,'valid-name','A'.repeat(32),'__proto__',OP+'\n']){const f=fixture();await assert.rejects(f.apply({operationId}),{code:'invalid_operation'});assert.deepEqual(f.fs.writes,[]);}
    const invalidFingerprint=fixture();invalidFingerprint.plan.fingerprint+='\n';await assert.rejects(invalidFingerprint.apply(),{code:'invalid_plan'});
    const invalidHash=fixture();invalidHash.plan.files[0].sha256+='\n';await assert.rejects(invalidHash.apply(),{code:'invalid_plan'});
});
test('file count and byte budgets are bounded before touching the selected directory',async()=>{
    for(const change of [
        value=>{value.files=Array.from({length:8193},(_,index)=>({...value.files[0],name:`${index}.dat`,path:`${index}.dat`}));},
        value=>{value.files[0].size=16*1024**3+1;},
        value=>{value.files=[{...value.files[0],name:'a',path:'a',size:9*1024**3},{...value.files[0],name:'b',path:'b',size:9*1024**3}];}
    ]){const f=fixture();change(f.plan);await assert.rejects(f.apply(),{code:'invalid_plan'});assert.deepEqual(f.fs.writes,[]);assert.deepEqual(f.fetches,[]);}
});
test('8192 owned files retain complete no-op application and source verification',async()=>{
    const originals=Object.fromEntries(Array.from({length:8192},(_,index)=>[`owned/${index}.dat`,'x']));
    const f=fixture(originals,originals);
    const result=await f.apply();
    assert.equal(result.changed,0);assert.deepEqual(f.fetches,[]);
    assert.equal(f.fs.read('owned/0.dat'),'x');assert.equal(f.fs.read('owned/8191.dat'),'x');
    assert.equal(f.fs.exists(journalPath),false);
});

test('an exact complete output set is required and paths are pinned to the plan',async()=>{
    for(const change of [()=>[],outputs=>[...outputs,...outputs],outputs=>[{...outputs[0],name:'other.dat'}],outputs=>[{...outputs[0],sha256:'bad'}]]){
        const f=fixture();await assert.rejects(f.apply({outputs:change(f.outputs)}));assert.deepEqual(f.fs.writes,[]);
    }
    const f=fixture({'assets/game.dat':'a'},{'assets/game.dat':'A'});await f.apply();assert.equal(f.fs.read('assets/game.dat'),'A');
});
test('malicious or foreign pending journals are rejected without modifying game or recovery files',async()=>{
    const f=fixture();let stopped=false;f.fs.hook=event=>{if(event.event==='afterClose'&&event.path==='game.dat'){stopped=true;throw Error('interrupted');}if(stopped&&event.event==='open')throw Error('offline');};
    await assert.rejects(f.apply(),{code:'recovery_required'});f.fs.hook=()=>{};
    const original=JSON.parse(f.fs.read(journalPath));
    for(const mutate of [value=>value.entries[0].path='../outside',value=>value.operation_id='../escape',value=>value.fingerprint='e'.repeat(64),value=>value.entries[0].before.sha256='f'.repeat(64),value=>value.next_state.files[0].path='another']){
        const value=structuredClone(original);mutate(value);f.fs.put(journalPath,JSON.stringify(value));const writes=f.fs.writes.length;
        await assert.rejects(f.core.recover(f.fs.handle,{plan:f.plan}));assert.equal(f.fs.writes.length,writes);assert.equal(f.fs.read('game.dat'),'translation');
    }
    f.fs.put(journalPath,JSON.stringify(original));await f.core.recover(f.fs.handle,{plan:f.plan});
});
test('large incoming chunks are hashed and written in bounded slices without reading whole-file buffers',async()=>{
    const original=new Uint8Array(2*1024**2+123).fill(65),translated=new Uint8Array(original.byteLength).fill(66),f=fixture({'game.dat':original},{'game.dat':translated});let largest=0;
    f.fs.hook=event=>{if(event.event==='write')largest=Math.max(largest,event.bytes);};await f.apply({backup:false});assert.ok(largest<=1024**2);assert.equal(hash(f.fs.node('game.dat').data),hash(translated));
});
test('a failing view callback cannot interrupt game replacement',async()=>{
    const f=fixture();await f.apply({onProgress(){throw Error('view detached');}});assert.equal(f.fs.read('game.dat'),'translation');
});
test('cleanup failure after journal retirement cannot leave broken pending recovery',async()=>{
    for(const suffix of ['/stage/0.bin','/owner.json']){
        const f=fixture();f.fs.hook=event=>{if(event.event==='remove'&&event.path.endsWith(suffix))throw domError('NotAllowedError');};
        const result=await f.apply({backup:false});assert.equal(result.status,'completed');assert.equal(result.cleanupPending,true);assert.equal(f.fs.read('game.dat'),'translation');
        assert.equal(f.fs.exists(journalPath),false);assert.deepEqual(await f.core.inspect(f.fs.handle,{plan:f.plan}),{pending:false});
        assert.equal((await f.apply({operationId:'e'.repeat(32)})).changed,0);
    }
});
test('private cleanup failure after a successful rollback does not recreate a journal',async()=>{
    const f=fixture();let failed=false;
    f.fs.hook=event=>{if(event.event==='afterClose'&&event.path==='game.dat'&&!failed){failed=true;throw domError('QuotaExceededError');}if(event.event==='remove'&&event.path.endsWith('/owner.json'))throw domError('NotAllowedError');};
    await assert.rejects(f.apply({backup:false}),{code:'storage_full'});assert.equal(f.fs.read('game.dat'),'original');assert.equal(f.fs.exists(journalPath),false);assert.equal(f.fs.exists(statePath),false);
});
test('failed first metadata opens remove their empty placeholders and leave game originals recoverable',async()=>{
    for(const target of [journalPath,statePath]){
        const f=fixture();f.fs.hook=event=>{if(event.event==='open'&&event.path===target)throw domError('NotAllowedError');};
        await assert.rejects(f.apply(),{code:'permission_denied'});assert.equal(f.fs.read('game.dat'),'original');assert.equal(f.fs.exists(target),false);
        assert.deepEqual(await f.core.inspect(f.fs.handle,{plan:f.plan}),{pending:false});
    }
});
test('explicit recovery reconciles an interrupted empty first state under a valid pending journal',async()=>{
    const f=fixture();let failed=false;
    f.fs.hook=event=>{if(event.event==='afterClose'&&event.path==='game.dat'){failed=true;throw Error('power loss');}if(failed&&event.event==='open')throw domError('NotAllowedError');};
    await assert.rejects(f.apply(),{code:'recovery_required'});f.fs.hook=()=>{};f.fs.put(statePath,'');
    assert.equal((await f.core.inspect(f.fs.handle,{plan:f.plan})).pending,true);
    await f.core.recover(f.fs.handle,{plan:f.plan});assert.equal(f.fs.read('game.dat'),'original');assert.equal(f.fs.exists(statePath),false);assert.equal(f.fs.exists(journalPath),false);
});
test('an empty initial journal requires explicit recovery and all sources must still match before it is removed',async()=>{
    const f=fixture();f.fs.put(journalPath,'');
    assert.deepEqual(await f.core.inspect(f.fs.handle,{plan:f.plan}),{pending:true,phase:'recovery_required'});
    await assert.rejects(f.apply(),{code:'recovery_required'});f.fs.put('game.dat','external');
    await assert.rejects(f.core.recover(f.fs.handle,{plan:f.plan}),{code:'recovery_required'});assert.equal(f.fs.exists(journalPath),true);assert.equal(f.fs.read('game.dat'),'external');
    f.fs.put('game.dat','original');assert.deepEqual(await f.core.recover(f.fs.handle,{plan:f.plan}),{status:'recovered'});assert.equal(f.fs.exists(journalPath),false);
});
test('a completed journal close error after atomic swap honors the verified commit decision',async()=>{
    const f=fixture();let decided=false;
    f.fs.hook=event=>{if(event.event==='afterClose'&&event.path===journalPath&&JSON.parse(f.fs.read(journalPath)).phase==='completed'){decided=true;throw Error('close reported after swap');}if(decided&&event.event==='open')throw domError('NotAllowedError');};
    const result=await f.apply();assert.equal(result.status,'completed');assert.equal(result.cleanupPending,true);assert.equal(f.fs.read('game.dat'),'translation');assert.equal(f.fs.writes.filter(path=>path==='game.dat').length,1);
    assert.equal((await f.core.inspect(f.fs.handle,{plan:f.plan})).pending,false);
    f.fs.hook=()=>{};assert.deepEqual(await f.core.recover(f.fs.handle,{plan:f.plan}),{status:'completed',operationId:OP});assert.equal(f.fs.exists(journalPath),false);
});
test('rollback cannot start while a completed decision cannot be durably revoked',async()=>{
    const f=fixture({'a.dat':'a','b.dat':'b'},{'a.dat':'A','b.dat':'B'});let blocked=false;
    f.fs.hook=event=>{if(event.event==='afterClose'&&event.path===journalPath&&JSON.parse(f.fs.read(journalPath)).phase==='completed'){blocked=true;f.fs.put('a.dat','outside');throw Error('post-swap failure');}if(blocked&&event.event==='open')throw domError('NotAllowedError');};
    await assert.rejects(f.apply(),{code:'recovery_required'});assert.equal(f.fs.read('a.dat'),'outside');assert.equal(f.fs.read('b.dat'),'B');assert.equal(JSON.parse(f.fs.read(journalPath)).phase,'completed');
    assert.equal((await f.core.inspect(f.fs.handle,{plan:f.plan})).pending,true);
    f.fs.hook=()=>{};await assert.rejects(f.core.recover(f.fs.handle,{plan:f.plan}),{code:'recovery_required'});
    assert.equal(f.fs.read('a.dat'),'outside');assert.equal(f.fs.read('b.dat'),'b');assert.equal(f.fs.exists(`.scriptneko/operations/${OP}/originals/0.bin`),true);
    f.fs.put('a.dat','a');await f.core.recover(f.fs.handle,{plan:f.plan});assert.equal(f.fs.exists(journalPath),false);
});
