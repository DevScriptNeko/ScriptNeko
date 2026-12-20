'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
const Editing=require('../static/editor-editing.js');
const EntryView=require('../static/editor-entry-view.js');
const Drafts=require('../static/edit-drafts.js');
const Lifetime=require('../static/editor-lifetime.js');

test('only text roles grant logged-in dialogue editing; guest editing keeps its explicit stage',()=>{
 const source=fs.readFileSync(require.resolve('../static/dialogue-editor.js'),'utf8');
 const policy=source.slice(source.indexOf('const RANK_MAX_IDX'),source.indexOf('let _currentUserName'));
 for(const [roles,loggedIn,admin,expected]of [[[],true,false,0],[['graphics_editor'],true,false,0],[['graphics_reviewer'],true,false,0],
  [['translator'],true,false,1],[['proofreader'],true,false,2],[['editor'],true,false,3],[['graphics_editor','translator'],true,false,1],
  [[],false,false,1],[[],true,true,3]]){
  const actual=vm.runInNewContext(policy+'\nmaxPipelineIdx();',{USER_ROLES:roles,IS_ADMIN:admin,GUEST_LINK_ONLY:false,editorConfig:{isLoggedIn:loggedIn}});
  assert.equal(actual,expected,JSON.stringify({roles,loggedIn,admin}));
 }
});

test('a signed-in link-only nonmember keeps the anonymous visitor translation ceiling',()=>{
 const source=fs.readFileSync(require.resolve('../static/dialogue-editor.js'),'utf8');
 const policy=source.slice(source.indexOf('const RANK_MAX_IDX'),source.indexOf('let _currentUserName'));
 for(const loggedIn of [false,true]){
  const actual=vm.runInNewContext(policy+'\nmaxPipelineIdx();',{
   USER_ROLES:[],IS_ADMIN:false,GUEST_LINK_ONLY:true,editorConfig:{isLoggedIn:loggedIn}});
  assert.equal(actual,1,JSON.stringify({loggedIn}));
 }
});

test('read-only editing owner cannot prepare a memory proposal, create drafts, autosave or issue metadata commands',async()=>{
 const row={id:1,project_id:'project',document_id:'document',unit_id:'one',source_text:'Source',target_text:'Saved',revision:0,is_locked:0,entry_status:'translated'};
 const stored=new Map(),storage={getItem:key=>stored.get(key)??null,setItem:(key,value)=>stored.set(key,value)};
 const drafts=new Drafts({storage,key:'readonly-drafts',scope:['installation','account','2','project']});
 const calls=[],classes=new Set(['dirty']),target={value:'Script-injected text',readOnly:true,classList:{contains:key=>classes.has(key)}};
 const owner=Editing.create({document:{getElementById:id=>id==='tgt-ta'?target:null},canEdit:false,drafts,
  createLifetime:()=>Lifetime.create(globalThis),selected:()=>row,findEntry:()=>row,
  input:()=>calls.push('input'),cancelAutosave:()=>calls.push('autosave'),save:()=>{calls.push('save');return Promise.resolve({success:true});},
  metadata:{update:()=>{calls.push('metadata');return Promise.resolve({success:true});},retry:()=>{calls.push('retry');return Promise.resolve({success:true});}},
  view:{input:()=>calls.push('view'),warnTags:()=>calls.push('tags')},accept:()=>calls.push('accept'),refreshView(){},changed(){},overlayTarget:()=>null,refreshOverlay(){},t:key=>key,toast(){}});
 owner.bind(row);assert.equal(owner.prepare(1,'Memory result'),false);owner.input();owner.capture();owner.flush();
 assert.equal(await owner.save(1,'Replacement'),false);
 assert.equal((await owner.writeMetadata(row,{entry_status:'approved'},'status')).code,'role_forbidden');
 assert.equal(drafts.get(1),undefined);assert.deepEqual(calls,[]);assert.equal(row.target_text,'Saved');owner.dispose();
});

class Element extends EventTarget {
 constructor(){super();this.value='';this.textContent='';this.innerText='';this.innerHTML='';this.readOnly=false;this.style={};this.selectionStart=0;this.selectionEnd=0;this.selectionDirection='none';this.scrollTop=0;this.dataset={};const classes=new Set();this.classList={add:(...keys)=>keys.forEach(key=>classes.add(key)),remove:(...keys)=>keys.forEach(key=>classes.delete(key)),contains:key=>classes.has(key),toggle:(key,enabled)=>enabled?classes.add(key):classes.delete(key)};}
 setSelectionRange(start,end,direction){this.selectionStart=start;this.selectionEnd=end;this.selectionDirection=direction;}
 removeAttribute(name){if(name==='title')this.title='';else delete this[name];}
}
test('entry view keeps asset-only accounts read-only across dialogue render and remote unlock',()=>{
 for(const canEdit of [false,true]){
  const ids=['tgt-ta','src-ta','btn-prev','btn-next','dlg-counter','save-indicator','meta-key','meta-last-edited','dlg-speaker','lock-btn','lock-note-text','lock-note-bar','meta-file','tgt-backdrop'];
  const nodes=new Map(ids.map(id=>[id,new Element()])),document=new EventTarget();document.getElementById=id=>nodes.get(id)||null;document.querySelector=()=>null;
  const view=EntryView.create({document,canEdit,isAdmin:false,createLifetime:()=>Lifetime.create(globalThis),t:key=>key,esc:String,fmtDate:()=>'',renderSource:String,
   inlineGlossary(){},renderAvatar(){},updatePipeline(){},tagHighlight:()=>false,previous(){},next(){},galleryStep(){},closeGallery(){}});
  const row={id:1,project_id:'project',document_id:'document',unit_id:'one',source_text:'Source',target_text:'Saved',revision:0,is_locked:0,entry_status:'translated'};
  nodes.get('dlg-speaker').title='Previous speaker';
  view.render(row,{index:0,total:1,queue:false,draft:null,durable:true});assert.equal(nodes.get('tgt-ta').readOnly,!canEdit);
  assert.equal(nodes.get('dlg-speaker').title,'');
  view.remote({...row,revision:1,is_locked:1});assert.equal(nodes.get('tgt-ta').readOnly,true);
  view.remote({...row,revision:2,is_locked:0});assert.equal(nodes.get('tgt-ta').readOnly,!canEdit);
  if(!canEdit){view.input('Unwanted change');assert.equal(nodes.get('tgt-ta').value,'Saved');}
  view.dispose();
 }
});
