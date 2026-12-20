const test = require('node:test');
const assert = require('node:assert/strict');
const Controller = require('../static/dialogue-controller.js');
const Drafts = require('../static/edit-drafts.js');
function fixture(send = async () => ({success:false,error:'offline'})) {
    const values=new Map(),storage={getItem:k=>values.get(k),setItem:(k,v)=>values.set(k,v)};
    const drafts = new Drafts({storage,key:'test',scope:['installation','1','project'],id:()=>'dialogue-receipt-001'});
    const controller = new Controller({drafts, send});
    controller.acceptFile(controller.beginFile({file_key:'first'}), [1,2,3].map(id=>({id,revision:0,project_id:'project',document_id:'document'})));
    controller.select(0); return controller;
}
test('only newest file load can select entries, including empty files', () => {
    const c=fixture(); const stale=c.beginFile({file_key:'old'}), current=c.beginFile({file_key:'new'});
    assert.equal(c.acceptFile(stale,[{id:9}]),false);
    assert.equal(c.acceptFile(current,[]),true); assert.equal(c.current,null);
    assert.equal(c.select(0),null);assert.equal(c.adjacent(1),-1);
});
test('TM and AI discard results after navigation, file changes and newer requests', () => {
    const c=fixture(); const tm=c.task('tm'), ai=c.task('ai');
    assert.equal(tm.isCurrent(),true); c.select(1);
    assert.equal(tm.isCurrent(),false); assert.equal(ai.signal.aborted,true);
    c.select(0); assert.equal(ai.isCurrent(),false); // same entry again is still a new view
    const first=c.task('ai'), second=c.task('ai');
    assert.equal(first.isCurrent(),false);assert.equal(second.isCurrent(),true);
    c.beginFile({file_key:'next'}); assert.equal(second.isCurrent(),false);
});
test('filtered navigation preserves position at both ends', () => {
    const c=fixture(); assert.equal(c.adjacent(-1),-1);
    assert.equal(c.adjacent(1,entry=>entry.id===3),2);
    c.select(2); assert.equal(c.adjacent(1),-1); assert.equal(c.index,2);
});
test('debounce owns its timer; navigation preserves drafts and late receipts preserve newer revisions', async () => {
    let finish; const c=fixture(()=>new Promise(resolve=>{finish=resolve;}));
    const scheduled=new Map();let id=0,flushes=0;
    c.schedule=callback=>{scheduled.set(++id,callback);return id;};c.cancel=id=>scheduled.delete(id);
    c.input(c.current,'a',()=>flushes++); c.input(c.current,'ab',()=>flushes++);
    assert.equal(scheduled.size,1);[...scheduled.values()][0](); assert.equal(flushes,1);
    const entry=c.current, pending=c.save(entry,'ab');
    c.select(1); c.input(c.current,'other',()=>{});
    entry.revision=2;entry.target_text='remote';
    finish({success:true,operation_id:'dialogue-receipt-001',entries:[{id:1,project_id:'project',document_id:'document',revision:1,target_text:'ab'}]}); await pending;
    assert.equal(c.current.id,2);assert.equal(c.drafts.get(2).content,'other');
    assert.equal(entry.target_text,'remote'); c.dispose();assert.equal(c.timer,null);
});
