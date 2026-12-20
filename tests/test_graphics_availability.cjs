'use strict';
const {test}=require('node:test');
const assert=require('node:assert/strict');
const {validFeatureSnapshot,graphicsAvailabilityChange}=require('../static/editor-project-settings.js');
const {createGraphicsAuthority}=require('../static/workspace-navigation.js');
const project='a'.repeat(32),foreign='b'.repeat(32),revision='c'.repeat(64);
const receipt=(changes={})=>({success:true,project_id:project,revision,allow_chat:true,allow_user_uploads:true,stats_public:false,allow_graphics:true,graphics_available:true,...changes});

test('feature publication binds every policy field, effective availability and project revision',()=>{
 const snapshot=receipt(),change=graphicsAvailabilityChange(snapshot,project);
 assert.equal(validFeatureSnapshot(snapshot,project),true);
 assert.deepEqual(change,{project_id:project,revision,enabled:true});assert.equal(Object.isFrozen(change),true);
 assert.deepEqual(graphicsAvailabilityChange(receipt({allow_graphics:false,graphics_available:false}),project),{project_id:project,revision,enabled:false});
});

test('missing, foreign, malformed or contradictory feature receipts cannot publish a graphics grant',()=>{
 for(const snapshot of [null,[],{},receipt({project_id:foreign}),receipt({project_id:undefined}),receipt({revision:'bad'}),receipt({success:false}),receipt({graphics_available:undefined}),receipt({graphics_available:'true'}),receipt({allow_graphics:false}),receipt({allow_chat:undefined}),receipt({stats_public:0})]){
  assert.equal(validFeatureSnapshot(snapshot,project),false);assert.equal(graphicsAvailabilityChange(snapshot,project),null);
 }
 assert.equal(graphicsAvailabilityChange(receipt(),'not-a-project'),null);
});

test('project flag true with effective availability false publishes denial without modifying the receipt',()=>{
 const snapshot=receipt({graphics_available:false}),before=structuredClone(snapshot);
 const change=graphicsAvailabilityChange(snapshot,project);assert.equal(change.enabled,false);assert.deepEqual(snapshot,before);
 const state=createGraphicsAuthority(project,false,false);assert.equal(state.apply(change),true);assert.equal(state.available(),false);
});

test('a confirmed project-scoped enable and disable updates initially absent graphics eligibility',()=>{
 const state=createGraphicsAuthority(project,false,false);
 assert.equal(state.available(),false);assert.equal(state.apply(graphicsAvailabilityChange(receipt(),project)),true);assert.equal(state.available(),true);
 assert.equal(state.apply(graphicsAvailabilityChange(receipt({allow_graphics:false,graphics_available:false}),project)),true);assert.equal(state.available(),false);
});

test('raw toggles and foreign or malformed availability events never change graphics eligibility',()=>{
 const state=createGraphicsAuthority(project,false,false);
 for(const detail of [{enabled:true},{project_id:project,enabled:true},{project_id:foreign,revision,enabled:true},{project_id:project,revision:'bad',enabled:true},{project_id:project,revision,enabled:'true'},receipt()]){
  assert.equal(state.apply(detail),false);assert.equal(state.available(),false);
 }
});

test('a guest link cannot acquire graphics from an otherwise valid current project receipt',()=>{
 const state=createGraphicsAuthority(project,true,true);
 assert.equal(state.available(),false);assert.equal(state.apply(graphicsAvailabilityChange(receipt(),project)),true);assert.equal(state.available(),false);
});

test('matching stale authority permanently rejects a late positive acknowledgement',()=>{
 const state=createGraphicsAuthority(project,true,false);
 assert.equal(state.invalidate(foreign),false);assert.equal(state.available(),true);
 assert.equal(state.invalidate(project),true);assert.equal(state.available(),false);
 assert.equal(state.apply(graphicsAvailabilityChange(receipt(),project)),false);assert.equal(state.available(),false);
});

test('invalid project identity cannot be promoted by a superficially matching event',()=>{
 const state=createGraphicsAuthority('not-a-project',false,false);
 assert.equal(state.apply({project_id:'not-a-project',revision,enabled:true}),false);assert.equal(state.available(),false);
});


// Exercise the actual settings owner and lifetime with only the controls that
// its policy loader uses. No layout, selector engine or browser is simulated.
function settingsFixture(source){
 const vm=require('node:vm'),{create:createLifetime}=require('../static/editor-lifetime.js');
 class Control extends EventTarget {
  constructor(){super();this.dataset={};this.style={};this.classList={contains:()=>false};this.checked=false;this.disabled=false;}
  setAttribute(){} replaceChildren(){} querySelector(){return null;} closest(){return {before(){}};}
 }
 class Document extends EventTarget {
  constructor(){super();this.nodes=new Map();this.body={dataset:{v3Tab:'settings'}};this.staleListeners=new Set();}
  getElementById(id){if(['btn-tunnel-toggle','project-settings-section-select','v3-project-configuration'].includes(id))return null;if(!this.nodes.has(id))this.nodes.set(id,new Control());return this.nodes.get(id);}
  querySelector(){return null;} querySelectorAll(){return [];}
  addEventListener(type,listener,options){if(type==='module-access:stale')this.staleListeners.add(listener);super.addEventListener(type,listener,options);}
  removeEventListener(type,listener,options){if(type==='module-access:stale')this.staleListeners.delete(listener);super.removeEventListener(type,listener,options);}
 }
 const document=new Document(),window={CustomEvent,HTMLElement:Control,HTMLInputElement:Control,HTMLButtonElement:Control,HTMLSelectElement:Control,setTimeout,clearTimeout,setInterval,clearInterval,scriptNekoApi:{request:async()=>({})},location:{origin:'http://127.0.0.1'}},noop=()=>{};
 const sharing=Object.fromEntries(['open','close','start','suspend','resume','dispose','refresh'].map(name=>[name,noop]));
 const context={ScriptNekoProjectLinkSettings:{create:()=>sharing},ScriptNekoProjectLinks:{createClient:()=>({})}};
 vm.runInNewContext(source,context,{filename:'actual-editor-project-settings.js'});
 let release,reads=0;const pending=new Promise(resolve=>release=resolve),events=[];
 document.addEventListener('project:graphics-enabled-changed',event=>events.push(event.detail));
 const owner=context.ScriptNekoEditorProjectSettings.create({document,window,projectId:project,folder:'Synthetic',isAdmin:true,canUseNotes:()=>false,createLifetime:()=>createLifetime(window),prepareBatch:noop,invalidateGroups:noop,closeBatch:noop,loadGroups:async()=>{},readPreference:()=>null,writePreference:noop,t:key=>key,format:key=>key,toast:noop,
  request:async path=>path==='/features'?(++reads===1?pending:receipt()):{success:true,revision,allow_guest_edit:false,download_allow_user:true,download_allow_guest:false,has_password:false}});
 return {owner,document,events,release:value=>release(value),reads:()=>reads};
}
const settingsSource=()=>require('node:fs').readFileSync(require.resolve('../static/editor-project-settings.js'),'utf8');
const settle=()=>new Promise(resolve=>setImmediate(resolve));

test('actual settings suspend then stale event rejects both late acknowledgement and resumed positive read',async()=>{
 const fixture=settingsFixture(settingsSource());fixture.owner.start();fixture.owner.open();assert.equal(fixture.reads(),1);
 fixture.owner.suspend();
 fixture.document.dispatchEvent(new CustomEvent('module-access:stale',{detail:{project_id:project}}));
 fixture.release(receipt());await settle();assert.deepEqual(fixture.events,[]);
 fixture.owner.resume();await settle();assert.equal(fixture.reads(),2);assert.deepEqual(fixture.events,[]);
 fixture.owner.dispose();assert.equal(fixture.document.staleListeners.size,0);
});

test('actual settings ordinary suspension restores current scoped availability and disposal rejects a late read',async()=>{
 const fixture=settingsFixture(settingsSource());fixture.owner.start();fixture.owner.open();fixture.owner.suspend();fixture.release(receipt());await settle();
 fixture.owner.resume();await settle();assert.equal(fixture.events.length,1);assert.equal(fixture.events[0].project_id,project);assert.equal(fixture.events[0].enabled,true);
 fixture.owner.dispose();assert.equal(fixture.document.staleListeners.size,0);
 const disposed=settingsFixture(settingsSource());disposed.owner.start();disposed.owner.open();disposed.owner.dispose();disposed.release(receipt());await settle();assert.deepEqual(disposed.events,[]);assert.equal(disposed.document.staleListeners.size,0);
});
