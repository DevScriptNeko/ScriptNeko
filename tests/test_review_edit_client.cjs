const {test}=require('node:test');
const assert=require('node:assert/strict');
const {createClient}=require('../static/review-edit-client.js');
const row={project_id:'p',document_id:'d',entry_id:1,id:'key',revision:0,target:'old'};
const receipt=(command,text,revision=1)=>({success:true,operation_id:command.operation_id,entries:[{id:1,project_id:'p',document_id:'d',revision,target_text:text}]});
function setup(request,storage={value:null,getItem(){return this.value;},setItem(key,value){this.value=value;}}){
 let sequence=0;const client=createClient({scope:['installation','1'],request,storage,key:'review',id:()=>String(++sequence).padStart(32,'0')});
 client.observe(row);return {client,storage};
}
test('lost ACK and reload preserve the exact command while newer typing remains a separate draft',async()=>{
 const sent=[];let first=true;
 const request=async(url,{json})=>{sent.push(structuredClone(json));if(first){first=false;throw Error('lost');}return receipt(json,json.edits[0].target_text,sent.length===3?2:1);};
 const {client,storage}=setup(request);client.edit(row,'first');await client.save(row);client.edit(row,'newer');
 const next=setup(request,storage).client;next.observe({...row,revision:1,target:'first'});
 assert.equal(next.view(row).target,'newer');assert.equal(next.hasCommand(row),true);
 await next.save(row);assert.deepEqual(sent[0],sent[1]);assert.equal(next.view(row).revision,1);
 assert.equal(next.view(row).target,'newer');assert.equal(next.view(row).modified,true);
 // Use a fresh operation factory in a real reload; deterministic factory here starts at one.
 const third=createClient({scope:['installation','1'],request,storage,key:'review',id:()=> 'another-operation-id'});third.observe({...row,revision:1,target:'first'});
 await third.save(row);assert.notEqual(sent[2].operation_id,sent[0].operation_id);
 assert.equal(sent[2].edits[0].expected_revision,1);assert.equal(third.view(row).modified,false);
});
test('double save is single flight and a late receipt preserves edits and newer observed server state',async()=>{
 let release,command;const {client}=setup((_url,{json})=>{command=json;return new Promise(resolve=>release=resolve);});
 client.edit(row,'sent');const pending=client.save(row);assert.equal(client.save(row),pending);
 client.edit(row,'new text');client.observe({...row,revision:3,target:'remote newer'});
 release(receipt(command,'sent'));await pending;
 assert.equal(client.view(row).target,'new text');assert.equal(client.view(row).revision,1);
 assert.equal(client.resolve(row,{...row,id:1,revision:1,target_text:'sent'},'remote'),false);
 assert.equal(client.resolve(row,{...row,id:1,revision:3,target_text:'remote newer'},'remote'),true);
 assert.equal(client.view(row).target,'remote newer');assert.equal(client.view(row).revision,3);
});
test('definitive conflict clears the command, resolution preserves latest local typing and retries with new revision',async()=>{
 const bodies=[];const current={...row,id:1,revision:2,target_text:'remote',entry_status:'translated',is_locked:0,lock_note:null};
 const {client}=setup(async(url,{json})=>{bodies.push(json);return bodies.length===1?{success:false,code:'conflict',current}:receipt(json,json.edits[0].target_text,3);});
 client.edit(row,'local');await client.save(row);assert.equal(client.hasCommand(row),false);
 client.edit(client.view(row),'typed after dialog');assert.equal(client.resolve(row,current,'local'),true);
 await client.save(row);assert.equal(bodies[1].edits[0].target_text,'typed after dialog');
 assert.equal(bodies[1].edits[0].expected_revision,2);assert.notEqual(bodies[0].operation_id,bodies[1].operation_id);
});
test('a stale draft cannot adopt a changed source or speaker without reviewing that change',async()=>{
 const old={...row,source:'Go left',speaker:'Alice'};
 const current={...row,id:1,revision:1,source_text:'Go right',speaker:'Bob',target_text:null,entry_status:'untranslated',is_locked:0,lock_note:null};
 const {client,storage}=setup(async()=>({success:false,code:'conflict',current}));
 client.observe(old);client.edit(old,'Left');
 await client.save(old);
 assert.equal(client.resolve(old,current,'local'),false);
 assert.equal(client.view(old).revision,0);
 const restored=setup(async()=>assert.fail('explicit save required'),storage).client;
 const latest={...old,revision:1,source:'Go right',speaker:'Bob'};
 restored.observe(latest);
 const view=restored.view(latest);
 assert.deepEqual(restored.comparison(view,current),{before:{source:'Go left',speaker:'Alice'},after:{source:'Go right',speaker:'Bob'},changed:true});
 assert.equal(restored.resolve(view,current,'reviewed'),true);
 assert.equal(restored.view(old).source,'Go right');
 assert.equal(restored.view(old).speaker,'Bob');
 assert.equal(restored.view(old).revision,1);
 assert.equal(restored.view(old).modified,true);
});
test('locks at read time and reverted targets are skipped, intentional blanks are preserved',async()=>{
 const {client}=setup(async()=>assert.fail('save not expected'));
 client.observe({...row,is_locked:true});
 assert.equal(client.edit(row,'blocked'),false);
 assert.equal(client.view(row).modified,false);
 client.observe({...row,is_locked:false,has_target:true});
 client.edit(row,'new');client.edit(row,row.target);
 assert.equal(client.view(row).modified,false);
 client.observe({...row,target:'',has_target:false});client.edit(row,'');
 assert.equal(client.view(row).modified,true);
});
test('a newly locked row can be set aside without dropping its draft or resending it with the rest',async()=>{
 const other={...row,id:'second',entry_id:2};
 const current={...row,id:2,revision:0,target_text:'old',entry_status:'translated',is_locked:1,lock_note:null};
 const sends=[];
 const {client}=setup(async(_,{json})=>{sends.push(json);return sends.length===1 ? {success:false,code:'locked',current} : receipt(json,'ok');});
 client.observe(other);client.edit(row,'ok');client.edit(other,'later');
 await client.save(row);
 assert.equal(client.resolve(other,current,'local'),false);
 assert.equal(client.resolve(other,current,'defer'),true);
 assert.equal(sends.length,1);
 await client.save(row);
 assert.deepEqual(sends[1].edits,[sends[0].edits[0]]);
 assert.notEqual(sends[1].operation_id,sends[0].operation_id);
 assert.equal(client.view(row).modified,false);
 assert.equal(client.view(other).modified,true);
 assert.equal(client.view(other).target,'later');
 assert.equal(client.view(other).is_locked,true);
 assert.ok((await client.save(row)).empty);
});
test('storage failure blocks transport and retains text until persistence becomes available',async()=>{
 let available=false;const calls=[];const storage={value:null,getItem(){return this.value;},setItem(k,v){if(!available)throw Error('quota');this.value=v;}};
 const {client}=setup(async(url,{json})=>{calls.push(json);return receipt(json,'sent');},storage);
 const other={...row,document_id:'other',entry_id:2};client.observe(other);client.edit(row,'sent');client.edit(other,'other draft');
 assert.equal((await client.save(row)).success,false);assert.equal(calls.length,0);
 assert.equal(client.durable(),false);assert.equal(client.view(other).target,'other draft');
 available=true;await client.save(row);assert.equal(calls.length,1);assert.equal(client.view(other).modified,true);
});

test('a receipt cannot regress a newer resolved draft and uncertain failures cannot be resolved away',async()=>{
 const {client}=setup(async()=>({success:false,uncertain:true,code:'conflict'}));client.edit(row,'local');
 await client.save(row);assert.equal(client.resolve(row,{...row,id:1,revision:2,target_text:'remote'},'remote'),false);
 assert.equal(client.view(row).target,'local');assert.equal(client.hasCommand(row),true);
});
test('unknown record remains untouched and cannot be submitted as a current command',async()=>{
 const storage={value:JSON.stringify({'["p","d"]':{project_id:'p',document_id:'d',drafts:{1:{target:'legacy',revision:0}}}}),getItem(){return this.value;},setItem(){assert.fail('preserve evidence');}};
 const {client}=setup(()=>assert.fail('no request'),storage);client.edit(row,'new typing');
 assert.equal((await client.save(row)).success,false);assert.equal(client.view(row).target,'new typing');
});

test('authority denial after lost review ACK preserves journal and newer typing until access restoration',async()=>{
 for(const code of ['unauthorized','forbidden','role_forbidden','not_found','operation_conflict','unknown']){
  const sent=[];let phase=0;const request=async(_url,{json})=>{sent.push(json);return phase===0?{success:false,uncertain:true}:phase===1?{success:false,code,uncertain:false}:receipt(json,json.edits[0].target_text);};
  const {client,storage}=setup(request);client.edit(row,'First');await client.save(row);client.edit(row,'Newer');phase=1;
  const denied=await client.save(row);assert.equal(denied.uncertain,true);assert.equal(client.hasCommand(row),true);
  const restored=setup(request,storage).client;assert.equal(restored.view(row).target,'Newer');phase=2;
  await restored.save(row);assert.deepEqual(sent,[sent[0],sent[0],sent[0]]);assert.equal(restored.hasCommand(row),false);assert.equal(restored.view(row).target,'Newer');assert.equal(restored.view(row).revision,1);
 }
});
test('review requires every matching entry and operation before applying any part of a receipt',async()=>{
 for(const corrupt of [r=>{delete r.operation_id;},r=>{r.operation_id='forged-operation-001';},r=>{r.entries.pop();},
  r=>{r.entries[1]={...r.entries[0]};},r=>{r.entries[1].project_id='foreign';},r=>{r.entries[1].document_id='other';},
  r=>{r.entries[1].target_text='wrong';},r=>{r.entries[1].revision=99;}]){
  let bad=true;const sent=[],other={...row,entry_id:2,id:'other'};
  const request=async(_url,{json})=>{sent.push(json);const result={success:true,operation_id:json.operation_id,entries:json.edits.map(edit=>({id:edit.id,project_id:'p',document_id:'d',revision:edit.expected_revision+1,target_text:edit.target_text}))};if(bad)corrupt(result);return result;};
  const {client,storage}=setup(request);client.observe(other);client.edit(row,'First');client.edit(other,'Second');
  const result=await client.save(row);assert.equal(result.uncertain,true);assert.equal(client.view(row).revision,0);assert.equal(client.view(other).revision,0);assert.ok(client.hasCommand(row));
  const restored=setup(request,storage).client;bad=false;await restored.save(row);assert.deepEqual(sent[0],sent[1]);assert.equal(restored.view(row).modified,false);assert.equal(restored.view(other).modified,false);
 }
});
test('review ACK cleanup quota retains original command and newer text for exact replay after reload',async()=>{
 let failClear=true;const sent=[];const storage={value:null,getItem(){return this.value;},setItem(_key,value){if(failClear&&!JSON.parse(value).records['["p","d"]']?.command)throw Error('Cleanup quota');this.value=value;}};
 let release;const {client}=setup((_url,{json})=>{sent.push(json);return new Promise(resolve=>release=resolve);},storage);
 client.edit(row,'First');const task=client.save(row);client.edit(row,'Newer');release(receipt(sent[0],'First'));
 assert.equal((await task).uncertain,true);assert.equal(client.hasCommand(row),true);assert.equal(client.view(row).target,'Newer');assert.equal(client.view(row).revision,0);
 const record=JSON.parse(storage.value).records['["p","d"]'];assert.deepEqual(record.command,sent[0]);assert.equal(record.drafts[1].target,'Newer');
 failClear=false;const restored=setup(async(_url,{json})=>{sent.push(json);return receipt(json,'First');},storage).client;
 await restored.save(row);assert.deepEqual(sent[0],sent[1]);assert.equal(restored.hasCommand(row),false);assert.equal(restored.view(row).target,'Newer');assert.equal(restored.view(row).revision,1);
});
test('review ignores a forged current conflict and accepts legal no-op snapshots',async()=>{
 let phase=0;const {client}=setup(async(_url,{json})=>phase===0?{success:false,code:'conflict',current:{id:1,project_id:'other',document_id:'d',revision:1,target_text:'remote'}}:receipt(json,'same',0));
 client.edit(row,'same');assert.equal((await client.save(row)).uncertain,true);assert.equal(client.hasCommand(row),true);
 phase=1;assert.equal((await client.save(row)).success,true);assert.equal(client.hasCommand(row),false);assert.equal(client.view(row).revision,0);
});

// Hold the actual save receipt and the independent confirmation separately.
// The review modal disables Save during a request, but other rows remain editable.
function reviewPopup() {
 const vm=require('node:vm'),source=require('node:fs').readFileSync(require.resolve('../static/advanced_features.js'),'utf8');
 const entries=[{...row,source:'First source'},{...row,id:'second',entry_id:2,source:'Second source',target:'Second target'}];
 const fields=entries.map(item=>({value:item.target,classList:{toggle(){},add(){}}}));
 const elements={'target-0':fields[0],'target-1':fields[1],'btn-save-review':{dataset:{},textContent:'Save'},
  'review-modal':{classList:{remove(){}}},'review-save-status':{childNodes:[],replaceChildren(){},append(){}}};
 const meta={'scriptneko-installation-id':'fixture','scriptneko-user-id':'1'};
 const document={addEventListener(){},getElementById:id=>elements[id],createElement:()=>({dataset:{}}),createTextNode:text=>({text}),
  querySelector:selector=>({content:meta[selector.split('"')[1]]})};
 const sessionStorage={value:null,getItem(){return this.value;},setItem(_,value){this.value=value;}};
 let respond,answer;
 const window={t:key=>key,ScriptNekoDialogs:{confirm:()=>new Promise(resolve=>{answer=resolve;})},
  scriptNekoApi:{result:(_url,{json})=>new Promise(resolve=>{respond=result=>resolve(result??receipt(json,'Saved first'));})}};
 const context=vm.createContext({document,window,entries,sessionStorage,scriptNekoOperationId:()=> 'a'.repeat(32),
  ScriptNekoBrowserScope:require('../static/browser-scope.js'),ScriptNekoReviewEdits:{createClient}});
 vm.runInContext(source,context);
 const run=script=>vm.runInContext(script,context);
 run(`currentReviewKey='file';currentReviewDocument={project_id:'p',document_id:'d',filename:'file'};
     reviewDataCache=entries.map(item=>{reviewEdits.observe(item);return reviewEdits.view(item);});`);
 fields[0].value='Saved first';run('markModified(0)');
 const saving=run('saveReviewChanges()'),confirming=run('revertTranslation(1)');
 return {run,fields,meta,async finishSave(result){respond(result);await saving;},async confirm(accepted=true){answer(accepted);await confirming;}};
}

test('a successful save of another row keeps an unchanged review revert confirmation valid',async()=>{
 const popup=reviewPopup();await popup.finishSave();await popup.confirm();
 assert.equal(popup.run('reviewDataCache[0].revision'),1);
 assert.equal(popup.run('reviewDataCache[0].modified'),false);
 assert.equal(popup.fields[1].value,'Second source');
 assert.equal(popup.run('reviewEdits.view(reviewDataCache[1]).target'),'Second source');
 assert.equal(popup.run('reviewDataCache[1].modified'),true);
});

test('review revert ignores a late answer after denial, changed scope, new text, revision or cancellation',async()=>{
 for(const change of ['denied','unknown','close','scope','owner','revision','entry','account','readonly','typing','recovery','cancel']){
  const popup=reviewPopup();
  await popup.finishSave(change==='denied'?{success:false,code:'forbidden'}:change==='unknown'?{success:false,uncertain:true}:undefined);
  if(change==='close')popup.run('closeReviewModal()');
  if(change==='scope')popup.run("currentReviewKey='other'");
  if(change==='owner')popup.run("currentReviewDocument={...currentReviewDocument,project_id:'other'}");
  if(change==='revision')popup.run('reviewDataCache[1].revision++');
  if(change==='entry')popup.run('reviewDataCache[1].entry_id=3');
  if(change==='account')popup.meta['scriptneko-user-id']='2';
  if(change==='readonly')popup.fields[1].readOnly=true;
  if(change==='typing'){popup.fields[1].value='Later draft';popup.run('markModified(1)');}
  if(change==='recovery')popup.run('refreshReviewRows()');
  await popup.confirm(change!=='cancel');
  assert.equal(popup.fields[1].value,change==='typing'?'Later draft':'Second target',change);
  assert.equal(popup.run('reviewDataCache[1].modified'),change==='typing',change);
 }
});
