const {test}=require('node:test');
const assert=require('node:assert/strict');
const {create,command,record}=require('../static/support-diagnostics.js');
class Element{
 constructor(name){Object.assign(this,{name,value:'',checked:false,disabled:false,hidden:false,textContent:'',children:[],dataset:{},listeners:new Map()});}
 addEventListener(type,fn){this.listeners.set(type,fn);}removeEventListener(type){this.listeners.delete(type);}
 append(...items){this.children.push(...items);if(this.name==='support-provider'&&!this.value&&items[0])this.value=items[0].value;}
 replaceChildren(...items){this.children=[];this.append(...items);}get childElementCount(){return this.children.length;}
 closest(){return {hidden:false};}getClientRects(){return [{}];}click(){}
}
function setup({storage=new Map(),reply,scope=['fixture-installation','1']}={}){
 const elements=new Map();const doc={visibilityState:'visible',getElementById:name=>{if(!elements.has(name))elements.set(name,new Element(name));return elements.get(name);},createElement:name=>new Element(name),addEventListener(){},removeEventListener(){}};
 const backing={getItem:key=>storage.get(key)??null,setItem:(key,value)=>storage.set(key,value)};
 const state={posts:[],counter:0,reply,receipt:{success:true,id:'f'.repeat(32),operation_id:'1'.padStart(32,'0'),state:'completed',created_at:100,expires_at:3700,report:{report_version:1,checks:{database:{status:'passed',code:'database_checked'}}}}};
 const api={operationId:()=> (++state.counter).toString(16).padStart(32,'0'),request:async(path,options)=>{
  if(options){state.posts.push(structuredClone(options.json));return state.reply?state.reply():structuredClone(state.receipt);}
  return path.endsWith('/support')?{success:true,providers:[{id:'provider_from_plugin',name:'Provider from plugin'}]}:structuredClone(state.receipt);
 }};
 return {state,storage,doc,e:name=>doc.getElementById(name),client:create({api,document:doc,t:key=>key,storage:backing,scope})};
}
test('default passive report never opts into paid or network checks',async()=>{
 const {client,state}=setup();await client.load();await client.submit();
 assert.equal(state.posts.length,1);assert.deepEqual(state.posts[0].checks,{translation:false,local_port:false});
 assert.equal(state.posts[0].provider,'');assert.equal(state.posts[0].confirm_cost,false);assert.equal(client.pending(),null);client.dispose();
});
test('translation test requires its separate explicit cost checkbox',async()=>{
 const {client,state,e}=setup();await client.load();e('support-translation').checked=true;await client.submit();
 assert.equal(state.posts.length,0);e('support-confirm-cost').checked=true;await client.submit();
 assert.equal(state.posts.length,1);assert.equal(state.posts[0].provider,'provider_from_plugin');assert.equal(state.posts[0].confirm_cost,true);client.dispose();
});
test('intent is stored before dispatch, and lost ACK retries identical operation after reload',async()=>{
 const storage=new Map();const first=setup({storage,reply:()=>{assert.equal(storage.size,1);throw Object.assign(Error('network'),{uncertain:true});}});
 await first.client.load();first.e('support-translation').checked=true;first.e('support-confirm-cost').checked=true;await first.client.submit();
 const command=first.state.posts[0];assert.ok(first.client.pending());first.client.dispose();
 const next=setup({storage});await next.client.load();assert.equal(next.state.posts.length,0);await next.client.submit();
 assert.deepEqual(next.state.posts[0],command);assert.equal(next.client.pending(),null);next.client.dispose();
});
test('malformed receipt keeps intent and never retries automatically',async()=>{
 const {client,state}=setup({reply:()=>({success:true})});await client.load();await client.submit();
 assert.ok(client.pending());assert.equal(state.posts.length,1);await client.load();assert.equal(state.posts.length,1);client.dispose();
});
test('unavailable browser storage prevents submitting a potentially paid test',async()=>{
 const doc={visibilityState:'visible',getElementById:()=>new Element('element'),createElement:()=>new Element('x'),addEventListener(){},removeEventListener(){}};
 let posts=0;const client=create({document:doc,scope:['fixture','1'],storage:null,t:key=>key,api:{request:async(_,options)=>{if(options)posts++;return {success:true,providers:[]};}}});
 await client.load();await client.submit();assert.equal(posts,0);client.dispose();
});
test('changing the account does not recover another administrators pending command',async()=>{
 const storage=new Map();const first=setup({storage,reply:()=>{throw Error('network');}});await first.client.load();await first.client.submit();first.client.dispose();
 const other=setup({storage,scope:['fixture-installation','2']});await other.client.load();assert.equal(other.client.pending(),null);assert.equal(other.state.posts.length,0);other.client.dispose();
});
test('report preview uses text and finite check results',async()=>{
 const {client,state,e}=setup();state.receipt.report={report_version:1,checks:{database:{status:'passed',code:'database_checked'}},extra:'<script>throw 1</script>'};
 await client.load();await client.submit();assert.equal(e('support-report-preview').textContent.includes('<script>'),true);
 assert.equal(e('support-check-results').childElementCount,1);assert.equal(e('support-download').disabled,false);client.dispose();
});
test('command and receipt validators reject forged shapes and statuses',()=>{
 assert.equal(command({operation_id:'a'.repeat(32),checks:{local_port:false,translation:false},provider:'',confirm_cost:false}),true);
 assert.equal(command({operation_id:'a'.repeat(32),checks:{local_port:false,translation:true},provider:'plugin',confirm_cost:false}),false);
 assert.equal(command({operation_id:'a'.repeat(32),checks:{local_port:false,translation:false},provider:'',confirm_cost:false,host:'external'}),false);
 assert.equal(record({success:true,id:'f'.repeat(32),state:'authorized',created_at:0,expires_at:1,report:null}),false);
});
