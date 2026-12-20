/* Real browser owners, generated BAT and fake transports only; no Luna process. */
'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const Lifetime=require('../static/editor-lifetime.js');
const flush=async()=>{for(let index=0;index<16;index++)await Promise.resolve();};
const token='synthetic-signed-luna-launch-capability';
function fixture(url='http://127.0.0.1:20378/editor/Fixture/?project_id='+ 'a'.repeat(32),validate=async()=>({success:true})){
    const nodes=new Map(),timers=new Map(),requests=[],sockets=[],downloads=[];let next=0,pendingBlob;
    const clock={setTimeout(callback,delay){const id=++next;timers.set(id,{callback,delay});return id;},clearTimeout(id){timers.delete(id);},setInterval(){throw Error('Unexpected interval');},clearInterval(){}};
    const document=new EventTarget();
    document.getElementById=id=>{
        if(id==='overlay-settings-menu')return null;
        if(!nodes.has(id))nodes.set(id,Object.assign(new EventTarget(),{value:'',checked:false,textContent:'',style:{display:'none'},classList:{add(){},remove(){},toggle(){}},contains:()=>false,hidePopover(){},setAttribute(){},removeAttribute(){}}));
        return nodes.get(id);
    };
    document.querySelector=()=>null;document.querySelectorAll=()=>[];
    document.body={appendChild(){}};document.createElement=()=>({click(){downloads.push(pendingBlob);},remove(){}});
    class ObjectURL extends URL {static createObjectURL(blob){pendingBlob=blob;return 'blob:fixture';}static revokeObjectURL(){}}
    const window=Object.assign(new EventTarget(),{location:new URL(url),history:{state:null,replaceState(_state,_unused,value){window.location=new URL(value);}}});
    const context={URL:ObjectURL,URLSearchParams,Blob,btoa};
    for(const file of ['editor-devices.js','editor-hook.js'])vm.runInNewContext(fs.readFileSync(path.join(__dirname,'../static/',file),'utf8'),context);
    const preferences=new Map([['hook_host','127.0.0.1'],['hook_port','2333']]);
    const shared={document,createLifetime:()=>Lifetime.create(clock),readPreference:key=>preferences.get(key)??null,writePreference:(key,value)=>preferences.set(key,value),t:key=>key,toast(){}};
    const devices=context.ScriptNekoEditorDevices.create({...shared,window,folder:'Fixture',projectId:'a'.repeat(32),serverPython:'C:\\Host\\python.exe',serverAppDir:'C:\\Host\\app',serverDataDir:'C:\\Host\\data',localAllowed:true,
        language:()=> 'en',spellcheckEnabled:()=>false,prepareHookSettings(){},openPiP:async()=>{},openStandalone(){},request:async(...args)=>{
            requests.push(args);
            if(args[0]==='/local-devices/credentials')return {success:true,token,hook_client:'# fixture hook client'};
            if(args[0]==='/local-devices/luna-launch-intent')return validate();
            throw Error('Unexpected request');
        }});
    const hook=context.ScriptNekoEditorHook.create({...shared,launchIntent:()=>devices.consumeLunaLaunchIntent(),
        openSocket(url){const socket={url,readyState:1,close(){this.readyState=3;}};sockets.push(socket);return socket;},readIndex:async()=>({success:true,entries:[]}),captureNavigation:()=>()=>true,navigate:async()=> 'missing',onError(){}});
    return {nodes,window,requests,sockets,downloads,timers,preferences,devices,hook,dispose(){hook.dispose();devices.dispose();assert.equal(timers.size,0);}};
}

test('ordinary visits and old overlay flags open no Luna sockets until enabled',async()=>{
    for(const suffix of ['', '&overlay=1', '&luna_launch=1', '#luna_launch=1']){
        const f=fixture('http://127.0.0.1:20378/editor/Fixture/?project_id='+ 'a'.repeat(32)+suffix);
        try {
            f.hook.start();await flush();
            assert.equal(f.requests.length,0);assert.equal(f.sockets.length,0);assert.equal(f.timers.size,0);
            f.hook.enable(true);assert.equal(f.sockets.length,1);
            assert.equal(f.sockets[0].url,'ws://127.0.0.1:2333/api/ws/text/origin');
        } finally {f.dispose();}
    }
});

test('explicit sync preference survives visits and disabling it is remembered',async()=>{
    const f=fixture();
    try {
        f.hook.start();await flush();assert.equal(f.sockets.length,0);
        f.hook.enable(true);assert.equal(f.preferences.get('hook_enabled'),'1');
        f.hook.suspend();f.hook.resume();await flush();
        assert.equal(f.sockets.length,2);assert.equal(f.nodes.get('hook-enabled-toggle').checked,true);
        f.hook.enable(false);assert.equal(f.preferences.get('hook_enabled'),'0');
        f.hook.suspend();f.hook.resume();await flush();assert.equal(f.sockets.length,2);
    } finally {f.dispose();}
    const g=fixture();
    try {
        g.preferences.set('hook_enabled','1');g.hook.start();await flush();
        assert.equal(g.sockets.length,1);assert.equal(g.nodes.get('hook-enabled-toggle').checked,true);
    } finally {g.dispose();}
});

test('the downloaded BAT carries a limited launch capability consumed by this page and preserves Luna executable/Exec',async()=>{
    const creator=fixture();let editorUrl;
    try {
        creator.nodes.set('launch-luna-path',{value:'C:\\Program Files\\LunaTranslator\\LunaTranslator.exe'});
        creator.nodes.set('launch-luna-exec',{value:'1785603066.5248275_88c8'});
        await creator.devices.downloadGameLauncher();
        assert.equal(creator.downloads.length,1);
        assert.equal(creator.requests[0][2].scope,'luna-launch');
        const bat=await creator.downloads[0].text();
        assert.ok(bat.includes('set "LUNA=C:\\Program Files\\LunaTranslator\\LunaTranslator.exe"'));
        assert.ok(bat.includes('set "LUNAEXEC=1785603066.5248275_88c8"'));
        editorUrl=bat.match(/set "EDITOR_URL=(.*)"/)[1].replace('%PORT%','20378');
        assert.equal(new URL(editorUrl).hash,'#luna_launch='+token);
    } finally {creator.dispose();}
    const launched=fixture(editorUrl);
    try {
        launched.hook.start();await flush();launched.hook.start();await flush();
        assert.equal(launched.requests.length,1);assert.equal(launched.requests[0][0],'/local-devices/luna-launch-intent');
        assert.equal(launched.requests[0][2].token,token);assert.equal(launched.sockets.length,1);assert.equal(launched.window.location.hash,'');
        launched.hook.suspend();launched.devices.suspend();launched.hook.resume();launched.devices.resume();await flush();
        assert.equal(launched.sockets.length,2);assert.equal(launched.sockets[0].onclose,null);assert.equal(launched.timers.size,0);
    } finally {launched.dispose();}
});

test('denied, disposed and suspended launch receipts cannot create a delayed connection',async()=>{
    for(const ending of ['denied','dispose','suspend']){
        let resolve;
        const f=fixture('http://127.0.0.1:20378/editor/Fixture/#luna_launch='+token,()=>new Promise(done=>{resolve=done;}));
        try {
            f.hook.start();await flush();assert.equal(typeof resolve,'function');assert.equal(f.window.location.hash,'');
            if(ending==='dispose'){f.hook.dispose();f.devices.dispose();}
            else if(ending==='suspend'){f.hook.suspend();f.devices.suspend();f.hook.resume();f.devices.resume();}
            resolve({success:ending!=='denied'});await flush();assert.equal(f.sockets.length,0);assert.equal(f.timers.size,0);
        } finally {f.dispose();}
    }
});
