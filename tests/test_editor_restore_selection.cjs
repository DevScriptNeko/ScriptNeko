'use strict';
const test=require('node:test'),assert=require('node:assert/strict');
const fs=require('node:fs'),vm=require('node:vm'),acorn=require('acorn');
const Dialogue=require('../static/dialogue-controller.js'),Lifetime=require('../static/editor-lifetime.js');
const source=fs.readFileSync(require.resolve('../static/dialogue-editor.js'),'utf8');
const body=acorn.parse(source,{ecmaVersion:'latest'}).body[0].expression.callee.body.body;
const take=name=>{const fn=body.find(n=>n.type==='FunctionDeclaration'&&n.id.name===name);assert.ok(fn,name);return source.slice(fn.start,fn.end);};
const row=(id,document_id='manual')=>({id,document_id,project_id:'project',source_text:'canonical source',target_text:'canonical target',revision:1});

function frame({committed=false,queue=false}={}){
 const timers=new Map();let nextTimer=0;
 const drafts=new Map(),pending=new Map(),bindings=[],renders=[],reads=[],toasts=[],files=[];
 const editDrafts={pending,get:id=>drafts.get(id),durable:()=>true,edit(entry,content){drafts.set(entry.id,{content,revision:entry.revision});}};
 const dialogue=new Dialogue({drafts:editDrafts,send:async()=>({success:true}),schedule:fn=>{const id=++nextTimer;timers.set(id,fn);return id;},cancel:id=>timers.delete(id)});
 const background=Lifetime.create(globalThis),controls=new Map();
 function control(id){if(!controls.has(id))controls.set(id,{id,value:'',textContent:'',innerHTML:'',disabled:false,dataset:{},style:{},classList:{remove(){},add(){}},remove(){},selectionStart:0,selectionEnd:0,selectionDirection:'none',setSelectionRange(start,end,direction){this.selectionStart=start;this.selectionEnd=end;this.selectionDirection=direction;}});return controls.get(id);}
 const document=Object.assign(new EventTarget(),{getElementById:control});
 document.addEventListener('editor:file-selected',event=>files.push(event.detail));
 control('dialogue-view').style.display=committed?'flex':'none';control('placeholder-area').style.display=committed?'none':'block';control('placeholder-area').textContent='Loading…';
 const location=new URL('http://localhost/editor/Fixture/?file=requested.json&entry=17&keep=retained#tab=editor');
 const context={dialogue,editorBackground:background,queueMode:queue,document,window:{location},URL,history:{state:null,replaceState(_state,_unused,url){location.href=new URL(String(url),location).href;}},
  CustomEvent:class extends Event{constructor(type,init){super(type);this.detail=init.detail;}},moduleAllowed:name=>name==='dialogues',t:key=>key,toast:(message,type)=>toasts.push({message,type}),editDrafts,
  readFileDialogues:(file,current)=>new Promise(resolve=>reads.push({file,current,resolve})),
  captureDraft(){const entry=dialogue.current;if(entry&&control('tgt-ta').value!==entry.target_text)editDrafts.edit(entry,control('tgt-ta').value);},flushSave(){},resetTM(){},closeHistoryPanel(){},closeSearch(){},closeAssignDropdown(){},
  tasks:{selectEntry:async()=>{}},fileCatalogue:{selectionChanged(){},find:()=>true},presenceView:{entry(){}},hook:{resetMatches(){}},emitFileSelection(){},updatePipelineUI(){},_updateAdvFilterInfo(){},
  editing:{accept(rows){for(const fresh of rows){const old=dialogue.entries.find(x=>x.id===fresh.id);if(old)Object.assign(old,fresh);}},bind(entry,restored){bindings.push({id:entry.id,restored});}},
  emitEntrySelection(){},entryView:{render(entry,options){renders.push({id:entry.id,options});control('tgt-ta').value=options.draft??entry.target_text;control('tgt-ta').setSelectionRange(control('tgt-ta').value.length,control('tgt-ta').value.length,'none');}},dialogueTags:null,
  loadHistory(){},loadComments(){},loadAttachments(){},fetchTM(){},rememberPosition(){},overlay:{render(){}},lsGet:()=>null,loadFiles:async()=>({success:true})};
 vm.createContext(context);
 vm.runInContext(`let initialStartupEntryLink={file:'requested.json',entry:'17'},startupEntryLinkRetired=false,startupSelectionGeneration=0,startupSelectionSuperseded=false;
 ${take('retireInitialStartupEntryLink')}\n${take('selectFile')}\n${take('showDialogue')}\n${take('refreshRestoredEditor')}`,context);
 dialogue.beginFile({file_key:'manual.json',document_id:'manual'});
 if(committed){dialogue.acceptFile(dialogue.generation,[row(88),row(89)]);dialogue.select(0);control('tgt-ta').value='my retained draft';drafts.set(88,{content:'my retained draft',revision:1});control('tgt-ta').setSelectionRange(2,8,'backward');}
 return{context,dialogue,background,controls,control,reads,files,drafts,pending,bindings,renders,toasts,timers,location,
  refresh:()=>context.refreshRestoredEditor(),resolve(index,result={success:true,document_id:'manual',dialogues:[row(88)]}){reads[index].resolve(result);},
  close(){dialogue.dispose();background.dispose();}};
}

test('an accepted restored manual file commits its first row once and retires only the original URL pair',async()=>{
 const f=frame();try{
  f.background.suspend();f.background.resume();const oldGeneration=f.dialogue.generation;
  const refresh=f.refresh();assert.equal(f.reads.length,1);assert.equal(f.dialogue.current,null);assert.equal(f.location.searchParams.get('file'),'requested.json');
  f.resolve(0);await refresh;
  assert.equal(f.reads.length,1,'accepted rows must not trigger a second read');assert.equal(f.dialogue.file.file_key,'manual.json');assert.equal(f.dialogue.current?.id,88);
  assert.equal(f.dialogue.generation,oldGeneration+1);assert.deepEqual(f.bindings,[{id:88,restored:false}]);assert.equal(f.files.length,1);
  assert.equal(f.control('dialogue-view').style.display,'flex');assert.equal(f.control('placeholder-area').style.display,'none');
  assert.equal(f.location.searchParams.get('file'),null);assert.equal(f.location.searchParams.get('entry'),null);assert.equal(f.location.searchParams.get('keep'),'retained');assert.equal(f.location.hash,'#tab=editor');
 }finally{f.close();}
});

test('the same committed entry keeps its draft, caret and normal restored binding',async()=>{
 const f=frame({committed:true});try{
  const generation=f.dialogue.generation;const current=f.dialogue.current;const refresh=f.refresh();f.resolve(0,{success:true,document_id:'manual',dialogues:[{...row(88),revision:2},row(89)]});await refresh;
  assert.equal(f.dialogue.current,current);assert.equal(f.dialogue.generation,generation);assert.deepEqual(f.bindings,[{id:88,restored:true}]);
  assert.equal(f.control('tgt-ta').value,'my retained draft');assert.deepEqual([f.control('tgt-ta').selectionStart,f.control('tgt-ta').selectionEnd,f.control('tgt-ta').selectionDirection],[2,8,'backward']);
  assert.equal(f.drafts.get(88).content,'my retained draft');assert.equal(f.files.length,0);assert.equal(f.pending.size,0);assert.equal(f.timers.size,1);assert.equal(f.location.searchParams.get('file'),'requested.json');
 }finally{f.close();}
});

test('a newer file selection rejects the old uncommitted resume read',async()=>{
 const f=frame();try{
  const refresh=f.refresh();f.dialogue.beginFile({file_key:'newer.json',document_id:'newer'});f.dialogue.acceptFile(f.dialogue.generation,[row(99,'newer')]);f.dialogue.select(0);
  assert.equal(f.reads[0].current(),false);f.resolve(0);await refresh;
  assert.equal(f.dialogue.file.file_key,'newer.json');assert.equal(f.dialogue.current.id,99);assert.equal(f.bindings.length,0);assert.equal(f.files.length,0);assert.equal(f.location.searchParams.get('entry'),'17');
 }finally{f.close();}
});

test('a newer entry selection rejects the old committed resume read',async()=>{
 const f=frame({committed:true});try{
  const refresh=f.refresh();f.dialogue.select(1);assert.equal(f.reads[0].current(),false);f.resolve(0);await refresh;
  assert.equal(f.dialogue.current.id,89);assert.equal(f.bindings.length,0);assert.equal(f.control('tgt-ta').value,'my retained draft');assert.equal(f.location.searchParams.get('file'),'requested.json');
 }finally{f.close();}
});

test('a suspended or disposed page cannot commit a late manual-file read',async()=>{
 for(const action of ['suspend','dispose']){const f=frame();try{
  const refresh=f.refresh();f.background[action]();f.resolve(0);await refresh;
  assert.equal(f.dialogue.current,null);assert.equal(f.files.length,0);assert.equal(f.bindings.length,0);assert.equal(f.location.searchParams.get('file'),'requested.json');
 }finally{f.close();}}
});

test('a current failed read keeps the manual file uncommitted and leaves URL intent intact',async()=>{
 const f=frame();try{const refresh=f.refresh();f.resolve(0,{success:false,error:'controlled read failure'});await refresh;
  assert.equal(f.dialogue.current,null);assert.equal(f.bindings.length,0);assert.equal(f.files.length,0);assert.equal(f.location.searchParams.get('entry'),'17');assert.deepEqual(f.toasts,[{message:'controlled read failure',type:'err'}]);
 }finally{f.close();}
});

test('a newly committed manual row preserves a newer URL pair',async()=>{
 const f=frame();try{const refresh=f.refresh();f.location.search='?file=newer-link.json&entry=99&keep=newer';f.resolve(0);await refresh;
  assert.equal(f.dialogue.current?.id,88);assert.equal(f.location.searchParams.get('file'),'newer-link.json');assert.equal(f.location.searchParams.get('entry'),'99');assert.equal(f.location.searchParams.get('keep'),'newer');
 }finally{f.close();}
});

test('manual queue mode does not take the file-selection fallback',async()=>{
 const f=frame({committed:true,queue:true});try{const generation=f.dialogue.generation;const refresh=f.refresh();f.resolve(0);await refresh;
  assert.equal(f.dialogue.generation,generation);assert.equal(f.files.length,0);assert.equal(f.dialogue.current.id,88);assert.deepEqual(f.bindings,[{id:88,restored:true}]);
 }finally{f.close();}
});
