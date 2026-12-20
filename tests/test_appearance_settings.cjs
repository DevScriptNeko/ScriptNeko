const test=require('node:test');
const assert=require('node:assert/strict');
const {createSettings,mount}=require('../static/appearance-settings.js');
const customization=()=>({palettes:{light:{},dark:{}},images:{sidebar:null,topbar:null}});
const snapshot=()=>({success:true,revision:'a'.repeat(64),templates:[{id:'neko',name:'Neko',description:'Base'},{id:'plum',name:'Plum'}],selected:'neko',configured:'neko',errors:[],customization:customization()});
const receipt=c=>({success:true,revision:'b'.repeat(64),operation_id:c.operation_id,selected:c.values.template,replayed:false,customization:c.values.customization||customization()});

test('lost ACK retries immutable choice; missing receipt remains uncertain',async()=>{
 let fail=true;const calls=[];
 const controller=createSettings({request:async(url,options)=>{
  if(!options)return snapshot();calls.push(structuredClone(options.json));if(fail)throw new Error('lost ACK');return receipt(options.json);
 }},()=>{},()=> 'fixture-operation');
 await controller.load();await assert.rejects(controller.save('plum'));fail=false;
 await controller.save('neko');assert.deepEqual(calls[0],calls[1]);assert.equal(controller.state.snapshot.selected,'plum');
 const broken=createSettings({request:async(url,o)=>o?{success:true}:snapshot()},()=>{},()=> 'fixture-operation');
 await broken.load();await assert.rejects(broken.save('plum'));assert.ok(broken.state.pending);
});

test('conflict and failed explicit reload preserve selection intent until successful reload',async()=>{
 let failRead=false,reads=0;
 const controller=createSettings({request:async(url,options)=>{
  if(options)throw Object.assign(new Error('conflict'),{status:409});
  reads++;if(failRead)throw new Error('offline');return snapshot();
 }});
 await controller.load();await assert.rejects(controller.save('plum'));assert.equal(controller.state.blocked,true);
 assert.equal(await controller.load(),null);assert.equal(reads,1);
 failRead=true;await assert.rejects(controller.load(true));assert.equal(controller.state.blocked,true);
 failRead=false;await controller.load(true);assert.equal(controller.state.blocked,false);
});

test('pending command survives failed reload; in-flight read cannot race a write',async()=>{
 let release,failRead=false;const calls=[];
 const controller=createSettings({request:async(url,o)=>{
  if(o){calls.push(o.json);throw new Error('offline');}
  if(failRead){await new Promise(r=>release=r);throw new Error('offline');}return snapshot();
 }});
 await controller.load();await assert.rejects(controller.save('plum'));const pending=controller.state.pending;
 failRead=true;const loading=controller.load(true);await assert.rejects(controller.save('neko'));release();
 await assert.rejects(loading);assert.equal(controller.state.pending,pending);assert.equal(calls.length,1);
});

test('malformed appearance customization cannot replace snapshot or confirm a save',async()=>{
 const good=snapshot();let response=good;
 const controller=createSettings({request:async(url,options)=>options?{...receipt(options.json),customization:{palettes:[],images:{}}}:response},()=>{},()=> 'fixture-operation');
 await controller.load();
 response={...good,customization:{palettes:{light:{primary:'url(https://outside.example)'},dark:{}},images:{sidebar:null,topbar:null}}};
 await assert.rejects(controller.load(true));assert.equal(controller.state.snapshot,good);
 await assert.rejects(controller.save('plum',customization()));assert.ok(controller.state.pending);
 assert.equal(controller.state.snapshot.selected,'neko');
});

test('theme diagnostics are literal; drafts, theme previews and local display modes are independent',async()=>{
 const nodes=new Map();const handlers=new Map();const button={};
 for(const id of ['appearance-form','appearance-select','appearance-status','appearance-description','appearance-reload','appearance-preview-name','appearance-preview-state'])nodes.set(id,{
  textContent:'',value:'',addEventListener:(event,fn)=>handlers.set(id+':'+event,fn),querySelector:()=>button,
  classList:{toggle:()=>{}},set innerHTML(_){throw new Error('Must be plain text');}
 });
 const reload=nodes.get('appearance-reload');
 const modes=['light','dark'].map(mode=>({dataset:{appearanceMode:mode},attributes:{},
  addEventListener:(event,fn)=>handlers.set(mode+':'+event,fn),setAttribute(name,value){this.attributes[name]=value;}}));
 let theme='light',themeChanges=0,observedTheme;
 const documentElement={getAttribute:()=>theme};
 const error='Unsupported API <img onerror="throw 1">';const calls=[];
 let response={...snapshot(),configured:'old_theme',errors:[{directory:'old_theme',error}]};
 const messages=require('../locales/en.json').messages;
 const window={I18N:{t:(key,values={})=>messages[key].replace(/\{(\w+)\}/g,(match,name)=>values[name]??match)},ScriptNekoDialogs:{confirm:async()=>true},
  MutationObserver:class{constructor(callback){observedTheme=callback;}observe(element,options){assert.equal(element,documentElement);assert.deepEqual(options.attributeFilter,['data-theme']);}},
  toggleTheme:()=>{theme=theme==='dark'?'light':'dark';themeChanges++;},scriptNekoApi:{request:async(...args)=>{calls.push(args);return response;}}};
 button.setAttribute=()=>{};
 mount(window,{documentElement,getElementById:id=>nodes.get(id),addEventListener:()=>{},querySelectorAll:()=>modes},
  {options:(select,options,selected)=>select.value=selected,message:()=>{throw new Error('Unexpected failure');}});
 await window.loadAppearanceSettings();assert.ok(nodes.get('appearance-status').textContent.includes(error));
 assert.equal(nodes.get('appearance-preview-name').textContent,'Neko');
 assert.equal(nodes.get('appearance-preview-state').textContent,messages['v3.settingsDesign.global.activeTheme']);
 nodes.get('appearance-select').value='plum';handlers.get('appearance-select:change')();
 assert.equal(nodes.get('appearance-preview-name').textContent,'Plum');
 assert.equal(nodes.get('appearance-preview-state').textContent,messages['v3.settingsDesign.global.selectedTheme']);
 await window.loadAppearanceSettings();assert.equal(nodes.get('appearance-select').value,'plum');
 assert.equal(modes[0].attributes['aria-pressed'],'true');
 handlers.get('dark:click')();handlers.get('dark:click')();assert.equal(themeChanges,1);
 assert.equal(modes[1].attributes['aria-pressed'],'true');
 theme='light';observedTheme();assert.equal(modes[0].attributes['aria-pressed'],'true');
 response={...snapshot(),selected:'plum',configured:'plum'};await handlers.get('appearance-reload:click')();
 assert.equal(nodes.get('appearance-select').value,'plum');assert.equal(nodes.get('appearance-status').textContent,'');
 assert.equal(reload.disabled,false);assert.deepEqual(calls,[['/api/v1/settings/appearance'],['/api/v1/settings/appearance']]);
 const builtin=require('../appearance/neko/template.json');
 const polish=require('../locales/pl.json').messages;
 assert.equal(builtin.description,messages['appearance.nekoDescription']);
 const custom={id:'sunrise',name:builtin.name,description:'My own theme'};
 response={...snapshot(),templates:[builtin,custom]};
 window.I18N.t=key=>polish[key];
 await handlers.get('appearance-reload:click')();
 assert.equal(nodes.get('appearance-description').textContent,polish['appearance.nekoDescription']);
 nodes.get('appearance-select').value=custom.id;handlers.get('appearance-select:change')();
 assert.equal(nodes.get('appearance-description').textContent,custom.description);
});
