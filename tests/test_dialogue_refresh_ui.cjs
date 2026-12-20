'use strict';
const {test,expect}=require('./editor_ui_transport.cjs');
const {chooseFile,readCatalog}=require('./editor_ui_files.cjs');
const {createDialogueProject,removeDialogueProject}=require('./editor_ui_dialogue_project.cjs');
const origin=process.env.SCRIPTNEKO_V3_UI_ORIGIN;
test.afterEach(removeDialogueProject);

async function openDialogueProject(page,gate){
 // Seed and translate the two rows before holding the editor's own startup sync.
 const {id,editor,documentId}=await createDialogueProject(page,origin);
 const syncUrl=origin+'/api/v1/projects/'+id+'/document-sync';
 await page.route(syncUrl,async route=>{await gate;await route.fallback();});
 await page.goto(editor);await page.evaluate(()=>scriptNekoTestDOM.ready());
 await chooseFile(page,'dialogue.json');await expect(page.locator('#meta-key')).toHaveText('54.660');
 const file=(await readCatalog(page)).find(row=>row.file_key==='dialogue.json');
 expect(file.document_id).toBe(documentId);
 return {file,async synchronize(release){
  const pending=page.waitForResponse(syncUrl);
  release();
  const response=await pending;
  expect(response.status()).toBe(200);
  expect(await response.json()).toMatchObject({success:true,project_id:id,partial:false,results:[
   {source:{document_id:documentId},document_id:documentId,file_key:'dialogue.json',status:'synchronized',count:2}
  ]});
 }};
}

for(const blockedPreferences of [false,true])test(`background synchronization preserves newer dialogue navigation with preferences ${blockedPreferences?'blocked':'available'}`,async({page})=>{
 await page.route('**/*',route=>new URL(route.request().url()).hostname==='127.0.0.1'?route.fallback():route.abort());
 let releaseSync,releaseEntries,entered=false,stopped=false;
 const syncGate=new Promise(resolve=>releaseSync=resolve);
 try{
  const {file,synchronize}=await openDialogueProject(page,syncGate);
  await page.evaluate(()=>ScriptNekoEditor.actions.toggleStickyNotes());
  await page.locator('#sticky-ta').fill('Newer navigation #54.661');
  if(blockedPreferences)await page.evaluate(()=>{
   const original=Storage.prototype.setItem;
   Storage.prototype.setItem=function(key,value){if(this===localStorage&&key.includes('last-entry:'))throw Error('Fixture preferences unavailable');return original.call(this,key,value);};
  });
  await page.evaluate(()=>{window.backgroundFileFinished=false;document.addEventListener('editor:file-selected',event=>{if(event.detail.background)window.backgroundFileFinished=true;});});
  await page.route(url=>url.pathname.endsWith('/documents/'+file.document_id+'/entries'),async route=>{
   if(entered)return route.fallback();entered=true;const response=await route.fetch();expect(response.status()).toBe(200);
   if(!stopped)await new Promise(resolve=>releaseEntries=resolve);
   await route.fulfill({response});
  });
  await synchronize(releaseSync);await expect.poll(()=>typeof releaseEntries).toBe('function');
  await page.locator('#sticky-links').getByText('#54.661',{exact:true}).click();
  await expect(page.locator('#meta-key')).toHaveText('54.661');
  releaseEntries();await page.waitForFunction(()=>window.backgroundFileFinished);
  await expect(page.locator('#dialogue-view')).toBeVisible();await expect(page.locator('#meta-key')).toHaveText('54.661');
  expect((await page.evaluate(()=>scriptNekoTestHTTP.current())).unit_id).toBe('54.661');
 }finally{stopped=true;releaseSync?.();releaseEntries?.();await page.unrouteAll({behavior:'wait'});}
});

test('background entry refresh publishes new rows and changed source text without rebinding the focused comment draft',async({page})=>{
 await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
 const memorySources=[];
 await page.route('**/translation-suggestions',route=>route.fulfill({json:{success:true,translated:'Obsolete suggestion for the old source'}}));
 await page.route('**/translation-memory/suggestions',route=>{
  memorySources.push(route.request().postDataJSON().source);return route.fulfill({json:{success:true,suggestions:[]}});
 });
 let releaseSync,releaseEntries,entered=false,stopped=false;
 const gate=new Promise(resolve=>releaseSync=resolve);
 try{
  const {file,synchronize}=await openDialogueProject(page,gate),before=await page.locator('#tgt-ta').inputValue();
  await page.locator('#v2-tab-ai').click();await page.locator('#btn-ai-translate').click();await expect(page.locator('#ai-ta')).toHaveValue('Obsolete suggestion for the old source');
  await page.locator('#v2-tab-comments').click();await page.locator('#comment-input').fill('Keep source refresh comment');
  await page.locator('#comment-input').evaluate(node=>{node.focus();node.setSelectionRange(5,12);});
  await page.evaluate(()=>{window.backgroundFileFinished=false;document.addEventListener('editor:file-selected',event=>{if(event.detail.background)window.backgroundFileFinished=true;});});
  await page.route(url=>url.pathname.endsWith('/documents/'+file.document_id+'/entries'),async route=>{
   if(entered||route.request().headers()['x-scriptneko-test-observation']==='1')return route.fallback();entered=true;
   const response=await route.fetch(),json=await response.json();expect(response.status()).toBe(200);
   const selected=json.dialogues.find(row=>row.unit_id==='54.660');selected.source_text='Source changed after document synchronization';selected.revision++;
   const last=json.dialogues.at(-1);json.dialogues.push({...last,id:last.id+100000,unit_id:'54.662',unit_order:last.unit_order+1,source_text:'New synchronized entry',target_text:'',revision:0});json.total++;
   if(!stopped)await new Promise(resolve=>releaseEntries=resolve);await route.fulfill({response,json});
  });
  await synchronize(releaseSync);await expect.poll(()=>typeof releaseEntries).toBe('function');await expect(page.locator('#dialogue-view')).toBeVisible();
  releaseEntries();await page.waitForFunction(()=>window.backgroundFileFinished);
  await expect(page.locator('#meta-key')).toHaveText('54.660');await expect(page.locator('#src-ta')).toContainText('Source changed after document synchronization');
  await expect(page.locator('#tgt-ta')).toHaveValue(before);await expect(page.locator('#dlg-counter')).toContainText('1 / 3');
  await expect(page.locator('#v2-tab-comments')).toHaveAttribute('aria-selected','true');await expect(page.locator('#comment-input')).toHaveValue('Keep source refresh comment');
  await expect(page.locator('#comment-input')).toBeFocused();expect(await page.locator('#comment-input').evaluate(node=>[node.selectionStart,node.selectionEnd])).toEqual([5,12]);
  await expect(page.locator('#ai-ta')).toHaveValue('');await expect(page.locator('#btn-ai-copy')).toBeDisabled();
  await expect.poll(()=>memorySources.at(-1)).toBe('Source changed after document synchronization');
  await page.locator('#btn-next').click();await expect(page.locator('#meta-key')).toHaveText('54.661');await page.locator('#btn-next').click();
  await expect(page.locator('#meta-key')).toHaveText('54.662');await expect(page.locator('#src-ta')).toContainText('New synchronized entry');
 }finally{stopped=true;releaseSync?.();releaseEntries?.();await page.unrouteAll({behavior:'wait'});}
});

test('background entry refresh cannot replace a different file selected while the old snapshot is pending',async({page})=>{
 await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
 let releaseSync,releaseEntries,entered=false,stopped=false;
 const gate=new Promise(resolve=>releaseSync=resolve);
 await page.route('**/document-sync',async route=>{await gate;await route.fallback();});
 try{
  await page.goto(origin+'/__fixture_login');await page.evaluate(()=>scriptNekoTestDOM.ready());
  const fixture=await page.evaluate(()=>scriptNekoApi.result('/__fixture_hook',{method:'POST',json:{}}));expect(fixture.folder).toMatch(/^HookFixture/);
  await page.goto(origin+'/editor/'+fixture.folder+'/');await page.evaluate(()=>scriptNekoTestDOM.ready());await chooseFile(page,'a.json');
  const file=(await readCatalog(page)).find(row=>row.file_key==='a.json');
  await page.route(url=>url.pathname.endsWith('/documents/'+file.document_id+'/entries'),async route=>{
   if(entered||route.request().headers()['x-scriptneko-test-observation']==='1')return route.fallback();entered=true;
   const response=await route.fetch();expect(response.status()).toBe(200);
   if(!stopped)await new Promise(resolve=>releaseEntries=resolve);await route.fulfill({response});
  });
  // This fixture has database documents without physical source files, so its
  // startup sync is empty. Explicit synchronization still refreshes the active
  // canonical snapshot through the public editor action.
  releaseSync();await page.evaluate(()=>{void ScriptNekoEditor.actions.syncAll();});
  await expect.poll(()=>typeof releaseEntries).toBe('function');await expect(page.locator('#dialogue-view')).toBeVisible();
  await chooseFile(page,"Bob's.json");await expect(page.locator('#meta-key')).toHaveText('b0');await expect(page.locator('#src-ta')).toContainText('Beta first');
  await page.locator('#v2-tab-comments').click();await page.locator('#comment-input').fill('Newly selected file draft');
  const published=page.waitForResponse(response=>new URL(response.url()).pathname.endsWith('/documents/'+file.document_id+'/entries'));
  releaseEntries();await published;await expect(page.locator('#sync-btn')).toHaveAttribute('aria-busy','false');
  await expect(page.locator('#meta-key')).toHaveText('b0');await expect(page.locator('#src-ta')).toContainText('Beta first');await expect(page.locator('#tgt-ta')).toHaveValue('😀😀');
  await expect(page.locator('#comment-input')).toHaveValue('Newly selected file draft');expect(await page.evaluate(()=>scriptNekoTestHTTP.fileKey())).toBe("Bob's.json");
 }finally{stopped=true;releaseSync?.();releaseEntries?.();await page.unrouteAll({behavior:'wait'});}
});

for(const mobile of [false,true])test(`background entry refresh retains the visible workspace, resources and a newer saved revision on ${mobile?'mobile':'desktop'}`,async({page})=>{
 await page.setViewportSize(mobile?{width:390,height:844}:{width:1440,height:1000});
 const errors=[];page.on('pageerror',error=>errors.push(error.message));
 await page.route('**/*',route=>new URL(route.request().url()).origin===origin?route.fallback():route.abort());
 let releaseSync,releaseEntries,entered=false,stopped=false,baseline,translationStarted=false;
 const syncGate=new Promise(resolve=>releaseSync=resolve);
 // These are local deterministic provider/memory responses. No external AI is called.
 await page.route('**/translation-suggestions',route=>route.fulfill({json:{success:true,translated:'Retained AI suggestion <literal>'}}));
 await page.route('**/translation-memory/suggestions',route=>route.fulfill({json:{success:true,suggestions:[{
  source_text:'Hello there',target_text:'Retained memory suggestion',usage_count:3,similarity:1,match_type:'exact'
 }]}}));
 try{
  const {file,synchronize}=await openDialogueProject(page,syncGate);
  baseline=await page.evaluate(()=>scriptNekoTestHTTP.current());
  await expect(page.locator('#tm-inline .tm-card')).toHaveCount(1);
  await expect(page.locator('#comments-list')).toHaveAttribute('aria-busy','false');
  await page.locator('#v2-tab-comments').click();await page.locator('#comment-input').fill('Unsent comment draft <literal>');
  await page.locator('#v2-tab-ai').click();await page.locator('#btn-ai-translate').click();
  await expect(page.locator('#ai-ta')).toHaveValue('Retained AI suggestion <literal>');
  const navigations=[];page.on('request',request=>{if(request.isNavigationRequest()&&request.frame()===page.mainFrame())navigations.push(request.url());});
  await page.evaluate(()=>{
   window.backgroundFileFinished=false;
   window.refreshDOMProbe={target:document.getElementById('tgt-ta'),comment:document.getElementById('comment-input'),memory:document.querySelector('#tm-inline .tm-card'),token:crypto.randomUUID()};
   document.addEventListener('editor:file-selected',event=>{if(event.detail.background)window.backgroundFileFinished=true;});
  });
  const token=await page.evaluate(()=>window.refreshDOMProbe.token);
  await page.route(url=>url.pathname.endsWith('/documents/'+file.document_id+'/entries'),async route=>{
   if(entered||route.request().headers()['x-scriptneko-test-observation']==='1')return route.fallback();
   entered=true;const response=await route.fetch();expect(response.status()).toBe(200);
   if(!stopped)await new Promise(resolve=>releaseEntries=resolve);
   await route.fulfill({response});
  });
  await synchronize(releaseSync);await expect.poll(()=>typeof releaseEntries).toBe('function');
  // A background read must never temporarily remove the editor or show its
  // foreground loading state while a person is already using the workspace.
  await expect(page.locator('#dialogue-view')).toBeVisible();await expect(page.locator('#tgt-ta')).toBeVisible();
  await expect(page.locator('#meta-key')).toHaveText('54.660');
  await expect(page.locator('#v2-tab-ai')).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#ai-ta')).toHaveValue('Retained AI suggestion <literal>');
  const newer='Newer saved translation '+(mobile?'mobile':'desktop')+' '+Date.now();
  const saved=page.waitForResponse(response=>response.request().method()==='PATCH'&&response.url().endsWith('/entries/'+baseline.id));
  translationStarted=true;await page.locator('#tgt-ta').fill(newer);expect((await saved).status()).toBe(200);
  await expect(page.locator('#save-indicator')).toHaveClass(/\bsaved\b/);
  const accepted=await page.evaluate(()=>scriptNekoTestHTTP.current());expect(accepted.target_text).toBe(newer);expect(accepted.revision).toBeGreaterThan(baseline.revision);
  await page.locator('#tgt-ta').evaluate(node=>{node.focus();node.setSelectionRange(6,11,'backward');});
  const before=await page.locator('#tgt-ta').evaluate(node=>({start:node.selectionStart,end:node.selectionEnd,direction:node.selectionDirection}));
  releaseEntries();await page.waitForFunction(()=>window.backgroundFileFinished);
  await expect(page.locator('#dialogue-view')).toBeVisible();await expect(page.locator('#meta-key')).toHaveText('54.660');
  await expect(page.locator('#tgt-ta')).toHaveValue(newer);await expect(page.locator('#tgt-ta')).toBeFocused();
  expect(await page.locator('#tgt-ta').evaluate(node=>({start:node.selectionStart,end:node.selectionEnd,direction:node.selectionDirection}))).toEqual(before);
  await expect(page.locator('#comment-input')).toHaveValue('Unsent comment draft <literal>');
  await expect(page.locator('#v2-tab-ai')).toHaveAttribute('aria-selected','true');
  await expect(page.locator('#ai-ta')).toHaveValue('Retained AI suggestion <literal>');await expect(page.locator('#btn-ai-copy')).toBeEnabled();
  expect(await page.evaluate(()=>({target:document.getElementById('tgt-ta')===window.refreshDOMProbe.target,comment:document.getElementById('comment-input')===window.refreshDOMProbe.comment,memory:document.querySelector('#tm-inline .tm-card')===window.refreshDOMProbe.memory,token:window.refreshDOMProbe.token}))).toEqual({target:true,comment:true,memory:true,token});
  await expect(page.locator('#edit-conflict-dialog')).toHaveCount(0);
  // A subsequent edit also verifies that the in-memory CAS revision did not
  // regress to the older entry snapshot held above.
  const last=newer+' after refresh',resaved=page.waitForResponse(response=>response.request().method()==='PATCH'&&response.url().endsWith('/entries/'+baseline.id));
  await page.locator('#tgt-ta').fill(last);expect((await resaved).status()).toBe(200);
  await expect(page.locator('#save-indicator')).toHaveClass(/\bsaved\b/);expect(navigations).toEqual([]);expect(errors).toEqual([]);
 }finally{
  stopped=true;releaseSync?.();releaseEntries?.();await page.unrouteAll({behavior:'wait'});
  if(baseline&&translationStarted){
   await page.evaluate(()=>scriptNekoTestDOM.flush());await expect(page.locator('#save-indicator')).toHaveClass(/\bsaved\b/);
   const current=await page.evaluate(()=>scriptNekoTestHTTP.current());
   const cleanup=await page.evaluate(({current,baseline})=>scriptNekoTestHTTP.patch(current,{changes:{target_text:baseline.target_text,entry_status:baseline.entry_status},expected_revision:current.revision,operation_id:scriptNekoApi.operationId()}),{current,baseline});
   expect(cleanup.success).toBe(true);
  }
 }
});
