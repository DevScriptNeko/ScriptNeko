'use strict';
const test=require('node:test');
const assert=require('node:assert/strict');
const Exports=require('../static/game-assets-export.js');

const project='a'.repeat(32), operation='b'.repeat(32);
const ready=(name='game/script.rpy')=>({
    kind:'export',state:'ready',project:{id:project},revision:3,selection:{include_images:true},
    source_import_id:'c'.repeat(32),import_id:operation,outputs:[{name,size:32,sha256:'1'.repeat(64)}],
});
const zip=(language='scriptneko_pl',mime='application/zip')=>new Response('PK',{
    headers:{'Content-Type':mime,'X-ScriptNeko-Language':language},
});

test('RenPy only sends a ready local receipt ID through the CSRF-aware raw transport',async()=>{
    const calls=[];
    const client=Exports.createClient({api:{raw:async(...args)=>{calls.push(args);return zip();}}});
    const signal=new AbortController().signal;
    const result=await client.renpyLanguage(ready(),signal);
    assert.equal(result.name,'scriptneko_pl.zip');
    assert.deepEqual(calls,[[ '/api/v1/local-game-library/projects/'+project+'/exports/'+operation+'/renpy-language',
        {method:'POST',redirect:'error',signal} ]]);
    for(const invalid of [{...ready(),state:'preparing'},ready('game/script.rpyc'),ready('game/tl/en/script.rpy'),
        ready('../script.rpy'),{...ready(),outputs:[...ready().outputs,...ready('game/main.rpa').outputs]}]){
        await assert.rejects(client.renpyLanguage(invalid));
    }
    assert.equal(calls.length,1);
});

test('Only a trusted ZIP and a restricted language name can be downloaded',async()=>{
    for(const response of [zip('scriptneko_pl','text/html'),zip('../file'),zip('scriptneko_en.exe'),new Response('')]){
        const client=Exports.createClient({api:{raw:async()=>response}});
        await assert.rejects(client.renpyLanguage(ready()),{code:'gameAssets.invalidReceipt'});
    }
    for(const [code,expected] of [
        ['renpy_repeated','renpyRepeated'],['renpy_conflict','renpyConflict'],['renpy_empty','renpyEmpty'],
        ['renpy_unsupported','renpyUnsupported'],['renpy_mixed','renpyMixed'],['source_changed','renpyChanged'],
        ['unknown','exportFailed'],
    ]){
        const client=Exports.createClient({api:{raw:async()=>Response.json({code,error:'private path'},{status:400})}});
        await assert.rejects(client.renpyLanguage(ready()),{code:'gameAssets.'+expected});
    }
});

class Element extends EventTarget{
    constructor(){super();this.style={};this.dataset={};this.children=[];this.classList={contains:()=>true};}
    append(...items){this.children.push(...items);}
    replaceChildren(...items){this.children=items;}
    setAttribute(name,text){this[name]=text;}
    click(){this.dispatchEvent(new Event('click'));}
    remove(){}
}
const settle=()=>new Promise(resolve=>setImmediate(resolve));
test('The extra button keeps regular downloads, starts only on click and prevents duplicate deliveries',async()=>{
    const nodes={},document=new EventTarget(),window=new EventTarget(),created=[];
    document.createElement=()=>new Element();
    document.getElementById=id=>nodes[id]??=new Element();
    document.body=new Element();
    window.AbortController=AbortController;
    window.MutationObserver=class{observe(){}disconnect(){}};
    window.URL={createObjectURL:blob=>{created.push(blob);return 'blob:test';},revokeObjectURL:()=>{}};
    window.setTimeout=callback=>callback();
    let calls=0;
    const api={operationId:()=>operation,request:async path=>path.endsWith('/game-assets')?{available:true}:ready(),
        raw:async()=>{calls++;return zip();}};
    const view=Exports.mount({document,window,api,projectId:project,actorId:1,isAdmin:true,translate:key=>key});
    await settle();
    await view.start();
    const [regular,extra,details]=nodes['native-game-export-files'].children;
    assert.match(regular.href,/\/bundle$/);
    assert.ok(details);
    assert.equal(calls,0);
    const [button,note]=extra.children;
    assert.equal(note.textContent,'gameAssets.renpyHint');
    button.click();button.click();await settle();
    assert.equal(calls,1);
    assert.equal(created.length,1);
    assert.equal(document.body.children[0].download,'scriptneko_pl.zip');
    assert.equal(note.textContent,'gameAssets.renpyInstall');
    assert.equal(button.disabled,false);
    view.dispose();
});
