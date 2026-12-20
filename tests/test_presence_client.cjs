const test=require('node:test'),assert=require('node:assert/strict');
const {create}=require('../static/presence-client.js');
const projectId='a'.repeat(32),stream='b'.repeat(32),sub='c'.repeat(32);
const row={participant_id:'user:1',name:'Same name',color:'#123456',user_id:1,is_admin:true,file_key:null,document_id:null,entry_id:null};
const snapshot=(subscription_id=sub,revision=1,users=[row])=>({project_id:projectId,stream_id:stream,subscription_id,revision,users});
const ack=(subscription_id=sub)=>({success:true,project_id:projectId,stream_id:stream,subscription_id,participant_id:'user:1',snapshot:snapshot(subscription_id)});
function setup(){
    const calls=[],updates=[],errors=[];let joins=0;
    const socket={connected:true,timeout(){return this;},emit(event,body,callback){calls.push({event,body,callback});}};
    const client=create({socket,projectId,onSnapshot:r=>updates.push(r),onError:e=>errors.push(e),onJoined:()=>joins++});
    return {calls,updates,errors,socket,client,get joins(){return joins;}};
}
test('project hints require their current project and a connected socket',()=>{
    const s=setup();
    assert.equal(s.client.projectEvent({project_id:projectId}),true);
    for(const data of [null,{}, {project_id:'d'.repeat(32)}, {project_folder:projectId}])
        assert.equal(s.client.projectEvent(data),false);
    s.socket.connected=false;
    assert.equal(s.client.projectEvent({project_id:projectId}),false);
});
test('malformed or failed join ACK never enables selections',async()=>{
    for(const bad of [undefined,{}, {success:false}, {...ack(),project_id:'d'.repeat(32)}, {...ack(),snapshot:null}]){
        const s=setup(),pending=s.client.connect();s.calls[0].callback(null,bad);assert.equal(await pending,false);
        await s.client.select('f'.repeat(32),1);assert.equal(s.calls.length,1);assert.equal(s.joins,0);assert.equal(s.errors.length,1);
    }
});
test('early snapshot is applied after verified ACK, stale and foreign snapshots are ignored',async()=>{
    const s=setup(),pending=s.client.connect();s.client.accept(snapshot(sub,4,[{...row,entry_id:4}]));
    s.calls[0].callback(null,ack());await pending;
    assert.equal(s.client.revision,4);assert.equal(s.updates.at(-1)[0].entry_id,4);
    for(const bad of [snapshot(sub,2),snapshot('d'.repeat(32),100),{...snapshot(sub,200),stream_id:'e'.repeat(32)}, {...snapshot(sub,300),users:[{name:'bad'}]}])s.client.accept(bad);
    assert.equal(s.client.revision,4);assert.equal(s.updates.at(-1)[0].entry_id,4);
});
test('late join and snapshots cannot restore a disconnected generation',async()=>{
    const s=setup(),old=s.client.connect();s.client.disconnect();const latest=s.client.connect();
    s.calls[1].callback(null,ack('d'.repeat(32)));await latest;
    s.calls[0].callback(null,ack());assert.equal(await old,false);
    s.client.accept(snapshot(sub,900));assert.equal(s.client.subscriptionId,'d'.repeat(32));assert.equal(s.client.revision,1);
    s.socket.connected=false;s.client.disconnect();s.client.accept(snapshot('d'.repeat(32),1000));
    assert.equal(s.client.revision,-1);assert.deepEqual(s.updates.at(-1),[]);
});
test('selections require scoped confirmation and late errors do not affect newer selection',async()=>{
    const s=setup(),joined=s.client.connect();s.calls[0].callback(null,ack());await joined;
    const first=s.client.select('d'.repeat(32),1),second=s.client.select('d'.repeat(32),2);
    assert.equal(s.calls[1].body.selection_revision,1);assert.equal(s.calls[2].body.selection_revision,2);
    s.calls[1].callback(null,{success:false,error:'Old failure'});await first;assert.deepEqual(s.errors,[]);
    s.calls[2].callback(null,{success:true,project_id:projectId,subscription_id:sub,selection_revision:2});await second;
    assert.deepEqual(s.errors,[]);
    const third=s.client.select('d'.repeat(32),3);s.calls[3].callback(null,{success:true});await third;assert.equal(s.errors.length,1);
});
test('wave is scoped to participant identity and is never automatically replayed',async()=>{
    const s=setup(),joined=s.client.connect();s.calls[0].callback(null,ack());await joined;
    const wave=s.client.wave('user:2');assert.equal(s.calls[1].body.to_participant_id,'user:2');
    s.calls[1].callback(new Error('timeout'));assert.equal(await wave,false);assert.equal(s.calls.length,2);
    assert.equal(await s.client.wave('Display name'),false);assert.equal(s.calls.length,2);
});
test('AI participants are readonly batch identities and cannot become the signed-in participant',async()=>{
    const s=setup(),joined=s.client.connect();s.calls[0].callback(null,ack());await joined;
    const ai={participant_id:'ai:'+'f'.repeat(32)+':proofreader',kind:'ai',resource_kind:'dialogues',role:'proofreader',name:'AI proofreader',color:'#60a5fa',user_id:null,is_admin:false,file_key:'a.json',document_id:'d'.repeat(32),entry_id:null,entry_ids:[1,2]};
    s.client.accept(snapshot(sub,2,[row,ai]));assert.equal(s.updates.at(-1).length,2);assert.deepEqual(s.updates.at(-1)[1].entry_ids,[1,2]);
    for(const bad of [{...ai,user_id:2},{...ai,is_admin:true},{...ai,entry_id:1},{...ai,entry_ids:[1,1]},{...ai,entry_ids:[-1]},{...ai,role:'translator'},{...ai,kind:'human'}])s.client.accept(snapshot(sub,3,[bad]));
    assert.equal(s.client.revision,2);assert.equal(await s.client.wave(ai.participant_id),false);assert.equal(s.calls.length,1);
    const forged=setup(),attempt=forged.client.connect();forged.calls[0].callback(null,{...ack(),participant_id:ai.participant_id});assert.equal(await attempt,false);
});
test('graphics AI presence is typed, bounded and never a human dialogue selection',async()=>{
 const s=setup(),joined=s.client.connect();s.calls[0].callback(null,ack());await joined;
 const ai={participant_id:'ai:'+'f'.repeat(32)+':lore',kind:'ai',resource_kind:'graphics',role:'lore',name:'AI lore',color:'#34d399',user_id:null,is_admin:false,file_key:'',document_id:null,entry_id:null,entry_ids:[],graphic_id:'d'.repeat(32),graphic_ids:['d'.repeat(32)]};
 s.client.accept(snapshot(sub,2,[row,ai]));assert.equal(s.updates.at(-1).length,2);
 for(const bad of [null,{...ai,resource_kind:'dialogues'},{...ai,entry_ids:[1]},{...ai,document_id:'a'.repeat(32)},{...ai,graphic_ids:[ai.graphic_id,ai.graphic_id]},{...ai,graphic_id:null},{...ai,user_id:1}])s.client.accept(snapshot(sub,3,[bad]));
 assert.equal(s.client.revision,2);assert.equal(await s.client.wave(ai.participant_id),false);
 assert.equal(require('../static/presence-client.js').snapshot(projectId)[1].graphic_id,ai.graphic_id);
 s.client.disconnect();assert.deepEqual(require('../static/presence-client.js').snapshot(projectId),[]);
});

test('coordinator model activity is delivered for dialogues and graphics without human interaction rights',async()=>{
 const s=setup(),joined=s.client.connect();s.calls[0].callback(null,ack());await joined;
 const coordinator={participant_id:'ai:'+'f'.repeat(32)+':coordinator',kind:'ai',role:'coordinator',name:'AI coordinator',color:'#fb7185',user_id:null,is_admin:false};
 const dialogue={...coordinator,resource_kind:'dialogues',file_key:'a.json',document_id:'d'.repeat(32),entry_id:1,entry_ids:[1]};
 s.client.accept(snapshot(sub,2,[row,dialogue]));assert.equal(s.updates.at(-1)[1].role,'coordinator');assert.equal(await s.client.wave(dialogue.participant_id),false);
 const graphic={...coordinator,resource_kind:'graphics',file_key:'',document_id:null,entry_id:null,entry_ids:[],graphic_id:'d'.repeat(32),graphic_ids:['d'.repeat(32)]};
 s.client.accept(snapshot(sub,3,[row,graphic]));assert.equal(s.updates.at(-1)[1].resource_kind,'graphics');assert.equal(await s.client.wave(graphic.participant_id),false);
 assert.equal(s.calls.length,1);
});
