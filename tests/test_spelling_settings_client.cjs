'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const Spelling=require('../static/spelling-settings.js'),Scope=require('../static/browser-scope.js');
const copy=value=>JSON.parse(JSON.stringify(value));
const result=(enabled=false,language='',revision='a')=>({success:true,revision:revision.repeat(64),values:{enabled,language},
    native:{local:true,available:true,platform:'windows',reason:'',dictionaries:[{language:'pl-PL',name:'Polish'}]}});
function fixture({scope=['installation-A','1'],saved=new Map()}={}) {
    const requests=[],channels=[];let operation=0;
    const storage={getItem:key=>saved.get(key)??null,setItem:(key,value)=>saved.set(key,value)};
    const document=new EventTarget();document.documentElement={lang:'en'};document.getElementById=()=>null;
    document.querySelector=selector=>selector.includes('installation-id')?{content:scope[0]}:scope[1]?{content:scope[1]}:null;
    const window=new EventTarget();window.sessionStorage=storage;
    window.BroadcastChannel=class{constructor(name){this.name=name;this.messages=[];channels.push(this);}postMessage(value){this.messages.push(value);}close(){this.closed=true;}};
    document.defaultView=window;
    const api={operationId:()=>`spelling-operation-${++operation}`,
        request:(path,options)=>new Promise((resolve,reject)=>requests.push({path,options:options?copy(options):null,resolve,reject}))};
    const owner=()=>Spelling.create({api,document,t:key=>key,scope,storage});
    return {api,document,requests,channels,saved,storage,scope,owner};
}
test('lost save acknowledgement retains the exact account command across reload and retries its operation id and original revision',async()=>{
    const f=fixture(),first=f.owner();
    const reading=first.load();f.requests[0].resolve(result());await reading;
    const writing=first.setEnabled(true);const command=f.requests[1].options.json;
    f.requests[1].reject(Object.assign(new Error('Lost ACK'),{code:'transport_unavailable'}));await assert.rejects(writing);
    assert.deepEqual(JSON.parse(f.saved.get(Scope.key(f.scope,'spelling-settings',1))).records.pending,command);
    const reloaded=f.owner(),rereading=reloaded.load();f.requests[2].resolve(result(true,'','b'));await rereading;
    const retry=reloaded.setEnabled(true);assert.deepEqual(f.requests[3].options.json,command);
    assert.equal(f.requests[3].options.json.revision,'a'.repeat(64));
    f.requests[3].resolve(result(true,'','b'));await retry;
    assert.equal(JSON.parse(f.saved.get(Scope.key(f.scope,'spelling-settings',1))).records.pending,null);
    assert.equal(reloaded.state().values.enabled,true);
});
test('a GET started before a save cannot publish its stale result after the successful mutation',async()=>{
    const f=fixture(),owner=f.owner(),notifications=[];owner.subscribe(snapshot=>notifications.push(snapshot.revision));
    const initial=owner.load();f.requests[0].resolve(result());await initial;
    const stale=owner.load(),writing=owner.setEnabled(true);
    f.requests[2].resolve(result(true,'','b'));await writing;
    f.requests[1].resolve(result());await stale;
    assert.equal(owner.state().revision,'b'.repeat(64));assert.equal(owner.state().values.enabled,true);
    assert.deepEqual(notifications,['a'.repeat(64),'b'.repeat(64)]);
});
test('a GET started during a pending save cannot replace the mutation acknowledgement with an earlier server snapshot',async()=>{
    const f=fixture(),owner=f.owner(),notifications=[];owner.subscribe(snapshot=>notifications.push(snapshot.revision));
    const initial=owner.load();f.requests[0].resolve(result());await initial;
    const writing=owner.setEnabled(true),stale=owner.load();
    f.requests[1].resolve(result(true,'','b'));await writing;
    f.requests[2].resolve(result());await stale;
    assert.equal(owner.state().revision,'b'.repeat(64));assert.equal(owner.state().values.enabled,true);
    assert.deepEqual(notifications,['a'.repeat(64),'b'.repeat(64)]);
});
test('get reuses one document owner; account journals and broadcast channels are isolated, and guests request nothing',async()=>{
    const first=fixture(),owner=Spelling.get({...first,t:key=>key});
    assert.equal(Spelling.get({...first,t:key=>key}),owner);assert.equal(first.channels.length,1);
    const initial=owner.load();first.requests[0].resolve(result());await initial;
    const other=fixture({scope:['installation-A','2'],saved:first.saved}),otherOwner=Spelling.get({...other,t:key=>key});
    assert.notEqual(otherOwner,owner);assert.notEqual(other.channels[0].name,first.channels[0].name);
    const otherRead=otherOwner.load();other.requests[0].resolve(result(false,'en-GB','c'));await otherRead;
    const write=owner.setEnabled(true);first.requests[1].reject(new Error('Uncertain'));await assert.rejects(write);
    assert.equal(otherOwner.state().values.enabled,false);assert.equal(other.requests.length,1);
    const guest=fixture({scope:['installation-A','']});assert.equal(Spelling.get({...guest,t:key=>key}),null);
    assert.equal(guest.requests.length,0);assert.equal(guest.channels.length,0);
    first.channels[0].onmessage({data:{changed:true}});assert.equal(first.requests.length,3);
    first.requests[2].resolve(result(true,'','d'));await Promise.resolve();await Promise.resolve();
    first.document.defaultView.dispatchEvent(new Event('pagehide'));assert.equal(first.channels[0].closed,true);
});

test('blocked session storage does not prevent reading policy or initializing the editor, and prevents uncertain writes',async()=>{
    const f=fixture();Object.defineProperty(f.document.defaultView,'sessionStorage',{get(){throw new Error('Storage denied');}});
    const owner=Spelling.get({api:f.api,document:f.document,t:key=>key});assert.ok(owner);
    const read=owner.load();f.requests[0].resolve(result(true,'pl-PL'));await read;
    assert.equal(owner.state().values.enabled,true);
    await assert.rejects(owner.setEnabled(false),/spellSettings.storage/);
    assert.equal(f.requests.length,1);
});
