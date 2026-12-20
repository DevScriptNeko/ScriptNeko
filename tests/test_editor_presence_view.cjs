'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const PresenceView=require('../static/editor-presence-view.js');
const Lifetime=require('../static/editor-lifetime.js');

function fixture(){
    const dots=new Map(['a.json','b.json','c.json'].map(key=>[key,{innerHTML:''}]));
    const rows=[...dots].map(([key,value])=>({getAttribute:()=>key,querySelector:()=>value}));
    const document=Object.assign(new EventTarget(),{getElementById:()=>null,querySelectorAll:()=>rows});
    const window=Object.assign(new EventTarget(),{setTimeout,clearTimeout,setInterval,clearInterval});
    let selected='a.json';
    const view=PresenceView.create({document,window,loggedIn:true,createLifetime:()=>Lifetime.create(window),
        fileKey:()=>selected,entryId:()=>null,connected:()=>true,wave:async()=>true,openChat:async()=>{},
        t:key=>key,esc:text=>text.replaceAll('&','&amp;').replaceAll('"','&quot;'),toast:()=>{}});
    const self=Object.freeze({participant_id:'user:1',name:'Self',color:'#112233',file_key:'a.json'});
    const other=Object.freeze({participant_id:'user:2',name:'Other',color:'#445566',file_key:'a.json'});
    return {view,dots,self,other,select:key=>{selected=key;view.files();}};
}

test('own file activity follows the local selection without waiting for a server snapshot',()=>{
    const f=fixture(),snapshot=Object.freeze([f.self,f.other]);
    f.view.update(snapshot,'user:1');f.select('b.json');
    assert.match(f.dots.get('b.json').innerHTML,/title="Self"/);
    assert.doesNotMatch(f.dots.get('a.json').innerHTML,/title="Self"/);
    assert.match(f.dots.get('a.json').innerHTML,/title="Other"/);
    assert.equal(snapshot[0].file_key,'a.json');
    f.view.dispose();
});

test('a delayed own snapshot cannot move the local marker back or predict another participant',()=>{
    const f=fixture();f.view.update([f.self,f.other],'user:1');f.select('b.json');f.select('c.json');
    f.view.update([Object.freeze({...f.self,file_key:'b.json'}),Object.freeze({...f.other,file_key:'b.json'})],'user:1');
    assert.match(f.dots.get('c.json').innerHTML,/title="Self"/);
    assert.doesNotMatch(f.dots.get('b.json').innerHTML,/title="Self"/);
    assert.match(f.dots.get('b.json').innerHTML,/title="Other"/);
    assert.equal(f.dots.get('a.json').innerHTML,'');f.view.dispose();
});

test('no own marker is invented before identity confirmation or after disconnect',()=>{
    const f=fixture();f.view.update([f.self,f.other],null);f.select('b.json');
    assert.equal(f.dots.get('b.json').innerHTML,'');
    f.view.update([f.self,f.other],'user:1');assert.match(f.dots.get('b.json').innerHTML,/title="Self"/);
    f.view.update([],null);f.select('c.json');
    assert.ok([...f.dots.values()].every(dot=>dot.innerHTML===''));f.view.dispose();
});

test('suspended and disposed views cannot repaint delayed activity',()=>{
    const f=fixture();f.view.update([f.self],'user:1');const before=f.dots.get('a.json').innerHTML;
    f.view.suspend();f.select('b.json');assert.equal(f.dots.get('a.json').innerHTML,before);
    f.view.resume();f.view.files();assert.match(f.dots.get('b.json').innerHTML,/title="Self"/);
    f.view.dispose();f.view.update([],null);f.select('c.json');
    assert.match(f.dots.get('b.json').innerHTML,/title="Self"/);assert.equal(f.dots.get('c.json').innerHTML,'');
});
