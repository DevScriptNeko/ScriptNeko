const {test} = require('node:test');
const assert = require('node:assert/strict');
const {collect} = require('../static/dialogue-query-client.js');

function page(rows, offset, snapshot = 'a'.repeat(64)) {
    return {success:true, matches:rows.slice(offset,offset+500), total:rows.length,
        offset, snapshot, next_offset:offset+500<rows.length?offset+500:null};
}
test('collects every page and binds subsequent reads to the first snapshot',async()=>{
    const rows=Array.from({length:1103},(_,id)=>({id})), calls=[];
    const result=await collect(async path=>{
        const args=new URL(path,'http://fixture').searchParams; calls.push(args);
        return page(rows,Number(args.get('offset')));
    },'/matches','matches',{edited_by:'Literal & name'});
    assert.deepEqual(result.matches,rows);
    assert.deepEqual(calls.map(p=>p.get('offset')),['0','500','1000']);
    assert.equal(calls[1].get('snapshot'),'a'.repeat(64));
    assert.equal(calls[2].get('edited_by'),'Literal & name');
});
test('conflict discards partial pages and restarts once, then exposes a busy dataset',async()=>{
    const old=Array.from({length:501},(_,id)=>({id}));let calls=0;
    const result=await collect(async()=>{
        calls++;
        if(calls===1)return page(old,0);
        if(calls===2)return {success:false,code:'conflict'};
        return page([{id:99}],0,'b'.repeat(64));
    },'/matches','matches');
    assert.deepEqual(result.matches,[{id:99}]);assert.equal(calls,3);
    calls=0;
    assert.equal((await collect(async()=>{calls++;return {success:false,code:'conflict'};},'/matches','matches')).code,'conflict');
    assert.equal(calls,2);
});
test('obsolete owner stops requesting pages and cannot publish its partial data',async()=>{
    let active=true,calls=0;
    const result=await collect(async()=>{calls++;active=false;return page([{id:1}],0);},'/matches','matches',{},()=>active);
    assert.equal(calls,1);assert.equal(result.code,'cancelled');assert.equal(result.matches,undefined);
});
test('network errors and invalid or truncated pages never become successful results',async()=>{
    const fail={success:false,code:'unavailable',error:'Offline'};
    assert.equal(await collect(async()=>fail,'/matches','matches'),fail);
    for(const bad of [
        {...page([{id:1}],0),total:2},
        {...page([{id:1}],0),next_offset:0},
        {...page([{id:1}],0),snapshot:null},
        {...page([{id:1}],0),offset:500},
        {...page([{id:1}],0),matches:[]},
    ]) assert.equal((await collect(async()=>bad,'/matches','matches')).code,'invalid_response');
});
