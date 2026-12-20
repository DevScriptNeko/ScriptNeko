'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm');
const Lifetime=require('../static/editor-lifetime.js');
const source=fs.readFileSync(path.join(__dirname,'../static/editor-preferences.js'),'utf8');
const flush=async()=>{for(let i=0;i<12;i++)await Promise.resolve();};
function fixture({guest=false}={}) {
    const context={Error,HTMLElement:class {}};vm.runInNewContext(source,context);
    const elements=new Map(['tgt-ta','settings-spellcheck-toggle','editor-options-spellcheck','ed-toast'].map(id=>[id,{value:'',checked:false,disabled:false,spellcheck:false,lang:'pl',textContent:'',className:''}]));
    const classes=new Set(),timers=new Map(),listeners=new Set(),reads=[],writes=[],overlay=[];let next=0,snapshot=null;
    const clock={setTimeout(fn){const id=++next;timers.set(id,fn);return id;},clearTimeout(id){timers.delete(id);},setInterval(){throw Error('Unexpected polling');},clearInterval(){}};
    const document=new EventTarget();document.getElementById=id=>elements.get(id)||null;document.querySelector=()=>null;
    document.body={dataset:{},classList:{contains:name=>classes.has(name),toggle(name,value){if(value)classes.add(name);else classes.delete(name);}}};
    document.documentElement={style:{setProperty(){}}};document.activeElement=document.body;
    const spelling={state:()=>snapshot,load:()=>new Promise((resolve,reject)=>reads.push({resolve,reject})),
        setEnabled:enabled=>new Promise((resolve,reject)=>writes.push({enabled,resolve,reject})),
        subscribe(fn){listeners.add(fn);return()=>listeners.delete(fn);}};
    const preferences=context.ScriptNekoEditorPreferences.create({document,createLifetime:()=>Lifetime.create(clock),spelling:guest?null:spelling,targetLocale:'pl',
        readPreference:key=>{assert.notEqual(key,'editor_spellcheck');return null;},writePreference:key=>assert.notEqual(key,'editor_spellcheck'),readGlobal:()=>null,writeGlobal(){},
        t:key=>key,spellcheckOverlay:(enabled,language)=>overlay.push({enabled,language}),refreshTags(){},refreshCounters(){},markCommentsSeen:async()=>{}});
    preferences.start();
    const publish=(enabled,language='')=>{snapshot={values:{enabled,language}};for(const listener of listeners)listener();};
    return {preferences,reads,writes,overlay,elements,listeners,publish,
        reply:async(index,enabled,language='')=>{publish(enabled,language);reads[index].resolve(snapshot);await flush();},
        dispose(){preferences.dispose();assert.equal(listeners.size,0);assert.equal(timers.size,0);}};
}
test('account spelling applies to editor and browser overlay, and automatic language restores the project locale',async()=>{
    const f=fixture();try {
        assert.equal(f.elements.get('editor-options-spellcheck').disabled,true);
        await f.reply(0,true,'en-GB');
        assert.equal(f.elements.get('tgt-ta').spellcheck,true);assert.equal(f.elements.get('tgt-ta').lang,'en-GB');
        assert.equal(f.elements.get('editor-options-spellcheck').disabled,false);
        f.publish(true,'');assert.equal(f.elements.get('tgt-ta').lang,'pl');
        assert.deepEqual(f.overlay.at(-1),{enabled:true,language:'pl'});
    }finally{f.dispose();}
});
test('a failed quick toggle retains the acknowledged account value and does not create a separate project setting',async()=>{
    const f=fixture();try {
        await f.reply(0,false);f.preferences.toggleSpellcheck(true);f.preferences.toggleSpellcheck(true);
        assert.equal(f.writes.length,1);assert.equal(f.writes[0].enabled,true);
        assert.equal(f.elements.get('editor-options-spellcheck').disabled,true);
        assert.equal(f.elements.get('editor-options-spellcheck').checked,true);
        f.writes[0].reject(new Error('Save failed'));await flush();
        assert.equal(f.elements.get('tgt-ta').spellcheck,false);assert.equal(f.elements.get('editor-options-spellcheck').disabled,false);
        assert.equal(f.elements.get('editor-options-spellcheck').checked,false);
        assert.equal(f.elements.get('ed-toast').textContent,'Save failed');
    }finally{f.dispose();}
});
test('suspended settings reads cannot update the hidden editor; resume adopts current account preferences',async()=>{
    const f=fixture();try {
        f.preferences.suspend();assert.equal(f.listeners.size,0);
        await f.reply(0,true,'en-US');assert.equal(f.elements.get('tgt-ta').spellcheck,false);
        f.preferences.resume();assert.equal(f.listeners.size,1);
        assert.equal(f.elements.get('tgt-ta').lang,'en-US');assert.equal(f.elements.get('tgt-ta').spellcheck,true);
        await f.reply(1,false);assert.equal(f.elements.get('tgt-ta').spellcheck,false);
    }finally{f.dispose();}
});
test('a pending account write survives suspension and is applied on resume without duplicating it',async()=>{
    const f=fixture();try {
        await f.reply(0,false);f.preferences.toggleSpellcheck(true);f.preferences.suspend();
        f.publish(true,'en-US');f.writes[0].resolve();await flush();
        assert.equal(f.elements.get('tgt-ta').spellcheck,false);
        f.preferences.resume();assert.equal(f.elements.get('tgt-ta').spellcheck,true);assert.equal(f.writes.length,1);
        await f.reply(1,true,'en-US');assert.equal(f.elements.get('editor-options-spellcheck').disabled,false);
    }finally{f.dispose();}
});
test('guest spelling stays temporary and uses the target language without an account request',()=>{
    const f=fixture({guest:true});try {
        assert.equal(f.reads.length,0);assert.equal(f.elements.get('editor-options-spellcheck').disabled,false);
        f.preferences.toggleSpellcheck(true);assert.equal(f.elements.get('tgt-ta').spellcheck,true);assert.equal(f.elements.get('tgt-ta').lang,'pl');
        assert.equal(f.writes.length,0);
    }finally{f.dispose();}
    const next=fixture({guest:true});try{assert.equal(next.elements.get('tgt-ta').spellcheck,false);}finally{next.dispose();}
});
