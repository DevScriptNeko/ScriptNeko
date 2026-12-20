/* Real hook/lifetime, deterministic clock and narrow read/navigation ports.
 * Browser transport and authorization remain separate integration checks. */
'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const Lifetime=require('../static/editor-lifetime.js');
const source=fs.readFileSync(path.join(__dirname,'../static/editor-hook.js'),'utf8');
const entries=[
    {id:1,document_id:'a'.repeat(32),file_key:'a.json',unit_order:0,source_text:'Alpha first',target_text:null},
    {id:2,document_id:'a'.repeat(32),file_key:'a.json',unit_order:1,source_text:'Alpha second',target_text:null},
    {id:3,document_id:'b'.repeat(32),file_key:'b.json',unit_order:0,source_text:'Beta first',target_text:null}
];
const flush=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
function fixture({enabled=true,launchIntent}={}) {
    const context={};vm.runInNewContext(source,context);
    const timers=new Map(),elements=new Map(),preferences=new Map();let next=0,navigationEpoch=0;
    const clock={setTimeout(callback,delay){const id=++next;timers.set(id,{callback,delay});return id;},
        clearTimeout(id){timers.delete(id);},setInterval(){throw Error('Unexpected interval');},clearInterval(){}};
    const state={reads:[],sockets:[],navigations:[],navigationRequests:[],errors:[],navigate:null,timers,elements,preferences,
        moveSelection:()=>++navigationEpoch};
    const document=new EventTarget();document.getElementById=id=>{if(!elements.has(id))elements.set(id,{value:'',checked:false,textContent:'',style:{},classList:{add(){},remove(){}}});return elements.get(id);};
    state.owner=context.ScriptNekoEditorHook.create({document,createLifetime:()=>Lifetime.create(clock),
        launchIntent,openSocket(url){const socket={url,readyState:1,close(){this.readyState=3;}};state.sockets.push(socket);return socket;},
        readIndex(current){return new Promise(resolve=>state.reads.push({current,resolve}));},
        readPreference:key=>preferences.get(key)??null,writePreference:(key,value)=>preferences.set(key,value),
        captureNavigation:()=>{const own=navigationEpoch;return()=>own===navigationEpoch;},navigate:async(entry,current)=>{
            state.navigationRequests.push(entry.id);
            if(state.navigate)return state.navigate(entry,current);
            if(current())state.navigations.push(entry.id);return 'jumped';
        },t:key=>key,toast:message=>state.errors.push(message),onError:()=>state.errors.push('Matching error')});
    state.owner.start();
    if(enabled)state.owner.enable(true);
    state.send=text=>state.sockets.at(-1).onmessage({data:text});
    state.reply=async(index,result={success:true,entries})=>{state.reads[index].resolve(result);await flush();};
    state.tick=async delay=>{for(const [id,item] of [...timers])if(item.delay===delay&&timers.has(id)){timers.delete(id);item.callback();}await flush();};
    state.dispose=()=>{state.owner.dispose();assert.equal(timers.size,0);};
    return state;
}

test('hook reconnect keeps only the latest current text until a fresh index and rejects the superseded read',async()=>{
    const f=fixture();
    try {
        f.send('Alpha first');f.owner.clearIndex({preserveText:true});f.send('Alpha second');
        f.owner.refreshIndex();await f.tick(150);
        assert.equal(f.reads[0].current(),false);assert.deepEqual(f.navigations,[]);
        await f.reply(1);await f.tick(50);assert.deepEqual(f.navigations,[2]);
        await f.reply(0);await f.tick(50);assert.deepEqual(f.navigations,[2]);assert.deepEqual(f.errors,[]);
    } finally {f.dispose();}
});

test('a denied fresh hook index drops retained text and cannot replay it after a later successful read',async()=>{
    const f=fixture();
    try {
        f.send('Alpha second');f.owner.clearIndex({preserveText:true});f.owner.refreshIndex();await f.tick(150);
        await f.reply(1,{success:false,error:'Access denied'});await f.tick(50);assert.deepEqual(f.navigations,[]);
        f.owner.refreshIndex();await f.tick(150);await f.reply(2);await f.tick(50);assert.deepEqual(f.navigations,[]);
        f.send('Alpha first');await f.tick(50);assert.deepEqual(f.navigations,[1]);assert.deepEqual(f.errors,['Access denied']);
    } finally {f.dispose();}
});

test('suspension, disable and disposal discard retained hook text and detach their old socket callbacks',async()=>{
    for(const ending of ['suspend','disable','dispose']) {
        const f=fixture();
        try {
            f.send('Alpha second');f.owner.clearIndex({preserveText:true});
            if(ending==='suspend'){f.owner.suspend();f.owner.resume();assert.equal(f.sockets.length,2);}
            else if(ending==='disable'){f.owner.enable(false);f.owner.enable(true);}
            else f.owner.dispose();
            assert.equal(f.sockets[0].onmessage,null);
            if(ending!=='dispose'){await f.reply(1);await f.tick(50);}
            await f.reply(0);await f.tick(50);assert.deepEqual(f.navigations,[]);
        } finally {f.dispose();}
    }
});

test('ordinary visits remain disconnected until enabled and remember a later disable',async()=>{
    const f=fixture({enabled:false});
    try {
        await flush();await f.tick(1000);await f.tick(15000);
        assert.equal(f.preferences.get('hook_enabled'),undefined);
        assert.equal(f.elements.get('hook-enabled-toggle').checked,false);
        assert.equal(f.sockets.length,0);assert.equal(f.reads.length,0);assert.equal(f.timers.size,0);
        f.elements.get('hook-host').value='127.0.0.2';f.elements.get('hook-port').value='2444';f.owner.saveSettings();
        assert.equal(f.preferences.get('hook_host'),'127.0.0.2');assert.equal(f.preferences.get('hook_port'),'2444');
        assert.equal(f.sockets.length,0);
        f.owner.enable(true);f.owner.enable(true);f.owner.start();
        assert.equal(f.sockets.length,1);assert.equal(f.reads.length,1);
        assert.equal(f.sockets[0].url,'ws://127.0.0.2:2444/api/ws/text/origin');
        f.owner.enable(false);assert.equal(f.sockets[0].onclose,null);assert.equal(f.timers.size,0);
        for(let cycle=0;cycle<20;cycle++){f.owner.suspend();f.owner.resume();f.owner.start();}
        await flush();
        assert.equal(f.sockets.length,1);assert.equal(f.elements.get('hook-enabled-toggle').checked,false);
    } finally {f.dispose();}
});

test('an explicit session retries a transient loss at most three times and disconnect cancels retry',async()=>{
    const f=fixture();
    try {
        for(let attempt=0;attempt<4;attempt++){
            f.sockets.at(-1).onclose();
            const scheduled=[...f.timers.values()].filter(timer=>timer.delay>=1000);
            if(attempt<3){assert.equal(scheduled.length,1);await f.tick(scheduled[0].delay);}
            else assert.equal(scheduled.length,0);
        }
        assert.equal(f.sockets.length,4);assert.equal(f.timers.size,0);
        f.owner.enable(false);f.owner.enable(true);assert.equal(f.sockets.length,5);
        f.sockets.at(-1).onclose();assert.equal(f.timers.size,1);
        f.owner.enable(false);assert.equal(f.timers.size,0);await f.tick(1000);assert.equal(f.sockets.length,5);
    } finally {f.dispose();}
});

test('only a validated launcher may start once and manual disable or suspension supersedes pending validation',async()=>{
    for(const ending of ['none','disable','suspend','dispose']){
        let validate,calls=0;
        const f=fixture({enabled:false,launchIntent:()=>{++calls;return new Promise(resolve=>{validate=resolve;});}});
        try {
            await flush();assert.equal(calls,1);assert.equal(f.sockets.length,0);
            if(ending==='disable')f.owner.enable(false);
            else if(ending==='suspend'){f.owner.suspend();f.owner.resume();}
            else if(ending==='dispose')f.owner.dispose();
            validate(true);await flush();f.owner.start();
            assert.equal(f.sockets.length,ending==='none'?1:0);assert.equal(calls,1);
            if(ending==='none'){
                f.owner.suspend();f.owner.resume();await flush();
                assert.equal(f.sockets.length,2);assert.equal(f.sockets[0].onclose,null);assert.equal(f.timers.size,0);
            }
        } finally {f.dispose();}
    }
});

test('a cancelled hook navigation cannot block newer text or publish after the fresh navigation settles',async()=>{
    const f=fixture();let release;
    try {
        await f.reply(0);
        f.navigate=(entry,current)=>{
            if(entry.id===3)return new Promise(resolve=>{release=()=>{if(current())f.navigations.push(3);resolve('jumped');};});
            if(current())f.navigations.push(entry.id);return 'jumped';
        };
        f.send('Beta first');await f.tick(50);assert.equal(typeof release,'function');
        f.send('Alpha second');f.owner.clearIndex({preserveText:true});f.owner.refreshIndex();await f.tick(150);
        await f.reply(1);await f.tick(50);assert.deepEqual(f.navigations,[2]);
        release();await flush();assert.deepEqual(f.navigations,[2]);assert.deepEqual(f.errors,[]);
    } finally {release?.();f.dispose();}
});

test('reconnect cannot revive an in-flight navigation after the user changes selection A to B to A',async()=>{
    const f=fixture();let release;
    try {
        await f.reply(0);
        f.navigate=(_entry,current)=>new Promise(resolve=>{release=()=>{if(current())f.navigations.push(3);resolve('jumped');};});
        f.send('Beta first');await f.tick(50);const oldRelease=release;
        f.moveSelection();f.moveSelection();f.owner.clearIndex({preserveText:true});
        f.owner.refreshIndex();await f.tick(150);await f.reply(1);await f.tick(50);
        assert.deepEqual(f.navigationRequests,[3]);assert.deepEqual(f.navigations,[]);
        oldRelease();await flush();assert.deepEqual(f.navigations,[]);
    } finally {release?.();f.dispose();}
});

test('a refreshed hook index processes new text while an invalidated navigation still waits',async()=>{
    const f=fixture();let release;
    try {
        await f.reply(0);
        f.navigate=(entry,current)=>{
            if(entry.id===3)return new Promise(resolve=>{release=()=>{if(current())f.navigations.push(3);resolve('jumped');};});
            if(current())f.navigations.push(entry.id);return 'jumped';
        };
        f.send('Beta first');await f.tick(50);assert.equal(typeof release,'function');
        f.owner.refreshIndex();await f.tick(150);await f.reply(1);
        f.send('Alpha second');await f.tick(50);assert.deepEqual(f.navigations,[2]);
        release();await flush();assert.deepEqual(f.navigations,[2]);assert.deepEqual(f.errors,[]);
    } finally {release?.();f.dispose();}
});

test('changing hook match fields cancels a slow navigation without blocking new text',async()=>{
    const f=fixture();let release;
    try {
        await f.reply(0);
        f.navigate=(entry,current)=>{
            if(entry.id===3)return new Promise(resolve=>{release=()=>{if(current())f.navigations.push(3);resolve('jumped');};});
            if(current())f.navigations.push(entry.id);return 'jumped';
        };
        f.send('Beta first');await f.tick(50);assert.equal(typeof release,'function');
        f.owner.matchField('target',true);f.send('Alpha second');await f.tick(50);
        assert.deepEqual(f.navigations,[2]);release();await flush();assert.deepEqual(f.navigations,[2]);
    } finally {release?.();f.dispose();}
});
