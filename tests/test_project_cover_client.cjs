/* Cover UI exercises immutable multipart commands and acknowledgments without live data. */
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {webcrypto}=require('node:crypto');
const {create}=require('../static/project-cover.js');

class Node extends EventTarget {
    constructor(){super();this.hidden=false;this.disabled=false;this.value='';this.src='';this.dataset={};this.files=[];this.attributes={};this.textContent='';}
    setAttribute(name,value){this.attributes[name]=value;}
    removeAttribute(name){delete this.attributes[name];if(name==='src')this.src='';}
    emit(type){this.dispatchEvent(new Event(type,{cancelable:true}));}
}
const revision='a'.repeat(64),projectId='b'.repeat(32);
const deferred=()=>{let resolve,reject;const promise=new Promise((a,b)=>{resolve=a;reject=b;});return {promise,resolve,reject};};
const until=async predicate=>{for(let i=0;i<80;i++){if(predicate())return;await new Promise(resolve=>setTimeout(resolve,5));}throw new Error('Fixture did not settle');};
function fixture(request,isAdmin=true,t=key=>key){
    const ids=['v3-project-cover','v3-cover-image','v3-cover-empty','v3-cover-file','v3-cover-status','v3-cover-save','v3-cover-remove','v3-cover-reload','v3-cover-retry','v3-cover-form'];
    const document=new EventTarget(),nodes=Object.fromEntries(ids.map(id=>[id,new Node()]));
    document.getElementById=id=>nodes[id];
    const window=new EventTarget();let revoked=0,operation=0;
    Object.assign(window,{URL:{createObjectURL:()=> 'blob:fixture',revokeObjectURL:()=>revoked++},FormData,crypto:webcrypto,CustomEvent,confirm:()=>true});
    const api={operationId:()=>String(++operation).padStart(32,'0'),request};
    const controller=create({document,window,api,projectId,isAdmin,t});
    controller.open();
    return {controller,document,nodes,revoked:()=>revoked,window};
}
function initial(){return {success:true,project_id:projectId,revision,cover:null};}
async function choose(ui,text='image-content'){
    await until(()=>!ui.nodes['v3-cover-file'].disabled);
    const file=new File([text],'picture.png',{type:'image/png'});
    ui.nodes['v3-cover-file'].files=[file];ui.nodes['v3-cover-file'].emit('change');return file;
}
async function ack(body){
    const file=body.get('file'),digest=Buffer.from(await webcrypto.subtle.digest('SHA-256',await file.arrayBuffer())).toString('hex');
    return {success:true,project_id:projectId,revision:'c'.repeat(64),operation_id:body.get('operation_id'),cover:{revision:'c'.repeat(64),mime:'image/png',size:file.size,sha256:digest}};
}

test('separate form saves original File and validates the confirmed content',async()=>{
    let body;
    const ui=fixture(async(_url,options)=>{if(!options)return initial();body=options.body;return ack(body);});
    const file=await choose(ui);ui.nodes['v3-cover-form'].emit('submit');
    await until(()=>ui.nodes['v3-cover-status'].textContent==='v3.cover.saved');
    assert.equal(body.get('revision'),revision);assert.equal(await body.get('file').text(),await file.text());
    assert.equal(ui.nodes['v3-cover-image'].src,`/api/v1/projects/${projectId}/cover/thumbnail?revision=${'c'.repeat(64)}`);
    assert.equal(ui.revoked(),1);assert.equal(ui.nodes['v3-cover-retry'].hidden,true);
    ui.controller.dispose();
});

test('uncertain ACK keeps immutable File and operation for explicit retry across tab changes',async()=>{
    const posted=[];let call=0;
    const ui=fixture(async(_url,options)=>{if(!options)return initial();posted.push(options.body);if(++call===1)throw Object.assign(new Error('PRIVATE diagnostic'),{uncertain:true,code:'network_error'});return ack(options.body);});
    await choose(ui);ui.nodes['v3-cover-form'].emit('submit');
    await until(()=>!ui.nodes['v3-cover-retry'].hidden);
    assert.equal(ui.nodes['v3-cover-status'].textContent,'v3.cover.uncertain');assert.equal(ui.nodes['v3-cover-file'].disabled,true);
    ui.controller.suspend();ui.controller.open();ui.nodes['v3-cover-retry'].emit('click');
    await until(()=>ui.nodes['v3-cover-status'].textContent==='v3.cover.saved');
    assert.equal(posted[0].get('operation_id'),posted[1].get('operation_id'));assert.equal(posted[0].get('revision'),posted[1].get('revision'));
    assert.equal(await posted[0].get('file').text(),await posted[1].get('file').text());ui.controller.dispose();
});

test('a mismatched confirmation cannot clear an unconfirmed upload',async()=>{
    const ui=fixture(async(_url,options)=>options?{...(await ack(options.body)),operation_id:'foreign-operation'}:initial());
    await choose(ui);ui.nodes['v3-cover-form'].emit('submit');
    await until(()=>!ui.nodes['v3-cover-retry'].hidden);
    assert.equal(ui.nodes['v3-cover-status'].textContent,'v3.cover.uncertain');assert.equal(ui.revoked(),0);assert.equal(ui.nodes['v3-cover-image'].src,'blob:fixture');ui.controller.dispose();
});

test('conflict retains selected local bytes and requires fresh revision before a new command',async()=>{
    let reads=0,writes=0;
    const ui=fixture(async(_url,options)=>{if(!options){reads++;return {...initial(),revision:reads===1?revision:'d'.repeat(64)};}if(++writes===1)throw Object.assign(new Error('private conflict detail'),{uncertain:false,code:'conflict'});assert.equal(options.body.get('revision'),'d'.repeat(64));return ack(options.body);});
    await choose(ui);ui.nodes['v3-cover-form'].emit('submit');await until(()=>ui.nodes['v3-cover-status'].textContent==='v3.cover.conflict');
    assert.equal(ui.nodes['v3-cover-save'].disabled,true);assert.equal(ui.nodes['v3-cover-retry'].hidden,true);assert.equal(ui.nodes['v3-cover-image'].src,'blob:fixture');
    ui.nodes['v3-cover-reload'].emit('click');await until(()=>!ui.nodes['v3-cover-save'].disabled);ui.nodes['v3-cover-form'].emit('submit');
    await until(()=>ui.nodes['v3-cover-status'].textContent==='v3.cover.saved');ui.controller.dispose();
});

test('a late read from a suspended pane cannot replace the next accepted revision',async()=>{
    const old=deferred();let reads=0;
    const ui=fixture(()=>++reads===1?old.promise:Promise.resolve({...initial(),revision:'e'.repeat(64)}));
    ui.controller.suspend();ui.controller.open();await until(()=>!ui.nodes['v3-cover-file'].disabled);
    old.resolve({...initial(),cover:{revision,sha256:revision,mime:'image/png',size:1}});
    await new Promise(resolve=>setTimeout(resolve,10));assert.equal(ui.nodes['v3-cover-image'].hidden,true);ui.controller.dispose();
});

test('members get a real read-only cover without privileged form controls',async()=>{
    const ui=fixture(async()=>({...initial(),cover:{revision,sha256:revision,mime:'image/png',size:1}}),false);
    await until(()=>!ui.nodes['v3-cover-image'].hidden);assert.equal(ui.nodes['v3-cover-image'].src,`/api/v1/projects/${projectId}/cover/thumbnail?revision=${revision}`);ui.controller.dispose();
});

test('canonical language change relabels the cover status without discarding selected bytes',async()=>{
    let language='en';
    const ui=fixture(async()=>initial(),true,key=>language+':'+key);
    const selected=await choose(ui);
    assert.equal(ui.nodes['v3-cover-status'].textContent,'en:v3.cover.selected');
    language='pl';ui.document.dispatchEvent(new CustomEvent('i18n:changed',{detail:{language}}));
    assert.equal(ui.nodes['v3-cover-status'].textContent,'pl:v3.cover.selected');
    assert.equal(ui.nodes['v3-cover-file'].files[0],selected);
    assert.equal(ui.nodes['v3-cover-image'].src,'blob:fixture');
    assert.equal(ui.nodes['v3-cover-save'].disabled,false);
    ui.controller.dispose();
});
