const test=require('node:test');
const assert=require('node:assert/strict');
const {create}=require('../static/overlay-window-client.js');
const id='a'.repeat(32), registration={success:true,window_id:id,title:`ScriptNeko Overlay [${id}]`};
const deferred=()=>{let resolve;const promise=new Promise(r=>resolve=r);return {promise,resolve};};
const flush=()=>new Promise(resolve=>setImmediate(resolve));
function setup(api) {
    const timers=new Map(),titles=[],errors=[],disposals=[];let next=0;
    const client=create({api,setTitle:v=>titles.push(v),onError:v=>errors.push(v),
        sendDisposal:(...v)=>disposals.push(v),schedule:fn=>{timers.set(++next,fn);return next;},cancel:id=>timers.delete(id)});
    const tick=async()=>{const work=[...timers.values()];timers.clear();for(const fn of work)fn();await flush();};
    return {client,timers,titles,errors,disposals,tick};
}
test('serial latest intent; a pending discovery never restores obsolete settings',async()=>{
    const first=deferred(),calls=[];
    const s=setup(async(path,method,body)=>{
        calls.push(body);if(!body.action)return registration;
        if(calls.length===2)return first.promise;
        return {success:true,window_id:id,...body};
    });
    s.client.style(40,true);await s.client.start();await s.tick();
    s.client.style(70,false);s.client.style(95,true);s.client.move(-10,20);await s.tick();
    assert.equal(calls.length,2);
    first.resolve({success:false,code:'window_pending'});await flush();await s.tick();await s.tick();
    assert.deepEqual(calls,[{}, {action:'style',opacity:40,frameless:true}, {action:'style',opacity:95,frameless:true},{action:'move',x:-10,y:20}]);
    assert.deepEqual(s.titles,[registration.title]);assert.deepEqual(s.errors,[]);
});
test('close is immediate while a style request is pending; no delayed retry',async()=>{
    const pending=deferred();const s=setup(async(path,method,body)=>body.action?pending.promise:registration);
    s.client.style(70,true);await s.client.start();await s.tick();s.client.dispose('close');
    assert.deepEqual(s.disposals,[[`/local-overlay-windows/${id}`,{action:'close'}]]);
    pending.resolve({success:false,code:'window_pending'});await flush();
    s.client.style(80,false);s.client.dispose();await s.tick();
    assert.equal(s.disposals.length,1);assert.equal(s.timers.size,0);assert.deepEqual(s.errors,[]);
});
test('late registration after navigation is released without changing title',async()=>{
    const pending=deferred();const s=setup(()=>pending.promise);const started=s.client.start();
    s.client.dispose();pending.resolve(registration);await started;
    assert.deepEqual(s.disposals,[[`/local-overlay-windows/${id}`,{action:'release'}]]);
    assert.deepEqual(s.titles,[]);
});
test('wrong identity and OS/network failures are surfaced without automatic replay',async()=>{
    for(const result of [{success:true,window_id:'b'.repeat(32)},{success:false,code:'unavailable',error:'OS failure'}]) {
        let calls=0;const s=setup(async()=>++calls===1?registration:result);
        s.client.style(70,true);await s.client.start();await s.tick();await s.tick();
        assert.equal(calls,2);assert.equal(s.errors.length,1);
    }
    const s=setup(async()=>({...registration,title:'Unrelated title'}));await s.client.start();
    assert.equal(s.errors.length,1);assert.deepEqual(s.titles,[]);
});
test('discovery retry is bounded',async()=>{
    let calls=0;const s=setup(async()=>++calls===1?registration:{success:false,code:'window_pending'});
    s.client.style(70,true);await s.client.start();for(let i=0;i<20;i++)await s.tick();
    assert.equal(calls,12);assert.equal(s.errors.length,1);assert.equal(s.timers.size,0);
});
test('continuous drag coalesces positions without postponing the pending timer',async()=>{
    const calls=[];const s=setup(async(path,method,body)=>{calls.push(body);return body.action?{success:true,window_id:id,...body}:registration;});
    await s.client.start();await s.tick();
    s.client.move(1,2);const timer=[...s.timers.keys()][0];
    s.client.move(3,4);s.client.move(5,6);
    assert.deepEqual([...s.timers.keys()],[timer]);await s.tick();
    assert.deepEqual(calls.at(-1),{action:'move',x:5,y:6});
});
